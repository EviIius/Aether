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
import logging
import os
import re
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..errors import AppError
from . import page as page_module
from . import rules, sites

if TYPE_CHECKING:
    from playwright.async_api import BrowserContext, Locator, Page, Playwright, Request, Route

log = logging.getLogger(__name__)

SETTLE_MS = 30_000
PRESS_NAVIGATES_SECONDS = 1.5
LOOPBACK = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
ACTION_SECONDS = 120
WAIT_SECONDS = 20
VIEWPORT = {"width": 1280, "height": 900}

ERRORS = {
    "browser_off": ("Turn on Websites in Settings and list a site first.", 409),
    "browser_not_running": ("Aether's browser isn't open. Open a site first.", 409),
    "site_not_listed": ("That address isn't on a site in your list.", 403),
    "page_changed": ("The page changed since it was read. Read it again.", 409),
    "browser_busy": ("The browser is busy with another step. Try again in a moment.", 409),
    "browser_failed": ("The browser couldn't do that.", 502),
    "browser_timeout": ("The page took too long.", 504),
    "press_refused": ("Aether can't press that one.", 403),
}


def error(code: str, detail: str = "") -> AppError:
    message, status = ERRORS[code]
    return AppError(code, f"{message} {detail}".strip(), status)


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
    ) -> None:
        self.profile = profile
        self.sites_now = sites_now
        self.headless = (sys.platform != "darwin") if headless is None else headless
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

    # Lifecycle

    @property
    def running(self) -> bool:
        return self.page is not None and not self.page.is_closed()

    async def start(self) -> Page:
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

        self.profile.mkdir(parents=True, exist_ok=True)
        os.chmod(self.profile, 0o700)
        self.playwright = await async_playwright().start()
        self.context = await self.playwright.chromium.launch_persistent_context(
            str(self.profile),
            headless=self.headless,
            accept_downloads=False,
            service_workers="block",
            viewport=VIEWPORT,  # type: ignore[arg-type]
            args=["--disable-features=Translate", "--no-default-browser-check"],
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

    async def close(self) -> None:
        context, playwright = self.context, self.playwright
        self.context = self.page = self.playwright = None
        self.last_read = None
        try:
            if context is not None:
                await context.close()
        finally:
            if playwright is not None:
                await playwright.stop()
        self.changed("closed")

    def watch(self, page: Page) -> None:
        page.on("dialog", lambda dialog: asyncio.ensure_future(self.on_dialog(dialog)))
        page.on(
            "filechooser",
            lambda _chooser: self.note("The page asked for a file; Aether doesn't upload files."),
        )
        page.on("framenavigated", lambda frame: self.on_navigated(frame))
        page.on("close", lambda _page: self.changed("closed"))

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

    def note(self, text: str) -> None:
        self.notice = text
        self.changed("notice")

    def changed(self, why: str) -> None:
        self.on_change({"why": why, **self.state()})

    def state(self) -> dict[str, Any]:
        url = self.page.url if self.running and self.page is not None else ""
        return {
            "running": self.running,
            "url": url if url not in ("about:blank", "") else "",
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
                self.changed("blocked")
                await route.abort("blockedbyclient")
                return
            self.blocked = ""
        elif sites.host_of(request.url) in LOOPBACK and not sites.allowed(
            request.url, await self.sites_now()
        ):
            # A page may not reach other services on this Mac (Aether itself, Ollama).
            await route.abort("blockedbyclient")
            return
        await route.continue_()

    # Steps. Each holds the lock and has a time limit.

    async def step(self, work: Callable[[], Awaitable[Any]]) -> Any:
        """One step at a time: a second waits its turn, briefly."""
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
                log.warning("browser step failed: %s", type(exc).__name__, exc_info=True)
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

    async def open(self, url: str) -> dict[str, Any]:
        """Jake's tap: open an address on a listed site."""
        await self.check_site(url)

        async def work() -> dict[str, Any]:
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

    async def read(self) -> page_module.PageRead:
        result: page_module.PageRead = await self.step(self.read_now)
        return result

    async def picture(self) -> bytes:
        async def work() -> bytes:
            page = self.require()
            await self.check_site(page.url)
            data: bytes = await page.screenshot(type="jpeg", quality=70)
            return data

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
        self, fingerprint: str, action_id: str, name: str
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
            if action.blocked:
                raise error("press_refused", action.blocked[0].upper() + action.blocked[1:] + ".")
            self.moved.clear()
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
