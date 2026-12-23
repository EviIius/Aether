"""An answer that begins by thinking out loud is asked for again.

Qwen4 without thinking now and then thinks all the same, and Ollama passes that on as if it
were the answer: "The user just said thanks. I should keep it short …". On 23 December 2026
that was one in twenty short remarks in a conversation ("Got it.", "Nice."); half of them
went on to read out their own instructions, which began with the same two words. An answer to
someone never begins with "The user", so the first words give it away before anyone has seen
or heard them. Asked again the model usually answers, and it has read the question already.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any

from ..providers.base import ChatRequest, ProviderEvent, TextDelta

LEADS = ("", "okay, ", "ok, ", "so, ", "so ", "alright, ", "hmm, ")
OPENINGS = tuple(lead + "the user" for lead in LEADS)


def begins(text: str, openings: tuple[str, ...] = OPENINGS) -> bool | None:
    """Whether an answer begins by thinking out loud. None while that's still open."""
    start = " ".join(text.replace("’", "'").lower().split())
    for opening in openings:
        if start.startswith(opening) and len(start) > len(opening):
            if not start[len(opening)].isalpha():  # "The username" is a word of its own.
                return True
        elif opening.startswith(start):
            return None
    return False


async def plain(
    adapter: Any, request: ChatRequest, again: int = 1, also: tuple[str, ...] = ()
) -> AsyncGenerator[ProviderEvent, None]:
    """The model's answer. One without thinking that thinks out loud, or that begins with one
    of `also`, is stopped and asked for up to `again` times more; the last is taken as it is."""
    tries = again if request.reasoning == "off" else 0
    while True:
        held: list[ProviderEvent] | None = [] if tries else None
        text, aloud = "", False
        stream: AsyncGenerator[ProviderEvent, None] = adapter.stream(request)
        try:
            async for event in stream:
                if held is not None:
                    held.append(event)
                    if isinstance(event, TextDelta):
                        text += event.text
                        found = begins(text, (*OPENINGS, *also))
                        if found is None:
                            continue
                        if found:
                            aloud = True
                            break
                    for each in held:
                        yield each
                    held = None
                else:
                    yield event
            if not aloud:
                for each in held or []:
                    yield each
                return
        finally:
            await stream.aclose()
        tries -= 1
