"""``annzarroHeadless.run``: the per-plot loop of a headless export, on the page (static/js/app/headless-run.js).

One call sizes, stages, settles, exports and closes each plot in turn; the window is resized through the caller's
`resize`, each finished plot goes to `progress`. The command's whole behaviour is tested through it in
tests/integration/test_export_*.py; here the page's own contract: the records, the hooks, the stop, an unusable set.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import io
import os

import pytest
from PIL import Image

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api  # noqa: E402,F401
else:
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_dark_theme import browser, server  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.test_headless_api import A, B, OPEN, STORE, _doc, page  # noqa: E402,F401
from annzarro.tests.browser.test_headless_api import SETTLED  # noqa: E402,F401

#: runs `options` with hooks that record what they are called with; the images the hook received are measured, not returned
RUN = """async ([doc, options, stopAfter]) => {
    const resized = [], handed = [];
    const hooks = {
        resize: async (w, h) => { resized.push([w, h]); },
        progress: async (record) => { handed.push({panel: record.panel, ok: record.ok, png: record.images && record.images.png ? record.images.png.length : 0}); return handed.length < stopAfter; },
    };
    const result = await window.annzarroHeadless.run(doc, options, hooks);
    return {result, resized, handed};
}"""


def test_run_after_open_makes_each_plots_record_and_hands_it_over_in_order(page):
    assert page.evaluate(OPEN, [_doc(), {"dataset": STORE, "staged": True}])["status"] == "success"
    got = page.evaluate(RUN, [None, {"ids": [A, B], "formats": ["png"], "timeoutMs": 90000, "width": 640, "height": 480}, 99])
    result = got["result"]
    assert result["status"] == "success", result
    assert [r["panel"] for r in result["panels"]] == [A, B] == [h["panel"] for h in got["handed"]]
    assert all(r["ok"] and r["state"] == "ready" and r["images"] is None for r in result["panels"]), "images went to progress, not the result"
    assert all(h["png"] > 5000 for h in got["handed"]), got["handed"]
    assert got["resized"] == [[640, 480], [640, 480]], "the window is asked for the size of each plot, before it is opened"
    assert all(r["seconds"] > 0 for r in result["panels"])
    # each plot was closed again: the page is back to the set as it was applied, no plot on it
    assert page.evaluate("() => window.annzarroHeadless.plots()") == []


def test_run_without_progress_keeps_the_images_in_the_result(page):
    page.evaluate(OPEN, [_doc(), {"dataset": STORE, "staged": True}])
    got = page.evaluate("""(opts) => window.annzarroHeadless.run(null, opts)""", {"ids": [A], "formats": ["png", "svg"], "timeoutMs": 90000})
    (record,) = got["panels"]
    assert record["ok"] and record["images"]["png"].startswith("data:image/png;base64,") and "<svg" in record["images"]["svg"][:600]
    assert record["coverage"] is None or isinstance(record["coverage"], dict)


@pytest.mark.parametrize("said_by", ["the plot", "the default look"])
def test_a_record_says_where_the_legend_drawn_stands(page, said_by):
    doc = _doc()
    config = doc["view"]["layout"]["panelConfigs"][A]
    config.pop("legendPosition", None)
    if said_by == "the plot":
        config["legendPosition"] = "top"
    else:          # the settings of the plot name no place: it follows the look the set brings for plots on Default
        config["styleDefault"] = True
        doc["view"]["sessionStyles"] = {"cell-plot": {"legendPosition": "top"}}
    page.evaluate(OPEN, [doc, {"dataset": STORE, "staged": True}])
    got = page.evaluate(RUN, [None, {"ids": [A, B], "formats": ["png"], "timeoutMs": 90000}, 99])
    assert [(r["ok"], r.get("legendAbove")) for r in got["result"]["panels"]] == [(True, True), (True, None)]


def test_run_with_a_document_applies_it_staged_and_runs_every_plot_of_it(page):
    got = page.evaluate(RUN, [_doc(), {"formats": ["png"], "timeoutMs": 90000, "open": {"dataset": STORE}}, 99])
    assert got["result"]["status"] == "success", got["result"]
    assert {r["panel"] for r in got["result"]["panels"]} == {A, B}
    assert got["result"]["opened"]["webgl"]["ok"] is True
    assert all(h["ok"] for h in got["handed"])


def test_a_progress_that_answers_false_ends_the_run_after_that_plot(page):
    page.evaluate(OPEN, [_doc(), {"dataset": STORE, "staged": True}])
    got = page.evaluate(RUN, [None, {"ids": [A, B], "formats": ["png"], "timeoutMs": 90000}, 1])
    assert [h["panel"] for h in got["handed"]] == [A] and [r["panel"] for r in got["result"]["panels"]] == [A]
    assert page.evaluate("() => window.annzarroHeadless.plots()") == [], "the plot it stopped after is closed too"


def test_a_plot_that_is_not_in_the_set_is_a_failed_record_not_an_exception(page):
    page.evaluate(OPEN, [_doc(), {"dataset": STORE, "staged": True}])
    got = page.evaluate(RUN, [None, {"ids": ["cell-plot-nowhere", A], "formats": ["png"], "timeoutMs": 90000}, 99])
    first, second = got["result"]["panels"]
    assert first["ok"] is False and "not a closed panel" in first["reason"] and first["images"] is None
    assert second["ok"] is True, "the next plot is still made"


def test_a_document_that_cannot_be_applied_ends_the_run_with_the_opens_answer(page):
    got = page.evaluate(RUN, [["not", "a", "set"], {"formats": ["png"], "open": {"dataset": STORE}}, 99])
    assert got["result"]["status"] == "error" and got["result"]["panels"] == [] and got["handed"] == []


COUNT, DOTS = "cell-count-s", "cell-gene-s"
SIZES = """([doc, opts, overrides]) => window.annzarroHeadless.open(doc, opts).then(() => %s.map((id) => window.annzarroHeadless.sizeOf(id, overrides)))""" % [COUNT, DOTS]


def _sized(look):
    group = {"type": "obs", "key": "cell_type", "column": ""}
    doc = _doc()
    layout = doc["view"]["layout"]
    layout["panelConfigs"] = {COUNT: {"id": COUNT, "version": 1, "mode": "bar", "x": {"source": group}, "look": look},
                              DOTS: {"id": DOTS, "version": 1, "mode": "dots", "cellAxis": group, "sections": [{"gene": "GENE004"}], "look": look}}
    layout["controlState"] = {i: True for i in layout["panelConfigs"]}
    for tile, pid in zip(layout["hierarchy"][0]["children"], layout["panelConfigs"]):
        tile["id"] = pid
    return doc


@pytest.mark.parametrize("look,overrides,wanted", [
    ({"exportWidth": 500, "exportHeight": 400, "export2x": False}, {}, (500, 400, 1)),
    ({"exportWidth": 500, "exportHeight": 400, "export2x": False}, {"width": 640, "scale": 2}, (640, 400, 2)),
    ({"exportWidth": 500}, {}, (500, 800, 2)),
    ({}, {}, (1200, 800, 2)),
], ids=["set", "named with the command", "one side", "not set"])
def test_the_export_size_of_a_count_and_a_cell_gene_plot(page, look, overrides, wanted):
    """What the call names, then what the plot sets, then the default: there is no size on screen."""
    for size in page.evaluate(SIZES, [_sized(look), {"dataset": STORE, "staged": True}, overrides]):
        assert (size["width"], size["height"], size["scale"]) == wanted, size


def test_the_image_has_the_size_and_the_background_the_plot_sets(page):
    look = {"exportWidth": 500, "exportHeight": 400, "export2x": False, "exportTransparent": False}
    page.evaluate(OPEN, [_sized(look), {"dataset": STORE, "staged": True}])
    got = page.evaluate("(opts) => window.annzarroHeadless.run(null, opts)", {"ids": [COUNT, DOTS], "formats": ["png"], "timeoutMs": 90000})
    for record in got["panels"]:
        assert record["ok"], record
        image = Image.open(io.BytesIO(base64.b64decode(record["images"]["png"].split(",")[1]))).convert("RGBA")
        assert image.size == (500, 400) and image.getpixel((1, 1))[3] == 255, (record["panel"], image.size, image.getpixel((1, 1)))
