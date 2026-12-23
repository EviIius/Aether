"""What every tool of the agent is made of: its arguments, checked by the host, and what it gives
back."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict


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
