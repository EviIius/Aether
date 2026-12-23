"""The files whose words Aether can read, by their endings."""

from __future__ import annotations

# Read as they are: UTF-8 text.
TEXT = {
    ".txt",
    ".md",
    ".csv",
    ".json",
    ".yaml",
    ".yml",
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".html",
    ".css",
    ".sql",
    ".sh",
    ".log",
    ".jsx",
    ".xml",
    ".toml",
    ".ini",
    ".go",
    ".rs",
    ".java",
    ".c",
    ".cpp",
    ".h",
    ".rb",
    ".swift",
    ".kt",
    ".tex",
    ".srt",
    ".vtt",
}
# Their text is taken out of them (documents/extract.py).
DOCUMENT_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
DOCUMENT = set(DOCUMENT_TYPES)
TEXT_TYPES = {
    ".md": "text/markdown",
    ".html": "text/html",
    ".csv": "text/csv",
    ".json": "application/json",
}
# What the Library and projects keep.
KEPT = {**{suffix: TEXT_TYPES.get(suffix, "text/plain") for suffix in TEXT}, **DOCUMENT_TYPES}
