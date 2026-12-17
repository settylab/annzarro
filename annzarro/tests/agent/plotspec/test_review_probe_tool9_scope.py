"""Review probes, round 9 (local only): every route by which a STORED set's text reaches an agent without Values (ruling J4b-r2 (a), J4b-r3),
driven through the real drawing lane (``renders.create``, the page's claim, upload and done, ``get_render``/``wait_for_render``/``cancel_render``)
on the plot-spec fixture store. Synthetic data only; each test fails on its defect assertion."""
import json
import logging
import shutil
from datetime import datetime, timezone

import pytest

from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module

REAL = "cell_0042"                                   # a name of the test store
NOT_A_CELL = "cell_0043x"


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.WARNING)
    yield
    logging.disable(previous)


def _named_doc(name="p"):
    """A stored set whose one plot's id and title hold a cell name of the dataset (a user who named a plot after the cell it shows)."""
    pid = f"cell-plot-{REAL}"
    return cm.panel_set(name, {pid: {"id": pid, **cm.umap(), "title": f"Around {REAL}"}}), pid


@pytest.fixture
def world(tmp_path, monkeypatch):
    """The agent app of the server tests, with ``a.zarr`` replaced by the plot-spec fixture store (cell names ``cell_0000``..``cell_8999``)."""
    from annzarro.server.agent import grants, render_tools, renders, tools
    from annzarro.tests.server.agent_helpers import Page, make_world
    from annzarro.tests.server.test_agent_renders import Env
    app = make_world(tmp_path, auth=False)
    path = tmp_path / "data" / "a.zarr"
    shutil.rmtree(path)
    store_module.make_store(path)
    e = Env(app, Page(app))
    e.path = str(path)
    monkeypatch.setattr(renders, "clock", lambda: e.now)
    monkeypatch.setattr(grants, "clock", lambda: e.now)
    monkeypatch.setattr(render_tools, "resolve_set", tools.resolve_set)
    with app.app_context():
        yield e


def _render(e, gid, set_name, **more):
    from annzarro.server.agent import render_tools
    return render_tools.render(e.app.config, e.user, None, e.grant(gid), {"dataset": "a.zarr", "set": set_name, "reason": "To look.", **more})


def _drawn(e, set_name, pid, subset=None):
    """A drawing of the stored set, asked by an agent without Values, consented, claimed, uploaded and done: ``(gid, rid)``."""
    from annzarro.tests.server.test_agent_renders import CLAIM, png
    gid = e.agent()
    made = _render(e, gid, set_name)
    rid = made["id"]
    assert e.page.post(f"renders/{rid}/consent").status_code == 200
    _, token = e.claim(rid)
    body = e.ok(png(), **({"subset": subset} if subset is not None else {}))
    assert e.put(rid, token, pid, body).status_code == 200
    assert e.page.post(f"renders/{rid}/done", {}, headers={CLAIM: token}).status_code == 200
    return gid, rid


# ---- control: the render reply itself is redacted (round 8 blocking fix) ---------------------------------------------------------------

def test_control_the_render_reply_of_a_stored_set_is_redacted(world):
    doc, _ = _named_doc()
    ref = store_module.store_set(world.path, doc)
    reply = _render(world, world.agent(), ref[len("dataset:"):])
    assert REAL not in json.dumps(reply), reply


# ---- polling: get_render, wait_for_render, cancel_render --------------------------------------------------------------------------------

def test_get_render_while_queued_does_not_return_a_stored_sets_cell_name(world):
    from annzarro.server.agent import render_tools
    doc, _ = _named_doc()
    ref = store_module.store_set(world.path, doc)
    gid = world.agent()
    rid = _render(world, gid, ref[len("dataset:"):])["id"]
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    assert REAL not in json.dumps(got), f"get_render (queued) shows a cell name: {json.dumps(got['panels'])}"


def test_get_render_when_done_does_not_return_a_stored_sets_cell_name(world):
    from annzarro.server.agent import render_tools
    doc, pid = _named_doc()
    ref = store_module.store_set(world.path, doc)
    gid, rid = _drawn(world, ref[len("dataset:"):], pid)
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    assert got["status"] == "done", got["status"]
    where = sorted({k for r in got["results"] for k, v in r.items() if REAL in json.dumps(v)} | ({"panels"} if REAL in json.dumps(got["panels"]) else set()))
    assert REAL not in json.dumps(got), f"get_render (done) shows a cell name in {where}"


def test_get_render_when_done_does_not_return_the_stored_document(world):
    """``render_linkage.of_panel(req, panel, document)`` puts the WHOLE stored document into each result (``panel_set.document``)."""
    from annzarro.server.agent import render_tools
    doc, pid = _named_doc()
    ref = store_module.store_set(world.path, doc)
    gid, rid = _drawn(world, ref[len("dataset:"):], pid)
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    held = got["results"][0]["panel_set"].get("document")
    assert held is None or REAL not in json.dumps(held), "get_render returns the stored document itself, cell names and all"


def test_wait_for_render_does_not_return_a_stored_sets_cell_name(world):
    from annzarro.server.agent import render_tools
    doc, pid = _named_doc()
    ref = store_module.store_set(world.path, doc)
    gid, rid = _drawn(world, ref[len("dataset:"):], pid)
    got = render_tools.wait_for_render(world.app.config, world.user, world.grant(gid), rid, sleep=lambda s: None)
    assert REAL not in json.dumps(got), "wait_for_render shows a cell name"


def test_cancel_render_does_not_return_a_stored_sets_cell_name(world):
    from annzarro.server.agent import render_tools
    doc, _ = _named_doc()
    ref = store_module.store_set(world.path, doc)
    gid = world.agent()
    rid = _render(world, gid, ref[len("dataset:"):])["id"]
    got = render_tools.cancel_render(world.app.config, world.user, world.grant(gid), rid)
    assert REAL not in json.dumps(got), f"cancel_render shows a cell name: {json.dumps(got['panels'])}"


def test_get_render_does_not_return_the_stored_sets_subset_values(world):
    """The page reports the subset the set asked for (a ``where`` on the cell names): typed-to-find text (J4b-r2 (b)) comes back raw."""
    from annzarro.server.agent import render_tools
    pid2 = "cell-plot-b"
    doc = cm.panel_set("p", {pid2: {"id": pid2, **cm.umap()}}, subset={"where": [{"col": "_index", "op": "in", "values": [REAL]}]})
    ref = store_module.store_set(world.path, doc)
    asked = {"where": [{"col": "_index", "op": "in", "values": [REAL]}]}
    gid, rid = _drawn(world, ref[len("dataset:"):], pid2, subset={"requested": asked, "applied": asked})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    assert REAL not in json.dumps(got), f"get_render shows the set's subset values: {json.dumps(got['results'][0].get('subset'))}"


# ---- oracles: what the agent types is matched against raw text -----------------------------------------------------------------------

def test_render_panels_does_not_tell_a_right_guess_of_a_redacted_id_from_a_wrong_one(world):
    from annzarro.server.agent import render_tools
    doc, pid = _named_doc()
    doc["view"]["layout"]["hierarchy"].append({"type": "tile", "id": "cell-plot-b"})
    doc["view"]["layout"]["panelConfigs"]["cell-plot-b"] = {"id": "cell-plot-b", **cm.umap()}
    ref = store_module.store_set(world.path, doc)
    outcomes = []
    for guess in (f"cell-plot-{NOT_A_CELL}", pid):
        try:
            _render(world, world.agent(), ref[len("dataset:"):], panels=[guess])
            outcomes.append("queued")
        except render_tools.ToolRefusal as refused:
            outcomes.append(refused.code)
    assert outcomes[0] == outcomes[1], f"right and wrong guesses of the redacted id differ: wrong={outcomes[0]} right={outcomes[1]}"


@pytest.mark.parametrize("guess", [REAL, NOT_A_CELL])
def test_the_agents_own_reason_comes_back_as_written(world, guess):
    """``reason`` is text the agent wrote (J4b-r2 (a): not redacted). Rewriting it only when the stored set holds the name answers "does the
    stored set name this cell" (a membership oracle) and rewrites the answer's own field (c)."""
    doc, _ = _named_doc()
    ref = store_module.store_set(world.path, doc)
    reason = f"To compare {guess} with its neighbours."
    reply = _render(world, world.agent(), ref[len("dataset:"):], reason=reason)
    assert reply["reason"] == reason and reply["why"] == reason, f"reason given {reason!r}, returned {reply['reason']!r}"


# ---- structure of the render reply (J4b-r2 (c)) ---------------------------------------------------------------------------------------

@pytest.fixture
def integer_names(monkeypatch):
    """A dataset whose cells are named by numbers (AnnData's default index: ``"0"`` .. ``"N"``): ``2026`` is one of them."""
    from annzarro.agent import check
    original = check.DatasetFacts.names

    def names(self, entity):
        got = original(self, entity)
        return (set(got) | {"2026", "1217"}) if entity == "cells" and got is not None else got
    monkeypatch.setattr(check.DatasetFacts, "names", names)


def test_an_integer_cell_name_does_not_rewrite_the_render_replys_created_time(world, integer_names):
    from annzarro.server.agent import grants
    pid = "cell-plot-a"
    doc = cm.panel_set("p", {pid: {"id": pid, **cm.umap(), "title": "Cell 2026 and its neighbours"}})
    ref = store_module.store_set(world.path, doc)
    world.now = datetime(2026, 12, 17, 9, 30, tzinfo=timezone.utc).timestamp()       # before the grant is made: it must not have lapsed
    gid = world.agent()
    reply = _render(world, gid, ref[len("dataset:"):])
    assert "2026" not in json.dumps(reply["panels"]), "control: the title's cell name is redacted"
    assert reply["created"] == grants.iso(world.now), f"created is {reply['created']!r}"


def test_an_integer_cell_name_does_not_rewrite_the_render_replys_id(world, integer_names, monkeypatch):
    from annzarro.server.agent import render_tools, renders
    pid = "cell-plot-a"
    doc = cm.panel_set("p", {pid: {"id": pid, **cm.umap(), "title": "Cell 2026 and its neighbours"}})
    ref = store_module.store_set(world.path, doc)
    gid = world.agent()
    monkeypatch.setattr(renders.secrets, "token_hex", lambda n=None: "a1b22026c3d4e5f6")       # a request id like any other: 16 hex digits
    reply = _render(world, gid, ref[len("dataset:"):])
    assert reply["id"] == "a1b22026c3d4e5f6", f"id is {reply['id']!r}"
    render_tools.get_render(world.app.config, world.user, world.grant(gid), reply["id"])           # the agent can poll it


# ---- propose_view and the proposal read back ------------------------------------------------------------------------------------------

def _ctx(store, monkeypatch, values=False):
    from types import SimpleNamespace
    from annzarro.server.agent import datasets, proposal_tools, proposals, tools
    monkeypatch.setattr(tools, "_need_allowed", lambda ctx: None)

    def in_scope(ctx, args):
        ctx.dataset = "plot.zarr"
        return store
    monkeypatch.setattr(tools, "_in_scope", in_scope)
    monkeypatch.setattr(datasets, "values_allowed", lambda *a, **k: values)
    monkeypatch.setattr(proposal_tools, "_record", lambda *a, **k: None)
    monkeypatch.setattr(proposals, "create", lambda *a, **k: None)
    return SimpleNamespace(config={}, user_name=None, user="u", address=None, user_paused=False, dataset=None, gone=None,
                           grant={"id": "g1", "name": "agent", "status": "allowed", "paused": False, "account": None, "see_view": False,
                                  "scopes": {}, "datasets": ["plot.zarr"]})


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("probe9a") / "plot.zarr")


def _propose(store, monkeypatch, set_value, values=False):
    from annzarro.server.agent import proposal_tools, tools
    args = {"dataset": "plot.zarr", "mode": "replace", "description": "Two plots.", "reason": "To compare."}
    if set_value is not None:
        args["set"] = set_value
    try:
        return proposal_tools.propose_view(_ctx(store, monkeypatch, values), args)
    except tools.ToolError as error:
        return {"error": error.code, **(error.data or {})}


def _finding_doc():
    pid = f"cell-plot-{REAL}"
    return cm.panel_set("p", {pid: {"id": pid, **cm.umap(), "title": [REAL]}})       # a wrong-typed title: a finding echoes it


def test_propose_view_needs_a_set_so_the_default_set_is_no_route(store, monkeypatch):
    """propose_view requires ``set`` (``form.propose_args``): the default set cannot be proposed by leaving it out."""
    store_module.store_set(store, _finding_doc())
    assert _propose(store, monkeypatch, None) == {"error": "bad_arguments"}


@pytest.mark.parametrize("spelled", ["stored", "  stored  "])
def test_propose_view_of_a_bare_stored_name_does_not_return_its_cell_names(store, monkeypatch, spelled):
    store_module.store_set(store, _finding_doc())
    answer = _propose(store, monkeypatch, spelled)
    assert answer.get("findings"), answer
    assert REAL not in json.dumps(answer), "propose_view (stored name) shows a cell name"


def test_control_propose_view_with_values_shows_the_name(store, monkeypatch):
    store_module.store_set(store, _finding_doc())
    answer = _propose(store, monkeypatch, "stored", values=True)
    assert REAL in json.dumps(answer.get("findings")), answer


def test_control_propose_view_of_the_callers_own_dict_is_not_redacted(store, monkeypatch):
    answer = _propose(store, monkeypatch, _finding_doc())
    assert REAL in json.dumps(answer.get("findings")), "a document the caller wrote comes back as written (no membership oracle)"


def test_get_proposal_does_not_return_a_stored_sets_panel_ids(store):
    """The page's result of an accepted proposal is keyed by the proposal's panel ids, raw; ``public(record, "agent")`` passes it on."""
    from annzarro.headless.sources import resolve_panel_set
    from annzarro.server.agent import proposal_form as form
    doc, pid = _named_doc()
    stored = resolve_panel_set(store_module.store_set(store, doc), store).document
    prepared = form.prepare(stored, "Two plots.")
    record, _ = form.row(pid="p1", user="u", grant="g1", agent="agent", dataset="plot.zarr", mode="replace", description="Two plots.",
                         reason="r", document=prepared, findings=[], now=0.0)
    kept = form.own_result(record, {"panels": {pid: {"state": "ready"}}, "subset": None})
    record["results"] = {"applied": {"at": 1.0, **kept}}
    told = form.public(record, "agent", now=2.0, detail=False)
    assert REAL not in json.dumps(told), f"get_proposal shows a cell name: {json.dumps(told['result'])}"


# ---- J4b-r3: a set's name is shown whole everywhere ------------------------------------------------------------------------------------

def test_a_set_name_holding_a_cell_name_is_shown_whole_by_plot_spec_and_set_not_found(store, monkeypatch):
    from annzarro.agent.check import check_panel_set
    from annzarro.agent.plotspec.answer import plot_spec
    name = f"Plots of {REAL}"
    doc, _ = _named_doc(name)
    ref = store_module.store_set(store, doc, name=name)
    checked = check_panel_set(store, ref, values=False).as_dict()
    spec = plot_spec(store, ref, values=False)
    assert checked["set"]["name"] == name, checked["set"]
    assert spec["set"]["name"] == name and spec["set"] == checked["set"], (spec["set"], checked["set"])
    missing = _propose(store, monkeypatch, "no such set")
    assert missing.get("error") == "set_not_found" and name in missing["sets"], missing
