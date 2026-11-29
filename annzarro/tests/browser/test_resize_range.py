"""C16: a plot settles on ONE x range at a size, whatever its resize history.

The fit a resize makes must be the fit a fresh draw makes (render drift, decision 39). The same Cell Plot at the same size
used to settle on two ranges about 10% apart: after a resize from a larger plot the axes kept the padding of the larger
markers (the automatic point size follows the plot area, and a refit with the axes already autoranged did nothing), after
one from a smaller plot they did not.
The sequence is the one found with the scale bar work (500, 1500, 400, 1200, 400, 1500); at each size the range the resize
settled on is compared with the range an explicit fit gives next. The wait is for the plot to settle (its x range
unchanged over 10 animation frames), never for a time.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_plot_options import A, GD, _cfgs, _open, page, server  # noqa: E402,F401

SIZED = "(id) => { const gd = (%s)(id); return Math.abs(gd._fullLayout.width - gd.clientWidth) < 1; }" % GD
SETTLE = """async (id) => { const gd = (%s)(id);
    const view = () => JSON.stringify([gd._fullLayout.xaxis.range, gd._fullLayout.yaxis.range, gd.__azRestyling || 0]);
    let last = view(), same = 0;
    while (same < 40) { await new Promise(r => requestAnimationFrame(r)); const now = view(); same = now === last ? same + 1 : 0; last = now; }
    return [gd._fullLayout.xaxis.range.slice(), gd._fullLayout.yaxis.range.slice()]; }""" % GD
# a fit that really fits again: relayout to autorange true is a no-op on an axis that is autoranged already
# a fit as the Autoscale button and a double click make it: a relayout to autorange, then the wait for the plot to settle
AUTORANGE_SETTLED = """async (id) => { const gd = (%s)(id);
    await Plotly.relayout(gd, {'xaxis.autorange': true, 'yaxis.autorange': true});
    const view = () => JSON.stringify([gd._fullLayout.xaxis.range, gd._fullLayout.yaxis.range, gd.__azRestyling || 0]);
    let last = view(), same = 0;
    while (same < 10) { await new Promise(r => requestAnimationFrame(r)); const now = view(); same = now === last ? same + 1 : 0; last = now; }
    return [gd._fullLayout.xaxis.range.slice(), gd._fullLayout.yaxis.range.slice()]; }""" % GD
FIT = """async (id) => { const gd = (%s)(id);
    await Plotly.relayout(gd, {'xaxis.autorange': false, 'yaxis.autorange': false});
    await Plotly.relayout(gd, {'xaxis.autorange': true, 'yaxis.autorange': true}); }""" % GD


@pytest.mark.parametrize("equal", [True, False], ids=["equal-aspect", "free-aspect"])
def test_a_size_settles_on_one_range_whatever_the_resize_history(page, server, equal):
    """The sequence of the scale bar work: resizes 500, 1500, 400, 1200, 400, 1500 with four fits at each size, the first right after the
    resize (a fit is a relayout to autorange, what the Autoscale button and a double click send)."""
    _open(page, server, _cfgs(extra_a={"equalAspect": equal}))
    page.set_viewport_size({"width": 1500, "height": 1000})
    page.wait_for_function(SIZED, arg=A)
    page.evaluate(AUTORANGE_SETTLED, A)
    seen = {}
    for width in (500, 1500, 400, 1200, 400, 1500, 500, 400):
        page.set_viewport_size({"width": width, "height": 1000})
        page.wait_for_function(SIZED, arg=A)
        # a fit right after the resize, as the Autoscale button and a double click make it
        seen.setdefault(width, []).extend(page.evaluate(AUTORANGE_SETTLED, A) for _ in range(4))
    for width, fits in seen.items():
        first = fits[0]
        for later in fits[1:]:
            for axis in (0, 1):
                span = abs(first[axis][1] - first[axis][0])
                assert all(abs(a - b) < 1e-6 * span for a, b in zip(later[axis], first[axis])), (width, "xy"[axis], fits)


@pytest.mark.parametrize("equal", [True, False], ids=["equal-aspect", "free-aspect"])
def test_the_range_a_resize_settles_on_is_the_range_a_fit_gives(page, server, equal):
    _open(page, server, _cfgs(extra_a={"equalAspect": equal}))
    for width in (1500, 400):
        page.set_viewport_size({"width": width, "height": 1000})
        page.wait_for_function(SIZED, arg=A)
        after_resize = page.evaluate(SETTLE, A)
    page.evaluate(FIT, A)
    after_fit = page.evaluate(SETTLE, A)
    for axis, (r, f) in enumerate(zip(after_resize, after_fit)):
        span = abs(f[1] - f[0])
        # Equal aspect: Plotly resolves its constraint once for the resize and once for a fit, and the two differ by about 0.1% of the
        # range; the bug was 10%
        assert all(abs(a - b) < 5e-3 * span for a, b in zip(r, f)), ("xy"[axis], "the resize settled on", r, "a fit gives", f)
