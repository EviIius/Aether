"""Notes put back into their layout in code (office/template.py). All invented."""

from app.office import template

TABLE = """| Item | Detail |
|---|---|
| **Meeting date** | Tuesday, December 8, 2026, starting at 9:30 AM, 42 minutes long |
| **Our team** | Priya (ran it), Drew |"""
BOX = """> [!NOTE] Note on the transcript
> No speaker labels.
>
> **Readings used:** Avery ("Avary")"""

MESSY = f"""Sure! Here are the notes you asked for.

# Detailed notes: Garden co-op stand-up: Seeds and Beds (December 8, 2026)

{TABLE}

| Referenced | Larch & Sons (deliver the compost) |
|---|---|
| **Purpose** | Settle the spring order [1] |

{BOX}

{BOX}

**Seeds go out Friday.** Avery sends the order [2].

**Beds need compost.** The north ones first.

```flow
type: steps
title: How a seed order goes out
- Ask (blue): members ask for seeds
- Order (green): Avery orders them
```

## 5. Open questions

- Who waters in July?

### Action Items

| Owner | Action | When |
|---|---|---|
| Avery | Send the seed order | Friday |

### Discussion, in order

**The north beds**

- Blake said they need compost.

### 2.7 Seeds

- Casey asked who orders them. Avery does.

## Key decisions

- Order seeds on Friday.

## What still needs covering

| Topic | Notes |
|---|---|

## How to order seeds

### Steps

| Step | Who has it | What it means |
|---|---|---|
| Count | Casey | Trays that are empty |
| <Step> | <who> | <what> |

Let me know if you want any changes!
"""


def test_a_messy_draft_comes_back_in_its_layout() -> None:
    fixed = template.repair(MESSY)
    lines = fixed.split("\n")
    assert lines[0] == "# Garden co-op stand-up: Seeds and Beds"  # Its table has the date.
    assert "Sure!" not in fixed and "Let me know" not in fixed
    assert "[1]" not in fixed and "[2]" not in fixed
    assert [line for line in lines if line.startswith("## ")] == [
        "## 1. Summary",
        "## 2. How to order seeds",
        "## 3. Discussion, in order",
        "## 4. Decisions",
        "## 5. Action items",
        "## 6. Open questions",  # Nothing was left to cover: that part is gone.
    ]
    assert [line for line in lines if line.startswith("### ")] == [
        "### 2.1 Steps",
        "### 3.1 The north beds",
        "### 3.2 Seeds",
    ]
    # The table that was broken off is one again, and a box that came twice is there once.
    top = fixed[: fixed.index("## 1.")]
    assert top.count("|---|---|") == 1 and top.count("[!NOTE]") == 1
    assert "| Referenced | Larch & Sons (deliver the compost) |\n| **Purpose**" in top
    # The summary that had no heading is a numbered list, and its figure comes after it.
    summary = fixed[fixed.index("## 1.") : fixed.index("## 2.")]
    assert "1. **Seeds go out Friday.** Avery sends the order.\n2. **Beds need" in summary
    assert summary.index("```flow") > summary.index("2. **Beds")
    assert "| Action | Owner | When |\n" in fixed
    assert "| Send the seed order | Avery | Friday |" in fixed
    assert "<" not in fixed  # A place that wasn't filled in.


def test_repair_keeps_every_line_the_model_wrote() -> None:
    fixed = template.repair(MESSY)
    for line in (
        "- Blake said they need compost.",
        "- Order seeds on Friday.",
        "- Order (green): Avery orders them",
        "| Count | Casey | Trays that are empty |",
        "- Who waters in July?",
        '> **Readings used:** Avery ("Avary")',
    ):
        assert line in fixed


def test_repair_is_stable() -> None:
    once = template.repair(MESSY)
    assert template.repair(once) == once


def test_a_section_that_says_there_is_nothing_is_left_out() -> None:
    text = (
        "# Seeds: The order\n\n## 1. Summary\n\n1. **Done.** It went out.\n\n"
        "## 2. Decisions\n\nNone were made on this call.\n\n"
        "## 3. Open questions\n\n- None.\n\n## 4. Watering rota\n\n- None of the taps work.\n"
        "- Drew looks at them.\n"
    )
    headings = [line for line in template.repair(text).split("\n") if line.startswith("## ")]
    assert headings == ["## 1. Summary", "## 2. Watering rota"]


def test_figures_beyond_the_budget_are_dropped_from_the_end() -> None:
    block = "```flow\ntype: steps\ntitle: {0}\n- A (blue): one\n- B (green): two\n```\n"
    text = (
        "# Two figures: Seeds\n\n## 1. Summary\n\n1. **It works.** Yes.\n\n"
        + block.format("First")
        + "\n"
        + block.format("Second")
    )
    fixed = template.repair(text, figures=1)
    assert "title: First" in fixed and "title: Second" not in fixed
    assert template.repair(text, figures=2).count("```flow") == 2


def test_text_that_is_not_notes_is_left_alone() -> None:
    plain = "A short answer [1] with no title.\n\n- one\n- two\n"
    assert template.repair(plain) == plain
    headed = "# Just a heading\n\nNo sections here [1].\n"
    assert template.repair(headed) == headed


def test_flow_lines_inside_fences_are_never_touched() -> None:
    text = (
        "# Fences: What stays\n\n## 1. Summary\n\n1. **One.** Point.\n\n"
        "```flow\ntype: steps\ntitle: Keep [1] here\n- A (blue): x [2]\n## not a heading\n```\n"
    )
    fixed = template.repair(text)
    assert "title: Keep [1] here" in fixed and "- A (blue): x [2]" in fixed
    assert "\n## not a heading\n" in fixed


def test_headings_are_counted_again() -> None:
    text = (
        "# Seeds\n\n## 1. Summary\n\n## 3. Discussion, in order\n\n### 3.2 Beds\n\n### 3.5 Taps\n\n"
        "## Extra\n\n```\n## 9. In code\n```\n\n## 7. Open questions\n"
    )
    assert [line for line in template.renumbered(text).split("\n") if line.startswith("#")] == [
        "# Seeds",
        "## 1. Summary",
        "## 2. Discussion, in order",
        "### 2.1 Beds",
        "### 2.2 Taps",
        "## Extra",  # It never had a number, but the next one counts it.
        "## 9. In code",
        "## 4. Open questions",
    ]


def test_names_that_were_heard_right_are_no_readings() -> None:
    def notes(readings: str) -> str:
        return (
            "# Sync\n\n| Item | Detail |\n|---|---|\n| **Purpose** | Plan |\n\n"
            "> [!NOTE] Note on the transcript\n> No labels.\n>\n"
            f"> **Readings used:** {readings}\n\n"
            "## 1. Summary\n\n1. **Done.** It went well.\n"
        )

    kept = 'Larch & Sons ("large and sons"); eGRC ("EGRC", "GRD"); PPE = protective gear'
    out = template.repair(notes(f'ORP ("ORP"); {kept}; RADAR ("radar")'))
    assert f"> **Readings used:** {kept}\n" in out
    out = template.repair(notes('ORP ("ORP"); Avery ("Avery")'))
    assert "Readings used" not in out and "> No labels." in out
