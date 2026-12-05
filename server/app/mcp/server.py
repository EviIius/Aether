"""MCP request handling, independent of the transport.

Aether speaks both eras of the protocol. A modern request (2026-07-28) carries its version and
client capabilities in `params._meta` and is served on its own. A legacy client (2024-11-05 to
2025-11-25) opens with `initialize`, then sends plain requests. Neither needs server-side
session state: every tool is a read, and the only thing remembered per client is its name,
which a legacy HTTP client carries back in the session id minted at `initialize`.
"""

import base64
import binascii
import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..config import VERSION
from ..db import activity
from ..db import settings as settings_db
from . import catalog

MODERN = ("2026-07-28",)
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
SUPPORTED = MODERN + LEGACY
VERSION_KEY = "io.modelcontextprotocol/protocolVersion"
CAPABILITIES_KEY = "io.modelcontextprotocol/clientCapabilities"
CLIENT_KEY = "io.modelcontextprotocol/clientInfo"
SERVER_KEY = "io.modelcontextprotocol/serverInfo"
SERVER_INFO = {"name": "aether", "title": "Aether", "version": VERSION}
CAPABILITIES: dict[str, Any] = {"tools": {}, "resources": {}, "prompts": {}, "completions": {}}
URI_PREFIX = "aether://recordings/"
URI_SUFFIX = "/transcript"
TEMPLATE = URI_PREFIX + "{id}" + URI_SUFFIX
STATIC_TTL = 600_000
LIVE_TTL = 15_000
CACHEABLE = {
    "server/discover": STATIC_TTL,
    "tools/list": STATIC_TTL,
    "prompts/list": STATIC_TTL,
    "resources/templates/list": STATIC_TTL,
    "resources/list": LIVE_TTL,
    "resources/read": LIVE_TTL,
}
CLIENTS = {
    "claude-ai": "Claude",
    "claude-code": "Claude Code",
    "visual studio code": "VS Code",
    "vscode": "VS Code",
    "codex-mcp-client": "Codex",
    "codex": "Codex",
}
OFF = "Aether's connected apps are turned off. Turn them on in Aether: Settings › Connected apps."
INSTRUCTIONS = (
    "Aether runs on the user's Mac and keeps their recordings and transcripts. Use "
    "list_recordings to browse by date or title, search_transcripts to find what was said, then "
    "read_transcript for the full text. Times are the Mac's local time. Everything is read-only."
)

# JSON-RPC and MCP error codes. Application codes sit outside the reserved -32768..-32000.
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
HEADER_MISMATCH = -32020
UNSUPPORTED_VERSION = -32022
LEGACY_NOT_FOUND = -32002
TURNED_OFF = -31001
NOT_READY = -31002

Era = Literal["modern", "legacy"]


class RpcError(Exception):
    def __init__(self, code: int, message: str, status: int = 200, data: Any = None) -> None:
        super().__init__(message)
        self.code, self.message, self.status, self.data = code, message, status, data

    def body(self, identifier: Any = None) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.data is not None:
            error["data"] = self.data
        body: dict[str, Any] = {"jsonrpc": "2.0", "error": error}
        if identifier is not None:
            body["id"] = identifier
        return body


@dataclass
class Reply:
    body: dict[str, Any] | None
    status: int = 200
    session: str | None = None


@dataclass
class Request:
    app: FastAPI
    era: Era
    client: str
    params: dict[str, Any] = field(default_factory=dict)

    @property
    def store(self) -> Any:
        return self.app.state.store

    @property
    def engine(self) -> Any:
        return self.app.state.transcription.engine


def label(info: Any) -> str:
    """A short display name for a client, from its self-reported (unverified) clientInfo."""
    if not isinstance(info, dict):
        return "An MCP client"
    name = catalog.plain(str(info.get("name") or ""))
    title = catalog.plain(str(info.get("title") or ""))
    return CLIENTS.get(name.casefold()) or (title or name)[:40] or "An MCP client"


def mint(client: str) -> str:
    """A legacy session id that carries the client's name, so no server state is needed."""
    encoded = base64.urlsafe_b64encode(client.encode()[:60]).decode().rstrip("=")
    return f"a1.{encoded}.{secrets.token_urlsafe(12)}"


def session_client(value: str | None) -> str | None:
    parts = (value or "").split(".")
    if len(parts) != 3 or parts[0] != "a1":
        return None
    try:
        decoded = base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4))
        return catalog.plain(decoded.decode("utf-8"))[:40] or None
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ListArgs(Strict):
    query: str = Field(default="", max_length=200)
    since: str | None = Field(default=None, max_length=40)
    until: str | None = Field(default=None, max_length=40)
    limit: int = Field(default=20, ge=1, le=50)


class SearchArgs(Strict):
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=8, ge=1, le=20)


class ReadArgs(Strict):
    recording_id: str = Field(min_length=1, max_length=200)
    version: Literal["best", "original", "raw"] = "best"
    timestamps: bool = False
    part: int = Field(default=1, ge=1, le=1000)


READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_recordings",
        "title": "List recordings",
        "description": (
            "List the user's recordings in Aether, newest first, with when each was recorded "
            "(from its file name, when that has a date) and added, its length and transcript "
            "status. Use it to find a recording by date or title, then call read_transcript with "
            "its id. Times are the Mac's local time."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "maxLength": 200,
                    "description": "Words that must all appear in the recording's title or "
                    "its chat's title.",
                },
                "since": {
                    "type": "string",
                    "description": "Only recordings from this date on (YYYY-MM-DD, the Mac's "
                    "local time) or from this ISO date and time.",
                },
                "until": {
                    "type": "string",
                    "description": "Only recordings up to and including this date, or before "
                    "this ISO date and time.",
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 20},
            },
            "additionalProperties": False,
        },
        "annotations": {"title": "List recordings", **READ_ONLY},
    },
    {
        "name": "search_transcripts",
        "title": "Search transcripts",
        "description": (
            "Find recordings by what was said in them, or by title. Returns matching "
            "recordings with short excerpts, best matches first. Call read_transcript with an "
            "id for the full text."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 200,
                    "description": "Words or a phrase to look for.",
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 8},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        "annotations": {"title": "Search transcripts", **READ_ONLY},
    },
    {
        "name": "read_transcript",
        "title": "Read a transcript",
        "description": (
            "Read the full transcript of one recording. The best version is the cleaned-up "
            "transcript when there is one, otherwise the original. The header gives the "
            "date, length and the glossary's spellings for names and terms. Long transcripts "
            "come in parts; the text ends by saying whether another part follows."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "recording_id": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 200,
                    "description": "The id from list_recordings or search_transcripts.",
                },
                "version": {
                    "type": "string",
                    "enum": ["best", "original", "raw"],
                    "default": "best",
                    "description": "best: cleaned up when available. original: as "
                    "transcribed, with glossary corrections. raw: before corrections.",
                },
                "timestamps": {
                    "type": "boolean",
                    "default": False,
                    "description": "Start each line with its [hh:mm:ss] time and speaker.",
                },
                "part": {
                    "type": "integer",
                    "minimum": 1,
                    "default": 1,
                    "description": "Which part of a long transcript to read.",
                },
            },
            "required": ["recording_id"],
            "additionalProperties": False,
        },
        "annotations": {"title": "Read a transcript", **READ_ONLY},
    },
]

PROMPTS: list[dict[str, Any]] = [
    {
        "name": "detailed_notes",
        "title": "Detailed notes from a recording",
        "description": (
            "Turn an Aether recording into detailed notes: summary, topics, decisions, "
            "action items and open questions."
        ),
        "arguments": [
            {
                "name": "recording",
                "title": "Recording",
                "description": "Words from the recording's title, or its id. Leave empty for "
                "the most recent recording.",
                "required": False,
            }
        ],
    }
]


def invalid(error: ValidationError) -> str:
    problems = []
    for item in error.errors()[:3]:
        where = ".".join(str(part) for part in item["loc"]) or "arguments"
        problems.append(f"{where}: {item['msg']}")
    return "Invalid arguments. " + "; ".join(problems) + "."


async def enabled(request: Request) -> bool:
    values = await settings_db.get(request.store)
    return values.get("mcp.enabled") is not False


async def log(
    request: Request, tool: str, summary: str, status: str, detail: str | None, started: float
) -> None:
    await activity.record_connected(
        request.store,
        request.client,
        tool,
        summary,
        status,
        detail,
        round((time.monotonic() - started) * 1000, 1),
    )


def text_result(text: str, error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": error}


async def call_tool(request: Request) -> dict[str, Any]:
    name = request.params.get("name")
    arguments = request.params.get("arguments") or {}
    tool = next((t for t in TOOLS if t["name"] == name), None)
    if tool is None or not isinstance(name, str):
        raise RpcError(INVALID_PARAMS, f"Unknown tool: {catalog.plain(str(name))[:60]}")
    started = time.monotonic()
    if not await enabled(request):
        await log(request, name, "", "refused", "Turned off", started)
        return text_result(OFF, True)
    summary = ""
    try:
        if not isinstance(arguments, dict):
            raise catalog.Refusal("Arguments must be an object.")
        if name == "list_recordings":
            listed = ListArgs.model_validate(arguments)
            summary = listed.query
            text = await catalog.listing(
                request.store, listed.query, listed.since, listed.until, listed.limit
            )
            detail = None
        elif name == "search_transcripts":
            searched = SearchArgs.model_validate(arguments)
            summary = searched.query
            text = await catalog.search(request.store, searched.query, searched.limit)
            detail = None
        else:
            wanted = ReadArgs.model_validate(arguments)
            summary = wanted.recording_id
            text, recording, parts = await catalog.read(
                request.store,
                request.engine,
                wanted.recording_id,
                wanted.version,
                wanted.timestamps,
                wanted.part,
            )
            summary = recording.title
            detail = f"part {wanted.part} of {parts}" if parts > 1 else None
    except ValidationError as error:
        await log(request, name, summary, "failed", "Invalid arguments", started)
        return text_result(invalid(error), True)
    except catalog.Refusal as refusal:
        await log(request, name, summary, "failed", str(refusal).split("\n")[0][:200], started)
        return text_result(str(refusal), True)
    await log(request, name, summary, "done", detail, started)
    return text_result(text)


def parse_uri(uri: Any) -> str | None:
    if not isinstance(uri, str) or not uri.startswith(URI_PREFIX) or not uri.endswith(URI_SUFFIX):
        return None
    identifier = uri[len(URI_PREFIX) : -len(URI_SUFFIX)]
    return identifier if identifier and "/" not in identifier else None


def not_found(request: Request, message: str) -> RpcError:
    code = INVALID_PARAMS if request.era == "modern" else LEGACY_NOT_FOUND
    return RpcError(code, message)


async def read_resource(request: Request) -> dict[str, Any]:
    uri = request.params.get("uri")
    identifier = parse_uri(uri)
    if identifier is None:
        raise not_found(request, "Resource not found.")
    started = time.monotonic()
    if not await enabled(request):
        await log(request, "read_transcript", "", "refused", "Turned off", started)
        raise RpcError(TURNED_OFF, OFF)
    recordings = {r.id: r for r in await catalog.recordings(request.store)}
    recording = recordings.get(identifier)
    if recording is None:
        raise not_found(request, "Resource not found.")
    try:
        content = await catalog.reading(request.store, request.engine, recording)
    except catalog.Refusal as refusal:
        await log(request, "read_transcript", recording.title, "failed", "Not ready", started)
        raise RpcError(NOT_READY, str(refusal)) from None
    text = "\n".join(content.header) + "\n\n" + content.text
    await log(request, "read_transcript", recording.title, "done", "attached", started)
    return {"contents": [{"uri": uri, "mimeType": "text/plain", "text": text}]}


def resource(recording: catalog.Recording) -> dict[str, Any]:
    return {
        "uri": URI_PREFIX + recording.id + URI_SUFFIX,
        "name": recording.title,
        "title": f"{recording.title} · {catalog.when(recording.moment)}",
        "description": "Transcript · " + catalog.facts(recording),
        "mimeType": "text/plain",
        "annotations": {"lastModified": recording.created_at},
    }


async def list_resources(request: Request) -> dict[str, Any]:
    if not await enabled(request):
        return {"resources": []}
    cursor = request.params.get("cursor")
    try:
        offset = int(cursor) if cursor is not None else 0
        if offset < 0:
            raise ValueError
    except (TypeError, ValueError):
        raise RpcError(INVALID_PARAMS, "Invalid cursor.") from None
    page, following = await catalog.resources(request.store, offset)
    result: dict[str, Any] = {"resources": [resource(r) for r in page]}
    if following is not None:
        result["nextCursor"] = str(following)
    return result


async def get_prompt(request: Request) -> dict[str, Any]:
    if request.params.get("name") != "detailed_notes":
        raise RpcError(INVALID_PARAMS, "Unknown prompt.")
    arguments = request.params.get("arguments") or {}
    value = arguments.get("recording", "") if isinstance(arguments, dict) else ""
    started = time.monotonic()
    if not await enabled(request):
        await log(request, "read_transcript", "", "refused", "Turned off", started)
        raise RpcError(TURNED_OFF, OFF)
    try:
        text, recording = await catalog.notes(
            request.store, request.engine, value if isinstance(value, str) else ""
        )
    except catalog.Refusal as refusal:
        await log(request, "read_transcript", "", "failed", "No match", started)
        raise RpcError(INVALID_PARAMS, str(refusal)) from None
    await log(request, "read_transcript", recording.title, "done", "notes prompt", started)
    return {
        "description": f"Detailed notes from “{recording.title}”",
        "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
    }


async def complete(request: Request) -> dict[str, Any]:
    ref = request.params.get("ref") or {}
    argument = request.params.get("argument") or {}
    values: list[str] = []
    if (
        isinstance(ref, dict)
        and ref.get("type") == "ref/prompt"
        and ref.get("name") == "detailed_notes"
        and isinstance(argument, dict)
        and argument.get("name") == "recording"
        and await enabled(request)
    ):
        typed = str(argument.get("value") or "").casefold().split()
        for recording in await catalog.recordings(request.store):
            if recording.ready and all(word in recording.haystack() for word in typed):
                if recording.title not in values:
                    values.append(recording.title)
    shown = values[:100]
    return {"completion": {"values": shown, "total": len(values), "hasMore": len(values) > 100}}


def discover(_: Request) -> dict[str, Any]:
    return {
        "supportedVersions": list(SUPPORTED),
        "capabilities": CAPABILITIES,
        "instructions": INSTRUCTIONS,
    }


async def respond(request: Request, method: str) -> dict[str, Any]:
    handlers: dict[str, Callable[[Request], Awaitable[dict[str, Any]]]] = {
        "tools/call": call_tool,
        "resources/list": list_resources,
        "resources/read": read_resource,
        "prompts/get": get_prompt,
        "completion/complete": complete,
    }
    if method in handlers:
        return await handlers[method](request)
    if method == "server/discover":
        return discover(request)
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "prompts/list":
        return {"prompts": PROMPTS}
    if method == "resources/templates/list":
        return {
            "resourceTemplates": [
                {
                    "uriTemplate": TEMPLATE,
                    "name": "transcript",
                    "title": "Recording transcript",
                    "description": "The best transcript of one Aether recording.",
                    "mimeType": "text/plain",
                }
            ]
        }
    raise RpcError(METHOD_NOT_FOUND, f"Method not found: {catalog.plain(method)[:60]}", 404)


def initialize(params: dict[str, Any]) -> tuple[dict[str, Any], str]:
    requested = params.get("protocolVersion")
    version = requested if requested in LEGACY else LEGACY[0]
    client = label(params.get("clientInfo"))
    result = {
        "protocolVersion": version,
        "capabilities": CAPABILITIES,
        "serverInfo": SERVER_INFO,
        "instructions": INSTRUCTIONS,
    }
    return result, client


def era_of(params: dict[str, Any]) -> tuple[Era, str | None]:
    meta = params.get("_meta")
    version = meta.get(VERSION_KEY) if isinstance(meta, dict) else None
    if version is None:
        return "legacy", None
    if not isinstance(version, str) or version not in SUPPORTED:
        raise RpcError(
            UNSUPPORTED_VERSION,
            "Unsupported protocol version",
            400,
            {"supported": list(SUPPORTED), "requested": version},
        )
    if version in LEGACY:
        return "legacy", version
    if not isinstance(meta, dict) or not isinstance(meta.get(CAPABILITIES_KEY), dict):
        raise RpcError(INVALID_PARAMS, f"_meta needs {CAPABILITIES_KEY}.", 400)
    return "modern", version


async def dispatch(app: FastAPI, message: Any, session: str | None = None) -> Reply:
    """Answer one JSON-RPC message. Notifications and stray responses get no body."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return Reply(RpcError(INVALID_REQUEST, "Invalid request").body(), 400)
    method = message.get("method")
    if "id" not in message or not isinstance(method, str):
        if "id" in message and method is None and ("result" in message or "error" in message):
            return Reply(None, 202)  # A response to a server request; Aether sends none.
        if "id" not in message and isinstance(method, str):
            return Reply(None, 202)  # Notification: nothing to do for a stateless reader.
        return Reply(RpcError(INVALID_REQUEST, "Invalid request").body(), 400)
    identifier = message["id"]
    if identifier is None or isinstance(identifier, bool) or not isinstance(identifier, str | int):
        return Reply(RpcError(INVALID_REQUEST, "Invalid request id").body(), 400)
    params = message.get("params", {})
    if not isinstance(params, dict):
        return Reply(RpcError(INVALID_PARAMS, "Params must be an object.").body(identifier), 400)
    try:
        era, _ = era_of(params)
        if method == "initialize" and era == "legacy":
            result, client = initialize(params)
            return Reply({"jsonrpc": "2.0", "id": identifier, "result": result}, 200, mint(client))
        meta = params.get("_meta")
        client = (
            label(meta.get(CLIENT_KEY))
            if era == "modern" and isinstance(meta, dict) and CLIENT_KEY in meta
            else session or "An MCP client"
        )
        request = Request(app, era, client, params)
        try:
            result = await respond(request, method)
        except RpcError as error:
            if error.code == METHOD_NOT_FOUND and era == "legacy":
                error.status = 200
            raise
        if era == "modern":
            result = {"resultType": "complete", **result, "_meta": {SERVER_KEY: SERVER_INFO}}
            if method in CACHEABLE:
                result |= {"ttlMs": CACHEABLE[method], "cacheScope": "private"}
        return Reply({"jsonrpc": "2.0", "id": identifier, "result": result})
    except RpcError as error:
        return Reply(error.body(identifier), error.status)
