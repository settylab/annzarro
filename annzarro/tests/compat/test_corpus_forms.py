"""No release wrote the stored forms that only builds between releases wrote (Q52, legacy_register.tsv rows dev-*).

Every corpus entry (share link, panel set, state) is what a release itself wrote, through that release's own controls. A form
named in forms.py found in one means a release wrote it: its reader stays, and this test is the place to move that form off the list.
"""
import base64
import glob
import json
import os
import zlib

import pytest

from annzarro.tests.compat.forms import FORMS, decode_link, scan

COMPAT = os.path.dirname(os.path.abspath(__file__))
MANIFESTS = sorted(glob.glob(os.path.join(COMPAT, "v*", "manifest.json")))


def _values(manifest_path):
    folder = os.path.dirname(manifest_path)
    with open(manifest_path) as fh:
        manifest = json.load(fh)
    for name, entry in sorted(manifest["entries"].items()):
        yield f"{manifest['version']}/{name} link", decode_link(entry["link"])
        with open(os.path.join(folder, entry["panel_set"])) as fh:
            yield f"{manifest['version']}/{name} panel set", json.load(fh)
        yield f"{manifest['version']}/{name} restored", entry["restored"]


def test_the_corpus_has_entries_of_the_releases_that_began_the_panels():
    versions = {os.path.basename(os.path.dirname(m)) for m in MANIFESTS}
    assert {"v0.8.0", "v0.9.0"} <= versions


def test_the_scan_finds_each_form():
    samples = {
        "order.keys": {"order": {"keys": ["a"]}},
        "offered": {"options": {"offered": ["mean"]}},
        "layers": {"options": {"layers": ["X"]}},
        "pct_expressing": {"statistic": "pct_expressing"},
        "pct_above": {"measure": "stat:pct_above"},
        "detected": {"method": "detected"},
        "dotSizes": {"dotSizes": [2, 9]},
        "density style": {"density": {"style": "contours"}},
        "dendrograms true/false": {"cluster": {"dendrograms": False}},
        "override keep": {"groupOverrides": [{"name": "a", "keep": True}]},
    }
    assert set(samples) == set(FORMS)
    for form, value in samples.items():
        assert form in {f for f, _ in scan(value)}, form
    # what the releases do write under the same names
    live = {"order": {"anchors": []}, "style": "points", "method": "mean", "store": {"fp": {"layers": ["X"]}},
            "layers": {"points": True}, "cluster": {"dendrograms": {"genes": True, "groups": False}}, "small": {"mode": "keep"}}
    assert not list(scan(live))


def _put(*path_and_value):
    *path, last, value = path_and_value

    def plant(config):
        for key in path:
            config = config.setdefault(key, {})
        config[last] = value
    return plant


def _without(*keys):
    def drop(config):
        for key in keys:
            config.pop(key, None)
    return drop


def _all(*steps):
    def plant(config):
        for step in steps:
            step(config)
    return plant


def _gene_table(options):
    def plant(config):
        config.clear()
        config.update(title="t", scoreOptions=options)
    return plant


_OVERRIDE = {"name": "a", "key": ["l:0"], "keep": True}

# every place a reader looks: (form, the corpus entry, the panel type in it, what to write into that panel)
PLANTS = {
    "order keys": ("order.keys", "cell-grouping-order", "cell-grouping", _put("order", {"keys": [["l:0"], ["l:1"]]})),
    "signature offered": ("offered", "signature-score-methods", "gene-signature", _put("offered", ["mean"])),
    "signature offered alone": ("offered", "signature-score-methods", "gene-signature",
                                _all(_without("method", "input"), _put("offered", ["mean"]))),
    "signature layers alone": ("layers", "signature-score-methods", "gene-signature",
                               _all(_without("method", "input"), _put("layers", ["logged"]))),
    "gene table offered": ("offered", "signature-score-methods", "gene-signature", _gene_table({"offered": ["mean"]})),
    "gene table layers": ("layers", "signature-score-methods", "gene-signature", _gene_table({"layers": ["logged"]})),
    "grouping offered": ("offered", "cell-grouping-order", "cell-grouping", _put("offered", ["mean"])),
    "grouping layers": ("layers", "cell-grouping-order", "cell-grouping", _put("layers", ["logged"])),
    "color stat": ("pct_expressing", "cell-gene-statistics", "cell-gene", _put("color", "stat", "pct_expressing")),
    "size stat": ("pct_expressing", "cell-gene-statistics", "cell-gene", _put("size", "stat", "pct_expressing")),
    "height stat": ("pct_expressing", "cell-gene-statistics", "cell-gene", _put("height", {"stat": "pct_expressing"})),
    "grouping offered statistic": ("pct_expressing", "cell-grouping-order", "cell-grouping", _put("offered", ["pct_expressing"])),
    "count measure": ("pct_above", "cell-count-measures", "cell-count", _put("measure", {"stat": "pct_above"})),
    "count height": ("pct_above", "cell-count-measures", "cell-count", _put("height", "stat:pct_above")),
    "recipe method": ("detected", "signature-score-methods", "gene-signature", _put("method", "detected")),
    "offered method": ("detected", "signature-score-methods", "gene-signature", _put("offered", ["detected"])),
    "color column": ("detected", "signature-score-methods", "cell-plot", _put("color", "column", "detected")),
    "dot sizes": ("dotSizes", "cell-gene-dot-options", "cell-gene", _put("dotSizes", [2, 9])),
    "style image": ("density style", "cell-count-density", "cell-count", _all(_without("layers"), _put("style", "image"))),
    "style contours": ("density style", "cell-count-density", "cell-count", _all(_without("layers"), _put("style", "contours"))),
    "dendrograms": ("dendrograms true/false", "cell-gene-statistics", "cell-gene", _put("cluster", {"dendrograms": False})),
    "override keep": ("override keep", "cell-grouping-order", "cell-grouping", _put("groupOverrides", [_OVERRIDE])),
}


def _encode_link(view):
    packer = zlib.compressobj(9, zlib.DEFLATED, -15)
    raw = packer.compress(json.dumps(view).encode()) + packer.flush()
    return "{root}/#view=z1." + base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _panel(view, panel_type):
    return next(config for name, config in view["layout"]["panelConfigs"].items() if name.startswith(panel_type))


@pytest.mark.parametrize("release", ["v0.8.0", "v0.9.0"])
@pytest.mark.parametrize("name", PLANTS)
def test_the_scan_finds_a_form_planted_in_a_releases_entry(release, name):
    form, entry, panel_type, plant = PLANTS[name]
    with open(os.path.join(COMPAT, release, "manifest.json")) as fh:
        record = json.load(fh)["entries"][entry]
    with open(os.path.join(COMPAT, release, record["panel_set"])) as fh:
        panel_set = json.load(fh)
    view = decode_link(record["link"])
    for carrier in (panel_set["view"], view):
        plant(_panel(carrier, panel_type))
    assert form in {f for f, _ in scan(panel_set)}, "panel set"
    assert form in {f for f, _ in scan(decode_link(_encode_link(view)))}, "link"


def test_no_corpus_entry_holds_a_form_that_only_builds_wrote():
    found = [(form, label, where) for path in MANIFESTS for label, value in _values(path) for form, where in scan(value)]
    assert not found, "a release wrote a form that Q52 treats as never released:\n" + "\n".join(f"{f}: {label} at {w}" for f, label, w in found)


@pytest.mark.parametrize("manifest_path", MANIFESTS, ids=lambda m: os.path.basename(os.path.dirname(m)))
def test_every_entry_has_its_files(manifest_path):
    assert list(_values(manifest_path))
