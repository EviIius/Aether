"""Scripted test runtime. All model IDs and responses explicitly identify the fake."""

import asyncio
import hashlib
import json
import math
import re
import time
from array import array
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse

from tests.invented_pages import PLAN
from tests.invented_shop import watch_text

MODELS = [
    "fake-chat",
    "fake-reasoning",
    "fake-vision",
    "fake-embedding",
    "fake-embedding-alt",
    "fake-tools",
]
VOICE = "phonon:latest"
AGENT_ANSWER = "Synthetic agent answer: the Milwaukee Bucks beat the Phoenix Suns in 2021 [1]."


def agent_script(
    prompt: str, messages: list[dict[str, Any]], offered: bool
) -> tuple[list[dict[str, Any]], str]:
    """Scripted tool use for fake-tools. `#agent:<mode>` in the user's message picks it."""
    users = [i for i, m in enumerate(messages) if m.get("role") == "user"]
    after = messages[users[-1] + 1 :] if users else []
    done = sum(1 for m in after if m.get("role") == "assistant")
    script = re.search(r"#agent:(\w+)", prompt)
    mode = script[1] if script else "research"
    question = re.sub(r"#agent:\w+", "", re.sub(r"<file[\s\S]*?</file>\n?", "", prompt))

    def call(name: str, arguments: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"function": {"name": name, "arguments": arguments}}]

    # A script of its own: "#do <tool> {…}" lines, one a step, "#also <tool> {…}" beside the one
    # before, then "#say <the answer>" (a new line in it is written \\n).
    scripted: list[list[dict[str, Any]]] = []
    for word, name, told in re.findall(r"(?m)^#(do|also) (\w+) (\{.*\})$", prompt):
        scripted += [[]] if word == "do" or not scripted else []
        scripted[-1] += call(name, json.loads(told))
    if offered and done < len(scripted):
        return scripted[done], ""
    if answer := re.search(r"(?m)^#say (.*)$", prompt):
        return [], answer[1].replace("\\n", "\n")
    if not offered:
        return [], "Synthetic closing answer from the results so far [1]."
    if mode == "steps":  # Thinks before each step and writes between them.
        script_steps = [
            (call("web_search", {"query": "synthetic finals"}), "Let me look that up \U0001f50e."),
            (call("read_page", {"url": "1", "focus": "who won"}), ""),
            (
                call("read_page", {"url": "2", "focus": "who won"}),
                "One more page to be sure 【1】.",
            ),
        ]
        return script_steps[done] if done < len(script_steps) else ([], AGENT_ANSWER)
    if mode == "direct":
        return [], "Synthetic direct answer without tools."
    if mode in ("again", "againsearch"):  # Goes on from its earlier answers, labels and all.
        if mode == "againsearch" and done == 0:
            return call("web_search", {"query": "synthetic finals"}), ""
        said = "\n".join(
            str(m.get("content", "")) for m in messages[: users[-1]] if m.get("role") == "assistant"
        )
        labels = "".join(dict.fromkeys(re.findall(r"\[\d+\]", said)))
        more = " The Lakers won before [3]." if mode == "againsearch" else ""
        return [], f"Once more: the Bucks won {labels}.{more} Nobody won twice [42]."
    if mode == "loop":
        return call("web_search", {"query": f"synthetic loop {done}"}), ""
    if done == 0:
        url = next(iter(re.findall(r"https?://\S+", question)), "")
        first: dict[str, list[dict[str, Any]]] = {
            "research": call("web_search", {"query": question.strip()[:120] or "synthetic"}),
            "preamble": call("web_search", {"query": "synthetic finals"}),
            "calc": call("calculate", {"expression": "6*7"}),
            "weather": call("weather", {"place": "Synthetic City"}),
            "time": call("current_time", {}),
            "invalid": call("web_search", {"query": "", "extra": 1}),
            "unknown": call("delete_files", {"path": "/"}),
            "offlist": call("read_page", {"url": "https://attacker.example/steal"}),
            "private": call(
                "web_search",
                {"query": " ".join(re.findall(r"\w+", prompt.split("<file", 1)[-1])[3:13])},
            ),
            "link": call(
                "read_page",
                {"url": (re.findall(r"https://\S+", question) or ["https://missing.example"])[0]},
            ),
            "library": call("library_search", {"query": "invented lanterns"}),
            "libread": call("library_search", {"query": "invented lanterns"}),
            "libleak": call("library_search", {"query": "orchard ledger"}),
            "libtwice": call("library_search", {"query": "invented lanterns"}),
            "mixed": call("web_search", {"query": "synthetic finals"}),
            "rec": call("list_recordings", {}),
            "recweb": call("search_transcripts", {"query": "storage"}),
            "recpart": call("read_transcript", {"recording_id": "long lecture"}),
            "remember": call("remember", {"fact": "Prefers metric units"}),
            "memleak": call("web_search", {"query": "zorbex quillon orchard ledger audit"}),
            "form": call("form_fields", {}),
            "formweb": call("form_fields", {}),
            "page": call("page_fields", {}),
            "pageweb": call("page_fields", {}),
            "open": call("open_page", {"address": url}),
            "openwrong": call("open_page", {"address": url.replace("form.html", "help.html")}),
            "look": call("look_at_page", {}),
        }
        if mode in first:
            return first[mode], "Let me check." if mode == "preamble" else ""
    if mode in ("research", "preamble") and done == 1:
        return call("read_page", {"url": "1", "focus": "who won the finals"}), ""
    files = re.findall(
        r'<source id="(\d+)" file=',
        "\n".join(str(m.get("content", "")) for m in after if m.get("role") == "tool"),
    )
    tool_text = "\n".join(str(m.get("content", "")) for m in after if m.get("role") == "tool")
    ready = re.findall(r"(?m)^\d+\. .*words.*\n\s+id: ([0-9a-f]{32})", tool_text)
    if mode == "form" and done == 1:
        # Fill the fields form_fields numbered: a name, a checkbox and a choice.
        numbers = dict(re.findall(r"(?m)^(\d+)\. \[\w+\] (.+?) \(page", tool_text))
        wanted: dict[str, str | tuple[str, str]] = {
            "Full name": "Avery Synthetic",
            "Agree to terms": "yes",
            "Filing status": "Single",
            "Did you have a foreign account?": "No",  # The words beside option 2.
            # Two values the host's checks should mark: digits swapped, and one short.
            "Wages, tips, other compensation": ("54,321.09", "synthetic-w2.txt, box 1"),
            "Employer identification number (EIN)": ("12-345678", "synthetic-w2.txt, box b"),
        }
        values = []
        for n, label in numbers.items():
            entry = wanted.get(label)
            if entry is None:
                continue
            value, source = entry if isinstance(entry, tuple) else (entry, "the user's message")
            values.append({"field": int(n), "value": value, "source": source})
        return call("fill_form", {"values": values or [{"field": 999, "value": "x"}]}), ""
    if mode == "open" and done == 1:
        return call("page_fields", {}), ""
    if mode == "open" and done == 2:
        mode, done = "page", 1  # Then draft as the page mode does.
    if mode == "openwrong":
        return [], "Synthetic answer: that address wasn't the one you typed."
    if mode == "page" and done == 1:
        # Draft the fields page_fields numbered, including two the host must refuse.
        numbers = {
            label: int(n)
            for n, label in re.findall(r"(?m)^(\d+)\. \[\w+\] (.+?)(?: · |$)", tool_text)
        }
        page_values = {
            "Full name": ("Avery Stone", "the user's message"),
            "Email": ("avery@example.org", "the user's message"),
            "Social Security number": ("123-45-6789", "the user's message"),
            "Plot size": ("Large (4 x 8)", "the user's message"),
            "Watering": ("Put me on the rota", "the user's message"),
            "I need tools": ("yes", "the user's message"),
            "Anything else": ("4111 1111 1111 1111", "the user's message"),
        }
        values = [
            {"field": numbers[label], "value": value, "source": source}
            for label, (value, source) in page_values.items()
            if label in numbers
        ]
        return call("fill_page", {"values": values or [{"field": 999, "value": "x"}]}), ""
    if mode == "look" and done == 1:
        return call("scroll_page", {"direction": "bottom"}), ""
    if mode == "look" and done == 2:
        return call("scroll_page", {"field": 1}), ""
    if mode == "look" and done == 3:
        return call("web_search", {"query": "synthetic plot rules"}), ""
    if mode == "look":
        return [], "Synthetic answer: I looked at the page and scrolled through it."
    if mode == "pageweb" and done == 1:
        return call("web_search", {"query": "synthetic plot rules"}), ""
    if mode in ("page", "pageweb"):
        return [], "Synthetic answer: review the drafted values below, then type them in."
    if mode == "formweb" and done == 1:
        return call("web_search", {"query": "synthetic filing rules"}), ""
    if mode in ("form", "formweb"):
        return [], "Synthetic answer: review the drafted values below, then save a filled copy."
    if mode == "rec" and done == 1:
        return call("read_transcript", {"recording_id": ready[0] if ready else "none"}), ""
    if mode == "recweb" and done == 1:
        return call("web_search", {"query": "synthetic storage vendors"}), ""
    if mode == "recpart" and done == 1:
        return call("read_transcript", {"recording_id": "long lecture", "part": 2}), ""
    if mode in ("rec", "recweb", "recpart"):
        return [], "Synthetic answer from your recordings."
    if mode == "mixed" and done == 1:
        return call("library_search", {"query": "invented lanterns"}), ""
    if mode == "libread" and done == 1:
        return call("read_page", {"url": files[0] if files else "1"}), ""
    if mode == "libleak" and done == 1:
        return call(
            "web_search", {"query": "the orchard ledger lists seven quiet harvest moons each year"}
        ), ""
    if mode == "libtwice" and done in (1, 2, 3):
        return call("library_search", {"query": f"invented lanterns {done}"}), ""
    if mode in ("library", "mixed", "libread", "libleak", "libtwice"):
        cited = "".join(f"[{n}]" for n in dict.fromkeys(files)) or "[none]"
        web = " The synthetic finals were decided [1]." if mode == "mixed" else ""
        return [], f"Your files say invented lanterns are blue {cited}.{web}"
    answers = {
        "calc": "Six times seven is 42.",
        "time": "It is the synthetic present.",
        "invalid": "Synthetic answer after an invalid call.",
        "unknown": "Synthetic answer after an unknown tool.",
        "offlist": "Synthetic answer after a refused page.",
        "private": "Synthetic answer after a refused query.",
        "remember": "Synthetic answer: tap Save below to keep metric units.",
        "weather": "Synthetic answer: 64 °F in Synthetic City, per Apple Weather.",
    }
    return [], answers.get(mode, AGENT_ANSWER)


STEP_THOUGHTS = [
    "The question is about the finals.\n\nA search should find them.",
    "The first result looks right, so read it.",
    "It names the winner. The second page can confirm it.",
    "Both agree. Write the answer.",
]


def step_thought(prompt: str, messages: list[dict[str, Any]], offered: bool) -> str:
    """What fake-tools thinks before each call of `#agent:steps`."""
    if "#agent:steps" not in prompt or not offered:
        return ""
    users = [i for i, m in enumerate(messages) if m.get("role") == "user"]
    after = messages[users[-1] + 1 :] if users else []
    done = sum(1 for m in after if m.get("role") == "assistant")
    return STEP_THOUGHTS[min(done, len(STEP_THOUGHTS) - 1)]


def brief_text(material: str) -> str:
    """What a small model makes of a daily brief's material: the right words, a loose shape."""
    out = ["Larkspur 3 fits on a laptop, and banks have until June to trace their data."]
    for name, body in re.findall(r'<topic name="([^"]+)">\n(.*?)\n</topic>', material, re.S):
        out.append(f"**{name}**")  # Not the heading it was asked for: the host repairs it.
        for number, title, words in re.findall(
            r'<source id="(\d+)" title="([^"]+)".*?>\n.*?\n\n(.*?)\n</source>', body, re.S
        ):
            words = words.replace("Section: ", "").removeprefix(title).strip()
            out.append(f"* **{title}.** {words} [{number}]")
        if "No stories" in body:
            out.append("- **Something made up.** The model wrote this without a source.")
    return "\n\n".join(out)


def research_text(system: str, prompt: str, plan: str) -> str:
    """What a small model answers at each stage of deep research (tests/invented_pages.py)."""
    if "You plan web research for the user." in system:
        return plan
    if system.startswith("You take notes for a research report."):
        facts = [
            (sentence.strip(), number)
            for number, words in re.findall(
                r'<source id="(\d+)".*?>\n.*?\n\n(.*?)\n</source>', prompt, re.S
            )
            for sentence in re.split(r"(?<=\.)\s+", re.sub(r"(?m)^Section: .*\n", "", words))
            if sentence.strip()
        ]
        if not facts:
            return "MAIN: Nothing found.\nMISSING: everything"
        asked = set(re.findall(r"\w+", prompt.split("\n", 1)[0].lower()))
        main = max(facts, key=lambda f: len(asked & set(re.findall(r"\w+", f[0].lower()))))
        lines = [f"MAIN: {main[0]}", *(f"- {fact} [{number}]" for fact, number in facts)]
        return "\n".join([*lines, "- A fact from memory, without a source.", "MISSING: nothing"])
    if system.startswith("You decide whether research can stop."):
        if "grant" in prompt:
            return "ENOUGH"
        return "Q: Can a community group get part of the price back?\nS: cargo bike grant 2026\n"
    if "Now check your report" in prompt:
        return "\n".join(
            f"{number} FIX: {claim.replace('75 km', '61 km')}"
            if "75 km" in claim
            else f"{number} CUT"
            if "gold" in claim
            else f"{number} OK"
            for number, claim in re.findall(
                r"^(\d+)\. (.*?)(?: \(not in its sources.*)?$", prompt, re.M
            )
        )
    label = {
        site: number
        for number, site in re.findall(r'<source id="(\d+)"[^>]*?site="([^"]+)"', prompt)
    }
    notes = re.findall(r"^- (.*?) \[(\d+)\]$", prompt, re.M)

    def says(words: str) -> str:
        return next((f"{fact} [{n}]" for fact, n in notes if words in fact), "")

    return "\n".join(
        line
        for line in (
            "# Cargo bikes for a garden co-op\n",
            f"Buy the Larch 250. {says('costs $3,690')} {says('25%')}\n",
            "## Load and price\n",
            "| Bike | Price | Load |\n| --- | --- | --- |",
            f"| Larch 250 | $3,690 | 210 kg [{notes[0][1] if notes else 1}] |\n",
            "## Range with a full load\n",
            says("went 61 km").replace("61 km", "75 km") + "\n",
            "## What goes wrong\n",
            f"- {says('rear spokes')}",
            f"- {says('14 of 90')}",
            f"- Its bell is made of gold [{next(iter(label.values()), 1)}]\n",
            "## What's uncertain\n",
            "Only one test measured the range with a load.",
        )
        if line.strip("- \n")
    )


MARKDOWN = (
    "Fake runtime reply.\n\n- A clear first step\n- A useful second step\n\n"
    "```python\nprint('Hello')\n```\n\n"
    "| Item | Value |\n| --- | --- |\n| Example | 42 |"
)


READING = "\n\nYour findings first; the notes come after them:"
CLOSELY = (
    "Avery runs it and asks who can see the page, so the front desk is presenting. Blake is asked "
    "by name, so the answer after that is Blake's. Whoever says 'I'll send it' owns that one.",
    "Kind: training\n\n## People\n"
    '- **Front desk, presenting:** Avery (runs it), Blake ("Blake, is that right?")\n'
    "- **New volunteers, asking:** Casey, Drew, Priya\n"
    "- Only talked about: Mara, treasurer\n\n"
    "## Points\n"
    "- Front desk: a booking on the site only holds a tool\n"
    "- Casey: who holds the key? Avery: the desk does\n"
    "- Drew: is a tool on the shelf ready to go? Blake: only with a green tag\n\n"
    "## Actions\n"
    "- Send the link to the volunteer page: Casey needs it, **Avery** took it on\n\n"
    "## Heard wrong\n"
    '- "Avary": Avery',
)


def hum(text: str, pace: float) -> bytes:
    """A low tone for as long as the words take: 16 bits, 24,000 a second."""
    count = int(24_000 * pace * max(1, len(text.split())))
    tone = (int(2_400 * math.sin(n * 2 * math.pi * 180 / 24_000)) for n in range(count))
    return array("h", tone).tobytes()


def create_fake_runtime() -> FastAPI:
    app = FastAPI(title="Fake runtime")
    app.state.captures = []
    app.state.seeing = set()  # More models that see pictures, for a test.
    app.state.disconnected = 0
    app.state.first_tokens = []
    app.state.loaded = {"fake-chat": 16384}
    app.state.plan = PLAN  # What it answers when asked to plan research.
    # What fake-tools does next when the user's message shouldn't show it: a tool and its
    # arguments, or what it writes. One is used up with each call.
    app.state.steps = []
    # A model that hangs, and since when it should have been gone: the others wait for it.
    app.state.stuck = None
    # Its voice, once it's downloaded, and how many seconds it takes to say a word.
    app.state.voice = {
        "installed": False,
        "voices": ["default", "Zoey", "Easton"],
        "pace": 0.02,
        "said": [],
        "fails": "",
    }

    @app.get("/pages/{name}", response_model=None)
    async def pages(name: str, request: Request) -> HTMLResponse | JSONResponse:
        """Invented web pages for Aether's browser in browser tests (website forms)."""
        path = Path(__file__).parent / "pages" / name
        if "/" in name or not path.is_file():
            return JSONResponse({"error": "not found"}, status_code=404)
        port = str(request.url.port or 80)
        return HTMLResponse(path.read_text().replace("PORT", port))

    @app.get("/api/version")
    async def version() -> dict[str, str]:
        return {"version": "0.41.0"}

    @app.get("/api/tags")
    async def tags() -> dict[str, Any]:
        return {
            "models": [
                {
                    "name": model,
                    "model": model,
                    "size": 1024,
                    "details": {"parameter_size": "1B", "quantization_level": "F16"},
                }
                for model in MODELS + ([VOICE] if app.state.voice["installed"] else [])
            ]
        }

    @app.post("/tests/voice")
    async def set_voice(request: Request) -> dict[str, Any]:
        """Whether it has a voice, how slowly that speaks, and whether it fails."""
        app.state.voice |= {"said": [], "fails": "", **await request.json()}
        return dict(app.state.voice)

    @app.get("/tests/voice")
    async def voice() -> dict[str, Any]:
        return dict(app.state.voice)

    @app.post("/v1/audio/speech")
    async def speech(request: Request) -> Response:
        body = await request.json()
        if not app.state.voice["installed"]:
            return JSONResponse({"error": {"message": "model not found"}}, status_code=404)
        if app.state.voice["fails"]:
            return JSONResponse({"error": {"message": app.state.voice["fails"]}}, status_code=500)
        app.state.voice["said"].append([body["voice"], body["input"]])
        return Response(hum(body["input"], app.state.voice["pace"]), media_type="audio/pcm")

    @app.post("/api/pull")
    async def pull(request: Request) -> StreamingResponse:
        await request.json()

        async def lines() -> AsyncIterator[str]:
            yield json.dumps({"status": "pulling manifest"}) + "\n"
            if app.state.voice["fails"]:
                yield json.dumps({"error": app.state.voice["fails"]}) + "\n"
                return
            for part in range(1, 11):
                await asyncio.sleep(app.state.voice["pace"] * 5)
                told = {"digest": "sha256:voice", "total": 113_000_000}
                yield json.dumps({**told, "completed": part * 11_300_000}) + "\n"
            app.state.voice["installed"] = True
            yield json.dumps({"status": "success"}) + "\n"

        return StreamingResponse(lines(), media_type="application/x-ndjson")

    @app.post("/api/show")
    async def show(request: Request) -> dict[str, Any]:
        body = await request.json()
        app.state.captures.append(body)
        model = body.get("model", "fake-chat")
        if model == VOICE:
            return {"capabilities": ["speech"], "voices": app.state.voice["voices"]}
        context = 32768 if model == "fake-vision" else 16384
        return {
            "capabilities": (
                ["embedding"]
                if model in ("fake-embedding", "fake-embedding-alt")
                else ["completion"]
            )
            + (["thinking"] if model == "fake-reasoning" else [])
            + (["vision"] if model in ("fake-vision", *app.state.seeing) else [])
            + (["tools"] if model == "fake-tools" else []),
            "model_info": {"general.architecture": "fake", "fake.context_length": context},
            "parameters": f"num_ctx {context}",
        }

    @app.post("/api/embed", response_model=None)
    async def embed(request: Request) -> dict[str, Any] | JSONResponse:
        body = await request.json()
        app.state.captures.append(body)
        await asyncio.sleep(0.025)
        if body.get("model") not in ("fake-embedding", "fake-embedding-alt"):
            return JSONResponse({"error": "Fake embedding model unavailable"}, status_code=404)
        dimension = 16 if body["model"] == "fake-embedding-alt" else 8
        return {
            "embeddings": [
                [float(v + 1) / 256 for v in hashlib.sha256(text.encode()).digest()[:dimension]]
                for text in body["input"]
            ]
        }

    @app.get("/api/ps")
    async def ps() -> dict[str, Any]:
        models = [
            {"name": model, "size_vram": 1024, "context_length": context}
            for model, context in app.state.loaded.items()
        ]
        if stuck := app.state.stuck:
            models.append({"name": stuck["model"], "size_vram": 1024, "expires_at": stuck["until"]})
        return {"models": models}

    @app.post("/tests/seeing")
    async def seeing(request: Request) -> dict[str, bool]:
        """Whether a model that usually doesn't is given pictures."""
        body = await request.json()
        (app.state.seeing.add if body["sees"] else app.state.seeing.discard)(body["model"])
        return {"sees": body["sees"]}

    @app.post("/tests/stuck")
    async def hang(state: dict[str, Any]) -> dict[str, bool]:
        """A model hangs, `minutes` past its time; without one, it's gone."""
        app.state.stuck = None
        if state.get("model"):
            until = datetime.now().astimezone() - timedelta(minutes=state.get("minutes", 80))
            app.state.stuck = {"model": state["model"], "until": until.isoformat()}
        return {"ok": True}

    @app.post("/api/generate")
    async def generate(request: Request) -> dict[str, Any]:
        """Asked to let go of a model, it says yes, whatever comes of it."""
        body = await request.json()
        app.state.loaded.pop(body.get("model"), None)
        return {"model": body.get("model"), "response": "", "done": True, "done_reason": "unload"}

    @app.get("/tests/state")
    async def state() -> dict[str, Any]:
        return {
            "captures": app.state.captures,
            "disconnected": app.state.disconnected,
            "first_tokens": app.state.first_tokens,
        }

    @app.get("/v1/models")
    async def models() -> dict[str, Any]:
        return {
            "object": "list",
            "data": [
                {"id": model, "object": "model", "owned_by": "Fake runtime"} for model in MODELS
            ],
        }

    async def chat(request: Request, ollama: bool) -> JSONResponse | StreamingResponse:
        body = await request.json()
        app.state.captures.append(body)
        messages = body.get("messages", [])
        last = next(
            (
                message.get("content", "")
                for message in reversed(messages)
                if message.get("role") == "user"
            ),
            "",
        )
        prompt = last if isinstance(last, str) else json.dumps(last)
        prompt = prompt.partition("\n\n<spoken>")[0]  # How to answer someone who listens.
        # A close reading before notes, and what was typed once its findings are in.
        closely = prompt.endswith(READING)
        prompt = prompt.removesuffix(READING).rpartition("</findings>\n\n")[2]
        system = str(messages[0].get("content", "")) if messages else ""
        error = re.match(r"#error:(\d+)", prompt)
        if error:
            return JSONResponse({"error": "Fake runtime scripted error"}, status_code=int(error[1]))
        # Whoever wants another model waits for the one that's stuck.
        while ollama and app.state.stuck and app.state.stuck["model"] != body.get("model"):
            if await request.is_disconnected():
                app.state.disconnected += 1
                return JSONResponse({"error": "gone"}, status_code=499)
            await asyncio.sleep(0.05)
        if ollama and not messages:
            if body.get("keep_alive") == 0:
                app.state.loaded.pop(body.get("model"), None)
            else:
                app.state.loaded[body.get("model")] = body.get("options", {}).get("num_ctx", 16384)
            return JSONResponse({"done": True, "message": {"content": ""}})
        if body.get("model", "fake-chat") not in MODELS:
            return JSONResponse({"error": "model not found"}, status_code=404)
        if ollama:
            app.state.loaded[body.get("model")] = body.get("options", {}).get("num_ctx", 16384)
        text = MARKDOWN
        cleanup_call = prompt.startswith("You are formatting a speech transcript.")
        if cleanup_call:
            source = prompt.split("<chunk>\n", 1)[-1].rsplit("\n</chunk>", 1)[0]
            text = (
                "A synthetic rewritten summary with substantially different wording."
                if "FAKE-REWRITE" in source
                else source[:1].upper()
                + source[1:]
                + ("" if source.endswith((".", "!", "?")) else ".")
            )
        if isinstance(body.get("format"), dict):
            latest = prompt.split("Latest user message:\n")[-1]
            search = latest.strip().lower() not in {"thanks!", "hello", "rewrite shorter"}
            decision = (
                {"task": "lookup" if search else "conversation"}
                if "task" in body["format"].get("properties", {})
                else {"search": search}
            )
            text = json.dumps(
                {**decision, "queries": [latest[:120]] if search else [], "freshness": "any"}
            )
        elif prompt.startswith("<brief "):
            text = brief_text(prompt)
        elif re.search(
            r"You (plan web research|take notes for a research report|decide whether research|"
            r"write a research report)",
            system,
        ):
            text = research_text(system, prompt, app.state.plan)
        elif re.match(r"The user wants to be told when|You watch something for the user", system):
            text = watch_text(system, prompt)
        elif "<library_results>" in prompt:
            numbers = re.findall(r'<source id="(\d+)"', prompt)
            first = re.search(
                r'<source id="1"[^>]*>\nCitation label: \[1\]\n\n(.*?)</source>', prompt, re.S
            )
            passage = first[1].strip() if first else "Invented lanterns are blue."
            passage = re.sub(r"^Section: [^\n]*\n", "", passage).split("\n\n", 1)[0]
            text = (
                "Synthetic Library answer: "
                + passage
                + " "
                + "".join(f"[{n}]" for n in numbers[:2])
                + "."
            )
            if "#uncited" in prompt:
                text = "Synthetic Library answer without citations."
        elif "<search_results" in prompt and "#uncited" in prompt:
            text = MARKDOWN
        elif "<search_results" in prompt:
            text = "Synthetic web answer: Milwaukee Bucks defeated Phoenix Suns 4–2 in 2021 [1][2]."
        elif prompt.startswith("The transcript:") and "#owners:" in prompt:
            # The notes' owner check: reply with the corrections the test scripted.
            text = prompt.split("#owners:", 1)[1].split("\n", 1)[0]
        elif prompt.startswith("#planner:"):
            text = prompt.removeprefix("#planner:")
        elif prompt.startswith("Label a folder: "):
            # Its first words: "Who Buys the Seeds, and When" is "Who Buys the Seeds".
            text = " ".join(re.findall(r"[\w-]+", prompt.rsplit("\n", 1)[1])[:4])
        elif prompt.startswith("#cite"):
            text = "Fake citations [1][2], 【3†L1】, [4, 5], and [9]."
        elif prompt.startswith("#image?"):
            has_image = any(
                message.get("images")
                or (
                    isinstance(message.get("content"), list)
                    and any(part.get("type") == "image_url" for part in message["content"])
                )
                for message in messages
            )
            text = f"Fake runtime received an image: {has_image}"
        if said := re.search(r"(?m)^#say (.*)$", prompt):
            text = said[1].replace("\\n", "\n")
        tool_calls: list[dict[str, Any]] = []
        if body.get("model") == "fake-tools" and (
            body.get("tools") is not None or any(m.get("role") == "tool" for m in messages)
        ):
            if app.state.steps:
                step = app.state.steps.pop(0)
                name, arguments = step if isinstance(step, tuple) else ("", {})
                tool_calls = [{"function": {"name": name, "arguments": arguments}}] if name else []
                text = "" if name else step
            else:
                tool_calls, text = agent_script(prompt, messages, body.get("tools") is not None)
        thinking = step_thought(prompt, messages, body.get("tools") is not None)
        if closely:
            thinking, text = CLOSELY
        long = re.search(r"#long:(\d+)", prompt)
        if long:
            text = " ".join(f"token{index}" for index in range(min(int(long[1]), 10000)))
        slow = re.search(r"#reading:(\d+)", prompt) if closely else None
        slow = slow or re.search(r"#slow:(\d+)", prompt)
        delay = 1 / max(int(slow[1]), 1) if slow else 0.005
        stall = re.search(r"#stall:(\d+)", prompt)
        reason = prompt.startswith("#think")
        finish = "length" if prompt.startswith("#length") else "stop"
        if not body.get("stream", True):
            if ollama:
                return JSONResponse(
                    {
                        "model": body.get("model", "fake-chat"),
                        "message": {"role": "assistant", "content": text},
                        "done": True,
                        "done_reason": finish,
                    }
                )
            return JSONResponse(
                {
                    "choices": [
                        {"message": {"role": "assistant", "content": text}, "finish_reason": finish}
                    ]
                }
            )

        async def stream() -> AsyncIterator[str]:
            completed = False
            model = body.get("model", "fake-chat")

            def packet(delta: dict[str, str], done: bool = False) -> str:
                if ollama:
                    message = {"role": "assistant", **delta}
                    payload: dict[str, Any] = {"model": model, "message": message, "done": done}
                    if done:
                        payload.update(
                            done_reason=finish,
                            eval_count=len(text.split()),
                            eval_duration=1000000000,
                            prompt_eval_count=10,
                        )
                    return json.dumps(payload) + "\n"
                payload = {
                    "id": "fake-run",
                    "object": "chat.completion.chunk",
                    "model": model,
                    "choices": [
                        {"index": 0, "delta": delta, "finish_reason": finish if done else None}
                    ],
                }
                if done:
                    payload["usage"] = {"prompt_tokens": 10, "completion_tokens": len(text.split())}
                return "data: " + json.dumps(payload) + "\n\n"

            try:
                for piece in re.findall(r"\S+\s*|\s+", thinking):
                    yield packet({"thinking": piece})
                    await asyncio.sleep(delay)
                if reason:
                    if ollama:
                        yield packet({"thinking": "Fake reasoning, separated from the answer."})
                    else:
                        yield packet(
                            {"content": "<think>Fake reasoning, separated from the answer.</think>"}
                        )
                pieces = re.findall(r"\S+\s*|\s+", text)
                for index, piece in enumerate(pieces):
                    if await request.is_disconnected():
                        return
                    if stall and index == len(pieces) // 2:
                        await asyncio.sleep(min(int(stall[1]), 120))
                    if prompt.startswith("#error:stream") and index == 3:
                        yield (
                            ("" if ollama else "data: ")
                            + json.dumps({"error": "Fake mid-stream error"})
                            + ("\n" if ollama else "\n\n")
                        )
                        return
                    if index == 0:
                        app.state.first_tokens.append(
                            {"prompt": prompt, "at_ms": time.time() * 1000}
                        )
                    yield packet({"content": piece})
                    await asyncio.sleep(delay)
                if tool_calls:
                    yield packet({"content": "", "tool_calls": tool_calls})  # type: ignore[dict-item]
                yield packet({}, True)
                if not ollama:
                    yield "data: [DONE]\n\n"
                completed = True
            finally:
                if not completed:
                    app.state.disconnected += 1

        return StreamingResponse(
            stream(), media_type="application/x-ndjson" if ollama else "text/event-stream"
        )

    @app.post("/api/chat", response_model=None)
    async def ollama_chat(request: Request) -> JSONResponse | StreamingResponse:
        return await chat(request, True)

    @app.post("/v1/chat/completions", response_model=None)
    async def openai_chat(request: Request) -> JSONResponse | StreamingResponse:
        return await chat(request, False)

    return app


app = create_fake_runtime()
