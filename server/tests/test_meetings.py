"""Questions across recordings (SPEC §F24): invented meetings only, never a real transcript."""

import json
import math
from array import array
from collections.abc import Sequence
from datetime import datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.db import settings
from app.db.connections import now
from app.mcp import catalog
from app.mcp.catalog import Recording, recorded_at
from app.meetings import asked, notes
from app.meetings import index as index_module
from app.meetings.index import Index
from app.meetings.lines import called, lines, matched, sentences, spoken, stretches, words
from app.schemas import Transcript, TranscriptSegment
from tests.test_agent import model_calls, web  # noqa: F401
from tests.test_agent_transcripts import new_chat, say
from tests.test_chat import chat_app, finish  # noqa: F401
from tests.test_edits import do, results
from tests.test_mcp import seed

SPOKEN = [
    # start, end, who, what
    (0, 6, "", "okay everyone, thanks for coming to the garden co-op planning."),
    (6, 14, "", "First the budget. The seeds and soil came to four hundred dollars."),
    (14, 22, "", "Blake, can you call the city about the water meter?"),
    (22, 27, "", "Yes, I'll call them on Monday."),
    (27, 40, "", "Then the fence. Larch and Sons want 1,150 dollars for the posts."),
    (40, 52, "", "That is too much. We said nine hundred at most in October."),
    (52, 63, "", "Let's ask a second carpenter before we decide anything."),
    (63, 75, "", "Agreed. Casey will ask around and we talk again on the fourteenth."),
    (605, 612, "", "Last thing, the shed key is with Mara until the spring."),
]
GARDEN = "g" * 32
STORAGE = "s" * 32


def talk(rows: Sequence[tuple[float, float, str, str]], gap: float = 0) -> list[dict[str, Any]]:
    return [
        {"start": a + gap, "end": b + gap, "speaker": who or None, "text": said, "raw_text": said}
        for a, b, who, said in rows
    ]


def recording(**more: Any) -> dict[str, Any]:
    segments = more.pop("segments", talk(SPOKEN))
    text = more.pop("text", " ".join(one["text"] for one in segments))
    return {
        "id": GARDEN,
        "filename": "2026-12-14 100500 Garden planning.m4a",
        "created_at": "2026-12-14T16:30:00+00:00",
        "chat": "Garden",
        "status": "ready",
        "duration": 640.0,
        "text": text,
        "segments": segments,
        **more,
    }


MEETINGS = [
    recording(),
    recording(
        id=STORAGE,
        filename="Storage sync.m4a",
        created_at="2026-12-21T15:00:00+00:00",
        chat="Storage",
        channels="split",
        duration=95.0,
        segments=talk(
            [
                (3, 9, "Me", "The backup copy costs us the most storage."),
                (9, 15, "Them", "Drew can move the old copies by Friday."),
                (15, 24, "Me", "Good. And who tells the finance team about the invoice?"),
            ]
        ),
        text="Me: The backup copy costs us the most storage.\n\nThem: Drew can move the old copies "
        "by Friday.\n\nMe: Good. And who tells the finance team about the invoice?",
    ),
]


def value(segments: list[dict[str, Any]], text: str = "", cleaned: str | None = None) -> Transcript:
    parsed = [TranscriptSegment(**one) for one in segments]
    return Transcript.model_construct(
        text=text or " ".join(one.text for one in parsed),
        raw_text="",
        cleaned_text=cleaned,
        segments=parsed,
        corrections=[],
    )


# Lines and passages ----------------------------------------------------------------------


def test_every_line_of_a_cleaned_up_transcript_has_its_time() -> None:
    cleaned = (
        "Okay everyone, thanks for coming to the garden co-op planning. First, the budget: the "
        "seeds and soil came to four hundred dollars.\n\nBlake, can you call the city about the "
        "water meter?\n\nYes. I'll call them Monday.\n\nThen the fence: Larch & Sons want 1,150 "
        "dollars for the posts. That's too much; we said nine hundred at most in October."
        "\n\nLet's ask a second carpenter before we decide anything.\n\nAgreed. Casey will ask "
        "around, and we talk again on the fourteenth.\n\nLast thing: the shed key is with Mara "
        "until the spring."
    )
    found = lines(value(talk(SPOKEN), cleaned=cleaned))
    assert [(line.start is not None and round(line.start), line.text[:22]) for line in found] == [
        (0, "Okay everyone, thanks "),
        (14, "Blake, can you call th"),
        (22, "Yes. I'll call them Mo"),
        (27, "Then the fence: Larch "),
        (52, "Let's ask a second car"),
        (63, "Agreed. Casey will ask"),
        (605, "Last thing: the shed k"),
    ]
    # In one paragraph too, what comes after a long silence stands by itself.
    assert [round(line.start or 0) for line in lines(value(talk(SPOKEN)))][-1] == 605
    assert found[-1].end and 605 < found[-1].end <= 612
    assert [line.n for line in found] == list(range(7))


def test_speakers_stand_beside_their_lines_and_in_passages() -> None:
    meeting = MEETINGS[1]
    found = lines(value(meeting["segments"], meeting["text"]), split=True)
    assert [(line.speaker, line.start) for line in found] == [("Me", 3), ("Them", 9), ("Me", 15)]
    assert not any(line.text.startswith(("Me:", "Them:")) for line in found)
    (passage,) = stretches(found)
    assert passage.text.split("\n")[1] == "Them: Drew can move the old copies by Friday."
    assert (passage.start, passage.first, passage.last) == (3, 0, 2) and passage.end
    # Without labels a colon is only a colon.
    assert lines(value(talk([(0, 2, "", "Me: hello")])))[0].speaker == ""


def test_words_that_were_changed_or_dropped_dont_move_the_rest() -> None:
    said = spoken([TranscriptSegment(**one) for one in talk(SPOKEN)])
    text = words(" ".join(one[3] for one in SPOKEN))
    text[4] = "arriving"  # Another word,
    del text[20:23]  # a few that are gone,
    text.insert(40, "really")  # and one that wasn't said.
    found = matched(text, said)
    assert sum(time is None for time in found) <= 2
    at = {word: time for word, time in zip(text, found, strict=True) if time is not None}
    assert at["carpenter"] == pytest.approx(55, abs=3) and at["mara"] == pytest.approx(609, abs=3)


def test_long_paragraphs_are_cut_between_sentences_and_short_tails_join() -> None:
    long = " ".join(f"This is sentence number {n} about the plots." for n in range(60))
    pieces = [line.text for line in lines(value(talk([(0, 300, "", long)])))]
    assert all(len(piece) <= 420 and piece.endswith(".") for piece in pieces)
    assert " ".join(pieces) == long and len(pieces) < 10
    nobody = sentences("word " * 400)  # No full stop anywhere.
    assert max(map(len, nobody)) <= 700 and " ".join(nobody).split() == ["word"] * 400
    grouped = stretches(lines(value(talk([(0, 60, "", long), (60, 61, "", "Bye.")]))))
    assert grouped[-1].text.endswith("Bye.") and len(grouped[-1].text) > 100
    assert [one.ord for one in grouped] == list(range(len(grouped)))
    assert stretches([]) == []


# The index -------------------------------------------------------------------------------


async def moments(app: FastAPI, question: str, **values: Any) -> list[tuple[str, list[str]]]:
    store = app.state.store
    known = {**await settings.get(store), **values}
    found = await app.state.recordings.search(
        known, [question], await catalog.recordings(store), 0.3
    )
    return [(one.recording.id[:1], [p.text for p in one.passages]) for one in found]


async def test_the_index_follows_the_transcripts(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    store = app.state.store
    await seed(app, MEETINGS)
    assert [key for key, _ in await moments(app, "who calls about the water meters")] == ["g"]
    (found,) = await moments(app, "backups")
    assert found[0] == "s" and "Them: Drew can move" in found[1][0]
    count = "SELECT count(*) AS n FROM recording_passages"
    before = (await store.one(count))["n"]
    await app.state.recordings.refresh()
    assert (await store.one(count))["n"] == before  # Nothing changed, nothing made again.
    # Cleaned up since: the new words count, the old ones don't.
    await store.execute(
        "UPDATE transcripts SET cleaned_text=?,cleanup_status='ready',updated_at=? "
        "WHERE attachment_id=?",
        ("The archive costs us the most.", now(), STORAGE),
    )
    assert await moments(app, "invoice finance") == []
    assert [key for key, _ in await moments(app, "archive")] == ["s"]
    # Transcribed again, or deleted: its passages go.
    await store.execute(
        "UPDATE transcripts SET status='transcribing',updated_at=? WHERE attachment_id=?",
        (now(), STORAGE),
    )
    await client.delete("/api/chats/chat-" + GARDEN)
    await app.state.recordings.refresh()
    assert (await store.one(count))["n"] == 0
    assert await moments(app, "water meter") == []


class Meaning:
    """A stand-in for the Library's model: near when both are about money, or about water."""

    available = True

    def __init__(self) -> None:
        self.asked: list[list[str]] = []

    async def embed(self, choice: dict[str, Any], texts: list[str], local: bool) -> list[bytes]:
        assert local, "Recordings only go to a model on this Mac."
        self.asked.append(texts)
        subjects = (("dollars", "cost", "expensive"), ("water", "city", "leak"))
        out = []
        for text in texts:
            near = [1.0 if any(w in text.casefold() for w in some) else 0.0 for some in subjects]
            vector = [*near, 0.05]
            size = math.sqrt(sum(v * v for v in vector))
            out.append(array("f", [v / size for v in vector]).tobytes())
        return out


async def test_what_was_meant_is_found_without_its_words(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, _, _ = chat_app
    if not app.state.library.available:
        pytest.skip("sqlite-vec isn't here")
    await seed(app, MEETINGS)
    meaning = Meaning()
    index = Index(app.state.store, meaning)  # type: ignore[arg-type]
    choice = {"connection_id": "c", "model_id": "m", "dim": 3}
    values = {"library.embedding": choice}
    known = await catalog.recordings(app.state.store)
    found = await index.search(values, ["was anything expensive"], known, 0.3)
    assert [one.recording.id for one in found] and "expensive" not in str(found)
    assert await index.search(values, ["zebra crossing"], known, 0.3) == []  # Too far from all.
    first = len(meaning.asked)
    await index.search(values, ["expensive"], known, 0.3)
    assert len(meaning.asked) == first + 1  # Only the question: the passages are known.
    # A model that doesn't answer, or needs too long: their words are still there.
    monkeypatch.setattr(index_module, "PATIENCE", -1.0)
    slow = Index(app.state.store, Meaning())  # type: ignore[arg-type]
    other = {"library.embedding": {**choice, "model_id": "another"}}
    assert [one.recording.id for one in await slow.search(other, ["carpenter"], known, 0.3)] == [
        GARDEN
    ]


# The tools ---------------------------------------------------------------------------------


async def test_an_answer_cites_the_moment_it_was_said(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    await seed(app, MEETINGS)
    chat = await new_chat(client, False)
    run = await say(
        app,
        client,
        chat,
        "Who calls the city?\n"
        + do("search_transcripts", query="water meter", also=["call the city"], since="2026-12-01")
        + do("read_transcript", recording_id=GARDEN, at="10:05")
        + "#say Blake calls the city about the water meter on Monday [1]. Mara has the key [1].",
    )
    searched, around = results(runtime)
    head = '<source id="1" recording="Garden planning" recorded="Mon 14 Dec 2026, 10:05 AM"'
    assert head in searched
    assert 'length="11 min"' in searched and f'recording_id="{GARDEN}"' in searched
    assert "Citation label: [1]\n\n[0:00] okay everyone" in searched
    assert "[10:05]" in around and "shed key is with Mara" in around
    assert "carpenter" not in around.split("[10:05]")[0]
    message = run.message
    assert message.agent.recordings and message.agent.transcript_calls == 2
    assert [step.result for step in message.agent.steps] == [
        "Garden planning",
        "Garden planning · around 10:05",
    ]
    detail = (await client.get(f"/api/chats/{chat}")).json()
    (source,) = detail["sources"][message.id]
    assert (source["kind"], source["cited"], source["url"]) == (
        "recording",
        True,
        f"/meetings/{GARDEN}",
    )
    assert source["published_at"].startswith("2026-12-14") and source["domain"] == ""
    assert [round(one["start"]) for one in source["passages"]] == [0, 605]
    # Its words stay on this Mac: the web is closed to this answer, and to the chat.
    assert web == []
    # Deleted later, the answer keeps what it said, without a way into the recording.
    await client.delete("/api/chats/chat-" + GARDEN)
    (source,) = (await client.get(f"/api/chats/{chat}")).json()["sources"][message.id]
    assert source["url"] == "" and source["passages"]


async def test_only_what_an_answer_rests_on_stays_with_it(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, _ = chat_app
    monkeypatch.setattr("app.agent.loop.MOMENTS", 3)
    rows = [
        (
            float(n * 60),
            n * 60 + 50.0,
            "",
            f"Plot {n} belongs to household {n * 7}. " + "Well. " * 90,
        )
        for n in range(1, 13)
    ]
    await seed(app, [recording(segments=talk(rows), duration=780.0), MEETINGS[1]])
    chat = await new_chat(client, False)
    run = await say(
        app,
        client,
        chat,
        "Whose is plot 9?\n"
        + do("read_transcript", recording_id=STORAGE)
        + do("read_transcript", recording_id=GARDEN)
        + "#say Plot 9 belongs to household 63 [2].",
    )
    storage, garden = (await client.get(f"/api/chats/{chat}")).json()["sources"][run.message.id]
    assert not storage["cited"] and len(storage["passages"]) == 1
    assert garden["cited"] and 1 <= len(garden["passages"]) <= 3
    assert any("household 63" in one["text"] for one in garden["passages"])


async def test_a_follow_up_keeps_the_recording_and_its_number(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    await seed(app, MEETINGS)
    chat = await new_chat(client, False)
    first = await say(
        app,
        client,
        chat,
        "The fence?\n"
        + do("search_transcripts", query="fence")
        + "#say The posts cost $1,150 [1].",
    )
    second = await say(app, client, chat, "As a list\n#say - Posts: $1,150 [1]", first.message.id)
    (source,) = (await client.get(f"/api/chats/{chat}")).json()["sources"][second.message.id]
    assert source["kind"] == "recording" and source["cited"] and source["document_id"] == GARDEN
    assert "[1]" in str(model_calls(runtime)[-1]["messages"])


async def test_dates_and_ids_that_dont_fit_are_said(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    await seed(app, MEETINGS)
    await say(
        app,
        client,
        await new_chat(client, False),
        "Look\n"
        + do("search_transcripts", query="fence", until="2026-12-01")
        + do("search_transcripts", query="fence", since="last week")
        + do("search_transcripts", query="zeppelin")
        + do("search_transcripts", query="fence", recording_id="nope")
        + do("read_transcript", recording_id=STORAGE, at="59:00")
        + do("read_transcript", recording_id=STORAGE, part=4)
        + "#say Nothing.",
    )
    told = [text.split("\n")[1] for text in results(runtime)]
    assert told[0] == "There are no recordings in that time."
    assert "isn't a date" in told[1]
    assert told[2].startswith("Nothing in 2 recordings matches.")
    assert "No recording has the id or title" in told[3]
    assert told[4] == "Nothing was said around 59:00."
    assert told[5] == "That recording has 1 parts."


async def test_a_message_can_name_the_recordings_it_asks_about(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    await seed(app, [*MEETINGS, recording(id="w" * 32, status="transcribing", chat=None)])
    chat = await new_chat(client, True)

    async def ask(**more: Any) -> httpx.Response:
        return await client.post(
            f"/api/chats/{chat}/messages", json={"content": "What was decided?", **more}
        )

    assert (await ask(recordings=["w" * 32])).json()["error"]["code"] == "transcript_not_ready"
    assert (await ask(recordings=["x" * 32])).status_code == 422
    response = await ask(recordings=[GARDEN, GARDEN])
    assert response.status_code == 202, response.text
    sent = response.json()["user_message"]
    assert sent["tool"] == "recordings"
    assert [(one["id"], one["chat_id"]) for one in sent["recordings"]] == [
        (GARDEN, "chat-" + GARDEN)
    ]
    await finish(app, response.json())
    messages = model_calls(runtime)[-1]["messages"]
    told = next(m["content"] for m in messages if m["role"] == "user")
    assert told.startswith("[The user asks about this recording of theirs. Read it with")
    assert f"(recording_id {GARDEN})]" in told and told.endswith("What was decided?")
    assert "look in their recordings" in messages[0]["content"]
    kept = (await client.get(f"/api/chats/{chat}")).json()["messages"][0]
    assert [one["id"] for one in kept["recordings"]] == [GARDEN]
    assert kept["content"] == "What was decided?"


# The page ------------------------------------------------------------------------------------

NOTES = """# Detailed notes: Garden planning (December 14, 2026)

| Item | Detail |
|---|---|
| Date | Monday |

> [!NOTE] Note on the transcript
> No speaker labels.

## 1. The meeting at a glance

The co-op went through the **budget** and the fence. A second quote comes first.

```flow
type: steps
- Not a decision (blue): it's a figure
```

## 2. Registers

### 2.1 Decisions

| Decision | Who | Note |
|---|---|---|
| Ask a second carpenter | Everyone | |

### 2.2 Action items

| Owner | Action | When |
|---|---|---|
| Blake | Call the city about the water meter | Monday |
| Casey | Ask around for a carpenter | Dec 14 |
"""


async def test_the_list_of_meetings_with_what_was_written_down(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    store = app.state.store
    await seed(app, [*MEETINGS, recording(id="w" * 32, status="transcribing", chat=None)])
    sql = (
        "INSERT INTO messages(id,chat_id,parent_id,role,status,content,created_at,updated_at) "
        "VALUES (?,?,?,?,'complete',?,?,?)"
    )
    chat, first = "chat-" + GARDEN, "msg-" + GARDEN
    later = [f"2026-12-14T17:0{n}:00+00:00" for n in range(4)]
    await store.batch(
        [
            (sql, ("q1", chat, first, "user", "Make detailed notes from it", later[0], later[0])),
            (sql, ("a1", chat, "q1", "assistant", NOTES, later[1], later[1])),
            (sql, ("q2", chat, "a1", "user", "What about the shed?", later[2], later[2])),
            (sql, ("a2", chat, "q2", "assistant", "# The shed\n\nMara.", later[3], later[3])),
        ]
    )
    await store.execute(
        "INSERT INTO meeting_notes(attachment_id,status,created_at,updated_at) "
        "VALUES (?,'running',?,?)",
        (STORAGE, now(), now()),
    )
    found = {one["id"]: one for one in (await client.get("/api/meetings")).json()}
    assert list(found) == [STORAGE, "w" * 32, GARDEN] or list(found) == [STORAGE, GARDEN, "w" * 32]
    garden = found[GARDEN]
    assert garden["title"] == "Garden planning" and garden["at"].startswith("2026-12-14T10:05")
    assert garden["timed"] and not garden["added"] and garden["chat_id"] == chat
    written = garden["notes"]
    assert written["message_id"] == "a1"
    assert written["gist"].startswith("The co-op went through the budget and the fence.")
    assert written["decisions"] == ["Ask a second carpenter"]
    assert written["actions"][0] == {
        "owner": "Blake",
        "what": "Call the city about the water meter",
        "when": "Monday",
    }
    assert found[STORAGE]["writing"] and found[STORAGE]["added"] and not found[STORAGE]["notes"]
    assert found["w" * 32]["status"] == "transcribing"

    whole = (await client.get(f"/api/meetings/{GARDEN}")).json()
    assert whole["written"] == NOTES and whole["lines"][0]["start"] == 0
    assert whole["lines"][-1]["text"].endswith("until the spring.") and not whole["cleaned"]
    assert (await client.get("/api/meetings/nope")).status_code == 404
    hits = (await client.get("/api/meetings/search", params={"q": "carpenters"})).json()
    assert [one["id"] for one in hits] == [GARDEN]
    assert "second carpenter" in hits[0]["moments"][0]["text"]
    assert (await client.get("/api/meetings/search", params={"q": " "})).json() == []


async def test_a_file_called_by_its_time_is_found_by_its_notes(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, _, _ = chat_app
    store = app.state.store
    await seed(app, [recording(filename="2026-12-14_100500_000.m4a", chat="Notes")])
    chat, first, at = "chat-" + GARDEN, "msg-" + GARDEN, "2026-12-14T17:00:00+00:00"
    told = "# Seed swap 2: Who Brings What\n\n## 1. Summary\n\n1. **Beans.** Blake brings them.\n"
    sql = (
        "INSERT INTO messages(id,chat_id,parent_id,role,status,content,document_json,created_at,"
        "updated_at) VALUES (?,?,?,?,'complete',?,?,?,?)"
    )
    made = json.dumps({"name": "Seed_Swap_2_Notes_2026-12-14", "notes": True})
    await store.batch(
        [
            (sql, ("q", chat, first, "user", "And now?", None, at, at)),
            (sql, ("a", chat, "q", "assistant", told, made, at, at)),
        ]
    )
    listed = await catalog.listing(store, "seed swap", None, None, 10)
    assert "1. Seed swap 2: Who Brings What — recorded Mon 14 Dec 2026, 10:05 AM" in listed
    assert "file: 2026-12-14_100500_000" in listed
    found = await catalog.find(store, "seed swap")
    assert found.id == GARDEN and called(found) == "Seed swap 2: Who Brings What"
    ref = (await asked.about(store, [GARDEN, GARDEN]))[0]  # As a message names it.
    assert ref.title == "Seed swap 2: Who Brings What"


def test_a_recording_is_called_by_what_it_is_about() -> None:
    def name(filename: str) -> str:
        added = "2026-12-16T20:00:00+00:00"
        at, exact = recorded_at(filename, datetime.fromisoformat(added)) or (None, False)
        rest = ("ready", None, None, None, False, False, None)
        return called(Recording("x", filename, added, *rest, at, exact))

    assert name("2026-12-14 100500 Garden planning.m4a") == "Garden planning"
    assert name("Garden planning_2026-12-14_10-05.m4a") == "Garden planning"
    assert name("Team sync.m4a") == "Team sync"
    # A recorder's own names say nothing but when.
    for filename in (
        "20261214-100500.m4a",
        "2026-12-14_100500_000.wav",
        "2026-12-14 100500 (2).wav",
    ):
        assert name(filename) == "Recording, Dec 14, 10:05 AM"
    assert name("2026-12-14.m4a") == "Recording, Dec 14"
    assert name("0042.m4a").startswith("Recording, Dec 16")


def test_titles_and_tables_of_notes() -> None:
    names = {
        "# Garden co-op sync 3: Who Buys the Seeds": "Garden co-op sync 3: Who Buys the Seeds",
        "# Detailed notes: Weekly sync (Sunday, Dec 6, 2026)": "Weekly sync",
        "# Notes from Weekly sync – December 22, 2026": "Weekly sync",
        "# Notes: Fence, December 2, 2026": "Fence",
        "# Meeting notes": "Meeting notes",
        "# Fence": "Fence",
        "Just words": "",
    }
    assert {text: notes.title_of(text) for text in names} == names
    listed = "## Decisions\n\n1. Paint it *green*\n2. No [sign](https://larch.example)\n"
    assert notes.register(listed, "decisions") == ([], [["Paint it green"], ["No sign"]])
    assert notes.register("## Action items\n\nNone.", "action items") == ([], [])
    assert notes.gist_of("# T\n\n| a |\n|---|\n\nFirst words. " + "More words. " * 40).endswith(".")
    assert json.dumps(notes.of("c", "m", "").actions) == "[]"


def test_what_stands_in_notes_of_the_new_layout() -> None:
    text = """# Garden co-op sync 3: Who Buys the Seeds

| Item | Detail |
|---|---|
| **Meeting date** | Sunday, December 6, 2026 |

> [!NOTE] Note on the transcript
> No speaker labels.

## 1. Summary

1. **Seeds first.** Blake buys them this week.
2. **The fence waits.** A second carpenter is asked.
3. **Next.** They meet on December 20.

## 2. Discussion, in order

- Blake asked about the van.

## 3. Decisions

- Ask a second carpenter before anything is ordered.

## 4. Action items

| Action | Owner | When |
|---|---|---|
| Buy the seeds | Blake | By December 11 |
| Ask around for a carpenter | Casey | Not stated |
"""
    found = notes.of("c", "m", text)
    assert found.title == "Garden co-op sync 3: Who Buys the Seeds"
    assert found.gist == (
        "Seeds first. Blake buys them this week. The fence waits. A second carpenter is asked."
    )
    assert found.decisions == ["Ask a second carpenter before anything is ordered."]
    assert [(one.owner, one.what, one.when) for one in found.actions] == [
        ("Blake", "Buy the seeds", "By December 11"),
        ("Casey", "Ask around for a carpenter", ""),
    ]
    listed = notes.of("c", "m", "## Action items\n\n- Casey asks around\n").actions
    assert [(one.owner, one.what) for one in listed] == [("", "Casey asks around")]
