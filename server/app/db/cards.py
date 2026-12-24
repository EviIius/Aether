"""What he changes on a review card before he saves it. The rows stand in the draft's
`values_json`, and the model may be adding values to the same draft at that moment."""

import json
from collections.abc import Callable, Mapping
from typing import Any, Literal

from ..schemas import CardRow
from .connections import now
from .core import Store

Rows = list[dict[str, Any]]


async def rewrite(
    store: Store,
    table: Literal["form_drafts", "page_drafts"],
    identifier: str,
    work: Callable[[Rows], Rows],
) -> None:
    """Changes the rows of a draft that still waits; again if someone else wrote in between."""
    where = (identifier,)
    while True:
        row = await store.one(f"SELECT status,values_json FROM {table} WHERE id=?", where)
        if not row or row["status"] != "pending":
            return
        before = str(row["values_json"])
        after = json.dumps(work(json.loads(before)))
        await store.execute(
            f"UPDATE {table} SET values_json=?,updated_at=? "
            "WHERE id=? AND status='pending' AND values_json=?",
            (after, now(), identifier, before),
        )
        row = await store.one(f"SELECT values_json FROM {table} WHERE id=?", where)
        if not row or row["values_json"] == after:
            return


def changed(rows: Mapping[Any, CardRow], key: str) -> Callable[[Rows], Rows]:
    """The rows with what he changed. A value he put back is no change."""

    def work(fields: Rows) -> Rows:
        return [
            {**field, "mine": None if row.value == field["value"] else row.value, "keep": row.keep}
            if (row := rows.get(field[key]))
            else field
            for field in fields
        ]

    return work
