"""Exact current-profile admission without relaxing the original resource limits."""

from typing import Any

import pytest
import respx

from app.errors import AppError
from app.images.engine import QUALIFIED_DIGEST, Engine

CURRENT_DIGEST = "09386c7af8487c073bfb845833462d30d0d48ad69428c301b909dc159c028b0a"


def resident(**changes: Any) -> dict[str, Any]:
    return {
        "name": "arbitrary-user-alias",
        "digest": CURRENT_DIGEST,
        "context_length": 32768,
        "size_vram": 19508609678,
        **changes,
    }


@respx.mock
async def test_current_profile_is_admitted_by_digest_with_no_management_request() -> None:
    respx.get("http://127.0.0.1:11434/api/ps").respond(200, json={"models": [resident()]})
    await Engine(None).admit()
    assert len(respx.calls) == 1
    assert respx.calls[0].request.method == "GET"


@pytest.mark.parametrize(
    "changes",
    [
        {"digest": "unknown-smaller-model", "size_vram": 1024},
        {"digest": [CURRENT_DIGEST]},
        {"context_length": 65536},
        {"context_length": 16384},
        {"size_vram": 21827095101},
        {"size_vram": 0},
        {"size_vram": "19508609678"},
    ],
)
@respx.mock
async def test_current_profile_keeps_all_original_admission_limits(changes: dict[str, Any]) -> None:
    respx.get("http://127.0.0.1:11434/api/ps").respond(200, json={"models": [resident(**changes)]})
    with pytest.raises(AppError, match="not qualified"):
        await Engine(None).admit()
    assert all(call.request.method == "GET" for call in respx.calls)


@respx.mock
async def test_two_individually_qualified_profiles_are_still_rejected() -> None:
    respx.get("http://127.0.0.1:11434/api/ps").respond(
        200, json={"models": [resident(), resident(digest=QUALIFIED_DIGEST)]}
    )
    with pytest.raises(AppError, match="not qualified"):
        await Engine(None).admit()


@respx.mock
async def test_the_small_voice_that_reads_aloud_is_no_reason_to_wait() -> None:
    voice = {"name": "phonon:latest", "digest": "voice", "size_vram": 177_000_000}
    respx.get("http://127.0.0.1:11434/api/ps").respond(200, json={"models": [resident(), voice]})
    await Engine(None).admit()
    big = {**voice, "size_vram": 900_000_000}
    respx.get("http://127.0.0.1:11434/api/ps").respond(200, json={"models": [resident(), big]})
    with pytest.raises(AppError, match="not qualified"):
        await Engine(None).admit()
