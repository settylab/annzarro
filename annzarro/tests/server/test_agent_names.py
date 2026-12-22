"""The names agents are told datasets by: every one resolves back to its dataset, no server path is left in an answer, and the wait
slot's lifetime follows the one wait length."""
import os
import subprocess
import sys

import pytest

from annzarro.server import access
from annzarro.server.agent import datasets, limits, tools
from annzarro.tests.server.agent_helpers import Page, make_world
from annzarro.tests.server.rich_store import make_rich_store
from annzarro.tests.server.test_agent_mcp import allowed, call


@pytest.fixture(autouse=True)
def _fresh_limits():
    limits.reset()
    yield
    limits.reset()


def made(*parts) -> str:
    """A folder that stands for a dataset (naming reads no store)."""
    path = "/".join(str(p).rstrip("/") for p in parts)
    os.makedirs(path)
    return path


def round_trip(config, entries):
    """For each entry of a grant: what the agent is told it is called, in the list and inside a sentence, resolves back to it."""
    grant = {"datasets": entries}
    told = datasets.for_agent(config, None, grant, {"datasets": list(entries),
                                                    "said": [f"cannot read '{e}/obs': no such file ({e})." for e in entries]})
    for entry, name, said in zip(entries, told["datasets"], told["said"]):
        assert said == f"cannot read '{name}/obs': no such file ({name})."
        assert not os.path.isabs(name)
        assert datasets.named_in_grant(config, None, grant, name) == entry, name
    return told["datasets"]


def test_a_data_directory_whose_path_recurs_inside_a_name(tmp_path):
    data = str(tmp_path / "data")
    entry = made(data, "lab", data.lstrip("/"), "pbmc.zarr")
    other = made(data, data.lstrip("/"), data.lstrip("/"), "twice.zarr")
    names = round_trip({"data_dir": data}, [entry, other])
    assert names == [os.path.relpath(entry, data), os.path.relpath(other, data)]


def test_an_allowed_root_whose_path_recurs_inside_a_name(tmp_path):
    shelf = str(tmp_path / "shelf")
    entry = made(shelf, "x", shelf.lstrip("/"), "a.zarr")
    names = round_trip({"data_dir": made(tmp_path, "data"), "allowed_dirs": [shelf]}, [entry])
    assert names == [f"shelf/x/{shelf.lstrip('/')}/a.zarr"]


def test_a_longer_path_beside_a_dataset_keeps_its_own_name(tmp_path):
    data, shelf = made(tmp_path, "data"), str(tmp_path / "shelf")
    grant = {"datasets": [made(data, "a.zarr"), made(shelf, "b.zarr")]}
    config = {"data_dir": data, "allowed_dirs": [shelf]}
    said = datasets.for_agent(config, None, grant, f"{data}/a.zarr.bak {data}/a.zarr2 {shelf}/b.zarr2 file://{data}/a.zarr")
    assert said == "a.zarr.bak a.zarr2 shelf/b.zarr2 file://a.zarr"


def test_two_datasets_of_one_name_are_told_apart(tmp_path):
    one, two = made(tmp_path, "one", "shelf", "a.zarr"), made(tmp_path, "two", "shelf", "a.zarr")
    config = {"data_dir": made(tmp_path, "data"), "allowed_dirs": [os.path.dirname(one), os.path.dirname(two)]}
    assert round_trip(config, [one, two]) == ["shelf/a.zarr", "shelf/a.zarr (2)"]


@pytest.mark.parametrize("root", ["/", "top"])
def test_a_root_at_the_top_of_the_file_system_names_from_the_datasets_own_folder(tmp_path, root):
    root = "/" if root == "/" else "/" + str(tmp_path).split("/")[1]        # "/" or a folder directly below it
    entry = made(tmp_path, "proj", "a.zarr")
    config = {"data_dir": made(tmp_path, "data"), "allowed_dirs": [root]}
    assert round_trip(config, [entry]) == ["proj/a.zarr"]
    stray = f"{tmp_path}/other/secret.zarr"
    said = datasets.for_agent(config, None, {"datasets": [entry]}, f"no {stray} here; 1 / 2 of /api is not a path")
    assert str(tmp_path) not in said and "secret.zarr" in said and "1 / 2 of" in said


def test_a_restricted_users_agent_is_told_the_name_from_the_granted_folder(tmp_path):
    app = make_world(tmp_path, auth=True)
    entry = tmp_path / "data" / "group" / "team" / "sub" / "c.zarr"       # "group" lies above the grant: not the user's to learn
    make_rich_store(entry, zarr2=True)
    access.set_restricted(app.config, "bob", True)
    access.add_grant(app.config, "bob", "dir", str(tmp_path / "data" / "group" / "team"), actor="root")
    client = app.test_client()
    token, _ = allowed(Page(app, "bob"), datasets=(str(entry),))
    assert call(client, token, "whoami")[0]["datasets"] == ["team/sub/c.zarr"]
    assert call(client, token, "describe_dataset", {"dataset": "team/sub/c.zarr"})[1] is False


def restricted_world(tmp_path):
    """bob, restricted to the folder ``team``, with two datasets below it and one beside it that is not his."""
    app = make_world(tmp_path, auth=True)
    for name in ("team/sub/c.zarr", "team/d.zarr", "other/e.zarr"):
        make_rich_store(tmp_path / "data" / "group" / name, zarr2=True)
    access.set_restricted(app.config, "bob", True)
    access.add_grant(app.config, "bob", "dir", str(tmp_path / "data" / "group" / "team"), actor="root")
    return app, Page(app, "bob")


def test_a_restricted_users_page_allows_adds_and_scopes_by_the_name_it_is_shown(tmp_path):
    """The page of a restricted user knows a dataset only from the granted folder down, so that is what it sends."""
    app, page = restricted_world(tmp_path)
    token, gid = page.pair()
    allow = page.post(f"grants/{gid}/allow", {"datasets": ["team/sub/c.zarr"], "see_view": False})
    assert allow.status_code == 200, allow.get_json()
    add = page.post(f"grants/{gid}/scope", {"dataset": "team/d.zarr", "add": True})
    assert add.status_code == 200, add.get_json()
    scope = page.post(f"grants/{gid}/scope", {"dataset": "team/sub/c.zarr", "images": "off"})
    assert scope.status_code == 200, scope.get_json()
    assert scope.get_json()["scopes"]["team/sub/c.zarr"]["images"] == "off"
    client = app.test_client()
    assert call(client, token, "whoami")[0]["datasets"] == ["team/sub/c.zarr", "team/d.zarr"]
    assert call(client, token, "describe_dataset", {"dataset": "team/sub/c.zarr"})[1] is False
    from annzarro.server.agent import store
    kept = store.read(app.config)["grants"][gid]["datasets"]      # the real place, so a later grant that changes the names loses nothing
    assert kept == [str(tmp_path / "data" / "group" / name) for name in ("team/sub/c.zarr", "team/d.zarr")]


def test_a_shown_name_never_reaches_a_dataset_outside_the_grants(tmp_path):
    app, page = restricted_world(tmp_path)
    (tmp_path / "data" / "group" / "team" / "way-out.zarr").symlink_to(tmp_path / "data" / "group" / "other" / "e.zarr")
    _, gid = page.pair()
    with app.app_context():
        assert datasets.resolve(app.config, "bob", "team/d.zarr") == str(tmp_path / "data" / "group" / "team" / "d.zarr")
    for name in ("other/e.zarr", "group/other/e.zarr", "team/../other/e.zarr", "../other/e.zarr", "e.zarr", "a.zarr", "team/way-out.zarr"):
        assert page.post(f"grants/{gid}/allow", {"datasets": [name], "see_view": False}).status_code == 400, name
        with app.app_context():
            assert datasets.resolve(app.config, "bob", name) is None, name


def test_a_refusal_carries_no_server_path(tmp_path, monkeypatch):
    app = make_world(tmp_path, auth=False)
    path = str(tmp_path / "data" / "a.zarr")
    token, _ = allowed(Page(app, "alice"))

    def refusing(ctx, args):
        raise tools.ToolError("cannot_read", f"cannot read {path}/obs", data={"argument": path})
    monkeypatch.setitem(tools.TOOLS, "whoami", tools.TOOLS["whoami"]._replace(function=refusing))
    payload, is_error = call(app.test_client(), token, "whoami")
    assert is_error and payload == {"error": "cannot_read", "message": "cannot read a.zarr/obs", "argument": "a.zarr"}


def test_the_wait_mark_outlives_the_longest_wait_whatever_its_length():
    code = ("import annzarro.agent.wait as wait; wait.WAIT_MAX_S = 60\n"
            "from annzarro.server.agent import limits; print(limits.WAIT_MARK_S)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", timeout=120, check=True)
    assert int(out.stdout.split()[-1]) == 65


def test_the_wait_tools_and_their_docstrings_name_the_one_wait_length():
    code = ("import annzarro.agent.wait as wait; wait.WAIT_MAX_S = 60\n"
            "from annzarro.server.agent import proposal_tools, tools\n"
            "for t in tools.listing():\n"
            "    if t['name'].startswith('wait_for'): print('Wait up to 60 seconds' in t['description'])")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", timeout=120, check=True)
    assert out.stdout.split()[-2:] == ["True", "True"]
    from annzarro.server.agent import proposal_tools, render_tools
    for text in (proposal_tools.wait_for_decision.__doc__, render_tools.wait_for_render.__doc__):
        assert "25 seconds" not in text and "WAIT_MAX_S" in text
