"""The state directory rule for agents, and what the page is told when they cannot start.

The state directory must be the user's and not writable by group or others (0755 is fine, and the server never changes its mode);
``run/``, which holds the secrets, is 0700: the server makes it so, and tightens it when it is the user's. Whatever still keeps agents
off is shown in the page, with the reason and the command that fixes it, not only in the log."""
import contextlib
import json
import os
import stat
import subprocess

import pytest

from annzarro.server.agent import owner
from annzarro.tests.server.admin_helpers import make_app
from annzarro.tests.server.agent_helpers import Page, make_agent_app, make_token, state_dir_of
from annzarro.tests.server.route_reach import agent_rules

pytestmark = pytest.mark.skipif(not hasattr(os, "getuid"), reason="POSIX permissions")

PROBLEM = "/api/v1/agent/cannot-start"


def _mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def _state(tmp_path, mode):
    state = state_dir_of(tmp_path)
    os.chmod(state, mode)
    return state


def _app(tmp_path, auth=False, **config):
    """make_agent_app, with the server's warnings (create_app replaces the root logger's handlers, so the log file is what to read)."""
    app = make_agent_app(tmp_path, auth=auth, **config)
    log = tmp_path / "app.log"
    return app, log.read_text(encoding="utf-8") if log.exists() else ""


@pytest.mark.parametrize("auth", [False, True])
@pytest.mark.parametrize("mode", [0o755, 0o750, 0o705, 0o700])
def test_a_state_directory_others_can_read_starts_agents_and_keeps_its_mode(tmp_path, auth, mode):
    state = _state(tmp_path, mode)
    app, said = _app(tmp_path, auth=auth)
    assert "annzarro_agent" in app.extensions, said
    assert agent_rules(app) and "Agent features are off" not in said
    assert _mode(state) == mode and _mode(state / "run") == 0o700
    assert app.test_client().get("/api/v1/agent/hello").status_code == 200
    assert not [r for r in app.url_map.iter_rules() if r.rule == PROBLEM], "nothing to report"


def test_using_agents_never_changes_the_state_directory_and_leaves_nothing_readable_outside_run(tmp_path):
    state = _state(tmp_path, 0o755)
    old = os.umask(0o022)
    try:
        app = make_agent_app(tmp_path)
        page = Page(app)
        page.client.get("/api/v1/agent/state", headers=page.headers)
        make_token(app, datasets=[])
        page.client.post("/api/v1/agent/pairing/start", headers=page.headers, json={})
        page.client.post("/api/v1/agent/pause", headers=page.headers, json={"paused": True})
    finally:
        os.umask(old)
    assert _mode(state) == 0o755
    assert (state / "agents.json").is_file()
    open_to_others = [str(p.relative_to(state)) for p in state.rglob("*") if p.is_file() and "run" not in p.parts[len(state.parts):-1]
                      and _mode(p) & 0o077]
    assert open_to_others == []


@pytest.mark.parametrize("auth", [False, True])
@pytest.mark.parametrize("mode", [0o775, 0o770, 0o757, 0o1777])
def test_a_state_directory_others_can_write_is_refused_with_the_command_that_fixes_it(tmp_path, auth, mode):
    state = _state(tmp_path, mode)
    app, said = _app(tmp_path, auth=auth)
    assert "annzarro_agent" not in app.extensions
    assert not (state / "instance-id").exists() and not (state / "run").exists(), "nothing is written there"
    assert _mode(state) == mode, "the server never changes the state directory"
    assert not [r for r in app.url_map.iter_rules() if r.rule == "/api/v1/agent/hello"]
    problem = app.extensions["annzarro_agent_problem"]
    assert str(state) in problem.reason and "can be written by other users" in problem.reason
    assert problem.fix == f"chmod go-w {state}"
    assert "Agent features are off" in said and problem.reason in said and problem.fix in said
    subprocess.run(problem.fix, shell=True, check=True)
    again, said = _app(tmp_path, auth=auth)
    assert "annzarro_agent" in again.extensions, "the command the user was given works"


def test_the_command_quotes_a_path_with_spaces_and_still_works(tmp_path):
    state = tmp_path / "Application Support" / "it's state"
    state.mkdir(parents=True)
    os.chmod(state, 0o775)
    config = {"state_dir": str(state)}
    problem = owner.permission_problem(config)
    subprocess.run(problem.fix, shell=True, check=True)
    assert owner.permission_problem(config) is None and _mode(state) == 0o755


@pytest.mark.parametrize("auth", [False, True])
def test_a_state_directory_of_another_user_is_refused(tmp_path, monkeypatch, auth):
    state = _state(tmp_path, 0o755)
    real = os.getuid()
    monkeypatch.setattr(os, "getuid", lambda: real + 1)
    problem = owner.permission_problem({"state_dir": str(state)})
    assert "belongs to another user" in problem.reason and str(state) in problem.reason
    # not root's: taking it over would adopt what that user keeps there (their grants would become yours), so no command does that
    assert problem.fix is None and "chown" not in problem
    assert "ANNZARRO_SERVER_STATE_DIR" in problem.advice and "of your own" in problem.advice
    app = make_agent_app(tmp_path, auth=auth)
    assert "annzarro_agent" not in app.extensions and _mode(state) == 0o755


def test_run_is_made_0700_whatever_the_umask_and_the_state_directory_is_left_alone(tmp_path):
    state = _state(tmp_path, 0o755)
    old = os.umask(0)
    try:
        assert owner.prepare_run_dir({"state_dir": str(state)}) is None
    finally:
        os.umask(old)
    assert _mode(state / "run") == 0o700 and _mode(state) == 0o755


@pytest.mark.parametrize("auth", [False, True])
@pytest.mark.parametrize("mode", [0o755, 0o770, 0o777])
def test_a_run_directory_of_your_own_that_is_open_is_tightened(tmp_path, auth, mode):
    state = _state(tmp_path, 0o755)
    (state / "run").mkdir()
    os.chmod(state / "run", mode)
    app = make_agent_app(tmp_path, auth=auth)
    assert "annzarro_agent" in app.extensions
    assert _mode(state / "run") == 0o700 and _mode(state) == 0o755


def test_what_someone_else_left_in_a_writable_run_directory_is_removed(tmp_path, monkeypatch):
    state = _state(tmp_path, 0o755)
    (state / "run").mkdir()
    planted, mine = state / "run" / "owner-tokens.json", state / "run" / "mine.json"
    planted.write_text("{}", encoding="utf-8")
    mine.write_text("{}", encoding="utf-8")
    os.chmod(state / "run", 0o777)
    theirs = os.lstat(planted).st_ino
    monkeypatch.setattr(owner, "_is_mine", lambda st: st.st_ino != theirs)
    assert owner.prepare_run_dir({"state_dir": str(state)}) is None
    assert not planted.exists() and mine.exists() and _mode(state / "run") == 0o700


def test_a_file_that_goes_while_the_run_directory_is_looked_at_does_not_stop_a_start(tmp_path, monkeypatch):
    """Another process renames its temporary file into place between the listing and the look at it."""
    run = tmp_path / "run"
    run.mkdir(mode=0o700)
    (run / ".half.tmp").write_text("", encoding="utf-8")
    scandir = os.scandir

    def listed(path):
        entries = list(scandir(path))
        (run / ".half.tmp").unlink()
        return contextlib.nullcontext(entries)
    monkeypatch.setattr(owner.os, "scandir", listed)
    assert owner.prepare_run_dir({"state_dir": str(tmp_path)}) is None


def test_a_run_directory_of_another_user_is_refused_and_not_touched(tmp_path, monkeypatch):
    state = _state(tmp_path, 0o755)
    (state / "run").mkdir()
    os.chmod(state / "run", 0o755)
    theirs = os.lstat(state / "run").st_ino
    monkeypatch.setattr(owner, "_is_mine", lambda st: st.st_ino != theirs)
    problem = owner.prepare_run_dir({"state_dir": str(state)})
    assert "belongs to another user" in problem.reason
    # never chown: that would make whatever that user planted there the user's own
    assert problem.fix == f"sudo rm -rf {state / 'run'}" and "chown" not in problem
    assert _mode(state / "run") == 0o755


def test_a_linked_run_directory_that_is_open_is_not_changed_through_the_link(tmp_path):
    state = _state(tmp_path, 0o755)
    target = tmp_path / "elsewhere"
    target.mkdir()
    os.chmod(target, 0o755)
    (state / "run").symlink_to(target)
    problem = owner.prepare_run_dir({"state_dir": str(state)})
    # `chmod` through the link would change the very directory the refusal protects: the link goes, AnnZarro makes its own
    assert problem and problem.fix == f"rm {state / 'run'}"
    assert _mode(target) == 0o755
    subprocess.run(problem.fix, shell=True, check=True)
    assert owner.prepare_run_dir({"state_dir": str(state)}) is None and target.is_dir() and _mode(state / "run") == 0o700


@pytest.mark.parametrize("foreign_is_root", [True, False])
def test_chown_is_advised_only_for_a_state_directory_root_made_and_nobody_else_can_write(tmp_path, monkeypatch, foreign_is_root):
    state = _state(tmp_path, 0o755)
    ino = os.stat(state).st_ino
    monkeypatch.setattr(owner, "_is_mine", lambda st: st.st_ino != ino)
    monkeypatch.setattr(owner, "_is_root", lambda st: foreign_is_root and st.st_ino == ino)
    problem = owner.permission_problem({"state_dir": str(state)})
    assert bool(problem.fix and problem.fix.startswith("sudo chown -R ") and problem.fix.endswith(f" {state}")) is foreign_is_root
    os.chmod(state, 0o777)      # others could have planted files in it: chown would adopt them, root's or not
    problem = owner.permission_problem({"state_dir": str(state)})
    assert problem.fix is None and "chown -R" not in problem      # "chown" alone is in this test's own tmp path


@pytest.mark.parametrize("name", ["a-dir", "zz-dir"])
def test_what_someone_else_left_that_cannot_be_removed_is_refused_at_every_start(tmp_path, monkeypatch, name):
    state = _state(tmp_path, 0o755)
    run = state / "run"
    run.mkdir()
    (run / name).mkdir()
    (run / "m-file.json").write_text("{}", encoding="utf-8")
    os.chmod(run, 0o777)
    theirs = {os.lstat(run / name).st_ino, os.lstat(run / "m-file.json").st_ino}
    monkeypatch.setattr(owner, "_is_mine", lambda st: st.st_ino not in theirs)
    config = {"state_dir": str(state)}
    for start in (1, 2, 3):
        problem = owner.prepare_run_dir(config)
        assert problem and name in problem.reason and problem.fix == f"sudo rm -rf {run}", (start, problem)
    assert not (run / "m-file.json").exists(), "what can go has gone, whatever order the directory was read in"
    assert _mode(run) == 0o700


def test_a_foreign_file_in_a_closed_run_directory_is_removed_too(tmp_path, monkeypatch):
    state = _state(tmp_path, 0o755)
    (state / "run").mkdir(mode=0o700)
    planted = state / "run" / "agent-planted.json"
    planted.write_text("{}", encoding="utf-8")
    theirs = os.lstat(planted).st_ino
    monkeypatch.setattr(owner, "_is_mine", lambda st: st.st_ino != theirs)
    assert owner.prepare_run_dir({"state_dir": str(state)}) is None and not planted.exists()


def test_nothing_is_deleted_through_a_linked_run_directory(tmp_path, monkeypatch):
    state = _state(tmp_path, 0o755)
    target = tmp_path / "elsewhere"
    target.mkdir(mode=0o700)
    (target / "kept.txt").write_text("x", encoding="utf-8")
    (state / "run").symlink_to(target)
    theirs = os.lstat(target / "kept.txt").st_ino
    monkeypatch.setattr(owner, "_is_mine", lambda st: st.st_ino != theirs)
    problem = owner.prepare_run_dir({"state_dir": str(state)})
    assert problem and problem.fix == f"rm {state / 'run'}" and (target / "kept.txt").exists()


def test_a_link_to_another_users_directory_is_removed_not_taken_over(tmp_path, monkeypatch):
    state = _state(tmp_path, 0o755)
    target = tmp_path / "elsewhere"
    target.mkdir(mode=0o700)
    (state / "run").symlink_to(target)
    theirs = os.stat(target).st_ino
    monkeypatch.setattr(owner, "_is_mine", lambda st: st.st_ino != theirs)
    problem = owner.prepare_run_dir({"state_dir": str(state)})
    assert problem.fix == f"rm {state / 'run'}" and "chown" not in problem


def test_another_running_annzarro_is_not_answered_with_a_command_that_removes_its_file(tmp_path, monkeypatch):
    state = _state(tmp_path, 0o755)
    config = {"state_dir": str(state)}
    path = owner.run_dir(config) / owner.VIEWS_MARK
    path.parent.mkdir(mode=0o700, exist_ok=True)
    path.write_text(json.dumps({"pid": os.getppid(), "started": None}), encoding="utf-8")
    monkeypatch.setattr(owner.process, "alive", lambda pid, started: True)
    problem = owner.another_start(config)
    assert problem.fix is None and f"Stop the other AnnZarro (process {os.getppid()})" in problem.advice
    assert f"rm {path}" in problem.advice and "another state directory" in problem.advice


def test_the_sentence_reads_as_sentences(tmp_path):
    state = _state(tmp_path, 0o775)
    problem = owner.permission_problem({"state_dir": str(state)})
    assert str(problem) == f"{problem.reason}. Run `chmod go-w {state}`, then restart AnnZarro."
    assert str(owner.Problem("it is held", advice="Start it on another port")) == "it is held. Start it on another port."


def test_a_state_directory_that_cannot_be_used_is_a_problem_and_not_a_crash(tmp_path):
    (tmp_path / "file").write_text("x", encoding="utf-8")
    problem = owner.prepare_run_dir({"state_dir": str(tmp_path / "file")})
    assert problem and str(tmp_path / "file") in problem.reason
    assert "Errno" not in problem and "Not a directory" not in problem, "library text stays in the log"


# ---- what the page is told ---------------------------------------------------------------------------------------------------

def _blocked(tmp_path, auth=False, **config):
    _state(tmp_path, 0o775)
    app = make_agent_app(tmp_path, auth=auth, **config)
    assert "annzarro_agent" not in app.extensions
    return app


def test_the_unlocked_machine_is_told_the_reason_and_the_command(tmp_path):
    app = _blocked(tmp_path)
    reply = app.test_client().get(PROBLEM)
    assert reply.status_code == 200 and reply.headers["Cache-Control"] == "no-store"
    assert reply.get_json() == {"cannot_start": True, "reason": app.extensions["annzarro_agent_problem"].reason,
                                "fix": f"chmod go-w {tmp_path / 'state'}", "advice": None}
    assert not [h for h in reply.headers.keys() if h.lower().startswith("access-control-")]


@pytest.mark.parametrize("environ,headers", [({"REMOTE_ADDR": "10.1.2.3"}, {}), ({}, {"X-Forwarded-For": "10.1.2.3"})])
def test_without_sign_in_another_machine_is_told_only_that_it_could_not_start(tmp_path, environ, headers):
    app = _blocked(tmp_path)
    reply = app.test_client().get(PROBLEM, environ_base=environ, headers=headers)
    assert reply.get_json() == {"cannot_start": True}


def test_a_name_this_server_does_not_answer_to_is_refused(tmp_path):
    app = _blocked(tmp_path)
    assert app.test_client().get(PROBLEM, headers={"Host": "evil.example"}).status_code == 403


def test_with_sign_in_only_an_administrator_is_told_the_path(tmp_path):
    from annzarro.tests.server.admin_helpers import ADMIN, USER, login
    app = _blocked(tmp_path, auth=True)
    assert app.test_client().get(PROBLEM).status_code == 401
    assert login(app, USER).get(PROBLEM).get_json() == {"cannot_start": True}
    assert login(app, ADMIN).get(PROBLEM).get_json()["fix"] == f"chmod go-w {tmp_path / 'state'}"


@pytest.mark.parametrize("auth", [False, True])
def test_the_page_carries_the_cannot_start_script_and_not_the_agent_interface(tmp_path, auth):
    from annzarro.tests.server.admin_helpers import ADMIN, login
    app = _blocked(tmp_path, auth=auth)
    client = login(app, ADMIN) if auth else app.test_client()
    page = client.get("/").get_data(as_text=True)
    assert "js/agents/blocked.js" in page and "js/agents/boot.js" not in page and "agents.css" in page
    assert str(tmp_path / "state") not in page, "the page holds no path: it asks for it"


def test_agents_off_has_no_cannot_start_route_or_script(tmp_path):
    _state(tmp_path, 0o775)
    app = make_app(tmp_path, auth=False, state_dir=str(tmp_path / "state"))
    assert "annzarro_agent_problem" not in app.extensions and app.test_client().get(PROBLEM).status_code == 404
    assert "blocked.js" not in app.test_client().get("/").get_data(as_text=True)


def test_every_reason_agents_stay_off_is_shown_not_only_the_permissions(tmp_path, monkeypatch):
    monkeypatch.setattr(owner, "run_host", lambda config: None)
    app, said = _app(tmp_path)
    told = app.test_client().get(PROBLEM).get_json()
    assert told["fix"] is None and "holds no address" in told["reason"] and "annzarro start" in told["advice"]
    assert "Agent features are off" in said and told["reason"] in said
