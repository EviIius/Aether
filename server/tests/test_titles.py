"""Chat titles read as plain words, whatever Markdown the model wrapped them in."""

from pathlib import Path

import pytest

from app.db.core import MIGRATIONS, connect
from app.runs.titles import plain_title


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        ("**Local AI Functionality Test**", "Local AI Functionality Test"),
        ('Title: "Garden plan".', "Garden plan"),
        ("# Plot rota", "Plot rota"),
        ("<think>Short.</think>\n`Seed` budget\nmore", "Seed budget"),
        ("“Spring notes.”", "Spring notes"),
        ("", ""),
    ],
)
def test_plain_titles(written: str, shown: str) -> None:
    assert plain_title(written) == shown


async def test_old_automatic_titles_lose_their_marks_but_typed_ones_stay(
    tmp_path: Path,
) -> None:
    async with connect(tmp_path) as db:
        await db.execute(
            "INSERT INTO chats(id, title, title_source, created_at, updated_at) VALUES"
            " ('a', '**Garden Test**', 'auto', 'x', 'x'), ('b', '**Mine**', 'user', 'x', 'x'),"
            " ('c', '# Seed `budget`', 'auto', 'x', 'x')"
        )
        await db.commit()
        await db.executescript((MIGRATIONS / "030_plain_titles.sql").read_text())
        async with db.execute("SELECT id, title FROM chats ORDER BY id") as cursor:
            rows = await cursor.fetchall()
    assert [tuple(row) for row in rows] == [
        ("a", "Garden Test"),
        ("b", "**Mine**"),
        ("c", "Seed budget"),
    ]
