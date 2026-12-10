"""Reading the view out of a share link and the recipe out of an exported figure.

``annzarro export`` writes the view it drew (as a panel set), the store's fingerprint and the AnnZarro version into
each PNG (a ``tEXt`` chunk) and SVG (a ``<metadata>`` element). These functions read them back, and encode and
decode the ``#view=`` part of a share link. Standard library only.
"""

from __future__ import annotations

import base64
import json
import re
import urllib.parse
import zlib
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from annzarro.headless.errors import ExportError

__all__ = ["RECIPE_KEY", "decode_view_payload", "encode_view_payload", "view_from_link", "png_text",
           "svg_recipe_text", "read_recipe"]

RECIPE_KEY = "annzarro-recipe"


def _b64url_decode(text: str) -> bytes:
    text = text.replace("-", "+").replace("_", "/")
    return base64.b64decode(text + "=" * (-len(text) % 4))


def decode_view_payload(payload: str) -> Dict[str, Any]:
    """Decode the ``#view=`` part of a share link.

    Args:
        payload: ``z1.<base64url(deflate-raw(JSON))>``, or the older base64url JSON.

    Returns:
        dict: The view (layout, panel settings and constants).
    """
    if payload.startswith("z1."):
        raw = zlib.decompress(_b64url_decode(payload[3:]), -15)
    else:
        raw = _b64url_decode(payload)
    return json.loads(raw.decode("utf-8"))


def encode_view_payload(view: Dict[str, Any]) -> str:
    """Encode a view as the ``#view=`` part of a share link.

    Args:
        view: The view, as returned by :func:`decode_view_payload`.

    Returns:
        str: ``z1.`` followed by the base64url of the deflated JSON.
    """
    compressor = zlib.compressobj(9, zlib.DEFLATED, -15)
    raw = compressor.compress(json.dumps(view, separators=(",", ":")).encode("utf-8")) + compressor.flush()
    return "z1." + base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def view_from_link(link: str) -> Tuple[Optional[str], Dict[str, Any]]:
    """Split a share link into the dataset and the view it opens.

    Args:
        link: A link from the app, with ``dataset_path`` in the query and the view in
            its ``#view=`` fragment.

    Returns:
        tuple: ``(dataset_path, view)``; ``dataset_path`` is None when the link has none.

    Raises:
        ExportError: The link has no ``view`` part.
    """
    parsed = urllib.parse.urlsplit(link)
    query = urllib.parse.parse_qs(parsed.query)
    fragment = urllib.parse.parse_qs(parsed.fragment)
    dataset = (query.get("dataset_path") or [None])[0]
    payload = (fragment.get("view") or query.get("view") or [None])[0]
    if not payload:
        raise ExportError("The link has no #view= part: it opens a dataset, not a view.")
    return dataset, decode_view_payload(payload)


def png_text(data: bytes, keyword: str = RECIPE_KEY) -> Optional[str]:
    """The text of a PNG's tEXt chunk ``keyword``, or None."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ExportError("Not a PNG file.")
    at = 8
    while at + 12 <= len(data):
        length = int.from_bytes(data[at:at + 4], "big")
        kind = data[at + 4:at + 8]
        body = data[at + 8:at + 8 + length]
        if kind == b"tEXt":
            name, _, text = body.partition(b"\0")
            if name.decode("latin-1") == keyword:
                return text.decode("latin-1")
        if kind == b"IEND":
            break
        at += 12 + length
    return None


def svg_recipe_text(svg: str) -> Optional[str]:
    match = re.search(r'<metadata id="annzarro-recipe"><annzarro:recipe[^>]*>(.*?)</annzarro:recipe></metadata>',
                      svg, re.S)
    if not match:
        return None
    return match.group(1).replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def read_recipe(path: str) -> Dict[str, Any]:
    """Read the recipe that a figure exported by ``annzarro export`` carries.

    Args:
        path: A PNG or SVG file written by ``annzarro export``.

    Returns:
        dict: The recipe: the view as a panel set (``panel_set``), the store's
        fingerprint and the AnnZarro version that drew the figure.

    Raises:
        ExportError: The file carries no recipe (exported before v0.4.1, or by another
            tool), or one this version does not read.
    """
    data = Path(path).read_bytes()
    text = png_text(data) if data[:8] == b"\x89PNG\r\n\x1a\n" else svg_recipe_text(data.decode("utf-8", "replace"))
    if text is None:
        raise ExportError(f"{path} carries no AnnZarro recipe (exported before v0.4.1, or by another tool).")
    recipe = json.loads(text)
    if not isinstance(recipe, dict) or "panel_set" not in recipe:
        raise ExportError(f"{path}: the recipe is not one this version reads.")
    return recipe
