"""A dataset that could not be read once is found by its text as soon as its disk answers again."""
import os

import pytest

from annzarro.server import text_index
from annzarro.tests.server.test_text_index import crawl, entries, fresh_caches, world  # noqa: F401


@pytest.mark.parametrize("turn", range(3))
def test_a_dataset_that_can_be_read_again_is_in_the_index_again(world, monkeypatch, turn):  # noqa: F811
    """The index is built while one dataset cannot be read; later rounds find its disk well, the dataset unchanged."""
    real = text_index.read_text

    def failing(path, *args):
        if path.endswith("liver.zarr"):
            raise OSError(5, "not just now", path)
        return real(path, *args)
    monkeypatch.setattr(text_index, "read_text", failing)
    crawl(world)
    before = [e for e in entries(world).values() if e["path"].endswith("liver.zarr")]
    assert [e["error"] for e in before] == ["unreadable"], before
    monkeypatch.setattr(text_index, "read_text", real)
    monkeypatch.setattr(text_index, "RETRY_TIMEOUT_AFTER_S", -1)       # the hour until it is asked again has passed
    crawl(world)
    crawl(world)
    after = [e for e in entries(world).values() if e["path"].endswith("liver.zarr")]
    assert [e["error"] for e in after] == [None], after
