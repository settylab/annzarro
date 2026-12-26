"""The page side of a headless export (static/js/app/headless.js): `window.annzarroHeadless`.

open() applies a panel set document onto a dataset, settled() says when the figures are final (no sleep, no quiet
window), exportPanel() makes the images as the Export button does, the recipe carries the browser the run was told it
draws in, and a question the page asks comes back to the caller instead of blocking the run.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.export import svg_recipe_text  # noqa: E402
from annzarro.tests.browser import test_focus_outside_subset as _focus  # noqa: E402
from annzarro.tests.browser.test_dark_theme import browser, server  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.test_memory_guard import STORE  # noqa: E402
from annzarro.tests.browser.test_names_dataset_scope import _serve  # noqa: E402
from annzarro.tests.browser.test_plot_options import A, B, _cfgs  # noqa: E402
from annzarro.tests.integration import present_state as ps  # noqa: E402


def _doc():
    tiles = [{"type": "tile", "id": i, "controlsVisible": True} for i in (A, B)]
    layout = {"v": 1, "hierarchy": [{"type": "split", "direction": "horizontal",
                                      "panes": [{"percentage": 50}, {"percentage": 50}], "children": tiles}],
              "controlState": {i: True for i in (A, B)}, "panelConfigs": _cfgs()}
    return {"name": "headless", "dataset": STORE, "view": {"v": 1, "subset": None, "layout": layout}}


@pytest.fixture
def page(browser, server):
    context = browser.new_context(viewport={"width": 1500, "height": 1000})
    page = context.new_page()
    page.goto(f"{server}/?dataset_path={urllib.parse.quote(STORE, safe='/')}")
    page.wait_for_function("() => !!window.annzarroHeadless", timeout=60000)
    try:
        yield page
    finally:
        context.close()


OPEN = "([doc, opts]) => window.annzarroHeadless.open(doc, opts)"
SETTLED = "([ids, opts]) => window.annzarroHeadless.settled(ids, opts)"


def test_open_settled_and_export_make_the_buttons_images(page):
    opened = page.evaluate(OPEN, [_doc(), {"dataset": STORE, "browser": "Chrome/999.1.2"}])
    assert opened["status"] == "success", opened
    assert "webgl" in opened
    done = page.evaluate(SETTLED, [[A, B], {"timeoutMs": 90000}])
    assert done["ok"] is True, done
    assert {p: v["state"] for p, v in done["panels"].items()} == {A: "ready", B: "ready"}
    # final means final: the same answer straight away, with nothing waiting
    again = page.evaluate("(ids) => window.annzarroHeadless.status(ids)", [A, B])
    assert again["waiting"] == [] and set(again["panels"]) == {A, B}

    images = page.evaluate("(id) => window.annzarroHeadless.exportPanel(id, {formats: ['png', 'svg']})", A)
    assert images["png"].startswith("data:image/png;base64,")
    assert images["svg"].lstrip().startswith("<svg") or "<svg" in images["svg"][:400]
    # the page hook is the same call: the same figure
    assert page.evaluate("(id) => window.annzarroExport(id, 'svg')", A) == images["svg"]
    # the recipe names the browser the run drew in
    recipe = json.loads(svg_recipe_text(images["svg"]))
    assert recipe["browser"] == "Chrome/999.1.2"
    assert recipe["export"]["scale"] == 1, "an SVG is vector: scale 1, as the button makes it"

    # overrides replace the panel's own size
    small = page.evaluate("(id) => window.annzarroHeadless.exportPanel(id, {formats: ['svg'], width: 640, height: 480})", A)
    assert json.loads(svg_recipe_text(small["svg"]))["export"]["width"] == 640


def test_a_figure_made_outside_a_run_names_no_browser(page):
    page.evaluate(OPEN, [_doc(), {"dataset": STORE}])
    page.evaluate(SETTLED, [[A], {"timeoutMs": 90000}])
    svg = page.evaluate("(id) => window.annzarroExport(id, 'svg')", A)
    assert "browser" not in json.loads(svg_recipe_text(svg))


def test_a_set_that_is_not_a_panel_set_is_an_answer_not_a_hang(page):
    got = page.evaluate(OPEN, [["not", "a", "set"], {"dataset": STORE}])
    assert got["status"] == "error"


def test_exporting_a_panel_without_a_plot_says_so(page):
    got = page.evaluate("() => window.annzarroHeadless.exportPanel('cell-plot-nowhere', {})")
    assert "no plot" in got["error"]
    got = page.evaluate("() => window.annzarroHeadless.reopen('cell-plot-nowhere')")
    assert got["status"] == "error"


ASK = """() => {
    const el = document.createElement('div');
    el.className = 'notification-ask';
    el.innerHTML = '<div class="notification-title">Load all 5,000,000 cells?</div><div class="notification-message">That is 50 times what is shown.</div>'
        + '<div class="notification-actions"><button data-action="all">Load all</button><button data-action="stay">Stay</button></div>';
    el.querySelector('[data-action="all"]').addEventListener('click', () => { window.__answered = 'all'; el.remove(); });
    document.body.appendChild(el);
}"""


def test_a_question_comes_back_with_the_apps_words_and_is_never_answered_for_the_user(page):
    got = page.evaluate("""async ([doc, ask]) => {
        const call = window.annzarroHeadless.open(doc, {dataset: doc.dataset});
        (0, eval)(ask)();
        return await call;
    }""", [_doc(), ASK])
    assert got["status"] == "question", got
    assert "Load all 5,000,000 cells?" in got["message"] and "50 times" in got["message"]
    assert [a["key"] for a in got["questions"][0]["actions"]] == ["all", "stay"]
    assert page.evaluate("() => window.__answered || null") is None


def test_answer_yes_presses_load_all_and_nothing_else(page):
    got = page.evaluate("""async ([doc, ask]) => {
        const call = window.annzarroHeadless.open(doc, {dataset: doc.dataset, answerYes: true});
        (0, eval)(ask)();
        return await call;
    }""", [_doc(), ASK])
    assert got["status"] == "success", got
    assert page.evaluate("() => window.__answered") == "all"


def test_a_panel_that_waits_for_a_question_is_final_with_the_question_as_its_state(page):
    page.evaluate("(ask) => (0, eval)(ask)()", ASK)
    got = page.evaluate(SETTLED, [["cell-plot-never"], {"timeoutMs": 30000}])
    assert got["ok"] is True
    assert got["panels"]["cell-plot-never"]["state"] == "question"
    assert "Load all 5,000,000 cells?" in got["panels"]["cell-plot-never"]["message"]


def test_a_closed_panel_is_reopened_with_its_id_and_drawn(page):
    doc = _doc()
    closed = "cell-plot-C"
    doc["view"]["layout"]["panelConfigs"][closed] = {**_cfgs()[B], "id": closed}
    assert page.evaluate(OPEN, [doc, {"dataset": STORE}])["status"] == "success"
    assert page.evaluate(SETTLED, [[A, B], {"timeoutMs": 90000}])["ok"] is True
    assert closed not in page.evaluate("() => window.annzarroPlots()")
    assert page.evaluate("(id) => window.annzarroHeadless.reopen(id)", closed)["status"] == "success"
    done = page.evaluate(SETTLED, [[closed], {"timeoutMs": 90000}])
    assert done["ok"] is True and done["panels"][closed]["state"] == "ready", done
    assert closed in page.evaluate("() => window.annzarroPlots()")


PLACEHOLDER = """([id, kind, headline, wrapped]) => {
    let tile = document.querySelector(`.tile[data-tile-id="${id}"]`);
    if (!tile) { tile = document.createElement('div'); tile.className = 'tile'; tile.dataset.tileId = id; document.body.appendChild(tile); }
    const card = `<div class="coverage-placeholder coverage-placeholder--warning" data-kind="${wrapped ? '' : kind}">`
        + `<div class="coverage-placeholder__headline">${headline}</div></div>`;
    // a source's notice (cell-gene, cell-count) is a card inside .filter-notice, whose data-state is the source's state
    tile.innerHTML = `<div class="js-plotly-plot">` + (wrapped ? `<div class="filter-notice" data-state="${kind}">${card}</div>` : card) + `</div>`;
}"""


def test_a_panel_that_is_still_computing_is_waited_for_not_reported_as_empty(page):
    # the notice of cell-gene and cell-count while they compute is a warning-styled card: its kind says it is work, not its colour
    pid = "cell-count-fake"
    page.evaluate(PLACEHOLDER, [pid, "computing", "Counting 200 cells…", True])
    late = page.evaluate(SETTLED, [[pid], {"timeoutMs": 1500}])
    assert late["ok"] is False
    assert any(w["panel"] == pid and "Counting 200 cells" in w["why"] for w in late["waiting"]), late
    for kind in ("queued", "estimating", "idle"):
        page.evaluate(PLACEHOLDER, [pid, kind, "Waiting for the server.", True])
        assert page.evaluate(SETTLED, [[pid], {"timeoutMs": 500}])["ok"] is False, kind


@pytest.mark.parametrize("kind,wrapped,state", [
    ("cancelled", False, "cancelled"),          # Loading canceled: nothing will draw it
    ("cancelled", True, "cancelled"),
    ("failed", True, "error"),
    ("error", False, "error"),
    ("refused", True, "refused"),
    ("ask", True, "question"),
    ("nolayer", True, "nodata"),
    ("somethingnew", False, "nodata"),          # an unknown kind that stays is final, not a wait for the deadline
])
def test_a_notice_that_stays_is_final_at_once_by_its_kind(page, kind, wrapped, state):
    pid = "cell-count-fake"
    page.evaluate(PLACEHOLDER, [pid, kind, "Words of the panel", wrapped])
    done = page.evaluate(SETTLED, [[pid], {"timeoutMs": 30000}])
    assert done["ok"] is True and done["panels"][pid] == {"state": state, "message": "Words of the panel"}, done


HELD = """([id, state, score]) => {
    document.querySelector(`.tile[data-tile-id="${id}"]`)?.remove();
    const el = document.createElement('div');
    el.className = 'tile';
    el.dataset.tileId = id;
    el.innerHTML = '<div class="az-score-held"><div class="az-score-held-note"><strong>Filter not applied.</strong> Words of the table</div><table></table></div>';
    Object.assign(el.querySelector('.az-score-held-note').dataset, { state, scoreState: score });
    document.body.appendChild(el);
}"""


@pytest.mark.parametrize("held,score,state", [("failed", "failed", "error"), ("failed", "stopped", "refused"), ("refused", "refused", "refused"), ("waiting", "awaiting", "question")])
def test_a_table_whose_rows_are_held_is_not_ready(page, held, score, state):
    pid, words = "cell-table-fake", "Filter not applied. Words of the table"
    page.evaluate(HELD, [pid, held, score])
    done = page.evaluate(SETTLED, [[pid], {"timeoutMs": 30000}])["panels"][pid]
    assert (done["state"], done["message"]) == (state, words), done
    page.evaluate(HELD, [pid, "waiting", "reading"])
    late = page.evaluate(SETTLED, [[pid], {"timeoutMs": 500}])
    assert late["ok"] is False and any(w["panel"] == pid and words in w["why"] for w in late["waiting"]), late


@pytest.fixture(scope="module")
def asking(tmp_path_factory):
    """A server that asks before every computation, on the store of ``present_state``."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(_focus, "_make_store", ps.write_store)
        proc, root, store = _serve(tmp_path_factory, config="limits:\n  ask_first_s: 0\n")
    yield root, store
    proc.terminate()
    proc.wait(10)


def test_a_table_that_the_page_holds_for_a_score_is_a_question(browser, asking):
    """The page's own table, not one made here: what says why the rows are held stands where the export looks for it."""
    root, store = asking
    context = browser.new_context(viewport={"width": 1500, "height": 1000})
    try:
        page = context.new_page()
        page.goto(f"{root}/?dataset_path={urllib.parse.quote(str(store), safe='/')}")
        page.wait_for_function("() => !!window.annzarroHeadless", timeout=60000)
        page.evaluate(OPEN, [ps.panel_set(ps.SIGNATURE, ps.score_table(ps.S, "Set 1")), {}])
        done = page.evaluate(SETTLED, [[ps.T], {"timeoutMs": 20000}])
        held = page.locator(f'.tile[data-tile-id="{ps.T}"] .az-score-held-note[data-state="waiting"][data-score-state="awaiting"]')
        assert held.count() == 1, "the export reads from the note why the rows are held"
        assert done["ok"] is True and done["panels"][ps.T]["state"] == "question" and "Set 1" in done["panels"][ps.T]["message"], done
    finally:
        context.close()


def test_the_notice_of_a_proposal_is_no_question_of_the_page(page):
    page.evaluate("(ask) => (0, eval)(ask)()", ASK)
    asked = "() => window.annzarroHeadless.status([]).questions.length"
    assert page.evaluate(asked) == 1
    page.evaluate("""() => { const el = document.querySelector('.notification-ask'), stack = document.createElement('div');
        stack.id = 'agents-notices'; document.body.appendChild(stack).appendChild(el); }""")
    assert page.evaluate(asked) == 0


def _gene_and_count_doc():
    from annzarro.tests.integration.test_export_gene_count import CELL_COUNT, CELL_GENE, PANEL_SET, SIGNATURE
    doc = json.loads(json.dumps(PANEL_SET))
    doc["dataset"] = STORE
    return doc, [CELL_GENE["id"], CELL_COUNT["id"]], SIGNATURE


def test_cell_gene_and_cell_count_plots_are_waited_for_until_drawn_and_export(page):
    doc, ids, _ = _gene_and_count_doc()
    assert page.evaluate(OPEN, [doc, {"dataset": STORE}])["status"] == "success"
    done = page.evaluate(SETTLED, [[*ids], {"timeoutMs": 90000}])
    assert done["ok"] is True, done
    assert {p: v["state"] for p, v in done["panels"].items()} == {i: "ready" for i in ids}, done
    for pid in ids:
        got = page.evaluate("(id) => window.annzarroHeadless.exportPanel(id, {formats: ['png']})", pid)
        assert got["png"].startswith("data:image/png;base64,") and len(got["png"]) > 20000, pid


def test_open_has_its_own_deadline_and_names_what_was_still_waiting(page):
    held = []
    page.route("**/api/v1/data/**obsm**", lambda route: held.append(route))     # never answered
    got = page.evaluate(OPEN, [_doc(), {"dataset": STORE, "timeoutMs": 3000}])
    assert got["status"] == "timeout", got
    assert {w["panel"] for w in got["waiting"] if w["panel"]} == {A, B}, got
    assert any("load" in w["why"] for w in got["waiting"])
    assert got["webgl"]["ok"] is True
