"""The daily brief: what it gathers, how it picks stories, what it writes and where it shows."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI

from app.brief import desk
from app.brief.service import best, forecast, lead, shape
from app.push import brief_line
from app.schemas import BriefInfo, BriefWeather, Message, Passage, SearchResult, Sky
from app.search import weather as live_weather
from tests import invented_news
from tests.test_chat import chat_app  # noqa: F401
from tests.test_push import Sent, device, sent  # noqa: F401
from tests.test_routines import EVERY_DAY, Clock, at, routines, settle  # noqa: F401

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
World = tuple[FastAPI, httpx.AsyncClient, Clock]


def page(title: str, site: str = "a.example", hours: float = 5, **more: Any) -> SearchResult:
    return SearchResult(
        url=f"https://{site}/{title.lower().replace(' ', '-')}",
        title=title,
        published_at=(NOW - timedelta(hours=hours)).isoformat(),
        **more,
    )


# Picking stories -------------------------------------------------------------------------


def test_one_event_is_one_story_and_wide_coverage_comes_first() -> None:
    found = desk.stories(
        [
            page("Finch model reads charts from photos", "one.example"),
            page("Larkspur 3 runs on a laptop and beats its bigger sibling", "wire.example"),
            page("Larkspur 3 beats bigger sibling on a laptop | Daily Example", "daily.example"),
            page("On a laptop, Larkspur 3 beats its sibling", "bloomberg.com"),
        ],
        "AI models",
        NOW,
    )
    assert [len(story.pages) for story in found] == [3, 1]
    # The page behind a paywall is the last one tried.
    assert [desk.host(p.url) for p in found[0].order()] == [
        "wire.example",
        "daily.example",
        "bloomberg.com",
    ]


def test_the_topics_own_words_dont_make_two_stories_one() -> None:
    found = desk.stories(
        [page("Tern console sales pass one million"), page("Tern console gets a new colour")],
        "Tern console",
        NOW,
    )
    assert len(found) == 2


def test_fresh_news_beats_shopping_unless_shopping_is_the_topic() -> None:
    rows = [
        page("The 12 best kiln deals this week"),
        page("Kiln makers open a shared school", hours=60),
        page("Kiln prices fall for a third month", hours=3),
    ]
    order = [s.pages[0].title for s in desk.stories(rows, "Kilns", NOW)]
    assert order[0] == "Kiln prices fall for a third month" and order[-1].startswith("The 12 best")
    assert desk.stories(rows, "Kiln deals", NOW)[0].pages[0].title.startswith("The 12 best")


def test_lists_and_offers_come_after_news() -> None:
    news = "Kiln school opens in the old harbour hall"
    for filler in (
        "7 Small Kiln Tips You Can Use Tonight",
        "5 Kiln Books That Every Potter Needs",
        "Grab a refurbished kiln for $54 off this week",
        "Is a kiln worth it? Here's my honest answer",
    ):
        rows = [page(filler), page("Glaze shortage ends"), page(news)]
        assert desk.stories(rows, "Kilns", NOW)[-1].pages[0].title == filler
    # A number at the start isn't a list when something happened.
    rows = [page("3 kilns shut down after a glaze fault"), page(news)]
    assert desk.stories(rows, "Kilns", NOW)[0].pages[0].title.startswith("3 kilns")


def test_stories_about_the_whole_topic_come_before_ones_that_touch_on_it() -> None:
    rows = [
        page("Kilns get cheaper across the coast"),
        page("Small electric kilns now fire at full heat"),
    ]
    order = [s.pages[0].title for s in desk.stories(rows, "Small electric kilns", NOW)]
    assert order[0] == "Small electric kilns now fire at full heat"


def test_wide_topics_offer_more_and_dont_need_their_own_name() -> None:
    rows = [
        page(f"{name} opens a workshop by the river")
        for name in ("Avery", "Blake", "Casey", "Drew", "Priya", "Mara", "Quinn", "Rowan", "Sage")
    ]
    # The names are all that tells these apart, so give each its own words.
    for index, row in enumerate(rows):
        row.title = " ".join(f"{word}{index}" for word in row.title.split())
    assert len(desk.stories(rows, "Business", NOW)) == 8
    assert len(desk.stories(rows, "Kilns", NOW)) == 5
    assert desk.score(desk.stories(rows, "Business", NOW)[0], "Business", NOW) == (
        desk.score(desk.stories(rows, "World news", NOW)[0], "World news", NOW)
    )


def test_news_pages_and_press_releases_come_last() -> None:
    news = "Kiln school opens in the old harbour hall"
    listing = page("Example Harbour News at 4 p.m.")
    release = SearchResult(
        url="https://paper.example/press-release/story/1/kiln-maker",
        title="Kiln maker unveils a new kiln",
        snippet="",
    )
    rows = [listing, release, page("Glaze shortage ends"), page(news)]
    order = [s.pages[0].title for s in desk.stories(rows, "Harbour", NOW)]
    assert set(order[2:]) == {listing.title, release.title}


def test_a_search_result_about_something_else_says_nothing() -> None:
    menu = "FACT CHECK: a look back \u00b7 How a drink shaped the season \u00b7 Where is the sleigh"
    result = page("Harbour city plans its first kiln museum", snippet=menu)
    assert desk.says(result) == ""
    result.snippet = "The museum should open by May."
    assert desk.says(result) == result.snippet


def test_what_an_earlier_brief_told_isnt_told_again() -> None:
    told = [page("Kiln prices fall for a third month", "other.example")]
    rows = [
        page("Kiln prices fall for third month in a row"),
        page("Kiln makers open a shared school"),
    ]
    assert [s.pages[0].title for s in desk.stories(rows, "Kilns", NOW, told)] == [
        "Kiln makers open a shared school"
    ]


def test_publishers_are_cut_from_headlines() -> None:
    assert desk.headline("Kiln prices fall for a third month | Example Post") == (
        "Kiln prices fall for a third month"
    )
    assert desk.headline("Kiln prices fall for a third month - Example Post") == (
        "Kiln prices fall for a third month"
    )
    assert desk.headline("Long-lasting glaze wins a prize") == "Long-lasting glaze wins a prize"
    assert desk.headline("Short | Example Post") == "Short | Example Post"
    # A section before the publisher, and a bar that's left over.
    for ending in (" | Opinion - Example Post", " | Crafts | Example Post", " | - Example Post"):
        assert desk.headline("Kiln prices fall for a third month" + ending) == (
            "Kiln prices fall for a third month"
        )


# The text --------------------------------------------------------------------------------


def test_a_loose_answer_is_put_in_the_briefs_shape() -> None:
    raw = (
        "# Daily brief\n\nBanks have until June.\n\n"
        "**data rules for banks**\n\n* **A new deadline.** It's 30 June [2]\n\n"
        "## Small AI models:\n\n1. **Larkspur 3 is out.** It fits on a laptop [1]\n---\n"
        "### Weather\n\n"
    )
    topics = ["Small AI models", "Data rules for banks", "Rooftop gardens"]
    assert shape(raw, topics) == (
        "Banks have until June.\n\n"
        "### Small AI models\n\n- **Larkspur 3 is out.** It fits on a laptop [1]\n\n"
        "### Data rules for banks\n\n- **A new deadline.** It's 30 June [2]\n\n"
        "### Rooftop gardens\n\nNothing new."
    )
    # A topic that had no stories says so, whatever the model wrote under it.
    made_up = "Lead.\n\n### Rooftop gardens\n\n- **Invented.** Not from a source."
    assert shape(made_up, ["Rooftop gardens"], {"Rooftop gardens": "Nothing new."}) == (
        "Lead.\n\n### Rooftop gardens\n\nNothing new."
    )
    # One topic without a heading: what follows the first paragraph is about it.
    assert shape("Lead.\n\n- **One.** Two [1]", ["Kilns"]) == (
        "Lead.\n\n### Kilns\n\n- **One.** Two [1]"
    )
    assert lead("Banks have until June.\n\n### Small AI models\n\n- x") == "Banks have until June."


def test_the_dash_after_a_headline_goes_and_a_minus_stays() -> None:
    lines = {
        "- **Kilns cool faster** \u2014 By half [1].": "- **Kilns cool faster.** By half [1].",
        "- **Kilns cool faster**: By a third [1].": "- **Kilns cool faster.** By a third [1].",
        "- **Kilns cool faster.** - By a third [1].": "- **Kilns cool faster.** By a third [1].",
        "  - **Will kilns last?** \u2013 Yes [1].": "- **Will kilns last?** Yes [1].",
        "- **Glaze sales fell** -5% this year [1].": "- **Glaze sales fell.** -5% this year [1].",
        "- **Only a headline** [1]": "- **Only a headline.** [1]",
        "- No headline here [1].": "- No headline here [1].",
    }
    for written, wanted in lines.items():
        assert shape(f"Lead.\n\n### Kilns\n\n{written}", ["Kilns"]).splitlines()[4] == wanted


def test_a_topic_tells_three_stories_at_most() -> None:
    text = "Lead.\n\n### Kilns\n\n" + "\n".join(
        f"- **Story {n}.** Text [{n}]." for n in range(1, 6)
    )
    assert shape(text, ["Kilns"]).splitlines()[4:] == [
        f"- **Story {n}.** Text [{n}]." for n in (1, 2, 3)
    ]


def test_passages_fit_the_topics_share_and_keep_the_pages_order() -> None:
    passages = [
        Passage(source_url="u", ord=n, text=text)
        for n, text in enumerate(["About us.", "Kilns open in June.", "Kilns cost less." * 40])
    ]
    assert [p.ord for p in best(passages, "kilns", 60)] == [0, 1]
    assert best(passages[2:], "kilns", 50)[0].text == ("Kilns cost less." * 40)[:50]
    assert best([], "kilns", 50) == []


# The weather -----------------------------------------------------------------------------


def hours(*skies: str, start: int = 7) -> list[tuple[datetime, float, Sky]]:
    zone = ZoneInfo("America/Denver")
    return [
        (datetime(2026, 12, 22, start + n, tzinfo=zone), 0.0, live_weather.sky(sky))
        for n, sky in enumerate(skies)
    ]


def test_what_changes_in_the_day_is_said_in_a_few_words() -> None:
    outlook = live_weather.outlook
    assert outlook(hours("light snow", "snow", "cloudy", "cloudy")) == "Snow until 9 AM"
    # One dry hour in between isn't the end of it.
    assert outlook(hours("rain", "cloudy", "rain", "fair", "fair")) == "Rain until 10 AM"
    assert outlook(hours("cloudy", "fog", "light rain and thunder")) == "Storms from 9 AM"
    assert outlook(hours("rain", "rain")) == "Rain all day"
    assert outlook(hours("rain", "rain", start=15)) == "Rain for the rest of the day"
    assert outlook(hours("clear sky", "partly cloudy")) == "" and outlook([]) == ""


async def test_the_card_has_the_services_own_numbers() -> None:
    answers = await invented_news.weather()("", "Denver")
    noon = datetime.now(ZoneInfo("America/Denver")).replace(hour=9, minute=10)
    card = live_weather.card(answers, noon)
    assert card and (card.place, card.source, card.fahrenheit) == (
        "Denver, CO",
        "Apple Weather",
        True,
    )
    assert (card.now, card.feels, card.condition, card.sky) == (-2.0, -6.0, "light snow", "snow")
    assert card.high is not None and card.low == -2.0 and len(card.hours) == 5
    assert live_weather.card([], noon) is None
    assert forecast(card).startswith("28° and light snow in Denver, CO")
    abroad = card.model_copy(update={"fahrenheit": False, "note": "", "high": None})
    assert forecast(abroad) == "-2° and light snow in Denver, CO."


# A whole brief ---------------------------------------------------------------------------


TOPICS = ["Small AI models", "Data rules for banks", "Rooftop gardens"]


def body(topics: list[str] | None = None, place: str = "Denver", **more: Any) -> dict[str, Any]:
    return {
        "schedule": {"days": EVERY_DAY, "time": "07:00", "tz": "UTC"},
        "settings": {"place": place, "topics": TOPICS if topics is None else topics},
        **more,
    }


@pytest.fixture
def world(routines: World) -> World:  # noqa: F811
    briefs = routines[0].state.briefs
    briefs.find, briefs.look = invented_news.find, invented_news.weather()
    briefs.open = invented_news.open_page
    return routines


async def run(world: World, day: int = 0) -> dict[str, Any]:
    app, client, clock = world
    due = at((await client.get("/api/brief")).json()["routine"]["next_run_at"])
    clock.now = due + timedelta(seconds=1)
    await app.state.routines.tick()
    await settle(app)
    return dict((await client.get("/api/brief")).json())


async def test_a_brief_is_gathered_written_and_kept_in_its_own_chat(world: World) -> None:
    app, client, _ = world
    empty = (await client.get("/api/brief")).json()
    assert empty["routine"] is None and empty["latest"] is None
    saved = await client.put("/api/brief", json=body())
    assert saved.status_code == 200
    routine = saved.json()
    assert (routine["kind"], routine["chat_title"]) == ("brief", "Daily brief")
    assert routine["brief"] == {"place": "Denver", "topics": TOPICS}

    state = await run(world)
    message = state["latest"]["message"]
    assert message["status"] == "complete", message["error"]
    text = message["content"]
    assert text.startswith("Larkspur 3 fits on a laptop, and banks have until June")
    assert [line for line in text.splitlines() if line.startswith("### ")] == [
        f"### {topic}" for topic in TOPICS
    ]
    # Two outlets with one story: the one that opened is the source. Nothing for the third
    # topic, so the model's words there are gone.
    assert "Larkspur 3 beats bigger sibling while it runs on a laptop" in text
    assert text.endswith("### Rooftop gardens\n\nNothing new.") and "made up" not in text
    assert "The 9 best laptops" not in text.split("### Data")[0].splitlines()[4]
    info = message["brief"]
    assert info["weather"]["place"] == "Denver, CO" and info["seen_at"] is None
    # The model picks from up to five stories a topic and tells three.
    assert [len(topic["sources"]) for topic in info["topics"]] == [4, 2, 0]
    assert text.split("### Data")[0].count("\n- ") == 3
    assert info["topics"][2]["problem"] == "Nothing new"
    numbers = [n for topic in info["topics"] for n in topic["sources"]]
    assert numbers == [1, 2, 3, 4, 5, 6]
    sources = {s["n"]: s for s in state["latest"]["sources"]}
    assert [n for n in numbers if sources[n]["cited"]] == [1, 2, 3, 5, 6]
    assert sources[numbers[0]]["site_name"] == "daily.example"
    steps = message["agent"]["steps"]
    assert [(s["kind"], s["detail"], s["status"], s["result"]) for s in steps] == [
        ("weather", "Denver", "done", "28 °F · Apple Weather"),
        ("news", TOPICS[0], "done", "4 stories"),
        ("news", TOPICS[1], "done", "2 stories"),
        ("news", TOPICS[2], "done", "Nothing new"),
    ]
    detail = (await client.get("/api/chats/" + routine["chat_id"])).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    # A page that follows along gets the weather before the words.
    events = [e.root for e in next(reversed(app.state.runs.runs.values())).events]
    kinds = [e.type for e in events]
    gathered = events[kinds.index("brief.gathered")].data["brief"]
    assert gathered["weather"]["place"] == "Denver, CO"
    assert kinds.index("brief.gathered") < kinds.index("text.delta")
    assert detail["messages"][0]["content"].startswith("Daily brief for ")

    # The rules and the material went out in one call, without tools.
    calls = [c for c in world_runtime(app) if "<brief day=" in json.dumps(c.get("messages", []))]
    assert len(calls) == 1 and not calls[0].get("tools")
    system, user = (m["content"] for m in calls[0]["messages"])
    assert "You write the user's daily brief" in system and "<weather>" in user
    assert 'published="' in user and "An old story" not in user
    assert 'place="Denver, CO">' in user and "page didn't open" not in user


async def test_a_page_that_doesnt_open_is_told_as_the_little_it_is(world: World) -> None:
    app, client, _ = world

    async def closed(host: Any, url: str) -> Any:
        raise ValueError("HTTP 403")

    app.state.briefs.open = closed
    await client.put("/api/brief", json=body(TOPICS[:1]))
    state = await run(world)
    calls = [c for c in world_runtime(app) if "<brief day=" in json.dumps(c.get("messages", []))]
    material = calls[0]["messages"][1]["content"]
    assert material.count("Its page didn't open: these words are all there is.") == 4
    # That note is for the model. What the user can open says only what the result said.
    passages = [p["text"] for s in state["latest"]["sources"] for p in s["passages"]]
    assert passages and not any("didn't open" in text for text in passages)
    assert "Six laboratories will publish their scores on the same test from March." in passages


def world_runtime(app: FastAPI) -> list[dict[str, Any]]:
    adapter = next(iter(app.state.registry.adapters.values()))
    return list(adapter.client._transport.app.state.captures)


async def test_each_day_starts_over_and_tells_nothing_twice(world: World) -> None:
    app, client, _ = world
    await client.put("/api/brief", json=body(TOPICS[1:]))
    first = await run(world)
    second = await run(world)
    assert second["latest"]["message"]["id"] != first["latest"]["message"]["id"]
    # The same news the next day is no news. Nothing to write up: no call to the model.
    text = second["latest"]["message"]["content"]
    assert text.startswith("A quiet day") and text.count("Nothing new.") == 2
    briefs = [c for c in world_runtime(app) if "<brief day=" in json.dumps(c.get("messages", []))]
    assert len(briefs) == 1

    # Asking about it sends the last brief and the question, not the days before.
    chat = second["routine"]["chat_id"]
    reply = await client.post(
        f"/api/chats/{chat}/messages",
        json={
            "content": "Tell me more",
            "parent_id": second["latest"]["message"]["id"],
            "web": False,
        },
    )
    await app.state.runs.runs[reply.json()["run_id"]].task
    asked = [m["content"] for m in world_runtime(app)[-1]["messages"]]
    assert len(asked) == 4 and asked[2].startswith("A quiet day") and asked[3] == "Tell me more"

    # Making the first day's again may tell its own stories again.
    again = await client.post(
        f"/api/messages/{first['latest']['message']['id']}/regenerate", json={}
    )
    await app.state.runs.runs[again.json()["run_id"]].task
    detail = (await client.get("/api/chats/" + chat)).json()
    message = next(
        m for m in detail["messages"] if m["id"] == again.json()["assistant_message"]["id"]
    )
    assert (
        "Larkspur 3" in message["content"]
        and message["brief"]["day"] == (first["latest"]["message"]["brief"]["day"])
    )
    # Home keeps to the latest day.
    latest = (await client.get("/api/brief")).json()["latest"]["message"]
    assert latest["id"] == second["latest"]["message"]["id"]


async def test_making_it_again_without_luck_keeps_the_good_one(world: World) -> None:
    app, client, _ = world
    await client.put("/api/brief", json=body())
    good = await run(world)
    routine = (await client.put("/api/brief", json=body(["Unreachable"], place="Nowhere"))).json()
    again = await client.post(f"/api/routines/{routine['id']}/run", json={})
    assert again.status_code == 202
    await settle(app)
    state = (await client.get("/api/brief")).json()
    assert state["routine"]["last_status"] == "error"
    assert state["latest"]["message"]["id"] == good["latest"]["message"]["id"]
    # Read is read, whichever was made last.
    assert (await client.post("/api/brief/seen")).status_code == 204
    state = (await client.get("/api/brief")).json()
    assert state["latest"]["message"]["brief"]["seen_at"]


async def test_a_brief_is_late_rather_than_missed_and_failures_get_a_second_try(
    world: World,
    sent: Sent,  # noqa: F811
) -> None:
    app, client, clock = world
    await device(client)
    await client.put("/api/brief", json=body(["Unreachable"], place="Nowhere"))
    due = at((await client.get("/api/brief")).json()["routine"]["next_run_at"])
    clock.now = due + timedelta(hours=3)  # The Mac was off until ten.
    await app.state.routines.tick()
    await settle(app)
    state = (await client.get("/api/brief")).json()
    assert state["latest"]["message"]["status"] == "error"
    assert "Couldn't reach the weather" in state["latest"]["message"]["error"]["message"]
    routine = state["routine"]
    assert routine["retrying"] and at(routine["next_run_at"]) == clock.now + timedelta(minutes=10)
    assert sent.calls == []  # Not worth waking anyone: it's tried again first.

    denver = invented_news.weather()
    app.state.briefs.look = lambda base, place: denver(base, "Denver")
    clock.now += timedelta(minutes=10, seconds=1)
    await app.state.routines.tick()
    await settle(app)
    state = (await client.get("/api/brief")).json()
    message = state["latest"]["message"]
    assert message["status"] == "complete" and not state["routine"]["retrying"]
    assert at(state["routine"]["next_run_at"]) == due + timedelta(days=1)
    # The weather came; the news didn't, and it says so instead of "nothing new".
    assert "### Unreachable\n\nCouldn't look this up just now." in message["content"]
    data = json.loads(sent.calls[-1]["data"])
    assert data["title"].startswith("Your brief for ")
    assert data["url"] == f"/c/{message['chat_id']}#m-{message['id']}"
    assert data["body"].startswith("28°, snow")
    assert [r["status"] for r in state["routine"]["runs"]] == ["complete", "error"]

    # Too late to be a morning brief: skipped.
    clock.now = due + timedelta(days=1, hours=6)
    await app.state.routines.tick()
    runs = (await client.get("/api/brief")).json()["routine"]["runs"]
    assert (runs[0]["status"], runs[0]["detail"]) == ("skipped", "Aether wasn't running then.")


async def test_the_weather_alone_needs_no_model(world: World) -> None:
    app, client, _ = world
    await client.put("/api/brief", json=body([]))
    message = (await run(world))["latest"]["message"]
    assert message["content"].startswith("28° and light snow in Denver, CO")
    assert not [c for c in world_runtime(app) if c.get("messages")]


async def test_settings_are_checked_changed_and_kept_when_the_brief_is_removed(
    world: World,
) -> None:
    app, client, _ = world
    assert (await client.put("/api/brief", json=body([], place=" "))).status_code == 422
    assert (await client.put("/api/brief", json=body(["x" * 81]))).status_code == 422
    assert (
        await client.put("/api/brief", json=body([str(n) for n in range(7)]))
    ).status_code == 422
    first = (await client.put("/api/brief", json=body([" Kilns ", "kilns", ""]))).json()
    assert first["brief"]["topics"] == ["Kilns"]
    paused = (await client.put("/api/brief", json=body(enabled=False))).json()
    assert paused["id"] == first["id"] and paused["next_run_at"] is None
    await client.put("/api/brief", json=body())
    state = await run(world)
    await client.post("/api/brief/seen")
    seen = (await client.get("/api/brief")).json()["latest"]["message"]
    assert seen["brief"]["seen_at"] and seen["id"] == state["latest"]["message"]["id"]
    # Removed and set up again, it goes on in the same chat.
    assert (await client.delete("/api/routines/" + first["id"])).status_code == 204
    assert (await client.get("/api/brief")).json()["routine"] is None
    again = (await client.put("/api/brief", json=body())).json()
    assert again["chat_id"] == first["chat_id"] and again["id"] != first["id"]


async def test_the_setup_starts_from_what_the_user_asked_about(world: World) -> None:
    app, client, _ = world
    store = app.state.store
    conn = (await client.get("/api/connections")).json()[0]["id"]
    titles = ["Kiln Prices This Winter", "Weather in Denver", "Garden Shed Plans"]
    for index, title in enumerate(titles):
        chat = (
            await client.post("/api/chats", json={"connection_id": conn, "model_id": "fake-chat"})
        ).json()["id"]
        web = '{"status":"used"}' if index < 2 else None
        await store.execute(
            "INSERT INTO messages(id,chat_id,role,content,status,web_json,created_at,updated_at) "
            "VALUES (?,?,'assistant','x','complete',?,?,?)",
            (f"m{index}", chat, web, "2026-12-22", "2026-12-22"),
        )
        await store.execute(
            "UPDATE chats SET title=?,title_source='auto' WHERE id=?", (title, chat)
        )
    from app.db import activity

    await activity.record(store, "m1", "weather", "read", "Denver", "done", None, 1.0)
    state = (await client.get("/api/brief")).json()
    # A chat's title is no topic, and one tap would send it to a search engine.
    assert (state["place"], state["topics"]) == ("Denver", [])


def test_the_lock_screen_gets_the_weather_and_the_first_sentence() -> None:
    message = Message(
        id="m",
        chat_id="c",
        role="assistant",
        content="Banks have until **June** [1].\n\n### Data\n\n- x",
        status="complete",
        created_at="",
        brief=BriefInfo(day="2026-12-22"),
    )
    assert brief_line(message) == "Banks have until June ."
    assert message.brief
    message.brief.weather = BriefWeather(place="Denver", source="s", now=-2, condition="Light snow")
    message.brief.topics = [{"topic": "Data"}]  # type: ignore[list-item]
    assert brief_line(message) == "28°, light snow. Banks have until June ."
