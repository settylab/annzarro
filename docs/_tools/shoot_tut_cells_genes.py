"""Screenshots, views and Start-here links for the tutorial "Read a cells x genes layer one gene or one cell at a time"
(docs/tutorials/cells-and-genes.md).

The page follows Chil3. A Cell Plot coloured by the focused gene's column of the stored fold-change layer, masked to the
cells where both ages are sampled by a Cell Table; the same UMAP for Young and Old smoothed expression on one locked
colour scale; a Gene Plot of the locked monocyte's row (x) against the focused LMPP's row (y), with a Gene Table that
counts the directions and one that keeps the changes beyond Kompot's noise level. The script writes each view as a view
file and a panel set with its link, opens it, asserts the counts the page quotes and prints every other number, read
off the drawn plot or the table, so the page can be checked against the app.

Writes
  docs/_tools/views/tut-cg-*.json
  docs/_static/panelsets/tutorials/tut-cg-*.json and .url.txt
  docs/_static/screens/tutorials/cg-*.png

Run (it starts its own server on --port):
  python docs/_tools/shoot_tut_cells_genes.py [--port 8885] [--only NAME ...]
Data: bm_aging_annzarro.zarr in ANNZARRO_DOCS_DATA (default ~/annzarro-data).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from shots import CLEAN_CSS, NO_MODEBAR_CSS, Session, panelset_file, split, start_link, tile  # noqa: E402

OUT = HERE.parent / "_static" / "screens" / "tutorials"
VIEWS = HERE / "views"
SETS = HERE.parent / "_static" / "panelsets" / "tutorials"
STORE = "bm_aging_annzarro.zarr"

FC = "kompot_de_Young_to_Old_fold_change"
FC_Z = "kompot_de_Young_to_Old_fold_change_zscores"
YS, OS = "kompot_de_Young_smoothed", "kompot_de_Old_smoothed"
DIRECTION = "kompot_da_Young_to_Old_lfc_direction"
IS_DE_KEY = "kompot_de_Young_to_Old_is_de"

MONO = "Mature_Young_2#TCAATTCAGTGAGGCT-1"
LMPP = "HSPC_Old_2#ACTCTCGCAAACCGGA-1"
GENE = "Chil3"
MAX_SCALE = 2.58  # the larger of the two maxima of Chil3's smoothed expression, Young 2.58 and Old 2.43

UMAP_X = {"type": "obsm", "key": "X_umap", "column": "0"}
UMAP_Y = {"type": "obsm", "key": "X_umap", "column": "1"}
IS_DE = {"type": "var", "key": IS_DE_KEY, "column": ""}
CELL_HOVER = [{"type": "obs", "key": "_index"}, {"type": "obs", "key": "midres_celltype"}]

CT = "cell-table-cg"          # the Cell Table "Both ages sampled"
CP_FC, CP_Y, CP_O = "cell-plot-cgfc", "cell-plot-cgyoung", "cell-plot-cgold"
GP, GT = "gene-plot-cg", "gene-table-cg"
TABLE_NAME = "Both ages sampled"


def T(tid):
    return f'.tile[data-tile-id="{tid}"]'


# --------------------------------------------------------------------------- panels
def crit(title, field, cond, value, kind="num"):
    """One SearchBuilder criterion: `title` is the column header, `field` its data key (`<slot>_<key>_<column or main>`)."""
    vals = value if isinstance(value, list) else [value]
    return {"condition": cond, "data": title, "origData": field, "type": kind, "value": [str(v) for v in vals]}


def obs_crit(key, cond, value):
    return crit(key, f"obs_{key}_main", cond, value, "string")


def var_crit(key, cond, value):
    return crit(key, f"var_{key}_main", cond, value, "string")


def layer_crit(layer, column, cond, value, label=None):
    """Criterion on a layer column; `column` is a cell name, `focused_cell` or `focused_gene`."""
    return crit(f"{layer}: {label or column}", f"layer_{layer}_{column}", cond, value)


def layer_col(layer, column):
    return {"type": "layer", "key": layer, "column": column}


def cell_table(extra=(), with_fc=False):
    """`Both ages sampled`: the direction column equals `neutral`; `extra` adds the conditions of steps 8 and 9."""
    cols = [{"type": "obs", "key": "midres_celltype", "column": ""}, {"type": "obs", "key": DIRECTION, "column": ""}]
    if with_fc:
        cols.append(layer_col(FC, "focused_gene"))
    criteria = [obs_crit(DIRECTION, "=", "neutral"), *extra]
    return {"id": CT, "title": TABLE_NAME, "pageLength": 10, "columns": cols, "searchBuilderEnabled": True,
            "searchBuilderConfig": {"logic": "AND", "criteria": criteria}}


def fc_below(cut=-0.25):
    return layer_crit(FC, "focused_gene", "<", cut, GENE)


def cell_plot(pid, title, layer, masked=True, **kw):
    cfg = {"id": pid, "title": title, "x": UMAP_X, "y": UMAP_Y, "z": None,
           "color": {"type": "layer", "key": layer, "column": GENE, "locked": False},
           "pointSize": 3, "pointOpacity": 0.85, "highlightFocusedCell": True, "hoverInfo": CELL_HOVER}
    if masked:
        cfg.update({"tableFilter": CT, "removeNonTableEntries": False})
    cfg.update(kw)
    return cfg


def fc_plot(masked=True):
    return cell_plot(CP_FC, f"{GENE} fold change, Old - Young", FC, masked, colorScale="RdBu", centeringActive=True)


def scale_plot(pid, title, layer):
    return cell_plot(pid, title, layer, True, colorScale="Viridis", colorMin=0, colorMax=MAX_SCALE, lockColorRange=True)


def view(layout, configs, controls, gene=GENE, cell=MONO):
    return {"v": 1, "constants": {"focusedGene": gene, "focusedCell": cell, "taxonomyId": "10090"},
            "layout": {"v": 1, "hierarchy": [layout], "controlState": {k: controls.get(k, False) for k in configs},
                       "panelConfigs": configs}}


def column_umap_view():
    """Step 7: the masked UMAP of Chil3's fold change; the table is the mask."""
    return view(split("horizontal", tile(CT), tile(CP_FC), 36), {CT: cell_table(), CP_FC: fc_plot()}, {CT: True})


def column_cells_view(extra=(fc_below(),)):
    """Steps 8 and 9: the table keeps the cells below the cut-off; the UMAP draws only those."""
    return view(split("horizontal", tile(CT), tile(CP_FC), 45), {CT: cell_table(extra, True), CP_FC: fc_plot()}, {CT: True})


def shared_scale_view():
    cfgs = {CT: cell_table(), CP_FC: fc_plot(),
            CP_Y: scale_plot(CP_Y, f"{GENE} smoothed, Young", YS), CP_O: scale_plot(CP_O, f"{GENE} smoothed, Old", OS)}
    plots = split("horizontal", tile(CP_FC), split("horizontal", tile(CP_Y), tile(CP_O), 50), 34)
    return view(split("horizontal", tile(CT), plots, 12), cfgs, {CT: False})


def gene_plot(color, **kw):
    cfg = {"id": GP, "title": "Fold change: locked monocyte (x) against the focused LMPP (y)",
           "x": {"type": "layer", "key": FC, "column": MONO, "locked": True},
           "y": {"type": "layer", "key": FC, "column": "focused_cell", "locked": False}, "z": None,
           "color": color, "pointSize": 6, "pointOpacity": 0.9, "highlightFocusedGene": True, "showZeroLines": True,
           "hoverInfo": [{"type": "var", "key": "_index"}]}
    cfg.update(kw)
    return cfg


def gene_table(title, layer, criteria, label):
    return {"id": GT, "title": title, "pageLength": 25, "searchBuilderEnabled": True,
            "columns": [IS_DE, layer_col(layer, MONO), layer_col(layer, "focused_cell")],
            "searchBuilderConfig": {"logic": "AND", "criteria": criteria}}


def both(layer, cond_x, cond_y):
    return {"logic": "AND", "criteria": [layer_crit(layer, MONO, cond_x, 0, "monocyte"),
                                         layer_crit(layer, "focused_cell", cond_y, 0, "LMPP")]}


def rows_view():
    """The two rows against each other; the table counts the called genes whose signs agree or differ."""
    called = var_crit(IS_DE_KEY, "=", "Yes")
    opposite = {"logic": "OR", "criteria": [both(FC, ">", "<"), both(FC, "<", ">")]}
    cfgs = {GP: gene_plot(IS_DE), GT: gene_table("Called genes whose signs differ", FC, [called, opposite], "")}
    return view(split("horizontal", tile(GP), tile(GT), 55), cfgs, {}, GENE, LMPP)


def noise_view():
    z = {"type": "layer", "key": FC_Z, "column": "focused_cell", "locked": False}
    called = var_crit(IS_DE_KEY, "=", "Yes")
    beyond = [layer_crit(FC_Z, MONO, "!between", ["-1.96", "1.96"], "monocyte"),
              layer_crit(FC_Z, "focused_cell", "!between", ["-1.96", "1.96"], "LMPP")]
    cfgs = {GP: gene_plot(z, colorScale="RdBu", colorMin=-4, colorMax=4, lockColorRange=True,
                          title="Colour: z-score of the focused LMPP's fold change"),
            GT: gene_table("Called genes beyond 1.96 s.d. in both cells", FC_Z, [called, *beyond], "")}
    return view(split("horizontal", tile(GP), tile(GT), 55), cfgs, {}, GENE, LMPP)


VIEWS_ALL = {"column": column_cells_view, "shared-scale": shared_scale_view, "rows": rows_view, "noise": noise_view}


def write_views():
    VIEWS.mkdir(parents=True, exist_ok=True)
    SETS.mkdir(parents=True, exist_ok=True)
    for name, make in VIEWS_ALL.items():
        v = make()
        (VIEWS / f"tut-cg-{name}.json").write_text(json.dumps(v, indent=1) + "\n")
        ps = panelset_file(f"Tutorial: cells and genes, {name}", v, STORE)
        (SETS / f"tut-cg-{name}.json").write_text(json.dumps(ps, indent=1) + "\n")
        (SETS / f"tut-cg-{name}.url.txt").write_text(start_link(STORE, v) + "\n")
        print("view", name)


# --------------------------------------------------------------------------- reading the app
POINTS = """(pid) => { const gd = document.querySelector('.tile[data-tile-id="' + pid + '"] .js-plotly-plot'); const out = {};
  for (const t of (gd && gd.data) || []) { if (!t.customdata) continue;
    const col = t.marker && Array.isArray(t.marker.color) ? t.marker.color : null;
    for (let i = 0; i < t.x.length; i++) { const n = Array.isArray(t.customdata[i]) ? t.customdata[i][0] : t.customdata[i];
      out[String(n)] = [t.x[i], t.y[i], col ? col[i] : t.name]; } }
  return out; }"""


def points(page, pid, colour=False, n=1000):
    try:
        return _points(page, pid, colour, n)
    except Exception:
        print("PROBE", page.evaluate("""(pid) => { const gd = document.querySelector('.tile[data-tile-id="' + pid + '"] .js-plotly-plot');
            return gd ? (gd.data || []).map(t => [t.type, t.name, t.x && t.x.length, !!t.customdata, t.marker && typeof t.marker.color, t.marker && Array.isArray(t.marker.color)]) : 'no plot'; }""", pid))
        raise


def _points(page, pid, colour=False, n=1000):
    page.wait_for_function("""([pid, c, n]) => { const gd = document.querySelector('.tile[data-tile-id="' + pid + '"] .js-plotly-plot');
        return !!gd && (gd.data || []).some(t => t.customdata && t.x && t.x.length > n
            && (!c || (t.marker && Array.isArray(t.marker.color)))); }""", arg=[pid, colour, n], timeout=90000)
    page.wait_for_timeout(1500)
    return page.evaluate(POINTS, pid)


def info(page, tid):
    page.wait_for_function("""(s) => { const e = document.querySelector(s + ' .dataTables_info, ' + s + ' .dt-info');
        return !!e && /of [0-9,]+ entries/.test(e.textContent); }""", arg=T(tid), timeout=90000)
    page.wait_for_timeout(1000)
    return page.locator(f"{T(tid)} .dataTables_info, {T(tid)} .dt-info").first.inner_text()


def rows(page, tid, n=30):
    return page.evaluate("""([s, n]) => [...document.querySelectorAll(s + ' tbody tr')]
        .map(r => [...r.children].map(c => c.textContent.trim()).join(' | ')).slice(0, n)""", [T(tid), n])


def entries(text):
    import re
    m = re.search(r"of ([0-9,]+) entries", text)
    return int(m.group(1).replace(",", ""))


def expect(label, got, want):
    print(f"NUMBER {label}: {got}" + ("" if got == want else f"   <-- PLAN SAID {want}"))
    if got != want:
        EXPECT_FAILS.append((label, got, want))


EXPECT_FAILS: list = []


def crop(s, page, tid, name):
    s.toasts(page, name)
    page.mouse.move(2, 2)
    page.add_style_tag(content=CLEAN_CSS + NO_MODEBAR_CSS)
    page.wait_for_timeout(300)
    page.locator(f"{T(tid)} .tile-content").screenshot(path=str(s.out / f"{name}.png"))


def crop_tiles(s, page, tids, name):
    """One screenshot of the box that holds the given tiles (their title bars and contents)."""
    s.toasts(page, name)
    page.mouse.move(2, 2)
    page.add_style_tag(content=CLEAN_CSS + NO_MODEBAR_CSS)
    page.wait_for_timeout(300)
    box = page.evaluate("""(ids) => { let l = 1e9, t = 1e9, r = 0, b = 0;
        for (const id of ids) { const q = document.querySelector('.tile[data-tile-id="' + id + '"]').getBoundingClientRect();
          l = Math.min(l, q.left); t = Math.min(t, q.top); r = Math.max(r, q.right); b = Math.max(b, q.bottom); }
        return {x: l, y: t, width: r - l, height: b - t}; }""", list(tids))
    page.screenshot(path=str(s.out / f"{name}.png"), clip=box, full_page=True)


def point_xy(page, tid, name):
    return page.evaluate("""([tid, name]) => {
      const g = document.querySelector(`.tile[data-tile-id="${tid}"] .js-plotly-plot`);
      for (const tr of g._fullData) {
        const i = (tr.customdata || []).findIndex(c => (Array.isArray(c) ? c[0] : c) === name);
        if (i < 0) continue;
        const L = g._fullLayout, r = g.getBoundingClientRect();
        return {x: r.left + L.xaxis._offset + L.xaxis.l2p(tr.x[i]), y: r.top + L.yaxis._offset + L.yaxis.l2p(tr.y[i])};
      }
      return null; }""", [tid, name])


def hover_crop(s, page, tid, name, png):
    """Tile screenshot with Plotly's own hover label on one point, as a reader sees it."""
    pos = point_xy(page, tid, name)
    if pos is None:
        raise RuntimeError(f"{name} not in plot {tid}")
    page.add_style_tag(content="#notification-container, .notification, .modebar-container { display: none !important; }")
    page.evaluate("document.querySelectorAll('style').forEach(e => { if (e.textContent.includes('.hoverlayer')) e.remove(); })")
    page.mouse.move(pos["x"] + 3, pos["y"] + 3)
    page.mouse.move(pos["x"], pos["y"])
    page.wait_for_selector(".hoverlayer .hovertext")
    page.wait_for_timeout(500)
    label = page.evaluate("() => [...document.querySelectorAll('.hoverlayer .hovertext')].map(e => e.textContent).join(' | ')")
    print(f"NUMBER hover {name}: {label}")
    page.locator(f"{T(tid)} .tile-content").screenshot(path=str(s.out / f"{png}.png"))
    page.mouse.move(2, 2)


def only_tile(v, tid):
    lay = v["layout"]
    return {**v, "layout": {**lay, "hierarchy": [tile(tid)], "controlState": {tid: False},
                            "panelConfigs": {tid: lay["panelConfigs"][tid]}}}


def toggle_controls(s, page, tid):
    page.locator(f"{T(tid)} .tile-toggle-controls").click()
    page.wait_for_timeout(800)
    s.ready(page)


# --------------------------------------------------------------------------- the shots
def shoot(s, only):
    def want(name):
        return not only or name in only

    if want("column"):
        # step 7: the mask alone
        page = s.open(column_umap_view())
        expect("neutral cells (the mask)", entries(info(page, CT)), 7018)
        pts = points(page, CP_FC, True, 1000)
        vals = [v[2] for v in pts.values() if isinstance(v[2], (int, float))]
        print(f"NUMBER {GENE} fold change in the masked cells: {len(vals)} drawn, {min(vals):.2f} to {max(vals):.2f}")
        m = pts.get(MONO)
        print(f"NUMBER {GENE} in the focused monocyte: {m[2]:.3f}" if m else "NUMBER focused monocyte not drawn")
        crop(s, page, CP_FC, "cg-column-umap")
        page.context.close()

        # step 8: below -0.25
        page = s.open(column_cells_view(), viewport={"width": 1600, "height": 1500})
        expect("cells below -0.25", entries(info(page, CT)), 531)
        crop_tiles(s, page, [CT, CP_FC], "cg-column-cells")
        page.context.close()

        # step 9: and Monocyte
        page = s.open(column_cells_view((fc_below(), obs_crit("midres_celltype", "=", "Monocyte"))))
        expect("of them monocytes", entries(info(page, CT)), 293)
        page.context.close()
        for ct in ("Mono P", "Neutrophil"):
            page = s.open(column_cells_view((fc_below(), obs_crit("midres_celltype", "=", ct))))
            print(f"NUMBER below -0.25 and {ct}: {entries(info(page, CT))}")
            page.context.close()
        page = s.open(column_cells_view((obs_crit("midres_celltype", "=", "Monocyte"),)))
        print(f"NUMBER Both ages sampled and Monocyte: {entries(info(page, CT))}")
        page.context.close()

    if want("shared-scale"):
        page = s.open(shared_scale_view(), viewport={"width": 1800, "height": 1150})
        for pid, name in [(CP_Y, "Young"), (CP_O, "Old")]:
            pts = points(page, pid, True, 1000)
            vals = [v[2] for v in pts.values() if isinstance(v[2], (int, float))]
            m = pts.get(MONO)
            print(f"NUMBER smoothed {GENE} {name}: max {max(vals):.2f} (drawn {len(vals)}), focused monocyte {m[2]:.2f}")
        crop_tiles(s, page, [CP_FC, CP_Y, CP_O], "cg-shared-scale")
        page.context.close()
        page = s.open(shared_scale_view(), viewport={"width": 1600, "height": 1300})
        toggle_controls(s, page, CP_Y)
        page.locator(f"{T(CP_Y)} .color-range-controls").screenshot(path=str(s.out / "cg-range-controls.png"))
        page.context.close()

    if want("rows"):
        v = rows_view()
        page = s.open(v, viewport={"width": 1600, "height": 900})
        pts = points(page, GP, False, 1000)
        called = {g: p for g, p in pts.items() if p[2] in ("Yes", "yes", "true", True, 1, "1")}
        xs = [p[0] for p in pts.values() if p[0] is not None]
        ys = [p[1] for p in pts.values() if p[1] is not None]
        print(f"NUMBER genes drawn {len(pts)}; row range monocyte {min(xs):.2f} to {max(xs):.2f}, LMPP {min(ys):.2f} to {max(ys):.2f}")
        print(f"NUMBER colour values: {sorted(set(map(str, (p[2] for p in pts.values()))))[:6]}; called {len(called)}")
        for g in (GENE, "H2-Q7", "Prtn3"):
            p = pts.get(g)
            print(f"NUMBER {g}: x {p[0]:.2f}, y {p[1]:.2f}" if p else f"NUMBER {g} not drawn")
        expect("same direction in the two cells (called genes)", sum(1 for p in called.values() if p[0] * p[1] > 0), 115)
        expect("opposite directions", sum(1 for p in called.values() if p[0] * p[1] < 0), 75)
        expect("table entries (opposite)", entries(info(page, GT)), 75)
        print("NUMBER table rows:", rows(page, GT, 4))
        page.context.close()
        page = s.open(only_tile(v, GT), viewport={"width": 1500, "height": 1900})
        info(page, GT)
        crop_tiles(s, page, [GT], "cg-rows-table")
        page.context.close()

        page = s.open(only_tile(v, GP), viewport={"width": 1000, "height": 700})
        points(page, GP, False, 1000)
        crop(s, page, GP, "cg-rows-plot")
        hover_crop(s, page, GP, "H2-Q7", "cg-rows-hover")
        page.context.close()
        page = s.open(only_tile(v, GP), viewport={"width": 1800, "height": 1100})
        points(page, GP, False, 1000)
        toggle_controls(s, page, GP)
        page.locator(f"{T(GP)} .plot-controls").screenshot(path=str(s.out / "cg-rows-controls.png"))
        page.context.close()

    if want("noise"):
        page = s.open(noise_view(), viewport={"width": 1900, "height": 950})
        pts = points(page, GP, True, 1000)
        n = entries(info(page, GT))
        expect("beyond 1.96 s.d. in both cells", n, 3)
        rws = rows(page, GT, 10)
        print("NUMBER noise rows:", rws)
        names = sorted(p[0].split(" | ")[0] if False else r.split(" | ")[0] for r in rws for p in [None])
        print("NUMBER noise first column:", names)
        crop_tiles(s, page, [GP, GT], "cg-noise-page")
        page.context.close()



def refuse_busy_port(port):
    """Never attach to another process's server: stop when the port already answers."""
    import socket
    with socket.socket() as sk:
        sk.settimeout(1)
        if sk.connect_ex(("127.0.0.1", port)) == 0:
            sys.exit(f"port {port} already answers; pick a free one (8885-8889)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8885)
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args()
    refuse_busy_port(args.port)
    write_views()
    with Session(port=args.port, out=OUT) as s:
        shoot(s, set(args.only or []))
    if EXPECT_FAILS:
        print("COUNTS THAT DIFFER FROM THE PLAN:", EXPECT_FAILS)
        sys.exit(1)


if __name__ == "__main__":
    main()
