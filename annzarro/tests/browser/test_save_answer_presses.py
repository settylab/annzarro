"""Saving over a panel set, in the dataset and on the server: the question is answered by a press begun after it has stood for a moment
(static/js/ui/card-dialog.js, answerButton). What presses a button, a key or the mouse going down or coming up, is each browser's own.

Needs Playwright with Chromium, WebKit and Firefox; a browser that is not there is skipped, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import urllib.parse
import urllib.request

import pytest

from annzarro.tests.browser.test_save_in_dataset import GO, _dialog, _open, _ready, playwright, server  # noqa: F401
from annzarro.tests.browser.waits import expect_stays

PRIMARY = "#btn-confirm-session"
NAME = "QC"


@pytest.fixture(scope="module", params=["chromium", "webkit", "firefox"])
def engine(request):
    with playwright.sync_playwright() as p:
        kind = getattr(p, request.param)
        if not os.path.exists(kind.executable_path) and os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
            pytest.skip(f"no {request.param} here")
        b = kind.launch()
        yield b
        b.close()


@pytest.fixture
def asked(server, engine, request):  # noqa: F811
    """Opens a page with the dialog in which the question has just come: the page, the button that answers it, what was saved since."""
    pages = []

    def ask():
        for page in pages:
            page.close()
        pages[:] = [engine.new_page(viewport={"width": 1400, "height": 1000})]
        return _question(pages[0], *server, request.param)

    yield ask
    for page in pages:
        page.close()


def _question(page, root, data, place):
    _open(page, root, data)
    _dialog(page)
    if place == "the dataset":
        _ready(page)
    else:
        body = {"name": NAME, "dataset": str(data / "atlas.zarr"), "panelConfigs": {}, "overwrite": True}
        urllib.request.urlopen(urllib.request.Request(f"{root}/api/v1/sessions/save", data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "Origin": root}), timeout=20).read()
    page.fill("#session-name", NAME)
    saved = []
    page.on("response", lambda r: saved.append(r.url) if r.request.method == "POST" and urllib.parse.urlparse(r.url).path.endswith("/save") and r.ok else None)
    button = GO if place == "the dataset" else PRIMARY
    page.click(PRIMARY)
    page.wait_for_function("([s, says]) => { const b = document.querySelector(s); return !!b && b.textContent === says; }", arg=[button, "Save in dataset" if place == "the dataset" else "Overwrite"])
    return page, button, saved


def _early(ask, begin):
    """`begin` acts in the 0.6 s before an answer counts, and says whether it did. A slow machine can miss them: then on a new page, three times at most."""
    for _ in range(3):
        page, button, saved = ask()
        if begin(page, button):
            return page, button, saved
    pytest.fail("the case: it begins before an answer counts; missed three times, which is this set-up and not the program")


@pytest.mark.parametrize("asked", ["the dataset", "this server"], indirect=True)
@pytest.mark.parametrize("press", ["Space", "mouse"])
def test_a_press_begun_too_early_and_ended_later_saves_nothing(asked, press):
    def down(page):
        page.keyboard.down("Space") if press == "Space" else page.mouse.down()

    def begin(page, button):
        box = page.locator(button).bounding_box()
        page.focus(button)
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        down(page)
        return page.evaluate("(s) => document.querySelector(s).getAttribute('aria-disabled') === 'true'", button)

    page, button, saved = _early(asked, begin)
    up = (lambda: page.keyboard.up("Space")) if press == "Space" else page.mouse.up
    page.wait_for_function("(s) => document.querySelector(s).getAttribute('aria-disabled') !== 'true'", arg=button)
    up()
    expect_stays(lambda: saved == [], "that press answers nothing", page=page, seconds=1)
    assert page.is_visible(button)
    down(page)
    up()
    page.wait_for_selector("#session-modal", state="hidden", timeout=30000)
    assert len(saved) == 1, "a press of its own does"


@pytest.mark.parametrize("asked", ["the dataset"], indirect=True)
def test_the_tick_leaves_a_question_that_was_read_answerable(asked):
    """"Offer this panel set" draws the question anew: before an answer counts it waits its time, afterwards it does not wait again."""
    ticked = "(s) => { const waits = () => document.querySelector(s).getAttribute('aria-disabled'), before = waits(); document.querySelector('.dataset-offer-tick').click(); return [before, waits()]; }"
    said = []

    def begin(page, button):
        said[:] = page.evaluate(ticked, button)
        return said[0] == "true"

    page, button, saved = _early(asked, begin)
    assert said == ["true", "true"]
    page.wait_for_function("(s) => document.querySelector(s).getAttribute('aria-disabled') !== 'true'", arg=button)
    assert page.evaluate(ticked, button) == ["false", "false"]
    page.click(button)
    page.wait_for_selector("#session-modal", state="hidden", timeout=30000)
    assert len(saved) == 1
