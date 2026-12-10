"""Aether's browser, driven by the user's taps (P4.1). See docs/next/website-forms/DESIGN.md.

Every route here is something the user did in the app: open a listed site, go back, reload,
press a button or link they tapped, type the values they approved. No agent run, routine
or connected app can reach these; the model only has `page_fields` and `fill_page`.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from time import monotonic
from typing import Any

from fastapi import APIRouter, Query, Request, Response
from sse_starlette import EventSourceResponse

from ..browser import drafts, sites
from ..browser.page import PageRead
from ..browser.session import Browser
from ..db import activity, settings
from ..db.core import Store
from ..errors import AppError
from ..schemas import (
    BrowserOpen,
    BrowserPress,
    BrowserSite,
    BrowserState,
    PageAction,
    PageDraft,
    PageSensitive,
    PageType,
    PageView,
)

router = APIRouter(prefix="/api/browser")


class Changes:
    """The browser's state as it changes, to every open app (Server-Sent Events)."""

    def __init__(self) -> None:
        self.listeners: set[asyncio.Queue[dict[str, Any]]] = set()

    def publish(self, event: dict[str, Any]) -> None:
        for queue in list(self.listeners):
            if queue.qsize() < 50:
                queue.put_nowait(event)

    async def follow(self) -> AsyncIterator[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.listeners.add(queue)
        try:
            while True:
                yield await queue.get()
        finally:
            self.listeners.discard(queue)


def browser(request: Request) -> Browser:
    found: Browser = request.app.state.browser
    return found


async def listed(store: Store) -> list[sites.Site]:
    """Jake's sites while Websites is on; none while it's off, so nothing loads."""
    values = await settings.get(store)
    return sites.parse(values["browser.sites"]) if values["browser.enabled"] else []


async def state(request: Request) -> BrowserState:
    values = await settings.get(request.app.state.store)
    now = browser(request).state()
    return BrowserState(
        enabled=bool(values["browser.enabled"]),
        running=now["running"],
        url=now["url"],
        blocked=now["blocked"],
        notice=now["notice"],
        sites=[
            BrowserSite(host=s.host, start=s.start) for s in sites.parse(values["browser.sites"])
        ],
    )


def view(read: PageRead) -> PageView:
    return PageView(
        url=read.url,
        title=read.title,
        fingerprint=read.fingerprint,
        fields=len(read.fields),
        sensitive=[
            PageSensitive(number=f.number, label=f.label, why=f.sensitive)
            for f in read.fields
            if f.sensitive
        ],
        actions=[
            PageAction(id=a.id, kind=a.kind, name=a.name, host=a.host, blocked=a.blocked)  # type: ignore[arg-type]
            for a in read.actions
        ],
        frames=len(read.frames),
    )


@router.get("/state")
async def get_state(request: Request) -> BrowserState:
    return await state(request)


@router.get("/events")
async def events(request: Request) -> EventSourceResponse:
    changes: Changes = request.app.state.browser_changes

    async def stream() -> AsyncIterator[dict[str, str]]:
        yield {"event": "browser.state", "data": (await state(request)).model_dump_json()}
        async for _event in changes.follow():
            if await request.is_disconnected():
                break
            yield {"event": "browser.state", "data": (await state(request)).model_dump_json()}

    return EventSourceResponse(
        stream(), ping=15, headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


@router.post("/open")
async def open_site(body: BrowserOpen, request: Request) -> BrowserState:
    """The user's tap: open a start address, or an address they typed, on a listed site."""
    await browser(request).open(body.url)
    return await state(request)


@router.post("/back")
async def back(request: Request) -> BrowserState:
    await browser(request).back()
    return await state(request)


@router.post("/reload")
async def reload(request: Request) -> BrowserState:
    await browser(request).reload()
    return await state(request)


@router.post("/close")
async def close(request: Request) -> BrowserState:
    await browser(request).close()
    return await state(request)


@router.get("/page")
async def page(request: Request) -> PageView:
    """The page now, for the browser sheet: its buttons and links, and fields in brief."""
    return view(await browser(request).read())


@router.get("/picture")
async def picture(request: Request) -> Response:
    """The page as it looks now. Kept in memory only; never stored."""
    data = await browser(request).picture()
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/press")
async def press(body: BrowserPress, request: Request) -> PageView | None:
    """The user tapped a button or link on the browser sheet: press that one."""
    started = monotonic()
    store = request.app.state.store
    try:
        read = await browser(request).press(body.fingerprint, body.action_id, body.name)
    except AppError as exc:
        await activity.record_browser(
            store,
            "press",
            body.name,
            "refused" if exc.code == "press_refused" else "failed",
            exc.message,
            None,
        )
        raise
    await activity.record_browser(
        store, "press", body.name, "done", None, (monotonic() - started) * 1000
    )
    return view(read) if read else None


@router.get("/drafts")
async def list_drafts(request: Request, message_id: str = Query(max_length=120)) -> list[PageDraft]:
    return await drafts.for_message(request.app.state.store, message_id)


@router.post("/drafts/{identifier}/type")
async def type_draft(identifier: str, body: PageType, request: Request) -> PageDraft:
    """The user's tap on Type into page: type the values they kept, nothing else."""
    return await drafts.type_draft(
        request.app.state.store,
        browser(request),
        identifier,
        [(v.number, v.value) for v in body.values],
    )


@router.post("/drafts/{identifier}/dismiss")
async def dismiss(identifier: str, request: Request) -> PageDraft:
    return await drafts.dismiss(request.app.state.store, identifier)
