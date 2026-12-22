import re
from datetime import UTC, datetime, timedelta
from time import monotonic
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import Response

from ..db import settings
from ..db.connections import now
from ..errors import AppError
from ..schemas import SearchStatus, SearchTest, SearchTestResult
from ..search import icons
from ..search.providers import Providers

router = APIRouter(prefix="/api")


def providers(request: Request) -> Providers:
    return Providers(request.app.state.store, {}, request.app.state.search.fixtures)


@router.get("/search/status")
async def status(request: Request) -> list[SearchStatus]:
    service = providers(request)
    service.values = await settings.get(service.store)
    return await service.status()


@router.post("/search/test")
async def test(body: SearchTest, request: Request) -> SearchTestResult:
    service = providers(request)
    service.values = await settings.get(service.store)
    clock = monotonic()
    try:
        results = await service.request(body.provider, "test", "any")
        return SearchTestResult(
            ok=bool(results), results=results[:3], ms=(monotonic() - clock) * 1000
        )
    except Exception as exc:
        return SearchTestResult(
            ok=False, results=[], ms=(monotonic() - clock) * 1000, error=str(exc)[:200]
        )


NO_ICON = timedelta(days=1)  # Before a site without one is asked again.


@router.get("/favicon/{domain}")
async def favicon(domain: str, request: Request) -> Response:
    """A site's icon, kept on the Mac; 204 when it has none, and the app shows its letter."""
    try:
        host = domain.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise AppError("not_found", "Favicon unavailable.", 404) from exc
    if not re.fullmatch(r"[a-z0-9.-]{1,253}", host) or urlsplit("https://" + host).hostname != host:
        raise AppError("not_found", "Favicon unavailable.", 404)
    none = Response(status_code=204, headers={"Cache-Control": "private, max-age=3600"})
    store = request.app.state.store
    if request.app.state.search.fixtures.directory:
        return none
    cached = await store.one("SELECT * FROM favicons WHERE domain=?", (host,))
    if cached and not cached["data"]:
        asked = datetime.fromisoformat(str(cached["fetched_at"]).replace("Z", "+00:00"))
        if datetime.now(UTC) - asked < NO_ICON:
            return none
    if not cached or not cached["data"]:
        found = await icons.icon(host)
        mime, data = found or (None, None)
        await store.execute(
            "INSERT OR REPLACE INTO favicons VALUES (?,?,?,?)", (host, mime, data, now())
        )
        if not found:
            return none
    else:
        mime, data = str(cached["mime_type"]), bytes(cached["data"])
    return Response(data, media_type=mime, headers={"Cache-Control": "private, max-age=86400"})
