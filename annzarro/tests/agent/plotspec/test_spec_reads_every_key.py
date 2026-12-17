"""One-source check 7, ``spec-reads-every-key`` (design-0100-one-source.md section 9; design-0100-plot-spec.md section 7, test 3).

For every document of the docs corpus (the panel sets under ``docs/_static/panelsets``, the share links among them, and the views under
``docs/_tools/views``) and every case of ``annzarro/tests/agent/plotspec/cases.py``: the specification builds, and every data key present in a
configuration was read by the builder. A key is a data key when its descriptor says so itself (``plots: 'data'``, a ``rule`` or a ``family``,
or it is a data reference, a panel reference or a factor). The walker below is this test's own, written from the schema alone; the builder is
asked which keys it took (``build(..., reads=set())``), so a key the builder cannot place fails here by name.
"""
import json
from pathlib import Path

import pytest

from annzarro.agent.plotspec.build import build
from annzarro.agent.schema import panel_schema
from annzarro.agent.check import panel_type_of
from annzarro.tests.agent.plotspec import cases as case_module

ROOT = Path(__file__).resolve().parents[4]
SETS = sorted((ROOT / "docs" / "_static" / "panelsets").glob("*/*.json"))
VIEWS = sorted((ROOT / "docs" / "_tools" / "views").glob("*.json"))
SCHEMA = panel_schema()
MIN_DOCUMENTS = 190            # the corpus held 202 documents on 2026-12-16 (191 files); a file the docs drop must be a decision, not a drift


def corpus():
    """``[(name, document)]``: every panel set of the docs, share links decoded, a bare view wrapped."""
    from annzarro.headless.recipe import decode_view_payload
    found = []
    for path in SETS:
        data = json.loads(path.read_text())
        if path.name.startswith("links-") and isinstance(data, dict):
            for name, entry in data.items():
                found.append((f"{path.name}:{name}", {"name": name, "view": decode_view_payload(entry["fragment"].split("view=", 1)[-1])}))
        elif isinstance(data, dict) and ("view" in data or "panelConfigs" in data):
            found.append((path.name, data))
    for path in VIEWS:
        data = json.loads(path.read_text())
        if "dataset" in data and "fragment" in data:
            continue
        found.append((path.name, data if "view" in data else {"name": path.name, "view": data}))
    return found


def is_data(spec):
    return spec.get("plots") == "data" or "rule" in spec or "family" in spec or spec.get("kind") in ("dataRef", "panelRef", "factor")


def data_keys(spec, value, path, out):
    """Collect the schema paths of the data keys present in ``value``, whose key spec is ``spec``."""
    if spec.get("transient"):
        return
    if is_data(spec):
        out.add(path)
    kind = spec.get("kind")
    if kind == "list" and isinstance(value, list) and isinstance(spec.get("items"), dict):
        for item in value:
            data_keys(spec["items"], item, path + "[]", out)
    elif kind in ("object", "factor", "dataRef") and isinstance(value, dict):
        if kind == "dataRef" or (kind == "factor" and "source" not in value and "type" in value):
            children = SCHEMA["dataRef"]["keys"]
        else:
            children = spec.get("keys") or {}
        for key, inner in value.items():
            if key in children:
                data_keys(children[key], inner, f"{path}.{key}", out)


def present_data_keys(document):
    view = document.get("view") if isinstance(document.get("view"), dict) else {}
    layout = view.get("layout") if isinstance(view.get("layout"), dict) else {}
    configs = layout.get("panelConfigs") if isinstance(layout.get("panelConfigs"), dict) else document.get("panelConfigs") or {}
    wanted = set()
    for pid, cfg in configs.items():
        ptype = panel_type_of(pid)
        if ptype not in SCHEMA["panelTypes"] or not isinstance(cfg, dict):
            continue
        keys = SCHEMA["panelTypes"][ptype]["keys"]
        for key, value in cfg.items():
            if key in keys:
                found = set()
                data_keys(keys[key], value, key, found)
                wanted |= {(pid, p) for p in found}
    return wanted


def unread(name, document):
    reads = set()
    spec = build(document, reads=reads)
    assert spec["spec"] == "annzarro.plot-spec"
    return [f"{name}: {pid}: `{path}` is a data key and no rule read it" for pid, path in sorted(present_data_keys(document) - reads)]


def test_the_corpus_is_not_smaller_than_it_was():
    assert len(corpus()) >= MIN_DOCUMENTS, len(corpus())


def test_every_data_key_of_every_document_of_the_docs_is_read():
    bad = []
    for name, document in corpus():
        bad += unread(name, document)
    assert not bad, f"{len(bad)} data keys are not read; first:\n" + "\n".join(bad[:15])


@pytest.mark.parametrize("case", case_module.CASES, ids=lambda c: c["name"])
def test_every_data_key_of_every_case_is_read(case):
    assert unread(case["name"], case["document"]) == []


def test_a_key_the_builder_cannot_place_is_named():
    """The check is not vacuous: a data key that is in no aspect's reach is reported, with the failure text of the design."""
    document = case_module.panel_set("t", {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "bar", "x": case_module.source("population"),
                                                             "value": {"kind": "share", "of": "all"}}})
    reads = set()
    build(document, reads=reads)
    assert ("cell-count-a", "value.of") in reads         # the builder does read it ...
    reads.discard(("cell-count-a", "value.of"))          # ... so a builder that did not would be named
    missing = sorted(present_data_keys(document) - reads)
    assert ("cell-count-a", "value.of") in missing


SUBSET_VALUES = [(3000.0, 3000), (7.0, 7), (50, 50), (3000.5, 3000.5), (True, True), ("3000", "3000"), (1.5, 1.5),
                 ([1] * 1000, "<list of 1000>"), ({"a": 1}, "<dict of 1>"), (10 ** 5000, "<integer too large>")]


@pytest.mark.parametrize("key", ["n", "seed"])
@pytest.mark.parametrize("given,written", SUBSET_VALUES, ids=[f"{type(g).__name__}-{i}" for i, (g, _) in enumerate(SUBSET_VALUES)])
def test_a_subset_n_or_seed_is_written_as_the_server_reads_it_and_a_refused_one_stays_refused(key, given, written):
    """A whole float is its int, a scalar the server refuses is kept as given, a list or object or a huge int is a bounded marker. The
    evaluator parses what is written with the server's ``core.subset.parse_spec``: it takes what the page takes and is refused where the page is."""
    from annzarro.agent.plotspec.evaluators.subset import _body
    from annzarro.core import subset as core_subset
    document = json.loads(json.dumps(case_module.CASES[0]["document"]))
    document["view"]["subset"] = {key: given}
    got = build(document, dataset={"name": "x", "n_obs": 500_000, "n_var": 5})["view"]["subset"][key]
    assert got == written and type(got) is type(written) and len(json.dumps(got)) < 100

    def server_takes(value):
        try:
            core_subset.parse_spec(json.dumps({key: value}))
            return True
        except core_subset.SubsetError:
            return False
    page = False if isinstance(given, int) and given.bit_length() > 64 else server_takes(given)     # past json's own limit and past ``hi``
    assert server_takes(_body({"rule": "r", key: got}).get(key)) == page
