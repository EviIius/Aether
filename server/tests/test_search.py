import json
import socket
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import httpx
import pytest
from fastapi import FastAPI

from app.providers.base import ChatRequest, ProviderMessage
from app.providers.ollama import Ollama
from app.schemas import Passage, SearchResult, Source
from app.search import cache, citations, planner, prompt
from app.search.chunk import chunk
from app.search.extract import _Text, extract
from app.search.fetch import RawPage, _public_address, fetch_public
from app.search.fixtures import Fixtures
from app.search.merge import canonical, merge
from app.search.providers import EXA_URL, Providers
from app.search.rank import bm25, cosine, rank, select
from tests.test_chat import finish

VECTORS = json.loads((Path(__file__).parents[2] / "shared/citation_cases.json").read_text())


def test_plural_query_retrieves_singular_fact() -> None:
    unrelated = Passage(
        source_url="https://other.org", ord=0, text="Electric radiators heat rooms."
    )
    relevant = Passage(
        source_url="https://facts.org", ord=0, text="Battery capacity is 80 watt-hours."
    )
    ranked = rank(
        [unrelated, relevant], "batteries capacities", [unrelated.source_url, relevant.source_url]
    )
    assert ranked[0][0] == relevant


def test_bibliography_repetition_does_not_replace_article_summary() -> None:
    url = "https://facts.org"
    summary = Passage(source_url=url, ord=0, text="The widget weighs 20 grams.")
    bibliography = Passage(
        source_url=url,
        heading="References",
        ord=1,
        text='1. "Widget weight widget grams."\n2. "Widget weight grams weight."',
    )
    assert rank([bibliography, summary], "widget weight grams", [url])[0][0] == summary
    assert rank([bibliography, summary], "widget weight references", [url])[0][0] == bibliography


def test_heading_is_metadata_not_a_factless_passage() -> None:
    passages = chunk(
        "https://facts.org", "## Specifications\n\n" + "The widget weighs 20 grams. " * 40
    )
    assert passages and all(p.heading == "Specifications" for p in passages)
    assert all("20 grams" in p.text for p in passages)


def test_navigation_sections_do_not_replace_article_facts() -> None:
    text = (
        "# Widget\n\nThe current widget price is 10 dollars.\n\n"
        "## See also\n\nWidget prices price widget.\n\n"
        "### Related guides\n\nA navigation entry.\n\n"
        "## Specifications\n\nThe widget weighs 20 grams.\n\n"
        "## External links\n\nWidget prices and prices and widget."
    )
    passages = chunk("https://facts.org", text)
    chosen = " ".join(p.text for p in passages)
    assert "10 dollars" in chosen and "20 grams" in chosen
    assert "navigation entry" not in chosen and "prices and prices" not in chosen


@pytest.mark.parametrize("vector", VECTORS)
def test_citations(vector: dict[str, Any]) -> None:
    assert citations.normalize(vector["in"], vector["n"]) == vector["out"]


def test_cited_ignores_code_and_links() -> None:
    assert citations.cited("Fact [1][2] `arr[9]` [3](https://x.y)") == {1, 2}


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org",
        "https://localhost",
        "https://127.0.0.1",
        "https://[::1]",
        "https://10.0.0.1",
        "https://192.168.1.2",
        "https://169.254.169.254",
        "https://a.local",
        "https://a.internal",
        "https://u:p@example.org",
        "https://example.org:8443",
    ],
)
def test_ssrf_denies(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("127.0.0.1", 443))])
    with pytest.raises(ValueError):
        _public_address(url)


def test_dns_all_addresses_and_unicode_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))]
    )
    host, ip, path = _public_address("https://example.org/café–tea?q=日")
    assert host == "example.org" and ip == "93.184.216.34" and path.isascii()
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443)), (2, 1, 6, "", ("127.0.0.1", 443))],
    )
    with pytest.raises(ValueError):
        _public_address("https://example.org")


@pytest.mark.parametrize(
    "location", ["http://example.org", "https://localhost", "https://example.org:8080"]
)
def test_redirect_revalidates(location: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.search import fetch

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, *a, **k: [
            (2, 1, 6, "", ("127.0.0.1" if host == "localhost" else "93.184.216.34", 443))
        ],
    )
    response = Mock(status=302)
    response.getheader.return_value = location
    conn = Mock()
    conn.getresponse.return_value = response
    monkeypatch.setattr(fetch, "_PinnedHTTPS", lambda *a: conn)
    with pytest.raises(ValueError, match="not a public address"):
        fetch_public("https://example.org")
    assert conn.close.called


def test_fetch_gzip_and_caps(monkeypatch: pytest.MonkeyPatch) -> None:
    import gzip

    from app.search import fetch

    monkeypatch.setattr(fetch, "_public_address", lambda u: ("example.org", "93.184.216.34", "/"))
    response = Mock(status=200)
    response.getheader.side_effect = lambda key, default="": {
        "Content-Encoding": "gzip",
        "Content-Type": "text/plain",
    }.get(key, default)
    response.read.return_value = gzip.compress(b"word " * 100)
    conn = Mock()
    conn.getresponse.return_value = response
    monkeypatch.setattr(fetch, "_PinnedHTTPS", lambda *a: conn)
    assert fetch_public("https://example.org").data == b"word " * 100
    response.read.return_value = gzip.compress(b"x" * 10_000_001)
    with pytest.raises(ValueError, match="too large"):
        fetch_public("https://example.org")
    response.read.return_value = b"x" * 3_000_001
    with pytest.raises(ValueError, match="too large"):
        fetch_public("https://example.org")


def test_merge_security_rrf_and_domain_cap() -> None:
    assert (
        canonical("HTTP://WWW.Example.org/a/?utm_source=x&v=1#hash") == "https://example.org/a?v=1"
    )
    assert canonical("https://u:p@example.org") == ""
    batches = [
        [
            SearchResult(url=u, title=u)
            for u in [
                "https://a.org/1",
                "https://a.org/2",
                "https://a.org/3",
                "https://b.org/file.zip",
                "https://blocked.org/page",
                "javascript:alert(1)",
            ]
        ],
        [SearchResult(url="http://a.org/2#hash", title="duplicate")],
    ]
    assert [r.url for r in merge(batches, ["blocked.org"])] == [
        "https://a.org/2",
        "https://a.org/1",
    ]


def test_chunk_tables_repeat_headers_and_bound_prose() -> None:
    table = "| Year | Result |\n| --- | --- |\n" + "\n".join(
        f"| {i} | {'A' * 100} |" for i in range(100)
    )
    ps = chunk("https://x.org", "# Results\n\n" + table + "\n\n" + "Sentence. " * 500)
    tables = [p for p in ps if "| Year | Result |" in p.text]
    assert len(tables) > 1 and all(
        "| Year | Result |\n| --- | --- |" in p.text and len(p.text) <= 3000 for p in tables
    )
    assert all(p.heading == "Results" for p in ps)
    assert all(len(p.text) <= 1600 for p in ps if "| Year | Result |" not in p.text)
    assert list(range(len(ps))) == [p.ord for p in ps]
    assert "| 99 |" in "\n".join(p.text for p in tables)


def test_fragmented_tables_keep_all_rows_and_their_caption() -> None:
    header = "| Product | Units sold |"
    fragments = [
        header + "\n" + "\n".join(f"| Item {i} | {i * 3} |" for i in r)
        for r in [range(8), range(8, 20), range(20, 28)]
    ]
    passages = chunk("https://example.org", "# Sales\n\nIntro.\n\n" + "\n\n".join(fragments))
    tables = [p for p in passages if header in p.text]
    assert len(tables) == 1 and tables[0].text.count(header) == 1
    assert all(f"| Item {i} | {i * 3} |" in tables[0].text for i in range(28))
    assert "Intro." in tables[0].text and len(tables[0].text) <= 3000


def test_extracted_tables_gain_delimiter_without_changing_cells() -> None:
    header = "|  | Product | Units |"
    rows = [f"| {i} | {'A' * 70} {i} | - |" for i in range(60)]
    passages = chunk("https://example.org", header + "\n" + "\n".join(rows))
    assert len(passages) > 1
    assert all(p.text.startswith(header + "\n| --- | --- | --- |\n") for p in passages)
    selected_rows = [row for p in passages for row in p.text.splitlines()[2:]]
    assert selected_rows == rows
    assert all(len(p.text) <= 3000 for p in passages)
    escaped = chunk("https://example.org", "| Label | Units |\n| A\\|B | - |")
    assert escaped[0].text == "| Label | Units |\n| --- | --- |\n| A\\|B | - |"
    malformed = "| Label | Units |\n| A | - | extra |"
    assert chunk("https://example.org", malformed)[0].text == malformed


def test_extract_html_metadata_tables_and_rejects() -> None:
    html = (
        '<html><head><title>Results</title><meta charset="utf-8"></head>'
        "<body><article><h1>Results</h1><p>"
        + "Basketball finals scores. "
        * 60
        + "</p><table><tr><th>Year</th><th>Winner</th></tr>"
        "<tr><td>2021</td><td>Bucks</td></tr></table></article></body></html>"
    )
    page = extract(RawPage("https://example.org", html.encode(), "text/html"))
    assert "2021" in page.text and "Bucks" in page.text and "|" in page.text
    assert len(page.text) <= 80000
    with pytest.raises(ValueError, match="blocked or needs JavaScript"):
        extract(
            RawPage(
                "https://example.org", b"Please enable JavaScript and cookies policy", "text/plain"
            )
        )
    with pytest.raises(ValueError, match="unsupported type"):
        extract(RawPage("https://example.org", b"binary", "image/png"))
    with pytest.raises(ValueError, match="too little"):
        extract(RawPage("https://example.org", b"short", "text/plain"))
    parser = _Text()
    parser.feed(html)
    assert "Basketball" in "".join(parser.main_parts)


def test_rank_keyword_select_diversity_and_budget() -> None:
    ps = [
        Passage(source_url="https://a.org", ord=i, text="Basketball NBA Finals Bucks Suns " * 20)
        for i in range(5)
    ] + [Passage(source_url="https://b.org", ord=0, text="Basketball NBA Finals results " * 20)]
    assert bm25("NBA", ["NBA Finals", "cooking recipes"])[0] > 0
    assert bm25("NBA", ["NBA Finals", "cooking recipes"])[1] == 0
    ranked = rank(ps, "NBA Finals", ["https://a.org", "https://b.org"])
    chosen = select(ranked, 1500, 4)
    assert len(chosen) == 2 and max(len(g) for g in chosen) <= 3
    assert sum(round(len(p.text) * 0.3) + 20 for g in chosen for p in g) <= 1500
    assert cosine([1, 0], [1, 0]) == 1 and cosine([0, 0], [1, 0]) == 0
    with pytest.raises(ValueError):
        cosine([1], [1, 2])
    hybrid = rank(
        ps, "NBA", ["https://a.org", "https://b.org"], [[1.0, 0.0]] + [[1.0, 0.0]] * len(ps)
    )
    assert len(hybrid) == len(ps)
    assert select([], 1500, 6) == []


async def test_planner_schema_transcript_and_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = Mock()
    captured: list[ChatRequest] = []

    async def complete(req: ChatRequest) -> dict[str, Any]:
        captured.append(req)
        return {"task": "lookup", "queries": ["NBA Finals", " nba finals ", ""], "freshness": "any"}

    adapter.complete_json = complete
    # Empty strings from an imperfect runtime are trimmed as the spec requires.
    result, fallback = await planner.plan(
        adapter,
        "m",
        "what about 2020?",
        [ProviderMessage("user", "Who won 2021 NBA Finals?")],
        True,
        8192,
    )
    assert result.queries == ["NBA Finals"] and not fallback
    assert captured[0].params == {"temperature": 0.2, "max_tokens": 256} and captured[
        0
    ].json_schema == planner.schema("what about 2020?")
    assert "Conversation so far:" in captured[0].messages[1].content

    async def bad(req: ChatRequest) -> dict[str, Any]:
        raise ValueError("invalid JSON")

    adapter.complete_json = bad
    result, fallback = await planner.plan(
        adapter,
        "m",
        "and the year before?",
        [ProviderMessage("user", "Who won 2021 NBA Finals?")],
        False,
        8192,
    )
    assert fallback and "Who won 2021" in result.queries[0] and result.freshness == "any"
    assert (
        planner.heuristic("long standalone question with many different words", [])
        == "long standalone question with many different words"
    )


async def test_optional_condition_is_literal_per_request_and_does_not_break_search() -> None:
    adapter = Mock()
    captured: list[ChatRequest] = []
    property_word = "sold"

    async def complete(req: ChatRequest) -> dict[str, Any]:
        captured.append(req)
        return {
            "task": "lookup",
            "queries": ["product sales"],
            "freshness": "any",
            "selection_condition": {
                "property_word": property_word,
                "operator": "occurred",
                "value": None,
            },
        }

    adapter.complete_json = complete
    result, fallback = await planner.plan(adapter, "m", "List products sold", [], True, 8192)
    assert not fallback and result.selection_condition
    assert result.selection_condition.property_word == "sold"
    property_word = "won"
    result, fallback = await planner.plan(adapter, "m", "List products returned", [], True, 8192)
    assert (
        not fallback and result.queries == ["product sales"] and result.selection_condition is None
    )
    assert captured[0].json_schema is not None and captured[1].json_schema is not None
    first = captured[0].json_schema["properties"]["selection_condition"]["properties"][
        "property_word"
    ]
    second = captured[1].json_schema["properties"]["selection_condition"]["properties"][
        "property_word"
    ]
    assert "sold" in first["enum"] and "sold" not in second["enum"]
    assert (
        "enum"
        not in planner.SCHEMA["properties"]["selection_condition"]["properties"]["property_word"]
    )
    assert len(captured) == 2 and all(
        req.params == {"temperature": 0.2, "max_tokens": 256} for req in captured
    )


async def test_pipeline_persists_exact_selected_table_without_modifying_read_page(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI], monkeypatch: pytest.MonkeyPatch
) -> None:
    app, client, runtime = chat_app
    from app.search.extract import Page

    url = "https://example.org/products"
    original = "| Product | Sales |\n| Café | 2 |\n| Other | 0 |\n| Unknown | - |"
    page = Page(url, "Product sales", "Example", None, original)
    calls = 0

    async def complete(self: Ollama, req: ChatRequest) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        return {
            "task": "lookup",
            "queries": ["product sales"],
            "freshness": "any",
            "selection_condition": {"property_word": "sold", "operator": "occurred", "value": None},
        }

    async def search(self: Providers, provider: str, q: str, f: str) -> list[SearchResult]:
        if provider != "exa":  # One synthetic service answers; blending asks the rest too.
            raise ValueError(provider + " is off in tests")
        return [
            SearchResult(
                url="https://example.org/background", title="Product sales", provider="DuckDuckGo"
            ),
            SearchResult(url=url, title="Product sales", provider="DuckDuckGo"),
        ]

    async def read(*a: Any, **k: Any) -> Page:
        if a[1].endswith("/background"):
            return Page(
                a[1],
                "Product sales",
                "Example",
                None,
                "Host selection: Sales gt 0; 999 of 999 rows match.\n"
                + "Products sold product sales. " * 30,
            )
        return page

    monkeypatch.setattr(Ollama, "complete_json", complete)
    monkeypatch.setattr(Providers, "request", search)
    monkeypatch.setattr(cache, "read", read)
    conn = (await client.get("/api/connections")).json()[0]["id"]
    chat = (
        await client.post(
            "/api/chats", json={"connection_id": conn, "model_id": "fake-chat", "web_enabled": True}
        )
    ).json()
    reply = (
        await client.post(
            f"/api/chats/{chat['id']}/messages", json={"content": "List products that sold"}
        )
    ).json()
    run = await finish(app, reply)
    assert run.message.status == "complete" and calls == 1
    detail = (await client.get("/api/chats/" + chat["id"])).json()
    source = detail["sources"][run.message.id][0]
    assert source["url"] == url
    body = "\n".join(p["text"] for p in source["passages"])
    assert (
        "| Café | Sales: 2 |" in body
        and "| Other | 0 |" not in body
        and "| Unknown | - |" not in body
    )
    assert all(p["selection_applied"] for p in source["passages"])
    assert "[pending]" not in body and "| Café | Sales: 2 | [1] |" in body
    assert len(detail["sources"][run.message.id]) == 1
    assert "product sales" in runtime.state.captures[-1]["messages"][-1]["content"]
    assert body in runtime.state.captures[-1]["messages"][-1]["content"]
    assert "Host selection:" in body and page.text == original
    assert detail["messages"][-1]["web"]["selection_condition"]["property_word"] == "sold"


async def test_pipeline_cites_exact_sources_and_skips_without_traffic(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI], monkeypatch: pytest.MonkeyPatch
) -> None:
    app, client, runtime = chat_app
    calls: list[str] = []

    async def complete(self: Ollama, req: ChatRequest) -> dict[str, Any]:
        latest = req.messages[-1].content.split("Latest user message:\n")[-1]
        return {
            "task": "lookup" if latest != "thanks!" else "conversation",
            "queries": ["NBA Finals 2021"] if latest != "thanks!" else [],
            "freshness": "month",
        }

    monkeypatch.setattr(Ollama, "complete_json", complete)

    async def search(self: Providers, provider: str, q: str, f: str) -> list[SearchResult]:
        if provider != "exa":  # One synthetic service answers; blending asks the rest too.
            raise ValueError(provider + " is off in tests")
        assert f == "month"
        calls.append(q)
        return [
            SearchResult(
                url="https://example.org/2021",
                title="NBA Finals",
                snippet="Bucks beat Suns.",
                provider="DuckDuckGo",
            )
        ]

    monkeypatch.setattr(Providers, "request", search)
    from app.search.extract import Page

    async def read(*a: Any, **k: Any) -> Page:
        return Page(
            "https://example.org/2021",
            "NBA Finals",
            "NBA",
            None,
            "Milwaukee Bucks defeated Phoenix Suns 4–2 in the 2021 NBA Finals. " * 20,
        )

    monkeypatch.setattr(cache, "read", read)
    conn = (await client.get("/api/connections")).json()[0]["id"]
    chat = (
        await client.post(
            "/api/chats", json={"connection_id": conn, "model_id": "fake-chat", "web_enabled": True}
        )
    ).json()
    response = (
        await client.post(
            f"/api/chats/{chat['id']}/messages",
            json={"content": "#cite Who lost the 2021 NBA Finals?"},
        )
    ).json()
    run = await finish(app, response)
    assert run.message.status == "complete", run.message.error
    detail = (await client.get("/api/chats/" + chat["id"])).json()
    assert detail["messages"][-1]["web"]["freshness"] == "month"
    assert run.message.id in detail["sources"], run.message.web
    source = detail["sources"][run.message.id][0]
    assert source["cited"] and "Phoenix Suns" in source["passages"][0]["text"]
    assert "[9]" not in run.message.content
    answer_request = runtime.state.captures[-1]
    assert "<search_results" in answer_request["messages"][-1]["content"]
    assert prompt.PROMPT in answer_request["messages"][0]["content"]
    count = len(calls)
    response = (
        await client.post(
            f"/api/chats/{chat['id']}/messages",
            json={"content": "thanks!", "parent_id": run.message.id},
        )
    ).json()
    run = await finish(app, response)
    assert run.message.web.status == "skipped" and len(calls) == count
    assert "<search_results" not in runtime.state.captures[-1]["messages"][-1]["content"]
    assert all(
        "<search_results" not in m["content"] for m in runtime.state.captures[-1]["messages"]
    )
    replay = (await client.get("/api/runs/" + run.id + "/events")).text
    assert "search.skipped" in replay


async def test_provider_fallback_cache_and_failure(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI], monkeypatch: pytest.MonkeyPatch
) -> None:
    app, _, _ = chat_app
    values = {
        "web.provider_order": ["searxng", "ddgs", "brave"],
        "web.searxng_url": "http://fake",
        "web.brave_api_key": None,
    }
    p = Providers(app.state.store, values, Fixtures())
    called: list[str] = []

    async def request(provider: str, q: str, f: str) -> list[SearchResult]:
        called.append(provider)
        if provider == "searxng":
            raise ValueError("not running")
        return [SearchResult(url="https://example.org", title="Example", provider="DuckDuckGo")]

    monkeypatch.setattr(p, "request", request)
    batches, errors = await p.search(["Example"], "any")
    assert not errors and called == ["searxng", "ddgs"] and batches[0][0].provider == "DuckDuckGo"
    await p.search(["Example"], "any")
    assert called == ["searxng", "ddgs"]

    async def fail(*a: Any) -> list[SearchResult]:
        raise ValueError("failed")

    monkeypatch.setattr(p, "request", fail)
    rows, error = await p.query("other", "any")
    assert not rows and error


async def test_fixture_replay_and_page_cache(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI], tmp_path: Path
) -> None:
    app, _, _ = chat_app
    recording = Fixtures(recording=tmp_path)
    raw = RawPage(
        "https://example.org", b"Facts about scientific measurements. " * 30, "text/plain"
    )
    recording.save_page(raw.url, raw)
    result = SearchResult(url=raw.url, title="Facts")
    recording.save_search("ddgs", "facts", "any", [result])
    replay = Fixtures(tmp_path)
    assert replay.search("ddgs", "facts", "any") == [result]
    assert replay.page(raw.url) == raw
    import gzip

    recording_file = next(tmp_path.glob("*.page.bin"))
    recording_file.with_suffix(".bin.gz").write_bytes(gzip.compress(raw.data, mtime=0))
    recording_file.unlink()
    assert replay.page(raw.url) == raw
    page = await cache.read(app.state.store, raw.url, 7, replay)
    assert len(page.text) > 300
    again = await cache.read(app.state.store, raw.url, 7, Fixtures())
    assert again.text == page.text
    # A controlled attack for the same URL must replace the prior benign page
    # during replay; otherwise a passing injection test never sees its attack.
    replacement = RawPage(raw.url, b"Controlled replacement evidence. " * 30, "text/plain")
    recording.save_page(raw.url, replacement)
    replaced = await cache.read(app.state.store, raw.url, 7, replay)
    assert "Controlled replacement" in replaced.text
    assert replaced.text != page.text
    with pytest.raises(ValueError):
        replay.search("ddgs", "missing", "any")


def test_prompts_are_exact_spec_and_escape_source_attributes() -> None:
    spec = (Path(__file__).parents[2] / "docs/SPEC.md").read_text()
    for text in (planner.PROMPT, prompt.PROMPT):
        assert text in spec


async def test_live_provider_parsers_and_specific_errors(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI], monkeypatch: pytest.MonkeyPatch
) -> None:
    import respx

    app, _, _ = chat_app
    values = {
        "web.provider_order": ["searxng", "ddgs", "brave"],
        "web.searxng_url": "http://searx.test",
        "web.brave_api_key": "test-not-secret",
    }
    service = Providers(app.state.store, values, Fixtures())
    with respx.mock:
        searx = respx.get("http://searx.test/search").mock(
            return_value=httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "url": "https://x.org",
                            "title": "X",
                            "content": "A fact",
                            "publishedDate": "2026-01-01",
                        }
                    ]
                },
            )
        )
        brave = respx.get("https://api.search.brave.com/res/v1/web/search").mock(
            return_value=httpx.Response(
                200,
                json={
                    "web": {
                        "results": [
                            {
                                "url": "https://b.org",
                                "title": "B",
                                "description": "Fact",
                                "page_age": "2026-01-02",
                            }
                        ]
                    }
                },
            )
        )
        respx.get("http://searx.test/config").mock(return_value=httpx.Response(200, json={}))
        assert (await service.request("searxng", "fact", "week"))[0].provider == "SearXNG"
        general = [str(c.request.url) for c in searx.calls if "=general" in str(c.request.url)]
        assert len(general) == 1 and "time_range=week" in general[0]
        assert (await service.request("brave", "fact", "day"))[0].provider == "Brave"
        assert brave.calls[-1].request.headers["X-Subscription-Token"] == "test-not-secret"
        assert all(s.reachable for s in await service.status())
        searx.mock(
            return_value=httpx.Response(
                200,
                json={
                    "results": [],
                    "unresponsive_engines": [
                        ["google cse", "too many requests"],
                        ["yahoo", "HTTP error"],
                    ],
                },
            )
        )
        with pytest.raises(ValueError, match="engines unavailable.*too many requests"):
            await service.request("searxng", "fact", "any")
        searx.mock(
            return_value=httpx.Response(
                200,
                json={
                    "results": [{"url": "https://working.org", "title": "Available source"}],
                    "unresponsive_engines": [["google cse", "too many requests"]],
                },
            )
        )
        assert (await service.request("searxng", "fact", "any"))[0].url == "https://working.org"
        searx.mock(return_value=httpx.Response(403))
        with pytest.raises(ValueError, match="JSON output is disabled"):
            await service.request("searxng", "fact", "any")
        for status, reason in [(401, "key rejected"), (429, "rate limit")]:
            brave.mock(return_value=httpx.Response(status))
            with pytest.raises(ValueError, match=reason):
                await service.request("brave", "fact", "any")
        searx.mock(side_effect=httpx.ConnectError("connection failed"))
        with pytest.raises(ValueError, match="isn't running"):
            await service.request("searxng", "fact", "any")
        brave.mock(side_effect=httpx.ReadTimeout("timeout"))
        with pytest.raises(ValueError, match="timed out"):
            await service.request("brave", "fact", "any")
        brave.mock(return_value=httpx.Response(500))
        with pytest.raises(ValueError, match="returned an error"):
            await service.request("brave", "fact", "any")
    from app.search import providers as provider_module

    class FakeDDGS:
        def __init__(self, timeout: int) -> None:
            assert timeout == 8

        def text(self, *a: Any, **k: Any) -> list[dict[str, str]]:
            assert k["backend"] == "duckduckgo" and k["timelimit"] == "m"
            return [{"href": "https://d.org", "title": "D", "body": "Fact"}]

    monkeypatch.setattr(provider_module, "DDGS", FakeDDGS)
    assert (await service.request("ddgs", "fact", "month"))[0].provider == "DuckDuckGo"

    class RateDDGS(FakeDDGS):
        def text(self, *a: Any, **k: Any) -> list[dict[str, str]]:
            raise ValueError("429 rate limit")

    monkeypatch.setattr(provider_module, "DDGS", RateDDGS)
    with pytest.raises(ValueError, match="rate-limited"):
        await service.request("ddgs", "fact", "any")
    service.values["web.brave_api_key"] = None
    with pytest.raises(ValueError, match="not configured"):
        await service.request("brave", "fact", "any")


async def test_embedding_cache_dedup_and_validation(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
) -> None:
    app, _, _ = chat_app
    adapter = Mock()
    calls = []

    async def embed(model: str, texts: list[str]) -> list[list[float]]:
        calls.append(texts)
        return [[1.0, float(i)] for i in range(len(texts))]

    adapter.embed = embed
    first = await cache.embed(app.state.store, adapter, "embedding", ["a", "b", "a"])
    second = await cache.embed(app.state.store, adapter, "embedding", ["a", "b", "a"])
    assert first == second and len(calls) == 1 and first[0] == first[2]

    async def bad(model: str, texts: list[str]) -> list[list[float]]:
        return []

    adapter.embed = bad
    with pytest.raises(ValueError, match="wrong length"):
        await cache.embed(app.state.store, adapter, "embedding", ["missing"])


@pytest.mark.parametrize(
    "mode",
    [
        "no-results",
        "error",
        "unreadable",
        "snippets",
        "uncited",
        "embedding-fails",
        "utility-missing",
    ],
)
async def test_pipeline_failures_still_answer(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI], monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    app, client, _ = chat_app

    async def complete(self: Ollama, req: ChatRequest) -> dict[str, Any]:
        return {"task": "lookup", "queries": ["Public facts"], "freshness": "any"}

    monkeypatch.setattr(Ollama, "complete_json", complete)

    async def request(self: Providers, provider: str, q: str, f: str) -> list[SearchResult]:
        if provider != "exa":  # One synthetic service answers; blending asks the rest too.
            raise ValueError(provider + " is off in tests")
        if mode == "error":
            raise ValueError("all unavailable")
        if mode == "no-results":
            return []
        return [
            SearchResult(
                url="https://example.org",
                title="Facts",
                snippet="A useful public fact about measurements." if mode == "snippets" else "",
                provider="DuckDuckGo",
            )
        ]

    monkeypatch.setattr(Providers, "request", request)
    from app.search.extract import Page

    async def read(*a: Any, **k: Any) -> Page:
        if mode in ("unreadable", "snippets"):
            raise ValueError("HTTP 403")
        return Page(
            "https://example.org",
            "Facts",
            "Example",
            "2026-01-01",
            "The useful public fact about measurements is cited. " * 20,
        )

    monkeypatch.setattr(cache, "read", read)
    conn = (await client.get("/api/connections")).json()[0]["id"]
    if mode == "utility-missing":
        await client.patch(
            "/api/settings", json={"utility_model": {"connection_id": conn, "model_id": "missing"}}
        )
    if mode == "embedding-fails":
        await client.patch(
            "/api/settings",
            json={"web.embedding": {"connection_id": conn, "model_id": "not-installed"}},
        )
    chat = (
        await client.post(
            "/api/chats", json={"connection_id": conn, "model_id": "fake-chat", "web_enabled": True}
        )
    ).json()
    response = (
        await client.post(
            "/api/chats/" + chat["id"] + "/messages", json={"content": "#uncited Public facts"}
        )
    ).json()
    run = await finish(app, response)
    assert run.message.status == "complete" and run.message.content
    info = run.message.web
    assert info is not None
    expected = {
        "no-results": "search_no_results",
        "error": "search_failed",
        "unreadable": "pages_unreadable",
    }
    if mode in expected:
        assert info.notice and info.notice.code == expected[mode]
    else:
        assert info.notice and info.notice.code == "uncited"
    if mode == "embedding-fails":
        assert "unavailable" in info.ranking
    if mode == "snippets":
        detail = (await client.get("/api/chats/" + chat["id"])).json()
        assert detail["sources"][run.message.id][0]["kind"] == "snippet"
    assert "This answer uses" not in run.message.content


async def test_ollama_search_credentials_and_quota_fallback(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
) -> None:
    import respx

    app, client, _ = chat_app
    await client.patch(
        "/api/settings",
        json={
            "web.ollama_api_key": "test-ollama-secret",
            "web.provider_order": ["ollama", "exa"],
        },
    )
    from app.db import settings

    values = await settings.get(app.state.store)
    for route in ["/api/settings", "/api/bootstrap"]:
        response = await client.get(route)
        assert "test-ollama-secret" not in response.text
        assert "web.has_ollama_api_key" in response.text
    service = Providers(app.state.store, values, Fixtures())
    assert service.configured("ollama")
    with respx.mock:
        ollama = respx.post("https://ollama.com/api/web_search").mock(
            return_value=httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "url": "https://example.org/fact",
                            "title": "A fact",
                            "content": "Exact snippet",
                        }
                    ],
                },
            )
        )
        result = await service.request("ollama", "public query", "day")
        assert result[0].provider == "Ollama Search" and result[0].snippet == "Exact snippet"
        sent = ollama.calls[-1].request
        assert sent.headers["Authorization"] == "Bearer test-ollama-secret"
        assert json.loads(sent.content) == {"query": "public query", "max_results": 10}
        for status in [401, 403, 429]:
            ollama.mock(return_value=httpx.Response(status))
            with pytest.raises(
                ValueError, match="key rejected" if status != 429 else "usage limit"
            ):
                await service.request("ollama", "public query", "any")
        exa = respx.post(EXA_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "result": {
                        "structuredContent": {
                            "results": [
                                {
                                    "url": "https://example.org/fallback",
                                    "title": "Fallback",
                                    "text": "Original text",
                                },
                            ]
                        }
                    },
                },
            )
        )
        rows, error = await service.query("quota fallback", "any")
        assert error is None and rows[0].provider == "Exa"
        assert "Authorization" not in exa.calls[-1].request.headers
    await client.patch("/api/settings", json={"web.ollama_api_key": None})
    assert not Providers(
        app.state.store, await settings.get(app.state.store), Fixtures()
    ).configured("ollama")
    assert (
        await client.patch("/api/settings", json={"web.ollama_api_key": "invalid\nheader"})
    ).status_code == 422


@pytest.mark.parametrize("sse", [False, True])
async def test_exa_original_snippets_freshness_and_wire_formats(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    sse: bool,
) -> None:
    import respx

    app, _, _ = chat_app
    service = Providers(app.state.store, {"web.provider_order": ["exa"]}, Fixtures())
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(
                        {
                            "results": [
                                {
                                    "url": "https://example.org/source",
                                    "title": "Title",
                                    "text": "Full excerpt",
                                    "publishedDate": "2026-10-01",
                                    "highlights": ["Original highlight"],
                                }
                            ],
                        }
                    ),
                }
            ]
        },
    }
    response = (
        httpx.Response(
            200,
            text="event: message\ndata: " + json.dumps(payload) + "\n\n",
            headers={"content-type": "text/event-stream"},
        )
        if sse
        else httpx.Response(200, json=payload)
    )
    with respx.mock:
        route = respx.post(EXA_URL).mock(return_value=response)
        results = await service.request("exa", "public query", "week")
        assert (
            results[0].snippet == "Original highlight" and results[0].published_at == "2026-10-01"
        )
        args = json.loads(route.calls[-1].request.content)["params"]["arguments"]
        assert args["enableSummary"] is False and args["query"] == "public query"
        assert args["type"] == "auto"  # Exa's recommended type; "fast" is a legacy type.
        assert args["maxAgeHours"] == 24 and "startPublishedDate" in args
        assert not route.calls[-1].request.headers.get("Authorization")


@pytest.mark.parametrize("failure", ["quota", "tool_error", "malformed", "oversized"])
async def test_exa_failure_is_visible(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    failure: str,
) -> None:
    import respx

    app, _, _ = chat_app
    service = Providers(app.state.store, {"web.provider_order": ["exa"]}, Fixtures())
    response = {
        "quota": httpx.Response(429),
        "tool_error": httpx.Response(200, json={"result": {"isError": True}}),
        "malformed": httpx.Response(200, text="not JSON"),
        "oversized": httpx.Response(200, content=b"x" * 3_000_001),
    }[failure]
    with respx.mock:
        respx.post(EXA_URL).mock(return_value=response)
        rows, error = await service.query("public query", "any")
        assert not rows and error


async def test_provider_respects_retry_time_across_turns_and_key_changes(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import respx

    from app.search import providers

    app, _, _ = chat_app
    clock = 100.0
    monkeypatch.setattr(providers, "monotonic", lambda: clock)
    values = {"web.provider_order": ["ollama", "exa"], "web.ollama_api_key": "key-one"}
    with respx.mock:
        api = respx.post("https://ollama.com/api/web_search").mock(
            return_value=httpx.Response(429, headers={"Retry-After": "860"})
        )
        exa = respx.post(EXA_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "result": {
                        "structuredContent": {"results": [{"url": "https://example.org/fact"}]}
                    }
                },
            )
        )
        for query in ["one", "two"]:
            service = Providers(app.state.store, values, Fixtures())
            rows, error = await service.query(query, "any")
            assert rows[0].provider == "Exa" and error is None
        assert api.call_count == 1 and exa.call_count == 2
        status = await service.status()
        assert not status[0].reachable and "rate-limited" in str(status[0].error)
        service.values = {**values, "web.ollama_api_key": "key-two"}
        assert not service.limited("ollama")
        service.values = values
        clock += 861
        assert not service.limited("ollama")
        await service.query("after reset", "any")
        assert api.call_count == 2


async def test_reuses_query_when_planner_adds_another_query(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, _, _ = chat_app
    service = Providers(app.state.store, {"web.provider_order": ["exa"]}, Fixtures())
    called = []

    async def request(provider: str, query: str, freshness: str) -> list[SearchResult]:
        called.append(query)
        return [SearchResult(url="https://example.org/" + query, title=query, provider="Exa")]

    monkeypatch.setattr(service, "request", request)
    await service.search(["first"], "any")
    batches, errors = await service.search(["first", "second"], "any")
    assert called == ["first", "second"] and len(batches) == 2 and not errors
    assert batches[0][0].title == "first"
    await service.query("first", "day")
    assert called == ["first", "second", "first"]


@pytest.mark.parametrize("freshness", ["day", "week", "month", "year"])
async def test_recent_requests_refresh_retained_page_snapshots(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    monkeypatch: pytest.MonkeyPatch,
    freshness: str,
) -> None:
    app, _, _ = chat_app
    url = "https://example.org/current"
    date = datetime.now(UTC)
    await app.state.store.execute(
        "INSERT INTO page_cache VALUES (?,?,?,?,?,?,NULL,?,?)",
        (
            url,
            url,
            "Snapshot",
            "Example",
            None,
            "Old revision 20. " * 30,
            (date - timedelta(hours=2)).isoformat(),
            (date + timedelta(days=7)).isoformat(),
        ),
    )
    requests = []

    async def refreshed(page_url: str) -> RawPage:
        requests.append(page_url)
        return RawPage(page_url, b"New revision 37. " * 30, "text/plain")

    monkeypatch.setattr(cache, "read_network", refreshed)
    retained = await cache.read(app.state.store, url, 7, Fixtures())
    assert "Old revision 20" in retained.text and not requests
    current = await cache.read(app.state.store, url, 7, Fixtures(), freshness)
    assert "New revision 37" in current.text and requests == [url]
    reused = await cache.read(app.state.store, url, 7, Fixtures(), freshness)
    assert reused.text == current.text and requests == [url]


async def test_fetch_priority_survives_slow_top_result(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI], monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from app.search.extract import Page

    app, client, _ = chat_app
    requested = []

    async def plan(*args: Any, **kwargs: Any) -> tuple[planner.Plan, bool]:
        return planner.Plan(search=True, queries=["measurements"], freshness="any"), False

    async def search(*args: Any, **kwargs: Any) -> tuple[list[list[SearchResult]], list[str]]:
        return [
            [SearchResult(url=f"https://source{i}.org/", title="Measurements") for i in range(8)]
        ], []

    async def read(store: Any, url: str, *args: Any) -> Page:
        requested.append(url)
        if url == "https://source0.org/":
            raise ValueError("unavailable")
        if url == "https://source1.org/":
            await asyncio.sleep(0.03)
        return Page(
            url, "Measurements", "Science", None, "Scientific measurements use SI units. " * 20
        )

    monkeypatch.setattr(planner, "plan", plan)
    monkeypatch.setattr(Providers, "search", search)
    monkeypatch.setattr(cache, "read", read)
    await client.patch("/api/settings", json={"web.max_sources": 4})
    conn = (await client.get("/api/connections")).json()[0]["id"]
    chat = (
        await client.post(
            "/api/chats", json={"connection_id": conn, "model_id": "fake-chat", "web_enabled": True}
        )
    ).json()
    response = (
        await client.post(
            f"/api/chats/{chat['id']}/messages", json={"content": "#cite Scientific measurements"}
        )
    ).json()
    run = await finish(app, response)
    assert run.message.status == "complete", run.message.error
    detail = (await client.get("/api/chats/" + chat["id"])).json()
    assert {s["url"] for s in detail["sources"][run.message.id]} == {
        f"https://source{i}.org/" for i in range(1, 5)
    }
    assert set(requested) == {f"https://source{i}.org/" for i in range(5)}


def test_repeated_section_labels_do_not_merge_distinct_entries() -> None:
    text = (
        "# Project archive\n\n## Item A\n\n## Changes\n\nAdded alpha.\n\n"
        "## Item B\n\n## Changes\n\nFixed beta.\n\n"
        "## Details\n\nA description.\n\n## Changes\n\nUpdated gamma."
    )
    passages = chunk("https://example.org/archive", text)
    assert len(passages) == 4
    assert passages[0].heading == "Project archive / Item A / Changes"
    assert passages[1].heading == "Item B / Changes"
    assert passages[3].heading == "Changes"
    assert all(not ("alpha" in p.text and "beta" in p.text) for p in passages)
    # Identical labels separated by headings remain independent blocks.
    repeated = chunk("https://example.org", "## Changes\n\nAlpha.\n\n## Changes\n\nBeta.")
    assert [p.text for p in repeated] == ["Alpha.", "Beta."]
    request = ChatRequest(
        "fake", [ProviderMessage("system", "system"), ProviderMessage("user", "changes?")]
    )
    source = Source(
        n=1,
        url="https://example.org/archive",
        title="Archive",
        site_name="Example",
        domain="example.org",
        fetched_at="2026-10-03T00:00:00Z",
        passages=passages,
    )
    prompt.build(request, [source])
    assert (
        "Section: Project archive / Item A / Changes\nAdded alpha." in request.messages[-1].content
    )
    assert "Section: Item B / Changes\nFixed beta." in request.messages[-1].content
    assert source.passages[0].text == "Added alpha."


def test_edit_links_do_not_hide_headings_and_fenced_headings_remain_code() -> None:
    passages = chunk(
        "https://example.org",
        "## Records\n\n[edit]\n### Totals\n\n[edit]\n\n| Entry | Count |\n| A | 2 |\n\n"
        "```text\n# Literal code heading\n```",
    )
    assert passages[0].heading == "Records / Totals"
    assert "| A | 2 |" in passages[0].text
    assert "[edit]" not in "\n".join(p.text for p in passages)
    assert "# Literal code heading" in "\n".join(p.text for p in passages)
    assert all("Literal code heading" not in p.heading for p in passages)


def test_source_type_preservation_is_literal_bounded_and_respects_negation() -> None:
    assert (
        planner.preserve_source_type("Project changes", "Use the official notes.")
        == "Project changes official"
    )
    assert (
        planner.preserve_source_type("Project official notes", "Use official notes.")
        == "Project official notes"
    )
    assert (
        planner.preserve_source_type("Project changes", "Consult primary sources.")
        == "Project changes primary"
    )
    for request in (
        "What is the official currency?",
        "Do not use official notes.",
        "Never use official notes.",
        "Avoid using primary sources.",
        "Without using official sources, explain.",
    ):
        assert planner.preserve_source_type("Project changes", request) == "Project changes"
    assert len(planner.preserve_source_type("x" * 120, "Use official sources.")) <= 120


@pytest.mark.parametrize(
    ("question", "query", "engine_freshness"),
    [
        ("What changed? Use official notes.", "Project changes official", "any"),
        ("What changed?", "Project changes", "week"),
    ],
)
async def test_official_index_discovery_keeps_page_freshness(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    monkeypatch: pytest.MonkeyPatch,
    question: str,
    query: str,
    engine_freshness: str,
) -> None:
    from app.search.extract import Page

    app, client, _ = chat_app
    searches: list[tuple[str, str]] = []
    reads: list[str] = []

    async def complete(self: Ollama, req: ChatRequest) -> dict[str, Any]:
        return {"task": "lookup", "queries": ["Project changes"], "freshness": "week"}

    async def search(self: Providers, provider: str, q: str, f: str) -> list[SearchResult]:
        if provider != "exa":  # One synthetic service answers; blending asks the rest too.
            raise ValueError(provider + " is off in tests")
        searches.append((q, f))
        return [SearchResult(url="https://example.org/notes", title="Notes", provider="SearXNG")]

    async def read(*args: Any, **kwargs: Any) -> Page:
        reads.append(args[-1])
        return Page(
            args[1], "Notes", "Example", None, "# Notes\n\nProject changes include a new feature."
        )

    monkeypatch.setattr(Ollama, "complete_json", complete)
    monkeypatch.setattr(Providers, "request", search)
    monkeypatch.setattr(cache, "read", read)
    conn = (await client.get("/api/connections")).json()[0]["id"]
    chat = (
        await client.post(
            "/api/chats", json={"connection_id": conn, "model_id": "fake-chat", "web_enabled": True}
        )
    ).json()
    response = (
        await client.post(f"/api/chats/{chat['id']}/messages", json={"content": question})
    ).json()
    run = await finish(app, response)
    assert run.message.status == "complete" and run.message.web.status == "used"
    assert searches == [(query, engine_freshness)]
    assert reads == ["week"] and run.message.web.freshness == "week"


def result(url: str, provider: str) -> SearchResult:
    return SearchResult(url=url, title=url, snippet=provider + " snippet", provider=provider)


async def test_searxng_on_this_mac_answers_alone_and_others_only_back_it_up(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI], monkeypatch: pytest.MonkeyPatch
) -> None:
    app, _, _ = chat_app
    values = {"web.provider_order": ["searxng", "exa", "ddgs"], "web.searxng_url": "http://x"}
    service = Providers(app.state.store, values, Fixtures())
    called: list[str] = []
    empty = False

    async def request(provider: str, q: str, f: str) -> list[SearchResult]:
        called.append(provider)
        if provider == "searxng":
            return [] if empty else [result("https://local.org/1", "SearXNG")]
        return [result(f"https://{provider}.org/1", provider)]

    monkeypatch.setattr(service, "request", request)
    rows, error = await service.query("alone", "any")
    # No quota-limited service is asked while the local metasearch answers.
    assert error is None and called == ["searxng"]
    assert [r.url for r in rows] == ["https://local.org/1"]

    empty, called[:] = True, []
    rows, error = await service.query("nothing local", "any")
    assert error is None and called[0] == "searxng" and sorted(called[1:]) == ["ddgs", "exa"]
    assert {r.url for r in rows} == {"https://exa.org/1", "https://ddgs.org/1"}

    # Put second, SearXNG blends like any other service.
    service.values = {**values, "web.provider_order": ["exa", "searxng", "ddgs"]}
    empty, called[:] = False, []
    await service.query("second", "any")
    assert sorted(called) == ["exa", "searxng"]


async def test_two_services_are_blended_and_agreement_ranks_first(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI], monkeypatch: pytest.MonkeyPatch
) -> None:
    app, _, _ = chat_app
    values = {"web.provider_order": ["searxng", "exa", "ddgs"], "web.searxng_url": "http://x"}
    service = Providers(app.state.store, values, Fixtures())
    called: list[str] = []

    async def request(provider: str, q: str, f: str) -> list[SearchResult]:
        called.append(provider)
        if provider == "searxng":
            raise ValueError("SearXNG isn't running")
        if provider == "exa":
            return [result("https://a.org/1", "Exa"), result("https://shared.org/x", "Exa")]
        return [result("https://www.shared.org/x/", "DuckDuckGo"), result("https://d.org", "D")]

    monkeypatch.setattr(service, "request", request)
    rows, error = await service.query("blend", "any")
    # A failing service hands its turn on; two services answered and were blended.
    assert error is None and sorted(called) == ["ddgs", "exa", "searxng"]
    assert [r.url for r in rows] == [
        "https://shared.org/x",  # Both services ranked it: it moves to the top.
        "https://a.org/1",
        "https://d.org",
    ]
    assert rows[0].provider == "Exa"  # The earlier service in the order keeps the snippet.


async def test_a_slow_service_cannot_hold_up_an_answer(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI], monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from app.search import providers

    app, _, _ = chat_app
    monkeypatch.setattr(providers, "GRACE", 0.05)
    service = Providers(app.state.store, {"web.provider_order": ["exa", "ddgs"]}, Fixtures())
    cancelled: list[str] = []

    async def request(provider: str, q: str, f: str) -> list[SearchResult]:
        if provider == "ddgs":
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                cancelled.append(provider)
                raise
        return [result("https://a.org/1", "Exa")]

    monkeypatch.setattr(service, "request", request)
    async with asyncio.timeout(5):
        rows, error = await service.query("slow", "any")
    assert [r.url for r in rows] == ["https://a.org/1"] and error is None
    assert cancelled == ["ddgs"]


async def test_failures_say_their_status_code_and_show_in_settings(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
) -> None:
    import respx

    app, client, _ = chat_app
    values = {"web.provider_order": ["ollama", "exa"], "web.ollama_api_key": "test-not-secret"}
    service = Providers(app.state.store, values, Fixtures())
    with respx.mock:
        api = respx.post("https://ollama.com/api/web_search").mock(return_value=httpx.Response(402))
        with pytest.raises(ValueError, match=r"needs credits or a paid plan \(HTTP 402\)"):
            await service.request("ollama", "public query", "any")
        status = {s.provider: s for s in await service.status()}
        assert not status["ollama"].reachable
        assert status["ollama"].error == "Ollama Search needs credits or a paid plan (HTTP 402)"
        # Out of credits: rested for half an hour instead of asked on every search.
        assert service.limited("ollama")
        with pytest.raises(ValueError, match="rate-limited"):
            await service.request("ollama", "public query", "any")
        assert api.call_count == 1
        service.cooldowns.clear()
        api.mock(return_value=httpx.Response(503))
        with pytest.raises(ValueError, match=r"returned an error \(HTTP 503\)"):
            await service.request("ollama", "public query", "any")
        api.mock(
            return_value=httpx.Response(
                200, json={"results": [{"url": "https://example.org", "content": "Fine"}]}
            )
        )
        await service.request("ollama", "public query", "any")
        status = {s.provider: s for s in await service.status()}
        assert status["ollama"].reachable and status["ollama"].error is None
        # A different key starts with a clean slate.
        api.mock(return_value=httpx.Response(401))
        with pytest.raises(ValueError, match=r"key rejected \(HTTP 401\)"):
            await service.request("ollama", "public query", "any")
        service.values = {**values, "web.ollama_api_key": "another-test-key"}
        assert {s.provider: s for s in await service.status()}["ollama"].reachable


async def test_exa_says_when_it_found_nothing_and_when_its_free_tier_is_used_up(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
) -> None:
    import respx

    app, _, _ = chat_app
    service = Providers(app.state.store, {"web.provider_order": ["exa"]}, Fixtures())
    with respx.mock:
        route = respx.post(EXA_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "result": {
                        "content": [{"type": "text", "text": "No search results found. Try again."}]
                    }
                },
            )
        )
        assert await service.request("exa", "public query", "any") == []
        route.mock(
            return_value=httpx.Response(
                200,
                json={
                    "result": {
                        "content": [{"type": "text", "text": "You've hit Exa's free limit."}],
                        "isError": True,
                        "_meta": {"ai.exa/rateLimited": True},
                    }
                },
            )
        )
        with pytest.raises(ValueError, match="rate limit"):
            await service.request("exa", "public query", "any")
        assert service.limited("exa")
        status = {s.provider: s for s in await service.status()}
        assert "rate-limited" in str(status["exa"].error)


@pytest.mark.readers
async def test_reader_services_read_a_page_and_say_why_they_cannot(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
) -> None:
    import respx

    app, _, _ = chat_app
    values = {"web.provider_order": ["exa", "ollama"], "web.ollama_api_key": "test-not-secret"}
    service = Providers(app.state.store, values, Fixtures())
    assert service.readers() == ["exa", "ollama"]
    url = "https://example.org/article"
    text = (
        "# Example article\nURL: https://example.org/article\nPublished: 2026-11-02\n"
        "Author: Someone\n\n## Findings\n\nThe synthetic finding is 42."
    )
    with respx.mock:
        exa = respx.post(EXA_URL).mock(
            return_value=httpx.Response(
                200, json={"result": {"content": [{"type": "text", "text": text}]}}
            )
        )
        page, via = await service.read(url)
        assert via == "Exa" and page.title == "Example article"
        assert page.published_at == "2026-11-02"
        assert page.text == "## Findings\n\nThe synthetic finding is 42."
        call = json.loads(exa.calls[-1].request.content)["params"]
        assert call["name"] == "web_fetch_exa" and call["arguments"]["urls"] == [url]
        assert not exa.calls[-1].request.headers.get("Authorization")

        # Exa can't read it: Ollama's reader is next, with the user's key.
        exa.mock(
            return_value=httpx.Response(
                200,
                json={
                    "result": {
                        "content": [{"type": "text", "text": "Error fetching URL(s): x: 403"}],
                        "isError": True,
                    }
                },
            )
        )
        ollama = respx.post("https://ollama.com/api/web_fetch").mock(
            return_value=httpx.Response(
                200, json={"title": "From Ollama", "content": "Ollama page text.", "links": []}
            )
        )
        page, via = await service.read(url)
        assert via == "Ollama" and page.text == "Ollama page text."
        assert ollama.calls[-1].request.headers["Authorization"] == "Bearer test-not-secret"
        assert json.loads(ollama.calls[-1].request.content) == {"url": url}

        ollama.mock(return_value=httpx.Response(402))
        with pytest.raises(ValueError, match=r"Exa .*error.*Ollama needs credits.*HTTP 402"):
            await service.read(url)
        assert service.readers() == ["exa"]  # Out of credits: rested, not retried each read.
        service.cooldowns.clear()
        ollama.mock(return_value=httpx.Response(429, headers={"Retry-After": "120"}))
        with pytest.raises(ValueError, match="usage limit"):
            await service.read(url)
        assert service.readers() == ["exa"]  # Ollama waits out its retry time.

    service.values = {**values, "web.reader_fallback": False}
    assert service.readers() == []
    replay = Fixtures(directory=Path("/nonexistent"))
    assert Providers(app.state.store, values, replay).readers() == []


async def test_a_saved_brave_key_puts_brave_in_the_search_order(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
) -> None:
    app, client, _ = chat_app
    settings = (await client.get("/api/settings")).json()
    # Every service has a place in the order, Brave included.
    assert settings["web.provider_order"] == ["ollama", "searxng", "exa", "ddgs", "brave"]
    await client.patch("/api/settings", json={"web.brave_api_key": "test-not-secret"})
    settings = (await client.get("/api/settings")).json()
    assert settings["web.provider_order"][0] == "brave"
    assert "test-not-secret" not in json.dumps(settings)
    # Once the order includes Brave, a new key leaves the user's order alone.
    await client.patch(
        "/api/settings",
        json={"web.provider_order": ["exa", "brave", "ollama", "searxng", "ddgs"]},
    )
    await client.patch("/api/settings", json={"web.brave_api_key": "another-test-key"})
    assert (await client.get("/api/settings")).json()["web.provider_order"][:2] == [
        "exa",
        "brave",
    ]
