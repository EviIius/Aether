"""The design of presentations that come from a chat: the house style of the notes and Word
documents (office/docx.py) on slides. Navy titles with a short blue bar under them, a navy title
slide, parts on pale blue, cards for what's compared or named, and tables with a navy header.

Its cards and steps are for any other deck, too, in that one's colours (deck_design.py)."""

# ruff: noqa: E501 - XML parts read better whole.
from __future__ import annotations

import re
from dataclasses import dataclass
from xml.sax.saxutils import escape

from .blank_deck import (
    NS,
    Box,
    Design,
    boxes,
    footers,
    group,
    mapping,
    nine,
    own,
    placeholder,
    prompt,
    sized,
    theme,
)

NAVY, BLUE, PALE = "1F3864", "2E75B6", "EAF1F8"
COLOURS = {
    **{"dk2": NAVY, "lt2": PALE, "accent1": NAVY, "accent2": BLUE, "accent3": "548235"},
    **{"accent4": "BF9000", "accent5": "7030A0", "accent6": "C00000"},
    **{"hlink": BLUE, "folHlink": "7030A0"},
}
WIDE, HIGH = 12192000, 6858000
SIDE = 640080  # 0.7 inches: letters, cards and tables all begin there.
ROOM = WIDE - 2 * SIDE
FLUSH = 'vert="horz" lIns="0" tIns="45720" rIns="0" bIns="45720" rtlCol="0"'
INK = '<a:solidFill><a:schemeClr val="tx1"><a:lumMod val="85000"/><a:lumOff val="15000"/></a:schemeClr></a:solidFill>'
QUIET = '<a:solidFill><a:schemeClr val="tx1"><a:lumMod val="65000"/><a:lumOff val="35000"/></a:schemeClr></a:solidFill>'
TITLE: Box = (SIDE, 393192, ROOM, 850392)
TOP, TALL = 1581912, 4572000  # Where what's on a slide begins, and how much room there is for it.
BODY: Box = (SIDE, TOP, ROOM, TALL)
GAP = 228600  # Between two cards, or two sides.
INSET = 182880  # Between a card's edge and its words.
HEADED = 457200  # The name of a card.
STYLE = "{3F2B8C61-7D4E-4A95-B0C2-9E51D6A7F384}"  # Its own table style.


def colour(name: str, change: str = "") -> str:
    return f'<a:solidFill><a:schemeClr val="{name}">{change}</a:schemeClr></a:solidFill>'


def drawn(
    ident: int,
    box: Box,
    fill: str,
    kind: str = "rect",
    guides: str = "",
    number: tuple[int, int] | None = None,
) -> str:
    """A shape of the design itself. `number`: what stands in it, and how large."""
    x, y, w, h = box
    said = '<a:endParaRPr lang="en-US"/>'
    if number:
        look = f'<a:rPr lang="en-US" sz="{number[1]}00" b="1">{colour("bg1")}</a:rPr>'
        said = f'<a:pPr algn="ctr"/><a:r>{look}<a:t>{number[0]}</a:t></a:r>'
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{ident}" name="Design {ident}"/><p:cNvSpPr/>'
        '<p:nvPr userDrawn="1"/></p:nvSpPr><p:spPr>'
        f'<a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>'
        f'<a:prstGeom prst="{kind}"><a:avLst>{guides}</a:avLst></a:prstGeom>{fill}'
        '<a:ln><a:noFill/></a:ln></p:spPr><p:txBody><a:bodyPr lIns="0" rIns="0" rtlCol="0" '
        f'anchor="ctr"/><a:lstStyle/><a:p>{said}</a:p></p:txBody></p:sp>'
    )


def bar(ident: int, x: int, y: int, wide: int = 731520, change: str = "") -> str:
    return drawn(ident, (x, y, wide, 45720), colour("accent2", change))


def ground(name: str) -> str:
    return f"<p:bg><p:bgPr>{colour(name)}<a:effectLst/></p:bgPr></p:bg>"


def layout(kind: str, name: str, *shapes: str, back: str = "") -> str:
    """`back`: a ground of its own, without what the master draws."""
    alone = ' showMasterSp="0"' if back else ""
    return (
        f'<p:sldLayout {NS}{f' type="{kind}"' if kind else ""} preserve="1"'
        f'{"" if kind else ' userDrawn="1"'}{alone}><p:cSld name="{name}">'
        f"{ground(back) if back else ''}<p:spTree>{group()}"
        + "".join(shapes)
        + footers(40, (10, 11, 12))
        + "</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>"
    )


def look(size: int, fill: str) -> str:
    """How a title is written where it isn't as the master has it."""
    return (
        f'<a:lstStyle><a:lvl1pPr algn="l"><a:defRPr sz="{size}00" b="1">{fill}</a:defRPr>'
        "</a:lvl1pPr></a:lstStyle>"
    )


LIGHTER = '<a:lumMod val="60000"/><a:lumOff val="40000"/>'


@dataclass(frozen=True)
class Frame:
    """Where a layout has its cards and steps: `area` is all there is under the title. `each`: how
    wide a slide is, for one of 13.33 inches. `share`: how large its letters are, for those here.
    The colours are the theme's."""

    area: Box = BODY
    each: float = 1
    card: str = colour("bg2")
    name: str = colour("accent2")
    number: str = colour("tx2")
    line: str = colour("accent2", LIGHTER)
    share: float = 1

    def by(self, size: int) -> int:
        return round(size * self.each)

    def sizes(self, said: str) -> str:
        """Of letters. On a narrower slide they aren't as much smaller as all else."""
        share = self.share * (1 + self.each) / 2
        return " ".join(str(max(9, round(int(size) * share))) for size in said.split())

    def across(self, count: int) -> list[tuple[int, int]]:
        """Where so many beside each other begin, and how wide they are."""
        x, _, room, _ = self.area
        gap = self.by(GAP)
        wide = (room - (count - 1) * gap) // count
        return [(x + at * (wide + gap), wide) for at in range(count)]

    def ground(self, ident: int, box: Box) -> str:
        """A card."""
        corner = f'<a:gd name="adj" fmla="val {round(9_600_000_000 * self.each / min(box[2:]))}"/>'
        return drawn(ident, box, self.card, "roundRect", corner)


Special = tuple[str, str]  # What's drawn behind, and the places for words.


def cards(frame: Frame, rows: int, count: int, sizes: str) -> Special:
    """Cards, each with a name and some words. The words are in places of the slide, and the cards
    are the layout's."""
    _, top, _, high = frame.area
    gap, inset, headed, edge = (frame.by(one) for one in (GAP, INSET, HEADED, 91440))
    # A single row needn't go down all the way: there's little on each.
    tall = min(frame.by(3200400), high) if rows == 1 else (high - (rows - 1) * gap) // rows
    grounds, places = "", ""
    for at in range(rows * count):
        x, wide = frame.across(count)[at % count]
        y = top + (at // count) * (tall + gap)
        grounds += frame.ground(20 + at, (x, y, wide, tall))
        inside, low = x + inset, y + edge + headed
        places += naming(
            *(frame, at, (inside, y + edge, wide - 2 * inset, headed)),
            *((inside, low, wide - 2 * inset, y + tall - edge - low), sizes),
        )
    return grounds, places


def naming(frame: Frame, at: int, name: Box, text: Box, sizes: str) -> str:
    """The places for a name and for what's said of it. `sizes`: of the name's letters first."""
    size, others = frame.sizes(sizes).split(" ", 1)
    heading = own(f"{size} {frame.sizes('18 16 14')}", colour=frame.name, bold=True)
    seats = [f'type="body" sz="quarter" idx="{number + 2 * at}"' for number in (13, 14)]
    called = "Text Placeholder"
    return placeholder(
        3 + 2 * at, called, seats[0], name, LOW, heading, prompt("Click to add name")
    ) + placeholder(
        *(4 + 2 * at, called, seats[1], text, "<a:bodyPr><a:normAutofit/></a:bodyPr>"),
        *(own(others, colour=INK), prompt("Click to add text")),
    )


def steps(frame: Frame, count: int, sizes: str) -> Special:
    """What follows one after the other: a number, a name and some words for each, and a line from
    each number to the next."""
    _, y, _, high = frame.area
    wheel, headed, gap = (frame.by(one) for one in (ROUND, HEADED, GAP))
    top = y + min(frame.by(594360), max(0, high - frame.by(3200400)) // 2)
    low = top + wheel + frame.by(45720)
    numbers, places = "", ""
    for at, (x, wide) in enumerate(frame.across(count)):
        said = (at + 1, int(frame.sizes("22")))
        numbers += drawn(30 + at, (x, top, wheel, wheel), frame.number, "ellipse", "", said)
        if at + 1 < count:
            start, thick = x + wheel + gap // 2, 19050
            line = (start, top + (wheel - thick) // 2, wide - wheel, thick)
            numbers += drawn(20 + at, line, frame.line)
        inside = wide - frame.by(91440)
        text = (x, low + headed, inside, y + high - low - headed)
        places += naming(frame, at, (x, low, inside, headed), text, sizes)
    return numbers, places


ROUND = 640080  # How wide the ground of a number is.


def few(frame: Frame) -> Special:
    """A few points: larger, on a card, in the middle of that."""
    x, y, wide, high = frame.area
    tall, inset = min(frame.by(FEW), high), frame.by(INSET)
    left = frame.by(342900)
    levels = "".join(
        f"<a:lvl{n}pPr{f' marL="{left}" indent="-{left}"' if n == 1 else ''}><a:spcBef>"
        f'<a:spcPts val="{2000 if n == 1 else 700}"/></a:spcBef><a:defRPr sz="{size}00">{INK}'
        f"</a:defRPr></a:lvl{n}pPr>"
        for n, size in enumerate(nine(frame.sizes("26 20 18 16")), 1)
    )
    return frame.ground(20, (x, y, wide, tall)), placeholder(
        *(3, "Text Placeholder", 'type="body" idx="13"'),
        (x + 2 * inset, y + inset, wide - 4 * inset, tall - 2 * inset),
        '<a:bodyPr anchor="ctr"><a:normAutofit/></a:bodyPr>',
        f"<a:lstStyle>{levels}</a:lstStyle>",
        prompt("Click to add text", "Second level"),
    )


def specials(frame: Frame) -> dict[str, Special]:
    """The layouts that PowerPoint has none like, by their names (office/pptx.py picks them)."""
    return {
        "Key Points": few(frame),
        "Three Cards": cards(frame, 1, 3, "24 22 20 18 16"),
        "Four Cards": cards(frame, 2, 2, "22 20 18 16 14"),
        "Six Cards": cards(frame, 2, 3, "20 18 16 14 12"),
        "Three Steps": steps(frame, 3, "24 22 20 18 16"),
        "Four Steps": steps(frame, 4, "24 20 18 16 14"),
        "Five Steps": steps(frame, 5, "20 18 16 14 12"),
    }


FEW = 3749040  # How high that card is.
LOW = '<a:bodyPr anchor="b"><a:normAutofit/></a:bodyPr>'


def layouts() -> list[str]:
    words = prompt(
        "Click to add text", "Second level", "Third level", "Fourth level", "Fifth level"
    )
    asked = prompt("Click to add title")
    title = placeholder(2, "Title", 'type="title"', paragraphs=asked)

    def text(n: int, seat: str, box: Box, style: str, body: str = "<a:bodyPr/>") -> str:
        return placeholder(
            n, "Text Placeholder", seat, box, body, style, prompt("Click to add text")
        )

    def content(n: int, seat: str, box: Box | None, style: str = "<a:lstStyle/>") -> str:
        return placeholder(n, "Content Placeholder", seat, box, style=style, paragraphs=words)

    def captioned(box: Box) -> str:
        return placeholder(2, "Title", 'type="title"', box, LOW, look(28, colour("tx2")), asked)

    white = colour("bg1")
    faint = colour("bg1", '<a:alpha val="6000"/>')
    inside, wide = 1097280, 9235440
    band = drawn(22, (0, 0, 228600, HIGH), colour("accent2"))
    frame = Frame()
    (left, half), (right, _) = frame.across(2)
    grounds = "".join(
        frame.ground(20 + n, (x, TOP, half, TALL)) for n, x in enumerate((left, right))
    )
    room = half - 2 * INSET
    low = TOP + 91440 + HEADED
    caption: Box = (SIDE, 457200, 3840480, 1600200)
    under: Box = (SIDE, 2148840, 3840480, 3840480)
    beside: Box = (4937760, 640080, WIDE - SIDE - 4937760, 5394960)
    small = own("16 14 12 11", colour=INK)
    return [
        layout(
            *("title", "Title Slide"),
            drawn(20, (7680960, 2834640, 6217920, 6217920), faint, "ellipse"),
            drawn(21, (9966960, -1828800, 4206240, 4206240), faint, "ellipse"),
            band,
            placeholder(
                *(2, "Title", 'type="ctrTitle"', (inside, 1737360, wide, 2011680), LOW),
                *(look(48, white), asked),
            ),
            bar(23, inside, 3913632, 914400, LIGHTER),
            placeholder(
                *(3, "Subtitle", 'type="subTitle" idx="1"', (inside, 4114800, wide, 1097280)),
                *("<a:bodyPr/>", own("22 20 18 16", "l", colour("bg2"))),
                prompt("Click to add subtitle"),
            ),
            back="tx2",
        ),
        layout("obj", "Title and Content", title, content(3, 'idx="1"', None)),
        layout(
            *("secHead", "Section Header"),
            band,
            placeholder(
                *(2, "Title", 'type="title"', (inside, 2011680, wide, 1645920), LOW),
                *(look(40, colour("tx2")), asked),
            ),
            bar(23, inside, 3822192, 914400),
            text(
                *(3, 'type="body" idx="1"', (inside, 4023360, wide, 1280160)),
                own("20 18 16 14", colour=QUIET),
            ),
            back="bg2",
        ),
        layout(
            *("twoObj", "Two Content"),
            title,
            content(3, 'sz="half" idx="1"', (left, TOP, half, TALL)),
            content(4, 'sz="half" idx="2"', (right, TOP, half, TALL)),
        ),
        layout(
            *("twoTxTwoObj", "Comparison"),
            grounds,
            title,
            *(
                place
                for at, x in enumerate((left, right))
                for place in (
                    text(
                        *(3 + 2 * at, f'type="body" sz="quarter" idx="{1 + 2 * at}"'),
                        (x + INSET, TOP + 91440, room, HEADED),
                        *(own("22 18 16 14", colour=colour("accent2"), bold=True), LOW),
                    ),
                    content(
                        *(4 + 2 * at, f'sz="half" idx="{2 + 2 * at}"'),
                        (x + INSET, low, room, TALL - HEADED - 2 * 91440),
                        sized("20 18 16 14"),
                    ),
                )
            ),
        ),
        *(
            layout("", name, behind, title, places)
            for name, (behind, places) in specials(frame).items()
        ),
        layout("titleOnly", "Title Only", title),
        layout("blank", "Blank", back="bg1"),
        layout(
            *("objTx", "Content with Caption"),
            captioned(caption),
            content(3, 'idx="1"', beside, sized("22 20 18 16")),
            text(4, 'type="body" sz="half" idx="2"', under, small),
            back="bg1",
        ),
        layout(
            *("picTx", "Picture with Caption"),
            captioned(caption),
            placeholder(
                *(3, "Picture Placeholder", 'type="pic" idx="1"', beside, "<a:bodyPr/>"),
                *(own("22 20 18 16"), prompt("Click to add picture")),
            ),
            text(4, 'type="body" sz="half" idx="2"', under, small),
            back="bg1",
        ),
    ]


def level(n: int, size: int) -> str:
    """A point in one of the nine levels: its sign is blue."""
    left = 285750 + 342900 * (n - 1)
    return (
        f'<a:lvl{n}pPr marL="{left}" indent="-285750" algn="l" defTabSz="914400" rtl="0" '
        'eaLnBrk="1" latinLnBrk="0" hangingPunct="1"><a:lnSpc><a:spcPct val="95000"/></a:lnSpc>'
        f'<a:spcBef><a:spcPts val="{1400 if n == 1 else 600}"/></a:spcBef>'
        '<a:buClr><a:schemeClr val="accent2"/></a:buClr>'
        '<a:buFont typeface="Arial" panose="020B0604020202020204"/><a:buChar char="&#8226;"/>'
        f'<a:defRPr sz="{size}" kern="1200">{INK}<a:latin typeface="+mn-lt"/>'
        f'<a:ea typeface="+mn-ea"/><a:cs typeface="+mn-cs"/></a:defRPr></a:lvl{n}pPr>'
    )


def master(count: int) -> str:
    listed = "".join(
        f'<p:sldLayoutId id="{2147483649 + n}" r:id="rId{n + 1}"/>' for n in range(count)
    )
    fits = "<a:normAutofit/></a:bodyPr>"
    points = "".join(level(n, int(size) * 100) for n, size in enumerate(nine("24 20 18 16"), 1))
    heading = (
        '<a:lvl1pPr algn="l" defTabSz="914400" rtl="0" eaLnBrk="1" latinLnBrk="0" '
        'hangingPunct="1"><a:lnSpc><a:spcPct val="90000"/></a:lnSpc><a:spcBef>'
        '<a:spcPct val="0"/></a:spcBef><a:buNone/>'
        f'<a:defRPr sz="3000" b="1" kern="1200">{colour("tx2")}<a:latin typeface="+mj-lt"/>'
        '<a:ea typeface="+mj-ea"/><a:cs typeface="+mj-cs"/></a:defRPr></a:lvl1pPr>'
    )
    return (
        f'<p:sldMaster {NS}><p:cSld><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/>'
        f"</p:bgRef></p:bg><p:spTree>{group()}"
        + placeholder(
            *(2, "Title Placeholder", 'type="title"', TITLE),
            f'<a:bodyPr {FLUSH} anchor="b">{fits}',
            paragraphs=prompt("Click to edit Master title style"),
        )
        + bar(20, SIDE, 1289304)
        + placeholder(
            *(3, "Text Placeholder", 'type="body" idx="1"', BODY, f"<a:bodyPr {FLUSH}>{fits}"),
            paragraphs=prompt(
                "Click to edit Master text styles",
                *(f"{one} level" for one in ("Second", "Third", "Fourth", "Fifth")),
            ),
        )
        + footers(4, (2, 3, 4), PLACES, 10)
        + f"</p:spTree></p:cSld>{mapping()}<p:sldLayoutIdLst>{listed}</p:sldLayoutIdLst>"
        f"<p:txStyles><p:titleStyle>{heading}</p:titleStyle>"
        f"<p:bodyStyle>{points}</p:bodyStyle><p:otherStyle>{boxes()}</p:otherStyle>"
        "</p:txStyles></p:sldMaster>"
    )


# Where the date, the footer and the number are: where from, how wide, and to which side.
PLACES = ((8138160, 2560320, "r"), (SIDE - 91440, 7315200, "l"), (10728960, 914400, "r"))


def table_style(frame: Frame) -> str:
    """Tables with a dark header, thin lines between their rows and every other one pale."""

    def edge(name: str, wide: int, fill: str) -> str:
        return f'<a:{name}><a:ln w="{wide}" cmpd="sng">{fill}</a:ln></a:{name}>'

    quiet = colour("tx1", '<a:lumMod val="25000"/><a:lumOff val="75000"/>')
    none = "".join(
        f"<a:{name}><a:ln><a:noFill/></a:ln></a:{name}>" for name in ("left", "right", "insideV")
    )
    sides = none.split("<a:insideV>")
    dark = frame.number
    whole = (
        '<a:wholeTbl><a:tcTxStyle><a:fontRef idx="minor"><a:prstClr val="black"/></a:fontRef>'
        '<a:schemeClr val="tx1"/></a:tcTxStyle><a:tcStyle><a:tcBdr>'
        + sides[0]
        + edge("top", 6350, quiet)
        + edge("bottom", 12700, dark)
        + edge("insideH", 6350, quiet)
        + f"<a:insideV>{sides[1]}"
        + "</a:tcBdr><a:fill><a:noFill/></a:fill></a:tcStyle></a:wholeTbl>"
    )
    pale = f"<a:tcStyle><a:tcBdr/><a:fill>{frame.card}</a:fill></a:tcStyle>"
    strong = '<a:tcTxStyle b="on"><a:fontRef idx="minor"><a:prstClr val="black"/></a:fontRef>'
    return (
        f'<a:tblStyle styleId="{STYLE}" styleName="Aether House">{whole}'
        f"<a:band2H>{pale}</a:band2H>"
        f'<a:lastRow>{strong}<a:schemeClr val="tx1"/></a:tcTxStyle><a:tcStyle><a:tcBdr>'
        f"{edge('top', 12700, dark)}</a:tcBdr></a:tcStyle></a:lastRow>"
        f'<a:firstRow>{strong}<a:schemeClr val="bg1"/></a:tcTxStyle><a:tcStyle><a:tcBdr/>'
        f"<a:fill>{dark}</a:fill></a:tcStyle></a:firstRow></a:tblStyle>"
    )


def house(words: str = "") -> Design:
    """`words`: what the foot of every slide says, as after "Apply to All" in PowerPoint."""
    return Design(
        theme("Aether House", COLOURS, "Calibri"),
        [footed(one, words) for one in layouts()],
        lambda count: footed(master(count), words),
        table_style(Frame()),
        STYLE,
    )


def footed(part: str, words: str) -> str:
    """A layout or the master with these words in its footer. LibreOffice has a slide's footer look
    as it should only where the layout has the same one."""
    run = f'<a:r><a:rPr lang="en-US" dirty="0"/><a:t>{escape(words)}</a:t></a:r>' if words else ""
    return re.sub(r'type="ftr".*?<a:p>', lambda found: found[0] + run, part, count=1, flags=re.S)
