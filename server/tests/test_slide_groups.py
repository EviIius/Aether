"""Groups on slides: where what's in one is seen, some things that become one, and a group that's
taken apart. Invented decks only (tests/decks.py)."""

import math
from typing import Any

import pytest

from app.errors import AppError
from app.files.slides import Deck
from tests.decks import beds, group, line, made, season, shape, solid, talk, ways
from tests.test_slide_things import (
    Op,
    Shape,
    after,
    effect,
    moving,
    numbers,
    own,
    part,
    place,
    put,
    runs,
    with_timing,
    words,
)

ONE = {"op": "group", "id": "+1", "slide": "0", "all": ["s0o3", "s0o4"], "box": [72, 108, 540, 72]}
PAIR = shape((0, 0, 2, 1), "One", kind="homePlate", name="One") + shape(
    (2.5, 1, 1.5, 1), "Two", name="Two"
).replace("<a:xfrm>", ways(30))
WHOLE = (0.0, 0.0, 4.0, 2.0)
HEADING = shape((0.6, 0.3, 8, 0.7), "Where", name="Heading")


def stands(one: Shape, around: dict[str, Any] | None = None) -> list[float]:
    """The middle of something as it's seen, how large it is and how far it's turned. The page turns
    all that's in a group about the middle of that."""
    x, y = one["x"] + one["w"] / 2, one["y"] + one["h"] / 2
    turn = one["rotate"]
    if around:
        angle = math.radians(around["rotate"])
        mx, my = around["x"] + around["w"] / 2, around["y"] + around["h"] / 2
        dx, dy = x - mx, y - my
        x = mx + dx * math.cos(angle) - dy * math.sin(angle)
        y = my + dx * math.sin(angle) + dy * math.cos(angle)
        turn += around["rotate"]
    return [round(one, 0) for one in (x, y, one["w"], one["h"], turn % 360)]


def slide(data: bytes, at: int = 0) -> dict[str, Any]:
    found: dict[str, Any] = Deck(data).model()["slides"][at]
    return found


# Where they are


def test_what_is_in_a_mirrored_group_is_mirrored_and_its_words_are_not() -> None:
    [one, two] = own(made(group((1, 1, 4, 2), PAIR, space=WHOLE, flip="h")))
    assert place(one) == [72 * 3, 72, 144, 72] and (one["rotate"], one["flip"]) == (0, "h")
    assert place(two) == [72, 72 * 2, 108, 72] and (two["rotate"], two["flip"]) == (330, "h")
    # The point of the arrow is on the other side now, and so is the room it has for words.
    [plain, _] = own(made(group((1, 1, 4, 2), PAIR, space=WHOLE)))
    left, top, right, bottom = plain["insets"]
    assert one["insets"] == [right, top, left, bottom] and right > left
    assert "upright" not in one and "upright" not in plain


def test_words_stand_on_their_heads_in_what_does() -> None:
    [one, two] = own(made(group((1, 1, 4, 2), PAIR, space=WHOLE, flip="v")))
    assert place(one) == [72, 72 * 2, 144, 72] and one["flip"] == "v"
    assert one["upright"] == two["upright"] == 180
    # Turned by half and mirrored, they're the right way up again.
    both = shape((1, 1, 2, 1), "Up", kind="homePlate").replace("<a:xfrm>", ways(180, "v"))
    [up] = own(made(both))
    assert (up["rotate"] + up["upright"]) % 360 == 0


def test_a_group_in_a_group_is_turned_and_mirrored_with_it() -> None:
    inner = group((0.5, 0.5, 4, 2), PAIR, space=WHOLE, turn=90, ident=61)
    at, space = (1.0, 1.0, 6.0, 3.0), (0.0, 0.0, 6.0, 3.0)
    [one, two] = own(made(group(at, inner, space=space)))
    # The middle of it is 2.5 and 1.5 from the corner of the other, and 3.5 and 2.5 on the slide.
    assert stands(one) == [(3.5 + 0.5) * 72, (2.5 - 1) * 72, 144, 72, 90]
    assert stands(two) == [(3.5 - 0.5) * 72, (2.5 + 1.25) * 72, 108, 72, 120]
    [one, _] = own(made(group(at, inner, space=space, flip="h")))
    assert stands(one) == [(4.5 - 0.5) * 72, (2.5 - 1) * 72, 144, 72, 270]


def test_what_lies_on_its_side_gets_higher_as_its_group_gets_wider() -> None:
    side = shape((1, 0.5, 2, 1), "Side").replace("<a:xfrm>", ways(90))
    [one] = own(made(group((0, 0, 8, 2), side, space=WHOLE)))
    assert stands(one) == [4 * 72, 72, 144, 144, 90]


def test_a_shape_is_filled_as_its_group_is() -> None:
    asks = "<a:grpFill/>"
    pair = shape((0, 0, 1, 1), look=asks, name="A") + shape((3, 0, 1, 1), look=solid("accent2"))
    whole = group((1, 1, 4, 2), pair, space=WHOLE, look=solid("accent6"))
    assert [one["fill"] for one in own(made(whole))] == ["#70AD47", "#ED7D31"]
    inner = group((0, 0, 4, 2), pair, space=WHOLE, look=asks, ident=61)
    data = made(group((1, 1, 4, 2), inner, space=WHOLE, look=solid("accent4")))
    assert [one["fill"] for one in own(data)] == ["#FFC000", "#ED7D31"]
    # And still is once it's in none.
    out = after(data, {"op": "ungroup", "id": "s0o2"}, {"op": "ungroup", "id": "s0o2.2"})
    assert [one["fill"] for one in own(out)] == ["#FFC000", "#ED7D31"] and asks not in part(out)


# One together


def test_some_things_are_one_and_lie_where_the_page_says() -> None:
    before = own(beds())
    ids = numbers(part(beds()))
    asked = {**ONE, "all": ["s0o3", "s0o4", "s0o5"]}
    out = after(beds(), asked)
    now = own(out)
    fresh = now[-3:]
    assert len({one["thing"] for one in fresh}) == 1 and len(now) == len(before)
    assert [place(one) for one in fresh] == [place(one) for one in before[1:4]]
    [said] = [one for one in slide(out)["things"] if one["id"] == fresh[0]["thing"]]
    assert said["parts"] and place(said["box"]) == ONE["box"]
    # What's in it is numbered as it was, so that the line goes on holding on to both.
    assert ids.items() <= numbers(part(out)).items()
    assert part(out).count("<a:stCxn") == part(out).count("<a:endCxn") == 1
    # New ones come over all others, unless something is said of that.
    others = ["s0o6", "s0o7", "s0o8", "s0o9"]
    order = {"op": "order_things", "slide": "0", "all": ["s0o2", "+1", *others]}
    assert [one["thing"] for one in own(after(beds(), asked, order))][:4] == ["s0o2"] + 3 * ["s0o3"]


def test_a_new_group_is_turned_and_has_new_things_and_groups_in_it() -> None:
    box = {"op": "add_thing", "id": "+2", "slide": "0", "box": [600, 400, 100, 40]}
    write = {"op": "insert", "into": "+2", "id": "n1", "like": "+2", "runs": runs("Here")}
    outer = {**ONE, "id": "+3", "all": ["+1", "+2", "s0o7"], "box": [72, 108, 628, 332], "turn": 30}
    out = after(beds(), box, write, ONE, outer)
    fresh = own(out)[-5:]
    assert len({one["thing"] for one in fresh}) == 1
    assert [words(one)[:1] for one in fresh[:3]] == [["Sort the seeds"], ["Sow in trays"], ["Here"]]
    [said] = [one for one in slide(out)["things"] if one["id"] == fresh[0]["thing"]]
    assert said["box"]["rotate"] == 30 and place(said["box"]) == outer["box"]


def test_what_moves_by_itself_is_still_once_it_is_in_a_group() -> None:
    data = made(shape((1, 1, 1, 1), "A", name="A") + shape((3, 1, 1, 1), "B", name="B") + HEADING)
    ident = numbers(part(data))
    both = with_timing(data, moving(effect(ident["A"], 11), effect(ident["Heading"], 21)))
    out = after(both, {**ONE, "all": ["s0o2", "s0o3"], "box": [72, 72, 216, 72]})
    assert f'spid="{ident["A"]}"' not in part(out) and f'spid="{ident["Heading"]}"' in part(out)


# Apart


@pytest.mark.parametrize("turn", [0, 25, 90, 200])
@pytest.mark.parametrize("flip", ["", "h", "v", "hv"])
def test_what_comes_out_of_a_group_is_where_it_was_seen(turn: int, flip: str) -> None:
    inner = group((0.5, 0.5, 4, 2), PAIR, space=WHOLE, turn=40, flip="h", ident=61)
    other = shape((4.6, 0.2, 1, 1), "Three", name="Three")
    at, space = (2.0, 2.0, 9.0, 3.0), (0.0, 0.0, 6.0, 3.0)
    data = made(HEADING + group(at, inner, other, space=space, turn=turn, flip=flip) + PAIR)
    # A group isn't seen as wide as it is once it's stretched and what's in it isn't upright.
    [said] = slide(data)["things"]
    before = [stands(one, said["box"]) for one in own(data)[1:4]]
    out = after(data, {"op": "ungroup", "id": "s0o3"})
    now, about = own(out), slide(out)["things"]
    assert [one["thing"] for one in now] == ["s0o2", "s0o3", "s0o3", "s0o4", "s0o5", "s0o6"]
    assert [stands(one, about[0]["box"]) for one in now[1:3]] == before[:2]
    assert stands(now[3]) == before[2]
    # And once more.
    out = after(data, {"op": "ungroup", "id": "s0o3"}, {"op": "ungroup", "id": "s0o3.2"})
    assert [stands(one) for one in own(out)[1:4]] == before
    assert slide(out)["things"] == [] and "grpSp>" not in part(out)


def test_what_came_out_goes_its_own_way() -> None:
    data = made(HEADING + group((1, 1, 4, 2), PAIR, space=WHOLE, turn=90))
    out = after(
        data,
        {"op": "ungroup", "id": "s0o3"},
        put("s0o3.2", [10, 20, 144, 72], turn=0),
        {"op": "set", "id": "s0p2", "runs": runs("Beans", "s0p2:0")},
        {"op": "order_things", "slide": "0", "all": ["s0o3.3", "s0o2", "s0o3.2"]},
    )
    two, heading, one = own(out)
    assert [words(each) for each in (two, heading, one)] == [["Beans"], ["Where"], ["One"]]
    assert place(one) == [10, 20, 144, 72] and one["rotate"] == 0 and two["rotate"] == 120
    # Some of it may be gone, and with that what's said of it elsewhere.
    ident = numbers(part(data))
    timed = with_timing(data, moving(effect(ident["Two"], 11)))
    left = after(timed, {"op": "ungroup", "id": "s0o3", "gone": ["s0o3.3"]})
    assert [words(each) for each in own(left)] == [["Where"], ["One"]] and "timing" not in part(
        left
    )


def test_there_can_be_another_like_something_in_a_group() -> None:
    inner = group((0.5, 0.5, 4, 2), PAIR, space=WHOLE, turn=40, ident=61)
    data = made(group((1, 1, 9, 3), inner, space=(0, 0, 6, 3), turn=20))
    [said] = slide(data)["things"]
    before = [stands(one, said["box"]) for one in own(data)]
    like = {"op": "add_thing", "id": "+1", "slide": "0", "like": "s0o2.2.3"}
    write = {"op": "insert", "into": "+1:s0p1", "id": "n1", "like": "s0p1", "runs": runs("Beans")}
    apart = {"op": "ungroup", "id": "s0o2"}
    again = {**apart, "id": "s0o2.2"}
    tries: list[list[Op]] = [[like, write], [apart, like, write], [apart, again, like, write]]
    for ops in tries:
        fresh = own(after(data, *ops))[-1]
        assert words(fresh) == ["Beans"] and stands(fresh) == before[1]


def test_a_line_to_a_copy_of_a_group_holds_on_to_the_same_of_it() -> None:
    pots = shape((0, 0, 2, 2), name="A") + shape((4, 0, 2, 2), name="B")
    ident = numbers(part(made(pots)))
    pair = shape((8, 1, 1, 1), "End", name="End")
    end = int(numbers(part(made(pair)))["End"])
    data = made(group((1, 1, 3, 1), pots) + pair + line((4, 1.5, 4, 0), int(ident["B"]), end))
    names = [("+1", "s0o2"), ("+2", "s0o3"), ("+3", "s0o4")]
    copies: list[Op] = [
        {"op": "add_thing", "id": name, "slide": "0", "like": like} for name, like in names
    ]
    copies[2]["holds"] = {"start": "+1", "end": "+2"}
    out = after(data, *copies)
    *_, one = own(out)
    assert (one["start"], one["end"]) == ("s0o5", "s0o6")
    # It's the second pot, there, too.
    fresh = after(out, {"op": "ungroup", "id": "s0o5"})
    assert own(fresh)[-1]["start"] == "s0o6"


# How it will look


def test_the_page_is_told_what_came_out() -> None:
    pots = shape((0, 0, 2, 2), name="A") + shape((4, 0, 2, 2), name="B")
    ident = int(numbers(part(made(pots)))["B"])
    inner = group((0, 0, 6, 2), pots, space=(0, 0, 6, 2), ident=61)
    data = made(
        HEADING
        + group((1, 1, 6, 4), inner, shape((0, 3, 1, 1), "Low"), space=(0, 0, 6, 4))
        + line((4, 1.5, 4, 0), ident)
    )
    found = Deck(data).looks(
        [put("s0o3", [0, 0, 432, 288], turn=90), {"op": "ungroup", "id": "s0o3"}]
    )
    assert "s0o3" not in found
    assert [one["id"] for one in found["parts"]] == ["s0o3.2", "s0o3.3"]
    assert found["parts"][0]["parts"] and found["parts"][0]["box"]["rotate"] == 90
    assert found["held"] == [{"id": "s0o4", "start": "s0o3.2"}]
    assert [len(found[name]) for name in ("s0o3.2", "s0o3.3")] == [2, 1]
    # As it's in the file once that's saved.
    out = after(data, put("s0o3", [0, 0, 432, 288], turn=90), {"op": "ungroup", "id": "s0o3"})
    assert stands(found["s0o3.3"][0]) == stands(own(out)[3])
    # And of a copy, on another slide, too.
    like = {"op": "add_thing", "id": "+1", "slide": "0", "like": "s0o3"}
    found = Deck(data).looks([like, {"op": "ungroup", "id": "+1"}])
    assert [one["id"] for one in found["parts"]] == ["+1.2", "+1.3"] and found["held"] == []


# What can't be


@pytest.mark.parametrize(
    ("data", "ops"),
    [
        (season(), [{**ONE, "all": ["s0o2", "s0o3"]}]),  # A table.
        (talk(), [{**ONE, "all": ["s0o2", "s0o4"]}]),  # What the layout has a place for.
        (beds(), [{**ONE, "all": ["s0o3", "s1o2"]}]),
        (beds(), [{**ONE, "all": ["s0o3", "s0o3"]}]),
        (beds(), [{**ONE, "all": ["s0o3", "s0o12"]}]),
        (beds(), [{**ONE, "all": []}]),
        (beds(), [{**ONE, "slide": "1"}]),
        (beds(), [{**ONE, "id": "s0o3"}]),
        (beds(), [{**ONE, "box": [0, 0, 1]}]),
        (beds(), [{**ONE, "box": [0, 0, -1, 1]}]),
        (beds(), [ONE, ONE]),
        (beds(), [ONE, {**ONE, "id": "+2", "all": ["s0o3", "s0o6"]}]),
        (beds(), [{"op": "ungroup", "id": "s0o3"}]),
        (beds(), [{"op": "ungroup", "id": "s0o12"}]),
        (beds(), [{"op": "ungroup", "id": "s0o7", "gone": ["s0o3.9"]}]),
        (beds(), [{"op": "add_thing", "id": "+1", "slide": "0", "like": "s0o7.0"}]),
        (beds(), [{"op": "add_thing", "id": "+1", "slide": "0", "like": "s0o3.2"}]),
        (beds(), [{"op": "add_thing", "id": "+1", "slide": "0", "like": "s0o7.x"}]),
    ],
)
def test_everything_is_checked(data: bytes, ops: list[Op]) -> None:
    with pytest.raises(AppError) as told:
        after(data, *ops)
    assert told.value.status in (409, 422)
