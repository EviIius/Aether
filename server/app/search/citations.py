import re
from collections.abc import Callable, Iterable, Mapping

CODE = re.compile(r"(```[\s\S]*?(?:```|$)|`[^`\n]*`)")


def outside_code(text: str, transform: Callable[[str], str]) -> str:
    return "".join(part if i % 2 else transform(part) for i, part in enumerate(CODE.split(text)))


def normalize(text: str, n: int) -> str:
    def transform(t: str) -> str:
        t = re.sub(r"【(\d+)(?:†[^】]*)?】", r"[\1]", t)
        t = re.sub(r"\[\^(\d+)\]", r"[\1]", t)
        t = re.sub(r"\[(?:source|src|s)\s*:?\s*(\d+)\]", r"[\1]", t, flags=re.I)
        t = re.sub(r"\((?:source|src)\s*:?\s*(\d+)\)", r"[\1]", t, flags=re.I)
        t = re.sub(
            r"\[(\d+(?:\s*[,;]\s*\d+)+)\]",
            lambda m: "".join("[" + v.strip() + "]" for v in re.split(r"[,;]", m[1])),
            t,
        )
        t = re.sub(
            r"\[(\d+)\s*[-–]\s*(\d+)\]",
            lambda m: (
                "".join(f"[{i}]" for i in range(int(m[1]), int(m[2]) + 1))
                if 0 <= int(m[2]) - int(m[1]) <= 9
                else m[0]
            ),
            t,
        )
        t = re.sub(r"\s?\[(\d+)\](?!\()", lambda m: m[0] if 1 <= int(m[1]) <= n else "", t)
        while True:
            replaced = re.sub(r"\[(\d+)\]\[\1\](?!\()", r"[\1]", t)
            if replaced == t:
                return t
            t = replaced

    return outside_code(text, transform)


def between(
    text: str, cuts: Iterable[int], change: Callable[[str], str]
) -> tuple[str, dict[int, int]]:
    """Change each stretch between the cuts on its own, and say where each cut moved to: an
    answer's steps keep their place between its paragraphs."""
    moved: dict[int, int] = {}
    done, at = "", 0
    for cut in sorted({min(max(0, c), len(text)) for c in cuts} | {len(text)}):
        done += change(text[at:cut])
        moved[cut] = len(done)
        at = cut
    return done, moved


def normalize_between(text: str, n: int, cuts: Iterable[int]) -> tuple[str, dict[int, int]]:
    return between(text, cuts, lambda part: normalize(part, n))


LABEL = re.compile(r"[ \t]?\[(\d+)\](?!\()")
# Labels as an answer writes them: behind a word or a sentence, with a space before them.
# "a[1]" is an element, and a line that starts with "[1]" begins a list of its own.
LOOSE = re.compile(r"(?<=\S)[ \t]+\[\d{1,3}\](?!\()(?:[ \t]?\[\d{1,3}\](?!\())*(?=[\s.,;:!?|)]|$)")


def renumber(text: str, numbers: Mapping[int, int]) -> str:
    """The same labels under other numbers. One without a number there goes."""

    def new(match: re.Match[str]) -> str:
        n = numbers.get(int(match[1]))
        return "" if n is None else match[0].replace(match[1], str(n))

    return outside_code(text, lambda part: LABEL.sub(new, part))


def loose(text: str) -> str:
    """An answer without the labels that point at nothing."""
    return outside_code(text, lambda part: LOOSE.sub("", part))


def in_order(text: str) -> list[int]:
    """The numbers of the labels, as they first come up."""
    found: list[int] = []

    def collect(part: str) -> str:
        found.extend(int(match[1]) for match in LABEL.finditer(part))
        return part

    outside_code(text, collect)
    return list(dict.fromkeys(found))


def cited(text: str) -> set[int]:
    ids: set[int] = set()

    def collect(t: str) -> str:
        ids.update(int(m[1]) for m in re.finditer(r"\[(\d+)\](?!\()", t))
        return t

    outside_code(text, collect)
    return ids
