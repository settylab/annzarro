"""A path, a folder and an account's name are taken as they are written: a blank at the end (or the beginning) belongs to the name, by the page and by
the command. Beside each named one lies its neighbour, the same name without the blank."""
import json
import os
import shutil

import pytest

import annzarro
from annzarro import cli
from annzarro.core import remote
from annzarro.server import access, confinement
from annzarro.server.auth import AuthManager
from annzarro.tests.server.admin_helpers import ADMIN, PASSWORD, USER, login, make_app, unsafe_headers
from annzarro.utils.config_manager import ConfigManager

FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "fixture_small.zarr")
BASE = "/api/v1/admin"
AT_THE_END = {"space": "x.zarr ", "tab": "x.zarr\t", "line": "x.zarr\n", "no-break": "x.zarr\u00a0"}
NAMES = {**AT_THE_END, "at the beginning": " x.zarr", "folder": "pub ", "folder, at the beginning": " pub"}


@pytest.fixture(scope="module", autouse=True)
def the_program():
    print("annzarro:", annzarro.__file__)


def lay(folder, name):
    """``name`` and its neighbour without the blank below ``folder``: what is named, and a dataset in each."""
    named, neighbour = folder / name, folder / name.strip()
    below = "" if ".zarr" in name else "in.zarr"
    for one in (named, neighbour):
        shutil.copytree(FIXTURE, one / below if below else one)
    return str(named), str(named / below if below else named), str(neighbour), str(neighbour / below if below else neighbour)


@pytest.fixture
def app(tmp_path):
    return make_app(tmp_path, refresh_min_interval_s=0)


@pytest.fixture
def admin(app):
    return login(app, ADMIN)


def send(client, method, url, body):
    return client.open(BASE + url, method=method, data=json.dumps(body), headers=unsafe_headers(client))


def opens(client, path):
    return client.get("/api/v1/data/info", query_string={"dataset_path": path}).status_code == 200


def allowed(admin, path):
    return admin.get(f"{BASE}/access/check", query_string={"user": USER, "path": path}).get_json()["allowed"]


def paths_of(app, user=USER):
    return [g["path"] for g in access.entry_of(user, app.config).get("grants", [])]


def by_the_page(app, admin):
    def do(what, path):
        if what == "restrict":
            return send(admin, "PUT", f"/users/{USER}/access", {"restricted": True}).status_code < 300
        method = "POST" if what == "grant" else "DELETE"
        return send(admin, method, f"/users/{USER}/grants", {"kind": "store" if ".zarr" in path else "dir", "path": path}).status_code < 300
    return do


def by_the_command(app, admin):
    site = os.path.join(os.path.dirname(app.config["user_file"]), "site.yaml")
    with open(site, "w", encoding="utf-8") as out:
        json.dump({"server": {"data_dir": app.config["data_dir"], "log_file": site + ".log"}, "auth": {"user_file": app.config["user_file"]}}, out)

    def do(what, path):
        last = ["--restrict"] if what == "restrict" else [f"--{'grant' if what == 'grant' else 'revoke'}", path]
        return cli.main(["--config", site, "user", "access", USER, *last]) == 0
    return do


@pytest.mark.parametrize("way", [by_the_page, by_the_command])
@pytest.mark.parametrize("name", NAMES.values(), ids=NAMES)
def test_a_grant_is_for_what_was_named(app, admin, tmp_path, name, way):
    named, its, neighbour, others = lay(tmp_path / "data", name)
    do = way(app, admin)
    assert do("restrict", None) and do("grant", named)
    assert paths_of(app) == [named]
    user = login(app, USER)
    assert not opens(user, others) and allowed(admin, its) and not allowed(admin, others)
    # a dataset is told by the ending of its name: one that ends in ".zarr " is opened for nobody
    assert opens(user, its) is opens(admin, its) is (name not in AT_THE_END.values())


@pytest.mark.parametrize("way", [by_the_page, by_the_command])
@pytest.mark.parametrize("name", NAMES.values(), ids=NAMES)
def test_a_removal_is_for_what_was_named(app, admin, tmp_path, name, way):
    named, its, neighbour, others = lay(tmp_path / "data", name)
    do = way(app, admin)
    access.set_restricted(app.config, USER, True)
    access.update_entry(app.config, USER, lambda entry: entry.update(grants=[{"kind": "dir" if "pub" in name else "store", "path": one}
                                                                            for one in (named, neighbour)]))
    assert do("revoke", named)
    assert paths_of(app) == [neighbour]
    user = login(app, USER)
    assert opens(user, others) and not opens(user, its)


@pytest.mark.parametrize("way", [by_the_page, by_the_command])
def test_a_removal_that_names_no_grant_leaves_the_neighbours(app, admin, tmp_path, way):
    named, its, neighbour, others = lay(tmp_path / "data", "x.zarr ")
    do = way(app, admin)
    assert do("restrict", None) and do("grant", neighbour)
    assert not do("revoke", named)
    assert paths_of(app) == [neighbour] and opens(login(app, USER), others)


def test_a_name_in_the_folder_one_is_in_is_taken_as_it_is_typed_at_the_command(app, admin, tmp_path, monkeypatch):
    named, its, neighbour, others = lay(tmp_path / "data", " x.zarr")
    do = by_the_command(app, admin)
    monkeypatch.chdir(tmp_path / "data")
    assert do("restrict", None) and do("grant", " x.zarr")
    assert [os.path.realpath(path) for path in paths_of(app)] == [os.path.realpath(named)]
    user = login(app, USER)
    assert opens(user, its) and not opens(user, others)


@pytest.mark.parametrize("name", NAMES.values(), ids=NAMES)
def test_the_check_is_of_what_was_named(app, admin, tmp_path, name):
    named, its, neighbour, others = lay(tmp_path / "data", name)
    access.set_restricted(app.config, USER, True)
    access.update_entry(app.config, USER, lambda entry: entry.update(grants=[{"kind": "store", "path": others}]))
    assert allowed(admin, others) is True and allowed(admin, its) is False


@pytest.mark.parametrize("way", [by_the_page, by_the_command])
def test_what_is_not_there_is_refused_and_the_blank_is_said(app, admin, tmp_path, way):
    shutil.copytree(FIXTURE, tmp_path / "data" / "x.zarr")
    path = str(tmp_path / "data" / "x.zarr ")
    assert not way(app, admin)("grant", path) and paths_of(app) == []
    with pytest.raises(access.GrantError, match="begins or ends with a blank"):
        access.normalise_grant(app.config, "auto", path)
    with pytest.raises(access.GrantError, match="needs a path"):
        access.normalise_grant(app.config, "auto", " \t")


@pytest.mark.parametrize("name", ["more ", " more"])
def test_a_data_folder_is_the_one_that_was_named(tmp_path, name):
    parent = tmp_path / "disks"
    for one in (name, name.strip()):
        shutil.copytree(FIXTURE, parent / one / "in.zarr")
    app = make_app(tmp_path, refresh_min_interval_s=0, admin_data_roots=[str(parent)], arbitrary_paths="none")
    admin, user = login(app, ADMIN), login(app, USER)
    named, neighbour = str(parent / name), str(parent / name.strip())
    assert send(admin, "POST", "/data-roots", {"path": named}).status_code < 300
    assert opens(user, named + "/in.zarr") and not opens(user, neighbour + "/in.zarr")
    assert send(admin, "POST", "/data-roots", {"path": neighbour}).status_code < 300
    assert send(admin, "DELETE", "/data-roots", {"path": named}).status_code < 300
    assert opens(user, neighbour + "/in.zarr") and not opens(user, named + "/in.zarr")


@pytest.mark.parametrize("url", ["s3://bucket/x\n", "s3://bucket/x\t"])
def test_an_address_with_a_line_break_is_refused(url):
    with pytest.raises(ValueError):
        remote._Prefix.parse(url)


def test_an_address_that_ends_in_a_blank_is_another_one(app):
    remote.configure_remote_policy({"remote_stores": "allow", "remote_allowlist": ["s3://bucket/"]})
    try:
        assert access.normalise_grant(app.config, "auto", "s3://bucket/x ")[1] == "s3://bucket/x /"
    finally:
        remote.configure_remote_policy({})


@pytest.mark.parametrize("configured", ["s3://bucket/x\n", ["s3://bucket/x\r\n"], " s3://bucket/x\t"])
def test_a_line_break_after_a_configured_address_is_none_of_it(configured):
    """How it comes there: the variable is filled from a file, or the text in the YAML ends with one."""
    assert [str(p) for p in remote.RemotePolicy.from_config({"remote_allowlist": configured}, environ={}).allowlist] == ["s3://bucket/x/"]


def test_the_last_address_of_the_environment_keeps_its_blank(monkeypatch):
    monkeypatch.setenv(remote.ENV_ALLOWLIST, "s3://bucket/a, s3://bucket/x ")
    _, value, _ = remote._read_remote_config({})
    assert [str(p) for p in map(remote._Prefix.parse, value["allowlist"])] == ["s3://bucket/a/", "s3://bucket/x /"]


@pytest.mark.parametrize("addresses", [["s3://bucket/x "], "s3://bucket/x , s3://bucket/y"], ids=["a list", "a text"])
def test_the_start_names_each_configured_place_with_a_blank_and_no_other(tmp_path, monkeypatch, addresses):
    said = []
    monkeypatch.setattr(confinement.logger, "warning", lambda text, *more: said.append(text))
    make_app(tmp_path, allowed_dirs=[str(tmp_path / "sound"), str(tmp_path / "more ")], remote_allowlist=addresses)
    said = [text for text in said if "ends with a blank" in text]
    assert len(said) == 2 and "server.allowed_dirs" in said[0] and "more '" in said[0] and "server.remote_allowlist" in said[1]


def test_folders_from_the_environment_keep_a_blank_at_the_end(monkeypatch):
    monkeypatch.setenv("ANNZARRO_SERVER_ALLOWED_DIRS", "/a, /b ,/c")
    assert ConfigManager().load_config(env="production")["server"]["allowed_dirs"] == ["/a", "/b ", "/c"]


@pytest.mark.parametrize("name", ["bob ", " bob"])
def test_an_account_is_the_one_that_was_named(tmp_path, app, monkeypatch, name):
    """Made with a blank: refused, whether the name comes as an argument or is asked for. One that has it already is reached by it, and by nothing else."""
    by_the_command(app, None)
    site, manager = os.path.join(os.path.dirname(app.config["user_file"]), "site.yaml"), AuthManager(user_file=app.config["user_file"])
    monkeypatch.setattr("builtins.input", lambda question="": name)
    monkeypatch.setattr("getpass.getpass", lambda question="": PASSWORD)

    def user(*argv):
        return cli.main(["--config", site, "user", *argv])
    assert user("add", "--username", name, "--password", PASSWORD) == 1 and user("add") == 1
    assert not {"bob", name} & set(AuthManager(user_file=app.config["user_file"]).users)
    manager.create_user("bob", PASSWORD)
    manager.create_user(name, PASSWORD)
    assert user("remove") == 0
    assert "bob" in AuthManager(user_file=app.config["user_file"]).users and name not in AuthManager(user_file=app.config["user_file"]).users
