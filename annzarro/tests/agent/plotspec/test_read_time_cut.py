"""A page's words of a drawing asked with Values on are kept as written and told before they are cut: read after Values went off, no part of a
title stays raw, wherever a cut would fall; a string longer than what is kept is dropped there. With Values on the words read as before (cut at
300 and 100). Synthetic data only (the plot-spec fixture store)."""
import json

import pytest

from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec.test_review_probe_tool9_scope import REAL, _render, store, world  # noqa: F401  (fixtures)
from annzarro.tests.agent.plotspec.test_review_probe_tool10_scope import _draw
from annzarro.tests.agent.plotspec.test_review_probe_tool11_images import _recipe_png, _revoke_values
from annzarro.tests.agent.plotspec.test_review_probe_tool11_texts import PLOT, _doc_with_closed_table, _stored, _unresolved
from annzarro.tests.agent.plotspec.test_review_probe_tool12_texts import _proposal, _get_proposal

TITLE = f"Cells near {REAL} in the tumour margin of sample proj-x"
HEAD = f"Cells near {REAL}"


def _text(value):
    return json.dumps(value, ensure_ascii=False)


def _straddling(limit, title=TITLE):
    """A sentence that puts the title so that a cut at ``limit`` falls after the cell name and inside the title."""
    pad = limit - len(HEAD) - 4
    return "p" * pad + " " + title + " is closed."


def _draw_words(world, words, doc=None):
    gid = world.agent(values=True)
    made = _render(world, gid, _stored(world, doc or _doc_with_closed_table(table_title=TITLE)))
    assert "id" in made, made
    _draw(world, gid, made["id"], lambda drawn: {PLOT: words(drawn)})
    return gid, made["id"]


def _reads(world, gid, rid):
    from annzarro.server.agent import render_tools
    cfg, user = world.app.config, world.user
    got = render_tools.get_render(cfg, user, world.grant(gid), rid)
    waited = render_tools.wait_for_render(cfg, user, world.grant(gid), rid, sleep=lambda s: None)
    cancelled = render_tools.cancel_render(cfg, user, world.grant(gid), rid)
    return got, waited, cancelled


def _failed(message):
    return {"ok": False, "state": "nodata", "message": message, "reason": message, "why": message,
            "notices": [{"kind": "k", "text": message}],
            "coverage": {"headline": message, "lines": [message], "gaps": [{"reason": message, "count": 1}]}}


@pytest.mark.parametrize("limit", [100, 300])
def test_a_title_straddling_a_cut_is_told_when_values_go_off_after_the_drawing(world, limit):
    gid, rid = _draw_words(world, lambda drawn: _failed(_straddling(limit)))
    _revoke_values(world, gid)
    got, waited, cancelled = _reads(world, gid, rid)
    assert got["results"][0]["recipe"] == "none", "control: withheld"
    said = _text(got) + _text(waited) + _text(cancelled)
    assert REAL not in said, said[:200]


@pytest.mark.parametrize("limit", [100, 300])
def test_control_with_values_on_the_words_read_cut_as_before(world, limit):
    from annzarro.agent.describe import label
    message = _straddling(limit)
    gid, rid = _draw_words(world, lambda drawn: _failed(message))
    got, _, _ = _reads(world, gid, rid)
    item = got["results"][0]
    assert item["message"] == label(message, 300) and item["reason"] == label(message, 300)
    assert item["notices"][0]["text"] == label(message, 100)
    assert item["coverage"]["lines"] == [label(message, 100)] and item["coverage"]["gaps"][0]["reason"] == label(message, 100)
    assert got["status_why"] == label(message, 300)
    page = world.page.get(f"renders/{rid}").get_json()
    assert page["status_why"] == label(message, 300)
    assert all("\u0000" not in _text(v) for v in (got, page))


def test_the_page_reads_the_coverage_cut_as_before(world):
    from annzarro.agent.describe import label
    message = _straddling(100)
    gid, rid = _draw_words(world, lambda drawn: world.ok(_recipe_png(PLOT, drawn), coverage={"headline": message, "lines": [message]}))
    detail = world.page.get(f"renders/{rid}").get_json()["panels_detail"][0]
    assert detail["coverage"] == {"headline": label(message, 100), "lines": [label(message, 100)]}


# ---- a string too long to be told: never a part of it when withheld, and a sentence says so ---------------------------------------------------

def _long():
    from annzarro.server.agent import told
    # the spaces before the title collapse, so its first part would come in front of a cut at 100 or 300
    return "x" + " " * (told.MAX_TEXT - len(HEAD) - 2) + TITLE + " is closed."


def test_a_string_longer_than_what_is_kept_is_dropped_when_withheld(world):
    gid, rid = _draw_words(world, lambda drawn: _failed(_long()))
    _revoke_values(world, gid)
    got, waited, cancelled = _reads(world, gid, rid)
    said = _text(got) + _text(waited) + _text(cancelled)
    assert REAL not in said, said[:200]
    item = got["results"][0]
    assert {item["message"], item["reason"], item["notices"][0]["text"], item["coverage"]["headline"], item["coverage"]["lines"][0],
            item["coverage"]["gaps"][0]["reason"], got["status_why"], cancelled["status_why"]} == {"A long text was left out."}


def test_a_proposal_string_longer_than_what_is_kept_is_dropped_without_values(store, monkeypatch):
    doc = _doc_with_closed_table(table_title=TITLE)
    record = {"state": "nodata", "message": _long(), "notices": [{"kind": "k", "text": _long()}], "coverage": {"lines": [_long()]}}
    ctx, row = _proposal(store, monkeypatch, doc, False, {"subset": None, "panels": {PLOT: record}})
    said = _get_proposal(ctx, row, monkeypatch)
    assert REAL not in _text(said), _text(said)[:200]
    told = said["result"]["panels"][PLOT]
    assert {told["message"], told["notices"][0]["text"], told["coverage"]["lines"][0]} == {"A long text was left out."}


def test_control_a_proposal_string_longer_than_what_is_kept_reads_cut_with_values(store, monkeypatch):
    from annzarro.agent.describe import label
    long = "m" * 5000
    ctx, row = _proposal(store, monkeypatch, _doc_with_closed_table(table_title=TITLE), True,
                         {"subset": None, "panels": {PLOT: {"state": "nodata", "message": long}}})
    said = _get_proposal(ctx, row, monkeypatch)
    assert said["result"]["panels"][PLOT]["message"] == label(long, 300)


def test_the_texts_of_one_record_are_told_within_a_bound():
    """Replaces the bound on what was kept as written (nothing is now): past ``MAX_TOLD`` characters a text is left out, not told raw."""
    from annzarro.server.agent import told
    say = told.teller({REAL: "<cell name>"})
    text = f"{REAL} " * 400
    said = [say(text) for _ in range(told.MAX_TOLD // len(text) + 5)]
    assert said[0].startswith("<cell name> ") and said[-1] == told.LEFT_OUT and not any(REAL in s for s in said)
