"""A page as a browser draws it, for the ones whose words come in with scripts (many shops).

An invisible window of Aether's own Chromium, signed in to nothing: a new one for each look,
which keeps nothing, loads no pictures, and reaches public addresses only.
"""

from __future__ import annotations

import asyncio
import sys
from contextlib import suppress
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from ..search.fetch import RawPage, _public_address

if TYPE_CHECKING:
    from playwright.async_api import Request, Route

SECONDS = 40.0
SETTLE_MS = 6000  # For the scripts that fill the page in.
SKIPPED = {"image", "media", "font"}
# A shop's page often has "Sold out" and "Add to cart" in it, and shows one of them.
SHOWN = """() => {
  for (const el of document.body ? [...document.body.querySelectorAll("*")] : [])
    if (!/^(SCRIPT|META|LINK|BR|WBR)$/.test(el.tagName) &&
        el.checkVisibility && !el.checkVisibility({visibilityProperty: true})) el.remove()
}"""
SAYS = r"""(signs) => {
  const text = document.body ? document.body.innerText : "";
  return !/[$\u20ac\u00a3]\s?\d/.test(text) || new RegExp(signs, "i").test(text)
}"""
_one = asyncio.Lock()  # A browser takes a few hundred megabytes: one at a time.


class Guard:
    """Which requests of a page go out: only to public addresses, and no pictures."""

    def __init__(self) -> None:
        self.known: dict[str, bool] = {}

    async def public(self, url: str) -> bool:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if parts.scheme != "https" or parts.port not in (None, 443):
            return False
        if host not in self.known:
            try:
                await asyncio.to_thread(_public_address, f"https://{host}/")
                self.known[host] = True
            except (ValueError, OSError):
                self.known[host] = False
        return self.known[host]

    async def __call__(self, route: Route, request: Request) -> None:
        if request.resource_type in SKIPPED or not await self.public(request.url):
            await route.abort("blockedbyclient")
        else:
            await route.continue_()


async def drawn(url: str, signs: str = "") -> RawPage:
    """The page once its scripts have filled it in. One with a price on it is waited for until
    it says one of the `signs` too (a pattern), for a while."""
    from playwright.async_api import Error, async_playwright

    guard = Guard()
    if not await guard.public(url):
        raise ValueError("not a public address")
    async with _one:
        try:
            async with asyncio.timeout(SECONDS), async_playwright() as playwright:
                browser = await playwright.chromium.launch(
                    # The full Chromium on the Mac, as for Aether's browser panel.
                    channel="chromium" if sys.platform == "darwin" else None,
                    args=[
                        "--disable-features=Translate,AutofillServerCommunication",
                        "--no-default-browser-check",
                    ],
                )
                try:
                    context = await browser.new_context(
                        accept_downloads=False,
                        service_workers="block",
                        viewport={"width": 1280, "height": 900},
                    )
                    await context.route("**/*", guard)
                    await context.route_web_socket("**/*", lambda socket: socket.close())
                    page = await context.new_page()
                    answer = await page.goto(url, wait_until="domcontentloaded")
                    if answer is not None and answer.status >= 400:
                        raise ValueError(f"HTTP {answer.status}")
                    with suppress(Error):  # Some pages never stop asking for more.
                        await page.wait_for_load_state("networkidle", timeout=SETTLE_MS)
                    if signs:  # A shop often says last whether it can be bought.
                        with suppress(Error):
                            await page.wait_for_function(SAYS, arg=signs, timeout=SETTLE_MS)
                    with suppress(Error):
                        await page.evaluate(SHOWN)
                    html = await page.content()
                    return RawPage(page.url, html.encode(), "text/html; charset=utf-8")
                finally:
                    await browser.close()
        except TimeoutError:
            raise ValueError("timed out") from None
        except Error as exc:
            reason = "timed out" if "Timeout" in str(exc) else "the browser couldn't open it"
            raise ValueError(reason) from None
