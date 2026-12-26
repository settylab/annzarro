"""Review probes, round 11, area images: the recipe the page embeds in an image (plot-export.js embedRecipe: PNG ``tEXt annzarro-recipe``,
SVG ``<metadata id="annzarro-recipe">``) and what an agent reads of it (render_images.without_recipe, render_tools.read_resource).
Synthetic data only. A ``test_defect_*`` asserts the correct behaviour and fails on 4578ddc24; the others are controls and pass."""
import json
import struct
import zlib

import pytest

from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec.test_review_probe_tool10_scope import _draw, _page_recipe, _stored
from annzarro.tests.agent.plotspec.test_review_probe_tool9_scope import _quiet, _render, world  # noqa: F401  (fixtures)

CELL_A, CELL_B = "cell_7310", "cell_2718"            # names of the plot-spec test store (cell_0000..cell_8999)
PID_A, PID_B = "cell-plot-left", "cell-plot-right"   # ids and titles hold no cell name: only the subset does
SUBSET = {"where": [{"col": "_index", "op": "in", "values": [CELL_A, CELL_B]}]}
RECIPE = json.dumps({"annzarro_recipe": 1, "panel": "cell-plot-at_cell_7310", "panel_set": {"view": {"subset": SUBSET}}}, sort_keys=True).encode()
ZRECIPE = zlib.compress(RECIPE)


def _chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)


def _png(w=4, h=3):
    """A whole, decodable PNG: IHDR, one IDAT, IEND (the lane's ``png()`` helper is a signature and IHDR followed by zero bytes)."""
    raw = b"".join(b"\0" + b"\x80" * (3 * w) for _ in range(h))
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")


BASE = _png()
HEAD, TAIL = BASE[:33], BASE[33:]                    # signature + IHDR; IDAT + IEND


def _with(*chunks, after=b""):
    return HEAD + b"".join(chunks) + TAIL + after


def _text(key=b"annzarro-recipe", text=RECIPE):
    return _chunk(b"tEXt", key + b"\0" + text)


def _ztext(key=b"annzarro-recipe", text=RECIPE):
    return _chunk(b"zTXt", key + b"\0\0" + zlib.compress(text))


def _leaks(data):
    return data is not None and (CELL_A.encode() in data or ZRECIPE in data or RECIPE in data)


def _chunks(data):
    at, out = 8, []
    while at + 12 <= len(data):
        n = int.from_bytes(data[at:at + 4], "big")
        out.append(data[at + 4:at + 8])
        at += 12 + n
    return out, at


# ---- 2. PNG edge cases of without_recipe -------------------------------------------------------------------------------------------------

PNG_CASES = {
    "honest_tEXt_after_IHDR": _with(_text()),                                       # what pngWithText writes
    "zTXt": _with(_ztext()),
    "iTXt_compressed": _with(_chunk(b"iTXt", b"annzarro-recipe\0\1\0\0\0" + ZRECIPE)),
    "iTXt_plain": _with(_chunk(b"iTXt", b"annzarro-recipe\0\0\0\0\0" + RECIPE)),
    "two_recipe_chunks": _with(_text(), _ztext()),
    "split_across_two_recipe_chunks": _with(_text(text=RECIPE[:30]), _text(text=RECIPE[30:])),
    "recipe_tEXt_after_IEND": BASE + _text(),
    "recipe_zTXt_after_IEND": BASE + _ztext(),
    "recipe_before_IHDR": b"\x89PNG\r\n\x1a\n" + _text() + BASE[8:],
    "truncated_inside_recipe": (HEAD + _text())[:33 + 40],
    "truncated_after_recipe": (_with(_text()))[:-6],
    "length_beyond_file": HEAD + struct.pack(">I", 10 ** 6) + b"tEXt" + b"annzarro-recipe\0" + RECIPE + TAIL,
    "length_0xFFFFFFFF": HEAD + struct.pack(">I", 0xFFFFFFFF) + b"tEXt" + b"annzarro-recipe\0" + RECIPE + TAIL,
    "no_IEND": HEAD + _text() + BASE[33:-12],
    "keyword_with_trailing_space_zTXt": _with(_ztext(key=b"annzarro-recipe ")),
}


@pytest.mark.parametrize("case", sorted(PNG_CASES))
def test_without_recipe_hands_on_no_recipe_text(case):
    from annzarro.server.agent.render_images import without_recipe
    data = PNG_CASES[case]
    out = without_recipe("png", data)
    assert not _leaks(out), f"{case}: {out!r}"
    if out is not None:
        assert out[:8] == BASE[:8] and b"annzarro-recipe" not in out


def test_control_the_honest_recipe_is_cut_and_the_rest_is_kept_byte_for_byte():
    from annzarro.server.agent.render_images import sniff, without_recipe
    out = without_recipe("png", PNG_CASES["honest_tEXt_after_IHDR"])
    assert out == BASE and sniff(out) == ("png", 4, 3)
    kinds, end = _chunks(out)
    assert kinds == [b"IHDR", b"IDAT", b"IEND"] and end == len(out)


def test_control_a_non_png_under_png_is_not_handed_on():
    from annzarro.server.agent.render_images import without_recipe
    assert without_recipe("png", b"GIF89a" + RECIPE) is None
    assert without_recipe("png", b"") is None


def test_control_a_png_without_a_recipe_is_unchanged():
    from annzarro.server.agent.render_images import without_recipe
    assert without_recipe("png", BASE) == BASE
    keep = _with(_chunk(b"pHYs", struct.pack(">IIB", 2835, 2835, 1)))      # round 12: a text chunk is no longer kept (was tEXt Software); a drawing chunk is
    assert without_recipe("png", keep) == keep


def test_characterise_a_truncated_png_is_cut_to_signature_and_ihdr():
    """Not a leak: a PNG cut inside its first chunk after IHDR is handed on as 33 bytes (no IDAT, no IEND), an image no viewer draws."""
    from annzarro.server.agent.render_images import without_recipe
    out = without_recipe("png", PNG_CASES["length_0xFFFFFFFF"])
    assert out == HEAD


# what a page that is not the honest one could upload (the upload is a page route: renders.put_panel behind guard.page_guard, the claim token)
MALFORMED = {
    "bytes_after_IEND_compressed": BASE + ZRECIPE,
    "zTXt_after_IEND_other_keyword": BASE + _ztext(key=b"Comment"),
    "zTXt_uppercase_keyword": _with(_ztext(key=b"Annzarro-Recipe")),
    "tEXt_uppercase_keyword": _with(_text(key=b"ANNZARRO-RECIPE")),
    "zTXt_other_keyword": _with(_ztext(key=b"Comment")),
    "private_chunk_type": _with(_chunk(b"azRc", ZRECIPE)),
    "split_second_half_under_other_keyword": _with(_text(text=RECIPE[:30]), _text(key=b"Comment", text=RECIPE[30:])),
}


def test_defect_bytes_after_iend_are_handed_on():
    """render_images.py _png_without_recipe: ``if kind == b"IEND": out.append(data[at:])``. Its own rule for a short PNG is that "what follows
    cannot be vouched for, so it is not handed on"; what follows IEND is handed on as it is, and a compressed recipe there survives the final
    ``RECIPE_KEY in data`` test. Not producible by the honest page (pngWithText stops at IEND)."""
    from annzarro.server.agent.render_images import without_recipe
    for case in ("bytes_after_IEND_compressed", "zTXt_after_IEND_other_keyword"):
        out = without_recipe("png", MALFORMED[case])
        assert out is None or not out[len(BASE):], f"{case}: {len(out) - len(BASE)} bytes after IEND handed on (compressed recipe: {ZRECIPE in out})"


@pytest.mark.parametrize("case", ["zTXt_uppercase_keyword", "tEXt_uppercase_keyword", "zTXt_other_keyword", "private_chunk_type",
                                  "split_second_half_under_other_keyword"])
def test_a_recipe_under_another_keyword_or_chunk_type_is_not_handed_on(case):
    """Round 12 (was a characterisation that such a recipe is handed on): only the chunks a drawing needs are kept, so no keyword or private type
    carries a recipe through."""
    from annzarro.server.agent.render_images import without_recipe
    out = without_recipe("png", MALFORMED[case])
    assert out == BASE


# ---- 3. SVG ------------------------------------------------------------------------------------------------------------------------------

NS = b"https://annzarro.readthedocs.io/recipe"
SVG_HONEST = (b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><metadata id="annzarro-recipe"><annzarro:recipe xmlns:annzarro="'
              + NS + b'">' + RECIPE.replace(b"&", b"&amp;") + b"</annzarro:recipe></metadata><rect/></svg>")


def test_control_the_svg_recipe_as_the_page_writes_it_is_cut():
    from annzarro.server.agent.render_images import without_recipe
    out = without_recipe("svg", SVG_HONEST)
    assert out == b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect/></svg>'


@pytest.mark.parametrize("variant", ["svg:metadata", "METADATA"])
def test_control_a_prefixed_or_uppercase_metadata_with_the_id_is_refused(variant):
    from annzarro.server.agent.render_images import without_recipe
    assert without_recipe("svg", SVG_HONEST.replace(b"metadata", variant.encode())) is None


def test_characterise_an_svg_recipe_without_the_key_string_is_handed_on():
    """A ``<metadata>`` with no ``annzarro-recipe`` id and another prefix for the namespace (or nested metadata before it) keeps the recipe:
    the pattern needs ``annzarro[:-]recipe`` before the first ``</metadata>``. Not reachable: an svg needs Values at render and at upload
    (renders.create and renders.put_panel ``values_scope_needed``), and ``agent_view`` is made only without Values."""
    from annzarro.server.agent.render_images import without_recipe
    nested = b'<svg><metadata><metadata>x</metadata><az:recipe xmlns:az="' + NS + b'">' + RECIPE + b"</az:recipe></metadata></svg>"
    assert RECIPE in without_recipe("svg", nested)


def test_control_an_svg_is_never_drawn_for_an_agent_view_request(world):
    from annzarro.server.agent import render_tools
    gid = world.agent()
    with pytest.raises(render_tools.ToolRefusal) as refused:
        _render(world, gid, _stored(world, _doc()), formats=["png", "svg"])
    assert refused.value.code == "values_scope_needed"


# ---- 1. routes: one place, and the decision's time ------------------------------------------------------------------------------------

def _doc():
    return cm.panel_set("story", {PID_A: {"id": PID_A, **cm.umap(), "title": "Left"}, PID_B: {"id": PID_B, **cm.umap(), "title": "Right"}},
                        subset=SUBSET)


def _recipe_png(panel, drawn):
    return _with(_text(text=json.dumps(_page_recipe(panel, drawn), sort_keys=True).encode()))


def _revoke_values(world, gid):
    assert world.page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "values": False}).status_code == 200
    from annzarro.server.agent import datasets
    assert not datasets.values_allowed(world.app.config, world.grant(gid), "a.zarr")


def _read_all(world, gid, rid):
    from annzarro.server.agent import render_tools
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    return got, [(i["uri"], i["bytes"], render_tools.read_resource(world.app.config, world.user, world.grant(gid), i["uri"])[1])
                 for r in got["results"] for i in r["images"]]


def test_control_without_values_every_image_read_has_no_recipe_and_is_a_whole_png(world):
    from annzarro.server.agent import render_tools
    gid = world.agent()
    rid = _render(world, gid, _stored(world, _doc()))["id"]
    _draw(world, gid, rid, lambda drawn: {p: world.ok(_recipe_png(p, drawn)) for p in (PID_A, PID_B)})
    got, images = _read_all(world, gid, rid)
    assert CELL_A not in json.dumps(got) and len(images) == 2
    for _, _, data in images:
        assert CELL_A.encode() not in data and b"annzarro-recipe" not in data and data == BASE
    # the inline route (MCP tools/call attachments) is the same function
    inline = render_tools.inline_image(world.app.config, world.user, world.grant(gid), {"uri": images[0][0]})
    import base64
    assert base64.b64decode(inline["data"]) == BASE


def test_control_a_check_drawing_s_inline_images_and_layout_have_no_recipe(world):
    import base64
    from annzarro.server.agent import render_tools
    gid = world.agent()
    rid = _render(world, gid, _stored(world, _doc()), purpose="check")["id"]
    _draw(world, gid, rid, lambda drawn: {PID_A: world.ok(_recipe_png(PID_A, drawn)), PID_B: world.ok(_recipe_png(PID_B, drawn)),
                                          "layout": world.ok(_recipe_png(None, drawn))})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    inline = got["_inline"]
    assert [i["panel"] for i in inline][-1] == "layout" and len(inline) == 3, inline
    for item in inline:
        data = base64.b64decode(render_tools.inline_image(world.app.config, world.user, world.grant(gid), item)["data"])
        assert CELL_A.encode() not in data and data == BASE, item


def test_defect_get_render_tells_the_size_of_the_image_with_its_recipe(world):
    """render_tools.py get_render: ``images[].bytes`` is the stored size (renders.put_panel ``files[fmt]["bytes"]``), the agent reads the
    stripped image: the difference is the length of the recipe chunk (12 + 16 + the JSON of the view, which grows with the subset's names)."""
    gid = world.agent()
    rid = _render(world, gid, _stored(world, _doc()))["id"]
    _draw(world, gid, rid, lambda drawn: {p: world.ok(_recipe_png(p, drawn)) for p in (PID_A, PID_B)})
    _, images = _read_all(world, gid, rid)
    said = [(told, len(data)) for _, told, data in images]
    assert all(t == n for t, n in said), f"get_render says bytes {[t for t, _ in said]}, the agent reads {[n for _, n in said]}"


@pytest.mark.parametrize("when", ["before_the_draw", "after_the_draw"])
def test_defect_values_revoked_the_image_still_hands_the_subset_cell_names(world, when):
    """agent_view is decided once, in renders.create (split_shown of the check's ``shown``, made only when Values were off then); read_resource
    tests the stored ``req.get("agent_view")``, not the grant's Values now. A drawing asked WITH Values whose Values the user then turns off
    is read with its whole recipe: the subset's cell names, which no reply had told the agent (ids and titles hold none)."""
    gid = world.agent(values=True)
    made = _render(world, gid, _stored(world, _doc()))
    assert "id" in made and CELL_A not in json.dumps(made), "control: the render reply names no cell"
    rid = made["id"]
    if when == "before_the_draw":
        _revoke_values(world, gid)
    _draw(world, gid, rid, lambda drawn: {p: world.ok(_recipe_png(p, drawn)) for p in (PID_A, PID_B)})
    if when == "after_the_draw":
        _revoke_values(world, gid)
    _, images = _read_all(world, gid, rid)
    leaked = [uri for uri, _, data in images if CELL_A.encode() in data]
    assert not leaked, f"Values off, read_resource hands the recipe with the subset's cell names: {leaked}"


@pytest.mark.parametrize("when", ["before_the_draw", "after_the_draw"])
def test_defect_values_revoked_get_render_still_tells_the_subset_cell_names(world, when):
    """The same decision for the reply: get_render's ``view = req.get("agent_view")`` is None, so it tells ``subset`` (the page's applied filter)
    and the document."""
    gid = world.agent(values=True)
    rid = _render(world, gid, _stored(world, _doc()))["id"]
    if when == "before_the_draw":
        _revoke_values(world, gid)
    _draw(world, gid, rid, lambda drawn: {p: world.ok(_recipe_png(p, drawn), subset={"requested": SUBSET, "applied": SUBSET, "n": 2, "n_total": 9000})
                                          for p in (PID_A, PID_B)})
    if when == "after_the_draw":
        _revoke_values(world, gid)
    got, _ = _read_all(world, gid, rid)
    assert CELL_A not in json.dumps(got), f"Values off, get_render tells the subset: {json.dumps(got['results'][0].get('subset'))[:200]}"


def test_control_with_values_the_image_keeps_its_recipe(world):
    gid = world.agent(values=True)
    rid = _render(world, gid, _stored(world, _doc()))["id"]
    _draw(world, gid, rid, lambda drawn: {p: world.ok(_recipe_png(p, drawn)) for p in (PID_A, PID_B)})
    _, images = _read_all(world, gid, rid)
    assert all(CELL_A.encode() in data and b"annzarro-recipe" in data for _, _, data in images)


def test_control_an_inline_set_without_values_keeps_its_recipe_of_the_agents_own_text(world):
    """A set the agent passes is its own text (check_document ``stored`` False: no ``shown``, no ``agent_view``): the recipe is handed on."""
    gid = world.agent()
    document = _doc()
    document["view"]["subset"] = {"n": 100, "seed": 0}          # an agent's own set names no cell without Values
    made = _render(world, gid, document)
    assert made.get("panels") and all("handle" not in p for p in made["panels"]), made.get("panels")
    _draw(world, gid, made["id"], lambda drawn: {p: world.ok(_recipe_png(p, drawn)) for p in (PID_A, PID_B)})
    _, images = _read_all(world, gid, made["id"])
    assert all(b"annzarro-recipe" in data for _, _, data in images)
