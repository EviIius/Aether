"""Decks that were drawn by hand, as scripts and AI assistants make them: how they look is read from
their slides (SPEC §F11). Invented decks only."""

import re
from typing import Any

import pytest

from app.errors import AppError
from app.files import blank_deck, deck_design, drawn_deck
from app.files.blank_deck import theme
from app.files.colours import apart, contrast, light, mixed, strong
from app.files.slides import Deck
from app.office import pptx
from tests.decks import drawn, made, para, photo, shape, solid, table
from tests.decks import said as run
from tests.test_presentations import TALK, WHEN, layouts, part, said, slides
from tests.test_slide_listing import archive, changed, named

Box = tuple[float, float, float, float]
BLUE, ORANGE, INK, PALE, WHITE = "0B3C5D", "D96C2C", "2B2B2B", "EEF3F7", "FFFFFF"
WIDE, HIGH = 13.333, 7.5


def box(
    at: Box, words: str, size: int, tone: str = INK, bold: bool = False, side: str = "l"
) -> str:
    """A text box, with what each line of it looks like said there."""
    look = solid(tone) + '<a:latin typeface="Verdana"/>'
    lines = (
        para(run(one, f' sz="{size}00" b="{int(bold)}"', look), props=f'<a:pPr algn="{side}"/>')
        for one in words.split("\n")
    )
    return shape(at, text="".join(lines), look="<a:noFill/>", name=f"Text {words[:12]}")


def ground(at: Box, tone: str) -> str:
    return shape(at, look=solid(tone), name=f"Ground {at}")


def compost(count: str = "{n} / 6") -> bytes:
    """Six slides, each with a band, a title on it, a line, a number and words at its foot."""

    def page(n: int, title: str, *some: str) -> str:
        return (
            ground((0, 0, WIDE, 1), BLUE)
            + box((0.5, 0.18, 11.5, 0.65), title, 26, WHITE, bold=True)
            + ground((0, 1, WIDE, 0.06), ORANGE)
            + box((11.8, 7.05, 1.2, 0.3), count.format(n=n), 10, "888888", side="r")
            + box((0.5, 7.05, 6, 0.3), "Internal use only", 10, "888888")
            + "".join(some)
        )

    cards = "".join(
        ground((0.6 + 3.1 * n, 1.6, 2.9, 2.6), PALE)
        + box((0.75 + 3.1 * n, 1.8, 2.6, 0.9), figure, 32, BLUE, bold=True, side="ctr")
        + box((0.75 + 3.1 * n, 2.8, 2.6, 1.2), words, 13, side="ctr")
        for n, (figure, words) in enumerate((("9.4 t", "Scraps kept"), ("$2,150", "Saved")))
    )
    head = {(0, n): solid(BLUE) for n in range(3)}
    costs = [["What", "2025", "2026"], ["Bins", "$1,200", "$600"]]
    return made(
        ground((0, 0, WIDE, HIGH), BLUE)
        + ground((0.8, 4.3, 2.2, 0.08), ORANGE)
        + box((0.8, 2.4, 11.5, 1.7), "Compost: Year Two", 44, WHITE, bold=True)
        + box((0.8, 4.6, 11, 0.6), "Results and the plan", 20, "D5E3EE")
        + box((0.8, 6.6, 6, 0.4), "Prepared by Avery, December 2025", 12, "D5E3EE"),
        page(2, "Where we are", box((0.6, 1.4, 12, 4), "41 bins in use\nTwo pickups a week", 18)),
        page(3, "What it brought", cards),
        page(4, "Costs", table(costs, at=(0.6, 1.5), wide=4, looks=head)),
        page(5, "What we ask", box((0.6, 1.4, 12, 3), "A second heap\nOne more pickup", 18)),
        ground((0, 0, WIDE, HIGH), BLUE) + box((0.8, 3, 11.5, 1.2), "Thank you", 40, WHITE, True),
        usual=True,
    )


def seat(slide: dict[str, Any], kind: str) -> dict[str, Any]:
    found: dict[str, Any] = next(
        one for one in slide["shapes"] if one.get("placeholder") == kind and not one.get("fixed")
    )
    return found


def look(shape_: dict[str, Any]) -> tuple[Any, ...]:
    """The size, the font and the color of a place's first words."""
    first = shape_["paragraphs"][0]
    told = {**first, **(first["runs"][0] if first["runs"] else {})}
    return told["size"], told["font"], told["color"]


def grounds(slide: dict[str, Any]) -> dict[tuple[int, ...], str]:
    """What's drawn behind a slide: where, and in which color."""
    return {
        tuple(round(one[key]) for key in ("x", "y", "w", "h")): one["fill"]
        for one in slide["shapes"]
        if one.get("fixed") and one.get("fill")
    }


def test_a_deck_says_by_its_slides_how_it_looks() -> None:
    kept = deck_design.taken(compost())
    assert list(named(kept))[:6] == [
        *("Title Slide", "Title and Content", "Section Header", "Two Content"),
        *("Title Only", "Blank"),
    ]
    assert not [name for name, xml in archive(kept).items() if re.search("Avery|bins|Costs", xml)]
    colours = part(kept, "ppt/theme/theme1.xml")
    for name, tone in {"accent1": BLUE, "accent2": ORANGE, "lt2": PALE, "dk1": INK}.items():
        assert f'<a:{name}><a:srgbClr val="{tone}"/>' in colours

    data = pptx.build(TALK, "Water", WHEN, kept)
    first, points, cards, steps, costs, part_ = slides(data)[:6]
    assert layouts(data)[:3] == ["Title Slide", "Key Points", "Three Cards"]
    # The first one: what it stood on, its line, and the place and look of its words.
    assert grounds(first) == {(0, 0, 960, 540): f"#{BLUE}", (58, 310, 158, 6): f"#{ORANGE}"}
    assert look(seat(first, "ctrTitle")) == (44, "Verdana", "#FFFFFF")
    under = seat(first, "subTitle")
    assert look(under) == (20, "Verdana", "#D5E3EE") and abs(under["y"] - 335) < 2
    # All others: the band, the title on it, the line, and what's at the foot.
    for slide in (points, cards, steps, costs):
        assert {(0, 0, 960, 72): f"#{BLUE}", (0, 72, 960, 4): f"#{ORANGE}"}.items() <= grounds(
            slide
        ).items()
        title = seat(slide, "title")
        assert look(title) == (26, "Verdana", "#FFFFFF")
        assert title["y"] + title["h"] < 72
    assert 'sz="2600" b="1"' in part(kept, "ppt/slideMasters/slideMaster1.xml")
    foot = [
        "".join(one["text"] for one in seat(costs, kind)["paragraphs"][0]["runs"])
        for kind in ("ftr", "sldNum")
    ]
    assert foot == ["Internal use only", "5"]
    # Cards are as pale as its own, and begin where its words did.
    [left, *_] = sorted(at for at, tone in grounds(cards).items() if tone == f"#{PALE}")
    assert left[0] == 43 and 90 < left[1] < 125
    header = next(one for one in costs["shapes"] if one["type"] == "table")["rows"][0]["cells"][0]
    assert header["fill"] == f"#{BLUE}"
    # Its last slide shows what one between parts is like.
    assert layouts(data)[5] == "Section Header" and grounds(part_) == {(0, 0, 960, 540): f"#{BLUE}"}


@pytest.mark.parametrize(
    ("count", "before"),
    [("{n} / 6", ""), ("Page {n} of 6", "Page "), ("0{n}", ""), ("Avery", None)],
)
def test_slides_are_counted_as_they_were(count: str, before: str | None) -> None:
    data = pptx.build(TALK, "Water", WHEN, deck_design.taken(compost(count)))
    numbers = [one for one in slides(data)[2]["shapes"] if one.get("placeholder") == "sldNum"]
    if before is None:  # A name isn't a number.
        assert not numbers
        return
    assert "".join(one["text"] for one in numbers[0]["paragraphs"][0]["runs"]) == f"{before}3"


def test_a_first_slide_that_is_not_counted_isnt() -> None:
    late = Deck(compost("{n}"))
    ops = [
        {"op": "set", "id": one["paragraphs"][0]["id"], "runs": [{"text": str(at)}]}
        for at, page in enumerate(late.model()["slides"])
        for one in page["shapes"]
        if at and one.get("paragraphs") and said({"shapes": [one]}) == [str(at + 1)]
    ]
    kept = deck_design.taken(late.apply(ops))
    assert 'firstSlideNum="0"' in part(kept, "ppt/presentation.xml")
    data = pptx.build(TALK, "Water", WHEN, kept)
    assert seat(slides(data)[2], "sldNum")["paragraphs"][0]["runs"][0]["text"] == "2"


def test_titles_can_have_a_side_of_their_own() -> None:
    def page(title: str, more: str, *some: str) -> str:
        return (
            ground((0, 0, 4, HIGH), "2E4A3F")
            + box((0.5, 2.4, 3.1, 1.6), title, 30, WHITE, bold=True)
            + box((0.5, 4.2, 3.1, 1.6), more, 13, "CFE0D6")
            + "".join(some)
        )

    data = made(
        ground((0, 0, WIDE, HIGH), "2E4A3F")
        + box((1, 2.6, 11.3, 1.4), "A Garden for Alder Street", 48, WHITE, True, "ctr"),
        page("Why here", "The lot is empty.", box((4.6, 1.2, 8, 4.5), "Sun\nWater", 20)),
        page("Who", "Names so far.", box((4.6, 1.2, 8, 4.5), "Avery\nBlake", 20)),
        page("When", "In spring.", box((4.6, 1.2, 8, 4.5), "March\nApril", 20)),
        usual=True,
    )
    cards = slides(pptx.build(TALK, "Water", WHEN, deck_design.taken(data)))[2]
    title = seat(cards, "title")
    assert title["x"] + title["w"] <= 4 * 72 and look(title)[0] == 30
    names = [one for one in cards["shapes"] if one.get("placeholder") == "body"]
    assert min(one["x"] for one in names) > 4 * 72
    assert max(one["x"] + one["w"] for one in names) < 960
    # The first slide's title stays in the middle.
    first = slides(pptx.build(TALK, "Water", WHEN, deck_design.taken(data)))[0]
    one = seat(first, "ctrTitle")
    assert abs(one["x"] + one["w"] / 2 - 480) < 3 and one["paragraphs"][0]["align"] == "center"


def test_a_logo_stays_and_a_photo_of_something_doesnt() -> None:
    def page(title: str, words: str, *some: str) -> str:
        return (
            photo((11.9, 0.3, 0.9, 0.9), "rId31", "Logo")
            + box((0.7, 0.4, 10.5, 0.8), title, 24, "B3202A", bold=True)
            + box((0.7, 1.7, 6, 3), words, 18)
            + "".join(some)
        )

    data = made(
        page("Winter Tree Care", "For all of us"),
        page("Cold", "Bark splits", photo((7.3, 1.7, 5.4, 4.2), "rId32", "A tree")),
        page("Jobs", "Wrap and mulch"),
        page("Costs", "Three dollars each"),
        more=[
            ("image", "media/image1.png", drawn((90, 90))),
            ("image", "media/image2.png", drawn((300, 200), "#aa0000")),
        ],
        usual=True,
    )
    kept = deck_design.taken(data)
    pictures = [name for name in archive(kept) if name.startswith("ppt/media/")]
    assert len(pictures) == 1 and named(kept)["Title Slide"]
    all_ = slides(pptx.build(TALK, "Water", WHEN, kept))
    for slide in all_[:4]:  # The first one is like all others here, and so it is again.
        [logo] = [one for one in slide["shapes"] if one["type"] == "picture"]
        assert logo["fixed"] and round(logo["x"]) == 857
    assert look(seat(all_[0], "ctrTitle")) == look(seat(all_[1], "title"))
    title = seat(all_[1], "title")
    assert title["x"] + title["w"] < 857


def test_cards_that_all_slides_have_are_no_part_of_it() -> None:
    """A white sheet on gray is: it's under the titles. What stands on the cards is said there."""

    def page(title: str, *names: str) -> str:
        cards = "".join(
            ground((1 + 3.9 * n, 1.9, 3.6, 3.6), "E3F6EC")
            + box((1.2 + 3.9 * n, 2.1, 3.2, 0.5), name, 18, "047857", bold=True)
            + box((1.2 + 3.9 * n, 2.7, 3.2, 2), "The same words on each", 13)
            for n, name in enumerate(names)
        )
        sheet = ground((0, 0, WIDE, HIGH), "E9ECEF") + ground((0.4, 0.4, 12.53, 6.7), WHITE)
        return sheet + box((0.9, 0.7, 11.5, 0.7), title, 28, bold=True) + cards

    data = made(
        page("Seeds", "Beans", "Kale", "Peas"),
        page("Costs", "Soil", "Water", "Tools"),
        page("Next", "Trellis", "Swap", "Picnic"),
        page("Thanks", "Avery", "Blake", "Casey"),
        usual=True,
    )
    points, cards = slides(pptx.build(TALK, "Water", WHEN, deck_design.taken(data)))[1:3]
    sheet = {(0, 0, 960, 540): "#E9ECEF", (29, 29, 902, 482): "#FFFFFF"}
    # But for the one card that its layout has for a few points, there's only the sheet.
    assert {at: tone for at, tone in grounds(points).items() if tone != "#E3F6EC"} == sheet
    assert list(grounds(cards).values()).count("#E3F6EC") == 3
    assert "The same words" not in "".join(archive(deck_design.taken(data)).values())


def test_titles_may_be_in_the_places_of_a_plain_design() -> None:
    """A script fills PowerPoint's own title and says there how it looks; the rest is its own."""

    def swap(accent: str) -> bytes:
        colours = blank_deck.COLOURS | {"accent1": accent}
        look_ = blank_deck.Design(theme("Any", colours), blank_deck.layouts(), blank_deck.master)
        data = blank_deck.deck("Seeds", look_)
        only = named(data)["Title Only"]
        ops: list[dict[str, Any]] = [{"op": "set", "id": "s0p0", "runs": [{"text": "Seed swap"}]}]
        for n, title_ in enumerate(("What to bring", "Who comes", "When"), 1):
            ops += [
                {"op": "new_slide", "id": f"+{n}", "layout": only},
                {"op": "set", "id": f"s+{n}p0", "runs": [{"text": title_}]},
            ]
        data = Deck(data).apply(ops)
        inside = f'{solid("2F6B3A")}<a:latin typeface="Georgia"/></a:rPr>'
        for n in range(1, 5):
            was = '<a:rPr lang="en-US" dirty="0" />'
            now = f'<a:rPr lang="en-US" sz="3000" dirty="0">{inside}'
            data = changed(data, f"ppt/slides/slide{n}.xml", (was, now))
        return data

    plain = swap("4472C4")
    assert drawn_deck.drawn(Deck(plain))
    title = seat(slides(pptx.build(TALK, "Water", WHEN, deck_design.taken(plain)))[4], "title")
    assert look(title) == (30, "Georgia", "#2F6B3A")
    # In a design of somebody's own they are as that has them.
    assert not drawn_deck.drawn(Deck(swap("2F7D4F")))


def test_slides_with_nothing_in_common_are_no_design() -> None:
    some = made(
        box((1, 1, 5, 1), "Beds", 20),
        box((3, 5, 5, 1), "Water", 20),
        box((6, 3, 5, 1), "Harvest", 20),
        box((1, 6, 5, 1), "Winter", 20),
        usual=True,
    )
    assert drawn_deck.drawn(Deck(some)) and drawn_deck.redrawn(Deck(some)) is None
    with pytest.raises(AppError, match="no layout with a title"):
        deck_design.taken(some)


def test_colors_are_told_apart_as_eyes_do() -> None:
    assert light("#000000") == 0 and light("#FFFFFF") == pytest.approx(1)
    assert contrast("#000000", "#FFFFFF") == pytest.approx(21) and contrast("", "#FFFFFF") == 1
    assert mixed("#000000", "#FFFFFF", 0.5) == "#808080"
    assert strong("#0B3C5D", "#FFFFFF") and not strong("#888888", "#FFFFFF")
    assert not strong("#EEF3F7", "#FFFFFF")
    assert apart("#0B3C5D", "#D96C2C") and not apart("#0B3C5D", "#0C3D60")
