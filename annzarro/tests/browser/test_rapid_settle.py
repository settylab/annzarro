"""Settle time after rapid changes (0.8.4): superseded work is stopped, and a rapid sequence does what a direct load does.

No clock is read. Every scenario is run twice as page code: once as the rapid run ``R`` (changes made while every
series reply is held), and once as a direct load ``D`` of the address ``R`` ended on. Both record the same trace
(``rapid_helpers.TRACE``: data requests and how they ended, decoded bodies, Plotly draws). After the last change, at the
mark ``T``, the rapid run must satisfy:

* P1 every request started before ``T`` that the final view does not need is aborted, and nothing outside what ``D``
  fetched is still in flight;
* P2 no reply of such a request is decoded after ``T``;
* P3 what completes after ``T`` is a subset of what ``D`` fetched, each address once;
* P4 per plot, no more data draws after ``T`` than ``D`` made (a plot draws once); style draws at most ``D``'s plus two;
* P5 the end state: settings, controls, drawn points, address, history walk (the checks of ``test_rapid_changes``);
* P6 no page error and no failed request after ``T``.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import collections
import os

import pytest

from annzarro.tests.browser import rapid_helpers as R
from annzarro.tests.browser.loading_helpers import make_link, start_server
from annzarro.tests.browser.test_rapid_changes import A, B, C, FIRST, LARGE, SECOND, START, Run

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=R.prepare)
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def large_server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=R.prepare, config=LARGE)
    yield root, data
    proc.terminate()
    proc.wait(10)


def _session(request, server, large_server, series_only):
    root, data = server if request.param == "regular" else large_server
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_context(viewport={"width": 1600, "height": 1000}).new_page()
            page.set_default_timeout(15000)
            errors = []
            page.on("pageerror", lambda e: errors.append(f"{e} {getattr(e, 'stack', '')}"))
            holder = R.Holder(page, series_only=series_only, trace=True)
            yield page, holder, root, data, browser, errors, request.param
        finally:
            browser.close()


@pytest.fixture(params=["regular", "large"])
def session(request, server, large_server):
    yield from _session(request, server, large_server, False)


@pytest.fixture(params=["regular", "large"])
def early_session(request, server, large_server):
    """Holding from before the page opens, the series replies only: the dataset opens, its panels' first loads are held."""
    yield from _session(request, server, large_server, True)


def final_link(root, store, model, ids):
    """The address of a view: the dataset and, per plot, the x, y and colour of ``model`` (pid -> [x, y, colour] names)."""
    import base64
    import json
    import urllib.parse
    configs = {i: {"id": i, "title": "Cell Plot " + i[-1], "x": R.AXES[model[i][0]], "y": R.AXES[model[i][1]], "z": None,
                   "color": R.COLORS[model[i][2]]} for i in ids}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": i, "controlsVisible": True} for i in ids],
                               "controlState": {i: True for i in ids}, "panelConfigs": configs}}
    payload = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(str(store), safe='/')}#view={payload}"


class Settle(Run):
    """``Run`` (the page, the held replies, the views it really had) plus the settle contract."""

    def __init__(self, session, ids):
        super().__init__(session[:4], ids)
        self.root = session[2]
        self.browser, self.errors = session[4], session[5]
        self.mode = session[6]

    def settle_check(self, order="in", p4=True, walk=True):
        """The contract: mark ``T``, wait until the page has stopped what it should stop, let the held replies through,
        and compare with a direct load of the address the page ended on."""
        page, holder = self.page, self.holder
        page.evaluate("() => window.__az.mark('T')")
        expected = {pid: tuple(v) for pid, v in self.model.items()}
        need_trace = self.direct_trace
        need = R.Needs(need_trace)
        self.stopped(need)
        holder.settle(0)
        holder.drain(order)
        R.idle(page)
        trace = R.Trace.of(page)
        self.check_p2_p3(trace, need)
        if p4:
            self.check_p4(trace, need_trace)
        assert not [e for e in trace.after("T").events if e["ev"] == "fail"], "P6: a request failed after the last change"
        for pid, (x, y, c) in expected.items():
            R.check_plot(page, self.data, self.store, pid, x, y, c)
        R.check_address(page, self.store, expected)
        final = R.check_live_raw(page, self.data, self.ids)
        assert final[0] == self.store
        assert not self.errors, f"P6: {self.errors}"
        if walk:
            self.walk(final)
        return trace

    gated = False

    def switch(self, store, open_it=True):
        """As ``Run.switch``; when ``gated``, the new dataset's subset reply is kept back until the page has aborted the
        panel loads of the dataset it leaves (F4: that happens as soon as the new dataset's structure is in, not when its
        panels are told)."""
        if not self.gated:
            return super().switch(store, open_it)
        holder, page = self.holder, self.page
        mark = len(holder.pending)
        before = R.Trace.of(page)
        old = [i for i in before.requests() if i not in before.ended("res") | before.ended("abort") | before.ended("fail")]
        assert old, "no load of the dataset left behind is in flight"
        from annzarro.tests.ui_helpers import choose_in_browser
        choose_in_browser(page, store, query=store.split(".")[0])
        self.store = store
        for _ in range(200):
            if any("/data/subset" in url for _r, _s, url in holder.pending[mark:]):
                break
            if len(holder.pending) > mark:
                holder.release_at(mark)
            R.frame(page, 3)
        else:
            raise AssertionError(f"the new dataset never asked for its subset: {holder.log[-8:]}")
        for _ in range(100):      # the abort is a grace period after the page lets go: wait for it, then judge
            if set(old) <= R.Trace.of(page).ended("abort"):
                break
            R.frame(page, 6)
        left = [i for i in old if i not in R.Trace.of(page).ended("abort")]
        assert not left, f"F4: loads of the previous dataset still running while the new one opens: {left}"
        if open_it:
            holder.open_dataset_through(mark)
        self.trail.append(R.raw_snapshot(page, self.ids))

    def unsettled(self, need=None, trace=None):
        """The requests started and not ended yet, as (id, address); those whose address is in ``need`` when it is given."""
        trace = trace if trace is not None else R.Trace.of(self.page)
        done = trace.ended("res") | trace.ended("abort") | trace.ended("fail")
        return [(i, u) for i, u in trace.requests().items() if i not in done and (need is None or u in need)]

    def in_flight(self):
        """The page's own count of requests in flight and its trace, read at one instant: between two reads a request
        that all its loads have left can be aborted (its grace is over), and the two would not agree."""
        out, events = self.page.evaluate("() => [window.__az.out, window.__az.log]")
        return out, R.Trace(events)

    def stopped(self, need):
        """P1: wait until the page has nothing in flight that the final view does not need."""
        for _ in range(100):
            out, trace = self.in_flight()
            if out == len(self.unsettled(need, trace)):
                break
            R.frame(self.page, 6)
        else:
            out, trace = self.in_flight()
        stray = [(i, u) for i, u in self.unsettled(trace=trace) if u not in need]
        assert not stray, f"P1: requests started before the last change, not needed by the final view, never aborted: {stray}"
        live = len(self.unsettled(need, trace))
        assert out == live, f"P1: {out} requests in flight, {live} of them needed by the final view"

    def check_p2_p3(self, trace, need):
        req = trace.requests()
        after = trace.after("T")
        decoded = [req[e["id"]] for e in after.events if e["ev"] == "body" and req.get(e["id"]) not in need]
        assert not decoded, f"P2: replies of superseded requests decoded after the last change: {decoded}"
        done = collections.Counter(req[e["id"]] for e in after.events if e["ev"] == "res" and e["id"] in req)
        extra = {u: n for u, n in done.items() if u not in need or n > 1}
        assert not extra, f"P3: work after the last change that a direct load of the final view does not do (or does twice): {extra}"

    def check_p4(self, trace, direct_trace):
        after = trace.after("T")
        for pid in self.ids:
            have = len(after.draws(pid))
            want = len(direct_trace.draws(pid))
            assert have <= want, f"P4: {pid} drew data {have} times after the last change, a direct load {want}: {after.draws(pid)}"
            style = len(after.draws(pid, ("style",)))
            allowed = len(direct_trace.draws(pid, ("style",))) + 2
            assert style <= allowed, f"P4: {pid} made {style} style draws after the last change, a direct load {allowed - 2} (+2)"


def scenario_one_plot_many_axes(run):
    run.change(A, "x", "pca0")
    run.change(A, "y", "pca1")
    run.change(A, "color", "leiden")
    run.change(A, "x", "counts")


def scenario_same_axis_five_times(run):
    for name in ("pca0", "pca1", "pca2", "counts", "umap1"):
        run.change(A, "x", name)


def scenario_three_plots_in_turn(run):
    for pid, axis, name in ((A, "x", "pca0"), (B, "y", "pca2"), (C, "color", "leiden"), (A, "y", "counts"),
                            (B, "x", "pca1"), (C, "x", "pca0"), (A, "color", "none"), (B, "color", "counts"),
                            (A, "x", "umap1"), (C, "y", "pca2")):
        run.change(pid, axis, name)


def scenario_reply_in_the_middle(run):
    run.change(A, "x", "pca0")
    run.change(A, "y", "pca1")
    run.holder.settle(1)
    run.holder.release_oldest(1)
    run.change(A, "color", "leiden")
    run.change(B, "x", "pca2")
    run.change(A, "x", "counts")


def scenario_dataset_switch_while_panel_loads(run):
    run.change(A, "x", "pca0")
    run.switch(SECOND)


SCENARIOS = {
    "one_plot_many_axes": ((A,), scenario_one_plot_many_axes),
    "same_axis_five_times": ((A,), scenario_same_axis_five_times),
    "three_plots_in_turn": ((A, B, C), scenario_three_plots_in_turn),
    "reply_in_the_middle": ((A, B), scenario_reply_in_the_middle),
    "dataset_switch_while_panel_loads": ((A,), scenario_dataset_switch_while_panel_loads),
}


class Dry:
    """Takes the steps of a scenario and keeps only the settings they end on (no page): the view a direct load is asked for."""

    def __init__(self, ids):
        self.model = {pid: list(START) for pid in ids}
        self.store = FIRST
        self.holder = type("H", (), {"settle": staticmethod(lambda *a: None), "release_oldest": staticmethod(lambda *a: None)})()

    def change(self, pid, axis, name):
        self.model[pid]["xyc".index(axis[0])] = name

    def switch(self, store, open_it=True):
        self.store = store


def start(session, name):
    """The scenario's page, with the direct load of the view it ends on already traced (before any change is made)."""
    ids, steps = SCENARIOS[name]
    dry = Dry(ids)
    steps(dry)
    run = Settle(session, ids)
    run.direct_trace = R.direct(run.browser, final_link(run.root, run.data / dry.store, dry.model, ids))
    return run, steps


def _run(session, name, **kw):
    run, steps = start(session, name)
    steps(run)
    return run.settle_check(**kw)


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_settle(session, name):
    """P1 to P6 for every scenario, in both modes."""
    _run(session, name)


@pytest.mark.parametrize("name", ["one_plot_many_axes", "three_plots_in_turn", "reply_in_the_middle"])
def test_plot_draws_once(session, name):
    """P4 where several settings of a plot are in flight: one data draw per plot after the last change, as a direct load
    makes (F5: the settings in flight draw once, when the last has landed)."""
    run, steps = start(session, name)
    steps(run)
    trace = run.settle_check(p4=False, walk=False)
    run.check_p4(trace, run.direct_trace)


@pytest.mark.parametrize("session", ["large"], indirect=True)
def test_the_name_index_prewarm_is_neither_counted_nor_held(session):
    """The page asks the server to build its name index 5 s after a large draw, in the middle of a slow scenario or not at
    all in a fast one. P1 counts panels' requests, so the harness must not see it: here it is awaited while replies are held."""
    run = Settle(session, (A,))
    R.wait(run.page, "the name-index prewarm to be sent", "() => window.__az.prewarms >= 1")
    R.frame(run.page, 6)      # a held prewarm would have reached the holder by now
    assert run.page.evaluate("() => window.__az.out") == 0, "the prewarm counts as a panel's request in flight"
    assert not run.holder.pending, f"the prewarm was held: {run.holder.log}"


HOLD_DRAWS = """() => { window.__annzarroLargeDrawsHeld = 0;
  window.__annzarroHoldLargeDraw = new Promise((resolve) => { window.__azLetDraw = resolve; }); }"""
NEXT_DRAW_HELD = """() => { const let_ = window.__azLetDraw;
  window.__annzarroHoldLargeDraw = new Promise((resolve) => { window.__azLetDraw = resolve; }); let_(); }"""


def _until_drawn_held(run, count):
    """Let every held reply but a labels through until ``count`` large draws have read their series and wait at the
    test's hook (``__annzarroHoldLargeDraw``)."""
    page = run.page
    for _ in range(300):
        if page.evaluate("() => window.__annzarroLargeDrawsHeld || 0") >= count:
            return
        run.holder.release_matching(lambda u: "category_ranks" not in u)
        R.frame(page, 3)
    raise AssertionError(f"{count} large draws never reached the hook")


def test_a_replaced_large_draw_never_draws(session):
    """G5/F3: a draw that settings changed under, while it reads the labels of its colour, is stopped when it is
    replaced, not when its last reader leaves: it must not draw the old settings over (or besides) the newer draw."""
    if session[6] != "large":
        pytest.skip("large path only")
    run = Settle(session, (A,))
    run.direct_trace = R.direct(run.browser, final_link(run.root, run.data / FIRST, {A: ["pca0", "umap1", "many"]}, (A,)))
    page, holder = run.page, run.holder
    page.evaluate(HOLD_DRAWS)
    run.change(A, "color", "many")
    _until_drawn_held(run, 1)
    page.evaluate(NEXT_DRAW_HELD)      # the first draw goes on, to its labels (held); the next one is held at its series
    for _ in range(200):
        if any("category_ranks" in u for _r, _s, u in holder.pending):
            break
        R.frame(page, 3)
    else:
        raise AssertionError(f"the first draw never asked for its labels: {[R.norm(e['url']).split('/data/')[1][:90] for e in R.Trace.of(page).events if e['ev'] == 'req'][-8:]}")
    run.change(A, "x", "pca0")
    _until_drawn_held(run, 2)      # the second draw has replaced the first
    page.evaluate("() => window.__az.mark('T')")
    holder.release_matching(lambda u: "category_ranks" in u)      # the replaced draw's labels come in
    page.evaluate("() => window.__azLetDraw()")
    holder.drain()
    R.idle(page)
    trace = R.Trace.of(page)
    run.check_p4(trace, run.direct_trace)
    R.check_plot(page, run.data, FIRST, A, "pca0", "umap1", "many")
    assert not run.errors, run.errors


class Early(Settle):
    """The page opened under holding of the series replies only: the dataset is open, the first loads of its panels are held."""

    def __init__(self, session, ids):
        self.page, self.holder, self.root, self.data = session[:4]
        self.browser, self.errors, self.mode = session[4], session[5], session[6]
        self.ids = list(ids)
        self.store = FIRST
        self.model = {pid: list(START) for pid in ids}
        self.holder.hold()
        self.page.goto(make_link(self.root, self.data / FIRST, ids=ids))
        # the panels' controls are live (their first loads are held: in large mode the dataset is not open before they end)
        try:
            self.page.wait_for_function(
                "(n) => document.querySelectorAll('.tile [data-axis-controls=\"ready\"]').length >= n", arg=len(ids), timeout=20000)
        except Exception as error:      # noqa: BLE001
            state = self.page.evaluate("() => [...document.querySelectorAll('[data-axis-controls]')].map(e => e.dataset.axisControls)")
            raise AssertionError(f"controls {state}; held {self.holder.log}; dataset {self.page.evaluate('() => window.annzarro.getDataset()')}") from error
        self.holder.settle(len(ids))
        self.trail = [R.raw_snapshot(self.page, self.ids)]


def early(session, ids, steps, final_model):
    run = Early(session, ids)
    run.direct_trace = R.direct(run.browser, final_link(run.root, run.data / FIRST, final_model, ids))
    steps(run)
    return run


def test_change_before_first_draw(early_session):
    """Open the link and change an axis before anything has drawn: the first load's request for the old axis is aborted
    and the plot draws once with the new one (F1)."""
    def steps(run):
        run.change(A, "x", "pca0")
    final = {A: ["pca0", "umap1", "cell_type"]}
    run = early(early_session, (A,), steps, final)
    run.settle_check(walk=False, p4=early_session[6] == "large")


def test_shared_axis_survives(early_session):
    """A moves its x away and back while B's first load of the same address is held: the shared request is made once and
    never aborted (the join rule)."""
    def steps(run):
        run.change(A, "x", "pca0")
        run.change(A, "x", "umap0")
    final = {A: list(START), B: list(START)}
    run = early(early_session, (A, B), steps, final)
    # draws are the scenarios' subject (P4); here the subject is the shared request
    trace = run.settle_check(walk=False, p4=False)
    if early_session[6] == "regular":
        assert any("X_pca" in u for u in trace.urls("req")), "the change was never acted on (no request for the other axis)"
    else:
        # a load of a large plot takes its turn at the memory guard (memoryGate), so with another plot's first load held a change
        # of this one waits; the loads it superseded there leave the queue (the draw turn takes the load's signal) and never ask
        # for the other axis: only the final view's requests are made, once each
        assert not any("X_pca" in u for u in trace.urls("req")), "a load superseded while it waited for its turn made a request"
    req = trace.requests()
    aborted = {req[i] for i in trace.ended("abort")}
    need = R.Needs(run.direct_trace)
    hit = {u for u in aborted if u in need.urls}      # the very requests a direct load makes
    assert not hit, f"a request the final view needs was aborted: {hit}"
    asked = collections.Counter(trace.urls("req"))
    twice = {u: n for u, n in asked.items() if u in need.urls and n > 1}
    assert not twice, f"requests the final view needs were made more than once: {twice}"


def test_every_control_works_before_the_first_draw(early_session):
    """The controls are live as soon as they are filled: x, y, the colour, the options popover and a view toggle, all before the
    first draw has anything to show, end on exactly the chosen settings and draw once."""
    def steps(run):
        page = run.page
        run.change(A, "x", "pca0")
        page.click(f"#aesthetics-menu-btn-{A}")
        page.keyboard.press("Escape")
        run.change(A, "y", "pca1")
        page.click(f"#equal-aspect-{A}")      # the toolbar has no Refresh; a view toggle redraws the plot as well
        run.change(A, "color", "leiden")
    final = {A: ["pca0", "pca1", "leiden"]}
    run = early(early_session, (A,), steps, final)
    run.settle_check(walk=False, p4=early_session[6] == "large")


def test_a_failed_sibling_still_leaves_the_first_setting_drawn(session):
    """F5: two axes in flight draw together; when one of them fails, the plot is not left on the old view: the failure hands
    the plot to a full load, which draws the first setting as well as the second."""
    if session[6] != "regular":
        pytest.skip("the large path has no partial updates: every change is a full load")
    run = Settle(session, (A,))
    page, holder = run.page, run.holder
    run.change(A, "x", "pca0")
    run.change(A, "y", "pca1")
    holder.settle(2)
    failed = [i for i, (_r, _s, url) in enumerate(holder.pending) if "X_pca" in url and "column_name=1" in url]
    assert failed, f"the y axis's reply is not held: {holder.log[-6:]}"
    route, _response, _url = holder.pending.pop(failed[0])
    page.evaluate("k => { window.__az.held = k; }", len(holder.pending))
    route.fulfill(status=500, content_type="application/json", body='{"error": "unreadable", "reason": "read_failed"}')
    holder.drain()
    R.idle(page)
    R.check_plot(page, run.data, FIRST, A, "pca0", "pca1", "cell_type")
    assert not run.errors, run.errors


def test_cached_edits_collapse(session):
    """F8: five changes of one control in one burst, every series already loaded and nothing held, make at most two data
    draws: each draw waits one task turn, so the edits queued behind the first replace it before it draws. Nothing is
    requested (P3) and the plot ends on the last setting (P5)."""
    run = Settle(session, (A,))
    page = run.page
    column = f'.tile[data-tile-id="{A}"] .axis-column-select[data-axis="x"]'
    page.evaluate("() => window.__az.mark('T')")
    page.evaluate("""(sel) => {
        const el = document.querySelector(sel);
        const set = (v) => () => { el.value = v; el.dispatchEvent(new Event('change', { bubbles: true })); };
        for (const [i, v] of ['0', '1', '0', '1'].entries()) setTimeout(set(v), 0);
        set('1')();
    }""", column)
    R.idle(page)
    trace = R.Trace.of(page)
    after = trace.after("T")
    assert not after.urls("req"), f"P3: the series are all loaded, yet a request was made: {after.urls('req')}"
    draws = after.draws(A)
    assert len(draws) <= 2, f"F8: five cached edits drew {len(draws)} times: {draws}"
    R.check_plot(page, run.data, FIRST, A, "umap1", "umap1", "cell_type")
    assert not run.errors, run.errors


def test_dataset_switch_ends_the_old_datasets_loads(session):
    """F4: a panel's load on the dataset being left is stopped as soon as the new dataset's structure is in, before the
    new dataset's panels are told (its subset reply is kept back until then)."""
    run, steps = start(session, "dataset_switch_while_panel_loads")
    run.gated = True
    steps(run)
    run.settle_check(p4=session[6] == "large")


def test_a_switch_that_fails_leaves_the_old_dataset_drawing_what_was_asked(session):
    """The loads of the old dataset end when the new one's structure is in; if the new dataset then does not open, the old
    one is still the open one and its plot must still end on the settings chosen meanwhile."""
    run = Settle(session, (A,))
    page, holder = run.page, run.holder
    run.change(A, "x", "pca0")
    # the new dataset's genes are refused: its structure comes in, then the switch fails and the old dataset stays
    page.route("**/api/v1/data/genes**", lambda route: route.abort() if "other_small" in route.request.url else route.fallback())
    run.switch(SECOND)
    holder.drain()
    R.idle(page)
    assert R.live_store(page) == FIRST, "the failed switch left the old dataset open"
    R.check_plot(page, run.data, FIRST, A, "pca0", "umap1", "cell_type")
    assert not run.errors or all("other_small" in e or "genes" in e for e in run.errors), run.errors
