"""Round 12, texts: the words of a page about EVERY panel of a stored set, told before they are cut, and a drawing read by an agent whose Values are
off NOW. Synthetic data only (the plot-spec fixture store: cells ``cell_0000``..``cell_8999``)."""
import json

import pytest

from annzarro.tests.agent import plotspec  # noqa: F401
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module
from annzarro.tests.agent.plotspec.test_review_probe_tool9_scope import REAL, _render, world  # noqa: F401  (fixtures)
from annzarro.tests.agent.plotspec.test_review_probe_tool10_scope import _draw
from annzarro.tests.agent.plotspec.test_review_probe_tool11_images import (CELL_A, PID_A, PID_B, SUBSET, _read_all, _recipe_png, _revoke_values)
from annzarro.tests.agent.plotspec.test_review_probe_tool11_texts import PLOT, TABLE, _doc_with_closed_table, _empty, _stored, _unresolved

LONG = f"Cells near {REAL} " + "in the tumour margin of sample proj-x " * 8        # 300+ characters, the name early
assert len(LONG) > 300


def _shown_of(*names):
    def shown(value):
        text = str(value)
        for name in names:
            text = text.replace(name, "<cell name>")
        return text
    return shown


def _text_of(got):
    return json.dumps(got, ensure_ascii=False)


# ---- told.make: every string of the document, whole title, one form of an id ----------------------------------------------------------------

def test_make_pairs_every_panel_by_id_and_whole_title():
    from annzarro.server.agent import told
    doc = _doc_with_closed_table(table_id=f"cell-table-at_{REAL}", table_title=LONG)
    doc["view"]["layout"]["panelConfigs"]["cell-grouping-g"] = {"id": "cell-grouping-g", "version": 1, "title": f"By {REAL}"}
    made = told.make(doc, _shown_of(REAL))
    raws = set(made["pairs"])
    assert {f"cell-table-at_{REAL}", LONG, f"By {REAL}"} <= raws, "a closed table's id and WHOLE title, and a grouping's title, are all paired"
    assert made["titles"] == {f"cell-table-at_{REAL}": LONG.replace(REAL, "<cell name>"), "cell-grouping-g": "By <cell name>"}
    assert not any(raw == "UMAP" for raw in raws), "only what the redaction rewrites is paired"


def test_a_short_title_is_replaced_where_the_page_quotes_it_only():
    from annzarro.server.agent import told
    say = told.teller({"A1": "<cell name>"})
    assert say("No cells pass 'A1'. And \"A1\" too.") == "No cells pass '<cell name>'. And \"<cell name>\" too."
    assert say("A1 stays, as does A1b") == "A1 stays, as does A1b"


# ---- the pages' words about the other panels of the set, on every route ---------------------------------------------------------------------

@pytest.mark.parametrize("outcome", ["unresolved", "empty"])
def test_get_render_tells_a_title_over_100_characters_straddling_both_cuts(world, outcome):
    """The page's text is cut at 100 characters (notices) and 300 (message, reason) when it is stored: told before the cut, the whole raw title is found."""
    from annzarro.server.agent import render_tools
    gid = world.agent()
    rid = _render(world, gid, _stored(world, _doc_with_closed_table(table_title=LONG)))["id"]
    _draw(world, gid, rid, lambda drawn: {PLOT: _unresolved(LONG) if outcome == "unresolved" else _empty(world, LONG)})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    waited = render_tools.wait_for_render(world.app.config, world.user, world.grant(gid), rid, sleep=lambda s: None)
    assert REAL not in _text_of(got) + _text_of(waited), f"told in {[k for k in ('message', 'reason', 'notices') if REAL in _text_of(got['results'][0].get(k))]}"
    assert "Cells near <cell name>" in _text_of(got), "the told form stands in the raw title's place"


def test_get_render_tells_the_id_and_title_of_a_panel_that_is_not_in_the_request(world):
    """Two plots, only the first asked for; the page's words name the second one's title and its table's id."""
    from annzarro.server.agent import render_tools
    other = f"cell-plot-b_{REAL}"
    doc = _doc_with_closed_table()
    doc["view"]["layout"]["panelConfigs"][other] = {"id": other, **cm.umap(), "title": f"Beside {REAL}"}
    doc["view"]["layout"]["hierarchy"].append({"type": "tile", "id": other})
    gid = world.agent()
    made = _render(world, gid, _stored(world, doc), panels=[PLOT])
    assert [p["id"] for p in made["panels"]] == [PLOT], made["panels"]
    words = f"Compare with {other} (Beside {REAL}) of {TABLE}"
    _draw(world, gid, made["id"], lambda drawn: {PLOT: {"ok": False, "state": "error", "message": words, "reason": words,
                                                        "notices": [{"kind": "k", "text": words}], "coverage": {"headline": words, "lines": [words]}}})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert REAL not in _text_of(got), _text_of(got)[:400]


def test_the_frame_shows_the_shown_title_of_every_panel_it_draws(world):
    """``_drawn_document``: the claim's document carries the shown title of a closed table and a grouping too, not only the plots'."""
    doc = _doc_with_closed_table(table_title=LONG)
    doc["view"]["layout"]["panelConfigs"]["cell-grouping-g"] = {"id": "cell-grouping-g", "version": 1, "title": f"By {REAL}"}
    gid = world.agent()
    rid = _render(world, gid, _stored(world, doc))["id"]
    drawn = _draw(world, gid, rid, lambda drawn: {PLOT: world.ok(_recipe_png(PLOT, drawn))})
    assert REAL not in json.dumps(drawn["view"]["layout"]["panelConfigs"]), "the frame names no cell"
    assert drawn["view"]["layout"]["panelConfigs"]["cell-grouping-g"]["title"] == "By <cell name>"


def test_a_table_title_that_is_a_cell_name_whole_is_told_where_the_page_quotes_it(world):
    from annzarro.server.agent import render_tools
    gid = world.agent()
    rid = _render(world, gid, _stored(world, _doc_with_closed_table(table_title=REAL)))["id"]
    _draw(world, gid, rid, lambda drawn: {PLOT: _empty(world, "cell_0042")})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    assert REAL not in _text_of(got)


# ---- proposals: the whole title is the key ---------------------------------------------------------------------------------------------

def test_a_proposal_row_keys_titles_by_the_whole_title():
    from annzarro.server.agent import proposal_form as form, told
    doc = _doc_with_closed_table(table_title=LONG)
    assert told.make(doc, _shown_of(REAL))["pairs"][LONG] == LONG.replace(REAL, "<cell name>")[:99] + "…"
    kept = form.panels_of(doc)
    assert kept[1]["title"] == LONG.strip(), "the record keeps the title whole, so that a name in it is found before the text is shortened"
    record = {k: None for k in ("id", "grant", "agent", "dataset", "mode", "description", "reason", "sha256", "render")}
    record.update(status="pending", created_ts=0, expires_ts=0, reviewing_until=0, warnings=[], panels=kept)
    told_title = form.public(record, "card", now=0)["panels"][1]["title"]
    assert told_title.endswith("…") and len(told_title) <= 100, "the row lists the title cut at 100"


# ---- R3: Values are decided at READ time -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("when", ["before_the_draw", "after_the_draw"])
def test_values_on_at_create_then_off_hands_nothing_of_the_subset(world, when):
    from annzarro.server.agent import render_tools
    from annzarro.tests.agent.plotspec.test_review_probe_tool11_images import _doc
    gid = world.agent(values=True)
    rid = _render(world, gid, _stored(world, _doc()))["id"]
    if when == "before_the_draw":
        _revoke_values(world, gid)
    _draw(world, gid, rid, lambda drawn: {p: world.ok(_recipe_png(p, drawn), subset={"requested": SUBSET, "applied": SUBSET, "n": 2, "n_total": 9000}) for p in (PID_A, PID_B)})
    if when == "after_the_draw":
        _revoke_values(world, gid)
    got, images = _read_all(world, gid, rid)
    assert CELL_A not in _text_of(got) and all(CELL_A.encode() not in data for _, _, data in images)
    assert all("subset" not in r and r["recipe"] == "none" and "python" not in r and "cli" not in r and "document" not in r["panel_set"] for r in got["results"])
    assert [t for _, t, d in images] == [len(d) for _, _, d in images], "the stated size is the size read"
    inline = render_tools.inline_image(world.app.config, world.user, world.grant(gid), {"uri": images[0][0]})
    assert inline["data"]


def test_values_on_for_the_whole_life_of_a_request_tells_the_subset_and_hands_the_picture_alone(world):
    gid = world.agent(values=True)
    from annzarro.tests.agent.plotspec.test_review_probe_tool11_images import _doc
    rid = _render(world, gid, _stored(world, _doc()))["id"]
    _draw(world, gid, rid, lambda drawn: {p: world.ok(_recipe_png(p, drawn), subset={"requested": SUBSET, "applied": SUBSET, "n": 2, "n_total": 9000}) for p in (PID_A, PID_B)})
    got, images = _read_all(world, gid, rid)
    assert all(r["recipe"] == "none" and "subset" in r and "python" in r for r in got["results"]) and not any(CELL_A.encode() in d for _, _, d in images)


# ---- minor 2: through as_dict ---------------------------------------------------------------------------------------------------------

def test_as_dict_writes_a_finding_panel_id_once(world, monkeypatch):
    from annzarro.agent import check
    from annzarro.agent.check import check_panel_set
    original = check.DatasetFacts.names
    monkeypatch.setattr(check.DatasetFacts, "names", lambda self, e: (set(original(self, e)) | {"ell-p"}) if e == "cells" and original(self, e) is not None else original(self, e))
    doc = cm.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap(), "title": "UMAP"}})
    ref = store_module.store_set(world.path, doc)
    out = check_panel_set(world.path, ref, values=False).as_dict()
    found = {f["panel"] for f in out["findings"] if f.get("panel")}
    paths = {f["path"] for f in out["findings"] if f.get("panel")}
    assert found == {"cell-plot-a"}, found
    assert all("ell-p" not in p.replace("cell-plot", "") for p in paths), paths
