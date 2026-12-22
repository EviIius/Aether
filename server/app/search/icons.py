"""A site's icon for the source labels: /favicon.ico, or the one its home page names."""

from __future__ import annotations

import asyncio
from html.parser import HTMLParser
from urllib.parse import urljoin

from .fetch import read_network

SECONDS = 8.0
LARGEST = 200_000
KINDS = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\x00\x00\x01\x00", "image/x-icon"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF8", "image/gif"),
)


def kind(data: bytes) -> str | None:
    """What a picture is, by its first bytes: servers often call one something else. No SVG,
    which can carry scripts."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return next((mime for start, mime in KINDS if data.startswith(start)), None)


class Links(HTMLParser):
    """The icons a page names, the ones made for a tab first."""

    def __init__(self) -> None:
        super().__init__()
        self.found: list[tuple[int, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "link":
            return
        told = {name: value or "" for name, value in attrs}
        rel, href = told.get("rel", "").lower().split(), told.get("href", "").strip()
        if not href or href.startswith("data:"):
            return
        if "svg" in told.get("type", "") or href.split("?")[0].lower().endswith(".svg"):
            return
        if "icon" in rel:
            self.found.append((0, href))
        elif "apple-touch-icon" in rel or "apple-touch-icon-precomposed" in rel:
            self.found.append((1, href))


def named(html: str, base: str) -> list[str]:
    links = Links()
    links.feed(html)
    urls = [urljoin(base, href) for _, href in sorted(links.found, key=lambda item: item[0])]
    return [url for url in dict.fromkeys(urls) if url.startswith("https://")][:3]


async def picture(url: str) -> tuple[str, bytes] | None:
    try:
        raw = await read_network(url, LARGEST)
    except Exception:  # noqa: BLE001 - whatever goes wrong, there's no icon there.
        return None
    mime = kind(raw.data)
    return (mime, raw.data) if mime else None


async def icon(host: str) -> tuple[str, bytes] | None:
    try:
        async with asyncio.timeout(SECONDS):
            home = f"https://{host}/"
            if found := await picture(home + "favicon.ico"):
                return found
            page = await read_network(home)
            for url in named(page.data.decode("utf-8", errors="replace"), page.url):
                if found := await picture(url):
                    return found
    except Exception:  # noqa: BLE001
        pass
    return None
