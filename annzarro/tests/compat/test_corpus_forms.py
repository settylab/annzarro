"""No release wrote the stored forms that only builds between releases wrote (Q52, legacy_register.tsv rows dev-*).

Every corpus entry (share link, panel set, state) is what a release itself wrote, through that release's own controls. A form
named in forms.py found in one means a release wrote it: its reader stays, and this test is the place to move that form off the list.
"""
import glob
import json
import os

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
        "offered": {"options": {"offered": ["mean"], "method": "mean"}},
        "layers": {"options": {"layers": ["X"], "input": "X"}},
        "pct_expressing": {"statistic": "pct_expressing"},
        "pct_above": {"measure": "stat:pct_above"},
        "detected": {"method": "detected"},
        "dotSizes": {"dotSizes": [2, 9]},
        "density style image": {"density": {"style": "image"}},
    }
    assert set(samples) == set(FORMS)
    for form, value in samples.items():
        assert form in {f for f, _ in scan(value)}, form
    assert not list(scan({"order": {"anchors": []}, "style": "points", "method": "mean", "fp": {"layers": ["X"]}}))


def test_no_corpus_entry_holds_a_form_that_only_builds_wrote():
    found = [(form, label, where) for path in MANIFESTS for label, value in _values(path) for form, where in scan(value)]
    assert not found, "a release wrote a form that Q52 treats as never released:\n" + "\n".join(f"{f}: {label} at {w}" for f, label, w in found)


@pytest.mark.parametrize("manifest_path", MANIFESTS, ids=lambda m: os.path.basename(os.path.dirname(m)))
def test_every_entry_has_its_files(manifest_path):
    assert list(_values(manifest_path))
