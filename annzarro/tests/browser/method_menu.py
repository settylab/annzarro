"""The method menu as the tests operate it (H2, aggregation-hover-082.md 3.4): the five controls that were native selects are
`ui/method-menu.js` buttons that keep their class names and say the chosen id in `data-value`.

    pick_method(page.locator(".cgene-scale"), "var")     # open the menu, choose, wait for it to close
    method_value(page.locator(".cgene-scale"))           # the chosen id
    method_entries(page.locator(".cgene-scale"))         # [{v, text, off, title, on}], the menu closed again
"""
MENU = "[data-popover='aggregation']"


def pick_method(button, value):
    """Choose `value` in the menu of `button` (a Locator): the menu closes on the choice."""
    page = button.page
    button.click()
    page.locator(MENU).wait_for(state="visible")
    page.click(f"{MENU} [data-agg='{value}']")
    page.locator(MENU).wait_for(state="hidden")


def method_value(button):
    """The id the button shows as chosen."""
    return button.get_attribute("data-value")


def method_entries(button):
    """Every entry of the menu, in order, as the old `<option>` list was read; the menu is closed again."""
    page = button.page
    button.click()
    page.locator(MENU).wait_for(state="visible")
    rows = page.evaluate("""() => [...document.querySelectorAll("[data-popover='aggregation'] [data-agg]")].map(r => ({
        v: r.dataset.agg, off: r.disabled, title: r.title, on: r.getAttribute('aria-checked') === 'true',
        text: r.querySelector('.axis-agg-name').textContent }))""")
    page.keyboard.press("Escape")
    page.locator(MENU).wait_for(state="hidden")
    return rows
