"""Reading a web page's form: its fields and its buttons and links, as plain data.

A script runs in the page and returns every visible, enabled control in document order,
with the words a person sees for it (its label, the section it sits in, its help text),
and marks each element with a `data-aether` id for this read. Python then groups radio
buttons, decides which fields are sensitive and which buttons are final, and takes a
fingerprint, so typing or pressing later can check the page is still the one that was read.
Page text is untrusted: it is data for the model, never instructions.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import rules, sites

HERE = Path(__file__).parent


def script(name: str) -> str:
    """A script from this folder without its leading comment, so Playwright calls it."""
    lines = (HERE / name).read_text(encoding="utf-8").splitlines()
    return "\n".join(line for line in lines if not line.startswith("//"))


# Runs in the page. Returns {fields, actions, frames, title} and tags the elements.
SCRIPT = script("read.js")


# Runs in the page: what a tap at a point would press, and the field that has the keyboard.
POINT = script("point.js")
FOCUS = script("focus.js")
SCROLL = script("scroll.js")
# Runs in the page for the model: what's in view, and its own scroll.
VIEW = script("view.js")
COVER = script("cover.js")
MOVE = script("move.js")
# Runs in the page after a press that loaded nothing: the fields still missing or wrong.
INVALID = script("invalid.js")


@dataclass
class Field:
    id: str  # "f3", or the first radio's id for a radio group
    number: int
    kind: str  # text, textarea, select, checkbox, radio, date, email, tel, number
    label: str
    section: str = ""
    help: str = ""
    required: bool = False
    value: str = ""  # Blank for sensitive fields.
    options: list[str] = field(default_factory=list)  # Values for select; choices for radio.
    option_labels: list[str] = field(default_factory=list)
    option_ids: list[str] = field(default_factory=list)  # Radio group: each button's id.
    max_length: int | None = None
    sensitive: str | None = None  # Why Jake types it himself.
    aria: bool = False  # Drawn by the site (role=radio, listbox…), not a native field.


@dataclass
class Action:
    id: str
    kind: str  # button or link
    name: str
    host: str = ""  # Where a link goes.
    blocked: str | None = None  # Why it isn't pressed from the page's list without more.
    submits: bool = False  # A button that sends its form.
    final: bool = False  # Finishes something: pressed only after the user confirms.


@dataclass
class PageRead:
    url: str
    title: str
    fields: list[Field]
    actions: list[Action]
    frames: list[str]
    fingerprint: str

    def field(self, number: int) -> Field | None:
        return next((f for f in self.fields if f.number == number), None)


KINDS = {
    "text",
    "textarea",
    "select",
    "checkbox",
    "radio",
    "date",
    "email",
    "tel",
    "number",
    "search",
    "url",
    "month",
    "week",
    "time",
    "datetime-local",
    "select-one",
    "select-multiple",
}


def plain(text: Any) -> str:
    """A label as a person reads it: without the colon or asterisk forms put after it."""
    return re.sub(r"[\s:*]+$", "", str(text or "")).strip()


def labelled(item: dict[str, Any]) -> str:
    """A field's label, with its question in front when the label alone says little
    ("Hour" under "Delivery time")."""
    label = plain(item.get("label") or item.get("name") or item.get("placeholder"))
    question = plain(item.get("question"))
    if not label:
        return question
    if question and len(label.split()) <= 2 and question.casefold() not in label.casefold():
        return f"{question} · {label}"
    return label


def kind_of(raw: dict[str, Any]) -> str:
    if raw["tag"] == "select":
        return "select"
    if raw["tag"] == "textarea":
        return "textarea"
    kind = str(raw["type"])
    return kind if kind in KINDS else "text"


def parse(url: str, raw: dict[str, Any], site_list: list[sites.Site]) -> PageRead:
    """The script's output as fields and actions, with the rules applied."""
    fields: list[Field] = []
    radios: dict[str, Field] = {}
    for item in raw.get("fields", []):
        kind = kind_of(item)
        words = " ".join(
            str(item.get(k) or "")
            for k in ("label", "group", "name", "dom_id", "placeholder", "help")
        )
        why = rules.sensitive(
            kind, str(item.get("type", "")), str(item.get("autocomplete", "")), words
        )
        if kind == "radio":
            key = str(item.get("name") or item["id"])
            group = radios.get(key)
            choice = plain(item.get("label") or item.get("choice"))
            if group is None:
                group = Field(
                    id=item["id"],
                    number=len(fields) + 1,
                    kind="radio",
                    label=plain(item.get("group") or item.get("question"))
                    or ("" if item.get("tag") == "aria" else plain(item.get("name")))
                    or choice,
                    section=str(item.get("section") or ""),
                    help=str(item.get("help") or ""),
                    required=bool(item.get("required")),
                    aria=item.get("tag") == "aria",
                )
                radios[key] = group
                fields.append(group)
            group.options.append(str(item.get("choice") or choice))
            group.option_labels.append(choice)
            group.option_ids.append(item["id"])
            if item.get("value") == "on":
                group.value = choice
            continue
        options = [str(o[0]) for o in item.get("options", [])]
        labels = [str(o[1]) for o in item.get("options", [])]
        value = str(item.get("value") or "")
        if kind == "select":
            value = next((t for v, t in zip(options, labels, strict=False) if v == value), value)
        elif kind == "checkbox":
            value = "Yes" if value == "on" else "No"
        if why is None and kind not in ("checkbox", "select") and rules.secret_value(value):
            why = "already holds a number shaped like an SSN or a card"
        fields.append(
            Field(
                id=item["id"],
                number=len(fields) + 1,
                kind=kind,
                label=labelled(item),
                section=str(item.get("section") or ""),
                help=str(item.get("help") or ""),
                required=bool(item.get("required")),
                value="" if why else value,
                options=options,
                option_labels=labels,
                max_length=item.get("max_length"),
                sensitive=why,
                aria=item.get("tag") == "aria",
            )
        )
    actions: list[Action] = []
    for item in raw.get("actions", []):
        name = str(item.get("name") or "")
        host = sites.host_of(str(item.get("href") or "")) if item.get("kind") == "link" else ""
        blocked = rules.final(name)
        href = str(item.get("href") or "")
        if blocked is None and item.get("kind") == "link":
            scheme = urlsplit(href).scheme if href else ""
            if scheme in ("javascript", ""):
                pass  # Stays on this page; the name decides.
            elif not sites.allowed(href, site_list):
                blocked = f"it goes to {host or 'another site'}, which isn't on your list"
        actions.append(
            Action(
                item["id"],
                str(item.get("kind")),
                name,
                host,
                blocked,
                bool(item.get("submits")),
                final=bool(name.strip()) and rules.finishes(name) is not None,
            )
        )
    return PageRead(
        url=sites.shown(url),
        title=str(raw.get("title") or raw.get("heading") or sites.host_of(url)),
        fields=fields,
        actions=actions,
        frames=[str(f) for f in raw.get("frames", [])],
        fingerprint=fingerprint(url, fields),
    )


def fingerprint(url: str, fields: list[Field]) -> str:
    """The page's address (without query or fragment) and its fields' shapes."""
    parts = urlsplit(url)
    shape = [
        [f.number, f.kind, f.label, f.options, f.option_labels, f.sensitive is not None]
        for f in fields
    ]
    blob = json.dumps([parts.scheme, parts.netloc, parts.path, shape], ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()[:24]
