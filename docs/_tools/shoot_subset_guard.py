"""Screenshots for the subset pages of the User guide (docs/user-guide/subsets.md): the filter that follows a switch and the growth question.

Same method as shoot_userguide.py (docs/_tools/shots.py): the shots come from this script, a control is operated by real input, and the
dataset is the docs' bm_aging_annzarro.zarr.

Writes
  docs/_static/screens/user-guide/subsets-filter-notice.png    the notice after a switch that could keep only part of the filter
  docs/_static/screens/user-guide/subsets-growth-dialog.png    the Cell subset dialog with its footer asking Load all / Load M instead
  docs/_static/screens/user-guide/subsets-growth-question.png  the question on a dataset switch: Load all / Load M cells / Stay on

Run (the server starts, shoots and stops inside this one command):
  .venv-docs/bin/python docs/_tools/shoot_subset_guard.py [--port 8819]

Data: bm_aging_annzarro.zarr in ANNZARRO_DOCS_DATA (default ~/annzarro-data), served through a temporary directory of symlinks. A second store,
bm_aging_other.zarr, is made there as a folder of symlinks to the same arrays; only its obs table lacks the `Age` column, so a switch to it
cannot keep a filter on Age (nothing is copied or written to the data). The store has 8,090 cells, far under the default 200,000 cells above
which the server shows a subset by itself, so the server runs with a lowered threshold (a scratch configuration, said in the captions).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from shots import DATA_DIR, Session  # noqa: E402
from shoot_userguide import OUT, cell_plot, ds, finish, tile, view  # noqa: E402

A = "bm_aging_annzarro.zarr"
B = "bm_aging_other.zarr"
# the server shows a subset by itself above 2,000 cells, of 1,000 cells, and draws large plots above 4,000 points
LOWERED = "ui:\n  defaults:\n    subset_threshold: 2000\n    subset_size: 1000\n    large_plot_points: 4000\n"


def make_other_store(data_dir: Path) -> None:
    """bm_aging_other.zarr: the arrays of A by symlink, its obs table without `Age` (the table's metadata is rewritten, the arrays are not touched)."""
    src, dst = (DATA_DIR / A).resolve(), data_dir / B
    shutil.rmtree(dst, ignore_errors=True)
    (dst / "obs").mkdir(parents=True)
    for name in os.listdir(src):
        if name not in (".zattrs", ".zmetadata", "obs"):
            (dst / name).symlink_to(src / name)
    shutil.copy(src / ".zattrs", dst / ".zattrs")
    for name in os.listdir(src / "obs"):
        if name not in ("Age", ".zattrs"):
            (dst / "obs" / name).symlink_to(src / "obs" / name)
    attrs = json.loads((src / "obs" / ".zattrs").read_text())
    attrs["column-order"] = [c for c in attrs["column-order"] if c != "Age"]
    (dst / "obs" / ".zattrs").write_text(json.dumps(attrs, indent=2))
    meta = json.loads((src / ".zmetadata").read_text())
    meta["metadata"] = {k: v for k, v in meta["metadata"].items() if not k.startswith("obs/Age/")}
    meta["metadata"]["obs/.zattrs"] = attrs
    (dst / ".zmetadata").write_text(json.dumps(meta))


def condition(page, n, column, values):
    """The n-th filter row of the Cell subset dialog: `column in values`."""
    page.click("#subset-add-condition")
    row = page.locator("#subset-conditions .subset-condition").nth(n)
    row.locator(".subset-col").select_option(column)
    row = page.locator("#subset-conditions .subset-condition").nth(n)
    # a category column is ticked in the list under the row (the row's summary button opens it; a new row starts open)
    body = row.locator("xpath=following-sibling::div[contains(@class,'subset-ticks')][1]")
    for name in values.split(","):
        body.get_by_label(name.strip(), exact=True).check()
    page.wait_for_function("() => /pass the filter/.test(document.getElementById('subset-total').textContent)", timeout=30_000)


def settled(page):
    page.wait_for_function("() => !document.querySelector('#subset-button[aria-busy=\"true\"]')", timeout=60_000)


def snap(page, selector, name, pad=3):
    """The element and `pad` pixels around it, to OUT/name.png (the page is not scrolled or resized)."""
    page.mouse.move(2, 2)
    time.sleep(0.4)
    box = page.locator(selector).last.bounding_box()
    vp = page.viewport_size
    clip = {"x": max(0, box["x"] - pad), "y": max(0, box["y"] - pad)}
    clip["width"] = min(vp["width"] - clip["x"], box["width"] + 2 * pad)
    clip["height"] = min(vp["height"] - clip["y"], box["height"] + 2 * pad)
    path = OUT / f"{name}.png"
    page.screenshot(path=str(path), clip=clip)
    finish(path)


def shoot(sh, data_dir):
    a, b = ds(A, data_dir), ds(B, data_dir)
    v = view(tile("cell-plot-G"), {"cell-plot-G": cell_plot("cell-plot-G", "Cell type", {"type": "obs", "key": "highres_celltype", "column": ""})})
    page = sh.open(v, dataset=a, viewport={"width": 1400, "height": 900})
    sh.ready(page)
    page.wait_for_function("() => /of 8,090/.test(document.getElementById('cell-count').textContent)", timeout=60_000)
    page.wait_for_function("() => !!(window.annzarro && window.annzarro.openDataset)", timeout=60_000)
    sh.log.append("guard: opened on " + page.inner_text("#cell-count"))

    # 1. a filter on two columns and a size of 3,000 cells; the next dataset has no Age column: the notice says what was kept
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible", timeout=10_000)
    if not page.is_checked("#subset-enabled"):
        page.check("#subset-enabled")
    page.fill("#subset-n", "3000")
    condition(page, 0, "highres_celltype", "HSC, LMPP, GMP, Monocyte")
    condition(page, 1, "Age", "Old")
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled", timeout=30_000)
    page.click("#subset-apply")
    settled(page)
    sh.ready(page)
    sh.log.append("guard: applied " + page.inner_text("#cell-count"))
    page.evaluate("(p) => { window.annzarro.openDataset(p); }", b)
    page.wait_for_selector(".notification:has-text('Filter partly kept')", timeout=60_000)
    snap(page, ".notification:has-text('Filter partly kept')", "subsets-filter-notice")
    sh.log.append("guard: notice = " + page.locator(".notification:has-text('Filter partly kept')").last.inner_text().replace("\n", " | "))
    sh.ready(page)
    page.evaluate("(p) => { window.annzarro.openDataset(p); }", a)
    page.wait_for_function("(p) => !!document.querySelector('#dataset-button') && /bm_aging_annzarro/.test(document.querySelector('#dataset-button').textContent)", arg=a, timeout=60_000)
    sh.ready(page)

    # 2. back on 1,000 cells of the Old cells; then every cell of them is more than the 1,000 shown now, so the dialog asks
    #    (a size typed as a number never does)
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible", timeout=10_000)
    page.locator("#subset-conditions .subset-condition").first.locator(".subset-remove").click()
    page.fill("#subset-n", "1000")
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled", timeout=30_000)
    page.click("#subset-apply")
    settled(page)
    sh.ready(page)
    sh.log.append("guard: back to " + page.inner_text("#cell-count"))
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible", timeout=10_000)
    if not page.is_checked("#subset-n-all"):
        page.check("#subset-n-all")
    page.wait_for_selector("#subset-load-all:visible", timeout=30_000)
    # the notice of the switch back (the filter kept again) stays out of the dialog's corner
    page.evaluate("() => document.querySelectorAll('.notification').forEach(e => e.remove())")
    time.sleep(0.6)
    page.locator("#subset-modal .modal-content").screenshot(path=str(OUT / "subsets-growth-dialog.png"))
    finish(OUT / "subsets-growth-dialog.png")
    sh.log.append("guard: dialog = " + page.inner_text("#subset-guard") + " | " + page.inner_text("#subset-load-all") + " | " + page.inner_text("#subset-load-sample"))
    page.click("#subset-load-all")
    settled(page)
    sh.ready(page)
    sh.log.append("guard: after load all " + page.inner_text("#cell-count"))

    # 3. a switch to the dataset without Age: the filter cannot follow, so every cell would load, far more than the cells of Old
    page.evaluate("(p) => { window.annzarro.openDataset(p); }", b)
    page.wait_for_selector(".notification-ask", timeout=60_000)
    time.sleep(0.6)
    snap(page, ".notification-ask", "subsets-growth-question")
    sh.log.append("guard: question = " + page.inner_text(".notification-ask").replace("\n", " | "))
    page.click(".notification-ask button[data-action='stay']")
    page.context.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8819)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    data_dir = Path(tempfile.mkdtemp(prefix="annzarro-subsetguard-"))
    (data_dir / A).symlink_to(DATA_DIR / A)
    make_other_store(data_dir)
    cfg = Path(tempfile.mkdtemp(prefix="annzarro-lowered-threshold-")) / "site.yaml"
    cfg.write_text(LOWERED)
    with Session(a.port, OUT, data_dir=data_dir, config=cfg) as sh:
        shoot(sh, data_dir)
