"""Review probes, round 10, area scope (local only): the routes round 10 gave ``agent_view`` (handles ``p0``.., shown ids and titles) for a
STORED set drawn or proposed without Values (ruling J4b-r2, J4b-r3, J4b-r4). New inputs, not those of ``test_render_routes_shown.py``.
Synthetic data only. A ``test_defect_*`` asserts the correct behaviour and fails on 52d43c29c; the others are controls and pass."""
import json
import struct
import zlib

import pytest

from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module
from annzarro.tests.agent.plotspec.test_review_probe_tool9_scope import _ctx, _quiet, _render, store, world  # noqa: F401  (fixtures)

CELL_A, CELL_B = "cell_7310", "cell_2718"            # names of the plot-spec test store (cell_0000..cell_8999)
PID_A, PID_B = f"cell-plot-at_{CELL_A}", f"cell-plot-at_{CELL_B}"


def _doc(subset=None):
    """A stored set with two plots whose ids and titles hold a cell name each; their shown ids read alike."""
    return cm.panel_set("story", {PID_A: {"id": PID_A, **cm.umap(), "title": f"Neighbours of {CELL_A}"},
                                  PID_B: {"id": PID_B, **cm.umap(), "title": f"Neighbours of {CELL_B}"}}, subset=subset)


def _stored(world, doc):
    return store_module.store_set(world.path, doc)[len("dataset:"):]


def _png_with_recipe(recipe):
    """A PNG as plot-export.js embedRecipe writes it: a ``tEXt`` chunk ``annzarro-recipe`` holding the recipe's JSON."""
    from annzarro.tests.server.test_agent_renders import png
    base = png()
    body = b"annzarro-recipe\0" + json.dumps(recipe, sort_keys=True).encode("ascii")
    chunk = struct.pack(">I", len(body)) + b"tEXt" + body + struct.pack(">I", zlib.crc32(b"tEXt" + body) & 0xFFFFFFFF)
    return base[:33] + chunk + base[33:]


def _page_recipe(panel, doc):
    """What main.js _figureRecipe puts in a figure the page drew for the agent: the raw tile id, and the frame's captured view (the drawn
    document: titles redacted by renders._drawn_document, ids, configs and subset as the set stores them)."""
    return {"annzarro_recipe": 1, "annzarro_version": "0.10.0", "panel": panel,
            "export": {"how": "full", "format": "png", "width": 1200, "height": 800, "scale": 1},
            "panel_set": {"name": "figure", "dataset": "a.zarr", "view": doc["view"]}}


def _draw(world, gid, rid, bodies):
    from annzarro.tests.server.test_agent_renders import CLAIM
    assert world.page.post(f"renders/{rid}/consent").status_code == 200
    reply, token = world.claim(rid)
    drawn = reply.get_json()["document"]
    for panel, body in bodies(drawn).items():
        assert world.put(rid, token, panel, body).status_code == 200
    assert world.page.post(f"renders/{rid}/done", {}, headers={CLAIM: token}).status_code == 200
    return drawn


# ---- 1. the recipe embedded in the image -----------------------------------------------------------------------------------------------

def _drawn_with_recipes(world, values):
    from annzarro.server.agent import render_tools
    subset = {"where": [{"col": "_index", "op": "in", "values": [CELL_A, CELL_B]}]}
    gid = world.agent(values=values)
    made = _render(world, gid, _stored(world, _doc(subset)))
    assert "id" in made, made
    rid = made["id"]
    _draw(world, gid, rid, lambda drawn: {p: world.ok(_png_with_recipe(_page_recipe(p, drawn))) for p in (PID_A, PID_B)})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    return gid, got, [render_tools.read_resource(world.app.config, world.user, world.grant(gid), i["uri"])[1]
                      for r in got["results"] for i in r["images"]]


def test_defect_read_resource_hands_the_agent_the_recipe_with_the_raw_ids_and_subset(world):
    """The page embeds its recipe in every image (main.js:2139 _figureRecipe, plot-export.js:465 embedRecipe); the server keeps the bytes
    (renders.put_panel) and read_resource returns them as they are (render_tools.py read_resource)."""
    from annzarro.headless.recipe import png_text
    _, got, images = _drawn_with_recipes(world, values=False)
    assert CELL_A not in json.dumps(got) and CELL_B not in json.dumps(got), "control: the reply itself is redacted"
    leaked = [json.loads(png_text(data))["panel"] for data in images if CELL_A.encode() in data or CELL_B.encode() in data]
    assert not leaked, f"read_resource returns images whose embedded recipe names the raw panel {leaked[0]!r} (and the subset's cell names)"


def test_with_values_the_answer_names_the_raw_id_and_the_image_holds_none(world):
    from annzarro.headless.recipe import png_text
    _, got, images = _drawn_with_recipes(world, values=True)
    assert sorted(r["panel"] for r in got["results"]) == sorted([PID_A, PID_B]) and [png_text(d) for d in images] == [None, None]


# ---- 2. the page's own words about a plot ------------------------------------------------------------------------------------------------

def test_defect_get_render_passes_a_page_reason_that_names_the_raw_id(world):
    """headless.js:333 (``Panel ${id} has no plot``), :246/:278 (``Panel ${id} is not a closed panel.``) put the raw tile id in a plot's
    reason (headless-run.js:49, :81); renders.put_panel keeps it (label, 300) and get_render passes ``reason`` through for an agent_view request."""
    from annzarro.server.agent import render_tools
    gid = world.agent()
    rid = _render(world, gid, _stored(world, _doc()))["id"]
    _draw(world, gid, rid, lambda drawn: {PID_A: {"ok": False, "state": "error", "reason": f"Panel {PID_A} has no plot"},
                                          PID_B: {"ok": False, "state": "error", "reason": f"Panel {PID_B} is not a closed panel."}})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    said = [r["reason"] for r in got["results"]]
    assert all(CELL_A not in s and CELL_B not in s for s in said), f"get_render tells the page's reason with the raw id: {said}"


# ---- 3. the snippet ----------------------------------------------------------------------------------------------------------------------

def test_defect_the_python_snippet_names_a_handle_that_export_panels_cannot_select(world):
    """render_linkage.of_panel puts the handle in ``panels=[...]``; export_panels selects by tile id or title (headless/panels.py
    select_panels), so the line the agent is given fails on the user's machine."""
    from annzarro.headless import panels as P
    from annzarro.headless.errors import InputError
    from annzarro.server.agent import render_tools
    from annzarro.tests.server.test_agent_renders import png
    gid = world.agent()
    rid = _render(world, gid, _stored(world, _doc()))["id"]
    _draw(world, gid, rid, lambda drawn: {PID_A: world.ok(png()), PID_B: world.ok(png())})
    item = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)["results"][0]
    assert "python" not in item and "cli" not in item and item["recipe"] == "none", item      # no recipe is read, so no line that needs one
    named = ["p0"]
    try:
        P.select_panels(P.list_panels(_doc()), named)
    except InputError:
        pass
    else:
        pytest.fail("control: the handle selects a plot by itself")


# ---- 4. handles and guesses: one answer for right and wrong ---------------------------------------------------------------------------------

def _refusal(world, gid, ref, panels):
    from annzarro.server.agent import render_tools
    with pytest.raises(render_tools.ToolRefusal) as refused:
        _render(world, gid, ref, panels=panels)
    return refused.value.code, refused.value.message, refused.value.status, refused.value.extra


def test_a_right_and_a_wrong_raw_id_get_the_same_refusal(world):
    ref = _stored(world, _doc())
    gid = world.agent()
    right = _refusal(world, gid, ref, [PID_A])
    wrong = _refusal(world, gid, ref, ["cell-plot-at_cell_7311"])
    assert right == wrong and right[0] == "unknown_panel", (right, wrong)


def test_two_plots_whose_shown_ids_read_alike_stay_two_handles(world):
    from annzarro.server.agent import render_tools
    gid = world.agent()
    made = _render(world, gid, _stored(world, _doc()))
    told = [(p["handle"], p["id"]) for p in made["panels"]]
    assert [h for h, _ in told] == ["p0", "p1"] and CELL_A not in json.dumps(made), made["panels"]
    # the shown id names both: asking for it draws both (no right/wrong split)
    again = _render(world, world.agent(), _stored(world, _doc()), panels=[told[0][1]])
    assert [p["handle"] for p in again["panels"]] == ["p0", "p1"]
    # the layout URI of a figure: the same refusal as any other name
    for name in ("layout", PID_A, "p9"):
        with pytest.raises(render_tools.ToolRefusal) as refused:
            render_tools.read_resource(world.app.config, world.user, world.grant(gid), f"annzarro-render://{made['id']}/{name}.png")
        assert refused.value.code == "not_found", name


def test_the_shown_ids_of_render_and_proposal_differ_for_alike_plots(store, monkeypatch):
    """Not a leak, an inconsistency: render tells two alike plots by one shown id (and handles), a proposal by ``<id>`` and ``<id>~2``."""
    from annzarro.server.agent import proposal_form as form, proposal_tools, proposals
    store_module.store_set(store, _doc())
    ctx = _ctx(store, monkeypatch, False)
    rows = []
    monkeypatch.setattr(proposals, "create", lambda config, row, text, findings: rows.append(row))
    proposal_tools.propose_view(ctx, {"dataset": "plot.zarr", "set": "stored", "mode": "replace", "description": "Two.", "reason": "To see."})
    proposed = sorted(rows[0]["withheld"]["panels"].values())
    assert proposed[1] == proposed[0] + "~2" and CELL_A not in json.dumps(proposed), proposed
    upload = {"panels": {PID_A: {"state": "ready"}, PID_B: {"state": "ready"}}, "subset": None}
    told = form.public({**rows[0], "results": {"applied": {"at": 1.0, **form.own_result(rows[0], upload)}}}, "agent", now=2.0)
    assert sorted(told["result"]["panels"]) == proposed and CELL_A not in json.dumps(told) and CELL_B not in json.dumps(told)


# ---- 5. proposals: what the agent form says -----------------------------------------------------------------------------------------------

def test_get_proposal_with_detail_tells_the_pages_panel_text_with_the_shown_ids(store, monkeypatch):
    """``_latest_result`` renames the panels but keeps each record's text (``message``, ``coverage``, ``notices``) when ``detail`` (see_view
    or Images on). The user's page applies the stored set with its own titles (no ``_drawn_document`` for a proposal), so any text the page
    writes from the set reaches the agent. A characterisation (passes on 52d43c29c): no page path that writes a raw id or a set's text into a
    proposal record's message was shown in this round, so it is reported as a risk, not a defect."""
    from annzarro.server.agent import proposal_form as form, proposal_tools, proposals
    store_module.store_set(store, _doc())
    ctx = _ctx(store, monkeypatch, False)
    rows = []
    monkeypatch.setattr(proposals, "create", lambda config, row, text, findings: rows.append(row))
    proposal_tools.propose_view(ctx, {"dataset": "plot.zarr", "set": "stored", "mode": "replace", "description": "Two.", "reason": "To see."})
    row = rows[0]
    kept = form.own_result(row, form.result_body({"sha256": row["sha256"], "page": "a" * 16, "phase": "accepted", "subset": None,
                                                  "panels": {PID_A: {"state": "error", "message": f"Panel {PID_A} has no plot"}}}))
    assert kept["panels"], kept
    row["results"] = {"accepted": {"at": 1.0, **kept}}
    told = form.public(row, "agent", now=2.0, detail=True)
    assert CELL_A not in json.dumps(told["result"]), told["result"]


def test_control_the_proposal_reply_and_the_agent_form_without_detail_are_clean(store, monkeypatch):
    from annzarro.server.agent import proposal_form as form, proposal_tools, proposals
    subset = {"where": [{"col": "_index", "op": "in", "values": [CELL_A]}]}
    store_module.store_set(store, _doc(subset))
    ctx = _ctx(store, monkeypatch, False)
    rows = []
    monkeypatch.setattr(proposals, "create", lambda config, row, text, findings: rows.append(row))
    reply = proposal_tools.propose_view(ctx, {"dataset": "plot.zarr", "set": "stored", "mode": "replace", "description": "Two.", "reason": "To see."})
    assert CELL_A not in json.dumps(reply) and CELL_B not in json.dumps(reply), reply
    row = rows[0]
    row.update(status="accepted", applied="by_user", why=None, decided_ts=1.5)
    row["results"] = {"applied": {"at": 1.0, **form.own_result(row, {"panels": {PID_A: {"state": "ready", "message": "x"}}, "subset":
                                  {"requested": subset, "applied": subset, "n": 1, "n_total": 9000}})}}
    told = form.public(row, "agent", now=2.0, detail=False)
    assert CELL_A not in json.dumps(told)
    assert told["applied"] == "by_user" and told["result"]["subset"] == {"applied": True}, "a condition: how many cells it leaves is not told"


# ---- 6. current, cancel ------------------------------------------------------------------------------------------------------------------

def test_control_current_and_cancel_name_the_plot_as_shown(world):
    from annzarro.server.agent import render_tools, renders
    gid = world.agent()
    rid = _render(world, gid, _stored(world, _doc()))["id"]
    world.page.post(f"renders/{rid}/consent")
    _, token = world.claim(rid)
    renders.heartbeat(world.app.config, world.user, rid, token, phase="drawing", current={"panel": PID_B, "index": 2})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    assert got["current"]["panel"] and CELL_B not in json.dumps(got), got["current"]
    cancelled = render_tools.cancel_render(world.app.config, world.user, world.grant(gid), rid)
    assert CELL_A not in json.dumps(cancelled) and CELL_B not in json.dumps(cancelled)
