"""Texts an agent is told at read time (round 13, area T): a stored set asked with Values and read without them is told as one asked without,
from the stored document and the dataset's names; page records are told whole and cleaned and cut after; a short title is told between delimiters;
the size of an image is measured when it is read. Synthetic data only (the plot-spec fixture store)."""
import json

import pytest

from annzarro.server.agent import told as told_text
from annzarro.tests.agent.plotspec.test_review_probe_tool9_scope import REAL, store, world  # noqa: F401  (fixtures)
from annzarro.tests.agent.plotspec.test_review_probe_tool11_images import _recipe_png
from annzarro.tests.agent.plotspec.test_review_probe_tool11_texts import PLOT, TABLE_TITLE, _doc_with_closed_table, _stored, _unresolved
from annzarro.tests.agent.plotspec.test_review_probe_tool12_texts import LONG, _drawn_then_revoked, _get_proposal, _proposal, _text


# ---- the replacer: a title of 1 to 3 characters between delimiters ---------------------------------------------------------------------------

@pytest.mark.parametrize("text, told", [
    ("12 are not in B7", "12 are not in <cell>"),
    ("'B7, Types'", "'<cell>, Types'"),
    ("'B7 · rank'", "'<cell> · rank'"),
    ('No cells pass "B7".', 'No cells pass "<cell>".'),
    ("(B7)", "(<cell>)"),
    ("B7", "<cell>"),
])
def test_a_short_title_is_told_between_delimiters(text, told):
    assert told_text.replacer([("B7", "<cell>", True)])(text) == told


@pytest.mark.parametrize("text", ["AB7 and B77", "B7x", "B7 is closed", "xB7"])      # B7 inside a longer word, or followed by a word: left alone
def test_control_a_short_title_inside_a_longer_word_stays(text):
    assert told_text.replacer([("B7", "<cell>", True)])(text) == text


def test_control_a_short_id_is_not_a_title_and_is_told_as_a_word():
    assert told_text.replacer([("abc", "<id>", False)])("see abcd") == "see <id>d"      # unchanged rule: an id is replaced wherever it stands


# ---- result records: kept as written, cleaned and cut after the telling ----------------------------------------------------------------------

def test_result_body_keeps_a_long_message_whole_and_cleaned_cuts_it_at_300():
    from annzarro.server.agent import proposal_form as form, view_form
    text = "x" * 400
    body = form.result_body({"sha256": "a" * 64, "page": "a" * 16, "phase": "accepted", "subset": None,
                             "panels": {PLOT: {"state": "nodata", "message": text}}})
    assert body["panels"][PLOT]["message"] == text, "not cut when it arrives"
    cut = view_form.cleaned(body["panels"])[PLOT]["message"]
    assert len(cut) == 300 and cut.endswith("…")


def test_cleaned_collapses_spaces_and_control_characters_after_the_text_was_kept_as_written():
    from annzarro.server.agent import proposal_form as form, view_form
    body = form.result_body({"sha256": "a" * 64, "page": "a" * 16, "phase": "accepted", "subset": None,
                             "panels": {PLOT: {"state": "nodata", "message": "a  b\tc"}}})
    assert body["panels"][PLOT]["message"] == "a  b\tc"
    assert view_form.cleaned(body["panels"])[PLOT]["message"] == "a b c"


# ---- a proposal asked with Values and read without them is told from its document ----------------------------------------------------------

def _document_read(monkeypatch, store, doc):
    """get_proposal's reads of the stored document and of the dataset's names, answered from ``store`` (the fixture has no data directory)."""
    from annzarro.agent import check
    from annzarro.server.agent import proposal_form as form, proposals
    monkeypatch.setattr(proposals, "document_of", lambda config, pid: (form.canonical(doc), []))
    monkeypatch.setattr(told_text, "shown_of", lambda config, user_name, dataset, document: check.stored_redaction(str(store), document))


def test_get_proposal_after_values_go_off_tells_the_page_words_and_keeps_them_readable(store, monkeypatch):
    """A stored set proposed with Values on, a long message that names the closed table's title where the cut of 300 would fall. Values off: the
    title is told (the cell name is gone), the rest of the words stays, and the subset is left out."""
    from annzarro.server.agent import datasets
    from annzarro.agent.check import check_panel_set
    title = f"Cells near {REAL} in the tumour margin of sample proj-x " * 6
    doc = _doc_with_closed_table(table_title=title)
    message = "Filter not applied yet " + _unresolved(title)["message"]
    ctx, row = _proposal(store, monkeypatch, doc, True, {"subset": None, "panels": {PLOT: {"state": "nodata", "message": message}}})
    row["stored"] = True
    assert row["agent_view"] is None
    monkeypatch.setattr(datasets, "values_allowed", lambda *a, **k: False)
    _document_read(monkeypatch, store, doc)
    from annzarro.server.agent import proposal_tools
    monkeypatch.setattr(proposal_tools.proposals, "stop_ended", lambda *a, **k: None)
    said = _get_proposal(ctx, row, monkeypatch)
    words = _text(said["result"]["panels"])
    assert REAL not in words, words[:300]
    assert "Filter not applied yet" in words, "the rest of the words is told"
    assert said["result"]["subset"] is None


def test_get_proposal_with_values_on_tells_the_words_as_written(store, monkeypatch):
    ctx, row = _proposal(store, monkeypatch, _doc_with_closed_table(), True,
                         {"subset": None, "panels": {PLOT: {"state": "nodata", "message": _unresolved(TABLE_TITLE)["message"]}}})
    row["stored"] = True
    said = _get_proposal(ctx, row, monkeypatch)       # the fixture's Values are on
    assert REAL in _text(said["result"]["panels"])


def test_get_proposal_whose_view_cannot_be_rebuilt_tells_only_the_states(store, monkeypatch):
    from annzarro.server.agent import datasets
    ctx, row = _proposal(store, monkeypatch, _doc_with_closed_table(), True,
                         {"subset": None, "panels": {PLOT: {"state": "nodata", "message": _unresolved(TABLE_TITLE)["message"]}}})
    row["stored"] = True
    monkeypatch.setattr(datasets, "values_allowed", lambda *a, **k: False)
    monkeypatch.setattr(told_text, "shown_of", lambda *a, **k: None)
    said = _get_proposal(ctx, row, monkeypatch)
    assert REAL not in _text(said) and all(set(v) <= {"state"} for v in said["result"]["panels"].values()), said["result"]


# ---- drawings: the size of an image is the size read, and a view that cannot be rebuilt is a refusal ---------------------------------------------

def test_the_bytes_of_an_image_are_measured_when_it_is_read(world, monkeypatch):
    from annzarro.server.agent import render_images, render_tools
    from annzarro.tests.agent.plotspec.test_review_probe_tool10_scope import _draw
    from annzarro.tests.agent.plotspec.test_review_probe_tool9_scope import _render
    gid = world.agent()
    made = _render(world, gid, _stored(world, _doc_with_closed_table()))
    _draw(world, gid, made["id"], lambda drawn: {PLOT: world.ok(_recipe_png(PLOT, drawn))})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    told = got["results"][0]["images"][0]
    mime, data = render_tools.read_resource(world.app.config, world.user, world.grant(gid), told["uri"])
    assert told["bytes"] == len(data)
    monkeypatch.setattr(render_images, "without_recipe", lambda fmt, data: b"1234567")      # the stripper changed after the upload
    again = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert again["results"][0]["images"][0]["bytes"] == 7


def test_a_drawing_whose_set_cannot_be_read_after_values_go_off_is_refused(world, monkeypatch):
    from annzarro.server.agent import render_tools
    from annzarro.server.agent.render_tools import ToolRefusal
    gid, rid = _drawn_then_revoked(world, _doc_with_closed_table(), lambda drawn: {PLOT: _unresolved(TABLE_TITLE)})
    monkeypatch.setattr(told_text, "shown_of", lambda *a, **k: None)
    with pytest.raises(ToolRefusal):
        render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    with pytest.raises(ToolRefusal):
        render_tools.cancel_render(world.app.config, world.user, world.grant(gid), rid)
