"""What the recordings say stays on the Mac while the web stays open (SPEC §F24). Every
recording here is invented."""

from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.agent import kept, prompt
from app.agent.kept import Kept, agreed, roots
from app.agent.remarks import small_talk
from app.speech import talk
from tests.test_agent import model_calls, web  # noqa: F401
from tests.test_agent_transcripts import new_chat, say
from tests.test_chat import chat_app  # noqa: F401
from tests.test_mcp import seed

App = tuple[FastAPI, httpx.AsyncClient, FastAPI]
BACK = "Kept words from a recording here"


def test_a_search_holds_none_of_a_recordings_words_but_the_users() -> None:
    known = Kept()
    known.take("Larch and Sons can start the fence in March, for $4,200.", read=False)
    said = roots("What did the fencing people say? And who won the NBA Finals?")
    assert known.back("NBA Finals 2021 winner", said) == []  # Nothing from there.
    assert known.back("Larch and Sons fence reviews", said) == ["Larch", "Sons"]
    assert known.back("fences in March 2027", said) == []  # Dates and his own words.
    assert known.back("4,200 dollars", said) == ["200"]
    assert known.back("fence contractor merger", said) == []
    # An answer that has read what was said could say it in other words. Those stay as well.
    known.take("They may be bought by Alder Fencing.")
    assert known.back("fence contractor merger news", said) == ["contractor", "merger"]
    assert known.back("latest fence prices this week", said) == []


@pytest.mark.parametrize(
    ("asked", "said", "named"),
    [
        ("They named a firm. Shall I search the web for Larch and Sons?", "Yes, please.", True),
        ("It was Larch and Sons.\nWant me to look Larch and Sons up online?", "Sure", True),
        ("Shall I search the web for Larch and Sons?", "No, don't.", False),
        ("Shall I search the web for Larch and Sons?", "Yes, but not now.", False),
        ("Shall I search the web for Larch and Sons?", "What did they ask for?", False),
        ("Shall I read you the part about Larch and Sons?", "Yes.", False),
        ("Shall I search the web for Larch and Sons? Then I'll run the lookup.", "Yes.", True),
        ("Shall I search the web? Not yet for Larch and Sons. It's late. Bye.", "Yes.", False),
        ("It was Larch and Sons. Shall I search the web?", "Yes.", True),
        ("It was Larch and Sons. I can look them up, just say the word.", "Yeah, do it.", True),
        ("It was Larch and Sons. I couldn't search the web for them.", "Okay.", False),
    ],
)
def test_a_yes_lets_out_what_was_asked_for(asked: str, said: str, named: bool) -> None:
    assert ("larch" in roots(agreed(asked, said))) is named


def test_a_list_or_an_empty_search_tells_nothing() -> None:
    def info(tool: str, result: str, status: str = "done", **more: Any) -> dict[str, Any]:
        step = {"kind": "transcript", "tool": tool, "status": status, "result": result}
        return {"steps": [step], **more}

    assert not kept.spoken(info("list_recordings", "2 recordings", recordings=True))
    assert not kept.spoken(info("search_transcripts", "No matches"))
    assert not kept.spoken(info("read_transcript", "Not found", "failed"))
    assert kept.spoken(info("search_transcripts", "Team sync"))
    assert kept.spoken(info("read_transcript", "Team sync"))
    assert kept.spoken({"recordings": True, "steps": [{"kind": "project", "status": "done"}]})
    assert not kept.spoken({})


async def steps(app: FastAPI, client: httpx.AsyncClient, chat: str, words: str, parent: Any) -> Any:
    run = await say(app, client, chat, words, parent)
    assert run.message.status == "complete", run.message.error
    return run.message, [(s.tool, s.status, s.result) for s in run.message.agent.steps]


async def test_a_list_of_recordings_leaves_the_web_open(
    chat_app: App,  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    await seed(app)
    chat = await new_chat(client, True)
    # It looks at the list for no reason, and is told where else to look.
    runtime.state.steps = [
        ("list_recordings", {}),
        ("web_search", {"query": "NBA Finals 2021 winner"}),
        "The Bucks did [1].",
    ]
    first, done = await steps(app, client, chat, "Who won the 2021 NBA Finals?", None)
    assert [(tool, status) for tool, status, _ in done] == [
        ("list_recordings", "done"),
        ("web_search", "done"),
    ]
    assert web == ["NBA Finals 2021 winner"]
    listed = model_calls(runtime)[1]["messages"][-1]["content"]
    assert "For news, sports and other public facts, use web_search." in listed
    assert not first.agent.recordings and not await app.state.runs.agent.read_transcripts_before(
        chat
    )
    # The names on it stay on the Mac, in this answer…
    runtime.state.steps = [
        ("list_recordings", {}),
        ("web_search", {"query": "Vendor call storage"}),
        ("web_search", {"query": "weather news"}),
        "Nothing.",
    ]
    second, done = await steps(app, client, chat, "Anything new?", first.id)
    assert done[1:] == [("web_search", "failed", BACK), ("web_search", "done", done[2][2])]
    assert web[1:] == ["weather news"]
    told = model_calls(runtime)[-2]["messages"][-1]["content"]
    assert "because of these words: Vendor, call." in told
    # …until he says them himself.
    runtime.state.steps = [
        ("list_recordings", {}),
        ("web_search", {"query": "Vendor call storage"}),
        "Nothing.",
    ]
    words = "Look up what a vendor call for storage is."
    _, done = await steps(app, client, chat, words, second.id)
    assert done[1][1] == "done" and web[2:] == ["Vendor call storage"]


async def test_what_was_said_in_a_recording_stays(
    chat_app: App,  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    await seed(app)
    chat = await new_chat(client, True)
    runtime.state.steps = [
        ("search_transcripts", {"query": "storage"}),
        ("web_search", {"query": "storage vendor shipping Friday"}),
        ("web_search", {"query": "storage supplier"}),  # The same in other words.
        ("weather", {"place": "Friday Harbor"}),
        ("web_search", {"query": "current storage prices 2026"}),
        "The vendor ships on Friday [1]. Shall I search the web for Vendor Harbor?",
    ]
    first, done = await steps(app, client, chat, "What about the storage order?", None)
    assert [(tool, status) for tool, status, _ in done] == [
        ("search_transcripts", "done"),
        ("web_search", "failed"),
        ("web_search", "failed"),
        ("weather", "failed"),
        ("web_search", "done"),
    ]
    assert web == ["current storage prices 2026"]
    assert await app.state.runs.agent.read_transcripts_before(chat)
    # The answer has some of its words. They stay in later ones, and what's new goes out.
    runtime.state.steps = [
        ("web_search", {"query": "vendor ships Friday"}),
        ("web_search", {"query": "NBA Finals winner"}),
        "The Bucks [1].",
    ]
    second, done = await steps(app, client, chat, "Who won the Finals?", first.id)
    assert [status for _, status, _ in done] == ["failed", "failed"]  # No "NBA" from him.
    runtime.state.steps = [("web_search", {"query": "NBA Finals winner"}), "The Bucks [1]."]
    _, done = await steps(app, client, chat, "Who won the Finals?", first.id)
    assert done[0][1] == "done" and web[1:] == ["NBA Finals winner"]
    # He says yes to what the answer closed with.
    runtime.state.steps = [("web_search", {"query": "Vendor Harbor"}), "Found it [1]."]
    _, done = await steps(app, client, chat, "Yes, please.", first.id)
    assert done[0][1] == "done" and web[2:] == ["Vendor Harbor"]
    # Or he has let recordings out altogether, in Settings.
    await client.patch("/api/settings", json={"transcription.block_web": False})
    runtime.state.steps = [("web_search", {"query": "vendor ships Friday"}), "Found it [1]."]
    _, done = await steps(app, client, chat, "Who won the Finals?", first.id)
    assert done[0][1] == "done" and web[3:] == ["vendor ships Friday"]


SMALL = [
    "Long day.",
    "Same as always.",
    "Good, you?",
    "Pretty good, just tired.",
    "Not much, what about you?",
    "How are you doing, today?",
    "Could be better.",
    "Long day at work.",
    talk.cut("and then it") + "\n\nThanks, that's nice.",
]
ASKS = [
    "Yes.",
    "Sure, go ahead.",
    "Was it good?",
    "How long was it?",
    "Was it long",
    "Any news?",
    "Meetings all day.",
    "Who won the game last night?",
    "Is it cold out?",
    "¿Qué dijo Priya?",
    "No, the other one.",
    "",
]


def test_small_talk_is_told_apart() -> None:
    assert [words for words in SMALL if not small_talk(words)] == []
    assert [words for words in ASKS if small_talk(words)] == []


async def test_small_talk_looks_nothing_up(
    chat_app: App,  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    await seed(app)
    chat = await new_chat(client, True)
    runtime.state.steps = [("list_recordings", {}), "All good here."]
    message, done = await steps(app, client, chat, "Good, you?", None)
    assert message.content == "All good here." and done == []
    assert "only making small talk" in model_calls(runtime)[-1]["messages"][-1]["content"]
    assert (await client.get("/api/activity")).json()["items"] == [] and web == []


def test_the_model_knows_the_rule() -> None:
    assert "search the web only with words the user said in this chat" in prompt.build(
        ["web_search", "read_transcript"]
    )
