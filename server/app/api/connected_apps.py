"""POST /mcp: the Streamable HTTP binding for connected apps (Claude, VS Code, Codex).

Reached on this Mac at 127.0.0.1 and, through Tailscale Serve, by the owner's other devices.
SecurityMiddleware already checks the host, the owner and a cross-site Origin; this module adds
the MCP transport rules: JSON only, header and body must agree, no GET stream.
"""

import base64
import binascii
import json
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from starlette.datastructures import Headers

from ..mcp import server
from ..mcp.server import RpcError

router = APIRouter()
LIMIT = 1024 * 1024
NAMED = {"tools/call": "name", "prompts/get": "name", "resources/read": "uri"}


def decode(value: str) -> str | None:
    """Undo the transport's `=?base64?…?=` encoding for header values that aren't plain ASCII."""
    if value.startswith("=?base64?") and value.endswith("?="):
        try:
            return base64.b64decode(value[9:-2], validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            return None
    return value


def mismatch(name: str, sent: Any, expected: Any) -> RpcError:
    shown = (repr(sent)[:80], repr(expected)[:80])
    return RpcError(
        server.HEADER_MISMATCH,
        f"Header mismatch: {name} header value {shown[0]} does not match body value {shown[1]}",
        400,
    )


def check_headers(message: dict[str, Any], headers: Headers) -> RpcError | None:
    """Modern requests must mirror version, method and name into headers; others may."""
    params = message.get("params")
    params = params if isinstance(params, dict) else {}
    meta = params.get("_meta")
    version = meta.get(server.VERSION_KEY) if isinstance(meta, dict) else None
    modern = isinstance(version, str) and version in server.MODERN
    method = message.get("method")
    sent_method = headers.get("mcp-method")
    if modern and headers.get("mcp-protocol-version") != version:
        return mismatch("MCP-Protocol-Version", headers.get("mcp-protocol-version"), version)
    if (modern or sent_method is not None) and sent_method != method:
        return mismatch("Mcp-Method", sent_method, method)
    key = NAMED.get(method) if isinstance(method, str) else None
    if key:
        expected, sent = params.get(key), headers.get("mcp-name")
        if (modern or sent is not None) and (sent is None or decode(sent) != expected):
            return mismatch("Mcp-Name", sent, expected)
    return None


def failure(error: RpcError, status: int) -> JSONResponse:
    return JSONResponse(error.body(), status_code=status)


@router.post("/mcp", include_in_schema=False)
async def post(request: Request) -> Response:
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind != "application/json":
        return failure(RpcError(server.INVALID_REQUEST, "Send JSON-RPC as application/json."), 415)
    try:
        declared = int(request.headers.get("content-length", "0"))
    except ValueError:
        declared = 0
    body = b"" if declared > LIMIT else await request.body()
    if declared > LIMIT or len(body) > LIMIT:
        return failure(RpcError(server.INVALID_REQUEST, "Request too large."), 413)
    try:
        message = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return failure(RpcError(server.PARSE_ERROR, "Parse error"), 400)
    session = server.session_client(request.headers.get("mcp-session-id"))
    if isinstance(message, list):  # JSON-RPC batches, sent only by 2025-03-26 clients.
        if not message:
            return failure(RpcError(server.INVALID_REQUEST, "Empty batch"), 400)
        replies = [await server.dispatch(request.app, item, session) for item in message]
        bodies = [reply.body for reply in replies if reply.body is not None]
        return JSONResponse(bodies) if bodies else Response(status_code=202)
    if isinstance(message, dict) and (problem := check_headers(message, request.headers)):
        identifier = message.get("id")
        valid = isinstance(identifier, str | int) and not isinstance(identifier, bool)
        return JSONResponse(problem.body(identifier if valid else None), status_code=400)
    reply = await server.dispatch(request.app, message, session)
    if reply.body is None:
        return Response(status_code=202)
    headers = {"Mcp-Session-Id": reply.session} if reply.session else None
    return JSONResponse(reply.body, status_code=reply.status, headers=headers)


@router.api_route("/mcp", methods=["GET", "DELETE"], include_in_schema=False)
async def other() -> Response:
    """No standalone stream and no sessions to end."""
    return Response(status_code=405, headers={"Allow": "POST"})
