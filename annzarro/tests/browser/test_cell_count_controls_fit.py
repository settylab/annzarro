"""No control of a Cell Count Plot lies over another, in a narrow or a wide window, a short or a tall one.

The controls are a column of at most 55 % of the panel. Where they need more, the box scrolls: its rows keep their height.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import pytest

from annzarro.tests.browser.test_cell_count_panel import CC, S, _count, _open, page, served  # noqa: F401 (the fixtures)

# pairs of visible controls and labels whose boxes share more than a pixel each way; an element inside another is no pair
OVER = """(s) => {
  const all = [...document.querySelectorAll(s + ' .ccnt-controls :is(select, button, a, label, input:not([type=radio]))')]
    .filter((e) => e.offsetParent && e.getBoundingClientRect().width > 0 && e.getBoundingClientRect().height > 0);
  const name = (e) => (e.textContent || e.getAttribute('aria-label') || e.tagName).trim().slice(0, 24);
  const out = [];
  all.forEach((a, i) => all.slice(i + 1).forEach((b) => {
    if (a.contains(b) || b.contains(a)) return;
    const p = a.getBoundingClientRect(), q = b.getBoundingClientRect();
    if (Math.min(p.right, q.right) - Math.max(p.left, q.left) > 1 && Math.min(p.bottom, q.bottom) - Math.max(p.top, q.top) > 1) out.push(name(a) + ' | ' + name(b));
  }));
  return { seen: all.length, out };
}"""

FILLED = """([s, x, split]) => { const set = [...document.querySelectorAll(s + ' .ccnt-controls select')].filter((e) => e.offsetParent).map((e) => e.value);
  return set.includes(x) && set.includes(split); }"""

CATEGORY = {"source": {"type": "obs", "key": "cell_type"}}
NUMBER = {"source": {"type": "obs", "key": "score"}}
SPLIT = {"source": {"type": "obs", "key": "condition"}}


@pytest.mark.parametrize("height", [600, 1100], ids=["short", "tall"])
@pytest.mark.parametrize("width", [390, 800])
@pytest.mark.parametrize("mode, x", [("bar", CATEGORY), ("histogram", NUMBER)], ids=["bar", "histogram"])
def test_no_control_lies_over_another(page, served, mode, x, width, height):
    page.set_viewport_size({"width": width, "height": height})
    _open(page, served, {CC: _count(mode=mode, x=x, split=SPLIT)})
    # the controls, not the plot: in a short narrow panel the plot has no room to be drawn
    page.wait_for_function(FILLED, arg=[S, x["source"]["key"], "condition"], timeout=60000)
    got = page.evaluate(OVER, S)
    assert got["seen"] >= 8 and not got["out"], got
