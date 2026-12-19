"""What a restricted user is shown opens the dataset it was shown for, through the app: the reply's names, old names, the recent list."""
import json
import os

import pytest

from annzarro.server import access, path_display
from annzarro.tests.server.rich_store import make_rich_store
from annzarro.tests.server.test_no_server_paths import hosted, login  # noqa: F401  (hosted is a fixture)


@pytest.fixture
def shelf(hosted, tmp_path):  # noqa: F811
    """``give(path, ...)`` makes ``d.zarr`` in each folder and grants bob the folder; the data folder is ``hosted.data``."""
    root = str(tmp_path / "shelf")
    hosted.config["allowed_dirs"] = [root]

    def give(*folders, grant=True):
        for folder in folders:
            make_rich_store(os.path.join(folder, "d.zarr"))
            if grant:
                access.add_grant(hosted.config, "bob", "dir", folder, actor="alice")
    return root, give


def _opened(app, name):
    """The real path bob's request for ``name`` reads, or the status it is refused with."""
    from flask import request
    seen = []
    app.before_request_funcs.setdefault(None, []).append(lambda: seen.append(request.args.get("dataset_path")))
    status = login(app, "bob").get("/api/v1/data/info", query_string={"dataset_path": name}).status_code
    app.before_request_funcs[None].pop()
    return seen[-1] if status == 200 else status


def _shown(app, path):
    with app.test_request_context():
        return access.display_path("bob", path)


def test_an_old_name_that_could_mean_two_datasets_opens_neither(hosted, shelf):  # noqa: F811
    """Also where one of them lies in the data folder, at just the place the old name spells."""
    root, give = shelf
    here, there = f"{hosted.data}/a/pub", f"{root}/a/pub"
    give(here, f"{root}/b/pub")
    give(there, grant=False)
    access.add_grant(hosted.config, "bob", "dir", f"{root}/a", actor="alice")
    assert _opened(hosted, "a/pub/d.zarr") == 404
    for folder in (here, there):
        assert _opened(hosted, _shown(hosted, f"{folder}/d.zarr")) == f"{folder}/d.zarr"


def test_a_name_from_before_a_second_grant_does_not_open_the_second(hosted, shelf):  # noqa: F811
    root, give = shelf
    give(f"{root}/pub")
    old = _shown(hosted, f"{root}/pub/d.zarr")
    assert (old, _opened(hosted, old)) == ("pub/d.zarr", f"{root}/pub/d.zarr")
    give(f"{hosted.data}/pub")
    assert _opened(hosted, old) == 404


def test_a_name_of_the_data_folder_opens_where_nothing_else_bears_it(hosted, shelf):  # noqa: F811
    """A link of a user without restrictions names a dataset of the data folder so."""
    root, give = shelf
    give(f"{hosted.data}/pub", f"{root}/pub")
    os.rename(f"{root}/pub/d.zarr", f"{root}/pub/other.zarr")
    assert _opened(hosted, "pub/d.zarr") == f"{hosted.data}/pub/d.zarr"


def test_the_recent_list_looks_up_the_dataset_that_was_shown(hosted, shelf):  # noqa: F811
    """``a/pub`` is a folder below the grant ``a`` of the other root, and ``pub`` the grant ``a/pub`` of the data folder."""
    root, give = shelf
    give(f"{hosted.data}/a/pub")
    make_rich_store(f"{root}/a/pub/there.zarr")
    access.add_grant(hosted.config, "bob", "dir", f"{root}/a", actor="alice")
    names = {_shown(hosted, f"{hosted.data}/a/pub/d.zarr"): "ok", _shown(hosted, f"{root}/a/pub/there.zarr"): "ok", "a/pub/d.zarr": "unavailable"}
    assert list(names) == ["pub/d.zarr", "a/pub/there.zarr", "a/pub/d.zarr"]
    found = login(hosted, "bob").post("/api/v1/datasets/lookup", json={"paths": list(names)}).get_json()
    entries = next(value for value in found.values() if isinstance(value, list))
    assert ["unavailable" if entry.get("status") == "unavailable" else "ok" for entry in entries] == list(names.values()), found


def test_folders_at_the_top_of_the_file_system_keep_their_names_in_a_reply(monkeypatch):
    """``/data/pub`` and ``/data2/pub``: their whole path is their name, and the rule of the data folder must not cut it shorter."""
    reals = ("/data/pub", "/data2/pub", "/data3")
    grants = type("G", (), {"active": lambda self: [{"real": real} for real in reals]})()
    monkeypatch.setattr(access, "grants_of", lambda user, config=None: grants)
    monkeypatch.setattr(path_display, "_roots", lambda: ["/data", "/data2", "/data3"])
    for real in reals:
        for spell in (str, lambda path: path.replace("/", "%2F")):
            shown = path_display.hide(json.dumps({"path": spell(f"{real}/d.zarr")}), "bob")
            name = json.loads(shown)["path"].replace("%2F", "/")
            assert name == access.display_path("bob", f"{real}/d.zarr") and path_display.resolve("bob", name) == f"{real}/d.zarr"


def test_the_names_are_worked_out_once_for_a_listing(monkeypatch):
    calls, anchors = [], path_display.anchors
    grants = type("G", (), {"active": lambda self: [{"real": "/s/a/pub"}, {"real": "/s/b/pub"}]})()
    monkeypatch.setattr(access, "grants_of", lambda user, config=None: grants)
    monkeypatch.setattr(path_display, "anchors", lambda found: calls.append(1) or anchors(found))
    assert [access.display_path("bob", f"/s/a/pub/{i}.zarr") for i in range(3)] == [f"a/pub/{i}.zarr" for i in range(3)] and len(calls) == 1
    assert access.display_path("bob", "/s/c/x.zarr") == "x.zarr"
