"""Excel's format codes. What's expected here is what Excel shows for them."""

import pytest

from app.files.number_format import GAP, Shown, formatted, is_date_format, is_percent, shown

ACCOUNTS = '_("$"* #,##0.00_);_("$"* \\(#,##0.00\\);_("$"* "-"??_);_(@_)'
DAY = 46379.60435185185  # Wednesday, 23 December 2026, 14:30:16.


@pytest.mark.parametrize(
    ("value", "code", "text"),
    [
        (1234.5, "General", "1234.5"),
        (0.1 + 0.2, "General", "0.3"),
        (1 / 3, "General", "0.333333333"),
        (123456789012, "General", "1.23457E+11"),
        (12345678.123456, "General", "12345678.12"),
        (0.00001234, "General", "0.00001234"),
        (0.0000123456789, "General", "1.23457E-05"),
        (0.0123456789, "General", "0.012345679"),
        (259103.248642121, "General", "259103.2486"),
        (12345678901.5, "General", "12345678902"),
        (43.625, "0.00", "43.63"),
        (1.005, "0.00", "1.01"),
        (2.5, "0", "3"),
        (-2.5, "0", "-3"),
        (0.2395, "0.0%", "24.0%"),
        (999.6, "0.0E+0", "1.0E+3"),
        (-5, "GENERAL", "-5"),
        (1234.567, "0", "1235"),
        (1234.567, "#,##0.00", "1,234.57"),
        (-1234.567, "#,##0.00", "-1,234.57"),
        (0, "#,##0", "0"),
        (0, "#", ""),
        (0.5, "#.##", ".5"),
        (5, "#.##", "5."),
        (0.4, "0", "0"),
        (-0.4, "0", "0"),
        (7, "0000", "0007"),
        (0.256, "0%", "26%"),
        (0.256, "0.0%", "25.6%"),
        (1234567, "#,##0,", "1,235"),
        (1234567, '0.0,,"M"', "1.2M"),
        (1500, '"$"#,##0,"K"', "$2K"),
        (-1250, '"$"#,##0_);[Red]\\("$"#,##0\\)', "($1,250)"),
        (1250, '"$"#,##0_);[Red]\\("$"#,##0\\)', "$1,250"),
        (5551234567, "[<=9999999]###-####;(###) ###-####", "(555) 123-4567"),
        (5551234, "[<=9999999]###-####;(###) ###-####", "555-1234"),
        (123456789, "000-00-0000", "123-45-6789"),
        (90210, "00000", "90210"),
        (12345.678, "0.00E+00", "1.23E+04"),
        (0.00012, "0.0E+0", "1.2E-4"),
        (12345.678, "##0.0E+0", "12.3E+3"),
        (0, "0.00E+00", "0.00E+00"),
        (2.25, "# ?/?", "2 1/4"),
        (0.3333, "# ??/??", "1/3"),
        (3, "# ?/?", "3"),
        (1.875, "# ?/8", "1 7/8"),
        (0, "0;-0;;@", ""),
        (5, ";;;", ""),
        (3, '0 "plots"', "3 plots"),
        (12.5, '0.0"°"', "12.5°"),
        (-3, "0;[Red]0", "3"),
        (0, "[=0]?;0%", ""),
        (0.4, "[=0]?;0%", "40%"),
        (1.5, "#,##0.00 [$€-407]", "1.50 €"),
        (99, "[$£-809]#,##0.00", "£99.00"),
        (1, "General;-General", "1"),
        (DAY, "m/d/yyyy", "12/23/2026"),
        (DAY, "yyyy-mm-dd", "2026-12-23"),
        (DAY, "yyyy\\-mm\\-dd\\Thh:mm", "2026-12-23T14:30"),
        (DAY, "[$-409]mmmm\\ d\\,\\ yyyy;@", "December 23, 2026"),
        (DAY, "[$-F800]dddd\\,\\ mmmm\\ dd\\,\\ yyyy", "Wednesday, December 23, 2026"),
        (DAY, "ddd d mmm yy", "Wed 23 Dec 26"),
        (DAY, "mmm-yy", "Dec-26"),
        (DAY, "mmmmm", "D"),
        (DAY, "h:mm AM/PM", "2:30 PM"),
        (DAY, "hh:mm:ss", "14:30:16"),
        (DAY, "h:mm:ss a/p", "2:30:16 P"),
        (DAY, "mm:ss.0", "30:16.0"),
        (DAY, "m/d/yyyy h:mm", "12/23/2026 14:30"),
        (1.5, "[h]:mm", "36:00"),
        (1.5, "[mm]:ss", "2160:00"),
        (0.00046875, "hh:mm:ss", "00:00:41"),
        (0.0208333333333333, "h:mm", "0:30"),
        (1, "m/d/yyyy", "1/1/1900"),
        (59, "m/d/yyyy", "2/28/1900"),
        (60, "m/d/yyyy", "2/29/1900"),
        (61, "m/d/yyyy", "3/1/1900"),
        (-1, "m/d/yyyy", "########"),
    ],
)
def test_as_excel_shows_it(value: float, code: str, text: str) -> None:
    assert formatted(value, code) == text


def test_accounts_leave_room() -> None:
    """The dollar sign stands at the left, and a bracket's width stays free."""
    assert shown(1234.5, ACCOUNTS) == Shown("$1,234.50", f" ${GAP}1,234.50 ")
    assert shown(-1234.5, ACCOUNTS) == Shown("$(1,234.50)", f" ${GAP}(1,234.50)")
    assert shown(0, ACCOUNTS) == Shown("$-", f" ${GAP}-\u2007\u2007 ")
    assert shown("n/a", ACCOUNTS) == Shown("n/a", " n/a ")


def test_colours_and_words() -> None:
    assert shown(-2, "0.00_);[Red]\\(0.00\\)") == Shown("(2.00)", "", "#FF0000")
    assert shown(2, "[Color10]0").colour == "index:17"
    assert shown("Alder", '"Plot: "@').text == "Plot: Alder"
    assert shown("Alder", "0.00").text == "Alder" and shown("Alder", ";;;").text == ""
    assert shown(12, "@").text == "12"


def test_kinds_of_formats() -> None:
    dates = ("m/d/yy", "[h]:mm", "mmm", '[$-409]d "of" mmmm;@', "h:mm;@")
    assert all(is_date_format(code) for code in dates)
    assert not any(is_date_format(c) for c in ("General", "0.00", '"day" 0', "[Red]0", "@", "#"))
    assert is_percent("0.0%") and is_percent("0%;[Red]-0%") and not is_percent('0"%"')


def test_nineteen_oh_four() -> None:
    assert formatted(44917, "yyyy-mm-dd", True) == "2026-12-23"
    assert formatted(44917, "dddd", True) == "Wednesday"
