"""The Add set and Add factor menus open in front of the panel and in full, in a short panel and near the window bottom.

The menu is the one component ui/add-menu.js; its last entry must be visible and hit-testable (elementFromPoint finds it).
Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: F401,E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_cell_count_panel import (  # noqa: E402,F401  (fixtures: served, page)
    CC, S, served, page, _count, _open,
)

HIT = """(s) => { const items = [...document.querySelectorAll('.cgrp-add-menu .cgrp-add-item')];
    if (!items.length) return { items: 0 };
    return { items: items.length, hits: items.map((b) => { const r = b.getBoundingClientRect();
        const at = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        return { visible: r.top >= 0 && r.bottom <= innerHeight, hit: !!at && (at === b || b.contains(at)) }; }) }; }"""


@pytest.mark.parametrize("height", [1100, 600, 420])
def test_the_add_set_menu_is_in_front_and_whole(page, served, height):
    page.set_viewport_size({"width": 1500, "height": height})
    _open(page, served, {CC: _count(mode="venn")})
    until(page, "(s) => document.querySelector(s + ' .ccnt-sets') && !document.querySelector(s + ' .ccnt-sets').hidden", S)
    page.click(f"{S} .ccnt-sets__add")
    page.wait_for_selector(".cgrp-add-menu .cgrp-add-item")
    got = page.evaluate(HIT, S)
    assert got["items"] == 6
    for i, h in enumerate(got["hits"]):
        assert h["visible"] and h["hit"], f"entry {i} at viewport height {height}: {got['hits']}"


