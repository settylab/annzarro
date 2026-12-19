"""What each drawn plot says about how to make it again (amendment 3, "Code linkage"): the panel set and its hash, the recipe that is
embedded in the image, a Python snippet and a command. Built from the stored request, never from anything a page or an agent sent as text
(the browser name and the version come from the page's upload and are cleaned and cut)."""
from __future__ import annotations

import json
import shlex
import re

from annzarro.agent.describe import label

from . import render_images


def _slug(text, fallback):
    out = re.sub(r"[^A-Za-z0-9._-]+", "-", text or "").strip("-.")[:60]
    return out or fallback


def snippet(req, panel, fmt) -> dict:
    """``{"python", "cli"}`` for one plot. The dataset is named by its name in the data directory, the user puts their path."""
    dataset = req["dataset"].rsplit("/", 1)[-1] or req["dataset"]
    document = _slug(label(req.get("set_name") or ""), "panel-set") + ".json"          # ``label``: a path is cut before its slashes go
    args = [f"panels=[{json.dumps(panel)}]", f"formats=({json.dumps(fmt)},)"]
    for name in ("width", "height", "scale"):
        if req.get(name):
            args.append(f"{name}={req[name]}")
    args.append('out="figures"')
    python = ("from annzarro import export_panels\n"
              f"export_panels({json.dumps(dataset)}, {json.dumps(document)}, " + ", ".join(args) + ")")
    cli = f"annzarro export {_quote(dataset)} --from {_quote(panel + '.' + render_images.EXT[fmt])}"
    return {"python": python, "cli": cli}


def _quote(text):
    """A word for a POSIX shell: single-quoted unless it is plain (double quotes would still run `$(...)` and backticks). A name that starts with
    `-` would be read as an option however it is quoted, so it is written `./-name`."""
    if text.startswith("-"):
        text = "./" + text
    return text if re.fullmatch(r"[A-Za-z0-9._/][A-Za-z0-9._/-]*", text) else shlex.quote(text)


def of_panel(req, panel, got, with_document=None, name=None) -> dict:
    """The linkage block of one drawn plot of ``req`` (a stored request), from ``got``, its facts as they are told (``renders.told_facts``). ``name``: the
    plot's handle and id in an answer without Values (``renders.told_panels``): the image such an agent reads carries no recipe (the page's holds the
    set's own ids and values), so there are no python and command lines: they would name what the agent is not given."""
    first = next(iter(got.get("images") or {}), "png")
    out = {"panel": name["id"] if name else panel, **({"handle": name["handle"]} if name else {}), "state": got.get("state", ""), "coverage": got.get("coverage"),
           "panel_set": {"sha256": req["sha256"]}, **({"recipe": "none"} if name else {"recipe": "embedded", **snippet(req, panel, first)}),
           "drawn_by": {"browser": got.get("browser", ""), "annzarro": got.get("annzarro", ""), "for": req["agent"]}}
    if with_document is not None:
        out["panel_set"]["document"] = with_document
    return out
