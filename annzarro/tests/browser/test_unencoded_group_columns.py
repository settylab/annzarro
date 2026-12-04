"""A share link whose view colours plots by columns of an unencoded obs group (the live 0.8.2 report: obs/module_score_B holding
Plasma_marker, "failed to read -- Unsupported AnnData encoding 'None'") on an .h5ad.

Plot A is coloured by ``Nucleus/Cell area ratio`` (a child of a group of 1-D arrays, as visiumHD writes it; the name has a space
and a slash): it draws like any numeric column.
Plot B is coloured by ``short`` (a group whose child has the wrong length): its panel says why, in the panel, and the page,
plot A and the table stay usable.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import h5py
import numpy as np
import pytest

from annzarro.tests.browser.loading_helpers import FIXTURE, start_server
from annzarro.tests.core.h5ad_twin import h5ad_twin

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory)
    path = h5ad_twin(FIXTURE, data / "nested.h5ad")
    with h5py.File(path, "a") as f:
        n = f["obs"]["_index"].shape[0]
        g = f["obs"].create_group("module_score_B")
        g.create_dataset("Plasma_marker", data=np.linspace(0.0, 5.0, n))
        v = f["obs"].create_group("Nucleus")                       # the visiumHD layout, with a space in the child's name
        v.create_dataset("Cell area ratio", data=np.linspace(1.0, 2.0, n))
        s = f["obs"].create_group("short")
        s.create_dataset("x", data=np.zeros(3))
    yield root, path
    proc.terminate()
    proc.wait(10)


def _link(root, path):
    def plot(i, column):
        return {"id": i, "title": "Cell Plot " + i[-1], "x": {"type": "obsm", "key": "X_umap", "column": "0"},
                "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "z": None,
                "color": {"type": "obs", "key": column, "column": ""}}
    ids = ("cell-plot-A", "cell-plot-B")
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": i, "controlsVisible": True} for i in ids],
                               "controlState": {i: True for i in ids},
                               "panelConfigs": {"cell-plot-A": plot("cell-plot-A", "Nucleus/Cell area ratio"),
                                                "cell-plot-B": plot("cell-plot-B", "short")}}}
    payload = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(str(path), safe='/')}#view={payload}"


def test_a_nested_column_colours_a_plot_and_an_unreadable_one_says_why_in_its_panel(server):
    root, path = server
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_context(viewport={"width": 1400, "height": 900}).new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(_link(root, path))
            a = page.locator('.tile[data-tile-id="cell-plot-A"]')
            b = page.locator('.tile[data-tile-id="cell-plot-B"]')
            a.locator(".js-plotly-plot").wait_for(timeout=60000)
            b.wait_for(timeout=60000)
            reason = b.locator('li[data-reason="failed"]').first             # the panel's own account of the failed column
            reason.wait_for(state="attached", timeout=60000)
            text = reason.text_content()
            assert "obs.short: failed to read" in text and "has 3 values" in text, text
            # the picker offers the nested column by its path-like name, and the readable plot A shows no failure
            assert "module_score_B/Plasma_marker" in b.inner_text() and "Nucleus/Cell area ratio" in b.inner_text()
            assert "failed to read" not in a.inner_text() and "Unsupported" not in a.inner_text(), a.inner_text()
            assert not errors, errors
        finally:
            browser.close()
