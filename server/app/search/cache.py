import asyncio
import hashlib
import json
from datetime import UTC, datetime, timedelta

from ..db.core import Store
from ..providers.base import Adapter
from .extract import Page, extract_async
from .fetch import read_network
from .fixtures import Fixtures


async def lookup(store: Store, url: str, fixtures: Fixtures, freshness: str = "any") -> Page | None:
    if fixtures.recording or fixtures.directory:
        return None
    date = datetime.now(UTC)
    # Retention and reuse are separate: a recent-information request must not
    # reuse an old snapshot merely because the user keeps pages for 7/30 days.
    cutoff = (date - timedelta(minutes=30)).isoformat() if freshness != "any" else None
    cached = await store.one(
        "SELECT * FROM page_cache WHERE url=? AND expires_at>? AND error IS NULL "
        "AND (? IS NULL OR fetched_at>?)",
        (url, date.isoformat(), cutoff, cutoff),
    )
    if not cached:
        return None
    return Page(
        str(cached["final_url"]),
        str(cached["title"] or ""),
        str(cached["site_name"] or ""),
        str(cached["published_at"]) if cached["published_at"] else None,
        str(cached["text"]),
    )


async def remember(store: Store, url: str, page: Page, days: int) -> None:
    date = datetime.now(UTC)
    await store.execute(
        "INSERT OR REPLACE INTO page_cache VALUES (?,?,?,?,?,?,NULL,?,?)",
        (
            url,
            page.url,
            page.title,
            page.site_name,
            page.published_at,
            page.text,
            date.isoformat(),
            (date + timedelta(days=days)).isoformat(),
        ),
    )


async def read(
    store: Store, url: str, days: int, fixtures: Fixtures, freshness: str = "any"
) -> Page:
    cached = await lookup(store, url, fixtures, freshness)
    if cached:
        return cached
    raw = fixtures.page(url)
    if raw is None:
        raw = await read_network(url)
    fixtures.save_page(url, raw)
    page = await extract_async(raw)
    await remember(store, url, page, days)
    return page


async def embed(
    store: Store, adapter: Adapter, model: str, texts: list[str], connection_id: str = ""
) -> list[list[float]]:
    keys = [
        connection_id + ":" + model + ":" + hashlib.sha256(t.encode()).hexdigest() for t in texts
    ]
    vectors: dict[str, list[float]] = {}
    missing: dict[str, str] = {}
    for key, text in zip(keys, texts, strict=True):
        row = await store.one("SELECT vector FROM embed_cache WHERE key=?", (key,))
        if row:
            vectors[key] = json.loads(bytes(row["vector"]).decode())
        else:
            missing.setdefault(key, text)
    pairs = list(missing.items())
    async with asyncio.timeout(8):
        for offset in range(0, len(pairs), 64):
            batch = pairs[offset : offset + 64]
            found = await adapter.embed(model, [text for _, text in batch])
            if len(found) != len(batch):
                raise ValueError("Embedding response has wrong length")
            for (key, _), vector in zip(batch, found, strict=True):
                vectors[key] = vector
                await store.execute(
                    "INSERT OR REPLACE INTO embed_cache VALUES (?,?)",
                    (key, json.dumps(vector).encode()),
                )
    return [vectors[k] for k in keys]
