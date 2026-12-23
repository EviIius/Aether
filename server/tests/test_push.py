import asyncio
import base64
import json
import os
from pathlib import Path
from typing import Any

import http_ece  # type: ignore[import-untyped]
import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from pywebpush import WebPusher, WebPushException, webpush

from app import push as push_module
from app.push import notes_line, service
from tests.test_chat import chat_app, finish, start  # noqa: F401

APPLE = "https://web.push.apple.com/QGuQyavXutnMH-test-endpoint"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def subscriber() -> tuple[ec.EllipticCurvePrivateKey, bytes, dict[str, str]]:
    """A synthetic browser subscription: its key pair and auth secret."""
    key = ec.generate_private_key(ec.SECP256R1())
    secret = os.urandom(16)
    public = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return key, secret, {"p256dh": b64(public), "auth": b64(secret)}


def test_notes_show_the_first_point_of_their_summary() -> None:
    notes = (
        "# Booking sync\n\n| Item | Detail |\n|---|---|\n| **Purpose** | Plan |\n\n"
        "## 1. Summary\n\n1. **Paper is gone.** Every loan is on the site.\n2. **Next.** May 3.\n"
    )
    assert notes_line(notes) == "Paper is gone. Every loan is on the site."
    assert notes_line("## Summary\nWe agreed on *May*.\n\n- One") == "We agreed on May."
    assert notes_line("Just a line.") == "Just a line."


@pytest.mark.parametrize(
    ("endpoint", "name"),
    [
        (APPLE, "Apple"),
        ("https://fcm.googleapis.com/fcm/send/abc:def", "Google"),
        ("https://updates.push.services.mozilla.com/wpush/v2/gAAA", "Mozilla"),
        ("https://wns2-par02p.notify.windows.com/w/?token=BQYA", "Microsoft"),
        ("http://web.push.apple.com/x", None),
        ("https://web.push.apple.com:8443/x", None),
        ("https://user:pass@web.push.apple.com/x", None),
        ("https://push.apple.com.attacker.example/x", None),
        ("https://evilpush.apple.com/x", None),
        ("https://127.0.0.1/x", None),
        ("not a url", None),
    ],
)
def test_notifications_only_go_to_the_browser_push_services(
    endpoint: str, name: str | None
) -> None:
    assert service(endpoint) == name


async def test_devices_subscribe_once_and_only_to_known_push_services(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    state = (await client.get("/api/push")).json()
    assert state["devices"] == [] and len(base64.urlsafe_b64decode(state["public_key"] + "=")) == 65
    _, _, keys = subscriber()
    body = {"endpoint": APPLE, "keys": keys, "label": "iPhone"}
    first = await client.post("/api/push/devices", json=body)
    assert first.status_code == 201 and first.json()["service"] == "Apple"
    again = await client.post("/api/push/devices", json={**body, "label": "Jake's iPhone"})
    assert again.json()["id"] == first.json()["id"]  # The same subscription, renamed.
    state = (await client.get("/api/push")).json()
    assert [d["label"] for d in state["devices"]] == ["Jake's iPhone"]
    # The signing key is made once and kept: a restart doesn't break subscriptions.
    app.state.push.vapid = None
    assert (await client.get("/api/push")).json()["public_key"] == state["public_key"]
    refused = await client.post(
        "/api/push/devices", json={**body, "endpoint": "https://attacker.example/collect"}
    )
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "push_service_unknown"
    assert (await client.delete("/api/push/devices/" + first.json()["id"])).status_code == 204
    assert (await client.get("/api/push")).json()["devices"] == []


async def test_the_device_can_read_what_aether_sends(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real VAPID signing and aes128gcm encryption, decrypted with the device's key."""
    app, _, _ = chat_app
    monkeypatch.chdir(tmp_path)  # pywebpush's curl mode writes its body to ./encrypted.data
    vapid, public = await app.state.push.key()
    key, secret, keys = subscriber()
    info = {"endpoint": APPLE, "keys": keys}
    command = webpush(
        info,
        data="hello",
        vapid_private_key=vapid,
        vapid_claims={"sub": "mailto:a@b.co"},
        curl=True,
    )
    assert "vapid t=" in command and "k=" + public in command
    encrypted = WebPusher(info).encode(json.dumps({"title": "Aether"}).encode())["body"]
    plain = http_ece.decrypt(encrypted, private_key=key, auth_secret=secret, version="aes128gcm")
    assert json.loads(plain) == {"title": "Aether"}


class Sent:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.status: int | None = None

    def __call__(self, **kwargs: Any) -> None:
        self.calls.append(kwargs)
        if self.status:
            response = httpx.Response(self.status)
            raise WebPushException("push failed", response=response)


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> Sent:
    fake = Sent()

    def webpush(*args: Any, **kwargs: Any) -> None:
        fake(**kwargs)

    monkeypatch.setattr(push_module, "webpush", webpush)
    return fake


async def device(client: httpx.AsyncClient, label: str = "iPhone") -> str:
    _, _, keys = subscriber()
    endpoint = APPLE + "-" + label
    response = await client.post(
        "/api/push/devices", json={"endpoint": endpoint, "keys": keys, "label": label}
    )
    return str(response.json()["id"])


async def test_a_test_notification_reaches_each_device_and_failures_say_why(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    sent: Sent,
) -> None:
    app, client, _ = chat_app
    phone = await device(client)
    result = (await client.post("/api/push/test", json={})).json()
    assert result == {"sent": 1, "failed": []}
    call = sent.calls[-1]
    assert call["subscription_info"]["endpoint"].startswith(APPLE)
    assert call["vapid_claims"] == {"sub": push_module.CONTACT} and call["ttl"] > 0
    assert json.loads(call["data"]) == {
        "title": "Aether",
        "body": "Notifications work on this device.",
        "url": "/",
        "tag": "test",
        "badge": 0,  # Nothing waiting: the count on the app icon clears.
    }
    devices = (await client.get("/api/push")).json()["devices"]
    assert devices[0]["last_sent_at"] and devices[0]["last_error"] is None

    sent.status = 403
    result = (await client.post("/api/push/test", json={"device_id": phone})).json()
    assert result["sent"] == 0 and "HTTP 403" in result["failed"][0]
    devices = (await client.get("/api/push")).json()["devices"]
    assert devices[0]["last_error"] == "push service refused it (HTTP 403)"

    # A subscription the phone dropped is removed, not retried forever.
    sent.status = 410
    result = (await client.post("/api/push/test", json={"device_id": phone})).json()
    assert "removed" in result["failed"][0]
    assert (await client.get("/api/push")).json()["devices"] == []
    missing = await client.post("/api/push/test", json={"device_id": phone})
    assert missing.status_code == 404


async def test_long_answers_ping_devices_that_are_not_showing_aether(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    sent: Sent,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, _ = chat_app
    phone = await device(client)
    run = await finish(app, await start(client, "Hello"))
    await asyncio.gather(*app.state.push.tasks)
    assert sent.calls == []  # A quick answer isn't worth a notification.

    monkeypatch.setattr(push_module, "LONG_ANSWER", 0.0)
    run = await finish(app, await start(client, "Hello again"))
    await asyncio.gather(*app.state.push.tasks)
    data = json.loads(sent.calls[-1]["data"])
    chat = (await client.get("/api/chats/" + run.message.chat_id)).json()
    assert data["title"] == "Answer ready" and data["body"] == chat["chat"]["title"]
    assert data["url"] == "/c/" + run.message.chat_id

    # The phone says it's showing Aether: no notification. Hidden again: notified.
    presence = {"device_id": phone, "visible": True}
    assert (await client.post("/api/push/presence", json=presence)).status_code == 204
    await finish(app, await start(client, "Third"))
    await asyncio.gather(*app.state.push.tasks)
    assert len(sent.calls) == 1
    await client.post("/api/push/presence", json={**presence, "visible": False})
    await finish(app, await start(client, "Fourth"))
    await asyncio.gather(*app.state.push.tasks)
    assert len(sent.calls) == 2

    # Switched off in Settings: nothing.
    assert (await client.patch("/api/settings", json={"push.answers": False})).status_code == 200
    await finish(app, await start(client, "Fifth"))
    await asyncio.gather(*app.state.push.tasks)
    assert len(sent.calls) == 2


async def test_a_push_service_outage_never_breaks_an_answer(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, _ = chat_app
    await device(client)

    def unreachable(*args: Any, **kwargs: Any) -> None:
        raise ConnectionError("no route to host")

    monkeypatch.setattr(push_module, "webpush", unreachable)
    monkeypatch.setattr(push_module, "LONG_ANSWER", 0.0)
    run = await finish(app, await start(client, "Hello"))
    await asyncio.gather(*app.state.push.tasks)
    assert run.message.status == "complete"
    devices = (await client.get("/api/push")).json()["devices"]
    assert devices[0]["last_error"] == "couldn't reach the push service"
