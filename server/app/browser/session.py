"""Aether's own browser: one Chromium window with its own profile, driven by Playwright.

Everything here is host code. The model never reaches it directly: it can read a page
(`read`) through the `page_fields` tool, and draft values through `fill_page`. Typing
(`type_values`) and pressing a button or link (`press`) run only from Jake's taps in the
app, after checking the page is still the one that was read. Guards that hold whatever
anyone asks: main-frame navigations only to listed sites, no downloads, no file pickers,
one tab, dialogs cancelled, a time limit on every action, one action at a time.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import sys
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..errors import AppError
from . import page as page_module
from . import rules, sites

if TYPE_CHECKING:
    from playwright.async_api import (
        BrowserContext,
        CDPSession,
        Locator,
        Page,
        Playwright,
        Request,
        Route,
    )

log = logging.getLogger(__name__)

SETTLE_MS = 30_000
PRESS_NAVIGATES_SECONDS = 1.5
LOOPBACK = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
ACTION_SECONDS = 120
WAIT_SECONDS = 20
VIEWPORT = {"width": 1280, "height": 900}
LIVE_MIN = (320, 320)  # The live view lays the page out for the app's own box, in these
LIVE_MAX = (1600, 1400)  # bounds, so a phone gets a site's phone layout, crisp and 1:1.
LIVE_FPS = 12  # At most this many pictures a second over Server-Sent Events; the newest wins.
SOCKET_FPS = 30  # Over the live connection (a WebSocket), which sends raw JPEG bytes.
KEYS = {
    "Enter",
    "Backspace",
    "Tab",
    "Shift+Tab",
    "Escape",
    "ArrowUp",
    "ArrowDown",
    "ArrowLeft",
    "ArrowRight",
    "Delete",
}

ERRORS = {
    "browser_off": ("Turn on Websites in Settings and list a site first.", 409),
    "browser_not_running": ("Aether's browser isn't open. Open a site first.", 409),
    "site_not_listed": ("That address isn't on a site in your list.", 403),
    "page_changed": ("The page changed since it was read. Read it again.", 409),
    "browser_busy": ("The browser is busy with another step. Try again in a moment.", 409),
    "browser_failed": ("The browser couldn't do that.", 502),
    "browser_timeout": ("The page took too long.", 504),
    "press_refused": ("Aether can't press that one.", 403),
    "browser_app_closed": (
        "Aether's browser lives in the Aether app on your Mac. Open the app there first.",
        409,
    ),
}


# The browser profile keeps sign-in cookies, never what was typed: Chromium's offer to
# save passwords and its autofill of addresses and cards are switched off before launch.
NO_SAVING: dict[str, Any] = {
    "credentials_enable_service": False,
    "credentials_enable_autosignin": False,
    "profile": {"password_manager_enabled": False},
    "autofill": {"enabled": False, "profile_enabled": False, "credit_card_enabled": False},
}


def no_saving(profile: Path) -> None:
    """Merge NO_SAVING into the profile's Chromium preferences (Default/Preferences)."""
    path = profile / "Default" / "Preferences"
    try:
        prefs = json.loads(path.read_text()) if path.is_file() else {}
    except (OSError, ValueError):
        prefs = {}
    if not isinstance(prefs, dict):
        prefs = {}
    for key, value in NO_SAVING.items():
        if isinstance(value, dict):
            found = prefs.get(key)
            section: dict[str, Any] = found if isinstance(found, dict) else {}
            prefs[key] = {**section, **value}
        else:
            prefs[key] = value
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(prefs))


def error(code: str, detail: str = "") -> AppError:
    message, status = ERRORS[code]
    return AppError(code, f"{message} {detail}".strip(), status)


@dataclass
class Look:
    """What the model sees of the page: a picture of the visible part (secret fields
    covered), where that part is, and the words on it."""

    picture: bytes
    top: int
    height: int
    view: int
    text: str
    title: str


@dataclass
class Typed:
    number: int
    label: str
    value: str
    ok: bool
    problem: str = ""


class Browser:
    """One browser for the whole app. `sites_now` reads Jake's list each time it's needed,
    so a site removed in Settings stops working at once."""

    def __init__(
        self,
        profile: Path,
        sites_now: Callable[[], Awaitable[list[sites.Site]]],
        headless: bool | None = None,
        on_change: Callable[[dict[str, Any]], None] | None = None,
        window_now: Callable[[], Awaitable[bool]] | None = None,
        desktop: Path | None = None,
    ) -> None:
        self.profile = profile
        # Where the Aether app on the Mac says how to reach its browser. With it, Aether's
        # browser is the app's own browser view (Jake sees and uses it natively); without
        # it (tests, Linux), Aether starts a Chromium of its own.
        self.desktop = desktop
        self.cdp: Any = None  # The connection to the app's browser, in desktop mode.
        self.chat: Page | None = None  # The app's chat page, which can picture the view.
        self.sites_now = sites_now
        # Forced one way (tests, or Linux with no screen); otherwise Jake's choice in
        # Settings › Websites: no window (seen only in Aether) unless he turns it on.
        self.forced = True if headless is None and sys.platform != "darwin" else headless
        self.window_now = window_now
        self.headless = True if self.forced is None else self.forced
        self.on_change = on_change or (lambda _event: None)
        self.lock = asyncio.Lock()
        self.playwright: Playwright | None = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None
        self.last_read: page_module.PageRead | None = None
        self.blocked: str = ""  # The last host a navigation was refused for.
        self.notice: str = ""  # A dialog dismissed, a window closed, a file picker refused.
        self.moved = asyncio.Event()  # Set when the main frame navigates.
        self.opening = False  # Aether is opening its own window, not the page a new one.
        self.agent = ""  # What the model is doing with the page now, for the app to show.
        self.loading = False  # The page is loading a new address.
        # The live view: the newest picture of the page, while anyone is watching.
        self.cast: CDPSession | None = None
        self.cast_size: tuple[int, int, float] | None = None
        self.viewers = 0
        self.frame = ""  # Base64 JPEG, in memory only.
        self.frame_size = (0, 0)
        self.frame_scroll = 0.0  # The page's scroll position in that picture.
        self.frame_seq = 0
        self.frame_ready = asyncio.Condition()

    # Lifecycle

    @property
    def connected(self) -> bool:
        return self.page is not None and not self.page.is_closed()

    @property
    def running(self) -> bool:
        """A page is open (in desktop mode, the app's browser has an address)."""
        if not self.connected or self.page is None:
            return False
        return not self.desktop or self.page.url not in ("", "about:blank")

    async def start(self) -> Page:
        if self.desktop:
            return await self.attach()
        if self.running:
            assert self.page is not None
            return self.page
        if self.context is not None:
            try:  # Jake closed the window but the browser is still up: open a new one.
                self.opening = True
                try:
                    self.page = await self.context.new_page()
                finally:
                    self.opening = False
                self.watch(self.page)
                self.changed("started")
                return self.page
            except Exception:  # noqa: BLE001 - the browser itself is gone; start it again.
                await self.close()
        from playwright.async_api import async_playwright

        self.headless = await self.wants_headless()
        self.profile.mkdir(parents=True, exist_ok=True)
        os.chmod(self.profile, 0o700)
        no_saving(self.profile)
        self.playwright = await async_playwright().start()
        self.context = await self.playwright.chromium.launch_persistent_context(
            str(self.profile),
            headless=self.headless,
            # Jake's browser is the full Chromium with or without its window (Chrome's own
            # headless mode), so a page behaves the same either way and the profile is
            # shared. Tests keep the small headless shell, which makes no calls of its own.
            channel="chromium" if self.forced is None else None,
            accept_downloads=False,
            service_workers="block",
            viewport=VIEWPORT,  # type: ignore[arg-type]
            args=[
                "--disable-features=Translate,AutofillServerCommunication",
                "--no-default-browser-check",
            ],
        )
        self.context.set_default_timeout(SETTLE_MS)
        await self.context.route("**/*", self.guard)
        self.context.on("page", self.on_page)
        pages = self.context.pages
        self.opening = True
        try:
            self.page = pages[0] if pages else await self.context.new_page()
        finally:
            self.opening = False
        for extra in pages[1:]:
            await extra.close()
        self.watch(self.page)
        self.changed("started")
        return self.page

    # The Aether app on the Mac (desktop mode)

    async def attach(self) -> Page:
        """Connect to the browser view in the Aether app on the Mac, over the DevTools
        protocol on the port the app wrote down (this Mac only)."""
        if self.connected and self.cdp is not None and self.cdp.is_connected():
            assert self.page is not None
            return self.page
        await self.detach()
        assert self.desktop is not None
        try:
            port = int(json.loads(self.desktop.read_text())["port"])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise error("browser_app_closed") from exc
        from playwright.async_api import async_playwright

        self.playwright = await async_playwright().start()
        try:
            self.cdp = await self.playwright.chromium.connect_over_cdp(
                f"http://127.0.0.1:{port}", timeout=5_000
            )
            page = await self.find_view()
        except Exception as exc:  # noqa: BLE001 - the app quit, or isn't Aether's.
            log.info("browser: the Aether app didn't answer (%s)", type(exc).__name__)
            await self.detach()
            raise error("browser_app_closed") from exc
        self.cdp.on("disconnected", lambda _browser: self.on_disconnected())
        self.context = page.context
        self.page = page
        self.watch(page)
        self.changed("started")
        return page

    async def find_view(self) -> Page:
        """The app's browser view: its one page without Aether's bridge (the chat has it)."""
        view: Page | None = None
        for context in self.cdp.contexts:
            for page in context.pages:
                if page.url.startswith(("devtools:", "chrome:")):
                    continue
                try:
                    kind = await asyncio.wait_for(page.evaluate("typeof window.aetherDesktop"), 3)
                except Exception:  # noqa: BLE001 - a page mid-load answers next time.
                    continue
                if kind == "undefined" and view is None:
                    view = page
                elif kind == "object":
                    self.chat = page
        if view is None:
            raise RuntimeError("no browser view")
        return view

    async def detach(self) -> None:
        """Let go of the app's browser without closing it."""
        playwright = self.playwright
        was = self.running
        self.cdp = self.context = self.page = self.playwright = None
        self.chat = None
        self.cast = None
        self.cast_size = None
        self.last_read = None
        if playwright is not None:
            try:
                await playwright.stop()
            except Exception:  # noqa: BLE001 - already gone.
                pass
        if was:
            self.changed("closed")

    def on_disconnected(self) -> None:
        self.cdp = self.context = self.page = self.chat = None
        self.cast = None
        self.last_read = None
        self.changed("closed")

    async def keep_attached(self) -> None:
        """While the server runs: notice the Aether app opening (and closing) on the Mac."""
        while self.desktop:
            if not self.connected and self.desktop.exists():
                try:
                    await self.attach()
                except AppError:
                    pass
            await asyncio.sleep(3)

    async def mark_pass(self, page: Page) -> None:
        """Before Aether presses something for Jake (he confirmed in Aether), tell the
        app's page guard not to ask him again at the Mac."""
        if self.desktop:
            try:
                await page.evaluate(
                    "document.documentElement.setAttribute('data-aether-pass', String(Date.now()))"
                )
            except Exception:  # noqa: BLE001 - a page mid-navigation needs no mark.
                pass

    async def close(self) -> None:
        if self.desktop:
            # "Close browser" empties the app's browser; the app itself stays open.
            page = self.page
            if page is not None and not page.is_closed():
                try:
                    await page.goto("about:blank", timeout=5_000)
                except Exception:  # noqa: BLE001 - it's emptied or gone either way.
                    pass
            self.last_read = None
            self.changed("closed")
            return
        context, playwright = self.context, self.playwright
        self.context = self.page = self.playwright = None
        self.cast = None
        self.cast_size = None
        self.last_read = None
        try:
            if context is not None:
                await context.close()
        finally:
            if playwright is not None:
                await playwright.stop()
        self.changed("closed")

    def watch(self, page: Page) -> None:
        if self.desktop:
            # In the app Jake answers a page's questions himself, in the app's own sheet.
            page.on("dialog", lambda _dialog: self.note("The page is asking something at the Mac."))
            page.on("request", lambda request: self.on_request(request))
            page.on("requestfailed", lambda request: self.on_failed(request))
        else:
            page.on("dialog", lambda dialog: asyncio.ensure_future(self.on_dialog(dialog)))
        page.on(
            "filechooser",
            lambda _chooser: self.note("The page asked for a file; Aether doesn't upload files."),
        )
        page.on("framenavigated", lambda frame: self.on_navigated(frame))
        page.on("load", lambda _page: self.loaded())
        page.on("close", lambda _page: self.on_closed())

    def on_closed(self) -> None:
        self.cast = None  # The live view follows the next window.
        self.cast_size = None
        self.changed("closed")

    async def on_dialog(self, dialog: Any) -> None:
        self.note(f"The page showed a message and Aether chose Cancel: {str(dialog.message)[:160]}")
        try:
            await dialog.dismiss()
        except Exception:  # noqa: BLE001 - the dialog may already be gone.
            pass

    async def on_page(self, extra: Page) -> None:
        if extra is not self.page and not self.opening:
            self.note("The page opened another window; Aether closed it (one window only).")
            await extra.close()

    def on_navigated(self, frame: Any) -> None:
        if self.page is not None and frame == self.page.main_frame:
            self.last_read = None
            self.moved.set()
            self.changed("navigated")

    def top_navigation(self, request: Any) -> bool:
        try:
            return bool(
                request.is_navigation_request()
                and self.page is not None
                and request.frame == self.page.main_frame
            )
        except Exception:  # noqa: BLE001 - a request without a frame isn't one.
            return False

    def on_request(self, request: Any) -> None:
        if self.top_navigation(request) and not self.loading:
            self.blocked = ""
            self.loading = True
            self.changed("loading")

    def on_failed(self, request: Any) -> None:
        """The app refused a page off Jake's list (it blocks it before it's sent)."""
        if not self.top_navigation(request):
            return
        self.loading = False
        if "BLOCKED_BY_CLIENT" in str(request.failure or "").upper():
            self.blocked = sites.host_of(request.url) or request.url[:80]
            self.changed("blocked")
        else:
            self.changed("loaded")

    def loaded(self) -> None:
        if self.loading:
            self.loading = False
            self.changed("loaded")

    @asynccontextmanager
    async def working(self, label: str) -> AsyncIterator[None]:
        """The model is using the page: the app shows it (a label and a glow) until done."""
        self.agent = label
        self.changed("agent")
        try:
            yield
        finally:
            self.agent = ""
            self.changed("agent")

    def note(self, text: str) -> None:
        self.notice = text
        self.changed("notice")

    def changed(self, why: str) -> None:
        self.on_change({"why": why, **self.state()})

    def state(self) -> dict[str, Any]:
        url = self.page.url if self.running and self.page is not None else ""
        return {
            "running": self.running,
            "mode": "desktop" if self.desktop else "launch",
            "app": self.connected if self.desktop else True,
            "window": self.running and not self.headless and not self.desktop,
            "url": sites.shown(url) if url not in ("about:blank", "") else "",
            "loading": self.running and self.loading,
            "agent": self.agent if self.running else "",
            "blocked": self.blocked,
            "notice": self.notice,
        }

    async def guard(self, route: Route, request: Request) -> None:
        """Main-frame navigations go only to listed sites; everything else loads as usual."""
        try:
            top = request.frame.parent_frame is None
        except Exception:  # noqa: BLE001 - a new window's first request has no frame yet.
            top = True
        if request.is_navigation_request() and top:
            if not sites.allowed(request.url, await self.sites_now()):
                self.blocked = sites.host_of(request.url) or request.url[:80]
                log.info("browser: blocked a navigation to %s", self.blocked)
                self.loading = False
                self.changed("blocked")
                await route.abort("blockedbyclient")
                return
            self.blocked = ""
            if not self.loading:
                self.loading = True
                self.changed("loading")
        elif sites.host_of(request.url) in LOOPBACK and not sites.allowed(
            request.url, await self.sites_now()
        ):
            # A page may not reach other services on this Mac (Aether itself, Ollama).
            await route.abort("blockedbyclient")
            return
        await route.continue_()

    # Steps. Each holds the lock and has a time limit.

    async def step(self, work: Callable[[], Awaitable[Any]], quiet: bool = False) -> Any:
        """One step at a time: a second waits its turn, briefly. A quiet step (the user's own
        typing) logs only the kind of error, never its message, which could hold the text."""
        try:
            await asyncio.wait_for(self.lock.acquire(), WAIT_SECONDS)
        except TimeoutError:
            raise error("browser_busy") from None
        try:
            try:
                return await asyncio.wait_for(work(), ACTION_SECONDS)
            except TimeoutError:
                raise error("browser_timeout") from None
            except AppError:
                raise
            except Exception as exc:  # noqa: BLE001 - Playwright errors become one plain message.
                log.warning("browser step failed: %s", type(exc).__name__, exc_info=not quiet)
                if "Timeout" in type(exc).__name__:
                    raise error("browser_timeout") from None
                raise error("browser_failed") from None
        finally:
            self.lock.release()

    async def check_site(self, url: str) -> list[sites.Site]:
        listed = await self.sites_now()
        if not listed:
            raise error("browser_off")
        if not sites.allowed(url, listed):
            raise error("site_not_listed")
        return listed

    async def wants_headless(self) -> bool:
        if self.forced is not None:
            return self.forced
        return not (await self.window_now() if self.window_now else False)

    async def open(self, url: str) -> dict[str, Any]:
        """Jake's tap: open an address on a listed site. When he switched the Mac window on
        or off since the browser started, it starts again that way (same profile)."""
        await self.check_site(url)

        async def work() -> dict[str, Any]:
            if not self.desktop and self.running and await self.wants_headless() != self.headless:
                await self.close()
            page = await self.start()
            self.notice = ""
            await page.goto(url, wait_until="domcontentloaded")
            await self.settle(page)
            return self.state()

        result: dict[str, Any] = await self.step(work)
        return result

    async def back(self) -> dict[str, Any]:
        async def work() -> dict[str, Any]:
            page = self.require()
            await page.go_back(wait_until="domcontentloaded")
            await self.settle(page)
            return self.state()

        result: dict[str, Any] = await self.step(work)
        return result

    async def reload(self) -> dict[str, Any]:
        async def work() -> dict[str, Any]:
            page = self.require()
            await self.check_site(page.url)
            await page.reload(wait_until="domcontentloaded")
            await self.settle(page)
            return self.state()

        result: dict[str, Any] = await self.step(work)
        return result

    def require(self) -> Page:
        if not self.running or self.page is None:
            raise error("browser_not_running")
        return self.page

    async def settle(self, page: Page) -> None:
        try:
            await page.wait_for_load_state("load", timeout=SETTLE_MS)
        except Exception:  # noqa: BLE001 - a slow page still gets read as it is.
            pass

    async def read_now(self) -> page_module.PageRead:
        page = self.require()
        listed = await self.check_site(page.url)
        raw = await page.evaluate(page_module.SCRIPT)
        read = page_module.parse(page.url, raw, listed)
        self.last_read = read
        return read

    async def look_now(self, page: Page) -> Look:
        """A picture of the visible part, with secret fields covered, for the model."""
        read = await self.read_now()
        covered = [f'[data-aether="{f.id}"]' for f in read.fields if f.sensitive]
        covered.append("input[type=password]")
        await page.evaluate(page_module.COVER, covered)
        try:
            picture = await self.capture(page, 70)
        finally:
            await page.evaluate(page_module.COVER, [])
        seen = await page.evaluate(page_module.VIEW)
        return Look(
            picture,
            int(seen.get("top") or 0),
            int(seen.get("height") or 0),
            int(seen.get("view") or 0),
            str(seen.get("text") or ""),
            read.title,
        )

    async def look(self) -> Look:
        async def work() -> Look:
            page = self.require()
            await self.check_site(page.url)
            return await self.look_now(page)

        result: Look = await self.step(work)
        return result

    async def scroll_for(self, direction: str, field: int | None = None) -> Look:
        """The model's scroll: a screen up or down, the top or bottom, or a field by its
        number from the last read; then a look."""

        async def work() -> Look:
            page = self.require()
            await self.check_site(page.url)
            if field is not None:
                read = self.last_read or await self.read_now()
                item = read.field(field)
                if item is None:
                    raise AppError("missing", "There's no field with that number on the page.", 404)
                await page.locator(f'[data-aether="{item.id}"]').first.evaluate(
                    "(el) => el.scrollIntoView({ block: 'center', behavior: 'instant' })"
                )
            else:
                await page.evaluate(page_module.MOVE, direction)
            await asyncio.sleep(0.2)  # Let lazy parts of the page draw.
            return await self.look_now(page)

        result: Look = await self.step(work)
        return result

    async def read(self) -> page_module.PageRead:
        result: page_module.PageRead = await self.step(self.read_now)
        return result

    async def capture(self, page: Page, quality: int) -> bytes:
        """A picture of what's on screen. In the Aether app, the app takes it (its view
        may be tucked out of sight under the chat, where Chromium's own picture would wait
        for a frame that never comes); otherwise straight from Chromium."""
        if self.desktop and self.chat is not None and not self.chat.is_closed():
            try:
                found = await asyncio.wait_for(
                    self.chat.evaluate(
                        "q => window.aetherDesktop && window.aetherDesktop.capture"
                        " ? window.aetherDesktop.capture(q) : null",
                        quality,
                    ),
                    15,
                )
            except Exception:  # noqa: BLE001 - an older app: Chromium's picture below.
                found = None
            if isinstance(found, str) and found.startswith("data:image/jpeg;base64,"):
                return base64.b64decode(found.split(",", 1)[1])
        assert self.context is not None
        session = await self.context.new_cdp_session(page)
        try:
            shot = await asyncio.wait_for(
                session.send("Page.captureScreenshot", {"format": "jpeg", "quality": quality}),
                15,
            )
        finally:
            try:
                await session.detach()
            except Exception:  # noqa: BLE001 - the page may have gone.
                pass
        return base64.b64decode(shot["data"])

    async def picture(self) -> bytes:
        async def work() -> bytes:
            page = self.require()
            await self.check_site(page.url)
            return await self.capture(page, 70)

        result: bytes = await self.step(work)
        return result

    async def type_values(self, fingerprint: str, values: list[tuple[int, str]]) -> list[Typed]:
        """Jake approved these values: type each into its field, if the page is unchanged."""

        async def work() -> list[Typed]:
            page = self.require()
            read = await self.read_now()
            if read.fingerprint != fingerprint:
                raise error("page_changed")
            done: list[Typed] = []
            for number, value in values:
                item = read.field(number)
                if item is None:
                    done.append(Typed(number, "", value, False, "no such field"))
                    continue
                if item.sensitive or rules.secret_value(value):
                    done.append(Typed(number, item.label, "", False, "for you to type"))
                    continue
                try:
                    await self.put(page, item, value)
                    done.append(Typed(number, item.label, value, True))
                except AppError as exc:
                    done.append(Typed(number, item.label, value, False, exc.message))
            self.last_read = None
            self.changed("typed")
            return done

        result: list[Typed] = await self.step(work)
        return result

    async def put(self, page: Page, item: page_module.Field, value: str) -> None:
        if item.kind == "radio":
            index = next(
                (
                    i
                    for i, (option, label) in enumerate(
                        zip(item.options, item.option_labels, strict=False)
                    )
                    if value.casefold() in (option.casefold(), label.casefold())
                ),
                None,
            )
            if index is None:
                raise AppError("bad_choice", "not one of its choices", 422)
            choice = page.locator(f'[data-aether="{item.option_ids[index]}"]')
            if item.aria:
                if await choice.get_attribute("aria-checked") != "true":
                    await choice.click()
            else:
                await choice.check(force=True)
            return
        target = page.locator(f'[data-aether="{item.id}"]')
        if await target.count() != 1:
            raise AppError("missing", "the field moved", 409)
        if item.kind == "checkbox":
            yes = value.strip().casefold() in ("yes", "true", "on", "checked", "1", "x")
            if item.aria:
                if (await target.get_attribute("aria-checked") == "true") != yes:
                    await target.click()
            else:
                await target.set_checked(yes, force=True)
        elif item.kind == "select" and item.aria:
            await self.choose(page, target, item, value)
        elif item.kind == "select":
            match = next(
                (
                    option
                    for option, label in zip(item.options, item.option_labels, strict=False)
                    if value.casefold() in (option.casefold(), label.casefold())
                ),
                None,
            )
            if match is None:
                raise AppError("bad_choice", "not one of its choices", 422)
            await target.select_option(value=match)
        else:
            if item.max_length and len(value) > item.max_length:
                raise AppError("too_long", f"longer than {item.max_length} characters", 422)
            await target.fill(value)

    async def choose(
        self, page: Page, target: Locator, item: page_module.Field, value: str
    ) -> None:
        """A list the site draws itself (role=listbox): open it, then pick the option."""
        label = next(
            (
                shown or option
                for option, shown in zip(item.options, item.option_labels, strict=False)
                if value.casefold() in (option.casefold(), shown.casefold())
            ),
            None,
        )
        if label is None:
            raise AppError("bad_choice", "not one of its choices", 422)
        await target.click()
        exact = re.compile(rf"^\s*{re.escape(label)}\s*$")
        option = page.locator("[role=option]").filter(has_text=exact).filter(visible=True)
        await option.first.click(timeout=5_000)
        await page.wait_for_timeout(300)  # The list closes and the page records the choice.

    async def press(
        self, fingerprint: str, action_id: str, name: str, confirmed: bool = False
    ) -> page_module.PageRead | None:
        """Jake tapped this button or link: press it, if it's allowed, the page is unchanged
        and it still has the name he saw."""

        async def work() -> page_module.PageRead | None:
            page = self.require()
            read = await self.read_now()
            if read.fingerprint != fingerprint:
                raise error("page_changed")
            action = next((a for a in read.actions if a.id == action_id), None)
            if action is None or action.name != name:
                raise error("page_changed")
            if action.blocked and not (action.final and confirmed):
                raise error("press_refused", action.blocked[0].upper() + action.blocked[1:] + ".")
            self.moved.clear()
            await self.mark_pass(page)
            await page.locator(f'[data-aether="{action.id}"]').click()
            try:  # A press that loads a new page does so within a moment.
                await asyncio.wait_for(self.moved.wait(), PRESS_NAVIGATES_SECONDS)
            except TimeoutError:
                missing = await page.evaluate(page_module.INVALID) if action.submits else []
                if missing:
                    self.note("The page didn't move on. It still needs: " + ", ".join(missing))
            await self.settle(page)
            self.changed("pressed")
            try:
                return await self.read_now()
            except AppError:
                return None  # The press led off the list; the blocked host is in state().

        result: page_module.PageRead | None = await self.step(work)
        return result

    # The live view and the user's own input. None of this reaches the model: pictures go
    # only to the app, and what the user types is neither stored nor logged.

    async def live(
        self, width: int, height: int, scale: float = 2, fps: float = LIVE_FPS
    ) -> AsyncGenerator[dict[str, Any] | None, None]:
        """Pictures of the page as it changes, for as long as the app watches: the newest
        each time, at most `fps` a second. None now and then while nothing changes, so
        the stream stays open. Follows a reopened window."""
        self.viewers += 1
        try:
            await self.step(partial(self.cast_start, width, height, scale))
            seen, idle = 0, 0.0
            while True:
                async with self.frame_ready:
                    try:
                        await asyncio.wait_for(
                            self.frame_ready.wait_for(partial(self.newer, seen)), 2
                        )
                    except TimeoutError:
                        frame = None
                    else:
                        seen = self.frame_seq
                        width, height = self.frame_size
                        frame = {
                            "data": self.frame,
                            "width": width,
                            "height": height,
                            "scroll": self.frame_scroll,
                        }
                if frame is not None:
                    idle = 0.0
                    yield frame
                    await asyncio.sleep(1 / fps)
                    continue
                idle += 2
                if self.cast is None and self.running:
                    try:
                        await self.step(partial(self.cast_start, width, height, scale))
                    except AppError:
                        pass
                if idle >= 14:
                    idle = 0.0
                    yield None
        finally:
            self.viewers -= 1
            if self.viewers <= 0:
                self.viewers = 0
                # In line with cast_start: a viewer that took over meanwhile (the app
                # reconnecting at a new size) keeps its picture and its layout.
                with suppress(AppError):
                    await self.step(self.unwatched)

    async def unwatched(self) -> None:
        if self.viewers > 0:
            return
        await self.cast_stop()
        await self.desktop_size()

    async def desktop_size(self) -> None:
        """Back to the desktop layout once nobody watches from a phone."""
        page = self.page
        if self.desktop or page is None or page.is_closed() or page.viewport_size == VIEWPORT:
            return
        try:
            await page.set_viewport_size(VIEWPORT)  # type: ignore[arg-type]
        except Exception:  # noqa: BLE001 - the window may be closing.
            pass

    def newer(self, seen: int) -> bool:
        return self.frame_seq > seen

    async def cast_start(self, width: int, height: int, scale: float = 2) -> None:
        page = self.require()
        if not await self.sites_now():
            raise error("browser_off")
        size = {
            "width": max(LIVE_MIN[0], min(LIVE_MAX[0], int(width))),
            "height": max(LIVE_MIN[1], min(LIVE_MAX[1], int(height))),
        }
        scale = max(1.0, min(2.0, scale))
        if self.cast is not None and self.cast_size == (size["width"], size["height"], scale):
            if self.frame:  # A new viewer gets the newest picture at once.
                async with self.frame_ready:
                    self.frame_seq += 1
                    self.frame_ready.notify_all()
            return
        await self.cast_stop()
        if not self.desktop and page.viewport_size != size:
            # (In the app the page keeps the size of its view on the Mac.)
            await page.set_viewport_size(size)  # type: ignore[arg-type]
        assert self.context is not None
        cast = await self.context.new_cdp_session(page)
        cast.on(
            "Page.screencastFrame",
            lambda params: asyncio.ensure_future(self.on_frame(cast, params)),
        )
        await cast.send(
            "Page.startScreencast",
            {
                "format": "jpeg",
                "quality": 55,
                "maxWidth": round(size["width"] * scale),
                "maxHeight": round(size["height"] * scale),
            },
        )
        self.cast, self.cast_size = cast, (size["width"], size["height"], scale)

    async def cast_stop(self) -> None:
        cast, self.cast, self.cast_size = self.cast, None, None
        self.frame = ""
        if cast is None:
            return
        try:
            await cast.send("Page.stopScreencast")
            await cast.detach()
        except Exception:  # noqa: BLE001 - the page may already be gone.
            pass

    async def on_frame(self, cast: CDPSession, params: dict[str, Any]) -> None:
        try:
            await cast.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]})
        except Exception:  # noqa: BLE001 - a stopped cast can't be acknowledged.
            return
        if cast is not self.cast:
            return
        meta = params.get("metadata") or {}
        async with self.frame_ready:
            self.frame = str(params.get("data") or "")
            self.frame_size = (
                int(meta.get("deviceWidth") or 0),
                int(meta.get("deviceHeight") or 0),
            )
            self.frame_scroll = float(meta.get("scrollOffsetY") or 0)
            self.frame_seq += 1
            self.frame_ready.notify_all()

    async def focus_now(self, page: Page) -> dict[str, Any] | None:
        """The field that has the keyboard: its label, whether it holds a secret, and the
        button Enter would press there."""
        found = await page.evaluate(page_module.FOCUS)
        if not found:
            return None
        words = " ".join(str(found.get(k) or "") for k in ("label", "name", "id"))
        secret = rules.sensitive(
            "text", str(found.get("type") or ""), str(found.get("autocomplete") or ""), words
        )
        return {
            "label": page_module.plain(found.get("label")) or "this field",
            "secret": secret is not None,
            "send": str(found.get("send") or ""),
        }

    async def tap(self, x: float, y: float, confirm: str) -> dict[str, Any]:
        """The user tapped the live view at (x, y), in the page's own pixels. A button or link
        that finishes something is pressed only once they confirm it by its name."""

        async def work() -> dict[str, Any]:
            page = self.require()
            await self.check_site(page.url)
            hit = await page.evaluate(page_module.POINT, [x, y])
            name = str(hit.get("name") or "")
            pressing = hit.get("kind") in ("button", "link")
            if pressing and rules.finishes(name) and confirm != name:
                return {"done": False, "confirm": name}
            self.moved.clear()
            if pressing:
                await self.mark_pass(page)
            await page.mouse.click(x, y)
            if pressing:
                try:
                    await asyncio.wait_for(self.moved.wait(), PRESS_NAVIGATES_SECONDS)
                except TimeoutError:
                    pass
                await self.settle(page)
            return {
                "done": True,
                "pressed": name if pressing else "",
                "confirmed": pressing and confirm == name and bool(name),
                "focus": await self.focus_now(page) if self.running else None,
            }

        result: dict[str, Any] = await self.step(work)
        return result

    async def scroll(self, x: float, y: float, dy: float) -> dict[str, Any]:
        """Scroll at once, outside the one-step-at-a-time line: a swipe shouldn't wait for
        a page read. Returns the page's scroll position for the live view to line up."""
        page = self.require()
        await self.check_site(page.url)
        try:
            moved = await asyncio.wait_for(page.evaluate(page_module.SCROLL, [x, y, dy]), 5)
        except Exception:  # noqa: BLE001 - a page mid-navigation scrolls next time.
            return {"done": False}
        return {"done": True, "scroll": moved.get("scroll"), "inner": bool(moved.get("inner"))}

    async def hover(self, x: float, y: float) -> None:
        """The pointer moved over the live view (a mouse, not a finger): move it on the page
        too, so menus and hover states show. Skipped while a step runs; nothing is pressed."""
        page = self.page
        if page is None or page.is_closed() or self.lock.locked():
            return
        try:
            await self.check_site(page.url)
            await asyncio.wait_for(page.mouse.move(x, y), 2)
        except Exception:  # noqa: BLE001 - a move that misses doesn't matter.
            pass

    async def type_text(self, text: str) -> dict[str, Any]:
        """Type what the user wrote into the field that has the keyboard. The text is not
        kept, logged or returned."""

        async def work() -> dict[str, Any]:
            page = self.require()
            await self.check_site(page.url)
            focus = await self.focus_now(page)
            if focus is None:
                return {"done": False, "note": "Tap a field on the page first."}
            if len(text) > 24:
                await page.keyboard.insert_text(text)  # A paste: one event, not a key each.
            else:
                await page.keyboard.type(text)
            return {"done": True, "focus": focus}

        result: dict[str, Any] = await self.step(work, quiet=True)
        return result

    async def key(self, key: str, confirm: str) -> dict[str, Any]:
        """One key from the app's keys. Enter in a form presses its button, so Enter is
        confirmed like that button when it finishes something (or sends a form without one)."""
        if key not in KEYS:
            raise AppError("bad_key", "That key isn't one Aether sends.", 422)

        async def work() -> dict[str, Any]:
            page = self.require()
            await self.check_site(page.url)
            focus = await self.focus_now(page)
            send = str(focus["send"]) if focus else ""
            if key == "Enter" and send and (rules.finishes(send) or send == "the form"):
                if confirm != send:
                    return {"done": False, "confirm": send}
            self.moved.clear()
            if key == "Enter":
                await self.mark_pass(page)
            await page.keyboard.press(key)
            if key == "Enter":
                try:
                    await asyncio.wait_for(self.moved.wait(), PRESS_NAVIGATES_SECONDS)
                except TimeoutError:
                    pass
                await self.settle(page)
            return {
                "done": True,
                "pressed": f"Enter ({send})" if key == "Enter" and send else "",
                "confirmed": bool(send) and confirm == send,
                "focus": await self.focus_now(page) if self.running else None,
            }

        result: dict[str, Any] = await self.step(work)
        return result
