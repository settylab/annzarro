"""Round 11: the words of a page and the bytes of an image, as an agent is told them for a stored set drawn or proposed without Values.
One function (``server.agent.told``) puts the shown form in place of each raw id and title in a page's text; one function
(``render_images.without_recipe``) takes the page's recipe out of what an agent reads."""
import json
import pathlib
import re
import struct
import zlib

import pytest

from annzarro.tests.agent.plotspec import store as store_module
from annzarro.tests.agent.plotspec.test_review_probe_tool9_scope import _ctx, _render, store, world  # noqa: F401  (fixtures)
from annzarro.tests.agent.plotspec.test_review_probe_tool10_scope import (CELL_A, CELL_B, PID_A, PID_B, _doc, _draw, _png_with_recipe, _stored)


def test_why_a_drawing_did_not_come_about_is_told_without_values_too():
    """The page's own sentences for a drawing it gives up (stage-host.js, draw-run.js): one that held a number would reach an agent without Values as nothing."""
    from annzarro.server.agent import told
    code = pathlib.Path(told.__file__).resolve().parents[3] / "static/js/agents"
    said = [text for name in ("stage-host.js", "draw-run.js") for _, text in re.findall(r"""(['"`])(The (?:(?!\1).)+\.)\1""", (code / name).read_text())]
    assert {text.split(":")[0].rstrip(".") for text in said} >= {"The drawing did not start", "The panel set was not opened in time", "The drawing broke off"}, said
    for text in said:
        if "(${response.status})" not in text:      # for the console alone
            assert told.without_numbers({"reason": text}) == {"reason": text}


def test_the_teller_goes_through_the_texts_of_a_record_and_tries_the_longest_first():
    """Texts only: a key, a state and a kind are the page's own words (round 14: keys were rewritten too)."""
    from annzarro.server.agent import told
    say = told.teller({"plot-ab": "P", "plot-abc": "Q", "Around cell_1": "Around <cell name>", "ab": "X", "lines": "Y", "ready": "Z"})
    assert told.record({"lines": ["see plot-ab", "see plot-abc", "Around cell_1!"], "state": "ready", "shown": 3, "total": None}, say) == \
        {"lines": ["see P", "see Q", "Around <cell name>!"], "state": "ready", "shown": 3, "total": None}
    assert say("ab") == "X" and say("cab, abc and 'ab'") == "cab, abc and 'X'", "a string under four characters is told between delimiters only"
    assert told.teller({})("plot-ab") == "plot-ab"


def _png(*chunks):
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)) + b"".join(chunk(k, b) for k, b in chunks) \
        + chunk(b"IDAT", zlib.compress(b"\0" * 14)) + chunk(b"IEND", b"")


def test_without_recipe_drops_the_recipe_chunk_in_every_text_form_and_keeps_the_rest():
    from annzarro.server.agent import render_images
    keep = (b"pHYs", b"\0\0\x0e\xc4\0\0\x0e\xc4\x01")        # a kept chunk: a text chunk of any keyword is dropped by design
    data = _png((b"tEXt", b"annzarro-recipe\0" + b'{"panel":"cell-plot-at_cell_1"}'), keep, (b"zTXt", b"annzarro-recipe\0\0" + zlib.compress(b"cell_1")),
             (b"iTXt", b"annzarro-recipe\0\0\0\0\0cell_1"))
    got = render_images.without_recipe("png", data)
    assert b"annzarro-recipe" not in got and b"cell_1" not in got and keep[1] in got
    assert render_images.sniff(got) == ("png", 2, 2) and got.endswith(data[-12:])
    assert render_images.without_recipe("png", _png(keep)) == _png(keep), "an image with no recipe is returned as it is"


def test_without_recipe_hands_on_only_what_it_can_vouch_for():
    from annzarro.server.agent import render_images
    software = (b"pHYs", b"\0\0\x0e\xc4\0\0\x0e\xc4\x01")       # a kept chunk (text chunks are dropped by design)
    whole = _png(software, (b"tEXt", b"annzarro-recipe\0cell_1"))
    prefix = _png(software)[:8 + 25 + 12 + len(software[1])]
    no_end = render_images.without_recipe("png", whole[:-12])
    assert b"cell_1" not in no_end and no_end.startswith(prefix) and b"IEND" not in no_end, "no IEND: the whole chunks that are there"
    short = render_images.without_recipe("png", whole[:len(prefix) + 8])        # a chunk header, no body
    assert short == prefix, "a chunk past the end is not handed on"
    assert render_images.without_recipe("png", b"not a png") is None


def test_without_recipe_takes_the_svg_metadata_out():
    from annzarro.server.agent import render_images
    svg = (b'<svg xmlns="http://www.w3.org/2000/svg" width="2" height="2">'
           b'<metadata id="annzarro-recipe"><annzarro:recipe xmlns:annzarro="https://annzarro.readthedocs.io/recipe">{"panel":"cell_1"}</annzarro:recipe></metadata><rect/></svg>')
    got = render_images.without_recipe("svg", svg)
    assert b"cell_1" not in got and b"<rect/>" in got and got.endswith(b"</svg>")
    assert render_images.without_recipe("jpeg", b"\xff\xd8\xff-bytes") is None, "no picture in it"


@pytest.mark.parametrize("place", ["color", "x"])
def test_a_stored_plot_that_prints_the_cell_names_is_drawn_for_an_agent_with_values_only(world, place):
    from annzarro.server.agent import renders
    doc = _doc()
    doc["view"]["layout"]["panelConfigs"][PID_A][place] = {"type": "obs", "key": "_index", "column": ""}
    name, gid = _stored(world, doc), world.agent()
    answer = _render(world, gid, name)
    assert answer["status"] == "invalid" and [f["code"] for f in answer["findings"]] == ["cell_withheld"], answer
    assert not renders.read(world.app.config)["requests"] and CELL_A not in json.dumps(answer)
    assert _render(world, world.agent(values=True), name)["status"] != "invalid"
    assert _render(world, gid, _stored(world, _doc()))["status"] != "invalid", "control: the same set without the names"


def _named_doc():
    doc = _doc()
    doc["view"]["layout"]["panelConfigs"][PID_A]["color"] = {"type": "obs", "key": "_index", "column": ""}
    return doc


@pytest.mark.parametrize("own", [False, True], ids=["a set the dataset stores", "the agent's own set"])
def test_a_drawing_of_the_cell_names_is_not_handed_to_the_page_once_values_are_off(world, own):
    """Asked for with Values, claimed after they were taken away: it ends, the agent is told why, and the next drawing goes on."""
    from annzarro.server.agent import render_tools
    gid = world.agent(values=True)
    made = _render(world, gid, _named_doc() if own else _stored(world, _named_doc()))
    assert made["status"] == "waiting_for_user", made
    assert world.page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "values": False}).status_code == 200
    world.page.post(f"renders/{made['id']}/consent")
    reply, token = world.claim(made["id"])
    assert (reply.status_code, reply.get_json().get("error"), token) == (409, "cell_named", None), reply.get_json()
    told = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert told["status"] == "failed" and "needs Values" in told["status_why"] and "cell-plot" in told["status_why"], told
    assert own or CELL_A not in json.dumps(told) and CELL_B not in json.dumps(told), "an own set's ids are what the agent wrote"
    after = _render(world, gid, _stored(world, _doc()))
    world.page.post(f"renders/{after['id']}/consent")
    assert world.claim(after["id"])[1], "control: a stored set without the names is handed out as before"


def test_a_drawing_without_the_cell_names_is_handed_out_without_reading_them(world, monkeypatch):
    """The columns and their numbers of groups settle it; the names of a large dataset take seconds, while the page waits."""
    from annzarro.agent import names_cache
    made = _render(world, world.agent(), _stored(world, _doc()))
    world.page.post(f"renders/{made['id']}/consent")
    read = []
    monkeypatch.setattr(names_cache, "names", lambda path, entity, most=None: read.append(entity) or set())
    assert world.claim(made["id"])[1] and read == []


def test_a_drawing_of_the_cell_names_is_handed_to_the_page_with_values(world):
    made = _render(world, world.agent(values=True), _stored(world, _named_doc()))
    world.page.post(f"renders/{made['id']}/consent")
    assert world.claim(made["id"])[1]


def test_a_png_with_its_recipe_in_the_store_is_read_without_it_and_the_users_copy_keeps_it(world):
    from annzarro.headless.recipe import png_text
    from annzarro.server.agent import render_tools, renders
    gid = world.agent()
    rid = _render(world, gid, _stored(world, _doc()))["id"]
    recipe = {"annzarro_recipe": 1, "panel": PID_A, "panel_set": {"view": {"subset": {"where": [{"values": [CELL_B]}]}}}}
    _draw(world, gid, rid, lambda drawn: {p: world.ok(_png_with_recipe(recipe)) for p in (PID_A, PID_B)})
    config, grant = world.app.config, world.grant(gid)
    item = render_tools.get_render(config, world.user, grant, rid)["results"][0]
    _, read = render_tools.read_resource(config, world.user, grant, item["images"][0]["uri"])
    assert png_text(read) is None and CELL_B.encode() not in read
    req = renders.find(renders.read(config), world.user, rid)
    kept, _ = renders.image_path(config, req, PID_A, "png")
    assert CELL_B in png_text(kept.read_bytes()), "the user's own copy is whole"


def test_get_render_tells_the_pages_message_notices_and_coverage_with_the_shown_id_and_title(world):
    from annzarro.server.agent import render_tools
    gid = world.agent()
    rid = _render(world, gid, _stored(world, _doc()))["id"]
    title = f"Neighbours of {CELL_A}"
    text = f"{PID_A} / {title}"
    _draw(world, gid, rid, lambda drawn: {PID_A: {"ok": False, "state": "error", "message": f"Panel {PID_A} has no plot", "reason": text,
                                                  "notices": [{"kind": "k", "text": f"{title} is empty"}],
                                                  "coverage": {"headline": f"{PID_A} shows less", "lines": [title]}},
                                          PID_B: {"ok": False, "state": "error"}})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    assert CELL_A not in json.dumps(got), got
    first = got["results"][0]
    assert first["message"].startswith("Panel ") and first["message"].endswith(" has no plot") and first["panel"] in first["message"], first["message"]
    assert first["notices"][0]["text"].endswith(" is empty") and first["coverage"]["headline"].startswith(first["panel"])


@pytest.mark.parametrize("what", ["message", "coverage", "notices"])
def test_get_proposal_with_detail_redacts_each_text_of_a_panel_record(store, monkeypatch, what):
    from annzarro.server.agent import proposal_form as form, proposal_tools, proposals
    store_module.store_set(store, _doc())
    ctx = _ctx(store, monkeypatch, False)
    rows = []
    monkeypatch.setattr(proposals, "create", lambda config, row, text, findings: rows.append(row))
    proposal_tools.propose_view(ctx, {"dataset": "plot.zarr", "set": "stored", "mode": "replace", "description": "Two.", "reason": "To see."})
    row = rows[0]
    title = f"Neighbours of {CELL_A}"
    record = {"state": "error", "message": f"Panel {PID_A} has no plot / {title}", "coverage": {"headline": f"{PID_A}: {title}", "lines": [title]},
              "notices": [{"kind": "k", "text": f"{PID_A} / {title}"}]}
    kept = form.own_result(row, form.result_body({"sha256": row["sha256"], "page": "a" * 16, "phase": "accepted", "subset": None,
                                                  "panels": {PID_A: record}}))
    assert CELL_A in json.dumps(kept["panels"]), "control: the stored record holds the raw id and title"
    row["results"] = {"accepted": {"at": 1.0, **kept}}
    said = form.public(row, "agent", now=2.0, detail=True)["result"]["panels"]
    assert CELL_A not in json.dumps(said) and said, said
    assert what in next(iter(said.values())), "the text is told, redacted, not dropped"
