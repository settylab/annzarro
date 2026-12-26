"""What an agent hears of a view it changed without asking, while Values are off: the same whatever the data are.

Two servers hold one dataset that differs in a single number. The same agent, page and proposals, and everything the agent is told, whole and in
order, must be equal. With Values on the two differ, so the comparison can see what it looks for.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1."""
import os

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_agents_levels as levels  # noqa: E402
from annzarro.tests.browser.test_agents_levels import P1, _set_level, browser, plot  # noqa: E402,F401  (browser is a fixture)
from annzarro.tests.browser.test_agents_proposals import N, _array, _categorical, _dataframe, open_group  # noqa: E402
from annzarro.tests.browser.test_what_will_change import view_of  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402

CELL, LIMIT, NUMBERS = 5, 5, (4.5, 6.5)
T, G, X, S = "cell-table-T", "gene-table-G", "cell-plot-X", "gene-signature-S"
STEP = "() => (history.state || {}).azIdx || 0"
IDS_AND_TIMES = {"proposal", "created", "expires", "decided", "at", "age_s"}


def _dataset(number):
    def write(path):
        rng = np.random.default_rng(1)
        root = open_group(str(path))
        root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
        _array(root, "X", rng.random((N, 3), dtype=np.float32))
        _array(root.create_group("obsm"), "X_umap", (rng.random((N, 2)) * 2 - 1).astype(np.float32))
        score, mean = np.full(N, 1.0), np.zeros(3)
        score[CELL] = mean[0] = number
        half = np.where(np.arange(N) % 4 < 2, number, 1.0)           # the same question over a limit: the table keeps none, or 100 cells
        _dataframe(root, "obs", [f"c{i}" for i in range(N)], {"grp": np.arange(N).astype(np.float64), "score": score, "half": half})
        _categorical(root["obs"], "A", np.arange(N) % 2, ["x", "z"])
        root["obs"].attrs["column-order"] = ["grp", "score", "half", "A"]
        _dataframe(root, "var", [f"g{i}" for i in range(3)], {"mean": mean})
    return write


@pytest.fixture(scope="module")
def servers(tmp_path_factory):
    real, made = levels._store, []
    try:
        for number in NUMBERS:
            levels._store = _dataset(number)
            serving = levels._serve(tmp_path_factory, False, "limits:\n  groups: 3\n")
            made.append((serving, next(serving)))
        levels._store = real
        yield [server for _, server in made]
    finally:
        levels._store = real
        for serving, _ in made:
            next(serving, None)


def _is(kind, column, condition, value):
    return {"condition": condition, "data": column, "origData": f"{kind}_{column}_main", "type": "num", "value": [str(value)]}


def _table(limit=LIMIT, **extra):
    """The table keeps the one cell where its number is above ``limit``, and else none."""
    return {"id": T, "title": "T", "columns": [{"type": "obs", "key": k, "column": ""} for k in ("grp", "score")],
            "searchBuilderConfig": {"logic": "AND", "criteria": [_is("obs", "grp", "=", CELL), _is("obs", "score", ">", limit)]}, **extra}


PLAIN = _table(searchBuilderConfig={"logic": "AND", "criteria": []})
FACTOR = {"source": {"type": "table", "key": T}}
FOLLOWS = {"tableFilter": T, "removeNonTableEntries": True}
OBS = {"type": "obs", "key": "score", "column": ""}
MEAN = {"type": "var", "key": "mean", "column": ""}
WAYS = {
    "filter": {T: _table(), X: plot(X, **FOLLOWS)},
    "color-limits": {X: plot(X, color=OBS, hideOutliers=True, colorMin=2, colorMax=LIMIT)},
    "grouping": {T: _table(), "cell-grouping-X": {"id": "cell-grouping-X", "title": "X", "partitionings": [FACTOR], "small": {"threshold": 1, "mode": "hide"}}},
    "over-a-limit": {T: _table(columns=[{**OBS, "key": "half"}], searchBuilderConfig={"logic": "AND", "criteria": [_is("obs", "half", ">", LIMIT)]}),
                     "cell-grouping-X": {"id": "cell-grouping-X", "title": "X", "partitionings": [FACTOR, {"source": {"type": "obs", "key": "A"}}]},
                     X: plot(X, color={"type": "cell-group", "key": "cell-grouping-X", "column": ""})},
    "count": {T: _table(), "cell-count-X": {"id": "cell-count-X", "title": "X", "mode": "bar", "x": FACTOR}},
    "genes": {G: {"id": G, "title": "G", "columns": [{"type": "var", "key": "mean", "column": ""}],
                  "searchBuilderConfig": {"logic": "AND", "criteria": [_is("var", "mean", ">", LIMIT)]}},
              "gene-plot-X": {"id": "gene-plot-X", "title": "X", "x": {"type": "var", "key": "mean", "column": ""}, "y": {"type": "var", "key": "mean", "column": ""},
                              "tableFilter": G, "removeNonTableEntries": True}},
    # of a gene table: a search of a cell table looks through the cells' names too, and is refused without Values
    "search": {G: {"id": G, "title": "G", "columns": [MEAN], "searchText": str(NUMBERS[1])},
               "gene-plot-X": {"id": "gene-plot-X", "title": "X", "x": MEAN, "y": MEAN, "tableFilter": G, "removeNonTableEntries": True}},
}


def _heard(value):
    """An answer without its ids and times, by the name of the field."""
    if isinstance(value, dict):
        return {k: _heard(v) for k, v in value.items() if k not in IDS_AND_TIMES}
    return [_heard(v) for v in value] if isinstance(value, list) else value


def _differences(one, other, where=""):
    """Each place where two answers differ, with both values."""
    if isinstance(one, dict) and isinstance(other, dict):
        return [d for k in sorted({*one, *other}) for d in _differences(one.get(k), other.get(k), f"{where}/{k}")]
    if isinstance(one, (list, tuple)) and isinstance(other, (list, tuple)) and len(one) == len(other):
        return [d for i, (a, b) in enumerate(zip(one, other)) for d in _differences(a, b, f"{where}/{i}")]
    return [] if one == other else [f"{where}: {one!r} and {other!r}"]


def _told(server, browser, folder, way, values, opened=False, there=False):  # noqa: F811
    """Everything the agent hears, in order. ``opened``: its panels were added closed, and the user opens them.
    ``there``: the table and the plot are in the user's view already, without the condition."""
    folder.mkdir()
    world, told = levels.World(server, browser, "Reader", folder), []

    def hear(name, **arguments):
        answer = world.agent.tool(name, **arguments)
        told.append((name, _heard(answer.get("structuredContent", answer))))
        return answer.get("structuredContent", answer)

    def view(where):
        """``get_view`` once the page has sent a view whose open panels ``where`` holds for."""
        before = None
        for _ in range(12):
            got = world.tool("get_view")
            if got["view"] and where(set(got["panels"] or {})) and (not there or unfiltered(got["view"]) is before_it) and _heard(got) == before:          # twice the same: the page has come to rest
                break
            before = _heard(got)
            expect_stays(lambda: True, "the page sends its view at its own time and the tool has a call limit", page=page, seconds=5.0)
        else:
            raise AssertionError(f"the page did not send the view: {sorted(got['panels'] or {})}")
        told.append(("get_view", _heard(got)))

    def unfiltered(shown):
        """Whether the table is still without its condition in this view."""
        return not shown["layout"]["panelConfigs"][T].get("searchBuilderConfig", {}).get("criteria_total")

    def propose(panels):
        if not opened:
            panels = {P1: plot(P1, pointSize=3, autoPointSize=False), **panels}
        return hear("propose_view", dataset=world.a, set={"view": view_of(panels)}, mode="add" if opened else "replace",
                    description="look", reason="to look")

    try:
        if values:
            world.user("POST", f"/api/v1/agent/grants/{world.gid}/scope", {"dataset": world.a, "values": True, "version": world.grant()["version"]})
        page = world.page()
        page.set_viewport_size({"width": 1500, "height": 4000})       # a plot below the window is not computed, and would tell nothing
        before_it = True
        view(lambda shown: P1 in shown)
        _set_level(world, page, "add" if opened else "change")
        made = propose(WAYS[way])
        assert "proposal" in made, made
        for _ in range(20):
            got = world.status(made)
            if got["result"] if opened else (got.get("result") or {}).get("panels"):
                break
            expect_stays(lambda: True, "the page opens the set, draws it and reports", page=page, seconds=3.0)
        assert got["applied"] == "unasked" and (opened or got["result"]["panels"]), got
        hear("get_proposal", proposal=made["proposal"])
        hear("wait_for_decision", proposal=made["proposal"])
        if opened:
            page.evaluate("(ids) => ids.forEach((id) => window.PanelManager.reopenClosedPanel(id))", list(WAYS[way]))
        before_it = False
        view(lambda shown: set(WAYS[way]) <= shown)
        if opened or there:
            return told
        second = propose({})           # the panels go again
        expect_stays(lambda: True, "the page looks at the second proposal", page=page, seconds=5.0)
        again = hear("get_proposal", proposal=second["proposal"])
        for _ in range(2 if again["applied"] else 1):          # back to the view before the first
            shown = page.evaluate(STEP)
            page.click("#view-undo")
            page.wait_for_function(f"(was) => ({STEP})() !== was", arg=shown, timeout=30000)
        view(lambda shown: not set(WAYS[way]) & shown)
        return told
    finally:
        world.close()


def _both(servers, browser, tmp_path, monkeypatch, way, **how):  # noqa: F811
    real = levels.connected
    monkeypatch.setattr(levels, "connected", lambda *given: real(*given, see_view=True))
    return [_told(server, browser, tmp_path / str(number), way, **how) for number, server in zip(NUMBERS, servers)]


@pytest.mark.parametrize("way", WAYS)
def test_the_agent_hears_the_same_whatever_the_number_is(servers, browser, tmp_path, monkeypatch, way):  # noqa: F811
    one, other = _both(servers, browser, tmp_path, monkeypatch, way, values=False)
    assert not _differences(one, other), "\n".join(_differences(one, other))


def test_the_agent_hears_the_same_of_its_panel_that_the_user_opened(servers, browser, tmp_path, monkeypatch):  # noqa: F811
    one, other = _both(servers, browser, tmp_path, monkeypatch, "filter", values=False, opened=True)
    assert not _differences(one, other), "\n".join(_differences(one, other))


def test_the_agent_hears_the_same_of_a_condition_it_puts_on_a_table_that_is_there(servers, browser, tmp_path, monkeypatch):  # noqa: F811
    link = levels.link
    monkeypatch.setattr(levels, "link", lambda root, store, panels, **more: link(root, store, {**panels, **WAYS["filter"], T: PLAIN}, **more))
    one, other = _both(servers, browser, tmp_path, monkeypatch, "filter", values=False, there=True)
    assert not _differences(one, other), "\n".join(_differences(one, other))


def test_with_values_the_two_differ(servers, browser, tmp_path, monkeypatch):  # noqa: F811
    one, other = _both(servers, browser, tmp_path, monkeypatch, "filter", values=True)
    assert [name for name, _ in one] == [name for name, _ in other] and _differences(one, other)
