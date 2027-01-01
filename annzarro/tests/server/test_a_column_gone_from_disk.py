"""A column the store's consolidated metadata lists, whose folder is not on disk (a copy that stopped half way), is refused with words. zarr fills what
it does not find, so it read as zeros."""
import shutil

import anndata as ad
import numpy as np
import pandas as pd
import pytest
import zarr

from annzarro.core import get_reader
from annzarro.core.lost_arrays import LostArrayError
from annzarro.core.zarr_reader import StoreReadError, ZarrFormatError
from annzarro.server.core import create_app


LISTED = int(zarr.__version__.split(".")[0]) >= 3
#: zarr 2 reads no listing: it does not know of what is not there
WORDS = "files are not there" if LISTED else "olumn '"
needs_listing = pytest.mark.skipif(not LISTED, reason="zarr 2 reads no listing: a column that is not there is not known")


@pytest.fixture
def store(tmp_path):
    obs = pd.DataFrame({"num": np.arange(1, 7, dtype="float64"), "kind": pd.Categorical(list("aabbcc"))}, index=[f"c{i}" for i in range(6)])
    ad.AnnData(X=np.ones((6, 3), dtype="float32"), obs=obs).write_zarr(tmp_path / "s.zarr")
    zarr.consolidate_metadata(str(tmp_path / "s.zarr"))
    return tmp_path / "s.zarr"


def _ask(store, column, **more):
    app = create_app({"TESTING": True, "DEBUG": False, "auth_enabled": False, "data_dir": str(store.parent)})
    return app.test_client().get("/api/v1/data/obs", query_string={"dataset_path": str(store), "columns": column, **more})


@pytest.mark.parametrize("column, gone", [("num", "obs/num"), ("kind", "obs/kind"), ("kind", "obs/kind/codes")])
def test_the_values_are_refused_and_the_other_columns_read(store, column, gone):
    shutil.rmtree(store / gone)
    resp = _ask(store, column)
    assert resp.status_code >= 400 and WORDS in resp.get_json()["error"], (resp.status_code, resp.get_json())
    other = "kind" if column == "num" else "num"
    assert _ask(store, other).status_code == 200


@needs_listing
@pytest.mark.parametrize("read, column", [("get_obs_var_numeric", "num"), ("get_obs_var_codes", "kind"), ("get_category_labels", "kind")])
def test_the_other_readings_of_a_column_refuse_too(store, read, column):
    shutil.rmtree(store / "obs" / column)
    with pytest.raises((StoreReadError, LostArrayError), match="files are not there"):
        getattr(get_reader(str(store)), read)("cells", dataset_path=str(store), column_name=column)


@needs_listing
def test_names_whose_folder_is_gone_are_refused(store):
    shutil.rmtree(store / "obs" / "_index")
    with pytest.raises(ZarrFormatError, match="The names of the cells are not there"):
        get_reader(str(store)).get_obs_names(dataset_path=str(store))
