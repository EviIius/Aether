"""What every tool of the agent is made of: its arguments, checked by the host, and what it gives
back."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, model_validator

if TYPE_CHECKING:
    from .loop import AgentRun

PART = 60_000  # Characters of one part of something long, about 15,000 tokens.


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


NOTHING = {"", "none", "null", "false", "n/a", "default"}


class Step(Arguments):
    """One of several steps with many fields, of which each takes a few. Small models fill in the
    others too, with words for nothing, and write lists as text: that's put right, not refused."""

    @model_validator(mode="before")
    @classmethod
    def tidied(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = {}
        for name, value in data.items():
            kind = cls.model_fields.get(name)
            if kind is None or value is None:
                continue
            if isinstance(value, str) and kind.annotation is not str:
                if value.strip().lower() in NOTHING:
                    continue
                if value.strip()[:1] == "[":
                    try:
                        value = json.loads(value)
                    except ValueError:
                        continue
            out[name] = value
        return out


def steps_of(data: Any, fields: set[str]) -> Any:
    """A single step written beside the other arguments, as a list of one."""
    if isinstance(data, dict) and isinstance(data.get("steps"), str):
        try:
            data = {**data, "steps": json.loads(data["steps"])}
        except ValueError:
            return data
    if isinstance(data, dict) and isinstance(data.get("steps"), dict):
        data = {**data, "steps": [data["steps"]]}
    if isinstance(data, dict) and "steps" not in data and "action" in data:
        beside = fields - ({"file"} if data["action"] == "add" else set())
        step = {name: value for name, value in data.items() if name not in beside}
        data = {**{name: data[name] for name in beside if name in data}, "steps": [step]}
    return data


def lean(schema: Any) -> Any:
    """A tool's arguments in fewer words: limits and what's usual are for the host to check."""
    if isinstance(schema, list):
        return [lean(one) for one in schema]
    if not isinstance(schema, dict):
        return schema
    out = {}
    for name, value in schema.items():
        if name in ("default", "maxItems", "maxLength", "minItems") and not isinstance(value, dict):
            continue
        if name == "additionalProperties":
            continue
        out[name] = {k: lean(v) for k, v in value.items()} if name == "properties" else lean(value)
    return out


@dataclass
class Outcome:
    """What a tool tells the model, and what the host shows and logs."""

    text: str
    status: Literal["done", "failed", "refused", "skipped"] = "done"
    detail: str = ""
    sources: list[int] = field(default_factory=list)
    label: str = ""  # A better name for what was used (a recording's title), once known.
    images: list[bytes] = field(default_factory=list)  # Pictures for a model that sees.


UNTRUSTED_TAGS = re.compile(r"</?\s*(?:tool_result|source|search_results)\b[^>]*>", re.I)


def clean(text: str) -> str:
    """Untrusted text can't close or open the host's own markup."""
    return UNTRUSTED_TAGS.sub("", text)


def part_size(agent: AgentRun) -> int:
    """At most a quarter of this model's window per part of something long."""
    window = agent.request.context_length or 8192
    return max(2000, min(PART, int(0.25 * window / max(agent.context.ratio, 0.05))))
