"""A model that goes round in circles is stopped, and asked once more with less thinking.

Local models now and then say the same over and over, and nothing in them ends that. On
10 December 2026 a small one thought for 33 minutes on Jake's Mac, 72,000 words, of which all
but the first 500 had been said before. Going back over a draft is something else: Qwen4 does
that a lot, up to 47 times for one sentence, and gets to its answer. So it's 300 words of which
nine in ten, each with the seven before it, were said at least twice before: a draft that's
written out in full once more is fine. In his answers until then the endless one had all of
them, and no other much more than half."""

from __future__ import annotations

import re
from collections import Counter, deque
from collections.abc import AsyncGenerator, Callable
from dataclasses import replace
from typing import Any

from ..providers.base import ChatRequest, Finish, ProviderEvent, ReasoningDelta, TextDelta
from . import outloud

# Chinese has no spaces: what's longer than a word is taken in pieces.
WORD = re.compile(r"[^\W_]{1,24}|[^\w\s]{3,}")
TWICE = 2
RUN = 8  # Words that count as said before when they were in this order,
WINDOW = 300  # how many of these are looked at,
SHARE = 0.9  # and how much of that is too much.


class Circles:
    """Listens to one stretch of a model's words as they come."""

    def __init__(self, share: float = SHARE) -> None:
        self.share = share
        self.open = ""  # The last word, that may not be whole yet.
        self.last: deque[str] = deque(maxlen=RUN)
        self.said: Counter[int] = Counter()
        self.again: deque[bool] = deque(maxlen=WINDOW)
        self.count = 0

    def heard(self, text: str) -> bool:
        """Whether it has been going round in circles for a while."""
        text = self.open + text
        # Without a space, a very long word is one all the same.
        end = max(text.rfind(" "), text.rfind("\n")) + 1 or (len(text) if len(text) > 200 else 0)
        self.open = text[end:]
        for word in WORD.findall(text[:end].casefold()):
            self.last.append(word)
            if len(self.last) < RUN:
                continue
            run = hash(tuple(self.last))
            if len(self.again) == WINDOW:
                self.count -= self.again[0]
            self.again.append(self.said[run] >= TWICE)
            self.count += self.again[-1]
            self.said[run] += 1
        return self.count >= self.share * WINDOW


async def straight(
    adapter: Any,
    request: ChatRequest,
    quick: str | None,
    cut: Callable[[], None],
    again: int = 1,
    also: tuple[str, ...] = (),
) -> AsyncGenerator[ProviderEvent, None]:
    """The model's answer. When its thinking goes in circles it's asked once more with `quick`
    thinking, after `cut` has been told; when that does, too, or the answer itself, it ends."""
    while True:
        thinking, answer, round_ = Circles(), Circles(1), False
        stream = outloud.plain(adapter, request, again, also)
        try:
            async for event in stream:
                yield event
                if isinstance(event, ReasoningDelta):
                    round_ = thinking.heard(event.text)
                elif isinstance(event, TextDelta) and answer.heard(event.text):
                    yield Finish("stop")
                    return
                if round_:
                    break
            else:
                return
        finally:
            await stream.aclose()
        cut()
        if quick is None or request.reasoning == quick:
            yield Finish("stop")
            return
        request = replace(request, reasoning=quick)
