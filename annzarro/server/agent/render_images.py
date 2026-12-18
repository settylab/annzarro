"""What an uploaded drawing is, by its bytes (amendment 3, limits: "type checked by content, size read from the image header").

``sniff(data)`` returns ``(format, width, height)`` for PNG, JPEG, WEBP and SVG, or None. It reads headers only: no image is decoded, no
library is given the bytes, and an SVG is parsed and held to a list of what a drawing of ours contains (svg_check.py). The name a page gave the image, and the content type it claimed, are not looked at.
"""
from __future__ import annotations

import re
import struct
from typing import Optional, Tuple

from . import svg_check

#: the longest side of an image (the export's limit)
MAX_SIDE = 8192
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


#: the key the page's recipe is stored under (a PNG text chunk, an SVG ``<metadata id>``): ``headless/recipe.py`` reads it back
RECIPE_KEY = b"annzarro-recipe"
_SVG_RECIPE = re.compile(rb"<metadata\b[^>]*>(?:(?!</metadata>).)*?annzarro[:-]recipe.*?</metadata>", re.S)


#: the chunks a drawing needs: the critical four, and the ancillary ones of fixed numeric form. Every text-bearing or free-form chunk (tEXt, zTXt, iTXt,
#: iCCP, eXIf, a private type) is left out, whatever its keyword: the honest page writes none of them but its recipe
_DRAWING_CHUNKS = frozenset((b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"pHYs", b"bKGD", b"sBIT"))


def _png_without_recipe(data: bytes) -> Optional[bytes]:
    out, at = [data[:8]], 8
    while True:
        length = int.from_bytes(data[at:at + 4], "big") if at + 12 <= len(data) else len(data)
        end = at + 12 + length
        if end > len(data):
            return b"".join(out)          # no whole chunk here: what follows cannot be vouched for, so it is not handed on
        kind = data[at + 4:at + 8]
        if kind in _DRAWING_CHUNKS:
            out.append(data[at:end])
        at = end
        if kind == b"IEND":               # everything after the IEND chunk is cut
            return b"".join(out)


def without_recipe(fmt: str, data: bytes) -> Optional[bytes]:
    """``data`` without the recipe the page embedded in it (the view it drew: the set's own ids, subset values and titles), or None when
    the bytes are no PNG that this reads or a recipe is still in them. A PNG is handed on as the chunks a drawing needs (``_DRAWING_CHUNKS``) up to its IEND; one that stops short of its end is handed on up to its last whole chunk. JPEG and WEBP carry none. What an agent reads of a stored set drawn without Values goes through here; the
    user's own copy keeps its recipe."""
    if fmt == "png":
        data = _png_without_recipe(data) if data[:8] == b"\x89PNG\r\n\x1a\n" else None
    elif fmt == "svg":
        data = _SVG_RECIPE.sub(b"", data)
    return None if data is None or RECIPE_KEY in data else data
