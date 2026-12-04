"""Claude's desktop app ↔ Aether: a stdio bridge for the MCP endpoint on this Mac.

Claude's desktop app runs local MCP servers as subprocesses that exchange newline-delimited
JSON-RPC on stdin and stdout. This script forwards each message to Aether's HTTP endpoint and
writes the reply back. It keeps no data, logs no content and uses only the standard library.

Run it with `python -I` so files next to it can't shadow the standard library:

    ~/.local/share/workbench/app/server/.venv/bin/python -I \\
        ~/.local/share/workbench/app/server/app/mcp/bridge.py

AETHER_MCP_URL overrides the endpoint; AETHER_MCP_WAIT is how many seconds to wait for Aether
to start answering (default 15), for when Claude opens before Aether at login.
"""

import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any

URL = os.environ.get("AETHER_MCP_URL", "http://127.0.0.1:8787/mcp")
NAMED = {"tools/call": "name", "prompts/get": "name", "resources/read": "uri"}
VERSION_KEY = "io.modelcontextprotocol/protocolVersion"
DOWN = "Aether isn't answering on this Mac. Check that it's running, then try again."


def wait_seconds() -> float:
    try:
        return max(0.0, float(os.environ.get("AETHER_MCP_WAIT", "15")))
    except ValueError:
        return 15.0


def header_value(value: str) -> str:
    """Plain ASCII as is; anything else in the transport's base64 form."""
    plain = (
        bool(value)
        and value == value.strip()
        and all(0x20 <= ord(c) <= 0x7E for c in value)
        and not (value.startswith("=?base64?") and value.endswith("?="))
    )
    if plain:
        return value
    return "=?base64?" + base64.b64encode(value.encode("utf-8")).decode("ascii") + "?="


def headers_for(message: Any, session: str | None) -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "User-Agent": "aether-mcp-bridge/1",
    }
    if session:
        headers["Mcp-Session-Id"] = session
    if not isinstance(message, dict):
        return headers
    method = message.get("method")
    params = message.get("params")
    params = params if isinstance(params, dict) else {}
    if isinstance(method, str) and method.isascii() and method.isprintable():
        headers["Mcp-Method"] = method
    meta = params.get("_meta")
    version = meta.get(VERSION_KEY) if isinstance(meta, dict) else None
    if isinstance(version, str) and version.isascii() and version.isprintable():
        headers["MCP-Protocol-Version"] = version
    key = NAMED.get(method) if isinstance(method, str) else None
    value = params.get(key) if key else None
    if isinstance(value, str):
        headers["Mcp-Name"] = header_value(value)
    return headers


def failure(message: Any, text: str) -> Any:
    """A JSON-RPC error for every request in `message`, or None if it had no requests."""
    items = message if isinstance(message, list) else [message]
    errors = [
        {"jsonrpc": "2.0", "id": item["id"], "error": {"code": -32603, "message": text}}
        for item in items
        if isinstance(item, dict) and "id" in item and "method" in item
    ]
    if not errors:
        return None
    return errors if isinstance(message, list) else errors[0]


def is_reply(value: Any) -> bool:
    if isinstance(value, list):
        return bool(value) and all(is_reply(item) for item in value)
    return isinstance(value, dict) and value.get("jsonrpc") == "2.0"


def forward(message: Any, session: str | None) -> tuple[Any, str | None]:
    """POST one message; return (reply or None, new session id or None)."""
    request = urllib.request.Request(
        URL,
        data=json.dumps(message).encode("utf-8"),
        headers=headers_for(message, session),
        method="POST",
    )
    deadline = time.monotonic() + wait_seconds()
    while True:
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                status, body = response.status, response.read()
                minted = response.headers.get("Mcp-Session-Id")
            break
        except urllib.error.HTTPError as error:
            status, body, minted = error.code, error.read(), None
            break
        except (urllib.error.URLError, OSError):
            if time.monotonic() < deadline:
                time.sleep(0.5)
                continue
            print("aether-mcp: Aether is not reachable", file=sys.stderr, flush=True)
            return failure(message, DOWN), None
    if status == 202 or not body:
        return None, minted
    try:
        reply = json.loads(body)
    except ValueError:
        reply = None
    if not is_reply(reply):
        return failure(message, f"Aether refused the request (HTTP {status})."), minted
    return reply, minted


def write(value: Any) -> None:
    sys.stdout.buffer.write(json.dumps(value, ensure_ascii=False).encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()


def main() -> None:
    session: str | None = None
    for raw in sys.stdin.buffer:
        line = raw.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            write(
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            )
            continue
        if isinstance(message, dict) and "method" not in message:
            continue  # A reply to a server request; Aether never sends any.
        reply, minted = forward(message, session)
        session = minted or session
        if reply is not None:
            write(reply)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, BrokenPipeError):
        pass
