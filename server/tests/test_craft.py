"""The full editors (SPEC §F28): what's asked for, what's let in, and what's kept."""

import gzip
import hashlib
import importlib.util
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fontTools.ttLib import TTFont

from app.craft.apps import PINNED, Craft, pinned
from app.craft.fonts import Fonts
from app.craft.installed import Installed, asked
from app.craft.kept import lost
from app.craft.page import sealed
from app.files.blank import BUILDERS
from app.files.ooxml import Package
from tests.editor import PROGRAM, put_in
from tests.letters import font, put_fonts
from tests.test_chat import chat_app as chat_app
from tests.test_files import attach, png

Client = tuple[FastAPI, httpx.AsyncClient, FastAPI]
CHART = (
    '<w:p><w:r><w:drawing><c:chart xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/'
    'chart" r:id="rId9" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/'
    'relationships"/></w:drawing></w:r></w:p>'
)


def document(*said: str, more: str = "", face: str = "") -> bytes:
    """A Word file with these paragraphs."""
    package = Package(BUILDERS["word"][0]("Plan"))
    name = "word/document.xml"
    look = f'<w:rPr><w:rFonts w:ascii="{face}" w:hAnsi="{face}"/></w:rPr>' if face else ""
    words = "".join(f"<w:p><w:r>{look}<w:t>{one}</w:t></w:r></w:p>" for one in said)
    text = package.read(name).decode().replace("<w:body>", f"<w:body>{words}{more}", 1)
    package.put(name, text.encode())
    return package.save()


@pytest.fixture
def home(tmp_path: Path) -> Path:
    put_in(tmp_path / "craft")
    return tmp_path / "craft"


def app_of(text: str, name: str) -> Any:
    return next(app for app in json.loads(text) if app["id"] == name)


# What's asked for


def test_every_editor_is_pinned_to_the_files_that_were_tried() -> None:
    said = json.loads(PINNED.read_text())
    assert said["from"].startswith("https://github.com/storytold/")
    for app in pinned().values():
        for part in (app.web, app.tool):
            assert re.fullmatch(r"[0-9a-f]{64}", part.sha256) and part.bytes > 1_000_000
            assert app.version in part.file
        assert app.fonts in ("", "files", "add", "own")
        assert all(ending.startswith(".") for ending in app.opens)
    opens = [ending for app in pinned().values() for ending in app.opens]
    assert len(opens) == len(set(opens))
    # A spreadsheet program reads 00123 as 123: such files stay with Aether's own table.
    assert ".csv" not in opens


async def test_which_editors_there_are_and_what_they_need(chat_app: Client, home: Path) -> None:  # noqa: F811
    app, client, _ = chat_app
    app.state.craft = Craft(home / "nothing")
    assert (await client.get("/api/craft")).json() == []
    app.state.craft = Craft(home)
    (word,) = (await client.get("/api/craft")).json()
    assert (word["id"], word["opens"], word["itself"]) == ("wordcraft", [".docx"], True)
    assert word["page"] == f"/craft/wordcraft/{word['version']}/"
    # Without the twins of Office's fonts it starts all the same, and takes the Mac's.
    assert word["fonts"] == [] and word["fonts_as"] == "files"
    (program,) = word["large"]
    assert program["path"] == "editor-0123456789abcdef_bg.wasm" and program["packed"]
    got = await client.get(program["address"])
    assert len(got.content) == program["bytes"] and gzip.decompress(got.content) == PROGRAM
    assert "immutable" in got.headers["cache-control"]
    # Anybody else who asks for it gets it unpacked, by the browser.
    plain = await client.get(program["address"].split("?")[0])
    assert plain.headers["content-encoding"] == "gzip" and plain.content == PROGRAM
    assert plain.headers["content-type"] == "application/wasm"


# What's let in


async def test_an_editor_is_sealed_off_from_aether(chat_app: Client, home: Path) -> None:  # noqa: F811
    app, client, _ = chat_app
    app.state.craft = Craft(home)
    (word,) = (await client.get("/api/craft")).json()
    page = await client.get(word["page"])
    rules = page.headers["content-security-policy"]
    here = f"localhost{word['page']}"
    for rule in (
        "default-src 'none'",
        f"connect-src {here};",
        "form-action 'none'",
        "frame-ancestors 'self'",
        "sandbox allow-scripts",
    ):
        assert rule in rules
    # Not with an origin of its own, and not with scripts from elsewhere.
    assert "allow-same-origin" not in rules and "unsafe-inline'" not in rules.split("style-src")[0]
    assert "x-frame-options" not in page.headers
    assert 'data-host="page"' in page.text and "/craft/frame.js" in page.text
    # The large file comes from the page around it, and isn't fetched a second time.
    assert 'as="fetch"' not in page.text
    (home / "secrets.txt").write_text("Not for an editor.")
    for path in ("..%2f..%2f..%2fsecrets.txt", "app%2f..%2f..%2f..%2f..%2fsecrets.txt", "no.js"):
        assert (await client.get(word["page"] + path)).status_code == 404
    other = "/craft/wordcraft/0.0.1/"
    assert (await client.get(other)).status_code == 404
    assert (await client.get(word["page"].replace("wordcraft", "deckcraft"))).status_code == 404
    script = await client.get(f"{word['page']}editor-0123456789abcdef.js")
    assert script.headers["access-control-allow-origin"] == "*"
    # Everything else here stays as closed as it was.
    data = await client.get("/api/craft")
    assert "access-control-allow-origin" not in data.headers
    assert data.headers["x-frame-options"] == "DENY"


def test_a_page_that_isnt_as_it_was_isnt_shown() -> None:
    with pytest.raises(ValueError, match="isn't as it was"):
        sealed(pinned()["wordcraft"], "<html><body>Something else</body></html>", "localhost")


# What's kept


def test_what_an_editor_leaves_out_is_counted() -> None:
    before = document("The beds are ready.", "Ask Avery.", more=CHART + CHART)
    assert lost("word", before, before) == []
    after = document("The beds are ready.", "Ask Avery.")
    assert lost("word", before, after) == ["2 charts"]
    # Words that are cut in other places are the same words.
    package = Package(after)
    text = package.read("word/document.xml").decode()
    package.put(
        "word/document.xml",
        text.replace("The beds", "The be</w:t></w:r><w:r><w:t>ds").encode(),
    )
    assert lost("word", after, package.save()) == []
    said = lost("word", document("One two three four five six seven eight nine."), document("One"))
    assert said == ["8 words"]
    assert lost("text", b"a", b"b") == []


def test_what_a_workbook_and_a_deck_lose() -> None:
    name = "xl/worksheets/sheet1.xml"
    sheet = Package(BUILDERS["sheet"][0]("Budget"))
    plain = sheet.read(name).decode()
    cell = '<row r="1"><c r="A1"><f>1+1</f><v>2</v></c></row>'
    with_it = re.sub(r"<sheetData\s*/>|<sheetData>", f"<sheetData>{cell}", plain, count=1)
    if "</sheetData>" not in with_it:
        with_it = with_it.replace(cell, cell + "</sheetData>")
    sheet.put(name, with_it.encode())
    before = sheet.save()
    assert lost("sheet", before, BUILDERS["sheet"][0]("Budget")) == ["1 formula"]
    deck = BUILDERS["slides"][0]("Beds")
    moved = Package(deck)
    slide = "ppt/slides/slide1.xml"
    text = moved.read(slide).decode().replace("</p:sld>", "<p:transition spd='slow'/></p:sld>")
    moved.put(slide, text.encode())
    assert lost("slides", moved.save(), deck) == ["1 slide's transition"]


async def test_a_file_goes_to_an_editor_and_comes_back(chat_app: Client, home: Path) -> None:  # noqa: F811
    _, client, _ = chat_app
    made = await client.post(
        "/api/docs/upload", files={"file": ("Plan.docx", document("As it was.", more=CHART))}
    )
    ref = made.json()["ref"]
    got = await client.get("/api/files/content", params={"ref": ref})
    version = got.headers["etag"].strip('W/"')
    one = {"ref": ref, "version": version}
    # Saved right after it was opened, it says what would be missing. Nothing is kept of that.
    trial = await client.post("/api/craft/trial", params=one, content=document("As it was."))
    assert trial.json() == {"lost": ["1 chart"]}
    again = await client.get("/api/files/content", params={"ref": ref})
    assert again.content == got.content
    saved = await client.put(
        "/api/craft/file", params={**one, "first": True}, content=document("Changed.")
    )
    assert saved.status_code == 200, saved.text
    now = saved.json()["version"]
    assert now != version and saved.json()["owned"] is True
    # What it was is under Earlier versions, and a second save right after it isn't one.
    await client.put(
        "/api/craft/file",
        params={"ref": ref, "version": now, "first": False},
        content=document("Changed again."),
    )
    ident = ref.split(":")[1]
    versions = (await client.get(f"/api/docs/{ident}/versions")).json()
    assert [one["version"] for one in versions] == [version]
    # Somebody else changed it meanwhile.
    late = await client.put("/api/craft/file", params=one, content=document("Late."))
    assert (late.status_code, late.json()["error"]["code"]) == (409, "file_changed")
    # And only what it is goes into it.
    info = (await client.get("/api/files/info", params={"ref": ref})).json()
    wrong = await client.put(
        "/api/craft/file", params={"ref": ref, "version": info["version"]}, content=png()
    )
    assert wrong.status_code == 422


async def test_a_chats_file_keeps_its_original(chat_app: Client) -> None:  # noqa: F811
    _, client, _ = chat_app
    first = document("From a chat.")
    ref = await attach(client, "Plan.docx", first)
    info = (await client.get("/api/files/info", params={"ref": ref})).json()
    saved = await client.put(
        "/api/craft/file",
        params={"ref": ref, "version": info["version"], "first": True},
        content=document("Changed."),
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["edited"] is True and saved.json()["owned"] is False
    await client.delete("/api/files/edits", params={"ref": ref})
    back = await client.get("/api/files/content", params={"ref": ref})
    assert back.content == first


# Fonts


def test_the_macs_fonts_are_found_as_word_names_them(tmp_path: Path) -> None:
    put_fonts(tmp_path)
    here = Installed([tmp_path, tmp_path / "missing"])
    found = {one.name: one for one in here.all()}
    # A hidden one isn't among them, and one that can't be read is passed over.
    assert list(found) == ["Larch Sans", "Larch Sans Light"]
    assert found["Larch Sans Light"].family == "Larch Sans"
    assert [file.path.name for file in found["Larch Sans"].files] == [
        "Larch Sans.ttf",
        "Larch Sans Bold.ttf",
    ]
    assert here.file("../../etc/passwd") is None
    # One that's put in later is there the next time.
    (tmp_path / "Alder.ttf").write_bytes(font("Alder"))
    assert [one.name for one in here.all()][0] == "Alder"


async def test_a_document_gets_the_fonts_it_names(chat_app: Client, tmp_path: Path) -> None:  # noqa: F811
    app, client, _ = chat_app
    put_fonts(tmp_path / "letters")
    app.state.installed = Installed([tmp_path / "letters"])
    ref = await attach(client, "Plan.docx", document("Ready.", face="Larch Sans Light"))
    names = (await client.get("/api/craft/asked", params={"ref": ref})).json()
    assert "Larch Sans Light" in names
    fonts = {one["name"]: one for one in (await client.get("/api/craft/installed")).json()}
    (file,) = fonts["Larch Sans Light"]["files"]
    got = await client.get(f"/api/craft/installed/{file['id']}")
    assert got.content == (tmp_path / "letters/More/Larch Sans Light.ttf").read_bytes()
    # Other pages can't have them: they're the Mac's.
    assert "access-control-allow-origin" not in got.headers
    assert (await client.get("/api/craft/installed/nothing")).status_code == 404


def test_a_deck_names_its_designs_fonts_too() -> None:
    package = Package(BUILDERS["slides"][0]("Beds"))
    name = "ppt/slides/slide1.xml"
    text = package.read(name).decode()
    run = '<a:latin typeface="Larch Sans"/><a:latin typeface="+mn-lt"/>'
    package.put(name, text.replace("</p:cSld>", f"<!-- -->{run}</p:cSld>").encode())
    names = asked("slides", package.save())
    assert "Larch Sans" in names and not any(name.startswith("+") for name in names)
    assert asked("pdf", b"%PDF") == []


def whole_fonts(home: Path) -> Fonts:
    fonts = Fonts(Craft(home))
    for one in json.loads(PINNED.read_text())["fonts"]["files"]:
        path = fonts.folder / one["file"]
        path.parent.mkdir(parents=True, exist_ok=True)
        family, style = path.stem.split("-") if path.suffix == ".ttf" else ("", "")
        spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", family)
        styled = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", style)
        path.write_bytes(font(spaced, styled) if family else b"The license")
    (fonts.folder / ".whole").touch()
    return fonts


def test_the_twins_of_offices_fonts_are_given_as_each_editor_takes_them(tmp_path: Path) -> None:
    assert Fonts(Craft(tmp_path / "none")).given("files") == []
    fonts = whole_fonts(tmp_path)
    assert fonts.given("") == []
    files = fonts.given("files")
    assert len(files) == 20 and "Carlito-Regular.ttf" in [one.path for one in files]
    # DeckCraft doesn't know whose twins they are, and has them under those names.
    (twin,) = [one for one in fonts.given("add") if one.path == "LiberationSerif-Bold.ttf"]
    made = fonts.folder / twin.address.split("/", 4)[4]
    assert TTFont(made)["name"].getDebugName(1) == "Times New Roman"
    # GridCraft's own gives way to one that's as narrow as Excel makes its columns for.
    (cells,) = fonts.given("own")
    own = TTFont(fonts.folder / cells.address.split("/", 4)[4])
    digit = own.getBestCmap()[ord("7")]
    assert own["hmtx"][digit][0] == round(500 * 0.935)
    shape = own["glyf"][digit]
    assert (shape.xMax, shape.yMax) == (round(450 * 0.935), 700)


# `make craft`


@pytest.fixture
def getting(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> ModuleType:
    monkeypatch.setenv("AETHER_CRAFT_HOME", str(tmp_path / "home"))
    path = Path(__file__).parents[2] / "scripts/craft.py"
    spec = importlib.util.spec_from_file_location("get_craft", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "get_craft", module)
    spec.loader.exec_module(module)
    return module


def test_only_the_very_file_that_was_tried_is_put_in(getting: ModuleType, tmp_path: Path) -> None:
    there = tmp_path / "there.zip"
    there.write_bytes(b"as it was")
    part = {
        "file": "there.zip",
        "bytes": 9,
        "sha256": hashlib.sha256(b"as it was").hexdigest(),
    }
    target = tmp_path / "got.zip"
    assert getting.fetch(there.as_uri(), part, target).read_bytes() == b"as it was"
    for other in (b"as it isn", b"as it was, and more"):
        there.write_bytes(other)
        with pytest.raises(SystemExit, match="isn't the file Aether was tried with"):
            getting.fetch(there.as_uri(), part, target)
        assert not target.exists()


def test_a_program_stays_packed_and_nothing_goes_elsewhere(
    getting: ModuleType, tmp_path: Path
) -> None:
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as out:
        out.writestr("web/index.html", "<canvas></canvas>")
        out.writestr("web/app/editor_bg.wasm", PROGRAM * 400)
        out.writestr(zipfile.ZipInfo("web/whole.wasm"), PROGRAM)
    file = tmp_path / "editor.zip"
    file.write_bytes(archive.getvalue())
    getting.unpack(file, tmp_path / "to")
    assert (tmp_path / "to/index.html").read_text() == "<canvas></canvas>"
    packed = (tmp_path / "to/app/editor_bg.wasm.gz").read_bytes()
    assert gzip.decompress(packed) == PROGRAM * 400 and len(packed) < 4000
    assert gzip.decompress((tmp_path / "to/whole.wasm.gz").read_bytes()) == PROGRAM
    with zipfile.ZipFile(file, "w") as out:
        out.writestr("web/../../away.txt", "no")
    with pytest.raises(SystemExit, match="go elsewhere"):
        getting.unpack(file, tmp_path / "to")
    assert not (tmp_path / "away.txt").exists() and not (tmp_path.parent / "away.txt").exists()


def made(getting: ModuleType, tmp_path: Path, ident: str, kind: str, inside: dict[str, str]) -> Any:
    """An invented part of an editor, published where the installer looks."""
    shelf = tmp_path / "shelf"
    shelf.mkdir(exist_ok=True)
    file = shelf / f"{ident}-{kind}.zip"
    with zipfile.ZipFile(file, "w") as out:
        for name, text in inside.items():
            out.writestr(f"{ident}-{kind}/{name}", text)
    data = file.read_bytes()
    getting.PINNED["from"] = shelf.as_uri() + "/{file}"
    return {"file": file.name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def test_it_gets_what_is_missing_and_the_programs_only_as_they_were_signed(
    getting: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def part(ident: str, kind: str, name: str) -> Any:
        return made(getting, tmp_path, ident, kind, {name: ident})

    apps = {
        ident: {
            "name": ident.title(),
            "version": "2.0",
            "what": what,
            "steps": steps,
            "web": part(ident, "web", "index.html"),
            "tool": part(ident, "tool", f"{ident}-cli"),
        }
        for ident, what, steps in (("words", "documents", False), ("photos", "pictures", True))
    }
    face = {"file": "one.ttf", "bytes": 4, "sha256": hashlib.sha256(b"face").hexdigest()}
    (tmp_path / "shelf/one.ttf").write_bytes(b"face")
    fonts = {"from": getting.PINNED["from"], "version": "1", "files": [face]}
    getting.PINNED.update(apps=apps, fonts=fonts)
    home, asked = tmp_path / "home", []
    (home / "photos/1.0/web").mkdir(parents=True)  # From an earlier version of Aether.
    monkeypatch.setattr(getting, "runs_here", lambda: True)
    monkeypatch.setattr(getting, "signed", lambda program: asked.append(program.name))
    monkeypatch.setattr(sys, "argv", ["craft.py"])
    with pytest.raises(SystemExit, match="isn't signed by its makers"):
        getting.main()
    assert asked == ["photos-cli"] and (home / "photos/2.0/web/index.html").is_file()
    assert not (home / "photos/2.0/tool").exists()

    monkeypatch.setattr(getting, "signed", lambda program: program.stat().st_mode & 0o111 == 0o111)
    capsys.readouterr()
    getting.main()
    said = capsys.readouterr().out
    assert "Words (1 of 2): it's here." in said
    assert "For a model to edit pictures (1 of 1)\n" in said
    there = Craft(home)
    program = home / "photos/2.0/tool/photos-cli"
    assert program.read_text() == "photos" and not (home / "words/2.0/tool").exists()
    assert sorted(one.name for one in (home / "photos").iterdir()) == ["2.0"]
    assert there.editors() == []  # None of these is one that Aether knows.

    # On another computer only the pages are of use, and the tests need only the programs.
    monkeypatch.setattr(getting, "runs_here", lambda: False)
    getting.main()
    assert "that needs a Mac with Apple's chip" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["craft.py", "--remove"])
    getting.main()
    assert not home.exists()
    monkeypatch.setattr(getting, "runs_here", lambda: True)
    monkeypatch.setattr(sys, "argv", ["craft.py", "--programs"])
    getting.main()
    assert program.is_file() and not (home / "photos/2.0/web").exists()


@pytest.mark.parametrize(
    ("codes", "team", "fine"),
    [((0, 0), "DJ6XS33FX8", True), ((0, 0), "SOMEONE123", False), ((1, 0), "DJ6XS33FX8", False)],
)
def test_a_program_is_its_makers(
    getting: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    codes: tuple[int, int],
    team: str,
    fine: bool,
) -> None:
    asked: list[list[str]] = []

    def run(command: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        asked.append(command)
        said = f"Identifier=photocraft-cli\nTeamIdentifier={team}\nRuntime Version=15.5.0\n"
        return subprocess.CompletedProcess(command, codes[len(asked) - 1], "", said)

    monkeypatch.setattr(subprocess, "run", run)
    assert getting.signed(Path("/there/photocraft-cli")) is fine
    assert asked[0][:3] == ["/usr/bin/codesign", "--verify", "--strict"]
