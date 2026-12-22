import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app import push as push_module
from app.routines import Routines, next_run
from app.schemas import RoutineSchedule
from tests.test_chat import chat_app, finish  # noqa: F401
from tests.test_push import Sent, device, sent  # noqa: F401

EVERY_DAY = [0, 1, 2, 3, 4, 5, 6]


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


def test_next_run_follows_weekdays_local_time_and_daylight_saving() -> None:
    weekdays = RoutineSchedule(days=[0, 1, 2, 3, 4], time="07:00", tz="America/New_York")
    # Friday 8:00 in New York: the next weekday run is Monday at 7:00.
    assert next_run(weekdays, at("2026-12-04T08:00:00-05:00")) == at("2026-12-07T07:00:00-05:00")
    # Exactly at a run time: that one is done, so the next is tomorrow's.
    assert next_run(weekdays, at("2026-12-07T07:00:00-05:00")) == at("2026-12-08T07:00:00-05:00")
    # Clocks go forward on 8 March 2026: 7:00 local is 11:00 UTC from then on, not 12:00.
    daily = RoutineSchedule(days=EVERY_DAY, time="07:00", tz="America/New_York")
    assert next_run(daily, at("2026-03-07T08:00:00-05:00")) == at("2026-03-08T11:00:00+00:00")
    sunday = RoutineSchedule(days=[6], time="21:30", tz="Asia/Tokyo")
    assert next_run(sunday, at("2026-12-07T00:00:00+00:00")) == at("2026-12-13T21:30:00+09:00")


class Clock:
    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
async def routines(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient, Clock]]:
    """The scheduler without its background loop, on a clock the test moves."""
    app, client, _ = chat_app
    service: Routines = app.state.routines
    if service.task:
        service.task.cancel()
        await asyncio.gather(service.task, return_exceptions=True)
    clock = Clock()
    service.clock = clock
    yield app, client, clock


async def new_chat(client: httpx.AsyncClient, web: bool = False) -> str:
    conn = (await client.get("/api/connections")).json()[0]["id"]
    chat = await client.post(
        "/api/chats", json={"connection_id": conn, "model_id": "fake-chat", "web_enabled": web}
    )
    return str(chat.json()["id"])


def routine_body(prompt: str = "Brief me on today's synthetic weather.") -> dict[str, Any]:
    return {"prompt": prompt, "schedule": {"days": EVERY_DAY, "time": "07:00", "tz": "UTC"}}


async def settle(app: FastAPI) -> None:
    for run in list(app.state.runs.runs.values()):
        if run.task:
            await asyncio.gather(run.task, return_exceptions=True)
    await asyncio.gather(*app.state.routines.watchers, return_exceptions=True)
    await asyncio.gather(*app.state.push.tasks, return_exceptions=True)


async def test_a_chat_becomes_a_routine_and_can_be_paused_edited_and_removed(
    routines: tuple[FastAPI, httpx.AsyncClient, Clock],
) -> None:
    app, client, clock = routines
    chat = await new_chat(client)
    saved = await client.put(f"/api/chats/{chat}/routine", json=routine_body())
    assert saved.status_code == 200
    routine = saved.json()
    due = at(routine["next_run_at"])
    assert due > clock.now and due - clock.now <= timedelta(days=1)
    assert (due.hour, due.minute) == (7, 0)
    assert [r["id"] for r in (await client.get("/api/routines")).json()] == [routine["id"]]

    paused = await client.patch(f"/api/routines/{routine['id']}", json={"enabled": False})
    assert paused.json()["enabled"] is False and paused.json()["next_run_at"] is None
    weekly = {"days": [2], "time": "18:45", "tz": "Europe/Paris"}
    edited = await client.patch(
        f"/api/routines/{routine['id']}", json={"enabled": True, "schedule": weekly}
    )
    assert edited.json()["schedule"] == {**weekly, "date": None, "every": None}
    assert at(edited.json()["next_run_at"]).weekday() == 2

    # A chat has one routine: saving again replaces it.
    again = await client.put(f"/api/chats/{chat}/routine", json=routine_body("Other prompt"))
    assert again.json()["id"] == routine["id"] and again.json()["prompt"] == "Other prompt"

    bad = dict(routine_body(), schedule={"days": [7], "time": "25:00", "tz": "Nowhere/Here"})
    assert (await client.put(f"/api/chats/{chat}/routine", json=bad)).status_code == 422
    assert (await client.put("/api/chats/missing/routine", json=routine_body())).status_code == 404
    assert (await client.delete(f"/api/routines/{routine['id']}")).status_code == 204
    assert (await client.get("/api/routines")).json() == []

    # Deleting the chat deletes its routine.
    await client.put(f"/api/chats/{chat}/routine", json=routine_body())
    assert (await client.delete(f"/api/chats/{chat}")).status_code == 204
    assert (await client.get("/api/routines")).json() == []


async def test_a_due_routine_adds_a_turn_to_its_thread_and_moves_on(
    routines: tuple[FastAPI, httpx.AsyncClient, Clock],
) -> None:
    app, client, clock = routines
    chat = await new_chat(client)
    routine = (await client.put(f"/api/chats/{chat}/routine", json=routine_body())).json()
    due = at(routine["next_run_at"])

    clock.now = due - timedelta(seconds=5)
    await app.state.routines.tick()
    assert (await client.get(f"/api/chats/{chat}")).json()["messages"] == []  # Not yet.

    clock.now = due + timedelta(seconds=2)
    await app.state.routines.tick()
    await settle(app)
    messages = (await client.get(f"/api/chats/{chat}")).json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[0]["content"] == "Brief me on today's synthetic weather."
    assert messages[1]["status"] == "complete"
    state = (await client.get("/api/routines")).json()[0]
    assert state["last_status"] == "complete"
    assert state["run_message_ids"] == [messages[0]["id"]]
    assert at(state["next_run_at"]) == due + timedelta(days=1)

    # The next run continues the same thread.
    clock.now = due + timedelta(days=1, seconds=1)
    await app.state.routines.tick()
    await settle(app)
    messages = (await client.get(f"/api/chats/{chat}")).json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"] * 2
    assert messages[2]["parent_id"] == messages[1]["id"]
    assert len((await client.get("/api/routines")).json()[0]["run_message_ids"]) == 2


async def test_missed_runs_are_skipped_and_busy_chats_wait_for_the_next_one(
    routines: tuple[FastAPI, httpx.AsyncClient, Clock],
) -> None:
    app, client, clock = routines
    chat = await new_chat(client)
    routine = (await client.put(f"/api/chats/{chat}/routine", json=routine_body())).json()
    due = at(routine["next_run_at"])

    # Aether was off for three days: one skip, no burst of catch-up runs.
    clock.now = due + timedelta(days=3, hours=2)
    await app.state.routines.tick()
    await settle(app)
    assert (await client.get(f"/api/chats/{chat}")).json()["messages"] == []
    state = (await client.get("/api/routines")).json()[0]
    assert state["last_status"] == "skipped" and at(state["next_run_at"]) > clock.now
    runs = await app.state.store.rows("SELECT status,detail FROM routine_runs")
    assert [(r["status"], r["detail"]) for r in runs] == [
        ("skipped", "Aether wasn't running then.")
    ]

    # The chat is still answering at run time: skipped, not queued behind it.
    response = await client.post(
        f"/api/chats/{chat}/messages", json={"content": "#stall:2 keep going", "parent_id": None}
    )
    assert response.status_code == 202
    clock.now = at(state["next_run_at"]) + timedelta(seconds=1)
    await app.state.routines.tick()
    rows = await app.state.store.rows(
        "SELECT status,detail FROM routine_runs ORDER BY started_at DESC LIMIT 1"
    )
    assert (rows[0]["status"], rows[0]["detail"]) == ("skipped", "The chat was still answering.")
    await settle(app)


async def test_run_now_and_a_phone_notification_for_every_routine_run(
    routines: tuple[FastAPI, httpx.AsyncClient, Clock],
    sent: Sent,  # noqa: F811
) -> None:
    app, client, clock = routines
    await device(client)
    chat = await new_chat(client)
    routine = (await client.put(f"/api/chats/{chat}/routine", json=routine_body())).json()
    response = await client.post(f"/api/routines/{routine['id']}/run")
    assert response.status_code == 202
    await settle(app)
    # Quick as it was, a routine run always notifies: that's the point of a routine.
    data = json.loads(sent.calls[-1]["data"])
    chat_title = (await client.get(f"/api/chats/{chat}")).json()["chat"]["title"]
    assert data["title"] == chat_title and data["url"] == f"/c/{chat}"
    assert data["body"] and "#" not in data["body"]
    # Run now leaves the schedule alone.
    state = (await client.get("/api/routines")).json()[0]
    assert state["next_run_at"] == routine["next_run_at"]
    assert state["last_status"] == "complete"

    await client.patch("/api/settings", json={"push.routines": False})
    await client.post(f"/api/routines/{routine['id']}/run")
    await settle(app)
    assert len(sent.calls) == 1
    assert (await client.post("/api/routines/missing/run")).status_code == 404


def test_notification_previews_are_plain_text() -> None:
    text = "**Today:** sunny [1], see [the forecast](https://example.org) and `code`.\n\n# Next"
    assert push_module.preview(text) == "Today: sunny, see the forecast and code. Next"
    assert push_module.preview("word " * 100).endswith("…")
    assert len(push_module.preview("word " * 100)) == 160


async def test_runs_interrupted_by_a_restart_are_marked(
    routines: tuple[FastAPI, httpx.AsyncClient, Clock],
) -> None:
    app, client, _ = routines
    chat = await new_chat(client)
    routine = (await client.put(f"/api/chats/{chat}/routine", json=routine_body())).json()
    await app.state.store.execute(
        "INSERT INTO routine_runs(id,routine_id,started_at,status) "
        "VALUES ('r1',?,'2026-12-05T07:00:00+00:00','running')",
        (routine["id"],),
    )
    await app.state.routines.start()
    row = await app.state.store.one("SELECT status,detail FROM routine_runs WHERE id='r1'")
    assert row and row["status"] == "error" and "restarted" in str(row["detail"])
    await app.state.routines.close()


async def test_routines_search_the_web_unless_told_not_to(
    routines: tuple[FastAPI, httpx.AsyncClient, Clock],
) -> None:
    """A news routine made in a chat that began without web search still searches."""
    app, client, _ = routines
    chat = await new_chat(client, web=False)
    routine = (await client.put(f"/api/chats/{chat}/routine", json=routine_body())).json()
    assert routine["web"] is True
    await client.post(f"/api/routines/{routine['id']}/run")
    await settle(app)
    assert (await client.get(f"/api/chats/{chat}")).json()["chat"]["web_enabled"] is True

    # Switched off for the routine: its runs don't search, even if the chat had it on.
    off = await client.patch(f"/api/routines/{routine['id']}", json={"web": False})
    assert off.json()["web"] is False
    await client.post(f"/api/routines/{routine['id']}/run")
    await settle(app)
    assert (await client.get(f"/api/chats/{chat}")).json()["chat"]["web_enabled"] is False


async def test_a_routine_can_file_each_result_into_the_library(
    routines: tuple[FastAPI, httpx.AsyncClient, Clock],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, _ = routines
    chat = await new_chat(client)
    collection = (
        await client.post("/api/library/collections", json={"name": "Daily briefs"})
    ).json()
    body = {**routine_body(), "library": True, "collection_id": collection["id"]}
    routine = (await client.put(f"/api/chats/{chat}/routine", json=body)).json()
    assert (routine["library"], routine["collection_id"]) == (True, collection["id"])
    await client.post(f"/api/routines/{routine['id']}/run")
    await settle(app)
    rows = await app.state.store.rows("SELECT filename, collection_id FROM library_documents")
    assert len(rows) == 1 and rows[0]["collection_id"] == collection["id"]
    assert rows[0]["filename"].endswith(".md")

    # Null files unfiled; leaving it out of a change keeps it; off stops filing.
    unfiled = await client.patch(f"/api/routines/{routine['id']}", json={"collection_id": None})
    assert unfiled.json()["collection_id"] is None and unfiled.json()["library"] is True
    kept = await client.patch(f"/api/routines/{routine['id']}", json={"web": False})
    assert kept.json()["library"] is True
    off = await client.patch(f"/api/routines/{routine['id']}", json={"library": False})
    assert off.json()["library"] is False
    from app.api import library as library_api

    filed: list[str] = []

    async def spy(app: FastAPI, body: Any) -> None:
        filed.append(body.message_id)

    monkeypatch.setattr(library_api, "keep", spy)
    await client.post(f"/api/routines/{routine['id']}/run")
    await settle(app)
    assert filed == []  # Not filed once it's off.
    missing = await client.patch(
        f"/api/routines/{routine['id']}", json={"library": True, "collection_id": "missing"}
    )
    assert missing.status_code == 404


async def test_a_task_made_on_its_page_gets_a_chat_and_a_history(
    routines: tuple[FastAPI, httpx.AsyncClient, Clock],
) -> None:
    app, client, clock = routines
    conn = (await client.get("/api/connections")).json()[0]["id"]
    await client.patch(
        "/api/settings", json={"default_connection_id": conn, "default_model_id": "fake-chat"}
    )
    made = await client.post("/api/routines", json={**routine_body(), "title": "Tide check"})
    assert made.status_code == 201
    routine = made.json()
    assert (routine["chat_title"], routine["kind"], routine["runs"]) == ("Tide check", "chat", [])
    detail = (await client.get("/api/chats/" + routine["chat_id"])).json()
    assert detail["messages"] == [] and detail["chat"]["model_id"] == "fake-chat"

    clock.now = at(routine["next_run_at"]) + timedelta(seconds=1)
    await app.state.routines.tick()
    await settle(app)
    state = (await client.get("/api/routines")).json()[0]
    run = state["runs"][0]
    assert run["status"] == "complete" and run["finished_at"] >= run["started_at"]
    assert run["scheduled_for"] == routine["next_run_at"]
    messages = (await client.get("/api/chats/" + routine["chat_id"])).json()["messages"]
    assert run["message_id"] == messages[1]["id"]
    # Without a name of its own, the task is called by its first words.
    plain = (await client.post("/api/routines", json=routine_body("Watch the tides. " * 9))).json()
    assert plain["chat_title"].startswith("Watch the tides.") and len(plain["chat_title"]) <= 60


async def test_a_one_time_task_runs_once_even_when_late_and_then_rests(
    routines: tuple[FastAPI, httpx.AsyncClient, Clock],
) -> None:
    app, client, clock = routines
    chat = await new_chat(client)
    tomorrow = (clock.now + timedelta(days=1)).date()
    once = {"days": [0], "time": "03:00", "tz": "UTC", "date": tomorrow.isoformat()}
    body = {**routine_body("Compare the tides"), "schedule": once}
    routine = (await client.put(f"/api/chats/{chat}/routine", json=body)).json()
    assert routine["schedule"]["days"] == [tomorrow.weekday()]  # Whatever the client sent.
    due = at(routine["next_run_at"])
    assert due.date() == tomorrow and due.hour == 3

    clock.now = due + timedelta(hours=4)  # Aether was off at three.
    await app.state.routines.tick()
    await settle(app)
    state = (await client.get("/api/routines")).json()[0]
    assert state["last_status"] == "complete"
    assert state["enabled"] is False and state["next_run_at"] is None
    await app.state.routines.tick()
    assert len((await client.get("/api/routines")).json()[0]["runs"]) == 1

    past = {**once, "date": "2026-01-02"}
    refused = await client.patch(f"/api/routines/{routine['id']}", json={"schedule": past})
    assert refused.status_code == 200  # It's resting: nothing would run.
    refused = await client.patch(f"/api/routines/{routine['id']}", json={"enabled": True})
    assert refused.status_code == 422 and "already passed" in refused.json()["error"]["message"]
    bad = {**body, "schedule": {**once, "date": "2026-02-31"}}
    assert (await client.put(f"/api/chats/{chat}/routine", json=bad)).status_code == 422


async def test_a_failed_run_is_tried_once_more_and_no_further(
    routines: tuple[FastAPI, httpx.AsyncClient, Clock],
    sent: Sent,  # noqa: F811
) -> None:
    app, client, clock = routines
    await device(client)
    chat = await new_chat(client)
    routine = (
        await client.put(f"/api/chats/{chat}/routine", json=routine_body("#error:500"))
    ).json()
    due = at(routine["next_run_at"])
    clock.now = due + timedelta(seconds=1)
    await app.state.routines.tick()
    await settle(app)
    state = (await client.get("/api/routines")).json()[0]
    assert state["last_status"] == "error" and state["retrying"]
    assert at(state["next_run_at"]) == clock.now + timedelta(minutes=10)
    assert sent.calls == []

    clock.now += timedelta(minutes=10, seconds=1)
    await app.state.routines.tick()
    await settle(app)
    state = (await client.get("/api/routines")).json()[0]
    assert [r["status"] for r in state["runs"]] == ["error", "error"] and not state["retrying"]
    assert at(state["next_run_at"]) == due + timedelta(days=1)
    assert "This run failed" in json.loads(sent.calls[-1]["data"])["body"]

    # Run now fails in front of you: nothing is scheduled behind your back.
    await client.post(f"/api/routines/{routine['id']}/run")
    await settle(app)
    assert not (await client.get("/api/routines")).json()[0]["retrying"]
    # Changing a task that waits for its second try starts it afresh.
    clock.now = due + timedelta(days=1, seconds=1)
    await app.state.routines.tick()
    await settle(app)
    assert (await client.get("/api/routines")).json()[0]["retrying"]
    await client.patch(f"/api/routines/{routine['id']}", json={"prompt": "Try this instead"})
    state = (await client.get("/api/routines")).json()[0]
    assert not state["retrying"] and at(state["next_run_at"]) == due + timedelta(days=2)


async def test_a_task_goes_on_when_its_model_was_deleted(
    routines: tuple[FastAPI, httpx.AsyncClient, Clock],
) -> None:
    app, client, _ = routines
    chat = await new_chat(client)
    routine = (await client.put(f"/api/chats/{chat}/routine", json=routine_body())).json()
    await app.state.store.execute("UPDATE chats SET model_id='gone:70b' WHERE id=?", (chat,))
    conn = (await client.get("/api/connections")).json()[0]["id"]
    await client.patch(
        "/api/settings", json={"default_connection_id": conn, "default_model_id": "fake-vision"}
    )
    assert (await client.post(f"/api/routines/{routine['id']}/run")).status_code == 202
    await settle(app)
    assert (await client.get(f"/api/chats/{chat}")).json()["chat"]["model_id"] == "fake-vision"
    assert (await client.get("/api/routines")).json()[0]["last_status"] == "complete"


async def test_what_aether_does_by_itself_is_listed_too(
    routines: tuple[FastAPI, httpx.AsyncClient, Clock],
) -> None:
    app, client, _ = routines
    listed = {task["id"]: task for task in (await client.get("/api/background")).json()}
    assert listed["backup"]["every"] == "Every night" and listed["backup"]["state"] == "ok"
    assert at(listed["backup"]["next_run_at"]) > datetime.now(UTC)
    assert listed["notes"]["state"] == "off"
    await client.patch("/api/settings", json={"notes.auto": True})
    app.state.backups.warning = "Backup skipped: not enough free disk space."
    for kind, days, status in (
        ("feed", 1, "ready"),
        ("site", 7, "failed"),
        ("site", None, "ready"),
    ):
        await app.state.store.execute(
            "INSERT INTO library_sites(id,kind,url,title,max_pages,refresh_days,status,detail,"
            "pages,created_at,updated_at) VALUES (?,?,?,?,50,?,?,?,3,'2026-12-01','2026-12-01')",
            (
                f"{kind}-{days}",
                kind,
                f"https://{kind}{days}.example/",
                kind.title(),
                days,
                status,
                "That page couldn't be read." if status == "failed" else None,
            ),
        )
    listed = {task["id"]: task for task in (await client.get("/api/background")).json()}
    assert listed["notes"]["state"] == "ok" and listed["backup"]["state"] == "failed"
    assert (listed["feed-1"]["every"], listed["feed-1"]["detail"]) == ("Every day", "3 items")
    assert (listed["site-7"]["every"], listed["site-7"]["state"]) == ("Every 7 days", "failed")
    assert listed["site-7"]["detail"] == "That page couldn't be read."
    assert "site-None" not in listed  # Read once, when it was added.
