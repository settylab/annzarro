"""The Undo and Redo of the view: two buttons left of the focus fields, and the keys Cmd or Ctrl+Z and Shift+Cmd or Ctrl+Z.

They name the step they take, never disable for a load, queue rapid presses into one history.go, and the key is the view's everywhere
outside text fields and dialogs (0.8.4 undo design, tests 5, 8, 9, 10, 11, 13 of A8.2).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

from annzarro.tests.browser.loading_helpers import make_link, start_server
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import wait_for_open

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

SIX = tuple(f"cell-plot-{k}" for k in "ABCDEF")
AZ_IDX = "() => (history.state && history.state.azIdx) || 0"
TILE_COUNT = "(n) => document.querySelectorAll('.tile-container .tile[data-tile-id]').length === n"
BUTTON = "(id) => { const b = document.getElementById(id); return { title: b.title, label: b.getAttribute('aria-label'), disabled: b.getAttribute('aria-disabled') }; }"
POPS = "() => window.__pops"
# presses with no time between them: one task, so each lands while the step before is still on its way
PRESS = """({ key, times, shift }) => { for (let i = 0; i < times; i++) document.body.dispatchEvent(new KeyboardEvent('keydown',
    { key, ctrlKey: true, shiftKey: !!shift, bubbles: true, cancelable: true })); }"""
COUNT_POPS = "window.__pops = 0; window.addEventListener('popstate', () => { window.__pops++; }, true);"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory)
    yield root, data
    proc.terminate()
    proc.wait(10)


def _open(browser, root, data, ids=SIX, init=None, width=1400):
    context = browser.new_context(viewport={"width": width, "height": 900})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script(COUNT_POPS)
    if init:
        page.add_init_script(init)
    page.goto(make_link(root, data / "fixture_small.zarr", ids))
    wait_for_open(page)
    page.wait_for_function("() => document.querySelectorAll('.js-plotly-plot').length >= 2", timeout=90_000)
    page.wait_for_function("() => location.hash.startsWith('#view=z1.')", timeout=30_000)
    return page, errors


def _close(page, pid, entry):
    page.locator(f".tile[data-tile-id='{pid}'] .tile-close").first.click()
    page.wait_for_function("(n) => ((history.state && history.state.azIdx) || 0) >= n", arg=entry, timeout=30_000)


@pytest.fixture
def browser():
    pw = playwright.sync_playwright().start()
    b = pw.chromium.launch()
    yield b
    b.close()
    pw.stop()


def test_the_buttons_name_the_step_they_take(server, browser):
    root, data = server
    page, errors = _open(browser, root, data)
    mac = page.evaluate("() => /Mac|iPod|iPhone|iPad/.test(navigator.platform)")
    first = page.evaluate(BUTTON, "view-undo")
    assert first["disabled"] == "true" and first["title"] == "Nothing to undo", first
    assert page.evaluate(BUTTON, "view-redo")["title"] == "Nothing to redo"
    _close(page, "cell-plot-A", 1)
    page.wait_for_function("() => document.getElementById('view-undo').title.startsWith('Undo: close Cell Plot A')", timeout=15_000)
    undo = page.evaluate(BUTTON, "view-undo")
    assert undo["disabled"] == "false" and undo["title"].endswith("(\u2318Z)" if mac else "(Ctrl+Z)") and undo["label"] == "Undo: close Cell Plot A", undo
    page.click("#view-undo")
    page.wait_for_function(TILE_COUNT, arg=6, timeout=60_000)
    page.wait_for_function("() => document.getElementById('view-redo').title.startsWith('Redo: close Cell Plot A')", timeout=15_000)
    assert page.evaluate(BUTTON, "view-redo")["title"] == "Redo: close Cell Plot A (" + ("\u21e7\u2318Z" if mac else "Ctrl+Shift+Z") + ")"
    assert page.evaluate("() => document.getElementById('dataset-status').textContent") == "Undone: close Cell Plot A"
    page.click("#view-redo")
    page.wait_for_function(TILE_COUNT, arg=5, timeout=60_000)
    page.wait_for_function("() => document.getElementById('dataset-status').textContent === 'Redone: close Cell Plot A'", timeout=15_000)
    assert errors == [], errors


def test_without_the_navigation_api_redo_is_named_in_the_page_that_undid_and_a_reload_forgets_it(server, browser):
    root, data = server
    page, errors = _open(browser, root, data, init="Object.defineProperty(window, 'navigation', { value: undefined, configurable: true });")
    _close(page, "cell-plot-A", 1)
    page.wait_for_function("() => document.getElementById('view-undo').getAttribute('aria-disabled') === 'false'", timeout=15_000)
    page.click("#view-undo")
    page.wait_for_function(TILE_COUNT, arg=6, timeout=60_000)
    page.wait_for_function("() => document.getElementById('view-redo').title.startsWith('Redo: close Cell Plot A')", timeout=15_000)
    page.reload()
    page.wait_for_function("() => window.annzarro && window.annzarro.getDataset", timeout=90_000)
    page.evaluate("() => window.annzarro.ready")
    assert page.evaluate(BUTTON, "view-redo")["disabled"] == "true"
    assert errors == [], errors


def test_five_presses_without_a_wait_reach_the_first_view_in_at_most_two_applies(server, browser):
    root, data = server
    page, errors = _open(browser, root, data)
    for i, pid in enumerate(SIX[:5], start=1):
        _close(page, pid, i)
    page.wait_for_function(TILE_COUNT, arg=1, timeout=60_000)
    page.wait_for_function("() => document.getElementById('view-undo').title.startsWith('Undo: close')", timeout=15_000)
    page.evaluate("() => { window.__pops = 0; }")
    page.evaluate(PRESS, {"key": "z", "times": 5})
    page.wait_for_function(TILE_COUNT, arg=6, timeout=90_000)
    assert page.evaluate(AZ_IDX) == 0
    assert page.evaluate(POPS) <= 2, "five presses are one history.go after the first step"
    page.evaluate("() => { window.__pops = 0; }")
    page.evaluate(PRESS, {"key": "Z", "times": 5, "shift": True})
    page.wait_for_function(TILE_COUNT, arg=1, timeout=90_000)
    assert page.evaluate(AZ_IDX) == 5
    assert page.evaluate(POPS) <= 2
    assert errors == [], errors


def test_a_double_press_at_the_first_step_is_one_step_and_the_app_stays(server, browser):
    root, data = server
    page, errors = _open(browser, root, data)
    _close(page, "cell-plot-A", 1)
    page.keyboard.press("Control+z")
    page.keyboard.press("Control+z")
    page.wait_for_function(TILE_COUNT, arg=6, timeout=60_000)
    expect_stays(lambda: page.evaluate(AZ_IDX) == 0 and "dataset_path=" in page.evaluate("() => location.search"),
                 "a second press at the start of the history must not leave the app", page=page, seconds=2)
    assert errors == [], errors


def test_a_change_undone_at_once_is_a_step_and_redo_brings_it_back(server, browser):
    root, data = server
    context = browser.new_context(viewport={"width": 1400, "height": 900})
    page = context.new_page()
    page.goto(make_link(root, data / "fixture_small.zarr", SIX))
    wait_for_open(page)
    page.wait_for_function(TILE_COUNT, arg=6, timeout=90_000)
    # the change is made before the address follows the view: the opening view is the first entry, the change the second
    page.locator(".tile[data-tile-id='cell-plot-A'] .tile-close").first.click()
    page.keyboard.press("Control+z")
    page.wait_for_function(TILE_COUNT, arg=6, timeout=60_000)
    page.wait_for_function("() => document.getElementById('view-redo').getAttribute('aria-disabled') === 'false'", timeout=30_000)
    page.click("#view-redo")
    page.wait_for_function(TILE_COUNT, arg=5, timeout=60_000)


def test_the_key_is_the_views_outside_text_fields_and_dialogs(server, browser):
    root, data = server
    page, errors = _open(browser, root, data)
    _close(page, "cell-plot-A", 1)
    _close(page, "cell-plot-B", 2)
    # focus in a panel (a control of a plot): the key steps the view
    page.locator(".tile[data-tile-id='cell-plot-C'] select").first.focus()
    page.keyboard.press("Control+z")
    page.wait_for_function("() => ((history.state && history.state.azIdx) || 0) === 1", timeout=30_000)
    page.wait_for_function(TILE_COUNT, arg=5, timeout=60_000)
    # a focused text field keeps the key: the text is undone, the view stays
    page.fill("#focused-gene", "G")
    page.focus("#focused-gene")
    page.keyboard.press("Control+z")
    expect_stays(lambda: page.evaluate(AZ_IDX) == 1, "a field's own undo must not step the view", page=page, seconds=1.5)
    page.evaluate("() => document.activeElement.blur()")
    # an open dialog keeps it
    page.click("#about-open")
    page.wait_for_function("() => document.querySelector('#about-modal.show') && document.querySelector('#about-modal').contains(document.activeElement)", timeout=10_000)
    page.keyboard.press("Control+z")
    expect_stays(lambda: page.evaluate(AZ_IDX) == 1, "a dialog keeps the key", page=page, seconds=1.5)
    page.keyboard.press("Escape")
    page.wait_for_function("() => !document.querySelector('#about-modal.show')", timeout=10_000)
    assert errors == [], errors


WIDTHS = [768, 900, 992, 1280, 1600]
BOXES = """() => { const r = (s) => { const b = document.querySelector(s).getBoundingClientRect(); return { l: b.left, t: b.top, r: b.right, b: b.bottom, w: b.width }; };
    return { undo: r('#view-undo'), redo: r('#view-redo'), back: r('#gene-history-back'), gene: r('#focused-gene'), label: r('label[for=focused-gene]'), cell: r('#focused-cell'), vw: innerWidth }; }"""


def _apart(a, b):
    return a["r"] <= b["l"] + 1 or b["r"] <= a["l"] + 1 or a["b"] <= b["t"] or b["b"] <= a["t"]


@pytest.mark.parametrize("width", WIDTHS)
def test_the_buttons_are_visible_clickable_and_clear_of_the_focus_fields_at_every_width(server, browser, width):
    root, data = server
    page, errors = _open(browser, root, data, width=width)
    box = page.evaluate(BOXES)
    undo, redo, back = box["undo"], box["redo"], box["back"]
    assert abs(undo["t"] - back["t"]) <= 1 and abs(undo["b"] - back["b"]) <= 1, (undo, back)
    assert undo["r"] <= redo["l"] + 1 and redo["r"] <= back["l"] + 1, "Undo, Redo, then the gene arrows, left to right"
    label = box["label"]
    assert label["l"] >= redo["r"] - 1, "the label of the gene field is not above Undo and Redo"
    assert label["l"] >= back["l"] - 1 and label["l"] <= back["l"] + 12, "the label starts above the gene back arrow"
    assert 0 <= undo["l"] and redo["r"] <= box["vw"]
    for name in ("undo", "redo"):
        assert _apart(box[name], box["gene"]) and _apart(box[name], box["cell"]), (name, box)
    assert _apart(box["gene"], box["cell"]), box
    assert page.is_visible("#view-undo") and page.is_visible("#view-redo")
    _close(page, "cell-plot-A", 1)
    page.wait_for_function("() => document.getElementById('view-undo').getAttribute('aria-disabled') === 'false'", timeout=15_000)
    page.click("#view-undo")      # Playwright refuses the click when another element covers the button
    page.wait_for_function(TILE_COUNT, arg=6, timeout=60_000)
    assert errors == [], errors


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_buttons_keep_their_place_in_both_themes(server, browser, theme):
    root, data = server
    page, errors = _open(browser, root, data, width=900)
    page.click(f'#theme-toggle button[data-theme-mode="{theme}"]')
    page.wait_for_function("(t) => document.documentElement.getAttribute('data-theme') === t", arg=theme)
    assert page.is_visible("#view-undo") and page.is_visible("#view-redo")
    assert errors == [], errors


def test_the_order_of_the_header_controls_by_keyboard_is_undo_redo_then_the_gene_arrows(server, browser):
    root, data = server
    page, errors = _open(browser, root, data)
    order = page.evaluate("() => [...document.querySelectorAll('#view-undo, #view-redo, #gene-history-back, #gene-history-forward, #focused-gene')].map(e => e.id)")
    assert order == ["view-undo", "view-redo", "gene-history-back", "gene-history-forward", "focused-gene"]
    assert errors == [], errors


SLOW_BACK = """(() => { const back = History.prototype.back; History.prototype.back = function () { setTimeout(() => back.call(this), 1600); }; })()"""


def test_a_second_press_while_a_slow_step_is_still_on_its_way_does_not_leave_the_app(server, browser):
    """A step that takes longer than a second to land (a busy computer): the next press must queue behind it, not start a second step."""
    root, data = server
    page, errors = _open(browser, root, data, init=SLOW_BACK)
    _close(page, "cell-plot-A", 1)
    page.evaluate("() => { window.__t0 = performance.now(); }")
    page.keyboard.press("Control+z")
    # the press is 1.3 s old and the browser has not stepped (the step lands at 1.6 s): the user presses again. The page's own timer for a
    # step that never lands is 1 s; the wait is for that moment, there is nothing in the page to wait on.
    page.wait_for_function("() => performance.now() - window.__t0 > 1300 && ((history.state && history.state.azIdx) || 0) === 1", timeout=10_000)
    page.keyboard.press("Control+z")
    page.wait_for_function(TILE_COUNT, arg=6, timeout=60_000)
    expect_stays(lambda: page.evaluate(AZ_IDX) == 0 and "dataset_path=" in page.evaluate("() => location.search"),
                 "a press during a slow step must not step out of the first entry", page=page, seconds=2.5)
    assert errors == [], errors
