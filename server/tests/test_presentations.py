"""Presentations made from answers (SPEC §F11): the slides an answer has, the deck they're put
into, and when a message asks for one. Invented words only."""

import io
import re
import time
import zipfile
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.errors import AppError
from app.files import blank_deck, house_deck
from app.files.slides import Deck
from app.office import intent, outline, pptx
from app.office.fitting import LEAST
from app.office.markdown import Run, plain
from tests.decks import made
from tests.test_chat import chat_app, finish  # noqa: F401
from tests.test_office import ask

App = tuple[FastAPI, httpx.AsyncClient, FastAPI]
WHEN = datetime(2026, 12, 26, 9, tzinfo=UTC)
TALK = """# Saving Water in the Garden
Grow more with less

## Measure first
- Leaks hide in old hoses
- Walk the beds after watering
Notes: Ask who has a rain barrel.

## Three ways to water
- Drip: slow, at the roots
- Soaker hose: along the rows
- By hand: for seedlings

## How a Saturday goes
1. **Meet:** At the gate, at nine.
2. **Share out:** Everyone takes a bed.
3. **Water:** Until ten.
4. **Write it down:** In the shed.

## What it costs
| Way | Cost | Saves |
|---|---:|---:|
| Drip | $240 | 40% |
| Soaker | $90 | 25% |

# Next steps

## By spring
- [x] Ask the town
- [ ] Buy timers

## Questions?
"""


def slides(data: bytes) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = Deck(data).model()["slides"]
    return found


def said(slide: dict[str, Any]) -> list[str]:
    """What's written on a slide, a line for each paragraph, without its number and footer."""
    return [
        "".join(run["text"] for run in paragraph["runs"])
        for shape in slide["shapes"]
        if not shape.get("fixed") and shape.get("placeholder") not in ("ftr", "sldNum")
        for paragraph in shape.get("paragraphs") or []
    ]


def part(data: bytes, name: str) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.read(name).decode()


def layouts(data: bytes) -> list[str]:
    """The layout of each slide, in order."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        order = re.findall(r'<p:sldId [^>]*r:id="(\w+)"', part(data, "ppt/presentation.xml"))
        rels = archive.read("ppt/_rels/presentation.xml.rels").decode()
        found = []
        for ident in order:
            entry = next(one for one in re.findall(r"<[^>]+>", rels) if f'Id="{ident}"' in one)
            [slide] = re.findall(r'Target="slides/(\w+\.xml)"', entry)
            own = archive.read(f"ppt/slides/_rels/{slide}.rels").decode()
            [layout] = re.findall(r"slideLayouts/(\w+\.xml)", own)
            [name] = re.findall(r'<p:cSld name="([^"]+)"', part(data, f"ppt/slideLayouts/{layout}"))
            found.append(name)
        return found


# The slides an answer has


def kinds(text: str) -> list[str]:
    return [page.kind for page in outline.pages(text, "A chat")]


def test_an_answer_is_read_as_slides() -> None:
    pages = outline.pages(TALK, "A chat")
    assert [(page.kind, plain(page.title)) for page in pages] == [
        ("title", "Saving Water in the Garden"),
        ("points", "Measure first"),
        ("cards", "Three ways to water"),
        ("steps", "How a Saturday goes"),
        ("table", "What it costs"),
        ("part", "Next steps"),
        ("points", "By spring"),
        ("part", "Questions?"),
    ]
    assert [plain(point.runs) for point in pages[0].points] == ["Grow more with less"]
    assert pages[1].notes == "Ask who has a rain barrel." and len(pages[1].points) == 2
    assert [(plain(side.title), plain(side.points[0].runs)) for side in pages[2].sides] == [
        ("Drip", "Slow, at the roots"),
        ("Soaker hose", "Along the rows"),
        ("By hand", "For seedlings"),
    ]
    assert [point.sign for point in pages[6].points] == ["done", "open"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # What a model says around the slides isn't one.
        (
            "Sure! Here it is:\n\n# Soil\nIn short\n\n## Worms\n- One\n\nLet me know!",
            "title points",
        ),
        ("# Slide 1: Title: Soil\nSubtitle: In short\n\n## Slide 2: Worms\n- One", "title points"),
        ("# Soil\n## In short\n## Worms\n- One", "title points"),  # A subtitle as a heading.
        ("# Soil\n\n### Worms\n- One\n### Roots\n- Two", "title points points"),
        ("# Soil\n# Worms\n- One\n# Roots\n- Two\n# Rain\n- Three", "title points points points"),
        ("# Soil\n\n---\n\n## Worms\n- One\n\n---\n\n## Roots\n- Two", "title points points"),
        ("# Soil\n## Two sides\n### For\n- Cheap\n### Against\n- Slow\n- Loud", "title sides"),
        # Four points that aren't all named, and sources, are a list.
        ("# Soil\n## Four\n- A: one\n- B: two\n- C: three\n- Fourth", "title points"),
        ("# Soil\n## Sources\n1. A: one\n2. B: two\n3. C: three", "title points"),
        # A long introduction is no subtitle.
        (f"# Soil\n\n{'Words go on. ' * 20}\n\n## Worms\n- One", "title points points"),
        ("# Soil\n## Path\n```flow\ntype: steps\n- Dig: deep\n- Sow: thin\n```", "title figure"),
        ("- Only\n- a list", "title points"),
    ],
)
def test_slides_are_found_however_they_are_written(text: str, expected: str) -> None:
    assert " ".join(kinds(text)) == expected
    first = outline.pages(text, "A chat")[0]
    assert plain(first.title) in ("Soil", "A chat")


def test_a_question_back_has_no_slides() -> None:
    assert not outline.written(
        "Which garden do you mean?\n\n- The one on Alder Street\n- The other"
    )
    assert outline.written("# Soil")


# The deck


def test_a_deck_is_made_of_its_design() -> None:
    data = pptx.build(TALK, "Saving Water in the Garden", WHEN)
    assert layouts(data) == [
        "Title Slide",
        "Key Points",
        "Three Cards",
        "Four Steps",
        "Title and Content",
        "Section Header",
        "Key Points",
        "Section Header",
    ]
    all_ = slides(data)
    assert said(all_[0]) == ["Saving Water in the Garden", "Grow more with less"]
    assert said(all_[3])[:3] == ["How a Saturday goes", "Meet", "At the gate, at nine."]
    # Nothing is left that says "Click to add text".
    assert said(all_[7]) == ["Questions?"]
    [grid] = [one for one in all_[4]["shapes"] if one["type"] == "table"]
    cells = [[cell["paragraphs"][0] for cell in row["cells"]] for row in grid["rows"]]
    assert [paragraph["runs"][0]["text"] for paragraph in cells[1]] == ["Drip", "$240", "40%"]
    # What the rows are about is on the left, and numbers are on the right.
    assert [paragraph["align"] for paragraph in cells[1]] == ["left", "right", "right"]
    assert all_[1]["notes"] == "Ask who has a rain barrel."
    # Its boxes are Wingdings', which the reader shows as signs any font has.
    paragraphs = [p for one in all_[6]["shapes"] for p in one.get("paragraphs") or []]
    assert [p["bullet"] for p in paragraphs if p.get("bullet")] == ["☑", "☐"]
    # The title and the number are on every slide but the first and the ones between parts.
    foot = [
        [
            "".join(run["text"] for run in p["runs"])
            for one in slide["shapes"]
            if one.get("placeholder") in ("ftr", "sldNum")
            for p in one["paragraphs"]
        ]
        for slide in all_
    ]
    assert foot[1] == ["Saving Water in the Garden", "2"] and foot[0] == foot[5] == []


def test_a_deck_opens_everywhere() -> None:
    """Every part that's spoken of is there, and has its type."""
    data = pptx.build(
        TALK + "\n## Path\n```flow\ntype: steps\n- Dig: deep\n- Sow: thin\n```", "", WHEN
    )
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = set(archive.namelist())
        types = archive.read("[Content_Types].xml").decode()
        for name in names:
            if name.endswith(".rels"):
                folder = name.replace("_rels/", "").rsplit("/", 1)[0] if "/" in name else ""
                rels = archive.read(name).decode()
                for target, mode in re.findall(r'Target="([^"]+)"( TargetMode="External")?', rels):
                    if mode or name == "_rels/.rels":
                        continue
                    path = target.lstrip("/") if target.startswith("/") else f"{folder}/{target}"
                    while "/../" in path:
                        path = re.sub(r"[^/]+/\.\./", "", path, count=1)
                    assert path in names, (name, target)
            elif name.endswith(".xml") and name != "[Content_Types].xml":
                assert f'PartName="/{name}"' in types, name
        idents = re.findall(r'<p:sldId id="(\d+)"', archive.read("ppt/presentation.xml").decode())
        assert len(idents) == len(set(idents)) == 9
        assert any(name.startswith("ppt/media/") and name.endswith(".png") for name in names)
    # The one it was begun with is gone.
    assert "Click to add" not in "".join(said(one)[0] for one in slides(data))


def test_the_same_answer_is_the_same_deck(monkeypatch: pytest.MonkeyPatch) -> None:
    """It's made again each time it's opened, and what's changed in it is changed in that one."""
    data = pptx.build(TALK, "", WHEN)
    later = time.localtime(time.time() + 90)
    monkeypatch.setattr(zipfile.time, "localtime", lambda *_: later)  # type: ignore[attr-defined]
    assert pptx.build(TALK, "", WHEN) == data


def test_what_does_not_fit_is_smaller_or_goes_on() -> None:
    words = "a point that says quite a lot about how the garden is run in its first year"
    some = "\n".join(f"- The {n}. is {words}, and who does what" for n in range(1, 10))
    many = "\n".join(f"- The {n}. is {words}, and who does what" for n in range(1, 26))
    data = pptx.build(f"# Soil\n## Some\n{some}\n## Many\n{many}", "", WHEN)
    all_ = slides(data)
    [scale] = re.findall(r'fontScale="(\d+)"', part(data, "ppt/slides/slide3.xml"))
    assert LEAST * 100_000 <= int(scale) < 100_000
    # Each of the slides that it goes on with has a few, none is left out.
    counts = [len(said(one)) - 1 for one in all_[2:]]
    assert sum(counts) == 25 and len(counts) > 1 and min(counts) >= 5
    assert {said(one)[0] for one in all_[2:]} == {"Many"}

    rows = "\n".join(f"| Bed {n} | {words} | Avery |" for n in range(1, 21))
    data = pptx.build(f"# Soil\n## Beds\n| Bed | What | Who |\n|---|---|---|\n{rows}", "", WHEN)
    tables = [one for slide in slides(data) for one in slide["shapes"] if one["type"] == "table"]
    assert len(tables) > 1
    firsts = [
        "".join(run["text"] for run in row["cells"][0]["paragraphs"][0]["runs"])
        for one in tables
        for row in one["rows"]
    ]
    assert firsts.count("Bed") == len(tables)  # Each has the header again.
    assert [one for one in firsts if one != "Bed"] == [f"Bed {n}" for n in range(1, 21)]


def test_words_keep_their_look_and_links() -> None:
    text = "# Soil\n## Worms\n- **Red** ones *live* [here](https://larch.example/a) `x` [1]\n- Two"
    data = pptx.build(text, "", WHEN)
    [first, _] = [
        p
        for one in slides(data)[1]["shapes"]
        for p in one.get("paragraphs") or []
        if p.get("bullet")
    ]
    looks = {run["text"].strip(): run for run in first["runs"]}
    assert looks["Red"]["b"] and looks["live"]["i"]
    assert looks["here"]["link"] == "https://larch.example/a"
    assert looks["1"]["va"] == "sup"  # Where it's from.
    assert "[1]" not in "".join(run["text"] for run in first["runs"])


def test_an_other_deck_can_be_its_design() -> None:
    """Of any deck its layouts are used, by PowerPoint's names for them or by what's on them, and
    none of its slides."""
    data = pptx.build(TALK, "Water", WHEN, design=blank_deck.deck("Any"))
    all_ = slides(data)
    assert len(all_) == 8 and said(all_[0])[0] == "Saving Water in the Garden"
    assert layouts(data)[:4] == ["Title Slide", *["Title and Content"] * 3]
    assert "Drip: slow, at the roots" in said(all_[2])
    with pytest.raises(AppError, match="no layout with a title"):
        pptx.build(TALK, "Water", WHEN, design=made("", ""))


def test_the_design_is_whole() -> None:
    data = blank_deck.deck("Any", house_deck.house("Any"), WHEN)
    names = Deck(data).model()["layouts"]
    assert {"Key Points", "Three Cards", "Four Steps", "Six Cards"} <= {
        one["name"] for one in names
    }
    # LibreOffice has a footer look as it should only where the layout has the same words.
    assert part(data, "ppt/slideLayouts/slideLayout2.xml").count("<a:t>Any</a:t>") == 1
    # A blank one stays in PowerPoint's plain design.
    assert "1F3864" not in part(blank_deck.deck("Any"), "ppt/theme/theme1.xml")


# When it's asked for

ASKED = """Make a presentation about saving water in the garden
create a short presentation for the board
Can you create a six-slide presentation on tool safety?
make a powerpoint
turn this into a presentation
turn my notes from Monday into a slide deck
Could you put this into a PowerPoint?
Do you have this as a PowerPoint?
I need slides for a talk on composting
Give me 5 slides on water saving
Create a deck with 8 slides on onboarding
Prepare a 10-slide deck explaining the new intake process
Export this as pptx
Create a training presentation from the meeting notes
Make this a presentation
Good. Now make the presentation.
Convert this Word document into a PowerPoint
Turn the attached spreadsheet into a presentation"""
NOT_ASKED = """How do I add a table in PowerPoint?
What makes a good presentation?
Help me prepare for a presentation
Make the presentation shorter
Fix the typo on slide 3
Add a slide about costs
Update my presentation with the new numbers
Shuffle a deck of cards
Give me a plan to build a deck in my backyard
Summarize this PowerPoint
Turn this PowerPoint into a Word document
Is PowerPoint better than Keynote?
Which slides mention the budget?
Write an email about the presentation"""


@pytest.mark.parametrize("text", ASKED.split("\n"))
def test_a_message_asks_for_slides(text: str) -> None:
    assert intent.wanted(text) == ["pptx"]


@pytest.mark.parametrize("text", NOT_ASKED.split("\n"))
def test_a_message_only_speaks_of_slides(text: str) -> None:
    assert "pptx" not in intent.wanted(text)


def test_a_file_that_is_there_is_not_asked_for() -> None:
    for text in ("Summarize the attached spreadsheet", "Make the Word document shorter"):
        assert intent.wanted(text) == [], text
    assert intent.wanted("Create the spreadsheet for the budget") == ["xlsx"]
    # Where there's a deck in the chat, slides are for that one.
    assert intent.wanted("Make three slides about it", deck=True) == []
    assert intent.wanted("Make another presentation about soil", deck=True) == ["pptx"]
    # What's pasted doesn't ask for anything, what's said before or after it does.
    pasted = "Drew: let's make a presentation for the town. " * 100
    assert intent.wanted(f"{'Summarize this. ' * 60}{pasted}{'Thank you all. ' * 60}") == []
    assert intent.wanted(f"Make a slide deck of this:\n{pasted}") == ["pptx"]


# In a chat


async def test_asking_for_a_presentation_makes_one(chat_app: App) -> None:  # noqa: F811
    app, client, runtime = chat_app
    started = await ask(client, f"#planner:{TALK}\nNow make a presentation of this.")
    run = await finish(app, started)
    assert run.message.files == ["pptx"]
    system = runtime.state.captures[-1]["messages"][0]["content"]
    assert system.endswith(intent.DECK_LINE)
    # The page is told before the first word, so that the slides come as they're written.
    order = [event.root.type for event in run.events]
    assert order.index("answer.files") < order.index("text.delta")
    [files] = [event.data for event in run.events if event.root.type == "answer.files"]
    assert files == {"files": ["pptx"]}
    assert run.message.document
    name = run.message.document.name
    assert re.fullmatch(r"Saving_Water_in_the_Garden_\d{4}-\d\d-\d\d", name)

    download = await client.get(f"/api/messages/{run.message.id}/download?format=pptx")
    assert download.status_code == 200 and download.headers["content-type"] == pptx.MIME
    assert f'"{name}.pptx"' in download.headers["content-disposition"]
    assert said(slides(download.content)[0])[0] == "Saving Water in the Garden"

    ref = f"answer:{run.message.id}:pptx"
    info = (await client.get("/api/files/info", params={"ref": ref})).json()
    assert (info["kind"], info["name"], info["editable"]) == ("slides", f"{name}.pptx", True)
    model = (await client.get("/api/files/model", params={"ref": ref})).json()
    assert model["kind"] == "slides" and len(model["slides"]) >= 8


async def test_a_question_back_is_no_presentation(chat_app: App) -> None:  # noqa: F811
    app, client, _ = chat_app
    started = await ask(client, "#planner:Which garden is it for?\nMake a presentation")
    run = await finish(app, started)
    assert run.message.files == [] and run.message.document is None


async def test_notes_made_into_slides_are_slides(chat_app: App) -> None:  # noqa: F811
    app, client, runtime = chat_app
    await finish(app, await ask(client, "Make a presentation from my meeting notes"))
    system = runtime.state.captures[-1]["messages"][0]["content"]
    assert system.endswith(intent.DECK_LINE) and "The user wants notes" not in system


async def test_a_presentation_changes_where_it_stands(chat_app: App) -> None:  # noqa: F811
    """What was written in the chat is changed as text, and the slides follow. Once the file was
    changed by hand, it's the file."""
    from app.db import messages
    from app.edits.reach import document

    app, client, _ = chat_app
    run = await finish(app, await ask(client, f"#planner:{TALK}\nMake a presentation of this."))
    store = app.state.store
    ref = f"answer:{run.message.id}:pptx"
    found = await document(store, await messages.message(store, run.message.id))
    assert found and found.ref.endswith(":md") and found.name.endswith(".pptx") and found.written
    opened = await app.state.files.open(found.ref)
    assert opened.called == found.name

    text = opened.data.decode().replace("# Saving Water in the Garden", "# Less Water")
    await app.state.files.store_edit(opened, text.encode())
    model = (await client.get("/api/files/model", params={"ref": ref})).json()
    title = next(
        one for one in model["slides"][0]["shapes"] if one.get("placeholder") == "ctrTitle"
    )
    assert title["paragraphs"][0]["runs"][0]["text"] == "Less Water"

    change = {"op": "set", "id": title["paragraphs"][0]["id"], "runs": [{"text": "Rain"}]}
    body = {"ref": ref, "version": model["version"], "ops": [change]}
    saved = await client.post("/api/files/edit", json=body)
    assert saved.status_code == 200, saved.text
    found = await document(store, await messages.message(store, run.message.id))
    assert found and (found.ref, found.kind) == (ref, "slides")


def test_the_line_says_what_the_reader_does() -> None:
    assert intent.prompt(["pptx"]) == "\n\n" + intent.DECK_LINE
    # Slides are written as such, whatever else is made from them.
    assert intent.prompt(["docx", "pptx"]) == "\n\n" + intent.DECK_LINE
    assert [plain([Run("a")])] == ["a"]
