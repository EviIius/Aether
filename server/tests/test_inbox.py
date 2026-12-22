"""Waiting for you: memory suggestions, form values to review and unread meeting notes, in one
list on Home, with a count on the app icon and buttons on notifications where they show."""

import asyncio
import json
import sqlite3
from pathlib import Path

import httpx
from fastapi import FastAPI

from app import inbox, memory
from app.db.connections import now, uid
from app.db.core import MIGRATIONS
from tests.test_chat import chat_app, finish, start  # noqa: F401
from tests.test_push import Sent, device, sent  # noqa: F401


async def form_draft(app: FastAPI, chat_id: str, message_id: str, values: int = 2) -> str:
    """An invented form attached in a chat, with values the model drafted."""
    store, attachment, draft, stamp = app.state.store, uid(), uid(), now()
    fields = [
        {
            "number": n,
            "name": f"f{n}",
            "label": f"Box {n}",
            "kind": "text",
            "page": 1,
            "value": str(n),
            "source": "W-2",
        }
        for n in range(1, values + 1)
    ]
    await store.batch(
        [
            (
                "INSERT INTO attachments(id,kind,filename,mime_type,bytes,path,created_at) "
                "VALUES (?,'text','Invented 1040.pdf','application/pdf',10,'x',?)",
                (attachment, stamp),
            ),
            (
                "INSERT INTO form_drafts(id,attachment_id,chat_id,message_id,values_json,status,"
                "created_at,updated_at) VALUES (?,?,?,?,?,'pending',?,?)",
                (draft, attachment, chat_id, message_id, json.dumps(fields), stamp, stamp),
            ),
        ]
    )
    return draft


async def meeting_notes(
    app: FastAPI, chat_id: str | None, status: str = "ready", detail: str | None = None
) -> str:
    store, attachment, stamp = app.state.store, uid(), now()
    await store.batch(
        [
            (
                "INSERT INTO attachments(id,kind,filename,mime_type,bytes,path,created_at) "
                "VALUES (?,'audio','Weekly sync.m4a','audio/mp4',10,'x',?)",
                (attachment, stamp),
            ),
            (
                "INSERT INTO meeting_notes(attachment_id,chat_id,status,detail,created_at,"
                "updated_at) VALUES (?,?,?,?,?,?)",
                (attachment, chat_id, status, detail, stamp, stamp),
            ),
        ]
    )
    return attachment


async def test_everything_waiting_is_listed_newest_first_and_leaves_when_handled(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    assert (await client.get("/api/inbox")).json() == {"items": [], "count": 0}
    run = await finish(app, await start(client, "Hello"))
    chat, message = run.message.chat_id, run.message.id
    title = (await client.get("/api/chats/" + chat)).json()["chat"]["title"]
    fact = await memory.suggest(app.state.store, "Prefers metric units", chat, message)
    await memory.add(app.state.store, "Keeps three synthetic beehives")  # Saved: not waiting.
    draft = await form_draft(app, chat, message, values=3)
    ready = await meeting_notes(app, chat)
    failed = await meeting_notes(app, None, "failed", "Notes need a model that runs on this Mac.")
    await meeting_notes(app, None, "skipped")
    await meeting_notes(app, None, "running")

    inbox = (await client.get("/api/inbox")).json()
    assert inbox["count"] == 4
    items = {item["kind"] + ":" + item["id"]: item for item in inbox["items"]}
    assert list(items) == [
        f"notes:{failed}",
        f"notes:{ready}",
        f"form:{draft}",
        f"memory:{fact.id}",
    ]
    assert items[f"memory:{fact.id}"] | {"created_at": ""} == {
        "kind": "memory",
        "id": fact.id,
        "text": "Prefers metric units",
        "chat_id": chat,
        "chat_title": title,
        "message_id": message,
        "values": 0,
        "failed": None,
        "now": None,
        "created_at": "",
    }
    assert items[f"form:{draft}"]["text"] == "Invented 1040.pdf"
    assert items[f"form:{draft}"]["values"] == 3
    assert items[f"notes:{ready}"]["text"] == "Weekly sync"  # The title, not the file name.
    assert items[f"notes:{ready}"]["failed"] is None
    assert items[f"notes:{failed}"]["failed"] == "Notes need a model that runs on this Mac."

    # Handled anywhere, gone from the list.
    await client.post(f"/api/memory/{fact.id}/save")
    await client.post(f"/api/forms/drafts/{draft}/dismiss")
    assert (await client.post(f"/api/notes/{ready}/seen")).status_code == 204
    assert (await client.post(f"/api/notes/{failed}/seen")).status_code == 204
    assert (await client.post(f"/api/notes/{failed}/seen")).status_code == 204  # Idempotent.
    assert (await client.post("/api/notes/missing/seen")).status_code == 404
    assert (await client.get("/api/inbox")).json() == {"items": [], "count": 0}
    seen = {n["attachment_id"]: n["seen_at"] for n in (await client.get("/api/notes")).json()}
    assert seen[ready] and seen[failed]


async def test_the_list_is_capped_but_the_count_is_not(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    run = await finish(app, await start(client, "Hello"))
    for n in range(4):
        await memory.suggest(
            app.state.store, f"Synthetic fact number {n}", run.message.chat_id, run.message.id
        )
    capped = await inbox.waiting(app.state.store, limit=2)
    assert len(capped.items) == 2 and capped.count == 4


async def test_notifications_carry_the_waiting_count_unless_turned_off(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    sent: Sent,  # noqa: F811
) -> None:
    app, client, _ = chat_app
    await device(client)
    run = await finish(app, await start(client, "Hello"))
    await memory.suggest(
        app.state.store, "Prefers metric units", run.message.chat_id, run.message.id
    )
    await client.post("/api/push/test", json={})
    assert json.loads(sent.calls[-1]["data"])["badge"] == 1
    assert (await client.patch("/api/settings", json={"push.badge": False})).status_code == 200
    await client.post("/api/push/test", json={})
    assert "badge" not in json.loads(sent.calls[-1]["data"])
    refused = await client.patch("/api/settings", json={"push.badge": "yes"})
    assert refused.status_code == 422


async def test_an_answer_that_drafted_form_values_asks_for_review(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    sent: Sent,  # noqa: F811
) -> None:
    app, client, _ = chat_app
    await device(client)
    run = await finish(app, await start(client, "Fill my invented form"))
    message = run.message
    await form_draft(app, message.chat_id, message.id, values=12)
    await app.state.push.answer_finished(message, 60.0)
    data = json.loads(sent.calls[-1]["data"])
    assert data["title"] == "Ready for your review"
    assert data["body"] == "Invented 1040.pdf · 12 values"
    assert data["url"] == f"/c/{message.chat_id}#m-{message.id}"
    assert "actions" not in data  # Values are reviewed on the card, never from a button.
    await form_draft(app, message.chat_id, message.id, values=1)
    await app.state.push.answer_finished(message, 60.0)
    data = json.loads(sent.calls[-1]["data"])
    assert data["body"] == "Invented 1040.pdf and 1 more · 13 values"


async def test_a_routine_that_suggests_a_memory_asks_on_the_phone(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    sent: Sent,  # noqa: F811
) -> None:
    app, client, _ = chat_app
    await device(client)
    run = await finish(app, await start(client, "Every morning: remember the tide times"))
    message = run.message
    fact = await memory.suggest(
        app.state.store, "Checks synthetic tide times", message.chat_id, message.id
    )
    await app.state.push.answer_finished(message, 1.0, routine="r1")
    routine, suggestion = (json.loads(call["data"]) for call in sent.calls[-2:])
    assert routine["tag"] == "routine-r1" and "actions" not in routine
    assert suggestion == {
        "title": "Save to your memory?",
        "body": "Checks synthetic tide times",
        "url": "/",
        "tag": f"memory-{fact.id}",
        "actions": [
            {"action": "save", "title": "Save"},
            {"action": "dismiss", "title": "Don't save"},
        ],
        "calls": {
            "save": {"method": "POST", "path": f"/api/memory/{fact.id}/save"},
            "dismiss": {"method": "DELETE", "path": f"/api/memory/{fact.id}"},
        },
        "badge": 1,
    }
    # The calls a button makes are the same ones the app makes.
    assert (await client.post(suggestion["calls"]["save"]["path"])).status_code == 200
    assert (await client.get("/api/inbox")).json()["count"] == 0

    # Routine notifications turned off: no memory question either.
    await client.patch("/api/settings", json={"push.routines": False})
    before = len(sent.calls)
    await memory.suggest(app.state.store, "Another synthetic fact", message.chat_id, message.id)
    await app.state.push.answer_finished(message, 1.0, routine="r1")
    await asyncio.sleep(0)
    assert len(sent.calls) == before


async def test_old_notes_are_not_waiting_after_the_upgrade(tmp_path: Path) -> None:
    """Migration 024 marks notes written before the inbox as already seen."""
    db = sqlite3.connect(tmp_path / "x.db")
    db.execute("PRAGMA foreign_keys=OFF")
    for path in sorted(MIGRATIONS.glob("*.sql")):
        if path.name.startswith("024"):
            db.executemany(
                "INSERT INTO meeting_notes(attachment_id,status,created_at,updated_at) "
                "VALUES (?,?,'t','2026-12-06T10:00:00Z')",
                [("a", "ready"), ("b", "failed"), ("c", "skipped"), ("d", "running")],
            )
        db.executescript(path.read_text())
    rows = dict(db.execute("SELECT attachment_id,seen_at FROM meeting_notes").fetchall())
    assert rows == {"a": "2026-12-06T10:00:00Z", "b": "2026-12-06T10:00:00Z", "c": None, "d": None}
