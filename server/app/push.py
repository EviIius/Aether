"""Phone notifications (Web Push).

Payloads are encrypted end to end to the device (RFC 8291, aes128gcm): the push service
(Apple, Google, Mozilla or Microsoft) carries them but can't read them. Only those
services are ever contacted, and only for devices the user turned on in Settings.
"""

import asyncio
import base64
import json
import logging
import re
from dataclasses import dataclass
from datetime import date
from time import monotonic
from typing import Any, Literal
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from . import inbox
from .db import settings
from .db.connections import now, uid
from .db.core import Store
from .errors import AppError
from .schemas import Message, PushDevice, PushSubscribe

log = logging.getLogger(__name__)

# The only places a notification can go: the browser makers' push services.
SERVICES = {
    "push.apple.com": "Apple",
    "fcm.googleapis.com": "Google",
    "push.services.mozilla.com": "Mozilla",
    "notify.windows.com": "Microsoft",
}
CONTACT = "mailto:aether@example.com"  # VAPID needs a contact; Apple refuses .local ones.
LONG_ANSWER = 20.0  # Seconds an answer must take before it's worth a notification.
VISIBLE_FOR = 15 * 60  # A "showing Aether" report counts this long without a refresh.
TTL = 6 * 3600  # A notification older than this isn't worth delivering.


@dataclass(frozen=True)
class Action:
    """A notification button: its label, and the API call the service worker makes when it's
    tapped (a same-site path under /api/)."""

    name: str
    title: str
    method: Literal["POST", "DELETE"]
    path: str


def service(endpoint: str) -> str | None:
    """The push service an endpoint belongs to, or None if it isn't one of the known ones."""
    try:
        parts = urlsplit(endpoint)
        host = (parts.hostname or "").lower().rstrip(".")
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or parts.username or parts.password or port not in (None, 443):
        return None
    return next(
        (
            name
            for suffix, name in SERVICES.items()
            if host == suffix or host.endswith("." + suffix)
        ),
        None,
    )


MARKUP = re.compile(r"\[(\d+)\]|[*_`#>]+|\[([^\]]*)\]\([^)]*\)")


def preview(text: str, size: int = 160) -> str:
    """The start of an answer as plain text, for a notification."""
    plain = MARKUP.sub(lambda m: m[2] or "", text)
    # Without its label, "8 days [1]." leaves a space before the stop.
    plain = re.sub(r" ([.,;:!?])(?=\s|$)", r"\1", " ".join(plain.split()))
    return plain if len(plain) <= size else plain[: size - 1].rstrip() + "…"


def brief_line(message: Message) -> str:
    """The daily brief on the lock screen: the weather in a few words, then its first sentence."""
    first = preview(re.split(r"(?m)^#{1,6}\s", message.content, maxsplit=1)[0], 220)
    sky = message.brief.weather if message.brief else None
    if sky is None or not message.brief or not message.brief.topics:
        return first
    degrees = sky.now * 9 / 5 + 32 if sky.fahrenheit else sky.now
    return f"{degrees:.0f}°, {(sky.note or sky.condition or 'dry').lower()}. {first}"


# The first point of a summary, "1. **Paper is gone.** Every loan is on the site.", or its
# first line.
SUMMARY = re.compile(r"(?m)^#{2,3}\s+(?:\d+\.\s+)?Summary\s*\n+(?:\d+[.)]\s+|[-*]\s+)?(\S.*)$")


def notes_line(content: str) -> str:
    """Meeting notes on the lock screen: the first point of their summary, not the table of who
    was there."""
    found = SUMMARY.search(content)
    return preview(found[1] if found else content)


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def device(row: dict[str, Any]) -> PushDevice:
    return PushDevice(
        id=str(row["id"]),
        label=str(row["label"]) or "This device",
        service=service(str(row["endpoint"])) or "Unknown",
        created_at=str(row["created_at"]),
        last_sent_at=row["last_sent_at"],
        last_error=row["last_error"],
    )


class Push:
    def __init__(self, store: Store) -> None:
        self.store = store
        self.presence: dict[str, tuple[bool, float]] = {}
        self.vapid: Vapid | None = None
        self.public_key = ""
        self.lock = asyncio.Lock()
        self.tasks: set[asyncio.Task[None]] = set()

    async def key(self) -> tuple[Vapid, str]:
        """This server's signing key, made on first use and kept in the database."""
        async with self.lock:
            if self.vapid is None:
                row = await self.store.one("SELECT private_pem,public_key FROM push_key WHERE id=1")
                if row:
                    vapid = Vapid.from_pem(str(row["private_pem"]).encode())
                    public = str(row["public_key"])
                else:
                    vapid = Vapid()
                    vapid.generate_keys()
                    public = b64(
                        vapid.public_key.public_bytes(
                            serialization.Encoding.X962,
                            serialization.PublicFormat.UncompressedPoint,
                        )
                    )
                    await self.store.execute(
                        "INSERT INTO push_key VALUES (1,?,?,?)",
                        (vapid.private_pem().decode(), public, now()),
                    )
                self.vapid, self.public_key = vapid, public
            return self.vapid, self.public_key

    async def devices(self) -> list[PushDevice]:
        rows = await self.store.rows("SELECT * FROM push_devices ORDER BY created_at")
        return [device(r) for r in rows]

    async def subscribe(self, body: PushSubscribe) -> PushDevice:
        if not service(body.endpoint):
            raise AppError(
                "push_service_unknown",
                "Notifications can only go through Apple, Google, Mozilla or Microsoft.",
                422,
            )
        await self.key()  # A subscription is only valid for the key it was made with.
        existing = await self.store.one(
            "SELECT id FROM push_devices WHERE endpoint=?", (body.endpoint,)
        )
        identifier = str(existing["id"]) if existing else uid()
        await self.store.execute(
            "INSERT INTO push_devices (id,endpoint,p256dh,auth,label,created_at) "
            "VALUES (?,?,?,?,?,?) ON CONFLICT(endpoint) DO UPDATE SET "
            "p256dh=excluded.p256dh,auth=excluded.auth,label=excluded.label,last_error=NULL",
            (identifier, body.endpoint, body.keys.p256dh, body.keys.auth, body.label, now()),
        )
        row = await self.store.one("SELECT * FROM push_devices WHERE id=?", (identifier,))
        assert row is not None
        return device(row)

    async def remove(self, identifier: str) -> None:
        await self.store.execute("DELETE FROM push_devices WHERE id=?", (identifier,))
        self.presence.pop(identifier, None)

    def seen(self, identifier: str, visible: bool) -> None:
        self.presence[identifier] = (visible, monotonic())

    def watching(self, identifier: str) -> bool:
        """The device says it's showing Aether right now, so a notification adds nothing."""
        visible, at = self.presence.get(identifier, (False, 0.0))
        return visible and monotonic() - at < VISIBLE_FOR

    async def send(
        self,
        title: str,
        body: str,
        url: str = "/",
        tag: str = "aether",
        only: str | None = None,
        quiet_if_watching: bool = True,
        actions: list[Action] | None = None,
    ) -> tuple[int, list[str]]:
        vapid, _ = await self.key()
        rows = await self.store.rows(
            "SELECT * FROM push_devices" + (" WHERE id=?" if only else ""),
            (only,) if only else (),
        )
        if only and not rows:
            raise AppError("not_found", "That device isn't set up for notifications.", 404)
        content: dict[str, Any] = {"title": title[:120], "body": body[:240], "url": url, "tag": tag}
        if actions:
            # Buttons where the device shows them (Chrome); iPhone and Safari show none, so
            # the notification's tap always opens the same item in Aether.
            content["actions"] = [{"action": a.name, "title": a.title} for a in actions]
            content["calls"] = {a.name: {"method": a.method, "path": a.path} for a in actions}
        if (await settings.get(self.store)).get("push.badge", True) is not False:
            # How many things wait for you, for the count on the app icon.
            content["badge"] = await inbox.count(self.store)
        payload = json.dumps(content)
        sent, failed = 0, []
        for row in rows:
            identifier, label = str(row["id"]), str(row["label"]) or "This device"
            if quiet_if_watching and self.watching(identifier):
                continue
            reason = ""
            try:
                await asyncio.to_thread(
                    webpush,
                    subscription_info={
                        "endpoint": str(row["endpoint"]),
                        "keys": {"p256dh": str(row["p256dh"]), "auth": str(row["auth"])},
                    },
                    data=payload,
                    vapid_private_key=vapid,
                    vapid_claims={"sub": CONTACT},  # A fresh dict: pywebpush adds aud per call.
                    ttl=TTL,
                    timeout=10,
                )
            except WebPushException as exc:
                status = exc.response.status_code if exc.response is not None else None
                if status in (404, 410):
                    # The device dropped this subscription (app removed, permission revoked).
                    await self.remove(identifier)
                    failed.append(f"{label}: no longer subscribed, removed")
                    continue
                reason = f"push service refused it (HTTP {status})" if status else "push failed"
            except Exception as exc:  # noqa: BLE001 - a network failure must not break a run
                log.info("push to %s failed: %s", identifier, type(exc).__name__)
                reason = "couldn't reach the push service"
            if reason:
                failed.append(f"{label}: {reason}")
                await self.store.execute(
                    "UPDATE push_devices SET last_error=? WHERE id=?", (reason, identifier)
                )
            else:
                sent += 1
                await self.store.execute(
                    "UPDATE push_devices SET last_sent_at=?,last_error=NULL WHERE id=?",
                    (now(), identifier),
                )
        return sent, failed

    async def answer_finished(
        self,
        message: Message,
        seconds: float,
        routine: str | None = None,
        notes: str | None = None,
        shared: bool = False,
    ) -> None:
        """Tell the phone a long answer, any routine run, what became of something shared, or
        meeting notes are ready, unless it's showing Aether already."""
        if message.status not in ("complete", "error"):
            return
        if routine is None and notes is None and not shared and seconds < LONG_ANSWER:
            return
        if not await self.store.one("SELECT 1 FROM push_devices LIMIT 1"):
            return
        key = "push.notes" if notes else "push.routines" if routine else "push.answers"
        if (await settings.get(self.store)).get(key, True) is False:
            return
        chat = await self.store.one("SELECT title FROM chats WHERE id=?", (message.chat_id,))
        title = str(chat["title"]) if chat else "Aether"
        if routine and message.brief and message.status == "complete":
            await self.send(
                f"Your brief for {date.fromisoformat(message.brief.day):%A}",
                brief_line(message),
                f"/c/{message.chat_id}#m-{message.id}",
                "brief",
            )
            return
        if routine or notes:
            failed = (
                "These notes couldn't be written. Open them to see why."
                if notes
                else "This run failed. Open it to see why."
            )
            if message.error and message.error.code == "runtime_stuck":
                failed = f"{message.error.message} Open this to free it."
            said = notes_line(message.content) if notes else preview(message.content)
            await self.send(
                title,
                said if message.status == "complete" else failed,
                "/c/" + message.chat_id,
                f"notes-{notes}" if notes else f"routine-{routine}",
            )
            if routine:
                await self.suggested(message)
            return
        if shared and message.status == "complete":
            await self.send(
                title,
                preview(message.content),
                f"/c/{message.chat_id}#m-{message.id}",
                "answer-" + message.chat_id,
            )
            return
        review = await self.review(message)
        if review:
            await self.send(
                "Ready for your review",
                review,
                f"/c/{message.chat_id}#m-{message.id}",
                "answer-" + message.chat_id,
            )
            return
        await self.send(
            "Answer ready" if message.status == "complete" else "Answer failed",
            title,
            "/c/" + message.chat_id,
            "answer-" + message.chat_id,
        )

    async def review(self, message: Message) -> str:
        """What an answer left for review on its cards ("W-2.pdf · 12 values", "Budget.xlsx ·
        3 changes"), or ""."""
        found: list[tuple[str, int, str]] = []
        for what, query in (
            (
                "value",
                "SELECT a.filename,d.values_json AS items FROM form_drafts d JOIN attachments a "
                "ON a.id=d.attachment_id WHERE d.message_id=? AND d.status='pending' "
                "ORDER BY d.created_at",
            ),
            (
                "change",
                "SELECT filename,shown_json AS items FROM file_drafts WHERE message_id=? "
                "AND status='pending' ORDER BY created_at",
            ),
        ):
            for row in await self.store.rows(query, (message.id,)):
                found.append((str(row["filename"]), len(json.loads(str(row["items"]))), what))
        if not found:
            return ""
        name = found[0][0] if len(found) == 1 else f"{found[0][0]} and {len(found) - 1} more"
        count, kinds = sum(size for _, size, _ in found), {what for _, _, what in found}
        noun = kinds.pop() if len(kinds) == 1 else "change"
        return f"{name} · {count} {noun}{'' if count == 1 else 's'}"

    async def suggested(self, message: Message) -> None:
        """A routine runs while you're away, so each fact it suggests remembering asks on the
        phone, with Save and Don't save where the device shows buttons."""
        rows = await self.store.rows(
            "SELECT id,text FROM memories WHERE message_id=? AND status='pending' "
            "ORDER BY created_at",
            (message.id,),
        )
        for row in rows:
            identifier = str(row["id"])
            await self.send(
                "Save to your memory?",
                str(row["text"]),
                "/",
                "memory-" + identifier,
                actions=[
                    Action("save", "Save", "POST", f"/api/memory/{identifier}/save"),
                    Action("dismiss", "Don't save", "DELETE", f"/api/memory/{identifier}"),
                ],
            )

    def later(
        self,
        message: Message,
        seconds: float,
        routine: str | None = None,
        notes: str | None = None,
        shared: bool = False,
    ) -> None:
        """Send in the background: a slow push service never holds up a run."""

        async def run() -> None:
            try:
                await self.answer_finished(message, seconds, routine, notes, shared)
            except Exception as exc:  # noqa: BLE001
                log.info("answer notification failed: %s", type(exc).__name__)

        task = asyncio.create_task(run(), name="push-" + message.id)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def close(self) -> None:
        for task in list(self.tasks):
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
