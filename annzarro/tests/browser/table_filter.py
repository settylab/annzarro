"""A table's Filter pop-over in a browser test: the search of every column and the condition builder are in it."""


def popover(tid):
    """The selector of table `tid`'s Filter pop-over, the prefix for the builder's controls while it is open."""
    return f'[data-popover="table-filter"][data-table="{tid}"]'


def open_filter(page, tid):
    """Open the pop-over of table `tid` (once; it stays open) and give its selector."""
    pop = popover(tid)
    if not page.locator(pop).count():
        if not page.locator(f'.tile[data-tile-id="{tid}"] .az-filter-btn').is_visible():
            page.click(f'.tile[data-tile-id="{tid}"] .tile-toggle-controls')      # the bar is one of the panel's controls
        page.click(f'.tile[data-tile-id="{tid}"] .az-filter-btn')
        page.wait_for_selector(pop, state="visible")
    return pop


def close_filter(page, tid):
    if page.locator(popover(tid)).count():
        page.click(f'.tile[data-tile-id="{tid}"] .az-filter-btn')


def search(page, tid, text):
    """Type `text` in the table's search and close the pop-over (Enter keeps the search)."""
    pop = open_filter(page, tid)
    page.fill(f"{pop} .az-filter-search input", text)
    page.press(f"{pop} .az-filter-search input", "Enter")
