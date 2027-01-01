"""What is kept under the name of a removed account: it is said as the account goes, and as one of that name is made. Nothing is changed by itself:
an account with no entry reads everything, so to clear one for a new account would give it more.

The moment comes about by itself when the file cannot be written: a full disk, a folder that may not be written, a lock that somebody holds."""
import json
import os
import subprocess
import sys

import pytest

from annzarro.server import access
from annzarro.server.admin import settings
from annzarro.tests.server.admin_helpers import ADMIN, PASSWORD, login, make_app, unsafe_headers

USERS = "/api/v1/admin/users"


@pytest.fixture
def app(tmp_path):
    app = make_app(tmp_path)
    app.auth_manager.create_user("bob", PASSWORD)
    with app.app_context():
        access.set_restricted(app.config, "bob", True)
    return app


@pytest.fixture
def closed(app):
    """``closed(True)``: the folder of ``access.json`` cannot be written."""
    folder = os.path.dirname(settings.access_path(app.config))

    def change(shut):
        os.chmod(folder, 0o500 if shut else 0o700)
        if shut and os.access(folder, os.W_OK):
            pytest.skip("this account, or this system, writes there all the same")
    yield change
    os.chmod(folder, 0o700)


def kept(app):
    with open(settings.access_path(app.config), encoding="utf-8") as handle:
        return json.load(handle)["principals"]


def test_the_page_is_told_as_the_account_goes_and_as_one_of_that_name_is_made(app, closed):
    root = login(app, ADMIN)
    remove = lambda: root.delete(f"{USERS}/bob", json={}, headers=unsafe_headers(root)).get_json()       # noqa: E731
    make = lambda: root.post(USERS, json={"username": "bob", "password": PASSWORD}, headers=unsafe_headers(root))       # noqa: E731
    before = kept(app)
    closed(True)
    assert remove()["rights_left"] is True
    closed(False)
    assert kept(app) == before
    made = make()
    assert made.status_code == 201 and made.get_json()["rights_taken_over"] is True and kept(app) == before
    assert "rights_left" not in remove() and "user:bob" not in kept(app)
    assert "rights_taken_over" not in make().get_json()


def test_what_a_removed_grant_leaves_is_no_right(app, tmp_path):
    """Given and taken away under a name before any account had it."""
    (tmp_path / "data" / "pub").mkdir(parents=True, exist_ok=True)
    with app.app_context():
        access.add_grant(app.config, "carol", "dir", str(tmp_path / "data" / "pub"))
        access.remove_grant(app.config, "carol", str(tmp_path / "data" / "pub"))
        assert set(kept(app)["user:carol"]) == {"former"} and access.rights_of_name("carol") is False
    root = login(app, ADMIN)
    made = root.post(USERS, json={"username": "carol", "password": PASSWORD}, headers=unsafe_headers(root))
    assert made.status_code == 201 and "rights_taken_over" not in made.get_json()
    view = root.get(f"{USERS}/carol/access").get_json()
    assert view["all"] and view["grants"] == [] and "former" not in view


def test_a_new_administrator_is_told_nothing_of_them(app):
    """Kept for a name before any account had it; an administrator is never restricted."""
    with app.app_context():
        access.set_restricted(app.config, "carol", True)
    root = login(app, ADMIN)
    made = root.post(USERS, json={"username": "carol", "password": PASSWORD, "is_admin": True}, headers=unsafe_headers(root))
    assert made.status_code == 201 and "rights_taken_over" not in made.get_json() and "user:carol" in kept(app)


def test_a_file_that_cannot_be_read_is_no_cleared_one(app):
    root = login(app, ADMIN)
    with open(settings.access_path(app.config), "w", encoding="utf-8") as handle:
        handle.write("{")
    assert root.delete(f"{USERS}/bob", json={}, headers=unsafe_headers(root)).get_json()["rights_left"] is True


def test_an_account_made_while_the_file_cannot_be_read_is_told_that_nobody_knows(app):
    """bob is restricted. The file breaks (it was edited by hand); his account goes, one of his name is made, and the file is mended."""
    root, path = login(app, ADMIN), settings.access_path(app.config)
    with open(path, encoding="utf-8") as handle:
        whole = handle.read()
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("{")
    app.auth_manager.remove_user("bob")
    make = lambda name, **more: root.post(USERS, json={"username": name, "password": PASSWORD, **more}, headers=unsafe_headers(root))       # noqa: E731
    made, boss = make("bob"), make("dora", is_admin=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(whole)
    with app.app_context():
        print("MADE", made.status_code, made.get_json(), "| ADMINISTRATOR", boss.get_json(), "| MENDED, bob is restricted:", access.is_restricted("bob", app.config))
        assert access.is_restricted("bob", app.config), "the case: what was kept under the name holds for the new account"
    assert made.status_code == boss.status_code == 201
    assert made.get_json().get("rights_not_known") is True and "rights_taken_over" not in made.get_json()
    assert boss.get_json() == {"username": "dora"}, "an administrator is never restricted"


def test_the_command_says_both(app, closed, tmp_path):
    site = tmp_path / "command.yaml"
    site.write_text(json.dumps({"auth": {"enabled": True, "user_file": app.auth_manager.user_file},
                                "server": {"data_dir": app.config["data_dir"], "log_file": str(tmp_path / "command.log")}}), encoding="utf-8")

    def run(*argv):
        env = {**os.environ, "ANNZARRO_HOME": str(tmp_path / "home"), "PYTHONPATH": os.getcwd()}
        done = subprocess.run([sys.executable, "-m", "annzarro.cli", "--config", str(site), "user", *argv], env=env, capture_output=True, encoding="utf-8", timeout=60)
        assert done.returncode == 0, done.stderr[-800:]
        return done.stdout + done.stderr
    left, over, all_of_it = access.RIGHTS_LEFT.format("bob"), access.RIGHTS_TAKEN_OVER.format("bob", "bob"), "reads every dataset until restricted"
    remove, make = ("remove", "--username", "bob"), ("add", "--username", "bob", "--password", PASSWORD)
    closed(True)
    assert left in run(*remove)
    closed(False)
    said = run(*make)
    assert over in said and all_of_it not in said
    assert left not in run(*remove)
    said = run(*make)
    assert over not in said and all_of_it in said
    run(*remove)
    with open(settings.access_path(app.config), "w", encoding="utf-8") as handle:
        handle.write("{")
    said = run(*make)
    assert over not in said and all_of_it not in said, "nobody but an administrator reads anything then"
    assert access.RIGHTS_NOT_KNOWN in said
    assert "cannot be read" not in run("add", "--username", "dora", "--password", PASSWORD, "--admin"), "an administrator is never restricted"
