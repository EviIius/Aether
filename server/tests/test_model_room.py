"""How big a context a model gets: what the runtime is set to, or what this computer's memory
has room for when a chat only takes memory as it fills."""

from typing import Any

import httpx
import pytest

from app.providers import room
from app.providers.base import ChatRequest, ProviderMessage
from app.providers.ollama import Ollama

GB = 10**9
MAC = 64 * 1024**3


def runtime(**details: Any) -> httpx.MockTransport:
    def reply(request: httpx.Request) -> httpx.Response:
        data: dict[str, Any]
        if request.url.path == "/api/tags":
            data = {"models": [{"name": "big", "size": int(35.9 * GB)}]}
        elif request.url.path == "/api/ps":
            data = {"models": [{"name": "big", "context_length": 65536}]}
        else:
            data = {
                "capabilities": ["completion"],
                "details": details,
                "parameters": "num_ctx 65536",
                "model_info": {"general.architecture": "x", "x.context_length": 1_048_576},
            }
        return httpx.Response(200, json=data)

    return httpx.MockTransport(reply)


async def sizes(url: str, **details: Any) -> tuple[int | None, int | None, bool | None]:
    async with httpx.AsyncClient(transport=runtime(**details)) as client:
        model = (await Ollama("test", url, client=client).list_models())[0]
    return model.context_length, model.context_limit, model.context_grows


async def test_a_context_that_costs_nothing_until_its_used_is_big(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(room, "memory", lambda: MAC)
    here = "http://127.0.0.1:11434"
    assert await sizes(here, runner="mlx") == (262_144, 524_288, True)
    # The other runner takes the memory when it loads: what it's set to stands.
    assert await sizes(here, format="gguf") == (65_536, 65_536, None)
    # Another computer's memory isn't known.
    assert await sizes("http://192.168.1.50:11434", runner="mlx") == (65_536, 65_536, None)
    monkeypatch.setattr(room, "memory", lambda: None)
    assert await sizes(here, runner="mlx") == (65_536, 65_536, None)


def test_only_what_fits_beside_the_model_is_offered() -> None:
    assert room.room(1_048_576, int(35.9 * GB), MAC) == 524_288
    assert room.room(1_048_576, int(35.9 * GB), 2 * MAC) == 1_048_576
    assert room.room(131_072, int(7.7 * GB), MAC) == 131_072
    assert room.room(1_048_576, int(35.9 * GB), MAC // 2) is None


def test_a_long_chat_gets_the_time_to_be_read() -> None:
    assert room.first_word(10_000) == 300
    # 254,000 tokens took 255 seconds.
    assert 600 < room.first_word(1_000_000) < 1200


async def test_the_wait_for_the_first_word_goes_out_with_the_request() -> None:
    seen: list[Any] = []

    def reply(request: httpx.Request) -> httpx.Response:
        seen.append(request.extensions["timeout"]["read"])
        return httpx.Response(200, text='{"message":{"content":"Hi"},"done":true}\n')

    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
        adapter = Ollama("test", "http://127.0.0.1:11434", client=client)
        for text in ("Hello", "word " * 200_000):
            request = ChatRequest("big", [ProviderMessage("user", text)])
            assert [event async for event in adapter.stream(request)]
    # A little more than Aether itself waits, so that it says what happened.
    assert seen[0] == 330 and seen[1] > 600
