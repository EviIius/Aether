"""Reading a page for a watch. A search reads a page for its article and leaves the rest out;
here the small things around it count: a "Sold out" on a picture, the button to buy it, the
options of a menu. A page of one line is fine too."""

from __future__ import annotations

import asyncio
import re
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.parse import urlsplit

from ..search.extract import Page, decode, extract_async
from ..search.fetch import RawPage, read_network
from . import render, shop

HTML = ("text/html", "application/xhtml+xml")
ROW = 300  # Characters of a table's row or a list's item kept on one line.
LEAST = 40  # Characters. With fewer, a page's words come in with scripts, or it has none.
# What a browser wouldn't change: the page is gone, or it isn't one.
FINAL = re.compile(r"HTTP (?:404|410)|public|private|unsupported type", re.I)
# A page that wants to know who's asking, instead of the one that was asked for.
ASIDE = re.compile(
    r"\b(?:verify(?:ing)? (?:that )?you(?:'re| are) (?:a )?human|are you (?:a )?(?:human|robot)|"
    r"not a robot|press (?:&|and) hold|checking your browser|unusual traffic|just a moment\.\.\.|"
    r"enable javascript and cookies|pardon our interruption|automated access|captcha|"
    r"access (?:to this page |to this site )?(?:has been |is )?denied)",
    re.I,
)
# A shop's page often has both in it, and only a browser knows which one it shows.
SOLD = re.compile(
    r"\b(?:sold out|out of stock|(?:currently|temporarily) unavailable|notify me when|"
    r"ausverkauft|nicht (?:verf\u00fcgbar|lieferbar)|\u00e9puis\u00e9|agotado|esaurito|"
    r"uitverkocht)",
    re.I,
)
BUY = re.compile(
    r"\b(?:add to (?:cart|bag|basket|trolley)|buy now|in den (?:warenkorb|einkaufswagen)|"
    r"ajouter au panier|a\u00f1adir (?:al carrito|a la cesta)|aggiungi al carrello|"
    r"in winkelwagen)",
    re.I,
)

SIGNS = f"{SOLD.pattern}|{BUY.pattern}"


class Words(HTMLParser):
    """All the words of a page, a line for each block, without its menus and its footer."""

    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param"}
    VOID |= {"source", "track", "wbr"}
    INLINE = {"a", "abbr", "b", "bdi", "cite", "code", "data", "del", "em", "font", "i", "ins"}
    INLINE |= {"mark", "q", "s", "small", "span", "strong", "sub", "sup", "time", "u", "wbr"}
    SKIPPED = {"footer", "head", "iframe", "nav", "noscript", "object", "script", "style", "svg"}
    SKIPPED |= {"template"}
    MENUS = {"footer", "navigation", "cookie", "cookies", "advertisement", "ads", "navbox"}
    HIDDEN = re.compile(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)", re.I)

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, bool]] = []
        self.lines: list[str] = [""]
        self.title = ""

    def skipped(self, tag: str, given: dict[str, str | None]) -> bool:
        if tag in self.SKIPPED or "hidden" in given:
            return True
        if self.HIDDEN.search(given.get("style") or ""):
            return True
        inside = {name for name, _ in self.stack}
        if tag == "header":  # The page's own, not the one of its article.
            return not inside & {"main", "article"}
        named = set(re.split(r"[\s_-]+", f"{given.get('id') or ''} {given.get('class') or ''}"))
        return tag not in {"html", "body", "main", "article"} and bool(named & self.MENUS)

    def write(self, text: str) -> None:
        if self.stack and self.stack[-1][1]:
            return
        self.lines[-1] = f"{self.lines[-1]} {text}" if self.lines[-1] else text

    def line(self) -> None:
        """A new line, or in a table's row or a list's item a new part of the same one: which
        show is sold out is said by its row."""
        if not self.lines[-1]:
            return
        if any(name in ("tr", "li") for name, _ in self.stack) and len(self.lines[-1]) < ROW:
            self.lines[-1] = self.lines[-1].removesuffix(" |") + " |"
        else:
            self.lines[-1] = self.lines[-1].removesuffix(" |")
            self.lines.append("")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        given = dict(attrs)
        above = bool(self.stack and self.stack[-1][1])
        off = "disabled" in given or given.get("aria-disabled") == "true"
        if tag not in self.INLINE:
            self.line()
        if tag == "input" and (given.get("type") or "").lower() in ("submit", "button"):
            if not above and given.get("value"):
                self.write(str(given["value"]) + (" (button, turned off)" if off else " (button)"))
                self.line()
        elif tag not in self.VOID:
            name = f"{tag}:off" if tag == "button" and off else tag
            self.stack.append((name, above or self.skipped(tag, given)))

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, -1, -1):
            name = self.stack[index][0]
            if name.removesuffix(":off") == tag:
                if tag == "button" and self.lines[-1] and not self.lines[-1].endswith("|"):
                    self.write("(button, turned off)" if name != tag else "(button)")
                del self.stack[index:]
                break
        if tag not in self.INLINE:
            self.line()

    def handle_data(self, data: str) -> None:
        words = " ".join(data.split())
        if not words:
            return
        if self.stack and self.stack[-1][0] == "title" and not self.title:
            self.title = words
        else:
            self.write(words)

    def text(self) -> str:
        lines = (line.removesuffix(" |") for line in self.lines if line)
        return "\n\n".join(re.sub(r" +([.,;:!?%)])", r"\1", line) for line in lines)


def on_page(html: str) -> tuple[str, str]:
    """The words of a page, and its title."""
    words = Words()
    words.feed(html)
    words.close()
    return words.text(), words.title


async def words_of(raw: RawPage) -> tuple[Page, list[str]]:
    """A page as text, and what it says about price and stock."""
    if raw.content_type.split(";", 1)[0].strip().lower() not in HTML:
        return await extract_async(raw), []
    html = await asyncio.to_thread(decode, raw)
    facts = await asyncio.to_thread(shop.facts, html)
    text, title = await asyncio.to_thread(on_page, html)
    if len(text) < 1500 and not facts and ASIDE.search(f"{title}\n{text}"):
        raise ValueError("blocked by the site")
    host = urlsplit(raw.url).hostname or ""
    try:
        page = await extract_async(raw)
    except ValueError as exc:
        if not facts and (len(text) < LEAST or "too little" not in str(exc)):
            raise
        name = title or (facts[0].rsplit(":", 1)[0] if facts else host)
        page = Page(raw.url, name, host, None, "")
    page.text = text or page.text
    return page, facts


def torn(page: Page, facts: list[str]) -> bool:
    """Whether the page has the words for both in stock and sold out, or its shop's own data
    says something else than its words do."""
    sold, buy = bool(SOLD.search(page.text)), bool(BUY.search(page.text))
    if not facts:
        return sold and buy
    there = any(re.search(r": (?:In stock|Few left)", fact) for fact in facts)
    gone = any(re.search(r": (?:Out of stock|Sold out)", fact) for fact in facts)
    return (there and sold) or (gone and buy and not sold)


async def read_page(url: str, draw: bool = False) -> tuple[Page, list[str], bool]:
    """A page, what it says about price and stock, and whether it took a browser to see it:
    with `draw` it's opened in one straight away."""
    sent: tuple[Page, list[str]] | None = None
    if not draw:
        try:
            sent = await words_of(await read_network(url))
            if not torn(*sent):
                return *sent, False
        except (ValueError, OSError, HTTPException) as exc:
            if FINAL.search(str(exc)):
                raise
    try:
        return *(await words_of(await render.drawn(url, SIGNS))), True
    except ValueError:
        if sent is None:
            raise
        return *sent, False
