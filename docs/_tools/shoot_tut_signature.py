"""Screenshots and numbers for the tutorial "Gene signatures from cut-offs, scored on every cell"
(docs/tutorials/signature-score.md): which genes change with age in monocytes, and is the change already there in their progenitors.

It drives the real interface the way the page tells a reader to: gene lists from cut-offs on the stored fold change and on the
fraction of monocytes that express a gene (a Gene Table filter, then Add from in a Gene Signature), where the lists are
expressed, a signature with two sides read across ages, and the lineage. It stops with "STEP FAILED" when the application does
not do what the page says. Every number the page quotes is printed in the log; numbers the design computed offline are compared
with the app's ("CHECK ok" / "CHECK DIFF"), and the app wins.

Run (it starts its own server on --port):
  python docs/_tools/shoot_tut_signature.py [--port 8862]

Data: bm_aging_annzarro.zarr in ANNZARRO_DOCS_DATA (default ~/annzarro-data).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from shots import Session, panelset_file, split, start_link, tile  # noqa: E402
from tut_ui import (T, add_panel, make_signature, agg_button, agg_menu, axis_sel, choose_agg, controls_dump, data_dir_with, fail, make_gene_table,  # noqa: E402
                    csv_of, hover_table, open_plain, pick_set, plot_colors, plot_data, rename, until)

DOCS = HERE.parent
OUT = DOCS / "_static" / "screens" / "tutorials"
VIEWS = HERE / "views"
PANELSETS = DOCS / "_static" / "panelsets" / "tutorials"
STORE = "bm_aging_annzarro.zarr"
FC = "kompot_de_Young_to_Old_fold_change"


def shot_tile(page, pid, name):
    page.add_style_tag(content="#notification-container, .notification, .hoverlayer { display: none !important; }")
    page.evaluate("(t) => document.querySelector(t).scrollIntoView({block: 'start'})", T(pid))
    page.evaluate("() => { const a = document.activeElement; if (a && a.blur) a.blur(); }")
    page.mouse.move(2, 2)
    page.wait_for_timeout(500)
    box = page.locator(T(pid)).bounding_box()
    vh = page.viewport_size["height"]
    if box["y"] + box["height"] > vh:
        box["height"] = vh - box["y"]
    page.screenshot(path=str(OUT / f"{name}.png"), clip=box)


def save_view(page, name, tiles, closed, title):
    """The panels as they are now, as a view for a "Start here" link: `tiles` open side by side, `closed` kept closed."""
    view = page.evaluate("() => window.sessionManager.captureView()")
    cfgs = view["layout"]["panelConfigs"]
    keep = {i: cfgs[i] for i in list(tiles) + list(closed)}
    node = tile(tiles[0])
    for other in tiles[1:]:
        node = split("horizontal", node, tile(other), 50)
    view["layout"] = {"v": 1, "hierarchy": [node], "controlState": {i: False for i in keep}, "panelConfigs": keep}
    for k in ("subset", "sessionStyles"):
        view.pop(k, None)
    VIEWS.mkdir(exist_ok=True)
    PANELSETS.mkdir(parents=True, exist_ok=True)
    (VIEWS / f"tut-signature-{name}.json").write_text(json.dumps(view, indent=1) + "\n")
    (PANELSETS / f"tut-signature-{name}.json").write_text(json.dumps(panelset_file(title, view, STORE), indent=1) + "\n")
    (PANELSETS / f"tut-signature-{name}.url.txt").write_text(start_link(STORE, view) + "\n")


def side_by_side(a, b, out):
    """Two shots of one tile next to each other, the pieces removed."""
    from PIL import Image
    ia, ib = Image.open(OUT / f"{a}.png").convert("RGB"), Image.open(OUT / f"{b}.png").convert("RGB")
    sheet = Image.new("RGB", (ia.width + ib.width + 40, max(ia.height, ib.height)), "white")
    sheet.paste(ia, (0, 0))
    sheet.paste(ib, (ia.width + 40, 0))
    sheet.save(OUT / f"{out}.png", optimize=True)
    (OUT / f"{a}.png").unlink()
    (OUT / f"{b}.png").unlink()


def finish(prefix="sig-"):
    """Re-save this page's shots; a large one as 256 colours (as shoot_we_steps.py does)."""
    from PIL import Image
    for path in sorted(OUT.glob(f"{prefix}*.png")):
        im = Image.open(path).convert("RGB")
        im.save(path, optimize=True)
        if path.stat().st_size > 400_000:
            im.quantize(colors=256, method=Image.Quantize.MEDIANCUT).save(path, optimize=True)


def np_mean(v):
    return sum(v) / len(v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8862)
    args = ap.parse_args()
    d = data_dir_with(STORE)
    OUT.mkdir(parents=True, exist_ok=True)
    with Session(port=args.port, out=OUT, data_dir=d) as sh:
        log = sh.log.append
        log(f"date of the shots: {date.today().isoformat()}")
        page = open_plain(sh, d / STORE, viewport={"width": 1600, "height": 1400})
        shoot(sh, page, log)
    finish()


def add_grouping(page, title, columns):
    """A Cell Grouping with one factor per obs column."""
    cg = add_panel(page, "cell-grouping")
    gt = T(cg)
    for i, column in enumerate(columns):
        page.locator(f"{gt} button.cgrp-add").first.click()
        page.wait_for_timeout(500)
        page.locator("button.cgrp-add-item:visible").filter(has_text="Column").first.click()
        page.wait_for_timeout(600)
        sels = page.locator(f"{gt} select[class*='cgrp-addrow']")
        sels.nth(0).select_option("obs")
        page.wait_for_timeout(300)
        sels.nth(1).select_option(column)
        page.locator(f"{gt} button.btn-primary", has_text="Add").first.click()
        page.wait_for_timeout(2500)
    rename(page, cg, title)
    page.wait_for_timeout(1000)
    return cg


def mono_table(page, grouping_title, title, op, value, log):
    """A Gene Table of the called genes (`is_de`) with two columns computed live over the Monocyte group (the Cell groupings tab):
    the mean fold change and the fraction of cells with a count; filtered on is_de, the mean fold change and the fraction."""
    pid = add_panel(page, "gene-table")
    t = T(pid)
    page.wait_for_selector(f"{t} .nav-link", timeout=30000)
    page.locator(f"{t} .nav-link", has_text="var").first.click()
    page.wait_for_timeout(400)
    page.locator(f"{t} label:text-is('kompot_de_Young_to_Old_is_de')").first.click()
    page.locator(f"{t} .nav-link", has_text="Cell groupings").first.click()
    page.wait_for_timeout(800)
    row = page.locator(f"{t} .az-score-group:has(.az-score-group-title[title='{grouping_title}'])").first
    row.locator("select").nth(0).select_option("Monocyte")
    page.wait_for_timeout(400)
    row.locator("select").nth(1).select_option(FC)
    page.wait_for_timeout(600)
    log(f"{title}: aggregation button of the add row reads: {row.locator('button.az-score-add-agg').inner_text()!r}")
    row.locator("button.az-score-add-btn").click()
    page.wait_for_timeout(1000)
    row = page.locator(f"{t} .az-score-group:has(.az-score-group-title[title='{grouping_title}'])").first
    row.locator("select").nth(0).select_option("Monocyte")
    page.wait_for_timeout(400)
    row.locator("select").nth(1).select_option("logged_counts")
    page.wait_for_timeout(600)
    row.locator("button.az-score-add-agg").click()
    page.locator("[data-popover='aggregation']").wait_for(state="visible")
    log(f"{title}: statistics offered: " + json.dumps(page.evaluate("() => [...document.querySelectorAll(\"[data-popover='aggregation'] [data-agg]\")].map(r => [r.dataset.agg, r.querySelector('.axis-agg-name').textContent])")))
    page.click("[data-popover='aggregation'] [data-agg='fraction_of_cells']")
    page.wait_for_timeout(600)
    row.locator("button.az-score-add-btn").click()
    page.wait_for_timeout(1000)
    page.locator(f"{t} button", has_text="Apply Changes").click()
    page.wait_for_timeout(5000)
    heads = page.evaluate("(t) => [...document.querySelectorAll(t + ' .dataTables_scrollHead th')].map(e => e.textContent.trim())", t)
    log(f"{title}: headers {heads}")
    rename(page, pid, title)
    fc_col = [h for h in heads if h.startswith("Monocyte") and "fold_change" in h][0]
    fr_col = [h for h in heads if h.startswith("Monocyte") and "logged_counts" in h][0]
    for i, (col, cond, val) in enumerate([("kompot_de_Young_to_Old_is_de", "Equals", "Yes"), (fc_col, op, value), (fr_col, "Greater Than", "0.1")]):
        page.locator(f"{t} button", has_text="Add Condition").first.click()
        page.wait_for_timeout(800)
        c = page.locator(f"{t} .dtsb-criteria").nth(i)
        c.locator(".dtsb-data").select_option(label=col)
        page.wait_for_timeout(600)
        c.locator(".dtsb-condition").select_option(label=cond)
        page.wait_for_timeout(600)
        sel = c.locator("select.dtsb-value")
        if sel.count():
            sel.first.select_option(label=str(val))
        else:
            c.locator("input.dtsb-value").first.fill(str(val))
            c.locator("input.dtsb-value").first.press("Tab")
        page.wait_for_timeout(1500)
        n = page.evaluate("(i) => window.PanelManager.getPanel(i).getConfig().currentEntries.length", pid)
        log(f"{title}: after condition {i + 1} ({col} {cond} {val}): {n} genes")
    names = page.evaluate("(i) => window.PanelManager.getPanel(i).getConfig().currentEntries.map(e => e.name || e.gene || e.id || JSON.stringify(e).slice(0, 60))", pid)
    rows = page.evaluate("(t) => [...document.querySelectorAll(t + ' tbody tr')].map(r => [...r.children].map(c => c.textContent.trim()).join(' | '))", t)
    log(f"{title}: rows (gene | called | mean fold change | fraction): " + " ;; ".join(rows))
    strip = page.evaluate("(t) => (document.querySelector(t + ' .dataTables_info') || {}).textContent", t)
    log(f"{title}: info strip {strip!r}")
    return pid, len(names), names


def add_from(page, sig_tile, table_title, side=None):
    """Add from the genes of a gene table (Add as Up or Down when the signature has directions)."""
    if side:
        page.locator(f"{sig_tile} button.gsig-segopt", has_text=side).first.click()
        page.wait_for_timeout(300)
    page.locator(f"{sig_tile} button", has_text="Add from").first.click()
    page.wait_for_timeout(500)
    page.locator("button.gs-menu__item:visible").filter(has_text=table_title).first.click()
    page.wait_for_timeout(2000)


def one_row(page, plot_tile, index):
    page.locator(f"{plot_tile} select[class*='cgene-section']").nth(index).select_option("One row")
    page.wait_for_timeout(1500)


def add_section(page, plot_tile, name):
    page.locator(f"{plot_tile} button.cgene-add").first.click()
    page.wait_for_timeout(600)
    page.locator("button.cgene-add-item:visible").filter(has_text=name).first.click()
    page.wait_for_timeout(1500)


def cell_gene(page, groups, layer="logged_counts", by_grouping=None):
    pid = add_panel(page, "cell-gene")
    t = T(pid)
    if by_grouping is not None:
        page.locator(f"{t} select.cgene-axis-type").select_option(label="Cell Grouping")
        page.wait_for_timeout(500)
        page.locator(f"{t} select.cgene-axis-key").select_option(label=by_grouping)
    else:
        page.locator(f"{t} select.cgene-axis-type").select_option("obs")
        page.locator(f"{t} select.cgene-axis-key").select_option(groups)
    page.wait_for_timeout(1500)
    page.locator(f"{t} select.cgene-color-layer").select_option(layer)
    return pid


def paste(page, sig_tile, genes, side=None, log=None, name=""):
    """Paste a gene list into a signature panel (Add as `side` when it has directions); returns the preview's text."""
    page.locator(f"{sig_tile} button", has_text="Paste or upload").first.click()
    page.locator(f"{sig_tile} textarea").first.fill(", ".join(genes))
    page.locator(f"{sig_tile} button", has_text="Preview").first.click()
    page.wait_for_timeout(800)
    if side:
        page.locator(f"{sig_tile} select.gp-addas").select_option(label=side)
        page.wait_for_timeout(300)
    text = page.inner_text(sig_tile).replace("\n", " | ")
    if log:
        log(f"paste preview {name}: " + text[:600])
    return text


def exact(name):
    return re.compile(rf"^\s*{re.escape(name)}\s*$")


def add_section_exact(page, plot_tile, name):
    page.locator(f"{plot_tile} button.cgene-add").first.click()
    page.wait_for_timeout(600)
    page.locator("button.cgene-add-item:visible").filter(has_text=exact(name)).first.click()
    page.wait_for_timeout(1500)


def signature_from(page, title, tables, log, sides=None):
    """A Gene Signature filled with Add from, one table at a time (`sides` gives Up or Down for each, for a signature with two sides)."""
    sig = add_panel(page, "gene-signature")
    st = T(sig)
    rename(page, sig, title)
    if sides:
        page.locator(f"{st} button", has_text="Up/Down").first.click()
        page.wait_for_timeout(500)
    for i, table in enumerate(tables):
        add_from(page, st, table, sides[i] if sides else None)
        log(f"{title} after Add from {table}: " + page.inner_text(st).replace("\n", " | ")[:360])
    return sig


def one_row_color(page, tile_, pid):
    page.locator(f"{tile_} button.cgene-color").first.click()
    page.wait_for_timeout(400)
    page.locator(".axis-agg-item[data-agg='zscore_mean']").click()
    page.wait_for_timeout(3000)


CHECKS = []


def expect(log, what, got, want):
    """Compare a number the page quotes with the design's offline value; the app wins, a difference is logged and kept."""
    ok = got == want
    CHECKS.append((what, got, want, ok))
    log(f"CHECK {'ok  ' if ok else 'DIFF'} {what}: app {got!r}, design {want!r}")


def sections_ready(page, tile_, n):
    until(page, "([t, n]) => document.querySelectorAll(t + \" select[class*='cgene-section']\").length >= n", f"{n} sections", [tile_, n], timeout=30)


def csv_values(df, prefix):
    col = [c for c in df.columns if c.startswith(prefix)][0]
    return {sec: part.set_index("Group")[col] for sec, part in df.groupby("Section")}


def shoot(sh, page, log):
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="sig-csv-"))
    DOWN, UP, RESP = "Down with age in monocytes", "Up with age in monocytes", "Monocyte aging response"
    # ---- 1. a gene list from a cut-off: called genes, mean fold change in monocytes beyond 0.15, expressed in more than a tenth of them
    add_grouping(page, "Cell type", ["midres_celltype"])
    t_dn, n_dn, names_dn = mono_table(page, "Cell type", "Down in monocytes table", "Less Than", "-0.15", log)
    shot_tile(page, t_dn, "sig-table-lo")
    t_up, n_up, names_up = mono_table(page, "Cell type", "Up in monocytes table", "Greater Than", "0.15", log)
    expect(log, "Up in monocytes table genes", n_up, 17)
    expect(log, "Down in monocytes table genes", n_dn, 9)
    sigU = signature_from(page, UP, ["Up in monocytes table"], log)
    shot_tile(page, sigU, "sig-add-from")
    sigD = signature_from(page, DOWN, ["Down in monocytes table"], log)
    # ---- 2. where the genes are expressed
    cp = add_panel(page, "cell-plot")
    ct = T(cp)
    pick_set(page, ct, "color", sigD, layer="logged_counts")
    until(page, "(t) => { const g = document.querySelector(t + ' .js-plotly-plot'); return !!g && (g.data || []).some(d => d.marker && d.marker.color && d.marker.color.length > 1000); }", "the coloured UMAP", ct, timeout=120)
    page.wait_for_timeout(1500)
    rows = agg_menu(page, ct, "color")
    log("aggregation list: " + json.dumps([(r["v"], r["sym"], r["name"], r["off"], r["why"] or r["title"]) for r in rows]))
    agg_menu(page, ct, "color", keep_open=True)
    shot_tile(page, cp, "sig-agg-button")
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    shot_tile(page, cp, "sig-umap-lo")
    colors = plot_colors(page, cp)
    log(f"{DOWN} z-score mean on the UMAP: min {min(colors):.2f}, max {max(colors):.2f}")
    pick_set(page, ct, "color", sigU, layer="logged_counts")
    page.wait_for_timeout(3500)
    shot_tile(page, cp, "sig-umap-hi")
    colors = plot_colors(page, cp)
    log(f"{UP} z-score mean on the UMAP: min {min(colors):.2f}, max {max(colors):.2f}")
    side_by_side("sig-umap-lo", "sig-umap-hi", "sig-umap")
    cgt = cell_gene(page, None, by_grouping="Cell type")
    for name in (DOWN, UP):
        add_section_exact(page, T(cgt), name)
    sections_ready(page, T(cgt), 2)
    for i in (0, 1):
        one_row(page, T(cgt), i)
    one_row_color(page, T(cgt), cgt)
    shot_tile(page, cgt, "sig-three-rows")
    page.locator(f"{T(cgt)} button.cgene-options-btn").first.click()
    page.wait_for_timeout(600)
    log("Plot Options, gap lines: " + str(page.evaluate("() => [...document.querySelectorAll('[data-popover]')].filter(e => e.getBoundingClientRect().width).flatMap(e => e.innerText.split('\\n')).filter(l => /Gap|SECTIONS|Sections/.test(l))")))
    page.keyboard.press("Escape")
    page.wait_for_timeout(400)
    d1 = csv_of(page, cgt, str(tmp / "type.csv"))
    by_type = csv_values(d1, "Z-score")
    for sec, v in by_type.items():
        v = v.sort_values(ascending=False)
        log(f"  {sec} by cell type, all groups: " + ", ".join(f"{k} {float(x):.2f}" for k, x in v.items()))
    for sec, v in by_type.items():
        log(f"  {sec} table rows: " + "; ".join(f"{k} {float(v[k]):.2f}" for k in ("Monocyte", "Mono P", "Neutrophil", "LMPP", "HSC", "Pre-B cell") if k in v.index))
    # ---- 3. a signature with two sides, read across ages
    sigUD = add_panel(page, "gene-signature")
    st = T(sigUD)
    rename(page, sigUD, RESP)
    page.locator(f"{st} button", has_text="Up/Down").first.click()
    page.wait_for_timeout(500)
    add_from(page, st, "Up in monocytes table", "Up")
    add_from(page, st, "Down in monocytes table", "Down")
    log(f"{RESP} panel: " + page.inner_text(st).replace("\n", " | ")[:360])
    shot_tile(page, sigUD, "sig-panel")
    pick_set(page, ct, "color", sigUD, layer="logged_counts")
    page.wait_for_timeout(3500)
    rows = agg_menu(page, ct, "color")
    log("aggregation list with down genes: " + json.dumps([(r["v"], r["off"], r["why"] or r["title"]) for r in rows]))
    page.locator(f"{st} button", has_text="Methods").first.click()
    page.wait_for_timeout(600)
    shot_tile(page, sigUD, "sig-methods")
    page.keyboard.press("Escape")
    g_age = add_grouping(page, "Cell type by age", ["midres_celltype", "Age"])
    gtxt = page.inner_text(T(g_age)).replace("\n", " | ")
    log("Cell type by age: " + gtxt[:260])
    for key in ("Monocyte | Young", "Monocyte | Mid", "Monocyte | Old", "HSC | Young"):
        m = re.search(re.escape(key) + r"\s*\|?\s*([\d,]+)", gtxt)
        log(f"  group {key}: cells {m.group(1) if m else 'not found in panel text'}")
    shot_tile(page, g_age, "sig-grouping")
    cga = cell_gene(page, None, by_grouping="Cell type by age")
    for name in (DOWN, UP, RESP):
        add_section_exact(page, T(cga), name)
    sections_ready(page, T(cga), 3)
    for i in (0, 1, 2):
        one_row(page, T(cga), i)
    one_row_color(page, T(cga), cga)
    page.locator(f"{T(cga)} select.cgene-mode").select_option(label="Heatmap")
    page.wait_for_timeout(2000)
    page.locator(f"{T(cga)} button.cgene-swap").first.click()
    page.wait_for_timeout(2500)
    shot_tile(page, cga, "sig-age-rows")
    d2 = csv_of(page, cga, str(tmp / "age.csv"))
    by_age = csv_values(d2, "Z-score")
    ct_names = sorted({k.rsplit(" | ", 1)[0] for k in by_age[UP].index})
    log(f"cell types in the age plot: {len(ct_names)}; groups {len(by_age[UP])}")
    expect(log, "groups of Cell type by age", len(by_age[UP]), 57)
    for ctn in ("Monocyte", "Mono P", "LMPP", "Neutrophil", "T cell", "HSC"):
        for sec in (UP, DOWN, RESP):
            v = by_age[sec]
            log(f"  {sec} | {ctn}: " + " / ".join(f"{float(v[f'{ctn} | {a}']):.2f}" if f"{ctn} | {a}" in v.index else "-" for a in ("Young", "Mid", "Old")))
    rises = [c for c in ct_names if all(f"{c} | {a}" in by_age[RESP].index for a in ("Young", "Old")) and by_age[RESP][f"{c} | Old"] > by_age[RESP][f"{c} | Young"]]
    both = [c for c in ct_names if all(f"{c} | {a}" in by_age[RESP].index for a in ("Young", "Old"))]
    log(f"response rises Young to Old in {len(rises)} of {len(both)} cell types with both ages; not: {sorted(set(both) - set(rises))}")
    for sec in (UP, DOWN, RESP):
        v = by_age[sec]
        ch = {c: float(v[f"{c} | Old"] - v[f"{c} | Young"]) for c in both}
        top = sorted(ch.items(), key=lambda kv: -abs(kv[1]))[:6]
        log(f"  {sec}: Old minus Young per cell type, largest: " + ", ".join(f"{k} {x:+.2f}" for k, x in top) + f"; Monocyte {ch.get('Monocyte', float('nan')):+.2f}, Mono P {ch.get('Mono P', float('nan')):+.2f}, Neutrophil {ch.get('Neutrophil', float('nan')):+.2f}")
    # ---- 4. along the lineage
    g_stage = add_grouping(page, "Stage", ["highres_celltype"])
    page.locator(f"{T(g_stage)} button", has_text="Edit").first.click()
    page.wait_for_timeout(700)
    pop = page.locator("[data-popover]").filter(has_text="Levels of highres_celltype").first
    pop.get_by_text("Tick none", exact=True).click()
    page.wait_for_timeout(500)
    for stage in ("LMPP", "GMP", "Mono P", "cMoP", "Monocyte"):      # tick order is the group order
        pop.locator(f"input[type=checkbox][aria-label='{stage}']").check()
        page.wait_for_timeout(250)
    pop.get_by_text("Leave out of all groups", exact=True).click()
    page.wait_for_timeout(1500)
    page.keyboard.press("Escape")
    page.wait_for_timeout(1000)
    stxt = page.inner_text(T(g_stage)).replace("\n", " | ")
    log("Stage grouping: " + stxt[:420])
    expect(log, "Stage panel says 5 groups", "5 groups" in stxt, True)
    expect(log, "Stage cells in a group", "1,792 of 8,090" in stxt, True)
    expect(log, "Stage cells in no group", "6,298" in stxt, True)
    cgs = cell_gene(page, None, layer=FC, by_grouping="Stage")
    for name in (UP, DOWN):
        add_section_exact(page, T(cgs), name)
    sections_ready(page, T(cgs), 2)
    page.wait_for_timeout(3000)
    page.locator(f"{T(cgs)} button.cgene-color-btn").first.click()
    page.wait_for_timeout(500)
    page.locator('[data-popover] select[data-option="colorScale"]').select_option("RdBu")
    page.locator('[data-popover] input[data-option="center"]').fill("0")
    page.locator('[data-popover] input[data-option="center"]').press("Enter")
    page.wait_for_timeout(1000)
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    page.wait_for_timeout(1500)
    shot_tile(page, cgs, "sig-lineage-dots")
    d4 = csv_of(page, cgs, str(tmp / "lineage.csv"))
    c4 = [c for c in d4.columns if c.startswith("Mean")][0]
    log(f"lineage CSV columns {list(d4.columns)}; groups in plot order: {list(dict.fromkeys(d4['Group']))}")
    fcols = [c for c in d4.columns if "raction" in c or "xpress" in c]
    for sec, part in d4.groupby("Section"):
        by = part.groupby("Group", sort=False)[c4].mean()
        log(f"  {sec}: mean fold change over its genes by stage: " + ", ".join(f"{k} {float(by[k]):.3f}" for k in by.index))
        for fc in fcols:
            fr = part.groupby("Group", sort=False)[fc].mean()
            log(f"  {sec}: mean of '{fc}' by stage: " + ", ".join(f"{k} {float(fr[k]):.3f}" for k in fr.index))
    save_view(page, "lineage", [cgs], [sigU, sigD, g_stage], "Signature tutorial: the fold change along the monocyte lineage")
    # ---- 5. the lists on the volcano
    gpl = add_panel(page, "gene-plot")
    gpt = T(gpl)
    if page.locator(f"{gpt} button", has_text="✓ 3D").count():
        page.locator(f"{gpt} button", has_text="3D").first.click()     # the plot is drawn in 2D
        page.wait_for_timeout(1500)
    expect(log, "Gene Plot opens in 2D", page.locator(f"{gpt} button", has_text="✓ 3D").count(), 0)
    page.select_option(axis_sel(gpt, "color", "type"), "none")
    page.wait_for_timeout(800)
    for axis, col in (("x", "kompot_de_Young_to_Old_mean_lfc"), ("y", "kompot_de_Young_to_Old_mahalanobis")):
        page.select_option(axis_sel(gpt, axis, "type"), "var")
        page.wait_for_timeout(500)
        page.select_option(axis_sel(gpt, axis, "key"), col)
        page.wait_for_timeout(800)
    for sig, title in ((sigU, UP), (sigD, DOWN)):
        page.select_option(f"{gpt} select[class*=table-filter]", sig)
        page.wait_for_timeout(3000)
        for tr in plot_data(page, gpl):
            if tr["x"] and tr["name"] and len(tr["x"]) < 100:
                xs = [x for x in tr["x"] if isinstance(x, (int, float))]
                log(f"  volcano, {title}: trace {tr['name']!r}: {len(xs)} genes, mean fold change {min(xs):+.3f} to {max(xs):+.3f}")
                for h, x in zip(tr.get("text") or tr.get("hover") or [], tr["x"]):
                    if isinstance(h, str) and h in ("Chil3", "Fkbp5"):
                        log(f"    {h}: mean fold change over all cells {x:+.4f}")
    shot_tile(page, gpl, "sig-volcano")   # the Down list highlighted
    log("SUMMARY OF CHECKS: " + json.dumps([c for c in CHECKS if not c[3]]) if any(not c[3] for c in CHECKS) else "SUMMARY OF CHECKS: every asserted number matches the design")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
