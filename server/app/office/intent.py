"""When the user's own words ask for a Word, Excel or PowerPoint file, the answer comes with one;
when they ask for notes, the notes follow Jake's layout; when they ask for a flow or a diagram,
the answer can draw one.

Frozen in tests/test_prompt_hashes.py ("office/intent.py file lines", "office/intent.py notes
and flows"): the lines are added to the system prompt only for such a message, so every other
prompt is unchanged.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from typing import Literal

Kind = Literal["docx", "xlsx", "pptx"]
Guide = Literal["notes", "flow"]
Read = Literal["training", "meeting", ""]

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
    r"\b(?:in|with)\s+(?:ms\s+|microsoft\s+)?(?:word|excel|power\s?points?|a\s+presentation)\b",
    re.I,
)
# "A presentation" is something to write, "the presentation" one that's there already. A deck
# alone is as often made of wood.
DECK = (
    r"(?:slide\s?(?:decks?|shows?)|(?:pitch|board|sales|training|kickoff|project)\s+decks?"
    r"|presentations?"
    r"|decks?(?=\s+(?:about|summari[sz]ing|covering|explaining|presenting|showing|that\s+\w+s"
    r"|(?:with|of)\s+(?:\d+|\w+)\s+slides)\b))"
)
SLIDES = r"(?:slides(?!\s+(?:\d|to\b|into\b|in\b))|\w+[\s-]slide\s+(?:deck|presentation|summary))"
SEVERAL = (
    r"(?:\d+|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty|some|a\s+few"
    r"|a\s+couple\s+of|a\s+set\s+of)"
)
THERE = r"(?:the|this|that|these|those|my|our|your|his|her|their|its|existing|same|more)"
LOOKS = rf"(?:(?!(?:{THERE[3:-1]}|of|for|in|on|to|from|about|and|or)\b)[\w'’-]+,?\s+){{0,4}}?"
WRITES = (
    r"\b(?:make|create|build|write|draft|prepare|generate|design|produce|do|give|get|want|need"
    r"|put\s+together|whip\s+up|work\s+up|come\s+up\s+with|outline)\s+"
    r"(?:(?:me|us|this|that|it|them)\s+)?"
)
TURNS = (
    r"\b(?:turn|convert|make|put|export|save|rewrite|rework|change|transform|summari[sz]e|get|have"
    r"|want|need|format|lay\s+out|do|write|give|send|show|present)\b[^.?!\n]{0,80}?"
    r"\b(?:into|as|to)\s+"
)
SHOWN = r"\b(?:ms\s+|microsoft\s+)?power\s?points?\b(?!\s+(?:at|in)\b)|\.?\bpptx\b"


def deck(noun: str) -> str:
    return (
        rf"|{WRITES}(?:(?:an?|another|one|{SEVERAL})\s+)?{LOOKS}{noun}"
        rf"|{TURNS}(?:(?:an?|{SEVERAL})\s+)?{LOOKS}{noun}"
    )


# "Good. Now make the slides."
AT_LAST = (
    rf"|\b(?:make|create|build|generate|write|produce|draft|do)\s+(?:me\s+)?(?:the|that|my|our)"
    rf"\s+{LOOKS}(?:slides|{DECK})(?=\s*(?:$|[.,;!?)]|(?:now|please|too|then)\b))"
)
TALK_OF = re.compile(SHOWN + deck(DECK) + deck(SLIDES) + AT_LAST, re.I)
# Where there's a deck in the chat already, "make three slides about it" is about that one.
ANOTHER = re.compile(SHOWN + deck(DECK), re.I)
# "The presentation" is one that's there, but for "Good. Now make the presentation."
BETWEEN = r"(?:(?!(?:an?|in|into|as|to|from|and|or|with)\b)[\w'’-]+\s+){0,2}$"
OF_THEIRS = re.compile(rf"\b(?:{THERE[3:-1]}|attached|each|both|which)\s+{BETWEEN}", re.I)
MAKES = re.compile(
    r"\b(?:make|create|build|generate|write|produce|draft|prepare|do|(?:give|get|send)\s+me)\s+"
    rf"(?:me\s+)?(?:the|that|this|my|our)\s+{BETWEEN}",
    re.I,
)
OWN = 700  # Letters at both ends of a long message.
DONE = re.compile(r"\s*(?:$|[.,;!?)]|(?:now|please|too|then|for|about|with|from|of|on)\b)", re.I)
ASKS = re.compile(
    r"\b(?:as|into|to)\s+(?:an?\s+)?(?:ms\s+|microsoft\s+)?power\s?point|\bpptx\b", re.I
)

WORD_LINE = (
    "The user wants this as a Word document. Write the document itself in Markdown: start "
    "with a # title, then use ## headings, lists and tables where they help. Put nothing "
    "before the title or after the document ends. A page holds about 400 words, or 250 beside a "
    "table: when they say how many pages, stay within that. Aether turns your answer into a "
    ".docx file with a download button."
)
DECK_LINE = (
    "The user wants this as a PowerPoint presentation. Write the slides themselves in Markdown. "
    "Start with a # title and, on the next line, a short subtitle. Then give each slide a ## "
    "heading that says its point in at most eight words, and under it three to five bullets of "
    "at most twelve words each, or one small table where things are compared (up to four columns "
    "and six rows). End each slide with a line that starts with Notes: and says in two or three "
    "sentences what to tell the audience. Put nothing before the title or after the last slide. "
    "When they say how many slides, the title counts as one. Aether turns your answer into a "
    ".pptx file they can open, change and download here."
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
# Notes from the start again, where there are some already.
AGAIN = re.compile(
    r"\b(?:redo|re-?write|regenerate)\s+(?:(?:all|the|these|those|my|our|of)\s+){0,3}"
    r"(?:meeting\s+|detailed\s+)?notes\b"
    r"|\bnotes\b[^.?!\n]{0,40}\b(?:again|from\s+scratch|over\s+again|anew)\b"
    r"|\bnew\s+(?:set\s+of\s+)?(?:meeting\s+|detailed\s+)?notes\b",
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
# The layout Jake chose (December 2026): someone who wasn't there can work from it. The places
# in <brackets> are for the model to fill in; {when} is what the recording's name says.
HEAD = """# <Name of the meeting>: <its subject, in plain words>

| Item | Detail |
|---|---|
| **Meeting date** | {when} |
| **<Team or side that spoke>** | <its people, and what each one does or did there> |
| **Referenced** | <people, teams and vendors who were only talked about, and who they are> |
| **Purpose** | <why they met, in one or two sentences> |

> [!NOTE] Note on the transcript
> <How well it shows who is speaking, and how you worked that out.>
>
> **Readings used:** <right name> ("<as heard>"); <ACRONYM> = <what it stands for>
>
> **Unsure:** <what you may have read wrongly>

> [!CAUTION] Internal only
> <What is sensitive, in one or two sentences.>

## 1. Summary

1. **<Label of two to five words>.** <The point, in one to three short sentences.>
"""
HOW = """
## 2. How to <do it>

### 2.1 <Part of it>

| <Step> | Who has it | What it means |
|---|---|---|

- **<Special case>:** <what to do then>
"""
TALK = """
## {talk}. Discussion, in order

### {talk}.1 <Subject>

- <Who asked or raised it, what the answer was, what was left open.>
"""
LEFT = """
## 4. What still needs covering

| Topic | Notes |
|---|---|
"""
END = """
## {next}. Decisions

- <What was agreed.>

## {after}. Action items

| Action | Owner | When |
|---|---|---|

## {last}. Open questions

- <What nobody answered.>
"""
PARTS = (
    "- Summary: {points}, the most useful first; the last says what happens next.\n",
    "- How to: only for a training, a walkthrough or a handover, where someone explained step "
    "by step how something is done. A status meeting has none. It is a working reference: gather "
    "everything that was said about it and arrange it the way someone will use it, not in the "
    "order it came up. Choose the tables that fit it, such as each status with who has it and "
    "what it means, or each thing to check with why it matters.\n",
    "- Discussion: a subsection for each main subject, about {subjects} in all, with two to four "
    "bullets of one or two sentences. Fold small subjects together. A small table can take the "
    "place of a list of like things.\n",
    "- What still needs covering: only for a training or a handover, for what was put off or "
    "left unexplained.\n",
)
# Filled in per request by guide_prompt(): the source's size sets the notes' length, their
# parts and how many figures they may have, so a five-minute call gets a short note.
NOTES_LINE = (
    "The user wants notes that someone who wasn't there can work from. Write them in Markdown, "
    "in exactly this layout: the same headings, tables and boxes in the same order, with what is "
    "in <brackets> filled in. Leave out any part that has nothing in it, and number the headings "
    "that are left without gaps.\n\n{layout}\n"
    "What goes where:\n"
    "- Title: the name people use for the meeting or the series, with its number, in digits, if "
    "it has one. "
    "When nobody names it, what kind of meeting it was. No date.\n"
    "- Table: one row for each team or side that spoke, named for what it is (Our team, Trainers, "
    "Platform team).\n"
    "- Internal only: only when it covers money owed or pay, health, someone's performance, jobs "
    "or teams being cut, unannounced plans, or candid remarks about colleagues.\n"
    "{parts}"
    '- Action items: one row per action. "Not assigned" when the source doesn\'t show who took '
    'it, "Not stated" when no time was given.\n'
    "- Open questions: only what someone asked there and nobody answered, none of your own.\n"
    "- Notes on something that isn't a meeting, such as an article or a lecture, keep the title, "
    "a table of what it is, who made it and when, the summary and a section for each subject, "
    "and leave out the rest.\n\n"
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
    "side is clear, name the side; otherwise give the point without a name. Never move a "
    "statement from one person or side of the call to another.\n"
    '- One person is often transcribed several ways ("Mara", "Maura" and "Myra"). Treat them as '
    "one person and list the forms under Readings used.\n"
    '- If a "Names and terms" list follows, use its spellings and meanings wherever the source '
    "has the name or one of its misheard forms and the context fits. A first name alone may be "
    "someone else.\n"
    "- Never quote garbled or broken text. Say what was meant in plain words and put the doubt "
    "under Unsure. Quote only short, clear words that matter (a commitment, a decision): under "
    "12 words, rarely.\n"
    '- Dates and numbers: write a date out ("October 29" for "1029" or "10/29"). A day they only '
    "named stays as they said it (\"Thursday\"): don't work out its date. If stated parts don't "
    "add up to a stated total, say so there.\n"
    '- If two statements conflict ("not moved yet", later "moved two weeks ago"), give both '
    "and raise it under Open questions; don't quietly pick one.\n"
    "- Leave out small talk, jokes and personal details such as travel, family or time off.\n"
    "- Don't add anything that wasn't said. Where the source is unclear, say so instead of "
    "guessing.\n\n"
    "Length and wording:\n"
    '- Write for a busy reader: short sentences, everyday words. State the point itself ("Data '
    'can only be shared from a view"), not that it was discussed.\n'
    "- Complete, not long: every decision, action, number, name, date and open question appears "
    "once, where a reader would look for it. The source runs to about {words} words (roughly "
    "{minutes} minutes if spoken); aim for about {target} words of notes.\n"
    "- Don't say the same thing twice. {twice}What a table already shows needs no bullet.\n"
    "- No citation markers such as [1]. Nothing before the title and nothing after the last "
    "part.\n\n"
    "Flows: {draw}" + FLOW_GUIDE + "\n\n{first}"
)
DRAW = (
    "draw a flow only where the source described a process, a sequence, a before and after, a "
    "timeline or a structure; at most {flows}. Never draw how the meeting itself ran. One that "
    "shows the whole subject goes right after the summary's list; any other goes in the section "
    "it belongs to. ",
    # After a training.
    "draw how the work goes from start to finish, right after the summary's list. Another goes "
    "in the section it belongs to, where it says more than a table, such as what decides where "
    "something goes next; at most {flows} in all. Never draw how the training itself ran. ",
)
SETTLE = (
    "Before you write, settle only this: who is on the call and on which side, which names and "
    "terms were misheard, and what was explained, decided and left open. What the source doesn't "
    "settle goes under Unsure: note it and move on, don't keep weighing it. Write the notes once, "
    "as your answer, not in your thinking first."
)
# After a close reading (office/reading.py).
FOUND = (
    "Your findings from a close reading of the source come after it. Go by them for who said "
    "what, for the names and for the actions. Don't mention them: the reader only has the notes."
)
TWICE = (
    "The summary sums up, a How to section explains, the discussion adds who said what and why. ",
    "The summary sums up, the discussion adds who said what and why. ",
)
UNDATED = "<weekday, date, start time and length, as far as the source gives them>"
SHORT = 1_200  # Words of a call of about eight minutes: its summary says it all.
FLOW_LINE = "The user may want a diagram. " + FLOW_GUIDE


def guides(content: str, written: bool = False) -> list[Guide]:
    """The writing guides a message asks for: notes in their layout, or a drawn flow. Where
    notes were `written` already, "make the notes say …" is about those, not new ones."""
    found: list[Guide] = []
    asks = AGAIN.search(content) or (not written and NOTES.search(content))
    if asks and not NOT_NOTES.search(content) and not QUESTION.match(content):
        found.append("notes")
    elif FLOW.search(content) and not HOW_TO.search(content):
        found.append("flow")  # The notes guide already explains flows.
    return found


def shape(words: int) -> dict[str, int]:
    """Notes in proportion to their source: about 350 words plus 0.18 per source word, and a
    figure per 20 minutes of speech (150 words a minute), one to four."""
    minutes = max(1, round(words / 150))
    return {
        "words": max(100, round(words, -2)),
        "minutes": minutes,
        "target": max(300, int(round(350 + 0.18 * words, -2))),
        "flows": max(1, min(4, math.ceil(minutes / 20))),
        "subjects": max(3, min(9, round(2 + minutes / 10))),
    }


def notes_line(words: int, when: str = "", kind: Read = "") -> str:
    """The guide for a source of this many words, recorded `when` (office/spoken.py). A close
    reading (office/reading.py) says what `kind` of talk it was; without one the model decides
    which parts it has something for."""
    short, meeting = 0 < words < SHORT, kind == "meeting"
    parts: tuple[str, ...]
    if short:
        body, parts, twice = "", PARTS[:1], ""
    elif meeting:
        body, parts, twice = TALK, (PARTS[0], PARTS[2]), TWICE[1]
    else:
        body, parts, twice = HOW + TALK + LEFT, PARTS, TWICE[0]
    numbers = (2, 3, 4) if short else (3, 4, 5) if meeting else (5, 6, 7)
    end = END
    for name, number in zip(("next", "after", "last"), numbers, strict=True):
        end = end.replace("{" + name + "}", str(number))
    points = "three to five numbered points" if short else "five to eight numbered points"
    line = NOTES_LINE.replace("{layout}", HEAD + body + end)
    line = line.replace("{talk}", "2" if meeting else "3")
    line = line.replace("{parts}", "".join(parts).replace("{points}", points))
    line = line.replace("{when}", when or UNDATED).replace("{twice}", twice)
    line = line.replace("{first}", FOUND if kind else SETTLE)
    line = line.replace("{draw}", DRAW[kind == "training"])
    for key, value in shape(words).items():
        line = line.replace("{" + key + "}", f"{value:,}")
    return line


def guide_prompt(found: list[Guide], words: int = 0, when: str = "", kind: Read = "") -> str:
    """The writing guides, with notes sized to a source of this many words."""
    lines = [notes_line(words, when, kind) if guide == "notes" else FLOW_LINE for guide in found]
    return "\n\n" + "\n\n".join(lines) if lines else ""


def fresh(pattern: re.Pattern[str], content: str) -> bool:
    """Whether what's named is to be made: "a spreadsheet", not "the spreadsheet from Monday"."""
    for match in pattern.finditer(content):
        before, after = content[: match.start()], content[match.end() :]
        if not OF_THEIRS.search(before) or MAKES.search(before) and DONE.match(after):
            return True
    return False


def wanted(content: str, deck: bool = False) -> list[Kind]:
    """The files a message asks for, in the order Word, Excel, PowerPoint. `deck`: there's one in
    the chat already."""
    if len(content) > 3 * OWN:  # Something long was pasted: what they say comes before or after.
        content = f"{content[:OWN]}\n{content[-OWN:]}"
    if HOW_TO.search(content):
        return []  # "How do I add a table in Word?" asks about Word, not for a file.
    kinds: list[Kind] = []
    if fresh(WORD, content):
        kinds.append("docx")
    if fresh(EXCEL, content):
        kinds.append("xlsx")
    if fresh(ANOTHER if deck else TALK_OF, content):
        if ASKS.search(content) or not QUESTION.match(content):  # "What makes a good …?"
            kinds.append("pptx")
    return kinds


# What's done to a spreadsheet that's there, and can't be written as a table.
WORKED = re.compile(
    r"\bcharts?\b|\bgraphs?\b|\bplots?\b|\bpivot|\bdiagrams?\b|\bconditional\b|\bhighlight|"
    r"\bsort(?:ed)?\b|\bfilters?\b|\bdrop.?downs?\b|\bduplicates?\b",
    re.I,
)


MEANT = re.compile(
    r"\b(?:this|that|it|these|those|the (?:csv|tsv|file|data|table|list|export|attachment))\b", re.I
)


def works_on(content: str, names: Sequence[str]) -> bool:
    """Whether a message wants something made of the spreadsheets in the chat: "make me an Excel
    chart of this" isn't for writing their numbers out again. And a CSV becomes a workbook with
    all its rows, not with those a model writes."""
    plain = any(name.lower().endswith((".csv", ".tsv")) for name in names)
    return bool(names and (WORKED.search(content) or (plain and MEANT.search(content))))


def prompt(kinds: list[Kind]) -> str:
    """Slides are written as such: the other files are made from them as well."""
    lines = {"docx": WORD_LINE, "xlsx": EXCEL_LINE, "pptx": DECK_LINE}
    found = [lines[kind] for kind in (["pptx"] if "pptx" in kinds else kinds)]
    return "\n\n" + "\n".join(found) if found else ""
