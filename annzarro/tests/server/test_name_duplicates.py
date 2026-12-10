"""
/api/v1/data/names/duplicates: whether the dataset's cell names repeat (colour audit, suspect 10). Counted ONCE for the whole obs index
(not per subset or part), under the read budget, from 64-bit hashes (no set of names), and kept on disk per dataset state.
"""
import os
import shutil

import numpy as np
import pytest

from annzarro.core import name_index, name_repeats
from annzarro.server.core import create_app

FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "fixture_small.zarr")


@pytest.fixture
def client_and_store(tmp_path, monkeypatch):
    monkeypatch.setenv("ANNZARRO_HOME", str(tmp_path / "home"))
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    store = data_dir / "a.zarr"
    shutil.copytree(FIXTURE, store)
    name_index.clear()
    app = create_app({"TESTING": True, "DEBUG": False, "auth_enabled": False, "data_dir": str(data_dir)})
    yield app.test_client(), str(store)
    name_index.clear()


def test_count_repeats_over_lists_and_chunks():
    assert name_repeats.count_repeats(["a", "b", "c"]) == 0
    assert name_repeats.count_repeats(["a", "b", "a", "a"]) == 2
    chunks = name_index.NameChunks([(b"x\ny\nx", np.array([1, 1, 1])), ["y", "z"]])
    assert name_repeats.count_repeats(chunks) == 2       # the second x, and the y of the second chunk
    assert name_repeats.count_repeats([]) == 0


def test_unique_names_report_none(client_and_store):
    client, store = client_and_store
    body = client.get("/api/v1/data/names/duplicates", query_string={"dataset_path": store}).get_json()
    assert body["known"] is True and body["repeats"] == 0 and body["n"] > 0 and body["limit"] == name_repeats.MAX_NAMES


def test_counted_once_and_kept_on_disk_per_dataset_state(client_and_store):
    _, store = client_and_store
    calls = []

    def load():
        calls.append(1)
        return ["c1", "c2", "c1", "c1", "c3"]
    first = name_repeats.repeats(store, load)
    again = name_repeats.repeats(store, load)
    assert first == again == {"known": True, "repeats": 2, "n": 5, "limit": name_repeats.MAX_NAMES}
    assert len(calls) == 1, "the names are read once; the second answer comes from the disk"
    assert os.path.exists(name_repeats._file(store))


def test_a_changed_dataset_is_counted_again(client_and_store):
    _, store = client_and_store
    calls = []

    def load():
        calls.append(1)
        return ["a", "a"]
    name_repeats.repeats(store, load)
    os.utime(os.path.join(store, ".zattrs") if os.path.exists(os.path.join(store, ".zattrs")) else os.path.join(store, "zarr.json"),
             (1, 1))
    name_repeats.repeats(store, load)
    assert len(calls) == 2


def test_too_many_names_are_not_checked_and_not_read(monkeypatch, client_and_store):
    _, store = client_and_store
    monkeypatch.setattr(name_repeats, "MAX_NAMES", 3)
    seen = []
    monkeypatch.setattr(name_repeats, "count_repeats", lambda source: seen.append(1) or 0)
    got = name_repeats.repeats(store, lambda: ["a", "a", "a", "a"])
    assert got == {"known": False, "repeats": None, "n": 4, "limit": 3}
    assert not seen, "above the cap nothing is counted"


def test_a_part_step_does_not_count_again(client_and_store):
    """The route has no subset: whatever subset the page has, the answer is the whole index's, from the one cache."""
    client, store = client_and_store
    a = client.get("/api/v1/data/names/duplicates", query_string={"dataset_path": store}).get_json()
    b = client.get("/api/v1/data/names/duplicates", query_string={"dataset_path": store, "subset": '{"n":5,"seed":1}'}).get_json()
    assert a == b


def test_route_needs_a_dataset(client_and_store):
    client, _ = client_and_store
    assert client.get("/api/v1/data/names/duplicates").status_code == 400


def test_two_requests_on_a_fresh_dataset_count_once(client_and_store):
    """A second tab asking while the first counts waits and reads its answer: the names are read once."""
    import threading
    import time
    _, store = client_and_store
    calls, out = [], []

    def slow():
        calls.append(1)
        time.sleep(0.3)
        return ["a", "b", "a"]
    threads = [threading.Thread(target=lambda: out.append(name_repeats.repeats(store, slow, n_hint=3))) for _ in range(3)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert len(calls) == 1 and out[0] == out[1] == out[2] and out[0]["repeats"] == 1


def test_the_budget_is_taken_before_a_plain_list_is_read(monkeypatch, client_and_store):
    from annzarro.core import read_guard
    _, store = client_and_store
    order = []
    real = read_guard.admit

    def admit(need):
        order.append(("admit", need))
        return real(need)
    monkeypatch.setattr(read_guard, "admit", admit)
    name_repeats.repeats(store, lambda: order.append(("read", 0)) or ["a", "b"], n_hint=2)
    assert [o[0] for o in order] == ["admit", "read"]


def test_a_known_size_above_the_cap_reads_nothing(monkeypatch, client_and_store):
    _, store = client_and_store
    monkeypatch.setattr(name_repeats, "MAX_NAMES", 3)
    got = name_repeats.repeats(store, lambda: (_ for _ in ()).throw(AssertionError("read")), n_hint=10)
    assert got["known"] is False and got["n"] == 10


def test_the_page_and_the_server_agree_on_the_limit():
    """static/js/utils/duplicate-names.js shows "not checked" above DUPLICATE_CHECK_LIMIT: the server's own cap."""
    import re
    js = open(os.path.join(os.path.dirname(FIXTURE), "..", "..", "..", "static", "js", "utils", "duplicate-names.js"), encoding="utf-8").read()
    assert int(re.search(r"DUPLICATE_CHECK_LIMIT = (\d+)", js).group(1)) == name_repeats.MAX_NAMES
