"""When the user's own words ask for a Word or Excel file, the answer comes with one.

Frozen in tests/test_prompt_hashes.py ("office/intent.py file lines"): the lines are added to
the system prompt only for such a message, so every other prompt is unchanged.
"""

from __future__ import annotations

import re
from typing import Literal

Kind = Literal["docx", "xlsx"]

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
