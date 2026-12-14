"""The run's cache of built test stores (``annzarro/tests/store_cache.py``): one build per key, faithful copies."""
import os

from annzarro.tests import store_cache


def build_into(calls, text):
    def build(path):
        calls.append(path)
        os.makedirs(os.path.join(path, "X"))
        with open(os.path.join(path, "X", "0"), "w") as fh:
            fh.write(text)
        os.utime(os.path.join(path, "X"), (1, 1))
    return build


def read(path):
    with open(os.path.join(path, "X", "0")) as fh:
        return fh.read()


def test_one_key_is_built_once_and_each_caller_gets_its_own_new_copy(tmp_path, monkeypatch):
    monkeypatch.setenv(store_cache.ENV, str(tmp_path))
    calls = []
    a = store_cache.cached(tmp_path / "a.zarr", "k", build_into(calls, "one"))
    with open(os.path.join(a, "X", "0"), "w") as fh:
        fh.write("changed by the test that owns it")
    b = store_cache.cached(tmp_path / "b.zarr", "k", build_into(calls, "not built"))
    c = store_cache.cached(tmp_path / "c.zarr", "other", build_into(calls, "two"))
    assert len(calls) == 2
    assert (read(b), read(c)) == ("one", "two")
    assert os.path.getmtime(os.path.join(b, "X")) > 1000         # the times of a fresh build, not of the cached one


def test_without_a_cache_folder_every_call_builds_at_the_path(tmp_path, monkeypatch):
    monkeypatch.delenv(store_cache.ENV, raising=False)
    calls = []
    for name in ("a.zarr", "b.zarr"):
        store_cache.cached(tmp_path / name, "k", build_into(calls, name))
    assert calls == [str(tmp_path / "a.zarr"), str(tmp_path / "b.zarr")]
