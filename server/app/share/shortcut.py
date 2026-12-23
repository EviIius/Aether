"""The two Shortcuts that stand for Aether in the iPhone's share sheet (SPEC §F27).

iOS gives a web app no place there, but it gives Shortcuts one. Each asks what he'd like to
know, sends that and what's shared to Aether, and says what became of it. They're written here
and signed on the Mac, which iOS wants: with his own Apple ID, so nothing goes anywhere.
"""

from __future__ import annotations

import asyncio
import plistlib
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from ..errors import AppError

Which = Literal["files", "links"]
SIGNER = Path("/usr/bin/shortcuts")
SIGNED = b"AEA1"  # What a signed file begins with.
HERE = "\ufffc"  # Where a value goes in a text.
INPUT = {"Type": "ExtensionInput"}  # What's shared.


@dataclass(frozen=True)
class Kind:
    name: str
    question: str
    takes: tuple[str, ...]
    alone: dict[str, Any]  # When it's started by itself, with nothing shared.


KINDS: dict[Which, Kind] = {
    "files": Kind(
        "Ask Aether",
        "What would you like to know? Leave it empty for a summary.",
        (
            "WFImageContentItem",
            "WFPhotoMediaContentItem",
            "WFPDFContentItem",
            "WFGenericFileContentItem",
            "WFAVAssetContentItem",
        ),
        {
            "Name": "WFWorkflowNoInputBehaviorAskForInput",
            "Parameters": {"ItemClass": "WFPhotoMediaContentItem"},
        },
    ),
    "links": Kind(
        "Ask Aether about a page",
        "What would you like to know about it? Leave it empty for a summary.",
        ("WFURLContentItem", "WFStringContentItem"),
        {"Name": "WFWorkflowNoInputBehaviorGetClipboard", "Parameters": {}},
    ),
}


def identifier(which: Which, step: str) -> str:
    """The same for the same step every time, so that adding it again changes nothing."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"aether/share/{which}/{step}")).upper()


def text(value: str | dict[str, Any]) -> dict[str, Any]:
    if isinstance(value, str):
        return {"Value": {"string": value}, "WFSerializationType": "WFTextTokenString"}
    inside = {"string": HERE, "attachmentsByRange": {"{0, 1}": value}}
    return {"Value": inside, "WFSerializationType": "WFTextTokenString"}


def token(value: dict[str, Any]) -> dict[str, Any]:
    return {"Value": value, "WFSerializationType": "WFTextTokenAttachment"}


def workflow(which: Which, address: str) -> dict[str, Any]:
    """A Shortcut as its file describes it."""
    kind = KINDS[which]

    def out(step: str, name: str) -> dict[str, Any]:
        return {"Type": "ActionOutput", "OutputUUID": identifier(which, step), "OutputName": name}

    def action(name: str, step: str = "", **given: Any) -> dict[str, Any]:
        own = {"UUID": identifier(which, step)} if step else {}
        return {
            "WFWorkflowActionIdentifier": f"is.workflow.actions.{name}",
            "WFWorkflowActionParameters": {**own, **given},
        }

    def field(name: str, value: dict[str, Any], file: bool = False) -> dict[str, Any]:
        shown = (
            {"Value": token(value), "WFSerializationType": "WFTokenAttachmentParameterState"}
            if file
            else text(value)
        )
        return {"WFItemType": 5 if file else 0, "WFKey": text(name), "WFValue": shown}

    def send(what: dict[str, Any]) -> dict[str, Any]:
        items = [what, field("ask", out("ask", "Provided Input"))]
        return action(
            "downloadurl",
            "send",
            WFURL=f"{address}/api/share",
            WFHTTPMethod="POST",
            WFHTTPBodyType="Form",
            WFFormValues={
                "Value": {"WFDictionaryFieldValueItems": items},
                "WFSerializationType": "WFDictionaryFieldValue",
            },
        )

    def said(step: str) -> dict[str, Any]:
        sent = token(out("send", "Contents of URL"))
        return action("getvalueforkey", step, WFDictionaryKey="said", WFInput=sent)

    asks = action(
        "ask",
        "ask",
        WFAskActionPrompt=kind.question,
        WFInputType="Text",
        WFAllowsMultilineText=True,
    )
    if which == "files":  # Several pictures go one by one; Aether puts them together again.
        group = identifier(which, "each")
        each = {"Type": "Variable", "VariableName": "Repeat Item"}
        steps = [
            action(
                "repeat.each", WFInput=token(INPUT), GroupingIdentifier=group, WFControlFlowMode=0
            ),
            send(field("file", each, file=True)),
            said("each"),
            action("repeat.each", "all", GroupingIdentifier=group, WFControlFlowMode=2),
            action(
                "getitemfromlist",
                "said",
                WFInput=token(out("all", "Repeat Results")),
                WFItemSpecifier="Last Item",
            ),
        ]
    else:
        steps = [send(field("text", INPUT)), said("said")]
    tells = action(
        "notification",
        WFNotificationActionTitle="Aether",
        WFNotificationActionBody=text(out("said", "Dictionary Value")),
        WFNotificationActionSound=False,
    )
    return {
        "WFWorkflowName": kind.name,
        "WFWorkflowActions": [asks, *steps, tells],
        "WFWorkflowClientVersion": "2607.0.5",
        "WFWorkflowMinimumClientVersion": 900,
        "WFWorkflowMinimumClientVersionString": "900",
        "WFWorkflowIcon": {
            "WFWorkflowIconGlyphNumber": 62352,
            "WFWorkflowIconStartColor": 463140863,
        },
        "WFWorkflowImportQuestions": [],
        "WFWorkflowInputContentItemClasses": list(kind.takes),
        "WFWorkflowOutputContentItemClasses": [],
        "WFWorkflowTypes": ["ActionExtension"],
        "WFWorkflowHasShortcutInputVariables": True,
        "WFWorkflowHasOutputFallback": False,
        "WFWorkflowNoInputBehavior": kind.alone,
    }


async def signed(which: Which, address: str) -> bytes:
    """The file to open on the phone."""
    if not SIGNER.exists():
        raise AppError("shortcuts_missing", "Only a Mac can make these.", 409)
    with tempfile.TemporaryDirectory(prefix="aether-share-") as folder:
        plain, done = Path(folder) / "plain.shortcut", Path(folder) / "signed.shortcut"
        plain.write_bytes(plistlib.dumps(workflow(which, address), fmt=plistlib.FMT_BINARY))
        child = await asyncio.create_subprocess_exec(
            *(SIGNER, "sign", "--mode", "people-who-know-me"),
            *("--input", plain, "--output", done),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            async with asyncio.timeout(60):
                _, problem = await child.communicate()
        except TimeoutError:
            child.kill()
            await child.wait()
            raise AppError("shortcuts_failed", "The Mac took too long to sign it.", 504) from None
        data = done.read_bytes() if done.exists() else b""
    if child.returncode or not data.startswith(SIGNED):
        why = " ".join(problem.decode(errors="replace").split())[:200]
        raise AppError(
            "shortcuts_failed", "The Mac couldn't sign it." + (f" ({why})" if why else ""), 502
        )
    return data
