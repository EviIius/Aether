"""Aether's browser in desktop mode: the browser view of the Aether app on the Mac.

The app (desktop/, Electron) writes the DevTools port it listens on to a file; the server
connects to it and drives the app's browser view, never the chat beside it. Here a
stand-in plays the app: a Chromium on a debugging port with two pages, the "chat" (which
has the app's bridge, window.aetherDesktop) and the browser view."""

from __future__ import annotations

import asyncio
import base64
import json
import re
import socket
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from app.browser import rules, sites
from app.browser.session import Browser
from app.errors import AppError
from tests.test_browser import server  # noqa: F401 - the local pages, as a fixture.


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


class StandIn:
    """A Chromium on a debugging port with the app's two pages."""

    def __init__(self, pages: str, file: Path, profile: Path) -> None:
        self.server, self.file, self.profile = pages, file, profile
        self.port = free_port()
        self.playwright: Any = None
        self.context: Any = None
        self.chat: Any = None
        self.view: Any = None

    async def start(self) -> None:
        from playwright.async_api import async_playwright

        self.playwright = await async_playwright().start()
        self.context = await self.playwright.chromium.launch_persistent_context(
            str(self.profile),
            headless=True,
            args=[f"--remote-debugging-port={self.port}"],
        )

        async def refuse(route: Any) -> None:  # The app blocks sites off the list.
            if "127.0.0.1" in route.request.url or route.request.url.startswith("about:"):
                await route.continue_()
            else:
                await route.abort("blockedbyclient")

        await self.context.route("**/*", refuse)
        pages = self.context.pages
        self.chat = pages[0] if pages else await self.context.new_page()
        await self.chat.goto(self.server + "/help.html")
        self.view = await self.context.new_page()
        self.captures = 0

        async def picture(quality: int) -> str:  # The app pictures its view on request.
            self.captures += 1
            shot = await self.view.screenshot(type="jpeg", quality=quality)
            return "data:image/jpeg;base64," + base64.b64encode(shot).decode()

        await self.chat.expose_function("standInCapture", picture)
        await self.chat.evaluate(
            "window.aetherDesktop = { version: 1, capture: (q) => window.standInCapture(q) }"
        )
        self.file.write_text(json.dumps({"port": self.port, "pid": 1, "aether": "x"}))

    async def stop(self) -> None:
        self.file.unlink(missing_ok=True)
        if self.context is not None:
            await self.context.close()
        if self.playwright is not None:
            await self.playwright.stop()


@pytest.fixture
async def desktop(server: str, tmp_path: Path) -> AsyncIterator[tuple[Browser, StandIn]]:  # noqa: F811
    listed = [sites.Site("127.0.0.1", server + "/form.html")]
    events: list[dict[str, Any]] = []

    async def now() -> list[sites.Site]:
        return listed

    file = tmp_path / "aether-desktop.json"
    stand_in = StandIn(server, file, tmp_path / "app-profile")
    try:
        await stand_in.start()
    except Exception as exc:  # noqa: BLE001
        if "Executable doesn't exist" in str(exc):
            pytest.skip("Playwright's Chromium isn't installed")
        raise
    browser = Browser(tmp_path / "unused", now, on_change=events.append, desktop=file)
    browser.events = events  # type: ignore[attr-defined]
    yield browser, stand_in
    await browser.detach()
    await stand_in.stop()


async def test_the_app_must_be_open(tmp_path: Path, server: str) -> None:  # noqa: F811
    async def now() -> list[sites.Site]:
        return [sites.Site("127.0.0.1", server + "/form.html")]

    browser = Browser(tmp_path / "unused", now, desktop=tmp_path / "missing.json")
    assert browser.state()["mode"] == "desktop" and browser.state()["app"] is False
    with pytest.raises(AppError) as closed:
        await browser.open(server + "/form.html")
    assert closed.value.code == "browser_app_closed" and closed.value.status == 409
    (tmp_path / "stale.json").write_text(json.dumps({"port": free_port()}))
    browser.desktop = tmp_path / "stale.json"  # The app quit without tidying up.
    with pytest.raises(AppError) as stale:
        await browser.open(server + "/form.html")
    assert stale.value.code == "browser_app_closed"


async def test_aether_drives_the_apps_browser_view_not_its_chat(
    desktop: tuple[Browser, StandIn],
    server: str,  # noqa: F811
) -> None:
    browser, app = desktop
    await browser.open(server + "/form.html")
    assert app.view.url.endswith("/form.html")  # The view, not the chat.
    assert app.chat.url.endswith("/help.html")
    state = browser.state()
    assert state["mode"] == "desktop" and state["app"] and state["running"]
    assert state["window"] is False
    read = await browser.read()
    assert read.title == "Garden plot application" and read.fields
    look = await browser.look()
    assert look.picture[:2] == b"\xff\xd8" and look.title == "Garden plot application"
    assert await app.view.evaluate("document.querySelectorAll('[data-aether-cover]').length") == 0
    picture = await browser.picture()
    assert picture[:2] == b"\xff\xd8"
    assert app.captures == 2  # Both pictures came from the app, not Chromium directly.
    assert app.view.viewport_size == {"width": 1280, "height": 720}  # Its own size kept.


async def test_a_confirmed_press_tells_the_app_not_to_ask_again(
    desktop: tuple[Browser, StandIn],
    server: str,  # noqa: F811
) -> None:
    browser, app = desktop
    await browser.open(server + "/signin.html")
    box = await app.view.locator("#send").bounding_box()
    assert box is not None
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    asked = await browser.tap(x, y, "")
    assert asked["confirm"] == "Send message"
    assert (
        await app.view.evaluate("document.documentElement.getAttribute('data-aether-pass')") is None
    )
    done = await browser.tap(x, y, "Send message")
    assert done["done"] and await app.view.title() == "sent"
    mark = await app.view.evaluate("document.documentElement.getAttribute('data-aether-pass')")
    assert mark is not None and mark.isdigit()


async def test_a_page_the_app_blocks_is_reported(
    desktop: tuple[Browser, StandIn],
    server: str,  # noqa: F811
) -> None:
    browser, app = desktop
    await browser.open(server + "/form.html")
    events: list[dict[str, Any]] = browser.events  # type: ignore[attr-defined]
    events.clear()
    try:
        await app.view.goto("https://example.com/", timeout=5_000)
    except Exception:  # noqa: BLE001 - the stand-in refuses it, as the app would.
        pass
    await asyncio.sleep(0.2)
    assert browser.state()["blocked"] == "example.com"
    assert any(e["why"] == "blocked" for e in events)


async def test_close_empties_the_view_and_keeps_the_app(
    desktop: tuple[Browser, StandIn],
    server: str,  # noqa: F811
) -> None:
    browser, app = desktop
    await browser.open(server + "/form.html")
    await browser.close()
    assert app.view.url == "about:blank" and not app.context.pages[0].is_closed()
    state = browser.state()
    assert state["running"] is False and state["app"] is True
    with pytest.raises(AppError) as closed:
        await browser.read()
    assert closed.value.code == "browser_not_running"
    await browser.open(server + "/help.html")  # Opens again in the same view.
    assert app.view.url.endswith("/help.html")


async def test_the_server_notices_the_app_opening_and_quitting(
    desktop: tuple[Browser, StandIn],
    server: str,  # noqa: F811
) -> None:
    browser, app = desktop
    await app.view.goto(server + "/form.html")  # Jake opened a page in the app himself.
    watcher = asyncio.create_task(browser.keep_attached())
    try:
        for _ in range(50):
            if browser.running:
                break
            await asyncio.sleep(0.1)
        assert browser.running and browser.state()["url"].endswith("/form.html")
        await app.stop()  # Jake quit the app.
        for _ in range(50):
            if not browser.state()["app"]:
                break
            await asyncio.sleep(0.1)
        assert browser.state() | {} and browser.state()["app"] is False
        assert browser.state()["running"] is False
    finally:
        watcher.cancel()
        app.context = app.playwright = None


def test_the_app_holds_the_same_buttons_as_the_server() -> None:
    """The Mac app asks before the same buttons the server would: its words are rules.py's."""
    preload = (Path(__file__).parents[2] / "desktop" / "browser-preload.js").read_text()

    def pattern(name: str) -> str:
        found = re.search(rf"^const {name} = /(.+)/i;$", preload, re.M)
        assert found, name
        return found.group(1)

    assert pattern("FINAL") == rules.FINAL.pattern
    assert pattern("SIGN_IN") == rules.SIGN_IN.pattern
