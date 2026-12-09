"""Build test stores that carry panel sets in ``uns/annzarro/panel_sets``, in zarr format 2, zarr format 3 and h5ad.

The sets are written with plain zarr and h5py calls (what anndata does for a dict of strings), not with the code under
test, so the reader tests do not depend on the writer. Every store is a copy under ``tmp_path``; nothing here writes
into a committed fixture.
"""
import json
import os
import shutil

import pytest
import zarr

from annzarro.core import dataset_annotate
from annzarro.tests import zarr_compat
from annzarro.tests.core.h5ad_twin import h5ad_twin

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
ZARR3 = int(zarr.__version__.split(".")[0]) >= 3
KINDS = ["v2", pytest.param("v3", marks=pytest.mark.skipif(not ZARR3, reason="needs zarr >= 3")), "h5ad"]

#: A small set in the shape the browser saves: a layout of one open tile and one closed panel.
def sample_set(name="Overview", **extra):
    doc = {
        "name": name, "timestamp": "2026-12-09T10:00:00.000Z",
        "dataset": "/home/someone/private/pbmc.zarr", "datasetAbs": "/home/someone/private/pbmc.zarr", "datasetName": "PBMC",
        "owner": "someone", "created_at": "2026-12-09T10:00:00", "modified_at": "x", "modified_by": "someone",
        "isAutosave": False,
        "constants": {"focusedGene": "GENE000"},
        "panelConfigs": {"cell-plot-1": {"id": "cell-plot-1", "type": "cell-plot", "title": "UMAP", "config": {}}},
        "view": {
            "v": 2, "annzarro": "0.9.1", "constants": {"focusedGene": "GENE000"},
            "store": {"path": "pbmc.zarr", "abs": "/home/someone/private/pbmc.zarr", "name": "pbmc",
                      "fp": {"v": 1, "n_obs": 12, "n_var": 5, "cells": "c-digest", "genes": "g-digest", "data": "d-digest",
                             "meta": "m-digest", "fields": {"uns": "x"}}},
            "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-1"}], "controlState": {},
                       "panelConfigs": {"cell-plot-1": {"title": "UMAP"}, "gene-plot-2": {"title": "Gene"}}},
        },
    }
    doc.update(extra)
    return doc


def as_text(doc):
    return doc if isinstance(doc, str) else json.dumps(doc)


def store_copy(kind, tmp_path, name="s"):
    """A copy of the small fixture in ``kind`` (``v2``, ``v3`` or ``h5ad``) under ``tmp_path``; its path."""
    if kind == "v3":
        target = tmp_path / f"{name}.zarr"
        shutil.copytree(os.path.join(DATA, "fixture_small_v3.zarr"), target)
        return str(target)
    target = tmp_path / f"{name}.zarr"
    shutil.copytree(os.path.join(DATA, "fixture_small.zarr"), target)
    if kind == "h5ad":
        out = h5ad_twin(target, tmp_path / f"{name}.h5ad")
        shutil.rmtree(target)
        return out
    return str(target)


def open_rw(path):
    """The root of the local zarr store at ``path`` for a test's own edits: in its own format, never through a
    consolidated listing (a stale one would hide what the test just wrote)."""
    if ZARR3:
        return zarr.open_group(path, mode="r+", zarr_format=zarr_compat.store_format(path), use_consolidated=False)
    return zarr.open_group(path, mode="r+")


def _zarr_put(path, sets, default, version, marker):
    root = open_rw(path)
    uns = dataset_annotate._dict_group(root, "uns")
    group = dataset_annotate._dict_group(uns, "annzarro")
    if marker:
        dataset_annotate._put_text(group, "schema", "annzarro.dataset-info")
        dataset_annotate._put_text(group, "schema_version", marker)
    if sets is None:
        return
    panel_sets = dataset_annotate._dict_group(group, "panel_sets")
    if version is not None:
        dataset_annotate._put_text(panel_sets, "version", version)
    holder = dataset_annotate._dict_group(panel_sets, "sets")
    for key, doc in sets.items():
        dataset_annotate._put_text(holder, key, as_text(doc))
    if default is not None:
        dataset_annotate._put_text(panel_sets, "default", default)


def _h5_put(path, sets, default, version, marker):
    import h5py

    def put(group, name, text):
        ds = group.create_dataset(name, data=text, dtype=h5py.string_dtype())
        ds.attrs["encoding-type"] = "string"
        ds.attrs["encoding-version"] = "0.2.0"

    def sub(parent, name):
        group = parent.require_group(name)
        group.attrs["encoding-type"] = "dict"
        group.attrs["encoding-version"] = "0.1.0"
        return group

    with h5py.File(path, "r+") as fh:
        group = sub(sub(fh, "uns"), "annzarro")
        if marker:
            put(group, "schema", "annzarro.dataset-info")
            put(group, "schema_version", marker)
        if sets is None:
            return
        panel_sets = sub(group, "panel_sets")
        if version is not None:
            put(panel_sets, "version", version)
        holder = sub(panel_sets, "sets")
        for key, doc in sets.items():
            put(holder, key, as_text(doc))
        if default is not None:
            put(panel_sets, "default", default)


def make_store(kind, tmp_path, sets=None, default=None, version="1.0", marker="1.1", name="s"):
    """A store of ``kind`` carrying ``sets`` (``{key: document or JSON text}``; None: ``uns/annzarro`` without
    ``panel_sets``) and the ``default`` pointer. ``marker`` is the ``schema_version`` text (None: no marker)."""
    path = store_copy(kind, tmp_path, name)
    if kind != "h5ad" and zarr_compat.has_consolidated(path):
        zarr_compat.drop_consolidated(path)         # a copy of the fixture would carry a listing that the writes make stale
    (_h5_put if kind == "h5ad" else _zarr_put)(path, sets, default, version, marker)
    return path
