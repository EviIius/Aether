"""What Aether may never type or press on a website, decided in code.

Sensitive fields (passwords, one-time codes, full SSNs, bank and card numbers) are for Jake
to type himself, at the Mac or through the live view: the model never drafts them, Aether
never fills them from a draft, and they are never logged or shown back. Buttons whose names
say they finish something (submit, pay, file, sign, agree, delete…) are pressed only after
he confirms, whether he taps them in the live view or in the page's list.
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


# Signing in finishes nothing; "Sign" alone (a document) and "Sign up" still ask.
SIGN_IN = re.compile(r"^\s*(sign|log)\s*(in|on)\b", re.I)


def finishes(name: str) -> str | None:
    """The word in a button's name that says it finishes something (submit, pay…), or None."""
    found = FINAL.search(SIGN_IN.sub("", name, count=1))
    return found.group(0) if found else None


def final(name: str) -> str | None:
    """Why a button or link isn't pressed from the page's list without more, or None. A
    button that finishes something needs the user's confirmation; the model never presses."""
    if not name.strip():
        return "it has no name Aether can read"
    word = finishes(name)
    if word:
        return f'"{word}" finishes something: Aether asks you first'
    return None
