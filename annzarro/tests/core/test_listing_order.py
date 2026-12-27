"""What AnnZarro writes into a dataset's consolidated listing is read by every zarr, and a listing in a hard order is read by AnnZarro.

zarr 3.0 to 3.3 needs the members of a group side by side in the listing (``core/zarr_open.py``). The judges are AnnZarro, zarr alone and AnnData, and
the order of the listing itself, which says the same under every zarr. Run the file with zarr 3.1.6 (Python 3.11) as well."""
import json
import logging
import os
import random
import shutil

import anndata
import numpy as np
import pandas
import pytest
import zarr

from annzarro.core import dataset_annotate, zarr_open
from annzarro.core import dataset_panel_sets as dps
from annzarro.tests import zarr_compat

FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "fixture_small.zarr")
FORMATS = [2, 3] if zarr_compat.ZARR_V3 else [2]
UNS = {"groups": {"run": {"tool": "made up", "params": {"n": 5}}, "pca": {"variance": np.arange(5.0)}, "note": "made up"},
       "arrays": {"run": np.arange(4.0), "sizes": np.arange(3)}}
PLACES = ["first", "middle", "last"]
SET = {"view": {"v": 1, "layout": []}}


@pytest.fixture(scope="module")
def written(tmp_path_factory):
    """What AnnData writes, by format and kind of ``uns``."""
    base = tmp_path_factory.mktemp("written")
    for fmt in FORMATS:
        for kind, uns in UNS.items():
            write(str(base / f"{kind}{fmt}.zarr"), fmt, uns)
    return base


def write(path, fmt, uns, columns=()):
    """The small dataset as AnnData writes it, with this ``uns`` and these columns of groups in ``obs``, its listing by zarr itself."""
    before = getattr(anndata.settings, "zarr_write_format", None)
    whole = anndata.read_zarr(FIXTURE)
    whole.uns = uns
    for n, name in enumerate(columns):
        whole.obs[name] = pandas.Categorical([f"{n}{i % 3}" for i in range(whole.n_obs)])
    try:
        if before is not None:
            anndata.settings.zarr_write_format = fmt
        whole.write_zarr(path)
    finally:
        if before is not None:
            anndata.settings.zarr_write_format = before
    zarr.consolidate_metadata(path, **({"zarr_format": fmt} if zarr_compat.ZARR_V3 else {}))


@pytest.fixture(params=FORMATS)
def fmt(request):
    return request.param


@pytest.fixture(params=UNS)
def kind(request):
    return request.param


@pytest.fixture
def store(written, tmp_path, fmt, kind):
    path = str(tmp_path / "a.zarr")
    shutil.copytree(written / f"{kind}{fmt}.zarr", path)
    return path


def _file(path):
    name = os.path.join(path, ".zmetadata")
    return name if os.path.exists(name) else os.path.join(path, "zarr.json")


def _entries(doc):
    return (doc.get("consolidated_metadata") or doc)["metadata"]


def listing(path):
    with open(_file(path), encoding="utf-8") as handle:
        return _entries(json.load(handle))


def put(path, order):
    """The same listing with its nodes in the order that ``order(nodes)`` gives."""
    with open(_file(path), encoding="utf-8") as handle:
        doc = json.load(handle)
    entries, node = _entries(doc), lambda key: key.rsplit("/.", 1)[0] if "/." in key else "" if key.startswith(".") else key
    rank = {name: i for i, name in enumerate(order(list(dict.fromkeys(node(key) for key in entries if node(key)))))}
    kept = {key: entries[key] for key in sorted(entries, key=lambda key: rank.get(node(key), -1))}
    entries.clear()
    entries.update(kept)
    with open(_file(path), "w", encoding="utf-8") as handle:
        json.dump(doc, handle)


def _uns_at(place):
    def order(nodes):
        tops = [n for n in nodes if "/" not in n and n != "uns"]
        tops.insert({"first": 0, "middle": len(tops) // 2, "last": len(tops)}[place], "uns")
        return [n for top in tops for n in nodes if n.split("/")[0] == top]
    return order


def _hard(nodes):
    """As a program leaves it that adds its entries at the end: the panel sets where there are some, else one member of ``uns``, by name."""
    uns = [n for n in nodes if n.split("/")[0] == "uns"]
    last = [n for n in uns if n.startswith("uns/annzarro")] or [n for n in uns if n in ("uns/note", "uns/sizes")]
    return [n for n in uns if n not in last] + [n for n in nodes if n not in uns] + last


def _tree(group, at=""):
    out = set()
    for name in group.keys():
        out.add(at + name)
        if hasattr(group[name], "keys"):
            out |= _tree(group[name], at + name + "/")
    return out


def _on_disk(path):
    out = set()
    for here, folders, files in os.walk(path):
        folders[:] = [f for f in folders if not f.startswith(".")]
        if here != path and {".zgroup", ".zarray", "zarr.json"} & set(files):
            out.add(os.path.relpath(here, path).replace(os.sep, "/"))
    return out


def everybody_reads(path):
    nodes = _on_disk(path)
    assert _tree(zarr_open.open_group(path)) == nodes, "AnnZarro"
    assert _tree(zarr.open_group(path, mode="r")) == nodes, "zarr"
    if hasattr(zarr, "open_consolidated"):
        assert _tree(zarr.open_consolidated(path, mode="r")) == nodes, "zarr, by the listing"
    read = anndata.read_zarr(path)
    assert set(read.uns) == {n.split("/")[1] for n in nodes if n.startswith("uns/")} and read.shape == (200, 20), "AnnData"
    assert not zarr_open.listing_scrambled(listing(path)), "the order of the listing"


def others(path):
    return {k: v for k, v in listing(path).items() if not k.startswith("uns/annzarro")}


@pytest.mark.parametrize("place", PLACES)
def test_every_reader_opens_a_dataset_after_each_change_of_its_panel_sets(store, place):
    put(store, _uns_at(place))
    everybody_reads(store)
    before = others(store)
    for change in (lambda: dps.save_set(store, "one", SET), lambda: dps.save_set(store, "two", SET, default=True),
                   lambda: dps.save_set(store, "one", {**SET, "description": "other words"}, overwrite=True), lambda: dps.set_default(store, None),
                   lambda: dps.delete_set(store, "one"), lambda: dps.delete_set(store, "two")):
        change()
        everybody_reads(store)
        assert others(store) == before


@pytest.mark.parametrize("fmt", FORMATS, indirect=True)
@pytest.mark.parametrize("kind", ["groups"], indirect=True)
def test_a_save_keeps_every_entry_whatever_order_it_finds(store):
    before = others(store)
    for seed in range(12):
        put(store, lambda nodes, seed=seed: random.Random(seed).sample(nodes, len(nodes)))
        dps.save_set(store, "one", SET, overwrite=True)
        everybody_reads(store)
        assert others(store) == before


@pytest.mark.parametrize("change", ["nothing new", "a set", "a deleted set"])
def test_the_next_change_puts_a_hard_order_right(store, change):
    dps.save_set(store, "one", SET)
    put(store, _hard)
    entries = listing(store)
    assert zarr_open.listing_scrambled(entries)
    if change == "nothing new":
        dps._patch_listing(store, 2 if _file(store).endswith(".zmetadata") else 3)
        assert listing(store) == entries
    elif change == "a set":
        dps.save_set(store, "two", SET)
    else:
        dps.delete_set(store, "one")
    everybody_reads(store)


def _contents(path):
    out = {}
    for here, _, files in os.walk(path):
        for name in files:
            with open(os.path.join(here, name), "rb") as handle:
                out[os.path.relpath(os.path.join(here, name), path)] = handle.read()
    return out


def test_a_list_in_a_hard_order_that_another_program_wrote_opens_with_every_member(store):
    """``uns`` with groups: zarr 3.0 to 3.3 alone does not open it; with arrays only, it opens and lacks one without a word."""
    put(store, _hard)
    assert zarr_open.listing_scrambled(listing(store)) and not any("annzarro" in key for key in listing(store))
    assert _tree(zarr_open.open_group(store)) == _on_disk(store)


def test_reading_a_list_in_a_hard_order_changes_no_file_and_says_so_once(store, monkeypatch, caplog):
    monkeypatch.setattr(zarr_open, "listing_bug_possible", lambda: zarr_compat.ZARR_V3)
    zarr_open._reset_for_tests()
    put(store, _hard)
    assert zarr_open.listing_scrambled(listing(store))
    before = _contents(store)
    caplog.set_level(logging.WARNING, logger="annzarro.core.zarr_open")
    for _ in range(3):
        assert _tree(zarr_open.open_group(store)) == _on_disk(store)
    assert _contents(store) == before
    said = [r.getMessage() for r in caplog.records if r.name == "annzarro.core.zarr_open"]
    assert len(said) == (1 if zarr_compat.ZARR_V3 else 0) and all("in order" in text and store in text for text in said), said
    zarr_open._reset_for_tests()


def test_a_dataset_consolidated_anew_by_zarr_stays_readable_after_the_next_set(store, fmt):
    dps.save_set(store, "one", SET)
    put(store, _hard)
    zarr.consolidate_metadata(store, **({"zarr_format": fmt} if zarr_compat.ZARR_V3 else {}))
    everybody_reads(store)
    put(store, _uns_at("first"))
    dps.save_set(store, "two", SET)
    everybody_reads(store)


#: Names that a sort without regard to case, or to signs that look alike, takes for one: the second pair is the micro sign and the Greek letter.
ALIKE = {"case": ("Aging_Time", "Aging_time"), "signs": ("\u00b5g", "\u03bcg")}


def _by_turns(names):
    """The members of the two columns by turns, as such a sort leaves them."""
    def order(nodes):
        ours = [n for n in nodes if n.startswith(tuple(f"obs/{name}/" for name in names))]
        return [n for n in nodes if n not in ours] + sorted(ours, key=lambda n: (n.rsplit("/", 1)[1], n))
    return order


@pytest.mark.parametrize("names", ALIKE.values(), ids=ALIKE)
@pytest.mark.parametrize("order", ["zarr", "by turns"])
def test_two_names_that_are_nearly_alike_keep_their_members(tmp_path, fmt, order, names):
    """Whether zarr itself writes such a listing in a hard order is its own matter and differs by version; by turns it is hard for certain."""
    (tmp_path / names[0]).mkdir()
    if (tmp_path / names[1]).exists():
        pytest.skip("this disk does not tell the two names apart")
    path = str(tmp_path / "a.zarr")
    write(path, fmt, UNS["groups"], names)
    if order == "by turns":
        put(path, _by_turns(names))
        assert zarr_open.listing_scrambled(listing(path))
    nodes, before, files = _on_disk(path), others(path), _contents(path)
    assert {f"obs/{name}/{part}" for name in names for part in ("categories", "codes")} <= nodes
    assert _tree(zarr_open.open_group(path)) == nodes
    assert _contents(path) == files
    dps.save_set(path, "one", SET)
    everybody_reads(path)
    assert others(path) == before
    read = anndata.read_zarr(path).obs
    assert [str(read[name].iloc[1]) for name in names] == ["01", "11"]


@pytest.mark.parametrize("place", ["first", "hard"])
def test_what_annotate_adds_is_read_by_everybody_for_zarr_writes_the_whole_listing(store, place):
    put(store, _hard if place == "hard" else _uns_at(place))
    dataset_annotate.annotate_store(store, {"title": "Made up"}, None)
    everybody_reads(store)
    assert any(key.startswith("uns/annzarro/title") for key in listing(store))
