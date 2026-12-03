"""The growth question keeps its buttons inside the notice, however long the dataset's name (keep-growth-guard S4, layout), in a real browser.

The question of a switch names the dataset it would leave (`Stay on <name>`). With a long path, the button used to spill over the page and
"Load all N cells" floated outside the notice. Now the name is its file name cut in the middle (the full path is the button's tooltip), the buttons wrap
inside the notice, and the notice keeps its width. Checked at two window widths, in the light and the dark theme.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_growth_guard_switch import ASK, _question
from annzarro.tests.browser.test_subset_filter_carry import COUNT, PLOT, _link, _store
from annzarro.tests.e2e.dsb_servers import Session, _require, start
from annzarro.tests.ui_helpers import start_open_dataset

LONG = "bm_aging_liver_hepatocyte_atlas_batch3_reprocessed_with_harmony_integration_and_doublet_removal_final_v7_approved_for_sharing.zarr"
NESTED = "projects/liver/2026-10_batch3"


@pytest.fixture(scope="module")
def stores(tmp_path_factory):
    _require()
    tmp = tmp_path_factory.mktemp("growth_guard_layout")
    data = tmp / "data"
    (data / NESTED).mkdir(parents=True)
    _store(data / NESTED / LONG, 600, None)
    _store(data / "big.zarr", 2000, None)
    cfg = tmp / "guard.yaml"
    cfg.write_text("ui:\n  defaults:\n    subset_threshold: 500\n    subset_size: 200\n    large_plot_points: 1500\n")
    base, proc = start(tmp, data, extra=("--config", str(cfg)))
    yield base, str(data / NESTED / LONG), str(data / "big.zarr")
    proc.terminate()
    proc.wait(20)


GEOMETRY = """() => {
    const n = document.querySelector('.notification-ask');
    const box = n.getBoundingClientRect();
    const inside = (r) => r.left >= box.left - 0.5 && r.right <= box.right + 0.5 && r.top >= box.top - 0.5 && r.bottom <= box.bottom + 0.5;
    const doc = document.documentElement;
    return {
        notice: [box.left, box.top, box.right, box.bottom],
        width: box.width,
        buttons: [...n.querySelectorAll('.notification-actions button')].map(b => {
            const r = b.getBoundingClientRect();
            return { text: b.textContent.trim(), title: b.title, inside: inside(r), box: [r.left, r.top, r.right, r.bottom],
                     clipped: b.scrollWidth > b.clientWidth + 1 };
        }),
        noticeOverflow: n.scrollWidth - n.clientWidth,
        pageOverflow: doc.scrollWidth - doc.clientWidth,
        viewportRight: doc.clientWidth
    };
}"""


@pytest.mark.parametrize("width,scheme", [(1200, "light"), (1200, "dark"), (1500, "light"), (1500, "dark")],
                         ids=["1200-light", "1200-dark", "1500-light", "1500-dark"])
def test_a_long_dataset_name_stays_inside_the_question(stores, width, scheme):
    base, long, big = stores
    s = Session(base, width=width, height=900, scheme=scheme)
    page = s.page
    try:
        page.goto(_link(base, long))
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        page.wait_for_function("() => document.getElementById('cell-count').textContent === '200 of 600'", timeout=60_000)
        # every cell: the dialog asks, the user takes them all, and the next switch has 600 cells to compare with
        page.click("#subset-button")
        page.wait_for_selector("#subset-apply", state="visible", timeout=10_000)
        page.check("#subset-n-all")
        page.wait_for_selector("#subset-load-all:visible", timeout=30_000)
        page.click("#subset-load-all")
        page.wait_for_function("() => document.getElementById('cell-count').textContent === '600'", timeout=60_000)
        start_open_dataset(page, big)
        q = _question(page)
        assert q["title"] == "Load 2,000 cells?", q
        g = page.evaluate(GEOMETRY)
        assert [b["text"] for b in g["buttons"]][:2] == ["Load all 2,000 cells", "Load 1,000 cells"], g
        for b in g["buttons"]:
            assert b["inside"], f"a button lies outside the notice: {b} in {g['notice']}"
            assert not b["clipped"], f"a button's text is cut: {b}"
        stay = g["buttons"][-1]
        assert stay["text"].startswith("Stay on ") and "…" in stay["text"] and LONG not in stay["text"], stay
        assert stay["text"].endswith(LONG[-16:]), "the end of the file name still shows"
        assert stay["title"] == long or stay["title"].endswith(LONG), f"the full path is the tooltip: {stay['title']!r}"
        assert g["noticeOverflow"] <= 0 and g["pageOverflow"] <= 0, g
        assert g["notice"][2] <= g["viewportRight"] and g["width"] <= 420, g
        assert page.locator(ASK).count() == 1 and page.evaluate(COUNT) == "600"
        assert s.errors == [], s.errors
    finally:
        s.close()
