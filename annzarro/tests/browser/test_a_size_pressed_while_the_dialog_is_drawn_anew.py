"""A press on a size in the cells' dialog counts, also where a plot that ended draws the dialog anew between the button's down and its up; one on the box "All" also where the count comes between."""
import pytest

from annzarro.tests.browser.subset_menu_helpers import open_dialog, open_view, row, tick_levels, wait_preview
from annzarro.tests.browser.test_apply_while_the_dialog_is_drawn_anew import server  # noqa: F401
from annzarro.tests.browser.waits import _wait
from annzarro.tests.e2e.dsb_servers import Session
from annzarro.tests.ui_helpers import wait_until_settled

SIZE = "#subset-presets button.subset-preset"
CHOSEN = "(s) => { const e = document.querySelector(s); return e.type === 'checkbox' ? e.checked : e.getAttribute('aria-pressed') === 'true'; }"


@pytest.mark.parametrize("between", ["nothing", "a plot has ended"])
@pytest.mark.parametrize("where", ["#subset-n-all", "#subset-preset-all .sp-n", "#subset-preset-all .sp-parts", SIZE])
def test_a_size_counts_while_the_dialog_is_drawn_anew(server, where, between):  # noqa: F811
    s = Session(server[0], width=1400, height=900)
    page = s.page
    try:
        open_view(page, server[0], server[1], "600")
        wait_until_settled(page)
        open_dialog(page)
        _wait(page, lambda: page.locator(SIZE).count() > 0, "the sizes are there")
        chosen, other = (SIZE, "#subset-n-all") if where == SIZE else ("#subset-n-all", SIZE)
        page.click(other)                                                   # another size is chosen before
        _wait(page, lambda: page.evaluate(CHOSEN, other) and not page.evaluate(CHOSEN, chosen), "the other size is chosen")
        page.locator(where).first.hover()
        page.mouse.down()
        if between != "nothing":
            page.evaluate("() => { document.dispatchEvent(new CustomEvent('annzarro:memory-changed')); }")
        page.mouse.up()
        _wait(page, lambda: page.evaluate(CHOSEN, chosen), "the size pressed is chosen", timeout=10)
    finally:
        s.close()


def test_all_counts_while_the_count_comes(server):  # noqa: F811
    """The count of a filter changes the words of every size: the sizes are made anew, and "All" stays."""
    s = Session(server[0], width=1400, height=900)
    page, held, hold = s.page, [], [False]
    try:
        page.route("**/api/v1/data/subset?*", lambda route: held.append(route) if hold[0] else route.continue_())
        open_view(page, server[0], server[1], "600")
        wait_until_settled(page)
        open_dialog(page)
        page.click(SIZE)
        wait_preview(page, "cells will be shown")
        before = page.inner_text("#subset-presets")
        hold[0] = True
        page.click("#subset-add-condition")
        row(page).locator(".subset-col").select_option("donor")
        tick_levels(page, 0, on=["donor_1"])
        _wait(page, lambda: len(held) > 0, "the count is on its way")
        assert not page.evaluate(CHOSEN, "#subset-n-all")
        page.locator("#subset-n-all").hover()
        page.mouse.down()
        hold[0] = False
        for route in held:
            route.continue_()
        _wait(page, lambda: page.inner_text("#subset-presets") != before, "the count came: the sizes say other words")
        page.mouse.up()
        _wait(page, lambda: page.evaluate(CHOSEN, "#subset-n-all"), "All is chosen", timeout=10)
    finally:
        s.close()
