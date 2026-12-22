"""The view a page opened with is the tab's first history entry, whatever is changed before it can be written (0.8.4).

The address follows the view only after the view has settled (400 ms of quiet, never during a load), and the first write
replaces the opening entry. A user who opens a link and changes an axis at once used to have that change folded into the
opening entry: the opening view was in no entry, and Back left the app. Now the change is the second entry: Back shows the
opening view, and Back again leaves the app. A link opened and changed in nothing still writes one entry, by replace.

The series replies of the panels are held (``Holder(series_only=True)``), so the page is open and its controls are live
while nothing has drawn, which is when the first write cannot happen yet.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

from annzarro.tests.browser import rapid_helpers as R
from annzarro.tests.browser.loading_helpers import make_link, start_server
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import start_open_dataset

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

A = "cell-plot-A"
FIRST, SECOND = "fixture_small.zarr", "other_small.zarr"
START = ("umap0", "umap1", "cell_type")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=R.prepare)
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page_on(server):
    root, data = server
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_context(viewport={"width": 1600, "height": 1000}).new_page()
            page.set_default_timeout(20000)
            errors = []
            page.on("pageerror", lambda e: errors.append(f"{e} {getattr(e, 'stack', '')}"))
            holder = R.Holder(page, series_only=True)
            yield page, holder, root, data
            assert not errors, errors
        finally:
            browser.close()


def open_held(page_on, store=FIRST):
    """The link opened with the panels' series held: the controls are live, nothing is drawn, the address not written."""
    page, holder, root, data = page_on
    holder.hold()
    page.goto(make_link(root, data / store, ids=(A,)))
    page.wait_for_function("() => document.querySelectorAll('.tile [data-axis-controls=\"ready\"]').length >= 1", timeout=60000)
    holder.settle(1)
    return page.evaluate("() => history.length")


def finish(page_on):
    """Let the series through and wait until the page is at rest."""
    page, holder, _root, _data = page_on
    holder.drain()
    page.wait_for_selector(f'.tile[data-tile-id="{A}"] .js-plotly-plot', timeout=60000)
    R.idle(page)


def settled_address(page, length=None):
    """The address holds a view and the history has ``length`` entries (any length, when None) and stays so: no entry is
    about to be added (the sync waits 400 ms for quiet and a change counts again after a gesture)."""
    page.wait_for_function("() => location.hash.startsWith('#view=z1.')", timeout=30000)
    if length is not None:
        page.wait_for_function("(n) => history.length === n", arg=length, timeout=30000)
    now = page.evaluate("() => history.length")
    expect_stays(lambda: page.evaluate("() => history.length") == now,
                 "an address that is written is not written again with another entry: nothing to wait for", page=page, seconds=1.5)


def step(page, forward=False):
    index = "() => (history.state && history.state.azIdx) || 0"
    before = page.evaluate(index)
    page.go_forward() if forward else page.go_back()
    page.wait_for_function("(b) => ((history.state && history.state.azIdx) || 0) !== b", arg=before, timeout=15000)
    page.wait_for_function(R.DRAWN, arg=A, timeout=60000)
    R.idle(page)


def test_a_change_before_the_first_write_is_the_second_entry(page_on):
    page, _holder, _root, data = page_on
    opened = open_held(page_on)
    R.choose(page, A, "x", R.AXES["pca0"])
    # The address is written with the change while nothing has drawn; the draw that follows adds no entry.
    R.check_address(page, FIRST, {A: ("pca0", "umap1", "cell_type")})
    finish(page_on)
    settled_address(page, opened + 1)
    assert page.evaluate("() => history.length") == opened + 1
    R.check_plot(page, data, FIRST, A, "pca0", "umap1", "cell_type")
    step(page)      # Back: the view the link opened with
    R.check_plot(page, data, FIRST, A, *START)
    assert page.evaluate("() => (history.state && history.state.azIdx) || 0") == 0      # the opening entry (it has no index of its own)
    step(page, forward=True)
    R.check_plot(page, data, FIRST, A, "pca0", "umap1", "cell_type")


def test_a_toggle_before_the_first_write_is_one_entry_and_the_late_draw_adds_none(page_on):
    """A click, not a select, is the first action: the draw that follows sets state of its own (an empty zoom), which is no
    new view to write, so the history holds the opening entry and the toggle, and nothing later."""
    page, _holder, _root, data = page_on
    opened = open_held(page_on)
    page.click(f"#equal-aspect-{A}")
    finish(page_on)
    settled_address(page, opened + 1)
    assert page.evaluate("() => history.length") == opened + 1
    R.check_plot(page, data, FIRST, A, *START)
    step(page)      # Back: the view the link opened with
    assert page.evaluate("() => (history.state && history.state.azIdx) || 0") == 0


def test_options_edited_before_the_first_draw_are_drawn_by_it_and_are_one_entry(page_on):
    """Plot Options work from the moment the controls are filled: a text box edited while nothing has drawn writes the setting
    (no error: there is no graph to edit yet), the first draw shows it, and the change is one history entry."""
    from annzarro.tests.browser.test_plot_options import _menu
    page, _holder, _root, data = page_on
    opened = open_held(page_on)
    _menu(page, A, "text")
    page.fill(f"#font-size-{A}", "16")
    page.press(f"#font-size-{A}", "Tab")
    _menu(page, A, "axes")
    page.fill(f"#axis-line-width-{A}", "3")
    page.press(f"#axis-line-width-{A}", "Tab")
    finish(page_on)
    settled_address(page, opened + 1)
    drawn = page.evaluate("""(id) => { const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
        return { size: gd._fullLayout.font.size, line: gd._fullLayout.xaxis.linewidth }; }""", A)
    assert drawn == {"size": 16, "line": 3}, drawn
    R.check_plot(page, data, FIRST, A, *START)


def test_a_link_opened_and_not_changed_is_one_entry(page_on):
    page, _holder, _root, data = page_on
    opened = open_held(page_on)
    finish(page_on)
    settled_address(page, opened)
    R.check_plot(page, data, FIRST, A, *START)


def test_a_click_that_changes_nothing_adds_no_entry(page_on):
    page, _holder, _root, data = page_on
    opened = open_held(page_on)
    page.click(f"#aesthetics-menu-btn-{A}")
    page.keyboard.press("Escape")
    finish(page_on)
    settled_address(page, opened)
    R.check_plot(page, data, FIRST, A, *START)


def test_a_change_after_the_first_write_is_one_more_entry(page_on):
    page, holder, root, data = page_on
    page.goto(make_link(root, data / FIRST, ids=(A,)))
    page.wait_for_selector(f'.tile[data-tile-id="{A}"] .js-plotly-plot', timeout=60000)
    R.idle(page)
    settled_address(page)
    opened = page.evaluate("() => history.length")
    holder.hold()
    R.choose(page, A, "x", R.AXES["pca0"])
    finish(page_on)
    R.check_address(page, FIRST, {A: ("pca0", "umap1", "cell_type")})
    settled_address(page, opened + 1)
    R.check_plot(page, data, FIRST, A, "pca0", "umap1", "cell_type")


def test_another_dataset_before_the_first_write_leaves_the_first_one_to_go_back_to(page_on):
    """The page is not ready for the dataset browser before its first draws (and the first write is 400 ms after), so the
    switch is the page's own entry point, started right after a click (the action that takes the opening view)."""
    page, _holder, _root, data = page_on
    opened = open_held(page_on)
    page.mouse.click(2, 2)
    start_open_dataset(page, str(data / SECOND))
    finish(page_on)
    page.wait_for_function("() => window.annzarro.getDataset().path.endsWith('other_small.zarr')")
    R.idle(page)
    settled_address(page, opened + 1)
    R.check_plot(page, data, SECOND, A, *START)
    step(page)
    assert R.live_store(page) == FIRST
    R.check_plot(page, data, FIRST, A, *START)


def test_two_changes_before_the_first_write_never_make_back_leave_the_app(page_on):
    page, _holder, _root, data = page_on
    opened = open_held(page_on)
    R.choose(page, A, "x", R.AXES["pca0"])
    R.choose(page, A, "y", R.AXES["pca1"])
    finish(page_on)
    R.check_address(page, FIRST, {A: ("pca0", "pca1", "cell_type")})
    settled_address(page)
    assert opened + 1 <= page.evaluate("() => history.length") <= opened + 2
    step(page)      # the first Back is still in the app (it has its own history state)
    assert page.evaluate("() => !!(history.state && history.state.azPage)")
    R.check_live_raw(page, data, [A])


#: a write of the address whose view holds the x axis control's memory of its pick waits until `release()`
HOLD_MEMORY_WRITE = """(() => { const Real = window.CompressionStream;
  window.CompressionStream = function (format) {
    const look = new TransformStream({ async transform(chunk, out) {
      const x = JSON.parse(new TextDecoder().decode(chunk)).layout.panelConfigs['cell-plot-A'].x;
      const picks = x.history && x.history.obs && x.history.obs.columns;
      if (picks && 'total_counts' in picks && !window.released) await new Promise((go) => { window.release = () => { window.released = true; go(); }; });
      out.enqueue(chunk); } });
    return { writable: look.writable, readable: look.readable.pipeThrough(new Real(format)) }; }; })()"""


def test_back_while_the_address_takes_a_control_s_memory_is_one_step(page_on):
    """A control notes for itself what was picked, and the address is written once more for it. That is no change of the view: a Back
    pressed during that write shows the view before, and is not taken back."""
    page, _holder, root, data = page_on
    page.add_init_script(HOLD_MEMORY_WRITE)
    page.goto(make_link(root, data / FIRST, ids=(A,)))
    page.wait_for_selector(f'.tile[data-tile-id="{A}"] .js-plotly-plot', timeout=60000)
    R.idle(page)
    settled_address(page)
    R.choose(page, A, "x", R.AXES["counts"])
    R.check_address(page, FIRST, {A: ("counts", "umap1", "cell_type")})
    R.idle(page)
    settled_address(page)
    # the field that is shown already, picked once more: the control notes it, and the view stays as it is
    page.select_option(f'.tile[data-tile-id="{A}"] .axis-key-select[data-axis="x"]', "total_counts")
    page.wait_for_function("() => !!window.release", timeout=30000)
    R.idle(page)
    page.evaluate("() => { window.steps = []; addEventListener('popstate', (e) => window.steps.push(e.state.azIdx || 0)); }")
    before = page.evaluate("() => history.state.azIdx")
    page.go_back()
    page.wait_for_function("() => window.steps.length > 0", timeout=15000)
    page.evaluate("() => window.release()")
    expect_stays(lambda: page.evaluate("() => window.steps.length") == 1, "a Back taken back is a second step: nothing to wait for", page=page, seconds=1.5)
    assert page.evaluate("() => history.state.azIdx || 0") == before - 1
    R.idle(page)
    assert page.evaluate(R.CONFIG, A)["x"]["key"] != "total_counts"
