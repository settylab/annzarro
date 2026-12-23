"""Screenshots, views and Start-here links for the tutorial "Do cell types respond to age in the same way?"
(docs/tutorials/group-statistics.md).

Every panel is a Gene Plot, Gene Table, Cell Table or Cell-Gene Plot on a statistic of a group of cells: a group of a
Cell Grouping (`group-stat`) or the cells of a Cell Table (`table-stat`), over the Kompot fold-change layer or
`logged_counts`. The script writes each view as a view file and a panel set with its link, opens it, drives the few
controls a figure is about (the aggregation button's list, the Gene Table's column chooser), and prints every number the
page quotes, read off the drawn plot or the table, so the page can be checked against the app.

Writes
  docs/_tools/views/tut-gstat-*.json
  docs/_static/panelsets/tutorials/tut-gstat-*.json and .url.txt
  docs/_static/screens/tutorials/gstat-*.png

Run (it starts its own server on --port):
  python docs/_tools/shoot_tut_group_stats.py [--port 8861] [--only NAME ...]
Data: bm_aging_annzarro.zarr in ANNZARRO_DOCS_DATA (default ~/annzarro-data).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from shots import CLEAN_CSS, NO_MODEBAR_CSS, Session, panelset_file, split, start_link, tile  # noqa: E402

REPO = HERE.parent.parent
OUT = HERE.parent / "_static" / "screens" / "tutorials"
VIEWS = HERE / "views"
SETS = HERE.parent / "_static" / "panelsets" / "tutorials"
STORE = "bm_aging_annzarro.zarr"

FC = "kompot_de_Young_to_Old_fold_change"
LOG = "logged_counts"
MID, STAGE = "cell-grouping-ct", "cell-grouping-stage"
from tut_ui import SURFACE, open_columns  # noqa: E402
PLOT, PLOT2, TABLE, CG, TABLE2 = "gene-plot-gs", "gene-plot-gs2", "gene-table-gs", "cell-gene-gs", "gene-table-gs2"
CT_YOUNG, CT_OLD = "cell-table-young", "cell-table-old"
IS_DE = {"type": "var", "key": "kompot_de_Young_to_Old_is_de", "column": ""}
MEAN_LFC = {"type": "var", "key": "kompot_de_Young_to_Old_mean_lfc", "column": ""}
MONO_ROW = {"type": "var", "key": "monocyte_fold_change", "column": ""}
GROUPING_TITLE = {MID: "Cell types", STAGE: "Stage"}
STAGES = ["LMPP", "GMP", "Mono P", "cMoP", "Monocyte"]


def T(tid):
    return f'.tile[data-tile-id="{tid}"]'


# --------------------------------------------------------------------------- panels
def grouping(gid, obs, levels=None):
    """`levels`: the ticked levels in group order, the rest left out of all groups (the Stage grouping of the signature page)."""
    part = {"source": {"type": "obs", "key": obs}}
    if levels:
        part.update({"levels": [f"c:{lv}" for lv in levels], "rest": "exclude"})
    return {"id": gid, "title": GROUPING_TITLE[gid], "version": 1, "partitionings": [part]}


def group_key(level):
    return json.dumps([f"c:{level}"], separators=(",", ":"))


def stat(level, layer=FC, gid=MID, s="mean"):
    """A group of a Cell Grouping as a Gene Plot axis or a Gene Table column: one statistic of each gene over its cells."""
    return {"type": "group-stat", "key": gid, "column": group_key(level), "stat": s, "layer": layer, "groupWas": [level]}


def column(level, layer=FC, gid=MID):
    return {**stat(level, layer, gid), "label": GROUPING_TITLE[gid]}


def table_stat(tid, layer=LOG):
    return {"type": "table-stat", "key": tid, "stat": "mean", "layer": layer}


def gene_plot(pid, title, x, y, color=IS_DE, table="none", square=False):
    """`square`: x and y on one scale (Equal aspect), for two axes of the same quantity and their diagonal."""
    cfg = {"id": pid, "title": title, "x": x, "y": y, "z": None, "color": color, "pointSize": 6, "pointOpacity": 0.9,
           "showZeroLines": True, "highlightFocusedGene": True, "hoverInfo": [{"type": "var", "key": "_index"}],
           "tableFilter": table}
    if square:
        cfg["equalAspect"] = True
    return cfg


def col_key(c):
    """The table's data key of a column (static/js/utils/column-key.js), which a SearchBuilder condition names."""
    s = f"{c['type']}_{c['key']}_{c.get('column') or 'main'}"
    if c.get("layer"):
        s += f"__of_{c['layer']}"
    if c.get("stat"):
        s += f"__as_{c['stat']}"
    s = re.sub(r"\s+", "_", s)
    return re.sub(r"[.\[\]()\\]", lambda m: f"␞{ord(m.group()):x}␞", s)


def header(c):
    """The column header the table shows (and SearchBuilder lists)."""
    if c["type"] == "group-stat":
        return f"{json.loads(c['column'])[0][2:]}: mean · {c['layer']}"
    return c["key"]


def num(c, op, value):
    return {"condition": op, "data": header(c), "origData": col_key(c), "type": "num", "value": [str(value)]}


def between(c, lo, hi, negate=False):
    return {"condition": "!between" if negate else "between", "data": header(c), "origData": col_key(c), "type": "num",
            "value": [str(lo), str(hi)]}


def is_true(c):
    return {"condition": "=", "data": header(c), "origData": col_key(c), "type": "string", "value": ["true"]}


def obs_eq(key, value):
    return {"condition": "=", "data": key, "origData": f"obs_{key}_main", "type": "string", "value": [value]}


def gene_table(tid, title, columns, criteria=None):
    cfg = {"id": tid, "title": title, "columns": columns, "pageLength": 25}
    if criteria:
        cfg.update({"searchBuilderEnabled": True, "searchBuilderConfig": {"criteria": criteria, "logic": "AND"}})
    return cfg


def cell_table(tid, title, age):
    return {"id": tid, "title": title, "pageLength": 10,
            "columns": [{"type": "obs", "key": "midres_celltype", "column": ""}, {"type": "obs", "key": "Age", "column": ""}],
            "searchBuilderEnabled": True,
            "searchBuilderConfig": {"criteria": [obs_eq("midres_celltype", "Monocyte"), obs_eq("Age", age)], "logic": "AND"}}


def view(layout, configs, controls=None, focus="Chil3"):
    controls = controls or {}
    return {"v": 1, "constants": {"focusedGene": focus, "taxonomyId": "10090"},
            "layout": {"v": 1, "hierarchy": [layout], "controlState": {k: controls.get(k, False) for k in configs},
                       "panelConfigs": configs}}


def plot_and(pid, plot, *extra, controls=None, focus="Chil3", below=False, heights=None):
    """The Gene Plot over the full width with its controls open (its axis row needs the width to show the grouping and
    the group by name); the panels it reads are closed (`below=False`: a closed grouping or table still serves its
    cells), or side by side under the plot (`below=True`). `heights` (px of the plot's row and of the row under it)
    makes them two rows of the page, for a plot short enough that the panels under it are in the window."""
    cfgs = {pid: plot}
    for cfg in extra:
        cfgs[cfg["id"]] = cfg
    if not below:
        v = view(tile(pid), cfgs, controls or {pid: True}, focus)
        v["layout"]["controlState"] = {pid: True}
        return v
    under = tile(extra[0]["id"])
    for cfg in extra[1:]:
        under = split("horizontal", under, tile(cfg["id"]))
    if heights:
        v = view(None, cfgs, controls or {pid: True}, focus)
        v["layout"]["hierarchy"] = [{**tile(pid), "height": heights[0]}, {**under, "height": heights[1]}]
        return v
    return view(split("vertical", tile(pid), under, 78), cfgs, controls or {pid: True}, focus)


# --------------------------------------------------------------------------- the views
CT = lambda: grouping(MID, "midres_celltype")  # noqa: E731
ST = lambda: grouping(STAGE, "highres_celltype", STAGES)  # noqa: E731
MONO, MONOP, NEUT = column("Monocyte"), column("Mono P"), column("Neutrophil")

TWO_TYPES = lambda: plot_and(PLOT, gene_plot(PLOT, "Mean fold change: Monocyte (x) against Neutrophil (y)",  # noqa: E731
                                             stat("Monocyte"), stat("Neutrophil")), CT())
DIAGONAL = lambda: plot_and(PLOT, gene_plot(PLOT, "One monocyte (x) against all monocytes (y)", MONO_ROW, stat("Monocyte")), CT())  # noqa: E731


def monocyte_table():
    """Moves in monocytes: called genes whose mean fold change over the monocytes is beyond 0.25 either way."""
    either = {"criteria": [num(MONO, ">", 0.25), num(MONO, "<", -0.25)], "logic": "OR"}
    return gene_table(TABLE, "Moves in monocytes", [IS_DE, MONO, NEUT], [is_true(IS_DE), either])


MONOCYTES = lambda: plot_and(PLOT, gene_plot(PLOT, "Mean fold change: Monocyte (x) against Neutrophil (y)",  # noqa: E731
                                             stat("Monocyte"), stat("Neutrophil"), table=TABLE),
                             monocyte_table(), CT(), focus="AW112010", below=True)
COLUMNS_COLS = [IS_DE, MEAN_LFC, MONO, MONOP, NEUT]
COLUMNS_VIEW = lambda: view(  # noqa: E731
    split("horizontal", tile(TABLE2), tile(MID), 75),
    {TABLE2: gene_table(TABLE2, "In monocytes, not in neutrophils", COLUMNS_COLS,
                        [is_true(IS_DE), between(MONO, -0.25, 0.25, negate=True), between(NEUT, -0.1, 0.1)]),
     MID: CT()}, {TABLE2: True})
STAGES_VIEW = lambda: plot_and(PLOT, gene_plot(PLOT, "Mean fold change: cMoP (x) against Monocyte (y)",  # noqa: E731
                                               stat("cMoP", gid=STAGE), stat("Monocyte", gid=STAGE)), ST())
GONE = lambda: plot_and(PLOT, gene_plot(PLOT, "Mean fold change: cMoP (x) against Monocyte (y)",  # noqa: E731
                                        stat("cMoP", gid=STAGE), stat("Monocyte", gid=STAGE)), ST(), below=True)


def stage_heatmap(controls=False):
    cg = {"id": CG, "title": "Moves in monocytes by stage", "version": 1, "mode": "heatmap",
          "sections": [{"source": TABLE, "rows": "genes"}], "cellAxis": {"type": "cell-group", "key": STAGE},
          "color": {"stat": "mean", "layer": FC}, "colorScale": "RdBu", "center": 0, "swap": False}
    # the table stays open next to the plot: it is the section's gene list
    return view(split("horizontal", tile(CG), tile(TABLE), 70),
                {CG: cg, TABLE: monocyte_table(), STAGE: ST(), MID: CT()}, {CG: controls}, focus="Chil3")


CELL_TABLES = lambda: plot_and(PLOT, gene_plot(PLOT, "Mean of logged_counts: young (x) against old monocytes (y)",  # noqa: E731
                                               table_stat(CT_YOUNG), table_stat(CT_OLD), table=TABLE),
                               cell_table(CT_YOUNG, "Young monocytes", "Young"), cell_table(CT_OLD, "Old monocytes", "Old"),
                               monocyte_table(), CT(), focus="Chil3", below=True, heights=(420, 480))
AGG = lambda: plot_and(PLOT, gene_plot(PLOT, "Mean of logged_counts in monocytes", stat("Monocyte", layer=LOG), stat("Neutrophil", layer=LOG)), CT())  # noqa: E731
VARM_CHECK = lambda: plot_and(PLOT, gene_plot(PLOT, "Stored monocyte mean (x) against the live monocyte mean (y)",  # noqa: E731
                                              {"type": "varm", "key": "mean_by_celltype", "column": "Monocyte"},
                                              stat("Monocyte", layer=LOG, gid=STAGE)), ST())

VIEWS_ALL = {"two-types": TWO_TYPES, "monocytes": MONOCYTES, "diagonal": DIAGONAL, "columns": COLUMNS_VIEW, "stages": STAGES_VIEW,
             "stage-heatmap": stage_heatmap, "cell-tables": CELL_TABLES, "stored-check": VARM_CHECK}


def write_views():
    VIEWS.mkdir(parents=True, exist_ok=True)
    SETS.mkdir(parents=True, exist_ok=True)
    for name, make in VIEWS_ALL.items():
        v = make()
        (VIEWS / f"tut-gstat-{name}.json").write_text(json.dumps(v, indent=1) + "\n")
        ps = panelset_file(f"Tutorial: group statistics, {name}", v, STORE)
        (SETS / f"tut-gstat-{name}.json").write_text(json.dumps(ps, indent=1) + "\n")
        (SETS / f"tut-gstat-{name}.url.txt").write_text(start_link(STORE, v) + "\n")
        print("view", name)


# --------------------------------------------------------------------------- reading the app
POINTS = """(pid) => { const gd = document.querySelector('.tile[data-tile-id="' + pid + '"] .js-plotly-plot'); const out = {};
  for (const t of (gd && gd.data) || []) { if (!t.customdata) continue;
    for (let i = 0; i < t.x.length; i++) { const n = Array.isArray(t.customdata[i]) ? t.customdata[i][0] : t.customdata[i];
      out[String(n)] = [t.x[i], t.y[i], t.name]; } }
  return out; }"""


def points(page, pid=PLOT):
    page.wait_for_function("""(pid) => { const gd = document.querySelector('.tile[data-tile-id="' + pid + '"] .js-plotly-plot');
        return !!gd && (gd.data || []).some(t => t.customdata && t.x && t.x.length > 1000 && t.x.some(v => v !== null)); }""",
                           arg=pid, timeout=90000)
    return page.evaluate(POINTS, pid)


def say(tag, pts, genes):
    for g in genes:
        v = pts.get(g)
        print(f"NUMBER {tag} {g}: " + (f"x {v[0]:+.2f}, y {v[1]:+.2f}, called {v[2]}" if v and v[0] is not None and v[1] is not None else str(v)))


def corr(pts):
    xs = [v[0] for v in pts.values() if v[0] is not None and v[1] is not None]
    ys = [v[1] for v in pts.values() if v[0] is not None and v[1] is not None]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    sxx = sum((a - mx) ** 2 for a in xs)
    syy = sum((b - my) ** 2 for b in ys)
    return n, sxy / (sxx * syy) ** 0.5


def info(page, tid):
    return page.locator(f"{T(tid)} .dataTables_info, {T(tid)} .dt-info").first.inner_text()


def wait_rows(page, tid):
    page.wait_for_function("""(s) => { const e = document.querySelector(s + ' .dataTables_info, ' + s + ' .dt-info');
        return !!e && /of [0-9,]+ entries/.test(e.textContent) && !/computing/i.test(document.querySelector(s).textContent); }""",
                           arg=T(tid), timeout=90000)


# --------------------------------------------------------------------------- the shots
def fits(page, sel, name):
    """The captured element lies inside the window: a screenshot of one that runs past the bottom is cut there."""
    box = page.locator(sel).bounding_box()
    h = page.viewport_size["height"]
    print(f"NUMBER {name}: element {box['y']:.0f} to {box['y'] + box['height']:.0f} of a window {h} px high")
    if box["y"] < 0 or box["y"] + box["height"] > h:
        raise SystemExit(f"{name}: the element does not fit the window; make the window taller")


def crop(s, page, tid, name):
    """One tile's content, as Shooter.shot crops its tiles (no hover, no modebar), without the whole window."""
    s.toasts(page, name)
    page.mouse.move(2, 2)
    page.add_style_tag(content=CLEAN_CSS + NO_MODEBAR_CSS)
    page.wait_for_timeout(300)
    fits(page, f"{T(tid)} .tile-content", name)
    page.locator(f"{T(tid)} .tile-content").screenshot(path=str(s.out / f"{name}.png"))
    s.log.append(f"wrote {name}.png")



def expect(tag, got, want):
    """A count the plan fixes: fail loudly where the app differs (the lead decides, not the page)."""
    print(f"EXPECT {tag}: got {got!r}, plan {want!r}" + ("" if got == want else "   <<< DIFFERS"))
    if got != want:
        DIFFS.append((tag, got, want))


DIFFS: list = []


def table_rows(page, tid, n=30):
    return page.evaluate("""([s, n]) => [...document.querySelectorAll(s + ' tbody tr')]
        .map(r => [...r.children].map(c => c.textContent.trim()).join(' | ')).filter(t => t.includes('|')).slice(0, n)""", [T(tid), n])


def shoot(s, only):
    def want(name):
        return not only or name in only

    if want("two-types"):
        page = s.open(TWO_TYPES())
        pts = points(page)
        say("Monocyte x Neutrophil", pts, ["H2-Q7", "Chil3", "Prtn3", "Lilr4b", "Fkbp5", "Apoe", "Fosb", "Cd74"])
        de = {g: v for g, v in pts.items() if v[2] == "true"}
        expect("called genes", len(de), 190)
        both = [v for v in de.values() if abs(v[0]) > 0.1 and abs(v[1]) > 0.1]
        expect("called genes beyond 0.1 in both cell types", len(both), 23)
        print(f"NUMBER of those, same direction: {sum(1 for v in both if v[0] * v[1] > 0)}")
        crop(s, page, PLOT, "gstat-two-types-plot")
        # the X row of the controls: the layer, the grouping, the group and the aggregation button
        fits(page, f"{T(PLOT)} .plot-controls", "gstat-axis-row")
        page.locator(f"{T(PLOT)} .plot-controls").screenshot(path=str(OUT / "gstat-axis-row.png"))
        page.context.close()

    if want("monocytes"):
        page = s.open(MONOCYTES())
        wait_rows(page, TABLE)
        info_t = info(page, TABLE)
        print("NUMBER monocyte table:", info_t)
        expect("Moves in monocytes rows", "9" in info_t.split("of")[-1] and "entries" in info_t and info_t.strip().endswith("9 entries") or "of 9 entries" in info_t, True)
        for r in table_rows(page, TABLE):
            print("NUMBER monocyte row:", r)
        page.wait_for_timeout(3000)
        crop(s, page, PLOT, "gstat-monocytes-plot")
        page.context.close()

    if want("diagonal"):
        page = s.open(DIAGONAL())
        pts = points(page)
        n, r = corr(pts)
        print(f"NUMBER one monocyte against the monocyte mean: {n} genes, r = {r:.3f}")
        dp = [v for v in pts.values() if v[2] == "true"]
        xs = [v[0] for v in dp]
        ys = [v[1] for v in dp]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        rc = sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / (sum((a - mx) ** 2 for a in xs) * sum((b - my) ** 2 for b in ys)) ** 0.5
        print(f"NUMBER over the {len(dp)} called genes r = {rc:.3f}")
        say("one monocyte x all monocytes", pts, ["Chil3", "Prtn3", "H2-Q7"])
        crop(s, page, PLOT, "gstat-diagonal-plot")
        page.context.close()

    if want("columns"):
        page = s.open(COLUMNS_VIEW(), viewport={"width": 3200, "height": 2200})     # wide enough for all six columns
        wait_rows(page, TABLE2)
        info_t = info(page, TABLE2)
        print("NUMBER columns table:", info_t)
        expect("table of section 3", "of 6 entries" in info_t, True)
        for r in table_rows(page, TABLE2):
            print("NUMBER columns row:", r)
        # the body shows about five rows unless the panel is tall; give it room for all six and check that none scrolls
        page.add_style_tag(content=":root { --az-table-body-min: 260px; }")
        page.wait_for_function("""(s) => { const b = document.querySelector(s + ' .dataTables_scrollBody'); return b.scrollHeight <= b.clientHeight; }""",
                               arg=T(TABLE2), timeout=15000)
        expect("rows visible without scrolling", len(table_rows(page, TABLE2)), 6)
        crop(s, page, TABLE2, "gstat-columns-table")
        # the Columns list on Cell groupings
        toggle = page.locator(f"{T(TABLE2)} [id^=columns-btn-]")
        if not toggle.is_visible():
            page.locator(f"{T(TABLE2)} .tile-toggle-controls").first.click()
        open_columns(page, T(TABLE2), "Cell groupings")
        page.wait_for_timeout(800)
        page.locator(SURFACE).screenshot(path=str(OUT / "gstat-table-tab.png"))
        page.context.close()

    if want("stages"):
        page = s.open(STAGES_VIEW())
        pts = points(page)
        say("cMoP x Monocyte", pts, ["Chil3", "H2-Q7", "Apoe", "Prtn3", "Fosb", "Fkbp5"])
        de = [v for v in pts.values() if v[2] == "true"]
        n, r = corr({g: v for g, v in pts.items()})
        print(f"NUMBER r over all genes {r:.2f} ({n}); called genes same direction: {sum(1 for v in de if v[0] * v[1] > 0)} of {len(de)}")
        expect("cMoP / Monocyte same sign", sum(1 for v in de if v[0] * v[1] > 0), 154)
        n2, r2 = corr({g: v for g, v in pts.items() if v[2] == "true"})
        print(f"NUMBER r over the called genes {r2:.2f}")
        crop(s, page, PLOT, "gstat-stages-plot")
        page.context.close()

    if want("gone"):
        page = s.open(GONE())
        points(page)
        stxt = page.inner_text(T(STAGE)).replace("\n", " | ")
        print("NUMBER Stage grouping:", stxt[:300])
        expect("Stage groups", "5 groups" in stxt, True)
        expect("Stage cells", "1,792 of 8,090" in stxt, True)
        page.locator(f"{T(STAGE)} button", has_text="Edit").first.click()
        pop = page.locator("[data-popover]").filter(has_text="Levels of highres_celltype").first
        pop.wait_for(state="visible")
        pop.locator("input[type=checkbox][aria-label='cMoP']").uncheck()
        page.keyboard.press("Escape")
        try:
            page.wait_for_function("(s) => /no longer a group/i.test(document.querySelector(s).textContent)", arg=T(PLOT), timeout=30000)
        except Exception:
            print("NUMBER tile text:", page.evaluate("(s) => document.querySelector(s).innerText.slice(0, 1500)", T(PLOT)))
            page.screenshot(path=str(OUT / "_gone-debug.png"))
            raise
        print("NUMBER notice:", page.evaluate("""(s) => [...document.querySelectorAll(s + ' *')].filter(e => e.children.length === 0
            && /group/i.test(e.textContent)).map(e => e.textContent.trim()).slice(0, 8)""", T(PLOT)))
        page.mouse.move(2, 2)
        page.locator(T(PLOT)).scroll_into_view_if_needed()       # the edit happened in a tile further down
        page.wait_for_timeout(500)
        fits(page, f"{T(PLOT)} .tile-content", "gstat-group-changed")
        box = page.locator(f"{T(PLOT)} .tile-content").bounding_box()      # down to the notice: the plot under it is empty
        link = page.locator(T(PLOT)).get_by_text("Choose another").bounding_box()
        page.screenshot(path=str(OUT / "gstat-group-changed.png"), clip={**box, "height": link["y"] + link["height"] + 32 - box["y"]})
        # the grouping's Undo brings the group and the axis back
        page.locator(f"{T(STAGE)} button.cgrp-undo").click()
        page.wait_for_function("(s) => !/no longer a group/i.test(document.querySelector(s).textContent)", arg=T(PLOT), timeout=30000)
        print("NUMBER after Undo, Stage:", page.inner_text(T(STAGE)).replace("\n", " | ")[:200])
        pts = points(page)
        say("after Undo", pts, ["Chil3"])
        expect("Undo restores the axis", pts.get("Chil3", [None])[0] is not None, True)
        page.context.close()

    if want("stage-heatmap"):
        page = s.open(stage_heatmap(), viewport={"width": 1600, "height": 1300})
        page.wait_for_function("(s) => document.querySelector(s + ' .cgene-panel').dataset.state === 'ready'", arg=T(CG), timeout=90000)
        wait_rows(page, TABLE)
        print("NUMBER table:", info(page, TABLE))
        print("NUMBER heatmap:", page.evaluate("(s) => (document.querySelector(s).innerText.match(/[0-9]+ groups . [0-9]+ rows?/) || [''])[0]", T(CG)))
        crop(s, page, CG, "gstat-stage-heatmap")
        page.context.close()
        # Plot options is on the toolbar, which a closed controls row hides: read the CSV from a second page
        page = s.open(stage_heatmap(controls=True))
        page.wait_for_function("(s) => document.querySelector(s + ' .cgene-panel').dataset.state === 'ready'", arg=T(CG), timeout=90000)
        sys.path.insert(0, str(HERE))
        from tut_ui import csv_of  # noqa: E402
        df = csv_of(page, CG, str(Path(tempfile.gettempdir()) / "gstat-stage-heatmap.csv"))
        print("NUMBER CSV:", len(df), "rows; columns", list(df.columns))
        expect("CSV rows", len(df), 45)
        print(df.to_string())
        page.context.close()

    if want("cell-tables"):
        page = s.open(CELL_TABLES())
        wait_rows(page, CT_YOUNG)
        wait_rows(page, CT_OLD)
        iy, io = info(page, CT_YOUNG), info(page, CT_OLD)
        print("NUMBER Young monocyte table:", iy, "| Old monocyte table:", io)
        expect("Young monocytes", "of 180 entries" in iy, True)
        expect("Old monocytes", "of 123 entries" in io, True)
        pts = points(page)
        say("young x old monocytes", pts, ["Chil3", "Apoe", "Prtn3", "Fosb", "Fkbp5", "H2-Q7"])
        n, r = corr(pts)
        print(f"NUMBER r over {n} genes {r:.3f}")
        page.click(f"{T(PLOT)} .tile-toggle-controls")      # the plot's controls closed: the panels under it are in view
        s.ready(page)
        page.evaluate("window.dispatchEvent(new Event('resize'))")
        s.ready(page)
        s.shot(page, "gstat-cell-tables")
        page.context.close()

    if want("agg"):
        page = s.open(AGG())
        points(page)
        page.click(f"{T(PLOT)} button.axis-agg-btn[data-axis='x']")
        page.wait_for_selector("[data-popover='aggregation']", state="visible")
        rows = page.evaluate("""() => [...document.querySelectorAll("[data-popover='aggregation'] [data-agg]")]
            .map(r => [r.dataset.agg, r.disabled, (r.querySelector('.axis-agg-why') || {}).textContent || r.title])""")
        print("NUMBER aggregation list on logged_counts:", rows)
        page.wait_for_timeout(300)
        box = page.locator("[data-popover='aggregation']").bounding_box()
        row = page.locator(f"{T(PLOT)} .plot-controls").bounding_box()
        x0, y0 = min(box["x"], row["x"]), min(box["y"], row["y"])
        x1 = max(box["x"] + box["width"], row["x"] + row["width"])
        y1 = max(box["y"] + box["height"], row["y"] + row["height"])
        page.screenshot(path=str(OUT / "gstat-agg-greyed.png"), clip={"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0})
        page.context.close()

    if want("stored-check"):
        page = s.open(VARM_CHECK())
        pts = points(page)
        n, r = corr(pts)
        print(f"NUMBER stored per-cell-type mean against the live one: {n} genes, r = {r:.4f}")
        say("varm x live", pts, ["Chil3", "Apoe"])
        expect("stored and live Chil3 agree to 2 decimals", round(pts["Chil3"][0], 2) == round(pts["Chil3"][1], 2), True)
        page.context.close()

    if DIFFS:
        print("DIFFERENCES FROM THE PLAN:", DIFFS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8861)
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args()
    write_views()
    with Session(port=args.port, out=OUT) as s:
        shoot(s, set(args.only or []))


if __name__ == "__main__":
    main()
