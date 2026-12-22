"""Adding, removing and waiting for table columns, in one place: the helper every browser test uses to set a table up.

It drives the Columns surface of a table (amendment-adding.md): the sources as chips, ticks that are columns at once, a provider's
line. When the interface changes this module is the one edit; a test whose subject is the surface itself keeps its own clicks.

    add_column(page, panel, "tick", "condition")                        # a plain column: its row in the list of every source
    add_column(page, panel, "layer", "GENE0003", layer="logged")        # a gene (or cell) of a layer
    add_column(page, panel, "gene-score", sig_id, layer="X", method="mean")
    add_column(page, panel, "group-stat", entity_id, group=key, layer="logged", stat="mean")

`apply=False` leaves the surface open, so several columns go in as one burst (`apply_columns` closes it and waits for the table).
Extra keywords not named here are refused.
"""
import re

PROVIDERS = ("gene-score", "group-stat")
AGG = "[data-popover='aggregation']"
SURFACE = "[data-popover='columns']"
#: a task queued after everything already queued has run
NEXT_TASK = "() => new Promise((resolve) => setTimeout(resolve, 0))"


def _until(page, js, arg=None, timeout=30.0):
    page.wait_for_function(js, arg=arg, timeout=timeout * 1000)


def open_columns(page, panel, source=None):
    """Open table `panel`'s Columns surface (a no-op when it is open) and choose a source's chip."""
    if page.get_attribute(f"#columns-btn-{panel}", "aria-expanded") != "true":
        page.click(f"#columns-btn-{panel}")
    page.wait_for_selector(f"{SURFACE} .az-col-chip")          # the formula source has no name field
    if source:
        page.click(f"{SURFACE} .az-col-chip[data-source='{source}']")


def _row(page, name):
    """The list's row of the column `name`, after typing it in the field."""
    page.fill(f"{SURFACE} .az-sf-field", name)
    return page.locator(f"{SURFACE} [role=option]").filter(has=page.locator(".az-sf-text", has_text=re.compile(f"^{re.escape(name)}$"))).first


def pick_method(page, row, method):
    """Choose an aggregation in a provider line's aggregation button."""
    page.click(f"{row} .az-score-add-agg")
    page.locator(AGG).wait_for(state="visible")
    page.click(f"{AGG} [data-agg='{method}']")


def open_line(page, panel, provider, entity=None):
    """Open the surface on a provider's chip, choose an entity in its line, and return the line's selector."""
    line = f"{SURFACE} .az-col-line[data-provider='{provider}']"
    open_columns(page, panel, provider)
    page.wait_for_selector(line)
    if entity:
        page.select_option(f"{line} .az-col-entity", entity)
    return line


def listed(page, panel, source):
    """The list of a source's chip as [text, ticked] per row (the all rows of obsm aside)."""
    open_columns(page, panel, source)
    return page.eval_on_selector_all(f"{SURFACE} [role=option]:not(.az-tl-all)",
                                     "rows => rows.map(r => [r.querySelector('.az-sf-text').textContent, r.getAttribute('aria-selected') === 'true'])")


def add_column(page, panel, source, name, apply=True, **more):
    """Add the column `name` of `source` to table `panel`; close the surface and wait for the table unless `apply` is False."""
    if source == "tick":
        more.pop("tab", None), more.pop("type", None)
        open_columns(page, panel, "all")
        row = _row(page, name)
        if row.get_attribute("aria-selected") != "true":
            row.click()
    elif source == "layer":
        layer = more.pop("layer", "X")
        open_columns(page, panel, "layer")
        page.select_option(f"{SURFACE} .az-col-matrix", layer)
        row = _row(page, name)
        if row.get_attribute("aria-selected") != "true":
            row.click()
    elif source in PROVIDERS:
        line = f"{SURFACE} .az-col-line[data-provider='{source}']"
        open_columns(page, panel, source)
        page.wait_for_selector(f"{line} .az-col-entity")
        page.select_option(f"{line} .az-col-entity", name)
        page.wait_for_selector(f"{line} .az-score-add-btn")
        group = more.pop("group", None)
        if source == "group-stat":
            _until(page, "(s) => [...document.querySelector(s).options].some(o => o.value)", f"{line} .az-score-add-group")
            _until(page, "(s) => [...document.querySelector(s).options].some(o => o.value === 'logged')", f"{line} .az-score-add-layer")
            if group is not None:
                page.select_option(f"{line} .az-score-add-group", group)
        page.select_option(f"{line} .az-score-add-layer", more.pop("layer", "X"))
        pick_method(page, line, more.pop("stat", "mean") if source == "group-stat" else more.pop("method", "zscore_mean"))
        page.click(f"{line} .az-score-add-btn")
    else:
        raise ValueError(f"unknown source {source!r}")
    if more:
        raise TypeError(f"add_column does not take {sorted(more)} for {source!r}")
    if apply:
        apply_columns(page, panel)


def apply_columns(page, panel):
    """Close table `panel`'s Columns surface and wait until the table is the one its columns describe."""
    if page.get_attribute(f"#columns-btn-{panel}", "aria-expanded") == "true":
        page.click(f"{SURFACE} .az-popover-close")
    page.wait_for_selector(f"#table-container-{panel}:not([data-az-pending])", state="attached")


def remove_column(page, panel, name, **more):
    """Untick a column's row (`type=`, `tab=` as for add_column), unless `apply=False` leaves the surface open."""
    apply, _, _ = more.pop("apply", True), more.pop("tab", None), more.pop("type", None)
    if more:
        raise TypeError(f"remove_column does not take {sorted(more)}")
    open_columns(page, panel, "all")
    row = _row(page, name)
    if row.get_attribute("aria-selected") == "true":
        row.click()
    if apply:
        apply_columns(page, panel)


def wait_table_ready(page, panel):
    """The table is drawn, no column of it is still being read or computed, and its rows are not held."""
    box = f"#table-container-{panel}"
    page.wait_for_selector(f"{box} .dataTables_scrollBody", state="attached")
    _until(page, """(box) => { const t = $(box + ' .dataTables_scrollBody table');
        return t.length === 1 && $.fn.DataTable.isDataTable(t[0]) && !!t.DataTable().settings()[0]._bInitComplete
            && !document.querySelector(box + '.az-score-held') && !document.querySelector(box + '[data-az-pending]')
            && [...document.querySelectorAll(box + ' .dataTables_scrollHead th[data-score-state]')].every(th => th.dataset.scoreState === 'ready'); }""", box, timeout=60)
