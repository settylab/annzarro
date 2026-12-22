"""A table's Filter pop-over in a browser test: the search of every column and the condition builder are in it.

A table is named by its panel id, or by a selector of its tile (.tile[data-tile-id="..."]).
"""
import re


def _tid(table):
    named = re.search(r"""data-tile-id=['"]([^'"]+)['"]""", table)
    return named.group(1) if named else table


def popover(table):
    """The selector of the table's Filter pop-over, the prefix for the builder's controls while it is open."""
    return f'[data-popover="table-filter"][data-table="{_tid(table)}"]'


def open_filter(page, table):
    """Open the table's pop-over (once; it stays open) and give its selector. The panel's controls are shown if they were
    not: the Filter button is one of them."""
    tid = _tid(table)
    pop = popover(tid)
    if not page.locator(pop).count():
        tile = f'.tile[data-tile-id="{tid}"]'
        page.wait_for_selector(f"{tile} .az-filter-btn", state="attached", timeout=60000)      # the table is built
        if not page.locator(f"{tile} .az-filter-btn").is_visible():
            page.click(f"{tile} .tile-toggle-controls")
        page.click(f"{tile} .az-filter-btn")
        page.wait_for_selector(pop, state="visible")
    return pop


def close_filter(page, table):
    if page.locator(popover(table)).count():
        page.click(f'.tile[data-tile-id="{_tid(table)}"] .az-filter-btn')


def search(page, table, text):
    """Type `text` in the table's search of every column and close the pop-over (Enter keeps the search). Controls that
    were hidden are hidden again."""
    tile = f'.tile[data-tile-id="{_tid(table)}"]'
    page.wait_for_selector(f"{tile} .az-filter-btn", state="attached", timeout=60000)
    hidden = not page.locator(popover(table)).count() and not page.locator(f"{tile} .az-filter-btn").is_visible()
    field = f"{open_filter(page, table)} .az-filter-search input"
    page.fill(field, text)
    page.press(field, "Enter")
    if hidden:
        page.click(f"{tile} .tile-toggle-controls")


def search_text(page, table):
    """What the table's search of every column holds."""
    text = page.input_value(f"{open_filter(page, table)} .az-filter-search input")
    close_filter(page, table)
    return text
