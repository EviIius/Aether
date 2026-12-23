import asyncio
import base64
import json
import re
from collections.abc import AsyncGenerator
from contextlib import nullcontext
from time import monotonic
from typing import Any

import httpx

from ..capacity import Capacity
from ..errors import AppError
from ..schemas import ModelInfo, ReasoningCaps
from . import room
from .base import (
    ChatRequest,
    Finish,
    ProviderEvent,
    ReasoningDelta,
    TextDelta,
    Timing,
    ToolCall,
    Usage,
)
from .thinktags import ThinkSplitter


def runtime_error(status: int, detail: str) -> AppError:
    code = "provider_error"
    if status == 404 or "not found" in detail.lower():
        code = "model_not_found"
    elif re.search(r"memory|insufficient|failed to load", detail, re.I):
        code = "model_load_failed"
    elif re.search(r"context|too long|exceeds", detail, re.I):
        code = "context_overflow"
    return AppError(code, detail[:300], 502)


class Ollama:
    def __init__(
        self,
        connection_id: str,
        base_url: str,
        keep_alive: str = "30m",
        client: httpx.AsyncClient | None = None,
        idle_timeout: float = 60,
    ) -> None:
        self.connection_id = connection_id
        self.base_url = base_url.rstrip("/")
        self.keep_alive = keep_alive
        self.client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(300, connect=5), trust_env=False
        )
        self.shows: dict[str, tuple[float, dict[str, Any]]] = {}
        self.idle_timeout = idle_timeout
        self.models: dict[str, ModelInfo] = {}
        self.capacity: Capacity | None = None

    async def close(self) -> None:
        await self.client.aclose()

    async def json(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        try:
            response = await self.client.request(method, self.base_url + path, json=body)
        except httpx.RequestError as exc:
            raise AppError("runtime_unreachable", "Cannot reach Ollama.", 502) from exc
        if response.is_error:
            raise runtime_error(response.status_code, response.text)
        return dict(response.json())

    async def list_models(self) -> list[ModelInfo]:
        tags = await self.json("GET", "/api/tags")
        ps = await self.json("GET", "/api/ps")
        loaded = {m["name"]: m for m in ps.get("models", [])}
        out = []
        for tag in tags.get("models", []):
            name = tag["name"]
            cached = self.shows.get(name)
            if cached and monotonic() - cached[0] < 600:
                show = cached[1]
            else:
                show = await self.json("POST", "/api/show", {"model": name})
                self.shows[name] = (monotonic(), show)
            caps = show.get("capabilities", [])
            details = show.get("details", tag.get("details", {}))
            info = show.get("model_info", {})
            maximum = info.get(f"{info.get('general.architecture')}.context_length")
            context = loaded.get(name, {}).get("context_length")
            param = re.search(r"^num_ctx\s+(\d+)", show.get("parameters", ""), re.M)
            # Operational ceiling comes from runtime configuration, not model names.
            configured = int(param[1]) if param else min(maximum or 8192, 16384)
            limit = min(configured, maximum) if maximum else configured
            context = min(context or limit, limit)
            # MLX takes memory as a chat fills it, so there the ceiling is the memory's.
            grows = details.get("runner") == "mlx" and room.here(self.base_url)
            most = (
                room.room(maximum, tag.get("size") or 0, room.memory())
                if grows and maximum
                else None
            )
            if most and most > limit:
                limit, context = most, min(most, room.EVERYDAY)
            reasoning = None
            thinking = show.get("thinking")
            if thinking:

                def convert(value: Any) -> str:
                    return "on" if value is True else "off" if value is False else str(value)

                options = [convert(v) for v in thinking.get("values", [])]
                if options != ["off"] and options:
                    reasoning = ReasoningCaps(
                        options=options, default=convert(thinking.get("default"))
                    )
            elif "thinking" in caps:
                reasoning = ReasoningCaps(options=["off", "on"])
            out.append(
                ModelInfo(
                    connection_id=self.connection_id,
                    model_id=name,
                    display_name=name,
                    family=details.get("family"),
                    params=details.get("parameter_size"),
                    quant=details.get("quantization_level"),
                    size_bytes=tag.get("size"),
                    context_max=maximum,
                    context_limit=limit,
                    context_length=context,
                    context_grows=True if most else None,
                    vision="vision" in caps,
                    tools="tools" in caps,
                    embedding="embedding" in caps,
                    speech="speech" in caps or None,
                    voices=show.get("voices") or None,
                    reasoning=reasoning,
                    loaded=name in loaded,
                    loaded_bytes=loaded.get(name, {}).get("size_vram"),
                    chat_capable="completion" in caps,
                )
            )
        self.models = {m.model_id: m for m in out}
        return out

    def payload(self, req: ChatRequest) -> dict[str, Any]:
        options = {
            ("num_predict" if k == "max_tokens" else k): v
            for k, v in req.params.items()
            if k in {"temperature", "top_p", "top_k", "max_tokens", "seed"} and v is not None
        }
        if req.context_length:
            options["num_ctx"] = req.context_length
        messages: list[dict[str, Any]] = []
        for m in req.messages:
            entry: dict[str, Any] = {"role": m.role, "content": m.content}
            if m.images:
                entry["images"] = [base64.b64encode(i).decode() for i in m.images]
            if m.thinking:
                entry["thinking"] = m.thinking
            if m.tool_calls is not None:
                entry["tool_calls"] = m.tool_calls
            if m.tool_name is not None:
                entry["tool_name"] = m.tool_name
            messages.append(entry)
        payload: dict[str, Any] = {
            "model": req.model_id,
            "messages": messages,
            "stream": True,
            "keep_alive": self.keep_alive,
        }
        if options:
            payload["options"] = options
        model = self.models.get(req.model_id)
        if req.reasoning is not None and model:
            from .base import validate_reasoning

            validate_reasoning(model, req.reasoning)
            if model.reasoning:
                payload["think"] = {"off": False, "on": True}.get(req.reasoning, req.reasoning)
        if req.json_schema:
            payload["format"] = req.json_schema
        if req.tools is not None:
            payload["tools"] = req.tools
        return payload

    async def load(self, model_id: str, context_length: int | None) -> None:
        payload: dict[str, Any] = {
            "model": model_id,
            "messages": [],
            "keep_alive": self.keep_alive,
            "stream": False,
        }
        if context_length:
            payload["options"] = {"num_ctx": context_length}
        async with self.capacity.lease() if self.capacity else nullcontext():
            await self.json("POST", "/api/chat", payload)

    async def unload(self, model_id: str) -> None:
        async with self.capacity.lease() if self.capacity else nullcontext():
            await self.json(
                "POST",
                "/api/chat",
                {"model": model_id, "messages": [], "keep_alive": 0, "stream": False},
            )

    async def stream(
        self, req: ChatRequest, *, background: bool = False
    ) -> AsyncGenerator[ProviderEvent, None]:
        async with self.capacity.lease(background=background) if self.capacity else nullcontext():
            stream = self.native_stream(req)
            try:
                async for event in stream:
                    yield event
            finally:
                await stream.aclose()

    async def native_stream(self, req: ChatRequest) -> AsyncGenerator[ProviderEvent, None]:
        splitter = ThinkSplitter()
        native = False
        calls = 0
        patience = room.first_word(req.characters())
        try:
            async with self.client.stream(
                "POST",
                self.base_url + "/api/chat",
                json=self.payload(req),
                timeout=httpx.Timeout(patience, connect=5),
            ) as response:
                if response.is_error:
                    await response.aread()
                    raise runtime_error(response.status_code, response.text)
                lines = response.aiter_lines().__aiter__()
                first = True
                while True:
                    try:
                        async with asyncio.timeout(patience if first else self.idle_timeout):
                            line = await anext(lines)
                        first = False
                    except StopAsyncIteration:
                        break
                    if not line:
                        continue
                    chunk = json.loads(line)
                    if chunk.get("error"):
                        raise runtime_error(500, str(chunk["error"]))
                    message = chunk.get("message", {})
                    if "thinking" in message:
                        native = True
                        for event in splitter.end():
                            yield event
                        if message["thinking"]:
                            yield ReasoningDelta(message["thinking"])
                    if req.tools is not None:
                        for call in message.get("tool_calls") or []:
                            function = call.get("function") or {}
                            name = function.get("name")
                            arguments = function.get("arguments")
                            yield ToolCall(
                                str(call.get("id") or f"call-{calls}"),
                                name if isinstance(name, str) else "",
                                arguments if isinstance(arguments, str) else json.dumps(arguments),
                            )
                            calls += 1
                    text = message.get("content", "")
                    if text:
                        if native:
                            yield TextDelta(text)
                        else:
                            for event in splitter.feed(text):
                                yield event
                    if chunk.get("done"):
                        for event in splitter.end():
                            yield event
                        if "eval_count" in chunk:
                            yield Usage(chunk.get("prompt_eval_count", 0), chunk["eval_count"])
                            yield Timing(
                                chunk.get("load_duration", 0) / 1e6,
                                chunk.get("prompt_eval_duration", 0) / 1e6,
                                chunk.get("eval_duration", 0) / 1e6,
                            )
                        yield Finish("length" if chunk.get("done_reason") == "length" else "stop")
                        return
                for event in splitter.end():
                    yield event
                yield Finish("error", "provider_error")
        except (TimeoutError, httpx.ReadTimeout):
            yield Finish("error", "idle_timeout")
        except httpx.RequestError:
            yield Finish("error", "runtime_unreachable")
        except AppError as exc:
            yield Finish("error", exc.code + ":" + exc.message)
        except (ValueError, KeyError, TypeError, AttributeError):
            yield Finish("error", "provider_error:Invalid Ollama response")

    async def complete_json(self, req: ChatRequest) -> dict[str, Any]:
        text = ""
        async for event in self.stream(req):
            if isinstance(event, TextDelta):
                text += event.text
            elif isinstance(event, Finish) and event.reason == "error":
                raise AppError("provider_error", event.detail or "Utility request failed", 502)
        return dict(json.loads(text.strip().removeprefix("```json").removesuffix("```")))

    async def version(self) -> tuple[int, ...]:
        found = str((await self.json("GET", "/api/version")).get("version", ""))
        return tuple(int(part) for part in re.findall(r"\d+", found)[:3])

    async def speak(self, model_id: str, text: str, voice: str) -> bytes:
        """Text read aloud: 16-bit samples, 24,000 a second, one channel. It takes no turn: a
        voice is small, and mustn't wait for the answer it reads along with."""
        body = {"model": model_id, "input": text, "voice": voice, "response_format": "pcm"}
        try:
            response = await self.client.post(
                self.base_url + "/v1/audio/speech",
                json=body,
                timeout=httpx.Timeout(60, connect=5),
            )
        except httpx.RequestError as exc:
            raise AppError("runtime_unreachable", "Cannot reach Ollama.", 502) from exc
        if response.is_error:
            raise runtime_error(response.status_code, response.text)
        return response.content

    async def pull(self, model_id: str) -> AsyncGenerator[dict[str, Any], None]:
        """Ollama downloads a model from its library, and tells how far it is."""
        try:
            async with self.client.stream(
                "POST",
                self.base_url + "/api/pull",
                json={"model": model_id},
                timeout=httpx.Timeout(300, connect=5),
            ) as response:
                if response.is_error:
                    await response.aread()
                    raise runtime_error(response.status_code, response.text)
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    told = json.loads(line)
                    if told.get("error"):
                        raise AppError("download_failed", str(told["error"])[:300], 502)
                    yield told
        except httpx.RequestError as exc:
            raise AppError("runtime_unreachable", "Cannot reach Ollama.", 502) from exc

    async def embed(self, model_id: str, texts: list[str]) -> list[list[float]]:
        async with self.capacity.lease() if self.capacity else nullcontext():
            result = await self.json("POST", "/api/embed", {"model": model_id, "input": texts})
        return [[float(v) for v in vector] for vector in result["embeddings"]]
