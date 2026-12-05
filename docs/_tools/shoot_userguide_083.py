"""Screenshots for the 0.8.3 pages of the User guide: Open link..., large 3D, the try-anyway question and the Drawing mode control.

Same method as shoot_subset_guard.py (docs/_tools/shots.py): real input on the page, the docs' bm_aging_annzarro.zarr, headless Chromium.

Writes (docs/_static/screens/user-guide/)
  open-link-dialog.png      the Open link... dialog with a link pasted: the card and its one-line preview
  open-link-clipboard.png   the "Link on the clipboard" notice after a link is pasted outside a field
  large-3d-plot.png         a 3D Cell Plot in large-plot mode, with the tags in its status strip
  try-anyway-prompt.png     the question before a 3D plot above ui.defaults.three_d_max_points is drawn
  drawing-mode.png          Plot Options > Points > Drawing mode

The store has 8,090 cells, so the servers run with lowered limits (a scratch configuration, said in the captions): large_plot_points 4,000,
and three_d_max_points 20,000 (the large 3D plot) or 5,000 (the question).

Run (each server starts, shoots and stops inside this one command; the interpreter must have annzarro installed):
  python docs/_tools/shoot_userguide_083.py --port 8911

Data: bm_aging_annzarro.zarr, through a scratch directory holding one symlink to ANNZARRO_DOCS_DATA/bm_aging_annzarro.zarr. Nothing is written to the data.
Set ANNZARRO_HOME to a scratch directory so no state of the user's own is read or written.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from shots import DATA_DIR, Session, start_link  # noqa: E402
from shoot_userguide import OUT, cell_plot, finish, tile, view  # noqa: E402

A = "bm_aging_annzarro.zarr"
UMAP3 = [{"type": "obsm", "key": "X_umap_3d", "column": str(i)} for i in range(3)]
COLOR = {"type": "obs", "key": "highres_celltype", "column": ""}
VIEWPORT = {"width": 1400, "height": 900}
LOW = "ui:\n  defaults:\n    large_plot_points: 4000\n    three_d_max_points: {three_d}\n"


def plot_view(z=True, **kw):
    cfg = cell_plot("cell-plot-A", "UMAP", COLOR, x=UMAP3[0], y=UMAP3[1], z=UMAP3[2] if z else None, **kw)
    return view(tile("cell-plot-A"), {"cell-plot-A": cfg})


def snap_clip(page, selectors, name, pad=8):
    """The union of the elements, and `pad` pixels around it."""
    page.mouse.move(2, 2)
    time.sleep(0.5)
    boxes = [page.locator(s).first.bounding_box() for s in selectors]
    x0 = max(0, min(b["x"] for b in boxes) - pad)
    y0 = max(0, min(b["y"] for b in boxes) - pad)
    x1 = max(b["x"] + b["width"] for b in boxes) + pad
    y1 = max(b["y"] + b["height"] for b in boxes) + pad
    path = OUT / f"{name}.png"
    page.screenshot(path=str(path), clip={"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0})
    finish(path)


def shoot_open_link(sh, link):
    page = sh.open(plot_view(z=False), dataset=A, viewport=VIEWPORT)
    sh.ready(page)
    page.click("#btn-open-link")
    page.wait_for_selector("#open-link-field", state="visible", timeout=10_000)
    page.fill("#open-link-field", link)
    page.wait_for_selector("#open-link-card:not([hidden])", timeout=30_000)
    time.sleep(1.0)
    sh.log.append("open-link: preview = " + page.inner_text("#open-link-preview").replace("\n", " | "))
    sh.log.append("open-link: card = " + page.inner_text("#open-link-card").replace("\n", " | "))
    page.mouse.move(2, 2)
    page.add_style_tag(content="#notification-container, .notification { display: none !important; }")
    time.sleep(0.4)
    path = OUT / "open-link-dialog.png"
    page.locator("#open-link-modal .modal-content").screenshot(path=str(path))
    finish(path)
    page.keyboard.press("Escape")
    page.wait_for_selector("#open-link-modal", state="hidden", timeout=10_000)
    page.context.close()

    # a link pasted outside a field: the notice asks (a paste event with the text, as a Cmd+V on the page would deliver it)
    page = sh.open(plot_view(z=False), dataset=A, viewport=VIEWPORT)
    sh.ready(page)
    page.evaluate("""(text) => {
        const dt = new DataTransfer(); dt.setData('text/plain', text);
        document.body.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
    }""", link)
    page.wait_for_selector(".notification-ask", timeout=30_000)
    time.sleep(0.8)
    sh.log.append("clipboard: notice = " + page.inner_text(".notification-ask").replace("\n", " | "))
    snap_clip(page, [".notification-ask"], "open-link-clipboard", pad=4)
    page.context.close()


def shoot_large_3d(sh):
    page = sh.open(plot_view(pointSize=2), dataset=A, viewport=VIEWPORT)
    sh.ready(page)
    time.sleep(1.5)
    status = page.locator('.tile[data-tile-id="cell-plot-A"] .plot-status')
    sh.log.append("large3d: strip = " + (status.first.inner_text().replace("\n", " | ") if status.count() else "none"))
    page.add_style_tag(content="#notification-container, .notification, .modebar-container { display: none !important; }")
    page.mouse.move(2, 2)
    time.sleep(0.4)
    path = OUT / "large-3d-plot.png"
    page.locator('.tile[data-tile-id="cell-plot-A"] .tile-content').screenshot(path=str(path))
    finish(path)
    page.context.close()


def shoot_try_prompt(sh):
    page = sh.open(plot_view(), dataset=A, viewport=VIEWPORT)
    time.sleep(3.0)
    tid = '.tile[data-tile-id="cell-plot-A"]'
    sh.log.append("try: panel = " + page.locator(tid).inner_text()[:900].replace("\n", " | "))
    page.add_style_tag(content=".modebar-container { display: none !important; }")
    page.mouse.move(2, 2)
    time.sleep(0.4)
    # the refusal's own link opens the question (real input on the page's link)
    page.locator(tid).get_by_text("Try anyway", exact=True).first.click()
    time.sleep(1.5)
    sh.log.append("try: question = " + page.inner_text(".notification-ask").replace("\n", " | "))
    snap_clip(page, [".notification-ask"], "try-anyway-prompt", pad=4)
    page.context.close()


def shoot_drawing_mode(sh):
    page = sh.open(plot_view(z=False), dataset=A, viewport=VIEWPORT)
    sh.ready(page)
    tid = '.tile[data-tile-id="cell-plot-A"]'
    page.locator(tid + " .tile-toggle-controls").first.click()
    sh.ready(page)
    page.evaluate("window.dispatchEvent(new Event('resize'))")
    page.locator(tid + " [id^=aesthetics-menu-btn]").click()
    time.sleep(1.2)
    sec = page.locator("[data-popover='plot-options'] details[data-section=points] > summary")
    sh.log.append("mode: points summaries = %d" % sec.count())
    if sec.count():
        sec.first.click()
    time.sleep(0.5)
    page.add_style_tag(content="#notification-container, .notification { display: none !important; }")
    page.mouse.move(2, 2)
    time.sleep(0.4)
    path = OUT / "drawing-mode.png"
    page.locator("[data-popover='plot-options']").first.screenshot(path=str(path))
    finish(path)
    page.context.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8911)
    ap.add_argument("--only", default="", help="open-link, large3d, try, mode (default: all)")
    a = ap.parse_args()
    if a.port == 8798:
        sys.exit("never 8798")
    OUT.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="annzarro-shots083-"))
    os.environ["ANNZARRO_HOME"] = str(scratch / "home")
    data_dir = scratch / "data"
    data_dir.mkdir()
    (data_dir / A).symlink_to(DATA_DIR / A)
    link = start_link(A, plot_view(z=False))
    only = set(filter(None, a.only.split(",")))
    for key, three_d, fn in (("open-link", 20000, lambda sh: shoot_open_link(sh, link)),
                             ("large3d", 20000, shoot_large_3d),
                             ("mode", 20000, shoot_drawing_mode),
                             ("try", 5000, shoot_try_prompt)):
        if only and key not in only:
            continue
        cfg = scratch / f"{key}.yaml"
        cfg.write_text(LOW.format(three_d=three_d))
        with Session(a.port, OUT, data_dir=data_dir, config=cfg) as sh:
            fn(sh)


if __name__ == "__main__":
    main()
