"""An uploaded SVG drawing, parsed and kept only when everything in it is on a list (M2 contract 3h, L13).

The list is what the app's export emits (utils/plot-export.js: Plotly's elements, the WebGL layers as ``data:`` images, the recipe in
``metadata``, and the one ``@font-face`` of utils/fonts.js). There is no blocklist: an element, an attribute, a style property, a
namespace declaration or a reference that is not named here refuses the file. The standard library's parser reads it, with every
document type, entity declaration and processing instruction refused, so what is looked at is what a browser would build.

``root_attributes(data)`` returns the root ``svg`` element's attributes, or None when the file is not acceptable.
"""
from __future__ import annotations

import base64
import binascii
import re
from typing import Callable, Dict, Optional, Set
from xml.parsers import expat
from xml.sax.saxutils import escape, quoteattr

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
RECIPE_NS = "https://annzarro.readthedocs.io/recipe"
#: what a namespace declaration may say; any other declaration could make an element mean something else
NAMESPACES = {"xmlns": SVG_NS, "xmlns:xlink": XLINK_NS, "xmlns:annzarro": RECIPE_NS}
RECIPE_ELEMENT = "annzarro:recipe"

ELEMENTS = frozenset("""svg g defs clipPath rect path circle ellipse line polyline polygon text tspan image use linearGradient radialGradient
    stop marker pattern metadata title desc style""".split())
#: presentation properties, as attributes and inside ``style``
PROPERTIES = frozenset("""alignment-baseline baseline-shift clip-path clip-rule color cursor direction display dominant-baseline fill
    fill-opacity fill-rule font font-family font-size font-stretch font-style font-variant font-weight image-rendering letter-spacing opacity
    overflow paint-order pointer-events shape-rendering stop-color stop-opacity stroke stroke-dasharray stroke-dashoffset stroke-linecap
    stroke-linejoin stroke-miterlimit stroke-opacity stroke-width text-anchor text-decoration text-rendering transform transform-origin
    user-select vector-effect visibility white-space word-spacing writing-mode""".split())
ATTRIBUTES = PROPERTIES | frozenset("""id class x y x1 y1 x2 y2 dx dy cx cy r rx ry fx fy d points width height viewBox preserveAspectRatio
    style offset gradientUnits gradientTransform spreadMethod markerWidth markerHeight markerUnits refX refY orient patternUnits
    patternContentUnits patternTransform clipPathUnits textLength lengthAdjust rotate version xml:space""".split())
#: elements that may point at something, and what they may point at
LOCAL_HREF = frozenset(("use", "linearGradient", "radialGradient", "pattern"))
HREFS = ("href", "xlink:href")

#: the one style sheet the export writes (utils/fonts.js ``fontFace``; tests/server/test_agent_svg.py holds the two together)
FONT_FACE = re.compile(r'@font-face\{font-family:"Open Sans";font-style:normal;font-weight:400 700;'
                       r'src:url\(data:font/woff2;base64,[A-Za-z0-9+/=]+\) format\("woff2"\);\}')

_DATA_IMAGE = re.compile(r"data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=\s]*)")
_LOCAL = re.compile(r"#[^\s()'\"\\]+")
_LOCAL_URL = re.compile(r"""url\(\s*(["']?)#([A-Za-z0-9_-]+)\1\s*\)""", re.I)
_QUOTED = re.compile(r""""[^"]*"|'[^']*'""")
_FUNCTION = re.compile(r"([A-Za-z-]*)\(")
#: no attribute value holds a control character: CSS ends a quoted string at a newline, so what looks quoted here would be read there
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_START_TAG = re.compile(rb"""<[^<>"']*(?:(?:"[^"]*"|'[^']*')[^<>"']*)*>""")
_QUOTED_RAW = re.compile(rb""""([^"]*)"|'([^']*)'""")
_RAW_CONTROL = re.compile(rb"[\x00-\x1f\x7f]")
FUNCTIONS = frozenset(("rgb", "rgba", "hsl", "hsla", "translate", "rotate", "scale", "matrix", "skewx", "skewy"))


class _Refused(Exception):
    pass


def _value(text: str, refs: Set[str]) -> None:
    """A property's value: no escape, no at-rule, no comment, no function but a colour or a transform, ``url()`` only to ``#id``
    (collected into ``refs``: each must name an element of the file)."""
    if "\\" in text:
        raise _Refused
    refs.update(found.group(2) for found in _LOCAL_URL.finditer(text))
    rest = _QUOTED.sub("''", _LOCAL_URL.sub(" ", text))
    if "@" in rest or "/*" in rest or any(name.lower() not in FUNCTIONS for name in _FUNCTION.findall(rest)):
        raise _Refused


def _declarations(style: str):
    """``style`` split at the semicolons that are not inside quotes or brackets."""
    part, quote, depth = [], "", 0
    for char in style:
        if quote:
            quote = "" if char == quote else quote
        elif char in "\"'":
            quote = char
        elif char in "()":
            depth += 1 if char == "(" else -1
        elif char == ";" and depth == 0:
            yield "".join(part)
            part = []
            continue
        part.append(char)
    if quote or depth:
        raise _Refused
    yield "".join(part)


def _style(text: str, refs: Set[str]) -> None:
    for declaration in _declarations(text):
        if not declaration.strip():
            continue
        name, colon, value = declaration.partition(":")
        if not colon or name.strip().lower() not in PROPERTIES:
            raise _Refused
        _value(value, refs)


def _attributes(element: str, attributes: Dict[str, str], refs: Set[str]) -> None:
    for name, value in attributes.items():
        if _CONTROL.search(value):
            raise _Refused
        if name == "xmlns" or name.startswith("xmlns:"):
            if NAMESPACES.get(name) != value:
                raise _Refused
        elif name in HREFS:
            if element == "image":
                if not _DATA_IMAGE.fullmatch(value):
                    raise _Refused
            elif element not in LOCAL_HREF or not _LOCAL.fullmatch(value):
                raise _Refused
        elif name.startswith("data-"):
            continue                      # Plotly's own notes; nothing reads them as anything but text
        elif name == "style":
            _style(value, refs)
        elif name in ATTRIBUTES:
            _value(value, refs)
        elif not (element == "style" and name == "type" and value == "text/css"):
            raise _Refused


def root_attributes(data: bytes) -> Optional[Dict[str, str]]:
    """The attributes of the root ``svg`` element when every part of ``data`` is allowed, else None."""
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if b"\x00" in data:
        return None
    parser = expat.ParserCreate("utf-8")
    stack, root, sheet, sheets = [], {}, [], []
    ids, refs = set(), set()

    def refuse(*_):
        raise _Refused

    def declaration(version, encoding, standalone):
        if encoding and encoding.lower() != "utf-8":
            raise _Refused

    def written():
        """The start tag as it is in the file: the parser turns a literal tab or newline of a value into a space before it is seen."""
        tag = _START_TAG.match(data, parser.CurrentByteIndex)
        if tag is None or any(_RAW_CONTROL.search(a or b) for a, b in _QUOTED_RAW.findall(tag.group())):
            raise _Refused

    def start(element, attributes):
        written()
        parent = stack[-1] if stack else None
        if parent in ("style", RECIPE_ELEMENT):
            raise _Refused                # they hold text only
        if element == RECIPE_ELEMENT:
            if parent != "metadata" or set(attributes) - {"xmlns:annzarro"} or attributes.get("xmlns:annzarro", RECIPE_NS) != RECIPE_NS:
                raise _Refused
        else:
            if element not in ELEMENTS or (parent is None and element != "svg") or parent == "metadata":
                raise _Refused
            if element == "style":
                if parent != "defs" or sheets:
                    raise _Refused
                sheets.append(True)
            _attributes(element, attributes, refs)
            if "id" in attributes:
                ids.add(attributes["id"])
        if parent is None:
            root.update(attributes)
        stack.append(element)

    def end(element):
        if stack.pop() == "style":
            if not FONT_FACE.fullmatch("".join(sheet).strip()):
                raise _Refused

    def text(chunk):
        if stack and stack[-1] == "style":
            sheet.append(chunk)

    def inside_style(*_):
        if stack and stack[-1] == "style":
            raise _Refused                # a comment or a CDATA section there is a way to hide what the sheet says

    parser.StartDoctypeDeclHandler = refuse
    parser.EntityDeclHandler = refuse
    parser.ProcessingInstructionHandler = refuse
    parser.ExternalEntityRefHandler = refuse
    parser.XmlDeclHandler = declaration
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = text
    parser.CommentHandler = inside_style
    parser.StartCdataSectionHandler = inside_style
    try:
        parser.Parse(data, True)
    except (_Refused, expat.ExpatError, ValueError, LookupError):
        return None
    return root if refs <= ids else None


#: elements that say something and draw nothing
_UNDRAWN = frozenset(("metadata", "title", "desc"))


def drawing(data: bytes, image: Callable[[str, bytes], Optional[bytes]]) -> Optional[bytes]:
    """``data``, an acceptable file, written again as what a browser draws: no metadata, title, description or comment, no ``class`` and no ``data-``
    note, an ``id`` only where something points at it. ``image(format, bytes)`` gives an embedded picture back as the picture alone. None for a file that
    is not acceptable."""
    if root_attributes(data) is None:
        return None
    out, pointed, skipped = [], set(), []
    parser = expat.ParserCreate("utf-8")

    def picture(value):
        kind, body = _DATA_IMAGE.fullmatch(value).groups()
        try:
            alone = image(kind, base64.b64decode(body))
        except (binascii.Error, ValueError):
            alone = None
        return alone and f"data:image/{kind};base64,{base64.b64encode(alone).decode('ascii')}"

    def start(element, attributes):
        if skipped or element in _UNDRAWN:
            skipped.append(element)
            return
        out.append(f"<{element}")
        for name, value in attributes.items():
            if name in HREFS and element == "image":
                value = picture(value)
            elif name in HREFS:
                pointed.add(value[1:])
            elif name == "id":
                out.append((value,))
                continue
            elif name == "class" or name.startswith("data-"):
                continue
            else:
                pointed.update(found.group(2) for found in _LOCAL_URL.finditer(value))
            if value is not None:
                out.append(f" {name}={quoteattr(value)}")
        out.append(">")

    def end(element):
        if skipped:
            skipped.pop()
        elif out[-1] == ">":
            out[-1] = "/>"
        else:
            out.append(f"</{element}>")

    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.CharacterDataHandler = lambda chunk: None if skipped else out.append(escape(chunk))
    parser.Parse(data, True)
    return "".join(part if isinstance(part, str) else f" id={quoteattr(part[0])}" if part[0] in pointed else "" for part in out).encode("utf-8")
