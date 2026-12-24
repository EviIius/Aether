"""The letters of Office's symbol fonts as signs that any font has: a phone has neither Wingdings
nor Symbol, and a file only says "letter § of Wingdings"."""

GREEK = "ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖ"
SMALL_GREEK = "αβχδεφγηιϕκλμνοπθρστυϖωξψζ"
SYMBOL = {
    **dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", GREEK, strict=True)),
    **dict(zip("abcdefghijklmnopqrstuvwxyz", SMALL_GREEK, strict=True)),
    '"': "∀", "$": "∃", "'": "∋", "*": "∗", "-": "−", "@": "≅", "\\": "∴", "^": "⊥", "`": "‾",
    "~": "∼",
    **dict(
        zip(
            map(chr, range(0xA0, 0xFF)),
            "€ϒ′≤⁄∞ƒ♣♦♥♠↔←↑→↓°±″≥×∝∂•÷≠≡≈…⏐⎯↵ℵℑℜ℘⊗⊕∅∩∪⊃⊇⊄⊂⊆∈∉∠∇®©™∏√⋅¬∧∨⇔⇐⇑⇒⇓"
            "◊〈®©™∑⎛⎜⎝⎡⎢⎣⎧⎨⎩⎪\0〉∫⌠⎮⌡⎞⎟⎠⎤⎥⎦⎫⎬⎭",
            strict=True,
        )
    ),
}  # fmt: skip
SIGNS = {
    "wingdings": {
        "§": "▪", "Ø": "➢", "ü": "✔", "q": "❑", "v": "❖", "à": "➔", "l": "●", "n": "■", "u": "◆",
        "w": "⬥", "ð": "⇨", "è": "➔", "û": "✘", "ý": "☒", "þ": "☑", "o": "□", "¨": "◻", "Ä": "➔",
        "s": "⬧", "J": "☺", "F": "☞", "Ú": "✧", "¡": "○", "¢": "○", "ú": "▫",
    },
    "wingdings 2": {
        "\x97": "●", "\x98": "●", "\x99": "○", "\x9a": "○", "\x9b": "○", "\x9c": "◉", "\x9f": "▪",
        "\xa0": "▪", "\xa1": "■", "\xa2": "■", "\xa3": "□", "\xa4": "□", "\xa5": "□",
        "\xab": "⬩", "\xac": "⬥", "\xad": "◆", "\xae": "◆", "\xaf": "◇", "P": "✔", "O": "✘",
    },
    "wingdings 3": {
        "p": "▲", "q": "▼", "r": "△", "s": "▽", "t": "◀", "u": "▶", "v": "◁", "w": "▷", "|": "◂",
        "}": "▸", "~": "▴", "\x7f": "▾", "\xad": "▸",
    },
    "webdings": {"4": "▸", "3": "◂", "5": "▴", "6": "▾", "g": "■", "n": "●", "a": "✔", "r": "✘"},
    "symbol": SYMBOL,
}  # fmt: skip


def symbols(font: str) -> bool:
    return font.lower() in SIGNS


def signed(char: str, font: str, unknown: str = "•") -> str:
    """One letter of a font as a sign any font has. `unknown` is for the ones without."""
    if char and 0xF000 <= ord(char[0]) <= 0xF0FF:
        char = chr(ord(char[0]) - 0xF000)
    if not symbols(font) or (char and ord(char[0]) > 0xFF):
        return char or unknown
    if font.lower() == "symbol" and "!" <= char <= "?":  # Digits and the like are themselves.
        return SYMBOL.get(char, char)
    return SIGNS[font.lower()].get(char, char if char.isspace() else unknown)
