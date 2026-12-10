"""The second look at action owners (office/owners.py and the notes run). All invented."""

import json
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.office import owners
from tests.test_chat import chat_app, finish  # noqa: F401
from tests.test_office import ask

NOTES = """# Detailed notes: Garden co-op stand-up (2026-12-08)

## 1. At a glance

### 1 thing to know

1. **The van is booked.**

## 2. Registers

### Action items

| Owner | Action | When |
|---|---|---|
| Avery | Book the van | Friday |
| Casey | Send the seed order | Monday |
"""


def fix(line: str, fixed: str) -> str:
    return json.dumps([{"line": line, "fixed": fixed, "quote": "I'll book it.", "why": "x"}])


def test_rows_are_the_action_items_table_only() -> None:
    assert owners.rows(NOTES) == [
        "| Avery | Book the van | Friday |",
        "| Casey | Send the seed order | Monday |",
    ]
    assert owners.rows("# Notes\n\n| Owner | Action |\n|---|---|\n| A | B |\n") == []


def test_only_the_owner_cell_changes() -> None:
    raw = "Here you go:\n" + fix(
        "| Avery | Book the van | Friday |", "| Blake | Book the van | Friday |"
    )
    fixed, changed = owners.apply(NOTES, raw)
    assert changed == 1
    assert "| Blake | Book the van | Friday |" in fixed
    assert "| Casey | Send the seed order | Monday |" in fixed


def test_a_row_copied_with_other_spacing_still_matches() -> None:
    raw = fix("|Avery|Book the  van|Friday|", "| Blake |Book the van| friday |")
    fixed, changed = owners.apply(NOTES, raw)
    assert changed == 1
    assert "| Blake | Book the van | Friday |" in fixed  # The row as written, owner replaced.


@pytest.mark.parametrize(
    "line, fixed",
    [
        ("| Avery | Book the van | Friday |", "| Blake | Book a bus | Friday |"),  # Action changed.
        ("| Avery | Book the van | Friday |", "| Blake | Book the van |"),  # Cell dropped.
        ("| Drew | Water the beds | Daily |", "| Blake | Water the beds | Daily |"),  # Not a row.
        ("| Avery | Book the van | Friday |", "|  | Book the van | Friday |"),  # No owner.
        ("| Avery | Book the van | Friday |", "| " + "x" * 90 + " | Book the van | Friday |"),
    ],
)
def test_anything_more_than_an_owner_is_refused(line: str, fixed: str) -> None:
    assert owners.apply(NOTES, fix(line, fixed)) == (NOTES, 0)


def test_a_reply_that_is_not_the_json_asked_for_changes_nothing() -> None:
    for raw in ("", "No changes needed.", "[not json", '{"line": "x"}', "[1, 2]"):
        assert owners.apply(NOTES, raw) == (NOTES, 0)


ROW = "| Avery | Book the van | Friday |"
FIXED = "| Blake | Book the van | Friday |"
ASK = (
    "#planner:Make detailed notes from this stand-up.\n"
    + NOTES.replace("| Casey | Send the seed order | Monday |\n", "")
    + "#owners:"
    + json.dumps([{"line": ROW, "fixed": FIXED, "quote": "Blake: I'll book it.", "why": "x"}])
)


async def test_notes_come_back_repaired_with_their_owners_checked(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    caplog: pytest.LogCaptureFixture,
) -> None:
    app, client, runtime = chat_app
    caplog.set_level("INFO", "app.runs.generate")
    run = await finish(app, await ask(client, ASK))
    content = run.message.content
    assert run.message.status == "complete"
    assert content.startswith("# Detailed notes: Garden co-op stand-up")  # Request text dropped.
    assert FIXED in content and ROW not in content
    assert "#owners" not in content  # A closing line after the registers is trimmed.
    check = runtime.state.captures[-1]["messages"]
    assert check[0]["content"].startswith(owners.CHECK)
    assert check[1]["content"].startswith("The transcript:\n\n#planner:")
    assert "The draft notes:\n\n# Detailed notes:" in check[1]["content"]
    assert "owner check: 1 of 1 suggested changes applied" in caplog.text  # In the log file.


async def test_no_owner_check_for_a_model_off_this_mac(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, runtime = chat_app

    async def remote(*_: Any) -> bool:
        return False

    monkeypatch.setattr("app.library.privacy.local", remote)
    run = await finish(app, await ask(client, ASK))
    assert ROW in run.message.content and FIXED not in run.message.content
    assert not any(
        str(body.get("messages", [{}])[0].get("content", "")).startswith(owners.CHECK)
        for body in runtime.state.captures
        if body.get("messages")
    )


async def test_a_failed_check_keeps_the_notes(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    app, client, _ = chat_app

    async def broken(*_: Any) -> str:
        raise RuntimeError("model went away")

    monkeypatch.setattr("app.runs.generate.check_owners", broken)
    caplog.set_level("WARNING", "app.runs.generate")
    run = await finish(app, await ask(client, ASK))
    assert run.message.status == "complete" and ROW in run.message.content
    assert "owner check failed" in caplog.text


async def test_a_chat_made_without_a_model_uses_the_default_model(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    _, client, _ = chat_app
    connection = (await client.get("/api/connections")).json()[0]["id"]
    await client.patch(
        "/api/settings",
        json={"default_connection_id": connection, "default_model_id": "fake-tools"},
    )
    chat = (await client.post("/api/chats", json={})).json()
    assert chat["model_id"] == "fake-tools"  # Not just the first model listed.


FLOWS = (
    "#planner:Make detailed notes from this stand-up.\n"
    "# Detailed notes: Garden co-op stand-up (2026-12-08)\n\n"
    "## 1. At a glance\n\n"
    "```flow\ntitle: Seed order\n- Count (blue): count the trays\n- Order (green): send it\n```\n\n"
    "```flow\ntitle: Watering\n- Rota (blue): who waters\n- Check (green): Friday walk\n```\n\n"
    "## 2. The beds\n\n{filler}\n"
)


@pytest.mark.parametrize("filler, kept", [("Short.", 2), ("word " * 1600, 1)])
async def test_the_figure_budget_holds_only_for_a_recording_length_source(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    filler: str,
    kept: int,
) -> None:
    app, client, _ = chat_app
    run = await finish(app, await ask(client, FLOWS.format(filler=filler)))
    assert run.message.content.count("```flow") == kept  # Ten minutes of speech: one figure.


@pytest.mark.parametrize(
    "options, main, sent", [(["off", "low", "high"], "high", "low"), (["off", "on"], "on", "on")]
)
async def test_the_check_thinks_at_low_where_the_model_offers_it(
    monkeypatch: pytest.MonkeyPatch, options: list[str], main: str, sent: str
) -> None:
    from app.providers.base import Finish, TextDelta
    from app.runs import generate
    from app.schemas import ModelInfo, ReasoningCaps

    async def no_terms(*_: Any) -> str:
        return ""

    monkeypatch.setattr(generate, "names_and_terms", no_terms)
    seen: list[Any] = []

    class Adapter:
        def stream(self, request: Any) -> Any:
            seen.append(request)

            async def events() -> Any:
                yield TextDelta("[]")
                yield Finish("stop")

            return events()

    model = ModelInfo(
        connection_id="c", model_id="m", display_name="M", reasoning=ReasoningCaps(options=options)
    )
    reply = await generate.check_owners(
        Any,
        Adapter(),
        model,
        {"reasoning": main},
        "source",
        NOTES,  # type: ignore[arg-type]
    )
    assert reply == "[]" and seen[0].reasoning == sent
