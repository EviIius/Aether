"""Site icons: /favicon.ico, or the one the home page names, and nothing otherwise."""

from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.search import icons
from app.search.fetch import RawPage
from tests.test_chat import chat_app  # noqa: F401

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40
HOME = """<html><head><link rel="stylesheet" href="/a.css">
<link rel="icon" type="image/svg+xml" href="/logo.svg"><link rel="mask-icon" href="/m.svg">
<link rel="apple-touch-icon" href="/touch.png"><link rel="shortcut icon" href="img/tab.png?v=2">
<link rel="icon" href="data:image/png;base64,AAAA"><link rel="icon" href="http://plain.example/i.png">
</head></html>"""


def test_the_pages_own_icon_is_found() -> None:
    # The one made for a tab first; no SVG, no data in the page, nothing unencrypted.
    assert icons.named(HOME, "https://www.example.org/en/") == [
        "https://www.example.org/en/img/tab.png?v=2",
        "https://www.example.org/touch.png",
    ]


def test_a_picture_is_known_by_its_bytes() -> None:
    assert icons.kind(PNG) == "image/png"
    assert icons.kind(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "image/webp"
    assert icons.kind(b"<svg onload='x()'>") is None and icons.kind(b"<html>") is None


async def test_icons_are_kept_and_a_miss_is_quiet(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, _ = chat_app
    pages: dict[str, Any] = {
        "https://named.example/": HOME.encode(),
        "https://named.example/img/tab.png?v=2": PNG,
        "https://plain.example/favicon.ico": PNG,
        "https://none.example/": b"<html></html>",
    }
    asked: list[str] = []

    async def read(url: str, limit: int = 0) -> RawPage:
        asked.append(url)
        if url not in pages:
            raise ValueError("HTTP 404")
        return RawPage(url, pages[url], "text/plain")

    monkeypatch.setattr(icons, "read_network", read)
    for host in ("plain.example", "named.example"):
        for _ in range(2):  # The second time from the Mac.
            answer = await client.get(f"/api/favicon/{host}")
            assert (answer.status_code, answer.headers["content-type"]) == (200, "image/png")
            assert answer.content == PNG
    assert asked == [
        "https://plain.example/favicon.ico",
        "https://named.example/favicon.ico",
        "https://named.example/",
        "https://named.example/img/tab.png?v=2",
    ]
    asked.clear()
    for _ in range(2):
        answer = await client.get("/api/favicon/none.example")
        assert answer.status_code == 204 and "max-age=3600" in answer.headers["cache-control"]
    assert asked == ["https://none.example/favicon.ico", "https://none.example/"]
    # A day later it's asked again.
    await app.state.store.execute("UPDATE favicons SET fetched_at='2026-01-01T00:00:00+00:00'")
    pages["https://none.example/favicon.ico"] = PNG
    assert (await client.get("/api/favicon/none.example")).status_code == 200
    assert (await client.get("/api/favicon/not%20a%20host")).status_code == 404
