"""The live view's one connection (`/api/browser/socket`): pictures one way, the user's own
taps, typing and keys the other, with the same checks and confirmations as the routes.

The browser is real headless Chromium on invented local pages. Skipped where Playwright's
Chromium isn't installed (the routes' own tests skip the same way).
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path
from typing import Any

import pytest
from starlette.websockets import WebSocketDisconnect

with warnings.catch_warnings():  # Starlette suggests httpx2 for its test client; httpx works.
    warnings.simplefilter("ignore")
    from starlette.testclient import TestClient, WebSocketTestSession

from app.config import Settings
from app.main import create_app
from tests.test_browser import server  # noqa: F401 - the local pages, as a fixture.

HERE = {"origin": "http://localhost"}
SOCKET = "ws://localhost/api/browser/socket"
SECRET = "violet-trellis-8841"


def reply(link: WebSocketTestSession, ident: int) -> dict[str, Any]:
    """The answer to message `ident`, past any pictures that come meanwhile."""
    for _ in range(500):
        message = link.receive()
        text = message.get("text")
        if text:
            body = json.loads(text)
            if body.get("id") == ident:
                return dict(body)
    raise AssertionError(f"no answer to {ident}")


@pytest.fixture
def client(tmp_path: Path) -> Any:
    app = create_app(Settings(data_dir=tmp_path, dev=True, browser_headless=True))
    with TestClient(app, base_url="http://localhost") as test_client:
        yield test_client


def turn_on(client: TestClient, start: str) -> None:
    assert client.patch(
        "/api/settings",
        json={"browser.enabled": True, "browser.sites": [{"host": "127.0.0.1", "start": start}]},
        headers=HERE,
    ).is_success


def test_only_this_app_may_open_the_connection(client: TestClient) -> None:
    for headers in ({"origin": "http://evil.example"}, {}):
        with (
            pytest.raises(WebSocketDisconnect) as refused,
            client.websocket_connect(SOCKET, headers=headers),
        ):
            pass
        assert refused.value.code == 4403


def test_with_nothing_open_the_connection_says_so(client: TestClient, server: str) -> None:  # noqa: F811
    turn_on(client, f"{server}/signin.html")
    with client.websocket_connect(SOCKET, headers=HERE) as link:
        assert link.receive_json() == {
            "t": "error",
            "code": "browser_not_running",
            "message": "Aether's browser isn't open. Open a site first.",
        }
        with pytest.raises(WebSocketDisconnect) as closed:
            link.receive_json()
        assert closed.value.code == 4409


def test_pictures_typing_keys_and_a_confirmed_enter(client: TestClient, server: str) -> None:  # noqa: F811
    start = f"{server}/signin.html"
    turn_on(client, start)
    opened = client.post("/api/browser/open", json={"url": start}, headers=HERE)
    if not opened.is_success:
        pytest.skip("Playwright's Chromium isn't installed here")
    path = SOCKET + "?width=600&height=700&scale=1"
    with client.websocket_connect(path, headers=HERE) as link:
        # A picture: a 2-byte length, a JSON header, then the JPEG itself, laid out for the box.
        frame = link.receive_bytes()
        size = int.from_bytes(frame[:2], "big")
        assert json.loads(frame[2 : 2 + size]) == {"width": 600, "height": 700, "scroll": 0.0}
        assert frame[2 + size : 4 + size] == b"\xff\xd8"

        # Four Tabs reach the message box; Enter there would send its form, so it asks.
        for ident in range(1, 5):
            link.send_json({"t": "key", "id": ident, "key": "Tab"})
            answer = reply(link, ident)
        assert answer["focus"] == {
            "label": "Message to the office",
            "secret": False,
            "send": "Send message",
        }
        link.send_json({"t": "type", "id": 5, "text": "Plot 12 needs water"})
        assert reply(link, 5)["done"] is True
        link.send_json({"t": "key", "id": 6, "key": "Enter"})
        assert reply(link, 6) | {"focus": None} == {
            "t": "reply",
            "id": 6,
            "done": False,
            "scroll": None,
            "inner": False,
            "confirm": "Send message",
            "pressed": "",
            "note": "",
            "focus": None,
        }
        link.send_json({"t": "key", "id": 7, "key": "Enter", "confirm": "Send message"})
        assert reply(link, 7)["pressed"] == "Enter (Send message)"

        # Back to the name, typed in pieces (they may reach the page as one), then the
        # password, then Enter on Sign in, which finishes nothing and doesn't ask.
        for ident in (8, 9, 10):
            link.send_json({"t": "key", "id": ident, "key": "Shift+Tab"})
        assert reply(link, 10)["focus"]["label"] == "Username"
        link.send_json({"t": "type", "id": 11, "text": "ave"})
        link.send_json({"t": "type", "id": 12, "text": "ry"})
        assert reply(link, 11)["focus"]["label"] == "Username"
        assert reply(link, 12)["done"] is True
        link.send_json({"t": "key", "id": 13, "key": "Tab"})
        assert reply(link, 13)["focus"]["secret"] is True
        link.send_json({"t": "type", "id": 14, "text": SECRET})
        assert reply(link, 14)["done"] is True
        link.send_json({"t": "move", "x": 20, "y": 20})  # No answer; nothing pressed.
        link.send_json({"t": "scroll", "id": 15, "x": 10, "y": 10, "dy": 200})
        assert reply(link, 15)["scroll"] == 200
        link.send_json({"t": "key", "id": 16, "key": "Enter"})
        assert reply(link, 16)["pressed"] == "Enter (Sign in)"

        # What isn't a key or valid input is refused, and the connection stays.
        link.send_json({"t": "key", "id": 17, "key": "Meta+Q"})
        assert reply(link, 17)["error"]["code"] == "bad_key"
        link.send_json({"t": "type", "id": 18, "text": ""})
        assert reply(link, 18)["error"]["code"] == "bad_input"
        link.send_json({"t": "type", "id": 19, "text": "x", "extra": True})
        assert reply(link, 19)["error"]["code"] == "bad_input"

    state = client.get("/api/browser/state").json()
    assert "step2.html?user=avery&pass=hidden" in state["url"]
    log = client.get("/api/activity").json()
    assert SECRET not in json.dumps(log) and "Plot 12" not in json.dumps(log)
    mine = [item for item in log["items"] if item["client"] == "Aether's browser"]
    assert [(item["summary"], item["detail"]) for item in mine] == [
        ("Enter (Sign in)", None),
        ("Enter (Send message)", "You confirmed it first."),
    ]
    client.post("/api/browser/close", json={}, headers=HERE)
