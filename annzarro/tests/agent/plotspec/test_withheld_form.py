"""The withheld form of a stored drawing or proposal (round 14, ruling B): made once when it is stored, applied when the page's words arrive, chosen at
each answer. Synthetic data only (the plot-spec fixture store: cells ``cell_0000``..``cell_8999``)."""
import base64
import json
import unicodedata

import pytest

from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec.test_review_probe_tool9_scope import REAL, _quiet, _render, world  # noqa: F401  (fixtures)
from annzarro.tests.agent.plotspec.test_review_probe_tool10_scope import _draw
from annzarro.tests.agent.plotspec.test_review_probe_tool11_images import _recipe_png, _revoke_values
from annzarro.tests.agent.plotspec.test_review_probe_tool11_texts import PLOT, TABLE_TITLE, _doc_with_closed_table, _stored, _unresolved

FOCUS = f"The focused cell {REAL} is not among the cells shown."


def _text(value):
    return json.dumps(value, ensure_ascii=False)


def _doc(title="UMAP", **view):
    doc = cm.panel_set("p", {PLOT: {"id": PLOT, **cm.umap(), "title": title}})
    doc["view"].update(view)
    return doc


def _values(world, gid, on):
    if not on:
        return _revoke_values(world, gid)
    assert world.page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "values": True}).status_code == 200


def _get(world, gid, rid):
    from annzarro.server.agent import render_tools
    return render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)


def _says(text, **more):
    return {"ok": False, "state": "nodata", "message": text, "reason": text, "notices": [{"kind": "focus", "level": "notice", "text": text, "origin": "tag"}], **more}


def _asked(world, doc, values=True, **more):
    gid = world.agent(values=values)
    made = _render(world, gid, _stored(world, doc), **more)
    assert "id" in made, made
    return gid, made["id"]


# ---- every string of the document -----------------------------------------------------------------------------------------------------------

NAME = f"near {REAL}"


def _axis_label():
    doc = _doc_with_closed_table(table_title="Types")
    doc["view"]["layout"]["panelConfigs"]["cell-plot-shut"] = {"id": "cell-plot-shut", **cm.umap(), "title": "UMAP 2", "xLabel": NAME}
    return doc, NAME


def _constants():
    return _doc(constants={"focusedCell": REAL}), REAL


def _filter_value():
    return _doc(subset={"where": [{"col": "_index", "op": "in", "values": [REAL]}]}), REAL


def _color_map_key():
    doc = _doc()
    doc["view"]["layout"]["panelConfigs"][PLOT]["colorMap"] = {NAME: "#112233"}
    return doc, NAME


def _set_name():
    return {**_doc(), "name": NAME}, NAME


def _set_description():
    return {**_doc(), "description": NAME}, NAME


def _group_and_expression():
    doc = _doc()
    doc["view"]["layout"]["panelConfigs"]["cell-grouping-g"] = {
        "id": "cell-grouping-g", "version": 1, "title": "Groups", "groups": [{"name": NAME, "expression": f"_index == '{REAL}'"}]}
    return doc, NAME


@pytest.mark.parametrize("build", [_constants, _filter_value, _color_map_key, _axis_label, _set_name, _set_description, _group_and_expression],
                         ids=lambda f: f.__name__.strip("_"))
def test_make_pairs_every_string_of_the_document_wherever_it_stands(build):
    from annzarro.server.agent import told
    doc, raw = build()
    pairs = told.make(doc, lambda s: s.replace(REAL, "<cell name>") if isinstance(s, str) else s)["pairs"]
    assert pairs[raw] == raw.replace(REAL, "<cell name>"), sorted(pairs)


@pytest.mark.parametrize("build", [_constants, _filter_value], ids=lambda f: f.__name__.strip("_"))
def test_a_page_that_quotes_a_string_of_the_document_is_told_without_it(world, build):
    doc, raw = build()
    gid, rid = _asked(world, doc)
    _draw(world, gid, rid, lambda drawn: {PLOT: _says(f"The focused cell {raw} is not among the cells shown.")})
    assert REAL in _text(_get(world, gid, rid)), "control: raw with Values"
    _values(world, gid, False)
    got = _get(world, gid, rid)
    assert REAL not in _text(got), got
    assert got["results"][0]["message"] == FOCUS.replace(REAL, "<cell name>")


# ---- the page's ways to write a string -------------------------------------------------------------------------------------------------------

ODD = f"Près de <{REAL}> & 'co'"


@pytest.mark.parametrize("written", [
    ODD, unicodedata.normalize("NFD", ODD), "Près de &lt;cell_0042&gt; &amp; &#39;co&#39;", "Près de &lt;cell_0042&gt; &amp; &#x27;co&#x27;",
    json.dumps(ODD)[1:-1], ODD[:15] + "…", ODD[:10] + "…" + ODD[-6:], ODD[:14] + "..."],
    ids=["as_it_is", "nfd", "html_39", "html_x27", "json", "cut_at_the_end", "cut_in_the_middle", "cut_with_dots"])
def test_a_string_is_told_however_the_page_wrote_it(written):
    from annzarro.server.agent import told
    say = told.teller({ODD: "<free text 1>", REAL: "<cell name>"})
    assert say(f"Panel {written} is closed.") == "Panel <free text 1> is closed."


def test_a_long_text_is_left_out_by_a_fixed_sentence_and_the_others_are_told():
    from annzarro.server.agent import told
    say = told.teller({REAL: "<cell name>"})
    got = told.record({"message": f"{REAL} " * 1000, "reason": FOCUS}, say)
    assert got == {"message": told.LEFT_OUT, "reason": FOCUS.replace(REAL, "<cell name>")}


def test_a_word_the_server_does_not_know_is_dropped_from_the_withheld_form_only():
    from annzarro.server.agent import told
    say = told.teller({REAL: "<cell name>"})
    said = {"state": REAL, "annzarro": "0.10.0", "coverage": {"unit": "cells", "shown": 3, "role": f"x {REAL}", "gaps": [{"reason": "filtered", "names": [REAL], "count": 2}]}}
    assert told.record(said, say) == {"annzarro": "0.10.0", "coverage": {"unit": "cells", "shown": 3, "gaps": [{"reason": "filtered", "count": 2}]}}


def test_free_text_mode_changes_no_key_state_or_kind_and_the_coverage_stays_readable():
    """The cell names cannot be read: every free text is rewritten, so pairs can hold the words of the page."""
    from annzarro.server.agent import told
    say = told.teller({w: "<free text 1>" for w in ("ready", "cells", "coverage", "shown", "lines", "info", "UMAP", "of", "filtered")})
    said = {"state": "ready", "coverage": {"shown": 3, "total": 9, "unit": "cells", "headline": "3 of 9 cells", "lines": ["6 filtered by 'UMAP'"],
                                           "gaps": [{"reason": "filtered", "count": 6}]}, "notices": [{"kind": "memory", "level": "info", "text": "ready"}]}
    got = told.record(said, say)
    assert got["coverage"] == {**said["coverage"], "lines": ["6 filtered by '<free text 1>'"]} and got["state"] == "ready", got
    assert got["notices"][0]["kind"] == "memory" and got["notices"][0]["level"] == "info"


# ---- the choice follows the grant --------------------------------------------------------------------------------------------------------------

def test_values_off_then_on_then_off_is_told_as_the_grant_is_at_each_answer(world):
    gid, rid = _asked(world, _doc_with_closed_table(), values=False)
    _draw(world, gid, rid, lambda drawn: {PLOT: _unresolved(TABLE_TITLE)})
    seen = []
    for on in (False, True, False):
        if on or seen:
            _values(world, gid, on)
        got = _get(world, gid, rid)
        seen.append((REAL in _text(got), "python" in got["results"][0]))
    assert seen == [(False, False), (True, True), (False, False)]


def test_a_page_that_posts_after_values_went_off_is_told_withheld(world):
    from annzarro.tests.server.test_agent_renders import CLAIM
    gid, rid = _asked(world, _doc_with_closed_table())
    assert world.page.post(f"renders/{rid}/consent").status_code == 200
    reply, token = world.claim(rid)
    assert REAL in _text(reply.get_json()["document"]), "control: claimed with Values on, the page draws the set's own titles"
    _values(world, gid, False)
    status = world.put(rid, token, PLOT, _unresolved(TABLE_TITLE)).status_code
    world.page.post(f"renders/{rid}/done", {}, headers={CLAIM: token})
    assert REAL not in _text(_get(world, gid, rid)), status


def test_the_titles_the_page_draws_are_chosen_when_it_claims(world):
    gid, rid = _asked(world, _doc(f"Around {REAL}"))
    _values(world, gid, False)
    drawn = _draw(world, gid, rid, lambda drawn: {PLOT: _says("Nothing.")})
    assert drawn["view"]["layout"]["panelConfigs"][PLOT]["title"] == "Around <cell name>"


def test_a_failed_and_then_cancelled_request_tells_the_page_sentence_without_the_name(world):
    from annzarro.server.agent import render_tools
    gid, rid = _asked(world, _doc(constants={"focusedCell": REAL}))
    _draw(world, gid, rid, lambda drawn: {PLOT: _says(FOCUS)})
    assert REAL in _get(world, gid, rid)["status_why"], "control: raw with Values"
    _values(world, gid, False)
    cancelled = render_tools.cancel_render(world.app.config, world.user, world.grant(gid), rid)
    assert cancelled["status_why"] == _get(world, gid, rid)["status_why"] == FOCUS.replace(REAL, "<cell name>")


def test_values_taken_away_between_the_answer_and_its_images_attach_no_recipe(world, monkeypatch):
    """The answer was told raw; each attached image is the picture alone, before and after."""
    from annzarro.headless.recipe import png_text
    from annzarro.server.agent import render_tools, renders
    gid, rid = _asked(world, _doc(f"Around {REAL}"), purpose="check")
    _draw(world, gid, rid, lambda drawn: {PLOT: world.ok(_recipe_png(PLOT, drawn))})
    item = _get(world, gid, rid)["_inline"][0]
    raw = base64.b64decode(render_tools.inline_image(world.app.config, world.user, world.grant(gid), item)["data"])
    assert png_text((renders.root_dir(world.app.config) / rid / f"{PLOT}.png").read_bytes()), "control: the page wrote one, and the user's own copy keeps it"
    _values(world, gid, False)
    data = base64.b64decode(render_tools.inline_image(world.app.config, world.user, world.grant(gid), item)["data"])
    assert data == raw and REAL.encode() not in data and not png_text(data)


def test_a_raw_id_is_no_address_while_withheld_and_a_handle_is_one_in_either(world):
    from annzarro.server.agent import render_tools
    pid = f"cell-plot-at_{REAL}"
    gid, rid = _asked(world, cm.panel_set("p", {pid: {"id": pid, **cm.umap(), "title": "UMAP"}}))
    _draw(world, gid, rid, lambda drawn: {pid: world.ok(_recipe_png(pid, drawn))})

    def read(panel):
        try:
            return render_tools.read_resource(world.app.config, world.user, world.grant(gid), f"annzarro-render://{rid}/{panel}.png")[0]
        except render_tools.ToolRefusal as refusal:
            return refusal.code
    assert (read(pid), read("p0")) == ("image/png", "image/png")
    _values(world, gid, False)
    assert (read(pid), read("p0"), read("cell-plot-at_cell_0043")) == ("not_found", "image/png", "not_found")


# ---- records with no withheld form ----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("stored", [True, None], ids=["form_not_made", "earlier_version"])
def test_a_drawing_without_a_withheld_form_is_withheld_in_full_and_says_so(world, stored):
    from annzarro.server.agent import render_tools, renders, told
    pid = f"cell-plot-at_{REAL}"
    gid, rid = _asked(world, cm.panel_set("p", {pid: {"id": pid, **cm.umap(), "title": f"Around {REAL}"}}))
    _draw(world, gid, rid, lambda drawn: {pid: {**world.ok(_recipe_png(pid, drawn)), "message": FOCUS, "notices": [{"kind": "focus", "text": FOCUS}]}})

    def age(data):
        row = data["requests"][rid] if "requests" in data else data["renders"][rid]
        row.pop("withheld"), row.pop("why_withheld", None)
        if stored is None:
            row.pop("stored")
        else:
            row["withheld"] = None
        for got in row["results"].values():
            got.pop("withheld")
    renders.update(world.app.config, age)
    _values(world, gid, False)
    got = _get(world, gid, rid)
    assert REAL not in _text(got) and told.NO_FORM in got["status_why"]
    result = got["results"][0]
    assert (result["panel"], result["title"], result["message"], result["notices"], result["recipe"], got["status"]) == ("p0", "", "", None, "none", "done")
    data = render_tools.read_resource(world.app.config, world.user, world.grant(gid), result["images"][0]["uri"])[1]
    assert REAL.encode() not in data


def test_a_form_that_cannot_be_made_does_not_stop_the_drawing(world, monkeypatch):
    from annzarro.agent import check
    from annzarro.server.agent import told
    monkeypatch.setattr(check, "stored_redaction", lambda checked: 1 / 0)
    gid, rid = _asked(world, _doc(f"Around {REAL}"))
    _values(world, gid, False)
    got = _get(world, gid, rid)
    assert got["panels"][0]["id"] == "p0" and told.NO_FORM in got["status_why"] and REAL not in _text(got)


# ---- proposals through their own store --------------------------------------------------------------------------------------------------------------

def _ctx(world, gid):
    from annzarro.server.agent import tools
    return tools.Context(world.app.config, world.grant(gid), False, "127.0.0.1")


def _proposed(world, doc, values=True):
    from annzarro.server.agent import tools
    gid = world.agent(images="on", values=values)          # with Images the agent is told the page's words, not only the states
    made = tools.call(_ctx(world, gid), "propose_view", {"dataset": "a.zarr", "set": _stored(world, doc), "mode": "replace", "description": "One.", "reason": "To see."})
    return gid, made["proposal"], made["sha256"]


def _report(world, pid, sha, phase, text):
    from annzarro.server.agent import proposal_form as form, proposals
    body = form.result_body({"sha256": sha, "page": "a" * 16, "dataset": "a.zarr", "phase": phase, "subset": None, "panels": {PLOT: {"state": "ready", "message": text}}})
    assert proposals.result(world.app.config, world.user, pid, body)


def test_a_proposal_whose_result_arrives_in_two_steps_is_told_by_the_grant_of_each_answer(world):
    from annzarro.server.agent import proposal_tools, proposals
    gid, pid, sha = _proposed(world, _doc(constants={"focusedCell": REAL}))
    _report(world, pid, sha, "preview", FOCUS)
    first = proposal_tools.get_proposal(_ctx(world, gid), {"proposal": pid})["result"]
    assert first["phase"] == "preview" and first["panels"][PLOT]["message"] == FOCUS, "control: raw with Values"
    proposals.accept(world.app.config, world.user, pid, sha, "a" * 16, opened="a.zarr")
    _values(world, gid, False)
    world.now += 1
    _report(world, pid, sha, "accepted", f"Now {FOCUS}")
    said = proposal_tools.get_proposal(_ctx(world, gid), {"proposal": pid})
    assert said["result"]["phase"] == "accepted" and REAL not in _text(said), said
    assert said["result"]["panels"][PLOT]["message"] == f"Now {FOCUS}".replace(REAL, "<cell name>")
    row = proposals.find(proposals.read(world.app.config), world.user, pid)
    assert "pairs" not in row["withheld"], "the index holds only the panels' names; the pairs are beside the document"
    assert row["results"]["accepted"]["withheld"][PLOT]["message"] == f"Now {FOCUS}".replace(REAL, "<cell name>")


# ---- an answer opens no dataset and makes no redaction ------------------------------------------------------------------------------------------------

def test_no_answer_about_a_stored_record_reads_the_dataset_or_makes_a_redaction(world, monkeypatch):
    from annzarro.agent import check
    from annzarro.agent.plotspec import redact
    from annzarro.server.agent import proposal_tools, render_tools
    gid, rid = _asked(world, _doc_with_closed_table())
    _draw(world, gid, rid, lambda drawn: {PLOT: {**world.ok(_recipe_png(PLOT, drawn)), **{k: v for k, v in _unresolved(TABLE_TITLE).items() if k == "notices"}}})
    pgid, pid, sha = _proposed(world, _doc(constants={"focusedCell": REAL}))
    _report(world, pid, sha, "preview", FOCUS)
    for g in (gid, pgid):
        _values(world, g, False)

    hits = []          # counted, not only raised: a caller may catch what is raised

    def trap(*a, **k):
        hits.append(1)
        raise AssertionError("an answer read the dataset or made a redaction")
    monkeypatch.setattr(check.DatasetFacts, "read", trap)
    monkeypatch.setattr(redact, "redactor", trap)
    with pytest.raises(render_tools.ToolRefusal):
        _render(world, world.agent(), "stored")
    assert hits, "control: the trap is on the path that stores a record"
    hits.clear()
    config, grant = world.app.config, world.grant(gid)
    got = render_tools.get_render(config, world.user, grant, rid)
    out = [got, render_tools.wait_for_render(config, world.user, grant, rid, sleep=lambda s: None), render_tools.cancel_render(config, world.user, grant, rid)]
    data = render_tools.read_resource(config, world.user, grant, got["results"][0]["images"][0]["uri"])[1]
    ticks = iter(range(0, 10_000, 5))
    out += [proposal_tools.get_proposal(_ctx(world, pgid), {"proposal": pid}),
            proposal_tools.wait_for_decision(_ctx(world, pgid), {"proposal": pid}, clock=lambda: next(ticks), sleep=lambda s: None)]
    assert not hits
    assert REAL not in _text(out) and REAL.encode() not in data
    assert "<cell name>" in _text(out[0]["results"]) and "<cell name>" in _text(out[3]["result"]), "the words are told, not dropped"


def test_the_names_of_the_moment_it_was_stored_are_used(world):
    """The dataset's cells are renamed after the drawing was asked: the title still holds the name it held then."""
    import numpy as np
    import zarr
    gid, rid = _asked(world, _doc_with_closed_table())
    root = zarr.open_group(world.path, mode="r+")
    index = root["obs"].attrs["_index"]
    names = root["obs"][index]
    names[:] = np.array([f"renamed_{i}" for i in range(names.shape[0])], dtype=object)          # zarr 2 takes no list here
    assert names[42] == "renamed_42", "control: the dataset no longer holds the name"
    _draw(world, gid, rid, lambda drawn: {PLOT: _unresolved(TABLE_TITLE)})
    _values(world, gid, False)
    assert REAL not in _text(_get(world, gid, rid))
