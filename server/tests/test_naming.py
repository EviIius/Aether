"""What notes and documents are called: their title's words and the day they're about."""

from __future__ import annotations

from datetime import date

import httpx
import pytest
from fastapi import FastAPI

from app.office import naming

from .test_chat import chat_app, finish  # noqa: F401
from .test_office import ask

DAY = date(2026, 12, 6)


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("Tool library training 2", "Tool_Library_Training_2"),
        ("Drew's list of the seeds & bulbs", "Drews_List_of_the_Seeds_and_Bulbs"),
        ("Garden co-op Q&A, v6.2", "Garden_Co-op_QA_v6.2"),
        ("The plan for the", "The_Plan"),  # A small word is never the last one.
        ("Weekly notes", "Weekly_Notes"),
        ("🌱", "Aether_Answer"),
    ],
)
def test_a_document_is_called_after_its_title_and_the_day(title: str, name: str) -> None:
    assert naming.stem(title, DAY) == f"{name}_2026-12-06"


def test_a_long_title_ends_with_a_whole_word() -> None:
    title = "Everything we know about the watering rota and the keys to the garden sheds"
    name = naming.stem(title, DAY).removesuffix("_2026-12-06")
    assert name == "Everything_We_Know_About_the_Watering_Rota_and_the_Keys"
    assert naming.short("The spring budget: what is left") == "The spring budget: what is left"
    long = "The budget for the spring and the summer: what is left of it after the greenhouse"
    assert naming.short(long) == "The budget for the spring and the summer"


@pytest.mark.parametrize(
    ("title", "meeting", "subject"),
    [
        ("Garden sync 3: Who Buys the Seeds", "Garden sync 3", "Who Buys the Seeds"),
        ("Detailed notes: Garden sync 3: Seeds (2026-12-06)", "Garden sync 3", "Seeds"),
        ("Garden committee", "Garden committee", ""),
        ("Budget: what is left", "Budget: what is left", ""),  # One word is no meeting's name.
    ],
)
def test_the_title_of_notes_is_the_meeting_and_its_subject(
    title: str, meeting: str, subject: str
) -> None:
    assert naming.meeting(title) == (meeting, subject)


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("Seed Orders", "Garden co-op sync 3 Seed Orders"),
        ("**Seed_Orders**\n\nShort and clear.", "Garden co-op sync 3 Seed Orders"),
        ("<think>Hm.</think>Garden Seed Orders", "Garden co-op sync 3 Seed Orders"),
        ("Garden Sync", "Garden co-op sync 3"),
        ("I would call it the seed order process for spring", "Garden co-op sync 3"),
        ("Thinking Process:\nThe subject is short.", "Garden co-op sync 3"),
        ("", "Garden co-op sync 3"),
    ],
)
def test_the_model_only_adds_what_it_was_about(said: str, name: str) -> None:
    assert naming.about("Garden co-op sync 3", said) == name


def notes_on(subject: str) -> str:
    return (
        f"#planner:# Garden sync 3: {subject}\n\n| Item | Detail |\n|---|---|\n"
        "| Date | December 6, 2026 |\n\n## 1. Summary\n\n1. **Seeds.** Blake buys them.\n\n"
        "Take notes on this."
    )


async def test_notes_keep_the_meetings_name_and_shorten_its_subject(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    run = await finish(app, await ask(client, notes_on("Seed Orders and Who Signs Them")))
    asked = runtime.state.captures[-1]
    assert [m["content"] for m in asked["messages"]] == [
        naming.ASK + "Seed Orders and Who Signs Them"
    ]
    assert asked["options"]["temperature"] == 0  # The same title always gets the same name.
    assert run.message.document and run.message.document.notes
    assert run.message.document.name == "Garden_Sync_3_Seed_Orders_and_Who_Notes_2026-12-06"


async def test_a_subject_of_two_words_is_a_name_already(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    run = await finish(app, await ask(client, notes_on("Seed Orders")))
    assert not any(
        str(call["messages"][-1]["content"]).startswith(naming.ASK[:20])
        for call in runtime.state.captures
        if "messages" in call
    )
    assert run.message.document
    assert run.message.document.name == "Garden_Sync_3_Seed_Orders_Notes_2026-12-06"
