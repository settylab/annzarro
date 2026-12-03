"""Transparent background on the Cell-Gene Plot's four modes, drawn by the real panel (design-next/transparent-export.md section 4):
Dots, Heatmap, Box and Violin export with clear corners and marks that stay opaque, and the SVG has no background rect.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_cell_gene_box_options import page, served  # noqa: F401  (the fixtures)
from annzarro.tests.browser.test_cell_gene_panel import GENES, P, S1, TP, _drawn, _open, _plot, _sig
from annzarro.tests.browser.test_export_transparent import ALPHA

EXPORT = """async ([sel, format, transparent]) => {
  const alpha = (%s);
  const X = await import('/static/js/utils/plot-export.js');
  const gd = document.querySelector(sel);
  const image = await X.exportImageData(gd, 'full', { format, width: 600, height: 400, scale: 1, transparent });
  if (format === 'svg') {
    const root = new DOMParser().parseFromString(String(image), 'image/svg+xml').documentElement;
    return { rects: [...root.querySelectorAll('rect')].filter((r) => r.parentNode === root || r.classList.contains('bg')).length };
  }
  return alpha(image);
}""" % ALPHA


@pytest.mark.parametrize("mode", ["dots", "heatmap", "box", "violin"])
def test_the_cell_gene_plot_exports_transparent_in_every_mode(page, served, mode):  # noqa: F811
    configs = {P: _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}], mode=mode), S1: _sig(S1, "Markers", GENES[0:4])}
    _open(page, served, configs, open_ids=(P, S1))
    _drawn(page)
    page.wait_for_function("(s) => { const p = document.querySelector(s + ' .cgene-plot'); return !!p && !!p._fullLayout && p.data && p.data.length > 0; }", arg=TP)
    sel = f"{TP} .cgene-plot"
    clear = page.evaluate(EXPORT, [sel, "png", True])
    assert clear["corners"] == [0, 0, 0, 0], clear["corners"]
    assert clear["opaque"] > 200, clear["opaque"]
    solid = page.evaluate(EXPORT, [sel, "png", False])
    assert solid["corners"] == [255, 255, 255, 255], solid["corners"]
    assert page.evaluate(EXPORT, [sel, "svg", True])["rects"] == 0
