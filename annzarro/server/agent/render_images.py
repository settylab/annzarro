"""What an uploaded drawing is, by its bytes (amendment 3, limits: "type checked by content, size read from the image header").

``sniff(data)`` returns ``(format, width, height)`` for PNG, JPEG, WEBP and SVG, or None. It reads headers only: no image is decoded, no
library is given the bytes, and an SVG is looked at as text (it is never parsed as XML, and it is refused when it carries anything that
runs). The name a page gave the image, and the content type it claimed, are not looked at.
"""
from __future__ import annotations

import re
import struct
from typing import Optional, Tuple

#: the longest side of an image (the export's limit)
MAX_SIDE = 8192
FORMATS = ("png", "jpeg", "webp", "svg")
MIME = {"png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp", "svg": "image/svg+xml"}
EXT = {"png": "png", "jpeg": "jpg", "webp": "webp", "svg": "svg"}

_SVG_START = re.compile(rb"^\s*(?:<\?xml[^>]*\?>\s*)?(?:<!--.*?-->\s*)*(?:<!DOCTYPE svg[^>]*>\s*)?<svg[\s>]", re.S | re.I)
#: anything in an SVG that runs or reaches out; a drawing of ours has none
_SVG_ACTIVE = re.compile(rb"<\s*script|<\s*foreignObject|<\s*iframe|<\s*embed|<\s*object|\son[a-z]+\s*=|javascript:|<!ENTITY"
                         rb"|<\s*(?:set|animate\w*)\b|image-set"
                         rb"|style\s*=\s*[\"'][^\"']*\\|<\s*style[^>]*>[^<]*\\"      # a CSS escape inside a style can spell any of the above
                         rb"|@import|url\(\s*[\"']?\s*(?!#|data:image/)|href\s*=\s*[\"']\s*(?!#|data:image/)", re.I)
_LENGTH = re.compile(rb"""\b(width|height)\s*=\s*["']\s*([0-9.]+)\s*(?:px)?\s*["']""")
_VIEWBOX = re.compile(rb"""viewBox\s*=\s*["']\s*[-0-9.eE]+[ ,]+[-0-9.eE]+[ ,]+([0-9.eE]+)[ ,]+([0-9.eE]+)\s*["']""")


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
    head = data[:4096]
    if not _SVG_START.match(head) or _SVG_ACTIVE.search(data):
        return None
    tag = head[head.lower().index(b"<svg"):]
    tag = tag[:tag.index(b">")] if b">" in tag else tag
    sizes = {k.decode(): float(v) for k, v in _LENGTH.findall(tag) if re.fullmatch(rb"[0-9]+(\.[0-9]+)?", v)}
    if "width" in sizes and "height" in sizes:
        return int(sizes["width"]), int(sizes["height"])
    box = _VIEWBOX.search(tag)
    if box:
        try:
            return int(float(box.group(1))), int(float(box.group(2)))
        except ValueError:
            return None
    return None


def sniff(data: bytes) -> Optional[Tuple[str, int, int]]:
    """``(format, width, height)`` of ``data`` by its content, or None when it is none of the four or its size cannot be read."""
    for name, read in (("png", _png), ("jpeg", _jpeg), ("webp", _webp), ("svg", _svg)):
        try:
            size = read(data)
        except (struct.error, ValueError, IndexError):
            size = None
        if size:
            return name, int(size[0]), int(size[1])
    return None
