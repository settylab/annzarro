"""
The /datasets listing caches each entry's probe by a stat signature, but only
DEFINITE answers: a failed open (a link swapped under the listing, an NFS
hiccup) is never cached, so the store is listed again as soon as it opens.
Before this, the failure was cached per worker until the store's stat changed,
and a store that failed once stayed unlisted.
"""
import logging
import os
import shutil

import pytest

from annzarro.server.core import create_app
from annzarro.server.routes import data_routes

FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "fixture_small.zarr")


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(data_routes, "_LISTING_RETRY_DELAY_S", 0, raising=False)
    data_routes._LISTING_PROBE_CACHE.clear()
    getattr(data_routes, "_LISTING_PROBE_FAILURES", {}).clear()
    yield
    data_routes._LISTING_PROBE_CACHE.clear()
    getattr(data_routes, "_LISTING_PROBE_FAILURES", {}).clear()


class FlakyProbe:
    """Raises (as zarr.open_group does mid link swap) for the first `fails` calls."""

    def __init__(self, fails, counts=(200, 20)):
        self.fails, self.counts, self.calls = fails, counts, 0

    def __call__(self, path):
        self.calls += 1
        if self.calls <= self.fails:
            raise FileNotFoundError(f"group not found at path {path!r}")
        return self.counts


def test_a_single_failure_is_retried_within_the_same_listing(tmp_path):
    shutil.copytree(FIXTURE, tmp_path / "a.zarr")
    probe = FlakyProbe(fails=1)
    assert data_routes._probe_dataset_counts(str(tmp_path / "a.zarr"), probe) == (200, 20)
    assert probe.calls == 2


def test_a_failed_probe_is_not_cached_and_the_next_listing_lists_it(tmp_path):
    entry = str(tmp_path / "a.zarr")
    shutil.copytree(FIXTURE, entry)
    probe = FlakyProbe(fails=2)                       # both attempts of the first listing fail
    assert data_routes._probe_dataset_counts(entry, probe) is None
    assert entry not in data_routes._LISTING_PROBE_CACHE
    # Same stat signature: the old code returned the cached None here.
    assert data_routes._probe_dataset_counts(entry, probe) == (200, 20)
    assert data_routes._LISTING_PROBE_CACHE[entry][1] == (200, 20)
    assert entry not in data_routes._LISTING_PROBE_FAILURES


def test_a_healthy_entry_is_still_opened_once(tmp_path):
    entry = str(tmp_path / "a.zarr")
    shutil.copytree(FIXTURE, entry)
    probe = FlakyProbe(fails=0)
    for _ in range(3):
        assert data_routes._probe_dataset_counts(entry, probe) == (200, 20)
    assert probe.calls == 1


def test_an_always_failing_store_stays_absent_is_logged_once_and_costs_one_open(tmp_path, caplog):
    entry = str(tmp_path / "bad.zarr")
    shutil.copytree(FIXTURE, entry)
    probe = FlakyProbe(fails=10 ** 9)
    with caplog.at_level(logging.WARNING, logger=data_routes.logger.name):
        for _ in range(4):
            assert data_routes._probe_dataset_counts(entry, probe) is None
    warnings = [r for r in caplog.records if "Not listing" in r.getMessage() and entry in r.getMessage()]
    assert len(warnings) == 1
    assert probe.calls == 2 + 3                       # first listing retries once, later ones open once


def test_a_symlink_retarget_is_picked_up(tmp_path):
    one, two = tmp_path / "one.zarr", tmp_path / "two.zarr"
    shutil.copytree(FIXTURE, one)
    shutil.copytree(FIXTURE, two)
    # Identical stat apart from the inode: only the link target tells them apart.
    for member in [""] + list(data_routes._LISTING_SIGNATURE_MEMBERS):
        src = os.path.join(one, member)
        if os.path.exists(src):
            st = os.stat(src)
            os.utime(os.path.join(two, member), ns=(st.st_atime_ns, st.st_mtime_ns))
    link = tmp_path / "link.zarr"
    os.symlink(one, link)
    assert data_routes._probe_dataset_counts(str(link), lambda p: (1, 1)) == (1, 1)
    tmp_link = tmp_path / "link.tmp"
    os.symlink(two, tmp_link)
    os.replace(tmp_link, link)                        # an atomic link flip
    assert data_routes._probe_dataset_counts(str(link), lambda p: (2, 2)) == (2, 2)


def test_the_datasets_route_lists_a_store_whose_open_failed_on_the_previous_call(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    shutil.copytree(FIXTURE, data / "flaky.zarr")
    shutil.copytree(FIXTURE, data / "steady.zarr")
    app = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(data),
                      "log_file": str(tmp_path / "test.log"), "user_file": str(tmp_path / "users.json"),
                      "secret_key": "test-only-secret"})
    client = app.test_client()
    real = data_routes.zarr_reader.get_basic_counts
    failures = {"left": 2}                            # both attempts of the first listing

    def flaky(path):
        if path.endswith("flaky.zarr") and failures["left"]:
            failures["left"] -= 1
            raise FileNotFoundError(f"group not found at path {path!r}")
        return real(path)

    monkeypatch.setattr(data_routes.zarr_reader, "get_basic_counts", flaky)

    def names():
        resp = client.get("/api/v1/datasets")
        assert resp.status_code == 200
        return sorted(e["name"] for e in resp.get_json())

    assert names() == ["steady.zarr"]
    assert names() == ["flaky.zarr", "steady.zarr"]
