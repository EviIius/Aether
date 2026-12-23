"""Names and terms for notes: the user's list, matched to the source, sent only to local models.

Everything here is invented (the garden co-op from the notes sample).
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.office import intent, terms
from tests.test_chat import chat_app, finish  # noqa: F401
from tests.test_office import ask, guide

LIST = """# Me
Drew: the user; treasurer of the garden co-op

# Garden co-op
- **Avery**: runs the budget (heard as "Avary", "Ivory")
Blake: plots and the waiting list
Casey Moreno (heard as "KC")
SEEDBNK: the seed inventory sheet (heard as "seed bank")
GROW = GRWPLAN: the planting plan (heard as "grow plan")
AJ: spelling confirmed

"""


def test_the_list_parses_into_entries_with_the_words_that_find_them() -> None:
    entries = terms.parse(LIST)
    assert [(e.group, e.name) for e in entries] == [
        ("Me", "Drew"),
        ("Garden co-op", "Avery"),
        ("Garden co-op", "Blake"),
        ("Garden co-op", "Casey Moreno"),
        ("Garden co-op", "SEEDBNK"),
        ("Garden co-op", "GROW = GRWPLAN"),
        ("Garden co-op", "AJ"),
    ]
    avery = entries[1]
    assert avery.line == 'Avery: runs the budget (heard as "Avary", "Ivory")'
    assert avery.keys == ["Avary", "Avery", "Ivory"]
    assert set(entries[5].keys) == {"GROW = GRWPLAN", "GROW", "GRWPLAN", "grow plan"}


def test_only_what_the_source_mentions_is_sent() -> None:
    source = (
        "Ivory said the seed banks are low, so the grow plan slips a week. KC agreed. "
        "Then aj asked about the waiting list."
    )
    sent = terms.for_source(LIST, source)
    assert sent.startswith(terms.HEADER)
    assert "- Drew: the user; treasurer of the garden co-op [Me]" in sent  # Always sent.
    assert '- Avery: runs the budget (heard as "Avary", "Ivory") [Garden co-op]' in sent
    assert "SEEDBNK" in sent  # "seed banks": plurals count.
    assert "GRWPLAN" in sent and "Casey Moreno" in sent
    assert "Blake" not in sent  # Not mentioned: "waiting list" isn't one of its words.
    assert "AJ:" not in sent  # Two-letter keys keep their case: "aj" isn't "AJ".
    assert terms.for_source("", source) == ""
    assert terms.for_source(LIST, "   ") == ""
    assert terms.for_source("# Only a heading\n", source) == ""


def test_a_long_list_is_capped() -> None:
    many = "\n".join(f"Person{n}: member number {n}" for n in range(200))
    source = " ".join(f"Person{n}" for n in range(200))
    sent = terms.mentioned(terms.parse(many), source)
    assert len(sent) == terms.SENT
    wordy = "\n".join(f"Name{n}: " + "x" * 290 for n in range(40))
    kept = terms.mentioned(terms.parse(wordy), " ".join(f"Name{n}" for n in range(40)))
    assert sum(len(e.line) for e in kept) <= terms.SENT_CHARS
    assert len(terms.parse("A: b\n" * 10_000)) <= terms.LIMIT // 5 + 1


def test_notes_are_sized_to_their_source() -> None:
    sizes = ("words", "minutes", "target", "flows", "subjects")
    assert [intent.shape(565)[key] for key in sizes] == [600, 4, 500, 1, 3]
    assert [intent.shape(3654)[key] for key in sizes] == [3700, 24, 1000, 2, 4]
    assert [intent.shape(8748)[key] for key in sizes] == [8700, 58, 1900, 3, 8]
    assert intent.shape(0)["target"] == 400
    assert intent.shape(40_000)["flows"] == 4
    when = "Tuesday, December 8, 2026, starting at 9:30 AM, 58 minutes long"
    line = intent.notes_line(8748, when)
    assert "about 8,700 words (roughly 58 minutes if spoken)" in line
    assert "aim for about 1,900 words of notes" in line and "at most 3." in line
    assert f"| **Meeting date** | {when} |" in line
    assert "## 3. Discussion, in order" in line and "about 8 in all" in line
    assert "{" not in line.replace(intent.FLOW_GUIDE, "")


def test_a_short_call_gets_a_short_layout() -> None:
    line = intent.notes_line(565)
    assert "discussion" not in line.casefold().replace("not that it was discussed", "")
    assert "How to" not in line.replace("title: How", "") and "three to five numbered" in line
    assert "## 2. Decisions" in line and "## 4. Open questions" in line
    assert f"| **Meeting date** | {intent.UNDATED} |" in line
    # A message that only asks for notes has no size to go by: it gets every part.
    assert "## 7. Open questions" in intent.notes_line(0)


async def test_notes_get_the_names_their_source_mentions(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    saved = await client.patch("/api/settings", json={"notes.terms": LIST})
    assert saved.status_code == 200
    text = "Take notes on this: Avary says the seed bank is nearly empty."
    await finish(app, await ask(client, text))
    system = guide(runtime)
    assert system.endswith(
        intent.notes_line(len(text.split())) + "\n\n" + terms.for_source(LIST, text)
    )
    assert "Avery: runs the budget" in system and "Blake" not in system

    # Not asking for notes: no names, no guide.
    await finish(app, await ask(client, "What is a seed bank?"))
    system = runtime.state.captures[-1]["messages"][0]["content"]
    assert terms.HEADER not in system


async def test_names_never_go_to_a_model_off_this_mac(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, runtime = chat_app
    await client.patch("/api/settings", json={"notes.terms": LIST})

    async def remote(*_: Any) -> bool:
        return False

    monkeypatch.setattr("app.library.privacy.local", remote)
    text = "Take notes on this: Avary says the seed bank is nearly empty."
    await finish(app, await ask(client, text))
    system = guide(runtime)
    assert system.endswith(intent.notes_line(len(text.split())))
    assert terms.HEADER not in system


async def test_the_list_is_text_of_bounded_size(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    _, client, _ = chat_app
    assert (await client.patch("/api/settings", json={"notes.terms": 5})).status_code == 422
    too_long = "x" * (terms.LIMIT + 1)
    assert (await client.patch("/api/settings", json={"notes.terms": too_long})).status_code == 422
    assert (await client.get("/api/settings")).json()["notes.terms"] == ""
