"""The tutorials' "Start here" links and panel set files, and a check that every one opens.

Writes
  docs/_static/panelsets/protocol/*.json     the paper's five protocol views (A-E) as panel set
                                             files, from annzarro-paper/data_prep/demo_panelsets
  docs/_static/panelsets/*/<name>.url.txt    one link per panel set file: the default local server
                                             (127.0.0.1:8000) and the store's file name, which the
                                             server finds in its data directory

Run:
  .venv-docs/bin/python docs/_tools/start_links.py protocol   # import A-E from the paper repository
  .venv-docs/bin/python docs/_tools/start_links.py scale      # the Tahoe-100M views of the scale figure
  .venv-docs/bin/python docs/_tools/start_links.py write      # every .url.txt from its .json
  .venv-docs/bin/python docs/_tools/start_links.py check      # open each link headless
  .venv-docs/bin/python docs/_tools/start_links.py check --shard 0/4   # every 4th set, to fit a time limit

`check` serves bm_aging_annzarro.zarr and neuro_demo/celegans_connectome_cengen.zarr
(when built, by docs/_tools/datasets/celegans_connectome.py) from ANNZARRO_DOCS_DATA (default
~/annzarro-data) through a temporary data directory of symlinks, opens every link with
its host:port swapped for the test server, and fails on a page error or a panel that does not
draw. A panel the view lists as closed (no tile) must be in the restored state: held by the panel
manager, closed, of the type its id names, with its saved title. A Gene Set Analysis panel with Auto-update off draws when it says how many gene ids Run would
send (opening a link sends nothing); with Auto-update on it has to show results. It also reports panel settings the app dropped while loading (renamed or retired keys).
Without bm_aging_annzarro.zarr nothing is checked and `check` stops. Links to one of the other stores
are skipped when it is not available, and the last line says how many; `check` fails if it opened no
link, and with --require-all (the release gate) if it skipped any. Set ANNZARRO_SCALE_STORE to a
Tahoe-100M store (or any prefix of it, e.g. its first 2 million cells) to check the scale links against it.

`scale` writes the views of the paper's scale figure (docs/paper/scale.md) from the view files
of its v0.4.0 screenshots, figures/scale/*.view.json in the paper repository, adding the cell
subset each panel was drawn with: a deep link records the subset and the part, while the
screenshot script set them through the app.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from shots import DATA_DIR, START_BASE, panelset_file, start_link  # noqa: E402

REPO = HERE.parent.parent
PANELSETS = REPO / "docs" / "_static" / "panelsets"
PAPER_ENV = os.environ.get("ANNZARRO_PAPER")   # a checkout of settylab/annzarro-paper (protocol, scale)


def paper() -> Path:
    if not PAPER_ENV:
        raise SystemExit("set ANNZARRO_PAPER to a checkout of the paper's companion repository")
    return Path(PAPER_ENV)
PROTOCOL = {  # paper view file -> docs name
    "A_kernel_walk": "protocol-A-kernel-walk",
    "B_volcano_spearman": "protocol-B-volcano-spearman",
    "C_foldchange_umap": "protocol-C-foldchange-umap",
    "D_locked_vs_focused_cell": "protocol-D-locked-vs-focused-cell",
    "E_table_filter": "protocol-E-table-filter",
}
PROTOCOL_DATASET = "bm_aging_annzarro.zarr"


# The scale figure: docs name -> (paper view file in figures/scale, subset, title, changes)
SCALE_STORE = "tahoe_panel_95.6M_plot.zarr"
DEFAULT_SUBSET = {"n": 100000, "seed": 0}
SCALE = {
    "scale-every-cell-by-cell-line": ("tahoe95M_umap_all_cat", None,
                                      "Every cell by cell line", {}),
    "scale-every-cell-by-fn1": ("tahoe95M_umap_cmax30_all_gene", None,
                                "Every cell by FN1, scale capped at 30", {}),
    "scale-every-cell-zoom": ("tahoe95M_umap_default_all_zoom", None,
                              "Every cell, zoomed into one island",
                              {"pointSize": 5, "pointOpacity": 1,
                               "viewport2D": {"xrange": [14, 14.33], "yrange": [7.8, 8.15]}}),
    "scale-default-subset": ("tahoe95M_umap_default_sub_cat", DEFAULT_SUBSET,
                             "Default subset, part 1", {"pointSize": 5, "pointOpacity": 1}),
    "scale-next-part": ("tahoe95M_umap_default_sub_cat", DEFAULT_SUBSET | {"part": 1},
                        "Default subset, part 2", {"pointSize": 5, "pointOpacity": 1}),
    "scale-balanced-subset": ("tahoe95M_umap_default_sub_cat",
                              DEFAULT_SUBSET | {"balance": "cell_line_id"},
                              "Subset balanced across cell lines",
                              {"pointSize": 5, "pointOpacity": 1}),
}


def panel_set_files() -> list[Path]:
    return sorted(p for p in PANELSETS.glob("*/*.json") if not p.name.startswith("links-"))


def import_protocol() -> None:
    out = PANELSETS / "protocol"
    out.mkdir(parents=True, exist_ok=True)
    for src, name in PROTOCOL.items():
        view = json.loads((paper() / "data_prep" / "demo_panelsets" / f"{src}.view.json").read_text())
        (out / f"{name}.json").write_text(
            json.dumps(panelset_file(name, view, PROTOCOL_DATASET), indent=2) + "\n")
        print("wrote", out / f"{name}.json")


def import_scale() -> None:
    out = PANELSETS / "paper"
    for name, (src, subset, title, changes) in SCALE.items():
        given = json.loads((paper() / "figures" / "scale" / f"{src}.view.json").read_text())
        assert Path(given["store"]).name == SCALE_STORE, given["store"]
        view = {k: v for k, v in given["view"].items() if k != "subset"}
        view["subset"] = subset
        for cfg in view["layout"]["panelConfigs"].values():
            cfg.update(changes, title=title)
        (out / f"{name}.json").write_text(
            json.dumps(panelset_file(name, view, SCALE_STORE), indent=2) + "\n")
        print("wrote", out / f"{name}.json")


def write_links() -> None:
    for path in panel_set_files():
        ps = json.loads(path.read_text())
        path.with_suffix(".url.txt").write_text(start_link(ps["dataset"], ps["view"]) + "\n")
        print("wrote", path.with_suffix(".url.txt").relative_to(REPO))


# --------------------------------------------------------------------------- check
PANEL_STATE = """([ids, configs]) => ids.map(id => {
  const tile = document.querySelector(`.tile[data-tile-id="${id}"]`);
  if (!tile) return {id, state: 'missing'};
  // A Gene Set Analysis panel sends nothing when a link opens: it shows results only with
  // Auto-update on, otherwise its bar says how many gene ids Run would send. That count, from
  // the table it follows, is what a link to the panel before Run has to draw.
  const bar = tile.querySelector('.gs-bar__text');
  const waiting = bar && /^Not run yet\\. Run sends ([0-9,]+) gene ids/.exec(bar.textContent);
  if (waiting && !(configs[id] || {}).autoUpdate && !tile.querySelector('.gs-sections table')) {
    const genes = Number(waiting[1].replace(/,/g, ''));
    const btn = [...tile.querySelectorAll('.gs-run-row button')].find(b => /Run/.test(b.textContent));
    return {id, state: genes > 0 && btn && btn.textContent.includes(waiting[1]) ? 'drawn' : 'empty',
            genes, note: 'not run'};
  }
  // A Cell Grouping panel draws no plot or table: it is drawn when its header counts the groups
  // ("3 groups · 8,090 of 8,090 cells in a group") and lists them.
  if (tile.querySelector('.cgrp-panel')) {
    const m = /([0-9,]+) groups? · ([0-9,]+) of ([0-9,]+) cells in a group/.exec(tile.innerText);
    const groups = m ? Number(m[1].replace(/,/g, '')) : 0;
    return {id, state: groups > 0 && Number(m[2].replace(/,/g, '')) > 0 ? 'drawn' : 'empty', groups};
  }
  const gd = tile.querySelector('.js-plotly-plot');
  if (gd) {
    const points = (gd.data || []).reduce((n, t) => n + ((t.x && t.x.length) || 0), 0);
    return {id, state: points > 0 ? 'drawn' : 'empty', points};
  }
  // DataTables with scrollY draws the header and the body as two tables
  const rows = [...tile.querySelectorAll('table tbody tr')].filter(r => !r.querySelector('.dt-empty')).length;
  return {id, state: rows > 0 ? 'drawn' : 'empty', rows};
})"""

# A closed panel has no tile. It is checked against the state the link restored: the panel manager
# holds it, it is closed (not among the active panels), it has the type its id names and the title the
# file saved. A closed panel absent from the restored state is a failure.
CLOSED_STATE = """([ids, types, configs]) => ids.map(id => {
  const p = window.PanelManager && PanelManager.getPanel(id);
  if (!p) return {id, state: 'missing'};
  if (PanelManager.getActivePanels().includes(p)) return {id, state: 'not closed'};
  if (p.getType() !== types[id]) return {id, state: 'wrong type ' + p.getType()};
  const title = (configs[id] || {}).title;
  if (title && p.getConfig().title !== title) return {id, state: 'wrong title'};
  return {id, state: 'closed'};
})"""

DROPPED = """(input) => {
  const out = {};
  for (const p of (window.PanelManager ? PanelManager.getActivePanels() : [])) {
    const id = p.getId(), given = input[id];
    if (!given || !p.getConfig) continue;
    const kept = p.getConfig() || {};
    // `id` is the file's key for the panel (the writers and the normaliser add it); not every panel's getConfig returns it
    const lost = Object.keys(given).filter(k => k !== 'id' && !(k in kept));
    if (lost.length) out[id] = lost;
  }
  return out;
}"""


def split_panels(view: dict) -> tuple[list[str], dict[str, str]]:
    """The panels a view lists: (ids drawn as a tile, {id: type} of the closed ones).

    Closed panels are the entries of ``layout.panelConfigs`` with no tile in ``layout.hierarchy``
    (static/js/utils/closed-restore.js); the type is the id without its numeric suffix."""
    layout = view["layout"]
    open_ids: list[str] = []

    def visit(node):
        if not isinstance(node, dict):
            return
        if node.get("type") == "tile" and node.get("id"):
            open_ids.append(node["id"])
        elif node.get("type") == "split":
            for child in node.get("children") or []:
                visit(child)

    for node in layout.get("hierarchy") or []:
        visit(node)
    closed = {i: i.rsplit("-", 1)[0] for i in layout["panelConfigs"] if i not in set(open_ids)}
    return open_ids, closed


def _serve(data_dir: Path) -> tuple[subprocess.Popen, str]:
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        # START_LINKS_PORT pins the port (it must be free: bind fails otherwise)
        s.bind(("127.0.0.1", int(os.environ.get("START_LINKS_PORT", "0"))))
        port = s.getsockname()[1]
    env = dict(os.environ, ANNZARRO_HOME=tempfile.mkdtemp(), ANNZARRO_HEADLESS="1",
               PYTHONPATH=str(REPO) + os.pathsep + os.environ.get("PYTHONPATH", ""))
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1",
                             "--port", str(port), "--data-dir", str(data_dir), "--no-browser",
                             "--auth-disabled"], env=env, cwd=REPO,
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    for _ in range(240):
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            return proc, root
        except OSError:
            time.sleep(0.25)
    proc.kill()
    raise SystemExit("server did not start")


def check(files: list[Path] | None = None, shard: tuple[int, int] | None = None,
          require_all: bool = False) -> int:
    """Open every panel set file (or `files`; or shard i of n of them, 0-based) headless."""
    from playwright.sync_api import sync_playwright

    if not (DATA_DIR / PROTOCOL_DATASET).is_dir():
        raise SystemExit(f"{DATA_DIR / PROTOCOL_DATASET} not found: set ANNZARRO_DOCS_DATA to the directory that holds it")
    data_dir = Path(tempfile.mkdtemp(prefix="start-links-"))
    os.symlink(DATA_DIR / PROTOCOL_DATASET, data_dir / PROTOCOL_DATASET)
    neuro = DATA_DIR / "neuro_demo" / "celegans_connectome_cengen.zarr"   # docs/_tools/datasets/celegans_connectome.py
    if neuro.exists():
        os.symlink(neuro, data_dir / neuro.name)
    if os.environ.get("ANNZARRO_SCALE_STORE"):
        os.symlink(Path(os.environ["ANNZARRO_SCALE_STORE"]).resolve(), data_dir / SCALE_STORE)
    proc, root = _serve(data_dir)
    failures = checked = skipped = 0
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            todo = files if files is not None else panel_set_files()
            if shard:
                todo = [f for k, f in enumerate(todo) if k % shard[1] == shard[0]]
            for path in todo:
                ps = json.loads(path.read_text())
                if not (data_dir / ps["dataset"]).exists():
                    print(f"skip {path.parent.name}/{path.stem}: {ps['dataset']} not available")
                    skipped += 1
                    continue
                checked += 1
                link = path.with_suffix(".url.txt").read_text().strip()
                assert link.startswith(START_BASE + "/?dataset_path="), link
                configs = ps["view"]["layout"]["panelConfigs"]
                open_ids, closed = split_panels(ps["view"])
                ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
                ctx.add_init_script("try { localStorage.setItem('annzarro.linkConfirm', 'off'); } catch (e) {}")   # the check opens the link as a visitor who ticked the question away
                page = ctx.new_page()
                errors = []
                page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
                page.on("console", lambda m, errors=errors: errors.append(m.text)
                        if m.type == "error" else None)
                page.goto(root + link[len(START_BASE):])
                states = []
                for _ in range(120):
                    states = page.evaluate(PANEL_STATE, [open_ids, configs])
                    states += page.evaluate(CLOSED_STATE, [list(closed), closed, configs])
                    if all(s["state"] in ("drawn", "closed") for s in states):
                        break
                    page.wait_for_timeout(500)
                page.wait_for_timeout(1000)
                errors += [f"{s['id']}: {s['state']}" for s in states if s["state"] not in ("drawn", "closed")]
                dropped = page.evaluate(DROPPED, {i: configs[i] for i in open_ids})
                cells = page.inner_text("#cell-count")
                status = "ok" if not errors else "FAIL"
                failures += bool(errors)
                print(f"{status:4} {path.parent.name}/{path.stem}: {len(link)} chars, {cells}, "
                      + ", ".join(f"{s['id']} {s.get('points', s.get('rows', s.get('groups', s.get('genes', s['state']))))}"
                                      + (" genes, not run" if "note" in s else " groups" if "groups" in s else "") for s in states)
                      + (f"; dropped settings {dropped}" if dropped else "")
                      + (f"; errors {errors}" if errors else ""))
                ctx.close()      # not the page alone: after 18 contexts left open the next page did not load
            browser.close()
    finally:
        proc.terminate()
        proc.wait(10)
    print(f"checked {checked} of {checked + skipped} link(s), {skipped} skipped (dataset not available)")
    return 1 if failures or not checked or (require_all and skipped) else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=["protocol", "scale", "write", "check"])
    ap.add_argument("--shard", help="check only: I/N, every N-th panel set file starting at I (0-based)")
    ap.add_argument("--require-all", action="store_true", help="check only: fail if any link is skipped")
    args = ap.parse_args()
    what = args.what
    if what == "protocol":
        import_protocol()
    elif what == "scale":
        import_scale()
    elif what == "write":
        write_links()
    else:
        shard = tuple(int(x) for x in args.shard.split("/")) if args.shard else None
        return check(shard=shard, require_all=args.require_all)
    return 0


if __name__ == "__main__":
    sys.exit(main())
