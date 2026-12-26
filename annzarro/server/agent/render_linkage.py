"""What each drawn plot says about how to make it again (amendment 3, "Code linkage"): the panel set and its hash, the recipe that is
embedded in the image, a Python snippet and a command. Built from the stored request, never from anything a page or an agent sent as text
(the browser name and the version come from the page's upload and are cleaned and cut)."""
from __future__ import annotations

import json
import os
import re
import shlex

from annzarro.agent.describe import label
from annzarro.headless import script

from . import render_images


def _slug(text, fallback):
    out = re.sub(r"[^A-Za-z0-9._-]+", "-", text or "").strip("-.")[:60]
    return out or fallback


def snippet(req, panel, fmt, from_set=False) -> dict:
    """``{"python", "cli"}`` for one plot. The dataset is named by its name in the data directory, the user puts their path. ``from_set``: the command takes
    the panel set, as the Python line does, and not the image, which has no recipe for an agent. ``--panels`` reads titles, commas and globs too: there is
    no command where the plot's id would pick more than this plot."""
    dataset = os.path.basename(req["dataset"]) or req["dataset"]
    document = _slug(label(req.get("set_name") or ""), "panel-set") + ".json"          # ``label``: a path is cut before its slashes go
    sizes = {name: req[name] for name in ("width", "height", "scale") if req.get(name)}
    more = [f"{name}={value}" for name, value in sizes.items()] + ['out="figures"']
    python = "from annzarro import export_panels\n" + script.call(json.dumps(dataset), json.dumps(document), panel, fmt, more, quote=json.dumps)
    cli = f"annzarro export {_quote(dataset)} --from {_quote(panel + '.' + render_images.EXT[fmt])}"
    if from_set and not _picks_one(req, panel):
        return {"python": python}
    if from_set:
        cli = " ".join([f"annzarro export {_quote(dataset)} --panel-set {_quote(document)} --panels {_quote(panel)} --format {fmt}",
                        *(f"--{name} {value}" for name, value in sizes.items()), "--out figures"])
    return {"python": python, "cli": cli}


def _picks_one(req, panel):
    """Whether ``--panels <panel>`` means this plot and no other (``headless.panels.select_panels``)."""
    others = [p.get("title") or "" for p in req["panels"] if p["id"] != panel]
    return bool(re.fullmatch(r"[A-Za-z0-9._-]+", panel)) and panel not in ("open", "all") and panel.casefold() not in (t.casefold() for t in others)


def _quote(text):
    """A word for a POSIX shell: single-quoted unless it is plain (double quotes would still run `$(...)` and backticks). A name that starts with
    `-` would be read as an option however it is quoted, so it is written `./-name`."""
    if text.startswith("-"):
        text = "./" + text
    return text if re.fullmatch(r"[A-Za-z0-9._/][A-Za-z0-9._/-]*", text) else shlex.quote(text)


def of_panel(req, panel, got, with_document=None, name=None, agent=False) -> dict:
    """The linkage block of one drawn plot of ``req`` (a stored request), from ``got``, its facts as they are told (``renders.told_facts``). ``name``: the
    plot's handle and id in an answer without Values (``renders.told_panels``): there are then no python and command lines: they would name
    what the agent is not given. ``agent``: for an agent, whose image carries no recipe; the user's own copy has it."""
    first = next(iter(got.get("images") or {}), "png")
    out = {"panel": name["id"] if name else panel, **({"handle": name["handle"]} if name else {}), "state": got.get("state", ""), "coverage": got.get("coverage"),
           "panel_set": {"sha256": req["sha256"]}, "recipe": "none" if name or agent else "embedded", **({} if name else snippet(req, panel, first, from_set=agent)),
           "drawn_by": {"browser": got.get("browser", ""), "annzarro": got.get("annzarro", ""), "for": req["agent"]}}
    if with_document is not None:
        out["panel_set"]["document"] = with_document
    return out
