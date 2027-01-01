"""What a dataset holds is told again as soon as its disk answers: a look that failed is not kept."""
import os
import shutil

import pytest

from annzarro.server.core import create_app

FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "fixture_small.zarr")


@pytest.mark.parametrize("turn", range(3))
def test_the_details_are_told_once_a_file_can_be_read_again(tmp_path, turn):
    """A user opens the details while one file of the dataset cannot be read; then it can, and nothing else has changed."""
    store = tmp_path / "data" / "x.zarr"
    shutil.copytree(FIXTURE, store)
    page = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(tmp_path / "data")}).test_client()

    def details():
        return page.get("/api/v1/datasets/details", query_string={"path": str(store)}).get_json()
    files = [os.path.join(folder, name) for folder, _, names in os.walk(store) for name in names if name in (".zattrs", ".zmetadata", ".zgroup")]
    for name in files:
        os.chmod(name, 0)
    if any(os.access(name, os.R_OK) for name in files):
        pytest.skip("this account reads every file")
    assert details()["error"], "the case"
    for name in files:
        os.chmod(name, 0o600)
    said = details()
    assert said["error"] is None and said["cells"]
