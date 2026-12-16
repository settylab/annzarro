"""A store whose categorical columns have more categories than colours (the many-colour-categories work).

One store, built the same way for every test that needs it:

- ``l3``: 79 categories with 79 stored colours (``uns/l3_colors``), the case a live dataset reported. Two categories
  share one colour exactly, and two more hold colours a hair apart.
- ``sub``: 447 categories with 447 stored colours, built from 60 hues, so many categories are alike.
- ``plain``: 70 categories and NO stored colours.
- ``few``: 5 categories with 5 stored colours, the unchanged case.

Category sizes fall with the rank (rank 0 is the largest); the stored code of rank r is not r (``CODE_OF_RANK``
permutes it), so a test that mixes codes up with ranks fails. ``SPEC`` says what every column holds.
"""
import numpy as np

from annzarro.core import zarr_reader
from annzarro.core import subset as cell_subset
from annzarro.server.core import create_app
from annzarro.tests import zarr_compat
from annzarro.tests.server.test_categorical_codes import _categorical, _frame
from annzarro.tests.zarr_compat import open_group, write_array

N_OBS = 2400


def _hex(r, g, b):
    return "#%02x%02x%02x" % (r, g, b)


def _hue(i, n):
    """A distinct saturated colour for slot ``i`` of ``n`` (HSV with value and saturation fixed)."""
    import colorsys
    r, g, b = colorsys.hsv_to_rgb((i / n) % 1.0, 0.65, 0.85)
    return _hex(round(r * 255), round(g * 255), round(b * 255))


def _sizes(k):
    """Cells of the category at rank r (strictly falling until 1): 1 + 200 // (r + 1), made unique by rank."""
    return [1 + 200 // (r + 1) for r in range(k)]


def _l3_colours_by_rank():
    cols = [_hue(r, 79) for r in range(79)]
    cols[10] = cols[3]                                   # identical to rank 3
    r, g, b = (int(cols[20][i:i + 2], 16) for i in (1, 3, 5))
    cols[21] = _hex(r, g, min(255, b + 1))               # one step from rank 20
    return cols


def _sub_colours_by_rank():
    return [_hue(r % 60, 60) for r in range(447)]        # ranks r and r + 60 share a colour exactly


COLUMNS = {
    "l3": {"n": 79, "colours": _l3_colours_by_rank()},
    "sub": {"n": 447, "colours": _sub_colours_by_rank()},
    "plain": {"n": 70, "colours": None},
    "few": {"n": 5, "colours": [_hue(r, 5) for r in range(5)]},
}


def _code_of_rank(sizes, seed):
    """The stored code of each rank: a fixed shuffle, so rank and code differ, except that categories of one size
    rank by code (the server's tie rule), so within a run of equal sizes the codes ascend."""
    codes = np.random.default_rng(seed).permutation(len(sizes)).tolist()
    start = 0
    for r in range(1, len(sizes) + 1):
        if r == len(sizes) or sizes[r] != sizes[start]:
            codes[start:r] = sorted(codes[start:r])
            start = r
    return codes


for _i, (_name, _c) in enumerate(COLUMNS.items()):
    _c["sizes"] = _sizes(_c["n"])
    _c["sizes"][0] += N_OBS - sum(_c["sizes"])           # the largest category takes the rest: N_OBS cells in all
    _c["code_of_rank"] = _code_of_rank(_c["sizes"], 100 + _i)
    assert _c["sizes"][0] > _c["sizes"][1] and sum(_c["sizes"]) == N_OBS
    # stored colours are written by CODE (uns/<col>_colors[code] colours category code)
    if _c["colours"] is not None:
        by_code = [None] * _c["n"]
        for _r, _code in enumerate(_c["code_of_rank"]):
            by_code[_code] = _c["colours"][_r]
        _c["colours_by_code"] = by_code


def build(tmp_path, genes=False):
    """``(client, dataset path)`` of the store, under ``tmp_path``. With ``genes`` the store has N_OBS genes whose ``var`` holds
    the same columns (a Gene Plot coloured by one) and a ``varm/X_gene`` embedding; without, three genes and no var column."""
    path = str(tmp_path / "data" / "colours.zarr")
    root = open_group(path)
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    x = write_array(root, "X", np.zeros((N_OBS, N_OBS if genes else 3), dtype=np.float32))
    x.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
    rng = np.random.default_rng(7)

    def obs(g):
        for name, c in COLUMNS.items():
            codes = np.concatenate([np.full(size, code) for size, code in zip(c["sizes"], c["code_of_rank"])])
            _categorical(g, name, rng.permutation(codes), [f"{name}-{k:03d}" for k in range(c["n"])])

    _frame(root, "obs", [f"c{i}" for i in range(N_OBS)], obs)
    _frame(root, "var", [f"g{i}" for i in range(N_OBS)] if genes else [f"g{i}" for i in range(3)], obs if genes else (lambda g: None))
    write_array(root.require_group("obsm"), "X_umap", rng.normal(size=(N_OBS, 2)).astype(np.float32))
    if genes:
        write_array(root.require_group("varm"), "X_gene", np.random.default_rng(3).normal(size=(N_OBS, 2)).astype(np.float32))
    uns = root.require_group("uns")
    for name, c in COLUMNS.items():
        if c["colours"] is not None:
            zarr_compat.write_array(uns, f"{name}_colors", np.array(c["colours_by_code"]))
    config = {"TESTING": True, "data_dir": str(tmp_path / "data"),
              "log_file": str(tmp_path / "t.log"), "auth_enabled": False}
    return create_app(config).test_client(), path


def clear():
    zarr_reader.clear_cache()
    cell_subset.clear()
