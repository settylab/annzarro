"""The loading display's bar and one painter per host, in a real browser (FX-H; operator decision 21; browser review H3 and O2;
the loading display of v0.9.9).

The store and the fake score route are test_gene_score_plots.py's: the estimate and the stream are the test's.

1. A score on its way shows its sentence, its count and a DETERMINATE bar from the stored entries, with role=progressbar,
   aria-valuenow and the sentence as aria-label; the display goes when the score is ready.
2. A short job has the display too: there is no clock, the bar comes with the line, from the genes counted.
3. A job waiting in the server's line shows a moving band (no aria-valuenow) and its place in line; once it runs, the bar
   fills from the entries.
4. One painter per host: a second provider on the same plot (here a stand-in built on the same binding) keeps its
   question when the score's events repaint the plot, its Compute goes to it and not to the score, and the other plot
   that shares the score shows the score's own display.
5. A plot that keeps its drawing is covered like any other: the old drawing stays in the DOM, faded and blurred, under the line.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_gene_score_plots as gs  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

C = gs.C
C2 = gs.C2


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    proc, root, store = gs._served(tmp_path_factory)
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(served):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = gs._new_page(browser)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            assert not errors, errors
        finally:
            browser.close()


def _bar(page, tile=C):
    """The bar of the loading display over the tile: its ARIA and fill, or None."""
    return page.evaluate("""(tile) => {
        const el = document.querySelector(tile + ' .az-wait .az-wait__bar');
        if (!el) return null;
        return { role: el.getAttribute('role'), min: el.getAttribute('aria-valuemin'), max: el.getAttribute('aria-valuemax'),
                 now: el.getAttribute('aria-valuenow'), label: el.getAttribute('aria-label'), text: el.getAttribute('aria-valuetext'),
                 width: el.firstElementChild.style.width };
    }""", tile)


def _detail(page, tile=C):
    return page.evaluate("(t) => (document.querySelector(t + ' .az-wait__detail') || {textContent: null}).textContent", tile)


def _says(page, text, tile=C):
    until(page, "([t, w]) => ((document.querySelector(t + ' .az-wait') || {textContent: ''}).textContent).includes(w)", [tile, text])


def test_a_slow_score_shows_a_determinate_bar_beside_its_sentence(page, served):
    gs._slow(page, "auto", 59)
    gs._open(page, served, wait=False)
    until(page, "() => window.__ctls.length === 1")
    gs._frame(page, 0, type="progress", done=61, total=200, entries_done=300, entries_total=1200, running_s=1,
              queue={"ahead": 0, "sharing": 0})
    _says(page, "61 of 200 genes")
    bar = _bar(page)
    assert bar["role"] == "progressbar"
    assert (bar["min"], bar["max"], bar["now"]) == ("0", "100", "25"), "300 of 1,200 stored entries"
    assert bar["width"] == "25%"
    note = gs._notice(page)
    assert note["state"] == "working"
    assert "Computing 'T cell score'…" in note["text"] and _detail(page) == "61 of 200 genes"
    assert bar["label"] == "Computing 'T cell score'…"
    assert any(a.startswith("cancel|Cancel") for a in note["actions"])
    # time left, once 10% of the entries and 5 s of running are behind it
    gs._frame(page, 0, type="progress", done=120, total=200, entries_done=600, entries_total=1200, running_s=60,
              queue={"ahead": 0, "sharing": 0})
    _says(page, "seconds left")
    # 600 of 1,200 entries in 60 s of running: 60 s more
    assert _detail(page) == "120 of 200 genes \u00b7 about 60 seconds left"
    assert _bar(page)["now"] == "50"
    gs._finish(page, 0)
    gs._wait_coloured(page)
    assert gs._notice(page) is None and _bar(page) is None


def test_a_short_job_has_its_line_and_its_bar_at_once(page, served):
    gs._slow(page, "auto", 3)
    gs._open(page, served, wait=False)
    until(page, "() => window.__ctls.length === 1")
    gs._frame(page, 0, type="progress", done=1, total=2)
    _says(page, "1 of 2 genes")
    assert _bar(page)["now"] == "50", "no clock: the count is the bar from the first frame"
    gs._finish(page, 0)
    gs._wait_coloured(page)
    assert _bar(page) is None


def test_a_queued_job_shows_a_moving_band_and_its_place_in_line(page, served):
    gs._slow(page, "auto", 30)
    gs._open(page, served, wait=False)
    until(page, "() => window.__ctls.length === 1")
    gs._frame(page, 0, type="progress", done=0, total=2, entries_done=0, entries_total=1200, running_s=0,
              queue={"ahead": 2, "sharing": 0})
    _says(page, "2 computations ahead")
    bar = _bar(page)
    assert bar["role"] == "progressbar"
    assert bar["now"] is None, "no aria-valuenow while no count is measured: the band moves"
    assert bar["label"] == "Waiting for the server\u2026" and _detail(page) == "2 computations ahead"
    assert gs._tag(page) == "Score queued"
    # its turn comes: the bar fills from the entries
    gs._frame(page, 0, type="progress", done=1, total=2, entries_done=900, entries_total=1200, running_s=2,
              queue={"ahead": 0, "sharing": 0})
    until(page, "(t) => !!document.querySelector(t + ' .az-wait .az-wait__bar[aria-valuenow]')", C)
    assert _bar(page)["now"] == "75"
    gs._finish(page, 0)
    gs._wait_coloured(page)
    assert _bar(page) is None


# A second provider on plot C, made with the page's own host binding and action registry (G8a's grouping will be one).
SECOND = """async () => {
  const HB = await import('/static/js/utils/host-binding.js');
  const A = await import('/static/js/utils/source-actions.js');
  const SN = await import('/static/js/utils/source-notices.js');
  const vocabulary = { thing: 'grouping', source: 'grouping', result: 'grouping', Computing: 'Computing' };
  window.__second = { computed: 0, handle: null };
  const binding = HB.createHostBinding({
    id: 'plot-second',
    open: (host, role, setting, onChange) => {
      const handle = { snap: { state: 'awaiting', title: 'Grouping 1', key: 'g1', estimate: { seconds: 120 } },
        read() { return this.snap; }, release() {}, sharers: () => 1,
        set(snap) { this.snap = snap; onChange(snap); } };
      window.__second.handle = handle;
      return { handle };
    },
    matches: () => true,
    describe: (snap, ctx) => SN.describeSource(snap, ctx, vocabulary)
  });
  A.actions.register({ id: 'plot-second', owns: (host) => binding.recordsOf(host).size > 0,
    actions: { 'score-compute': { target: (host) => (binding.recordsOf(host).size ? host : null),
      run: () => { window.__second.computed++; window.__second.handle.set({ state: 'ready', title: 'Grouping 1', key: 'g1', values: [1] }); } } } });
  const host = document.querySelector('#plot-container-cell-plot-C');
  binding.recordFor(host, 'size', { key: 'cell-grouping-1' });
  binding.paint(host);
}"""


def test_one_painter_per_host_two_providers_on_one_plot_and_a_shared_score(page, served):
    gs._slow(page, "auto", 3)
    gs._open(page, served, plots=(("cell-plot-C", None), ("cell-plot-D", gs._cell("cell-plot-D", "Cell Plot 2"))), wait=False)
    until(page, "() => window.__ctls.length === 1")
    gs._frame(page, 0, type="progress", done=1, total=4)
    until(page, "(t) => (document.querySelector(t + ' .az-wait') || {textContent: ''}).textContent.includes('1 of 4 genes')", C)
    page.evaluate(SECOND)
    page.wait_for_selector(f"{C} .az-wait[data-state=ask]", timeout=15000)
    note = gs._notice(page)
    assert "'Grouping 1' will take about 2 minutes." in note["text"], "the worst notice of the two providers"
    # the score's events repaint both plots: plot C keeps the second provider's notice, plot D says the score's
    gs._frame(page, 0, type="progress", done=2, total=4)
    until(page, "(t) => (document.querySelector(t + ' .az-wait') || {textContent: ''}).textContent.includes('2 of 4 genes')", C2)
    assert gs._notice(page)["state"] == "ask", "a score event does not wipe the other provider's notice"
    assert "Cancel for 2 plots" in gs._notice(page, C2)["text"], "the shared score's notice on the other plot"
    # its Compute computes it, not the score (the score provider was registered first)
    computes = len(gs._calls(page, "compute"))
    gs._action(page, "score-compute")
    until(page, "() => window.__second.computed === 1")
    assert len(gs._calls(page, "compute")) == computes, "the score was not asked again"
    assert not gs._calls(page, "compute")[-1]["confirm"]
    # with the second provider ready, the plot says the score's state again
    until(page, "(t) => { const n = document.querySelector(t + ' .az-wait'); return !!n && n.dataset.state === 'working'; }", C)
    assert "2 of 4 genes" in gs._notice(page)["text"]
    gs._finish(page, 0)
    gs._wait_coloured(page)
    gs._wait_coloured(page, C2)
    assert gs._notice(page) is None and gs._notice(page, C2) is None


def test_a_plot_that_keeps_its_drawing_is_covered_like_any_other_and_its_old_drawing_is_faded(page, served):
    gs._slow(page, "auto", 30)
    obs_colour = gs._cell("cell-plot-C", color={"type": "obs", "key": "score"})
    gs._open(page, served, plots=(("cell-plot-C", obs_colour),))
    until(page, "(t) => { const g = document.querySelector(t + ' .js-plotly-plot'); return !!(g && g.data && g.data.length); }", C)
    # colour the drawn plot by the score: the plot keeps its drawing while the score computes
    from annzarro.tests.browser import axis_sets
    axis_sets.pick_set(page, C, "color", gs.SIG)
    until(page, "() => window.__ctls.length === 1")
    gs._frame(page, 0, type="progress", done=61, total=200, entries_done=3_000_000_000, entries_total=10_000_000_000, running_s=60,
              queue={"ahead": 0, "sharing": 0})
    _says(page, "about 2 minutes left")
    bar = _bar(page)
    assert bar["role"] == "progressbar" and bar["now"] == "30" and bar["width"] == "30%"
    assert _detail(page) == "61 of 200 genes \u00b7 about 2 minutes left"
    assert gs._drawn(page), "the old drawing is in the page, under the display"
    # the fade comes with the line, 250 ms after it was asked for (a CSS delay)
    until(page, """(t) => { const h = document.querySelector(t + ' [id^="plot-container-"]'); const s = getComputedStyle(h.querySelector(':scope > :not(.az-wait)'));
        return h.getAttribute('data-wait') === 'over' && h.getAttribute('aria-busy') === 'true' && s.opacity === '0.18' && s.filter === 'blur(4px)'; }""", C)
    # in line on the server: the band
    gs._frame(page, 0, type="progress", done=61, total=200, entries_done=3_000_000_000, entries_total=10_000_000_000, running_s=60,
              queue={"ahead": 1, "sharing": 0})
    _says(page, "1 computation ahead")
    assert _bar(page)["now"] is None
    gs._finish(page, 0)
    gs._wait_coloured(page)
    until(page, "(t) => !document.querySelector(t + ' .az-wait')", C)
    assert gs._notice(page) is None
