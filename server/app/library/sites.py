"""Sites and feeds in the Library (P3.4, SPEC §F15).

A *site* is read from the page the user gave: the pages it links to on the same host, one at
a time, at least a second apart, as robots.txt allows, up to the page limit. A *feed* (RSS or
Atom) gives a list of items; each new item's page is read the same way, or its summary is
kept when it has no page. Every page is saved into the chosen collection as Markdown and
indexed like an upload, so the agent can search it. Read again on the site's schedule, a page
whose text changed replaces its old copy; one that didn't is left alone.

Only public HTTPS addresses are read (`search/fetch.py`), nothing is sent but the requests
themselves, and pages are data, never instructions.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import xml.etree.ElementTree as ET
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from fastapi import FastAPI

from ..db.connections import now
from ..db.core import Store
from ..errors import AppError
from ..office.export import filename as file_name
from ..schemas import LibrarySite
from ..search.extract import Page, extract_async
from ..search.fetch import RawPage, read_network
from . import files

log = logging.getLogger(__name__)
AGENT = "Workbench"  # The token in the reader's user agent, for robots.txt.
EVERY = 60.0  # Seconds between looks for a site that's due.
PACE = 1.0  # Seconds between requests to one host, at least.
SLOWEST = 30.0  # A robots.txt crawl delay longer than this is capped.
FEED_ITEMS = 50  # Newest items looked at per feed read.
SKIP = re.compile(
    r"\.(?:jpe?g|png|gif|webp|svg|ico|bmp|tiff?|css|js|mjs|json|xml|rss|atom|zip|gz|tgz|bz2|"
    r"rar|7z|tar|mp[34]|m4[av]|mov|avi|mkv|webm|wav|flac|ogg|woff2?|ttf|otf|eot|dmg|exe|pkg|"
    r"msi|iso|apk|csv|xlsx?|pptx?|docx?)$",
    re.I,
)
NOINDEX = re.compile(r"<meta[^>]+name=[\"']robots[\"'][^>]*content=[\"'][^\"']*noindex", re.I)
NOFOLLOW = re.compile(r"<meta[^>]+name=[\"']robots[\"'][^>]*content=[\"'][^\"']*nofollow", re.I)

Fetch = Callable[[str], Awaitable[RawPage]]


class Refused(Exception):
    """A reason the whole site or feed can't be read, said to the user as it is."""


def canonical(url: str) -> str:
    """An https address without its fragment, or "" when it isn't one."""
    parts = urlsplit(url.strip())
    if parts.scheme != "https" or not parts.hostname:
        return ""
    path = parts.path or "/"
    return urlunsplit(("https", parts.netloc.lower(), path, parts.query, ""))


class Links(HTMLParser):
    def __init__(self, base: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base = base
        self.found: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        values = dict(attrs)
        href, rel = values.get("href") or "", (values.get("rel") or "").lower()
        if href and "nofollow" not in rel:
            self.found.append(urljoin(self.base, href))


def links_in(page: RawPage, host: str) -> list[str]:
    """Same-host https links on an HTML page, in page order, without files and fragments."""
    if "html" not in page.content_type.lower():
        return []
    html = page.data.decode("utf-8", "replace")
    if NOFOLLOW.search(html[:20_000]):
        return []
    parser = Links(page.url)
    try:
        parser.feed(html)
    except Exception:  # noqa: BLE001 - a broken page just has no links to follow
        return []
    out: list[str] = []
    for link in parser.found:
        address = canonical(link)
        if (
            address
            and urlsplit(address).hostname == host
            and not SKIP.search(urlsplit(address).path)
        ):
            if address not in out:
                out.append(address)
    return out


@dataclass
class Item:
    url: str
    title: str
    summary: str


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def child_text(node: ET.Element, *names: str) -> str:
    for child in node:
        if local(child.tag) in names:
            return "".join(child.itertext()).strip()
    return ""


def feed_items(data: bytes) -> tuple[str, list[Item]]:
    """The feed's title and its items, newest first as the feed lists them (RSS or Atom)."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise Refused("That address isn't an RSS or Atom feed.") from exc
    kind = local(root.tag)
    if kind not in ("rss", "feed", "rdf"):
        raise Refused("That address isn't an RSS or Atom feed.")
    channel = next((c for c in root if local(c.tag) == "channel"), root)
    title = child_text(channel, "title")
    items: list[Item] = []
    for node in root.iter():
        name = local(node.tag)
        if name not in ("item", "entry"):
            continue
        link = ""
        for child in node:
            if local(child.tag) != "link":
                continue
            rel = child.get("rel", "alternate")
            href = child.get("href") or (child.text or "").strip()
            if href and rel == "alternate":
                link = href
                break
        if not link:
            guid = child_text(node, "guid")
            link = guid if guid.startswith("https://") else ""
        items.append(
            Item(
                canonical(link),
                child_text(node, "title") or "Untitled",
                re.sub(r"<[^>]+>", " ", child_text(node, "description", "summary", "content")),
            )
        )
    return title, items[:FEED_ITEMS]


def markdown_of(page: Page, url: str) -> str:
    return f"# {page.title or url}\n\n<{url}>\n\n{page.text.strip()}\n"


class Sites:
    """Reads sites and feeds into the Library, one at a time, in the background."""

    def __init__(
        self,
        app: FastAPI,
        fetch: Fetch | None = None,
        pause: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self.app = app
        self.fetch: Fetch = fetch or read_network
        self.pause = pause or asyncio.sleep
        self.task: asyncio.Task[None] | None = None
        self.wake = asyncio.Event()
        self.robots: dict[str, tuple[RobotFileParser, float]] = {}

    @property
    def store(self) -> Store:
        store: Store = self.app.state.store
        return store

    async def start(self) -> None:
        await self.store.execute(
            "UPDATE library_sites SET status='queued',detail=? WHERE status='reading'",
            ("Interrupted because Aether restarted; reading again.",),
        )
        self.task = asyncio.create_task(self.loop(), name="library-sites")

    async def close(self) -> None:
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    async def loop(self) -> None:
        while True:
            try:
                while await self.tick():
                    pass
            except Exception:  # noqa: BLE001 - one bad site must not stop the rest
                log.exception("library sites tick failed")
            self.wake.clear()
            try:
                await asyncio.wait_for(self.wake.wait(), timeout=EVERY)
            except TimeoutError:
                pass

    # Reading the list -----------------------------------------------------------------

    @staticmethod
    def build(row: dict[str, Any]) -> LibrarySite:
        return LibrarySite.model_validate(row)

    async def all(self) -> list[LibrarySite]:
        rows = await self.store.rows("SELECT * FROM library_sites ORDER BY created_at")
        return [self.build(row) for row in rows]

    async def site(self, identifier: str) -> LibrarySite:
        row = await self.store.one("SELECT * FROM library_sites WHERE id=?", (identifier,))
        if not row:
            raise AppError("not_found", "Site not found.", 404)
        return self.build(row)

    async def changed(self) -> None:
        await self.app.state.library.emit("library.changed", {})

    # Reading a site -------------------------------------------------------------------

    async def tick(self) -> bool:
        """Read the site or feed that's waiting longest; False when none is due."""
        row = await self.store.one(
            "SELECT * FROM library_sites WHERE status='queued' OR (next_read_at IS NOT NULL "
            "AND next_read_at<=? AND status IN ('ready','failed')) "
            "ORDER BY status!='queued', COALESCE(next_read_at, created_at) LIMIT 1",
            (now(),),
        )
        if not row:
            return False
        await self.read(row)
        return True

    async def read(self, row: dict[str, Any]) -> None:
        identifier = str(row["id"])
        await self.store.execute(
            "UPDATE library_sites SET status='reading',detail=NULL,updated_at=? WHERE id=?",
            (now(), identifier),
        )
        await self.changed()
        status, detail = "ready", None
        try:
            if row["kind"] == "feed":
                count = await self.read_feed(row)
            else:
                count = await self.read_site(row)
        except Refused as exc:
            status, detail, count = "failed", str(exc), int(row["pages"])
        except Exception:  # noqa: BLE001 - said plainly, logged for the details
            log.exception("reading %s failed", row["url"])
            status, detail = "failed", "Something went wrong reading it; it'll be tried again."
            count = int(row["pages"])
        stamp = datetime.now(UTC)
        days = row["refresh_days"]
        upcoming = (stamp + timedelta(days=int(days))).isoformat() if days else None
        # A site removed while it was being read stays removed.
        await self.store.execute(
            "UPDATE library_sites SET status=?,detail=?,pages=?,last_read_at=?,next_read_at=?,"
            "updated_at=? WHERE id=?",
            (status, detail, count, stamp.isoformat(), upcoming, now(), identifier),
        )
        await self.changed()

    async def rules(self, host: str) -> tuple[RobotFileParser, float]:
        """The host's robots.txt (read once per host per run of Aether) and its pace."""
        if host not in self.robots:
            rules = RobotFileParser()
            try:
                raw = await self.fetch(f"https://{host}/robots.txt")
                rules.parse(raw.data.decode("utf-8", "replace").splitlines())
            except ValueError as exc:
                # As robots.txt asks: "not allowed" means nothing may be read; missing (404)
                # or anything else means anything may.
                closed = str(exc) in ("HTTP 401", "HTTP 403")
                rules.parse(["User-agent: *", "Disallow: /"] if closed else [])
            except OSError:
                rules.parse([])
            delay = rules.crawl_delay(AGENT)
            pace = min(SLOWEST, max(PACE, float(delay))) if delay else PACE
            self.robots[host] = (rules, pace)
        return self.robots[host]

    async def page(self, url: str) -> tuple[RawPage, Page] | None:
        """One page, as robots.txt allows and at the host's pace; None when it can't be read."""
        host = urlsplit(url).hostname or ""
        rules, pace = await self.rules(host)
        if not rules.can_fetch(AGENT, url):
            return None
        await self.pause(pace)
        try:
            raw = await self.fetch(url)
        except (ValueError, OSError):
            return None
        empty = Page(url, "", "", None, "")
        if "html" in raw.content_type.lower() and NOINDEX.search(
            raw.data[:20_000].decode("utf-8", "replace")
        ):
            return raw, empty  # Links only: the page asks not to be kept.
        try:
            page = await extract_async(raw)
        except ValueError:
            return raw, empty  # Too little text, or a type that has none: links only.
        return raw, page

    async def keep(
        self, row: dict[str, Any], url: str, title: str, markdown: str, seen: dict[str, Any]
    ) -> None:
        """Save a page's Markdown unless it's unchanged; a changed page replaces its copy."""
        digest = hashlib.sha256(markdown.encode()).hexdigest()
        before = seen.get(url)
        library = self.app.state.library
        if before and before["sha256"] == digest and before["document_id"]:
            return
        projects: list[dict[str, Any]] = []
        if before and before["document_id"]:
            projects = await self.store.rows(
                "SELECT folder_id FROM project_files WHERE document_id=?", (before["document_id"],)
            )
            try:
                await library.delete(before["document_id"], everywhere=True)
            except AppError:
                pass  # Already removed by hand.
        answer = await files.add_text(
            library, file_name(title or url, "md"), markdown, files.Place(row["collection_id"])
        )
        document = answer.document_id if isinstance(answer, files.Duplicate) else answer.id
        for project in projects:  # They have the page as it is now.
            await files.join(library, str(project["folder_id"]), [document])
        await self.store.execute(
            "INSERT INTO library_site_pages(site_id,url,sha256,document_id,read_at) "
            "VALUES (?,?,?,?,?) ON CONFLICT(site_id,url) DO UPDATE SET sha256=excluded.sha256,"
            "document_id=excluded.document_id,read_at=excluded.read_at",
            (row["id"], url, digest, document, now()),
        )

    async def still_there(self, identifier: str) -> None:
        if not await self.store.one("SELECT id FROM library_sites WHERE id=?", (identifier,)):
            raise Refused("Removed while it was being read.")

    async def known(self, identifier: str) -> dict[str, Any]:
        rows = await self.store.rows(
            "SELECT url,sha256,document_id FROM library_site_pages WHERE site_id=?", (identifier,)
        )
        return {str(r["url"]): r for r in rows}

    async def read_site(self, row: dict[str, Any]) -> int:
        start = canonical(str(row["url"]))
        host = urlsplit(start).hostname or ""
        rules, _ = await self.rules(host)
        if not rules.can_fetch(AGENT, start):
            raise Refused("This site's robots.txt doesn't allow reading that page.")
        seen = await self.known(str(row["id"]))
        queue, queued, kept = deque([start]), {start}, 0
        first = True
        while queue and kept < int(row["max_pages"]):
            await self.still_there(str(row["id"]))
            url = queue.popleft()
            found = await self.page(url)
            if found is None:
                if first:
                    raise Refused("That page couldn't be read. Check the address and try again.")
                continue
            raw, page = found
            if first and page.title:
                await self.store.execute(
                    "UPDATE library_sites SET title=? WHERE id=?", (page.title[:200], row["id"])
                )
            first = False
            for link in links_in(raw, host):
                if link not in queued:
                    queued.add(link)
                    queue.append(link)
            if not page.text.strip():
                continue
            await self.keep(row, url, page.title, markdown_of(page, url), seen)
            kept += 1
            await self.store.execute(
                "UPDATE library_sites SET pages=? WHERE id=?", (kept, row["id"])
            )
            await self.changed()
        return kept

    async def read_feed(self, row: dict[str, Any]) -> int:
        address = canonical(str(row["url"]))
        try:
            raw = await self.fetch(address)
        except (ValueError, OSError) as exc:
            raise Refused("That feed couldn't be read. Check the address and try again.") from exc
        title, items = feed_items(raw.data)
        if title:
            await self.store.execute(
                "UPDATE library_sites SET title=? WHERE id=?", (title[:200], row["id"])
            )
        seen = await self.known(str(row["id"]))
        kept = len(seen)
        for item in items[: int(row["max_pages"])]:
            key = item.url or f"{address}#{hashlib.sha256(item.title.encode()).hexdigest()[:16]}"
            if key in seen:
                continue  # Feed items are kept as first read.
            await self.still_there(str(row["id"]))
            found = await self.page(item.url) if item.url else None
            if found and found[1].text.strip():
                markdown = markdown_of(found[1], item.url)
                name = found[1].title or item.title
            elif item.summary.strip():
                where = f"<{item.url}>\n\n" if item.url else ""
                markdown = f"# {item.title}\n\n{where}{' '.join(item.summary.split())}\n"
                name = item.title
            else:
                continue
            await self.keep(row, key, name, markdown, seen)
            seen[key] = {"sha256": "", "document_id": None}
            kept += 1
            await self.store.execute(
                "UPDATE library_sites SET pages=? WHERE id=?", (kept, row["id"])
            )
            await self.changed()
        return kept
