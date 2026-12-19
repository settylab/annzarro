"""Review probes, round 11, area texts (local only): the page's own words (message, reason, notices, coverage, status_why, proposal results)
as an agent is told them for a STORED set without Values, after round 11's ``server/agent/told.py`` (each raw id and title of the request's
plots replaced by its shown form). New inputs, not those of ``test_told_text.py``. Synthetic data only. A ``test_defect_*`` asserts the
correct behaviour and fails on 4578ddc24; the others are controls and pass."""
import json

import pytest

from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module
from annzarro.tests.agent.plotspec.test_review_probe_tool9_scope import REAL, _ctx, _quiet, _render, store, world  # noqa: F401  (fixtures)
from annzarro.tests.agent.plotspec.test_review_probe_tool10_scope import _draw

PLOT = "cell-plot-a"
TABLE = "cell-table-near"
TABLE_TITLE = f"Cells near {REAL}"


def _doc_with_closed_table(table_id=TABLE, table_title=TABLE_TITLE, plot_title="UMAP"):
    """One plot filtered by a Cell Table that is CLOSED in the set (in ``panelConfigs`` without a tile: deeplink.js panelSetToView puts it in
    ``closedPanels``). The table's title (or, untitled, its id) holds a cell name; the plot's id and title hold none."""
    table = {"id": table_id, "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
             "searchBuilderConfig": cm.rows_where("population", "group_a")}
    if table_title is not None:
        table["title"] = table_title
    configs = {PLOT: {"id": PLOT, **cm.umap(), "title": plot_title, "tableFilter": table_id}, table_id: table}
    return {"name": "p", "view": {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": PLOT}], "controlState": {}, "panelConfigs": configs}}}


def _stored(world, doc):
    return store_module.store_set(world.path, doc)[len("dataset:"):]


def _unresolved(name):
    """What plot-make.js updateTableEntities writes for a closed table's filter with no rows yet (table-resolver.js describeUnresolved, default
    case; ``name`` = ``tablePanel.getTitle() || settings.tableFilter``): the notice over the plot (headless.js placeholderOf -> message/reason,
    state nodata) and the strip tag (headless-inspect.js noticesOf -> notices)."""
    text = f"'{name}' is closed, so its filter is not applied yet. Open it to apply the filter."
    return {"ok": False, "state": "nodata", "message": f"Filter not applied yet {text}", "reason": f"Filter not applied yet {text}",
            "notices": [{"kind": "table-unresolved", "level": "warning", "text": text, "origin": "tag"}]}


def _empty(world, name):
    """A plot drawn whose table filter passes no cell (plot-make.js emptyFilterText, the ``table-empty`` tag): ok, with the notice."""
    from annzarro.tests.server.test_agent_renders import png
    return world.ok(png(), notices=[{"kind": "table-empty", "level": "warning", "text": f"No cells pass '{name}'.", "origin": "tag"}])


def _where(got, needle):
    out = []
    for r in got.get("results") or []:
        out += [f"results.{k}" for k, v in r.items() if needle in json.dumps(v, ensure_ascii=False)]
    out += [k for k, v in got.items() if k != "results" and needle in json.dumps(v, ensure_ascii=False)]
    return sorted(set(out))


# ---- 1. a page text naming ANOTHER panel of the set (the table a plot filters by) ------------------------------------------------------

def test_control_the_agent_is_not_told_the_closed_tables_title(world):
    """The agent's own view of the set withholds the table's title (it holds a cell name): plot_spec and the render reply."""
    from annzarro.agent.plotspec.answer import plot_spec
    name = _stored(world, _doc_with_closed_table())
    reply = _render(world, world.agent(), name)
    assert "id" in reply, reply
    assert REAL not in json.dumps(reply, ensure_ascii=False), reply
    assert REAL not in json.dumps(plot_spec(world.path, "dataset:" + name, values=False), ensure_ascii=False)
    assert [p["id"] for p in reply["panels"]] == [PLOT], f"the request holds the plot only (the table is no plot): {reply['panels']}"


@pytest.mark.parametrize("outcome", ["unresolved", "empty"])
def test_defect_get_render_tells_the_title_of_the_table_a_plot_filters_by(world, outcome):
    """told.of_panels pairs only ``req["panels"]`` (the requested PLOTS); a page text quoting the title of the set's table is passed raw."""
    from annzarro.server.agent import render_tools
    gid = world.agent()
    rid = _render(world, gid, _stored(world, _doc_with_closed_table()))["id"]
    _draw(world, gid, rid, lambda drawn: {PLOT: _unresolved(TABLE_TITLE) if outcome == "unresolved" else _empty(world, TABLE_TITLE)})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    waited = render_tools.wait_for_render(world.app.config, world.user, world.grant(gid), rid, sleep=lambda s: None)
    where = _where(got, REAL) + [f"wait_for_render.{k}" for k in _where(waited, REAL)]
    assert REAL not in json.dumps(got, ensure_ascii=False) + json.dumps(waited, ensure_ascii=False), \
        f"get_render tells the closed table's title {TABLE_TITLE!r} in {where}"


def test_defect_get_render_tells_the_id_of_an_untitled_table_a_plot_filters_by(world):
    """Untitled, the page names the table by its id (plot-make.js ``tableName = getTitle() || settings.tableFilter``)."""
    from annzarro.server.agent import render_tools
    tid = f"cell-table-at_{REAL}"
    gid = world.agent()
    made = _render(world, gid, _stored(world, _doc_with_closed_table(table_id=tid, table_title=None)))
    assert REAL not in json.dumps(made, ensure_ascii=False), "control: the reply is redacted"
    _draw(world, gid, made["id"], lambda drawn: {PLOT: _unresolved(tid)})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert REAL not in json.dumps(got, ensure_ascii=False), f"get_render tells the table id {tid!r} in {_where(got, REAL)}"


# ---- 2. the server cuts the page's text BEFORE it is told: a raw id cut in the middle is not found ---------------------------------------

def test_defect_a_notice_cut_at_100_characters_keeps_the_cell_name_of_the_raw_plot_id(world):
    """renders._walk cuts every notice/coverage string at 100 characters when it is stored; told runs at get_render over the cut text, so a
    raw id that straddles the cut is no longer whole and is not replaced: the cell name in its first part stays."""
    from annzarro.server.agent import render_tools
    pid = f"cell-plot-at_{REAL}_and_the_cells_of_its_neighbourhood"
    doc = cm.panel_set("p", {pid: {"id": pid, **cm.umap(), "title": "UMAP"}})
    gid = world.agent()
    made = _render(world, gid, _stored(world, doc))
    assert REAL not in json.dumps(made, ensure_ascii=False), "control: the reply is redacted"
    text = f"Some cells are not drawn because their values are missing on panel {pid} (see its strip)."
    assert text.index(REAL) + len(REAL) < 99 < text.index(pid) + len(pid), "the raw id straddles the cut and the name is before it"
    _draw(world, gid, made["id"], lambda drawn: {pid: {"ok": False, "state": "error", "notices": [{"kind": "k", "text": text}],
                                                       "coverage": {"headline": text, "lines": [text]}}})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert REAL not in json.dumps(got, ensure_ascii=False), f"a cut text keeps the cell name: {_where(got, REAL)}"


def test_control_an_uncut_page_text_is_told(world):
    from annzarro.server.agent import render_tools
    pid = f"cell-plot-at_{REAL}"
    doc = cm.panel_set("p", {pid: {"id": pid, **cm.umap(), "title": "UMAP"}})
    gid = world.agent()
    made = _render(world, gid, _stored(world, doc))
    _draw(world, gid, made["id"], lambda drawn: {pid: {"ok": False, "state": "error", "reason": f"Panel {pid} is not a closed panel.",
                                                       "notices": [{"kind": "k", "text": f"{pid} is empty"}]}})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert REAL not in json.dumps(got, ensure_ascii=False), _where(got, REAL)


# ---- 3. proposals: the page applies the RAW set, its words name raw titles; the row keeps the titles cut at 100 -----------------------------

def _proposal_told(store, monkeypatch, doc, records):
    from annzarro.server.agent import proposal_form as form, proposal_tools, proposals
    store_module.store_set(store, doc)
    ctx = _ctx(store, monkeypatch, False)
    rows = []
    monkeypatch.setattr(proposals, "create", lambda config, row, text, findings: rows.append(row))
    proposal_tools.propose_view(ctx, {"dataset": "plot.zarr", "set": "stored", "mode": "replace", "description": "One.", "reason": "To see."})
    row = rows[0]
    kept = form.own_result(row, form.result_body({"sha256": row["sha256"], "page": "a" * 16, "phase": "accepted", "subset": None, "panels": records}))
    row["results"] = {"accepted": {"at": 1.0, **kept}}
    return row, form.public(row, "agent", now=2.0, detail=True)


def test_control_get_proposal_tells_a_short_table_title_quoted_by_the_plot(store, monkeypatch):
    doc = _doc_with_closed_table()
    _, said = _proposal_told(store, monkeypatch, doc, {PLOT: {"state": "nodata", **{k: v for k, v in _unresolved(TABLE_TITLE).items() if k in ("message", "notices")}}})
    assert REAL not in json.dumps(said["result"], ensure_ascii=False), said["result"]


def test_defect_get_proposal_tells_a_table_title_longer_than_100_characters(store, monkeypatch):
    """proposal_form.panels_of keeps ``label(title, 100)``, so ``agent_view.titles`` holds the CUT title ("...…"); the page quotes the whole
    title, which never contains the cut form: the replacer finds nothing."""
    long_title = f"Cells near {REAL} " + "in the tumour margin of sample proj-x " * 3
    assert len(long_title) > 100 and long_title.index(REAL) < 90
    doc = _doc_with_closed_table(table_title=long_title)
    rec = _unresolved(long_title)
    row, said = _proposal_told(store, monkeypatch, doc, {PLOT: {"state": "nodata", "message": rec["message"][:280], "notices": rec["notices"]}})
    assert REAL in json.dumps(row["results"], ensure_ascii=False), "control: the stored record holds the raw title"
    assert REAL not in json.dumps(said["result"], ensure_ascii=False), f"get_proposal tells the cell name: {json.dumps(said['result'])[:600]}"


# ---- 4. told.replacer edge cases (pure) --------------------------------------------------------------------------------------------------

def test_replacer_chained_forms_never_leave_or_bring_back_a_raw():
    from annzarro.server.agent import told
    say = told.teller({"cell-plot-at_cell_0042": "cell-plot-at_<cell name>",     # raw B is a substring of raw A
                       "cell_0042": "<cell name>",
                       "name": "<free text 3>",                                     # raw C inside told A' (chained)
                       "cell-plot-b": "cell-plot-b"})                              # shown == raw: a no-op
    got = told.record({"lines": ["cell-plot-at_cell_0042 and cell_0042", "cell-plot-b"], "shown": 3, "total": None, "complete": True,
                       "cell-plot-at_cell_0042": "x"}, say)
    flat = json.dumps(got)
    assert "cell_0042" not in flat, got
    assert got["lines"][0] == "cell-plot-at_<cell name> and <cell name>", "what is told is not told again"
    assert got["shown"] == 3 and got["total"] is None and got["complete"] is True


def test_replacer_a_title_shorter_than_four_characters_is_replaced_only_where_the_page_quotes_it():
    """Round 12 (the ruling on MIN_TITLE, tables paired): a title of 1..3 characters that IS a cell name (whole-string redacted by plot_spec) is
    not replaced as a word of its own (it would rewrite ordinary words), but IS replaced where the page quotes it ('A1': the page's own templates
    quote a table's title). Changed from "stays raw everywhere", which left the table's cell name in "No cells pass 'A1'."."""
    from annzarro.server.agent import told
    say = told.teller({"A1": "<cell name>"})
    assert say("No cells pass 'A1'.") == "No cells pass '<cell name>'."
    assert say("A1 is a word of its own, and so is the A1b of it") == "A1 is a word of its own, and so is the A1b of it"


def test_replacer_same_raw_title_two_told_forms_uses_one():
    """The form ``ids`` gives for a string wins over the one the redaction makes of it."""
    from annzarro.server.agent import told
    say = told.teller(told.make({"title": "Around cell_0042"}, lambda s: s.replace("cell_0042", "<cell name>"), {"Around cell_0042": "<free text 1>"})["pairs"])
    assert "cell_0042" not in say("x Around cell_0042 y")


def test_replacer_ids_differing_only_in_case_are_two():
    from annzarro.server.agent import told
    say = told.teller({"cell-plot-Cell_0042": "cell-plot-<cell name>", "cell-plot-cell_0042": "cell-plot-<cell name>~2"})
    assert say("cell-plot-Cell_0042 / cell-plot-cell_0042") == "cell-plot-<cell name> / cell-plot-<cell name>~2"


# ---- 5. one form of a panel id across routes (minor 8, new inputs) ----------------------------------------------------------------------

@pytest.fixture
def type_word_names(monkeypatch):
    """A dataset with cells named ``ell-p`` and ``t-umap`` besides its own (names that sit across the type word of ``cell-plot-a``)."""
    from annzarro.agent import check
    original = check.DatasetFacts.names

    def names(self, entity):
        got = original(self, entity)
        return (set(got) | {"ell-p", "t-umap"}) if entity == "cells" and got is not None else got
    monkeypatch.setattr(check.DatasetFacts, "names", names)


def _forms(world, pid):
    from annzarro.agent.plotspec.answer import plot_spec
    doc = cm.panel_set("p", {pid: {"id": pid, **cm.umap(), "title": "UMAP"}})
    name = _stored(world, doc)
    spec = plot_spec(world.path, "dataset:" + name, values=False)
    reply = _render(world, world.agent(), name)
    told = [p["id"] for p in reply.get("panels", [])]
    nodes = sorted({n for n in json.dumps(spec, ensure_ascii=False).split('"') if n.startswith("c") and ("plot" in n or "<cell name>" in n) and len(n) < 40})
    return pid in json.dumps(spec, ensure_ascii=False), pid in told, f"{pid}: plot_spec strings {nodes[:8]}; render tells {told}"


def test_defect_plot_spec_and_the_render_reply_write_one_form_of_a_panel_id(world, type_word_names):
    """check.shown_panel (minor 8) puts the type word back for nodes and findings (a cell ``ell-p`` inside ``cell-plot-a``: the node is
    ``cell-plot-a``); renders.plots_of writes ``shown(tile)`` as it is (``c<cell name>lot-a``). Two forms of one id side by side show which
    characters are a cell's name."""
    in_spec, in_render, msg = _forms(world, "cell-plot-a")
    assert in_spec == in_render, msg


def test_control_a_name_that_takes_the_ids_end_reads_alike_in_both(world, type_word_names):
    in_spec, in_render, msg = _forms(world, "cell-plot-umap")
    assert in_spec == in_render, msg


@pytest.fixture
def plot_a_name(monkeypatch):
    from annzarro.agent import check
    original = check.DatasetFacts.names

    def names(self, entity):
        got = original(self, entity)
        return (set(got) | {"plot-a"}) if entity == "cells" and got is not None else got
    monkeypatch.setattr(check.DatasetFacts, "names", names)


def _node_and_finding_forms(world, pid):
    from annzarro.agent.check import check_panel_set
    from annzarro.agent.plotspec.answer import plot_spec
    doc = cm.panel_set("p", {pid: {"id": pid, **cm.umap(), "title": "UMAP"}})          # no equalAspect: the note equal_aspect_unset names the panel
    ref = store_module.store_set(world.path, doc)
    spec = plot_spec(world.path, ref, values=False)
    checked = check_panel_set(world.path, ref, values=False).as_dict()
    nodes = sorted({n for n in json.dumps(spec, ensure_ascii=False).split('"') if n.endswith("#x")})
    found = sorted({f.get("panel") for f in spec.get("findings", []) + checked.get("findings", []) if f.get("panel")})
    paths = sorted({f.get("path") for f in spec.get("findings", []) + checked.get("findings", []) if f.get("panel")})
    return nodes, found, paths


def test_defect_on_the_real_route_a_finding_writes_a_panel_id_as_a_node_does(world, type_word_names):
    """Minor 8, new input (a cell named ``ell-p`` inside the type word of ``cell-plot-a``), REAL route (check_panel_set / plot_spec of a stored set,
    not ``check._SHOWN`` set by hand as test_tool11_one_panel_form.py does): the node is ``cell-plot-a#x`` while the finding's ``panel`` and ``path``
    say ``c<cell name>lot-a``."""
    nodes, found, paths = _node_and_finding_forms(world, "cell-plot-a")
    assert found, "precondition: a finding names the panel"
    heads = {n[:-2] for n in nodes}
    assert set(found) <= heads, f"nodes {nodes}; finding panels {found}; paths {paths}"


def test_control_a_name_at_the_ids_end_one_form_in_nodes_and_findings(world, plot_a_name):
    nodes, found, paths = _node_and_finding_forms(world, "cell-plot-a")
    assert found and set(found) <= {n[:-2] for n in nodes}, f"nodes {nodes}; finding panels {found}; paths {paths}"


# ---- 6. fallback strictness with the round 11 told paths ---------------------------------------------------------------------------------

def _texts_doc():
    pid = f"cell-plot-{REAL}"
    other = "cell_0043"
    doc = cm.panel_set("p", {pid: {"id": pid, **cm.umap(), "title": f"Around {REAL} in the tumour margin"},
                             "cell-plot-b": {"id": "cell-plot-b", **cm.umap(), "title": f"{other} neighbourhood (sample proj-x)"}},
                       subset={"where": [{"col": "_index", "op": "in", "values": [REAL, other]}]})
    return doc, pid, other


def _page_words(pid, doc):
    titles = [c["title"] for c in doc["view"]["layout"]["panelConfigs"].values()]
    text = f"Panel {pid} has no plot ({titles[0]}; {titles[1]})"
    return {"ok": False, "state": "error", "message": text, "reason": text, "notices": [{"kind": "k", "text": f"{pid} / {titles[1]}"}],
            "coverage": {"headline": f"{pid} shows 3", "lines": [titles[0], titles[1]]}}


def _routes_with_words(world, doc, pid):
    from annzarro.server.agent import render_tools
    name = _stored(world, doc)
    gid = world.agent()
    made = _render(world, gid, name)
    _draw(world, gid, made["id"], lambda drawn: {p: _page_words(pid, doc) for p in (pid, "cell-plot-b")})
    cfg, grant = world.app.config, world.grant(gid)
    return {"get_render_words": json.dumps(render_tools.get_render(cfg, world.user, grant, made["id"]), ensure_ascii=False),
            "wait_for_render_words": json.dumps(render_tools.wait_for_render(cfg, world.user, grant, made["id"], sleep=lambda s: None), ensure_ascii=False)}


def _proposal_words(store, monkeypatch, doc, pid):
    _, said = _proposal_told(store, monkeypatch, doc, {pid: {"state": "error", **{k: v for k, v in _page_words(pid, doc).items() if k in ("message", "notices", "coverage")}}})
    return {"get_proposal_words": json.dumps(said, ensure_ascii=False)}


def _hidden_shown(doc, names_mode, fallback, extra):
    from annzarro.tests.agent.plotspec.test_review_probe_tool10_cost import _leaves
    leaves = {s for s in _leaves(doc, set()) if len(s) >= 6} | set(extra)
    worse = {}
    for route, text in fallback.items():
        hidden = {s for s in leaves if s not in names_mode[route]}
        shown = sorted(s for s in hidden if s in text)
        if shown:
            worse[route] = shown
    return worse


def test_fallback_is_at_least_as_strict_as_the_names_mode_on_the_told_render_texts(world, monkeypatch):
    from annzarro.agent import names_cache
    from annzarro.tests.agent.plotspec.test_review_probe_tool10_cost import _guard_cells
    doc, pid, other = _texts_doc()
    names_cache.clear()
    names_mode = _routes_with_words(world, doc, pid)
    _guard_cells(monkeypatch)
    fallback = _routes_with_words(world, doc, pid)
    assert REAL not in names_mode["get_render_words"], "control: the names mode tells the words"
    worse = _hidden_shown(doc, names_mode, fallback, [REAL, other])
    leaked = {r: [s for s in (REAL, other) if s in t] for r, t in fallback.items()}
    assert not worse and not any(leaked.values()), f"the fallback shows what the names mode withholds: {worse}; cell names {leaked}"


def test_fallback_is_at_least_as_strict_as_the_names_mode_on_get_proposal_with_detail(store, monkeypatch):
    from annzarro.agent import names_cache
    from annzarro.tests.agent.plotspec.test_review_probe_tool10_cost import _guard_cells
    doc, pid, other = _texts_doc()
    names_cache.clear()
    names_mode = _proposal_words(store, monkeypatch, doc, pid)
    _guard_cells(monkeypatch)
    fallback = _proposal_words(store, monkeypatch, doc, pid)
    worse = _hidden_shown(doc, names_mode, fallback, [REAL, other])
    leaked = {r: [s for s in (REAL, other) if s in t] for r, t in fallback.items()}
    assert not worse and not any(leaked.values()), f"the fallback shows what the names mode withholds: {worse}; cell names {leaked}"


def test_fallback_findings_and_plot_spec_are_at_least_as_strict(world, monkeypatch):
    """A finding (a wrong-typed value) on a plot whose id holds a cell name: check and plot_spec in both modes."""
    from annzarro.agent import names_cache
    from annzarro.agent.check import check_panel_set
    from annzarro.agent.plotspec.answer import plot_spec
    from annzarro.tests.agent.plotspec.test_review_probe_tool10_cost import _guard_cells
    pid = f"cell-plot-at_{REAL}"
    doc = cm.panel_set("p", {pid: {"id": pid, **cm.umap(), "title": f"Around {REAL}", "colorMin": f"{REAL} wrong"}})
    ref = store_module.store_set(world.path, doc)

    def routes():
        return {"check": json.dumps(check_panel_set(world.path, ref, values=False).as_dict(), ensure_ascii=False),
                "plot_spec": json.dumps(plot_spec(world.path, ref, values=False), ensure_ascii=False)}
    names_cache.clear()
    names_mode = routes()
    _guard_cells(monkeypatch)
    fallback = routes()
    assert "free_text_withheld" in fallback["check"], "precondition: the fallback ran"
    worse = _hidden_shown(doc, names_mode, fallback, [REAL])
    assert not worse and REAL not in fallback["check"] + fallback["plot_spec"], f"fallback worse: {worse}"
