"""A press on Apply in the cells' dialog counts, also where the dialog is drawn anew between the button's down and its up.

The dialog is drawn anew when a count comes from the server and when a plot has ended (the estimate of the memory). WebKit makes
no click of a press whose text was put in anew in between, so the words of the buttons are written only where they change."""
import pytest

from annzarro.tests.browser.subset_menu_helpers import make_stores, open_dialog, open_view, row, tick_levels, wait_count, wait_preview
from annzarro.tests.e2e.dsb_servers import Session, start
from annzarro.tests.ui_helpers import wait_until_settled


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("apply_while_drawn")
    data = tmp / "data"
    data.mkdir()
    make_stores(data)
    base, proc = start(tmp, data)
    assert not base.endswith(":8798")
    yield base, str(data / "a.zarr"), str(data / "b.zarr")
    proc.terminate()
    proc.wait(20)


@pytest.mark.parametrize("between", ["nothing", "a plot has ended"])
def test_apply_counts_while_the_dialog_is_drawn_anew(server, between):
    s = Session(server[0], width=1400, height=900)
    page = s.page
    try:
        open_view(page, server[0], server[1], "600")
        wait_until_settled(page)
        open_dialog(page)
        page.click("#subset-add-condition")
        row(page).locator(".subset-col").select_option("donor")
        tick_levels(page, 0, on=["donor_1"])
        wait_preview(page, "pass the filter")
        page.hover("#subset-apply")
        page.mouse.down()
        if between != "nothing":
            page.evaluate("() => { document.dispatchEvent(new CustomEvent('annzarro:memory-changed')); }")
        page.mouse.up()
        page.wait_for_selector("#subset-apply", state="hidden", timeout=10000)
        wait_count(page, "100 of 600")
    finally:
        s.close()
