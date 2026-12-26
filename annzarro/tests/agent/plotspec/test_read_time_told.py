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
    assert told_text.teller({"B7": "<cell>"})(text) == told


@pytest.mark.parametrize("text", ["AB7 and B77", "B7x", "B7 is closed", "xB7"])      # B7 inside a longer word, or followed by a word: left alone
def test_control_a_short_title_inside_a_longer_word_stays(text):
    assert told_text.teller({"B7": "<cell>"})(text) == text


def test_a_short_string_of_the_set_is_told_between_delimiters_whatever_it_is():
    """One rule for every string (round 14: an id under four characters, which no panel has, was told inside a longer word)."""
    assert told_text.teller({"abc": "<id>"})("see abcd, see abc.") == "see abcd, see <id>."


# ---- result records: told when they arrive, then cleaned and cut ----------------------------------------------------------------------------

def _kept(record):
    from annzarro.server.agent import proposal_form as form
    body = form.result_body({"sha256": "a" * 64, "page": "a" * 16, "phase": "accepted", "subset": None, "panels": {PLOT: record}})
    row = {"panels": [{"id": PLOT}], "has_subset": False, "withheld": {"panels": {PLOT: PLOT}, "pairs": {f"a  {REAL}": "a  <cell name>"}}}
    return form.own_result(row, body)


def test_a_long_message_is_cut_at_300_in_both_kept_forms():
    kept = _kept({"state": "nodata", "message": "x" * 400})
    for form in ("panels", "withheld"):
        cut = kept[form][PLOT]["message"]
        assert len(cut) == 300 and cut.endswith("…"), form


def test_spaces_and_control_characters_collapse_after_the_text_was_told():
    kept = _kept({"state": "nodata", "message": f"a  {REAL}\tc"})
    assert kept["panels"][PLOT]["message"] == f"a {REAL} c"
    assert kept["withheld"][PLOT]["message"] == "a <cell name> c", "the title's two spaces were still there when it was told"


# ---- a proposal asked with Values and read without them ------------------------------------------------------------------------------------

def test_get_proposal_after_values_go_off_tells_the_page_words_and_keeps_them_readable(store, monkeypatch):
    """A stored set proposed with Values on, a long message that names the closed table's title where the cut of 300 would fall. Values off: the
    title is told (the cell name is gone), the rest of the words stays, and the subset is left out."""
    from annzarro.server.agent import datasets
    title = f"Cells near {REAL} in the tumour margin of sample proj-x " * 6
    doc = _doc_with_closed_table(table_title=title)
    message = "Filter not applied yet " + _unresolved(title)["message"]
    ctx, row = _proposal(store, monkeypatch, doc, True, {"subset": None, "panels": {PLOT: {"state": "nodata", "message": message}}})
    monkeypatch.setattr(datasets, "values_allowed", lambda *a, **k: False)
    said = _get_proposal(ctx, row, monkeypatch)
    words = _text(said["result"]["panels"])
    assert REAL not in words, words[:300]
    assert "Filter not applied yet" in words, "the rest of the words is told"
    assert said["result"]["subset"] is None


def test_get_proposal_with_values_on_tells_the_words_as_written(store, monkeypatch):
    ctx, row = _proposal(store, monkeypatch, _doc_with_closed_table(), True,
                         {"subset": None, "panels": {PLOT: {"state": "nodata", "message": _unresolved(TABLE_TITLE)["message"]}}})
    said = _get_proposal(ctx, row, monkeypatch)       # the fixture's Values are on
    assert REAL in _text(said["result"]["panels"])


@pytest.mark.parametrize("stored", [True, None])
def test_get_proposal_without_a_withheld_form_tells_only_the_states_and_says_so(store, monkeypatch, stored):
    """A row of an earlier version (``stored`` None: it did not say whether the dataset stores the set), or one whose form could not be made."""
    from annzarro.server.agent import datasets
    ctx, row = _proposal(store, monkeypatch, _doc_with_closed_table(), True,
                         {"subset": None, "panels": {PLOT: {"state": "nodata", "message": _unresolved(TABLE_TITLE)["message"]}}})
    row["withheld"], row["stored"] = None, stored
    row["results"]["accepted"].pop("withheld")
    monkeypatch.setattr(datasets, "values_allowed", lambda *a, **k: False)
    said = _get_proposal(ctx, row, monkeypatch)
    assert said["result"]["panels"] == {"p0": {"state": "nodata"}} and said["result"]["note"] == told_text.NO_FORM, said["result"]
    assert REAL not in _text(said)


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
    monkeypatch.setattr(render_images, "without_recipe", lambda fmt, data: b"1234567")      # the stripper changed after the upload,
    monkeypatch.setattr(render_images, "CUT", render_images.CUT + 1)                        # and its version with it: the picture kept before is not used
    again = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert again["results"][0]["images"][0]["bytes"] == 7
    assert render_tools.read_resource(world.app.config, world.user, world.grant(gid), told["uri"])[1] == b"1234567"


def test_a_drawing_whose_dataset_is_gone_is_refused_whatever_is_stored(world, monkeypatch):
    """The withheld form needs no dataset, but the grant does: a dataset the user can no longer read is answered as one outside the grant,
    by a read and by a cancel alike, and the refusal holds no cell name."""
    from annzarro.server.agent import datasets, render_tools
    gid, rid = _drawn_then_revoked(world, _doc_with_closed_table(), lambda drawn: {PLOT: _unresolved(TABLE_TITLE)})
    monkeypatch.setattr(datasets, "resolve", lambda *a, **k: None)
    for ask in (render_tools.get_render, render_tools.cancel_render):
        with pytest.raises(render_tools.ToolRefusal) as refused:
            ask(world.app.config, world.user, world.grant(gid), rid)
        assert refused.value.code == "not_in_scope"
        assert REAL not in _text([refused.value.message, refused.value.extra])
