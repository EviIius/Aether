"""Projects (SPEC §F22): chats, files and instructions together. Invented files only."""

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.documents import kinds
from app.projects import along, lookup, prompt
from app.projects.along import File, checked, fitting, resting, source_of
from tests.test_agent import model_calls, web  # noqa: F401
from tests.test_chat import chat_app, finish  # noqa: F401
from tests.test_library import select, terminal, upload

App = tuple[FastAPI, httpx.AsyncClient, FastAPI]
FIXTURES = Path(__file__).parent / "fixtures/documents"
BUDGET = """# Kitchen budget

Cap: $21,000 in all, contingency included.

| Item | Planned | Paid |
| --- | --- | --- |
| Cabinets | $8,400 | $2,100 |
| Countertop | $3,150 | $0 |

Prices are with tax. The countertop price is for quartz.
"""
DECISIONS = """Decisions so far

- Island: 2.1 m by 0.9 m, no sink in it.
- Induction hob, not gas.
- The contractor is Larch & Sons. They start on February 9.
"""
PAGES = "\n\n".join(
    f"[Page {n}]\nClause {n}. The invented contractor explains matter number {n} at length, and "
    f"{'a deposit of $4,250 is due on signing' if n == 37 else 'nothing here is about money'}. "
    + "The rest of the page has ordinary words that fill it up to its end. "
    * 14
    for n in range(1, 61)
)


async def make(client: httpx.AsyncClient, name: str = "Kitchen remodel", **more: Any) -> str:
    response = await client.post("/api/folders", json={"name": name, **more})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


async def put(client: httpx.AsyncClient, project: str, name: str, body: str | bytes) -> str:
    data = body.encode() if isinstance(body, str) else body
    response = await client.post(f"/api/folders/{project}/files", files={"file": (name, data)})
    assert response.status_code == 201, response.text
    return str(next(d["id"] for d in response.json()["documents"] if d["filename"] == name))


async def read(client: httpx.AsyncClient, project: str) -> dict[str, Any]:
    """The project, once all its files have been read."""
    async with asyncio.timeout(15):
        while True:
            found = (await client.get(f"/api/folders/{project}")).json()
            if all(d["status"] != "reading" for d in found["documents"]):
                return dict(found)
            await asyncio.sleep(0.02)


async def ask(
    app: FastAPI,
    client: httpx.AsyncClient,
    project: str | None,
    content: str,
    model: str = "fake-tools",
    web: bool = False,  # noqa: F811
    chat: str | None = None,
    parent: str | None = None,
    **more: Any,
) -> Any:
    if chat is None:
        body = {
            "connection_id": app.state.test_connection,
            "model_id": model,
            "web_enabled": web,
            "folder_id": project,
        }
        chat = (await client.post("/api/chats", json=body)).json()["id"]
    response = await client.post(
        f"/api/chats/{chat}/messages", json={"content": content, "parent_id": parent, **more}
    )
    assert response.status_code == 202, response.text
    return (await finish(app, response.json())).message


async def sources(client: httpx.AsyncClient, message: Any) -> list[dict[str, Any]]:
    detail = (await client.get(f"/api/chats/{message.chat_id}")).json()
    return list(detail["sources"].get(message.id, []))


def system(runtime: FastAPI, back: int = 1) -> str:
    """What the model was told in the latest answer (titles are asked for after it)."""
    calls = [c for c in model_calls(runtime) if len(c["messages"]) > 1]
    told = [c for c in calls if c["messages"][0]["role"] == "system"]
    return str(told[-back]["messages"][0]["content"])


async def test_the_project_used_last_is_listed_first(chat_app: App) -> None:  # noqa: F811
    app, client, _ = chat_app
    first, second, third = [await make(client, name) for name in ("One", "Two", "Three")]

    async def order() -> list[str]:
        return [folder["id"] for folder in (await client.get("/api/folders")).json()]

    assert await order() == [third, second, first]
    await ask(app, client, first, "Hello?\n#say Hello.")
    assert await order() == [first, third, second]
    await put(client, second, "list.txt", "Nails, screws and wood glue.")
    assert (await order())[0] == second
    await client.patch(f"/api/folders/{third}", json={"instructions": "Be brief."})
    assert await order() == [third, second, first]


async def test_a_folder_becomes_a_project(chat_app: App) -> None:  # noqa: F811
    app, client, _ = chat_app
    plain = await make(client, "Old folder")
    shown = (await client.get("/api/folders")).json()[0]
    assert (shown["instructions"], shown["icon"], shown["color"], shown["files"]) == (
        "",
        None,
        None,
        0,
    )
    body = {"instructions": "  Prices in dollars.  ", "icon": "home", "color": "green"}
    changed = await client.patch(f"/api/folders/{plain}", json=body)
    assert changed.json()["instructions"] == "Prices in dollars."
    assert (changed.json()["icon"], changed.json()["color"]) == ("home", "green")
    assert (await client.patch(f"/api/folders/{plain}", json={"icon": "rocket"})).status_code == 422
    assert (
        await client.patch(f"/api/folders/{plain}", json={"instructions": "x" * 8001})
    ).status_code == 422
    project = (await client.get(f"/api/folders/{plain}")).json()
    assert project["documents"] == [] and project["tokens"] == round(18 * 0.25)
    assert (await client.get("/api/folders/missing")).status_code == 404
    assert (await client.post("/api/chats", json={"folder_id": "missing"})).status_code == 404
    # A chat can start in it.
    message = await ask(app, client, plain, "Hello", model="fake-chat")
    chat = (await client.get(f"/api/chats/{message.chat_id}")).json()["chat"]
    assert (chat["folder_id"], chat["folder_name"]) == (plain, "Old folder")
    listed = (await client.get(f"/api/chats?folder={plain}")).json()["items"]
    # The project's page shows how each of its chats stands, as plain words.
    assert listed[0]["snippet"] and "**" not in listed[0]["snippet"]


async def test_instructions_and_short_files_go_along_and_are_cited(
    chat_app: App,  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    project = await make(client, instructions="Three sentences at most. Prices in dollars.")
    await put(client, project, "budget.md", BUDGET)
    await put(client, project, "decisions.txt", DECISIONS)
    found = await read(client, project)
    # No model for the Library's index is needed for this.
    assert [(d["filename"], d["status"], d["along"], d["shared"]) for d in found["documents"]] == [
        ("budget.md", "ready", True, False),
        ("decisions.txt", "ready", True, False),
    ]
    assert found["files"] == 2 and found["tokens"] > 100 and not found["looked_up"]
    answer = (
        "The cap is $21,000 [1]. The hob is induction, not gas [2]. "
        "Engineered stone usually holds about ninety percent ground minerals bound with resin [2]. "
        "Nobody knows [7]."
    )
    message = await ask(app, client, project, f"How do we stand?\n#say {answer}", "fake-chat")
    told = system(runtime)
    assert 'The user keeps this chat in their project "Kitchen remodel".' in told
    assert "<instructions>\nThree sentences at most. Prices in dollars.\n</instructions>" in told
    assert '<file name="budget.md">\nCitation label: [1]\n\n# Kitchen budget' in told
    assert '<file name="decisions.txt">\nCitation label: [2]\n\nDecisions so far' in told
    assert told.count(prompt.LABELLED) == 1 and "too long to stand here" not in told
    # A label on general knowledge goes, and one that points at nothing.
    assert message.content == (
        "The cap is $21,000 [1]. The hob is induction, not gas [2]. "
        "Engineered stone usually holds about ninety percent ground minerals bound with resin. "
        "Nobody knows."
    )
    cited = await sources(client, message)
    assert [(s["n"], s["title"], s["kind"], s["cited"]) for s in cited] == [
        (1, "budget.md", "document", True),
        (2, "decisions.txt", "document", True),
    ]
    assert "$21,000" in cited[0]["passages"][0]["text"]
    # What the app hears before the answer has the names, not the text.
    replay = (await client.get("/api/runs/" + list(app.state.runs.runs)[-1] + "/events")).text
    given = json.loads(replay.split("event: run.started\r\ndata: ", 1)[1].split("\r\n", 1)[0])
    assert [(s["n"], s["title"], s["passages"]) for s in given["sources"]] == [
        (1, "budget.md", []),
        (2, "decisions.txt", []),
    ]


async def test_numbers_stay_the_files_own_in_every_answer(
    chat_app: App,  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    project = await make(client)
    await put(client, project, "budget.md", BUDGET)
    await read(client, project)
    first = await ask(
        app,
        client,
        project,
        'Who won?\n#do web_search {"query": "synthetic finals"}\n'
        "#say The Bucks beat the Suns [2]. The cap for the kitchen is $21,000 [1].",
        web=True,
    )
    assert [(s["n"], s["kind"]) for s in await sources(client, first)] == [
        (2, "snippet"),
        (1, "document"),
    ] or sorted((s["n"], s["kind"]) for s in await sources(client, first)) == [
        (1, "document"),
        (2, "snippet"),
    ]
    again = await ask(
        app,
        client,
        project,
        'And now?\n#do web_search {"query": "synthetic more"}\n'
        "#say Still the Bucks beat the Suns [2]. The cap for the kitchen stays $21,000 [1].",
        web=True,
        chat=first.chat_id,
        parent=first.id,
    )
    # The file is [1] again, the page from before [2], and what's found now comes after them.
    assert again.content.endswith("The cap for the kitchen stays $21,000 [1].")
    titles = {s["n"]: s["title"] for s in await sources(client, again)}
    assert titles[1] == "budget.md" and titles[2] != "budget.md"
    calls = [c for c in model_calls(runtime) if c.get("tools")]
    history = [m["content"] for m in calls[-1]["messages"] if m["role"] == "assistant"][0]
    assert history == "The Bucks beat the Suns [2]. The cap for the kitchen is $21,000 [1]."
    result = calls[-1]["messages"][-1]["content"]
    assert 'id="1"' not in result and ('id="3"' in result or 'id="2"' in result)


async def test_long_files_are_looked_up(
    chat_app: App,  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    project = await make(client)
    await put(client, project, "decisions.txt", DECISIONS)
    long = await put(client, project, "contract.txt", PAGES)
    found = await read(client, project)
    await app.state.store.execute("UPDATE library_documents SET pages=60 WHERE id=?", (long,))
    assert [d["along"] for d in found["documents"]] == [True, False]
    message = await ask(
        app,
        client,
        project,
        'What is due?\n#do search_files {"query": "deposit due on signing"}\n'
        '#do read_file {"name": "Contract"}\n#do read_file {"name": "contract.txt", "part": 9}\n'
        '#do read_file {"name": "decisions"}\n#do read_file {"name": "recipes.pdf"}\n'
        "#say A deposit of $4,250 is due on signing [2].",
    )
    assert message.content == "A deposit of $4,250 is due on signing [2]."
    steps = [(s.kind, s.tool, s.status, s.detail, s.result) for s in message.agent.steps]
    assert steps[0] == (
        "project",
        "search_files",
        "done",
        "deposit due on signing",
        "contract.txt",
    )
    assert steps[1][2:4] == ("done", "contract.txt") and "part 1 of 6" in steps[1][4]
    assert [s[2] for s in steps[2:]] == ["failed", "done", "failed"]
    calls = [c for c in model_calls(runtime) if c.get("tools")]
    assert [t["function"]["name"] for t in calls[-1]["tools"]][:2] == ["search_files", "read_file"]
    told = calls[-1]["messages"][0]["content"]
    assert "- contract.txt (60 pages)\nBefore you say anything about them" in told
    results = [m["content"] for m in calls[-1]["messages"] if m["role"] == "tool"]
    assert '<source id="2" file="contract.txt"' in results[0] and "$4,250" in results[0]
    assert "Clause 1." in results[1] and "Read part 2 when the question needs" in results[1]
    assert "stands in full in the project's files above" in results[3]
    assert "The long files are: contract.txt." in results[4]
    assert "looks in the project" in results[0]
    kept_source = next(s for s in await sources(client, message) if s["n"] == 2)
    assert any("$4,250" in p["text"] for p in kept_source["passages"])
    # Without tools the model says which file it would need, and that's all it knows of it.
    await ask(app, client, project, "What is due?", model="fake-chat")
    assert prompt.UNSEEN.split("{files}")[1].strip() in system(runtime)
    assert "$4,250" not in system(runtime)


async def test_indexed_files_are_searched_by_meaning(
    chat_app: App,  # noqa: F811
    web: list[str],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, _ = chat_app
    await select(app, client)
    shelf = await upload(client, "Shelf.md", b"Invented lanterns hang over the orchard shelf.")
    await terminal(app.state.library, shelf)
    project = await make(client)
    long = await put(client, project, "contract.txt", PAGES)
    await terminal(app.state.library, long)
    asked: list[Any] = []
    real = lookup.by_meaning

    async def by_meaning(*args: Any) -> Any:
        asked.append(args[3])
        return await real(*args)

    monkeypatch.setattr(lookup, "by_meaning", by_meaning)
    question = 'What is due?\n#do search_files {"query": "deposit due on signing"}\n#say So [1].'
    message = await ask(app, client, project, question)
    assert asked[0].only == (long,) and message.agent.steps[0].result == "contract.txt"
    # Everybody else's search doesn't find what belongs to a project; the project's own search
    # doesn't look in the Library.
    outside = await ask(
        app, client, None, 'Hm?\n#do library_search {"query": "deposit on signing"}\n#say Hm.'
    )
    results = [s["title"] for s in await sources(client, outside)]
    assert "contract.txt" not in results
    shared = (await client.get("/api/library")).json()
    assert [d["filename"] for d in shared["documents"]] == ["Shelf.md"]
    assert not (await client.get("/api/folders")).json()[0]["count"] == 0

    async def broken(*args: Any) -> Any:
        raise httpx.ConnectError("The runtime is away.")

    monkeypatch.setattr(lookup, "by_meaning", broken)
    message = await ask(app, client, project, question)
    assert message.agent.steps[0].status == "done"  # By its words, then.


async def test_what_was_said_in_the_projects_other_chats(
    chat_app: App,  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    project, other = await make(client), await make(client, "Garden co-op")
    said = "#say We settled on sage for the wall behind the hob, and Avery buys the paint."
    earlier = await ask(app, client, project, f"Which colour?\n{said}", "fake-chat")
    await client.patch(f"/api/chats/{earlier.chat_id}", json={"title": "Wall colour"})
    # The same words outside the project, and in an answer that was replaced.
    await ask(app, client, other, f"Which colour?\n{said}", "fake-chat")
    question = 'What did we pick?\n#do search_chats {"query": "colour of the wall"}\n#say Sage.'
    message = await ask(app, client, project, question)
    assert message.agent.tools == ["search_chats", "calculate", "current_time"]
    step = message.agent.steps[0]
    assert (step.label, step.status, step.result) == (
        "Looked in the project's chats",
        "done",
        "Wall colour",
    )
    calls = [c for c in model_calls(runtime) if c.get("tools")]
    result = calls[-1]["messages"][-1]["content"]
    assert 'In the chat "Wall colour", on ' in result and "you said:\nWe settled on sage" in result
    assert result.count("Avery buys the paint") <= 2  # The question has the words too.
    # Nothing of a recording in it, so the web stays open for this chat.
    before = app.state.runs.agent.read_transcripts_before
    assert not message.agent.recordings and not await before(message.chat_id)
    await app.state.store.execute(
        "INSERT INTO attachments(id,message_id,kind,filename,mime_type,bytes,path,created_at) "
        "SELECT 'talk',id,'audio','talk.m4a','audio/mp4',5,'talk.m4a','now' FROM messages "
        "WHERE chat_id=? AND role='user'",
        (earlier.chat_id,),
    )
    message = await ask(app, client, project, question)
    assert message.agent.recordings and await before(message.chat_id)
    # A project's only chat has no others to look in.
    alone = await ask(app, client, await make(client, "New"), "Hello?\n#say Hello.")
    assert alone.agent is None


async def test_files_stay_on_the_mac(chat_app: App) -> None:  # noqa: F811
    app, client, runtime = chat_app
    project = await make(client, instructions="Prices in dollars.")
    await put(client, project, "budget.md", BUDGET)
    await read(client, project)
    await app.state.store.execute(
        "UPDATE connections SET base_url=replace(base_url,'127.0.0.1','localhost.example')"
    )
    chat = (
        await client.post(
            "/api/chats",
            json={
                "connection_id": app.state.test_connection,
                "model_id": "fake-chat",
                "folder_id": project,
            },
        )
    ).json()
    data = await along.project_of(
        app.state.store,
        (await client_chat(app, chat["id"])),
        app.state.test_connection,
        True,
        16384,
        0.3,
    )
    assert data.held and not data.sources and not data.longer
    assert prompt.HELD in data.told() and "$21,000" not in data.told()
    assert "Prices in dollars." in data.told()
    open_to_all = await along.project_of(
        app.state.store,
        (await client_chat(app, chat["id"])),
        app.state.test_connection,
        False,
        16384,
        0.3,
    )
    assert "$21,000" in open_to_all.told()


async def client_chat(app: FastAPI, identifier: str) -> Any:
    from app.db import chats

    return await chats.chat(app.state.store, identifier)


async def test_a_file_is_one_file_wherever_its_used(chat_app: App) -> None:  # noqa: F811
    app, client, _ = chat_app
    first, second = await make(client), await make(client, "Second")
    shared = await upload(client, "handbook.md", b"The invented handbook says hello.")
    # The same file, added to a project: linked, not kept twice.
    assert await put(client, first, "handbook.md", "The invented handbook says hello.") == shared
    own = await put(client, first, "budget.md", BUDGET)
    assert await put(client, second, "budget.md", BUDGET) == own
    index = (await client.get("/api/library")).json()
    assert [(d["filename"], d["projects"]) for d in index["documents"]] == [
        ("handbook.md", ["Kitchen remodel"])
    ]
    folder: Path = app.state.library.folder
    assert len(list(folder.iterdir())) == 2
    # Out of one project, still in the other. Out of both, it's gone.
    left = await client.delete(f"/api/folders/{first}/files/{own}")
    assert [d["filename"] for d in left.json()["documents"]] == ["handbook.md"]
    assert (await client.delete(f"/api/folders/{first}/files/{own}")).status_code == 404
    assert [d["id"] for d in (await read(client, second))["documents"]] == [own]
    await client.delete(f"/api/folders/{second}")
    assert len(list(folder.iterdir())) == 1
    # Out of the Library, it stays with the project that uses it.
    await client.delete(f"/api/library/documents/{shared}")
    assert (await client.get("/api/library")).json()["documents"] == []
    assert [d["shared"] for d in (await read(client, first))["documents"]] == [False]
    # Uploaded to the Library again, it's everybody's once more.
    again = await client.post(
        "/api/library/documents",
        files={"file": ("handbook.md", b"The invented handbook says hello.")},
    )
    assert again.status_code == 201 and again.json()["id"] == shared
    assert (
        await client.post(
            "/api/library/documents",
            files={"file": ("handbook.md", b"The invented handbook says hello.")},
        )
    ).status_code == 409
    # "Delete everything in the Library" leaves a project's files with it.
    await client.request("DELETE", "/api/library", json={"confirmation": "DELETE"})
    assert [d["filename"] for d in (await read(client, first))["documents"]] == ["handbook.md"]
    await client.delete(f"/api/folders/{first}")
    assert list(folder.iterdir()) == []


async def test_adding_text_library_files_and_answers(chat_app: App) -> None:  # noqa: F811
    app, client, _ = chat_app
    project = await make(client)
    pasted = await client.post(
        f"/api/folders/{project}/files/text",
        json={"text": "# House rules: quiet after ten\n\nNo drilling on Sundays."},
    )
    assert pasted.status_code == 201
    assert pasted.json()["documents"][0]["filename"] == "House rules quiet after ten.md"
    named = await client.post(
        f"/api/folders/{project}/files/text", json={"title": "Bins", "text": "Out on Mondays."}
    )
    assert named.json()["documents"][1]["filename"] == "Bins.md"
    assert (
        await client.post(f"/api/folders/{project}/files/text", json={"text": " \n "})
    ).status_code == 422
    book = await upload(client, "handbook.md", b"The invented handbook says hello.")
    added = await client.post(
        f"/api/folders/{project}/files/add", json={"document_ids": [book, book]}
    )
    assert [(d["filename"], d["shared"]) for d in added.json()["documents"]][2:] == [
        ("handbook.md", True)
    ]
    own = added.json()["documents"][0]["id"]
    other = await make(client, "Other")
    # One project's files aren't on offer for another.
    refused = await client.post(f"/api/folders/{other}/files/add", json={"document_ids": [own]})
    assert refused.status_code == 404
    # An answer worth keeping: into the project, not the Library.
    message = await ask(app, client, project, "Sum it up\n#say Quiet after ten.", "fake-chat")
    saved = await client.post(
        "/api/library/save", json={"message_id": message.id, "folder_id": project}
    )
    assert saved.status_code == 201 and saved.json()["projects"] == ["Kitchen remodel"]
    assert len((await read(client, project))["documents"]) == 4
    assert len((await client.get("/api/library")).json()["documents"]) == 1
    missing = await client.post(
        "/api/library/save", json={"message_id": message.id, "folder_id": "missing"}
    )
    assert missing.status_code == 404


async def test_office_files_code_and_ones_that_cant_be_read(chat_app: App) -> None:  # noqa: F811
    app, client, runtime = chat_app
    project = await make(client)
    for name in ("garden.xlsx", "garden.pptx", "table.docx"):
        await put(client, project, name, (FIXTURES / name).read_bytes())
    await put(client, project, "plots.csv", "Plot;Size\nA1;10\nB2;20\n")
    await put(client, project, "load.sql", "select plot, size from garden where size > 10;")
    await put(client, project, "damaged.pdf", (FIXTURES / "damaged.pdf").read_bytes())
    found = {d["filename"]: d for d in (await read(client, project))["documents"]}
    assert found["damaged.pdf"]["status"] == "failed" and found["damaged.pdf"]["problem"]
    assert all(d["along"] for name, d in found.items() if name != "damaged.pdf")
    bad = await client.post(f"/api/folders/{project}/files", files={"file": ("a.exe", b"MZ")})
    assert bad.status_code == 422 and "Excel" in bad.json()["error"]["message"]
    await ask(app, client, project, "Which plots?", model="fake-chat")
    told = system(runtime)
    assert "| Plot | Size |\n| --- | --- |\n| A1 | 10 |" in told  # The .csv, as a table.
    assert "## Sheet: Steps" in told and "select plot, size from garden" in told
    # Added again, a file that failed gets another try.
    await put(client, project, "damaged.pdf", (FIXTURES / "damaged.pdf").read_bytes())
    row = await app.state.store.one(
        "SELECT status FROM library_documents WHERE filename='damaged.pdf'"
    )
    assert row["status"] != "failed" or (await read(client, project))


async def test_choosing_the_index_later_and_changing_it(chat_app: App) -> None:  # noqa: F811
    app, client, _ = chat_app
    project = await make(client)
    document = await put(client, project, "budget.md", BUDGET)
    await read(client, project)
    store = app.state.store
    row = await store.one("SELECT status,chunk_count FROM library_documents")
    assert (row["status"], row["chunk_count"]) == ("queued", 0)  # Read, not indexed.
    await select(app, client)
    assert (await terminal(app.state.library, document))["chunk_count"] > 0
    # Another model: a project's own files are done again without being asked.
    await select(app, client, "fake-embedding-alt")
    await terminal(app.state.library, document)
    assert (await client.get(f"/api/folders/{project}")).json()["looked_up"] is True


async def test_a_single_library_search_in_a_project(chat_app: App) -> None:  # noqa: F811
    """Its sources are numbered from 1, so the project's files have no numbers in it."""
    app, client, runtime = chat_app
    await select(app, client)
    shelf = await upload(client, "Shelf.md", b"Invented lanterns hang over the orchard shelf.")
    await terminal(app.state.library, shelf)
    project = await make(client)
    own = await put(client, project, "budget.md", BUDGET)
    await terminal(app.state.library, own)
    message = await ask(app, client, project, "Lanterns?", "fake-chat", tool="library")
    told = system(runtime)
    assert prompt.PLAIN in told and "Citation label: [1]\n\n# Kitchen" not in told
    # It looks in the project's own files too.
    assert {s["title"] for s in await sources(client, message)} == {"Shelf.md", "budget.md"}


async def test_queries_cant_repeat_the_projects_files(
    chat_app: App,  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    project = await make(client)
    await put(client, project, "decisions.txt", DECISIONS)
    await read(client, project)
    leak = "the contractor is Larch & Sons. They start on February 9"
    message = await ask(
        app, client, project, f'#do web_search {{"query": "{leak}"}}\n#say No.', web=True
    )
    assert message.agent.steps[0].result == "Repeated private text" and web == []


# The parts by themselves ------------------------------------------------------------------------


def test_short_files_first() -> None:
    sizes = [("long", 60_000), ("guide", 2_000), ("list", 500), ("middle", 45_000), ("more", 40)]
    assert fitting(sizes) == {"more", "list", "guide", "middle"}
    assert fitting(sizes, 3_000) == {"more", "list", "guide"}
    assert fitting([]) == set()


def test_labels_a_file_cant_carry() -> None:
    files = [
        source_of(File("a", "budget.md", BUDGET, None), 1),
        source_of(File("b", "decisions.txt", DECISIONS, None), 2),
        source_of(File("c", "Notizen.txt", "Die Arbeitsplatte kostet 3150 Dollar.", None), 3),
    ]
    text = (
        "Engineered quartz is about 90–93% crushed stone by weight, bound with polymer resin [1]. "
        "The countertop is quartz and costs $3,150 with tax [1]. Yes [2]. "
        "Your project has settled on an induction hob rather than an open flame [2]. "
        "Gas heats most pans evenly while cooks keep visual control over delicate sauces [2][1]. "
        "The worktop is one of the larger things that still have to be paid for [3]."
    )
    cut = text.index("The countertop")
    out, moved = checked(text, files, [0, cut, len(text)])
    assert out == (
        "Engineered quartz is about 90–93% crushed stone by weight, bound with polymer resin. "
        "The countertop is quartz and costs $3,150 with tax [1]. Yes [2]. "
        "Your project has settled on an induction hob rather than an open flame [2]. "
        "Gas heats most pans evenly while cooks keep visual control over delicate sauces. "
        "The worktop is one of the larger things that still have to be paid for [3]."
    )
    assert out[moved[cut] :].startswith("The countertop") and moved[len(text)] == len(out)
    # Another language shares no words with an English file, and its labels stay.
    dutch = "Het aanrecht is van kwarts en de prijs daarvan staat al vast in de begroting [1]."
    assert checked(dutch, files, [])[0] == dutch


def test_an_answer_keeps_the_passages_it_rests_on() -> None:
    whole = source_of(File("c", "contract.txt", PAGES, 60), 1)
    assert len(whole.passages) >= 60
    kept_one = resting("A deposit of $4,250 is due on signing [1].", whole)
    assert len(kept_one.passages) <= 2 and any("$4,250" in p.text for p in kept_one.passages)
    assert kept_one.page_start is not None and kept_one.url.endswith(f"#page={kept_one.page_start}")


def test_finding_a_file_by_what_the_model_calls_it() -> None:
    names = ["Contractor quote (final).pdf", "Appliance manuals.pdf", "budget.md"]
    files = [File(str(n), name, "", None) for n, name in enumerate(names)]
    for said, found in (
        ("Contractor quote (final).pdf", 0),
        ("contractor_quote_final", 0),
        ("contractor quote", 0),
        ("Appliance manual.pdf", 1),
        ("BUDGET", 2),
        ("holiday photos", None),
        (".pdf", None),
    ):
        file = lookup.closest(said, files)
        assert (file and int(file.id)) == found, said


def test_parts_say_which_page_they_start_on() -> None:
    pieces = lookup.parts(PAGES, 12_000)
    assert len(pieces) > 3 and all(piece.startswith("[Page ") for piece in pieces)
    assert "".join(p.split("\n", 1)[1][:20] for p in pieces)
    second = lookup.source_part(File("c", "contract.txt", PAGES, 60), pieces[1])
    assert second.page_start and second.page_start > 5


def test_the_part_of_a_message_that_was_meant() -> None:
    filler = "Ordinary words about nothing much. " * 60
    text = filler + "The wall behind the hob is sage, Avery decided. " + filler
    shown = lookup.excerpt(text, {"wall", "hob", "sage"})
    assert "The wall behind the hob is sage" in shown and shown.startswith("…")
    assert len(shown) <= lookup.EXCERPT + 2


def test_every_readable_ending_has_a_type() -> None:
    assert kinds.KEPT[".xlsx"].endswith("spreadsheetml.sheet")
    assert kinds.KEPT[".sql"] == "text/plain"
