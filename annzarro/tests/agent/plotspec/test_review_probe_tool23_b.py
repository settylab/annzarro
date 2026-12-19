"""Review probes (tool23 B) for the join of lane 11 (``plotspec/answer.py``) and lane 10 (``plotspec/evaluate.py``) at aa01fbef8.

Each probe FAILS on the defect it names and passes once it is fixed. Copy into ``annzarro/tests/agent/plotspec/``.
"""
import copy
import logging

import pytest

from annzarro.agent import facts
from annzarro.agent.plotspec import answer as answer_module
from annzarro.agent.plotspec.answer import plot_spec
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module

FILTER = f"table.filter@{facts.rule('table.filter')['version']}"


@pytest.fixture(autouse=True)
def _quiet_readers():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("probe_tool23_b") / "plot.zarr")


# ------------------------------------------------------------------------------------------------ J3: narrowing changes a number

def _table_followed_by_a_plot(criterion):
    return case_module.case("probe_title", {
        "cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
                         "searchBuilderConfig": {"logic": "AND", "criteria": [criterion]}},
        "cell-plot-c": {"id": "cell-plot-c", **case_module.umap(color={"type": "obs", "key": "measure"}), "tableFilter": "cell-table-a"}},
        [])["document"]


@pytest.mark.parametrize("criterion", [
    {"condition": "=", "data": "population", "type": "string", "value": ["group_b"]},                                   # no origData
    {"condition": "=", "data": "population", "origData": "obs_population_stale", "type": "string", "value": ["group_b"]},   # stale origData
], ids=["no_origdata", "stale_origdata"])
def test_probe_j3_a_criterion_matched_by_its_title_keeps_its_column_when_a_panel_is_asked(store, criterion):
    """Defect: ``build._condition_edges`` links a filter only to the column its ``origData`` names, but the reference filter
    (``reference/rows.py`` ``_Criterion``) also finds the column by its title (``data``). ``_narrow`` keeps ancestors in the graph, so
    narrowing to the plot drops ``cell-table-a#column:population``; ``table_filter`` then sees no column and passes every cell.
    Whole answer: passing 3,000. Panel answer: passing 9,000."""
    document = _table_followed_by_a_plot(criterion)
    whole = plot_spec(store, document)
    part = plot_spec(store, document, panel="cell-plot-c")
    assert whole["numbers"]["status"] == "ok" and part["numbers"]["status"] == "ok"
    rows = "cell-plot-c#rows"
    assert whole["nodes"][rows]["numbers"][FILTER]["passing"]["value"] == 3000, "precondition: the whole answer filters"
    assert part["nodes"][rows]["numbers"] == whole["nodes"][rows]["numbers"], (
        part["nodes"][rows]["numbers"][FILTER]["passing"], whole["nodes"][rows]["numbers"][FILTER]["passing"])


# ------------------------------------------------------------------------------------------------ J4: not_allowed says why on every output

def test_probe_j4_a_not_allowed_answer_says_why_on_every_declared_output(store):
    """Defect (contract, design 2 "every number is null" + 11.4 ``why: not_allowed``): ``_numbers`` short-circuits before the evaluator,
    so a grant without Values gets no ``numbers`` on any node, where the evaluator's own gate writes ``{"value": null, "why": "not_allowed"}``
    on each declared output. The two paths give two shapes for one status."""
    registry = facts.rules()
    answer = plot_spec(store, case_module.CASES[0]["document"], values=False)
    assert answer["numbers"]["status"] == "not_allowed"
    missing = []
    for node_id, node in answer["nodes"].items():
        for step in node.get("steps") or []:
            outputs = (registry.get(step["rule"].partition("@")[0]) or {}).get("outputs") or {}
            if not outputs or node.get("status", "ok") != "ok":
                continue
            made = ((node.get("numbers") or {}).get(step["rule"]) or {})
            missing += [(node_id, step["rule"], o) for o in outputs if (made.get(o) or {}).get("why") != "not_allowed"]
    assert not missing, missing[:5]


# ------------------------------------------------------------------------------------------------ J6: the server's subset lines

def test_probe_j6_a_site_that_moves_the_subset_threshold_gets_that_subset_in_the_answer(tmp_path):
    """Defect: ``answer.py`` builds with no ``site`` and hands the evaluator ``check.site_defaults()``, which reads only the packaged
    ``base.yaml``. The page subsets with ``core.subset.auto_spec(n_obs, app.config)`` (``ui_subset_*`` of the served config). A server with
    ``ui.defaults.subset_threshold: 100`` opens the 200-cell store on a 50-cell subset; ``plot_spec`` says ``view.subset.n`` null and
    computes every number on all 200 cells."""
    from annzarro.core import subset as core_subset
    from annzarro.server.agent import limits, tools
    from annzarro.tests.server.agent_helpers import Page, make_world
    from annzarro.tests.server.test_agent_mcp import allowed, call
    from annzarro.tests.server.test_agent_plot_spec import ASK, tick
    limits.reset()
    tools._REFUSED.clear()
    try:
        app = make_world(tmp_path, auth=False, agent={"connections": True, "values": True},
                         ui_subset_threshold=100, ui_subset_size=50, ui_subset_seed=7)
        assert app.config.get("ui_subset_threshold") == 100, "precondition: the served config holds the site's threshold"
        page_spec = core_subset.auto_spec(200, app.config)
        assert page_spec is not None and page_spec.n == 50, "precondition: the page opens this store on a 50-cell subset"
        page, client = Page(app), app.test_client()
        token, gid = allowed(page)
        tick(page, app, gid)
        answer, is_error = call(client, token, "plot_spec", ASK)
        assert not is_error and answer["numbers"]["status"] in ("ok", "partial"), answer.get("numbers")
        subset = answer["view"]["subset"]
        assert (subset["n"], subset["seed"]) == (page_spec.n, page_spec.seed), subset
    finally:
        limits.reset()


# ------------------------------------------------------------------------------------------------ CLI help

def test_probe_the_spec_help_does_not_say_the_numbers_are_unavailable():
    """Defect: ``panel_sets_command.SPEC_HELP`` (lines 115-116) still says "This version computes none: `numbers.status` says
    `unavailable`", while ``panel-sets spec`` now prints ``ok`` numbers (test_plot_spec_cli.py was changed to expect ``ok``)."""
    from annzarro import panel_sets_command
    assert "computes\nnone" not in panel_sets_command.SPEC_HELP and "says `unavailable`" not in panel_sets_command.SPEC_HELP
