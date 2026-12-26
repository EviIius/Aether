"""Windows drawings (EMF and WMF) in Office files, played back into SVG. Drawings made here."""

import base64
import contextlib
import io
import struct
import zipfile
from xml.etree import ElementTree as ET

import pytest
from PIL import Image

from app.errors import AppError
from app.files.metafile import NotDrawn
from app.files.pictures import played, shown, written
from app.files.slides import Deck
from app.files.symbols import signed
from app.files.word import Word
from app.office import docx
from tests.decks import RELS, made, shape
from tests.test_chat import chat_app  # noqa: F401 - the app, as a fixture.
from tests.test_files import Client, attach

SVG = "{http://www.w3.org/2000/svg}"
VML = "urn:schemas-microsoft-com:vml"
IMAGE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
WHOLE = (0, 0, 199, 99)


def call(kind: int, body: bytes = b"") -> bytes:
    body += b"\0" * (-len(body) % 4)
    return struct.pack("<II", kind, 8 + len(body)) + body


def emf(*calls: bytes) -> bytes:
    """A drawing 200 by 100 dots, on a screen with four dots to a millimetre."""
    head = struct.pack("<4i4i", *WHOLE, 0, 0, 5000, 2500) + b" EMF"
    head += struct.pack("<IIIHHIII2i2i", 0x10000, 0, 0, 2, 0, 0, 0, 0, 800, 400, 200, 100)
    return call(1, head) + b"".join(calls) + call(14, b"\0" * 12)


def brush(name: int, colour: int) -> bytes:
    return call(39, struct.pack("<4I", name, 0, colour, 0)) + call(37, struct.pack("<I", name))


def box(*corners: int) -> bytes:
    return call(43, struct.pack("<4i", *corners))


def text(words: str, x: int, y: int, step: int = 6) -> bytes:
    raw = words.encode("utf-16-le")
    raw += b"\0" * (-len(raw) % 4)
    body = struct.pack("<4iIff", *WHOLE, 1, 1, 1)
    body += struct.pack("<2i3I4iI", x, y, len(words), 76, 0, 0, 0, 0, 0, 76 + len(raw))
    return call(84, body + raw + struct.pack(f"<{len(words)}i", *[step] * len(words)))


def bmp(picture: Image.Image) -> tuple[bytes, bytes]:
    out = io.BytesIO()
    picture.save(out, "BMP")
    data = out.getvalue()
    (start,) = struct.unpack_from("<I", data, 10)
    return data[14:start], data[start:]


def stretched(picture: Image.Image, to: tuple[int, int, int, int], rop: int = 0xCC0020) -> bytes:
    info, bits = bmp(picture)
    w, h = picture.size
    x, y, wide, tall = to
    body = struct.pack("<4i6i", *WHOLE, x, y, 0, 0, w, h)
    body += struct.pack("<6I2i", 80, len(info), 80 + len(info), len(bits), 0, rop, wide, tall)
    return call(81, body + info + bits)


def drawing(data: bytes) -> tuple[ET.Element, list[ET.Element]]:
    root = ET.fromstring(played(data)[0])
    return root, [one for one in root.iter() if one.tag != f"{SVG}svg"]


def test_a_drawing_is_played_back() -> None:
    red, thin = brush(1, 0x2B39C0), call(38, struct.pack("<IIiiI", 2, 1, 3, 0, 0x00FF00))
    root, things = drawing(
        emf(
            red,
            thin,
            call(37, struct.pack("<I", 2)),
            box(10, 10, 60, 40),
            call(37, struct.pack("<I", 0x80000005)),  # No brush,
            call(42, struct.pack("<4i", 80, 10, 120, 50)),
            call(37, struct.pack("<I", 0x80000008)),  # and no pen: nothing to see.
            box(0, 0, 5, 5),
        )
    )
    assert root.get("viewBox") == "0 0 200 100"
    square, oval = things
    assert square.get("d") == "M10 10L60 10L60 40L10 40Z"
    assert (square.get("fill"), square.get("stroke"), square.get("stroke-width")) == (
        "#C0392B",
        "#00FF00",
        "3",
    )
    assert square.get("stroke-dasharray") == "9 3"
    assert oval.get("fill") == "none" and (oval.get("d") or "").startswith("M120 30C")


def test_sizes_turns_and_clips() -> None:
    """A drawing may count in units of its own, turn things and show only a part of them."""
    _, things = drawing(
        emf(
            call(17, struct.pack("<I", 8)),
            call(9, struct.pack("<2i", 1000, 1000)),
            call(11, struct.pack("<2i", 100, 50)),
            call(33),
            call(30, struct.pack("<4i", 0, 0, 500, 500)),
            box(0, 0, 1000, 1000),
            call(34, struct.pack("<i", -1)),
            call(35, struct.pack("<6f", 0, 1, -1, 0, 1000, 0)),
            box(0, 0, 100, 200),
        )
    )
    clip = next(one for one in things if one.tag == f"{SVG}clipPath")
    assert clip[0].get("d") == "M0 0L50 0L50 25L0 25Z"
    group = next(one for one in things if one.tag == f"{SVG}g")
    assert group.get("clip-path") == f"url(#{clip.get('id')})"
    assert group[0].get("d") == "M0 0L100 0L100 50L0 50Z"
    assert things[-1].get("d") == "M100 0L100 5L80 5L80 0Z" and things[-1] not in list(group)


def test_a_table_pasted_as_a_picture_reads_like_one() -> None:
    data = emf(
        call(18, struct.pack("<I", 1)),
        text("June", 90, 10),
        text("Crop", 10, 10),
        text("July", 140, 10),
        text("Tomatoes", 10, 30),
        text("4", 90, 30),
        text("18", 140, 30),
        text("18", 141, 31),  # A shadow.
        text("Bas", 10, 50),
        text("il", 28, 50),
        text("6", 90, 50),
    )
    assert list(played(data)[1]) == ["Crop\tJune\tJuly", "Tomatoes\t4\t18", "Basil\t6"]
    _, things = drawing(data)
    assert things[0].get("x") == "0 6 12 18" and things[0].text == "June"


def test_a_picture_that_is_cut_out() -> None:
    """Older icons come as two: where they are, then what they look like."""
    mask = Image.new("RGB", (4, 4), "white")
    mask.paste("black", (1, 1, 3, 3))
    icon = Image.new("RGB", (4, 4), "black")
    icon.paste("#2E7D32", (1, 1, 3, 3))
    where = (10, 10, 40, 40)
    _, things = drawing(emf(stretched(mask, where, 0x8800C6), stretched(icon, where, 0x660046)))
    [image] = things
    assert image.get("transform") == "matrix(10 0 0 10 10 10)"
    held = image.get("{http://www.w3.org/1999/xlink}href") or ""
    picture = Image.open(io.BytesIO(base64.b64decode(held.split(",")[1])))
    assert picture.getpixel((1, 1)) == (46, 125, 50, 255)
    assert picture.getchannel("A").getpixel((0, 0)) == 0


def wmf(*calls: tuple[int, bytes]) -> bytes:
    body = b"".join(
        struct.pack("<IH", 3 + (len(b) + 1) // 2, kind) + b + b"\0" * (len(b) % 2)
        for kind, b in calls
    )
    return struct.pack("<HHHIHIH", 1, 9, 0x300, 9 + len(body) // 2 + 3, 4, 100, 0) + body + (
        struct.pack("<IH", 3, 0)
    )  # fmt: skip


def test_the_older_kind() -> None:
    symbol = struct.pack("<5h", -40, 0, 0, 0, 400) + bytes([0, 0, 0, 2, 0, 0, 0, 0]) + b"Symbol\0\0"
    data = wmf(
        (0x020B, struct.pack("<2h", 0, 0)),
        (0x020C, struct.pack("<2h", 100, 200)),
        (0x02FC, struct.pack("<HIH", 0, 0x2B39C0, 0)),
        (0x012D, struct.pack("<H", 0)),
        (0x041B, struct.pack("<4h", 40, 60, 10, 10)),
        (0x02FB, symbol),
        (0x012D, struct.pack("<H", 1)),
        (0x0521, struct.pack("<h", 3) + b"p=\xb4\0" + struct.pack("<2h", 60, 10)),
        (0x061D, struct.pack("<I4h", 0xF00021, 5, 200, 95, 0)),
    )
    root, (square, words, bar) = drawing(data)
    assert root.get("viewBox") == "0 0 200 100"
    assert (square.get("d"), square.get("fill")) == ("M10 10L60 10L60 40L10 40Z", "#C0392B")
    # Greek letters and signs, from a font a phone doesn't have.
    assert words.text == "π=×" and "Symbol" not in (words.get("font-family") or "")
    assert (bar.get("d"), bar.get("fill")) == ("M0 95L200 95L200 100L0 100Z", "#C0392B")


def test_what_isnt_a_drawing_is_left_alone() -> None:
    whole = emf(brush(1, 255), box(1, 1, 9, 9), text("Plots", 10, 10))
    for data in (b"", b"\x01\0\0\0", b"not a drawing at all", emf(), whole[:90]):
        with pytest.raises(NotDrawn):
            played(data)
        with pytest.raises(AppError, match="only be seen in Office"):
            shown("image1.emf", data)
    # Cut off anywhere, it's played as far as it goes.
    for end in range(108, len(whole), 7):
        with contextlib.suppress(NotDrawn):
            played(whole[:end])
    # One call that says nonsense leaves the others.
    odd = call(86, struct.pack("<4iI", *WHOLE, 2**31 - 1))
    assert len(drawing(emf(odd, box(1, 1, 9, 9)))[1]) == 1
    assert shown("photo.png", b"\x89PNG") == (b"\x89PNG", "image/png")


def test_signs_of_symbol_fonts() -> None:
    assert signed("\uf0b7", "Symbol") == signed("Z", "Wingdings") == "•"
    assert [signed(one, "Symbol") for one in "aW1=\xf2"] == ["α", "Ω", "1", "=", "∫"]
    assert signed("ü", "Wingdings") == "✔" and signed("ü", "Arial") == "ü"


CROPS = emf(
    call(18, struct.pack("<I", 1)), text("Crop", 10, 10), text("June", 90, 10), box(0, 0, 9, 9)
)


def legacy_slide(kind: str) -> bytes:
    """An Excel range on a slide as PowerPoint 2007 kept it (its picture beside the slide), and
    as later ones do (its picture in the slide)."""
    uri = "http://schemas.openxmlformats.org/presentationml/2006/ole"
    held = (
        '<p:oleObj spid="_x0000_s1026" progId="Excel.Sheet.8"><p:embed/></p:oleObj>'
        if kind == "beside"
        else '<p:oleObj name="Worksheet" progId="Excel.Sheet.12"><p:embed/><p:pic><p:nvPicPr>'
        '<p:cNvPr id="0" name=""/><p:cNvPicPr/><p:nvPr/></p:nvPicPr><p:blipFill>'
        '<a:blip r:embed="rId31"/></p:blipFill><p:spPr><a:xfrm><a:off x="914400" y="914400"/>'
        '<a:ext cx="1828800" cy="914400"/></a:xfrm></p:spPr></p:pic></p:oleObj>'
    )
    frame = (
        '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="9" name="Object"/><p:cNvGraphicFramePr/>'
        '<p:nvPr/></p:nvGraphicFramePr><p:xfrm><a:off x="914400" y="914400"/>'
        f'<a:ext cx="1828800" cy="914400"/></p:xfrm><a:graphic><a:graphicData uri="{uri}">{held}'
        "</a:graphicData></a:graphic></p:graphicFrame>"
    )
    vml = (
        f'<xml xmlns:v="{VML}" xmlns:o="urn:schemas-microsoft-com:office:office"><v:shape '
        'id="Object" o:spid="_x0000_s1026"><v:imagedata o:relid="rId1"/></v:shape></xml>'
    )
    return made(
        shape((1, 0.2, 6, 0.5), "Harvest") + frame,
        more=[
            ("image", "media/image1.emf", CROPS),
            ("vmlDrawing", "drawings/vmlDrawing1.vml", vml),
        ],
        beside={
            "drawings/_rels/vmlDrawing1.vml.rels": f'<Relationships xmlns="{RELS}">'
            f'<Relationship Id="rId1" Type="{IMAGE}" Target="../media/image1.emf"/>'
            "</Relationships>"
        },
    )


@pytest.mark.parametrize("kind", ["beside", "inside"])
def test_an_object_on_a_slide_shows_its_picture(kind: str) -> None:
    [slide] = Deck(legacy_slide(kind)).model()["slides"]
    _, picture = slide["shapes"]
    assert (picture["type"], picture["x"], picture["w"]) == ("picture", 72, 144)
    assert picture["image"] == "ppt/media/image1.emf" and picture["says"] == ["Crop\tJune"]
    # That picture has no line around it that could be another.
    assert [one["id"] for one in slide["things"] if one.get("plain")] == [picture["thing"]]


def test_pictures_only_some_programs_know() -> None:
    """PowerPoint on a Mac keeps a PDF beside the picture for everyone else. One that no page
    can show is a box on a slide, and nothing in the deck's own design."""

    def pic(fill: str) -> str:
        return (
            '<p:pic><p:nvPicPr><p:cNvPr id="7" name="Tools"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
            f'{fill}<p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="914400" cy="914400"/></a:xfrm>'
            "</p:spPr></p:pic>"
        )

    def fill(rid: str) -> str:
        return f'<p:blipFill><a:blip r:embed="{rid}"/></p:blipFill>'

    mac = (
        '<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/'
        f'2006"><mc:Choice Requires="ma">{fill("rId31")}</mc:Choice><mc:Fallback>{fill("rId32")}'
        "</mc:Fallback></mc:AlternateContent>"
    )
    data = made(
        pic(mac) + pic(fill("rId31")) + pic(fill("rId33")) + pic(fill("rId34")),
        more=[
            ("image", "media/image1.pdf", b"%PDF-1.4"),
            ("image", "media/image2.png", b"\x89PNG"),
            ("image", "media/image3.emf", b"nothing of the kind"),
        ],
    )
    shapes = Deck(data).model()["slides"][0]["shapes"]
    assert [one.get("image") or one["label"] for one in shapes] == [
        "ppt/media/image2.png",
        "Picture",
        "Picture",
        "Picture",
    ]


async def test_a_page_gets_it_as_svg(chat_app: Client) -> None:  # noqa: F811
    _, client, _ = chat_app
    ref = await attach(client, "Harvest.pptx", legacy_slide("inside"))
    got = await client.get(
        "/api/files/picture", params={"ref": ref, "name": "ppt/media/image1.emf"}
    )
    assert got.status_code == 200 and got.headers["content-type"] == "image/svg+xml"
    policy = got.headers["content-security-policy"].split(",")[0]
    assert policy == "sandbox; default-src 'none'; img-src data:"
    assert ET.fromstring(got.content).tag == f"{SVG}svg"


def test_an_object_in_word_shows_its_picture() -> None:
    held = (
        f'<w:object><v:shape xmlns:v="{VML}" style="width:200pt;height:1.5in"><v:imagedata '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'r:id="rId90"/></v:shape></w:object>'
    )
    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(docx.build("Crops\n\nObject", "Crops"))) as source,
        zipfile.ZipFile(out, "w") as target,
    ):
        for item in source.infolist():
            data = source.read(item).decode() if item.filename.endswith((".xml", ".rels")) else ""
            if item.filename == "word/document.xml":
                data = data.replace("<w:t>Object</w:t>", held).replace(
                    '<w:t xml:space="preserve">Object</w:t>', held
                )
            if item.filename == "word/_rels/document.xml.rels":
                more = f'<Relationship Id="rId90" Type="{IMAGE}" Target="media/image9.emf"/>'
                data = data.replace("</Relationships>", more + "</Relationships>")
            target.writestr(item, data or source.read(item))
        target.writestr("word/media/image9.emf", CROPS)
    document = Word(out.getvalue())
    runs = [run for block in document.model()["blocks"] for run in block.get("runs", [])]
    # It's kept as it is among the words.
    [picture] = [one for run in runs for one in run.get("held", []) if "image" in one]
    assert (picture["image"], picture["width"], picture["height"]) == (
        "word/media/image9.emf",
        200,
        108,
    )
    assert written(document.package, picture["image"]) == ["Crop\tJune"]
