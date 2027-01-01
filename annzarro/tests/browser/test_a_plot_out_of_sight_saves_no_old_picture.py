"""What a plot is made of can change without a change of the plot: the filter of a table, a grouping's recipe, the genes of a score. In view the new values are read at once. Out of
sight they wait until the plot is seen, and it keeps the picture of before: that is neither saved nor copied under the new recipe, and the refusal says what helps."""
import base64
import json
import time
import urllib.parse

import pytest

from annzarro import export
from annzarro.headless.recipe import decode_view_payload
from annzarro.tests.browser.test_computed_from_the_present_state import DRAWN, EDITED, FILTER, SAVE
from annzarro.tests.browser.test_dark_theme import server  # noqa: F401  (a fixture)
from annzarro.tests.browser.test_headless_work_under_way import CONFIGS, COUNT, DENSITY, GROUPING, NAMES, PLOT, RIGHT, TABLE
from annzarro.tests.browser import test_gene_score_plots as scores
from annzarro.tests.browser.test_gene_score_plots import served  # noqa: F401  (a fixture)
from annzarro.tests.browser.test_image_and_its_recipe import _press
from annzarro.tests.browser.test_memory_guard import STORE
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

playwright = pytest.importorskip("playwright.sync_api")

SIGNATURE, GENES = "gene-signature-s", "gene-table-g"
BY_SIGNATURE, BY_GENES, FILTERED, POINTS, BOTH, BINS = "cell-plot-s", "cell-plot-g", "cell-plot-f", "cell-count-p", "cell-plot-b", "cell-count-h"
ON_MAP = {"x": CONFIGS[PLOT]["x"], "y": CONFIGS[PLOT]["y"], "z": None}
MADE = {SIGNATURE: {"id": SIGNATURE, "title": "Score S", "genes": ["GENE000", "GENE001"]},
        GENES: {"id": GENES, "columns": [{"type": "var", "key": "highly_variable", "column": ""}], "pageLength": 10},
        BY_SIGNATURE: {"id": BY_SIGNATURE, **ON_MAP, "color": {"type": "gene-score", "key": SIGNATURE, "label": "Score S", "column": ""}},
        BY_GENES: {"id": BY_GENES, **ON_MAP, "color": {"type": "gene-score", "key": GENES, "label": "Genes", "column": ""}},
        FILTERED: {"id": FILTERED, **ON_MAP, "color": {"type": "obs", "key": "cell_type", "column": ""}, "tableFilter": TABLE},
        BOTH: {"id": BOTH, **ON_MAP, "color": CONFIGS[PLOT]["color"], "tableFilter": TABLE},
        BINS: {"id": BINS, "version": 1, "mode": "histogram", "x": {"source": {"type": "gene-score", "key": SIGNATURE, "column": "mean", "layer": "X"}}},
        POINTS: {**CONFIGS[DENSITY], "id": POINTS, "split": {"source": {"type": "cell-group", "key": GROUPING}}}}
READS = {PLOT: (TABLE, GROUPING), COUNT: (TABLE, GROUPING), BY_SIGNATURE: (SIGNATURE,), BY_GENES: (GENES,), FILTERED: (TABLE,), POINTS: (TABLE, GROUPING), BOTH: (TABLE, GROUPING), BINS: (SIGNATURE,)}
HOST = "document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`)"
SEEN = f"async (id) => (await import('/static/js/utils/host-binding.js')).isVisible({HOST})"
#: what the figure shows: each trace's name, places and colors
SHOWS = f"""(id) => JSON.stringify(({HOST}._fullData || []).map((t) => [t.name, Array.from(t.x || []).slice(0, 300), Array.from(t.y || []).slice(0, 300),
    t.marker && t.marker.color && t.marker.color.length && typeof t.marker.color !== 'string' ? Array.from(t.marker.color).slice(0, 300) : (t.marker || {{}}).color]))"""
WHY = f"async (id) => (await import('/static/js/utils/load-scope.js')).notFinal({HOST})"
TAGS = "(id) => [...document.querySelectorAll(`.tile[data-tile-id=\"${id}\"] .ps-tag`)].map((t) => t.textContent.trim() + ' | ' + (t.title || ''))"
SCROLL = f"([id, block]) => {HOST}.scrollIntoView({{ block }})"
UP = f"([id]) => {{ for (let e = {HOST}.parentElement; e; e = e.parentElement) e.scrollTop = 0; }}"
VALUES = "**/api/v1/data/{cell_groups,gene_score,gene_scores}*"


def _view(ids):
    """These panels in one row, each with its controls open."""
    configs = {**CONFIGS, **MADE, **{f"cell-plot-{n}": {"id": f"cell-plot-{n}", **ON_MAP, "color": {"type": "none"}} for n in range(4)}}
    tree = [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 100 / len(ids)} for _ in ids], "children": [{"type": "tile", "id": i} for i in ids]}]
    return {"v": 1, "subset": None, "layout": {"v": 1, "hierarchy": tree, "controlState": {i: True for i in ids}, "panelConfigs": {i: configs[i] for i in ids}}}


@pytest.fixture(params=["chromium", "webkit"])
def opened(request, server):  # noqa: F811
    """`opened(plot, seen)`: what the plot reads and the plot, in one row of a window of 1400 by 900 with every panel's controls: narrow tiles, the drawing below the window."""
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()

        def open_link(plot, seen):
            view = _view([*READS[plot], plot, *(f"cell-plot-{n}" for n in range(4))])
            page = browser.new_context(viewport={"width": 1400, "height": 900}).new_page()
            page.goto(f"{server}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip('=')}")
            page.wait_for_function(f"(id) => {{ const gd = {HOST}; return !!gd && !!gd._fullLayout; }}", arg=plot, timeout=60000)
            page.evaluate(SCROLL, [plot, "center"])
            page.wait_for_function(DRAWN, arg=[plot], timeout=60000)
            wait_until_settled(page)
            _place(page, plot, seen)
            return page

        yield open_link
        browser.close()


def _place(page, plot, seen):
    """The drawing in the middle of the window, or below it, with the page told so."""
    page.evaluate(f"(id) => {{ const tile = {HOST}.closest('.tile'); tile.style.transition = 'none'; tile.style.transform = ''; }}", plot)
    page.evaluate(SCROLL if seen else UP, [plot, "center"])
    if not seen:                  # a drawing that stands high in its tile cannot be scrolled away: the whole tile is moved
        page.evaluate(f"(id) => {{ const host = {HOST}; if (host.getBoundingClientRect().top < innerHeight) host.closest('.tile').style.transform = 'translateY(3000px)'; }}", plot)
    page.wait_for_function(f"([id, seen]) => {{ const r = {HOST}.getBoundingClientRect(); return (r.top < innerHeight && r.bottom > 0) === seen; }}", arg=[plot, seen], timeout=5000)
    if plot != FILTERED:          # a plot that no source follows is not looked at
        _wait(page, lambda: page.evaluate(SEEN, plot) == seen, "the page knows where the plot stands")


def _held(page):
    """Holds the answers of values computed behind a plot; what it returns lets go of them, and of all that come later."""
    kept, holding = [], [True]
    page.route(VALUES, lambda route: kept.append(route) if holding[0] else route.continue_())

    def release():
        holding[0] = False
        while kept:
            kept.pop(0).continue_()
    release.kept = kept
    return release


def _signature(page):
    page.evaluate("(id) => window.PanelManager.getPanel(id).addGenes(['GENE007'])", SIGNATURE)


#: what changes behind a plot: the plot, and the change
BEHIND = {"the filter of a table behind a grouping": (PLOT, lambda page: page.evaluate(FILTER, [TABLE, "Endothelial"])),
          "a count of that grouping": (COUNT, lambda page: page.evaluate(FILTER, [TABLE, "Endothelial"])),
          "cell points by that grouping": (POINTS, lambda page: page.evaluate(FILTER, [TABLE, "Endothelial"])),
          "the grouping's own recipe": (PLOT, lambda page: page.evaluate("(id) => window.PanelManager.getPanel(id).addFactor({ source: { type: 'obs', key: 'leiden' } })", GROUPING)),
          "the genes of a score": (BY_SIGNATURE, _signature),
          "the search of a table of genes behind a score": (BY_GENES, lambda page: page.evaluate("(id) => { $(`#table-container-${id} .dataTables_scrollBody table`).DataTable().search('GENE00').draw(); }", GENES))}


def _refused(page, plot, seen):
    out = page.evaluate(SAVE, plot)
    assert (out["saved"], out["copied"], out["copy"]) == (0, 0, False), out
    assert any(tag.startswith("Not ") for tag in out["tags"]), out
    top, bottom, height = page.evaluate(f"(id) => {{ const r = {HOST}.getBoundingClientRect(); return [r.top, r.bottom, innerHeight]; }}", plot)
    if not seen:
        assert top >= height or bottom <= 0, "the drawing is out of the window as the file is asked"
        assert "once this plot is on screen" in page.evaluate(WHY, plot), page.evaluate(WHY, plot)


#: a page that has no graphics draws no points, says so, and makes no image of them
NO_POINTS = f"async (id) => {{ const {{ hasGraphics }} = await import('/static/js/utils/plot-export.js'); return !hasGraphics() && {HOST}._fullData.some((t) => /gl$/.test(t.type)); }}"
NO_GRAPHICS = "This browser draws no points now: graphics (WebGL) are off for this page."
EXPORT = f"async (id) => (await import('/static/js/panels/plot-utilities/plot-aesthetics-menu.js')).exportPlot({HOST}, 'svg', {{}})"


def _file(page, plot, out):
    """Whether file and copy were given, or, in a browser without graphics, neither, each with the word that it cannot."""
    if not page.evaluate(NO_POINTS, plot):
        return (out["saved"], out["copied"], out["copy"]) == (1, 1, True)
    copy = page.evaluate(TAGS, plot)
    page.evaluate(EXPORT, plot)
    file = page.evaluate(TAGS, plot)
    print("NO GRAPHICS", out, copy, file)
    return (out["saved"], out["copied"], out["copy"]) == (0, 0, False) and all(any(NO_GRAPHICS in tag for tag in tags) for tags in (copy, file))


def _given(page, plot):
    _wait(page, lambda: page.evaluate(WHY, plot) == "", "the plot is drawn")
    out = page.evaluate(SAVE, plot)
    assert _file(page, plot, out), out


@pytest.mark.parametrize("seen", [False, True], ids=["out of sight", "in view"])
@pytest.mark.parametrize("behind", BEHIND)
def test_the_picture_of_before_is_not_saved_and_the_new_one_is(opened, behind, seen):
    plot, change = BEHIND[behind]
    page = opened(plot, seen)
    before = page.evaluate(SHOWS, plot)
    release = _held(page) if seen else None      # in view the new values come at once: held, as a long computation is
    change(page)
    _refused(page, plot, True)    # in the pause after the edit, whose words are the same wherever the plot stands
    expect_stays(lambda: page.evaluate(SHOWS, plot) == before, "nothing is drawn while the values are held or not asked for", page=page, seconds=2.5, interval=0.5)
    _refused(page, plot, seen)
    release() if release else None
    _place(page, plot, True)
    page.wait_for_function(f"([id, before]) => ({SHOWS})(id) !== before", arg=[plot, before], timeout=60000)
    _given(page, plot)


def test_a_filter_changed_twice_and_back_out_of_sight(opened):
    """The user's own button. Back at the first filter the picture is right again and is saved, never having been seen."""
    page, files = opened(PLOT, False), []
    page.on("download", lambda file: files.append(file))
    for value in ("Endothelial", "Hepatocyte"):
        page.evaluate(FILTER, [TABLE, value])
        expect_stays(lambda: dict(page.evaluate(NAMES, PLOT)) == RIGHT, "out of sight nothing is drawn, long after the pause of an edit", page=page, seconds=1.5, interval=0.5)
    page.evaluate("(id) => [...document.querySelectorAll(`.tile[data-tile-id='${id}'] button`)].find((b) => b.textContent.includes('Plot options')).scrollIntoView({ block: 'end' })", PLOT)
    page.wait_for_function(f"(id) => {HOST}.getBoundingClientRect().top >= innerHeight - 2", arg=PLOT, timeout=5000)
    _press(page, PLOT, "svg", "full")
    told = "(id) => [...document.querySelectorAll(`.tile[data-tile-id='${id}'] .ps-tag`)].some((t) => t.textContent.includes('Not exported'))"
    _wait(page, lambda: files or page.evaluate(told, PLOT), "a file or the word that there is none")
    assert not files, "a file of the picture of before was given"
    expect_stays(lambda: not files, "a file would come within the two seconds a small image takes", page=page, seconds=2, interval=0.25)
    assert dict(page.evaluate(NAMES, PLOT)) == RIGHT, "the picture of the first filter still stands"
    page.keyboard.press("Escape")
    page.evaluate(FILTER, [TABLE, "Kupffer"])
    _place(page, PLOT, False)
    _given(page, PLOT)
    assert dict(page.evaluate(NAMES, PLOT)) == RIGHT


def test_the_page_does_not_call_a_plot_ready_that_waits_out_of_sight(opened):
    """What asks the page whether a figure is final, by its name, hears of a plot that is computed only when it is seen; its image is refused till then."""
    page = opened(PLOT, False)
    status = "(id) => window.annzarroHeadless.status([id])"
    image = "(id) => window.annzarroHeadless.exportPanel(id, { formats: ['svg'], waitMs: 1000 })"
    assert page.evaluate(status, PLOT)["panels"][PLOT]["state"] == "ready", "at rest"
    page.evaluate(FILTER, [TABLE, "Endothelial"])

    def waits():
        now = page.evaluate(status, PLOT)
        return PLOT not in now["panels"] and bool(now["waiting"])
    expect_stays(waits, "long after the pause of an edit it still shows the old groups", page=page, seconds=2.5, interval=0.25)
    now = page.evaluate(status, PLOT)
    print("READY?", now)
    assert any(w["panel"] == PLOT and "once this plot is on screen" in w["why"] for w in now["waiting"]), now
    whole = page.evaluate("() => window.annzarroHeadless.settled([], { timeoutMs: 5000 })")
    print("READY, no plot named?", whole)
    assert whole["ok"], "without a name: the page computes nothing now, not: every plot is the present one"
    late = page.evaluate("(id) => window.annzarroHeadless.settled([id], { timeoutMs: 1000 })", PLOT)
    assert not late["ok"] and PLOT in [w["panel"] for w in late["waiting"]], late
    made = page.evaluate(image, PLOT)
    assert "svg" not in made and "once this plot is on screen" in made["refused"], str(made)[:300]
    _place(page, PLOT, True)
    assert page.evaluate("(id) => window.annzarroHeadless.settled([id], { timeoutMs: 30000 })", PLOT)["ok"]
    assert set(EDITED) <= set(dict(page.evaluate(NAMES, PLOT)))
    made = page.evaluate(image, PLOT)
    # without graphics no image either; it asks for them as it opens a set, which this page did not: so it may say "an image this large"
    assert "svg" in made or page.evaluate(NO_POINTS, PLOT) and made["refused"].startswith("This browser "), str(made)[:300]


def test_the_command_draws_the_new_filter_from_the_address(opened, tmp_path):
    page = opened(PLOT, False)
    before = page.url
    page.evaluate(FILTER, [TABLE, "Endothelial"])
    page.wait_for_function("(was) => location.href !== was", arg=before, timeout=20000)
    view = page.evaluate("() => location.hash.split('view=')[1]")
    export.export_panels(STORE, {"name": "one", "view": decode_view_payload(view)}, panels=[PLOT], formats="svg", out=tmp_path, timeout=240)
    text = next(tmp_path.glob("*.svg")).read_text(encoding="utf-8")
    assert all(name in text for name in EDITED) and "in Cell Table | Kupffer<" not in text.replace("not in Cell Table | Kupffer<", "")


def test_the_command_waits_for_no_place_in_the_window(tmp_path):
    """A set whose drawings all lie below the window: each is computed and written, with nobody at the page to scroll to it."""
    plots = [PLOT, COUNT, POINTS, BOTH, BY_SIGNATURE, BY_GENES]
    began = time.monotonic()
    export.export_panels(STORE, {"name": "low", "view": _view([TABLE, GROUPING, SIGNATURE, GENES, *plots])}, panels=plots, formats="svg", out=tmp_path, timeout=240)
    print("EXPORTED", len(plots), "plots in", round(time.monotonic() - began, 1), "s")
    files = {f.name: f.read_text(encoding="utf-8") for f in tmp_path.glob("*.svg")}
    assert len(files) == len(plots), sorted(files)
    assert sum("in Cell Table | Kupffer" in text for text in files.values()) >= 3, {name: len(text) for name, text in files.items()}


def _left(page, plot, before, what):
    """What a plot that lost its values shows, and whether a file of it is given: never the picture of before, and never one without a word."""
    out, why, now = page.evaluate(SAVE, plot), page.evaluate(WHY, plot), page.evaluate(SHOWS, plot)
    said = page.evaluate(f"(id) => {HOST}.parentElement.innerText.replace(/\\s+/g, ' ').slice(0, 300) + ' # ' + (({HOST}.layout || {{}}).annotations || []).map((a) => a.text).join(' / ')", plot)
    print("LEFT", what, "| the picture of before:", now == before, "| saved", out["saved"], "copied", out["copied"], "| why:", why, "| tags", page.evaluate(TAGS, plot), "| said:", said)
    return out, now, said


def test_a_plot_left_without_its_colors_by_a_refresh_out_of_sight(opened):
    page = opened(PLOT, False)
    before = page.evaluate(SHOWS, PLOT)
    release = _held(page)
    page.click("#refresh-dataset")
    _wait(page, lambda: release.kept or page.evaluate(SHOWS, PLOT) != before, "the plot asks anew or lost its colors")

    def no_file():
        out, _, _ = _left(page, PLOT, before, "refreshed")
        return not out["saved"] and not out["copied"]
    expect_stays(no_file, "its groups are held: no file for as long as they are not there", page=page, seconds=3, interval=1)
    release()
    _place(page, PLOT, True)
    _given(page, PLOT)
    assert dict(page.evaluate(NAMES, PLOT)) == RIGHT


@pytest.mark.parametrize("seen", [False, True], ids=["out of sight", "in view"])
def test_a_plot_whose_new_groups_failed_is_not_saved_with_the_old_ones(opened, seen):
    page = opened(PLOT, True)
    before = page.evaluate(SHOWS, PLOT)
    page.route(VALUES, lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": {"code": "broken", "message": "made up"}}'))
    page.evaluate(FILTER, [TABLE, "Endothelial"])
    page.wait_for_function(f"([id, before]) => ({SHOWS})(id) !== before", arg=[PLOT, before], timeout=60000)
    _place(page, PLOT, seen)
    wait_until_settled(page)
    out, now, said = _left(page, PLOT, before, "failed in view")
    assert now != before and (not out["saved"] or "could not" in said or "failed" in said), said


@pytest.mark.parametrize("seen", [False, True], ids=["out of sight", "in view"])
def test_a_plot_that_shows_the_rows_of_a_table(opened, seen):
    """Its filter is the table's: nothing is computed, and the plot follows it wherever it stands."""
    page = opened(FILTERED, seen)
    before = page.evaluate(SHOWS, FILTERED)
    page.evaluate(FILTER, [TABLE, "Endothelial"])
    out, now, said = _left(page, FILTERED, before, "filtered, at once")
    assert not out["saved"] or now != before, "the cells of before under the new filter"
    _wait(page, lambda: page.evaluate(SHOWS, FILTERED) != before and page.evaluate(WHY, FILTERED) == "", "the plot follows its table")
    out, now, said = _left(page, FILTERED, before, "filtered")
    assert now != before and _file(page, FILTERED, out), "drawn anew, seen or not"


#: every change of the picture, of the plot's words and of whether a file is refused, each 25 ms, from now on
WATCH = f"""async (id) => {{ const L = await import('/static/js/utils/load-scope.js'); window.__seen = []; let last = '';
    window.__watch = setInterval(() => {{ const gd = {HOST};
        const now = JSON.stringify([({NAMES})(id), [...document.querySelectorAll(`.tile[data-tile-id="${{id}}"] .ps-tag`)].map((t) => t.textContent.trim()), !!(L.notFinal && L.notFinal(gd))]);
        if (now !== last) {{ last = now; window.__seen.push([Math.round(performance.now()), JSON.parse(now)]); }} }}, 25); }}"""


@pytest.mark.parametrize("held", [False, True], ids=["as it comes", "held"])
@pytest.mark.parametrize("seen", [False, True], ids=["out of sight", "in view"])
def test_a_plot_filtered_by_a_table_and_colored_by_its_grouping(opened, seen, held):
    """The table's new rows are drawn at once, their groups are computed later: cells of the new filter in the groups of the old one. No file, no copy until both are there."""
    page = opened(BOTH, seen)
    before = page.evaluate(SHOWS, BOTH)
    release = _held(page) if held else None
    page.evaluate(WATCH, BOTH)
    changed = page.evaluate(f"(a) => {{ ({FILTER})(a); return Math.round(performance.now()); }}", [TABLE, "Endothelial"])

    wanted = {"in Cell Table | Endothelial": 79, "Not in table": 121}      # the cells of the new filter in their own group, all others gray

    def right():
        return dict(page.evaluate(NAMES, BOTH)) == wanted

    def no_file_of_another_picture():
        out, _, _ = _left(page, BOTH, before, f"filtered and colored, {'in view' if seen else 'out of sight'}, {'held' if held else 'as it comes'}")
        return right() or not out["saved"] and not out["copied"]
    assert no_file_of_another_picture(), "in the first moment"
    expect_stays(no_file_of_another_picture, "an old group beside a new cell stands until the groups come", page=page, seconds=3, interval=0.5)
    if held or not seen:
        assert not right(), "the case: the groups are not there"
    release() if release else None
    _place(page, BOTH, True)
    _wait(page, lambda: page.evaluate(WHY, BOTH) == "", "the plot is drawn")
    assert dict(page.evaluate(NAMES, BOTH)) == wanted
    _given(page, BOTH)
    looks, now = page.evaluate("() => { clearInterval(window.__watch); return [window.__seen, Math.round(performance.now())]; }")
    print("WATCHED", "in view" if seen else "out of sight", "held" if held else "as it comes", [(at - changed, *look) for at, look in looks])
    print("REFUSED", next((at - changed for at, (_, _, refused) in looks if refused), None), "ms after the change of the filter")
    # from the change on, for as long as each look stood: the filter, and with it the recipe, is the new one already while the old picture stands whole
    ends = [at for at, _ in looks[1:]] + [now]
    mixed = [(at - changed, names) for (at, (names, _, refused)), end in zip(looks, ends) if end > changed + 50 and not refused and dict(names) != wanted]
    assert not mixed, f"a file would be given of this picture: {mixed}"


def test_what_a_count_once_looked_up_and_does_not_draw_refuses_nothing(opened):
    """Its Bins were opened while it counted a score; now it counts a column, out of sight, and the score's genes change."""
    page = opened(BINS, True)
    before = page.evaluate(SHOWS, BINS)
    page.click(f".tile[data-tile-id='{BINS}'] [data-row='x'] .ccnt-bins")
    page.wait_for_selector("[data-popover='binning'] .ccnt-binning .pbc")
    wait_until_settled(page)
    page.keyboard.press("Escape")
    page.evaluate("(id) => window.PanelManager.getPanel(id).updateConfig({ x: { source: { type: 'obs', key: 'total_counts' } } })", BINS)
    page.wait_for_function(f"([id, before]) => ({SHOWS})(id) !== before", arg=[BINS, before], timeout=60000)
    wait_until_settled(page)
    _place(page, BINS, False)
    drawn = page.evaluate(SHOWS, BINS)
    _signature(page)
    _wait(page, lambda: page.evaluate(WHY, BINS) == "", "nothing but the pause after the edit holds it back")
    expect_stays(lambda: page.evaluate(WHY, BINS) == "", "the score is not computed for it, however long it waits", page=page, seconds=2, interval=0.5)
    _given(page, BINS)
    assert page.evaluate(SHOWS, BINS) == drawn, "drawn once, and right"


@pytest.fixture(params=["chromium", "webkit"])
def scored(request, served):  # noqa: F811
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()
        yield browser.new_page(viewport={"width": 1500, "height": 900})
        browser.close()


@pytest.mark.parametrize("end", ["asks", "failed", "refused"])
@pytest.mark.parametrize("unseen", ["before the change", "at its end"])
def test_a_score_that_ends_without_a_value_leaves_no_old_picture_to_save(scored, served, end, unseen):  # noqa: F811
    """The genes of the score change. Its new value asks for a press of Compute, fails, or is refused: the plot stands out of sight before the change, or is left there once it says so."""
    page, plot = scored, "cell-plot-C"
    page.add_init_script(scores.INIT)
    scores._open(page, served, plots=((plot, scores._cell(plot, color=scores.SCORE)),), sig=scores._sig(), sig_open=True)
    scores._wait_coloured(page)
    wait_until_settled(page)
    before = page.evaluate(SHOWS, plot)
    scores._slow(page, "confirm" if end == "asks" else "auto", 130 if end == "asks" else 30, **({"refuse": "made up"} if end == "refused" else {}))
    page.evaluate(f"(id) => {{ const tile = {HOST}.closest('.tile'); tile.style.transition = 'none'; window.__away = (on) => {{ tile.style.transform = on ? 'translateY(3000px)' : ''; }}; }}", plot)

    def away(on):
        page.evaluate("(on) => window.__away(on)", on)
        _wait(page, lambda: page.evaluate(SEEN, plot) != on, "the page knows where the plot stands")
    if unseen == "before the change":
        away(True)
    scores._edit(page, ["GENE0100"])
    if unseen == "at its end":
        if end == "failed":
            page.wait_for_function("() => window.__ctls.length === 1", timeout=30000)
            page.evaluate("() => window.__error(0, 'failed', 'made up')")
        page.wait_for_function(f"([id, before]) => ({SHOWS})(id) !== before", arg=[plot, before], timeout=30000)
        away(True)

    def no_old_file():
        out, now, _ = _left(page, plot, before, f"score {end}, unseen {unseen}")
        return now != before or not out["saved"] and not out["copied"]
    expect_stays(no_old_file, "whatever the page draws or asks out of sight takes less than three seconds", page=page, seconds=3, interval=1)
