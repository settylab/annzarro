"""The ``plot_spec`` tool through ``/mcp`` (design-0100-plot-spec.md sections 2 and 11.3, test 5): off means absent, who may call, the refusals as for
``check_panel_set``, the argument ``panel``, the ``work`` budget it shares with ``check_panel_set``, the audit line, and the Values gate of
``numbers``. The function itself is tested in ``tests/agent/plotspec/test_plot_spec.py``. Each test names the one mutation of the handler
(``tools.plot_spec``) or of the module (``plotspec/answer.py``) it must catch."""
import json
import types

import pytest

from annzarro.agent.plotspec import answer as answer_module
from annzarro.agent.describe import label
from annzarro.server.agent import limits, tools
from annzarro.tests.server.admin_helpers import make_app
from annzarro.tests.server.agent_helpers import Page, make_world
from annzarro.tests.server.test_agent_mcp import allowed, call, on_disk, rpc

TWO = {"name": "two", "view": {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-a"}, {"type": "tile", "id": "cell-plot-b"}],
                                                    "controlState": {}, "panelConfigs": {"cell-plot-a": {"id": "cell-plot-a"}, "cell-plot-b": {"id": "cell-plot-b"}}}}}
ASK = {"dataset": "a.zarr", "set": TWO}


@pytest.fixture(autouse=True)
def _fresh():
    limits.reset()
    tools._REFUSED.clear()
    yield
    limits.reset()


@pytest.fixture
def world(request, tmp_path):
    """Owner mode (no sign-in); the tests that depend on who the user is ask for ``login`` as well (a world with login costs threads)."""
    app = make_world(tmp_path, auth=getattr(request, "param", "owner") == "login", agent={"connections": True, "values": True})
    return app, Page(app, "alice"), app.test_client()


@pytest.fixture
def spy(monkeypatch):
    """Every call of the library function the handler makes, with its keyword arguments; the real function answers."""
    class Spy(list):
        pass
    calls, real = Spy(), answer_module.plot_spec

    def wrapped(*args, **kwargs):
        calls.append(kwargs)
        return real(*args, **kwargs)
    monkeypatch.setattr(answer_module, "plot_spec", wrapped)
    return calls


@pytest.fixture
def evaluator(monkeypatch):
    """A stand-in for the numbers evaluator (the seam ``answer._evaluator``): with both gates open it answers ``ok`` and one number on ``view.subset``;
    with a gate shut, as ``plot_spec`` calls it without Values, it answers ``not_allowed`` and no number. Every call's keywords are kept."""
    calls = []

    def evaluate(spec, *a, **k):
        calls.append(k)
        if not (k["values_setting"] and k["grant_tick"]):
            return {**spec, "numbers": {"status": "not_allowed"}}
        subset = {**spec["view"]["subset"], "numbers": {"subset.rank@1": {"taken": {"value": 1, "type": "int", "by": "server"}}}}
        return {**spec, "view": {**spec["view"], "subset": subset}, "numbers": {"status": "ok", "seconds": 0.1}}
    monkeypatch.setattr(answer_module, "_evaluator", lambda *a, **k: types.SimpleNamespace(evaluate=evaluate), raising=False)
    return calls


def tick(page, app, gid, on=True):
    assert page.post(f"grants/{gid}/scope", {"dataset": on_disk(app, "a.zarr"), "values": on}).status_code == 200


# ------------------------------------------------------------------------------------------------ listed, or absent

def test_the_tool_is_listed_after_check_panel_set_with_its_arguments_and_absent_with_agents_off(tmp_path):
    """Mutation: the tool registered before `check_panel_set`, `panel` left out of the schema, or served with `agent.connections` off."""
    on = make_world(tmp_path / "on", auth=False).test_client()
    listed = rpc(on, "tools/list").get_json()["result"]["tools"]
    names = [t["name"] for t in listed]
    assert names.index("plot_spec") == names.index("check_panel_set") + 1
    schema = listed[names.index("plot_spec")]["inputSchema"]
    assert set(schema["properties"]) == {"dataset", "set", "panel", "numbers"} and schema["required"] == ["dataset"]
    assert (schema["properties"]["panel"]["minLength"], schema["properties"]["panel"]["maxLength"]) == (1, 64)
    assert schema["properties"]["numbers"]["type"] == "boolean"
    (tmp_path / "off").mkdir()
    off = make_app(tmp_path / "off", auth=False).test_client()
    for reply in (off.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}),
                  off.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "plot_spec", "arguments": ASK}})):
        assert reply.status_code in (404, 405) and b"plot_spec" not in reply.get_data()


# ------------------------------------------------------------------------------------------------ who may call, and what is refused

def test_it_answers_an_allowed_agent_with_the_specification(world):
    """Mutation: the handler returns something else than the library's answer (`nodes` or `numbers` left out)."""
    app, page, client = world
    token, gid = allowed(page)
    answer, is_error = call(client, token, "plot_spec", ASK)
    assert not is_error, answer
    assert {"spec", "nodes", "graph", "order", "rules", "findings", "numbers", "set", "truncated"} <= set(answer)
    assert answer["spec"] == "annzarro.plot-spec" and answer["truncated"] is False
    assert {n["panel"] for n in answer["nodes"].values()} == {"cell-plot-a", "cell-plot-b"}
    assert answer["set"]["name"] == "two" and "path" not in json.dumps(answer["set"])


@pytest.mark.parametrize("world", ["login", "owner"], indirect=True)
def test_a_call_without_a_token_a_pending_a_paused_grant_and_a_dataset_out_of_scope_are_refused_as_for_check_panel_set(world):
    """Mutation: `_need_allowed` or `_in_scope` left out of the handler."""
    app, page, client = world
    assert call(client, None, "plot_spec", ASK).get_json() == {"error": "unauthorized"}
    pending, _ = page.pair()
    payload, is_error = call(client, pending, "plot_spec", ASK)
    assert is_error and payload["error"] == "not_allowed"
    token, gid = allowed(page)
    assert call(client, token, "plot_spec", {**ASK, "dataset": "b.zarr"})[0]["error"] == "not_in_scope"
    assert call(client, token, "plot_spec", {**ASK, "dataset": "../a.zarr"})[0]["error"] in ("not_in_scope", "bad_arguments")
    answered, is_error = call(client, token, "plot_spec", ASK)
    assert not is_error and answered["nodes"], "the same agent, in scope, is answered with a specification"
    page.post(f"grants/{gid}/pause")
    payload, is_error = call(client, token, "plot_spec", ASK)
    assert is_error and payload["error"] == "paused"
    page.post(f"grants/{gid}/resume")
    assert call(client, token, "plot_spec", ASK)[1] is False


@pytest.mark.parametrize("source", ["https://example.org/set.json", "/etc/passwd", "../x.json", "file:/etc/passwd", "dataset:other"])
def test_a_set_that_is_an_address_or_a_path_is_refused_as_source_refused(world, source):
    """Mutation: `resolve_set` bypassed (an address or a file read)."""
    app, page, client = world
    token, gid = allowed(page)
    payload, is_error = call(client, token, "plot_spec", {"dataset": "a.zarr", "set": source})
    assert is_error and payload["error"] == "source_refused"
    assert call(client, token, "plot_spec", ASK)[0]["nodes"], "a document is specified"


def test_an_unknown_stored_set_is_set_not_found_with_the_data_sets_and_no_path(world, tmp_path):
    """Mutation: `missing_set` not asked (the library is asked to read a set that is not there: `cannot_check`)."""
    app, page, client = world
    token, gid = allowed(page)
    payload, is_error = call(client, token, "plot_spec", {"dataset": "a.zarr", "set": "no such set"})
    assert is_error and payload["error"] == "set_not_found" and payload["sets"] == [] and str(tmp_path) not in json.dumps(payload)
    assert call(client, token, "plot_spec", ASK)[0]["nodes"], "a document is specified"


def test_an_unknown_panel_is_no_such_panel(world):
    """Mutation: `NoSuchPanel` answered as `cannot_check` (it is an InputError: the order of the `except` clauses), or not raised."""
    app, page, client = world
    token, gid = allowed(page)
    payload, is_error = call(client, token, "plot_spec", {**ASK, "panel": "cell-plot-zzz"})
    assert is_error and payload["error"] == "no_such_panel" and "cell-plot-zzz" not in payload.get("message", "")
    assert call(client, token, "plot_spec", {**ASK, "panel": "cell-plot-a"})[1] is False


@pytest.mark.parametrize("bad", ["", "x" * 65, 5, True, ["cell-plot-a"]])
def test_a_bad_panel_is_bad_arguments_and_the_library_is_not_asked(world, spy, bad):
    """Mutation: the `panel` bounds missing from the shape gate (the handler is reached with an empty or a long id)."""
    app, page, client = world
    token, gid = allowed(page)
    payload, is_error = call(client, token, "plot_spec", {**ASK, "panel": bad})
    assert is_error and payload["error"] == "bad_arguments"
    assert spy == [], "no handler call"
    assert call(client, token, "plot_spec", {**ASK, "panel": "x" * 64})[0].get("error") == "no_such_panel", "64 characters pass the gate"
    assert len(spy) == 1


@pytest.mark.parametrize("args", [{"dataset": 7}, {"dataset": ""}, {"dataset": "a.zarr", "numbers": "yes"}, {"dataset": "a.zarr", "format": "python"},
                                  {"dataset": "a.zarr", "bogus": 1}])
def test_other_bad_arguments_never_reach_the_library(world, spy, args):
    """Mutation: unknown keys or a non-boolean `numbers` let through."""
    app, page, client = world
    token, gid = allowed(page)
    payload, is_error = call(client, token, "plot_spec", args)
    assert is_error and payload["error"] == "bad_arguments" and spy == []
    answered, is_error = call(client, token, "plot_spec", ASK)
    assert not is_error and answered["nodes"] and len(spy) == 1


# ------------------------------------------------------------------------------------------------ the budget

def test_it_spends_the_work_budget_with_check_panel_set(tmp_path, monkeypatch):
    """Mutation: the tool's budget `read` (60 a minute) or its own, not `work`: the thirteenth call of the two would pass."""
    app = make_world(tmp_path, workers=4, threads=4)
    page, client = Page(app), app.test_client()
    token, gid = allowed(page)
    now = [limits.clock()]
    monkeypatch.setattr(limits, "clock", lambda: now[0])
    assert limits.BUDGETS["work"].per_minute == 12 and "plot_spec" in limits.BUDGETS["work"].tools
    first = call(client, token, "plot_spec", ASK)
    assert first[1] is False and first[0]["nodes"], "the first of the twelve is answered with a specification"
    for n in range(11):
        got = call(client, token, "plot_spec" if n % 2 else "check_panel_set", ASK if n % 2 else {"dataset": "a.zarr", "set": TWO})
        assert isinstance(got, tuple) and got[0].get("error") != "rate_limited", n
    refused = call(client, token, "plot_spec", ASK)
    assert not isinstance(refused, tuple) and refused.status_code == 429
    body = refused.get_json()["result"]["structuredContent"]
    assert body["error"] == "rate_limited" and body["budget"] == "work"
    assert call(client, token, "check_panel_set", {"dataset": "a.zarr", "set": TWO}).status_code == 429, "the other tool of `work` is refused too"
    assert call(client, token, "whoami")[1] is False, "a read is not"
    now[0] += 61
    assert call(client, token, "plot_spec", ASK)[1] is False, "a minute later it works"


# ------------------------------------------------------------------------------------------------ the audit line

def test_the_audit_line_says_what_was_specified_and_whether_numbers_were_given(world, evaluator):
    """Mutation: another wording, the dataset missing, or 'with their numbers' said when none were given (or not when they were)."""
    app, page, client = world
    token, gid = allowed(page, name="Claude Code")
    entry = label(on_disk(app, "a.zarr"), 100)

    def texts():
        return [r["text"] for r in page.get("activity").get_json()["records"]]
    assert call(client, token, "plot_spec", {**ASK, "numbers": False})[0]["numbers"]["status"] == "off"
    assert any("Claude Code" in t and f"specified the plots of a panel set of {entry}" in t and "with their numbers" not in t for t in texts())
    tick(page, app, gid)
    answer, _ = call(client, token, "plot_spec", ASK)
    assert answer["numbers"]["status"] == "ok", answer["numbers"]
    assert any(f"specified the plots of a panel set of {entry} with their numbers" in t for t in texts()), texts()[:3]
    rows = [json.loads(line) for line in open(__import__("os").path.join(__import__("annzarro.server.admin", fromlist=["x"]).state_dir(app.config), "audit.jsonl"), encoding="utf-8")]
    mine = [r for r in rows if r["action"] == "agent.tool" and "specified the plots" in json.dumps(r)]
    assert len(mine) == 2 and all(r["via"] == f"agent:{gid}" for r in mine)
    assert "MARKER" not in json.dumps(rows)


# ------------------------------------------------------------------------------------------------ Values

@pytest.mark.parametrize("world", ["login", "owner"], indirect=True)
def test_without_the_values_tick_numbers_are_not_allowed_whatever_the_agent_asks(world, spy, evaluator):
    """Mutation: `values=` not passed (library default True), or computed from the setting alone (without the grant's tick)."""
    app, page, client = world
    token, gid = allowed(page)
    answer, is_error = call(client, token, "plot_spec", {**ASK, "numbers": True})
    assert not is_error and answer["numbers"]["status"] == "not_allowed"
    assert spy[-1].get("values") is False and [(c["values_setting"], c["grant_tick"]) for c in evaluator] == [(False, False)], "asked with both gates shut"
    assert call(client, token, "plot_spec", ASK)[0]["numbers"]["status"] == "not_allowed", "`numbers` defaults to true"
    assert call(client, token, "plot_spec", {**ASK, "numbers": False})[0]["numbers"]["status"] == "off"
    assert len(evaluator) == 2, "`numbers: false` does not ask"
    assert spy[-1].get("numbers") is False


def test_with_the_tick_and_the_setting_numbers_are_unavailable_where_the_build_has_no_evaluator(world, spy, monkeypatch):
    """Mutation: `values` taken from the wrong dataset name, the setting ignored, or `numbers: false` not passed on."""
    monkeypatch.setattr(answer_module, "_evaluator", lambda *a, **k: None)
    app, page, client = world
    token, gid = allowed(page)
    tick(page, app, gid)
    answer, _ = call(client, token, "plot_spec", ASK)
    assert spy[-1].get("values") is True and spy[-1].get("numbers") is True
    assert answer["numbers"]["status"] == "unavailable" and answer["nodes"]
    assert call(client, token, "plot_spec", {**ASK, "numbers": False})[0]["numbers"]["status"] == "off"
    tick(page, app, gid, on=False)
    assert call(client, token, "plot_spec", ASK)[0]["numbers"]["status"] == "not_allowed", "the tick taken away is taken at the next call"


def test_the_setting_off_means_not_allowed_even_with_the_tick(tmp_path):
    """Mutation: the handler reads the grant's tick and not `agent.values`."""
    app = make_world(tmp_path, auth=False, agent={"connections": True, "values": True})
    page, client = Page(app), app.test_client()
    token, gid = allowed(page)
    tick(page, app, gid)
    app.config["agent"] = {"connections": True, "values": False}          # the operator turns the setting off after the user's tick
    assert call(client, token, "plot_spec", ASK)[0]["numbers"]["status"] == "not_allowed"


def test_two_views_of_one_set_by_panel(world):
    """Mutation: `panel` not passed on to the library (both calls answer the whole set)."""
    app, page, client = world
    token, gid = allowed(page)
    whole = call(client, token, "plot_spec", ASK)[0]
    part = call(client, token, "plot_spec", {**ASK, "panel": "cell-plot-a"})[0]
    assert {n["panel"] for n in whole["nodes"].values()} == {"cell-plot-a", "cell-plot-b"}
    assert {n["panel"] for n in part["nodes"].values()} == {"cell-plot-a"} and set(part["nodes"]) < set(whole["nodes"])
    assert call(client, token, "plot_spec", ASK)[0] == whole, "the whole set is the same after a panel was asked for"


# ------------------------------------------------------------------------------------------------ the join with the numbers (lane 10)

def test_the_holder_of_a_tool_call_is_its_grant_and_a_busy_grant_does_not_busy_another(world, spy):
    """Mutation: no `holder` passed (all grants share one, so one grant's run makes every other grant `busy`), or the holder not the grant's id."""
    from annzarro.agent.plotspec import evaluate as evaluate_module
    app, page, client = world
    token, gid = allowed(page)
    other, other_gid = allowed(page, name="Another agent")
    tick(page, app, gid)
    tick(page, app, other_gid)
    evaluate_module._RUNNING[gid] = True
    try:
        busy, is_error = call(client, token, "plot_spec", ASK)
        free, _ = call(client, other, "plot_spec", ASK)
    finally:
        evaluate_module._RUNNING.pop(gid, None)
    assert not is_error and busy["numbers"]["status"] == "busy" and busy["numbers"]["retry_after_s"] > 0 and busy["nodes"], "the rules come back with `busy`"
    assert free["numbers"]["status"] in ("ok", "partial"), free["numbers"]
    assert [c.get("holder") for c in spy] == [gid, other_gid]
    assert call(client, token, "plot_spec", ASK)[0]["numbers"]["status"] in ("ok", "partial"), "the holder is free again once the run ended"


def test_a_busy_answer_spends_its_work_unit(tmp_path, monkeypatch):
    """Mutation: the busy answer not counted (design 11.3: it spends its unit): the thirteenth call of the minute would pass."""
    from annzarro.agent.plotspec import evaluate as evaluate_module
    app = make_world(tmp_path, workers=4, threads=4, agent={"connections": True, "values": True})
    page, client = Page(app), app.test_client()
    token, gid = allowed(page)
    tick(page, app, gid)
    now = [limits.clock()]
    monkeypatch.setattr(limits, "clock", lambda: now[0])
    evaluate_module._RUNNING[gid] = True
    try:
        assert call(client, token, "plot_spec", ASK)[0]["numbers"]["status"] == "busy"
    finally:
        evaluate_module._RUNNING.pop(gid, None)
    for n in range(11):
        got = call(client, token, "check_panel_set", {"dataset": "a.zarr", "set": TWO})
        assert isinstance(got, tuple) and got[0].get("error") != "rate_limited", f"call {n + 2} of the minute"
    refused = call(client, token, "plot_spec", ASK)
    assert not isinstance(refused, tuple) and refused.status_code == 429, "the busy answer was the first of the twelve"


# ------------------------------------------------------------------------------------------------ the site's lines

def test_the_tool_passes_the_sites_lines_to_the_library(world, spy):
    """Mutation: `site=` dropped from the library call, or `site_lines` fed something other than the server's config."""
    app, page, client = world
    app.config["ui_large_plot_points"], app.config["ui_subset_threshold"] = 123, 45
    token, gid = allowed(page)
    assert not call(client, token, "plot_spec", {**ASK, "numbers": False})[1]
    site = spy[-1].get("site")
    assert site is not None and (site["large_plot_points"], site["subset_threshold"]) == (123, 45), site


def test_the_servers_large_plot_line_reaches_the_findings_of_the_tool(tmp_path):
    """Mutation: `site=` dropped from the tool's call: the findings then speak of the built-in line (1,000,000 points), so a small store
    draws no large-plot warning. The server's `ui.defaults.large_plot_points` (flattened to `ui_large_plot_points`) is 1 here."""
    app = make_world(tmp_path, auth=False, agent={"connections": True, "values": True}, ui_large_plot_points=1)
    page, client = Page(app), app.test_client()
    token, gid = allowed(page)
    answer, is_error = call(client, token, "plot_spec", {**ASK, "numbers": False})
    assert not is_error, answer
    assert "large_plot_mode" in [f.get("code") for f in answer["findings"]], answer["findings"]
