"""An agent's call leaves the server as it is: its folders and its configuration, which every thread of a worker shares, and what one worker
knows of another through those folders. The server here has its folders from a configuration file, as a site's has."""
import copy
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from annzarro.core import dataset_panel_sets as ps, freshness, h5ad_gate
from annzarro.server import atomic_store
from annzarro.server.agent import guide_tools, limits, proposal_tools, tools  # noqa: F401  (guide_tools and proposal_tools register their tools)
from annzarro.server.routes import dataset_panel_sets as routes
from annzarro.tests.core.panel_sets_store import sample_set, store_copy
from annzarro.tests.server import admin_helpers
from annzarro.tests.server.agent_helpers import SiteClient, make_token
from annzarro.tests.server.rich_store import make_rich_store
from annzarro.tests.server.test_agent_every_dataset import WITH_A_DATASET, WITH_A_DRAWING, WITH_A_GUIDE, WITH_A_PROPOSAL, WITHOUT
from annzarro.tests.server.test_agent_mcp import call
from annzarro.utils import paths
from annzarro.utils.config_manager import ConfigManager, config_manager

REPO = str(Path(__file__).resolve().parents[3])
OF_THE_SITE = 12345


@pytest.fixture
def base(tmp_path, monkeypatch):
    for name in [name for name in os.environ if name.startswith("ANNZARRO_") or name in ("STATE_DIRECTORY", "CACHE_DIRECTORY")]:          # each load reads these
        monkeypatch.delenv(name)
    (tmp_path / "home").mkdir()
    (tmp_path / "state").mkdir(mode=0o700)
    (tmp_path / "data").mkdir()
    make_rich_store(tmp_path / "data" / "a.zarr", zarr2=True)
    site = {"server": {"data_dir": str(tmp_path / "data"), "state_dir": str(tmp_path / "state"), "log_file": str(tmp_path / "app.log")},
            "auth": {"enabled": True, "user_file": str(tmp_path / "users.json")}, "agent": {"connections": True, "guides": True},
            "ui": {"defaults": {"subset_threshold": OF_THE_SITE}}, "limits": {"grid_categorical_levels": 77}}
    (tmp_path / "site.yaml").write_text(json.dumps(site), encoding="utf-8")          # JSON is YAML
    for name, value in (("HOME", tmp_path / "home"), ("USERPROFILE", tmp_path / "home"), ("ANNZARRO_CONFIG", tmp_path / "site.yaml")):
        monkeypatch.setenv(name, str(value))
    monkeypatch.setattr(limits, "take", lambda *a, **k: None)
    return tmp_path


def with_agent(base, *datasets, flag=False):
    """The app as gunicorn makes it, with the site's file (or as ``annzarro start --state-dir`` does), and the token of an agent of alice's."""
    if flag:
        from annzarro import cli
        from annzarro.server.core import create_app
        args = cli.build_parser().parse_args(["start", "--config", str(base / "site.yaml"), "--state-dir", str(base / "state")])
        cli.load_config(config_path=args.config, env="production", cli_args=args)
        app = create_app(config_manager.to_flask_config())
    else:
        from annzarro.server.wsgi import create_wsgi_app
        app = create_wsgi_app()
    app.test_client_class = SiteClient
    app.config["AUTH_MANAGER"].create_user("alice", admin_helpers.PASSWORD)
    token, _ = make_token(app, "alice", datasets=datasets, see_view=True)
    return app, token


def folders():
    return [str(path()) for path in (paths.user_state_dir, paths.panel_sets_dir, paths.cache_dir, h5ad_gate.state_root, routes._state_dir)]


@pytest.mark.parametrize("flag", [False, True], ids=["file", "flag"])
def test_no_tool_moves_a_folder_or_loads_the_configuration(base, monkeypatch, flag):
    if flag:
        site = json.loads((base / "site.yaml").read_text(encoding="utf-8"))
        del site["server"]["state_dir"]
        (base / "site.yaml").write_text(json.dumps(site), encoding="utf-8")
    app, token = with_agent(base, "a.zarr", flag=flag)
    client, loaded, moved = app.test_client(), [], {}
    monkeypatch.setattr(ConfigManager, "load_config", lambda self, *a, real=ConfigManager.load_config, **k: (loaded.append(1), real(self, *a, **k))[1])

    def now():
        return folders(), copy.deepcopy(config_manager.config), copy.deepcopy(app.config["config_tree"]), dict(os.environ)
    of_the_site = folders()
    assert of_the_site == [str(base / "state" / name) for name in ("", "panel-sets", "cache", "", "")]

    def ask(tool, **args):
        before = now()
        answer = call(client, token, tool, args)
        if now() != before or loaded:
            moved[tool] = folders()
            paths.set_state_dir(*of_the_site[:3])          # the next tool is looked at by itself
            loaded.clear()
        return answer
    answers = {name: ask(name, dataset="a.zarr", **more) for name, more in WITH_A_DATASET.items()}
    ids = {"id": answers["render"][0].get("id"), "proposal": answers["propose_view"][0].get("proposal"), "guide": answers["propose_guide"][0].get("guide")}
    assert all(ids.values()), answers
    # what ends one comes first, so that there is nothing to wait for
    for key, names in (("id", WITH_A_DRAWING), ("proposal", WITH_A_PROPOSAL), ("guide", WITH_A_GUIDE)):
        answers.update({name: ask(name, **{key: ids[key]}) for name in sorted(names, key=lambda name: name.startswith(("get", "wait")))})
    answers.update({name: ask(name, **({"code": "AAAA-BBBB-CCCC-DDDD", "name": "x"} if name == "pair" else {})) for name in WITHOUT})
    assert set(answers) == set(tools.TOOLS)
    assert moved == {}
    refused = {name: answer for name, (answer, error) in answers.items() if error}
    assert set(refused) <= {"pair", "get_view"}, refused          # no code to redeem and no page that sent its view


def test_an_agent_is_told_the_limits_of_the_site(base):
    app, token = with_agent(base, "a.zarr")
    told = call(app.test_client(), token, "describe_dataset", {"dataset": "a.zarr"})[0]["limits"]
    assert (told["subset_threshold"], told["max_levels_per_axis_categorical_count_plot"]) == (OF_THE_SITE, 77)
    assert told["max_cells"] and told["max_levels_per_grouping"] and told["memory_guard"] is not None          # those the site's file does not name


def test_descriptions_asked_for_at_once_are_all_answered(base, monkeypatch):
    app, token = with_agent(base, "a.zarr")

    def slowly(self, path, real=ConfigManager._get_nested):
        time.sleep(0.0005)          # so that one load of a shared configuration meets another
        return real(self, path)
    monkeypatch.setattr(ConfigManager, "_get_nested", slowly)
    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(lambda _: call(app.test_client(), token, "describe_dataset", {"dataset": "a.zarr"}), range(4)))
    assert [answer for answer, error in answers if error] == []


def test_a_panel_set_saved_after_a_call_stands_in_the_folder_of_the_site(base):
    app, token = with_agent(base, "a.zarr")
    assert not call(app.test_client(), token, "describe_dataset", {"dataset": "a.zarr"})[1]
    alice = admin_helpers.login(app, "alice")
    assert alice.post("/api/v1/sessions/save", json={"name": "mine", **sample_set("mine")}).status_code == 200
    assert "mine" in [entry["name"] for entry in alice.get("/api/v1/sessions/list").get_json()]
    assert [path for path in (base / "state" / "panel-sets").rglob("*.json") if "mine" in path.read_text(encoding="utf-8")]
    assert not list((base / "home").rglob("*mine*"))


# ---- two workers ---------------------------------------------------------------------------------------------------------------

#: another worker of the same site, which does one thing a line and answers in one: ``save`` holds the dataset as a save does, until ``saved``
NEIGHBOUR = """
import sys
from annzarro.core import dataset_panel_sets as ps, freshness, h5ad_gate
from annzarro.server.wsgi import load_hosted_config
load_hosted_config()
path, held = sys.argv[1], None
print("ready", flush=True)
for word in map(str.strip, sys.stdin):
    if word == "save":
        held = ps.dataset_lock(path, h5ad_gate.state_root())
        held.__enter__()
    elif word == "saved":
        held.__exit__(None, None, None)
    else:
        freshness.bump(path)
    print(word, flush=True)
"""


@pytest.fixture
def neighbour(base):
    made = []

    def start(path):
        with open(base / "neighbour.log", "w", encoding="utf-8") as log:
            made.append(subprocess.Popen([sys.executable, "-c", NEIGHBOUR, path], env={**os.environ, "PYTHONPATH": REPO}, cwd=base, stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=log, encoding="utf-8"))

        def say(word):
            made[0].stdin.write(word + "\n")
            made[0].stdin.flush()
            heard(word)

        def heard(word):
            assert made[0].stdout.readline().strip() == word, (base / "neighbour.log").read_text(encoding="utf-8")[-3000:]
        heard("ready")
        return say
    yield start
    for one in made:
        one.communicate(timeout=30)


@pytest.mark.parametrize("name", ["a.zarr", "c.h5ad"])
def test_a_worker_an_agent_asked_still_waits_for_a_save_into_the_dataset(base, neighbour, monkeypatch, name):
    path = str(base / "data" / name)
    if name == "c.h5ad":
        os.rename(store_copy("h5ad", base), path)
    app, token = with_agent(base, name)
    monkeypatch.setattr(atomic_store, "DEFAULT_LOCK_TIMEOUT", 0.5)          # the start of the app sets it
    say = neighbour(path)

    def lets(act):
        try:
            act()
        except (atomic_store.LockTimeout, ps.PanelSetError) as exc:
            assert getattr(exc, "reason", "gate_busy") == "gate_busy", exc
            return False
        return True

    def now():
        saves = lets(lambda: ps.save_set(path, "mine", sample_set("mine"), overwrite=True, state_dir=routes._state_dir()))
        reads = lets(lambda: h5ad_gate.shared(path).release()) if name == "c.h5ad" and h5ad_gate.fcntl else saves          # a reader of a zarr store waits for nobody
        return saves, reads
    seen = []
    for asked in (False, True):
        if asked:
            assert not call(app.test_client(), token, "describe_dataset", {"dataset": name})[1]
        for word in ("save", "saved"):
            say(word)
            seen.append(now())
    assert seen == [(False, False), (True, True)] * 2


def test_a_worker_an_agent_asked_still_sees_the_refresh_of_another(base, neighbour):
    app, token = with_agent(base, "a.zarr")
    path = str(base / "data" / "a.zarr")
    say, seen = neighbour(path), [freshness.generation(path)]
    say("refresh")
    seen.append(freshness.generation(path))
    assert not call(app.test_client(), token, "describe_dataset", {"dataset": "a.zarr"})[1]
    seen.append(freshness.generation(path))
    say("refresh")
    seen.append(freshness.generation(path))
    assert seen[0] != seen[1] == seen[2] != seen[3]
