"""Adding, removing and waiting for table columns, in one place: the helper every browser test uses to set a table up.

It drives TODAY'S interface: a tab per source in the chooser, a tick or an add row, and Apply Changes. When the interface changes
(plan, step 4) this module is the one edit; a test whose subject is the chooser itself keeps its own clicks.

    add_column(page, panel, "tick", "condition")                        # a plain column of a tab: its box
    add_column(page, panel, "layer", "GENE0003", layer="logged")        # a gene (or cell) of a layer: the focused one, or one in a plot or the table
    add_column(page, panel, "gene-score", sig_id, layer="X", method="mean")
    add_column(page, panel, "group-stat", entity_id, group=key, layer="logged", stat="mean")

`apply=False` only ticks, so several columns go in with one press of Apply Changes (`apply_columns`); `source` is a chooser tab's id
("cell-group", "layer", ...) for "tick" via `tab=`. Extra keywords not named here are refused.
"""
AGG = "[data-popover='aggregation']"
ADD_ROWS = {"gene-score": "gene-score", "group-stat": "group-stat"}


def _until(page, js, arg=None, timeout=30.0):
    page.wait_for_function(js, arg=arg, timeout=timeout * 1000)


def open_tab(page, panel, tab):
    """Show a chooser tab (a no-op when it is shown) and wait until its content is."""
    button = f"#{tab}-tab-{panel}"
    if page.get_attribute(button, "aria-selected") != "true":
        page.click(button)
    page.wait_for_selector(f"#{tab}-content-{panel}.show", state="visible")


def pick_method(page, row, method):
    """Choose an aggregation in an add row's aggregation button."""
    page.click(f"{row} .az-score-add-agg")
    page.locator(AGG).wait_for(state="visible")
    page.click(f"{AGG} [data-agg='{method}']")


def add_row(panel, source, name):
    """The selector of an entity's add row in the chooser."""
    if source == "layer":
        return f"#layer-content-{panel} .az-score-add"
    return f"#{ADD_ROWS[source]}-content-{panel} .az-score-group[data-entity='{name}']"


def add_column(page, panel, source, name, apply=True, **more):
    """Add the column `name` of `source` to table `panel`; press Apply Changes unless `apply` is False."""
    if source == "tick":
        tab, kind = more.pop("tab", None), more.pop("type", None)
        if tab:
            open_tab(page, panel, tab)
        pick = f'[data-type="{kind}"]' if kind else ""
        page.evaluate("([id, key, pick]) => { document.querySelector(`.tile[data-tile-id=\"${id}\"] .column-checkbox${pick}[data-key=\"${key}\"]`).click(); }",
                      [panel, name, pick])
    elif source == "layer":
        layer = more.pop("layer", "X")
        row = add_row(panel, source, name)
        open_tab(page, panel, "layer")
        page.wait_for_selector(row)
        page.select_option(f"{row} .az-entity-item", name)
        page.select_option(f"{row} .az-entity-key", layer)
        page.click(f"{row} .az-entity-add-btn")
    elif source in ADD_ROWS:
        row = add_row(panel, source, name)
        open_tab(page, panel, source)
        page.wait_for_selector(f"{row} .az-score-add-btn")
        group = more.pop("group", None)
        if source == "group-stat":
            _until(page, "(s) => [...document.querySelector(s).options].some(o => o.value)", f"{row} .az-score-add-group")
            _until(page, "(s) => [...document.querySelector(s).options].some(o => o.value === 'logged')", f"{row} .az-score-add-layer")
            if group is not None:
                page.select_option(f"{row} .az-score-add-group", group)
        page.select_option(f"{row} .az-score-add-layer", more.pop("layer", "X"))
        pick_method(page, row, more.pop("stat", "mean") if source == "group-stat" else more.pop("method", "zscore_mean"))
        page.click(f"{row} .az-score-add-btn")
    else:
        raise ValueError(f"unknown source {source!r}")
    if more:
        raise TypeError(f"add_column does not take {sorted(more)} for {source!r}")
    if apply:
        apply_columns(page, panel)


def apply_columns(page, panel):
    """Press Apply Changes of table `panel`."""
    page.click(f"#apply-columns-{panel}")


def remove_column(page, panel, name, **more):
    """Untick a column's box (`type=`, `tab=` as for add_column) and apply, unless `apply=False`."""
    apply, tab, kind = more.pop("apply", True), more.pop("tab", None), more.pop("type", None)
    if more:
        raise TypeError(f"remove_column does not take {sorted(more)}")
    if tab:
        open_tab(page, panel, tab)
    pick = f'[data-type="{kind}"]' if kind else ""
    page.evaluate("([id, key, pick]) => { const b = document.querySelector(`.tile[data-tile-id=\"${id}\"] .column-checkbox${pick}[data-key=\"${key}\"]`); if (b.checked) b.click(); }",
                  [panel, name, pick])
    if apply:
        apply_columns(page, panel)


def wait_table_ready(page, panel):
    """The table is drawn, no column of it is still being read or computed, and its rows are not held."""
    box = f"#table-container-{panel}"
    page.wait_for_selector(f"{box} .dataTables_scrollBody", state="attached")
    _until(page, """(box) => { const t = $(box + ' .dataTables_scrollBody table');
        return t.length === 1 && $.fn.DataTable.isDataTable(t[0]) && !!t.DataTable().settings()[0]._bInitComplete
            && !document.querySelector(box + '.az-score-held')
            && [...document.querySelectorAll(box + ' .dataTables_scrollHead th[data-score-state]')].every(th => th.dataset.scoreState === 'ready'); }""", box, timeout=60)
