"""``server.follow_symlinks_outside`` off, and a look at where a link in a dataset leads fails: it counts as leading out. On (the default),
nothing is asked and nothing is refused."""
import os

import pytest

from annzarro.core import store_confine
from annzarro.server.core import create_app
from annzarro.tests.server.test_access_by_place import looks  # noqa: F401  (fixture)
from annzarro.tests.server.test_store_symlink_confine import (MARKER, N, _assert_reads, _assert_refused, _chunk, _link_out,  # noqa: F401
                                                              _reset_confinement, world)


def _read(world, client):  # noqa: F811
    return client.get("/api/v1/data/uns/leak", query_string={"dataset_path": world["store"]})


def _client(world, **extra):  # noqa: F811
    return create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": world["data"],
                       "log_file": str(world["tmp"] / "off.log"), **extra}).test_client()


@pytest.fixture
def linked(world):  # noqa: F811
    """The chunk that is a link out of the data folder."""
    chunk = _chunk(os.path.join(world["store"], "uns", "leak"))
    _link_out(chunk, _chunk(os.path.join(world["donor"], "uns", "leak")))
    return chunk


def test_a_chunk_linked_outside_is_refused_whichever_look_fails(world, linked, looks):  # noqa: F811
    client = _client(world, follow_symlinks_outside=False)
    _assert_refused(looks.during(linked, None, lambda: _read(world, client)))
    count = looks.n
    assert count, "the link was looked at"
    for which in [*range(1, count + 1), "all"]:
        _assert_refused(looks.during(linked, which, lambda: _read(world, client)))
        assert looks.n >= (1 if which == "all" else which), "the look came"


def test_with_the_setting_on_it_reads_whatever_the_looks_say(world, linked, looks):  # noqa: F811
    client = _client(world)
    for which in (None, "all"):
        _assert_reads(looks.during(linked, which, lambda: _read(world, client)), [MARKER] * N)


def test_the_data_folders_are_asked_anew_after_one_was_not_told(world, looks):  # noqa: F811
    by_link = world["tmp"] / "by-link"
    os.symlink(world["data"], by_link)
    _client(world, follow_symlinks_outside=False, data_dir=str(by_link))
    chunk = _chunk(os.path.join(world["store"], "uns", "leak"))

    def inside():
        store_confine._roots_cache = (0.0, ())
        return store_confine.permitted(chunk)
    said = looks.each(by_link, inside)
    assert said[None] is True and said["all"] is False
    assert store_confine.permitted(chunk), "at once, not after ROOTS_TTL_S"
