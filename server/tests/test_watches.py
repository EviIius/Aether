"""Watches: "tell me when…". Silent until it happens, and honest when a page can't be read."""

import asyncio
import json
import re
import threading
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.errors import AppError
from app.search.extract import Page
from app.search.fetch import RawPage
from app.watch import look, reading, render, shop, words
from app.watch.service import MOST, Quiet
from tests.invented_shop import BIKE, CLASS, VOTE, WHAT, Shop, public, story
from tests.test_chat import chat_app  # noqa: F401
from tests.test_push import Sent, device, sent  # noqa: F401
from tests.test_routines import Clock, at, routines, settle  # noqa: F401

World = tuple[FastAPI, httpx.AsyncClient, Clock, Shop]
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


# What a page says about price and stock ------------------------------------------------------


def ld(data: Any) -> str:
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


def test_a_shops_own_data_says_what_it_costs_and_whether_there_is_any() -> None:
    offer = {"@type": "Offer", "price": 449, "priceCurrency": "USD", "availability": "OutOfStock"}
    product = {"@type": "Product", "name": "Harbor 2 &amp; stand", "offers": offer}
    assert shop.facts(ld(product)) == ["Harbor 2 & stand: Out of stock, 449 USD"]
    # Deep in a graph, a list of kinds, one offer for each variant, prices in a specification.
    variants = [
        {**offer, "name": "Harbor 2, blue", "availability": "https://schema.org/InStock"},
        {**offer, "name": "Harbor 2, red", "availability": "http://schema.org/PreOrder"},
        {**offer, "name": "Harbor 2, red", "availability": "http://schema.org/PreOrder"},
        {
            "name": "Harbor 2, used",
            "priceSpecification": [{"price": "299.00", "priceCurrency": "EUR"}],
            "availability": "https://schema.org/LimitedAvailability",
        },
    ]
    graph = {"@graph": [{"@type": "WebPage"}, {"@type": ["Product", "Thing"], "offers": variants}]}
    assert shop.facts(ld(graph)) == [
        "Harbor 2, blue: In stock, 449 USD",
        "Harbor 2, red: For pre-order, 449 USD",
        "Harbor 2, used: Few left, 299.00 EUR",
    ]
    group = {"@type": "AggregateOffer", "lowPrice": "12.50", "priceCurrency": "USD"}
    assert shop.facts(ld({"@type": "Product", "name": "Glaze", "offers": group})) == [
        "Glaze: 12.50 USD"
    ]


def test_without_that_its_meta_tags_do_and_broken_data_says_nothing() -> None:
    tags = (
        '<meta property="og:title" content="Harbor 2"><meta property="product:availability" '
        'content=\'instock\'><meta content="449.00" property="product:price:amount">'
        '<meta property="product:price:currency" content="USD">'
    )
    assert shop.facts(tags) == ["Harbor 2: In stock, 449.00 USD"]
    broken = '<script type="application/ld+json">{"@type": "Product", </script>'
    assert shop.facts(broken + tags) == ["Harbor 2: In stock, 449.00 USD"]
    assert shop.facts("<p>In stock</p>") == []
    assert shop.facts(ld({"@type": "Product", "name": "Seen", "offers": {"@type": "Offer"}})) == []


# What changed --------------------------------------------------------------------------------


def page(text: str, facts: list[str] | None = None) -> tuple[Page, list[str]]:
    return Page(BIKE, "Larch 250", "Larch", None, text), facts or []


def test_clocks_and_ages_arent_a_change_and_only_what_changed_is_shown() -> None:
    before = "Sold out. Free returns within 30 days.\nUpdated 3 hours ago at 10:05 AM"
    first = look.at_page(BIKE, WHAT, *page(before, ["Larch 250: Out of stock, 3690 USD"]), "")
    assert not first.same and first.changes == []
    later = before.replace("3 hours ago at 10:05 AM", "4 hours ago at 11:05 AM")
    again = look.at_page(
        BIKE, WHAT, *page(later, ["Larch 250: Out of stock, 3690 USD"]), first.text
    )
    assert again.same and again.changes == []
    now = later.replace("Sold out.", "Add to cart.")
    changed = look.at_page(BIKE, WHAT, *page(now, ["Larch 250: In stock, 3690 USD"]), first.text)
    assert not changed.same
    assert changed.changes == [
        "- Larch 250: Out of stock, 3690 USD",
        "- Sold out.",
        "+ Larch 250: In stock, 3690 USD",
        "+ Add to cart.",
    ]
    # What the shop's own data says comes first in what the model reads.
    assert changed.pages[0][1][0].text.startswith("For sale here, as the shop's own data says:")


def test_a_change_far_down_a_long_page_counts_and_the_likeliest_ones_are_shown() -> None:
    lines = [f"Line {n} is about something else entirely, number {n}." for n in range(900)]
    lines[800] = "The Larch 250 is sold out."
    first = look.at_page(BIKE, WHAT, *page("\n".join(lines)), "")
    assert sum(len(p.text) for p in first.pages[0][1]) <= look.PART + 100
    moved = [f"{line} Today." if n % 30 == 0 else line for n, line in enumerate(lines)]
    moved[800] = "The Larch 250 can be ordered."
    changes = look.at_page(BIKE, WHAT, *page("\n".join(moved)), first.text).changes
    assert "- The Larch 250 is sold out." in changes
    assert "+ The Larch 250 can be ordered." in changes
    assert len(changes) <= 2 * look.LINES


SHOP = """<!doctype html><html><head><title>Harbor 2 | Example Shop</title></head><body>
<header><nav><a>Home</a><a>Consoles</a></nav><a>Cart (0)</a></header>
<main><div class="badge">Sold out</div><h1>Harbor 2</h1><p><span>$449</span><span>.00</span></p>
<form><select><option>Blue: sold out</option><option>Red: 3 left</option></select>
<button disabled><span>Add to cart</span></button><input type="submit" value="Notify me"></form>
<p style="display: none">Only 2 left!</p><div hidden>Holiday price $399</div>
<table><tr><th>Date</th><th>Show</th></tr><tr><td><div>May 12</div></td><td><p>Harbor
<b>Lights</b></p></td><td>Sold out</td></tr></table>
<ul><li><h3>Glaze class</h3><p>Opens soon.</p></li><li>Kiln class</li></ul></main>
<aside>More expected on January 9</aside><footer>Returns within 30 days</footer>
<script>var stock = "in stock"</script></body></html>"""


async def test_the_small_words_of_a_page_count_and_a_row_stays_together() -> None:
    raw = RawPage("https://shop.example/h2", SHOP.encode(), "text/html; charset=utf-8")
    found, facts = await reading.words_of(raw)
    assert (found.title, facts) == ("Harbor 2 | Example Shop", [])
    assert found.text.split("\n\n") == [
        "Sold out",
        "Harbor 2",
        "$449.00",
        "Blue: sold out",
        "Red: 3 left",
        "Add to cart (button, turned off)",
        "Notify me (button)",
        "Date | Show",
        "May 12 | Harbor Lights | Sold out",
        "Glaze class | Opens soon.",
        "Kiln class",
        "More expected on January 9",
    ]
    # "Sold out" and "Add to cart" are both in it: only a browser knows which one it shows.
    assert reading.torn(found, facts) and not reading.torn(found, ["Harbor 2: Sold out, 449 USD"])
    # Or the shop's own data says something else than the page does.
    assert reading.torn(found, ["Harbor 2: In stock, 449 USD"])
    found.text = "Harbor 2\n\nAdd to cart (button)"
    assert reading.torn(found, ["Harbor 2: Out of stock, 449 USD"])
    assert not reading.torn(found, ["Harbor 2: In stock, 449 USD"]) and not reading.torn(found, [])


async def test_a_page_of_one_line_is_fine_and_one_without_words_isnt() -> None:
    line = "<title>Hall</title><p>The harbor hall is closed until March 3.</p>".encode("latin-1")
    found, _ = await reading.words_of(RawPage("https://a.example/", line, "text/html"))
    assert (found.title, found.text) == ("Hall", "The harbor hall is closed until March 3.")
    french = "<p>Le vélo est épuisé, il revient en mars avec un panier.</p>".encode("latin-1")
    raw = RawPage("https://a.example/", french, "text/html; charset=iso-8859-1")
    assert "est épuisé" in (await reading.words_of(raw))[0].text
    # A shop's page can have too little text to read, and still say what's in stock.
    offer = {"@type": "Offer", "price": "449", "availability": "https://schema.org/SoldOut"}
    html = "<div id=app></div>" + ld({"@type": "Product", "name": "Harbor 2", "offers": offer})
    raw = RawPage("https://shop.example/h2", html.encode(), "text/html")
    found, facts = await reading.words_of(raw)
    assert facts == ["Harbor 2: Sold out, 449"] and found.title == "Harbor 2"
    for empty in ("<div id=app></div>", "<p>Please enable JavaScript to go on, thank you.</p>"):
        with pytest.raises(ValueError, match="JavaScript|readable"):
            await reading.words_of(RawPage("https://a.example/", empty.encode(), "text/html"))


async def test_a_page_that_asks_who_you_are_isnt_the_page() -> None:
    for title, words_there in (
        ("Just a moment...", "Checking your browser before accessing shop.example."),
        ("Shop", "Press & Hold to confirm you are a human and not a bot, please."),
        ("Access denied", "You don't have permission to see this page on this server."),
    ):
        html = f"<title>{title}</title><p>{words_there}</p>"
        with pytest.raises(ValueError, match="blocked") as caught:
            await reading.words_of(RawPage("https://shop.example/", html.encode(), "text/html"))
        assert words.reason(str(caught.value)) == "the site doesn't let Aether in"
    # An article about them is one.
    about = "<p>" + "How a captcha tells people from programs, and why it often fails. " * 40
    assert (await reading.words_of(RawPage("https://a.example/", about.encode(), "text/html")))[0]


async def test_a_page_is_opened_in_a_browser_when_that_can_help(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    drawn: list[str] = []

    async def fetched(url: str) -> RawPage:
        if "gone" in url:
            raise ValueError("HTTP 404")
        if "shop" in url:
            return RawPage(url, SHOP.encode(), "text/html")
        raise ValueError("HTTP 403")

    async def draw(url: str, signs: str) -> RawPage:
        drawn.append(url)
        if "broken" in url:
            raise ValueError("timed out")
        words_shown = "The harbor hall opens on March 3 and closes on May 9."
        return RawPage(url, f"<main><p>{words_shown}</p></main>".encode(), "text/html")

    monkeypatch.setattr(reading, "read_network", fetched)
    monkeypatch.setattr(render, "drawn", draw)
    # The site refuses what isn't a browser.
    found, _, browser = await reading.read_page("https://a.example/hall")
    assert browser and "March 3" in found.text
    # The page is gone: a browser wouldn't change that.
    with pytest.raises(ValueError, match="404"):
        await reading.read_page("https://a.example/gone")
    assert drawn == ["https://a.example/hall"]
    # In stock or sold out? The browser knows; without it, what was read has to do.
    _, _, browser = await reading.read_page("https://shop.example/h2")
    assert browser and len(drawn) == 2
    found, _, browser = await reading.read_page("https://shop.example/broken")
    assert not browser and "Sold out" in found.text
    with pytest.raises(ValueError, match="timed out"):
        await reading.read_page("https://a.example/broken")


async def test_the_browser_only_reaches_public_addresses_and_loads_no_pictures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def address(url: str) -> None:
        if "inside" in url or "127." in url:
            raise ValueError("not a public address")

    monkeypatch.setattr(render, "_public_address", address)
    guard, did = render.Guard(), []

    class Route:
        async def abort(self, reason: str) -> None:
            did.append("stopped")

        async def continue_(self) -> None:
            did.append("went")

    async def ask(url: str, kind: str = "script") -> str:
        await guard(Route(), SimpleNamespace(url=url, resource_type=kind))  # type: ignore[arg-type]
        return did[-1]

    assert await ask("https://shop.example/app.js") == "went"
    for url, kind in (
        ("https://shop.example/photo.jpg", "image"),
        ("http://shop.example/app.js", "script"),
        ("https://shop.example:8443/app.js", "script"),
        ("https://inside.example/status", "fetch"),
        ("https://127.0.0.1/", "fetch"),
        ("file:///etc/passwd", "document"),
        ("ws://shop.example/", "websocket"),
    ):
        assert await ask(url, kind) == "stopped", url
    with pytest.raises(ValueError, match="public"):
        await render.drawn("https://inside.example/")


async def test_a_real_browser_reads_what_the_page_shows(monkeypatch: pytest.MonkeyPatch) -> None:
    """In headless Chromium, on an invented page of this machine. Skipped without it."""
    asked: list[str] = []
    html = """<!doctype html><title>Harbor 2</title><style>.off { display: none }</style>
<main><h1>Harbor 2</h1><p id="sold">Sold out</p><p id="buy" class="off">Add to cart</p>
<p id="price"></p><p style="opacity: 0">Slides in later</p><img src="/photo.jpg"></main>
<script type="application/ld+json">{"@type": "WebPage", "name": "Harbor 2"}</script>
<script>setTimeout(() => { sold.className = "off"; buy.className = ""; price.textContent = "$449";
fetch("/stock.json").catch(() => 0); fetch("http://localhost:9/secret").catch(() => 0) }, 150)
</script>"""

    # Everything has loaded long before it says whether it can be bought.
    late = """<title>Harbor 2</title><main><h1>Harbor 2, a folding bike</h1><p>$449.00</p>
<p id="buy"></p></main>
<script>setTimeout(() => { buy.textContent = "Out of stock" }, 1800)</script>"""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - the stdlib's name.
            asked.append(self.path)
            self.send_response(404 if self.path == "/gone" else 200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write((late if self.path == "/late" else html).encode())

        def log_message(self, *_: Any) -> None:
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    here = f"http://127.0.0.1:{httpd.server_address[1]}"
    refused: list[str] = []

    async def public(self: render.Guard, url: str) -> bool:
        if not url.startswith(here):
            refused.append(url)
        return url.startswith(here)

    monkeypatch.setattr(render.Guard, "public", public)
    try:
        try:
            raw = await render.drawn(here + "/h2")
        except ValueError as exc:
            pytest.skip(f"No Chromium here: {exc}")
        found, _ = await reading.words_of(raw)
        assert found.text.split("\n\n") == ["Harbor 2", "Add to cart", "$449", "Slides in later"]
        assert "application/ld+json" in raw.data.decode()
        assert "/stock.json" in asked and "/photo.jpg" not in asked
        assert "http://localhost:9/secret" in refused
        with pytest.raises(ValueError, match="HTTP 404"):
            await render.drawn(here + "/gone")
        found, _ = await reading.words_of(await render.drawn(here + "/late", reading.SIGNS))
        assert found.text.split("\n\n") == ["Harbor 2, a folding bike", "$449.00", "Out of stock"]
    finally:
        httpd.shutdown()


# What was asked ------------------------------------------------------------------------------


HALL = "www.harbor.example/hall"


@pytest.mark.parametrize(
    ("text", "what", "url", "every", "once"),
    [
        (f"{WHAT}: {BIKE}", WHAT, BIKE, None, False),
        (f"{WHAT}, see {BIKE}.", WHAT, BIKE, None, False),
        (f"{WHAT}\n{BIKE}\n(check every 15 minutes)", WHAT, BIKE, 15, False),
        (f"{BIKE} tell me when it's back.", "Tell me when it's back", BIKE, None, False),
        (
            f"Check {BIKE} every 15 minutes and tell me when it's back",
            "Check this page and tell me when it's back",
            BIKE,
            15,
            False,
        ),
        (f"Tell me when it opens, at {HALL}.", "Tell me when it opens", HALL, None, False),
        (
            f"Tell me once an hour if {HALL} changes",
            "Tell me if this page changes",
            HALL,
            60,
            False,
        ),
        (
            "Tell me when https://a.example/daily changes",
            None,
            "https://a.example/daily",
            None,
            False,
        ),
        ("Let me know when next.js 17 is out, only once", None, None, None, True),
        ("Look every 5 minutes for tickets (just once)", "For tickets", None, 15, True),
        ("Tell me daily about the bridge", "Tell me about the bridge", None, 1440, False),
        ("Tell me every 2 hours if it rains", "Tell me if it rains", None, 120, False),
        ("Tell me when the lights are on", "Tell me when the lights are on", None, None, False),
        (BIKE, words.ANYTHING, BIKE, None, False),
        ("Write to me@larch.example when it's in", None, None, None, False),
    ],
)
def test_what_where_and_how_often_from_a_message(
    text: str, what: str | None, url: str | None, every: int | None, once: bool
) -> None:
    wanted = what or text.replace(url or "\0", "this page").removesuffix(", only once")
    assert words.asked(text) == words.Asked(wanted, url, every, once)


# News ----------------------------------------------------------------------------------------


def test_only_news_about_it_that_wasnt_there_is_new() -> None:
    rows = [
        story("Council debates Elm Street bike lane for three hours", "40 people spoke."),
        story("Elm Street bakery wins a prize", "For its bread."),
        story("Harbor council buys a boat", "It is blue."),
    ]
    topic = "Elm Street bike lane council"
    fresh, titles = look.in_the_news(rows, topic, [], NOW)
    assert [page.title for page in fresh] == [rows[0].title]
    assert len(titles) == 3
    again, _ = look.in_the_news(rows, topic, titles, NOW)
    assert again == []
    # Nearly the same headline, and the one that's waited for.
    rows.append(story("Council approves Elm Street bike lane after three hours", "7 to 2."))
    rows.append(story("Council debates Elm Street bike lane for three hours | Example Post", ""))
    fresh, titles = look.in_the_news(rows, topic, titles, NOW)
    assert [page.title for page in fresh] == [rows[3].title] and len(titles) == 4
    # Both at the first look: both are shown.
    fresh, _ = look.in_the_news(rows[:4], topic, [], NOW)
    assert {page.title for page in fresh} == {rows[0].title, rows[3].title}


# The model's words -----------------------------------------------------------------------------


def test_the_models_lines_are_read_however_theyre_written() -> None:
    seen = words.verdict(
        "**NOW:** In stock, $3,590 [1]\n\n- **TELL:** Yes\nHEAD: back in stock.\n"
        "SAY: It's back at $3,590 [1].\nDelivery takes 5 days 【1】.",
        1,
    )
    assert seen == words.Verdict(
        "In stock, $3,590",
        True,
        "Back in stock",
        "It's back at $3,590. Delivery takes 5 days [1].",
    )
    # One source: its label once, at the end, also when the model gave none. With more, each
    # where it was put; the label of one that isn't there goes.
    alone = words.verdict("NOW: Open\nTELL: yes\nHEAD: Open\nSAY: It opened today.", 1)
    assert alone and alone.say == "It opened today [1]."
    two = words.verdict("NOW: ?\nTELL: yes\nHEAD: Open\nSAY: It's open [2]. Until May [4].", 2)
    assert two and two.say == "It's open [2]. Until May."
    # "Yes" without a word to say isn't news, and no answer is no answer.
    empty = words.verdict("NOW: Open\nTELL: yes", 1)
    assert empty and not empty.tell and empty.head == "Open"
    assert words.verdict("I think it's in stock.", 1) is None
    assert words.verdict("NOW: Open", 1) is None
    for line in ("NOW: ?", "NOW: ? [1]", "NOW: The page doesn't say"):
        unsaid = words.verdict(line + "\nTELL: no", 1)
        assert unsaid and unsaid.unsaid, line


def test_a_watch_gets_a_name_and_search_words_or_keeps_the_users_own() -> None:
    assert words.setup("TITLE: Larch 250 stock\nSEARCH: Larch 250 restock", WHAT) == (
        "Larch 250 stock",
        "Larch 250 restock",
    )
    assert words.setup("Sure, I'll watch it.", WHAT) == ("", WHAT)


# A whole watch -----------------------------------------------------------------------------------


@pytest.fixture
async def world(
    routines: tuple[FastAPI, httpx.AsyncClient, Clock],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[World]:
    app, client, clock = routines
    invented = Shop()

    monkeypatch.setattr("app.watch.service._public_address", public)
    app.state.watches.read, app.state.watches.news = invented.read, invented.news
    yield app, client, clock, invented


def body(what: str = WHAT, url: str | None = BIKE, **more: Any) -> dict[str, Any]:
    settings = {"what": what, "url": url, "once": more.pop("once", False)}
    return {"settings": settings, "every": 60, "tz": "UTC", **more}


async def quiet(app: FastAPI) -> None:
    """Until the looks and answers under way are done."""
    await settle(app)
    await asyncio.gather(*app.state.watches.tasks, return_exceptions=True)
    await settle(app)


async def make(world: World, **more: Any) -> dict[str, Any]:
    app, client, _, _ = world
    made = await client.post("/api/watches", json=body(**more))
    assert made.status_code == 201, made.text
    await quiet(app)
    return await state(world, made.json()["id"])


async def state(world: World, identifier: str) -> dict[str, Any]:
    rows = (await world[1].get("/api/routines")).json()
    return dict(next(r for r in rows if r["id"] == identifier))


async def due(world: World, identifier: str) -> dict[str, Any]:
    """The next look, on its time."""
    app, _, clock, _ = world
    clock.now = at((await state(world, identifier))["next_run_at"]) + timedelta(seconds=1)
    await app.state.routines.tick()
    await quiet(app)
    return await state(world, identifier)


async def said(world: World, watch: dict[str, Any]) -> list[dict[str, Any]]:
    detail = (await world[1].get("/api/chats/" + watch["chat_id"])).json()
    return [m for m in detail["messages"] if m["role"] == "assistant"]


def asked(world: World) -> list[str]:
    """What the model was sent for watches."""
    adapter = next(iter(world[0].state.registry.adapters.values()))
    calls = adapter.client._transport.app.state.captures
    return [
        c["messages"][-1]["content"]
        for c in calls
        if c.get("messages") and "You watch something" in str(c["messages"][0]["content"])
    ]


async def test_a_watch_says_how_it_stands_then_nothing_until_it_happens(
    world: World,
    sent: Sent,  # noqa: F811
) -> None:
    app, client, clock, larch = world
    await device(client)
    watch = await make(world)
    assert (watch["kind"], watch["prompt"]) == ("watch", WHAT)
    assert watch["schedule"]["every"] == 60
    assert at(watch["next_run_at"]) == clock.now + timedelta(minutes=60)
    assert watch["chat_title"] == "Larch 250 is back in stock"
    assert watch["watch"]["now"] == "Out of stock, $3,690" and not watch["watch"]["looking"]
    assert watch["watch"]["told_at"] is None and watch["watch"]["checked_at"]
    assert "text" not in watch["watch"]  # What it compares with stays on the server.

    [first] = await said(world, watch)
    assert first["status"] == "complete"
    assert first["content"] == (
        "I'm watching larch.example for this. Right now: Out of stock, $3,690. [1]\n\n"
        "I'll look every hour, and tell you here and on your phone when it happens."
    )
    assert first["watch"] == {"first": True, "what": WHAT, "now": "Out of stock, $3,690"}
    [step] = first["agent"]["steps"]
    assert (step["kind"], step["detail"], step["status"]) == ("read", BIKE, "done")
    detail = (await client.get("/api/chats/" + watch["chat_id"])).json()
    [source] = detail["sources"][first["id"]]
    assert source["url"] == BIKE and source["cited"]
    question = detail["messages"][0]
    assert (question["content"], question["tool"]) == (f"{WHAT}\n{BIKE}", "watch")
    assert detail["chat"]["title"] == watch["chat_title"]
    pushes = len(sent.calls)  # The user was there when it began.
    assert pushes == 0 and len(asked(world)) == 1

    # The same page: the model isn't even asked.
    watch = await due(world, watch["id"])
    assert len(await said(world, watch)) == 1 and len(asked(world)) == 1
    assert at(watch["next_run_at"]) == clock.now + timedelta(minutes=60)
    # Something else on the page changes: the model says it isn't that.
    larch.others = "Moss Carrier, $2,790."
    watch = await due(world, watch["id"])
    assert len(asked(world)) == 2 and len(await said(world, watch)) == 1
    assert "+ You may also like: Moss Carrier, $2,790." in asked(world)[-1]
    assert re.search(
        r"How it stood the last time, today at .*: Out of stock, \$3,690\n", asked(world)[-1]
    )

    # It's back.
    larch.stock, larch.price = "InStock", "3590.00"
    watch = await due(world, watch["id"])
    messages = await said(world, watch)
    assert len(messages) == 2 and len(sent.calls) == 1
    told = messages[-1]
    assert told["content"] == (
        "**Back in stock.** The Larch 250 is in stock at $3,590. Delivery takes 5 to 8 days [1]."
    )
    assert told["watch"] == {"first": False, "what": WHAT, "now": "In stock, $3,590"}
    assert told["parent_id"] == first["id"] and told["status"] == "complete"
    detail = (await client.get("/api/chats/" + watch["chat_id"])).json()
    assert detail["chat"]["current_leaf_id"] == told["id"]
    push = json.loads(sent.calls[0]["data"])
    assert push["title"] == "Larch 250 is back in stock: Back in stock"
    assert push["body"] == "The Larch 250 is in stock at $3,590. Delivery takes 5 to 8 days."
    assert push["url"] == f"/c/{watch['chat_id']}#m-{told['id']}"
    assert watch["enabled"] and watch["watch"]["told_at"] == watch["watch"]["checked_at"]
    assert [r["message_id"] for r in watch["runs"]] == [told["id"], first["id"]]
    assert [(r["status"], r["detail"]) for r in watch["runs"]] == [
        ("complete", "Back in stock"),
        ("complete", None),
    ]

    # Once is enough: it's still in stock. Out again is no news either, and back again is.
    larch.price = "3690.00"
    await due(world, watch["id"])
    larch.stock = "OutOfStock"
    await due(world, watch["id"])
    assert len(await said(world, watch)) == 2
    larch.stock = "InStock"
    await due(world, watch["id"])
    assert len(await said(world, watch)) == 3 and len(sent.calls) == 2


async def test_what_it_told_waits_on_home_until_its_seen(world: World) -> None:
    app, client, _, larch = world
    watch = await make(world)
    assert (await client.get("/api/inbox")).json()["count"] == 0
    larch.stock = "InStock"
    watch = await due(world, watch["id"])
    told = (await said(world, watch))[-1]
    [item] = (await client.get("/api/inbox")).json()["items"]
    assert (item["kind"], item["id"], item["text"]) == ("watch", watch["id"], "Back in stock")
    assert (item["chat_title"], item["message_id"]) == (watch["chat_title"], told["id"])
    assert watch["watch"]["alert"]["head"] == "Back in stock"
    assert item["now"] == "In stock, $3,690"
    # It's over again before it was seen: the item stays, and says so.
    larch.stock = "OutOfStock"
    await due(world, watch["id"])
    [item] = (await client.get("/api/inbox")).json()["items"]
    assert (item["text"], item["now"]) == ("Back in stock", "Out of stock, $3,690")
    assert (await client.post(f"/api/watches/{watch['id']}/seen")).status_code == 204
    assert (await client.get("/api/inbox")).json()["count"] == 0
    assert (await state(world, watch["id"]))["watch"]["alert"] is None
    assert (await client.post("/api/watches/missing/seen")).status_code == 404


async def test_told_once_and_off_until_its_switched_on_again(world: World) -> None:
    app, client, _, larch = world
    watch = await make(world, once=True)
    assert watch["enabled"] and watch["watch"]["once"]
    larch.stock = "InStock"
    watch = await due(world, watch["id"])
    told = (await said(world, watch))[-1]["content"]
    assert told.endswith("That's what you asked for, so I've stopped looking.")
    assert not watch["enabled"] and watch["next_run_at"] is None
    # On again: it looks at once, and it's still so, so there's nothing to say.
    larch.looks.clear()
    on = await client.patch(f"/api/routines/{watch['id']}", json={"enabled": True})
    assert on.json()["enabled"] and on.json()["watch"]["looking"]
    await quiet(app)
    assert larch.looks and len(await said(world, watch)) == 2


async def test_already_so_at_the_first_look(world: World) -> None:
    *_, larch = world
    larch.stock = "InStock"
    watch = await make(world)
    [first] = await said(world, watch)
    assert first["content"].startswith("**It's already so: Back in stock.** The Larch 250 is in")
    assert first["content"].endswith(
        "I'll keep looking every hour, and tell you when it happens again."
    )
    assert watch["watch"]["told_at"] and watch["enabled"]
    once = await make(world, once=True)
    assert not once["enabled"]
    assert (await said(world, once))[0]["content"].endswith("so I've stopped looking.")


async def test_a_page_that_only_a_browser_shows(world: World) -> None:
    *_, harbor = world
    watch = await make(world, what="Tell me when registration opens", url=CLASS)
    # As it's sent the page doesn't say. A browser shows more, and that says it.
    assert harbor.looks == [(CLASS, False), (CLASS, True)]
    [first] = await said(world, watch)
    assert "Right now: Dates not announced. [1]" in first["content"]
    harbor.looks.clear()
    harbor.registration = "Registration opens January 12 at 9 AM."
    watch = await due(world, watch["id"])
    assert harbor.looks == [(CLASS, True)]  # From now on it's looked at that way.
    assert (await said(world, watch))[-1]["content"].startswith("**The date is out.**")


async def test_a_page_that_never_says_it(world: World) -> None:
    *_, harbor = world
    harbor.registration = "Loading the class."
    watch = await make(world, what="Tell me when registration opens", url=CLASS)
    [first] = await said(world, watch)
    assert first["content"].startswith(
        f"I'm watching [harbor.example]({CLASS}) for this. It doesn't say how that stands right "
        "now."
    )
    assert watch["watch"]["now"] == ""


async def test_trouble_is_told_once_and_ends_when_it_works_again(world: World, sent: Sent) -> None:  # noqa: F811
    app, client, _, larch = world
    await device(client)
    larch.problem = "HTTP 503"
    watch = await make(world)
    [first] = await said(world, watch)
    assert first["content"] == (
        f"I couldn't look at [larch.example]({BIKE}): the site has a problem of its own, "
        "or doesn't let Aether in. I'll keep "
        "trying every hour. If it stays that way, change the watch and leave the address empty: "
        "then I follow the news on it instead."
    )
    assert (
        watch["watch"]["problem"] == "the site has a problem of its own, or doesn't let Aether in"
    )
    assert watch["watch"]["checked_at"] and watch["last_status"] == "complete"
    assert first["agent"]["steps"][0]["status"] == "failed"
    assert (
        watch["chat_title"] == "Larch 250 is back in stock"
    )  # Not the wish with its address, cut short.
    for _ in range(4):
        await due(world, watch["id"])
    assert len(await said(world, watch)) == 1 and not sent.calls
    # It opens: this is the first look that says something.
    larch.problem = ""
    watch = await due(world, watch["id"])
    messages = await said(world, watch)
    assert len(messages) == 2 and messages[-1]["content"].startswith("I'm watching larch.example")
    assert messages[-1]["watch"]["first"] and watch["watch"]["problem"] is None
    # Trouble later on is told after three looks, once, on the phone too.
    larch.problem = "timed out"
    await due(world, watch["id"])
    watch = await due(world, watch["id"])
    assert len(await said(world, watch)) == 2
    assert watch["watch"]["problem"] == "it took too long to open"
    for _ in range(3):
        await due(world, watch["id"])
    messages = await said(world, watch)
    assert len(messages) == 3 and messages[-1]["content"].startswith("I can't look at [larch")
    assert len(sent.calls) == 1
    assert json.loads(sent.calls[0]["data"])["title"].endswith("Can't look any more")
    # And after that it goes on as before, from how things stood.
    larch.problem, larch.stock = "", "InStock"
    watch = await due(world, watch["id"])
    assert (await said(world, watch))[-1]["content"].startswith("**Back in stock.**")


async def test_a_model_that_doesnt_answer_loses_nothing(world: World) -> None:
    app, _, _, larch = world
    watch = await make(world)
    larch.stock = "InStock"
    ask = Quiet.ask

    async def silent(self: Quiet, system: str, user: str, careful: bool = False) -> str:
        raise AppError("provider_unreachable", "Ollama isn't running.", 502)

    Quiet.ask = silent  # type: ignore[method-assign]
    try:
        watch = await due(world, watch["id"])
    finally:
        Quiet.ask = ask  # type: ignore[method-assign]
    assert watch["watch"]["problem"] == "the model didn't answer"
    assert watch["watch"]["now"] == "Out of stock, $3,690" and watch["enabled"]
    assert len(await said(world, watch)) == 1
    # Back again, it's asked about the same change.
    watch = await due(world, watch["id"])
    assert (await said(world, watch))[-1]["content"].startswith("**Back in stock.**")
    assert watch["watch"]["problem"] is None


async def test_news_is_followed_without_an_address(world: World) -> None:
    *_, city = world
    watch = await make(world, what=VOTE, url=None)
    [first] = await said(world, watch)
    assert first["content"] == (
        "I'm watching the news on city council decides on the Elm for this. There's nothing about "
        "it yet.\n\nI'll look every hour, and tell you here when it happens."
    )
    assert first["agent"]["steps"][0]["kind"] == "news" and len(asked(world)) == 0
    debate = story("City council debates Elm Street bike lane", "A vote is planned for January 12.")
    city.stories = [debate, story("Elm Street bakery wins a prize", "For its bread.")]
    watch = await due(world, watch["id"])
    assert len(await said(world, watch)) == 1 and len(asked(world)) == 1
    assert watch["watch"]["now"] == "Vote planned for January 12"
    # The same news again isn't news.
    await due(world, watch["id"])
    assert len(asked(world)) == 1
    city.stories.insert(0, story("City council approves Elm Street bike lane", "It was 7 to 2."))
    watch = await due(world, watch["id"])
    told = (await said(world, watch))[-1]
    assert told["content"] == (
        "**The council said yes.** The vote was 7 to 2, and work starts in April [1]."
    )
    assert "debates" not in asked(world)[-1].split("News that wasn't there")[1]


async def test_changing_a_watch_starts_over_only_when_it_looks_for_something_else(
    world: World,
) -> None:
    app, client, clock, larch = world
    watch = await make(world)
    larch.looks.clear()
    # How often, or only once: nothing to look at again.
    slower = await client.put(f"/api/watches/{watch['id']}", json={**body(once=True), "every": 360})
    await quiet(app)
    assert slower.status_code == 200 and slower.json()["schedule"]["every"] == 360
    assert at(slower.json()["next_run_at"]) == clock.now + timedelta(minutes=360)
    assert slower.json()["watch"]["now"] == "Out of stock, $3,690" and larch.looks == []
    # Something else: a new first look, said in the same chat.
    cheaper = "Tell me when the Larch 250 costs less than $3,500"
    await client.put(f"/api/watches/{watch['id']}", json=body(cheaper))
    await quiet(app)
    messages = await said(world, watch)
    assert len(messages) == 2 and messages[-1]["watch"]["what"] == cheaper
    now = await state(world, watch["id"])
    assert now["prompt"] == cheaper and not now["watch"]["once"]
    # While the chat is answering, the first look waits its turn.
    detail = (await client.get("/api/chats/" + watch["chat_id"])).json()
    await client.post(
        f"/api/chats/{watch['chat_id']}/messages",
        json={"content": "#slow:20 #long:30", "parent_id": detail["chat"]["current_leaf_id"]},
    )
    moved = await client.put(f"/api/watches/{watch['id']}", json=body())
    assert moved.status_code == 200, moved.text
    await quiet(app)
    messages = await said(world, watch)
    assert messages[-1]["watch"] == {"first": True, "what": WHAT, "now": "Out of stock, $3,690"}
    assert messages[-2]["watch"] is None and messages[-1]["parent_id"] == messages[-2]["id"]


async def send(client: httpx.AsyncClient, chat: str, text: str, **more: Any) -> httpx.Response:
    detail = (await client.get("/api/chats/" + chat)).json()
    message = {"content": text, "parent_id": detail["chat"]["current_leaf_id"], **more}
    return await client.post(f"/api/chats/{chat}/messages", json=message)


async def test_a_message_sent_with_watch_makes_its_chat_watch(world: World) -> None:
    app, client, _, larch = world
    chat = (await client.post("/api/chats", json={})).json()["id"]
    text = f"{WHAT}: {BIKE} (check every 15 minutes)"
    started = await send(client, chat, text, tool="watch", web=False)
    assert started.status_code == 202, started.text
    assert started.json()["user_message"]["tool"] == "watch"
    assert started.json()["assistant_message"]["watch"]["first"]
    await quiet(app)
    [watch] = (await client.get("/api/routines")).json()
    assert (watch["chat_id"], watch["schedule"]["every"]) == (chat, 15)
    assert (watch["watch"]["what"], watch["watch"]["url"]) == (WHAT, BIKE)
    assert watch["chat_title"] == watch["watch"]["title"] == "Larch 250 is back in stock"
    [first] = await said(world, watch)
    assert "Right now: Out of stock" in first["content"] and "every 15 minutes" in first["content"]
    detail = (await client.get("/api/chats/" + chat)).json()
    # What it was sent with is about this message: the chat's own switches stay.
    assert detail["messages"][0]["content"] == text and not detail["chat"]["web_enabled"]

    # In the same chat it's what it watches for from now on, on the same page.
    cheaper = "Tell me only when it's under $3,000"
    assert (await send(client, chat, cheaper, tool="watch")).status_code == 202
    await quiet(app)
    [now] = (await client.get("/api/routines")).json()
    assert now["id"] == watch["id"] and now["schedule"]["every"] == 15
    assert (now["watch"]["what"], now["watch"]["url"]) == (cheaper, BIKE)
    assert len(await said(world, watch)) == 2


async def test_a_watch_in_the_middle_of_a_chat_leaves_its_name_and_words(world: World) -> None:
    app, client, _, larch = world
    chat = (await client.post("/api/chats", json={})).json()["id"]
    await send(client, chat, "Which bike carries 200 kg?", web=False)
    await quiet(app)
    title = (await client.get("/api/chats/" + chat)).json()["chat"]["title"]
    await send(client, chat, f"{WHAT} {BIKE}", tool="watch")
    await quiet(app)
    [watch] = (await client.get("/api/routines")).json()
    assert watch["chat_title"] == title and watch["watch"]["title"] == "Larch 250 is back in stock"
    assert (await client.get("/api/chats/" + chat)).json()["chat"]["title"] == title
    # On Home it has its own name.
    larch.stock = "InStock"
    watch = await due(world, watch["id"])
    [item] = (await client.get("/api/inbox")).json()["items"]
    assert item["chat_title"] == "Larch 250 is back in stock"
    # Words sent as usual are a question, not a change.
    await send(client, chat, "How much is it?", web=False)
    await quiet(app)
    assert (await said(world, watch))[-1]["watch"] is None


async def test_what_cant_be_watched_leaves_everything_as_it_was(world: World) -> None:
    app, client, _, _ = world
    chat = (await client.post("/api/chats", json={})).json()["id"]
    bad = await send(client, chat, "Tell me when this changes http://192.168.1.4/", tool="watch")
    assert bad.status_code == 422 and "public web page" in bad.json()["error"]["message"]
    assert (await client.get("/api/routines")).json() == []
    assert (await client.get("/api/chats/" + chat)).json()["messages"] == []
    # A chat with a scheduled task keeps it.
    task = {"prompt": "News", "schedule": {"days": [0], "time": "07:00", "tz": "UTC"}}
    await client.put(f"/api/chats/{chat}/routine", json=task)
    taken = await send(client, chat, f"{WHAT} {BIKE}", tool="watch")
    assert taken.status_code == 409 and taken.json()["error"]["code"] == "chat_scheduled"
    # A watch that couldn't be changed goes on as it was.
    watch = await make(world)
    before = await state(world, watch["id"])
    start = app.state.routines.with_model

    async def none(*args: Any, **kwargs: Any) -> Any:
        raise AppError("model_not_found", "There's no model to run this with.", 422)

    app.state.routines.with_model = none
    refused = await send(client, watch["chat_id"], "Tell me when it's under $1", tool="watch")
    app.state.routines.with_model = start
    assert refused.status_code == 422 and await state(world, watch["id"]) == before


async def test_a_watch_removed_or_changed_while_it_looks_says_nothing(world: World) -> None:
    app, client, clock, larch = world
    watch = await make(world)
    larch.stock, larch.pause = "InStock", asyncio.Event()
    clock.now = at(watch["next_run_at"]) + timedelta(seconds=1)
    await app.state.routines.tick()
    await asyncio.sleep(0.05)
    assert (await state(world, watch["id"]))["watch"]["looking"]
    # A second look at the same time isn't started.
    looks = len(larch.looks)
    assert (await client.post(f"/api/watches/{watch['id']}/look")).status_code == 202
    await asyncio.sleep(0.05)
    assert len(larch.looks) == looks
    assert (await client.delete(f"/api/routines/{watch['id']}")).status_code == 204
    larch.pause.set()
    await quiet(app)
    assert len(await said(world, watch)) == 1  # The chat stays, and stays as it was.


async def test_a_watch_can_look_now_and_goes_through_its_own_api(world: World) -> None:
    app, client, _, larch = world
    watch = await make(world)
    larch.stock = "InStock"
    now = await client.post(f"/api/watches/{watch['id']}/look")
    assert now.status_code == 202 and now.json()["watch"]["looking"]
    await quiet(app)
    messages = await said(world, watch)
    assert len(messages) == 2
    for method, path, sent_body in (
        ("POST", f"/api/routines/{watch['id']}/run", None),
        ("PATCH", f"/api/routines/{watch['id']}", {"prompt": "Something else"}),
        ("POST", f"/api/messages/{messages[-1]['id']}/regenerate", {}),
        ("POST", f"/api/messages/{messages[0]['id']}/regenerate", {}),
    ):
        refused = await client.request(method, path, json=sent_body)
        assert refused.status_code == 422, path
    assert (await client.post("/api/watches/missing/look")).status_code == 404
    assert (await client.put("/api/watches/missing", json=body())).status_code == 404


async def test_only_public_pages_and_sensible_words(world: World) -> None:
    app, client, _, _ = world
    for settings in (
        {"what": WHAT, "url": "https://localhost/admin"},
        {"what": WHAT, "url": "http://192.168.1.4/"},
        {"what": WHAT, "url": "not an address"},
        {"what": WHAT, "url": "file:///etc/passwd"},
        {"what": "x"},
        {"what": WHAT, "extra": True},
    ):
        refused = await client.post("/api/watches", json={"settings": settings})
        assert refused.status_code == 422, settings
    for every in (5, 2000):
        refused = await client.post("/api/watches", json={**body(), "every": every})
        assert refused.status_code == 422
    assert (await client.get("/api/chats")).json() == [] or not (
        await client.get("/api/routines")
    ).json()
    # An address without its beginning, or with a place on the page, is fine.
    watch = await make(world, url="larch.example/bikes/larch-250#reviews")
    assert watch["watch"]["url"] == BIKE


async def test_no_model_leaves_nothing_behind(world: World) -> None:
    app, client, _, _ = world

    async def none(*args: Any, **kwargs: Any) -> Any:
        raise AppError("model_not_found", "There's no model to run this with.", 422)

    app.state.routines.with_model = none
    assert (await client.post("/api/watches", json=body())).status_code == 422
    assert (await client.get("/api/routines")).json() == []
    left = await app.state.store.rows("SELECT id FROM chats")
    assert left == []


async def test_there_is_a_most(world: World) -> None:
    app, client, _, _ = world
    first = await make(world)
    row = await app.state.store.one("SELECT * FROM routines WHERE id=?", (first["id"],))
    for n in range(MOST - 1):
        await app.state.store.execute(
            "INSERT INTO chats (id,title,created_at,updated_at) VALUES (?,?,?,?)",
            (f"c{n}", "x", row["created_at"], row["created_at"]),
        )
        copy = {**row, "id": f"r{n}", "chat_id": f"c{n}"}
        await app.state.store.execute(
            f"INSERT INTO routines ({','.join(copy)}) VALUES ({','.join('?' * len(copy))})",
            tuple(copy.values()),
        )
    refused = await client.post("/api/watches", json=body())
    assert refused.status_code == 422 and str(MOST) in refused.json()["error"]["message"]


async def test_questions_in_its_chat_know_the_watch(world: World) -> None:
    app, client, _, larch = world
    watch = await make(world)
    larch.stock = "InStock"
    watch = await due(world, watch["id"])
    detail = (await client.get("/api/chats/" + watch["chat_id"])).json()
    reply = await client.post(
        f"/api/chats/{watch['chat_id']}/messages",
        json={
            "content": "Is it still being watched?",
            "parent_id": detail["chat"]["current_leaf_id"],
            "web": False,
        },
    )
    await app.state.runs.runs[reply.json()["run_id"]].task
    adapter = next(iter(app.state.registry.adapters.values()))
    messages = adapter.client._transport.app.state.captures[-1]["messages"]
    system = messages[0]["content"]
    assert f'Aether itself looks at {BIKE} every hour, because the user asked: "{WHAT}"' in system
    assert "How it stands: it's on; it last looked today at" in system
    assert "and saw: In stock, $3,690; it last told the user today at" in system
    assert [m["role"] for m in messages[1:]] == ["user", "assistant", "assistant", "user"]
    # Another chat knows nothing of it.
    other = await client.post("/api/chats", json={})
    sent_there = await client.post(
        f"/api/chats/{other.json()['id']}/messages",
        json={"content": "Hello", "parent_id": None, "web": False},
    )
    await app.state.runs.runs[sent_there.json()["run_id"]].task
    assert "belongs to a watch" not in str(
        adapter.client._transport.app.state.captures[-1]["messages"][0]["content"]
    )


def test_the_browser_says_what_it_is() -> None:
    assert "user_agent" not in Path(render.__file__).read_text()
