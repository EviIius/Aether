"""When the user's own words ask for a Word or Excel file, the answer comes with one; when
they ask for notes, the notes follow Jake's template; when they ask for a flow or a diagram,
the answer can draw one.

Frozen in tests/test_prompt_hashes.py ("office/intent.py file lines", "office/intent.py notes
and flows"): the lines are added to the system prompt only for such a message, so every other
prompt is unchanged.
"""

from __future__ import annotations

import math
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
    "before the title or after the document ends. A page holds about 400 words, or 250 beside a "
    "table: when they say how many pages, stay within that. Aether turns your answer into a "
    ".docx file with a download button."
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
    'Types: steps, a process ("- Label: text"); compare, rows of steps, each row opened by its '
    'own line such as "Before (red):" or "After (green):" with the row\'s "- steps" under it; '
    'timeline, "lanes: Plan (blue), Build (green)" then items "- Q1 2027 | Build | what '
    'happens"; groups, "top: …", columns opened by lines such as "Money (blue):" with their '
    '"- items" under them, and "bottom: …"; hub, "center: …" with "- spokes". Colors: blue, '
    'green, purple, amber, red, grey. Indented "  - " lines under an item are its points, '
    'listed in its box (up to 4, a few words each). "note:" lines add boxes under the figure. '
    "Keep each item under 15 words and a row under 7 items. Draw only what was actually "
    "described."
)
# Filled in per request by guide_prompt(): the source's size sets the notes' length and how
# many figures they may have, so a five-minute call gets a short note.
NOTES_LINE = (
    "The user wants notes. Write them in Markdown, following this template:\n"
    '1. The first line is "# Detailed notes: <what it was> (<date>)".\n'
    "2. A table with the header | Item | Detail | and rows: What it was; Date and length; Who "
    "spoke (names with roles, as far as the source tells); Format; How to read (how the "
    "sections are laid out).\n"
    '3. A box on the source: "> [!NOTE] Note on the transcript" (or "on the source"), then one '
    'to three "> " lines on its quality: missing speaker labels, garbled parts, names spelled '
    'several ways. Add a "> [!CAUTION] Internal only" box only when it covers confidential '
    "matters: money owed or pay, health, someone's performance, unannounced plans, or candid "
    "remarks about colleagues.\n"
    '4. "## 1. At a glance": the figures (see Flows), then "### <number> things to know" as a '
    "numbered list. Each item opens with one **bold sentence** stating the point, then one or "
    "two sentences of detail.\n"
    '5. Then "## 2.", "## 3." and so on: one section per topic, in the order things came up, '
    'with "### 2.1" subsections only where a topic had distinct parts. Write points as "- '
    '**Name:** what they said or asked, in your own words." Keep every specific: names, '
    "numbers, dates, systems, ticket numbers, examples.\n"
    '6. Last, "## <number>. Registers", with the subsections that have content: Decisions '
    "(bullets: only what was agreed or settled; tasks go under Action items); Action items (| "
    "Owner | Action | When |); Numbers (| Metric | As stated |: figures and dates that were "
    "said); Open questions (bullets); People (| Name | Role |); Glossary (| Term | Meaning |: "
    "terms you can explain); Unsure readings (| As heard | Reading used |).\n\n"
    "Getting it right matters more than anything else:\n"
    "- Who said what. A transcript usually has no speaker labels, so first work out who is on "
    "the call and its sides (say, the team presenting and the team asking), then keep every "
    "line on its side:\n"
    '  - A name inside a line is usually the person being spoken to: in "That one is still '
    'with my team, Priya", Priya is listening. A line that talks about someone ("as Priya '
    'said", "check with Priya") was said by someone else.\n'
    '  - A question and its answer, or a point and the reply to it ("I agree with you", '
    '"that\'s true"), come from different people.\n'
    '  - Whoever offers to do or get something for the others ("I\'ll get you access", '
    '"we\'ll gather those") owns that action, not the person who needs it.\n'
    "  - Name a person only when the source shows it was them: they are answered or thanked by "
    "name, they name themselves, or it is plainly their own task, team or plan. When only the "
    'side is clear, name the side ("**Priya\'s team:**"); otherwise write "**Speaker '
    'unclear:**". Never move a statement from one person or side of the call to another.\n'
    '- One person is often transcribed several ways ("Mara", "Maura" and "Myra"). Treat them as '
    "one person and list the forms under Unsure readings.\n"
    '- If a "Names and terms" list follows, use its spellings and meanings wherever the source '
    "has the name or one of its misheard forms and the context fits. A first name alone may be "
    "someone else.\n"
    "- Never quote garbled or broken text. Say what was meant in plain words and put the doubt "
    "under Unsure readings. Quote only short, clear words that matter (a commitment, a "
    "decision): under 12 words, rarely.\n"
    '- Dates and numbers: write dates as dates ("10/29" for "1029"). If stated parts don\'t add '
    "up to a stated total, say so in the Numbers register.\n"
    '- If two statements conflict ("not moved yet", later "moved two weeks ago"), give both '
    "and raise it under Open questions; don't quietly pick one.\n"
    "- Leave out small talk, jokes and personal details such as travel, family or time off.\n"
    "- Don't add anything that wasn't said. Where the source is unclear, say so instead of "
    "guessing.\n\n"
    "Length and shape:\n"
    "- Thorough means complete, not long: every decision, action item, number, name and open "
    "question appears, each once. The source runs to about {words} words (roughly {minutes} "
    "minutes if spoken); aim for about {target} words of notes. A short call gets a short "
    "note.\n"
    "- Say each thing once. The things to know sum up; the sections give the detail; the "
    "registers list items without explaining them again. No Q&A section that repeats the "
    "sections.\n"
    "- Action items: one row per action, with the owner named only if the source shows who "
    'took it ("Not assigned" otherwise) and "When" only as stated.\n'
    "- No citation markers such as [1]. Nothing before the title and nothing after the last "
    "register.\n\n"
    "Flows: draw a flow only where the source described a process, a sequence, a before and "
    "after, a timeline or a structure; at most {flows}. Never draw how the meeting itself ran. "
    "Number figures in the order they appear. " + FLOW_GUIDE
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


def shape(words: int) -> dict[str, int]:
    """Notes in proportion to their source: about 600 words plus 0.4 per source word, and a
    figure per 20 minutes of speech (150 words a minute), one to four."""
    minutes = max(1, round(words / 150))
    return {
        "words": max(100, round(words, -2)),
        "minutes": minutes,
        "target": max(600, int(round(600 + 0.4 * words, -2))),
        "flows": max(1, min(4, math.ceil(minutes / 20))),
    }


def notes_line(words: int) -> str:
    line = NOTES_LINE
    for key, value in shape(words).items():
        line = line.replace("{" + key + "}", f"{value:,}")
    return line


def guide_prompt(found: list[Guide], words: int = 0) -> str:
    """The writing guides, with notes sized to a source of this many words."""
    lines = [notes_line(words) if guide == "notes" else FLOW_LINE for guide in found]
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
