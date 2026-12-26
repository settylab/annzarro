"""Review probes, tool round 13, rule B: with Values off at READ time no route tells an agent a cell's name of a stored set. Synthetic data only
(the plot-spec fixture store: cells ``cell_0000``..``cell_8999``). ``test_char_*`` print what is told and assert the desired behaviour too."""
import json

import pytest

from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec.test_review_probe_tool9_scope import REAL, _quiet, _render, store, world  # noqa: F401  (fixtures)
from annzarro.tests.agent.plotspec.test_review_probe_tool10_scope import _draw
from annzarro.tests.agent.plotspec.test_review_probe_tool11_images import _recipe_png, _revoke_values
from annzarro.tests.agent.plotspec.test_review_probe_tool11_texts import PLOT, TABLE_TITLE, _doc_with_closed_table, _stored, _unresolved, _where


def _t(v):
    return json.dumps(v, ensure_ascii=False)


def _ctx13(world, gid, gone=None):
    from annzarro.server.agent import tools
    return tools.Context(world.app.config, dict(world.grant(gid)), False, "", gone=gone)       # as mcp._context: the grant is read once, for the call


# ---- a setting changed during a wait -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("how", ["grant_tick", "site_setting"])
def test_probe13_values_go_off_during_wait_for_render(world, monkeypatch, how):
    """The agent waits; while it waits the user unticks Values (or the site turns ``agent.values`` off), then the page finishes the drawing."""
    from annzarro.server.agent import datasets, render_tools, tools
    pid = f"cell-plot-at_{REAL}"
    doc = cm.panel_set("p", {pid: {"id": pid, **cm.umap(), "title": f"Around {REAL}"}},
                       subset={"where": [{"col": "_index", "op": "in", "values": [REAL]}]})
    gid = world.agent(values=True)
    made = _render(world, gid, _stored(world, doc), purpose="check")
    assert "id" in made, made
    state = {"n": 0}

    def gone():
        state["n"] += 1
        if state["n"] == 1:
            if how == "grant_tick":
                _revoke_values(world, gid)
            else:
                real = datasets.settings.setting
                monkeypatch.setattr(datasets.settings, "setting", lambda config, key: False if key == "agent.values" else real(config, key))
            sub = doc["view"]["subset"]
            _draw(world, gid, made["id"], lambda drawn: {pid: world.ok(_recipe_png(pid, drawn), subset={"requested": sub, "applied": sub, "n": 1, "n_total": 9000})})
        return False
    ctx = _ctx13(world, gid, gone)
    got = tools.call(ctx, "wait_for_render", {"id": made["id"]})
    assert state["n"] >= 1 and got["status"] == "done", (state, got["status"])
    fresh = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert REAL not in _t(fresh), "control: a new call is withheld"
    images = [render_tools.inline_image(ctx.config, ctx.user, ctx.grant, i) for i in got.get("_inline") or ()]     # mcp._tool_result attaches them
    import base64
    raw = [REAL.encode() in base64.b64decode(i["data"]) for i in images]
    assert REAL not in _t(got) and not any(raw), f"the wait tells the raw name in {_where(got, REAL)}; recipe inside the attached image: {raw}"


def test_probe13_values_go_off_between_the_two_checks_of_one_get_render(world, monkeypatch):
    from annzarro.server.agent import datasets, render_tools
    gid = world.agent(values=True)
    made = _render(world, gid, _stored(world, _doc_with_closed_table()))
    _draw(world, gid, made["id"], lambda drawn: {PLOT: _unresolved(TABLE_TITLE)})
    asked = []
    monkeypatch.setattr(datasets, "values_allowed", lambda *a, **k: asked.append(1) or len(asked) == 1)
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    raw = (got["results"][0]["recipe"] == "embedded", "subset" in got["results"][0], REAL in _t(got["results"][0]["notices"]))
    assert len(asked) == 1 and raw in ((True,) * 3, (False,) * 3), f"one answer mixes both states ({len(asked)} questions): recipe, subset, words raw: {raw}"
    assert REAL not in _t(render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])), "the next answer asks again"


# ---- a cell name the page writes that is no id and no title -------------------------------------------------------------------------------------

FOCUS = {"plot-update.js:1108": f"The focused cell {REAL} is not among the cells shown.",
         "coverage.js:742": f"the cell \"{REAL}\" is not among the cells shown, and this server cannot read a cell outside the subset"}


@pytest.mark.parametrize("where", list(FOCUS))
@pytest.mark.parametrize("asked_with_values", [False, True])
def test_probe13_a_page_text_that_names_the_sets_focused_cell(world, where, asked_with_values):
    """A stored set that fixes the focused cell (``view.constants``). The page's own sentence names it; the pairs told hold ids and titles only."""
    from annzarro.server.agent import render_tools
    doc = cm.panel_set("p", {PLOT: {"id": PLOT, **cm.umap(), "title": "UMAP"}})
    doc["view"]["constants"] = {"focusedCell": REAL}
    gid = world.agent(values=asked_with_values)
    made = _render(world, gid, _stored(world, doc))
    assert "id" in made, made
    text = FOCUS[where]
    _draw(world, gid, made["id"], lambda drawn: {PLOT: world.ok(_recipe_png(PLOT, drawn), notices=[{"kind": "focus", "level": "notice", "text": text, "origin": "tag"}])})
    if asked_with_values:
        _revoke_values(world, gid)
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert got["results"][0]["recipe"] == "none", "control: withheld"
    assert REAL not in _t(got), f"told: {got['results'][0]['notices']}"


# ---- the dataset's names changed between the drawing and the read ----------------------------------------------------------------------------------

def test_probe13_the_store_is_rewritten_with_other_names_before_the_read(world, monkeypatch):
    from annzarro.agent import check
    from annzarro.server.agent import render_tools
    gid = world.agent(values=True)
    made = _render(world, gid, _stored(world, _doc_with_closed_table()))
    _draw(world, gid, made["id"], lambda drawn: {PLOT: _unresolved(TABLE_TITLE)})
    _revoke_values(world, gid)
    real = check.DatasetFacts.names
    monkeypatch.setattr(check.DatasetFacts, "names", lambda self, e: {f"new_{i:05d}" for i in range(9000)} if e == "cells" else real(self, e))
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert REAL not in _t(got), _where(got, REAL)


# ---- (1) what the replacement does to the words and the keys of a record ---------------------------------------------------------------------------

def _free_text_mode(monkeypatch):
    from annzarro.agent import check
    real = check.DatasetFacts.names
    monkeypatch.setattr(check.DatasetFacts, "names", lambda self, e: None if e == "cells" else real(self, e))


def test_probe13_char_words_of_a_record_that_a_title_can_rewrite():
    """No key, state, kind or level of a record changes, whatever strings the set holds."""
    from annzarro.server.agent import told, view_form
    words = set(view_form.RECORD_KEYS) | set(view_form.COVERAGE_KEYS) | set(view_form.GAP_KEYS) | set(view_form.NOTICE_KEYS) | set().union(*view_form.FACT_KEYS.values())
    states = {"ready", "nodata", "no-data", "error", "pending", "failed", "warning", "notice", "info", "restricts", "tag", "gap", "cells", "genes", "table-empty", "unavailable"}
    say = told.teller({w: "<free text 1>" for w in words | states})
    assert told.record({k: 1 for k in words}, say) == {k: 1 for k in words}
    for word in states:
        kept = {"state": word, "notices": [{"kind": word, "level": word, "origin": word, "reason": word}], "coverage": {"unit": word, "role": word}}
        assert told.record(kept, say) == kept, word


@pytest.mark.parametrize("title", ["state", "headline", "lines", "gaps", "kind", "ready", "text", "reason", "shown", "total"])
def test_probe13_a_title_equal_to_a_key_or_state_keeps_the_record_readable(world, monkeypatch, title):
    """Free-text mode (a dataset whose cell names are not read): every title is a raw/told pair. A plot titled like a key of the page's record."""
    from annzarro.server.agent import proposal_form as form, render_tools, told as told_text
    from annzarro.server.agent import renders
    _free_text_mode(monkeypatch)
    doc = cm.panel_set("p", {PLOT: {"id": PLOT, **cm.umap(), "title": title}})
    gid = world.agent()
    made = _render(world, gid, _stored(world, doc))
    cov = {"shown": 5, "total": 9, "unit": "cells", "headline": "5 of 9 cells", "lines": ["4 have no value"], "gaps": [{"reason": "missing", "count": 4, "kind": "k", "detail": "d"}]}
    note = [{"kind": "k", "level": "warning", "text": "Some cells are hidden.", "origin": "tag"}]
    _draw(world, gid, made["id"], lambda drawn: {PLOT: world.ok(_recipe_png(PLOT, drawn), coverage=cov, notices=note)})
    item = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])["results"][0]
    told = made["panels"][0]["title"]
    upload = {"subset": None, "panels": {PLOT: {"state": "ready", "message": "", "coverage": cov, "notices": note}}}
    row = {"panels": [{"id": PLOT}], "has_subset": False, "stored": True, "applied": "by_user",
           "withheld": {"panels": {PLOT: PLOT}, "pairs": renders.withheld_of(world.app.config, made["id"])["pairs"]}}
    assert title in row["withheld"]["pairs"] or title in told_text.PAGE_WORDS | told_text.WORDS or told == title, "control: the title is one that is rewritten"
    prop = form._latest_result({**row, "results": {"accepted": {"at": 1.0, **form.own_result(row, upload)}}}, True, told_text.WITHHELD, values=False)["panels"][PLOT]
    print(f"\nT13 title {title!r} told {told!r} | coverage {_t(item['coverage'])} | notices {_t(item['notices'])} | proposal {_t(prop)}")
    assert item["coverage"] == told_text.without_numbers(cov) and item["notices"] == note, "get_render: the record's keys or words are rewritten"
    assert prop.get("state") == "ready" and set(prop) == {"state", "message", "coverage", "notices"}, "get_proposal: the panel's state is lost"


@pytest.mark.parametrize("title,text,told_text", [
    ("3", "Drew 3 of 3.", None), ("3", "3 cells, 3, are hidden", None), ("10", "Showing 5 of 10.", None), ("not", "The filter is not applied, and not.", None),
    ("all", "cells: all", None), ("No", "No: 4 cells", None), ("a", "Choose a.", None), ("off", "Colour is off.", None),
    ("UMAP", "The UMAP coordinates are missing", "The <cell name> coordinates are missing"),
    ("3", "No cells pass '3'.", "No cells pass '<cell name>'."), ("1.5", 'the cell "1.5" is', 'the cell "<cell name>" is'), ("1.5", "at 1.5 of 2", None),
    ("-3", "'-3 · rank' from -3 to 3", "'<cell name> · rank' from -3 to 3"), ("1e5", "1e5 of '1e5'", "1e5 of '<cell name>'"),
    ("3", "1 group of 'Types, 3' turned off", "1 group of 'Types, <cell name>' turned off"),
    ("1217", "The focused cell 1217 is not among the cells shown.", "The focused cell <cell name> is not among the cells shown."),
    ("off", "No cells pass 'off'.", "No cells pass '<cell name>'."), ("B7", "12 are not in B7", "12 are not in <cell name>")])
def test_probe13_char_short_titles_in_sentences(title, text, told_text):
    """A number, or a word of the page's own sentences, is told only where the page quotes it or names the focused cell."""
    from annzarro.server.agent import told
    assert told.teller({title: "<cell name>"})(text) == (text if told_text is None else told_text)


# ---- (2) a string over 4000 characters ------------------------------------------------------------------------------------------------------------

def test_probe13_the_agent_learns_that_a_long_string_was_left_out(world):
    from annzarro.server.agent import render_tools
    gid = world.agent(values=True)
    made = _render(world, gid, _stored(world, _doc_with_closed_table()))
    long = "The service answered: " + "x" * 5000
    _draw(world, gid, made["id"], lambda drawn: {PLOT: {"ok": False, "state": "error", "message": long, "reason": long, "notices": [{"kind": "k", "text": long}],
                                                       "coverage": {"headline": long, "lines": [long]}}})
    on = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])["results"][0]
    _revoke_values(world, gid)
    off = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    item = off["results"][0]
    print("\nT13 long, off:", _t({k: item[k] for k in ("ok", "state", "message", "reason", "notices", "coverage")}), "| status_why", repr(off["status_why"]))
    assert on["message"], "control: with Values it reads cut"
    assert item["message"] or item["reason"] or off["status_why"], "a failed plot with no word of why, and nothing says that text was left out"
