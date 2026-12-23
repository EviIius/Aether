"""What every tool of the agent is made of: its arguments, checked by the host, and what it gives
back."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict

if TYPE_CHECKING:
    from .loop import AgentRun

PART = 60_000  # Characters of one part of something long, about 15,000 tokens.


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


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
