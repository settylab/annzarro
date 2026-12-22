"""A Cell Plot of an embedding or a colour column the dataset does not have says so once and offers the chooser that holds it."""
from annzarro.tests.browser.test_locked_missing_names import _link
from annzarro.tests.browser.test_subset_gene_panels import playwright, root  # noqa: F401  (root: the server fixture)

UM = [{"type": "obsm", "key": "X_umap", "column": c} for c in ("0", "1")]
NOPE = [{"type": "obsm", "key": "X_nope", "column": c} for c in ("0", "1")]


def test_a_missing_embedding_or_colour_column_offers_to_choose_another(root):  # noqa: F811
    cell_type = {"type": "obs", "key": "cell_type", "column": ""}
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        for config, details in (({"x": NOPE[0], "y": NOPE[1], "color": cell_type}, False),
                                ({"x": UM[0], "y": UM[1], "color": {"type": "obs", "key": "no_such", "column": ""}}, True)):
            page.goto("about:blank")
            page.goto(_link(root, {"cell-plot-M": config}))
            if details:
                page.locator(".tile .plot-status [data-ps-details], .tile .plot-status button:has-text('details')").first.click()
            page.locator("button:has-text('Choose another')").first.click()
            assert page.evaluate("document.activeElement.selectedOptions[0].text").endswith("(not in this dataset)")
            assert "Possible solutions" not in page.inner_text(".tile")
        browser.close()
