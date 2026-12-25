"""What a slide does by itself: what comes in and goes, moves, and plays. PowerPoint takes a slide
for damaged that moves something which isn't there, so what's taken off a slide is taken out of
there, too."""

from __future__ import annotations

from collections.abc import Iterator
from xml.etree import ElementTree as ET

from .drawing import local
from .slide_model import p

LISTS = ("tnLst", "childTnLst", "subTnLst")
BEGINS = ("stCondLst", "endCondLst", "prevCondLst", "nextCondLst")


def forget(root: ET.Element, gone: set[str]) -> None:
    """Without what's about some shapes of a slide, by their numbers."""
    timing = root.find(p("timing"))
    if timing is None or not about(timing) & gone:
        return
    for listing in listed(timing):
        thin(listing, gone)
    builds = timing.find(p("bldLst"))
    for one in list(builds if builds is not None else ()):
        if one.get("spid") in gone and builds is not None:
            builds.remove(one)
    if builds is not None and not len(builds):
        timing.remove(builds)
    # What's left of all it did is the slide itself, or something still names what's gone.
    if about(timing) & gone or not any(about(one) or sounds(one) for one in listed(timing)):
        root.remove(timing)


def about(node: ET.Element) -> set[str]:
    """The shapes that something is about."""
    return {one.get("spid") or "" for one in node.iter() if one.get("spid")}


def sounds(node: ET.Element) -> bool:
    return any(local(one) in ("sndTgt", "audio") for one in node.iter())


def listed(node: ET.Element) -> Iterator[ET.Element]:
    """The lists of what's done, one after the other, that something holds."""
    for one in node:
        if local(one) in LISTS:
            yield one
        elif local(one) not in BEGINS:
            yield from listed(one)


def thin(listing: ET.Element, gone: set[str]) -> None:
    for step in list(listing):
        shapes = about(step)
        if not shapes & gone:
            continue
        # What waits for a click on something that's gone would wait for ever.
        waits = {name for one in conditions(step) for name in about(one)}
        if shapes <= gone or waits & gone:
            listing.remove(step)
            continue
        for inner in list(listed(step)):
            thin(inner, gone)
        if any(not len(inner) for inner in listed(step)):
            listing.remove(step)


def conditions(node: ET.Element) -> Iterator[ET.Element]:
    """When something begins and ends, not what's in it."""
    for one in node:
        if local(one) in BEGINS:
            yield one
        elif local(one) not in LISTS:
            yield from conditions(one)
