"""Sites and feeds in the Library: an invented site and feeds, never the network."""

import httpx
from fastapi import FastAPI

from app.library import sites as sites_module
from app.search.fetch import RawPage
from tests.test_chat import chat_app  # noqa: F401
from tests.test_library import select, terminal


def html(title: str, text: str, links: list[str] = (), head: str = "") -> bytes:  # type: ignore[assignment]
    anchors = "".join(f'<a href="{link}">{link}</a> ' for link in links)
    body = "".join(f"<p>{line}</p>" for line in text.split("\n"))
    return (
        f"<html><head><title>{title}</title>{head}</head><body><main><article>"
        f"<h1>{title}</h1>{body}<nav>{anchors}</nav></article></main></body></html>"
    ).encode()


LONG = (
    "These invented lanterns glow blue at dusk along the synthetic harbour wall. "
    "Each one is lit by hand from a ladder that the invented lamplighters carry along the "
    "quay, and each burns a measured amount of invented oil until the tide turns. "
    "Visitors are asked to walk the wall slowly, read the small brass plates beneath the "
    "posts, and leave the glass alone, because the old panes are thin and easily cracked."
)


def site() -> dict[str, tuple[str, bytes]]:
    return {
        "https://lanterns.example/robots.txt": (
            "text/plain",
            b"User-agent: *\nDisallow: /private\nCrawl-delay: 2\n",
        ),
        "https://lanterns.example/": (
            "text/html",
            html(
                "Invented lanterns",
                f"{LONG}\nThe home page of an invented lantern society.",
                [
                    "/history",
                    "/private/notes",
                    "https://elsewhere.example/",
                    "/pack.zip",
                    "/makers#top",
                    "/history",
                ],
            ),
        ),
        "https://lanterns.example/history": (
            "text/html",
            html("History", f"{LONG}\nFounded in an invented year.", ["/", "/makers"]),
        ),
        "https://lanterns.example/makers": (
            "text/html",
            html("Makers", f"{LONG}\nThree invented makers.", ["/hidden"]),
        ),
        "https://lanterns.example/hidden": (
            "text/html",
            html("Hidden", LONG, [], '<meta name="robots" content="noindex">'),
        ),
    }


class Fake:
    def __init__(self, pages: dict[str, tuple[str, bytes]]) -> None:
        self.pages, self.read, self.pauses = pages, [], []  # type: ignore[var-annotated]

    async def fetch(self, url: str) -> RawPage:
        self.read.append(url)
        if url not in self.pages:
            raise ValueError("HTTP 404")
        kind, data = self.pages[url]
        if kind.startswith("HTTP"):
            raise ValueError(kind)
        return RawPage(url, data, kind)

    async def pause(self, seconds: float) -> None:
        self.pauses.append(seconds)


async def reader(app: FastAPI, pages: dict[str, tuple[str, bytes]]) -> Fake:
    fake = Fake(pages)
    sites = app.state.sites
    await sites.close()  # The test drives reading itself.
    sites.fetch, sites.pause = fake.fetch, fake.pause
    sites.robots.clear()
    return fake


async def documents(app: FastAPI) -> dict[str, dict[str, object]]:
    rows = await app.state.store.rows(
        "SELECT p.url, d.id, d.filename, d.collection_id FROM library_site_pages p "
        "JOIN library_documents d ON d.id = p.document_id"
    )
    return {str(r["url"]): r for r in rows}


async def test_a_site_is_read_on_its_host_as_robots_txt_allows_and_refreshed(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    fake = await reader(app, site())
    collection = (await client.post("/api/library/collections", json={"name": "Lanterns"})).json()
    added = await client.post(
        "/api/library/sites",
        json={
            "url": "https://Lanterns.example",
            "collection_id": collection["id"],
            "max_pages": 10,
        },
    )
    assert added.status_code == 201, added.text
    assert added.json()["status"] == "queued" and added.json()["url"] == "https://lanterns.example/"
    assert await app.state.sites.tick()
    state = (await client.get("/api/library/sites")).json()[0]
    assert (state["status"], state["pages"], state["title"]) == ("ready", 3, "Invented lanterns")
    assert state["next_read_at"]  # Weekly by default.
    kept = await documents(app)
    assert sorted(kept) == [
        "https://lanterns.example/",
        "https://lanterns.example/history",
        "https://lanterns.example/makers",
    ]
    assert {str(d["collection_id"]) for d in kept.values()} == {collection["id"]}
    assert kept["https://lanterns.example/history"]["filename"] == "History.md"
    # Never off the host, into /private, into files, or past robots.txt's own address.
    assert not any(
        "elsewhere" in url or "private" in url or url.endswith(".zip") for url in fake.read
    )
    assert "https://lanterns.example/hidden" in fake.read  # Read for links, but not kept.
    assert fake.pauses and set(fake.pauses) == {2.0}  # robots.txt's crawl delay, every time.
    await select(app, client)
    await terminal(app.state.library, str(kept["https://lanterns.example/"]["id"]))

    # Read again: only the page that changed is replaced.
    fake.pages["https://lanterns.example/history"] = (
        "text/html",
        html("History", f"{LONG}\nRefounded in another invented year.", ["/"]),
    )
    again = await client.post(f"/api/library/sites/{state['id']}/read")
    assert again.status_code == 202 and again.json()["status"] == "queued"
    assert await app.state.sites.tick()
    after = await documents(app)
    assert after["https://lanterns.example/"]["id"] == kept["https://lanterns.example/"]["id"]
    assert (
        after["https://lanterns.example/history"]["id"]
        != (kept["https://lanterns.example/history"]["id"])
    )
    assert len(await app.state.store.rows("SELECT id FROM library_documents")) == 3

    # Removing the site takes its pages out of the Library too.
    assert (await client.delete(f"/api/library/sites/{state['id']}")).status_code == 204
    assert not await app.state.store.rows("SELECT id FROM library_documents")
    assert (await client.get("/api/library/sites")).json() == []


async def test_sites_that_cant_be_read_say_why(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    pages = {
        "https://closed.example/robots.txt": ("HTTP 403", b""),
        "https://closed.example/": ("text/html", html("Closed", LONG)),
        "https://gone.example/robots.txt": ("HTTP 404", b""),
    }
    await reader(app, pages)
    for url in ("https://closed.example/", "https://gone.example/missing"):
        assert (await client.post("/api/library/sites", json={"url": url})).status_code == 201
        assert await app.state.sites.tick()
    states = {s["url"]: s for s in (await client.get("/api/library/sites")).json()}
    assert states["https://closed.example/"]["status"] == "failed"
    assert "robots.txt" in states["https://closed.example/"]["detail"]
    assert states["https://gone.example/missing"]["detail"].startswith("That page couldn't")
    assert not await app.state.sites.tick()  # Failed sites wait for their next time.
    for body, status in [
        ({"url": "http://plain.example/"}, 422),  # Only https.
        ({"url": "https://closed.example/"}, 409),  # Already there.
        ({"url": "https://new.example/", "collection_id": "missing"}, 404),
        ({"url": "https://new.example/", "max_pages": 500}, 422),
    ]:
        assert (await client.post("/api/library/sites", json=body)).status_code == status, body


RSS = b"""<?xml version="1.0"?>
<rss version="2.0"><channel><title>Invented harbour news</title>
<item><title>Lanterns relit</title><link>https://news.example/relit</link></item>
<item><title>Tide tables</title><link>https://news.example/missing</link>
  <description>&lt;p&gt;The invented tide is high at six.&lt;/p&gt;</description></item>
<item><title>A note with no page</title><description>Invented boats are painted green.</description>
</item>
</channel></rss>"""


async def test_a_feeds_new_items_land_in_the_library(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    pages = {
        "https://news.example/feed.xml": ("application/rss+xml", RSS),
        "https://news.example/robots.txt": ("text/plain", b"User-agent: *\nAllow: /\n"),
        "https://news.example/relit": ("text/html", html("Lanterns relit", LONG)),
    }
    fake = await reader(app, pages)
    added = await client.post(
        "/api/library/sites", json={"kind": "feed", "url": "https://news.example/feed.xml"}
    )
    assert added.status_code == 201
    assert await app.state.sites.tick()
    state = (await client.get("/api/library/sites")).json()[0]
    assert (state["status"], state["pages"], state["title"]) == (
        "ready",
        3,
        "Invented harbour news",
    )
    texts = []
    for row in await app.state.store.rows("SELECT path FROM library_documents ORDER BY filename"):
        texts.append((app.state.library.folder.parent / row["path"]).read_text())
    assert any(t.startswith("# Lanterns relit") and LONG in t for t in texts)
    assert any("The invented tide is high at six." in t for t in texts)  # Its summary.
    assert any("Invented boats are painted green." in t for t in texts)

    # Read again with one new item: only that one is read and kept.
    pages["https://news.example/feed.xml"] = (
        "application/rss+xml",
        RSS.replace(
            b"<item>",
            b"<item><title>New buoys</title><description>Invented buoys.</description></item>"
            b"<item>",
            1,
        ),
    )
    before = len(fake.read)
    await client.post(f"/api/library/sites/{state['id']}/read")
    assert await app.state.sites.tick()
    assert fake.read[before:] == ["https://news.example/feed.xml"]  # No item read twice.
    assert len(await app.state.store.rows("SELECT id FROM library_documents")) == 4
    assert (await client.get("/api/library/sites")).json()[0]["pages"] == 4


def test_atom_feeds_and_things_that_arent_feeds() -> None:
    atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><title>Invented log</title>
    <entry><title>Entry one</title><link rel="alternate" href="https://log.example/one"/>
    <link rel="edit" href="https://log.example/edit/1"/><summary>First.</summary></entry>
    <entry><title>Entry two</title><link href="https://log.example/two#top"/></entry></feed>"""
    title, items = sites_module.feed_items(atom)
    assert title == "Invented log"
    assert [(i.url, i.title, i.summary) for i in items] == [
        ("https://log.example/one", "Entry one", "First."),
        ("https://log.example/two", "Entry two", ""),
    ]
    for data in (b"<html><body>not a feed</body></html>", b"not xml at all <"):
        try:
            sites_module.feed_items(data)
        except sites_module.Refused as exc:
            assert "isn't an RSS or Atom feed" in str(exc)
        else:
            raise AssertionError("not a feed")
