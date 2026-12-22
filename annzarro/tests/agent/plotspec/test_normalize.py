"""The page's normalisers as the evaluator reads them (``evaluators/_normalize.py``), held to the page on RAW stored configurations.

``annzarro/tests/data/normalize_vectors.json`` is written by ``annzarro/tests/js/normalize-vectors.test.mjs``: for each raw stored grouping or Cell-Gene
configuration, what the page's ``normalizeGrouping`` / ``normalizeCellGene`` make of it (and ``ruleOf`` of the order, the scale and the Center ``barSettings``
hands the colour bar). Both sides are fed the raw form, which is what a stored document holds; the lane's older vectors feed the page's own output.

``MUTATIONS`` at the end: each decision the port makes has a change that makes the vectors fail.
"""
import json
from pathlib import Path

import pytest

from annzarro.agent.plotspec import evaluate as ev
from annzarro.agent.plotspec.evaluators import _grouping_page as gp
from annzarro.agent.plotspec.evaluators import _normalize as nz
from annzarro.agent.plotspec.evaluators import cellgene
from annzarro.agent.plotspec.reference import stats as stats_ref

DATA = Path(__file__).resolve().parents[2] / "data"
VECTORS = json.loads((DATA / "normalize_vectors.json").read_text(encoding="utf-8"))["vectors"]
GROUPING = [v for v in VECTORS if v["kind"] == "grouping"]
CELL_GENE = [v for v in VECTORS if v["kind"] == "cell-gene"]
ORDER_CASES = json.loads((DATA / "review2_grouping_cases.json").read_text(encoding="utf-8"))

#: the fields of a Cell-Gene configuration the port makes; every other field is returned as stored
PORTED = ("version", "mode", "cellAxis", "sections", "color", "size", "height", "view", "scale", "swap", "boxes", "cells",
          "limits", "center", "dotMin", "dotMax", "heightLimits", "offer")
_GONE = object()


def _grouping_problem(vector):
    raw = vector["raw"]
    if "refused" in vector:
        try:
            nz.normalize_grouping(raw)
        except ev.Refused as e:
            return None if e.reason == vector["refused"] else f"refused {e.reason}"
        return "not refused"
    got = nz.normalize_grouping(raw)
    if got != vector["expected"]:
        return f"recipe {json.dumps(got, sort_keys=True)[:300]} != {json.dumps(vector['expected'], sort_keys=True)[:300]}"
    rule, reverse, known = nz.rule_of(got.get("order"))
    want = vector["rule"]
    if (rule, reverse, known) != (want["rule"], want["reverse"], want["known"]):
        return f"rule {(rule, reverse, known)} != {want}"
    read = nz.page_reading(got).get("order") or {}
    if (read.get("by"), read.get("reverse") is True) != (want["rule"], want["reverse"]):
        return f"order as read {read} != {want}"
    return None


def _cell_gene_problem(vector):
    raw, want = vector["raw"], vector["expected"]
    got = nz.normalize_cell_gene(raw)
    for key in {*PORTED, *want} & {*PORTED}:
        if got.get(key, _GONE) != want.get(key, _GONE):
            return f"{key}: {got.get(key, _GONE)!r} != {want.get(key, _GONE)!r}"
    for key in raw:
        if key not in PORTED and got.get(key, _GONE) != raw[key]:
            return f"{key} is not as stored"
    scaling = cellgene._scaling_of(got)
    if scaling != vector["scale"]:
        return f"scale {scaling} != {vector['scale']}"
    centre = cellgene._centre_of(got, got["color"], scaling)
    if centre != vector["center"]:
        return f"center {centre} != {vector['center']}"
    return None


def problems():
    """``[(vector name, what differs)]`` over every vector."""
    found = [(v["name"], _grouping_problem(v)) for v in GROUPING] + [(v["name"], _cell_gene_problem(v)) for v in CELL_GENE]
    return [(name, why) for name, why in found if why]


def check_vectors():
    found = problems()
    assert not found, f"{len(found)} vectors differ, e.g. {found[:3]}"


def test_the_port_gives_what_the_pages_normaliser_gives_for_a_raw_stored_configuration():
    check_vectors()


def test_the_vectors_cover_every_form_a_finding_named():
    names = " ".join(v["name"] for v in VECTORS)
    for word in ("off with a key, none stored", "off with a key, beside an except", "off with a key, beside an only", "off without a key", "off on the small key",
                 "only with no keys field", "only with keys not a list", "visible mode unknown", "unknown by count with reverse", "unknown by Size with reverse",
                 "pct_expressing", "Bluered", "RdBu", "Picnic", '"ticked":[],"levels"', '"ticked":[""],"levels"', '"ticked":[3],"levels"', '"ticked":["c:a"]',
                 "unticked", '"fixed":"yes"', '"fixed":true', "a nested grouping", "cell-grouping-inner"):
        assert word in names or any(word in json.dumps(v["raw"]) for v in VECTORS), word
    stats = {v["raw"].get(ch, {}).get("stat") for v in CELL_GENE for ch in ("color", "size", "height") if isinstance(v["raw"].get(ch), dict)}
    assert set(stats_ref.STATISTIC_IDS) | {"pct_expressing"} <= stats
    for channel in ("color", "size", "height"):
        assert any(isinstance(v["raw"].get(channel), dict) and v["raw"][channel].get("stat") == "pct_expressing" and "limits" in v["raw"] for v in CELL_GENE), channel
    maps = {v["raw"].get("colorScale") for v in CELL_GENE}
    assert {"Bluered", "RdBu", "Picnic", "", 0} <= maps
    assert nz.STATISTIC_IDS == stats_ref.STATISTIC_IDS


# ------------------------------------------------------------------------------------------------ the one entry (Context.config)

def _context(configs):
    return ev.Context({}, {"view": {"layout": {"panelConfigs": configs}}}, None, lambda: 0.0)


def test_context_config_reads_a_grouping_and_a_cell_gene_plot_as_the_page_does():
    ctx = _context({
        "cell-grouping-a": {"id": "cell-grouping-a", "partitionings": [{"source": {"type": "obs", "key": "p"}}],
                            "groupOverrides": [{"name": "t1", "key": ["c:t1"], "off": True}], "order": {"by": "count", "reverse": True}},
        "cell-gene-b": {"id": "cell-gene-b", "color": {"stat": "zscore_mean"}, "scale": "z_groups", "cellAxis": {"type": "cell-group", "key": "x", "ticked": [], "levels": ["c:a"]}}})
    grouping = ctx.config("cell-grouping-a")
    assert grouping["visible"] == {"mode": "except", "keys": [["c:t1"]]}
    assert grouping["groupOverrides"] == [{"name": "t1", "key": ["c:t1"]}] and "order" not in grouping
    plot = ctx.config("cell-gene-b")
    assert plot["color"] == {"stat": "zscore_mean", "layer": "X"} and "scale" not in plot
    assert plot["cellAxis"] == {"type": "cell-group", "key": "x", "levels": ["c:a"]}


def test_a_stored_form_the_page_no_longer_reads_is_not_read():
    """An old statistic id is an unknown one: the default statistic, the stored style kept. A key list in an order orders nothing: the rule beside it does."""
    ctx = _context({
        "cell-gene-b": {"id": "cell-gene-b", "color": {"stat": "pct_expressing"}, "size": {"stat": "pct_expressing"}, "limits": [0, 3], "center": 1.5, "dotMin": 0.2},
        "cell-grouping-a": {"id": "cell-grouping-a", "partitionings": [{"source": {"type": "obs", "key": "p"}}], "offered": ["pct_expressing"],
                            "order": {"keys": [["c:b"], ["c:a"]], "by": "size", "reverse": True}}})
    plot, order = ctx.config("cell-gene-b"), ctx.config("cell-grouping-a")["order"]
    assert plot["color"] == {"stat": "mean", "layer": "X"} and plot["size"] == {"stat": "fraction_of_cells", "layer": "X"}
    assert (plot["limits"], plot["center"], plot["dotMin"]) == ([0, 3], 1.5, 0.2)
    assert nz.rule_of(order) == ("size", True, True)
    groups, parts = [{"key": ["c:a"], "n": 5}, {"key": ["c:b"], "n": 3}], [{"levels": [{"id": "c:a", "n": 5}, {"id": "c:b", "n": 3}]}]
    assert gp.page_of({**ctx.config("cell-grouping-a"), "order": {"keys": [["c:b"], ["c:a"]]}}, groups, parts)["order"] == ['g:["c:a"]', 'g:["c:b"]']


def test_context_config_leaves_a_type_with_no_normaliser_and_a_missing_panel_as_they_are():
    stored = {"id": "cell-count-c", "mode": "bar", "x": {"source": {"type": "obs", "key": "p"}}, "visible": {"mode": "only"}}
    ctx = _context({"cell-count-c": stored, "cell-grouping-n": {"id": "cell-grouping-n"}, "cell-plot-d": "not an object"})
    assert ctx.config("cell-count-c") == stored
    assert ctx.config("cell-grouping-n") == {"id": "cell-grouping-n"}           # no partitionings: the callers say it is no grouping
    assert ctx.config("cell-plot-d") == {} and ctx.config("cell-plot-zz") == {} and ctx.config(None) == {}


def test_context_config_does_not_change_the_stored_document():
    stored = {"id": "cell-grouping-a", "partitionings": [{"source": {"type": "obs", "key": "p"}, "ticked": [""], "levels": ["c:a"]}],
              "groupOverrides": [{"name": "t1", "key": ["c:t1"], "off": True}], "visible": {"mode": "only"}}
    before = json.dumps(stored, sort_keys=True)
    ctx = _context({"cell-grouping-a": stored, "cell-gene-b": {"cellAxis": {"type": "obs", "key": "k", "ticked": [], "levels": ["c:a"]}, "color": {"stat": "pct_expressing"}}})
    ctx.config("cell-grouping-a")["visible"]["keys"].append(["mutated"])
    ctx.config("cell-gene-b")["cellAxis"]["levels"].append("mutated")
    assert json.dumps(stored, sort_keys=True) == before


# ------------------------------------------------------------------------------------------------ the order and the groups off, end to end

@pytest.mark.parametrize("case", ORDER_CASES, ids=[c["name"] for c in ORDER_CASES])
def test_the_display_order_of_a_raw_stored_grouping_is_the_pages_after_the_normaliser(case):
    config = nz.config_of("cell-grouping-g", case["raw"])
    try:
        made = gp.page_of(config, case["reply"]["groups"], case["reply"]["partitionings"])
    except ev.Refused as e:
        assert e.reason == "needs_page"
        return
    assert made == case["expected"]


# ------------------------------------------------------------------------------------------------ the mutations: each must fail the vectors

def _wrap(name, make):
    return lambda mp: mp.setattr(nz, name, make(getattr(nz, name)))


def _migrated(keep):
    def make(original):
        def with_migrated_off(visible, off_keys):
            return original(visible, off_keys) if keep(visible) else visible
        return with_migrated_off
    return make


def _visible(change):
    def make(original):
        def normalize_visible(raw):
            made = original(raw)
            return change(raw, made)
        return normalize_visible
    return make


def _statistic(change):
    def make(original):
        def clean_statistic(raw, fallback, what):
            return change(original, raw, fallback, what)
        return clean_statistic
    return make


def _axis(change):
    def make(original):
        return lambda axis: change(axis, original(axis))
    return make


def _binning(change):
    def make(original):
        return lambda raw: change(raw, original(raw))
    return make


def _levels(change):
    def make(original):
        def level_fields(raw, out):
            original(raw, out)
            change(raw, out)
        return level_fields
    return make


def _cell_gene(change):
    def make(original):
        return lambda raw: change(raw, original(raw))
    return make


def _order(change):
    def make(original):
        return lambda raw, factor=False: change(raw, original(raw, factor=factor))
    return make


def _off_without_key(original):
    def overrides(raw, off_keys):
        given = [({**e, "key": ["c:t1"]} if isinstance(e, dict) and e.get("off") is True and "key" not in e else e) for e in raw] if isinstance(raw, list) else raw
        return original(given, off_keys)
    return overrides


def _off_as_a_number(original):
    def overrides(raw, off_keys):
        given = [({**e, "off": True} if isinstance(e, dict) and e.get("off") == 1 else e) for e in raw] if isinstance(raw, list) else raw
        return original(given, off_keys)
    return overrides


def _no_migration(mp):
    mp.setattr(nz, "with_migrated_off", lambda visible, off_keys: visible)


def _bluered_not_diverging(mp):
    mp.setattr(cellgene, "_DIVERGING", ("RdBu", "Picnic"))


MUTATIONS = [
    ("an 0.8.2 off is not moved into visible", _no_migration),
    ("no visible stored: the off key is not made an except list", _wrap("with_migrated_off", _migrated(lambda v: v is not None))),
    ("an except list is not joined by the off key", _wrap("with_migrated_off", _migrated(lambda v: not v or v["mode"] != "except"))),
    ("an only list keeps the key that an entry turned off", _wrap("with_migrated_off", _migrated(lambda v: not v or v["mode"] != "only"))),
    ("an off entry without a key moves too", _wrap("_normalize_group_overrides", lambda original: _off_without_key(original))),
    ("visible only with no keys is no list: every group on", _wrap("normalize_visible", _visible(lambda raw, made: None if made and made["mode"] == "only" and not made["keys"] else made))),
    ("visible only with keys not a list is dropped", _wrap("normalize_visible", _visible(lambda raw, made: None if isinstance(raw, dict) and raw.get("mode") == "only" and not isinstance(raw.get("keys"), list) else made))),
    ("an unknown visible mode is kept as except", _wrap("normalize_visible", _visible(lambda raw, made: made or ({"mode": "except", "keys": [["c:t1"]]} if isinstance(raw, dict) and raw.get("mode") == "weird" else made)))),
    ("an except list with no key is kept", _wrap("normalize_visible", _visible(lambda raw, made: made or ({"mode": "except", "keys": []} if isinstance(raw, dict) and raw.get("mode") == "except" else made)))),
    ("the small key can be named in visible", _wrap("normalize_visible", _visible(lambda raw, made: {**made, "keys": made["keys"] + [["@small"]]} if made and any(k == ["@small"] for k in raw.get("keys", [])) else made))),
    ("an unknown order rule keeps the reverse", lambda mp: mp.setattr(nz, "page_reading", lambda recipe: recipe)),
    ("an unknown order rule is read as a known one", lambda mp: mp.setattr(nz, "rule_of", lambda order: (order.get("by"), order.get("reverse") is True, True) if isinstance(order, dict) and "keys" not in order else (None, False, True))),
    ("an unknown order rule is dropped when the order is stored", _wrap("normalize_order", _order(lambda raw, made: ({k: v for k, v in made.items() if k != "by"} or None) if made and made.get("by") not in (None, "size", "name") else made))),
    ("the reverse of an order is read from any truthy value", _wrap("normalize_order", _order(lambda raw, made: {**(made or {}), "reverse": True} if isinstance(raw, dict) and raw.get("reverse") == "true" else made))),
    ("the reverse of an order is read from the number 1", _wrap("normalize_order", _order(lambda raw, made: {**(made or {}), "reverse": True} if isinstance(raw, dict) and raw.get("reverse") == 1 else made))),
    ("an off entry given as the number 1 turns the group off", _wrap("_normalize_group_overrides", lambda original: _off_as_a_number(original))),
    ("a key list is dropped and not kept as an unknown field", _wrap("normalize_order", _order(lambda raw, made: {k: v for k, v in made.items() if k != "keys"} or None if made else made))),
    ("a key list hides the rule beside it", _wrap("normalize_order", _order(lambda raw, made: {k: v for k, v in made.items() if k not in ("by", "reverse")} or None if made and isinstance(raw.get("keys"), list) else made))),
    ("offered is cleaned", _wrap("normalize_grouping", _cell_gene(lambda raw, made: {**made, "offered": [s for s in made["offered"] if s in nz.STATISTIC_IDS]} if isinstance(made.get("offered"), list) else made))),
    ("offer is dropped", _wrap("normalize_cell_gene", _cell_gene(lambda raw, made: {k: v for k, v in made.items() if k != "offer"}))),
    ("keep on an entry is dropped", lambda mp: mp.setattr(nz, "_OVERRIDE_FIELDS", nz._OVERRIDE_FIELDS + ("keep",))),
    ("an anchor is kept without a valid key", lambda mp: mp.setattr(nz, "_normalize_anchor", lambda raw: {"key": ["c:a"], "after": None} if isinstance(raw, dict) else None)),
    ("a factor's order is kept on a binned factor", lambda mp: mp.setattr(nz, "normalize_factor_order", lambda raw, binned: nz.normalize_order(raw, factor=True))),
    ("an old statistic id is read as the current one", _wrap("_clean_statistic", _statistic(lambda orig, raw, fb, what: orig({**raw, "stat": "fraction_of_cells"} if _is_old(raw) else raw, fb, what)))),
    ("an old statistic id drops the limits", _wrap("normalize_cell_gene", _cell_gene(lambda raw, made: {k: v for k, v in made.items() if k != "limits" or not _is_old(raw.get("color"))}))),
    ("an unknown statistic keeps no layer of its own", _wrap("_clean_statistic", _statistic(lambda orig, raw, fb, what: {**orig(raw, fb, what), "layer": "X"} if isinstance(raw, dict) and raw.get("layer") not in (None, "") and what == "color" else orig(raw, fb, what)))),
    ("z-score mean is allowed on Size", _wrap("_clean_statistic", _statistic(lambda orig, raw, fb, what: orig(raw, fb, "color" if what == "size" else what)))),
    ("a count statistic keeps its layer", _wrap("_clean_statistic", _statistic(lambda orig, raw, fb, what: {**orig(raw, fb, what), "layer": raw["layer"]} if isinstance(raw, dict) and raw.get("stat") == "count" and "layer" in raw else orig(raw, fb, what)))),
    ("an empty ticked list hides the older levels", lambda mp: mp.setattr(nz, "_clean_ids", lambda raw: (raw if isinstance(raw, list) else None) if raw is not nz._ids_missing else None)),
    ("levels is kept beside a ticked list", _wrap("axis_with_levels", _axis(lambda axis, made: {**made, "levels": axis["levels"]} if made.get("ticked") and isinstance(axis.get("levels"), list) and axis["levels"] else made))),
    ("an unticked level stays ticked", _wrap("axis_with_levels", _axis(lambda axis, made: {**made, "ticked": axis["ticked"]} if made.get("unticked") and isinstance(axis.get("ticked"), list) else made))),
    ("fixed is kept when it is not true", _wrap("axis_with_levels", _axis(lambda axis, made: {**made, "fixed": axis["fixed"]} if "fixed" in axis and axis["fixed"] is not True else made))),
    ("a z Scale under z-score mean is kept", _wrap("normalize_cell_gene", _cell_gene(lambda raw, made: {**made, "scale": raw["scale"]} if made["color"]["stat"] == "zscore_mean" and raw.get("scale") in ("z_groups", "z_pooled") else made))),
    ("an unknown scale is kept", _wrap("normalize_cell_gene", _cell_gene(lambda raw, made: {**made, "scale": raw["scale"]} if raw.get("scale") == "Z_GROUPS" else made))),
    ("an unknown mode is kept", _wrap("normalize_cell_gene", _cell_gene(lambda raw, made: {**made, "mode": raw["mode"]} if isinstance(raw.get("mode"), str) else made))),
    ("a swap that is not true is kept", _wrap("normalize_cell_gene", _cell_gene(lambda raw, made: {**made, "swap": raw["swap"]} if "swap" in raw else made))),
    ("an unknown box arrangement is kept", _wrap("normalize_cell_gene", _cell_gene(lambda raw, made: {**made, "boxes": raw["boxes"]} if isinstance(raw.get("boxes"), str) else made))),
    ("Bluered is not a diverging map", _bluered_not_diverging),
    ("an old statistic id drops the stored Center", _wrap("normalize_cell_gene", _cell_gene(lambda raw, made: {k: v for k, v in made.items() if k != "center" or not _is_old(raw.get("color"))}))),
    ("the levels of an older link stay beside an empty ticked list", _wrap("_normalize_level_fields", _levels(lambda raw, out: out.update(levels=raw["levels"]) if "levels" in raw and isinstance(raw.get("levels"), list) and raw.get("ticked") == [] else None))),
    ("levels of a factor are kept beside ticked", _wrap("_normalize_level_fields", _levels(lambda raw, out: out.update(levels=raw["levels"]) if "levels" in raw and "ticked" in raw and isinstance(raw["levels"], list) else None))),
    ("a factor's fixed is kept when it is not true", _wrap("_normalize_level_fields", _levels(lambda raw, out: out.update(fixed=raw["fixed"]) if "fixed" in raw and raw["fixed"] is not True else None))),
    ("a factor's ticked level that is unticked too stays", _wrap("_normalize_level_fields", _levels(lambda raw, out: out.update(ticked=raw["ticked"]) if out.get("unticked") and isinstance(raw.get("ticked"), list) else None))),
    ("a default bin count is stored", _wrap("normalize_binning", _binning(lambda raw, made: {**made, "bins": raw["bins"]} if isinstance(raw, dict) and raw.get("bins") in (4, 10) and "bins" not in made and made.get("method") in ("equal_count", "equal_width", "log") else made))),
    ("an invalid bin count is kept", _wrap("normalize_binning", _binning(lambda raw, made: {**made, "bins": raw["bins"]} if isinstance(raw, dict) and raw.get("bins") in (1, 1001, "5") else made))),
    ("a manual binning's thresholds are not sorted", _wrap("normalize_binning", _binning(lambda raw, made: {**made, "thresholds": raw["thresholds"]} if made.get("method") == "manual" and isinstance(raw.get("thresholds"), list) and raw["thresholds"] == [3, 1, 2, 2] else made))),
    ("a range of a reversed pair is kept", _wrap("normalize_binning", _binning(lambda raw, made: {**made, "range": raw["range"]} if isinstance(raw, dict) and raw.get("range") == [5, 0] else made))),
    ("a log range from zero is kept", _wrap("normalize_binning", _binning(lambda raw, made: {**made, "range": raw["range"]} if isinstance(raw, dict) and raw.get("method") == "log" and raw.get("range") == [0, 5] else made))),
    ("an unknown binning method is kept", _wrap("normalize_binning", _binning(lambda raw, made: {**made, "method": raw["method"]} if isinstance(raw, dict) and raw.get("method") == "nonsense" else made))),
    ("the edges of the default population are stored", _wrap("normalize_binning", _binning(lambda raw, made: {**made, "edges_from": raw["edges_from"]} if isinstance(raw, dict) and raw.get("edges_from") == "all" and made.get("method") == "equal_width" else made))),
    ("the version of a recipe is not read", lambda mp: mp.setattr(nz, "_is_int", lambda v: False)),
    ("a section's one-row gene steps are kept", _wrap("_clean_entry", lambda original: lambda raw: {**original(raw), "color": 1} if _has_source(raw) and raw.get("color") is not None else original(raw))),
    ("a colour string of a name with an accent is valid", lambda mp: mp.setattr(nz, "is_colour_string", lambda s: isinstance(s, str) and s.strip() != "" and "!" not in s and "#" not in s)),
    ("the partitionings limit does not cap the factors", lambda mp: mp.setattr(nz, "_limit", lambda name: 10 ** 9)),
]


def _is_old(channel):
    return isinstance(channel, dict) and channel.get("stat") == "pct_expressing"


def _has_source(raw):
    return isinstance(raw, dict) and isinstance(raw.get("source"), str) and raw["source"] != ""


@pytest.mark.parametrize("name, patch", MUTATIONS, ids=[m[0] for m in MUTATIONS])
def test_a_mutation_fails_the_vectors(monkeypatch, name, patch):
    check_vectors()                                   # they hold before the mutation
    patch(monkeypatch)
    assert problems(), name
