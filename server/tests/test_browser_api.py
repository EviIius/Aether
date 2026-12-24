"""Website forms end to end: Settings, the browser routes, the page tools and the review card.

The browser is real headless Chromium on invented local pages; the model is the fake runtime.
Skipped where Playwright's Chromium isn't installed.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from app.config import Settings
from app.main import create_app
from app.providers.ollama import Ollama
from tests.fake_runtime import create_fake_runtime
from tests.test_agent import model_calls
from tests.test_browser import server  # noqa: F401 - the local pages, as a fixture.
from tests.test_chat import finish


@pytest_asyncio.fixture
async def site_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    server: str,  # noqa: F811
) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient, FastAPI]]:
    runtime = create_fake_runtime()
    original = Ollama.__init__

    def init(
        self: Ollama, connection_id: str, base_url: str, keep_alive: str = "30m", **kwargs: Any
    ) -> None:
        original(
            self,
            connection_id,
            base_url,
            keep_alive,
            client=httpx.AsyncClient(
                transport=httpx.ASGITransport(app=runtime), base_url="http://fake"
            ),
            **kwargs,
        )

    monkeypatch.setattr(Ollama, "__init__", init)
    app = create_app(
        Settings(data_dir=tmp_path, dev=True, browser_headless=True, browser_desktop=None)
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost"
        ) as client,
    ):
        await client.post("/api/connections", json={})
        await client.patch("/api/settings", json={"auto_title": False})
        yield app, client, runtime


async def turn_on(client: httpx.AsyncClient, server: str) -> None:  # noqa: F811
    response = await client.patch(
        "/api/settings",
        json={
            "browser.enabled": True,
            "browser.sites": [{"host": "127.0.0.1", "start": server + "/form.html"}],
        },
    )
    assert response.status_code in (200, 204), response.text


async def open_form(client: httpx.AsyncClient, server: str) -> None:  # noqa: F811
    opened = await client.post("/api/browser/open", json={"url": server + "/form.html"})
    if opened.status_code == 502:
        pytest.skip("Playwright's Chromium isn't installed")
    assert opened.status_code == 200, opened.text
    assert opened.json()["running"] and opened.json()["url"].endswith("/form.html")


async def ask(client: httpx.AsyncClient, content: str) -> dict[str, Any]:
    conn = (await client.get("/api/connections")).json()[0]["id"]
    chat = (
        await client.post(
            "/api/chats",
            json={"connection_id": conn, "model_id": "fake-tools", "web_enabled": False},
        )
    ).json()
    response = await client.post(f"/api/chats/{chat['id']}/messages", json={"content": content})
    assert response.status_code == 202, response.text
    return dict(response.json())


async def test_the_site_list_is_checked_when_saved(
    site_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
) -> None:
    _, client, _ = site_app
    bad = await client.patch(
        "/api/settings",
        json={"browser.sites": [{"host": "*.gov", "start": "https://example.gov/"}]},
    )
    assert bad.status_code == 422 and "too wide" in bad.text
    flag = await client.patch("/api/settings", json={"browser.show_window": "yes"})
    assert flag.status_code == 422
    assert (await client.patch("/api/settings", json={"browser.show_window": True})).is_success
    state = (await client.get("/api/browser/state")).json()
    assert state == {
        "enabled": False,
        "running": False,
        "window": False,
        "url": "",
        "loading": False,
        "agent": "",
        "blocked": "",
        "notice": "",
        "mode": "launch",
        "app": True,
        "sites": [],
    }


async def test_nothing_opens_while_websites_is_off(
    site_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    server: str,  # noqa: F811
) -> None:
    _, client, _ = site_app
    opened = await client.post("/api/browser/open", json={"url": server + "/form.html"})
    assert opened.status_code == 409 and opened.json()["error"]["code"] == "browser_off"
    await turn_on(client, server)
    elsewhere = await client.post("/api/browser/open", json={"url": "https://example.org/"})
    assert elsewhere.status_code == 403
    assert elsewhere.json()["error"]["code"] == "site_not_listed"


async def test_the_model_drafts_the_page_and_only_the_users_tap_types(
    site_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    server: str,  # noqa: F811
) -> None:
    app, client, runtime = site_app
    await turn_on(client, server)
    await open_form(client, server)

    run = await finish(app, await ask(client, "#agent:page Fill this page from my notes."))
    names = [t["function"]["name"] for t in model_calls(runtime)[0]["tools"]]
    assert names == ["page_fields", "fill_page", "calculate", "current_time"]
    agent = run.message.agent
    assert agent and [(s.tool, s.status, s.result) for s in agent.steps] == [
        ("page_fields", "done", "9 fields"),
        ("fill_page", "done", "Waiting for you"),
    ]
    tool_text = [m for m in model_calls(runtime)[-1]["messages"] if m["role"] == "tool"]
    assert (
        "<page>" in tool_text[0]["content"]
        and "1. [text] Full name · required" in (tool_text[0]["content"])
    )
    assert (
        "Social Security number · the user types this one themselves" in (tool_text[0]["content"])
    )
    assert "hunter2" not in tool_text[0]["content"]  # A password is never read back.
    assert "Buttons the user can press: Continue" in tool_text[0]["content"]
    assert "Nothing is typed yet" in tool_text[1]["content"]
    assert (
        "Social Security number): the user types this one themselves" in (tool_text[1]["content"])
    )

    drafts = (await client.get(f"/api/browser/drafts?message_id={run.message.id}")).json()
    assert len(drafts) == 1 and drafts[0]["status"] == "pending"
    draft = drafts[0]
    assert [(f["label"], f["value"]) for f in draft["fields"]] == [
        ("Full name", "Avery Stone"),
        ("Email", "avery@example.org"),
        ("Plot size", "Large (4 x 8)"),
        ("Watering", "Put me on the rota"),
        ("I need tools", "Yes"),
    ]  # Not the SSN, not the card number hidden in "Anything else".
    assert {s["label"] for s in draft["sensitive"]} == {"Social Security number", "Password"}
    page = app.state.browser.page
    assert await page.input_value("#name") == ""  # Drafting typed nothing.

    # What he changes on the card is kept until he comes back to it, and discarded or not.
    where = f"/api/browser/drafts/{draft['id']}"
    rows = [{"number": 1, "value": "Avery Q. Stone"}, {"number": 2, "value": "x", "keep": False}]
    changed = (await client.patch(where, json={"rows": rows})).json()
    assert [(f["value"], f["mine"], f["keep"]) for f in changed["fields"]][:2] == [
        ("Avery Stone", "Avery Q. Stone", True),
        ("avery@example.org", "x", False),
    ]
    assert (await client.post(where + "/dismiss")).json()["status"] == "dismissed"
    back = (await client.post(where + "/restore")).json()
    assert (back["status"], back["fields"]) == ("pending", changed["fields"])
    assert await page.input_value("#name") == ""

    typed = await client.post(
        f"/api/browser/drafts/{draft['id']}/type",
        json={
            "values": [
                {"number": 1, "value": "Avery Q. Stone"},  # Edited on the card.
                {"number": 6, "value": "Large (4 x 8)"},
                {"number": 3, "value": "123-45-6789"},  # Not in the draft: ignored.
            ]
        },
    )
    assert typed.status_code == 200, typed.text
    assert typed.json()["status"] == "typed"
    assert [(t["label"], t["ok"]) for t in typed.json()["typed"]] == [
        ("Full name", True),
        ("Plot size", True),
    ]
    assert await page.input_value("#name") == "Avery Q. Stone"
    assert await page.input_value("#ssn") == ""
    assert await page.title() == "Garden plot application"  # Typing never submits.
    again = await client.post(f"/api/browser/drafts/{draft['id']}/type", json={"values": []})
    assert again.status_code == 409

    log = (await client.get("/api/activity")).json()["items"]
    typing = next(i for i in log if i["tool"] == "type_into_page")
    assert typing["client"] == "Aether's browser" and typing["tier"] == "act"
    assert "Full name: Avery Q. Stone" in typing["detail"]


async def test_the_user_presses_continue_and_never_submit(
    site_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    server: str,  # noqa: F811
) -> None:
    app, client, _ = site_app
    await turn_on(client, server)
    await open_form(client, server)
    view = (await client.get("/api/browser/page")).json()
    actions = {a["name"]: a for a in view["actions"]}
    assert actions["Submit application"]["blocked"]
    assert {s["label"] for s in view["sensitive"]} == {"Social Security number", "Password"}
    submit = actions["Submit application"]
    refused = await client.post(
        "/api/browser/press",
        json={
            "fingerprint": view["fingerprint"],
            "action_id": submit["id"],
            "name": submit["name"],
        },
    )
    assert refused.status_code == 403
    page = app.state.browser.page
    assert await page.title() == "Garden plot application"
    await page.fill("#name", "Avery Stone")  # As if typed at the Mac.
    go = actions["Continue"]
    pressed = await client.post(
        "/api/browser/press",
        json={"fingerprint": view["fingerprint"], "action_id": go["id"], "name": go["name"]},
    )
    assert pressed.status_code == 200, pressed.text
    assert pressed.json()["title"] == "Step 2"
    log = (await client.get("/api/activity")).json()["items"]
    assert [(i["tool"], i["summary"], i["status"]) for i in log[:2]] == [
        ("press", "Continue", "done"),
        ("press", "Submit application", "refused"),
    ]
    picture = await client.get("/api/browser/picture")
    assert picture.status_code == 200 and picture.headers["content-type"] == "image/jpeg"
    assert picture.headers["cache-control"] == "no-store"


async def test_a_final_button_presses_once_the_user_confirms(
    site_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    server: str,  # noqa: F811
) -> None:
    app, client, _ = site_app
    await turn_on(client, server)
    await open_form(client, server)
    view = (await client.get("/api/browser/page")).json()
    submit = next(a for a in view["actions"] if a["name"] == "Submit application")
    assert submit["final"] and "asks you first" in submit["blocked"]
    body = {"fingerprint": view["fingerprint"], "action_id": submit["id"], "name": submit["name"]}
    pressed = await client.post("/api/browser/press", json={**body, "confirmed": True})
    assert pressed.status_code == 200, pressed.text
    assert await app.state.browser.page.title() == "submitted"
    log = (await client.get("/api/activity")).json()["items"]
    assert (log[0]["tool"], log[0]["summary"], log[0]["detail"]) == (
        "press",
        "Submit application",
        "You confirmed it first.",
    )


async def test_the_user_signs_in_through_the_live_view_and_nothing_keeps_it(
    site_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    server: str,  # noqa: F811
    tmp_path: Path,
) -> None:
    app, client, _ = site_app
    await turn_on(client, server)
    await open_form(client, server)
    await client.post("/api/browser/open", json={"url": server + "/signin.html"})
    page = app.state.browser.page
    secret = "violet-trellis-8841"

    async def middle(selector: str) -> dict[str, float]:
        box = await page.locator(selector).bounding_box()
        return {"x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2}

    early = await client.post("/api/browser/type", json={"text": "x"})
    assert early.json() == {
        "done": False,
        "confirm": "",
        "pressed": "",
        "note": "Tap a field on the page first.",
        "focus": None,
        "scroll": None,
        "inner": False,
    }
    tapped = (await client.post("/api/browser/tap", json=await middle("#pass"))).json()
    assert tapped["focus"] == {"label": "Password", "secret": True, "send": "Sign in"}
    typed = await client.post("/api/browser/type", json={"text": secret})
    assert typed.status_code == 200 and secret not in typed.text
    assert await page.input_value("#pass") == secret
    asked = (await client.post("/api/browser/tap", json=await middle("#send"))).json()
    assert asked["done"] is False and asked["confirm"] == "Send message"
    sent = await client.post(
        "/api/browser/tap", json={**(await middle("#send")), "confirm": "Send message"}
    )
    assert sent.json()["pressed"] == "Send message"
    bad = await client.post("/api/browser/key", json={"key": "Meta"})
    assert bad.status_code == 422
    scrolled = await client.post("/api/browser/scroll", json={"x": 50, "y": 50, "dy": 400})
    assert scrolled.json()["done"] and scrolled.json()["scroll"] == 400
    log = (await client.get("/api/activity")).json()["items"]
    assert [(i["tool"], i["summary"], i["detail"]) for i in log[:1]] == [
        ("tap", "Send message", "You confirmed it first.")
    ]
    assert all(i["tool"] != "type" for i in log)
    for path in tmp_path.rglob("*"):  # The database, its journal, logs: nowhere on disk.
        if path.is_file() and "browser" not in path.parts:
            assert secret.encode() not in path.read_bytes(), path


async def test_the_live_view_needs_an_open_browser(
    site_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    server: str,  # noqa: F811
) -> None:
    _, client, _ = site_app
    await turn_on(client, server)
    closed = await client.get("/api/browser/live?width=400&height=600")
    assert closed.status_code == 409 and closed.json()["error"]["code"] == "browser_not_running"
    tap = await client.post("/api/browser/tap", json={"x": 1, "y": 1})
    assert tap.status_code == 409


async def test_reading_a_page_closes_the_web_for_that_answer(
    site_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    server: str,  # noqa: F811
) -> None:
    app, client, runtime = site_app
    await turn_on(client, server)
    await open_form(client, server)
    conn = (await client.get("/api/connections")).json()[0]["id"]
    chat = (
        await client.post(
            "/api/chats",
            json={"connection_id": conn, "model_id": "fake-tools", "web_enabled": True},
        )
    ).json()
    response = await client.post(
        f"/api/chats/{chat['id']}/messages", json={"content": "#agent:pageweb What's on this page?"}
    )
    run = await finish(app, response.json())
    agent = run.message.agent
    assert agent and [(s.tool, s.status, s.result) for s in agent.steps] == [
        ("page_fields", "done", "9 fields"),
        ("web_search", "failed", "A private form was read"),
    ]


async def test_page_tools_need_a_page_question_and_an_open_page(
    site_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    server: str,  # noqa: F811
) -> None:
    app, client, runtime = site_app
    await turn_on(client, server)
    await finish(app, await ask(client, "#agent:calc What is six times seven?"))
    assert "page_fields" not in str(model_calls(runtime)[-1].get("tools"))  # No page open.
    await open_form(client, server)
    await finish(app, await ask(client, "#agent:calc What is six times seven?"))
    assert "page_fields" not in str(model_calls(runtime)[-1].get("tools"))  # Not about a page.


async def test_back_reload_close_and_a_closed_window(
    site_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    server: str,  # noqa: F811
) -> None:
    app, client, _ = site_app
    await turn_on(client, server)
    await open_form(client, server)
    await client.post("/api/browser/open", json={"url": server + "/help.html"})
    back = await client.post("/api/browser/back", json={})
    assert back.status_code == 200 and back.json()["url"].endswith("/form.html")
    assert (await client.post("/api/browser/reload", json={})).status_code == 200
    await app.state.browser.page.close()  # Jake closed the window on the Mac.
    assert (await client.get("/api/browser/state")).json()["running"] is False
    page = await client.get("/api/browser/page")
    assert page.status_code == 409 and page.json()["error"]["code"] == "browser_not_running"
    reopened = await client.post("/api/browser/open", json={"url": server + "/form.html"})
    assert reopened.status_code == 200 and reopened.json()["running"]
    closed = await client.post("/api/browser/close", json={})
    assert closed.json()["running"] is False
    off = await client.patch("/api/settings", json={"browser.enabled": False})
    assert off.status_code in (200, 204)
    refused = await client.post("/api/browser/open", json={"url": server + "/form.html"})
    assert refused.json()["error"]["code"] == "browser_off"


async def test_an_address_the_user_typed_opens_and_fills(
    site_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    server: str,  # noqa: F811
) -> None:
    app, client, runtime = site_app
    await turn_on(client, server)
    assert app.state.browser.running is False  # Nothing open: the address is enough.
    run = await finish(
        app, await ask(client, f"#agent:open Fill out this form {server}/form.html please.")
    )
    names = [t["function"]["name"] for t in model_calls(runtime)[0]["tools"]]
    assert names[:3] == ["open_page", "page_fields", "fill_page"]
    agent = run.message.agent
    if agent and agent.steps and agent.steps[0].status == "failed":
        pytest.skip("Playwright's Chromium isn't installed")
    assert agent and [(s.tool, s.status) for s in agent.steps] == [
        ("open_page", "done"),
        ("page_fields", "done"),
        ("fill_page", "done"),
    ]
    assert app.state.browser.page.url.endswith("/form.html")


async def test_only_an_address_the_user_typed_opens(
    site_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    server: str,  # noqa: F811
) -> None:
    app, client, _ = site_app
    await turn_on(client, server)
    run = await finish(
        app, await ask(client, f"#agent:openwrong Fill out this form {server}/form.html")
    )
    agent = run.message.agent
    assert agent and [(s.tool, s.status, s.result) for s in agent.steps] == [
        ("open_page", "failed", "Not the user's address"),
    ]
    assert app.state.browser.running is False


async def test_a_form_aether_cant_open_gets_the_right_answer(
    site_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    server: str,  # noqa: F811
) -> None:
    app, client, runtime = site_app
    await finish(app, await ask(client, "Fill out this form https://forms.example.gov/apply"))
    system = model_calls(runtime)[-1]["messages"][0]["content"]
    assert "Websites is turned off right now." in system
    await turn_on(client, server)
    await finish(app, await ask(client, "Fill out this form https://forms.example.gov/apply"))
    system = model_calls(runtime)[-1]["messages"][0]["content"]
    assert "forms.example.gov isn't on the user's list." in system
    await finish(app, await ask(client, "Summarize https://forms.example.gov/news for me"))
    assert "Settings › Websites" not in model_calls(runtime)[-1]["messages"][0]["content"]


async def test_the_model_sees_and_scrolls_the_page_and_secrets_stay_covered(
    site_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    server: str,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, runtime = site_app
    monkeypatch.setattr("app.agent.loop.SEEING_TOOLS", [])  # The fake model doesn't see.
    await turn_on(client, server)
    await open_form(client, server)
    states: list[dict[str, Any]] = []
    app.state.browser.on_change = states.append
    run = await finish(app, await ask(client, "#agent:look What does this page ask for?"))
    agent = run.message.agent
    assert agent and [(s.tool, s.status) for s in agent.steps] == [
        ("look_at_page", "done"),
        ("scroll_page", "done"),
        ("scroll_page", "done"),
        ("web_search", "failed"),  # Seeing the page closed the web for this answer.
    ]
    calls = model_calls(runtime)
    names = [t["function"]["name"] for t in calls[0]["tools"]]
    assert "look_at_page" in names and "scroll_page" in names
    sent = [m for m in calls[-1]["messages"] if m.get("role") == "tool"]
    looks = [m for m in sent if m.get("images")]
    assert len(looks) == 3
    assert "Garden plot application" in looks[0]["content"]
    assert "Words on screen:" in looks[0]["content"] and "hunter2" not in looks[0]["content"]
    assert "the bottom of the page" in looks[1]["content"] or "fits" in looks[1]["content"]
    page = app.state.browser.page
    assert await page.evaluate("window.scrollY") >= 0
    labels = [s.get("agent") for s in states if s.get("why") == "agent"]
    assert "Looking at the page" in labels and "Scrolling to the bottom" in labels
    assert app.state.browser.state()["agent"] == ""
    activity = (await client.get("/api/activity")).json()["items"]
    assert {"look_at_page", "scroll_page"} <= {i["tool"] for i in activity}


async def test_seeing_tools_need_a_model_that_sees(
    site_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
    server: str,  # noqa: F811
) -> None:
    app, client, runtime = site_app
    await turn_on(client, server)
    await open_form(client, server)
    await finish(app, await ask(client, "#agent:page Fill this page."))
    names = [t["function"]["name"] for t in model_calls(runtime)[0]["tools"]]
    assert "page_fields" in names and "look_at_page" not in names


async def test_on_the_mac_the_browser_waits_for_the_app(
    tmp_path: Path,
    server: str,  # noqa: F811
) -> None:
    """With Aether for Mac set up but closed, the app says so and opens nothing."""
    app = create_app(
        Settings(
            data_dir=tmp_path,
            dev=True,
            browser_headless=True,
            browser_desktop=tmp_path / "aether-desktop.json",
        )
    )
    start = f"{server}/form.html"
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost"
        ) as client,
    ):
        await client.patch(
            "/api/settings",
            json={
                "browser.enabled": True,
                "browser.sites": [{"host": "127.0.0.1", "start": start}],
            },
        )
        state = (await client.get("/api/browser/state")).json()
        assert state["mode"] == "desktop" and state["app"] is False
        opened = await client.post("/api/browser/open", json={"url": start})
        assert opened.status_code == 409
        assert opened.json()["error"]["code"] == "browser_app_closed"
        assert "Aether app on your Mac" in opened.json()["error"]["message"]
        assert not (await client.get("/api/browser/state")).json()["running"]
