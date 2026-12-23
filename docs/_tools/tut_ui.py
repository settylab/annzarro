"""Helpers for the tutorial screenshot scripts that drive the real interface the way a reader does.

Used by shoot_tut_dotplot.py and shoot_tut_signature.py: they add panels from the panel chooser, type into
them, press their buttons and read what the plots hold, and stop with a message that says where the
page's steps and the application part ways (`fail`).
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from shots import DATA_DIR  # noqa: E402


def T(tid: str) -> str:
    return f'.tile[data-tile-id="{tid}"]'


def fail(msg: str):
    raise SystemExit(f"STEP FAILED: {msg}")


def data_dir_with(*stores: str) -> Path:
    """A temporary data directory of symlinks to the named stores in ANNZARRO_DOCS_DATA."""
    d = Path(tempfile.mkdtemp(prefix="tutorial-data-"))
    for s in stores:
        os.symlink(DATA_DIR / s, d / s)
    return d


def until(page, js, what, arg=None, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if page.evaluate(js, arg) if arg is not None else page.evaluate(js):
            return
        page.wait_for_timeout(250)
    fail(f"timed out waiting for {what}")


def open_plain(sh, dataset, viewport=None):
    """Open a dataset with no view (the panel chooser only)."""
    import urllib.parse
    ctx = sh.browser.new_context(viewport=viewport or {"width": 1600, "height": 1000}, device_scale_factor=1.5, color_scheme="light")
    ctx.add_init_script("try { localStorage.setItem('annzarro.linkConfirm', 'off'); } catch (e) {}")   # a shot opens its own link: no question first (utils/link-confirm.js)
    page = ctx.new_page()
    page._inflight = set()
    page.on("request", lambda r: page._inflight.add(r))
    page.on("requestfinished", lambda r: page._inflight.discard(r))
    page.on("requestfailed", lambda r: page._inflight.discard(r))
    page.on("console", lambda m: sh.log.append(f"console.{m.type}: {m.text[:300]}") if m.type == "error" else None)
    page.on("pageerror", lambda e: sh.log.append(f"pageerror: {e}"))
    page.goto(f"{sh.base}/?dataset_path={urllib.parse.quote(str(dataset))}")
    page.wait_for_selector(".tile-selector", timeout=60000)
    page.wait_for_function("() => document.getElementById('cell-count').textContent.trim() !== '-'", timeout=60000)
    time.sleep(1.5)
    return page


def add_panel(page, kind: str) -> str:
    """Press a card of the panel chooser; the id of the new panel."""
    before = set(page.evaluate("(k) => window.PanelManager.getPanelsByType(k).map(p => p.getId())", kind))
    page.locator(f'.panel-type-option[data-type="{kind}"]:visible').last.click()
    until(page, "([k, b]) => window.PanelManager.getPanelsByType(k).some(p => !b.includes(p.getId()))", f"a new {kind}", [kind, sorted(before)])
    page.wait_for_timeout(800)
    return [i for i in page.evaluate("(k) => window.PanelManager.getPanelsByType(k).map(p => p.getId())", kind) if i not in before][0]


def rename(page, pid: str, title: str) -> None:
    box = page.locator(f"{T(pid)} input.tile-title")
    box.click()
    box.fill(title)
    box.press("Enter")
    page.wait_for_timeout(300)


def controls_dump(page, scope: str) -> str:
    """What is visible in a scope, for a failure message."""
    return json.dumps(page.evaluate("""(s) => [...document.querySelectorAll(s + ' button, ' + s + ' select, ' + s + ' input, ' + s + ' textarea')]
        .filter(e => e.offsetParent).map(e => (e.tagName + '.' + (e.className || '').toString().slice(0, 40) + ' ' + (e.textContent || e.placeholder || e.title || '').trim().slice(0, 40)))""", scope))


def make_signature(page, title: str, genes: list[str], paste: bool = False) -> str:
    """A Gene Signature with the genes: typed one by one (Enter ticks the match), or pasted."""
    pid = add_panel(page, "gene-signature")
    if paste:
        page.locator(f'{T(pid)} button', has_text="Paste or upload").first.click()
        page.locator(f"{T(pid)} textarea").first.fill(", ".join(genes))
        page.locator(f'{T(pid)} button', has_text="Preview").first.click()
        page.wait_for_timeout(600)
        add = page.locator(f'{T(pid)} button', has_text="Add ")
        add = add.filter(has_text="gene")
        if add.count() == 0:
            fail("no 'Add n genes' button in the paste preview: " + controls_dump(page, T(pid)))
        add.first.click()
    else:
        box = page.locator(f"{T(pid)} input.gsig-search")
        for g in genes:
            box.click()
            box.fill(g)
            box.press("Enter")
            page.wait_for_timeout(250)
    page.wait_for_timeout(500)
    rename(page, pid, title)
    return pid


def plot_data(page, pid: str):
    """The traces of a panel's Plotly plot as plain data (first 400 values of each array)."""
    return page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); if (!gd || !gd.data) return null;
        const a = (v) => (v === undefined || v === null) ? null : Array.from(v).slice(0, 4000);
        return gd.data.map(d => ({type: d.type, name: d.name || '', x: a(d.x), y: a(d.y), z: d.z ? d.z.map(r => a(r)) : null,
            color: d.marker && d.marker.color ? a(d.marker.color) : null, size: d.marker && d.marker.size ? a(d.marker.size) : null,
            text: a(d.text), hover: a(d.hovertext)})); }""", T(pid))


# ---- a table's columns: the Columns button and its one surface. Everything that names a part of it is here.
SURFACE = "[data-popover='columns']"
#: the words the pages use for a source -> the data-source of its chip
SOURCES = {"layers": "layer", "Gene score": "gene-score", "Cell groupings": "group-stat"}


def table_ready(page, t: str) -> None:
    """The table is drawn and no column of it is still being read or computed."""
    until(page, """(t) => { const box = document.querySelector(t + ' [id^=table-container-]');
        return !!box && !!box.querySelector('.dataTables_scrollBody') && !box.hasAttribute('data-az-pending')
            && [...box.querySelectorAll('.dataTables_scrollHead th[data-score-state]')].every(th => th.dataset.scoreState === 'ready'); }""",
          "the table's columns", t)


def open_columns(page, t: str, source: str | None = None) -> None:
    """Press Columns (unless its list is open) and choose a source."""
    button = page.locator(f"{t} [id^=columns-btn-]")
    if button.get_attribute("aria-expanded") != "true":
        button.click()
    page.locator(f"{SURFACE} .az-col-chip").first.wait_for(state="visible")
    if source:
        page.click(f"{SURFACE} .az-col-chip[data-source='{SOURCES.get(source, source)}']")
        page.wait_for_timeout(300)


def close_columns(page, t: str) -> None:
    """Close the Columns list; a tick is a column at once, so there is nothing to apply."""
    if page.locator(f"{t} [id^=columns-btn-]").get_attribute("aria-expanded") == "true":
        page.click(f"{SURFACE} .az-popover-close")
    table_ready(page, t)


def tick_label(page, t: str, label: str) -> None:
    """Tick the column `label` in the shown source: type it, press its row."""
    page.fill(f"{SURFACE} .az-sf-field", label)
    row = page.locator(f"{SURFACE} [role=option]").filter(has=page.locator(".az-sf-text", has_text=re.compile(f"^{re.escape(label)}$")))
    if row.count() == 0:
        fail(f"the column list offers no '{label}': " + controls_dump(page, SURFACE)[:800])
    if row.first.get_attribute("aria-selected") != "true":
        row.first.click()
    page.wait_for_timeout(300)


def choose_column(page, t: str, source: str, label: str) -> None:
    """A column of the dataset: its source, then its name."""
    open_columns(page, t, source)
    tick_label(page, t, label)


def add_entity_column(page, t: str, item: str, key: str) -> None:
    """In the shown source (layers, obsp, varp): the layer or matrix `key`, then the cell or gene `item`."""
    matrix = page.locator(f"{SURFACE} .az-col-matrix")
    matrix.select_option(value=key)
    page.wait_for_timeout(300)
    tick_label(page, t, item)


def option_value(select, label: str) -> str:
    """The value of the option whose text is `label`, or starts with it."""
    found = select.evaluate("""(s, l) => { const o = [...s.options].find(o => o.textContent === l) || [...s.options].find(o => o.textContent.startsWith(l));
        return o ? o.value : null; }""", label)
    if found is None:
        fail(f"no option '{label}' among " + select.evaluate("s => [...s.options].map(o => o.textContent).join(', ')")[:600])
    return found


def add_provider_column(page, t: str, source: str, entity: str, layer: str, method: str | None = None, group: str | None = None) -> None:
    """A computed column (Gene score, Cell groupings): the entity, its group, the layer, the aggregation, Add."""
    open_columns(page, t, source)
    line = f"{SURFACE} .az-col-line[data-provider='{SOURCES.get(source, source)}']"
    pick = page.locator(f"{line} .az-col-entity")
    pick.select_option(value=option_value(pick, entity))
    page.wait_for_timeout(400)
    if group:
        sel = page.locator(f"{line} .az-score-add-group")
        sel.select_option(value=option_value(sel, group))
        page.wait_for_timeout(400)
    page.locator(f"{line} .az-score-add-layer").select_option(value=layer)
    page.wait_for_timeout(600)
    if method:
        page.click(f"{line} .az-score-add-agg")
        page.click(f"[data-popover='aggregation'] [data-agg='{method}']")
        page.wait_for_timeout(600)
    page.click(f"{line} .az-score-add-btn")
    page.wait_for_timeout(600)


# ---- a table's Filter pop-over: the search of every column and the condition builder are in it. The one place
# that knows how to open it. `t` is the tile's selector, T(id).
def filter_pop(t: str) -> str:
    """The selector of the table's Filter pop-over, the prefix for the builder's controls while it is open."""
    tid = re.search(r'data-tile-id="([^"]+)"', t).group(1)
    return f'[data-popover="table-filter"][data-table="{tid}"]'


def show_controls(page, t: str) -> bool:
    """Show the table's controls (Columns, Filter and Line filter are in that bar) if hidden; True if they were."""
    page.locator(f"{t} .az-filter-btn").wait_for(state="attached", timeout=60000)
    if page.locator(f"{t} .az-filter-btn").is_visible():
        return False
    page.click(f"{t} .tile-toggle-controls")
    page.wait_for_timeout(600)
    return True


def open_filter(page, t: str) -> str:
    """Open the pop-over (once; it stays open) and give its selector. The panel's controls are shown for it if needed."""
    pop = filter_pop(t)
    if not page.locator(pop).count():
        shown = show_controls(page, t)
        page.click(f"{t} .az-filter-btn")
        page.locator(pop).wait_for(state="visible")
        page.locator(pop).evaluate("(e, s) => { e.dataset.shownControls = s; }", "1" if shown else "")
        page.wait_for_timeout(600)
    return pop


def close_filter(page, t: str) -> None:
    """Close the pop-over, and hide the controls again if opening it showed them."""
    pop = filter_pop(t)
    if page.locator(pop).count():
        shown = page.locator(pop).get_attribute("data-shown-controls")
        page.click(f"{t} .az-filter-btn")
        page.locator(pop).wait_for(state="detached")
        if shown:
            page.click(f"{t} .tile-toggle-controls")
        page.wait_for_timeout(600)


def make_gene_table(page, title: str, columns: list[tuple[str, str]], conditions: list[tuple[str, str, str]] | None = None, log=print) -> str:
    """A Gene Table with the columns (source, name) and filter conditions (column label, condition, value), built through
    the Columns list and the Filter pop-over; returns its id and logs how many genes pass."""
    pid = add_panel(page, "gene-table")
    t = T(pid)
    page.locator(f"{t} [id^=columns-btn-]").wait_for(state="visible", timeout=30000)
    for source, label in columns:
        choose_column(page, t, source, label)
    close_columns(page, t)
    page.wait_for_timeout(1500)
    rename(page, pid, title)
    for i, (col, cond, val) in enumerate(conditions or []):
        add_condition(page, t, i, col, cond, val)
    close_filter(page, t)
    n = page.evaluate("(i) => window.PanelManager.getPanel(i).getConfig().currentEntries.length", pid)
    log(f"{title}: {n} genes pass")
    return pid


def add_condition(page, t: str, n: int, col: str, cond: str, val) -> None:
    """Open the Filter pop-over, press Add condition and fill the n-th one (operators in the words the builder shows)."""
    pop = open_filter(page, t)
    page.locator(f"{pop} button", has_text="Add condition").first.click()
    page.wait_for_timeout(800)
    c = page.locator(f"{pop} .dtsb-criteria").nth(n)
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


def pick_color_map(page, name: str) -> None:
    """The color map in an open settings pop-over: its menu's button, then the map (the select behind it is hidden)."""
    page.locator('[data-popover] .az-map-picker button[aria-haspopup="listbox"]').first.click()
    page.locator(f'[role=listbox] [role=option][data-value="{name}"]:visible').first.click()


MARK = "\x01"


def axis_sel(tile: str, axis: str, kind: str) -> str:
    """A select of a Cell or Gene Plot's axis row: kind is type, key or column (the item picker)."""
    return f"{tile} select.axis-{kind}-select[data-axis='{axis}']"


def agg_button(tile: str, axis: str) -> str:
    return f"{tile} button.axis-agg-btn[data-axis='{axis}']"


def pick_set(page, tile: str, axis: str, entry: str, provider: str = "gene-score", layer: str | None = None) -> None:
    """Axis row: type `layer`, the layer, then the set in the item picker (the entry is the signature's or grouping's panel id)."""
    if provider == "cell-group":
        # a Cell Plot's cell grouping is at the top level of the first select, last (0.8.2); its list values carry no mark
        if page.input_value(axis_sel(tile, axis, "type")) != "grouping":
            page.select_option(axis_sel(tile, axis, "type"), "grouping")
        value = f"cell-group:{entry}"
        until(page, "([s, v]) => [...document.querySelector(s).options].some(o => o.value === v)", "the grouping in the list", [axis_sel(tile, axis, "column"), value])
        page.select_option(axis_sel(tile, axis, "column"), value)
        return
    if page.input_value(axis_sel(tile, axis, "type")) != "layer":
        page.select_option(axis_sel(tile, axis, "type"), "layer")
    value = f"{MARK}{provider}{MARK}{entry}"
    until(page, "([s, v]) => [...document.querySelector(s).options].some(o => o.value === v)", "the set in the item picker", [axis_sel(tile, axis, "column"), value])
    if layer and page.input_value(axis_sel(tile, axis, "key")) != layer:
        page.select_option(axis_sel(tile, axis, "key"), layer)
        until(page, "([s, v]) => [...document.querySelector(s).options].some(o => o.value === v)", "the set after the layer", [axis_sel(tile, axis, "column"), value])
    page.select_option(axis_sel(tile, axis, "column"), value)
    page.wait_for_selector(agg_button(tile, axis))


def agg_menu(page, tile: str, axis: str, keep_open: bool = False):
    """What the aggregation button's list offers: [{v, off, title, on, sym, name}]."""
    page.click(agg_button(tile, axis))
    page.locator("[data-popover='aggregation']").wait_for(state="visible")
    rows = page.evaluate("""() => [...document.querySelectorAll("[data-popover='aggregation'] [data-agg]")].map(r => ({ v: r.dataset.agg, off: r.disabled,
        title: r.title, on: r.getAttribute('aria-checked') === 'true', sym: r.querySelector('.axis-agg-sym').textContent, name: r.querySelector('.axis-agg-name').textContent,
        why: (r.querySelector('.axis-agg-why') || {}).textContent || '' }))""")
    if not keep_open:
        page.keyboard.press("Escape")
        page.locator("[data-popover='aggregation']").wait_for(state="hidden")
    return rows


def choose_agg(page, tile: str, axis: str, value: str) -> None:
    page.click(agg_button(tile, axis))
    page.locator("[data-popover='aggregation']").wait_for(state="visible")
    page.click(f"[data-popover='aggregation'] [data-agg='{value}']")
    page.wait_for_timeout(1200)


def plot_colors(page, pid: str):
    """The colour values of a Cell or Gene Plot's markers (numbers only), all traces."""
    return page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); if (!gd || !gd.data) return [];
        return gd.data.flatMap(d => Array.from((d.marker && d.marker.color) || [])).filter(v => typeof v === 'number' && v === v); }""", T(pid))


def hover_table(page, pid: str) -> dict:
    """{(group, gene): [lines of its hover]} of every dot of a Cell-Gene Plot, from the figure."""
    out = {}
    for tr in plot_data(page, pid):
        for h in (tr.get("text") or []):
            if not isinstance(h, str) or "<br>" not in h or " · Cells:" not in h:
                continue
            parts = h.split("<br>")
            out[(parts[0].split(" · Cells:")[0], parts[1])] = parts[2:]
    return out


def csv_of(page, pid: str, where: str, button: str = "cgene-options-btn"):
    """The plot's Download CSV (Plot options ▸ Export) as a DataFrame, also saved at `where`."""
    import pandas as pd
    t = T(pid)
    page.locator(f"{t} button.{button}").first.click()
    page.wait_for_timeout(500)
    with page.expect_download() as dl:
        page.locator("[data-popover]").get_by_text("Download CSV", exact=True).first.click()
    Path(where).write_text(Path(dl.value.path()).read_text())
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    return pd.read_csv(where)
