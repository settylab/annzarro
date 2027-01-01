"""`annzarro export` gives no image where the page's own Export refuses one: a plot that does not show its last change. A plot that is only behind is waited for.

By itself: a change whose load ends without its drawing. Asked at the hook the command calls (window.annzarroHeadless.exportPanel)."""
from annzarro.tests.browser.loading_helpers import hold
from annzarro.tests.browser.test_a_plot_beside_its_settings_is_not_saved import ASKED, FOCUS, _cancel, _choose
from annzarro.tests.browser.test_image_and_its_recipe import A, PLOT, Y, _open, page, server  # noqa: F401  (page, server: fixtures)
from annzarro.tests.browser.waits import _wait, expect_stays

EXPORT = "(id, waitMs = 10000) => window.annzarroHeadless.exportPanel(id, { formats: ['svg'], waitMs }).then((r) => ({ refused: r.refused || '', error: r.error || '', svg: r.svg || '' }))"


def test_a_plot_that_does_not_show_its_last_change_gives_no_image(page, server):  # noqa: F811
    _open(page, server, {A: PLOT})
    _cancel(page, lambda: _choose(page, "GENE005"))
    said = page.evaluate(ASKED, A)
    assert said, "the case: the page's own Export refuses"
    out = page.evaluate(EXPORT, A)
    assert not out["svg"] and said in out["refused"], {**out, "svg": len(out["svg"])}


def test_a_plot_a_moment_behind_is_waited_for(page, server):  # noqa: F811
    _open(page, server, {A: PLOT})
    release = hold(page, ("/data/layer",))
    _choose(page, "GENE005")
    page.evaluate(f"(id) => {{ window.__out = null; ({EXPORT})(id).then((r) => {{ window.__out = r; }}); }}", A)
    assert page.evaluate(ASKED, A), "the case: the plot still loads"
    try:
        expect_stays(lambda: page.evaluate("() => window.__out") is None, "no image while the plot still loads", page=page)
    finally:
        release()
    page.wait_for_function("() => window.__out", timeout=30000)
    out = page.evaluate("() => window.__out")
    assert not out["refused"] and not out["error"] and "GENE005" in out["svg"], {**out, "svg": len(out["svg"])}


def test_a_load_that_does_not_end_is_refused_and_the_plot_beside_it_is_given(page, server):  # noqa: F811
    B = "cell-plot-B"
    _open(page, server, {A: {**PLOT, "color": Y}, B: PLOT})
    release = hold(page, ("/data/layer",))
    page.evaluate(FOCUS, "GENE005")
    _wait(page, lambda: page.evaluate(ASKED, B), "the case: the second plot loads")
    try:
        beside, slow = (page.evaluate(f"(id) => ({EXPORT})(id, 1500)", i) for i in (A, B))
    finally:
        release()
    assert beside["svg"] and not beside["refused"], {**beside, "svg": len(beside["svg"])}
    assert not slow["svg"] and "does not show the present state yet" in slow["refused"], {**slow, "svg": len(slow["svg"])}
