"""Aether's browser, driven by the user's taps (P4.1). See docs/next/website-forms/DESIGN.md.

Every route here is something the user did in the app: open a listed site, go back, reload,
press a button or link they tapped, type the values they approved, and, in the live view,
tap, scroll and type on the page themselves. No agent run, routine or connected app can
reach these; the model only has `open_page`, `page_fields` and `fill_page`. What the user
types in the live view is passed to the page and forgotten: never stored, logged or shown
to a model.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
from collections import deque
from collections.abc import AsyncIterator
from time import monotonic
from typing import Any

from fastapi import APIRouter, Query, Request, Response, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from sse_starlette import EventSourceResponse

from ..browser import drafts, sites
from ..browser.page import PageRead
from ..browser.session import SOCKET_FPS, Browser
from ..db import activity, settings
from ..db.core import Store
from ..errors import AppError
from ..schemas import (
    BrowserFocus,
    BrowserInput,
    BrowserKey,
    BrowserOpen,
    BrowserPress,
    BrowserScroll,
    BrowserSite,
    BrowserState,
    BrowserTap,
    BrowserText,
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


async def window(store: Store) -> bool:
    """Whether Jake wants Aether's browser in a window on the Mac too."""
    return bool((await settings.get(store))["browser.show_window"])


async def state(request: Request) -> BrowserState:
    values = await settings.get(request.app.state.store)
    now = browser(request).state()
    return BrowserState(
        enabled=bool(values["browser.enabled"]),
        running=now["running"],
        window=now["window"],
        url=now["url"],
        loading=now["loading"],
        agent=now["agent"],
        blocked=now["blocked"],
        notice=now["notice"],
        mode=now["mode"],
        app=now["app"],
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
            PageAction(
                id=a.id,
                kind=a.kind,  # type: ignore[arg-type]
                name=a.name,
                host=a.host,
                blocked=a.blocked,
                final=a.final,
            )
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
        read = await browser(request).press(
            body.fingerprint, body.action_id, body.name, body.confirmed
        )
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
        store,
        "press",
        body.name,
        "done",
        "You confirmed it first." if body.confirmed else None,
        (monotonic() - started) * 1000,
    )
    return view(read) if read else None


def answer(result: dict[str, Any]) -> BrowserInput:
    focus = result.get("focus")
    scrolled = result.get("scroll")
    return BrowserInput(
        done=bool(result.get("done")),
        scroll=float(scrolled) if isinstance(scrolled, (int, float)) else None,
        inner=bool(result.get("inner")),
        confirm=str(result.get("confirm") or ""),
        pressed=str(result.get("pressed") or ""),
        note=str(result.get("note") or ""),
        focus=BrowserFocus(**focus) if focus else None,
    )


async def pressed(request: Request, result: dict[str, Any], started: float) -> None:
    await logged(request.app.state.store, result, started)


async def logged(store: Store, result: dict[str, Any], started: float) -> None:
    """A tap or Enter that pressed a button or link goes in Activity, by the button's name.
    Taps elsewhere, scrolling, pointer moves and typing don't."""
    if result.get("pressed"):
        await activity.record_browser(
            store,
            "tap",
            str(result["pressed"]),
            "done",
            "You confirmed it first." if result.get("confirmed") else None,
            (monotonic() - started) * 1000,
        )


@router.get("/live")
async def live(
    request: Request,
    width: int = Query(default=1280, ge=1, le=10_000),
    height: int = Query(default=900, ge=1, le=10_000),
    scale: float = Query(default=2, ge=0.5, le=4),
) -> EventSourceResponse:
    """The page as it changes, as pictures, while the app shows the live view. The page is
    laid out for the app's box (width × height, clamped) and pictured at `scale` (the
    screen's pixel ratio, 1–2). Pictures go only to the app and are kept in memory only."""
    found = browser(request)
    found.require()
    if not await found.sites_now():
        raise AppError("browser_off", "Turn on Websites in Settings and list a site first.", 409)

    async def stream() -> AsyncIterator[dict[str, str]]:
        async for frame in found.live(width, height, scale):
            if await request.is_disconnected():
                break
            if frame is None:
                yield {"event": "browser.idle", "data": "{}"}
                continue
            yield {"event": "browser.frame", "data": json.dumps(frame)}

    return EventSourceResponse(
        stream(), ping=15, headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    )


def fields(message: dict[str, Any]) -> dict[str, Any]:
    """A live-connection message without its kind and id, for the request models."""
    return {key: value for key, value in message.items() if key not in ("t", "id")}


@router.websocket("/socket")
async def socket(
    link: WebSocket,
    width: int = Query(default=1280, ge=1, le=10_000),
    height: int = Query(default=900, ge=1, le=10_000),
    scale: float = Query(default=2, ge=0.5, le=4),
) -> None:
    """The live view over one connection: pictures of the page as it changes (binary: a
    2-byte length, a JSON header {width, height, scroll}, then the JPEG), up to SOCKET_FPS a
    second, and the user's input the other way, as JSON: tap, scroll, move, type and key,
    each with an `id` the answer carries back (`{"t": "reply", "id", ...BrowserInput}`).
    The same steps, checks, confirmations and Activity entries as the routes below; what's
    typed is passed to the page and forgotten. The security middleware has already
    checked the host, the origin and the Tailscale user."""
    found: Browser = link.app.state.browser
    store: Store = link.app.state.store
    await link.accept()
    try:
        found.require()
        if not await found.sites_now():
            raise AppError(
                "browser_off", "Turn on Websites in Settings and list a site first.", 409
            )
    except AppError as exc:
        await link.send_json({"t": "error", "code": exc.code, "message": exc.message})
        await link.close(code=4409)
        return

    async def pictures() -> None:
        try:
            async for frame in found.live(width, height, scale, fps=SOCKET_FPS):
                if frame is None:
                    continue
                header = json.dumps(
                    {"width": frame["width"], "height": frame["height"], "scroll": frame["scroll"]}
                ).encode()
                await link.send_bytes(
                    len(header).to_bytes(2, "big") + header + base64.b64decode(frame["data"])
                )
        except AppError as exc:  # The browser closed, or Websites was turned off.
            with contextlib.suppress(Exception):
                await link.send_json({"t": "error", "code": exc.code, "message": exc.message})
                await link.close(code=4409)

    inbox: deque[dict[str, Any]] = deque()
    arrived = asyncio.Event()
    busy: set[asyncio.Task[None]] = set()

    async def reply(ident: Any, result: dict[str, Any] | AppError) -> None:
        if isinstance(result, AppError):
            body: dict[str, Any] = {"error": {"code": result.code, "message": result.message}}
        else:
            body = answer(result).model_dump()
        with contextlib.suppress(Exception):  # The app may have gone meanwhile.
            await link.send_json({"t": "reply", "id": ident, **body})

    async def scrolled(message: dict[str, Any]) -> None:
        try:
            body = BrowserScroll.model_validate(fields(message))
            await reply(message.get("id"), await found.scroll(body.x, body.y, body.dy))
        except AppError as exc:
            await reply(message.get("id"), exc)
        except ValidationError:
            await reply(message.get("id"), AppError("bad_input", "That input isn't valid.", 422))

    async def steps() -> None:
        """Taps, typing and keys, one after another in the order sent. Typing that piles up
        while a step runs goes to the page as one piece."""
        while True:
            while not inbox:
                arrived.clear()
                await arrived.wait()
            message = inbox.popleft()
            kind = message.get("t")
            ident = message.get("id")
            started = monotonic()
            try:
                if kind == "tap":
                    tapped = BrowserTap.model_validate(fields(message))
                    result = await found.tap(tapped.x, tapped.y, tapped.confirm)
                    await logged(store, result, started)
                    await reply(ident, result)
                elif kind == "key":
                    pressed_key = BrowserKey.model_validate(fields(message))
                    result = await found.key(pressed_key.key, pressed_key.confirm)
                    await logged(store, result, started)
                    await reply(ident, result)
                elif kind == "type":
                    text = BrowserText.model_validate(fields(message)).text
                    idents = [ident]
                    while inbox and inbox[0].get("t") == "type":
                        more = str(inbox[0].get("text") or "")
                        if len(text) + len(more) > 2000:
                            break
                        text += more
                        idents.append(inbox.popleft().get("id"))
                    result = await found.type_text(text)
                    for each in idents:
                        await reply(each, result)
            except AppError as exc:
                await reply(ident, exc)
            except ValidationError:
                await reply(ident, AppError("bad_input", "That input isn't valid.", 422))

    sender = asyncio.create_task(pictures())
    worker = asyncio.create_task(steps())
    try:
        while True:
            message = await link.receive_json()
            if not isinstance(message, dict):
                continue
            kind = message.get("t")
            if kind == "move":
                # Mouse moves: the newest only, and never queued behind a step.
                with contextlib.suppress(TypeError, ValueError):
                    x, y = float(message.get("x", -1)), float(message.get("y", -1))
                    if 0 <= x <= 10_000 and 0 <= y <= 10_000:
                        await found.hover(x, y)
            elif kind == "scroll":
                task = asyncio.create_task(scrolled(message))
                busy.add(task)
                task.add_done_callback(busy.discard)
            elif kind in ("tap", "key", "type"):
                inbox.append(message)
                arrived.set()
    except (WebSocketDisconnect, RuntimeError, ValueError):
        pass  # Gone, or sent something that isn't JSON.
    finally:
        for task in (sender, worker, *busy):
            task.cancel()
        for task in (sender, worker, *busy):
            with contextlib.suppress(BaseException):
                await task


@router.post("/tap")
async def tap(body: BrowserTap, request: Request) -> BrowserInput:
    """The user tapped the live view. A button that finishes something comes back as
    `confirm` with its name; pressing it takes a second tap with that name."""
    started = monotonic()
    result = await browser(request).tap(body.x, body.y, body.confirm)
    await pressed(request, result, started)
    return answer(result)


@router.post("/scroll")
async def scroll(body: BrowserScroll, request: Request) -> BrowserInput:
    return answer(await browser(request).scroll(body.x, body.y, body.dy))


@router.post("/type")
async def type_text(body: BrowserText, request: Request) -> BrowserInput:
    """What the user typed in the live view, into the field that has the keyboard."""
    return answer(await browser(request).type_text(body.text))


@router.post("/key")
async def key(body: BrowserKey, request: Request) -> BrowserInput:
    started = monotonic()
    result = await browser(request).key(body.key, body.confirm)
    await pressed(request, result, started)
    return answer(result)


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
