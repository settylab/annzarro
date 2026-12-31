"""Round 12: what ``render_images.without_recipe`` keeps of a PNG. Cut at IEND (the chunk's CRC is the last byte handed on) and only the chunks a
drawing needs; a truncated PNG is still handed on as far as its last whole chunk. Synthetic bytes."""
import struct

import pytest

from annzarro.tests.agent.plotspec.test_review_probe_tool11_images import (BASE, HEAD, TAIL, ZRECIPE, RECIPE, _chunk, _text, _ztext, _with)

KEPT = {
    "pHYs": struct.pack(">IIB", 2835, 2835, 1),
    "gAMA": struct.pack(">I", 45455),
    "sRGB": b"\0",
    "cHRM": b"\0" * 32,
    "sBIT": b"\x08\x08\x08",
    "bKGD": b"\0\0\0\0\0\0",
    "tRNS": b"\0\0\0\0\0\0",
}
DROPPED = {
    "tEXt_other_text": _text(key=b"Software", text=b"plotly"),
    "iTXt": _chunk(b"iTXt", b"Title\0\0\0\0\0hello"),
    "iCCP": _chunk(b"iCCP", b"p\0\0" + ZRECIPE),
    "eXIf": _chunk(b"eXIf", RECIPE),
    "tIME": _chunk(b"tIME", b"\x07\xe9\x0c\x12\0\0\0"),
    "private": _chunk(b"azRc", ZRECIPE),
    "sPLT": _chunk(b"sPLT", b"x\0\x08" + ZRECIPE),
}


@pytest.mark.parametrize("trail", [b"\0", ZRECIPE, RECIPE, b"\0" * 12, _ztext(), _chunk(b"IDAT", ZRECIPE)])
def test_everything_after_iend_is_cut_with_the_crc_of_iend_kept(trail):
    from annzarro.server.agent.render_images import without_recipe
    assert without_recipe("png", BASE + trail) == BASE


def test_iend_is_the_last_chunk_handed_on_even_when_more_chunks_follow():
    from annzarro.server.agent.render_images import without_recipe
    out = without_recipe("png", _with(_text(), after=_chunk(b"IHDR", b"\0" * 13) + TAIL))
    assert out == BASE and out.endswith(_chunk(b"IEND", b""))


@pytest.mark.parametrize("kind", sorted(KEPT))
def test_a_drawing_chunk_is_kept_byte_for_byte(kind):
    from annzarro.server.agent.render_images import without_recipe
    data = _with(_chunk(kind.encode(), KEPT[kind]))
    assert without_recipe("png", data) == data


def test_plte_is_kept_byte_for_byte():
    from annzarro.server.agent.render_images import without_recipe
    data = _with(_chunk(b"PLTE", bytes(range(9))))
    assert without_recipe("png", data) == data


@pytest.mark.parametrize("kind", sorted(DROPPED))
def test_a_chunk_a_drawing_does_not_need_is_dropped_and_the_rest_is_unchanged(kind):
    from annzarro.server.agent.render_images import without_recipe
    assert without_recipe("png", _with(DROPPED[kind])) == BASE
    both = _with(_chunk(b"pHYs", KEPT["pHYs"]), DROPPED[kind])
    assert without_recipe("png", both) == _with(_chunk(b"pHYs", KEPT["pHYs"]))


def test_a_truncated_png_is_still_handed_on_as_far_as_its_last_whole_chunk():
    from annzarro.server.agent.render_images import without_recipe
    assert without_recipe("png", HEAD + _chunk(b"pHYs", KEPT["pHYs"]) + TAIL[:20]) == HEAD + _chunk(b"pHYs", KEPT["pHYs"])
    assert without_recipe("png", HEAD) == HEAD
