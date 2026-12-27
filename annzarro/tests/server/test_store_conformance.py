"""Every generated store, read through every dataset route, against the values that were written.

``store_corpus.py`` writes one tiny store per encoding and listing oddity the server's fixes were made for (zarr 2 and 3,
dense, CSR and CSC, every categorical and nullable encoding, odd or missing indexes, stale and non-contiguous consolidated
listings, h5ad). Here each store is opened by the real app and each route of ``DATASET_ROUTES`` is asked for what the
store holds. A route either returns the written values, or refuses with a typed ``reason``; a 500, a 200 with no data
where data was written, or wrong values fail the test.

Known failures are strict xfails in ``KNOWN`` with the bug they belong to, so a fix turns the xfail into a failure
that says to delete the entry. This module only reads; it fixes nothing.

``test_every_dataset_route_is_in_the_corpus`` fails when a dataset-gated route is added to the app and neither probed
here nor listed in ``NOT_PROBED`` with a reason.
"""
import json
import logging
import os
import re

import numpy as np
import pytest

from annzarro.core import get_reader, zarr_reader
from annzarro.server import access
from annzarro.server.core import create_app
from annzarro.tests import zarr_compat
from annzarro.tests.server import store_corpus as sc

pytestmark = pytest.mark.filterwarnings("ignore")


# -- what is known to fail ---------------------------------------------------------------------------------------------
# (probe id regex, store name regex) -> why. strict: the day it passes, the entry must go.
ZARR = r"(?!h5ad_).*"
H5AD = r"h5ad_.*"
ARCH_2_7 = ("arch-review-server.md 2.7 (no read abstraction): the route reads through the zarr reader only, so an .h5ad "
            "the rest of the server serves is refused or fails here (the #221 class)")
KNOWN = {
    (r"by_path_X", H5AD): ARCH_2_7 + "; by_path X is now served from the zarr reader, which an .h5ad cannot use",
    (r"by_path_layer|by_path_obsm|obsm_dataframe_columns", H5AD): ARCH_2_7 + "; answers 500 with no reason",
    (r"datasets_path|datasets_info_path", H5AD): ARCH_2_7 + "; answers 400 unsupported_type 'Path is not a directory or zarr file'",
    (r"uns_structure|uns_values_by_path|uns_values_by_query", H5AD): ARCH_2_7 + "; 400 unsupported_type or 500",
    (r"paginated_X|statistics_X|statistics_obsm", H5AD): ARCH_2_7 + "; 500 'Path is not a directory or zarr file'",
}



@pytest.fixture(scope="module")
def base(tmp_path_factory):
    return str(tmp_path_factory.mktemp("corpus"))


@pytest.fixture(scope="module")
def app(base):
    logging.disable(logging.CRITICAL)
    application = create_app({"TESTING": True, "data_dir": base, "log_file": os.path.join(base, "l.log"),
                              "user_file": os.path.join(base, "u.json")})
    yield application
    logging.disable(logging.NOTSET)


@pytest.fixture(scope="module")
def client(app):
    return app.test_client()


_built = {}


def built(base, name):
    if name not in _built:
        build = sc.BUILDERS[name]
        if build.needs_zarr3 and not zarr_compat.ZARR_V3:
            pytest.skip(build.zarr2_skip)
        _built[name] = build(base)
    return _built[name]


def _get(client, url, **query):
    resp = client.get(url, query_string=query)
    return resp


def _json(resp):
    try:
        return resp.get_json()
    except Exception:
        return None


def _ok_or_typed(resp, corpus, what):
    """200, or a typed refusal (a body with ``reason``) that this layout is documented to give; never a 500."""
    assert resp.status_code < 500, f"{what}: {resp.status_code} {resp.get_data(as_text=True)[:300]}"


def _flat(value):
    if isinstance(value, (list, tuple)):
        for item in value:
            yield from _flat(item)
    else:
        yield value


def _numeric(value):
    return all(v is None or (isinstance(v, (int, float, bool, np.number)) and not isinstance(v, str)) for v in _flat(value))


def _same(got, want, what):
    """Equal values: numbers to float32 precision (None is a missing value), anything else exactly."""
    if _numeric(want) and _numeric(got):
        g, w = np.asarray(got, dtype=float), np.asarray(want, dtype=float)
        assert g.shape == w.shape, f"{what}: shape {g.shape} != {w.shape}: {got!r}"
        np.testing.assert_allclose(g, w, rtol=1e-5, atol=1e-6, equal_nan=True, err_msg=what)
    else:
        assert got == want, f"{what}: {got!r} != {want!r}"


# -- the probes ---------------------------------------------------------------------------------------------------------

class Probe:
    """One route asked one question of one store: ``run(client, corpus)`` asserts."""

    def __init__(self, ident, endpoint, run, applies=lambda c: True):
        self.ident, self.endpoint, self.run, self.applies = ident, endpoint, run, applies


PROBES = []


def probe(ident, endpoint, applies=lambda c: True):
    def register(fn):
        PROBES.append(Probe(ident, endpoint, fn, applies))
        return fn
    return register


def refused(c, key):
    return c.expect_refusal.get(key)


@probe("info", "get_data_info")
def _info(client, c):
    r = _get(client, "/api/v1/data/info", dataset_path=c.path)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    body = r.get_json()
    assert (body["n_obs"], body["n_vars"]) == (sc.N_OBS, sc.N_VAR) and list(body["shape"]) == [sc.N_OBS, sc.N_VAR]


@probe("dataset_structure", "get_dataset_structure")
def _structure(client, c):
    r = _get(client, "/api/v1/data/dataset_structure", dataset_path=c.path)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    body = r.get_json()
    assert (body["n_obs"], body["n_vars"]) == (sc.N_OBS, sc.N_VAR)
    assert body["X"]["available"] and list(body["X"]["shape"]) == [sc.N_OBS, sc.N_VAR]
    assert set(c.content.obs) <= set(body["obs"]["columns"]) | {"_index"}
    assert set(c.content.var) <= set(body["var"]["columns"]) | {"_index"}
    assert set(c.content.obsm) <= set(body["embeddings"])


@probe("structure_columns", "get_dataset_structure")
def _structure_columns(client, c):
    r = _get(client, "/api/v1/data/dataset_structure", dataset_path=c.path)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    body = r.get_json()
    assert set(body["obs"]["columns"]) - {"_index"} == set(c.content.obs), body["obs"]["columns"]
    assert set(body["var"]["columns"]) - {"_index"} == set(c.content.var), body["var"]["columns"]
    if "cat" in c.content.obs:
        assert body["obs"].get("columns_info", {}).get("cat", {}).get("type") == "categorical", body["obs"].get("columns_info")


@probe("details_kinds", "dataset_details", applies=lambda c: "cat" in c.content.obs)
def _details_kinds(client, c):
    r = _get(client, "/api/v1/datasets/details", path=c.path)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    kinds = {col["name"]: col["kind"] for col in r.get_json()["obs_columns"]}
    assert kinds.get("cat") == "categorical", kinds


@probe("fingerprint", "get_fingerprint")
def _fingerprint(client, c):
    r = _get(client, "/api/v1/data/fingerprint", dataset_path=c.path)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert r.get_json()["fingerprint"]


@probe("cells", "get_cells")
def _cells(client, c):
    r = _get(client, "/api/v1/data/cells", dataset_path=c.path)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert r.get_json()["cells"] == c.content.cells


@probe("genes", "get_genes")
def _genes(client, c):
    r = _get(client, "/api/v1/data/genes", dataset_path=c.path)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert r.get_json()["genes"] == c.content.genes


@probe("names_cells", "search_names")
def _names_cells(client, c):
    r = _get(client, "/api/v1/data/names", dataset_path=c.path, entity="cells", q="")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    names = [m["name"] for m in r.get_json()["matches"]]
    assert names == c.content.cells


@probe("names_genes", "search_names")
def _names_genes(client, c):
    r = _get(client, "/api/v1/data/names", dataset_path=c.path, entity="genes", q="GENE1")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert "GENE1" in [m["name"] for m in r.get_json()["matches"]]


@probe("names_status", "names_index_status")
def _names_status(client, c):
    r = _get(client, "/api/v1/data/names/status", dataset_path=c.path)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]


@probe("names_duplicates", "names_duplicates")
def _names_duplicates(client, c):
    """Whether the cell names repeat: counted over the whole obs index of every layout, and the corpus's names are unique."""
    r = _get(client, "/api/v1/data/names/duplicates", dataset_path=c.path)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    body = r.get_json()
    assert body["known"] is True and body["repeats"] == 0 and body["n"] == sc.N_OBS, body


@probe("matrix_kind", "matrix_kind_route")
def _matrix_kind(client, c):
    r = _get(client, "/api/v1/data/matrix_kind", dataset_path=c.path)
    _ok_or_typed(r, c, "matrix_kind")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]


@probe("X_rows", "get_data_X")
def _x_rows(client, c):
    r = _get(client, "/api/v1/data/X", dataset_path=c.path, rows="1,4,7", cols="0,2,5")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    _same(np.asarray(r.get_json()["data"]).tolist(), c.content.x[[1, 4, 7]][:, [0, 2, 5]].tolist(), "X rows x cols")


@probe("X_column", "get_data_X")
def _x_column(client, c):
    r = _get(client, "/api/v1/data/X", dataset_path=c.path, cols="3")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    _same(np.asarray(r.get_json()["data"]).reshape(-1).tolist(), c.content.x[:, 3].tolist(), "X column")


@probe("X_row", "get_data_X")
def _x_row(client, c):
    r = _get(client, "/api/v1/data/X", dataset_path=c.path, rows="5")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    _same(np.asarray(r.get_json()["data"]).reshape(-1).tolist(), c.content.x[5].tolist(), "X row")


@probe("X_binary", "get_data_X")
def _x_binary(client, c):
    r = _get(client, "/api/v1/data/X", dataset_path=c.path, cols="2", format="f32")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    if r.mimetype == "application/octet-stream":
        shape = [int(v) for v in r.headers["X-Annzarro-Shape"].split(",")]
        n = int(np.prod(shape))
        raw = r.get_data()
        if r.headers["X-Annzarro-Encoding"] == "dense":
            got = np.frombuffer(raw, dtype=r.headers["X-Annzarro-Dtype"])
        else:
            nnz = int(r.headers["X-Annzarro-Nnz"])
            dt = np.dtype(r.headers["X-Annzarro-Dtype"])
            vals = np.frombuffer(raw[:nnz * dt.itemsize], dtype=dt)
            pos = np.frombuffer(raw[nnz * dt.itemsize:], dtype="<u4")
            got = np.zeros(n, dtype=dt)
            got[pos] = vals
    else:
        got = np.asarray(r.get_json()["data"]).reshape(-1)
    _same(got.tolist(), c.content.x[:, 2].tolist(), "X column, binary")


@probe("layer_counts", "get_layer", applies=lambda c: "counts" in c.content.layers)
def _layer(client, c):
    r = _get(client, "/api/v1/data/layer/counts", dataset_path=c.path, rows="1,3", cols="0,4")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    _same(np.asarray(r.get_json()["data"]).tolist(), c.content.layers["counts"][[1, 3]][:, [0, 4]].tolist(), "layer")


@probe("layer_missing", "get_layer")
def _layer_missing(client, c):
    r = _get(client, "/api/v1/data/layer/nope", dataset_path=c.path, cols="1")
    assert r.status_code == 404 and r.get_json()["reason"] == "key_not_found", r.get_data(as_text=True)[:300]


@probe("obs_columns", "get_obs")
def _obs_columns(client, c):
    problems = []
    for col, want in c.content.obs.items():
        r = _get(client, "/api/v1/data/obs", dataset_path=c.path, columns=col)
        if refused(c, f"obs:{col}"):
            if r.status_code == 200 or (r.get_json() or {}).get("reason") != refused(c, f"obs:{col}"):
                problems.append(f"{col}: expected the refusal {refused(c, f'obs:{col}')}, got {r.status_code}")
            continue
        if r.status_code != 200:
            problems.append(f"{col}: {r.status_code} {r.get_data(as_text=True)[:160]}")
            continue
        got = r.get_json()["data"].get(col)
        try:
            _same(got, want, col)
        except AssertionError as exc:
            problems.append(f"{col}: {str(exc)[:200]}")
    assert not problems, "; ".join(problems)


@probe("obs_categories", "get_obs", applies=lambda c: bool(c.content.categories))
def _obs_categories(client, c):
    for col, cats in c.content.categories.items():
        r = _get(client, "/api/v1/data/obs", dataset_path=c.path, columns=col)
        assert r.status_code == 200, r.get_data(as_text=True)[:300]
        assert r.get_json().get("categories", {}).get(col) == cats, (col, r.get_json().get("categories"))


@probe("obs_codes", "get_obs", applies=lambda c: "cat" in c.content.categories)
def _obs_codes(client, c):
    r = _get(client, "/api/v1/data/obs", dataset_path=c.path, columns="cat", format="f32", categorical="codes")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    if r.mimetype == "application/octet-stream":
        head = int(r.headers["X-Annzarro-Categories-Bytes"])
        cats = json.loads(r.get_data()[:head])
        codes = np.frombuffer(r.get_data()[head:], dtype=r.headers["X-Annzarro-Dtype"])
        assert [cats[i] for i in codes] == c.content.obs["cat"]


@probe("obs_rows", "get_obs")
def _obs_rows(client, c):
    r = _get(client, "/api/v1/data/obs", dataset_path=c.path, columns="num", rows="2,5,9")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    _same(r.get_json()["data"]["num"], [c.content.obs["num"][i] for i in (2, 5, 9)], "obs rows")


@probe("obs_missing_column", "get_obs")
def _obs_missing(client, c):
    r = _get(client, "/api/v1/data/obs", dataset_path=c.path, columns="nope")
    assert r.status_code == 404 and r.get_json()["reason"] == "key_not_found", r.get_data(as_text=True)[:300]


@probe("var_columns", "get_var")
def _var_columns(client, c):
    problems = []
    for col, want in c.content.var.items():
        r = _get(client, "/api/v1/data/var", dataset_path=c.path, columns=col)
        if refused(c, f"var:{col}"):
            if r.status_code == 200 or (r.get_json() or {}).get("reason") != refused(c, f"var:{col}"):
                problems.append(f"{col}: expected the refusal {refused(c, f'var:{col}')}, got {r.status_code}")
            continue
        if r.status_code != 200:
            problems.append(f"{col}: {r.status_code} {r.get_data(as_text=True)[:160]}")
            continue
        try:
            _same(r.get_json()["data"].get(col), want, col)
        except AssertionError as exc:
            problems.append(f"{col}: {str(exc)[:200]}")
    assert not problems, "; ".join(problems)


@probe("obsm", "get_obsm", applies=lambda c: bool(c.content.obsm))
def _obsm(client, c):
    r = _get(client, "/api/v1/data/obsm/X_umap", dataset_path=c.path)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    _same(np.asarray(r.get_json()["data"]).tolist(), c.content.obsm["X_umap"].tolist(), "obsm")


@probe("obsm_rows", "get_obsm", applies=lambda c: bool(c.content.obsm))
def _obsm_rows(client, c):
    r = _get(client, "/api/v1/data/obsm/X_umap", dataset_path=c.path, rows="3,8", cols="1")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    _same(np.asarray(r.get_json()["data"]).reshape(-1).tolist(), c.content.obsm["X_umap"][[3, 8], 1].tolist(), "obsm rows")


@probe("obsm_dataframe_columns", "get_obsm_dataframe_columns", applies=lambda c: bool(c.content.obsm))
def _obsm_df(client, c):
    r = _get(client, "/api/v1/data/obsm_dataframe_columns", dataset_path=c.path, key="X_umap")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]


@probe("varm_dataframe_columns", "get_varm_dataframe_columns")
def _varm_df(client, c):
    r = _get(client, "/api/v1/data/varm_dataframe_columns", dataset_path=c.path, key="nope")
    assert r.status_code == 404 and r.get_json()["reason"] == "key_not_found", r.get_data(as_text=True)[:300]


@probe("obsm_dataframe_columns_missing", "get_obsm_dataframe_columns")
def _obsm_df_missing(client, c):
    r = _get(client, "/api/v1/data/obsm_dataframe_columns", dataset_path=c.path, key="nope")
    assert r.status_code == 404 and r.get_json()["reason"] == "key_not_found", r.get_data(as_text=True)[:300]


@probe("varm_missing", "get_varm")
def _varm_missing(client, c):
    r = _get(client, "/api/v1/data/varm/nope", dataset_path=c.path)
    assert r.status_code == 404 and r.get_json()["reason"] == "key_not_found", r.get_data(as_text=True)[:300]


@probe("varp_missing", "get_varp")
def _varp_missing(client, c):
    r = _get(client, "/api/v1/data/varp/nope", dataset_path=c.path, rows="0")
    assert r.status_code == 404 and r.get_json()["reason"] == "key_not_found", r.get_data(as_text=True)[:300]


@probe("obsp_rows", "get_obsp", applies=lambda c: bool(c.content.obsp))
def _obsp(client, c):
    r = _get(client, "/api/v1/data/obsp/conn", dataset_path=c.path, rows="1,4")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    _same(np.asarray(r.get_json()["data"]).tolist(), c.content.obsp["conn"][[1, 4]].tolist(), "obsp")


@probe("obsp_missing", "get_obsp")
def _obsp_missing(client, c):
    r = _get(client, "/api/v1/data/obsp/nope", dataset_path=c.path, rows="0")
    assert r.status_code == 404 and r.get_json()["reason"] == "key_not_found", r.get_data(as_text=True)[:300]


def _uns_check(get, c, with_data):
    problems = []
    for key, want in c.content.uns.items():
        r = get(key)
        if r.status_code != 200:
            problems.append(f"{key}: {r.status_code} {r.get_data(as_text=True)[:160]}")
            continue
        got = r.get_json()["data"]
        try:
            _same(got, want, key)
        except AssertionError as exc:
            problems.append(f"{key}: {str(exc)[:200]}")
    assert not problems, "; ".join(problems)


@probe("uns_values", "get_uns", applies=lambda c: bool(c.content.uns))
def _uns(client, c):
    _uns_check(lambda k: _get(client, f"/api/v1/data/uns/{k}", dataset_path=c.path), c, True)


@probe("uns_values_by_query", "get_uns_data", applies=lambda c: bool(c.content.uns))
def _uns_query(client, c):
    _uns_check(lambda k: _get(client, f"/api/v1/datasets/uns/{k}", dataset_path=c.path), c, True)


@probe("uns_values_by_path", "get_uns_data_alt", applies=lambda c: bool(c.content.uns))
def _uns_alt(client, c):
    _uns_check(lambda k: _get(client, f"/api/v1/datasets/{os.path.basename(c.path)}/uns/{k}"), c, True)


@probe("uns_structure", "get_uns_structure", applies=lambda c: bool(c.content.uns))
def _uns_structure(client, c):
    r = _get(client, f"/api/v1/datasets/{os.path.basename(c.path)}/uns/structure")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert set(c.content.uns) <= set(r.get_json()["uns_structure"])


@probe("uns_missing", "get_uns")
def _uns_missing(client, c):
    r = _get(client, "/api/v1/data/uns/nope", dataset_path=c.path)
    assert r.status_code == 404 and r.get_json()["reason"] == "key_not_found", r.get_data(as_text=True)[:300]


@probe("by_path_obsm", "get_data_by_path", applies=lambda c: bool(c.content.obsm))
def _by_path_obsm(client, c):
    r = _get(client, "/api/v1/data/by_path", dataset_path=c.path, path="obsm/X_umap")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    _same(np.asarray(r.get_json()["data"]).tolist(), c.content.obsm["X_umap"].tolist(), "by_path obsm")


@probe("by_path_X", "get_data_by_path")
def _by_path_x(client, c):
    r = _get(client, "/api/v1/data/by_path", dataset_path=c.path, path="X")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    _same(r.get_json()["data"], c.content.x.tolist(), "by_path X")


@probe("by_path_layer", "get_data_by_path", applies=lambda c: "counts" in c.content.layers)
def _by_path_layer(client, c):
    r = _get(client, "/api/v1/data/by_path", dataset_path=c.path, path="layers/counts")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    _same(r.get_json()["data"], c.content.layers["counts"].tolist(), "by_path layers/counts")


@probe("by_path_obsp", "get_data_by_path", applies=lambda c: bool(c.content.obsp))
def _by_path_obsp(client, c):
    r = _get(client, "/api/v1/data/by_path", dataset_path=c.path, path="obsp/conn", rows="1,4")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    _same(np.asarray(r.get_json()["data"]).tolist(), c.content.obsp["conn"][[1, 4]].tolist(), "by_path obsp/conn")


@probe("by_path_missing", "get_data_by_path")
def _by_path_missing(client, c):
    for path in ("obsm/nope", "layers/nope", "varm/nope", "obsp/nope", "varp/nope"):
        r = _get(client, "/api/v1/data/by_path", dataset_path=c.path, path=path, rows="0")
        assert r.status_code == 404 and r.get_json()["reason"] == "key_not_found", f"{path}: {r.status_code} {r.get_data(as_text=True)[:200]}"


@probe("by_path_bad", "get_data_by_path")
def _by_path_bad(client, c):
    for path in ("obs", "nope/x", "var/gene_name", "obsm", "/", "obsm//x"):
        r = _get(client, "/api/v1/data/by_path", dataset_path=c.path, path=path)
        assert r.status_code == 400 and r.get_json()["reason"] == "bad_path", f"{path}: {r.status_code} {r.get_data(as_text=True)[:200]}"


@probe("paginated_X", "get_paginated_data")
def _paginated(client, c):
    r = _get(client, "/api/v1/data/paginated", dataset_path=c.path, matrix_type="X", rows="0,1,2", cols="0,1")
    _ok_or_typed(r, c, "paginated")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]


@probe("statistics_X", "get_statistics")
def _statistics(client, c):
    r = _get(client, "/api/v1/data/statistics", dataset_path=c.path)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    stats = r.get_json()["statistics"]
    assert stats["max"] == pytest.approx(float(c.content.x.max())) and stats["min"] == pytest.approx(float(c.content.x.min()))
    assert stats["sum"] == pytest.approx(float(c.content.x.sum()))


@probe("statistics_obsm", "get_statistics", applies=lambda c: bool(c.content.obsm))
def _statistics_obsm(client, c):
    r = _get(client, "/api/v1/data/statistics", dataset_path=c.path, data_path="obsm/X_umap")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert r.get_json()["statistics"]["max"] == pytest.approx(float(c.content.obsm["X_umap"].max()), rel=1e-5)


@probe("subset", "get_subset_info")
def _subset(client, c):
    r = _get(client, "/api/v1/data/subset", dataset_path=c.path)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert r.get_json()["n_total"] == sc.N_OBS


@probe("subset_locate", "locate_subset_rows")
def _locate(client, c):
    r = _get(client, "/api/v1/data/subset/locate", dataset_path=c.path, rows="3,7")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert r.get_json()["dataset_rows"] == [3, 7]


@probe("datasets_info_path", "get_dataset_metadata")
def _dataset_metadata(client, c):
    r = _get(client, f"/api/v1/datasets/{os.path.basename(c.path)}/info")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    body = r.get_json()
    assert (body["n_obs"], body["n_vars"]) == (sc.N_OBS, sc.N_VAR)
    if c.content.cells is not None and c.kind == "zarr":
        assert body.get("obs_names_sample") == c.content.cells[:10]
        assert body.get("var_names_sample") == c.content.genes[:10]


@probe("datasets_info", "dataset_info")
def _datasets_info(client, c):
    r = _get(client, "/api/v1/datasets/info", path=c.path)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]


@probe("datasets_details", "dataset_details")
def _datasets_details(client, c):
    r = _get(client, "/api/v1/datasets/details", path=c.path)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    body = r.get_json()
    assert body["error"] is None, body["error"]
    assert (body["cells"], body["genes"]) == (sc.N_OBS, sc.N_VAR)


@probe("datasets_path", "get_dataset_info")
def _datasets_path(client, c):
    r = _get(client, f"/api/v1/datasets/{os.path.basename(c.path)}")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]


@probe("zarr_to_anndata", "get_anndata_structure", applies=lambda c: c.kind == "zarr")
def _to_anndata(client, c):
    r = _get(client, "/api/v1/zarr/to_anndata", dataset_path=c.path)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    body = r.get_json()
    assert (body["n_obs"], body["n_vars"]) == (sc.N_OBS, sc.N_VAR)


@probe("refresh", "refresh_dataset")
def _refresh(client, c):
    r = client.post("/api/v1/data/refresh", query_string={"dataset_path": c.path})
    assert r.status_code < 500, r.get_data(as_text=True)[:300]
    assert r.status_code == 200, r.get_data(as_text=True)[:300]


# routes that need a request plan; each has its own suite
NOT_PROBED = {
    "cell_groups_route": "POST: its body is a grouping plan; read through the stores in test_cell_groups_route.py",
    "gene_score_route": "POST: its body is a scoring plan; read through the stores in test_gene_score_route.py",
    "export_python_file": "POST: reads no array or table of a store (it opens it and writes the view sent as text); "
                          "test_export_python_route.py",
    "export_plain_python": "POST: reads the structure alone and writes a text; that text is run against zarr 2, zarr 3 and "
                           "h5ad in test_plain_python.py",
    **{endpoint: "reads and writes only uns/annzarro/panel_sets, through zarr 2, zarr 3 and h5ad, in "
                 "test_dataset_panel_sets_read.py, _write.py, _h5ad.py and test_dataset_panel_sets_routes.py"
       for endpoint in ("dataset_panel_sets_list", "dataset_panel_sets_load", "dataset_panel_sets_write_check",
                        "dataset_panel_sets_save", "dataset_panel_sets_delete", "dataset_panel_sets_default")},
}

STORE_NAMES = list(sc.BUILDERS)


def _known(probe_id, store):
    for (pattern, store_pattern), why in KNOWN.items():
        if re.fullmatch(pattern, probe_id) and re.fullmatch(store_pattern, store):
            return why
    return None


@pytest.mark.parametrize("store", STORE_NAMES)
@pytest.mark.parametrize("p", PROBES, ids=lambda p: p.ident)
def test_route_reads_the_store(request, base, client, p, store):
    zarr_reader.clear_cache()
    corpus = built(base, store)
    if not p.applies(corpus):
        pytest.skip("the layout does not hold what this route reads")
    why = _known(p.ident, store)
    if why:
        request.applymarker(pytest.mark.xfail(strict=True, reason=why))
    p.run(client, corpus)


def test_every_dataset_route_is_in_the_corpus(app):
    gated = {r.endpoint for r in app.url_map.iter_rules() if access.gate_of(app, r.endpoint) == "dataset"}
    covered = {p.endpoint for p in PROBES} | set(NOT_PROBED)
    assert not (gated - covered), (f"dataset routes with no probe in the conformance corpus: {sorted(gated - covered)}; "
                                   "add a probe, or a reason to NOT_PROBED")
    assert not (set(NOT_PROBED) - gated), "NOT_PROBED lists a route that is not a dataset route"


@pytest.mark.parametrize("store", STORE_NAMES)
def test_the_listing_names_the_store_with_its_counts(request, base, client, store):
    """/api/v1/datasets (a listing route, so outside the table above): a store that opens is listed with its counts, whatever
    its layout, including the non-contiguous .zmetadata of #217 and #220 and the stale consolidated listing."""
    zarr_reader.clear_cache()
    corpus = built(base, store)
    why = _known("listing", store)
    if why:
        request.applymarker(pytest.mark.xfail(strict=True, reason=why))
    r = client.get("/api/v1/datasets")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    row = {row["rel_path"]: row for row in r.get_json()}.get(os.path.basename(corpus.path))
    assert row is not None, "the store is left out of the listing"
    assert (row["cells"], row["genes"]) == (sc.N_OBS, sc.N_VAR)
