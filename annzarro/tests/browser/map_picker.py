"""Choosing a color map through the map menu (static/js/ui/map-picker.js).

The map menu replaced the visible <select id="color-scale-<id>">; that select stays in the DOM, hidden, as the
menu's value holder. A test that only READS the value or the options may keep reading it. A test that CHOOSES a map
does it as a user does, through the button and the list: `pick_map(page, panel_id, name)`.
"""


def button(panel_id):
    """The menu's button, which shows the map as drawn."""
    return f"#color-scale-button-{panel_id}"


def listbox(panel_id):
    """The open list of the Cell Plot's and Gene Plot's control strip (popover mode)."""
    return f'.az-popover[data-popover="color-map-{panel_id}"] [role=listbox]'


def pick_map(page, panel_id, name):
    """Open the map menu of a Cell Plot or Gene Plot and click `name`; returns once the list is closed."""
    page.click(button(panel_id))
    page.click(f'{listbox(panel_id)} [role=option][data-map="{name}"]')
    page.wait_for_selector(listbox(panel_id), state="detached")


def pick_palette(page, panel_id, value):
    """Open the palette menu of a Cell Plot or Gene Plot and click the entry with this value; returns once the list is closed."""
    list_ = f'.az-popover[data-popover="palette-{panel_id}"] [role=listbox]'
    page.click(f"#category-palette-button-{panel_id}")
    page.click(f'{list_} [role=option][data-value="{value}"]')
    page.wait_for_selector(list_, state="detached")
