"""Connected apps (MCP): synthetic recordings only; no real transcript ever appears here."""

import io
import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi import FastAPI

from app.config import Settings
from app.main import create_app
from app.mcp import bridge, catalog, server

FAKE = Path(__file__).parent / "fake_transcribe"
BRIDGE = Path(server.__file__).parent / "bridge.py"
MODERN = "2026-07-28"
META = {
    "io.modelcontextprotocol/protocolVersion": MODERN,
    "io.modelcontextprotocol/clientCapabilities": {},
    "io.modelcontextprotocol/clientInfo": {"name": "Visual Studio Code", "version": "1.0"},
}
LONG = "\n\n".join(f"Paragraph {n}. " + "lorem ipsum dolor " * 300 for n in range(30))

RECORDINGS: list[dict[str, Any]] = [
    {
        "id": "a" * 32,
        "filename": "Team sync.m4a",
        "created_at": "2026-12-04T15:14:00+00:00",
        "chat": "Weekly planning",
        "status": "ready",
        "duration": 2820.0,
        "text": "We reviewed the orchard storage plan. Avery owns the lantern cleanup.",
        "raw": "We reviewed the orchid storage plan. Avery owns the lantern cleanup.",
        "cleaned": "We reviewed the orchard storage plan.\n\nAvery owns the lantern cleanup.",
        "segments": [
            {
                "start": 0,
                "end": 4,
                "speaker": None,
                "text": "We reviewed the orchard storage plan.",
                "raw_text": "We reviewed the orchid storage plan.",
            },
            {
                "start": 3725,
                "end": 3730,
                "speaker": None,
                "text": "Avery owns the lantern cleanup.",
                "raw_text": "Avery owns the lantern cleanup.",
            },
        ],
    },
    {
        "id": "b" * 32,
        "filename": "Vendor call.wav",
        "created_at": "2026-12-03T22:02:00+00:00",
        "chat": None,
        "status": "ready",
        "channels": "split",
        "duration": 45.0,
        "text": "Me: Can the vendor ship Friday?\n\nThem: Friday works for the storage order.",
        "segments": [
            {
                "start": 1,
                "end": 3,
                "speaker": "Me",
                "text": "Can the vendor ship Friday?",
                "raw_text": "Can the vendor ship Friday?",
            },
            {
                "start": 4,
                "end": 7,
                "speaker": "Them",
                "text": "Friday works for the storage order.",
                "raw_text": "Friday works for the storage order.",
            },
        ],
    },
    {
        "id": "c" * 32,
        "filename": "Morning notes.m4a",
        "created_at": "2026-12-04T18:00:00+00:00",
        "chat": "Ideas",
        "status": "transcribing",
    },
    {
        "id": "d" * 32,
        "filename": "Long lecture.m4a",
        "created_at": "2026-11-20T14:00:00+00:00",
        "chat": "Über Planung",
        "status": "ready",
        "duration": 7300.0,
        "text": LONG,
    },
    {
        "id": "e" * 32,
        "filename": "Team sync.m4a",
        "created_at": "2026-11-27T15:14:00+00:00",
        "chat": "Weekly planning",
        "status": "failed",
    },
]


async def seed(app: FastAPI, items: list[dict[str, Any]] = RECORDINGS) -> None:
    statements: list[tuple[str, tuple[object, ...]]] = []
    for item in items:
        message = None
        if item.get("chat"):
            chat, message = "chat-" + item["id"], "msg-" + item["id"]
            statements += [
                (
                    "INSERT INTO chats(id,title,created_at,updated_at) VALUES (?,?,?,?)",
                    (chat, item["chat"], item["created_at"], item["created_at"]),
                ),
                (
                    "INSERT INTO messages(id,chat_id,role,content,created_at,updated_at)"
                    " VALUES (?,?,'user','',?,?)",
                    (message, chat, item["created_at"], item["created_at"]),
                ),
            ]
        statements.append(
            (
                "INSERT INTO attachments(id,message_id,kind,filename,mime_type,bytes,path,"
                "created_at) VALUES (?,?,'audio',?,'audio/mp4',10,'x',?)",
                (item["id"], message, item["filename"], item["created_at"]),
            )
        )
        cleaned = item.get("cleaned")
        statements.append(
            (
                "INSERT INTO transcripts(attachment_id,status,channels,duration_seconds,text,"
                "raw_text,segments_json,meta_json,cleaned_text,cleanup_status,cleanup_json,"
                "created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    item["id"],
                    item["status"],
                    item.get("channels", "mix"),
                    item.get("duration"),
                    item.get("text"),
                    item.get("raw", item.get("text")),
                    json.dumps(item.get("segments", [])),
                    "{}",
                    cleaned,
                    "ready" if cleaned else None,
                    json.dumps(
                        {
                            "model": {
                                "connection_id": "c",
                                "model_id": "m",
                                "display_name": "Qwen Test",
                            }
                        }
                    )
                    if cleaned
                    else None,
                    item["created_at"],
                    item["created_at"],
                ),
            )
        )
    await app.state.store.batch(statements)


@pytest.fixture
async def mcp_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient]]:
    glossary = tmp_path / "glossary.txt"
    glossary.write_text("# Synthetic terms\nZORBEX = zor becks\nQUILLON = quill on\n\nAvery\n")
    monkeypatch.setenv("FAKE_TRANSCRIBE_GLOSSARY", str(glossary))
    app = create_app(
        Settings(
            data_dir=tmp_path / "data",
            legacy_db=tmp_path / "missing.db",
            transcribe_home=FAKE,
        )
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost"
        ) as client,
    ):
        await seed(app)
        yield app, client


def rpc(method: str, params: dict[str, Any] | None = None, ident: int | str = 1) -> dict[str, Any]:
    body: dict[str, Any] = {"jsonrpc": "2.0", "id": ident, "method": method}
    if params is not None:
        body["params"] = params
    return body


def modern_headers(method: str, name: str | None = None) -> dict[str, str]:
    headers = {"MCP-Protocol-Version": MODERN, "Mcp-Method": method}
    if name is not None:
        headers["Mcp-Name"] = bridge.header_value(name)
    return headers


async def modern(
    client: httpx.AsyncClient, method: str, params: dict[str, Any] | None = None
) -> httpx.Response:
    body = {**(params or {}), "_meta": META}
    name = body.get("name") if method in ("tools/call", "prompts/get") else body.get("uri")
    return await client.post("/mcp", json=rpc(method, body), headers=modern_headers(method, name))


async def legacy(
    client: httpx.AsyncClient,
    method: str,
    params: dict[str, Any] | None = None,
    session: str | None = None,
) -> httpx.Response:
    headers = {"Mcp-Session-Id": session} if session else {}
    return await client.post("/mcp", json=rpc(method, params), headers=headers)


async def tool(
    client: httpx.AsyncClient, name: str, arguments: dict[str, Any] | None = None
) -> dict[str, Any]:
    response = await modern(client, "tools/call", {"name": name, "arguments": arguments or {}})
    assert response.status_code == 200, response.text
    return dict(response.json()["result"])


def text(result: dict[str, Any]) -> str:
    return str(result["content"][0]["text"])


async def test_legacy_handshake(mcp_app: tuple[FastAPI, httpx.AsyncClient]) -> None:
    _, client = mcp_app
    response = await legacy(
        client,
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "claude-ai", "version": "0.1"},
        },
    )
    result = response.json()["result"]
    assert result["protocolVersion"] == "2025-06-18"
    assert result["serverInfo"]["name"] == "aether" and "resultType" not in result
    assert set(result["capabilities"]) == {"tools", "resources", "prompts", "completions"}
    session = response.headers["mcp-session-id"]
    assert server.session_client(session) == "Claude"
    future = await legacy(client, "initialize", {"protocolVersion": "2030-01-01"})
    assert future.json()["result"]["protocolVersion"] == "2025-11-25"
    note = await client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert note.status_code == 202 and note.content == b""
    tools = (await legacy(client, "tools/list", session=session)).json()["result"]
    assert [t["name"] for t in tools["tools"]] == [
        "list_recordings",
        "search_transcripts",
        "read_transcript",
    ]
    assert all(t["annotations"]["readOnlyHint"] for t in tools["tools"])
    assert "ttlMs" not in tools
    assert (await legacy(client, "ping")).json()["result"] == {}
    unknown = await legacy(client, "resources/subscribe")
    assert unknown.status_code == 200 and unknown.json()["error"]["code"] == -32601
    read = await legacy(
        client, "tools/call", {"name": "list_recordings", "arguments": {}}, session=session
    )
    assert "Team sync" in text(read.json()["result"])
    activity = (await client.get("/api/activity")).json()["items"]
    assert activity[0]["client"] == "Claude" and activity[0]["tool"] == "list_recordings"
    assert activity[0]["chat_id"] is None


async def test_modern_requests(mcp_app: tuple[FastAPI, httpx.AsyncClient]) -> None:
    _, client = mcp_app
    found = (await modern(client, "server/discover")).json()["result"]
    assert found["resultType"] == "complete" and found["supportedVersions"][0] == MODERN
    assert found["cacheScope"] == "private" and found["ttlMs"] == server.STATIC_TTL
    assert found["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "aether"
    assert (
        "instructions" in found and "mcp-session-id" not in (await modern(client, "ping")).headers
    )
    tools = (await modern(client, "tools/list")).json()["result"]
    assert len(tools["tools"]) == 3 and tools["ttlMs"] == server.STATIC_TTL
    listing = (await modern(client, "resources/list")).json()["result"]
    assert listing["ttlMs"] == server.LIVE_TTL
    missing = await modern(client, "subscriptions/listen")
    assert missing.status_code == 404 and missing.json()["error"]["code"] == -32601
    old = {**META, "io.modelcontextprotocol/protocolVersion": "2099-01-01"}
    response = await client.post(
        "/mcp",
        json=rpc("tools/list", {"_meta": old}),
        headers={"MCP-Protocol-Version": "2099-01-01", "Mcp-Method": "tools/list"},
    )
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == -32022 and error["data"]["requested"] == "2099-01-01"
    assert MODERN in error["data"]["supported"]
    bare = {"io.modelcontextprotocol/protocolVersion": MODERN}
    response = await client.post(
        "/mcp", json=rpc("tools/list", {"_meta": bare}), headers=modern_headers("tools/list")
    )
    assert response.status_code == 400 and response.json()["error"]["code"] == -32602
    response = await client.post(
        "/mcp", json=rpc("tools/list", {"_meta": META}), headers=modern_headers("tools/call")
    )
    assert response.status_code == 400 and response.json()["error"]["code"] == -32020
    response = await client.post(
        "/mcp",
        json=rpc("tools/list", {"_meta": META}),
        headers={"Mcp-Method": "tools/list", "MCP-Protocol-Version": "2025-06-18"},
    )
    assert response.status_code == 400 and response.json()["error"]["code"] == -32020
    call = rpc("tools/call", {"name": "list_recordings", "_meta": META})
    response = await client.post("/mcp", json=call, headers=modern_headers("tools/call"))
    assert response.status_code == 400 and "Mcp-Name" in response.json()["error"]["message"]
    response = await client.post(
        "/mcp", json=call, headers=modern_headers("tools/call", "read_transcript")
    )
    assert response.status_code == 400 and response.json()["error"]["code"] == -32020
    prompt = await modern(client, "prompts/get", {"name": "Notizen für später"})
    assert prompt.status_code == 200 and prompt.json()["error"]["message"] == "Unknown prompt."
    broken = rpc("prompts/get", {"name": "x", "_meta": META})
    headers = {**modern_headers("prompts/get"), "Mcp-Name": "=?base64?!!!?="}
    assert (await client.post("/mcp", json=broken, headers=headers)).status_code == 400
    loose = await client.post("/mcp", json=rpc("tools/list"), headers={"Mcp-Method": "tools/call"})
    assert loose.status_code == 400  # Legacy requests that send the header must still match.
    result = await tool(client, "list_recordings")
    assert result["resultType"] == "complete" and not result["isError"]
    activity = (await client.get("/api/activity")).json()["items"]
    assert activity[0]["client"] == "VS Code"


async def test_transport_rules(mcp_app: tuple[FastAPI, httpx.AsyncClient]) -> None:
    _, client = mcp_app
    assert (await client.get("/mcp")).status_code == 405
    assert (await client.delete("/mcp")).status_code == 405
    plain = await client.post("/mcp", content=b"{}", headers={"Content-Type": "text/plain"})
    assert plain.status_code == 415
    broken = await client.post(
        "/mcp", content=b"{nope", headers={"Content-Type": "application/json"}
    )
    assert broken.status_code == 400 and broken.json()["error"]["code"] == -32700
    huge = await client.post(
        "/mcp",
        content=b"[" + b" " * (1024 * 1024) + b"]",
        headers={"Content-Type": "application/json"},
    )
    assert huge.status_code == 413
    assert (await client.post("/mcp", json=[])).status_code == 400
    batch = await client.post(
        "/mcp",
        json=[rpc("ping", ident="p"), {"jsonrpc": "2.0", "method": "notifications/cancelled"}],
    )
    assert batch.json() == [{"jsonrpc": "2.0", "id": "p", "result": {}}]
    quiet = await client.post("/mcp", json=[{"jsonrpc": "2.0", "method": "notifications/x"}])
    assert quiet.status_code == 202
    for bad in (
        {"id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "id": None, "method": "ping"},
        {"jsonrpc": "2.0", "id": True, "method": "ping"},
        {"jsonrpc": "2.0", "id": 1},
        "ping",
    ):
        assert (await client.post("/mcp", json=bad)).status_code == 400
    params = await client.post(
        "/mcp", json={"jsonrpc": "2.0", "id": 9, "method": "ping", "params": [1]}
    )
    assert params.status_code == 400 and params.json()["id"] == 9
    reply = await client.post("/mcp", json={"jsonrpc": "2.0", "id": 4, "result": {}})
    assert reply.status_code == 202
    foreign = await client.post(
        "/mcp", json=rpc("ping"), headers={"Origin": "https://evil.example"}
    )
    assert foreign.status_code == 403
    index = await client.get("/mcp/anything")
    assert index.status_code in (200, 404)  # The web app's catch-all, never the endpoint.


async def test_list_and_search(mcp_app: tuple[FastAPI, httpx.AsyncClient]) -> None:
    _, client = mcp_app
    listed = text(await tool(client, "list_recordings"))
    assert listed.startswith("5 of 5 recordings, newest first.")
    assert "Team sync — " in listed and "id: " + "a" * 32 in listed
    assert "· 47 min · 11 words · cleaned up" in listed  # Words from the cleaned-up text.
    assert "speakers labelled" in listed and "transcribing now" in listed
    assert "transcription failed" in listed and "chat: Weekly planning" in listed
    assert listed.index("Morning notes") < listed.index("Team sync") < listed.index("Vendor")
    narrowed = text(await tool(client, "list_recordings", {"query": "weekly SYNC"}))
    assert narrowed.startswith("2 of 2 recordings that match")
    dated = text(
        await tool(client, "list_recordings", {"since": "2026-12-01", "until": "2026-12-03"})
    )
    assert "Vendor call" in dated and "Long lecture" not in dated
    exact = text(await tool(client, "list_recordings", {"since": "2026-12-04T16:00:00+00:00"}))
    assert exact.startswith("1 of 1") and "Morning notes" in exact
    limited = text(await tool(client, "list_recordings", {"limit": 1}))
    assert "Only the newest 1 are shown" in limited
    none = text(await tool(client, "list_recordings", {"query": "zebra"}))
    assert none.startswith("No recordings match")
    bad = await tool(client, "list_recordings", {"since": "last tuesday"})
    assert bad["isError"] and "isn't a date" in text(bad)
    extra = await tool(client, "list_recordings", {"colour": "blue"})
    assert extra["isError"] and text(extra).startswith("Invalid arguments. colour")
    wrong = await tool(client, "search_transcripts", {"query": "x", "limit": 99})
    assert wrong["isError"] and "limit" in text(wrong)
    found = text(await tool(client, "search_transcripts", {"query": "storage plan"}))
    assert found.startswith("1 recording mentions “storage plan”, best matches first:")
    assert "Team sync" in found and "1 mention · “We reviewed the orchard" in found
    assert found.index("Partial matches") < found.index("Vendor call")
    assert "title match" in found.split("Long lecture")[1]  # “plan” in “Über Planung”.
    narrow = text(await tool(client, "search_transcripts", {"query": "storage plan", "limit": 1}))
    assert "Partial matches" not in narrow
    broad = text(await tool(client, "search_transcripts", {"query": "storage Friday"}))
    assert broad.startswith("1 recording mentions")
    assert broad.index("Vendor call") < broad.index("Partial matches") < broad.index("Team sync")
    neither = text(await tool(client, "search_transcripts", {"query": "Friday lantern"}))
    assert neither.startswith("No recording mentions all of “Friday lantern”.")
    titled = text(await tool(client, "search_transcripts", {"query": "lecture"}))
    assert "title match" in titled
    umlaut = text(await tool(client, "search_transcripts", {"query": "über"}))
    assert "Long lecture" in umlaut
    missing = text(await tool(client, "search_transcripts", {"query": "zebra"}))
    assert missing.startswith("No transcript mentions “zebra”")
    empty = await tool(client, "search_transcripts", {"query": "!"})
    assert empty["isError"] and "at least one word" in text(empty)
    long = text(await tool(client, "search_transcripts", {"query": "paragraph"}))
    assert long.count("“…") + long.count("“Paragraph") >= 2
    unknown = await modern(client, "tools/call", {"name": "delete_everything"})
    assert unknown.json()["error"]["code"] == -32602
    shaped = await modern(client, "tools/call", {"name": "list_recordings", "arguments": [1]})
    assert shaped.json()["result"]["isError"]


async def test_read_transcript(mcp_app: tuple[FastAPI, httpx.AsyncClient]) -> None:
    _, client = mcp_app
    best = text(await tool(client, "read_transcript", {"recording_id": "a" * 32}))
    header, body = best.split("\n\n", 1)
    assert header.startswith("# Team sync\nAdded ") and "Chat: Weekly planning" in header
    assert "Version: best: cleaned up by Qwen Test." in header
    assert "Spell these names and terms exactly as written: ZORBEX, QUILLON, Avery." in header
    assert body.startswith("We reviewed the orchard storage plan.\n\nAvery owns")
    assert best.endswith("[End of transcript.]")
    raw = text(await tool(client, "read_transcript", {"recording_id": "a" * 32, "version": "raw"}))
    assert "orchid storage" in raw and "before glossary corrections" in raw
    original = text(
        await tool(client, "read_transcript", {"recording_id": "a" * 32, "version": "original"})
    )
    assert "We reviewed the orchard storage plan. Avery" in original
    stamped = text(
        await tool(client, "read_transcript", {"recording_id": "a" * 32, "timestamps": True})
    )
    assert "[00:00:00] We reviewed" in stamped and "[01:02:05] Avery" in stamped
    assert "Timestamps come with the original transcript" in stamped
    speakers = text(
        await tool(client, "read_transcript", {"recording_id": "vendor", "timestamps": True})
    )
    assert "[00:00:01] Me: Can the vendor" in speakers and "Speakers are labelled" in speakers
    assert "there's no cleaned-up version" in speakers
    ambiguous = await tool(client, "read_transcript", {"recording_id": "team sync"})
    assert ambiguous["isError"] and "Several recordings match" in text(ambiguous)
    assert "e" * 32 in text(ambiguous)
    pending = await tool(client, "read_transcript", {"recording_id": "c" * 32})
    assert pending["isError"] and "(transcribing now)" in text(pending)
    nothing = await tool(client, "read_transcript", {"recording_id": "nope"})
    assert nothing["isError"] and "No recording has the id or title" in text(nothing)
    first = text(await tool(client, "read_transcript", {"recording_id": "long lecture"}))
    parts = catalog.split(LONG)
    assert len(parts) == 3 and "Part 1 of 3." in first
    assert first.endswith("Call read_transcript with part=2 for the next part.]")
    assert all(len(part) <= catalog.PART_CHARS for part in parts)
    assert " ".join(parts).split() == LONG.split()  # Nothing lost or repeated at the cuts.
    last = text(await tool(client, "read_transcript", {"recording_id": "d" * 32, "part": 3}))
    assert last.endswith("[End of transcript.]") and "Part 3 of 3." in last
    beyond = await tool(client, "read_transcript", {"recording_id": "d" * 32, "part": 4})
    assert beyond["isError"] and "has 3 parts; there is no part 4" in text(beyond)
    activity = (await client.get("/api/activity?limit=200")).json()["items"]
    reads = [i for i in activity if i["tool"] == "read_transcript" and i["status"] == "done"]
    assert reads[0]["summary"] == "Long lecture" and reads[0]["detail"] == "part 3 of 3"


async def test_recorded_time_from_file_names(mcp_app: tuple[FastAPI, httpx.AsyncClient]) -> None:
    app, client = mcp_app
    added = catalog.local("2026-12-05T00:34:00+00:00")
    found = catalog.recorded_at("2026-12-03_150214_000.m4a", added)
    assert found and found[1] and found[0].strftime("%Y-%m-%d %H:%M:%S") == "2026-12-03 15:02:14"
    for name, expected in (
        ("20261203-150214.wav", "2026-12-03 15:02"),
        ("Screen Recording 2026-12-03 at 3.02.14 PM.m4a", "2026-12-03 15:02"),
        ("Standup 2026.12.01.m4a", "2026-12-01 12:00"),
        ("2026-12-03 12.05 AM call.m4a", "2026-12-03 00:05"),
    ):
        stamp = catalog.recorded_at(name, added)
        assert stamp and stamp[0].strftime("%Y-%m-%d %H:%M") == expected, name
    for name in (
        "Team sync.m4a",
        "2026-13-01.m4a",
        "2026-12-03 13.05 PM.m4a",
        "2027-01-01.m4a",
        "x120261203.m4a",
        "2026-02-30 call.m4a",
    ):
        assert catalog.recorded_at(name, added) is None, name
    await seed(
        app,
        [
            {
                "id": "f" * 32,
                "filename": "2026-11-29_091500_000.m4a",
                "created_at": "2026-12-04T23:59:00+00:00",
                "chat": None,
                "status": "ready",
                "duration": 600.0,
                "text": "Recorded last week, added tonight.",
            }
        ],
    )
    listed = text(await tool(client, "list_recordings"))
    # Sorted by when it was recorded: after Dec 3, before the older uploads.
    line = next(row for row in listed.splitlines() if row.startswith("4. 2026-11-29_091500_000"))
    assert "— recorded Sun 29 Nov 2026, 9:15 AM · added " in line
    assert "“recorded” comes from the file name" in listed
    week = text(
        await tool(client, "list_recordings", {"since": "2026-11-29", "until": "2026-11-29"})
    )
    assert week.startswith("1 of 1") and "091500" in week
    read = text(await tool(client, "read_transcript", {"recording_id": "f" * 32}))
    assert "\nRecorded Sun 29 Nov 2026, 9:15 AM · added " in read
    resources = (await modern(client, "resources/list")).json()["result"]["resources"]
    titles = [r["title"] for r in resources]
    assert titles[2] == "2026-11-29_091500_000 · Sun 29 Nov 2026, 9:15 AM"


def test_split_and_format_helpers() -> None:
    assert catalog.split("short") == ["short"]
    assert catalog.split("x" * 25, 10) == ["x" * 10, "x" * 10, "x" * 5]
    assert catalog.split("aaaaaaa. bbbbbbb", 10) == ["aaaaaaa.", "bbbbbbb"]
    assert catalog.split("aaaaaaa bbbbbbb", 10) == ["aaaaaaa", "bbbbbbb"]
    assert catalog.length(None) == "" and catalog.length(42) == "42 s"
    assert catalog.length(3600) == "1 h" and catalog.length(3720) == "1 h 2 min"
    assert catalog.clock(3725.9) == "01:02:05"
    assert catalog.plain("a\nb\t c\x7f") == "a b c"
    moment = catalog.local("2026-12-04T15:14:00")
    assert catalog.when(moment.replace(hour=0, minute=5)).endswith("12:05 AM")
    assert catalog.when(moment.replace(hour=12, minute=0)).endswith("12:00 PM")
    assert catalog.terms_of("“Storage,” plan a 7") == ["storage", "plan", "7"]
    assert catalog.escape_like("50%_a\\b") == "%50\\%\\_a\\\\b%"
    assert server.label(None) == "An MCP client" and server.label({"name": "x" * 99}) == "x" * 40
    assert server.label({"name": "codex"}) == "Codex"
    assert server.label({"name": "tool", "title": "My Tool"}) == "My Tool"
    assert server.session_client(server.mint("VS Code")) == "VS Code"
    for value in (None, "", "a1.%%%.x", "b1.QQ.x", "a1.__8.x"):
        assert server.session_client(value) is None
    assert server.parse_uri("aether://recordings/a/b/transcript") is None
    assert server.parse_uri(5) is None


async def test_resources_prompts_and_completion(
    mcp_app: tuple[FastAPI, httpx.AsyncClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, client = mcp_app
    monkeypatch.setattr(catalog, "RESOURCE_PAGE", 2)
    first = (await modern(client, "resources/list")).json()["result"]
    assert [r["name"] for r in first["resources"]] == ["Team sync", "Vendor call"]
    assert first["resources"][0]["uri"] == f"aether://recordings/{'a' * 32}/transcript"
    assert first["resources"][0]["description"].startswith("Transcript · ")
    assert first["nextCursor"] == "2"
    second = (await modern(client, "resources/list", {"cursor": "2"})).json()["result"]
    assert [r["name"] for r in second["resources"]] == ["Long lecture"]
    assert "nextCursor" not in second
    for cursor in ("-1", "x"):
        bad = await modern(client, "resources/list", {"cursor": cursor})
        assert bad.json()["error"]["code"] == -32602
    templates = (await modern(client, "resources/templates/list")).json()["result"]
    assert templates["resourceTemplates"][0]["uriTemplate"] == server.TEMPLATE
    uri = f"aether://recordings/{'b' * 32}/transcript"
    read = (await modern(client, "resources/read", {"uri": uri})).json()["result"]
    content = read["contents"][0]
    assert content["uri"] == uri and content["text"].startswith("# Vendor call")
    assert "Them: Friday works" in content["text"]
    for wrong in ("aether://recordings/zzz/transcript", "file:///etc/hosts"):
        assert (await modern(client, "resources/read", {"uri": wrong})).json()["error"][
            "code"
        ] == -32602
        legacy_missing = await legacy(client, "resources/read", {"uri": wrong})
        assert legacy_missing.json()["error"]["code"] == -32002
    pending = f"aether://recordings/{'c' * 32}/transcript"
    assert (await modern(client, "resources/read", {"uri": pending})).json()["error"][
        "code"
    ] == server.NOT_READY
    prompts = (await modern(client, "prompts/list")).json()["result"]["prompts"]
    assert prompts[0]["name"] == "detailed_notes"
    latest = (await modern(client, "prompts/get", {"name": "detailed_notes"})).json()["result"]
    message = latest["messages"][0]["content"]["text"]
    assert latest["description"] == "Detailed notes from “Team sync”"
    assert message.startswith("Write detailed notes from this recording.")
    assert "<transcript>\nWe reviewed the orchard storage plan." in message
    vendor = await modern(
        client, "prompts/get", {"name": "detailed_notes", "arguments": {"recording": "vendor"}}
    )
    assert "Vendor call" in vendor.json()["result"]["description"]
    synced = await modern(
        client, "prompts/get", {"name": "detailed_notes", "arguments": {"recording": "sync"}}
    )
    assert "Team sync" in synced.json()["result"]["description"]
    lost = await modern(
        client, "prompts/get", {"name": "detailed_notes", "arguments": {"recording": "zebra"}}
    )
    assert lost.json()["error"]["code"] == -32602
    monkeypatch.setattr(catalog, "PROMPT_CHARS", 100)
    clipped = await modern(
        client, "prompts/get", {"name": "detailed_notes", "arguments": {"recording": "lecture"}}
    )
    assert "[The transcript continues" in clipped.json()["result"]["messages"][0]["content"]["text"]
    ref = {"type": "ref/prompt", "name": "detailed_notes"}
    for typed, expected in (
        ("e", ["Team sync", "Vendor call", "Long lecture"]),
        ("t", ["Team sync", "Long lecture"]),
    ):
        done = await modern(
            client,
            "completion/complete",
            {"ref": ref, "argument": {"name": "recording", "value": typed}},
        )
        assert done.json()["result"]["completion"]["values"] == expected
    other = await modern(
        client, "completion/complete", {"ref": {"type": "ref/resource"}, "argument": {}}
    )
    assert other.json()["result"]["completion"]["values"] == []


async def test_turned_off_then_on(mcp_app: tuple[FastAPI, httpx.AsyncClient]) -> None:
    app, client = mcp_app
    assert (await client.get("/api/settings")).json()["mcp.enabled"] is True
    assert (await client.patch("/api/settings", json={"mcp.enabled": "no"})).status_code == 422
    await client.patch("/api/settings", json={"mcp.enabled": False})
    off = await tool(client, "list_recordings")
    assert off["isError"] and "turned off" in text(off)
    assert (await modern(client, "resources/list")).json()["result"]["resources"] == []
    uri = f"aether://recordings/{'a' * 32}/transcript"
    assert (await modern(client, "resources/read", {"uri": uri})).json()["error"][
        "code"
    ] == server.TURNED_OFF
    blocked = await modern(client, "prompts/get", {"name": "detailed_notes"})
    assert blocked.json()["error"]["code"] == server.TURNED_OFF
    ref = {"type": "ref/prompt", "name": "detailed_notes"}
    hidden = await modern(
        client, "completion/complete", {"ref": ref, "argument": {"name": "recording", "value": ""}}
    )
    assert hidden.json()["result"]["completion"]["values"] == []
    assert len((await modern(client, "tools/list")).json()["result"]["tools"]) == 3
    activity = (await client.get("/api/activity")).json()["items"]
    assert {i["status"] for i in activity} == {"refused"}
    await client.patch("/api/settings", json={"mcp.enabled": True})
    assert not (await tool(client, "list_recordings"))["isError"]
    # Agent tool calls and connected-app reads share one timeline and one cursor.
    await app.state.store.execute(
        "INSERT INTO tool_activity(id,created_at,message_id,tool,tier,summary,status)"
        " VALUES ('zz','2030-01-01T00:00:00+00:00',?,'web_search','read','q','done')",
        ("msg-" + "a" * 32,),
    )
    first = (await client.get("/api/activity?limit=2")).json()
    assert first["items"][0]["tool"] == "web_search"
    assert first["items"][0]["chat_title"] == "Weekly planning"
    rest = (await client.get("/api/activity?limit=50&before=" + first["next"])).json()
    seen = [i["id"] for i in first["items"] + rest["items"]]
    assert len(seen) == len(set(seen)) == 5  # Three refusals, one read, one agent call.


async def test_real_transcription_rows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The catalog reads what the (fake) engine actually writes, through the real upload."""
    monkeypatch.setenv("FAKE_TRANSCRIBE_GLOSSARY", str(tmp_path / "none.txt"))
    app = create_app(
        Settings(data_dir=tmp_path, legacy_db=tmp_path / "missing.db", transcribe_home=FAKE)
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost"
        ) as client,
    ):
        await client.patch("/api/settings", json={"transcription.keep_audio": True})
        uploaded = await client.post(
            "/api/attachments", files={"file": ("Synthetic.wav", b"#fake:speakers", "audio/wav")}
        )
        assert uploaded.status_code == 201, uploaded.text
        identifier = uploaded.json()["id"]
        await app.state.transcription.jobs[identifier].task
        listed = text(await tool(client, "list_recordings"))
        assert "Synthetic — " in listed and "1 min" in listed and "16 words" in listed
        read = text(await tool(client, "read_transcript", {"recording_id": identifier}))
        assert "Fake transcript. This recording is not real." in read
        assert "Spell these" not in read  # No glossary file: no spelling line.


# Bridge: a live server on a real socket, as Claude's desktop app would reach it.


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture
def live_server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    monkeypatch.setenv("FAKE_TRANSCRIBE_GLOSSARY", str(tmp_path / "none.txt"))
    app = create_app(
        Settings(data_dir=tmp_path, legacy_db=tmp_path / "missing.db", transcribe_home=FAKE)
    )
    port = free_port()
    instance = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on")
    )
    thread = threading.Thread(target=instance.run, daemon=True)
    thread.start()
    for _ in range(200):
        if instance.started:
            break
        time.sleep(0.05)
    assert instance.started
    with sqlite3.connect(tmp_path / "workbench.db") as db:
        db.execute(
            "INSERT INTO attachments(id,kind,filename,mime_type,bytes,path,created_at)"
            " VALUES ('r1','audio','Bridge test.wav','audio/wav',1,'x','2026-12-04T10:00:00+00:00')"
        )
        db.execute(
            "INSERT INTO transcripts(attachment_id,status,text,raw_text,segments_json,"
            "created_at,updated_at) VALUES ('r1','ready','Über alles: bridged words.',"
            "'Über alles: bridged words.','[]','2026-12-04T10:00:00+00:00',"
            "'2026-12-04T10:00:00+00:00')"
        )
    url = f"http://127.0.0.1:{port}/mcp"
    monkeypatch.setattr(bridge, "URL", url)
    try:
        yield url
    finally:
        instance.should_exit = True
        thread.join(timeout=10)


def test_bridge_forwards_both_eras(live_server: str, monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [
        rpc(
            "initialize",
            {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "claude-ai", "version": "1"},
            },
        ),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        rpc("tools/call", {"name": "read_transcript", "arguments": {"recording_id": "r1"}}, 2),
        {"jsonrpc": "2.0", "id": 77, "result": {}},
        rpc("server/discover", {"_meta": META}, 3),
        rpc(
            "tools/call",
            {"name": "search_transcripts", "arguments": {"query": "über"}, "_meta": META},
            4,
        ),
        rpc("resources/read", {"uri": "aether://recordings/r1/transcript", "_meta": META}, 5),
        rpc("prompts/get", {"name": "Notizen", "_meta": META}, 6),
    ]
    stdin = b"".join(json.dumps(line).encode() + b"\n" for line in lines) + b"\n{oops\n"
    stdout = io.BytesIO()
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(stdin)))
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(stdout))
    bridge.main()
    replies = [json.loads(line) for line in stdout.getvalue().decode().splitlines()]
    assert [reply.get("id") for reply in replies] == [1, 2, 3, 4, 5, 6, None]
    assert replies[0]["result"]["serverInfo"]["name"] == "aether"
    assert "bridged words" in replies[1]["result"]["content"][0]["text"]
    assert replies[2]["result"]["resultType"] == "complete"
    assert "Bridge test" in replies[3]["result"]["content"][0]["text"]
    assert replies[4]["result"]["contents"][0]["text"].endswith("Über alles: bridged words.")
    assert replies[5]["error"]["message"] == "Unknown prompt."  # Base64 Mcp-Name decoded.
    assert replies[6]["error"]["code"] == -32700
    with httpx.Client() as client:
        activity = client.get(live_server.replace("/mcp", "/api/activity")).json()["items"]
    assert {(i["client"], i["tool"]) for i in activity} == {
        ("Claude", "read_transcript"),
        ("VS Code", "search_transcripts"),
        ("VS Code", "read_transcript"),
    }


def test_bridge_reports_trouble(live_server: str, monkeypatch: pytest.MonkeyPatch) -> None:
    assert bridge.header_value("plain-name") == "plain-name"
    assert bridge.header_value(" padded") == "=?base64?IHBhZGRlZA==?="
    assert bridge.header_value("=?base64?x?=").startswith("=?base64?PT9")
    headers = bridge.headers_for(["not", "a", "dict"], "s1")
    assert headers["Mcp-Session-Id"] == "s1" and "Mcp-Method" not in headers
    monkeypatch.setenv("AETHER_MCP_WAIT", "nope")
    assert bridge.wait_seconds() == 15.0
    monkeypatch.setenv("AETHER_MCP_WAIT", "0")
    monkeypatch.setattr(bridge, "URL", live_server.replace("/mcp", "/api/health"))
    reply, _ = bridge.forward(rpc("ping"), None)
    assert reply["error"]["message"] == "Aether refused the request (HTTP 405)."
    monkeypatch.setattr(bridge, "URL", f"http://127.0.0.1:{free_port()}/mcp")
    reply, session = bridge.forward([rpc("ping", ident=1), rpc("ping", ident=2)], None)
    assert [r["id"] for r in reply] == [1, 2] and session is None
    assert reply[0]["error"]["message"] == bridge.DOWN
    assert bridge.forward({"jsonrpc": "2.0", "method": "notifications/x"}, None) == (None, None)
    assert not bridge.is_reply([]) and bridge.is_reply([{"jsonrpc": "2.0"}])


def test_bridge_runs_isolated(live_server: str) -> None:
    """Claude starts the bridge as `python -I bridge.py`, outside the app's package."""
    message = rpc(
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "claude-ai", "version": "1"},
        },
    )
    result = subprocess.run(
        [sys.executable, "-I", str(BRIDGE)],
        input=json.dumps(message).encode() + b"\n",
        capture_output=True,
        env={**os.environ, "AETHER_MCP_URL": live_server},
        timeout=60,
        check=True,
    )
    reply = json.loads(result.stdout)
    assert reply["result"]["protocolVersion"] == "2025-06-18" and result.stderr == b""


# Installer for Claude's desktop app config.


def installer() -> Any:
    import importlib.util

    path = Path(__file__).resolve().parents[2] / "scripts/connect_claude.py"
    spec = importlib.util.spec_from_file_location("connect_claude", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_connect_claude(tmp_path: Path) -> None:
    module = installer()
    base = tmp_path / "server"
    (base / ".venv/bin").mkdir(parents=True)
    (base / ".venv/bin/python").write_text("")
    (base / "app/mcp").mkdir(parents=True)
    (base / "app/mcp/bridge.py").write_text("")
    config = tmp_path / "Claude/claude_desktop_config.json"
    with pytest.raises(SystemExit, match="doesn't seem to be set up"):
        module.connect(config, base, False)
    config.parent.mkdir()
    assert module.connect(config, base, True).startswith("Claude wasn't connected")
    assert module.connect(config, base, False).startswith("Connected.")
    value = json.loads(config.read_text())
    assert value["mcpServers"]["aether"]["args"][0] == "-I"
    config.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "keep": 1}))
    config.chmod(0o600)
    module.connect(config, base, False)
    value = json.loads(config.read_text())
    assert value["keep"] == 1 and set(value["mcpServers"]) == {"other", "aether"}
    assert (config.stat().st_mode & 0o777) == 0o600
    backup = json.loads(config.with_name(config.name + ".before-aether").read_text())
    assert set(backup["mcpServers"]) == {"other"}
    assert module.connect(config, base, False) == "Claude is already connected to Aether."
    assert module.connect(config, base, True).startswith("Disconnected.")
    assert set(json.loads(config.read_text())["mcpServers"]) == {"other"}
    config.write_text("{not json")
    with pytest.raises(SystemExit, match="isn't valid JSON"):
        module.connect(config, base, False)
    assert config.read_text() == "{not json"
    config.write_text('{"mcpServers": []}')
    with pytest.raises(SystemExit, match="unexpected shape"):
        module.connect(config, base, False)
    config.write_text("{}")
    (base / "app/mcp/bridge.py").unlink()
    with pytest.raises(SystemExit, match="Run make deploy first"):
        module.connect(config, base, False)
    module.main(["--config", str(config), "--base", str(base), "--remove"])
    if sys.platform != "darwin":
        with pytest.raises(SystemExit, match="on the Mac"):
            module.main([])
