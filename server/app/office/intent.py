"""When the user's own words ask for a Word or Excel file, the answer comes with one; when
they ask for notes, the notes follow Jake's template; when they ask for a flow or a diagram,
the answer can draw one.

Frozen in tests/test_prompt_hashes.py ("office/intent.py file lines", "office/intent.py notes
and flows"): the lines are added to the system prompt only for such a message, so every other
prompt is unchanged.
"""

from __future__ import annotations

import re
from typing import Literal

Kind = Literal["docx", "xlsx"]
Guide = Literal["notes", "flow"]

WORD = re.compile(
    r"\b(?:ms\s+|microsoft\s+)?word\s+(?:doc|docs|document|documents|file|files|format|version)\b"
    r"|\.?\bdocx\b"
    r"|\b(?:export|save|put|convert|turn|download|open)\b[^.?!\n]{0,40}?\b(?:to|into|in|as)\s+"
    r"(?:an?\s+)?(?:ms\s+|microsoft\s+)?word\b",
    re.I,
)
EXCEL = re.compile(
    r"\b(?:ms\s+|microsoft\s+)?excel\b(?!\s+(?:at|in)\b)"
    r"|\bspreadsheets?\b|\.?\bxlsx\b|\bworkbook\b",
    re.I,
)
HOW_TO = re.compile(
    r"^\s*(?:how|why|what|where|when|which|is|does|do|can i)\b[^.?!\n]*"
    r"\b(?:in|with)\s+(?:ms\s+|microsoft\s+)?(?:word|excel)\b",
    re.I,
)

WORD_LINE = (
    "The user wants this as a Word document. Write the document itself in Markdown: start "
    "with a # title, then use ## headings, lists and tables where they help. Put nothing "
    "before the title or after the document ends. Aether turns your answer into a .docx file "
    "with a download button."
)
EXCEL_LINE = (
    "The user wants this as an Excel workbook. Put the data in Markdown tables, one table per "
    "sheet, each under a ## heading that names the sheet. Row 1 is the table's header row, so "
    "data starts on row 2, and the columns are A, B, C… in order. Write numbers plainly "
    "(1234.5, 12%, $40.00), dates as YYYY-MM-DD, and a formula such as =SUM(B2:B9) where a "
    "cell is worked out from others. Aether turns your tables into an .xlsx file with a "
    "download button."
)


NOTES = re.compile(
    r"\b(?:take|make|write|give\s+me|create|draft|prepare|produce|do|need|want)\b"
    r"[^.?!\n]{0,40}?\bnotes\b"
    r"|\b(?:meeting|detailed|call|lecture|class|session|interview|study)\s+notes\b"
    r"|\bnotes\s+(?:on|from|of|for|about)\s+(?:this|that|the|my|our|today'?s|yesterday'?s)\b"
    r"|\b(?:meeting\s+)?minutes\s+(?:of|from|for)\b|\bturn\b[^.?!\n]{0,30}\binto\s+notes\b",
    re.I,
)
NOT_NOTES = re.compile(r"\b(?:release|patch|show|liner|sticky|speaker|footnotes?)\s+notes?\b", re.I)
QUESTION = re.compile(r"^\s*(?:how|why|what|which|where|when|who|is|are|does|do|should)\b", re.I)
FLOW = re.compile(
    r"\b(?:draw|make|create|show|sketch|map|diagram|visuali[sz]e|lay\s+out|chart|give\s+me)\b"
    r"[^.?!\n]{0,40}?\b(?:flow|flows|flowchart|flow\s+chart|diagram|process\s+map|timeline|"
    r"org\s+chart|swim\s?lanes?)\b"
    r"|\bas\s+an?\s+(?:flow|flowchart|diagram|timeline)\b",
    re.I,
)

FLOW_GUIDE = (
    "To draw a flow, write a ```flow block of short lines; Aether draws it as a figure, in the "
    "chat and in Word:\n"
    "```flow\n"
    "type: steps\n"
    "title: How a request is handled\n"
    "caption: How a request is handled, from intake to filing\n"
    "- Intake (blue): the form arrives by email\n"
    "- Review (green): two people check it\n"
    "  - one checks the numbers\n"
    "  - one checks the signatures\n"
    "- Filed (grey): stored and closed\n"
    "note: Takes about a week\n"
    "```\n"
    'Types: steps, a process ("- Label: text"); compare, rows of steps, each row opened by a '
    'line such as "Before (red):" or "After (green):"; timeline, "lanes: Plan (blue), '
    'Build (green)" then items "- Q1 2027 | Build | what happens"; groups, "top: …", '
    'columns opened by "Name (color):" with "- items", and "bottom: …"; hub, "center: '
    '…" with "- spokes". Colors: blue, green, purple, amber, red, grey. Indented "  - " '
    "lines under an item are its points, listed in its box (up to 4, a few words each). "
    '"note:" lines add boxes under the figure. Keep each item under 15 words and a row under '
    "7 items. Draw only what was actually described."
)
NOTES_LINE = (
    "The user wants notes. Write them in Markdown, following this template:\n"
    '1. The first line is "# Detailed notes: <what it was> (<date>)".\n'
    "2. A table with the header | Item | Detail | and rows for what it was, the date and length, "
    'who spoke (with roles, as far as the source tells; write "speaker unclear" where it '
    "doesn't), the format, and How to read (how the sections are laid out).\n"
    '3. A box on the source: a line "> [!NOTE] Note on the transcript" (or "on the '
    'source"), then "> " lines on its quality: missing speaker labels, garbled parts, what '
    "was left out. If it covers confidential matters (money owed, health, people's "
    'performance, unannounced plans), add a "> [!CAUTION] Sensitive" box saying what, and to '
    "keep it within the group.\n"
    '4. "## 1. At a glance": a flow of how it ran when it had distinct parts, then "### '
    '<number> things to know" as a numbered list, each item opening with one **bold '
    "sentence**, then the detail.\n"
    '5. Then "## 2.", "## 3." and so on, in the order things came up, with "### 2.1" '
    "subsections. Keep the specifics: names, numbers, dates, systems, examples, and short quotes "
    "in quotation marks. Start a point with **Name:** when you know who said it. Put questions "
    "and answers under a Q&A subsection.\n"
    '6. Last, "## <number>. Registers", with the subsections that have content: Decisions; '
    "Action items (| Owner | Action | When |); Numbers (| Metric | As stated |); Open questions; "
    "People (| Name | Role |); Glossary (| Term | Meaning |); Unsure readings (| As heard | "
    "Reading used |).\n"
    "Wherever a process, a sequence, a before and after, a timeline or a structure was "
    "described, draw it as a flow. " + FLOW_GUIDE + " Number figures in the order they "
    "appear. Don't add anything that wasn't said; where the source is unclear, say so instead "
    "of guessing."
)
FLOW_LINE = "The user may want a diagram. " + FLOW_GUIDE


def guides(content: str) -> list[Guide]:
    """The writing guides a message asks for: notes in the template, or a drawn flow."""
    found: list[Guide] = []
    asks_notes = NOTES.search(content) and not NOT_NOTES.search(content)
    if asks_notes and not QUESTION.match(content):
        found.append("notes")
    elif FLOW.search(content) and not HOW_TO.search(content):
        found.append("flow")  # The notes guide already explains flows.
    return found


def guide_prompt(found: list[Guide]) -> str:
    lines = [NOTES_LINE if guide == "notes" else FLOW_LINE for guide in found]
    return "\n\n" + "\n\n".join(lines) if lines else ""


def wanted(content: str) -> list[Kind]:
    """The files a message asks for, in the order Word, Excel."""
    if HOW_TO.search(content):
        return []  # "How do I add a table in Word?" asks about Word, not for a file.
    kinds: list[Kind] = []
    if WORD.search(content):
        kinds.append("docx")
    if EXCEL.search(content):
        kinds.append("xlsx")
    return kinds


def prompt(kinds: list[Kind]) -> str:
    lines = [WORD_LINE if kind == "docx" else EXCEL_LINE for kind in kinds]
    return "\n\n" + "\n".join(lines) if lines else ""
