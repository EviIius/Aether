"""Browser-test app with isolated temporary data and a test-only listener."""

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import mkdtemp

import httpx
from fastapi import FastAPI

from app.config import Settings
from app.db import connections, settings
from app.main import create_app
from app.schemas import ConnectionCreate
from app.search.weather import lookup as SEARXNG  # noqa: N812

data = Path(mkdtemp(prefix="workbench-e2e-"))
os.environ["FAKE_TRANSCRIBE_GLOSSARY"] = str(data / "fake-glossary.txt")
app = create_app(
    Settings(
        data_dir=data,
        dev=True,
        legacy_db=Path(mkdtemp(prefix="workbench-legacy-fixture-")) / "missing.db",
        transcribe_home=Path(__file__).parent / "fake_transcribe",
        craft_home=data / "no editors",
        web_fixtures=Path(__file__).parent / "fixtures/web",
        browser_headless=True,
        browser_desktop=None,
    )
)
original = app.router.lifespan_context


async def end_fake_program(model: list[str], others: list[list[str]]) -> bool:
    async with httpx.AsyncClient() as client:
        await client.post("http://127.0.0.1:18080/tests/stuck", json={})
    return True


@asynccontextmanager
async def lifespan(server: FastAPI) -> AsyncIterator[None]:
    context = original(server)
    await context.__aenter__()
    server.state.fake_lifecycle = context
    server.state.fake_restart_lock = asyncio.Lock()
    try:
        await connections.create(
            server.state.store,
            ConnectionCreate(name="Fake runtime", base_url="http://127.0.0.1:18080"),
        )
        await settings.patch(server.state.store, {"auto_title": False})
        from tests.fake_image import FakeImageEngine
        from tests.test_photo_references import FakeCodec

        server.state.images.engine = FakeImageEngine()
        server.state.images.references.codec = FakeCodec()
        # Sites and feeds read an invented site, never the network.
        from tests.test_library_sites import Fake, site

        invented = Fake(site())
        server.state.sites.fetch = invented.fetch
        server.state.sites.pause = invented.pause
        # A model that's stuck is found soon, and its program is the fake runtime's to end.
        from app.providers import runners

        runners.LOOK = 0.3
        runners.end = end_fake_program
        # The daily brief gets invented weather and news.
        from tests import invented_news

        server.state.briefs.find = invented_news.find
        server.state.briefs.look = invented_news.weather()
        server.state.briefs.open = invented_news.open_page
        # And deep research invented pages.
        from tests import invented_pages

        server.state.research.find = invented_pages.find
        server.state.research.open = invented_pages.open_page
        # Watches look at an invented shop, and at invented news.
        from app.watch import service as watching
        from tests import invented_shop

        setattr(watching, "_public_address", invented_shop.public)  # noqa: B010
        shop = server.state.shop = invented_shop.Shop()
        server.state.watches.read, server.state.watches.news = shop.read, shop.news
        yield
    finally:
        await server.state.fake_lifecycle.__aexit__(None, None, None)


app.router.lifespan_context = lifespan


@app.post("/tests/editors")
async def have_editors(there: bool) -> dict[str, bool]:
    """Whether there are full editors on the Mac: a small invented one (tests/editor.py), and
    stand-ins for the programs that do a model's steps (tests/programs.py)."""
    from app.craft.apps import Craft
    from app.craft.installed import Installed
    from tests.editor import put_in
    from tests.letters import put_fonts
    from tests.programs import put_programs

    home = data / "editors"
    if not home.exists():
        put_in(home)
        put_programs(home)
        put_fonts(data / "letters")
    app.state.craft = Craft(home if there else data / "no editors")
    app.state.edits.tools.craft = app.state.craft
    # A model that sees from now on (fake_runtime.py, /tests/seeing) is asked about anew.
    for adapter in app.state.registry.adapters.values():
        adapter.shows.clear()
    app.state.registry.updated = 0
    app.state.installed = Installed([data / "letters"])
    return {"there": there}


@app.post("/tests/images/release")
async def release_fake_image() -> dict[str, bool]:
    """Release the actual fake worker after its second denoising event."""
    app.state.images.engine.release.set()
    return {"released": True}


@app.post("/tests/images/pause")
async def pause_fake_image() -> dict[str, bool]:
    app.state.images.engine.release.clear()
    return {"paused": True}


@app.post("/tests/research/pace")
async def pace_research(seconds: float) -> dict[str, float]:
    """How long each search and page of a research run takes, to see its steps."""
    from tests import invented_pages

    invented_pages.pause = seconds
    return {"seconds": seconds}


@app.post("/tests/shop")
async def change_shop(
    stock: str | None = None,
    price: str | None = None,
    problem: str | None = None,
    news: str | None = None,
    seconds: float | None = None,
) -> dict[str, bool]:
    """What the invented shop and news say from now on, and how long a look takes."""
    from tests.invented_shop import story

    shop = app.state.shop
    if stock is not None:
        shop.stock = stock
    if price is not None:
        shop.price = price
    if problem is not None:
        shop.problem = problem
    if news:
        shop.stories.insert(0, story(news, "The vote was 7 to 2."))
    if seconds is not None:
        shop.seconds = seconds
    return {"changed": True}


@app.post("/tests/weather")
async def invent_weather(seconds: float | None = None) -> dict[str, bool]:
    """The model's weather tool finds invented weather after so many seconds; without them it
    asks SearXNG again, which isn't there."""
    from app.search import weather
    from tests import invented_news

    async def slowly(base_url: str, place: str) -> object:
        await asyncio.sleep(seconds or 0)
        return await invented_news.weather()(base_url, place)

    setattr(weather, "lookup", SEARXNG if seconds is None else slowly)  # noqa: B010
    return {"changed": True}


@app.post("/tests/meetings")
async def seed_meetings() -> dict[str, str]:
    """Invented meetings of the last two weeks, one with notes."""
    from datetime import datetime

    from tests import invented_meetings

    return await invented_meetings.add(app, datetime.now().astimezone())


@app.post("/tests/talk")
async def give_voice(state: dict[str, object]) -> dict[str, bool]:
    """Gives this app the better voice and the ears, with a stand-in for their engine that
    hums `pace` seconds a word and "hears" the lines of `heard`, one after the other. An
    empty state takes them away again."""
    from shutil import rmtree

    from tests.voice_home import install

    breeze = app.state.speech.breeze
    await breeze.close()
    home = data / "voice"
    rmtree(home, ignore_errors=True)
    breeze.home = home
    if state:
        install(breeze, home, **state)
    return {"changed": True}


@app.post("/tests/talk/said")
async def what_was_said() -> dict[str, object]:
    """What the voice was given to say, and which names the ears were told."""
    from tests.voice_home import lines

    home = data / "voice"
    return {"said": lines(home, "said.txt"), "names": lines(home, "names.txt")}


@app.post("/tests/long-chat/{chat_id}")
async def seed_long_chat(chat_id: str) -> dict[str, int]:
    """Synthetic history for the Phase 3 browser performance measurement only."""
    from app.db.connections import now, uid

    statements: list[tuple[str, tuple[object, ...]]] = []
    parent = None
    for i in range(300):
        identifier = uid()
        statements.append(
            (
                "INSERT INTO messages(id,chat_id,parent_id,role,content,status,"
                "created_at,updated_at) "
                "VALUES (?,?,?,?,?,'complete',?,?)",
                (
                    identifier,
                    chat_id,
                    parent,
                    "user" if i % 2 == 0 else "assistant",
                    f"Fake history item {i}. Synthetic.",
                    now(),
                    now(),
                ),
            )
        )
        parent = identifier
    statements.append(("UPDATE chats SET current_leaf_id=? WHERE id=?", (parent, chat_id)))
    await app.state.store.batch(statements)
    return {"messages": 300}


@app.post("/tests/restart-lifecycle")
async def restart_fake_lifecycle() -> dict[str, bool]:
    """Exercise a full app shutdown/startup against the same private fake database."""
    from tests.fake_image import FakeImageEngine
    from tests.test_photo_references import FakeCodec

    async with app.state.fake_restart_lock:
        await app.state.fake_lifecycle.__aexit__(None, None, None)
        context = original(app)
        await context.__aenter__()
        app.state.fake_lifecycle = context
        app.state.images.engine = FakeImageEngine()
        app.state.images.references.codec = FakeCodec()
    return {"restarted": True}
