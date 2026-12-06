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
            page.wait_for_timeout(50)
        else:
            raise AssertionError(f"the new dataset never asked for its subset: {holder.log[-8:]}")
        for _ in range(100):      # the abort is a grace period after the page lets go: wait for it, then judge
            if set(old) <= R.Trace.of(page).ended("abort"):
                break
            page.wait_for_timeout(100)
        left = [i for i in old if i not in R.Trace.of(page).ended("abort")]
        assert not left, f"F4: loads of the previous dataset still running while the new one opens: {left}"
        if open_it:
            holder.open_dataset_through(mark)
        self.trail.append(R.raw_snapshot(page, self.ids))

    def unsettled(self, need=None):
        """The requests started and not ended yet, as (id, address); those whose address is in ``need`` when it is given."""
        trace = R.Trace.of(self.page)
        done = trace.ended("res") | trace.ended("abort") | trace.ended("fail")
        return [(i, u) for i, u in trace.requests().items() if i not in done and (need is None or u in need)]

    def stopped(self, need):
        """P1: wait until the page has nothing in flight that the final view does not need."""
        page = self.page
        for _ in range(100):
            live = len(self.unsettled(need))
            if page.evaluate("() => window.__az.out") <= live:
                break
            page.wait_for_timeout(100)
        stray = [(i, u) for i, u in self.unsettled() if u not in need]
        assert not stray, f"P1: requests started before the last change, not needed by the final view, never aborted: {stray}"
        assert page.evaluate("() => window.__az.out") == len(self.unsettled(need)), "P1: requests in flight beyond the needed ones"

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


#: scenarios whose large-path P4 holds today; the others join with the fix (F3) that makes them true
P4_LARGE_TODAY = {"one_plot_many_axes", "same_axis_five_times", "dataset_switch_while_panel_loads"}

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
    """P1 to P3, P5 and P6 for every scenario; P4 for the large path (the regular path's P4 is its own test below)."""
    _run(session, name, p4=session[6] == "large" and name in P4_LARGE_TODAY)


@pytest.mark.xfail(strict=True, reason="awaiting F5 decision")
@pytest.mark.parametrize("name", ["one_plot_many_axes", "three_plots_in_turn", "reply_in_the_middle"])
def test_regular_plot_draws_once(session, name):
    """P4 on the regular path: one data draw per plot after the last change, as a direct load makes. Switching this to
    'one draw per changed setting' is the other answer to the F5 decision."""
    if session[6] != "regular":
        pytest.skip("regular path only")
    run, steps = start(session, name)
    steps(run)
    trace = run.settle_check(p4=False, walk=False)
    run.check_p4(trace, run.direct_trace)
