"""Quick successive changes made before any loading finishes (0.8.4).

Every data reply is held (``rapid_helpers.Holder``) while the test works the real controls: an axis, then another,
the colour, the dataset. The replies are then let through in order, reversed, and with the oldest last, so a late reply
of a superseded request arrives after the newer ones. Whatever the order, every plot must end with exactly the last
requested settings and the points of the dataset shown (the two stores differ in every value an axis or a colour reads),
no loading indicator and no page error; the address holds the final view; Back and Forward land on recorded views.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

from annzarro.tests.browser import rapid_helpers as R
from annzarro.tests.browser.loading_helpers import make_link, start_server
from annzarro.tests.ui_helpers import choose_in_browser

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

A, B, C = "cell-plot-A", "cell-plot-B", "cell-plot-C"
FIRST, SECOND = "fixture_small.zarr", "other_small.zarr"
START = ("umap0", "umap1", "cell_type")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=R.prepare)
    yield root, data
    proc.terminate()
    proc.wait(10)


LARGE = "ui:\n  defaults:\n    large_plot_points: 100\n    three_d_max_points: 0\n"


@pytest.fixture(scope="module")
def large_server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=R.prepare, config=LARGE)
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.fixture(params=["regular", "large"])
def session(request, server, large_server):
    """The page on the 200-cell stores: as they are, or with the large-plot threshold at 100 so every plot is a large plot."""
    root, data = server if request.param == "regular" else large_server
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_context(viewport={"width": 1600, "height": 1000}).new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(f"{e} {getattr(e, 'stack', '')}"))
            holder = R.Holder(page)
            yield page, holder, root, data
            assert not errors, errors
        finally:
            browser.close()


class Run:
    """One scenario: the page with its replies held, the views the page really had (``trail``), and the checks of the end."""

    def __init__(self, session, ids):
        self.page, self.holder, root, self.data = session
        self.ids = list(ids)
        self.page.goto(make_link(root, self.data / FIRST, ids=ids))
        for pid in ids:
            self.page.wait_for_selector(f'.tile[data-tile-id="{pid}"] .js-plotly-plot', timeout=60000)
        R.idle(self.page)
        # the opening view is in the address (a change before that replaces the opening entry, so Back would leave the page)
        self.page.wait_for_function("() => location.hash.startsWith('#view=z1.')", timeout=30000)
        for pid in ids:
            R.check_plot(self.page, self.data, FIRST, pid, *START)
        self.trail = [R.raw_snapshot(self.page, self.ids)]
        self.holder.hold()
        self.store = FIRST
        self.model = {pid: list(START) for pid in ids}

    def change(self, pid, axis, name):
        table = R.COLORS if axis == "color" else R.AXES
        R.choose(self.page, pid, axis, table[name], self.trail, self.ids)
        self.model[pid]["xyc".index(axis[0])] = name

    def switch(self, store, open_it=True):
        """Choose the dataset in the browser. Its controls are disabled while it opens, so (as a user must) the test lets
        the new dataset open (its own replies only) and keeps everything the panels ask for held."""
        mark = len(self.holder.pending)
        # searched for by name: the dialog lists the dataset in use only, and the other one is found in the data directory
        choose_in_browser(self.page, store, query=store.split('.')[0])
        self.store = store
        if open_it:
            self.holder.open_dataset_through(mark)
        self.trail.append(R.raw_snapshot(self.page, self.ids))

    def finish(self, order, minimum=0):
        """Let the replies through in ``order``: every plot is its last request on the dataset last chosen, the address
        says so, nothing late draws over it, and Back and Forward land on views the page had."""
        page, data = self.page, self.data
        self.holder.settle(minimum)
        self.holder.drain(order)
        R.idle(page)
        expected = {pid: tuple(v) for pid, v in self.model.items()}
        for pid, (x, y, c) in expected.items():
            R.check_plot(page, data, self.store, pid, x, y, c)
        R.check_address(page, self.store, expected)
        final = R.check_live_raw(page, data, self.ids)
        assert final[0] == self.store
        self.walk(final)

    def landed(self):
        """A history step is applied: every plot is drawn again and nothing is loading."""
        for pid in self.ids:
            self.page.wait_for_function(R.DRAWN, arg=pid, timeout=60000)
        R.idle(self.page)

    def walk(self, final):
        page, data = self.page, self.data
        before = page.evaluate("() => history.state && history.state.azIdx")
        page.go_back()
        page.wait_for_function("(b) => (history.state && history.state.azIdx) !== b", arg=before, timeout=15000)
        self.landed()
        back = R.check_live_raw(page, data, self.ids)
        assert back in self.trail, f"Back landed on a view the page never had: {back}"
        page.go_forward()
        page.wait_for_function("(b) => (history.state && history.state.azIdx) === b", arg=before, timeout=15000)
        self.landed()
        assert R.check_live_raw(page, data, self.ids) == final, "Forward did not return to the final view"


@pytest.mark.parametrize("order", R.ORDERS)
def test_one_plot_x_y_colour_then_x_again(session, order):
    run = Run(session, (A,))
    for axis, name in (("x", "pca0"), ("y", "pca1"), ("color", "leiden"), ("x", "counts")):
        run.change(A, axis, name)
    run.finish(order)


@pytest.mark.parametrize("order", R.ORDERS)
def test_three_plots_changed_in_turn(session, order):
    run = Run(session, (A, B, C))
    for pid, axis, name in ((A, "x", "pca0"), (B, "y", "pca2"), (C, "color", "leiden"), (A, "y", "counts"),
                            (B, "x", "pca1"), (C, "x", "pca0"), (A, "color", "none"), (B, "color", "counts"),
                            (A, "x", "umap1"), (C, "y", "pca2")):
        run.change(pid, axis, name)
    run.finish(order)


@pytest.mark.parametrize("order", R.ORDERS)
def test_axis_then_dataset_then_axis_and_colour_on_the_new_one(session, order):
    run = Run(session, (A, B))
    run.change(A, "x", "pca0")
    run.switch(SECOND)
    run.change(A, "y", "pca1")
    run.change(A, "color", "leiden")
    run.change(B, "x", "pca2")
    run.finish(order)


@pytest.mark.parametrize("order", R.ORDERS)
def test_a_switch_to_the_other_dataset_and_back_before_anything_loads(session, order):
    run = Run(session, (A,))
    run.change(A, "x", "pca0")
    run.switch(SECOND)
    run.change(A, "y", "pca1")
    run.switch(FIRST)
    run.change(A, "color", "leiden")
    run.finish(order)


@pytest.mark.parametrize("order", R.ORDERS)
def test_two_switches_and_the_axis_of_each_dataset(session, order):
    run = Run(session, (A,))
    run.switch(SECOND)
    run.change(A, "x", "counts")
    run.switch(FIRST)
    run.change(A, "x", "pca2")
    run.switch(SECOND)
    run.finish(order)


@pytest.mark.parametrize("order", R.ORDERS)
def test_one_reply_comes_in_the_middle_of_the_changes(session, order):
    run = Run(session, (A, B))
    run.change(A, "x", "pca0")
    run.change(A, "y", "pca1")
    run.holder.settle(1)
    run.holder.release_oldest(1)
    run.change(A, "color", "leiden")
    run.change(B, "x", "pca2")
    run.change(A, "x", "counts")
    run.finish(order)
