"""Review probes, round 12, area texts and Values at read time (local only). Head ce2b5e71c: told.of_document pairs every panel of a stored set,
put_panel tells before its cuts, renders.withheld decides Values at read time. New inputs. Synthetic data only (the plot-spec fixture store:
cells ``cell_0000``..``cell_8999``). A ``test_defect_*`` asserts the correct behaviour and fails on ce2b5e71c; the others are controls and pass."""
import json

import pytest

from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module
from annzarro.tests.agent.plotspec.test_review_probe_tool9_scope import REAL, _ctx, _quiet, _render, store, world  # noqa: F401  (fixtures)
from annzarro.tests.agent.plotspec.test_review_probe_tool10_scope import _draw
from annzarro.tests.agent.plotspec.test_review_probe_tool11_images import CELL_A, PID_A, PID_B, SUBSET, _read_all, _recipe_png, _revoke_values
from annzarro.tests.agent.plotspec.test_review_probe_tool11_texts import (PLOT, TABLE_TITLE, _doc_with_closed_table, _empty, _stored,
                                                                         _unresolved, _where)

LONG = f"Cells near {REAL} " + "in the tumour margin of sample proj-x " * 8        # 300+ characters, the name early
assert len(LONG) > 300


def _text(value):
    return json.dumps(value, ensure_ascii=False)


# ---- R3: Values on when the drawing was asked, off when it is read ------------------------------------------------------------------------

def _drawn_then_revoked(world, doc, bodies):
    gid = world.agent(values=True)
    made = _render(world, gid, _stored(world, doc))
    assert "id" in made, made
    _draw(world, gid, made["id"], bodies)
    _revoke_values(world, gid)
    return gid, made["id"]


def test_defect_r3_get_render_after_values_go_off_tells_the_page_text_quoting_a_table_title(world):
    """Values on at create: the request has no agent_view, so renders.teller is the identity. Values off at read: renders.withheld is True
    (recipe, subset, document withheld) but the page's words quoting the closed table's title "Cells near cell_0042" reach the agent raw."""
    from annzarro.server.agent import render_tools
    gid, rid = _drawn_then_revoked(world, _doc_with_closed_table(), lambda drawn: {PLOT: _unresolved(TABLE_TITLE)})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    waited = render_tools.wait_for_render(world.app.config, world.user, world.grant(gid), rid, sleep=lambda s: None)
    assert all(r["recipe"] == "none" and "subset" not in r for r in got["results"]), "control: withheld at read time"
    where = _where(got, REAL) + [f"wait_for_render.{k}" for k in _where(waited, REAL)]
    assert REAL not in _text(got) + _text(waited), f"after Values went off the agent is told the raw title in {where}"


def test_defect_r3_get_render_after_values_go_off_names_the_plot_by_its_raw_id_and_title(world):
    """The plot's own id and title hold a cell name. Under the agent_view treatment they would be told as shown; read after Values went off,
    get_render's results[].panel/.title, panels[] and the image URIs, and cancel_render's panels, carry them raw."""
    from annzarro.server.agent import render_tools
    pid = f"cell-plot-at_{REAL}"
    doc = cm.panel_set("p", {pid: {"id": pid, **cm.umap(), "title": f"Around {REAL}"}})
    gid, rid = _drawn_then_revoked(world, doc, lambda drawn: {pid: world.ok(_recipe_png(pid, drawn))})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    cancelled = render_tools.cancel_render(world.app.config, world.user, world.grant(gid), rid)
    assert got["results"][0]["recipe"] == "none", "control: withheld at read time"
    assert REAL not in _text(got) + _text(cancelled), \
        f"get_render names the raw plot in {_where(got, REAL)}; cancel_render in {[k for k, v in cancelled.items() if REAL in _text(v)]}"


def test_defect_r3_an_svg_drawn_with_values_is_read_as_text_after_values_go_off(world):
    """An SVG is drawn only with Values (renders.create / put_panel refuse it without). Read after Values went off, read_resource strips the
    recipe and hands the rest: the SVG's own text (here the title the page drew, holding a cell name) reaches the agent."""
    from annzarro.server.agent import render_tools
    from annzarro.tests.server.test_agent_renders import svg, uri
    pid = f"cell-plot-at_{REAL}"
    doc = cm.panel_set("p", {pid: {"id": pid, **cm.umap(), "title": f"Around {REAL}"}})
    gid = world.agent(values=True)
    made = _render(world, gid, _stored(world, doc), formats=["svg"])
    assert "id" in made, made
    drawn_svg = svg(extra=f"<text x=\"1\" y=\"10\">Around {REAL}</text>")
    _draw(world, gid, made["id"], lambda drawn: {pid: {"ok": True, "state": "ready", "images": {"svg": uri(drawn_svg.encode(), "image/svg+xml")}, "seconds": 1.0}})
    _revoke_values(world, gid)
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    read = []
    assert got["results"], "the drawing is in the answer: the checks below have something to check"
    for r in got["results"]:
        for i in r["images"]:
            try:
                read.append(render_tools.read_resource(world.app.config, world.user, world.grant(gid), i["uri"])[1])
            except Exception as error:       # a refusal is a correct answer
                read.append(repr(error).encode())
    assert not any(i["format"] == "svg" for r in got["results"] for i in r["images"]), "the SVG is left out of images (ruling R3b)"
    for r in got["results"]:      # and a URI of it, written as it was told while Values were on, is refused
        for uri_ in (f"annzarro-render://{made['id']}/{pid}.svg", f"annzarro-render://{made['id']}/p0.svg"):
            try:
                read.append(render_tools.read_resource(world.app.config, world.user, world.grant(gid), uri_)[1])
            except Exception as error:
                assert "not_found" in repr(error) or "No such" in repr(error) or getattr(error, "code", "") == "not_found", repr(error)
    assert not any(REAL.encode() in data for data in read), f"read_resource hands an SVG with its text: {read[0][:200]!r}"


def test_control_r3_values_off_at_create_on_at_read_is_told_raw(world):
    """Values on when it is read is raw, whatever they were when it was asked (round 14; it stayed withheld before)."""
    from annzarro.server.agent import render_tools
    gid = world.agent()
    made = _render(world, gid, _stored(world, _doc_with_closed_table()))
    _draw(world, gid, made["id"], lambda drawn: {PLOT: _unresolved(TABLE_TITLE)})
    assert REAL not in _text(render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])), "control: withheld while Values are off"
    assert world.page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "values": True}).status_code == 200
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert got["results"][0]["recipe"] == "embedded" and REAL in _text(got["results"][0]["notices"])
    _revoke_values(world, gid)
    again = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert again["results"][0]["recipe"] == "none" and REAL not in _text(again)


def test_control_r3_values_on_throughout_tells_the_raw_title(world):
    """With Values on at create and at read the agent may read the names: the page's text is passed as written (no change wanted)."""
    from annzarro.server.agent import render_tools
    gid = world.agent(values=True)
    made = _render(world, gid, _stored(world, _doc_with_closed_table()))
    _draw(world, gid, made["id"], lambda drawn: {PLOT: _unresolved(TABLE_TITLE)})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert REAL in _text(got["results"][0]["notices"])


# ---- R3 on proposals: get_proposal reads no Values at all -------------------------------------------------------------------------------

def _proposal(store, monkeypatch, doc, values, result):
    from annzarro.server.agent import proposal_form as form, proposal_tools, proposals
    store_module.store_set(store, doc)
    ctx = _ctx(store, monkeypatch, values)
    rows = []
    monkeypatch.setattr(proposals, "create", lambda config, row, text, findings: rows.append(row))
    proposal_tools.propose_view(ctx, {"dataset": "plot.zarr", "set": "stored", "mode": "replace", "description": "One.", "reason": "To see."})
    row = rows[0]
    kept = form.own_result(row, form.result_body({"sha256": row["sha256"], "page": "a" * 16, "phase": "accepted", **result}))
    row["results"] = {"accepted": {"at": 1.0, **kept}}
    return ctx, row


def _get_proposal(ctx, row, monkeypatch):
    """proposal_tools.get_proposal -> _told, with its store reads answered from ``row`` and ``ctx.grant``."""
    from types import SimpleNamespace
    from annzarro.server.agent import proposal_tools, proposals, renders
    monkeypatch.setattr(proposal_tools.store, "read", lambda config: {"grants": {ctx.grant["id"]: ctx.grant}, "paused": {}})
    monkeypatch.setattr(proposals, "stop_ended", lambda *a, **k: None)
    monkeypatch.setattr(proposal_tools, "_own", lambda c, pid: row)
    monkeypatch.setattr(proposal_tools, "_need_dataset", lambda c, r: None)
    monkeypatch.setattr(renders, "may_draw", lambda *a, **k: SimpleNamespace(answer="on", code="", why=""))
    return proposal_tools.get_proposal(ctx, {"proposal": row["id"]})


def test_defect_r3_get_proposal_after_values_go_off_tells_the_subset_and_the_raw_title(store, monkeypatch):
    """A stored set proposed with Values on (no agent_view), its filter on two cell names, a closed table titled with a cell name. Values off
    afterwards: get_proposal (detail) tells the subset's cell names and the page's words quoting the title, as it did with Values on."""
    from annzarro.server.agent import datasets
    doc = _doc_with_closed_table()
    doc["view"]["subset"] = SUBSET
    rec = _unresolved(TABLE_TITLE)
    ctx, row = _proposal(store, monkeypatch, doc, True, {"subset": {"requested": SUBSET, "applied": SUBSET, "n": 2, "n_total": 9000},
                                                         "panels": {PLOT: {"state": "nodata", "message": rec["message"], "notices": rec["notices"]}}})
    assert REAL in _text(_get_proposal(ctx, row, monkeypatch)["result"]), "control: with Values on it is told raw"
    monkeypatch.setattr(datasets, "values_allowed", lambda *a, **k: False)       # the user turned Values off
    said = _get_proposal(ctx, row, monkeypatch)
    assert CELL_A not in _text(said) and REAL not in _text(said), \
        f"get_proposal after Values went off: subset {said['result']['subset']}; words {_text(said['result']['panels'])[:300]}"


# ---- R2 on proposals: the page's record is cut (and cleaned) when it arrives, told only when it is read ------------------------------------

@pytest.mark.parametrize("where", ["message_cut_at_300", "gap_reason_cut_at_100"])
def test_defect_get_proposal_tells_a_title_after_the_record_was_cut(store, monkeypatch, where):
    """view_form._Form.sentence cuts message at 300 and a coverage gap's reason at 100 (result_body, at upload); proposal_form._latest_result
    tells at read time over the cut text, so a title straddling the cut is not found and its first part (the cell name) stays."""
    title = LONG if where == "message_cut_at_300" else f"Cells near {REAL} in the tumour margin of sample proj-x and of its nearest neighbours"
    doc = _doc_with_closed_table(table_title=title)
    if where == "message_cut_at_300":
        record = {"state": "nodata", "message": _unresolved(title)["message"]}
    else:
        reason = f"12 are not in {title}"                  # no-group-reasons.js: `${n} are ${P.notInTable(name)}`
        assert len(reason) > 100 > reason.index(REAL) + len(REAL)
        record = {"state": "ready", "coverage": {"shown": 10, "total": 22, "unit": "cells", "gaps": [{"reason": reason, "count": 12}]}}
    ctx, row = _proposal(store, monkeypatch, doc, False, {"subset": None, "panels": {PLOT: record}})
    assert row["withheld"], "control: the withheld form is stored"
    said = _get_proposal(ctx, row, monkeypatch)
    assert REAL not in _text(said), f"get_proposal tells the cell name of a cut title: {_text(said['result']['panels'])[:400]}"


@pytest.mark.parametrize("title", [f"Cells near  {REAL}", f"Cells near\t{REAL}"])
def test_defect_get_proposal_tells_a_title_the_record_cleaned(store, monkeypatch, title):
    """label() (at upload) collapses runs of spaces, turns control characters into spaces and strips the ends; the told key is the whole RAW
    title (shown_titles), which the cleaned text no longer contains."""
    doc = _doc_with_closed_table(table_title=title)
    ctx, row = _proposal(store, monkeypatch, doc, False, {"subset": None, "panels": {PLOT: {"state": "nodata", "notices": _unresolved(title)["notices"]}}})
    said = _get_proposal(ctx, row, monkeypatch)
    assert REAL not in _text(said), f"get_proposal tells {title!r}: {_text(said['result']['panels'])[:300]}"


@pytest.mark.parametrize("title", [f"Cells near  {REAL}", f"Cells near\t{REAL}", f" Cells near {REAL}"])
def test_control_get_render_tells_a_title_with_odd_spaces(world, title):
    """renders.put_panel tells before label(): the same titles are told on the render route."""
    from annzarro.server.agent import render_tools
    gid = world.agent()
    made = _render(world, gid, _stored(world, _doc_with_closed_table(table_title=title)))
    _draw(world, gid, made["id"], lambda drawn: {PLOT: _unresolved(title)})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert REAL not in _text(got), _where(got, REAL)


# ---- MIN_TITLE: a 1..3 character title the page writes unquoted, or inside a longer quote ------------------------------------------------

SHORT = "B7"     # a plate well as a cell name


def _with_short_cell(monkeypatch):
    from annzarro.agent import check
    original = check.DatasetFacts.names
    monkeypatch.setattr(check.DatasetFacts, "names",
                        lambda self, e: (set(original(self, e)) | {SHORT}) if e == "cells" and original(self, e) is not None else original(self, e))


@pytest.mark.parametrize("words", [
    f"12 are not in {SHORT}",                                   # no-group-reasons.js: P.notInTable(name), unquoted
    f"1 group of '{SHORT}, Types' turned off",                  # strip-coverage.js:99 titles joined ', ' then vocabulary offGap '${title}'
    f"'Cells near x' is filtered by '{SHORT} · rank'.",          # table-resolver.js describeScoreWait: scoreLabel = title · method
])
def test_defect_a_short_title_that_is_a_cell_name_written_without_its_own_quotes(world, monkeypatch, words):
    from annzarro.server.agent import render_tools
    _with_short_cell(monkeypatch)
    gid = world.agent()
    made = _render(world, gid, _stored(world, _doc_with_closed_table(table_title=SHORT)))
    assert f"'{SHORT}'" not in _text(made) and f'"{SHORT}"' not in _text(made), "control: the reply withholds the title"
    _draw(world, gid, made["id"], lambda drawn: {PLOT: world.ok(_recipe_png(PLOT, drawn), notices=[{"kind": "k", "text": words}],
                                                                coverage={"shown": 10, "total": 22, "unit": "cells", "gaps": [{"reason": words, "count": 12}]})})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    told = _text(got["results"][0]["notices"]) + _text(got["results"][0]["coverage"])
    assert SHORT not in told, f"the short title stays raw: {told[:300]}"


def test_control_a_short_title_that_is_a_cell_name_quoted_alone_is_told(world, monkeypatch):
    from annzarro.server.agent import render_tools
    _with_short_cell(monkeypatch)
    gid = world.agent()
    made = _render(world, gid, _stored(world, _doc_with_closed_table(table_title=SHORT)))
    _draw(world, gid, made["id"], lambda drawn: {PLOT: _empty(world, SHORT)})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert SHORT not in _text(got["results"][0]["notices"])


# ---- replacer and panel_texts edge cases (controls) ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("title", [f"Cells (near) {REAL} [x]*+? $1 \\d", f"Near {REAL}", f"cell-plot-at_{REAL}"])
def test_control_titles_with_metacharacters_or_equal_to_another_raw_id_are_told(world, title):
    from annzarro.server.agent import render_tools
    pid = f"cell-plot-at_{REAL}"
    doc = _doc_with_closed_table(table_title=title)
    configs = doc["view"]["layout"]["panelConfigs"]
    configs[pid] = {"id": pid, **cm.umap(), "title": "Second"}
    doc["view"]["layout"]["hierarchy"].append({"type": "tile", "id": pid})
    gid = world.agent()
    made = _render(world, gid, _stored(world, doc))
    words = f"'{title}' is closed; {pid} waits. No cells pass '{title}'."
    _draw(world, gid, made["id"], lambda drawn: {PLOT: {"ok": False, "state": "nodata", "message": words, "reason": words,
                                                        "notices": [{"kind": "k", "text": words}]}, pid: _empty(world, title)})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert REAL not in _text(got), _where(got, REAL)


def test_control_the_frame_rewrites_every_kind_of_panel_title(world):
    """_drawn_document: a closed table, a grouping, a signature and a gene set titled with a cell name, in layout.panelConfigs."""
    doc = _doc_with_closed_table()
    configs = doc["view"]["layout"]["panelConfigs"]
    configs["cell-grouping-g"] = {"id": "cell-grouping-g", "version": 1, "title": f"By {REAL}",
                                  "partitionings": [{"source": cm.obs("population")}]}
    configs["gene-signature-s"] = {**cm.signature("gene-signature-s", ["gene_01", "gene_02"]), "title": f"Sig {REAL}"}
    gid = world.agent()
    made = _render(world, gid, _stored(world, doc))
    assert "id" in made, made
    drawn = _draw(world, gid, made["id"], lambda drawn: {PLOT: world.ok(_recipe_png(PLOT, drawn))})
    assert REAL not in _text(drawn), [k for k, v in drawn["view"]["layout"]["panelConfigs"].items() if REAL in _text(v)]
