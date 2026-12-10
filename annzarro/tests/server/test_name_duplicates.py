"""
/api/v1/data/names/duplicates: whether the cell names shown repeat (colour audit, suspect 10). A name lookup takes the first cell of
a name, so with repeats the browser must say so, also for a dataset whose names it holds packed (too many to scan in the page).
"""
import os
import shutil

import numpy as np
import pytest

from annzarro.core import name_index
from annzarro.server.core import create_app

FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "fixture_small.zarr")


@pytest.fixture
def client_and_store(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    store = data_dir / "a.zarr"
    shutil.copytree(FIXTURE, store)
    name_index.clear()
    app = create_app({"TESTING": True, "DEBUG": False, "auth_enabled": False, "data_dir": str(data_dir)})
    yield app.test_client(), str(store)
    name_index.clear()


def test_count_repeats_over_lists_and_chunks():
    assert name_index.count_repeats(["a", "b", "c"]) == 0
    assert name_index.count_repeats(["a", "b", "a", "a"]) == 2
    joined = b"x\ny\nx"
    chunks = name_index.NameChunks([(joined, np.array([1, 1, 1])), ["y", "z"]])
    assert name_index.count_repeats(chunks) == 2       # the second x, and the y of the second chunk


def test_unique_names_report_none(client_and_store):
    client, store = client_and_store
    body = client.get("/api/v1/data/names/duplicates", query_string={"dataset_path": store}).get_json()
    assert body["known"] is True and body["repeats"] == 0 and body["n"] > 0


def test_repeating_names_are_counted_and_kept(client_and_store):
    client, store = client_and_store
    names = ["c1", "c2", "c1", "c1", "c3"]
    calls = []

    def loader(*a, **k):
        def load():
            calls.append(1)
            return names
        return load
    res = name_index.duplicate_names(store, None, loader())
    again = name_index.duplicate_names(store, None, loader())
    assert res == again == {"known": True, "repeats": 2, "n": 5}
    assert len(calls) == 1, "computed once per dataset state, then kept"


def test_too_many_names_are_not_scanned(monkeypatch, client_and_store):
    _, store = client_and_store
    monkeypatch.setattr(name_index, "DUP_SCAN_MAX", 3)
    got = name_index.duplicate_names(store, "k", lambda: ["a", "a", "a", "a"])
    assert got == {"known": False, "repeats": None, "n": 4}


def test_route_needs_a_dataset(client_and_store):
    client, _ = client_and_store
    assert client.get("/api/v1/data/names/duplicates").status_code == 400
