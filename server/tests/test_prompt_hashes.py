"""Freeze active prompt templates and T2's unimplemented design prompt."""

import ast
import hashlib
import json
import re
from pathlib import Path

from app.agent.prompt import CSV as AGENT_CSV
from app.agent.prompt import DOCUMENT as AGENT_DOCUMENT
from app.agent.prompt import EARLIER as AGENT_EARLIER
from app.agent.prompt import FINAL as AGENT_FINAL
from app.agent.prompt import PROMPT as AGENT
from app.agent.prompt import RECORDINGS_FIRST as AGENT_RECORDINGS_FIRST
from app.agent.prompt import SEARCH_FIRST as AGENT_SEARCH_FIRST
from app.agent.prompt import WORKBOOK as AGENT_WORKBOOK
from app.agent.prompt import build as agent_prompt
from app.agent.prompt import named as agent_named
from app.agent.tools import (
    CRAFT_TOOLS,
    EDIT_TOOLS,
    FORM_TOOLS,
    ORDER,
    PROJECT_TOOLS,
    TABLE_TOOLS,
    TRANSCRIPT_TOOLS,
)
from app.brief.prompt import PROMPT as BRIEF
from app.browser.hint import HINT as BROWSER_HINT
from app.db.settings import DEFAULTS
from app.edits import making
from app.library.prompt import PROMPT as LIBRARY
from app.office.intent import DECK_LINE, EXCEL_LINE, FLOW_LINE, WORD_LINE, notes_line
from app.office.naming import ASK as NAME_ASK
from app.office.owners import ASK as OWNERS_ASK
from app.office.owners import CHECK as OWNERS_CHECK
from app.office.reading import ASK as READING_ASK
from app.office.reading import READ
from app.office.terms import HEADER as TERMS_HEADER
from app.projects import prompt as project
from app.research import prompts as research
from app.runs import titles
from app.search.planner import PROMPT as PLANNER
from app.search.prompt import PROMPT as ANSWER
from app.speech import talk
from app.watch import prompt as watch

ROOT = Path(__file__).resolve().parents[2]


def test_library_prompt_v3_hash() -> None:
    # Approved 6 October; before/after reports are linked in PHASE-7-REPORT.md.
    # Original baseline: evals/library/reports/2026-10-06-114229-full.json.
    assert (
        hashlib.sha256(LIBRARY.encode()).hexdigest()
        == "1e2b0f1e7a08ddf7ee4628b96165bbd24b7b73fbfae3020559f3e4d902fcfbc1"
    ), "Prompt edits require linked before/after eval evidence and an intentional hash update."


def test_phase3_prompt_hashes() -> None:
    values = {
        "search/planner.py": PLANNER,
        "search/prompt.py": ANSWER,
        "default-system": DEFAULTS["default_system_prompt"],
        # Agent v1 (P1, 4 December 2026): tool preamble plus the web answer rules verbatim.
        "agent/prompt.py": json.dumps([AGENT, AGENT_SEARCH_FIRST, AGENT_FINAL]),
        # Agent with Library search (5 December 2026): the same text plus one tool line.
        "agent/prompt.py library": json.dumps(
            [
                agent_prompt(
                    ["web_search", "read_page", "library_search", "calculate", "current_time"]
                ),
                agent_prompt(["library_search", "calculate", "current_time"]),
            ]
        ),
        # Agent with transcript tools (5 December 2026): one more tool line.
        "agent/prompt.py transcripts": json.dumps(
            [
                agent_prompt(TRANSCRIPT_TOOLS + ["calculate", "current_time"]),
                agent_prompt(
                    [
                        n
                        for n in ORDER
                        if n != "remember"
                        and n not in (*FORM_TOOLS, *PROJECT_TOOLS, *EDIT_TOOLS, *CRAFT_TOOLS)
                    ]
                ),
            ]
        ),
        # Agent with remember (6 December 2026): one more tool line, only offered when the
        # user's message asks to remember something. Other tool sets are unchanged.
        "agent/prompt.py memory": json.dumps(
            [
                agent_prompt(["remember", "calculate", "current_time"]),
                agent_prompt(["web_search", "read_page", "remember", "calculate", "current_time"]),
            ]
        ),
        # Agent with the form tools (6 December 2026): one more tool line, only offered when
        # a fillable PDF is attached to the chat. Other tool sets are unchanged.
        "agent/prompt.py forms": json.dumps(
            [
                agent_prompt([*FORM_TOOLS, "calculate", "current_time"]),
                agent_prompt(["web_search", "read_page", *FORM_TOOLS, "calculate", "current_time"]),
            ]
        ),
    }
    values["runs/titles.py"] = json.dumps([titles.RULE, titles.CHAT], ensure_ascii=False)
    # Also freeze attachment/date wrapper strings; this conservatively includes error literals.
    # (22 December 2026: no wrapper changed. Labels are taken out in search/citations.py now.)
    tree = ast.parse((ROOT / "server/app/runs/context.py").read_text())
    function = next(
        n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "assemble"
    )
    values["runs/context.py"] = json.dumps(
        [
            n.value
            for n in ast.walk(function)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
        ],
        ensure_ascii=False,
    )
    # A photo's recognized text (6 December 2026): new data in a new wrapper, frozen alone.
    # (1 January 2027: the same words; a changed picture's text is found by the picture's name.)
    wrapper = next(
        n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "image_text"
    )
    values["runs/context.py image text"] = json.dumps(
        [
            n.value
            for n in ast.walk(wrapper)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
        ],
        ensure_ascii=False,
    )
    # A recording carried by reference (meeting notes, 6 December 2026): the same block an
    # attached recording gives, from its own function, frozen alone.
    carrier = next(
        n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "carried"
    )
    values["runs/context.py carried transcript"] = json.dumps(
        [
            n.value
            for n in ast.walk(carrier)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
        ],
        ensure_ascii=False,
    )
    # Answers that come as Word or Excel files (6 December 2026): added to the system prompt
    # only when the user's own words ask for a file, so no other prompt changes.
    # How much a page holds (22 December 2026): "one page" about two reports came out as two.
    values["office/intent.py file lines"] = json.dumps([WORD_LINE, EXCEL_LINE])
    # Answers that are PowerPoint slides (26 December 2026): only when they're asked for. Tried on
    # Qwen4 with two invented talks; what it wrote is in SPEC §F11.
    values["office/intent.py slides"] = DECK_LINE
    # Notes in Jake's template and drafted flows (7 December 2026): added to the system
    # prompt only when the user's own words ask for notes or a diagram.
    # Notes precision (8 December 2026): the notes guide is sized to its source and checks who
    # said what; a list of the user's own names and terms that the source mentions follows it,
    # for local models only. Before/after evidence: SPEC §F14, "Getting it right".
    # The layout of 23 December 2026, whole as it's sent: with the user's DAT handover notes as
    # the standard, after a close reading that says whether it was a training. SPEC §F14.
    values["office/intent.py notes and flows"] = json.dumps(
        [
            *[notes_line(words) for words in (0, 600, 4000)],
            notes_line(4000, "Sunday, December 6, 2026", "training"),
            notes_line(4000, "Sunday, December 6, 2026", "meeting"),
            FLOW_LINE,
        ]
    )
    values["office/reading.py close reading"] = json.dumps([READ, READING_ASK])
    values["office/naming.py"] = NAME_ASK
    # A recording's chat offers only the tools for its notes and files; where the notes can be
    # changed, that's said (23 December 2026).
    values["agent/prompt.py notes"] = json.dumps([agent_prompt(EDIT_TOOLS), AGENT_DOCUMENT])
    values["office/terms.py header"] = TERMS_HEADER
    # The owner check after notes (9 December 2026); evidence in SPEC §F14, "Owners checked".
    values["office/owners.py check"] = json.dumps([OWNERS_CHECK, OWNERS_ASK])
    # Asked to fill a web form Aether can't open (10 December 2026): added only then, so the
    # model says what to change in Settings › Websites instead of "I can't fill web forms".
    values["browser/hint.py"] = BROWSER_HINT
    # The daily brief (22 December 2026): added only for its own runs. SPEC §F19.
    values["brief/prompt.py"] = BRIEF
    # Deep research, and a tool picked by name (22 December 2026): only in their own runs.
    # Tried on Qwen4 with an invented topic and a real one; what it found is in SPEC §F20.
    values["research/prompts.py"] = json.dumps(
        [research.PLAN, research.NOTES, research.GAPS, research.REPORT, research.CHECK]
    )
    values["agent/prompt.py recordings first"] = AGENT_RECORDINGS_FIRST
    # Only where earlier answers in the chat cite sources (22 December 2026).
    values["agent/prompt.py earlier sources"] = AGENT_EARLIER
    # Watches (22 December 2026): only for their own looks, and in their own chats. Tried on
    # Qwen4 with 34 invented situations; what they showed is in SPEC §F21.
    values["watch/prompt.py"] = json.dumps([watch.SETUP, watch.JUDGE, watch.STANDING])
    # Projects (22 December 2026): only in chats of a project, and the tools only when it has long
    # files or other chats. Tried on Qwen4 with an invented kitchen: SPEC §F22.
    values["projects/prompt.py"] = json.dumps(
        [
            project.ABOUT,
            project.INSTRUCTIONS,
            project.FILES,
            project.LABELLED,
            project.PLAIN,
            project.RULES,
            project.LONGER,
            project.UNSEEN,
            project.HELD,
        ]
    )
    values["agent/prompt.py projects"] = json.dumps(
        [
            agent_prompt([*PROJECT_TOOLS, "calculate", "current_time"]),
            agent_prompt(["web_search", "read_page", *PROJECT_TOOLS, "calculate", "current_time"]),
        ]
    )
    # Changes to files (22 December 2026): one more tool line, only where the chat has a file that
    # can be changed, and after an answer that drafted some, what became of them. Tried on Qwen4
    # with four invented files: SPEC §F23.
    values["agent/prompt.py edits"] = json.dumps(
        [
            agent_prompt([*EDIT_TOOLS, "calculate", "current_time"]),
            agent_prompt(["web_search", "read_page", *EDIT_TOOLS, "calculate", "current_time"]),
        ]
    )
    # Steps on spreadsheets and questions to them (2 January 2027): two more lines where there's
    # one, and a line for a CSV and for a workbook that was written in the chat. The rules for
    # sources came along with every tool until then, and made small models cite what has none:
    # now they're only there with tools that give some. Tried on Qwen4 with an invented list:
    # SPEC §F23.
    values["agent/prompt.py tables"] = json.dumps(
        [
            agent_prompt([*EDIT_TOOLS, *TABLE_TOOLS, "calculate", "current_time"]),
            agent_prompt([*EDIT_TOOLS, *TABLE_TOOLS, "calculate"], sourced=True),
            agent_prompt([*EDIT_TOOLS, *TABLE_TOOLS]),
            AGENT_CSV,
            AGENT_WORKBOOK,
        ]
    )
    # Pictures and PDFs (1 January 2027): only where the chat has one and there's a program for it.
    # The names of pictures stand before the message they came with, as a model sees them without.
    # Tried on Qwen4 with invented pictures and papers: SPEC §F28.
    values["agent/prompt.py pictures and PDFs"] = json.dumps(
        [
            agent_prompt([*CRAFT_TOOLS, "calculate", "current_time"]),
            agent_prompt(["look_at_file", "edit_pdf", "calculate", "current_time"]),
            agent_prompt(["look_at_file", "edit_picture"]),
            agent_named(["a.jpg, 4032 × 3024 pixels", "b.png"]),
        ]
    )
    record = {"kind": "image", "filename": "a.jpg", "status": "pending", "made_ref": None}
    values["edits/making.py record"] = json.dumps(
        [
            making.record({**record, "next_id": next_id, **more}, [{"text": "Mirror it"}])
            for next_id in (None, "1")
            for more in ({}, {"status": "applied", "made_ref": "doc:1"})
        ]
    )
    # A conversation (23 December 2026): only for what's said aloud, and what they'd heard when
    # they broke in. Tried on Qwen4 without thinking: SPEC §F26.
    values["speech/talk.py"] = json.dumps([talk.RULE, talk.CUT])
    # What became of drafted changes: also of pictures and PDFs (1 January 2027), whose words are
    # the record above. Those about other files stay as they were.
    tree = ast.parse((ROOT / "server/app/edits/service.py").read_text())
    function = next(
        n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "told"
    )
    values["edits/service.py told"] = json.dumps(
        [
            n.value
            for n in ast.walk(function)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
        ],
        ensure_ascii=False,
    )
    match = re.search(
        r"### 6\.2 Prompt.*?```text\n(.*?)\n```",
        (ROOT / "docs/TRANSCRIPTION-SPEC.md").read_text(),
        re.S,
    )
    assert match is not None
    values["transcription-cleanup-spec"] = match.group(1)
    actual = {name: hashlib.sha256(value.encode()).hexdigest() for name, value in values.items()}
    expected = json.loads((ROOT / "server/tests/golden/prompt-hashes.json").read_text())
    assert actual == expected, (
        "Prompt changes require linked before/after eval evidence, "
        "then an intentional baseline update."
    )
