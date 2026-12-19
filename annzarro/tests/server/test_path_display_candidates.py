"""A shown name names one dataset: no name of a grant fits a folder below another grant (path_display.anchors, candidates)."""
import random
import time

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


def test_two_grants_whose_names_would_fit_one_dataset_are_told_apart(shelf):
    """``x1/a`` may hold ``pub``, and ``y1/a/pub`` would be shown as ``a/pub`` to tell it from ``z1/b/pub``."""
    own = {name: str(shelf / name / "d.zarr") for name in ("x1/a/pub", "y1/a/pub", "z1/b/pub")}
    shown = {name: access.display_path("bob", path) for name, path in own.items()}
    assert shown == {"x1/a/pub": "x1/a/pub/d.zarr", "y1/a/pub": "y1/a/pub/d.zarr", "z1/b/pub": "b/pub/d.zarr"}
    for name, path in own.items():
        assert path_display.candidates("bob", shown[name]) == [path] == [path_display.resolve("bob", shown[name])]
    # the name that fitted both opens neither: a link kept from before never opens the other dataset
    assert path_display.candidates("bob", "a/pub/d.zarr") == []


def test_every_shown_name_leads_back_to_its_dataset(monkeypatch):
    """Random grants, some inside others, with few names so that they clash often."""
    chosen = random.Random(3)
    for _ in range(3000):
        reals = {"/" + "/".join(chosen.choices("abc", k=chosen.randint(1, 4))) for _ in range(chosen.randint(1, 6))}
        grants = [{"real": real} for real in reals]
        monkeypatch.setattr(access, "grants_of", lambda user, config=None, grants=grants: type("G", (), {"active": lambda self: grants})())
        for real in reals:
            for below in ("", "/a", "/b/c", "/d.zarr"):
                shown = access.display_path("bob", real + below)
                assert set(path_display.candidates("bob", shown)) == {real + below}, (sorted(reals), real + below, shown)


def test_a_grant_inside_another_keeps_its_short_name():
    assert path_display.anchors([{"real": "/s/a"}, {"real": "/s/a/pub"}]) == {"/s/a": 0, "/s/a/pub": 0}


def test_many_grants_are_named_quickly():
    grants = [{"real": f"/s/lab{i % 50}/p{i // 4}/pub{i % 7}"} for i in range(2000)]
    start = time.perf_counter()
    path_display.anchors(grants)
    assert time.perf_counter() - start < 2


def test_a_name_that_fits_one_grant_or_none(shelf):
    assert path_display.candidates("bob", "b/pub/d.zarr") == [str(shelf / "z1/b/pub/d.zarr")] == [path_display.resolve("bob", "b/pub/d.zarr")]
    for name in ("pub/d.zarr", "../a/pub", "a/../../x1/a", str(shelf / "x1/a"), "nope"):
        assert path_display.candidates("bob", name) == [], name
        assert path_display.resolve("bob", name) is None, name
