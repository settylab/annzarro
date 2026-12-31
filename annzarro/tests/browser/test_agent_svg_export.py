"""What the app exports as SVG is what the server accepts from an agent's drawing (server/agent/svg_check.py, M2 contract 3h L13).

The server holds an uploaded SVG to a list of elements, attributes and style properties. These tests take the real export of every plot
kind, flat and in 3D, through that list: a Plotly or export change that writes something new fails here, not in a user's drawing.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import re

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.server.agent import render_images, svg_check  # noqa: E402
from annzarro.tests.browser.test_export_on_screen import CASES, IDS  # noqa: E402
from annzarro.tests.browser.test_plot_options import B, server  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_render_drift import browser, served  # noqa: E402,F401  (fixtures)


DEFAULT_FONT = '"Open Sans", verdana, arial, sans-serif'


def _seen(svg):
    """What an SVG is made of, for the failure message: element/attribute names and style properties."""
    names = sorted(set(re.findall(r"<([A-Za-z:]+)", svg)))
    attributes = sorted(set(re.findall(r"\s([A-Za-z_][\w:.-]*)=\"", svg)))
    properties = sorted(set(re.findall(r"(?:style=\"|;)\s*([a-z-]+):", svg)))
    return f"elements={names}\nattributes={attributes}\nstyle properties={properties}"


@pytest.mark.parametrize("case", CASES, ids=IDS)
@pytest.mark.parametrize("transparent", [False, True], ids=["opaque", "transparent"])
def test_the_real_svg_export_is_accepted(browser, request, case, transparent):
    context = browser.new_context(viewport={"width": 1500, "height": 1000})
    page = context.new_page()
    try:
        case.open(page, request, fontFamily=DEFAULT_FONT, styleDefault=True, fontModel=2)      # the app's own font, so its rule is in the file
        case.drawn(page)
        ids = [case.pid] + ([B] if case.kind == "cell-plot" else [])      # the second Cell Plot is coloured by a number: a colour bar
        made = [page.evaluate("([id, t]) => window.annzarroHeadless.exportPanel(id, { formats: ['svg'], transparent: t })", [i, transparent])
                for i in ids]
    finally:
        context.close()
    for svg in (one["svg"] for one in made):
        assert svg_check.root_attributes(svg.encode()) is not None, _seen(svg)
        drawn = re.sub(r"<metadata.*?</metadata>", "", svg, flags=re.S)      # the recipe names fonts too
        assert "@font-face" in drawn or "Open Sans" not in drawn, "the export embeds its font: the one style sheet the server allows"
        kind = render_images.sniff(svg.encode())
        assert kind is not None and kind[0] == "svg" and kind[1] and kind[2]
    assert "@font-face" in made[0]["svg"], "the first plot is drawn in the app's own font: the rule really goes through the check"
