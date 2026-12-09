"""The Load dialog's search bar stays whole above the list (design-091-panel-set-places.md section 10).

The bar is a fixed row; only the list below it scrolls. Scrolling the list by 10, 40 and 300 px leaves the bar's box where it
was and inside the dialog, what is under each corner and the centre of the box is the bar and never a card, the list starts
below the bar, the divider under the bar shows only while the list is scrolled, and the focus ring of the box fits inside the
row. In the light and the dark theme.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import pytest

from annzarro.tests.browser.test_load_places import _open, _page, _show_dialog, _start, browser, playwright  # noqa: F401  (the fixtures)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, store = _start(tmp_path_factory, server_sets=("alpha", "beta", "gamma", "delta"))
    yield root, store
    proc.terminate()
    proc.wait(10)


BAR = "#session-list-container .session-search-container"


def _open_dialog(page, root, store):
    """The Load dialog, opened with its fade and slide switched off, so that its position is its final one at once."""
    _open(page, root, store, dialog=False)
    page.add_style_tag(content=".modal, .modal * { transition: none !important; animation: none !important; }")
    _show_dialog(page)


def _geometry(page):
    return page.evaluate("""() => {
        const rect = (e) => { const r = e.getBoundingClientRect(); return {top: r.top, bottom: r.bottom, left: r.left, right: r.right}; };
        const bar = document.querySelector('%s'), box = bar.querySelector('.input-group'), list = document.getElementById('load-places');
        const b = rect(box);
        const points = [[b.left + 3, b.top + 3], [b.right - 3, b.top + 3], [b.left + 3, b.bottom - 3], [b.right - 3, b.bottom - 3],
                        [(b.left + b.right) / 2, (b.top + b.bottom) / 2]];
        return {bar: rect(bar), box: b, list: rect(list), dialog: rect(document.querySelector('#session-modal .modal-content')),
                scrolled: bar.classList.contains('is-scrolled'), divider: getComputedStyle(bar).borderBottomColor,
                scrollTop: list.scrollTop, scrollable: list.scrollHeight > list.clientHeight,
                under: points.map(([x, y]) => { const e = document.elementFromPoint(x, y);
                    return {inBar: !!(e && e.closest('%s')), card: !!(e && e.closest('.session-card'))}; })};
    }""" % (BAR, BAR))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_search_box_never_moves_and_cards_never_pass_over_or_under_it(server, browser, theme):
    root, store = server
    page = _page(browser)
    try:
        page.add_init_script(f"localStorage.setItem('annzarro_theme', '{theme}')")
        _open_dialog(page, root, store)
        page.evaluate("t => { document.documentElement.setAttribute('data-theme', t); document.documentElement.setAttribute('data-bs-theme', t); }", theme)
        before = _geometry(page)
        assert before["scrollable"], "the fixture needs a list taller than the dialog"
        assert not before["scrolled"] and before["divider"] in ("rgba(0, 0, 0, 0)", "transparent")
        assert before["list"]["top"] >= before["bar"]["bottom"] - 0.5
        for dy in (10, 40, 300):
            page.evaluate("dy => { document.getElementById('load-places').scrollTop = dy; }", dy)
            page.wait_for_function("() => document.querySelector('%s').classList.contains('is-scrolled')" % BAR)
            after = _geometry(page)
            assert after["scrollTop"] > 0 and after["scrolled"], (dy, after)
            assert after["box"] == before["box"] and after["bar"] == before["bar"], (dy, before["box"], after["box"])
            assert after["box"]["top"] >= after["dialog"]["top"] and after["box"]["bottom"] <= after["dialog"]["bottom"]
            assert all(p["inBar"] and not p["card"] for p in after["under"]), (dy, after["under"])
            assert after["list"]["top"] >= after["bar"]["bottom"] - 0.5
            assert after["divider"] not in ("rgba(0, 0, 0, 0)", "transparent"), (dy, after["divider"])
        page.evaluate("() => { document.getElementById('load-places').scrollTop = 0; }")
        page.wait_for_function("() => !document.querySelector('%s').classList.contains('is-scrolled')" % BAR)
    finally:
        page.ctx.close()


def test_the_focus_ring_of_the_box_fits_inside_the_row(server, browser):
    root, store = server
    page = _page(browser)
    try:
        _open_dialog(page, root, store)
        page.focus("#session-search")
        ring = page.evaluate("""() => { const bar = document.querySelector('%s'), box = bar.querySelector('.input-group');
            const b = box.getBoundingClientRect(), r = bar.getBoundingClientRect();
            return {shadow: getComputedStyle(box).boxShadow, above: b.top - r.top, below: r.bottom - b.bottom,
                    left: b.left - r.left, right: r.right - b.right}; }""" % BAR)
        assert "rgba(" in ring["shadow"] and "4px" in ring["shadow"], ring
        assert min(ring["above"], ring["below"], ring["left"], ring["right"]) >= 4, ring       # the 0.25rem ring is inside the row
    finally:
        page.ctx.close()
