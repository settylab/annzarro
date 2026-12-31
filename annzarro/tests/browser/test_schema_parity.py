"""The Python tier-1 walker (``panel-sets check``) against the page's own normalisers, over configs generated from the panel schema.

Tier 1 in Python is a second reader of configurations, so it is held to the first. For every panel type the page normalises
(Cell Count and Cell-Gene Plot: ``NORMALISERS`` of static/js/app/headless-inspect.js), ``parity_configs`` generates from the schema
the valid configs (each enum value, each number at its bounds) and, for each key, the same config with one value moved out of its
range, outside its enum or to the wrong type, plus one unknown key. Each goes through ``check_document`` and through the page's
normaliser, loaded in the page; the two verdicts are compared.

What must agree: a valid config is clean in both; a config the page reports (``problems``) is an error of the walker.
What may differ is written down below, class by class, with the direction. A difference not written down fails; so does an entry no
config exercises any more. Nothing here is loosened to make a case pass: a fifth class is a decision for the schema's owners.

====  ===========================  ========================================================================================
Class Walker                       Page
====  ===========================  ========================================================================================
U     warning ``unknown_key``      keeps the key, no problem (a normaliser keeps unknown keys, so a newer file still opens)
K     error                        key kept as it was, no problem: the key is read by other code (Plot Options, the plot), not by
                                   the normaliser. The schema is stricter.
R     error                        value replaced or dropped, no problem (silent repair). The schema is stricter.
S     (none)                       the page is never stricter than the walker: `check` passing a set the page refuses is the
                                   failure the check exists to catch. Two such cases were closed by the schema (Cell Count `height`
                                   has a `pattern`, `value` has `requires` a `factor` for `top_level`).
====  ===========================  ========================================================================================

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.agent.check import check_document  # noqa: E402
from annzarro.tests.agent.parity_configs import NORMALISED, all_configs  # noqa: E402
from annzarro.tests.browser.test_dark_theme import browser, server  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.test_memory_guard import STORE  # noqa: E402

#: Class K: the keys the normaliser leaves as they are (the page reads them elsewhere).
KEPT = {
    "cell-count": {"adjust", "fade", "horizontal", "labels", "layers", "layers.fill", "layers.image", "layers.lines", "layers.points", "log",
                   "measure.locked", "minSize", "names", "reverse", "ring", "rings", "rings.by", "rings.factors", "rings.groups", "scale", "setOrder", "setOrder.by",
                   "setOrder.reverse", "sort", "sortReverse", "style", "title", "top", "vennArea", "vennLabels", "vennNames"},
    "cell-gene": {"center", "cluster", "cluster.distance", "cluster.genes", "cluster.groups", "cluster.linkage", "colorScale", "dotMax",
                  "dotMin", "dotSizes", "heightLimits", "limits", "printMedians", "printValues", "reverse", "sortGroups", "title", "valueRef",
                  "valueScale"},
}
#: Class R: the keys the normaliser replaces or drops without saying so.
REPAIRED = {"cell-count": set(), "cell-gene": {"color", "size", "version", "valueRefOff", "cellScore"}}

NORMALISE = """async (items) => {
    const { normalizeCountPlot } = await import('/static/js/utils/count-plot-model.js');
    const { normalizeCellGene } = await import('/static/js/panels/cell-gene/sections.js');
    const out = {};
    for (const item of items) {
        const done = item.ptype === 'cell-count' ? normalizeCountPlot(item.config)
            : normalizeCellGene(item.config);
        out[item.ptype + ' ' + item.id] = { config: done.config,
            problems: done.problems.map((p) => (typeof p === 'string' ? { field: '', reason: p } : p)) };
    }
    return out;
}"""


@pytest.fixture(scope="module")
def page(browser, server):
    context = browser.new_context(viewport={"width": 1200, "height": 800})
    page = context.new_page()
    page.goto(f"{server}/?dataset_path={urllib.parse.quote(STORE, safe='/')}")
    page.wait_for_function("() => !!window.annzarroHeadless", timeout=60000)
    yield page
    context.close()


@pytest.fixture(scope="module")
def verdicts(page):
    """``[(item, walker findings, page result)]`` for every generated config."""
    items = all_configs()
    pages = page.evaluate(NORMALISE, [{"ptype": i["ptype"], "id": i["id"], "config": i["config"]} for i in items])
    out = []
    for item in items:
        pid = item["config"]["id"]
        doc = {"name": "t", "view": {"v": 1, "layout": {"v": 1, "controlState": {}, "hierarchy": [{"type": "tile", "id": pid}],
                                                         "panelConfigs": {pid: item["config"]}}}}
        out.append((item, check_document(doc).findings, pages[f"{item['ptype']} {item['id']}"]))
    return out


def level(findings, name):
    return any(f["level"] == name for f in findings)


def at(config, path):
    for part in path:
        if not isinstance(config, dict) or part not in config:
            return "<absent>"
        config = config[part]
    return config


def key_of(item):
    return item["id"].split(":")[0].split("=")[0]


def test_the_generated_configs_cover_every_panel_type_and_every_kind_of_slip(verdicts):
    kinds = {(i["ptype"], i["expect"].split(":")[0]) for i, _, _ in verdicts}
    assert kinds == {(t, e) for t in NORMALISED for e in ("valid", "invalid", "unknown_key")}
    assert {i["expect"] for i, _, _ in verdicts} >= {"valid", "unknown_key", "invalid:below_min", "invalid:above_max", "invalid:not_allowed",
                                                     "invalid:not_integer", "invalid:wrong_type"}
    assert len(verdicts) > 250


def test_a_valid_config_is_clean_in_both(verdicts):
    for item, findings, page in verdicts:
        if item["expect"] != "valid":
            continue
        assert not level(findings, "error") and not level(findings, "warning"), (item["id"], findings)
        assert page["problems"] == [], (item["ptype"], item["id"], page["problems"])


def test_what_the_page_reports_the_walker_reports_as_an_error(verdicts):
    """The direction that may never fail: a config the page complains about is an error of the walker (the page is never stricter)."""
    both = 0
    for item, findings, page in verdicts:
        if page["problems"]:
            assert level(findings, "error"), (item["ptype"], item["id"], page["problems"])
            both += 1
    assert both >= 50, both        # the comparison is not vacuous


def test_the_two_cross_key_and_format_rules_give_the_same_verdict_in_both(verdicts):
    """Cell Count `height` (a format) and `value.kind` top_level (needs a factor): the walker and the page agree, valid and not."""
    ids = {"height:bad_format": True, "height='count'": False, "value.requires0:missing": True, "value.requires0:satisfied": False}
    got = {i["id"]: (level(f, "error"), bool(p["problems"])) for i, f, p in verdicts if i["ptype"] == "cell-count" and i["id"] in ids}
    assert got == {k: (v, v) for k, v in ids.items()}, got


def test_a_value_out_of_range_or_of_the_wrong_type_is_a_walker_error_and_the_page_differs_only_in_a_documented_class(verdicts):
    kept, repaired = {t: set() for t in NORMALISED}, {t: set() for t in NORMALISED}
    for item, findings, page in verdicts:
        if not item["expect"].startswith("invalid"):
            continue
        assert level(findings, "error"), (item["ptype"], item["id"])           # the schema is never laxer
        if page["problems"]:
            continue
        key = key_of(item)
        path = key.split(".")
        was, now = at(item["config"], path), at(page["config"], path)
        if was == now and key in KEPT[item["ptype"]]:
            kept[item["ptype"]].add(key)                                      # class K
        elif was != now and key in REPAIRED[item["ptype"]]:
            repaired[item["ptype"]].add(key)                                  # class R
        else:
            pytest.fail(f"{item['ptype']} {item['id']}: the walker says error, the page says nothing, and {key!r} is in no documented class "
                        f"(page kept {now!r} of {was!r})")
    assert kept == KEPT and repaired == REPAIRED, "a documented class is no longer exercised: remove the entry"


def test_an_unknown_key_is_a_warning_of_the_walker_and_kept_without_a_word_by_the_page(verdicts):
    found = [(i, f, p) for i, f, p in verdicts if i["expect"] == "unknown_key"]
    assert len(found) == len(NORMALISED)
    for item, findings, page in found:
        assert {(f["level"], f["code"]) for f in findings} == {("warning", "unknown_key")}, item["ptype"]
        assert page["problems"] == [] and page["config"]["colour"] == 1, item["ptype"]
