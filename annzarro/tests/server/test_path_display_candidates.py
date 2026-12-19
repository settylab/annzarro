"""A shown name can fit two grants at once: path_display.candidates names every path it may mean."""
import pytest

from annzarro.server import access, path_display
from annzarro.tests.server.test_no_server_paths import hosted  # noqa: F401  (a fixture)


@pytest.fixture
def shelf(hosted, tmp_path):  # noqa: F811
    root = tmp_path / "shelf"
    hosted.config["allowed_dirs"] = [str(root)]
    for name in ("x1/a", "y1/a/pub", "z1/b/pub"):
        (root / name).mkdir(parents=True)
        access.add_grant(hosted.config, "bob", "dir", str(root / name), actor="alice")
    with hosted.test_request_context():
        yield root


def test_a_name_that_fits_two_grants_has_both_paths_and_resolve_takes_the_first(shelf):
    both = [str(shelf / "x1/a/pub/d.zarr"), str(shelf / "y1/a/pub/d.zarr")]
    assert path_display.candidates("bob", "a/pub/d.zarr") == both
    assert path_display.resolve("bob", "a/pub/d.zarr") == both[0]


def test_a_name_that_fits_one_grant_or_none(shelf):
    assert path_display.candidates("bob", "b/pub/d.zarr") == [str(shelf / "z1/b/pub/d.zarr")] == [path_display.resolve("bob", "b/pub/d.zarr")]
    for name in ("pub/d.zarr", "../a/pub", "a/../../x1/a", str(shelf / "x1/a"), "nope"):
        assert path_display.candidates("bob", name) == [], name
        assert path_display.resolve("bob", name) is None, name
