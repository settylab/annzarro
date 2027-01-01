"""Copy pressed again while a copy is still being made: the same image is copied once; for another one the page says that nothing was copied.

This comes about by itself where an image takes longer to make than the change after it takes to draw: a large plot, a high Scale.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more
engines (default chromium).
"""
import pytest

from annzarro.tests.browser import test_cell_count_panel as cc
from annzarro.tests.browser import test_plot_options as po
from annzarro.tests.browser.test_cell_count_panel import served  # noqa: F401  (a fixture)
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)
from annzarro.tests.browser.test_plot_options import server  # noqa: F401  (a fixture)
from annzarro.tests.browser.test_the_copy_button_keeps_its_words import HOLD, LET, OTHER, OWN, POP, _button, _made
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

SAID = "() => window.__said"
HEAR = "() => { window.__said = []; document.addEventListener('annzarro:notify', (e) => window.__said.push([e.detail.title, e.detail.message])); }"
NOT_COPIED = ["Not copied", "The copy before is still being made. Press Copy again when it is done."]
SIZES = "async () => { const out = []; for (const b of window.__clips) { const i = await createImageBitmap(b); out.push([i.width, i.height]); } return out; }"
SAME = "async () => { const [a, b] = await Promise.all(window.__clips.slice(-2).map(async (c) => new Uint8Array(await c.arrayBuffer()))); return a.length === b.length && a.every((x, i) => x === b[i]); }"
NOTICE = "(id) => (document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`).layout.annotations || []).some((one) => one.name === 'coverage-notice')"


def _open(page, server, **a):  # noqa: F811
    po._open(page, server, po._cfgs(extra_a={"exportWidth": 600, "exportHeight": 400, **a}))
    wait_until_settled(page)
    page.evaluate(HOLD)
    page.evaluate(HEAR)


def _key(page, pid):  # noqa: F811
    """Ctrl or Cmd and C, the pointer over the plot."""
    box = page.locator(f".tile[data-tile-id='{pid}'] .js-plotly-plot").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.keyboard.press("ControlOrMeta+c")


def _refused(page, n):  # noqa: F811
    _wait(page, lambda: NOT_COPIED in page.evaluate(SAID), "AT THE QUESTION: the page says that nothing was copied", 10)
    assert page.evaluate("() => window.__clips.length") == n, "and began no copy"


def _again(page, copy):  # noqa: F811
    """The copy before ends, is confirmed, and the next press gives the image of now."""
    n = page.evaluate("() => window.__clips.length")
    page.evaluate(LET)
    _wait(page, lambda: ["Plot copied", ""] in page.evaluate(SAID), "the copy before is confirmed", 10)
    copy()
    _made(page, n + 1)
    page.evaluate(LET)


@pytest.mark.parametrize("way", ["button", "key"])
def test_copy_after_a_change_does_not_give_the_image_of_before(page, server, way):  # noqa: F811
    _open(page, server)
    page.click(f"#aesthetics-menu-btn-{po.A}")
    _button(page, OWN).wait_for()
    po._menu(page, po.A, "text")
    if way == "button":
        def copy():
            page.locator(f"{POP} .az-pop-copy-btn").first.click()
    else:
        def copy():
            _key(page, po.A)
    copy()
    _made(page, 1)
    po._change(page, f"#font-size-{po.A}", 24)
    _wait(page, lambda: po._full(page, po.A, "font.size") == 24, "the case: the change is drawn", 30)
    wait_until_settled(page)
    copy()
    _refused(page, 1)
    _again(page, copy)
    assert not page.evaluate(SAME), "the image of now"


def test_the_other_copy_does_not_give_the_size_of_the_one_before(page, server):  # noqa: F811
    _open(page, server)
    page.click(f"#aesthetics-menu-btn-{po.A}")
    _button(page, OWN).click()
    _made(page, 1)
    _button(page, OTHER).click()
    _refused(page, 1)
    _again(page, lambda: _button(page, OTHER).click())
    assert page.evaluate(SIZES)[1] == [1200, 800], "Width and Height at Scale 2"


def test_a_width_typed_while_the_image_of_it_is_made_counts(page, server):  # noqa: F811
    """Width and Height draw nothing on the plot. Copy at the size on screen does not read them, so there they change nothing."""
    _open(page, server)
    page.click(f"#aesthetics-menu-btn-{po.A}")
    _button(page, OTHER).click()
    _made(page, 1)
    po._change(page, f"#plot-width-{po.A}", 500)
    _button(page, OTHER).click()
    _refused(page, 1)
    _again(page, lambda: _button(page, OTHER).click())
    assert page.evaluate(SIZES) == [[1200, 800], [1000, 800]]
    _wait(page, lambda: _button(page, OWN).count() == 1, "the button has its own words again", 10)
    page.evaluate("() => { window.__said.length = 0; }")
    _button(page, OWN).click()
    _made(page, 3)
    po._change(page, f"#plot-width-{po.A}", 600)
    _button(page, OWN).click()
    expect_stays(lambda: page.evaluate("() => window.__clips.length") == 3 and not page.evaluate(SAID), "one copy without a word", page=page, seconds=1.0)
    page.evaluate(LET)


@pytest.mark.parametrize("notice", [False, True], ids=["a plain plot", "a plot whose image carries a notice"])
def test_copy_pressed_twice_on_an_unchanged_plot_is_one_copy_without_a_word(page, server, notice):  # noqa: F811
    _open(page, server, **({"color": {"type": "obs", "key": "not_there", "column": ""}} if notice else {}))
    assert page.evaluate(NOTICE, po.A) == notice, "the case"
    page.click(f"#aesthetics-menu-btn-{po.A}")
    _button(page, OWN).dblclick()
    _made(page, 1)
    _button(page, OWN).click()
    expect_stays(lambda: page.evaluate("() => window.__clips.length") == 1, "AT THE QUESTION: no second image is made", page=page, seconds=1.5)
    page.evaluate(LET)
    _wait(page, lambda: page.evaluate(SAID) == [["Plot copied", ""]], "AT THE QUESTION: said once, and nothing else", 10)


def test_copy_after_the_plot_became_another_kind_does_not_give_the_one_before(page, served):  # noqa: F811
    """The plot is drawn anew from nothing on the same element."""
    cc._open(page, served, {cc.CC: cc._count(mode="bar", x=cc.CELL_TYPE, split=cc.CONDITION)})
    cc._drawn(page, "bar")
    wait_until_settled(page)
    page.evaluate(HOLD)
    page.evaluate(HEAR)
    _key(page, cc.CC)
    _made(page, 1)
    page.select_option(f"{cc.S} .ccnt-mode", "pie")
    cc._drawn(page, "pie")
    wait_until_settled(page)
    _key(page, cc.CC)
    _refused(page, 1)
    _again(page, lambda: _key(page, cc.CC))
    assert not page.evaluate(SAME), "the image of now"
