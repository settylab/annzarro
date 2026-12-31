"""The "In this dataset" cards say what a set is for and what loading it changes (design 0.10.0, "Words for the story").

A card's panel strip lists the panels on a click; above them it shows the set's `description` as text and the "What will
change" block, the same `extras` the saved sets' strips draw. A description written as HTML is shown as the characters it
is made of: no element is created from it. Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import urllib.parse

import pytest

from annzarro.tests.browser.test_dataset_sets_load import (  # noqa: F401  (fixture: browser, page; helpers)
    _serve, _open, _dialog, _card, _ready, browser, page,
)
from annzarro.tests.core.panel_sets_store import sample_set

HTML = '<img src=x onerror="window.__pwned=1"><script>window.__pwned=1</script>\nSecond line: **not bold**'
POP = "[data-popover='set-panels']"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    sets = {"Story": sample_set("Story", description=HTML), "Plain": sample_set("Plain")}
    proc, root, store = _serve(tmp_path_factory, False, sets)
    yield f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}"
    proc.terminate()
    proc.wait(10)


def _list(page, name):
    section = _dialog(page)
    card = _ready(_card(section, name))
    strip = card.locator(".session-card-preview")
    strip.locator("i[data-panel-index='0']").first.wait_for(timeout=30000)
    strip.locator("i[data-panel-index='0']").first.click()
    page.wait_for_selector(POP, timeout=10000)
    page.wait_for_selector(f"{POP} .change-card", timeout=10000)


def test_a_cards_panel_list_has_the_set_description_as_text_and_what_will_change(server, page):
    _open(page, server)
    _list(page, "Story")
    shown = page.locator(f"{POP} .set-description")
    assert shown.count() == 1
    assert shown.inner_text().replace("\r", "") == HTML
    assert page.locator(f"{POP} img, {POP} script").count() == 0
    assert page.locator(f"{POP} .change-card").get_attribute("aria-label") == "What will change"
    assert page.evaluate("() => window.__pwned") is None
    assert not page.seen["errors"], page.seen["errors"]


def test_a_set_without_a_description_shows_only_what_will_change(server, page):
    _open(page, server)
    _list(page, "Plain")
    assert page.locator(f"{POP} .set-description").count() == 0
    assert page.locator(f"{POP} .change-card").count() == 1
    assert not page.seen["errors"], page.seen["errors"]
