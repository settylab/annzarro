"""Figures for an agent that only has a channel (amendment 3: "Figures are returned as references; the stdio bridge fetches them into a local
folder and returns the paths").

The server names a drawing by a reference, ``annzarro-render://<request>/<panel>.<ext>``, anywhere in a tool's result. For each one the bridge
asks the server for it with the standard MCP ``resources/read`` (over the same way as every other message), writes it under ``<home>/figures/<instance>/<request>/`` (0700 folders, 0600 files) and adds ``"path"`` beside the reference. The
names in the reference come from the server and are checked before they are used for a file name: a name that is not plain is not written.
Nothing is fetched unless the answer to a ``tools/call`` carried a reference, and at most 40 figures in one answer, each of at most three quarters of a response body (about 6 MiB).
"""
from __future__ import annotations

import base64
import binascii
import json
import logging
import os
import re
from pathlib import Path
from typing import Callable, Optional

from annzarro.agent.bridge import records
from annzarro.agent.bridge.transport import MAX_BODY
from annzarro.core.user_error import UserFacingError
from annzarro.utils import private_files

logger = logging.getLogger(__name__)

PREFIX = "annzarro-render://"
_REFERENCE = re.compile(r"^annzarro-render://([0-9a-f]{1,32})/([A-Za-z0-9][\w.:-]{0,127})\.(png|jpg|webp|svg)$")
MAX_FIGURES = 40

# a figure arrives base64 inside one answer, and one answer is at most MAX_BODY: three quarters of it, less 64 KiB for the envelope (L22)
MAX_BYTES = MAX_BODY * 3 // 4 - 64 * 1024


def folder(instance: str, home: Optional[str] = None) -> Path:
    """Where figures of one connection are kept."""
    return records.home_dir(home) / "figures" / instance


def _references(node, found: list) -> None:
    """Every dict holding a ``uri`` that is a drawing reference, in document order."""
    if isinstance(node, dict):
        if isinstance(node.get("uri"), str) and node["uri"].startswith(PREFIX):
            found.append(node)
        for value in node.values():
            _references(value, found)
    elif isinstance(node, list):
        for value in node:
            _references(value, found)


def _write(path: Path, data: bytes) -> None:
    private_files.makedirs(path.parent)
    for part in (path.parent.parent.parent, path.parent.parent, path.parent):      # figures, the connection, the request
        if hasattr(os, "getuid") and os.stat(part).st_uid != os.getuid():       # its owner could swap what is in it
            raise OSError(f"{part} belongs to another user")
        private_files.tighten(part)
    with private_files.open_private(path, "wb") as handle:
        handle.write(data)


def _limited(error: dict) -> str:
    """What the agent is told when the server refused a figure read for its budget: a fixed sentence and, when the server sent a
    plausible one, the number of seconds. Nothing else of the server's answer is repeated."""
    data = error.get("data")
    wait = data.get("retry_after_s") if isinstance(data, dict) else None
    when = f"in {wait} seconds" if type(wait) is int and 0 < wait <= 120 else "in a minute"
    return f"The server's limit of figure reads was reached. Call get_render again {when}."


def _fetch(read: Callable[[str], Optional[dict]], uri: str) -> bytes:
    answer = read(uri)
    error = answer.get("error") if isinstance(answer, dict) else None
    if isinstance(error, dict) and error.get("message") == "rate_limited":
        raise UserFacingError(_limited(error))
    contents = (answer or {}).get("result", {}).get("contents") if isinstance(answer, dict) else None
    blob = contents[0].get("blob") if isinstance(contents, list) and contents and isinstance(contents[0], dict) else None
    if not isinstance(blob, str):
        raise UserFacingError("The server did not return the figure.")
    if len(blob) > MAX_BYTES * 4 // 3 + 16:
        raise UserFacingError("The figure is larger than the bridge takes.")
    try:
        return base64.b64decode(blob, validate=True)
    except (binascii.Error, ValueError):
        raise UserFacingError("The figure was not valid.") from None


def localise(result: dict, read: Callable[[str], Optional[dict]], instance: str, home: Optional[str] = None) -> dict:
    """Add ``path`` (or ``fetch_error``) to every drawing reference in a tool's ``result`` (MCP ``structuredContent`` and JSON text blocks).
    ``read(uri)`` sends ``resources/read`` and returns the answer message. The result is changed in place and returned."""
    targets: list = []
    _references(result.get("structuredContent"), targets)
    texts = []
    for block in result.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
            try:
                parsed = json.loads(block["text"])
            except ValueError:
                continue
            before = len(targets)
            _references(parsed, targets)
            if len(targets) > before:
                texts.append((block, parsed))
    if not targets:
        return result
    base = folder(instance, home)
    done: dict = {}          # one fetch per reference, however often the answer names it: uri -> what to add beside it

    def fetch(uri):
        match = _REFERENCE.match(uri)
        if not match:
            return {"fetch_error": "Not a drawing reference."}
        request, panel, ext = match.groups()
        target = base / request / f"{panel}.{ext}"
        if base.resolve() not in target.resolve().parents:
            return {"fetch_error": "Not a plain name."}
        try:
            _write(target, _fetch(read, uri))
            return {"path": str(target)}
        except UserFacingError as error:
            return {"fetch_error": str(error)}
        except (ValueError, OSError) as error:
            logger.warning("A figure could not be saved: %s", error)
            return {"fetch_error": "The figure could not be saved on this computer."}

    for item in targets:
        for ours in ("path", "fetch_error"):          # only this program says them
            item.pop(ours, None)
        if item["uri"] not in done:
            done[item["uri"]] = fetch(item["uri"]) if len(done) < MAX_FIGURES else {"fetch_error": "Too many figures in one answer; call get_render again for the rest."}
        item.update(done[item["uri"]])
    for block, parsed in texts:
        block["text"] = json.dumps(parsed)
    return result
