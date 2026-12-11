"""What Aether may never type or press on a website, decided in code.

Sensitive fields (passwords, one-time codes, full SSNs, bank and card numbers) are for Jake
to type at the Mac: they are never drafted, typed, logged or shown back. Buttons whose names
say they finish something (submit, pay, file, sign, agree, delete…) can't be pressed from
Aether even when he taps them; he presses those himself.
"""

from __future__ import annotations

import re

SECRET_TYPES = {"password"}
SECRET_AUTOCOMPLETE = re.compile(r"\b(current-password|new-password|one-time-code|cc-[a-z-]+)\b")
SECRET_WORDS = re.compile(
    r"pass\s*(word|code|phrase)|\bpin\b|security\s*code|verification\s*code|one[-\s]*time"
    r"|\botp\b|\b2fa\b|auth(entication)?\s*code|\bssn\b|social\s*security|\btax\s*id"
    r"|\btin\b|\bein\b|\bitin\b|employer\s*identification|routing|\baba\b|account\s*(number|no\b|#)"
    r"|acct|\biban\b|swift|card\s*(number|no\b|#)|credit\s*card|debit\s*card|\bcvv|\bcvc"
    r"|\bcsc\b|expir|mother'?s\s*maiden|secret\s*(question|answer)",
    re.I,
)
# "Last 4 of your SSN" is something a person may type; the full number is not.
LAST_FOUR = re.compile(r"last\s*(4|four)\b", re.I)
SSN_SHAPE = re.compile(r"^\s*\d{3}[-\s]?\d{2}[-\s]?\d{4}\s*$")
DIGITS = re.compile(r"\D")

FINAL = re.compile(
    r"\b(submit\w*|send|pay\w*|purchase|buy|order|check\s*out|checkout|e-?file|file|filing"
    r"|transmit|sign\w*|authori[sz]e|approve|confirm\w*|agree\w*|accept\w*|delete\w*|remove"
    r"|cancel\w*|close\s+account|unsubscribe|transfer|withdraw|deposit|book|reserve"
    r"|apply\s+now|finish\w*|complete\w*|place|donate|enroll|register|log\s*out|sign\s*out"
    r"|clear\w*|reset|start\s+over|discard)\b",
    re.I,
)


def luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def secret_value(value: str) -> bool:
    """A value shaped like a full SSN or a card number (13–19 digits passing Luhn)."""
    if SSN_SHAPE.match(value):
        return True
    digits = DIGITS.sub("", value)
    return 13 <= len(digits) <= 19 and len(digits) >= len(value.strip()) * 0.7 and luhn(digits)


def sensitive(kind: str, input_type: str, autocomplete: str, words: str) -> str | None:
    """Why a field is for Jake to type himself, or None. `words` is its label, name, id,
    placeholder and help text together."""
    if input_type.lower() in SECRET_TYPES:
        return "a password field"
    if SECRET_AUTOCOMPLETE.search(autocomplete.lower()):
        return "a sign-in, code or card field"
    if kind in ("checkbox", "radio", "select"):
        return None  # Choices hold no secret; a "Use saved card" box is still a choice.
    found = SECRET_WORDS.search(words)
    if found and not LAST_FOUR.search(words):
        return "asks for " + found.group(0).strip().lower()
    return None


def final(name: str) -> str | None:
    """Why a button or link can't be pressed from Aether, or None."""
    if not name.strip():
        return "it has no name Aether can read"
    found = FINAL.search(name)
    if found:
        return f'"{found.group(0)}" finishes something: press it yourself at the Mac'
    return None
