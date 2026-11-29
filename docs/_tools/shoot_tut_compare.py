"""Screenshots, views and Start-here links for the tutorial "Compare the age response of two cell states by clicking"
(docs/tutorials/compare-cell-states.md).

A Gene Plot with one cell's row of the stored fold-change layer on x (locked) and the focused cell's row on y, coloured
by the focused gene's row of `varp/spearman_fold_change` on Blues reversed, range 0.5 to 1, locked. Two Cell Plots on
the UMAP beside it: one to click cells in, one showing where the focused gene changes. The script writes each view as a
view file and a panel set with its link, opens it, and prints every number the page quotes, read off the drawn plot or
the table, so the page can be checked against the app.

Writes
  docs/_tools/views/tut-compare-*.json
  docs/_static/panelsets/tutorials/tut-compare-*.json and .url.txt
  docs/_static/screens/tutorials/compare-*.png

Run (it starts its own server on --port):
  python docs/_tools/shoot_tut_compare.py [--port 8886] [--only NAME ...]
Data: bm_aging_annzarro.zarr in ANNZARRO_DOCS_DATA (default ~/annzarro-data).
"""
from __future__ import annotations

import argparse
import json
import re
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
UMAP_X = {"type": "obsm", "key": "X_umap", "column": "0"}
UMAP_Y = {"type": "obsm", "key": "X_umap", "column": "1"}

MONO = "Mature_Young_2#TCAATTCAGTGAGGCT-1"   # the locked monocyte
MONO2 = "Mature_Young_1#AGAGAATCACTTCATT-1"  # a second monocyte
MONOP = "HSPC_Old_2#ATTCATCGTCTTCATT-1"      # a monocyte progenitor
GMP = "HSPC_Old_3#ATTTCACTCGTAGTGT-1"
LMPP = "HSPC_Old_2#ACTCTCGCAAACCGGA-1"
NEUTRO = "Mature_Old_2#TGCTTCGTCGTTCTAT-1"
DIRECTION = "kompot_da_Young_to_Old_lfc_direction"

GP, TYPES, WHERE, TABLE = "gene-plot-cmp", "cell-plot-types", "cell-plot-where", "gene-table-cmp"
MASK = "cell-table-mask"  # the Cell Table `Both ages sampled`
LINEAGE = ["gene-plot-l1", "gene-plot-l2", "gene-plot-l3", "gene-plot-l4"]
IS_DE = {"type": "var", "key": "kompot_de_Young_to_Old_is_de", "column": ""}


def T(tid):
    return f'.tile[data-tile-id="{tid}"]'


# --------------------------------------------------------------------------- panels
def row(cell, locked):
    return {"type": "layer", "key": FC, "column": cell, "locked": locked}


def partners(gene, key="spearman_fold_change"):
    return {"type": "varp", "key": key, "column": gene, "locked": False}


def gene_plot(pid=GP, title="Fold change: locked monocyte (x) against the focused cell (y)", y_cell=LMPP, gene="H2-Q7",
              key="spearman_fold_change", color=True):
    cfg = {"id": pid, "title": title, "x": row(MONO, True), "y": row(y_cell, False), "z": None,
           "pointSize": 6, "pointOpacity": 0.9, "highlightFocusedGene": True, "showZeroLines": True,
           "hoverInfo": [{"type": "var", "key": "_index"}]}
    if color:
        cfg.update({"color": partners(gene, key), "colorScale": "Blues", "colorReversed": True,
                    "colorMin": 0.5, "colorMax": 1, "lockColorRange": True})
    else:
        cfg["color"] = IS_DE
    return cfg


def cell_plot(pid, title, color, **kw):
    return {"id": pid, "title": title, "x": UMAP_X, "y": UMAP_Y, "z": None, "color": color, "pointSize": 3,
            "pointOpacity": 0.8, "highlightFocusedCell": True,
            "hoverInfo": [{"type": "obs", "key": "_index"}, {"type": "obs", "key": "highres_celltype"}], **kw}


def types_plot():
    return cell_plot(TYPES, "Click a cell", {"type": "obs", "key": "midres_celltype", "column": ""})


def where_plot(gene):
    return cell_plot(WHERE, "Where the focused gene changes", {"type": "layer", "key": FC, "column": gene, "locked": False},
                     colorScale="RdBu", centeringActive=True, tableFilter=MASK, removeNonTableEntries=False)


def view(layout, configs, controls, gene, cell):
    return {"v": 1, "constants": {"focusedGene": gene, "focusedCell": cell, "taxonomyId": "10090"},
            "layout": {"v": 1, "hierarchy": [layout], "controlState": {k: controls.get(k, False) for k in configs},
                       "panelConfigs": configs}}


def mask_table():
    """`Both ages sampled`: the direction column equals `neutral` (7,018 of 8,090 cells)."""
    return {"id": MASK, "title": "Both ages sampled", "pageLength": 10, "searchBuilderEnabled": True,
            "columns": [{"type": "obs", "key": "midres_celltype", "column": ""}, {"type": "obs", "key": DIRECTION, "column": ""}],
            "searchBuilderConfig": {"logic": "AND", "criteria": [
                {"condition": "=", "data": DIRECTION, "origData": f"obs_{DIRECTION}_main", "type": "string", "value": ["neutral"]}]}}


def three(gene="H2-Q7", cell=LMPP, key="spearman_fold_change", color=True, controls=False):
    """The page's layout: the UMAP to click on the left above the UMAP of the focused gene (masked by the small Cell Table),
    the Gene Plot on the right."""
    left = split("vertical", tile(TYPES), tile(WHERE), 50)
    right = split("vertical", tile(MASK), tile(GP), 42)
    return view(split("horizontal", left, right, 36),
                {TYPES: types_plot(), WHERE: where_plot(gene), MASK: mask_table(),
                 GP: gene_plot(gene=gene, key=key, color=color)},
                {GP: controls}, gene, cell)


def corr_column(gene):
    return {"type": "varp", "key": "spearman_fold_change", "column": gene}


def col_key(c):
    s = f"{c['type']}_{c['key']}_{c.get('column') or 'main'}"
    s = re.sub(r"\s+", "_", s)
    return re.sub(r"[.\[\]()\\]", lambda m: f"␞{ord(m.group()):x}␞", s)


def header(c):
    return f"{c['key']} · {c['column']}" if c.get("column") else c["key"]


def table_view(gene="Cd74", cut=0.6):
    col = corr_column(gene)
    tab = {"id": TABLE, "title": f"Partners of {gene}", "pageLength": 25,
           "columns": [IS_DE, col], "searchBuilderEnabled": True,
           "searchBuilderConfig": {"logic": "AND", "criteria": [
               {"condition": ">", "data": header(col), "origData": col_key(col), "type": "num", "value": [str(cut)]}]}}
    v = three(gene)
    v["layout"]["hierarchy"] = [split("horizontal", tile(TABLE), tile(GP), 45)]
    v["layout"]["panelConfigs"] = {TABLE: tab, GP: gene_plot(gene=gene)}
    v["layout"]["controlState"] = {TABLE: True, GP: False}
    return v


def lineage_view():
    cells = [("a second monocyte", MONO2), ("a monocyte progenitor", MONOP), ("a GMP", GMP), ("an LMPP", LMPP)]
    cfgs = {}
    for pid, (name, cell) in zip(LINEAGE, cells):
        cfg = gene_plot(pid=pid, title=f"The locked monocyte (x) against {name} (y)", y_cell=cell, color=False)
        # one scale on both axes, so a cell whose changes are small draws a flat cloud
        cfg.update({"y": row(cell, True), "equalAspect": True, "showLegend": False})
        cfgs[pid] = cfg
    t = [tile(p) for p in LINEAGE]
    layout = split("vertical", split("horizontal", t[0], t[1], 50), split("horizontal", t[2], t[3], 50), 50)
    return view(layout, cfgs, {}, "Chil3", MONO)


VIEWS_ALL = {"start": lambda: three("H2-Q7"), "partners": lambda: three("Cd74"), "table": table_view}


def write_views():
    VIEWS.mkdir(parents=True, exist_ok=True)
    SETS.mkdir(parents=True, exist_ok=True)
    for name, make in VIEWS_ALL.items():
        v = make()
        (VIEWS / f"tut-compare-{name}.json").write_text(json.dumps(v, indent=1) + "\n")
        ps = panelset_file(f"Tutorial: compare cell states, {name}", v, STORE)
        (SETS / f"tut-compare-{name}.json").write_text(json.dumps(ps, indent=1) + "\n")
        (SETS / f"tut-compare-{name}.url.txt").write_text(start_link(STORE, v) + "\n")
        print("view", name)


# --------------------------------------------------------------------------- reading the app
POINTS = """(pid) => { const gd = document.querySelector('.tile[data-tile-id="' + pid + '"] .js-plotly-plot'); const out = {};
  for (const t of (gd && gd.data) || []) { if (!t.customdata) continue;
    const col = t.marker && Array.isArray(t.marker.color) ? t.marker.color : null;
    for (let i = 0; i < t.x.length; i++) { const n = Array.isArray(t.customdata[i]) ? t.customdata[i][0] : t.customdata[i];
      out[String(n)] = [t.x[i], t.y[i], col ? col[i] : t.name]; } }
  return out; }"""


def points(page, pid=GP, want_colour=True):
    page.wait_for_function("""([pid, c]) => { const gd = document.querySelector('.tile[data-tile-id="' + pid + '"] .js-plotly-plot');
        return !!gd && (gd.data || []).some(t => t.customdata && t.x && t.x.length > 1000 && t.y.some(v => v !== null)
            && (!c || (t.marker && Array.isArray(t.marker.color)))); }""", arg=[pid, want_colour], timeout=90000)
    page.wait_for_timeout(1500)
    return page.evaluate(POINTS, pid)


def focus_gene(page, gene, pid=GP):
    """Set the focused gene by typing it, as a reader would, and wait until the colour is that gene's row."""
    box = page.locator("#gene-search, input[placeholder*='gene' i]").first
    box.fill(gene)
    box.press("Enter")
    page.wait_for_function("""([pid, g]) => { const gd = document.querySelector('.tile[data-tile-id="' + pid + '"] .js-plotly-plot');
        if (!gd || !gd.data) return false;
        for (const t of gd.data) { if (!t.customdata || !t.marker || !Array.isArray(t.marker.color)) continue;
          for (let i = 0; i < t.customdata.length; i++) { const n = Array.isArray(t.customdata[i]) ? t.customdata[i][0] : t.customdata[i];
            if (n === g) return t.marker.color[i] > 0.999; } }
        return false; }""", arg=[pid, gene], timeout=90000)
    page.wait_for_timeout(1500)


def top(pts, gene, n=6):
    vals = sorted(((v[2], g) for g, v in pts.items() if isinstance(v[2], (int, float)) and g != gene), reverse=True)
    above = {c: sum(1 for v, _ in vals if v > c) for c in (0.6, 0.7)}
    return [(g, round(v, 2)) for v, g in vals[:n]], above


def crop(s, page, tid, name):
    s.toasts(page, name)
    page.mouse.move(2, 2)
    page.add_style_tag(content=CLEAN_CSS + NO_MODEBAR_CSS)
    page.wait_for_timeout(300)
    page.locator(f"{T(tid)} .tile-content").screenshot(path=str(s.out / f"{name}.png"))


def crop_tiles(s, page, tids, name):
    """One screenshot of the box that holds the given tiles (title bars and contents)."""
    s.toasts(page, name)
    page.mouse.move(2, 2)
    page.add_style_tag(content=CLEAN_CSS + NO_MODEBAR_CSS)
    page.wait_for_timeout(300)
    box = page.evaluate("""(ids) => { let l = 1e9, t = 1e9, r = 0, b = 0;
        for (const id of ids) { const q = document.querySelector('.tile[data-tile-id="' + id + '"]').getBoundingClientRect();
          l = Math.min(l, q.left); t = Math.min(t, q.top); r = Math.max(r, q.right); b = Math.max(b, q.bottom); }
        return {x: l, y: t, width: r - l, height: b - t}; }""", list(tids))
    page.screenshot(path=str(s.out / f"{name}.png"), clip=box, full_page=True)


def say(tag, pts, genes):
    for g in genes:
        v = pts.get(g)
        print(f"NUMBER {tag} {g}:", (round(v[0], 2), round(v[1], 2), round(v[2], 2) if isinstance(v[2], (int, float)) else v[2]) if v else None)


# --------------------------------------------------------------------------- the shots
EXPECT_FAILS: list = []


def expect(label, got, want):
    print(f"NUMBER {label}: {got}" + ("" if got == want else f"   <-- PLAN SAID {want}"))
    if got != want:
        EXPECT_FAILS.append((label, got, want))


def corr(xs):
    n = len(xs)
    mx = sum(a for a, _ in xs) / n
    my = sum(b for _, b in xs) / n
    return sum((a - mx) * (b - my) for a, b in xs) / (sum((a - mx) ** 2 for a, _ in xs) * sum((b - my) ** 2 for _, b in xs)) ** 0.5


def partners_above(pts, gene, cut=0.6):
    return sum(1 for g, v in pts.items() if g != gene and isinstance(v[2], (int, float)) and v[2] > cut)


TALL = {"width": 1600, "height": 1000}


def shoot(s, only):
    def want(name):
        return not only or name in only

    if want("start"):
        page = s.open(three("H2-Q7"))
        pts = points(page)
        say("monocyte x LMPP", pts, ["H2-Q7", "Chil3", "Cd74", "Prtn3", "H2-Q6", "Tapbpl", "H2-D1", "Fxyd5", "Sec62"])
        lst, above = top(pts, "H2-Q7", 8)
        print("NUMBER H2-Q7 partners:", lst, above)
        expect("H2-Q7 partners above 0.6", partners_above(pts, "H2-Q7"), 5)
        expect("cells in the mask", entries(info(page, MASK)), 7018)
        page.context.close()
        v = three("H2-Q7")
        v["layout"]["hierarchy"] = [tile(GP)]
        page = s.open(v, viewport={"width": 1100, "height": 700})
        points(page)
        crop(s, page, GP, "compare-h2q7")
        page.context.close()
        # the controls at full width, so the third boxes show the cell and the gene by name
        v = three("H2-Q7", controls=True)
        v["layout"]["hierarchy"] = [tile(GP)]
        page = s.open(v, viewport={"width": 1800, "height": 700})
        points(page)
        page.locator(f"{T(GP)} .plot-controls").screenshot(path=str(s.out / "compare-controls.png"))
        page.context.close()

    if want("diagonal"):
        page = s.open(three("Chil3", cell=MONO2), viewport=TALL)
        pts = points(page)
        xs = [(a, b) for a, b, _ in pts.values() if a is not None and b is not None]
        print(f"NUMBER locked monocyte against a second monocyte: {len(xs)} genes, r = {corr(xs):.3f}")
        say("monocyte x monocyte2", pts, ["Chil3"])
        crop_tiles(s, page, [TYPES, WHERE, MASK, GP], "compare-diagonal")
        page.context.close()

    if want("lineage"):
        page = s.open(lineage_view())
        for pid, name in zip(LINEAGE, ["second monocyte", "monocyte progenitor", "GMP", "LMPP"]):
            pts = points(page, pid, want_colour=False)
            ys = [b for a, b, _ in pts.values() if b is not None]
            xs = [a for a, b, _ in pts.values() if a is not None]
            allxy = [(a, b) for a, b, _ in pts.values() if a is not None and b is not None]
            de = [(a, b) for a, b, c in pts.values() if c == "true" and a is not None and b is not None]
            same = sum(1 for a, b in de if a * b > 0)
            print(f"NUMBER lineage {name}: r {corr(allxy):.2f}, max |x| {max(abs(v) for v in xs):.2f}, max |y| {max(abs(v) for v in ys):.2f}, "
                  f"called genes {len(de)}, same sign {same}, opposite {len(de) - same}")
            want_same = {"second monocyte": 187, "monocyte progenitor": 153, "GMP": 128, "LMPP": 115}[name]
            expect(f"same sign, {name}", same, want_same)
        crop_tiles(s, page, LINEAGE, "compare-lineage")
        page.context.close()
        v = lineage_view()
        v["layout"]["hierarchy"] = [tile(LINEAGE[0])]
        v["layout"]["panelConfigs"] = {LINEAGE[0]: {**v["layout"]["panelConfigs"][LINEAGE[0]], "y": row(NEUTRO, True)}}
        page = s.open(v)
        pts = points(page, LINEAGE[0], want_colour=False)
        de = [(a, b) for a, b, c in pts.values() if c == "true" and a is not None and b is not None]
        ys = [b for a, b, _ in pts.values() if b is not None]
        expect("same sign, neutrophil", sum(1 for a, b in de if a * b > 0), 129)
        print(f"NUMBER neutrophil: max |y| {max(abs(v) for v in ys):.2f}")
        page.context.close()

    for gene, name, want_n in [("Cd74", "compare-cd74", 16), ("Fkbp5", "compare-fkbp5", 0)]:
        if not want(gene.lower()):
            continue
        page = s.open(three(gene), viewport=TALL)
        pts = points(page)
        lst, above = top(pts, gene, 8)
        print(f"NUMBER {gene} partners:", lst, above)
        expect(f"{gene} partners above 0.6", partners_above(pts, gene), want_n)
        say(f"monocyte x LMPP {gene}", pts, [gene])
        crop_tiles(s, page, [TYPES, WHERE, MASK, GP], name)
        if gene == "Cd74":
            # where Cd74 changes, per cell type: the fold change of the masked UMAP, the type from the "Click a cell" UMAP
            kinds = {n: t for n, (_, _, t) in points(page, TYPES, want_colour=False).items()}
            per = {}
            for n, (_, _, v) in points(page, WHERE, want_colour=True).items():
                if isinstance(v, (int, float)) and n in kinds:
                    per.setdefault(kinds[n], []).append(v)
            print("NUMBER Cd74 mean fold change per cell type in the masked UMAP:",
                  {k: (len(a), round(sum(a) / len(a), 2)) for k, a in sorted(per.items(), key=lambda kv: -sum(kv[1]) / len(kv[1]))})
        page.context.close()

    if want("smoothed"):
        page = s.open(three("Cd74", key="spearman_smoothed"))
        pts = points(page)
        lst, above = top(pts, "Cd74", 8)
        print("NUMBER Cd74 smoothed partners:", lst, above)
        page.context.close()

    if want("table"):
        page = s.open(table_view(), viewport={"width": 1600, "height": 1200})
        n = info(page, TABLE)
        print("NUMBER table:", n)
        expect("table entries", entries(n), 17)
        print("NUMBER table rows:", rows(page, TABLE, 25))
        crop(s, page, TABLE, "compare-table")
        page.context.close()


def info(page, tid):
    page.wait_for_function("""(s) => { const e = document.querySelector(s + ' .dataTables_info, ' + s + ' .dt-info');
        return !!e && /of [0-9,]+ entries/.test(e.textContent); }""", arg=T(tid), timeout=90000)
    page.wait_for_timeout(1000)
    return page.locator(f"{T(tid)} .dataTables_info, {T(tid)} .dt-info").first.inner_text()


def rows(page, tid, n=25):
    return page.evaluate("""([s, n]) => [...document.querySelectorAll(s + ' tbody tr')]
        .map(r => [...r.children].map(c => c.textContent.trim()).join(' | ')).slice(0, n)""", [T(tid), n])


def entries(text):
    return int(re.search(r"of ([0-9,]+) entries", text).group(1).replace(",", ""))


def refuse_busy_port(port):
    """Never attach to another process's server: stop when the port already answers."""
    import socket
    with socket.socket() as sk:
        sk.settimeout(1)
        if sk.connect_ex(("127.0.0.1", port)) == 0:
            sys.exit(f"port {port} already answers; pick a free one (8885-8889)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8886)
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
