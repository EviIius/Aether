"""Verify the exact G2 token pairs used by the interface, without third-party libraries.

TH1 adds palettes (web/src/styles/palettes.css). Every palette is checked in each mode it
offers, with the cascade the browser applies: base tokens, then the palette's light block,
then its dark block in dark mode. Cobalt's palette blocks must match the base tokens.
"""
import re
from pathlib import Path

STYLES = Path(__file__).resolve().parents[1] / "web/src/styles"
CSS = STYLES / "globals.css"
PALETTES = STYLES / "palettes.css"
PROJECTS = STYLES / "projects.css"
COMPOSER = STYLES / "composer.css"
EDITS = STYLES / "edits.css"


def luminance(hex_color: str) -> float:
    values = [int(hex_color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    channels = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in values]
    return sum(value * weight for value, weight in zip(channels, (0.2126, 0.7152, 0.0722), strict=True))


def ratio(first: str, second: str) -> float:
    light, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (light + .05) / (dark + .05)


def tokens(block: str) -> dict[str, str]:
    return {key: value for key, value in re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})", block)}


def pairs() -> list[tuple[str, str, float]]:
    surfaces = ("bg", "bg-sidebar", "surface", "surface-2", "user-bubble", "code-bg")
    result = [(foreground, background, threshold) for background in surfaces for foreground, threshold in (("text", 11.8), ("text-2", 6.4), ("text-3", 4.5), ("brand", 4.7))]
    # G2's exact dark text/surface-3 pair is 10.52:1, below its stated body target.
    # Preserve the locked palette; pressed-row labels must meet AA (4.5:1).
    # This spec discrepancy is documented in docs/PHASE-0-REPORT.md.
    result += [("text", "surface-3", 4.5), ("on-brand", "brand", 5.5), ("brand", "brand-soft", 4.5), ("text-2", "brand-soft", 4.5)]
    result += [("line-input", surface, 3.2) for surface in ("bg", "surface")]
    result += [("on-brand", "danger", 4.5)]
    result += [(foreground, background, 4.5) for foreground in ("danger", "warning") for background in ("bg", "surface", "surface-2")]
    result += [("cat-" + cat, bg, 3) for cat in ("input", "ai", "knowledge", "media", "logic", "review", "output") for bg in ("cat-" + cat + "-tint", "surface")]
    result += [("text", "note-" + tone, 4.5) for tone in ("neutral", "amber", "rose", "teal")]
    # TH1: the signature fill carries an icon or a knob, and citations stay readable.
    result += [("on-brand-fill", "brand-fill", 4.5), ("cite-text", "cite-bg", 7)]
    return result


def check(name: str, theme: dict[str, str], failures: list[str]) -> int:
    count = 0
    for foreground, background, threshold in pairs():
        actual = ratio(theme[foreground], theme[background])
        count += 1
        # G2 contrast figures are rounded to one decimal; allow only .001 numerical tolerance.
        if actual + .001 < threshold:
            failures.append(f"{name}: {foreground}/{background} = {actual:.3f}, requires {threshold}")
    return count


def palette_blocks(css: str) -> dict[str, dict[str, dict[str, str]]]:
    found: dict[str, dict[str, dict[str, str]]] = {}
    for palette, dark, block in re.findall(r'^\[data-palette="([\w-]+)"\](\[data-theme="dark"\])?\s*\{([^}]+)\}', css, re.M):
        values = tokens(block)
        if values:
            found.setdefault(palette, {})["dark" if dark else "light"] = values
    return found


def top_level_words(css: str) -> dict[tuple[str, str], str]:
    """The thinking slider's top colour as text (`--ultra-text`), by palette and mode; "" is
    what a palette without its own gets."""
    found: dict[tuple[str, str], str] = {}
    for palette, dark, block in re.findall(r'^\[data-palette="([\w-]+)"\](\[data-theme="dark"\])?\s*\{([^}]+)\}', css, re.M):
        if "ultra-text" in tokens(block):
            found[palette, "dark" if dark else "light"] = tokens(block)["ultra-text"]
    shared = [tokens(block)["ultra-text"] for block in re.findall(r"^\[data-palette\](?:\[data-theme=\"dark\"\])?\s*\{([^}]+)\}", css, re.M)]
    found["", "light"], found["", "dark"] = shared
    return found


def mixed(first: str, second: str, share: float) -> str:
    """`first` over `second`, as color-mix(in srgb, first share, transparent) looks on it."""
    pairs_of = zip(*([int(color[i : i + 2], 16) for i in (1, 3, 5)] for color in (first, second)), strict=True)
    return "#" + "".join(f"{round(a * share + b * (1 - share)):02x}" for a, b in pairs_of)


def check_projects(name: str, theme: dict[str, str], inks: dict[str, str], tile: float, failures: list[str]) -> int:
    """The nine project colours: an icon on its own on every ground, and on its tile."""
    count = 0
    for color, ink in inks.items():
        grounds = {key: theme[key] for key in ("bg", "bg-sidebar", "surface", "surface-2", "surface-3")}
        grounds |= {f"tile on {key}": mixed(ink, theme[key], tile) for key in ("bg", "surface")}
        for ground, value in grounds.items():
            count += 1
            if (actual := ratio(ink, value)) < 3:
                failures.append(f"{name}: {color}/{ground} = {actual:.3f}, requires 3")
    return count


def check_edits(name: str, theme: dict[str, str], shares: dict[str, float], failures: list[str]) -> int:
    """Drafted changes to files: new words on green, words that go on red, on a card and on the
    page of a text file, and the tick on the file's icon."""
    count = 0
    card = mixed(theme["surface-2"], theme["surface"], 0.45)
    for ground, value in {"card": card, "bg": theme["bg"]}.items():
        fresh, gone = (mixed(theme[ink], value, shares[ink]) for ink in ("success", "danger"))
        for words, on, tone, least in (
            ("text", "added", fresh, 7), ("text-2", "removed", gone, 4.5), ("text-2", "same", value, 4.5),
        ):
            count += 1
            if (actual := ratio(theme[words], tone)) < least:
                failures.append(f"{name}: {words} on {on}/{ground} = {actual:.3f}, requires {least}")
    count += 1
    if (actual := ratio(theme["success"], card)) < 3:
        failures.append(f"{name}: success/card = {actual:.3f}, requires 3")
    return count


def main() -> None:
    edits = [
        {ink: int(share) / 100 for ink, share in re.findall(r"var\(--(success|danger)\) (\d+)%", block)}
        for block in re.findall(r'(?:^:root|^\[data-theme="dark"\])\s*\{([^}]+)\}', EDITS.read_text(), re.M)[:2]
    ]
    css = CSS.read_text()
    words = top_level_words(COMPOSER.read_text())
    blocks = re.findall(r'(?:^:root|^\[data-theme="dark"\])\s*\{([^}]+)\}', css, re.M)
    themes = [tokens(block) for block in blocks[:2]]
    projects = PROJECTS.read_text()
    inks = [tokens(block) for block in re.findall(r'(?:^:root|^\[data-theme="dark"\])\s*\{([^}]+)\}', projects, re.M)[:2]]
    tiles = [int(share) / 100 for share in (*re.findall(r"--tile, (\d+)%", projects), *re.findall(r"--tile: (\d+)%", projects))]
    failures: list[str] = []
    count = 0
    for name, theme in zip(("light", "dark"), themes, strict=True):
        count += check(name, theme, failures)
        print(f"{name}: body/background {ratio(theme['text'], theme['bg']):.2f}:1; secondary {ratio(theme['text-2'], theme['surface-2']):.2f}:1; tertiary {ratio(theme['text-3'], theme['surface-2']):.2f}:1")
    palettes = palette_blocks(PALETTES.read_text())
    for palette, modes in sorted(palettes.items()):
        if "light" in modes and "dark" in modes and set(modes["light"]) != set(modes["dark"]):
            failures.append(f"{palette}: light and dark blocks must set the same tokens")
        if palette == "cobalt":
            for mode, base in zip(("light", "dark"), themes, strict=True):
                drift = sorted(key for key, value in modes[mode].items() if base.get(key, "").lower() != value.lower())
                if drift:
                    failures.append(f"cobalt/{mode}: palettes.css differs from globals.css for {', '.join(drift)}")
        # A palette with a single block (Midnight) is dark only; lib/appearance.ts forces dark.
        offered = ("light", "dark") if "dark" in modes else ("dark",)
        for mode in offered:
            theme = {**themes[0]} if mode == "light" else {**themes[0], **themes[1]}
            theme.update(modes["light"])
            theme.update(modes.get("dark", {}) if mode == "dark" else {})
            count += check(f"{palette}/{mode}", theme, failures)
            count += check_projects(f"{palette}/{mode}", theme, inks[mode == "dark"], tiles[mode == "dark"], failures)
            count += check_edits(f"{palette}/{mode}", theme, edits[mode == "dark"], failures)
            word = words.get((palette, mode), words["", mode])
            for background in ("surface", "surface-2"):
                count += 1
                if (actual := ratio(word, theme[background])) < 4.5:
                    failures.append(f"{palette}/{mode}: ultra-text/{background} = {actual:.3f}, requires 4.5")
    if failures:
        raise SystemExit("\n".join(failures))
    print(f"Contrast: {count} token pairs passed ({len(palettes)} palettes).")


if __name__ == "__main__":
    main()
