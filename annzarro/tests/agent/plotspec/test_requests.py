"""The Python builder of the page's requests (annzarro/agent/plotspec/requests.py), held to the page.

``annzarro/tests/data/request_vectors.json`` is written by ``annzarro/tests/js/request-vectors.test.mjs`` from the page's
own mappers (``planGrid``, ``serverRequest``): each vector is ``{kind, name, config, ctx, request}``. The builder must
give, for every vector, the body the page sends (a table's bitset is compared as its row list). The coverage the Node
test asserts from the page's lists is asserted again here from the server's own, so an option added on either side
fails a test until the other follows. Every body must be accepted by the product's own parser.
"""
import base64
import json
import re
from pathlib import Path

import numpy as np
import pytest

from annzarro.agent import schema
from annzarro.agent.plotspec import requests as R
from annzarro.core import binning, cell_grid, cell_groups

DATA = Path(__file__).resolve().parents[2] / "data"
#: The vectors a builder is held to (a grid and a grouping), and those of the page's other mappers (boxes, genes, a recipe, the subset).
VECTORS = DATA / "request_vectors.json"
OTHER_VECTORS = DATA / "request_vectors_other.json"


def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


ALL = _load(VECTORS)
OTHER = _load(OTHER_VECTORS)


def _of(kind):
    return [v for v in ALL if v["kind"] == kind]


def _ready(kind):
    return [v for v in _of(kind) if v["state"] == "ready"]


def _rows(table):
    """The row list of a request's bitset: bit i & 7 of byte i >> 3, least significant first."""
    raw = np.frombuffer(base64.b64decode(table["data"]), dtype=np.uint8)
    bits = np.unpackbits(raw, bitorder="little")[: table["length"]]
    return {"length": table["length"], "rows": np.flatnonzero(bits).tolist()}


def _plain(value):
    """A body with every bitset as its row list; numbers compare by value (1 equals 1.0)."""
    if isinstance(value, dict):
        if value.get("encoding") == "bitset-base64":
            return _rows(value)
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def _differences(vectors, build):
    out = []
    for v in vectors:
        if v["state"] != "ready":
            try:
                build(v["config"], v["ctx"])
            except R.NoRequest as e:
                if (e.state, e.reason) != (v["state"], v["reason"]):
                    out.append(f"{v['name']}: refused as {e.state}/{e.reason}, the page says {v['state']}/{v['reason']}")
            except Exception as e:  # noqa: BLE001
                out.append(f"{v['name']}: raised {type(e).__name__}: {e}")
            else:
                out.append(f"{v['name']}: a body, where the page sends nothing ({v['state']}/{v['reason']})")
            continue
        try:
            body = _plain(build(v["config"], v["ctx"]))
        except Exception as e:  # noqa: BLE001
            out.append(f"{v['name']}: raised {type(e).__name__}: {e}")
            continue
        want = _plain(v["request"])
        if body != want:
            keys = sorted(k for k in set(body) | set(want) if body.get(k) != want.get(k))
            out.append(f"{v['name']}: differs at {keys}: builder {json.dumps({k: body.get(k) for k in keys})[:300]} "
                       f"page {json.dumps({k: want.get(k) for k in keys})[:300]}")
    return out


def test_every_grid_body_is_the_one_the_page_sends():
    assert len(_of("grid")) > 50
    assert _differences(_of("grid"), R.grid_request) == []


def test_every_grouping_body_is_the_one_the_page_sends():
    assert len(_of("grouping")) > 50
    assert _differences(_of("grouping"), R.grouping_request) == []


def test_the_vectors_hold_each_kind_of_request():
    kinds = {v["kind"] for v in ALL + OTHER}
    assert {"grid", "grouping", "boxes", "genes", "recipe", "subset"} <= kinds


# --- coverage, from the server's own lists ------------------------------------------------------------------------------


def _count_panel():
    """The panel type that holds the count plot's configuration: the one whose keys include sets and a measure."""
    for panel in schema.panel_types():
        keys = schema.panel_schema(panel)["panelTypes"][panel]["keys"]
        if {"sets", "measure", "mode"} <= set(keys):
            return keys
    raise AssertionError("no panel type has sets, a measure and a mode")


def _wired(vector):
    return [p["binning"] for p in vector["request"]["partitionings"] if "binning" in p]


def _key_paths(keys, prefix=""):
    """Every key path of a panel's descriptor keys, nested keys under their parent (a list's items too)."""
    out = []
    for name, spec in keys.items():
        inner = spec.get("keys") or (spec.get("items") or {}).get("keys")
        out.append(f"{prefix}{name}")
        if inner:
            out += _key_paths(inner, f"{prefix}{name}.")
    if not prefix:
        # a count plot's inputs are factors, whose keys are the grouping panel's `partitionings.*` keys: each is read as that
        out = sorted({re.sub(r"^(x|y|split|value\.factor)\.", "partitionings.", k) for k in out})
    return out


def _panel_keys(*names):
    for panel in schema.panel_types():
        keys = schema.panel_schema(panel)["panelTypes"][panel]["keys"]
        if set(names) <= set(keys):
            return keys
    raise AssertionError(f"no panel type has the keys {names}")


def _config_paths(value, path="", out=None):
    """The key paths a stored configuration holds (a list's items under the list's path)."""
    out = set() if out is None else out
    if isinstance(value, list):
        for item in value:
            _config_paths(item, path, out)
    elif isinstance(value, dict):
        for k, v in value.items():
            out.add(f"{path}.{k}" if path else k)
            _config_paths(v, f"{path}.{k}" if path else k, out)
    return out


def _paths_of_vectors(kind):
    """Paths the vectors of a kind set; a count plot's inputs (a factor) are read under `partitionings`, as a grouping's."""
    out = set()
    for v in _of(kind):
        out |= _config_paths(v["config"])
        if kind == "grid":
            for root in [v["config"].get(f) for f in ("x", "y", "split")] + [(v["config"].get("value") or {}).get("factor")]:
                if root:
                    out |= {"partitionings." + p for p in _config_paths(root)}
    return out


def _check_binnings(vector):
    """The binnings of a body are accepted by the server's own parser, with only the fields and values it lists."""
    for b in _wired(vector):
        assert set(b) <= set(binning._FIELDS), (vector["name"], sorted(set(b) - set(binning._FIELDS)))
        assert b.get("outside", binning.OUTSIDE[0]) in binning.OUTSIDE and b.get("edges_from", binning.EDGES_FROM[0]) in binning.EDGES_FROM
        assert b.get("edges_within", binning.EDGES_WITHIN[0]) in binning.EDGES_WITHIN
        binning.parse(b, numeric=True)


def test_the_vectors_cover_every_mode_of_the_count_plot():
    modes = _count_panel()["mode"]["values"]
    ready = {v["config"]["mode"] for v in _ready("grid")}
    assert set(modes) <= ready, f"no ready grid for {sorted(set(modes) - ready)}"
    wire = {v["request"]["mode"] for v in _ready("grid")}
    assert set(cell_grid.MODES) <= wire, f"no grid vector of the server mode {sorted(set(cell_grid.MODES) - wire)}"


def test_the_vectors_cover_every_binning_method_and_choice():
    for kind in ("grid", "grouping"):
        seen = {b["method"] for v in _ready(kind) for b in _wired(v)}
        assert set(binning.METHODS) <= seen, f"{kind}: no {sorted(set(binning.METHODS) - seen)}"
    for kind in ("grid", "grouping"):
        for method in binning.METHODS:
            covers = [v["covers"] for v in _ready(kind) if v.get("covers", {}).get("method") == method]
            for field, values in (("outside", binning.OUTSIDE), ("edges_from", binning.EDGES_FROM), ("edges_within", binning.EDGES_WITHIN)):
                for value in values:
                    assert any(c.get(field) == value for c in covers), f"{kind} {method}: no {field}={value}"
            assert any(c.get("zero_bin") for c in covers), f"{kind} {method}: no zero bin"
    grids = _ready("grid")
    for value in binning.EDGES_FROM:
        assert any(b.get("edges_from") == value for v in grids for b in _wired(v)), f"no request with edges_from={value}"
    for value in binning.OUTSIDE:
        assert any(b.get("outside") == value for v in grids for b in _wired(v)), f"no request with outside={value}"
    assert any(b.get("edges_within") == "kept" for v in grids for b in _wired(v))
    assert any(b.get("zero_bin") for v in _ready("grouping") for b in _wired(v))
    # every field of a binning the server parses is sent by some vector
    sent = {k for kind in ("grid", "grouping") for v in _ready(kind) for b in _wired(v) for k in b}
    assert set(binning._FIELDS) <= sent, f"no vector sends the binning field(s) {sorted(set(binning._FIELDS) - sent)}"


def test_the_vectors_cover_every_statistic_of_a_measure():
    stats = _count_panel()["measure"]["keys"]["stat"]["values"]
    seen = {v["config"]["measure"]["stat"] for v in _ready("grid") if "measure" in v["config"] and "measures" in v["request"]}
    assert set(stats) <= seen, f"no measure of {sorted(set(stats) - seen)}"


def test_the_vectors_cover_sets_a_split_groups_off_a_subset_and_what_the_page_does_not_send():
    grids = _ready("grid")
    assert any("split" in v["config"] and len(v["request"]["partitionings"]) > 1 for v in grids)
    assert any(v["config"]["mode"] in ("venn", "upset") and "sets" in v["request"] for v in grids)
    assert any("groups_off" in v["request"] for v in grids)
    assert any(v["request"]["subset"] for v in grids)
    assert any("member" in p for v in grids for p in v["request"]["partitionings"])
    assert any(m.get("above") is not None for v in grids for m in v["request"].get("measures", []))
    assert {v["state"] for v in _of("grid")} >= {"ready", "empty", "unusable", "refused"}
    count = _panel_keys("sets", "measure", "mode")
    assert {v["config"]["value"]["kind"] for v in grids if "value" in v["config"]} >= set(count["value"]["keys"]["kind"]["values"])
    assert {v["config"]["value"]["of"] for v in grids if "of" in v["config"].get("value", {})} >= set(count["value"]["keys"]["of"]["values"])
    ops = {p["member"]["op"] for v in grids for p in v["request"]["partitionings"] if "op" in p.get("member", {})}
    assert ops >= set(count["sets"]["items"]["keys"]["member"]["keys"]["op"]["values"])
    assert {"too_many_sets", "too_many_levels", "too_many_bins", "needs_numeric", "choose_x", "choose_y", "choose_sets"} <= {v["reason"] for v in _of("grid")}
    assert any(p["source"]["type"] != "obs" and "column" in p["source"] and "ref" not in p["source"] and p["source"]["type"] not in ("layer", "gene-score")
               for v in grids for p in v["request"]["partitionings"]), "an embedding source"
    # every key of the count panel (generated from the page's descriptors) is set by a vector, so a key the page gains fails until a vector sets it
    have = _paths_of_vectors("grid")
    missing = [k for k in _key_paths(count) if k not in have]
    assert missing == [], f"keys of the count panel no vector sets: {missing}"


def test_the_vectors_cover_the_groupings():
    groupings = _ready("grouping")
    sizes = {len(v["request"]["partitionings"]) for v in groupings}
    assert {2, 4} <= sizes
    assert {v["request"]["small"]["mode"] for v in groupings} >= set(cell_groups.SMALL_MODES)
    assert any(p.get("rest") for v in groupings for p in v["request"]["partitionings"])
    assert any("sets" in v["request"] for v in groupings), "a factor from a table"
    assert any("recipe" in p["source"] and "genes" in p["source"]["recipe"] for v in groupings for p in v["request"]["partitionings"]), "a signature"
    assert any("recipe" in p["source"] and "partitionings" in p["source"]["recipe"] for v in groupings for p in v["request"]["partitionings"]), "a grouping"
    assert any(v["request"]["subset"] for v in groupings)
    assert any(v["request"]["want"]["codes"] for v in groupings)
    have = _paths_of_vectors("grouping") | _paths_of_vectors("grid")
    missing = [k for k in _key_paths(_panel_keys("partitionings", "small", "detect_above")) if k not in have]
    assert missing == [], f"keys of the grouping panel no vector sets: {missing}"


# --- the product's own parsers --------------------------------------------------------------------------------------------


def test_every_grid_body_is_accepted_by_the_grid_parser():
    bad = []
    for v in _ready("grid"):
        try:
            body = R.grid_request(v["config"], v["ctx"])
            cell_grid.parse_request(body)
            _check_binnings({"name": v["name"], "request": body})
        except Exception as e:  # noqa: BLE001
            bad.append(f"{v['name']}: {type(e).__name__}: {e}")
    assert bad == []


def test_every_grouping_body_is_accepted_by_the_grouping_parser():
    bad = []
    for v in _ready("grouping"):
        try:
            body = R.grouping_request(v["config"], v["ctx"])
            cell_groups.parse_request(body)
            _check_binnings({"name": v["name"], "request": body})
        except Exception as e:  # noqa: BLE001
            bad.append(f"{v['name']}: {type(e).__name__}: {e}")
    assert bad == []


# --- the builder itself ---------------------------------------------------------------------------------------------------


def test_the_builders_modes_are_the_panels_and_the_servers():
    assert set(R._MODES) == set(_count_panel()["mode"]["values"])
    assert {m["wire"] for m in R._MODES.values()} == set(cell_grid.MODES)


def test_the_builders_set_operators_are_the_panels():
    assert tuple(_count_panel()["sets"]["items"]["keys"]["member"]["keys"]["op"]["values"]) == R._SET_OPS


def test_the_builders_default_bins_are_the_servers_and_its_roles_are_distinct_source_types():
    # the default bin count of each derived method, as the grouping's request carries it, is the server's
    for method, bins in binning.DEFAULT_BINS.items():
        default = [v for v in _ready("grouping") if v.get("covers") == {"method": method}]
        assert default, f"no default vector of {method}"
        assert all(b["bins"] == bins for v in default for b in _wired(v)), method
    assert dict(R._DEFAULT_BINS) == dict(binning.DEFAULT_BINS)
    assert len({R._TABLE, R._GROUP, R._LAYER}) == 3


def test_a_builder_changes_neither_its_configuration_nor_its_context():
    import copy
    for kind, build in (("grid", R.grid_request), ("grouping", R.grouping_request)):
        for v in _ready(kind):
            config, ctx = copy.deepcopy(v["config"]), copy.deepcopy(v["ctx"])
            build(v["config"], v["ctx"])
            assert (v["config"], v["ctx"]) == (config, ctx), v["name"]
