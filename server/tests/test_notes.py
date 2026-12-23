"""Meeting notes: a ready transcript becomes a notes chat, read-only, local, pushed."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app import notes
from app.db.connections import now
from app.office import intent
from tests.test_chat import chat_app, finish  # noqa: F401

TEXT = (
    "Avery: Let's ship the invented widget on Friday.\n"
    "Blake: Agreed. I'll write the release note by Thursday."
)


async def recording(
    app: FastAPI, identifier: str, *, text: str = TEXT, age: float = 60, cleanup: str | None = None
) -> None:
    """An invented recording whose transcript finished `age` seconds ago."""
    moment = (datetime.now(UTC) - timedelta(seconds=age)).isoformat()
    await app.state.store.batch(
        [
            (
                "INSERT INTO attachments(id,kind,filename,mime_type,bytes,path,created_at) "
                "VALUES (?,'audio',?,'audio/mp4',10,'x',?)",
                (identifier, f"2026-12-06 15.04 {identifier}.m4a", moment),
            ),
            (
                "INSERT INTO transcripts(attachment_id,status,channels,duration_seconds,text,"
                "raw_text,segments_json,meta_json,cleanup_status,created_at,updated_at) "
                "VALUES (?,'ready','mix',2520,?,?,'[]','{}',?,?,?)",
                (identifier, text, text, cleanup, moment, moment),
            ),
        ]
    )


async def use_fake_chat(client: httpx.AsyncClient) -> str:
    connection = (await client.get("/api/connections")).json()[0]["id"]
    await client.patch(
        "/api/settings",
        json={
            "default_connection_id": connection,
            "default_model_id": "fake-chat",
            "new_chat_model": "fixed",
            "auto_title": False,
        },
    )
    return str(connection)


async def wait_for(app: FastAPI, attachment_id: str) -> dict[str, Any]:
    row = await app.state.store.one(
        "SELECT * FROM meeting_notes WHERE attachment_id=?", (attachment_id,)
    )
    assert row, "no notes row"
    if row["status"] == "running":
        for task in list(app.state.notes.watchers):
            await task
        row = await app.state.store.one(
            "SELECT * FROM meeting_notes WHERE attachment_id=?", (attachment_id,)
        )
    return dict(row)


async def test_turning_notes_on_skips_the_archive_and_notes_new_recordings(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, runtime = chat_app
    await use_fake_chat(client)
    pushed: list[tuple[Any, ...]] = []

    async def finished(
        message: Any, seconds: float, routine: Any = None, notes: Any = None, *_: Any
    ) -> None:
        pushed.append((message.status, routine, notes))

    monkeypatch.setattr(app.state.push, "answer_finished", finished)
    await recording(app, "old")
    assert (await client.patch("/api/settings", json={"notes.auto": True})).status_code == 200
    skipped = await wait_for(app, "old")
    assert (skipped["status"], skipped["detail"]) == ("skipped", notes.BEFORE)

    await recording(app, "fresh", age=1)  # Too fresh: it may be about to be cleaned up.
    await recording(app, "cleaning", cleanup="running")  # Waits for its cleanup.
    await recording(app, "meeting")
    assert await app.state.notes.tick() is True
    assert await app.state.notes.tick() is False  # Nothing else is ready yet.
    row = await wait_for(app, "meeting")
    assert row["status"] == "ready" and row["detail"] is None

    # The notes, their chat and their file have one name, with the day of the recording.
    chat = (await client.get(f"/api/chats/{row['chat_id']}")).json()
    name = "Meeting_Notes_2026-12-06"  # The scripted reply has no title of its own.
    assert chat["chat"]["title"] == name
    assert chat["chat"]["web_enabled"] is False
    folder = await app.state.store.one(
        "SELECT name FROM folders WHERE id=?", (chat["chat"]["folder_id"],)
    )
    assert folder and folder["name"] == "Meeting notes"
    user, answer = chat["messages"]
    assert user["transcript_of"] == "meeting"
    assert user["recording"]["filename"] == "2026-12-06 15.04 meeting.m4a"
    assert user["content"].startswith(
        "Write detailed notes from the recording “2026-12-06 15.04 meeting”"
    )
    assert answer["status"] == "complete" and answer["id"] == row["message_id"]
    assert answer["document"] == {"name": name, "notes": True} and answer["files"] == ["docx"]

    asked = [body["messages"] for body in runtime.state.captures if "messages" in body]
    sent = asked[-1]
    assert (
        '<transcript name="2026-12-06 15.04 meeting.m4a" duration="0:42:00">' in sent[-1]["content"]
    )
    assert "I'll write the release note by Thursday." in sent[-1]["content"]
    # The notes follow Jake's layout, which comes with the request.
    when = "Sunday, December 6, 2026, starting at 3:04 PM, 42 minutes long"
    size = len(sent[-1]["content"].split())
    assert sent[0]["content"].endswith(intent.notes_line(size, when))
    assert pushed == [("complete", None, "meeting")]
    listed = (await client.get("/api/notes")).json()
    assert [(n["filename"], n["name"], n["status"]) for n in listed] == [
        ("2026-12-06 15.04 meeting.m4a", name, "ready")
    ]
    waiting = (await client.get("/api/inbox")).json()["items"]
    assert [item["text"] for item in waiting if item["kind"] == "notes"] == [name]

    # A follow-up in the notes chat still reads the transcript, and never searches the web.
    follow = await client.post(
        f"/api/chats/{row['chat_id']}/messages",
        json={"content": "Who owns the release note?", "parent_id": answer["id"], "web": True},
    )
    run = await finish(app, follow.json())
    assert run.message.web and run.message.web.status == "skipped"
    assert "<transcript" in json.dumps(runtime.state.captures[-1]["messages"])


async def test_notes_are_written_when_asked_for_on_the_meetings_page(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    await use_fake_chat(client)
    await recording(app, "asked")  # Writing them by itself is off.
    asked = await client.post("/api/meetings/asked/notes")
    assert asked.status_code == 202, asked.text
    row = await wait_for(app, "asked")
    assert row["status"] == "ready"
    whole = (await client.get("/api/meetings/asked")).json()
    assert whole["written"] and not whole["writing"]
    assert whole["notes"]["message_id"] == row["message_id"]
    # Again: a new set in a chat of its own, and that's the one shown.
    assert (await client.post("/api/meetings/asked/notes")).status_code == 202
    again = await wait_for(app, "asked")
    assert again["chat_id"] != row["chat_id"]
    whole = (await client.get("/api/meetings/asked")).json()
    assert whole["notes"]["chat_id"] == again["chat_id"]
    assert (await client.get(f"/api/chats/{row['chat_id']}")).status_code == 200
    gone = await client.post("/api/meetings/nope/notes")
    assert (gone.status_code, gone.json()["error"]["code"]) == (409, "transcript_not_ready")


async def test_notes_need_speech_and_a_model_on_this_mac(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    connection = await use_fake_chat(client)
    await recording(app, "silent", text="")
    made = await app.state.notes.make("silent")
    assert (made.status, made.detail) == ("failed", "No speech was transcribed.")

    await app.state.store.execute(
        "UPDATE connections SET base_url='https://models.example.com' WHERE id=?", (connection,)
    )
    await recording(app, "remote")
    made = await app.state.notes.make("remote")
    assert (made.status, made.detail) == ("failed", "Notes need a model that runs on this Mac.")
    assert made.chat_id is None


async def test_a_restart_marks_running_notes_interrupted(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, _, _ = chat_app
    await recording(app, "cut")
    date = now()
    await app.state.store.execute(
        "INSERT INTO meeting_notes(attachment_id,status,created_at,updated_at) "
        "VALUES ('cut','running',?,?)",
        (date, date),
    )
    await app.state.notes.close()
    await app.state.notes.start()
    row = await wait_for(app, "cut")
    assert (row["status"], row["detail"]) == ("failed", "Interrupted because Aether restarted.")


async def test_a_message_can_carry_only_a_ready_recording(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    await use_fake_chat(client)
    chat = (await client.post("/api/chats", json={})).json()
    missing = await client.post(
        f"/api/chats/{chat['id']}/messages", json={"content": "Notes?", "transcript_of": "nope"}
    )
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "transcript_not_ready"
