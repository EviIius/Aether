"""The sites Aether's browser may use: Jake's list in Settings › Websites.

A site is a host ("forms.example.gov") or every subdomain of one ("*.example.gov"), with a
start address on it. Pages must be HTTPS; plain HTTP is allowed only for this Mac itself,
for testing. Every main-frame navigation, read, typing and press is checked against the list.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

HOST = re.compile(
    r"(\*\.)?[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*"
)
LOCAL = ("localhost", "127.0.0.1")
LIMIT = 20


@dataclass(frozen=True)
class Site:
    host: str  # "forms.example.gov", or "*.example.gov" for every subdomain
    start: str  # an address on that host where Jake starts

    def matches(self, host: str) -> bool:
        host = host.lower().rstrip(".")
        if self.host.startswith("*."):
            base = self.host[2:]
            return host == base or host.endswith("." + base)
        return host == self.host


def parse(raw: Any) -> list[Site]:
    """Stored settings to sites; anything malformed is dropped (patch validated it)."""
    sites: list[Site] = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict) and isinstance(item.get("host"), str):
            sites.append(Site(item["host"], str(item.get("start") or "")))
    return sites


def problem(raw: Any) -> str | None:
    """Why a list from Settings can't be saved, or None."""
    if not isinstance(raw, list) or len(raw) > LIMIT:
        return f"List up to {LIMIT} sites"
    hosts: set[str] = set()
    for item in raw:
        if not isinstance(item, dict) or set(item) != {"host", "start"}:
            return "Each site needs a host and a start address"
        host, start = item["host"], item["start"]
        if not isinstance(host, str) or not isinstance(start, str):
            return "Each site needs a host and a start address"
        if (
            not HOST.fullmatch(host)
            or len(host) > 253
            or host.count(".") < (0 if host in LOCAL else 1)
        ):
            return f"{host or 'A site'} isn't a host name like forms.example.gov"
        if host in hosts:
            return f"{host} is listed twice"
        hosts.add(host)
        if host.startswith("*.") and host.count(".") < 2:
            return f"{host} is too wide: use a domain like *.example.gov"
        if not allowed(start, [Site(host, start)]):
            return f"The start address for {host} must be an https:// address on it"
    return None


def allowed(url: str, sites: list[Site]) -> bool:
    """True when the address is on a listed site, over HTTPS (HTTP only on this Mac)."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if not host or parts.username or parts.password:
        return False
    if parts.scheme == "http":
        if host not in LOCAL:
            return False
    elif parts.scheme != "https":
        return False
    return any(site.matches(host) for site in sites)


def host_of(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


# Query parameters that may carry a secret, as a badly made form's GET puts them in the
# address. Their values never leave the browser: not to the app, the model or a draft.
SECRET_KEY = re.compile(
    r"pass|pwd|pin\b|otp|code|token|secret|ssn|card|cvv|cvc|account|acct|routing|session"
    r"|auth|key|sig",
    re.I,
)


def shown(url: str) -> str:
    """The address as Aether shows and stores it: secret-looking query values hidden."""
    try:
        parts = urlsplit(url)
        pairs = parse_qsl(parts.query, keep_blank_values=True)
    except ValueError:
        return url.split("?")[0]
    if not any(SECRET_KEY.search(k) for k, _ in pairs):
        return url
    hidden = [(k, "hidden" if SECRET_KEY.search(k) else v) for k, v in pairs]
    return urlunsplit(parts._replace(query=urlencode(hidden)))
