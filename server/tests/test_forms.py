"""The form filler: fillable PDFs are kept, read, drafted by the model and filled on Save.

Every form here is built in code from invented fields: nothing real goes in the repo.
"""

from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    BooleanObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
    TextStringObject,
)

from app.errors import AppError
from app.forms import checks, fields
from app.forms.service import Forms
from app.providers.base import ProviderMessage
from tests.test_agent import model_calls
from tests.test_chat import chat_app, finish  # noqa: F401

TEXT = b"BT /F1 12 Tf 72 720 Td (Synthetic application form, invented for testing only) Tj ET"


def synthetic_form(path: Path, xfa: bool = True) -> Path:
    """A one-page form: name, checkbox, list, radio pair, read-only and a nested field."""
    writer = PdfWriter()
    page = writer.add_blank_page(612, 792)
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    content = DecodedStreamObject()
    content.set_data(TEXT)
    page[NameObject("/Contents")] = writer._add_object(content)

    def appearance(*states: str) -> DictionaryObject:
        normal = DictionaryObject()
        for state in states:
            stream = DecodedStreamObject()
            stream.set_data(b"")
            normal[NameObject("/" + state)] = writer._add_object(stream)
        return DictionaryObject({NameObject("/N"): normal})

    def node(**keys: Any) -> DictionaryObject:
        return DictionaryObject({NameObject("/" + k): v for k, v in keys.items()})

    def widget(y: float, **keys: Any) -> DictionaryObject:
        return node(
            Type=NameObject("/Annot"),
            Subtype=NameObject("/Widget"),
            Rect=ArrayObject(
                [FloatObject(72), FloatObject(y), FloatObject(300), FloatObject(y + 20)]
            ),
            **keys,
        )

    name = writer._add_object(
        widget(
            680,
            FT=NameObject("/Tx"),
            T=TextStringObject("name"),
            TU=TextStringObject("Full name"),
            MaxLen=NumberObject(40),
            DA=TextStringObject("/Helv 0 Tf 0 g"),
        )
    )
    agree = writer._add_object(
        widget(
            650,
            FT=NameObject("/Btn"),
            T=TextStringObject("agree"),
            TU=TextStringObject("Agree to terms"),
            AP=appearance("Yes", "Off"),
            AS=NameObject("/Off"),
            V=NameObject("/Off"),
        )
    )
    status = writer._add_object(
        widget(
            620,
            FT=NameObject("/Ch"),
            T=TextStringObject("status"),
            TU=TextStringObject("Filing status"),
            Ff=NumberObject(fields.COMBO),
            Opt=ArrayObject(
                [TextStringObject("Single"), TextStringObject("Married filing jointly")]
            ),
            DA=TextStringObject("/Helv 0 Tf 0 g"),
        )
    )
    plan = writer._add_object(
        node(
            FT=NameObject("/Btn"),
            T=TextStringObject("plan"),
            TU=TextStringObject("Plan"),
            Ff=NumberObject(fields.RADIO),
        )
    )
    basic = writer._add_object(
        widget(590, Parent=plan, AP=appearance("Basic", "Off"), AS=NameObject("/Off"))
    )
    plus = writer._add_object(
        widget(560, Parent=plan, AP=appearance("Plus", "Off"), AS=NameObject("/Off"))
    )
    cast(DictionaryObject, plan.get_object())[NameObject("/Kids")] = ArrayObject([basic, plus])
    ref = writer._add_object(
        widget(530, FT=NameObject("/Tx"), T=TextStringObject("ref"), Ff=NumberObject(1))
    )
    group = writer._add_object(node(T=TextStringObject("page1")))
    city = writer._add_object(
        widget(500, FT=NameObject("/Tx"), T=TextStringObject("city"), Parent=group)
    )
    cast(DictionaryObject, group.get_object())[NameObject("/Kids")] = ArrayObject([city])
    page[NameObject("/Annots")] = ArrayObject([name, agree, status, basic, plus, ref, city])
    form = node(
        Fields=ArrayObject([name, agree, status, plan, ref, group]),
        DR=node(Font=node(Helv=font)),
        DA=TextStringObject("/Helv 0 Tf 0 g"),
    )
    if xfa:
        form[NameObject("/XFA")] = TextStringObject("<xdp:xdp/>")
    writer.root_object[NameObject("/AcroForm")] = writer._add_object(form)
    with path.open("wb") as output:
        writer.write(output)
    return path


CAPTIONED = b"""BT /F1 10 Tf 72 706 Td (Applicant name . . . . . . . . . .) Tj ET
BT /F1 10 Tf 72 672 Td (Mailing address) Tj ET
BT /F1 10 Tf 72 626 Td (City) Tj ET
BT /F1 10 Tf 230 626 Td (State) Tj ET
BT /F1 10 Tf 310 626 Td (ZIP) Tj ET
BT /F1 10 Tf 90 592 Td (I have a pet) Tj ET
BT /F1 10 Tf 72 560 Td (Did you have a foreign account?) Tj ET
BT /F1 10 Tf 314 560 Td (Yes) Tj ET
BT /F1 10 Tf 354 560 Td (No) Tj ET"""


def captioned_form(path: Path) -> Path:
    """An invented form whose only labels are the words printed beside its boxes.

    One box has a tooltip that says less than its printed caption, as many forms do."""
    writer = PdfWriter()
    page = writer.add_blank_page(612, 792)
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    content = DecodedStreamObject()
    content.set_data(CAPTIONED)
    page[NameObject("/Contents")] = writer._add_object(content)

    def node(**keys: Any) -> DictionaryObject:
        return DictionaryObject({NameObject("/" + k): v for k, v in keys.items()})

    def widget(box: tuple[float, float, float, float], **keys: Any) -> Any:
        states = keys.pop("states", ())
        if states:
            normal = DictionaryObject()
            for state in (*states, "Off"):
                stream = DecodedStreamObject()
                stream.set_data(b"")
                normal[NameObject("/" + state)] = writer._add_object(stream)
            keys["AP"] = node(N=normal)
            keys["AS"] = NameObject("/Off")
        return writer._add_object(
            node(
                Type=NameObject("/Annot"),
                Subtype=NameObject("/Widget"),
                Rect=ArrayObject([FloatObject(v) for v in box]),
                **keys,
            )
        )

    def text(name: str, box: tuple[float, float, float, float], **keys: Any) -> Any:
        return widget(box, FT=NameObject("/Tx"), T=TextStringObject(name), **keys)

    applicant = text("c1_1", (250, 702, 500, 718), TU=TextStringObject("Line 1"))
    mailing = text("c1_2", (72, 650, 400, 666))
    city = text("c1_5", (100, 622, 220, 638))
    state = text("c1_6", (262, 622, 300, 638))
    zip_code = text("c1_7", (332, 622, 420, 638))
    pet = widget(
        (72, 590, 84, 602), FT=NameObject("/Btn"), T=TextStringObject("c1_4"), states=("Yes",)
    )
    account = writer._add_object(
        node(FT=NameObject("/Btn"), T=TextStringObject("c1_3"), Ff=NumberObject(fields.RADIO))
    )
    first = widget((300, 556, 310, 566), Parent=account, states=("1",))
    second = widget((340, 556, 350, 566), Parent=account, states=("2",))
    cast(DictionaryObject, account.get_object())[NameObject("/Kids")] = ArrayObject([first, second])
    page[NameObject("/Annots")] = ArrayObject(
        [applicant, mailing, city, state, zip_code, pet, first, second]
    )
    writer.root_object[NameObject("/AcroForm")] = writer._add_object(
        node(
            Fields=ArrayObject([applicant, mailing, city, state, zip_code, pet, account]),
            DR=node(Font=node(Helv=font)),
            DA=TextStringObject("/Helv 0 Tf 0 g"),
        )
    )
    with path.open("wb") as output:
        writer.write(output)
    return path


def test_fields_are_read_in_tab_order_with_labels_types_and_options(tmp_path: Path) -> None:
    items = fields.read_path(synthetic_form(tmp_path / "form.pdf"))
    assert [(i.number, i.name, i.label, i.kind) for i in items] == [
        (1, "name", "Full name", "text"),
        (2, "agree", "Agree to terms", "checkbox"),
        (3, "status", "Filing status", "choice"),
        (4, "plan", "Plan", "radio"),
        (5, "page1.city", "city", "text"),  # No tooltip: the last part of its name.
    ]  # The read-only field isn't offered at all.
    assert items[0].max_length == 40
    assert items[1].options == ["Yes"]
    assert items[2].options == ["Single", "Married filing jointly"]
    assert items[3].options == ["Basic", "Plus"]


def test_values_fit_their_fields(tmp_path: Path) -> None:
    items = {i.name: i for i in fields.read_path(synthetic_form(tmp_path / "form.pdf"))}
    assert fields.wanted(items["name"], "x" * 60) == "x" * 40
    assert fields.wanted(items["agree"], "yes") == "Yes"
    assert fields.wanted(items["agree"], "no") == "Off"
    assert fields.wanted(items["agree"], "maybe") is None
    assert fields.wanted(items["status"], "single") == "Single"
    assert fields.wanted(items["status"], "Widowed") is None
    assert fields.wanted(items["plan"], "plus") == "Plus"
    assert fields.wanted(items["plan"], "Gold") is None


def test_the_words_printed_beside_a_box_name_it(tmp_path: Path) -> None:
    items = fields.read_path(captioned_form(tmp_path / "form.pdf"))
    assert [(i.number, i.name, i.label, i.caption, i.kind) for i in items] == [
        (1, "c1_1", "Line 1", "Applicant name", "text"),  # Left of it; dot leaders dropped.
        (2, "c1_2", "Mailing address", "Mailing address", "text"),  # Just above it.
        (3, "c1_5", "City", "City", "text"),  # One row, three boxes: each its own word.
        (4, "c1_6", "State", "State", "text"),
        (5, "c1_7", "ZIP", "ZIP", "text"),
        (6, "c1_4", "I have a pet", "I have a pet", "checkbox"),  # To its right.
        (7, "c1_3", "Did you have a foreign account?", "Did you have a foreign account?", "radio"),
    ]
    assert (items[6].options, items[6].option_labels) == (["1", "2"], ["Yes", "No"])
    assert fields.adds(items[0].caption, items[0].label)
    assert not fields.adds(items[2].caption, items[2].label)
    # Without a text layer the form still reads, with tooltips and names.
    plain = fields.read(PdfReader(tmp_path / "form.pdf"), captions=False)
    assert [i.label for i in plain][:3] == ["Line 1", "c1_2", "c1_5"]


def test_an_option_can_be_named_by_its_printed_words(tmp_path: Path) -> None:
    source = captioned_form(tmp_path / "form.pdf")
    items = {i.name: i for i in fields.read_path(source)}
    assert fields.wanted(items["c1_3"], "No") == "2"
    assert fields.wanted(items["c1_3"], "2") == "2"
    assert fields.wanted(items["c1_3"], "Maybe") is None
    assert fields.wanted(items["c1_4"], "I have a pet") == "Yes"
    # Drafts keep the form's own codes, so filling never depends on reading the words again.
    target = tmp_path / "filled.pdf"
    assert fields.fill(source, target, {"c1_3": "2", "c1_4": "Yes", "c1_6": "CO"}) == 3
    found = PdfReader(target).get_fields() or {}
    assert (found["c1_3"]["/V"], found["c1_4"]["/V"], found["c1_6"]["/V"]) == ("/2", "/Yes", "CO")


def text_form(path: Path, labels: list[str]) -> Path:
    """An invented form of text fields named f1_01, f1_02, … with these tooltips."""
    writer = PdfWriter()
    page = writer.add_blank_page(612, 792)
    widgets = [
        writer._add_object(
            DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Annot"),
                    NameObject("/Subtype"): NameObject("/Widget"),
                    NameObject("/FT"): NameObject("/Tx"),
                    NameObject("/T"): TextStringObject(f"f1_{n:02}"),
                    NameObject("/TU"): TextStringObject(label),
                    NameObject("/Rect"): ArrayObject(
                        [FloatObject(v) for v in (72, 700 - 30 * n, 400, 718 - 30 * n)]
                    ),
                }
            )
        )
        for n, label in enumerate(labels, 1)
    ]
    page[NameObject("/Annots")] = ArrayObject(widgets)
    writer.root_object[NameObject("/AcroForm")] = writer._add_object(
        DictionaryObject({NameObject("/Fields"): ArrayObject(widgets)})
    )
    with path.open("wb") as output:
        writer.write(output)
    return path


def test_checks_mark_values_worth_a_second_look() -> None:
    known = checks.given(
        [
            ProviderMessage(
                "user",
                '<file name="w2.pdf">Box 1 Wages 54,321.09\nBox b EIN 12-3456789\n'
                'SSN XXX-XX-4321</file>\n<file name="1099.pdf">Interest 312.45</file>\n'
                "My ZIP is 80202, email avery@example.org",
            ),
            ProviderMessage("assistant", "Box 1 might be 99,999.99"),  # Not a source.
        ],
        ["Lives at 1234 Synthetic Lane"],
    )

    def field(label: str, kind: str = "text") -> fields.FormField:
        return fields.FormField(1, "f1_01", label, kind, 1)

    wages = "Wages, tips, other compensation"
    for item, value, source, reason in [
        (field(wages), "54321.09", "w2.pdf, box 1", ""),  # The same amount, written plainly.
        (field(wages), "$54,312.09", "w2.pdf, box 1", "not found in w2.pdf"),
        (field(wages), "99,999.99", "w2.pdf", "not found in w2.pdf"),
        (field(wages), "about 54k", "w2.pdf", "not a plain amount"),
        (field(wages), "54,321.09", "", "no source given"),
        (field("Social security wages"), "54,321.09", "w2", ""),  # An amount, not an SSN.
        (field("Employer identification number (EIN)"), "12-345678", "w2", "an EIN has 9 digits"),
        (field("Your social security number"), "987-65-4321", "w2.pdf", "not found in w2.pdf"),
        (field("Interest income"), "312.45", "w2.pdf", "found in 1099.pdf, not in w2.pdf"),
        (field("ZIP code"), "8020", "the user's message", "a ZIP code has 5 digits, or 5 and 4"),
        (field("City, state, and ZIP code"), "Denver, CO 80202", "the user's message", ""),
        (field("Email"), "avery@example", "the user's message", "not an email address"),
        (field("Street address"), "1234 Synthetic Lane", "memory", ""),
        (
            field("Total income"),
            "54,633.54",
            "calculated: wages plus interest",
            "worked out, not copied: check the arithmetic",
        ),
        (
            field("Payer's phone"),
            "555-0100-77",
            "the user's message",
            "not found in the files or messages it was drafted from",
        ),
        (field("Number of dependents"), "2", "the user's message", ""),  # Too short to look for.
        (field("Date of birth"), "04/05/1990", "the user's message", ""),  # Dates aren't.
        (field("Agree to terms", "checkbox"), "Yes", "", "no source given"),
    ]:
        assert checks.check(item, value, source, known) == reason, (item.label, value)


def test_fill_writes_a_new_copy_and_leaves_the_original(tmp_path: Path) -> None:
    source = synthetic_form(tmp_path / "form.pdf")
    before = source.read_bytes()
    target = tmp_path / "filled.pdf"
    count = fields.fill(
        source,
        target,
        {
            "name": "Avery Synthetic",
            "agree": "Yes",
            "status": "Single",
            "plan": "Plus",
            "page1.city": "Lyon",
            "ref": "not offered",
            "missing": "ignored",
            "status_typo": "x",
        },
    )
    assert count == 5
    assert source.read_bytes() == before
    assert oct(target.stat().st_mode & 0o777) == "0o600"
    reader = PdfReader(target)
    found = reader.get_fields() or {}
    assert found["name"]["/V"] == "Avery Synthetic"
    assert found["agree"]["/V"] == "/Yes"
    assert found["status"]["/V"] == "Single"
    assert found["plan"]["/V"] == "/Plus"
    assert found["page1.city"]["/V"] == "Lyon"
    assert "/V" not in found["ref"]
    states = [
        str(a.get_object().get("/AS"))
        for a in cast(ArrayObject, reader.pages[0]["/Annots"])
        if a.get_object().get("/AS") is not None
    ]
    assert states == ["/Yes", "/Off", "/Plus"]  # agree, then the radio pair
    form = cast(DictionaryObject, cast(DictionaryObject, reader.trailer["/Root"])["/AcroForm"])
    assert form["/NeedAppearances"] == BooleanObject(True)  # noqa: E712
    assert "/XFA" not in form
    with pytest.raises(FileExistsError):
        fields.fill(source, target, {"name": "again"})  # Never overwrites a filled copy.


async def test_worker_reads_and_fills_and_sweeps_orphans(tmp_path: Path) -> None:
    (tmp_path / "attachments").mkdir()
    synthetic_form(tmp_path / "attachments" / "a1.pdf")
    service = Forms(tmp_path)
    assert [i.label for i in await service.fields("a1")][:2] == ["Full name", "Agree to terms"]
    assert await service.fill("a1", "d1", {"name": "Avery Synthetic"}) == 1
    assert (tmp_path / "attachments" / "a1.filled-d1.pdf").is_file()
    (tmp_path / "attachments" / "a1.pdf").write_bytes(b"%PDF-1.7 broken")
    with pytest.raises(AppError) as caught:
        await service.fields("a1")
    assert caught.value.code == "form_unreadable"
    synthetic_form(tmp_path / "attachments" / "gone.pdf")
    service.sweep({"a1"})
    assert sorted(p.name for p in (tmp_path / "attachments").iterdir()) == [
        "a1.filled-d1.pdf",
        "a1.pdf",
    ]


async def upload(
    client: httpx.AsyncClient, path: Path, name: str = "Synthetic form.pdf"
) -> dict[str, Any]:
    response = await client.post("/api/attachments", files={"file": (name, path.read_bytes())})
    assert response.status_code in (200, 201), response.text
    return dict(response.json())


async def test_the_model_drafts_and_only_save_fills_a_copy(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    tmp_path: Path,
) -> None:
    app, client, runtime = chat_app
    data_dir = app.state.config.data_dir
    attachment = await upload(client, synthetic_form(tmp_path / "form.pdf"))
    assert attachment["document"]["form_fields"] == 5
    kept = data_dir / "attachments" / f"{attachment['id']}.pdf"
    assert kept.is_file() and oct(kept.stat().st_mode & 0o777) == "0o600"

    conn = (await client.get("/api/connections")).json()[0]["id"]
    chat = (
        await client.post(
            "/api/chats",
            json={"connection_id": conn, "model_id": "fake-tools", "web_enabled": False},
        )
    ).json()
    response = await client.post(
        f"/api/chats/{chat['id']}/messages",
        json={"content": "#agent:form Fill this in for me.", "attachment_ids": [attachment["id"]]},
    )
    assert response.status_code == 202, response.text
    run = await finish(app, response.json())
    names = [t["function"]["name"] for t in model_calls(runtime)[0]["tools"]]
    assert names == ["form_fields", "fill_form", "calculate", "current_time"]
    agent = run.message.agent
    assert agent and [(s.tool, s.status, s.detail, s.result) for s in agent.steps] == [
        ("form_fields", "done", "Synthetic form.pdf", "5 fields"),
        ("fill_form", "done", "Synthetic form.pdf", "Waiting for you"),
    ]
    tool_text = [m for m in model_calls(runtime)[-1]["messages"] if m["role"] == "tool"]
    assert "1. [text] Full name (page 1) · at most 40 characters" in tool_text[0]["content"]
    assert "Nothing is filled yet" in tool_text[1]["content"]

    drafts = (await client.get(f"/api/forms/drafts?message_id={run.message.id}")).json()
    assert [(d["status"], d["filename"]) for d in drafts] == [("pending", "Synthetic form.pdf")]
    draft = drafts[0]
    assert [(f["label"], f["value"], f["source"]) for f in draft["fields"]] == [
        ("Full name", "Avery Synthetic", "the user's message"),
        ("Agree to terms", "Yes", "the user's message"),
        ("Filing status", "Single", "the user's message"),
    ]
    missing = await client.get(f"/api/forms/drafts/{draft['id']}/file")
    assert missing.status_code == 404  # Nothing is filled before Save.

    saved = await client.post(
        f"/api/forms/drafts/{draft['id']}/save",
        json={
            "values": [
                {"name": "name", "value": "Avery Q. Synthetic"},  # Edited on the card.
                {"name": "status", "value": "Single"},
                {"name": "not-in-draft", "value": "ignored"},
            ]
        },
    )
    assert saved.status_code == 200, saved.text
    assert (saved.json()["status"], saved.json()["filled"]) == ("saved", 2)
    download = await client.get(f"/api/forms/drafts/{draft['id']}/file")
    assert download.status_code == 200
    # Browsers decode this to "Synthetic form (filled).pdf".
    assert "Synthetic%20form%20%28filled%29.pdf" in download.headers["content-disposition"]
    copy = tmp_path / "copy.pdf"
    copy.write_bytes(download.content)
    found = PdfReader(copy).get_fields() or {}
    assert (found["name"]["/V"], found["status"]["/V"]) == ("Avery Q. Synthetic", "Single")
    assert "/V" not in found["agree"] or found["agree"]["/V"] == "/Off"  # Unchecked on the card.

    empty = await client.post(f"/api/forms/drafts/{draft['id']}/save", json={"values": []})
    assert empty.status_code == 422

    # Deleting the chat takes the kept form and its filled copy with it.
    assert (await client.delete(f"/api/chats/{chat['id']}")).status_code == 204
    assert not list((data_dir / "attachments").glob(f"{attachment['id']}*"))


async def test_the_model_sees_printed_words_and_drafts_an_option_by_them(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    tmp_path: Path,
) -> None:
    app, client, runtime = chat_app
    attachment = await upload(client, captioned_form(tmp_path / "form.pdf"), "Invented.pdf")
    conn = (await client.get("/api/connections")).json()[0]["id"]
    chat = (
        await client.post(
            "/api/chats",
            json={"connection_id": conn, "model_id": "fake-tools", "web_enabled": False},
        )
    ).json()
    response = await client.post(
        f"/api/chats/{chat['id']}/messages",
        json={"content": "#agent:form Fill this in.", "attachment_ids": [attachment["id"]]},
    )
    run = await finish(app, response.json())
    tool_text = [m for m in model_calls(runtime)[-1]["messages"] if m["role"] == "tool"]
    listed = tool_text[0]["content"]
    assert '1. [text] Line 1 (page 1) · printed: "Applicant name"' in listed
    assert "3. [text] City (page 1)\n" in listed  # Nothing printed beyond its label.
    assert "7. [radio] Did you have a foreign account? (page 1) · options: 1 (Yes), 2 (No)" in (
        listed
    )
    drafts = (await client.get(f"/api/forms/drafts?message_id={run.message.id}")).json()
    [field] = drafts[0]["fields"]
    assert (field["name"], field["value"], field["options"], field["option_labels"]) == (
        "c1_3",
        "2",  # The form's own code for "No".
        ["1", "2"],
        ["Yes", "No"],
    )
    saved = await client.post(
        f"/api/forms/drafts/{drafts[0]['id']}/save",
        json={"values": [{"name": "c1_3", "value": "2"}]},
    )
    assert (saved.json()["status"], saved.json()["filled"]) == ("saved", 1)


async def test_the_card_marks_values_to_check(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    tmp_path: Path,
) -> None:
    app, client, runtime = chat_app
    labels = ["Wages, tips, other compensation", "Employer identification number (EIN)"]
    form = await upload(client, text_form(tmp_path / "form.pdf", labels), "Invented wages.pdf")
    w2 = tmp_path / "synthetic-w2.txt"
    w2.write_text("Invented W-2\nBox 1 wages: 54,312.09\nBox b EIN: 12-3456789\n")
    document = await upload(client, w2, "synthetic-w2.txt")
    conn = (await client.get("/api/connections")).json()[0]["id"]
    chat = (
        await client.post(
            "/api/chats",
            json={"connection_id": conn, "model_id": "fake-tools", "web_enabled": False},
        )
    ).json()
    response = await client.post(
        f"/api/chats/{chat['id']}/messages",
        json={
            "content": "#agent:form Fill it from my W-2.",
            "attachment_ids": [form["id"], document["id"]],
        },
    )
    run = await finish(app, response.json())
    drafts = (await client.get(f"/api/forms/drafts?message_id={run.message.id}")).json()
    assert [(f["label"], f["value"], f["check"]) for f in drafts[0]["fields"]] == [
        (labels[0], "54,321.09", "not found in synthetic-w2.txt"),  # The W-2 says 54,312.09.
        (labels[1], "12-345678", "an EIN has 9 digits"),
    ]
    tool_text = [m for m in model_calls(runtime)[-1]["messages"] if m["role"] == "tool"]
    assert (
        "Marked for a second look on the card: 1 (Wages, tips, other compensation): not found "
        "in synthetic-w2.txt; 2 (Employer identification number (EIN)): an EIN has 9 digits."
    ) in tool_text[1]["content"]


async def test_reading_a_form_closes_the_web_for_the_answer(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    tmp_path: Path,
) -> None:
    app, client, runtime = chat_app
    attachment = await upload(client, synthetic_form(tmp_path / "form.pdf"))
    conn = (await client.get("/api/connections")).json()[0]["id"]
    chat = (
        await client.post(
            "/api/chats",
            json={"connection_id": conn, "model_id": "fake-tools", "web_enabled": True},
        )
    ).json()
    response = await client.post(
        f"/api/chats/{chat['id']}/messages",
        json={"content": "#agent:formweb Check the rules.", "attachment_ids": [attachment["id"]]},
    )
    run = await finish(app, response.json())
    names = [t["function"]["name"] for t in model_calls(runtime)[0]["tools"]]
    assert names[:5] == ["web_search", "read_page", "weather", "form_fields", "fill_form"]
    agent = run.message.agent
    assert agent and [(s.tool, s.status, s.result) for s in agent.steps] == [
        ("form_fields", "done", "5 fields"),
        ("web_search", "failed", "A private form was read"),
    ]

    # Later answers in the chat keep the form tools while the form is attached.
    plain = await client.post(
        f"/api/chats/{chat['id']}/messages",
        json={"content": "#agent:direct Hello.", "parent_id": run.message.id},
    )
    await finish(app, plain.json())
    assert "form_fields" in [t["function"]["name"] for t in model_calls(runtime)[-1]["tools"]]


async def test_a_pdf_without_fields_is_not_kept(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    tmp_path: Path,
) -> None:
    app, client, _ = chat_app
    plain = tmp_path / "plain.pdf"
    reader = PdfReader(synthetic_form(tmp_path / "with.pdf"))
    stripped = PdfWriter()
    stripped.add_page(reader.pages[0])
    if "/Annots" in stripped.pages[0]:
        del stripped.pages[0]["/Annots"]
    with plain.open("wb") as output:
        stripped.write(output)
    attachment = await upload(client, plain, "Synthetic letter.pdf")
    assert attachment["document"]["form_fields"] == 0
    assert not (app.state.config.data_dir / "attachments" / f"{attachment['id']}.pdf").exists()


async def test_removing_an_unsent_form_removes_its_kept_copy(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    tmp_path: Path,
) -> None:
    app, client, _ = chat_app
    attachment = await upload(client, synthetic_form(tmp_path / "form.pdf"), "Synthetic form.pdf")
    kept = app.state.config.data_dir / "attachments" / f"{attachment['id']}.pdf"
    assert kept.is_file()
    assert (await client.delete(f"/api/attachments/{attachment['id']}")).status_code == 204
    assert not kept.exists()
    # An id that isn't an attachment never reaches the files.
    assert (await client.delete("/api/attachments/not-an-attachment")).status_code == 404
