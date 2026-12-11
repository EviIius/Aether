"""Aether's browser on invented local pages, in real headless Chromium.

Skipped where Playwright's Chromium isn't installed (`uv run playwright install chromium`).
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections.abc import AsyncIterator, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from app.browser import page as page_module
from app.browser import rules, sites
from app.browser.session import Browser
from app.errors import AppError

PAGES = Path(__file__).parent / "pages"


@pytest.fixture(scope="module")
def server() -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - the stdlib's name.
            name = self.path.split("?")[0].strip("/") or "form.html"
            path = PAGES / name
            if not path.is_file():
                self.send_response(404)
                self.end_headers()
                return
            port = self.server.server_port  # type: ignore[attr-defined]
            body = path.read_text().replace("PORT", str(port))
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *_: Any) -> None:
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


@pytest.fixture
async def browser(server: str, tmp_path: Path) -> AsyncIterator[Browser]:
    listed = [sites.Site("127.0.0.1", server + "/form.html")]
    events: list[dict[str, Any]] = []

    async def now() -> list[sites.Site]:
        return listed

    browser = Browser(tmp_path / "profile", now, headless=True, on_change=events.append)
    try:
        await browser.open(server + "/form.html")
    except AppError as exc:
        if "Executable doesn't exist" in str(exc.__cause__ or exc) or exc.code == "browser_failed":
            pytest.skip("Playwright's Chromium isn't installed")
        raise
    browser.events = events  # type: ignore[attr-defined]
    yield browser
    await browser.close()


def by_label(read: page_module.PageRead, label: str) -> page_module.Field:
    return next(f for f in read.fields if f.label == label)


async def test_a_page_reads_as_fields_and_actions(browser: Browser) -> None:
    read = await browser.read()
    labels = [f.label for f in read.fields]
    assert labels == [
        "Full name",
        "Email",
        "Social Security number",
        "Last 4 of your SSN",
        "Password",
        "Plot size",
        "Watering",
        "I need tools",
        "Anything else",
    ]  # Hidden and disabled fields are left out; the radios are one field.
    assert (
        by_label(read, "Full name").required and by_label(read, "Full name").section == "About you"
    )
    assert by_label(read, "Plot size").options == ["", "s", "l"]
    assert by_label(read, "Plot size").option_labels[1] == "Small (2 x 4)"
    water = by_label(read, "Watering")
    assert water.kind == "radio" and water.option_labels == ["I water it", "Put me on the rota"]
    assert by_label(read, "Social Security number").sensitive
    assert by_label(read, "Last 4 of your SSN").sensitive is None
    password = by_label(read, "Password")
    assert password.sensitive == "a password field" and password.value == ""  # Never read back.
    actions = {a.name: a for a in read.actions}
    assert actions["Continue"].blocked is None and actions["Help with plots"].blocked is None
    assert "Aether asks you first" in str(actions["Submit application"].blocked)
    assert "isn't on your list" in str(actions["Partner site"].blocked)
    assert actions["Email the office"].blocked
    assert any(a.blocked == "it has no name Aether can read" for a in read.actions)
    assert (await browser.read()).fingerprint == read.fingerprint


async def test_approved_values_are_typed_and_secrets_never(browser: Browser) -> None:
    read = await browser.read()
    number = {f.label: f.number for f in read.fields}
    typed = await browser.type_values(
        read.fingerprint,
        [
            (number["Full name"], "Avery Stone"),
            (number["Social Security number"], "123-45-6789"),
            (number["Anything else"], "4111 1111 1111 1111"),  # A card number in disguise.
            (number["Plot size"], "Large (4 x 8)"),
            (number["Watering"], "Put me on the rota"),
            (number["I need tools"], "yes"),
            (number["Last 4 of your SSN"], "12345"),
        ],
    )
    result = {t.label: (t.ok, t.problem) for t in typed}
    assert result["Full name"] == (True, "")
    assert result["Social Security number"] == (False, "for you to type")
    assert result["Anything else"] == (False, "for you to type")
    assert result["Last 4 of your SSN"][0] is False  # Longer than the field allows.
    page = browser.page
    assert page is not None
    assert await page.input_value("#name") == "Avery Stone"
    assert await page.input_value("#ssn") == ""
    assert await page.input_value("#notes") == ""
    assert await page.input_value("#size") == "l"
    assert await page.is_checked("input[value=rota]") and await page.is_checked("#tools")
    assert await page.title() == "Garden plot application"  # Typing never submits.


async def test_a_changed_page_stops_typing_and_pressing(browser: Browser) -> None:
    read = await browser.read()
    page = browser.page
    assert page is not None
    await page.evaluate("document.getElementById('email').remove()")
    with pytest.raises(AppError) as typed:
        await browser.type_values(read.fingerprint, [(1, "Avery Stone")])
    assert typed.value.code == "page_changed"
    fresh = await browser.read()
    help_link = next(a for a in fresh.actions if a.name == "Help with plots")
    with pytest.raises(AppError) as pressed:
        await browser.press(fresh.fingerprint, help_link.id, "Delete my account")
    assert pressed.value.code == "page_changed"  # Not the button Jake saw.
    assert await page.title() == "Garden plot application"


async def test_jake_can_press_continue_and_submit_only_once_he_confirms(browser: Browser) -> None:
    read = await browser.read()
    submit = next(a for a in read.actions if a.name == "Submit application")
    assert submit.final and submit.blocked
    with pytest.raises(AppError) as refused:
        await browser.press(read.fingerprint, submit.id, submit.name)
    assert refused.value.code == "press_refused"
    page = browser.page
    assert page is not None and await page.title() == "Garden plot application"
    unnamed = next(a for a in read.actions if not a.name)
    assert unnamed.blocked and not unnamed.final
    with pytest.raises(AppError):  # Confirming can't press a button with no name.
        await browser.press(read.fingerprint, unnamed.id, unnamed.name, confirmed=True)
    await browser.press(read.fingerprint, submit.id, submit.name, confirmed=True)
    assert await page.title() == "submitted"
    await page.evaluate("document.title = 'Garden plot application'")
    go = next(a for a in read.actions if a.name == "Continue")
    stay = await browser.press(read.fingerprint, go.id, go.name)
    assert stay is not None and stay.title == "Garden plot application"
    assert browser.notice == "The page didn't move on. It still needs: Full name"
    await browser.type_values(read.fingerprint, [(1, "Avery Stone")])
    after = await browser.press(read.fingerprint, go.id, go.name)
    assert after is not None and after.title == "Step 2"
    card = next(f for f in after.fields if f.label == "Card number")
    assert card.sensitive == "a sign-in, code or card field"


async def test_dialogs_are_cancelled_and_new_windows_closed(browser: Browser) -> None:
    read = await browser.read()
    check = next(a for a in read.actions if a.name == "Check spelling")
    await browser.press(read.fingerprint, check.id, check.name)
    page = browser.page
    assert page is not None and await page.title() == "Garden plot application"
    assert "chose Cancel" in browser.notice
    read = await browser.read()
    preview = next(a for a in read.actions if a.name == "Preview")
    await browser.press(read.fingerprint, preview.id, preview.name)
    await page.wait_for_timeout(300)
    assert browser.context is not None and len(browser.context.pages) == 1
    assert "closed it" in browser.notice


async def test_navigation_off_the_list_is_blocked(browser: Browser, server: str) -> None:
    page = browser.page
    assert page is not None
    elsewhere = server.replace("127.0.0.1", "localhost") + "/help.html"
    with pytest.raises(AppError) as refused:
        await browser.open(elsewhere)
    assert refused.value.code == "site_not_listed"
    try:
        await page.evaluate(f"location.href = {elsewhere!r}")
        await page.wait_for_timeout(500)
    except Exception:  # noqa: BLE001 - the aborted navigation may surface here.
        pass
    assert browser.blocked == "localhost"
    assert not page.url.startswith("http://localhost")  # Chromium's own error page instead.
    assert any(e["why"] == "blocked" for e in browser.events)  # type: ignore[attr-defined]


async def test_a_page_cant_reach_other_services_on_this_mac(browser: Browser, server: str) -> None:
    page = browser.page
    assert page is not None
    other = server.replace("127.0.0.1", "localhost") + "/help.html"
    reached = await page.evaluate(
        f"fetch({other!r}, {{mode: 'no-cors'}}).then(() => true, () => false)"
    )
    assert reached is False


async def test_the_picture_is_a_jpeg(browser: Browser) -> None:
    data = await browser.picture()
    assert data[:3] == b"\xff\xd8\xff"


@pytest.mark.parametrize(
    "host, start, ok",
    [
        ("forms.example.gov", "https://forms.example.gov/start", True),
        ("*.example.gov", "https://apply.example.gov/", True),
        ("*.gov", "https://example.gov/", False),
        ("forms.example.gov", "http://forms.example.gov/", False),
        ("localhost", "http://localhost:8123/", True),
        ("forms.example.gov", "https://evil.example.com/", False),
        ("Forms Example", "https://forms.example.gov/", False),
    ],
)
def test_the_site_list_is_checked(host: str, start: str, ok: bool) -> None:
    assert (sites.problem([{"host": host, "start": start}]) is None) is ok


def test_addresses_must_be_on_a_listed_site() -> None:
    listed = [sites.Site("*.example.gov", ""), sites.Site("tax.example.com", "")]
    assert sites.allowed("https://a.b.example.gov/x", listed)
    assert sites.allowed("https://example.gov/", listed)
    assert not sites.allowed("https://example.gov.evil.com/", listed)
    assert not sites.allowed("https://user:pw@tax.example.com/", listed)
    assert not sites.allowed("http://tax.example.com/", listed)
    assert not sites.allowed("javascript:alert(1)", listed)


@pytest.mark.parametrize(
    "words, kind, secret",
    [
        ("Routing number", "text", True),
        ("Account number", "text", True),
        ("Verification code", "text", True),
        ("Employer identification number (EIN)", "text", True),
        ("Last 4 digits of SSN", "text", False),
        ("Account holder name", "text", False),
        ("Use my saved card", "checkbox", False),
        ("Email", "email", False),
    ],
)
def test_sensitive_fields(words: str, kind: str, secret: bool) -> None:
    assert (rules.sensitive(kind, kind, "", words) is not None) is secret


@pytest.mark.parametrize(
    "name, allowed",
    [
        ("Continue", True),
        ("Next", True),
        ("Save and continue", True),
        ("Back", True),
        ("Submit", False),
        ("Pay now", False),
        ("E-file my return", False),
        ("I agree", False),
        ("Sign in", True),
        ("Log in", True),
        ("Sign", False),
        ("Sign up", False),
        ("Sign in and pay", False),
        ("Delete", False),
        ("Place order", False),
        ("", False),
    ],
)
def test_final_buttons(name: str, allowed: bool) -> None:
    assert (rules.final(name) is None) is allowed


def test_addresses_hide_secret_looking_values() -> None:
    assert sites.shown("https://a.example.org/p?user=avery&pass=x1&next=/home") == (
        "https://a.example.org/p?user=avery&pass=hidden&next=%2Fhome"
    )
    assert sites.shown("https://a.example.org/p?q=plots") == "https://a.example.org/p?q=plots"
    assert "abc" not in sites.shown("https://a.example.org/cb?code=abc&state=1")


def test_secret_values() -> None:
    assert rules.secret_value("123-45-6789") and rules.secret_value("4111111111111111")
    assert not rules.secret_value("4111111111111112")  # Fails Luhn.
    assert not rules.secret_value("Avery Stone") and not rules.secret_value("(303) 555-0142")


async def test_labels_read_as_people_read_them(browser: Browser, server: str) -> None:
    await browser.open(server + "/order.html")
    read = await browser.read()
    assert read.title == "127.0.0.1"  # No title and no heading: the site's name.
    assert [(f.label, f.kind) for f in read.fields] == [
        ("Customer name", "text"),
        ("Telephone", "tel"),
        ("Plot size", "radio"),
        ("Preferred start time", "time"),
        ("Notes for the gardener", "textarea"),
    ]
    assert read.fields[2].option_labels == ["Small", "Large"]
    typed = await browser.type_values(read.fingerprint, [(3, "Large"), (4, "09:30")])
    assert all(t.ok for t in typed)
    page = browser.page
    assert page is not None and await page.input_value("input[name=start]") == "09:30"


async def test_a_form_drawn_with_aria_widgets_reads_and_fills(
    browser: Browser, server: str
) -> None:
    """Like Google Forms: questions in list items, radios, checkboxes and lists drawn with ARIA."""
    await browser.open(server + "/gform.html")
    read = await browser.read()
    assert [(f.label, f.kind, f.aria) for f in read.fields] == [
        ("Your name", "text", False),
        ("Plot size", "radio", True),
        ("Tools you need · Spade", "checkbox", True),
        ("Tools you need · Rake", "checkbox", True),
        ("Day", "select", True),
        ("Start time · Hour", "text", False),
        ("Start time · Minute", "text", False),
        ("Anything else?", "textarea", False),
    ]
    assert read.fields[0].required
    assert read.fields[1].option_labels == ["Small", "Large"]
    assert read.fields[4].option_labels == ["Choose", "Monday", "Saturday"]
    actions = {a.name: a.blocked for a in read.actions}
    assert actions["Next"] is None and actions["Clear form"] and actions["Submit"]
    typed = await browser.type_values(
        read.fingerprint,
        [
            (1, "Avery Stone"),
            (2, "Large"),
            (3, "yes"),
            (4, "no"),
            (5, "Saturday"),
            (6, "09"),
            (7, "30"),
            (8, "Near the shed"),
        ],
    )
    assert [t.ok for t in typed] == [True] * 8, [(t.label, t.problem) for t in typed]
    page = browser.page
    assert page is not None
    state = await page.evaluate(
        """() => ({
          size: document.querySelector('[role=radio][aria-checked=true]')?.dataset.value,
          tools: [...document.querySelectorAll('[role=checkbox][aria-checked=true]')]
            .map(e => e.getAttribute('aria-label')),
          day: document.querySelector('#day [aria-selected=true]').dataset.value,
          hour: document.getElementById('hour').value,
          title: document.title,
        })"""
    )
    assert state == {
        "size": "Large",
        "tools": ["Spade"],
        "day": "Saturday",
        "hour": "09",
        "title": "Garden co-op sign-up",
    }
    again = await browser.read()  # Reading what was typed back: the page shows it.
    assert again.field(2) is not None and again.field(2).value == "Large"  # type: ignore[union-attr]
    assert again.field(5) is not None and again.field(5).value == "Saturday"  # type: ignore[union-attr]


async def middle(browser: Browser, selector: str) -> tuple[float, float]:
    page = browser.page
    assert page is not None
    box = await page.locator(selector).bounding_box()
    assert box is not None
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


async def test_the_live_view_follows_the_page_and_lets_go(browser: Browser, server: str) -> None:
    await browser.open(server + "/signin.html")
    frames = browser.live(400, 640)
    first = await asyncio.wait_for(anext(frames), 10)
    assert first is not None and first["data"] and (first["width"], first["height"]) == (400, 640)
    assert first["scroll"] == 0
    page = browser.page
    assert page is not None and page.viewport_size == {"width": 400, "height": 640}
    await page.evaluate("document.body.style.background = 'rgb(200, 230, 200)'")
    second = await asyncio.wait_for(anext(frames), 10)
    assert second is not None and second["data"] != first["data"]
    await frames.aclose()
    assert browser.cast is None and browser.frame == ""  # Nothing kept once nobody watches.
    assert page.viewport_size == {"width": 1280, "height": 900}


async def test_jake_types_his_own_sign_in_and_nothing_keeps_it(
    browser: Browser, server: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    await browser.open(server + "/signin.html")
    assert (await browser.type_text("early"))["done"] is False  # No field has the keyboard.
    x, y = await middle(browser, "#user")
    tapped = await browser.tap(x, y, "")
    assert tapped["done"] and tapped["focus"] == {
        "label": "Username",
        "secret": False,
        "send": "Sign in",
    }
    assert (await browser.type_text("avery"))["focus"]["label"] == "Username"
    moved = await browser.key("Tab", "")
    assert moved["focus"] == {"label": "Password", "secret": True, "send": "Sign in"}
    await browser.type_text("correct horse 42")
    page = browser.page
    assert page is not None
    assert await page.input_value("#user") == "avery"
    assert await page.input_value("#pass") == "correct horse 42"
    read = await browser.read()  # What the model would see: the password is blanked.
    assert by_label(read, "Password").value == "" and by_label(read, "Password").sensitive
    signed = await browser.key("Enter", "")  # Signing in finishes nothing: no confirm.
    assert signed["done"] and signed["pressed"] == "Enter (Sign in)"
    assert (await page.title()) == "Step 2"
    kept = " ".join(r.getMessage() for r in caplog.records) + repr(browser.events)  # type: ignore[attr-defined]
    assert "correct horse" not in kept and "hidden" in kept  # The page put it in its address.
    assert "correct" not in browser.state()["url"] and "user=avery" in browser.state()["url"]
    assert "correct" not in (await browser.read()).url
    with pytest.raises(AppError) as bad:
        await browser.key("F12", "")
    assert bad.value.code == "bad_key"


async def test_a_tap_on_a_final_button_waits_for_his_yes(browser: Browser, server: str) -> None:
    await browser.open(server + "/signin.html")
    page = browser.page
    assert page is not None
    x, y = await middle(browser, "#send")
    asked = await browser.tap(x, y, "")
    assert asked == {"done": False, "confirm": "Send message"}
    assert await page.title() == "Garden co-op sign in"
    assert (await browser.tap(x, y, "Something else"))["confirm"] == "Send message"
    sent = await browser.tap(x, y, "Send message")
    assert sent["done"] and sent["pressed"] == "Send message" and sent["confirmed"]
    assert await page.title() == "sent"
    x, y = await middle(browser, "#pay")  # A div that acts as a button asks too.
    assert (await browser.tap(x, y, ""))["confirm"] == "Pay now"
    assert await page.title() == "sent"
    assert (await browser.tap(x, y, "Pay now"))["done"] and await page.title() == "paid"
    x, y = await middle(browser, "#plain")  # Plain text isn't a button.
    plain = await browser.tap(x, y, "")
    assert plain["done"] and plain["pressed"] == "" and plain["focus"] is None


async def test_enter_asks_when_it_would_send_a_form(browser: Browser, server: str) -> None:
    await browser.open(server + "/signin.html")
    page = browser.page
    assert page is not None
    await browser.tap(*await middle(browser, "#message"), "")
    await browser.type_text("Hello")
    asked = await browser.key("Enter", "")
    assert asked == {"done": False, "confirm": "Send message"}
    assert await page.title() == "Garden co-op sign in"
    assert (await browser.key("Enter", "Send message"))["confirmed"]
    assert await page.title() == "sent"
    await browser.tap(*await middle(browser, "#q"), "")  # A form with no button at all.
    assert (await browser.key("Enter", ""))["confirm"] == "the form"
    await browser.key("Enter", "the form")
    assert await page.title() == "searched"
    await browser.key("Backspace", "")  # Other keys go straight through.


async def test_a_swipe_scrolls_the_page(browser: Browser, server: str) -> None:
    await browser.open(server + "/signin.html")
    page = browser.page
    assert page is not None
    moved = await browser.scroll(100, 100, 600)
    assert moved["done"] and moved["scroll"] == 600 and not moved["inner"]
    assert await page.evaluate("window.scrollY") == 600
    back = await browser.scroll(100, 100, -10_000)  # Stops at the top.
    assert back["scroll"] == 0


async def test_the_profile_never_offers_to_save_a_password(
    browser: Browser, tmp_path: Path
) -> None:
    prefs = json.loads((tmp_path / "profile" / "Default" / "Preferences").read_text())
    assert prefs["credentials_enable_service"] is False
    assert prefs["profile"]["password_manager_enabled"] is False
    assert prefs["autofill"]["profile_enabled"] is False
    await browser.close()
    await browser.start()  # Chromium rewrites the file; the settings stay.
    prefs = json.loads((tmp_path / "profile" / "Default" / "Preferences").read_text())
    assert prefs["credentials_enable_service"] is False


async def test_the_window_follows_the_setting_on_the_next_open(
    browser: Browser, server: str
) -> None:
    first = browser.context
    assert browser.headless and browser.state()["window"] is False
    browser.headless = False  # As if it had started with a window before Jake turned it off.
    await browser.open(server + "/signin.html")
    assert browser.context is not first and browser.headless  # Started again, no window.
    assert browser.page is not None and browser.page.url.endswith("/signin.html")
    choice = {"window": True}

    async def window() -> bool:
        return choice["window"]

    browser.forced, browser.window_now = None, window
    assert await browser.wants_headless() is False
    choice["window"] = False
    assert await browser.wants_headless() is True


async def test_the_model_sees_the_page_with_secret_fields_covered(
    browser: Browser, server: str
) -> None:
    from io import BytesIO

    from PIL import Image

    look = await browser.look()
    assert look.title == "Garden plot application" and look.top == 0
    assert "Garden plot application" in look.text and "hunter2" not in look.text
    page = browser.page
    assert page is not None
    box = await page.locator("#pw").bounding_box()
    assert box is not None
    picture = Image.open(BytesIO(look.picture)).convert("RGB")
    assert picture.size == (1280, 900)
    pixel = picture.getpixel((int(box["x"] + box["width"] / 2), int(box["y"] + box["height"] / 2)))
    assert isinstance(pixel, tuple)
    assert all(abs(int(c) - 0x8A) < 24 for c in pixel)  # Covered, not dots or text.
    await browser.open(server + "/signin.html")
    down = await browser.scroll_for("down")
    assert down.top > 0 and down.height > down.view
    bottom = await browser.scroll_for("bottom")
    assert bottom.top + bottom.view >= bottom.height - 2
    back = await browser.scroll_for("up", field=1)  # A field by number wins over direction.
    assert back.top < bottom.top
    with pytest.raises(AppError):
        await browser.scroll_for("down", field=99)


async def test_the_app_hears_when_a_page_loads_and_when_aether_works_on_it(
    browser: Browser, server: str
) -> None:
    events: list[dict[str, Any]] = browser.events  # type: ignore[attr-defined]
    events.clear()
    await browser.open(server + "/help.html")
    whys = [e["why"] for e in events]
    assert "loading" in whys and "loaded" in whys and whys.index("loading") < whys.index("loaded")
    assert browser.state()["loading"] is False
    async with browser.working("Looking at the page"):
        assert browser.state()["agent"] == "Looking at the page"
    assert browser.state()["agent"] == ""
