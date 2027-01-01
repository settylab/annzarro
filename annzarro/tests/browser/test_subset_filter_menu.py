"""The filter half of the Cell subset dialog works as a form should (0.9.x patch, f-filter audit 2026-12-11).

One test per defect or behaviour, on a 600-cell store A (``cell_type`` of 40 levels with a comma in each name, ``donor`` of 6, numeric ``score``):

- Add condition, then Apply: the click was dead, the line stale (it still said "600 of 600 cells will be shown"); now Apply is off and the line says
  what is missing, in muted words;
- "between" with one bound typed read the empty one as 0 ("0 <= score <= 2000"); now it asks for the other bound;
- the operators offered fit the column (a number has no "is one of", a category has no ">");
- a column or operator change, and Add condition, keep the focus in the row; Enter applies only when Apply is plain and enabled;
- a balance over 40 groups names four and counts the rest, and the preview stays above the help;
- "All" switches the Sampling select off, and a number brings the column back;
- Reset and Clear filter.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser.subset_menu_helpers import (
    active, make_stores, open_dialog, open_view, preview, row, tick_levels, wait_count, wait_preview)
from annzarro.tests.e2e.dsb_servers import Session, start


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("subset_menu")
    data = tmp / "data"
    data.mkdir()
    make_stores(data)
    base, proc = start(tmp, data)
    assert not base.endswith(":8798")
    yield base, str(data / "a.zarr"), str(data / "b.zarr")
    proc.terminate()
    proc.wait(20)


@pytest.fixture
def page(server):
    s = Session(server[0], width=1400, height=900)
    try:
        open_view(s.page, server[0], server[1], "600")
        yield s.page
        wait_for_late_errors(s.page)
        assert not s.errors, s.errors
    finally:
        s.close()


def _apply(page):
    page.click("#subset-apply")
    page.wait_for_function("() => !document.querySelector('#subset-modal').classList.contains('show')")


def _add(page, col, op=None):
    page.click("#subset-add-condition")
    i = page.locator("#subset-conditions .subset-condition").count() - 1
    page.locator("#subset-conditions .subset-condition").nth(i).locator(".subset-col").select_option(col)
    if op:
        page.locator("#subset-conditions .subset-condition").nth(i).locator(".subset-op").select_option(op)
    return row(page, i)


def _state(page):
    return page.evaluate("() => document.getElementById('subset-preview').className")


def test_add_condition_then_apply_is_not_a_dead_click(page):
    open_dialog(page)
    page.click("#subset-add-condition")
    # the new row has nothing chosen: Apply is off and the line names what is missing, without a red alarm
    assert page.is_disabled("#subset-apply")
    assert "Choose at least one value for" in preview(page)
    assert "text-danger" not in _state(page)
    assert "will be shown" not in preview(page)
    # a click that gets through anyway (a fast one) is answered: the message stays, the focus goes to the row
    page.evaluate("() => { const b = document.getElementById('subset-apply'); b.disabled = false; b.click(); }")
    assert "Choose at least one value for" in preview(page)
    assert active(page)["row"] == 0


def test_between_with_one_bound_asks_for_the_other(page):
    open_dialog(page)
    r = _add(page, "score", "between")
    r.locator(".subset-lo").fill("100")
    assert page.is_disabled("#subset-apply")
    assert "between needs two numbers" in preview(page)
    assert "text-danger" not in _state(page)
    assert "<=" not in preview(page)
    r.locator(".subset-lo").fill("")
    r.locator(".subset-hi").fill("100")
    assert page.is_disabled("#subset-apply")
    assert "between needs two numbers" in preview(page)
    r.locator(".subset-lo").fill("90")
    wait_preview(page, "pass the filter")
    assert "11 pass the filter" in preview(page)
    assert not page.is_disabled("#subset-apply")


def test_the_operators_fit_the_column(page):
    open_dialog(page)
    ops = lambda r: r.locator(".subset-op option").evaluate_all("(o) => o.map(x => x.value)")      # noqa: E731
    r = _add(page, "score")
    assert "between" in ops(r) and ">" in ops(r) and "in" not in ops(r) and "contains" not in ops(r)
    assert r.locator(".subset-op").input_value() == ">"       # the first fitting operator, not "is one of"
    r.locator(".subset-op").select_option("between")
    r.locator(".subset-lo").fill("5")
    # another column: the operator that does not fit goes, so do the values of the first column
    r.locator(".subset-col").select_option("donor")
    assert r.locator(".subset-op").input_value() == "in"
    assert "between" not in ops(r) and ">" not in ops(r) and "contains" in ops(r) and "empty" in ops(r)
    assert r.locator(".subset-value").count() == 0 and r.locator(".subset-summary").inner_text().startswith("Choose levels")
    tick_levels(page, 0, on=["donor_1", "donor_2"])
    # the values stay across operators of the same kind
    r.locator(".subset-op").select_option("not_in")
    assert r.locator(".subset-summary").inner_text() == "2 of 6 levels: donor_1, donor_2"
    r.locator(".subset-op").select_option("contains")
    assert r.locator(".subset-string").input_value() == ""


def test_focus_stays_in_the_row_and_enter_applies(page):
    open_dialog(page)
    page.click("#subset-add-condition")
    # the new row's column select has the focus
    assert active(page)["cls"].split()[-1] == "subset-col" and active(page)["row"] == 0
    page.locator(".subset-col").first.focus()
    page.locator(".subset-col").first.select_option("donor")      # a keyboard change fires the same event
    assert "subset-col" in active(page)["cls"] and active(page)["row"] == 0
    page.locator(".subset-op").first.focus()
    page.locator(".subset-op").first.select_option("contains")
    assert "subset-op" in active(page)["cls"]
    assert active(page)["row"] == 0
    # Enter with Apply off applies nothing
    page.locator(".subset-string").first.focus()
    page.keyboard.press("Enter")
    assert page.is_visible("#subset-apply") and page.is_disabled("#subset-apply")
    assert page.evaluate("() => document.getElementById('subset-modal').classList.contains('show')")
    # a complete condition: Enter applies it
    page.locator(".subset-string").first.fill("donor_1")
    wait_preview(page, "pass the filter")
    page.keyboard.press("Enter")
    wait_count(page, "100 of 600")
    assert not page.evaluate("() => document.getElementById('subset-modal').classList.contains('show')")


def test_a_balance_over_many_groups_stays_readable(page):
    open_dialog(page)
    page.fill("#subset-n", "200")
    page.select_option("#subset-balance", "cell_type")
    wait_preview(page, "Per group")
    text = preview(page)
    assert " and 36 more" in text
    assert text.count("/") < 12          # four groups and the count, not forty
    full = page.get_attribute("#subset-preview", "title")
    assert full.count("subtype") >= 40 and "more" not in full
    box = page.evaluate("() => document.getElementById('subset-preview').getBoundingClientRect().bottom")
    help_top = page.evaluate("() => document.querySelector('.subset-help').getBoundingClientRect().top")
    assert box <= help_top


def test_all_switches_the_balance_off_and_a_number_brings_it_back(page):
    open_dialog(page)
    page.fill("#subset-n", "200")
    page.select_option("#subset-balance", "donor")
    page.check("#subset-n-all")
    assert page.is_disabled("#subset-balance")
    assert page.input_value("#subset-balance") == ""
    assert "every cell is shown" in page.locator("#subset-balance option:checked").text_content()      # Firefox gives no inner text of a closed list
    wait_preview(page, "will be shown")
    assert "text-danger" not in _state(page)
    assert not page.is_disabled("#subset-apply")
    page.uncheck("#subset-n-all")
    assert not page.is_disabled("#subset-balance")
    assert page.input_value("#subset-balance") == "donor"
    assert page.locator("#subset-balance option").first.inner_text() == "Uniform"


def test_reset_and_clear_filter(page):
    open_dialog(page)
    assert page.is_hidden("#subset-reset-filter") and page.is_hidden("#subset-clear-filter")
    _add(page, "donor")
    tick_levels(page, 0, on=["donor_1"])
    wait_preview(page, "pass the filter")
    _apply(page)
    wait_count(page, "100 of 600")
    open_dialog(page)
    assert page.locator("#subset-conditions .subset-condition").count() == 1
    page.locator("#subset-conditions .subset-remove").first.click()
    assert page.locator("#subset-conditions .subset-condition").count() == 0
    page.click("#subset-reset-filter")             # the filter this dialog opened with is back
    assert page.locator("#subset-conditions .subset-condition").count() == 1
    assert row(page).locator(".subset-summary").inner_text() == "1 of 6 levels: donor_1"
    assert page.is_hidden("#subset-reset-filter")
    _add(page, "score", "between")
    assert page.is_visible("#subset-clear-filter")          # from two conditions on
    page.click("#subset-clear-filter")
    assert page.locator("#subset-conditions .subset-condition").count() == 0
    wait_preview(page, "will be shown")
    assert page.is_visible("#subset-reset-filter")
    _apply(page)
    wait_count(page, "600")


def test_a_carried_condition_keeps_its_own_operator(page):
    """A condition from a link, a table or the carry that holds an operator the column does not offer shows it, and is not rewritten."""
    got = page.evaluate("""async () => {
        const { createConditionEditor } = await import('/static/js/subset-conditions.js');
        const box = document.createElement('div');
        document.body.appendChild(box);
        const editor = createConditionEditor({ box, columns: () => [{ name: 'score', type: 'float64', nCategories: null }],
            onChange: () => {}, onEnter: () => {}, addButton: () => null });
        editor.set([{ col: 'score', op: 'in', values: ['1', '2'] }]);
        const ops = [...box.querySelectorAll('.subset-op option')].map(o => o.value);
        const chosen = box.querySelector('.subset-op').value;
        const kept = editor.get()[0];
        box.remove();
        return { ops, chosen, kept };
    }""")
    assert got["chosen"] == "in" and "in" in got["ops"] and ">" in got["ops"]
    assert got["kept"] == {"col": "score", "op": "in", "values": ["1", "2"]}


def test_numeric_levels_offer_the_number_operators(server):
    """A category column whose levels are all numbers (clusters 0 to 5) offers "is one of" and ">" both."""
    s = Session(server[0], width=1400, height=900)
    try:
        open_view(s.page, server[0], server[1], "600")
        open_dialog(s.page)
        s.page.click("#subset-add-condition")
        r = row(s.page)
        r.locator(".subset-col").select_option("cluster")
        s.page.wait_for_function("() => [...document.querySelectorAll('#subset-conditions .subset-op option')].some(o => o.value === '>')")
        ops = r.locator(".subset-op option").evaluate_all("(o) => o.map(x => x.value)")
        assert "in" in ops and ">" in ops and "between" in ops
        r.locator(".subset-op").select_option(">")
        r.locator(".subset-num").fill("3")
        wait_preview(s.page, "pass the filter")
        assert "200 pass the filter" in preview(s.page)         # clusters 4 and 5 of 6, 100 cells each
        # levels stored as text ("0".."5") do not: the server compares only categories stored as numbers
        r.locator(".subset-col").select_option("cluster_text")
        s.page.wait_for_selector("#subset-conditions .sub-level")
        assert ">" not in r.locator(".subset-op option").evaluate_all("(o) => o.map(x => x.value)")
        r.locator(".subset-col").select_option("donor")
        assert ">" not in r.locator(".subset-op option").evaluate_all("(o) => o.map(x => x.value)")
        assert not s.errors, s.errors
    finally:
        s.close()
