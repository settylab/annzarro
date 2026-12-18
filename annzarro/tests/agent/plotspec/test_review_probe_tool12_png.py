"""Review probes, round 12, area PNG: the allowlist of ``render_images._png_without_recipe`` (IHDR PLTE IDAT IEND tRNS gAMA cHRM sRGB pHYs
bKGD sBIT, cut at IEND, a truncated PNG kept to its last whole chunk). Synthetic bytes only.

The threat model is the page's OWN recipe (plot-export.js pngWithText writes exactly one ``tEXt annzarro-recipe`` chunk after IHDR; a canvas
PNG holds no other text). Cases where a kept chunk carries free text need a writer that is not the honest page: they are characterised
(``test_characterise_*``) and pass, so a later change of the behaviour is seen; none is a defect of the honest path."""
import struct
import zlib

import pytest

from annzarro.tests.agent.plotspec.test_review_probe_tool11_images import (BASE, HEAD, TAIL, RECIPE, ZRECIPE, _chunk, _text, _with)

SIG = b"\x89PNG\r\n\x1a\n"
SECRET = b"cell_7310 SAMPLE03_PATIENT12_AAACCTGAGAAACCAT-1"


def _wr(fmt, data):
    from annzarro.server.agent.render_images import without_recipe
    return without_recipe(fmt, data)


# ---- controls: the honest page --------------------------------------------------------------------------------------------------------

def test_control_the_honest_page_png_loses_only_its_recipe_chunk():
    honest = HEAD + _text() + TAIL                       # pngWithText: the recipe right after IHDR
    assert _wr("png", honest) == BASE


def test_control_a_png_with_no_recipe_is_byte_identical():
    data = _with(_chunk(b"pHYs", struct.pack(">IIB", 2835, 2835, 1)), _chunk(b"sRGB", b"\0"), _chunk(b"gAMA", struct.pack(">I", 45455)))
    assert _wr("png", data) == data


@pytest.mark.parametrize("kind", [b"tEXT", b"Text", b"teXt", b"Idat", b"idat", b"IDAt", b"pHys", b"PHYS", b"IEND"[::-1], b"\xc9DAT", b"ID\0T"])
def test_control_a_type_that_differs_from_the_allowlist_by_case_or_byte_is_dropped(kind):
    assert _wr("png", _with(_chunk(kind, SECRET))) == BASE


@pytest.mark.parametrize("junk", [b"x" * 3, SECRET, b"\0\0\0\0", RECIPE])
def test_control_bytes_before_the_signature_refuse_the_image(junk):
    assert _wr("png", junk + BASE) is None


def test_control_a_text_chunk_between_signature_and_ihdr_is_dropped():
    assert _wr("png", SIG + _text() + BASE[8:]) == BASE


def test_control_free_bytes_between_signature_and_ihdr_cut_the_image_to_its_signature():
    """Bytes that are no chunk read as a chunk length past the end: nothing after them is handed on (no leak; the image is broken)."""
    out = _wr("png", SIG + SECRET + BASE[8:])
    assert out == SIG


def test_control_a_duplicated_ihdr_is_kept_and_carries_no_text():
    data = _with(_chunk(b"IHDR", BASE[16:29]))
    assert _wr("png", data) == data


def test_control_a_bad_crc_does_not_matter_for_what_is_dropped():
    bad = _text()[:-4] + b"\0\0\0\0"
    assert _wr("png", HEAD + bad + TAIL) == BASE


@pytest.mark.parametrize("cut", ["in_length", "in_type", "in_data", "in_crc"])
def test_control_a_png_cut_inside_the_recipe_chunk_hands_on_only_the_whole_chunks_before(cut):
    rec = _text()
    at = {"in_length": 2, "in_type": 6, "in_data": 8 + 40, "in_crc": len(rec) - 2}[cut]
    assert _wr("png", HEAD + rec[:at]) == HEAD


@pytest.mark.parametrize("length", [0xFFFFFFFF, 0x80000000, 0x7FFFFFFF, len(TAIL) + 1])
def test_control_an_oversized_length_cuts_there(length):
    data = HEAD + struct.pack(">I", length) + b"tEXt" + b"annzarro-recipe\0" + RECIPE + TAIL
    assert _wr("png", data) == HEAD


def test_control_an_ihdr_with_an_oversized_length_leaves_only_the_signature():
    data = SIG + struct.pack(">I", 1 << 20) + BASE[12:] + _text()
    assert _wr("png", data) == SIG


@pytest.mark.parametrize("data", [b"", SIG, SIG[:7], SIG + b"\0" * 11])
def test_control_empty_signature_only_and_short_inputs_hand_on_no_text(data):
    out = _wr("png", data)
    assert out in (None, SIG)


@pytest.mark.parametrize("fmt,data", [("png", b"\xff\xd8\xff\xe0" + SECRET), ("png", b"RIFF\0\0\0\0WEBPVP8 " + SECRET),
                                      ("png", b"<svg xmlns='http://www.w3.org/2000/svg'/>"), ("png", b"%PDF-1.4 " + SECRET)])
def test_control_a_non_png_under_the_png_format_is_refused(fmt, data):
    assert _wr(fmt, data) is None


def test_control_jpeg_and_webp_are_refused_when_they_carry_the_key_and_otherwise_passed_unchanged():
    jpeg = b"\xff\xd8\xff\xe1\0\x10Exif\0\0" + SECRET + b"\xff\xd9"
    assert _wr("jpeg", jpeg) == jpeg                    # the page writes no recipe into a JPEG: unchanged by design
    assert _wr("jpeg", jpeg + b"annzarro-recipe") is None


# ---- a kept chunk type is kept only at its standard length, and an IDAT only up to the end of its deflate stream -------------------------

def _ihdr(colour, depth=8):
    return _chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 3, depth, colour, 0, 0, 0))


def _png_of(colour, *chunks, depth=8):
    raw = zlib.compress(b"\0" * 64)
    return SIG + _ihdr(colour, depth) + b"".join(chunks) + _chunk(b"IDAT", raw) + _chunk(b"IEND", b""), raw


@pytest.mark.parametrize("kind,size", [(b"pHYs", 9), (b"sRGB", 1), (b"gAMA", 4), (b"cHRM", 32)])
def test_a_fixed_size_chunk_is_kept_at_its_size_and_dropped_at_any_other(kind, size):
    ok = _chunk(kind, bytes(size))
    assert _wr("png", _with(ok)) == _with(ok)
    for n in (size - 1, size + 1, 200 * len(SECRET)):
        assert _wr("png", _with(_chunk(kind, (SECRET * 200)[:n]))) == BASE


@pytest.mark.parametrize("colour,sbit,bkgd,trns", [(0, 1, 2, 2), (2, 3, 6, 6), (4, 2, 2, None), (6, 4, 6, None)])
def test_sbit_bkgd_and_trns_are_kept_at_the_size_of_their_colour_type(colour, sbit, bkgd, trns):
    sizes = {b"sBIT": sbit, b"bKGD": bkgd, b"tRNS": trns}
    for kind, size in sizes.items():
        if size is None:                                  # tRNS is not allowed with an alpha channel
            data, _ = _png_of(colour, _chunk(kind, bytes(4)))
            assert kind not in _kinds(_wr("png", data))
            continue
        good, _ = _png_of(colour, _chunk(kind, bytes(size)))
        assert _wr("png", good) == good
        for bad in (size - 1, size + 1, 4000):
            data, _ = _png_of(colour, _chunk(kind, (SECRET * 100)[:bad]))
            assert SECRET not in _wr("png", data)


def test_palette_chunks_are_kept_at_their_size():
    plte = _chunk(b"PLTE", bytes(9))                      # 3 entries
    good, _ = _png_of(3, plte, _chunk(b"tRNS", bytes(3)), _chunk(b"bKGD", bytes(1)), _chunk(b"sBIT", bytes(3)))
    assert _wr("png", good) == good
    for kind, body in ((b"tRNS", bytes(4)), (b"tRNS", SECRET), (b"bKGD", bytes(2)), (b"sBIT", bytes(4))):
        data, _ = _png_of(3, plte, _chunk(kind, body))
        out = _wr("png", data)
        assert kind not in _kinds(out) and b"PLTE" in _kinds(out), kind
    for body in (SECRET * 20, bytes(10), bytes(0)):        # a palette is a multiple of 3 bytes, one to 256 entries
        data, _ = _png_of(3, _chunk(b"PLTE", body))
        assert b"PLTE" not in _kinds(_wr("png", data))


def _kinds(data):
    at, out = 8, []
    while at + 12 <= len(data):
        out.append(data[at + 4:at + 8])
        at += 12 + int.from_bytes(data[at:at + 4], "big")
    return out


@pytest.mark.parametrize("kind", [b"pHYs", b"sRGB", b"gAMA", b"cHRM", b"sBIT", b"bKGD", b"tRNS", b"PLTE", b"IHDR"])
def test_a_kept_type_of_a_wrong_length_hands_on_no_text(kind):
    out = _wr("png", _with(_chunk(kind, SECRET * 200)))
    assert out is not None and SECRET not in out


def test_text_after_the_deflate_end_inside_idat_is_cut_and_the_chunk_stays_valid():
    raw = zlib.compress(b"\0" + b"\x80" * 12)
    out = _wr("png", HEAD + _chunk(b"IDAT", raw + SECRET + ZRECIPE) + _chunk(b"IEND", b""))
    assert out == HEAD + _chunk(b"IDAT", raw) + _chunk(b"IEND", b"")


def test_a_deflate_stream_split_over_several_idat_chunks_is_kept_and_what_follows_its_end_is_cut():
    raw = zlib.compress(bytes(range(256)) * 40)
    a, b = raw[:30], raw[30:]
    ok = HEAD + _chunk(b"IDAT", a) + _chunk(b"IDAT", b) + _chunk(b"IEND", b"")
    assert _wr("png", ok) == ok
    more = HEAD + _chunk(b"IDAT", a) + _chunk(b"IDAT", b + SECRET) + _chunk(b"IDAT", SECRET) + _chunk(b"IEND", b"")
    assert _wr("png", more) == ok


def test_an_idat_that_is_no_deflate_stream_hands_on_no_text():
    out = _wr("png", HEAD + _chunk(b"IDAT", SECRET * 5) + _chunk(b"IEND", b""))
    assert out is None or SECRET not in out


def test_a_truncated_deflate_stream_is_kept_as_it_is():
    raw = zlib.compress(bytes(range(256)) * 40)[:40]
    data = HEAD + _chunk(b"IDAT", raw) + _chunk(b"IEND", b"")
    assert _wr("png", data) == data


def test_the_recipe_key_inside_a_kept_type_of_the_wrong_length_is_dropped_with_that_chunk():
    out = _wr("png", _with(_chunk(b"pHYs", b"annzarro-recipe\0" + RECIPE)))
    assert out == BASE
