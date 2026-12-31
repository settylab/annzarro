#!/usr/bin/env python
"""Render the five stories of the agents page and write each one's ``layout.png``: the figure under its heading.

    python docs/_tools/story_figures.py DATASET OUT_DIR [--window 1440x900] [--browser PATH] [--only NAME ...]

DATASET is the demonstration store (``bm_aging_annzarro.zarr``, extracted). For each ``docs/_static/panelsets/stories/<name>.json``
it runs ``annzarro.agent.render.render_check`` (the code behind ``panel-sets check --render``) and writes

    OUT_DIR/<name>/layout.png        the page as the user gets it after Open (the figure)
    OUT_DIR/<name>/<panel id>.png    one image per open panel
    OUT_DIR/manifest.json            per story: the states, the derived findings and the size of each image

No image is tracked in this repository (tests/test_repo_hygiene forbids it): the figures are published to the docs assets
repository by hand, from the output of this tool, and the page names them by their published address. Exit status: 0 when
every panel of every story ended ``ready`` with no ``empty_plot``, ``too_many_levels``, ``asks_first`` or ``single_colour``
finding; 1 otherwise (the manifest is written either way); 2 when the input cannot be used.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STORIES = ROOT / "docs" / "_static" / "panelsets" / "stories"
#: Derived findings a story must not have (``mostly_hidden`` and ``not_in_view`` are read by a person, from the manifest).
BLOCKING = ("empty_plot", "too_many_levels", "asks_first", "single_colour")


def story_names():
    return sorted(p.stem for p in STORIES.glob("*.json"))


def render_story(dataset, name, out_root, window="1440x900", browser=None, timeout=600):
    """Render one story; return its manifest entry (``problems`` lists what would make the figure wrong)."""
    from annzarro.agent.render import render_check

    out = Path(out_root) / name
    result = render_check(dataset, json.loads((STORIES / f"{name}.json").read_text(encoding="utf-8")), out, window,
                          timeout=timeout, browser=browser)
    panels, problems = [], []
    for record in result["panels"]:
        found = [f["finding"] if isinstance(f, dict) else f for f in record.get("findings", [])]
        panels.append({"panel": record["panel"], "state": record["state"], "message": str(record.get("message") or "")[:300], "findings": found,
                       "image": Path(record["image"]).name if record.get("image") else None,
                       "bytes": Path(record["image"]).stat().st_size if record.get("image") and Path(record["image"]).exists() else 0})
        if record["state"] != "ready":
            problems.append(f"{record['panel']}: state {record['state']} ({str(record.get('message') or '')[:120]})")
        problems += [f"{record['panel']}: {f}" for f in found if f in BLOCKING]
    layout = Path(result["layout"])
    if not layout.exists() or layout.stat().st_size == 0:
        problems.append("no layout.png")
    return {"story": name, "window": result["window"], "layout": f"{name}/layout.png", "panels": panels, "problems": problems,
            "seconds": result.get("seconds")}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("dataset", help="the extracted demonstration store")
    ap.add_argument("out_dir", help="where <story>/layout.png and manifest.json go")
    ap.add_argument("--window", default="1440x900")
    ap.add_argument("--browser", default=None, help="a Chrome, Chromium or Edge (default: what is installed)")
    ap.add_argument("--only", nargs="*", default=None, help="story names (the file names without .json)")
    args = ap.parse_args(argv)
    names = args.only or story_names()
    unknown = [n for n in names if n not in story_names()]
    if unknown or not Path(args.dataset).exists():
        print(f"Error: {'no such story: ' + ', '.join(unknown) if unknown else args.dataset + ': no such dataset'}", file=sys.stderr)
        return 2
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    entries, bad = [], 0
    for name in names:
        entry = render_story(args.dataset, name, out, args.window, args.browser)
        entries.append(entry)
        bad += bool(entry["problems"])
        print(f"{name}: {len(entry['panels'])} panels, {'ok' if not entry['problems'] else 'PROBLEMS: ' + '; '.join(entry['problems'])}")
    (out / "manifest.json").write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
