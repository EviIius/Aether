"""What a shop's page says about price and stock. Shops write it into the page for search
engines (schema.org, in JSON-LD, meta tags or microdata), where it's the same whatever the
page looks like. It's the surest sign that something is back in stock."""

import json
import re
from collections.abc import Iterator
from html import unescape
from typing import Any

SCRIPT = re.compile(
    r"<script[^>]*type\s*=\s*[\"']?application/ld\+json[\"']?[^>]*>(.*?)</script>", re.S | re.I
)
META = re.compile(r"<meta\s[^>]*>", re.I)
ATTR = re.compile(r"([\w:-]+)\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)")
AVAILABLE = {
    "instock": "In stock",
    "instoreonly": "In stores only",
    "onlineonly": "In stock online",
    "limitedavailability": "Few left",
    "preorder": "For pre-order",
    "presale": "For pre-order",
    "backorder": "On back-order",
    "madetoorder": "Made to order",
    "outofstock": "Out of stock",
    "soldout": "Sold out",
    "discontinued": "No longer made",
}
MOST = 8  # Offers listed: a page of variants has one for each.


def things(data: Any) -> Iterator[dict[str, Any]]:
    """Every object in a piece of JSON-LD, however deep."""
    if isinstance(data, list):
        for item in data:
            yield from things(item)
    elif isinstance(data, dict):
        yield data
        for value in data.values():
            if isinstance(value, dict | list):
                yield from things(value)


def kind(thing: dict[str, Any]) -> str:
    found = thing.get("@type") or ""
    return " ".join(map(str, found)) if isinstance(found, list) else str(found)


def words(value: Any) -> str:
    return (
        " ".join(unescape(str(value)).split())[:120] if isinstance(value, str | int | float) else ""
    )


def stock(value: Any) -> str:
    """ "https://schema.org/InStock" in words."""
    name = re.sub(r"[^a-z]", "", str(value or "").rsplit("/", 1)[-1].lower())
    return AVAILABLE.get(name, "")


def offers(thing: dict[str, Any]) -> Iterator[dict[str, Any]]:
    found = thing.get("offers")
    for offer in found if isinstance(found, list) else [found]:
        if isinstance(offer, dict):
            if offer.get("offers"):
                yield from offers(offer)
            else:
                yield offer


def money(offer: dict[str, Any]) -> str:
    spec = offer.get("priceSpecification")
    first = (spec[0] if isinstance(spec, list) and spec else spec) or {}
    price = offer.get("price") or offer.get("lowPrice")
    if price in (None, "") and isinstance(first, dict):
        price = first.get("price")
    currency = offer.get("priceCurrency") or (
        first.get("priceCurrency") if isinstance(first, dict) else ""
    )
    return " ".join(part for part in (words(price), words(currency)) if part) if price else ""


def facts(html: str) -> list[str]:
    """One line for each thing on sale: "Moss Carrier: Out of stock, 3290.00 USD"."""
    lines: list[str] = []
    for block in SCRIPT.findall(html):
        try:
            data = json.loads(re.sub(r"[\x00-\x1f]+", " ", block.strip()))
        except ValueError:
            continue
        for thing in things(data):
            if not re.search(r"Product|IndividualProduct|Vehicle|Book|Game", kind(thing)):
                continue
            for offer in offers(thing):
                name = words(offer.get("name")) or words(thing.get("name")) or "This page"
                says = [stock(offer.get("availability")), money(offer)]
                line = f"{name}: {', '.join(s for s in says if s)}"
                if any(says) and line not in lines:
                    lines.append(line)
    if not lines:
        found: dict[str, str] = {}
        for tag in META.findall(html):
            attrs = {k.lower(): v.strip("\"'") for k, v in ATTR.findall(tag)}
            key = (
                attrs.get("property") or attrs.get("name") or attrs.get("itemprop") or ""
            ).lower()
            if key and attrs.get("content"):
                found.setdefault(key, attrs["content"])
        says = [
            stock(found.get("product:availability") or found.get("og:availability") or "")
            or stock(found.get("availability") or ""),
            " ".join(
                words(found.get(key) or "")
                for key in ("product:price:amount", "product:price:currency")
            ).strip(),
        ]
        if any(says):
            name = words(found.get("og:title") or "") or "This page"
            lines.append(f"{name}: {', '.join(s for s in says if s)}")
    return lines[:MOST]
