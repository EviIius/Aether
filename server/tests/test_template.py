"""Notes put back into the template's shape in code (office/template.py). All invented."""

from app.office import template

MESSY = """Sure! Here are the notes you asked for.

# Detailed notes: Garden co-op stand-up (2026-12-08)

| Item | Detail |
|---|---|
| What it was | The weekly stand-up [1] |

```flow
type: steps
title: How a seed order goes out
- Ask (blue): members ask for seeds
- Order (green): Avery orders them
```

## 2. At a glance

### 3 things to know

1. **The seed order goes out Friday.** Avery sends it [2].

## 1. The plot plan

### 1.1 Beds

- **Blake:** the north beds need compost.

## 5. Registers

### Action Items

| Owner | Action | When |
|---|---|---|
| Avery | Send the seed order | Friday |

### Key decisions

- Order seeds on Friday.

### Numbers

### Unsure readings

| As heard | Reading used |
|---|---|
| "Avary" | Avery |

Let me know if you want any changes!
"""


def test_a_messy_draft_comes_back_in_the_template() -> None:
    fixed = template.repair(MESSY)
    assert fixed.startswith("# Detailed notes: Garden co-op stand-up (2026-12-08)\n")
    assert "Sure!" not in fixed and "Let me know" not in fixed
    assert "[1]" not in fixed and "[2]" not in fixed
    lines = fixed.split("\n")
    headings = [line for line in lines if line.startswith("## ")]
    assert headings == ["## 1. At a glance", "## 2. The plot plan", "## 3. Registers"]
    assert "### 2.1 Beds" in lines
    # The figure moved into At a glance, before the things to know.
    glance, plot = lines.index("## 1. At a glance"), lines.index("## 2. The plot plan")
    flow = lines.index("```flow")
    assert glance < flow < lines.index("### 3 things to know") < plot
    subsections = [line for line in lines[lines.index("## 3. Registers") :] if "### " in line]
    assert subsections == ["### Decisions", "### Action items", "### Unsure readings"]
    assert '| "Avary" | Avery |' in lines  # The last table stays whole.


def test_repair_keeps_every_line_the_model_wrote() -> None:
    fixed = template.repair(MESSY)
    for line in (
        "- **Blake:** the north beds need compost.",
        "| Avery | Send the seed order | Friday |",
        "- Order seeds on Friday.",
        "- Order (green): Avery orders them",
        "| What it was | The weekly stand-up |",
    ):
        assert line in fixed


def test_repair_is_stable() -> None:
    once = template.repair(MESSY)
    assert template.repair(once) == once


def test_figures_beyond_the_budget_are_dropped_from_the_end() -> None:
    block = "```flow\ntype: steps\ntitle: {0}\n- A (blue): one\n- B (green): two\n```\n"
    text = (
        "# Detailed notes: Two figures (2026-12-08)\n\n## 1. At a glance\n\n"
        + block.format("First")
        + "\n"
        + block.format("Second")
        + "\n### 1 thing to know\n\n1. **It works.**\n"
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
        "# Detailed notes: Fences (2026-12-08)\n\n## 1. At a glance\n\n"
        "```flow\ntype: steps\ntitle: Keep [1] here\n- A (blue): x [2]\n```\n"
    )
    fixed = template.repair(text)
    assert "title: Keep [1] here" in fixed and "- A (blue): x [2]" in fixed
