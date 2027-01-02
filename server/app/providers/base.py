import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from ..errors import AppError
from ..schemas import ModelInfo


def validate_reasoning(model: ModelInfo, level: object) -> None:
    if level is None or level == "off" and not model.reasoning:
        return
    if not model.reasoning or level not in model.reasoning.options:
        raise AppError(
            "reasoning_unsupported",
            "This model does not offer that thinking level. "
            "Choose a supported level or Model default.",
            422,
        )


@dataclass
class ProviderMessage:
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    images: list[bytes] = field(default_factory=list)
    # Agent steps only. Ordinary chat never sets these, so its payload is unchanged.
    tool_calls: list[dict[str, Any]] | None = None
    tool_name: str | None = None
    thinking: str | None = None
    # What its pictures are called, with their size, for a model that can edit them (agent/loop.py).
    names: list[str] = field(default_factory=list)

    def characters(self) -> int:
        """What the model reads of it, pictures apart."""
        calls = json.dumps(self.tool_calls) if self.tool_calls else ""
        return len(self.content) + len(self.thinking or "") + len(calls)


@dataclass
class ChatRequest:
    model_id: str
    messages: list[ProviderMessage]
    params: dict[str, Any] = field(default_factory=dict)
    context_length: int | None = None
    reasoning: str | None = None
    json_schema: dict[str, Any] | None = None
    tools: list[dict[str, Any]] | None = None

    def characters(self) -> int:
        """Everything the model reads in this call, pictures apart: its tools count too."""
        tools = json.dumps(self.tools) if self.tools else ""
        return sum(message.characters() for message in self.messages) + len(tools)


@dataclass
class TextDelta:
    text: str


@dataclass
class ReasoningDelta:
    text: str


@dataclass
class Usage:
    prompt_tokens: int
    completion_tokens: int


@dataclass
class Timing:
    load_ms: float
    prompt_ms: float
    gen_ms: float


@dataclass
class Finish:
    reason: Literal["stop", "length", "error"]
    detail: str | None = None  # For an error its code, and after a colon what happened.

    def error(self) -> AppError:
        code, _, detail = (self.detail or "provider_error").partition(":")
        return AppError(code, detail or code, 502)


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str  # JSON text; emitted only when the request offered tools.


ProviderEvent = TextDelta | ReasoningDelta | Usage | Timing | Finish | ToolCall


class Adapter(Protocol):
    async def list_models(self) -> list[ModelInfo]: ...
    async def load(self, model_id: str, context_length: int | None) -> None: ...
    async def unload(self, model_id: str) -> None: ...
    async def free(self, model_id: str) -> bool: ...
    def stream(self, req: ChatRequest) -> AsyncIterator[ProviderEvent]: ...
    async def complete_json(self, req: ChatRequest) -> dict[str, Any]: ...
    async def embed(self, model_id: str, texts: list[str]) -> list[list[float]]: ...
