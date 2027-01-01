"""A grouping by a column whose folder is not on disk is refused with words, as the column's own reading is: the groups were made of fill values."""
import shutil

import pytest
import zarr

from annzarro.core import zarr_reader
from annzarro.core import subset as cell_subset
from annzarro.server.routes import cell_groups as route
from annzarro.server.core import create_app
from annzarro.tests.server.test_cell_groups_route import CELL_TYPE, data, grouping, layout, post  # noqa: F401  (data, layout: fixtures)


@pytest.mark.parametrize("column", [CELL_TYPE["key"], "score"])
def test_a_grouping_by_a_lost_column_is_refused(layout, tmp_path, column):  # noqa: F811
    copy = tmp_path / "data"
    shutil.copytree(layout / "data", copy)
    store = copy / "in.zarr"
    zarr.consolidate_metadata(str(store))
    shutil.rmtree(store / "obs" / column)
    zarr_reader.clear_cache()
    cell_subset.clear()
    route.CODES.clear()
    app = create_app({"TESTING": True, "data_dir": str(copy), "log_file": str(tmp_path / "t.log"), "refresh_min_interval_s": 0})
    said = post(app.test_client(), tmp_path, grouping([{"source": {"type": "obs", "key": column}, **({"binning": {"method": "equal_width", "bins": 4}} if column == "score" else {})}], want={"codes": True})).get_data(as_text=True)
    assert ("files are not there" if int(zarr.__version__.split(".")[0]) >= 3 else f"no obs column '{column}'") in said, said[:600]
