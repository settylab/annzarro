"""Compatibility-corpus entries for the Cell-Gene Plot, built by clicking in the release's own UI (make_corpus.py drivers).

Each function takes (page, version) with the page opened on fixture_small.zarr and leaves panels on screen; the release
writes the stored form when make_corpus.py saves the panel set. Nothing here composes a panel configuration: panels are
created from the chooser, genes come from a Gene Signature panel typed into its search box, and every setting is a click
on a control of the panel (Groups and Color/Size menus, Values and Plot Options pop-overs, the Size menu's Expressed above).
Only read-only page state is used, to wait for a panel to be ready and to list what a menu offers.
"""
from annzarro.tests.compat.make_corpus import Skip

GENES = ["GENE000", "GENE001", "GENE002"]
WAIT = 60000


def _tile(pid):
    return f'.tile[data-tile-id="{pid}"]'


def _create_panel(page, panel_type):
    """Open a panel of `panel_type` from the chooser (the first one where the welcome chooser is, a later one in the
    chooser a split tile shows); return its id."""
    before = sorted(page.evaluate("() => window.PanelManager.getAllPanels().map(p => p.getId())"))
    option = f".tile-selector .panel-type-option[data-type='{panel_type}']"
    if not page.locator(option).count() and page.locator(".tile .tile-split-h").count():
        page.locator(".tile .tile-split-h").last.click()
    page.wait_for_selector(option, state="visible", timeout=30000)
    page.locator(option).first.click()
    page.wait_for_function(
        "([t, b]) => window.PanelManager.getPanelsByType(t).some(p => !b.includes(p.getId()))", arg=[panel_type, before],
        timeout=30000)
    return page.evaluate(
        "([t, b]) => window.PanelManager.getPanelsByType(t).map(p => p.getId()).find(id => !b.includes(id))",
        [panel_type, before])


def _ready(page, pid):
    page.wait_for_timeout(600)
    page.wait_for_function(
        "(s) => { const p = document.querySelector(s + ' .cgene-panel'); return p && p.dataset.state === 'ready'; }",
        arg=_tile(pid), timeout=WAIT)


def _signature(page):
    sid = _create_panel(page, "gene-signature")
    s = _tile(sid)
    page.wait_for_selector(f"{s} .gsig-grid .gsig-row", timeout=30000)
    for gene in GENES:
        page.fill(f"{s} .gsig-search", gene)
        page.press(f"{s} .gsig-search", "Enter")
    page.wait_for_function("(id) => window.PanelManager.getPanel(id).getRecipe().genes.length === 3", arg=sid, timeout=30000)
    return sid


def _cell_gene(page, group="cell_type", add_genes=True, rows=None):
    """A Cell-Gene panel grouped by an obs column, with the first signature's genes added (as one row when rows='set')."""
    pid = _create_panel(page, "cell-gene")
    p = _tile(pid)
    page.wait_for_selector(f"{p} .cgene-panel[data-state]", timeout=30000)
    page.select_option(f"{p} .cgene-axis-type", "obs")
    page.select_option(f"{p} .cgene-axis-key", group)
    if add_genes:
        page.click(f"{p} .cgene-add")
        item = page.locator(".cgene-add-item:visible:not(.cgene-add-focused)", has_not_text="New signature").first
        item.click()
        page.wait_for_selector(f"{p} .cgene-section", timeout=30000)
        if rows:
            page.select_option(f"{p} .cgene-section__rows", rows)
    _ready(page, pid)
    return pid


def _menu_values(page, pid, which):
    """What a measure's menu lists: [(value, disabled)]; closes it again."""
    p = _tile(pid)
    page.click(f"{p} .cgene-{which}")
    page.wait_for_selector("[role=menuitem][data-agg]", state="visible")
    out = page.evaluate("() => [...document.querySelectorAll('[role=menuitem][data-agg]')].map(i => [i.dataset.agg, i.disabled || i.getAttribute('aria-disabled') === 'true'])")
    page.keyboard.press("Escape")
    page.wait_for_selector("[role=menuitem][data-agg]", state="detached")
    return out


def _pick(page, pid, which, value):
    """Choose a statistic in a measure's menu; on a layer that cannot give it, the first layer that can."""
    p = _tile(pid)
    layers = page.evaluate("([s, w]) => { const l = document.querySelector(s + ' .cgene-' + w + '-layer'); return l ? [...l.options].map(o => o.value) : []; }", [p, which])
    for layer in [None] + layers:
        if layer is not None:
            page.select_option(f"{p} .cgene-{which}-layer", layer)
            page.wait_for_timeout(300)
        page.click(f"{p} .cgene-{which}")
        item = page.locator(f"[role=menuitem][data-agg='{value}']")
        item.wait_for(state="visible")
        if item.is_enabled() and item.get_attribute("aria-disabled") != "true":
            item.click()
            _ready(page, pid)
            return layer
        page.keyboard.press("Escape")
        page.wait_for_selector("[role=menuitem][data-agg]", state="detached")
    raise SystemExit(f"{which} statistic {value} cannot be chosen on any layer: {layers}")


def _config(page, pid):
    return page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig()", pid)


# ----------------------------------------------------------------------------------------------------------------- 1

def statistics(page, version):
    _signature(page)
    first = _cell_gene(page, "cell_type")
    listed = {w: _menu_values(page, first, w) for w in ("color", "size")}
    colors = [v for v, off in listed["color"] if not off]
    sizes = [v for v, off in listed["size"] if not off]
    print("cell-gene-statistics: listed", listed)
    panels = {first: None}
    # one panel per statistic of Color; Size takes the statistics in turn too, and every grouping of the fixture is used
    for i, stat in enumerate(colors):
        pid = first if i == 0 else _cell_gene(page, ("cell_type", "leiden")[i % 2])
        _pick(page, pid, "color", stat)
        size = sizes[(i + 1) % len(sizes)]
        if size == stat:
            size = sizes[(i + 2) % len(sizes)]
        _pick(page, pid, "size", size)
        panels[pid] = (stat, size)
    for stat in sizes:                      # a statistic Size lists that Color's pass did not set on Size
        if stat not in {s for _, s in [v for v in panels.values() if v]}:
            pid = _cell_gene(page, "leiden")
            _pick(page, pid, "size", stat)
            panels[pid] = ("(default)", stat)
    got = {_config(page, pid)["color"]["stat"] for pid in panels}
    print("cell-gene-statistics: color menu", colors, "size menu", sizes, "stored colors", sorted(got))


# ----------------------------------------------------------------------------------------------------------------- 2

def _open_options(page, pid, button):
    p = _tile(pid)
    page.click(f"{p} .{button}")
    page.wait_for_selector(f"[data-popover]:visible .az-pop-section, [data-popover]:visible .az-range, [data-popover]:visible .az-pop-options", timeout=10000)
    page.evaluate("() => document.querySelectorAll('[data-popover] details').forEach(d => { d.open = true; })")


def _fill(page, selector, value):
    box = page.locator(selector).first
    box.scroll_into_view_if_needed()
    box.fill(str(value))
    box.press("Enter")
    page.wait_for_timeout(300)


def dot_options(page, version):
    _signature(page)
    pid = _cell_gene(page, "cell_type")
    p = _tile(pid)
    # Size is the fraction of cells (default) read above a threshold of its own: Expressed above, in the Size menu
    page.click(f"{p} .cgene-size")
    page.wait_for_selector("input[data-field='above']", state="visible")
    _fill(page, "input[data-field='above']", 0.5)
    page.keyboard.press("Escape")
    _ready(page, pid)
    # Values: the size's range (the values at the smallest and largest dot)
    _open_options(page, pid, "cgene-color-btn")
    _fill(page, "[data-popover='color'] input[data-option='dotMin']", 0.1)
    _fill(page, "[data-popover='color'] input[data-option='dotMax']", 0.9)
    page.keyboard.press("Escape")
    _ready(page, pid)
    # Plot Options: the dots' section, and the size legend's dots
    _open_options(page, pid, "cgene-options-btn")
    surface = "[data-popover='plot-options']"
    missing = []
    for number in ("dotScaleNumber", "dotSmallestNumber", "dotOpacityNumber", "outlineWidth", "legendDotMin", "sizeCount"):
        loc = page.locator(f"{surface} input[data-option='{number}']")
        if not loc.count():
            if number in ("dotScaleNumber", "dotSmallestNumber", "dotOpacityNumber", "outlineWidth"):
                raise SystemExit(f"Plot Options has no {number} box")
            missing.append(number)      # the legend's dot controls came after 0.8.0
            continue
        value = {"dotScaleNumber": 150, "dotSmallestNumber": 5, "dotOpacityNumber": 0.6, "outlineWidth": 1.5,
                 "legendDotMin": 6, "sizeCount": 4}[number]
        _fill(page, f"{surface} input[data-option='{number}']", value)
    page.evaluate("""() => { const s = document.querySelector("[data-popover='plot-options'] input[data-option='outlineColor']");
                             if (s) { /* a colour input is set by the picker's own change event */ } }""")
    page.locator(f"{surface} input[data-option='outlineColor']").evaluate(
        "(el) => { el.value = '#aa3377'; el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); }")
    for sel in ("sizeSpacing", "sizeOrientation"):
        loc = page.locator(f"{surface} select[data-option='{sel}']")
        if not loc.count():
            missing.append(sel)
            continue
        values = loc.evaluate("(s) => [...s.options].map(o => o.value)")
        loc.select_option(values[1])
    page.keyboard.press("Escape")
    _ready(page, pid)
    print("cell-gene-dot-options: controls this release lacks:", missing)
    print("cell-gene-dot-options: stored", _config(page, pid))


# ----------------------------------------------------------------------------------------------------------------- 3

def signature_scores(page, version):
    """The Cell-Gene Plot has no score-method control of its own in either release: a signature shown as ONE ROW is scored
    by the rule of the channel's statistic (z-score mean, mean, sum, fraction of genes under fraction of cells). One panel
    per statistic that scores the set, with the signature's up and down genes left as typed."""
    _signature(page)
    for stat in ("zscore_mean", "mean", "sum", "fraction_of_cells"):
        pid = _cell_gene(page, "cell_type", rows="set")
        if stat == "fraction_of_cells":
            _pick(page, pid, "size", stat)
        else:
            _pick(page, pid, "color", stat)
    print("cell-gene-signature-scores built")


# ----------------------------------------------------------------------------------------------------------------- 4

def score_methods(page, version):
    """Every score method, chosen where a release lets a user choose one: the aggregation button beside a signature picked as a
    Cell Plot's colour. One plot per method the menu offers."""
    _signature(page)
    methods, stored, i = None, [], 0
    while methods is None or i < len(methods):
        pid = _create_panel(page, "cell-plot")
        p = _tile(pid)
        for axis, column in (("x", "0"), ("y", "1")):
            page.select_option(f"{p} .axis-type-select[data-axis='{axis}']", "obsm")
            page.select_option(f"{p} .axis-key-select[data-axis='{axis}']", "X_umap")
            page.select_option(f"{p} .axis-column-select[data-axis='{axis}']", column)
        columns = f"{p} .axis-column-select[data-axis='color']"
        page.select_option(f"{p} .axis-type-select[data-axis='color']", "layer")
        page.wait_for_function("(s) => [...document.querySelectorAll(s + ' option')].some(o => o.value.includes('gene-signature'))",
                               arg=columns, timeout=30000)
        item = page.evaluate("(s) => [...document.querySelectorAll(s + ' option')].map(o => o.value).find(v => v.includes('gene-signature'))", columns)
        page.select_option(columns, item)
        button = f"{p} .axis-agg-btn[data-axis='color']"
        page.click(button)
        page.wait_for_selector("[role=menuitem][data-agg]", state="visible", timeout=30000)
        if methods is None:
            methods = page.evaluate("() => [...document.querySelectorAll('[role=menuitem][data-agg]')].filter(i => !i.disabled && i.getAttribute('aria-disabled') !== 'true').map(i => i.dataset.agg)")
        page.locator(f"[role=menuitem][data-agg='{methods[i]}']").click()
        page.wait_for_function("([id, m]) => window.PanelManager.getPanel(id).getConfig().color.column === m", arg=[pid, methods[i]], timeout=30000)
        stored.append(_config(page, pid)["color"]["column"])
        i += 1
    print("signature-score-methods: menu", methods, "stored", stored)


ENTRIES = {
    "signature-score-methods": score_methods,
    "cell-gene-statistics": statistics,
    "cell-gene-dot-options": dot_options,
    "cell-gene-signature-scores": signature_scores,
}
