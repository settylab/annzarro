"""What an uploaded drawing is, by its bytes (amendment 3, limits: "type checked by content, size read from the image header").

``sniff(data)`` returns ``(format, width, height)`` for PNG, JPEG, WEBP and SVG, or None. It reads headers only: no image is decoded, no
library is given the bytes, and an SVG is parsed and held to a list of what a drawing of ours contains (svg_check.py). The name a page gave the image, and the content type it claimed, are not looked at.
"""
from __future__ import annotations

import re
import struct
import zlib
from typing import Optional, Tuple

from annzarro.headless.panels import MAX_PIXELS

from . import svg_check

#: the longest side of an image: the export's limit (``annzarro.headless.panels.MAX_PIXELS``, the one home)
MAX_SIDE = MAX_PIXELS
FORMATS = ("png", "jpeg", "webp", "svg")
MIME = {"png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp", "svg": "image/svg+xml"}
EXT = {"png": "png", "jpeg": "jpg", "webp": "webp", "svg": "svg"}

_NUMBER = re.compile(r"\s*([0-9]+(?:\.[0-9]+)?)\s*(?:px)?\s*")


def _png(data: bytes) -> Optional[Tuple[int, int]]:
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", data[16:24])


def _jpeg(data: bytes) -> Optional[Tuple[int, int]]:
    if data[:3] != b"\xff\xd8\xff":
        return None
    i, n = 2, len(data)
    while i + 9 < n:
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker == 0xFF:
            i += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        length = struct.unpack(">H", data[i + 2:i + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            height, width = struct.unpack(">HH", data[i + 5:i + 9])
            return width, height
        if length < 2:
            return None
        i += 2 + length
    return None


def _webp(data: bytes) -> Optional[Tuple[int, int]]:
    if len(data) < 30 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    kind = data[12:16]
    if kind == b"VP8 ":
        if data[23:26] != b"\x9d\x01\x2a":
            return None
        return struct.unpack("<HH", data[26:30])[0] & 0x3FFF, struct.unpack("<HH", data[26:30])[1] & 0x3FFF
    if kind == b"VP8L":
        if data[20] != 0x2F:
            return None
        bits = struct.unpack("<I", data[21:25])[0]
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if kind == b"VP8X":
        return int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1
    return None


def _svg(data: bytes) -> Optional[Tuple[int, int]]:
    root = svg_check.root_attributes(data)
    if root is None:
        return None
    sizes = [_NUMBER.fullmatch(root.get(k, "")) for k in ("width", "height")]
    if all(sizes):
        return int(float(sizes[0].group(1))), int(float(sizes[1].group(1)))
    box = root.get("viewBox", "").replace(",", " ").split()
    return (int(float(box[2])), int(float(box[3]))) if len(box) == 4 else None


def sniff(data: bytes) -> Optional[Tuple[str, int, int]]:
    """``(format, width, height)`` of ``data`` by its content, or None when it is none of the four or its size cannot be read."""
    for name, read in (("png", _png), ("jpeg", _jpeg), ("webp", _webp), ("svg", _svg)):
        try:
            size = read(data)
        except (struct.error, ValueError, IndexError, OverflowError):
            size = None
        if size:
            return name, int(size[0]), int(size[1])
    return None


#: the chunks a drawing needs: the critical four, and the ancillary ones of fixed numeric form. Every text-bearing or free-form chunk (tEXt, zTXt, iTXt,
#: iCCP, eXIf, a private type) is left out, whatever its keyword: the honest page writes none of them but its recipe. A kept type is kept only at the
#: length the PNG specification gives it (``_chunk_fits``), so a numeric chunk cannot carry text; an IDAT is kept only up to the end of its deflate stream
_DRAWING_CHUNKS = frozenset((b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"pHYs", b"bKGD", b"sBIT"))
_FIXED_SIZE = {b"IHDR": 13, b"IEND": 0, b"gAMA": 4, b"cHRM": 32, b"sRGB": 1, b"pHYs": 9}
#: by colour type: grey, (1), RGB, palette, grey+alpha, (5), RGBA
_SBIT_SIZE = {0: 1, 2: 3, 3: 3, 4: 2, 6: 4}
_BKGD_SIZE = {0: 2, 2: 6, 3: 1, 4: 2, 6: 6}
_TRNS_SIZE = {0: 2, 2: 6}


def _chunk_fits(kind: bytes, size: int, colour: Optional[int], palette: int) -> bool:
    """Whether a chunk of this type and body size is the size the PNG specification gives it; ``colour`` is the colour type of the IHDR before it
    (None when none was read) and ``palette`` the entries of the PLTE before it."""
    if kind in _FIXED_SIZE:
        return size == _FIXED_SIZE[kind]
    if kind == b"PLTE":
        return size % 3 == 0 and 3 <= size <= 768
    if kind == b"sBIT":
        return colour is not None and size == _SBIT_SIZE.get(colour)
    if kind == b"bKGD":
        return colour is not None and size == _BKGD_SIZE.get(colour)
    if kind == b"tRNS":
        return size == _TRNS_SIZE.get(colour) if colour != 3 else 1 <= size <= palette
    return True                                    # IDAT: any size, cut at the end of its stream by the caller


def _png_without_recipe(data: bytes) -> Optional[bytes]:
    out, at = [data[:8]], 8
    colour, palette = None, 0
    inflater, stream_over = zlib.decompressobj(), False
    while True:
        length = int.from_bytes(data[at:at + 4], "big") if at + 12 <= len(data) else len(data)
        end = at + 12 + length
        if end > len(data):
            return b"".join(out)          # no whole chunk here: what follows cannot be vouched for, so it is not handed on
        kind = data[at + 4:at + 8]
        if kind in _DRAWING_CHUNKS and _chunk_fits(kind, length, colour, palette):
            if kind == b"IHDR":
                colour = data[at + 8 + 9]
            elif kind == b"PLTE":
                palette = length // 3
            if kind != b"IDAT":
                out.append(data[at:end])
            elif not stream_over:
                body = data[at + 8:end - 4]
                rest = _after_deflate_end(inflater, body)
                if rest is None:           # the stream goes on past this chunk: it is kept as it is
                    out.append(data[at:end])
                elif rest < 0:             # no deflate stream: nothing that a drawing decodes, so nothing is handed on
                    stream_over = True
                else:                      # the stream ends in this chunk: what follows its end is cut, and the chunk is written again whole
                    stream_over = True
                    if rest:
                        body = body[:len(body) - rest]
                        out.append(struct.pack(">I", len(body)) + b"IDAT" + body + struct.pack(">I", zlib.crc32(b"IDAT" + body) & 0xFFFFFFFF))
                    else:
                        out.append(data[at:end])
        at = end
        if kind == b"IEND":               # everything after the IEND chunk is cut
            return b"".join(out)


def _after_deflate_end(inflater, body: bytes) -> Optional[int]:
    """How many bytes of ``body`` follow the end of the deflate stream ``inflater`` is reading, None when the stream goes on past ``body`` (a cut PNG)
    and -1 when ``body`` is no deflate stream. The output is thrown away, in bounded steps."""
    try:
        todo = body
        while todo and not inflater.eof:
            inflater.decompress(todo, 1 << 16)
            todo = inflater.unconsumed_tail
    except zlib.error:
        return -1
    return len(inflater.unused_data) if inflater.eof else None


#: the JPEG segments a drawing needs: quantization and Huffman tables, frame headers, the restart interval and the scans. Of the application segments
#: two of fixed form are kept: JFIF without a thumbnail, and Adobe's, which says how the colours are coded
_JPEG_KEPT = frozenset((0xDA, 0xDB, 0xDD, *range(0xC0, 0xD0))) - {0xC8}
_JPEG_MARKER = re.compile(rb"\xff+(?![\x00\xff\xd0-\xd7])")


def _jpeg_alone(data: bytes) -> Optional[bytes]:
    out, at = [b"\xff\xd8"], 2
    while True:
        found = _JPEG_MARKER.match(data, at)
        if found is None or found.end() >= len(data):
            return None
        marker, at = data[found.end()], found.end() + 1
        if marker == 0xD9:
            return b"".join([*out, b"\xff\xd9"])         # everything after the end of the image is cut
        size = int.from_bytes(data[at:at + 2], "big")
        body = data[at:at + size]
        if size < 2 or len(body) < size:
            return None
        at += size
        if marker in _JPEG_KEPT or (marker == 0xE0 and size == 16 and body[2:7] == b"JFIF\0") or (marker == 0xEE and size == 14 and body[2:7] == b"Adobe"):
            out.append(b"\xff" + bytes((marker,)) + body)
        if marker == 0xDA:                                # the scan runs to the next marker
            found = _JPEG_MARKER.search(data, at)
            if found is None:
                return None
            out.append(data[at:found.start()])
            at = found.start()


def _webp_alone(data: bytes) -> Optional[bytes]:
    data = data[:8 + int.from_bytes(data[4:8], "little")]          # everything after the container is cut
    out, at, kept = [], 12, set()
    while at + 8 <= len(data):
        kind, size = data[at:at + 4], int.from_bytes(data[at + 4:at + 8], "little")
        body = data[at + 8:at + 8 + size]
        if len(body) < size:
            return None
        at += 8 + size + size % 2
        if kind == b"VP8X" and size == 10:
            body = bytes((body[0] & 0x10, 0, 0, 0)) + body[4:]      # only "has transparency" stays true
        elif kind not in (b"VP8 ", b"VP8L", b"ALPH"):
            continue
        if kind not in kept:
            kept.add(kind)
            out.append(kind + struct.pack("<I", size) + body + b"\0" * (size % 2))
    if not kept & {b"VP8 ", b"VP8L"}:
        return None
    body = b"WEBP" + b"".join(out)
    return b"RIFF" + struct.pack("<I", len(body)) + body


#: The version of what :func:`without_recipe` hands on, in the name of each picture kept (``renders.alone_path``). Raise it with every change of the
#: cutting, here or in ``svg_check.drawing``: a picture kept before is then made again.
CUT = 1


def without_recipe(fmt: str, data: bytes) -> Optional[bytes]:
    """``data`` as the picture alone, or None when the bytes are no image that this reads: a PNG, JPEG or WebP is written again from the parts a decoder
    needs, an SVG from the elements and attributes a browser draws (``svg_check.drawing``). What a page put beside the picture, its recipe before
    all, is in none of them. For an agent; the user's own copy keeps its recipe."""
    if fmt == "svg":
        return svg_check.drawing(data, without_recipe)
    if fmt == "png":
        return _png_without_recipe(data) if data[:8] == b"\x89PNG\r\n\x1a\n" else None
    if fmt == "jpeg":
        return _jpeg_alone(data) if data[:2] == b"\xff\xd8" else None
    return _webp_alone(data) if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else None
