"""Review probes, round 8 (local only): the scope of the redaction (ruling J4b-r2 (a)) and the text typed to find cells ((b)), with what the
redaction then does to the answer's structure. Synthetic data only; each test fails on its defect assertion."""
import copy
import json
import logging
from types import SimpleNamespace

import pytest

import annzarro
from annzarro.agent.check import check_panel_set
from annzarro.agent.plotspec.answer import NoSuchPanel, plot_spec
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module

REAL = "cell_0042"                                   # a name of the test store
NOT_A_CELL = "cell_9999x"


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.WARNING)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("probe8a") / "plot.zarr")


def _doc(**more):
    return cm.panel_set("p", {"cell-plot-1": {"id": "cell-plot-1", **cm.umap(), **more}})


def _ctx(store, monkeypatch):
    """A tool context for an allowed grant on ``store`` without Values; the grant and scope plumbing is patched out, the tool body runs as is."""
    from annzarro.server.agent import datasets, proposal_tools, proposals, tools
    monkeypatch.setattr(tools, "_need_allowed", lambda ctx: None)

    def in_scope(ctx, args):
        ctx.dataset = "plot.zarr"
        return store
    monkeypatch.setattr(tools, "_in_scope", in_scope)
    monkeypatch.setattr(datasets, "values_allowed", lambda *a, **k: False)
    monkeypatch.setattr(proposal_tools, "_record", lambda *a, **k: None)
    monkeypatch.setattr(proposals, "create", lambda *a, **k: None)
    return SimpleNamespace(config={}, user_name=None, user="u", address=None, user_paused=False, dataset=None, gone=None,
                           grant={"id": "g1", "name": "agent", "status": "allowed", "paused": False, "account": None, "see_view": False,
                                  "scopes": {}, "datasets": ["plot.zarr"]})


# ---- (a) scope ----------------------------------------------------------------------------------------------------------------------

def test_propose_view_of_a_stored_set_does_not_return_its_cell_names_without_values(store, monkeypatch):
    """propose_view loads a STORED set by name (``_set_document``) and checks the loaded dict, so the check sees a caller's document
    (stored=False): its findings, returned to the agent, hold the stored text unredacted. check_panel_set of the same set redacts it."""
    from annzarro.server.agent import proposal_tools, tools
    ref = store_module.store_set(store, _doc(title=[REAL]))            # a wrong-typed title: the check echoes it as a finding's value
    control = json.dumps(check_panel_set(store, ref, values=False).as_dict())
    assert REAL not in control and "<cell name>" in control, "control: the check of the stored set redacts the name"
    ctx = _ctx(store, monkeypatch)
    args = {"dataset": "plot.zarr", "set": ref[len("dataset:"):], "mode": "replace", "description": "Two plots.", "reason": "To compare."}
    try:
        answer = proposal_tools.propose_view(ctx, args)
        findings = answer["findings"]
    except tools.ToolError as error:
        findings = error.data.get("findings")
    assert findings, "the proposal's check said something about the stored set"
    assert REAL not in json.dumps(findings), "propose_view returns a stored set's cell name to an agent without Values"


def test_a_set_name_is_shown_whole_by_the_listing_and_by_the_check(store, monkeypatch):
    """Ruling (round 9): a set's name is the user's handle, which the agent needs to call the set, so it is shown whole in the listing AND in
    the check (``set.name``), never redacted; a cell name inside the stored document's own values still is. (Replaces
    test_the_listing_and_the_check_do_not_disagree_on_which_part_of_a_set_name_is_a_cell, which accepted either way.)"""
    from annzarro.server.agent import tools
    name = f"Plots of {REAL} and {NOT_A_CELL}"
    doc = _doc(title=[REAL])
    doc["name"] = name
    ref = store_module.store_set(store, doc, name=name)
    listed = [s["name"] for s in tools.list_panel_sets(_ctx(store, monkeypatch), {"dataset": "plot.zarr"})["sets"]]
    checked = check_panel_set(store, ref, values=False).as_dict()
    assert name in listed, listed
    assert checked["set"]["name"] == name, checked["set"]
    assert REAL not in json.dumps(checked["findings"]) and "<cell name>" in json.dumps(checked["findings"]), "the document's own values stay redacted"


def test_a_panel_argument_does_not_confirm_a_redacted_cell_name_of_a_stored_set(store):
    """``plot_spec(panel=)`` matches the agent's guess against the RAW panel ids, after the answer showed the id redacted: a right guess
    narrows, a wrong one is no_such_panel. That recovers the redacted text (a cell name) of a stored set."""
    ref = store_module.store_set(store, cm.panel_set("p", {f"cell-plot-{REAL}": {"id": f"cell-plot-{REAL}", **cm.umap()}}))
    shown = json.dumps(plot_spec(store, ref, values=False))
    assert REAL not in shown and "cell-plot-<cell name>" in shown, "control: the id is shown redacted"
    outcomes = []
    for guess in (f"cell-plot-{REAL}", "cell-plot-cell_0043x"):
        try:
            plot_spec(store, ref, values=False, panel=guess)
            outcomes.append("found")
        except NoSuchPanel:
            outcomes.append("no_such_panel")
    assert outcomes[0] == outcomes[1], f"right and wrong guesses of the redacted id differ: {outcomes}"


# ---- (b) typed-to-find and the structure it may rewrite ------------------------------------------------------------------------

def _with_search(text):
    doc = copy.deepcopy(cm.linked_panels()["document"])
    doc["view"]["layout"]["panelConfigs"]["cell-table-a"]["searchText"] = text
    return doc


def test_a_search_text_like_the_format_version_does_not_rewrite_the_answers_version(store):
    """A user who searched a table for ``1.0`` (a number column, a version): the whole-string table entry rewrites the answer's own
    ``version`` (ruling (c): the answer's structure is never rewritten)."""
    answer = plot_spec(store, store_module.store_set(store, _with_search("1.0")), values=False)
    assert answer["version"] == "1.0", f"version is {answer['version']!r}"


def test_a_search_text_like_the_program_version_does_not_rewrite_the_answers_annzarro(store):
    answer = plot_spec(store, store_module.store_set(store, _with_search(annzarro.__version__)), values=False)
    assert answer["annzarro"] == annzarro.__version__, f"annzarro is {answer['annzarro']!r}"


def test_a_search_text_inside_the_documents_hash_does_not_corrupt_document_sha256(store):
    """A 4-character searchText that occurs in the document's own SHA-256 is substring-redacted out of it; ``export`` then writes the hash as
    ``unknown`` (export.py ``_HASH``). The candidate is found offline from the same digest the builder uses."""
    from annzarro.agent.plotspec.build import _sha
    from annzarro.headless.sources import resolve_panel_set
    ref = store_module.store_set(store, _with_search("zzzz"))
    stored = resolve_panel_set(ref, store).document
    hit = None
    for i in range(16 ** 4):
        guess = f"{i:04x}"
        if not any(c.isalpha() for c in guess):
            continue                                                    # a word with a letter: a plausible search, and not a protected number
        trial = copy.deepcopy(stored)
        trial["view"]["layout"]["panelConfigs"]["cell-table-a"]["searchText"] = guess
        if guess in (_sha(trial) or ""):
            hit = guess
            break
    assert hit is not None
    answer = plot_spec(store, store_module.store_set(store, _with_search(hit)), values=False)
    assert answer["document_sha256"] == _sha(resolve_panel_set(ref, store).document), (
        f"searchText {hit!r} rewrote the hash to {answer['document_sha256']!r}")


def test_two_panels_whose_ids_hold_typed_text_stay_two_panels(store):
    """Two tables searched for ``alpha`` and ``bravo``, ids ``cell-table-alpha`` and ``cell-table-bravo``: the element keys are told apart
    (``#2``) but every element's ``panel`` says the same ``cell-table-<cell name>``, so the answer names one panel where there are two."""
    def table(i, s):
        return {"id": i, "columns": [{"type": "obs", "key": "population"}], "searchText": s}
    doc = cm.panel_set("p", {"cell-table-alpha": table("cell-table-alpha", "alpha"), "cell-table-bravo": table("cell-table-bravo", "bravo"),
                             "cell-plot-c": {"id": "cell-plot-c", **cm.umap(), "tableFilter": "cell-table-alpha"},
                             "cell-plot-d": {"id": "cell-plot-d", **cm.umap(), "tableFilter": "cell-table-bravo"}})
    answer = plot_spec(store, store_module.store_set(store, doc), values=False)
    panels = {n.get("panel") for n in answer["nodes"].values()}
    assert len(panels) == 4, f"four panels, the answer names {sorted(map(str, panels))}"


# ---- round 9: the render reply of a stored set ----------------------------------------------------------------------------------------

def _render_reply(store, monkeypatch, document, values):
    from annzarro.server.agent import activity, datasets, render_tools, renders, told, tools
    monkeypatch.setattr(datasets, "in_grant", lambda *a: store)
    monkeypatch.setattr(datasets, "resolve", lambda *a: store)
    monkeypatch.setattr(datasets, "values_allowed", lambda *a, **k: values)
    monkeypatch.setattr(render_tools, "resolve_set", tools.resolve_set)
    monkeypatch.setattr(activity, "record", lambda *a, **k: None)

    def create(config, user, grant, *, document, shown=None, stored=False, **k):
        plots, as_told = renders.split_shown(renders.plots_of(document, shown))      # the real create keeps the ids and titles as shown
        return {"withheld": as_told and {"panels": as_told}, "stored": stored, "id": "r1", "grant": "g1", "agent": "agent", "dataset": "plot.zarr", "status": "queued", "why": "", "reason": "", "purpose": "figure",
                "panels": plots, "results": {}, "consent": True, "claim": None, "current": None, "created_ts": 0, "formats": ["png"],
                "user": "u", "sha256": "0" * 64}
    monkeypatch.setattr(renders, "create", create)
    monkeypatch.setattr(renders, "page_open", lambda *a: True)
    monkeypatch.setattr(told.store, "read", lambda config: {"grants": {"g1": grant}})
    grant = {"id": "g1", "name": "agent", "datasets": ["plot.zarr"]}
    return render_tools.render({}, "u", None, grant, {"dataset": "plot.zarr", "set": document})


def test_the_render_reply_of_a_stored_set_does_not_return_its_cell_names_without_values(store, monkeypatch):
    """``renders.shown`` writes the panels (id, title) of the stored document unredacted: a set's own plot id or title can be a cell name."""
    doc = cm.panel_set("p", {f"cell-plot-{REAL}": {"id": f"cell-plot-{REAL}", **cm.umap(), "title": REAL}})
    ref = store_module.store_set(store, doc)
    named = _render_reply(store, monkeypatch, ref[len("dataset:"):], values=True)
    assert REAL in json.dumps(named), "control: with Values the reply names the panel"
    hidden = _render_reply(store, monkeypatch, ref[len("dataset:"):], values=False)
    assert REAL not in json.dumps(hidden), hidden
    own = _render_reply(store, monkeypatch, doc, values=False)
    assert REAL in json.dumps(own), "control: a document the caller wrote is returned as written"
