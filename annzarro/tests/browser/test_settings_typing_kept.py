"""A number typed on the Settings page while the answer to another change is on its way (the desktop page, whose rows are
those of the admin page): it stays, is saved whole and once, and a refusal is said. In Chromium and in WebKit."""
import json
import time

import pytest

from annzarro.tests.browser.test_desktop_settings_page import HEADER, _open, _row, owner, playwright  # noqa: F401
from annzarro.tests.browser.waits import expect_stays

A, B, ORDERED = "limits.matrix_values", "limits.bars_3d_max", "limits.refuse_s"
ROUTE = "**/api/v1/admin/policy"


@pytest.fixture(params=["chromium", "webkit"])
def advanced(request, owner):  # noqa: F811
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()
        context = browser.new_context(extra_http_headers={HEADER: owner.token, "X-AnnZarro-Settings": "second-" + owner.token}, viewport={"width": 1400, "height": 1000})
        page, sent = context.new_page(), []
        page.on("request", lambda r: sent.append(json.loads(r.post_data)) if r.method == "PUT" else None)
        _open(page, owner, "advanced", f'.policy-row[data-key="{A}"]')
        yield page, sent
        page.unroute_all(behavior="ignoreErrors")
        if owner.stored():
            context.request.put(owner.url + "/api/v1/admin/policy", data=json.dumps(dict.fromkeys(owner.stored())),
                                headers={"Content-Type": "application/json", "Origin": owner.url})
        browser.close()


def _type(page, name, text):
    box = _row(page, name).locator("input[type=number]")
    box.click(click_count=3)
    page.keyboard.type(text)
    return box


def press_slowly(page, button):
    """The mouse goes down on `button`, stays down while a waiting drawing would come, and goes up."""
    button.scroll_into_view_if_needed()
    box, node = button.bounding_box(), button.element_handle()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    expect_stays(lambda: node.evaluate("e => e.isConnected"), "the pressed button must not be taken away", page=page)
    page.mouse.up()


def _changed(page, name):
    _row(page, name).locator(".badge", has_text="changed").wait_for()


def test_a_number_typed_while_another_is_answered_is_saved_whole(advanced, owner):  # noqa: F811
    page, sent = advanced
    held = []
    page.route(ROUTE, lambda r: held.append(r) if r.request.method == "GET" and not held else r.continue_())
    _type(page, A, "1000")
    page.keyboard.press("Tab")
    until = time.monotonic() + 15
    while not held:
        assert time.monotonic() < until, "the page was not read again"
        page.evaluate("() => new Promise(requestAnimationFrame)")       # events arrive while Playwright waits
    box = _type(page, B, "5")
    held[0].continue_()
    expect_stays(lambda: box.evaluate("e => e === document.activeElement && e.value === '5'"), "the answer must not touch the field", page=page)
    page.keyboard.type("00")
    page.keyboard.press("Enter")
    _changed(page, B)
    _changed(page, A)
    assert box.input_value() == "500" and sent == [{A: 1000}, {B: 500}] and owner.stored() == {A: 1000, B: 500}


def test_the_steps_of_an_arrow_key_are_one_change(advanced, owner):  # noqa: F811
    page, sent = advanced
    box = _type(page, B, "500")
    for _ in range(10):
        page.keyboard.press("ArrowDown")
    assert box.input_value() == "490" and sent == []
    page.keyboard.press("Enter")
    _changed(page, B)
    assert sent == [{B: 490}] and owner.stored() == {B: 490}


def test_a_half_typed_number_is_not_sent_when_its_pane_is_taken_away(advanced):
    page, sent = advanced
    _type(page, B, "5")
    page.evaluate("() => { window.location.hash = 'plots'; }")
    page.wait_for_selector('.policy-row[data-key="ui.defaults.point_size"]')
    expect_stays(lambda: sent == [], "nothing may be sent", page=page)


def test_a_refusal_is_said_after_its_pane_is_left(advanced, owner):  # noqa: F811
    page, _ = advanced
    _type(page, ORDERED, "30")
    page.locator('a[href="#plots"]').first.click()
    page.locator("#admin-toasts").get_by_text("Refuse above (s) was not saved. ").first.wait_for()
    assert owner.stored() == {}

def test_a_number_the_page_refuses_is_said_after_its_row_is_drawn_anew(advanced, owner):  # noqa: F811
    page, sent = advanced
    held = []
    page.route(ROUTE, lambda r: held.append(r) if r.request.method == "GET" and not held else r.continue_())
    _type(page, A, "1000")
    with page.expect_request(lambda r: r.method == "GET" and r.url.endswith("/admin/policy")):
        page.keyboard.press("Tab")
    _type(page, B, "50000000000000")
    with page.expect_response(lambda r: r.request.method == "GET" and r.url.endswith("/admin/policy")):
        held[0].continue_()
    page.locator("h2").first.click()
    _changed(page, A)
    assert _row(page, B).locator("input[type=number]").input_value() == "40000" and sent == [{A: 1000}] and owner.stored() == {A: 1000}
    page.locator("#admin-toasts").get_by_text("was not saved. At most").wait_for()


def test_save_rules_pressed_right_after_typing_saves_the_rules(advanced, owner):  # noqa: F811
    page, _ = advanced
    rules, held = "ui.paste_focus.rules", []
    _open(page, owner, "features", f'.policy-row[data-key="{rules}"]')
    page.route(ROUTE, lambda r: held.append(r) if r.request.method == "GET" and not held else r.continue_())
    with page.expect_request(lambda r: r.method == "GET" and r.url.endswith("/admin/policy")):
        _row(page, "dataset.refresh").locator("input[role=switch]").uncheck()
    pattern = _row(page, rules).locator(".paste-rule-pattern").first
    pattern.fill("^(?<cell>typed)$")
    held[0].continue_()
    expect_stays(lambda: pattern.input_value() == "^(?<cell>typed)$", "the answer must not touch the field", page=page)
    press_slowly(page, _row(page, rules).locator("button", has_text="Save rules"))
    _changed(page, rules)
    _changed(page, "dataset.refresh")
    assert [r["pattern"] for r in owner.stored()[rules]] == ["^(?<cell>typed)$"]


def test_a_rule_left_with_tab_stays_until_it_is_saved(advanced, owner):  # noqa: F811
    page, _ = advanced
    rules, held = "ui.paste_focus.rules", []
    _open(page, owner, "features", f'.policy-row[data-key="{rules}"]')
    page.route(ROUTE, lambda r: held.append(r) if r.request.method == "GET" and not held else r.continue_())
    with page.expect_request(lambda r: r.method == "GET" and r.url.endswith("/admin/policy")):
        _row(page, "dataset.refresh").locator("input[role=switch]").uncheck()
    pattern = _row(page, rules).locator(".paste-rule-pattern").first
    pattern.fill("^(?<cell>typed)$")
    held[0].continue_()
    expect_stays(lambda: pattern.input_value() == "^(?<cell>typed)$", "the answer must not touch the field", page=page)
    page.keyboard.press("Tab")
    _changed(page, "dataset.refresh")
    assert pattern.input_value() == "^(?<cell>typed)$"
    assert _row(page, rules).evaluate("row => row.contains(document.activeElement)"), "Tab went on inside the row"
    _row(page, rules).locator("button", has_text="Save rules").click()
    _changed(page, rules)
    assert [r["pattern"] for r in owner.stored()[rules]] == ["^(?<cell>typed)$"]
    assert _row(page, rules).locator("button", has_text="Save rules").is_disabled(), "the saved row is drawn anew"


def test_a_kept_rule_put_back_shows_the_one_saved_elsewhere(advanced, owner):  # noqa: F811
    page, _ = advanced
    rules, elsewhere = "ui.paste_focus.rules", "^(?<gene>elsewhere)$"
    _open(page, owner, "features", f'.policy-row[data-key="{rules}"]')
    pattern = _row(page, rules).locator(".paste-rule-pattern").first
    before = pattern.input_value()
    pattern.fill(before + "x")
    assert page.context.request.put(owner.url + "/api/v1/admin/policy", data=json.dumps({rules: [{"pattern": elsewhere, "dataset_match": "prefix", "enabled": True}]}),
                                    headers={"Content-Type": "application/json", "Origin": owner.url}).status == 200
    _row(page, "dataset.refresh").locator("input[role=switch]").uncheck()
    _changed(page, "dataset.refresh")
    assert pattern.input_value() == before + "x", "the row that is not saved stays"
    pattern.fill(before)
    page.keyboard.press("Tab")
    _changed(page, rules)
    assert pattern.input_value() == elsewhere and [r["pattern"] for r in owner.stored()[rules]] == [elsewhere]
