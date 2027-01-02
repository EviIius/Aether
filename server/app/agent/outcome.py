"""What every tool of the agent is made of: its arguments, checked by the host, and what it gives
back."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, get_origin

from pydantic import BaseModel, ConfigDict, model_validator

if TYPE_CHECKING:
    from .loop import AgentRun

PART = 60_000  # Characters of one part of something long, about 15,000 tokens.


def lifted(text: str) -> Any:
    """A list or an object that was written as text, whatever stands behind it: small models close
    it twice or not at all, or go on with the next argument in there."""
    for one in (text.strip(), closed(text.strip())):
        try:
            return json.JSONDecoder().raw_decode(one)[0]
        except ValueError:
            continue
    return text


def closed(text: str) -> str:
    """The same with the brackets that are missing."""
    out, stack, quoted, skip = list[str](), list[str](), False, False
    for char in text:
        if quoted or char == '"':
            quoted = skip or char != '"' if quoted else True
            skip = quoted and char == "\\" and not skip
        elif char in "[{":
            stack.append("]" if char == "[" else "}")
        elif char in "]}":
            if char not in stack:
                continue
            while stack[-1] != char:
                out.append(stack.pop())
            stack.pop()
        out.append(char)
    return "".join(out) + '"' * quoted + "".join(reversed(stack))


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def lists(cls, data: Any) -> Any:
        """Lists written as text are lists, and one thing by itself is a list of one."""
        if not isinstance(data, dict):
            return data
        out = dict(data)
        for name, value in data.items():
            field_ = cls.model_fields.get(name)
            if field_ is None or get_origin(field_.annotation) is not list:
                continue
            if isinstance(value, str) and value.strip()[:1] in ("[", "{"):
                value = lifted(value)
            out[name] = [value] if isinstance(value, dict) else value
        return out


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
                if value.strip()[:1] == "[" and isinstance(value := lifted(value), str):
                    continue
                if isinstance(value, str) and get_origin(kind.annotation) is list:
                    value = [one.strip() for one in value.split(",") if one.strip()]
            out[name] = value
        return out


def steps_of(data: Any, fields: set[str]) -> Any:
    """A single step written beside the other arguments, as a list of one. Beside a list that's
    there already, what belongs to a step is a slip."""
    if isinstance(data, dict) and isinstance(text := data.get("steps"), str):
        data = {**data, "steps": lifted(text)}
        for name in fields - set(data):  # What was meant to stand beside it.
            if found := re.search(rf'"{name}"\s*:\s*"([^"]+)"[^\[\]]*$', text):
                data[name] = found[1]
    if isinstance(data, dict) and isinstance(data.get("steps"), dict):
        data = {**data, "steps": [data["steps"]]}
    if isinstance(data, dict) and "steps" not in data and "action" in data:
        beside = fields - ({"file"} if data["action"] == "add" else set())
        step = {name: value for name, value in data.items() if name not in beside}
        data = {**{name: data[name] for name in beside if name in data}, "steps": [step]}
    elif isinstance(data, dict) and data.get("steps") and "action" in data:
        data = {name: value for name, value in data.items() if name in fields or name == "steps"}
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
    code: str = ""  # What was asked in SQL, to be seen beside the step.


UNTRUSTED_TAGS = re.compile(r"</?\s*(?:tool_result|source|search_results)\b[^>]*>", re.I)


def clean(text: str) -> str:
    """Untrusted text can't close or open the host's own markup."""
    return UNTRUSTED_TAGS.sub("", text)


def part_size(agent: AgentRun) -> int:
    """At most a quarter of this model's window per part of something long."""
    window = agent.request.context_length or 8192
    return max(2000, min(PART, int(0.25 * window / max(agent.context.ratio, 0.05))))
