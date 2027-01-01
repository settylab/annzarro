"""A condition without a column (begun and not finished, or its column lost by a release before) holds no row, and the table's line says it, with a way to that condition alone."""
import csv
import time

import pytest

from annzarro.tests.browser.table_filter import open_filter
from annzarro.tests.browser.test_a_filter_that_cannot_be_read import IN_PLOT, KIND, OF_B, PASS, PL, PLACED, TA, _go, browser, page, served, until  # noqa: F401
from annzarro.tests.browser.test_condition_names import DATA
from annzarro.tests.browser.waits import _wait, expect_stays

LOST = {"type": "", "value": []}                        # as 0.9.12 wrote it
NULLS = {"condition": None, "data": None, "origData": None, **LOST}
SAYS = "One condition has no column: choose one, or remove it."
LINE = f'.tile[data-tile-id="{TA}"] .az-filter-line'
ALL = OF_B | True
SAVED = "(id) => (window.PanelManager.getPanel(id).getConfig().searchBuilderConfig?.criteria || []).map((c) => [c.data ?? null, c.condition ?? null, c.value ?? null])"


def _is(page, keep, said):  # noqa: F811
    """The table, the plot that takes its filter and the table's file have the cells of `keep`, and the line says the sentence, or does not."""
    until(page, f"([id, n]) => ({PASS})(id) === n", [TA, int(keep.sum())])
    until(page, f"([id, n]) => ({IN_PLOT})(id) === n", [PL, int((keep & PLACED).sum())])
    blank = page.locator(f"{LINE} .az-filter-line__blank")
    _wait(page, lambda: (blank.is_visible() and blank.inner_text() == SAYS) == said and blank.is_visible() == said, "the line says it" if said else "the line says it no more")
    with page.expect_download() as download:
        page.locator(f"#export-csv-{TA}").evaluate("(b) => b.click()")
    with open(download.value.path(), encoding="utf-8-sig", newline="") as handle:
        assert len(list(csv.reader(handle))) - 1 == keep.sum()


def _again(page, by="reload"):  # noqa: F811
    page.wait_for_function("() => /#view=/.test(location.hash)")
    if by == "saved set":
        name = f"no-column-{int(time.time() * 1000)}"
        page.click("#btn-save-session")
        page.fill("#session-name", name)
        page.click("#btn-confirm-session")
        page.wait_for_function("() => document.getElementById('session-modal').offsetParent === null")
        page.wait_for_selector(".modal-backdrop", state="detached")
        page.evaluate("(id) => { document.getElementById(`table-container-${id}`).dataset.before = 'yes'; }", TA)
        page.click("#btn-load-session")
        page.locator(f".session-card[data-session-name='{name}'] .session-load").first.click()
        page.wait_for_selector("[data-before]", state="detached")            # the table of before is gone
    elif by == "last session":
        page.evaluate("async () => { await window.sessionManager.saveToLocalStorage(); }")
        page.goto(page.url.split("#")[0].split("?")[0])
        page.locator("button", has_text="Restore last session").first.click()
    else:
        page.reload()
        page.wait_for_function("() => window.annzarro && window.annzarro.ready")


@pytest.mark.parametrize("beside", [False, True], ids=["alone", "beside another"])
@pytest.mark.parametrize("empty, by", [(LOST, "reload"), (LOST, "saved set"), (LOST, "last session"), (NULLS, "reload")], ids=["as saved", "saved set", "last session", "nulls"])
def test_it_is_said_and_the_way_out_takes_it_alone(page, served, empty, by, beside):  # noqa: F811
    keep = OF_B if beside else ALL
    _go(page, served, [empty] + ([KIND] if beside else []))
    _is(page, keep, True)
    _again(page, by)
    _is(page, keep, True)
    page.click(f"{LINE} .az-filter-line__blank")
    at = page.evaluate("() => [...document.querySelectorAll('.dtsb-criteria')].findIndex((c) => c.contains(document.activeElement))")
    assert at == 0, "the filter is open at the condition without a column"
    page.locator(".dtsb-criteria").nth(at).locator(".dtsb-delete").click()
    page.keyboard.press("Escape")
    _is(page, keep, False)
    assert page.evaluate(SAVED, TA) == ([["kind", "=", ["B"]]] if beside else [])


def test_one_begun_by_the_user_is_said_until_it_has_a_column(page, served):  # noqa: F811
    _go(page, served, [KIND])
    _is(page, OF_B, False)
    page.wait_for_function("() => /#view=/.test(location.hash)")
    address = page.evaluate("() => location.hash")
    box = open_filter(page, TA)
    top = page.evaluate("(id) => document.getElementById(`table-container-${id}`).getBoundingClientRect().top", TA)
    page.locator(f"{box} .dtsb-add").first.click()
    _wait(page, lambda: len(page.evaluate(SAVED, TA)) == 2, "the condition begun is saved")
    expect_stays(lambda: not page.locator(f"{LINE} .az-filter-line__blank").is_visible() and page.evaluate("(id) => document.getElementById(`table-container-${id}`).getBoundingClientRect().top", TA) == top,
                 "nothing is said, and nothing moves, while the user is at it", page=page)
    page.keyboard.press("Escape")
    _is(page, OF_B, True)
    _wait(page, lambda: page.evaluate("() => location.hash") != address, "the address holds it")
    _again(page)
    _is(page, OF_B, True)
    page.click(f"{LINE} .az-filter-line__blank")
    page.locator(".dtsb-criteria select.dtsb-data").nth(1).select_option(label="depth")
    page.locator(".dtsb-criteria select.dtsb-condition").nth(1).select_option(value=">")
    page.locator(".dtsb-criteria input.dtsb-value").first.fill("1")
    page.keyboard.press("Escape")
    _is(page, OF_B & (DATA.obs["depth"] > 1), False)
