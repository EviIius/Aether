"""Loopback-hosted security boundary for trusted Tailscale Serve requests."""

import re
from urllib.parse import urlsplit

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .config import Settings
from .errors import error_response

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self'; connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'none'; frame-ancestors 'none'"
)


WEB_SCHEME = {"ws": "http", "wss": "https"}
HOST = re.compile(r"[A-Za-z0-9.\-]+(:[0-9]{1,5})?")


class SecurityMiddleware:
    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app, self.settings = app, settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        socket = scope["type"] == "websocket"
        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope["headers"]
        }
        raw_host = headers.get("host", "")
        try:
            parsed = urlsplit("http://" + raw_host)
            host = parsed.hostname or ""
            if parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
                host = ""
            _ = parsed.port
        except ValueError:
            host = ""
        origin = headers.get("origin")
        error = None
        if host.lower() not in self.settings.hosts:
            error = error_response("host_not_allowed", "This host is not allowed.", 403)
        elif socket and origin != f"{WEB_SCHEME.get(scope['scheme'], 'http')}://{raw_host}":
            # A WebSocket isn't covered by the browser's same-origin rules: only this app's
            # own pages may open one (a browser always sends Origin for them).
            error = error_response(
                "origin_not_allowed", "This request did not come from this app.", 403
            )
        elif (
            not socket
            and scope["method"] not in {"GET", "HEAD"}
            and origin
            and origin != f"{scope['scheme']}://{raw_host}"
        ):
            error = error_response(
                "origin_not_allowed", "This request did not come from this app.", 403
            )
        elif (
            self.settings.tailscale_owner
            and host not in {"localhost", "127.0.0.1", "::1"}
            and headers.get("tailscale-user-login") != self.settings.tailscale_owner
        ):
            error = error_response("owner_not_allowed", "This Tailscale user is not allowed.", 403)

        if socket:
            if error:
                await receive()  # websocket.connect, then refuse it.
                await send({"type": "websocket.close", "code": 4403})
            else:
                await self.app(scope, receive, send)
            return
        # The live view's WebSocket, on this host (older Safari doesn't count ws: as 'self').
        policy = CSP
        if not error and HOST.fullmatch(raw_host):
            policy = CSP.replace(
                "connect-src 'self'", f"connect-src 'self' ws://{raw_host} wss://{raw_host}"
            )

        # The full editors are in a frame of Aether's page, under rules of their own, which are
        # stricter: they're sealed off from everything else here (craft/page.py).
        framed = not error and scope["path"].startswith("/craft/")
        rules = (
            []
            if framed
            else [
                (b"content-security-policy", policy.encode()),
                (b"x-frame-options", b"DENY"),
            ]
        )

        async def secure_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [
                    *message.get("headers", []),
                    *rules,
                    (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"no-referrer"),
                ]
            await send(message)

        if error:
            await error(scope, receive, secure_send)
        else:
            await self.app(scope, receive, secure_send)
