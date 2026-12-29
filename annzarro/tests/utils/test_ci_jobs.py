"""The CI jobs for what one Linux host cannot run (full-suite.yml), the targeted runs (targeted.yml) and the switches that make their
tests fail instead of skip (design/agents/CI.md)."""
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
import zlib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
GITHUB = ROOT / ".github"
WORKFLOWS = GITHUB / "workflows"
NEW_JOBS = ("macos-listeners", "two-users", "macos-queued", "stock-zlib")
SECOND = "annzarro/tests/server/test_agent_owner.py::test_two_real_identities"
SECOND_PAGE = "annzarro/tests/server/test_agent_owner.py::test_the_second_users_page_shows_only_the_lock"
SECOND_KEY = "annzarro/tests/server/test_agent_two_users.py::test_a_second_account_gets_nothing_of_a_connected_agent"


def script(name):
    spec = importlib.util.spec_from_file_location(name, GITHUB / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def triggers(name):
    return load(WORKFLOWS / name)[True]              # PyYAML reads the key `on` as True


def runs(job):
    return "\n".join(step.get("run", "") for step in job["steps"])


def uses(job):
    return [step.get("uses") for step in job["steps"]]


# ---- full-suite.yml ------------------------------------------------------------------------------------------------------------

def test_the_verdict_waits_for_every_new_job_and_reads_every_result():
    jobs = load(WORKFLOWS / "full-suite.yml")["jobs"]
    verdict = jobs["verdict"]
    assert set(NEW_JOBS) <= set(verdict["needs"])
    [step] = verdict["steps"]
    assert step["env"]["RESULTS"] == "${{ join(needs.*.result, ' ') }}"
    for results, ok in (("success success success", True), ("success failure success", False), ("success skipped", False)):
        done = subprocess.run(["bash", "-e", "-c", step["run"]], capture_output=True,
                              env={**os.environ, "RESULT": "success", "RELEASE_ZARR_RESULT": "success", "RESULTS": results})
        assert (done.returncode == 0) is ok, results


@pytest.mark.parametrize("name", NEW_JOBS)
def test_a_new_job_runs_with_l3_and_fails_on_a_skip(name):
    job = load(WORKFLOWS / "full-suite.yml")["jobs"][name]
    assert job["needs"] == "plan" and "needs.plan.outputs.run == 'true'" in job["if"] and "partial != 'true'" in job["if"]
    assert job["env"]["ANNZARRO_FAIL_ON_SKIP"] == "1" and "timeout-minutes" in job
    checkout = job["steps"][0]
    assert checkout["with"]["ref"] == "${{ github.event.workflow_run.head_sha || '' }}", "the commit Tests tested"


def test_the_macos_job_runs_without_the_alias_first_then_with_it():
    job = load(WORKFLOWS / "full-suite.yml")["jobs"]["macos-listeners"]
    assert job["runs-on"] == "macos-latest"
    names = [s.get("uses") or s.get("name") for s in job["steps"]]
    alias = names.index("./.github/actions/lo0-alias")
    without, with_ = job["steps"][alias - 1]["run"], job["steps"][alias + 1]["run"]
    assert "check_no_alias_run.py" in without and "check_no_alias_run" not in with_
    for command in (without, with_):
        for name in ("test_listeners.py", "test_agent_guards.py", "test_agent_owner.py"):
            assert f"annzarro/tests/server/{name}" in command
        assert f"--deselect {SECOND}" in command and f"--deselect {SECOND_PAGE}" in command
    setup = next(s for s in job["steps"] if s.get("uses") == "./.github/actions/setup-annzarro")
    assert "server" in setup["with"]["extras"].split(","), "gunicorn"
    action = runs(load(GITHUB / "actions" / "lo0-alias" / "action.yml")["runs"])
    assert "ifconfig lo0 alias 127.0.0.2" in action and "ANNZARRO_REQUIRE_LO0_ALIAS=1" in action


def test_the_two_user_job_runs_the_test_after_the_second_user_action():
    job = load(WORKFLOWS / "full-suite.yml")["jobs"]["two-users"]
    assert job["runs-on"].startswith("ubuntu") and "./.github/actions/second-user" in uses(job)
    assert uses(job).index("./.github/actions/second-user") < len(job["steps"]) - 1
    assert all(test in runs(job) for test in (SECOND, SECOND_PAGE, SECOND_KEY))
    setup = next(s for s in job["steps"] if s.get("uses") == "./.github/actions/setup-annzarro")
    assert setup["with"]["browser"] == "true" and job["steps"][-1]["env"]["ANNZARRO_REQUIRE_BROWSER"] == "1"
    action = runs(load(GITHUB / "actions" / "second-user" / "action.yml")["runs"])
    for part in ("useradd", "NOPASSWD", "sudo -n -H -u", "ANNZARRO_TEST_SECOND_USER=$user", "ANNZARRO_REQUIRE_SECOND_USER=1"):
        assert part in action


def _spelled(job, command):
    """``command`` with the job's ``env`` put in, as its shell does."""
    return re.sub(r"\$([A-Z_]+)\b", lambda m: str(job.get("env", {}).get(m.group(1), m.group())), command)


def _tests_of(job):
    """The files a job's pytest commands run, with globs, folders and the lists in the job's ``env`` resolved. ``--ignore`` leaves out no file that
    is named, by a glob too."""
    named = re.findall(r"(--deselect (?=\S+\.py(?:\s|$)))?(annzarro/tests/[\w/*]+(?:\.py)?)", _spelled(job, runs(job)))
    files = {out: {f.relative_to(ROOT).as_posix() for ignore, name in named if bool(ignore) is out for p in ROOT.glob(name)
                   for f in ([p] if p.is_file() else p.rglob("test_*.py"))} for out in (True, False)}
    assert all(list(ROOT.glob(name)) for _, name in named), named
    return files[False] - files[True]


def test_the_nightly_runs_no_branch_unless_the_repository_names_one():
    plan = load(WORKFLOWS / "full-suite.yml")["jobs"]["plan"]
    assert plan["env"]["NIGHTLY_EXTRA"] == "${{ vars.L3_NIGHTLY_REFS || 'main' }}"
    assert '[ "$ref" = main ] && continue' in runs(plan)


def test_the_browser_jobs_let_one_browser_start_its_sandbox_and_no_other_program():
    """`annzarro export` is tried as a user runs it, with no flag of the tests'. The runner's own rule stays as it is for all the rest."""
    action = "./.github/actions/chromium-sandbox"
    full, targeted_jobs = (load(WORKFLOWS / name)["jobs"] for name in ("full-suite.yml", "targeted.yml"))
    for job, when in ((full["test"], "matrix.browser"), (full["partial"], None), (targeted_jobs["run"], "matrix.browser && runner.os == 'Linux'")):
        steps = job["steps"]
        [at] = [i for i, name in enumerate(uses(job)) if name == action]
        assert steps[at].get("if") == when and re.search("pytest|targeted_tests.py run", steps[at + 1]["run"])
    assert sorted(name for name, job in full.items() if action in uses(job)) == ["partial", "test"], "these jobs alone"
    [step] = load(GITHUB / "actions" / "chromium-sandbox" / "action.yml")["runs"]["steps"]
    assert step["run"].count("profile playwright-headless-shell") == 1 and 'profile playwright-headless-shell "$shell" ' in step["run"], "one program, by its path"
    assert "sysctl" not in step["run"] and "--no-sandbox" not in step["run"]
    assert "\nPROFILE\n" in step["run"], "the shell finds the end of the profile"


def test_the_agents_run_on_macos_and_the_verdict_waits_for_them():
    jobs = load(WORKFLOWS / "full-suite.yml")["jobs"]
    job = jobs["macos-agents"]
    assert job["runs-on"] == "macos-latest" and "macos-agents" in jobs["verdict"]["needs"] and "continue-on-error" not in job
    every = {p.relative_to(ROOT).as_posix() for folder in ("agent/bridge", "server") for p in (ROOT / "annzarro" / "tests" / folder).glob("test_*.py")
             if folder == "agent/bridge" or p.name.startswith("test_agent")}
    assert every <= _tests_of(job) | _tests_of(jobs["macos-listeners"]), "every test of the helper and of the agents' server"
    assert not _tests_of(job) & _tests_of(jobs["macos-listeners"]), "nothing twice"
    steps = job["steps"][2:]
    assert all("-p annzarro.tests.failures_at_once " in _spelled(job, step["run"]) for step in steps), "a step that runs out of time has said what failed"
    assert sum(step["timeout-minutes"] for step in steps) < job["timeout-minutes"], "a hang fails its step; the job does not run out of time"
    assert all(step["if"] == "${{ !cancelled() }}" for step in steps[1:]), "one step that fails does not keep the others from running"


def test_a_web_sites_certificate_is_judged_on_every_system_and_a_red_counts():
    jobs = load(WORKFLOWS / "full-suite.yml")["jobs"]
    job = jobs["site-certificates"]
    assert "site-certificates" in jobs["verdict"]["needs"] and job["if"] == jobs["test"]["if"]
    assert set(job["strategy"]["matrix"]["os"]) == {"ubuntu-24.04", "windows-latest", "macos-latest", "macos-15"} and job["strategy"]["fail-fast"] is False
    assert job["runs-on"] == "${{ matrix.os }}" and job["timeout-minutes"] == 15 and "continue-on-error" not in job
    setup = next(s["with"] for s in job["steps"] if s.get("uses") == "./.github/actions/setup-annzarro")
    assert setup["app-python"] == "true" and setup["browser"] == "false"
    refused, others = [s for s in job["steps"] if "pytest" in s.get("run", "")]
    assert "test_site_certificates_refused.py" in refused["run"] and "/test_site_certificates.py" in others["run"]
    assert refused["env"] == {"ANNZARRO_FAIL_ON_SKIP": "1"} and "env" not in others, "nothing of the first may be skipped"
    assert not any("continue-on-error" in s for s in (refused, others)) and "if" not in refused and others["if"] == "${{ !cancelled() }}"
    records = [s for s in job["steps"] if "certificate_check.py" in s.get("run", "")]
    assert records and all(s["continue-on-error"] is True and "recorded" in s["name"] for s in records), "what is only recorded fails nothing, and says so"


def test_every_test_of_the_desktop_app_runs_from_the_checkout_and_on_the_packaged_app():
    tests = sorted(p.name for p in (ROOT / "annzarro" / "desktop" / "electron" / "test").glob("*.js"))
    assert "settings-window.js" in tests
    jobs = load(WORKFLOWS / "full-suite.yml")["jobs"]
    source = jobs["desktop-app"]
    assert "for test in annzarro/desktop/electron/test/*.js; do" in runs(source) and "port_clash_test.py" in runs(source)
    assert "desktop-app" in jobs["verdict"]["needs"]
    packaged = runs(load(WORKFLOWS / "build.yml")["jobs"]["build"])
    assert [t for t in tests if f"electron/test/{t}" not in packaged] == []


def test_the_agents_on_windows_block_nothing():
    jobs = load(WORKFLOWS / "full-suite.yml")["jobs"]
    job = jobs["windows-agents"]
    assert job["runs-on"] == "windows-latest" and job["continue-on-error"] is True and "timeout-minutes" in job
    assert not [name for name, other in jobs.items() if "windows-agents" in other.get("needs", [])]
    assert {"annzarro/tests/agent/bridge/test_key_connect.py", "annzarro/tests/server/test_agent_entrance.py",
            "annzarro/tests/server/test_access_windows.py", "annzarro/tests/server/test_windows_port.py"} <= _tests_of(job)
    assert all(step["shell"] == "bash" for step in job["steps"] if "run" in step), "the globs are the shell's"
    commands = [_spelled(job, step["run"]) for step in job["steps"][2:]]
    for command in commands:
        assert "--continue-on-collection-errors" in command, "one file that Windows cannot import does not keep the others from running"
        assert "-p annzarro.tests.failures_at_once " in command and "--tb=short" in command, "a step that runs out of time has said what failed"
    assert sum(step["timeout-minutes"] for step in job["steps"][2:]) < job["timeout-minutes"], "a hang fails its step; the job does not run out of time"
    assert all(step["if"] == "${{ !cancelled() }}" for step in job["steps"][3:]), "one step that fails does not keep the others from running"
    assert commands[0].split()[-2:] == ["annzarro/tests/server/test_access_windows.py", "annzarro/tests/server/test_paths_windows.py"], "apart, and first"
    parts = {}
    for command in commands[1:]:
        [shard] = re.findall(r" --shard (\d+/\d+)(?=\s|$)", command)
        parts.setdefault(command.replace(f" --shard {shard}", ""), []).append(shard)
    assert len(parts) == 2, "the helper's list and the server's, each part of a list with the same options"
    for shards in parts.values():
        n = int(shards[0].split("/")[1])
        assert sorted(shards) == sorted(f"{k}/{n}" for k in range(1, n + 1)), "every part of each list, once"


def test_the_agents_run_with_an_openssl_that_has_the_post_quantum_key_exchange_and_with_one_that_has_not():
    jobs = load(WORKFLOWS / "full-suite.yml")["jobs"]
    asked = {name: next(s["with"].get("app-python") for s in jobs[name]["steps"] if s.get("uses") == "./.github/actions/setup-annzarro")
             for name in ("macos-agents", "windows-agents", "release-zarr", "test")}
    assert asked == {"macos-agents": "true", "windows-agents": "true", "release-zarr": None, "test": "${{ matrix.app_python && 'true' || 'false' }}"}
    cells = jobs["test"]["strategy"]["matrix"]["include"]
    assert {c["name"] for c in cells if c.get("app_python")} == {c["name"] for c in cells if "ESLint" in c["name"] and c["python"] == "3.13"}
    [step] = [s for s in load(GITHUB / "actions" / "setup-annzarro" / "action.yml")["runs"]["steps"] if s.get("if") == "inputs.app-python == 'true'"]
    freeze = next(s for s in load(WORKFLOWS / "build.yml")["jobs"]["build"]["steps"] if s.get("name") == "Freeze the server")
    assert step["env"] == freeze["env"], "the Python the desktop app is built with"


def test_the_pages_vendored_files_are_there_before_uvs_python_and_a_failed_download_fails_the_step():
    """On macOS 26 uv's Python refused the certificate of code.jquery.com, the first download; without them the page does not start."""
    fetch = "python scripts/vendor_assets.py"
    steps = load(GITHUB / "actions" / "setup-annzarro" / "action.yml")["runs"]["steps"]
    [python] = [i for i, s in enumerate(steps) if str(s.get("uses", "")).startswith("actions/setup-python@")]
    [uvs] = [i for i, s in enumerate(steps) if s.get("if") == "inputs.app-python == 'true'"]
    assert [i for i, s in enumerate(steps) if fetch in s.get("run", "").splitlines()] == [python + 1] and python + 1 < uvs
    freeze = next(s for s in load(WORKFLOWS / "build.yml")["jobs"]["build"]["steps"] if s.get("name") == "Freeze the server")
    lines = freeze["run"].splitlines()
    assert fetch in lines and lines.index(fetch) < next(i for i, line in enumerate(lines) if "build_server.py" in line)


def test_every_job_that_sets_up_annzarro_has_the_same_node():
    """A runner's own Node is another version: V8's last digits differ, and the reference vectors are exact."""
    steps = load(GITHUB / "actions" / "setup-annzarro" / "action.yml")["runs"]["steps"]
    [node] = [s for s in steps if str(s.get("uses", "")).startswith("actions/setup-node@")]
    assert "if" not in node and node["with"]["node-version"] == "25"


def test_read_the_docs_may_build_with_every_extension_of_ours():
    """It builds with ``-j auto``, where Sphinx warns of an extension that is not safe for it, and a warning fails the build."""
    conf = (ROOT / "docs" / "conf.py").read_text(encoding="utf-8")
    listed = re.findall(r'"([\w.]+)"', re.search(r"^extensions = \[(.*?)\]", conf, re.M | re.S).group(1))
    ours = [p for p in (ROOT / "docs" / "_tools" / f"{name}.py" for name in listed) if p.exists()]
    assert len(ours) >= 5
    assert [p.name for p in ours if '{"parallel_read_safe": True, "parallel_write_safe": True,' not in p.read_text(encoding="utf-8")] == []


def test_the_queued_jobs_name_their_tests():
    jobs = load(WORKFLOWS / "full-suite.yml")["jobs"]
    queued = runs(jobs["macos-queued"])
    assert "test_settle[large-three_plots_in_turn]" in queued and "for i in 1 2 3 4 5" in queued
    zlib_job = jobs["stock-zlib"]
    assert "test_bundle_size.py" in runs(zlib_job)
    assert any(s.get("env", {}).get("ANNZARRO_REQUIRE_STOCK_ZLIB") == "1" for s in zlib_job["steps"])
    for job in jobs.values():
        for test in re.findall(r"annzarro/tests/[\w/]+\.py(?:::\w+)?", runs(job) if "steps" in job else ""):
            path, _, function = test.partition("::")
            assert (ROOT / path).is_file(), test
            assert not function or f"def {function}(" in (ROOT / path).read_text(encoding="utf-8"), test


# ---- which workflow a ci/targeted-** push starts -------------------------------------------------------------------------------

def test_targeted_runs_on_its_branches_only():
    assert triggers("targeted.yml") == {"push": {"branches": ["ci/targeted-**"]}}


def test_no_other_workflow_fires_on_a_targeted_branch():
    for path in sorted(WORKFLOWS.glob("*.yml")):
        on = load(path)[True]
        on = {name: None for name in ([on] if isinstance(on, str) else on)} if not isinstance(on, dict) else on
        if path.name == "targeted.yml" or "push" not in on:
            continue
        push = on["push"] or {}
        if "branches" not in push:
            assert list(push) == ["tags"], f"{path.name}: a push filter that lets every branch through"
            continue
        # the branch patterns in use: plain names and a `prefix/**`
        for pattern in push["branches"]:
            assert pattern == "main" or re.fullmatch(r"(?!ci/)\w[\w.-]*/\*\*", pattern), f"{path.name}: {pattern}"


def test_targeted_workflow_reads_the_list_and_sets_up_what_it_asks():
    jobs = load(WORKFLOWS / "targeted.yml")["jobs"]
    assert "targeted_tests.py matrix" in runs(jobs["plan"])
    run = jobs["run"]
    assert run["strategy"]["matrix"] == "${{ fromJSON(needs.plan.outputs.matrix) }}" and run["runs-on"] == "${{ matrix.os }}"
    conditions = {s["uses"]: s.get("if") for s in run["steps"] if "uses" in s}
    assert conditions["./.github/actions/lo0-alias"] == "matrix.lo0"
    assert conditions["./.github/actions/second-user"] == "matrix.second_user"
    assert "targeted_tests.py run ${{ matrix.index }}" in runs(run)
    pin = next(s for s in run["steps"] if s.get("if") == "matrix.zarr2")
    assert '"zarr<3"' in pin["run"] and "matrix.zarr2 && '3.11'" in str(run["steps"])
    cells = targeted.matrix(targeted.parse(f"[ubuntu-24.04 zarr2]\n{LISTENERS}\n[ubuntu-24.04]\n{LISTENERS}\n"))["include"]
    assert [c["zarr2"] for c in cells] == [True, False]


# ---- the list and its reader ---------------------------------------------------------------------------------------------------

targeted = script("targeted_tests")
LISTENERS = "annzarro/tests/server/test_listeners.py"


def test_the_committed_list_is_the_demonstration():
    sections = targeted.parse((GITHUB / "targeted-tests.txt").read_text(encoding="utf-8"))
    assert [(s["os"], s["flags"], s["ids"]) for s in sections] == [
        ("ubuntu-24.04", [], [LISTENERS]), ("macos-latest", ["lo0-alias"], [LISTENERS])]
    cells = targeted.matrix(sections)["include"]
    assert [(c["lo0"], c["second_user"], c["browser"]) for c in cells] == [(False, False, False), (True, False, False)]


@pytest.mark.parametrize("text, why", [
    ("", "no section"), ("# only a comment\n\n", "no section"), (LISTENERS + "\n", "before the first section"),
    ("[ubuntu-24.04]\n", "without test ids"), (f"[ubuntu-24.04]\n{LISTENERS}\n[macos-latest]\n", "without test ids"),
    ("[]\n", "test id"), (f"[solaris]\n{LISTENERS}\n", "unknown runner"), (f"[ubuntu-24.04 sudo]\n{LISTENERS}\n", "unknown flag"),
    (f"[macos-latest second-user]\n{LISTENERS}\n", "needs a ubuntu runner"),
    (f"[ubuntu-24.04 lo0-alias]\n{LISTENERS}\n", "needs a macos runner"),
    (f"[ubuntu-24.04 repeat=1]\n{LISTENERS}\n", "repeat=N"), (f"[ubuntu-24.04 repeat=41]\n{LISTENERS}\n", "repeat=N"),
    (f"[ubuntu-24.04 repeat=2 repeat=3]\n{LISTENERS}\n", "repeat=N"), (f"[ubuntu-24.04 repeat=]\n{LISTENERS}\n", "unknown flag"),
    ("[ubuntu-24.04]\n-k listeners\n", "starts with annzarro/"), ("[ubuntu-24.04]\nannzarro/../x.py\n", "starts with annzarro/"),
    (f"[ubuntu-24.04]\n{LISTENERS} -x\n", "not a test id"),
    ("[ubuntu-24.04]\nannzarro/tests/server/test_nothing.py\n", "no such file")])
def test_a_malformed_list_is_refused(text, why):
    with pytest.raises(targeted.Malformed, match=why):
        targeted.parse(text)


def test_an_empty_list_fails_the_plan_step(tmp_path, monkeypatch, capsys):
    empty = tmp_path / "list.txt"
    empty.write_text("# nothing\n")
    monkeypatch.setattr(targeted, "FILE", str(empty))
    assert targeted.main(["matrix"]) != 0 and "::error" in capsys.readouterr().out


def test_the_command_of_a_section():
    plain = {"os": "ubuntu-24.04", "flags": [], "ids": [LISTENERS + "::test_x[a-b]"]}
    argv, env = targeted.command(plain)
    assert argv[-1] == LISTENERS + "::test_x[a-b]" and "-n" not in argv and env == {"ANNZARRO_FAIL_ON_SKIP": "1"}
    for section in ({**plain, "ids": ["annzarro/tests/browser/test_rapid_settle.py"]}, {**plain, "ids": ["annzarro/tests"]},
                    {**plain, "ids": ["annzarro/tests/e2e"]}, {**plain, "flags": ["browser"]}):
        argv, env = targeted.command(section)
        assert argv[argv.index("-n") + 1] == "2" and env["ANNZARRO_REQUIRE_BROWSER"] == "1"
    assert targeted.command({**plain, "flags": ["may-skip"]})[1] == {}


@pytest.mark.parametrize("codes, expected, runs_made", [((0, 0, 0), 0, 3), ((0, 1, 0), 1, 3)])
def test_a_repeated_section_makes_every_run_and_fails_if_one_failed(monkeypatch, capsys, codes, expected, runs_made):
    [section] = targeted.parse(f"[ubuntu-24.04 repeat=3]\n{LISTENERS}\n")
    left = list(codes)
    monkeypatch.setattr(targeted.subprocess, "call", lambda *a, **k: left.pop(0))
    assert targeted.run(section) == expected and len(codes) - len(left) == runs_made
    assert f"REPEAT passed {codes.count(0)} of 3" in capsys.readouterr().out


# ---- the run without the alias -------------------------------------------------------------------------------------------------

def _junit(tmp_path, *cases):
    body = "".join(f'<testcase classname="c" name="t{n}">{inner}</testcase>' for n, inner in enumerate(cases))
    path = tmp_path / "r.xml"
    path.write_text(f"<testsuites><testsuite>{body}</testsuite></testsuites>")
    return str(path)


def test_without_the_alias_only_a_failure_that_says_it_needs_the_address_is_expected(tmp_path):
    judge = script("check_no_alias_run").judge
    needs = '<failure message="this test needs 127.0.0.2">x</failure>'
    other = '<failure message="assert 127.0.0.2 == ::1">x</failure>'
    assert judge(_junit(tmp_path, "", ""), 0)[1]
    assert judge(_junit(tmp_path, "", needs), 1)[1]
    assert not judge(_junit(tmp_path, "", other), 1)[1]
    assert not judge(_junit(tmp_path, needs, '<error message="boom"/>'), 1)[1]
    assert not judge(_junit(tmp_path), 0)[1], "no test ran"
    assert not judge(_junit(tmp_path, ""), 1)[1], "pytest failed and no failure is listed"
    for rc in (2, 4, 5, 137):
        assert not judge(_junit(tmp_path, ""), rc)[1], rc


# ---- the switches: a missing precondition fails, nothing skips -----------------------------------------------------------------

def _pytest(*args, env=None, prelude=""):
    keep = {k: v for k, v in os.environ.items() if not k.startswith(("ANNZARRO_REQUIRE_", "ANNZARRO_TEST_SECOND", "ANNZARRO_FAIL"))}
    code = f"import sys, pytest\n{prelude}\nsys.exit(pytest.main(sys.argv[1:]))"
    return subprocess.run([sys.executable, "-c", code, "-q", "-p", "no:cacheprovider", "-rsfE", *args], cwd=str(ROOT),
                          env={**keep, **(env or {})}, capture_output=True, text=True, encoding="utf-8", timeout=300)


@pytest.mark.parametrize("test", [SECOND, SECOND_KEY])
def test_without_a_second_user_the_two_identity_test_skips_and_under_the_switch_fails(test):
    skipped = _pytest(test)
    assert skipped.returncode == 0 and "1 skipped" in skipped.stdout, skipped.stdout
    failed = _pytest(test, env={"ANNZARRO_REQUIRE_SECOND_USER": "1"})
    assert failed.returncode == 1 and "1 failed" in failed.stdout and "names no second" in failed.stdout, failed.stdout


def test_without_127_0_0_2_the_listener_tests_fail_under_the_switch():
    refused = ("import socket\nreal = socket.socket.bind\n"
               "def bind(sock, address):\n"
               "    if address[0] == '127.0.0.2':\n        raise OSError(99, 'refused by the test')\n"
               "    return real(sock, address)\n"
               "socket.socket.bind = bind")
    args = ("--collect-only", LISTENERS)
    assert _pytest(*args, prelude=refused).returncode == 0
    failed = _pytest(*args, env={"ANNZARRO_REQUIRE_LO0_ALIAS": "1"}, prelude=refused)
    assert failed.returncode != 0 and "127.0.0.2 cannot be bound" in failed.stdout, failed.stdout


def test_stock_zlib_is_required_only_under_the_switch(monkeypatch):
    spec = importlib.util.spec_from_file_location("bundle_size", ROOT / "annzarro" / "tests" / "static" / "test_bundle_size.py")
    bundle = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bundle)
    monkeypatch.setattr(zlib, "ZLIB_RUNTIME_VERSION", "1.3.1.zlib-ng")
    monkeypatch.delenv("ANNZARRO_REQUIRE_STOCK_ZLIB", raising=False)
    bundle.require_stock_zlib()
    monkeypatch.setenv("ANNZARRO_REQUIRE_STOCK_ZLIB", "1")
    with pytest.raises(pytest.fail.Exception, match="zlib-ng"):
        bundle.require_stock_zlib()
    monkeypatch.setattr(zlib, "ZLIB_RUNTIME_VERSION", "1.3")
    bundle.require_stock_zlib()


@pytest.mark.parametrize("body, plain, strict", [
    ("import pytest\ndef test_a():\n    pytest.skip('no')\n", 0, 1),
    ("import pytest\n@pytest.mark.skipif(True, reason='no')\ndef test_a():\n    pass\n", 0, 1),
    ("import pytest\npytest.importorskip('no_such_module_here')\ndef test_a():\n    pass\n", 5, 2),
    ("import pytest\n@pytest.mark.xfail(reason='known', strict=True)\ndef test_a():\n    assert 0\n", 0, 0)])
def test_fail_on_skip(tmp_path, body, plain, strict):
    (tmp_path / "test_planted.py").write_text(body)
    args = ("-p", "annzarro.tests.skip_fails", "--rootdir", str(tmp_path), "-c", os.devnull, str(tmp_path / "test_planted.py"))
    assert _pytest(*args).returncode == plain
    done = _pytest(*args, env={"ANNZARRO_FAIL_ON_SKIP": "1"})
    assert done.returncode == strict, done.stdout


def test_the_suites_own_conftest_has_the_fail_on_skip_hooks():
    done = _pytest(SECOND, env={"ANNZARRO_FAIL_ON_SKIP": "1"})
    assert done.returncode == 1 and "ANNZARRO_FAIL_ON_SKIP" in done.stdout, done.stdout


# ---- what an id may be, and how long the list may be ---------------------------------------------------------------------------

FUNCTION = LISTENERS + "::test_the_run_files_address_is_a_literal_this_server_holds"


@pytest.mark.parametrize("tail", [
    "::test_a b", "::test_a;id", "::test_a$(id)", "::test_a`id`", "::test_a -x", "::-k", "::test_a::--co", "::test_a[x y]",
    "::test_a[$HOME]", "::test_a[a;b]", "::test_a[`id`]", "::test_a['x']", "::test_a[\"x\"]", "::test_a[a|b]", "::test_a[a&b]",
    "::test_a[(x)]", "::test_a[a\\b]", "::test_a[<x>]", "::test_a[x]y", "::test_a[", "::", "[x]", "::test_a[é]", "::1test"])
def test_an_id_is_matched_against_a_strict_pattern(tail):
    with pytest.raises(targeted.Malformed, match="not a test id"):
        targeted.parse(f"[ubuntu-24.04]\n{LISTENERS}{tail}\n")


@pytest.mark.parametrize("test_id", [
    "annzarro/tests", "annzarro/tests/server/", LISTENERS, FUNCTION, FUNCTION + "[0.0.0.0-None-http://127.0.0.1:8000]",
    "annzarro/tests/browser/test_rapid_settle.py::test_settle[large-three_plots_in_turn]", LISTENERS + "::TestX::test_a[a=1,b%2]"])
def test_the_ids_in_use_are_accepted(test_id):
    assert targeted.parse(f"[ubuntu-24.04]\n{test_id}\n")[0]["ids"] == [test_id]


def test_the_list_is_capped():
    def section(runner, n):
        return f"[{runner}]\n" + f"{LISTENERS}\n" * n
    targeted.parse(section("ubuntu-24.04", 25) + section("macos-latest", 24) + section("windows-latest", 1))
    with pytest.raises(targeted.Malformed, match="more than 50 test ids"):
        targeted.parse(section("ubuntu-24.04", 26) + section("macos-latest", 25))
    with pytest.raises(targeted.Malformed, match="more than 3 runners"):
        targeted.parse("".join(section(r, 1) for r in ("ubuntu-24.04", "macos-latest", "windows-latest", "macos-14")))
    targeted.parse(section("ubuntu-24.04", 1) * 6)
    with pytest.raises(targeted.Malformed, match="more than 6 sections"):
        targeted.parse(section("ubuntu-24.04", 1) * 7)
    assert (targeted.MAX_IDS, targeted.MAX_RUNNERS, targeted.MAX_SECTIONS) == (50, 3, 6)


# ---- a browser test is one wherever it lives -----------------------------------------------------------------------------------

@pytest.mark.parametrize("body, browser", [
    ("import playwright.sync_api\n", True),
    ("from playwright.sync_api import sync_playwright\n", True),
    ("import pytest\nplaywright = pytest.importorskip('playwright.sync_api')\n", True),
    ("def test_a():\n    import pytest\n    pytest.importorskip('playwright.sync_api')\n", True),
    ("SCRIPT = 'from playwright.sync_api import sync_playwright'\n", True),
    ("def test_a(page):\n    pass\n", True),
    ("class TestA:\n    def test_a(self, browser):\n        pass\n", True),
    ("import pytest\n@pytest.mark.asks_before_links\ndef test_a():\n    pass\n", True),
    ("from annzarro.tests.headless.need_browser import require_browser\n", True),
    ("from annzarro.tests.headless import need_browser\n", True),
    ("from annzarro.tests import helper\n", True),
    ("from annzarro.tests.helper import thing\n", True),
    ("import os\n# playwright is not used here\ndef test_a(tmp_path):\n    '''a page'''\n", False),
    ("from annzarro.tests import plain\n", False),
    ("from ..helper import thing\n", True),
    ("from .beside import server  # a fixture\n", True),
    ("from . import beside\n", True),
    ("from ..plain import thing\n", False)])
def test_a_browser_test_is_known_by_what_it_uses_not_by_its_folder(tmp_path, body, browser):
    tests = tmp_path / "annzarro" / "tests"
    (tests / "server").mkdir(parents=True)
    (tests / "helper.py").write_text("from playwright.sync_api import Page\n")
    (tests / "plain.py").write_text("import os\n")
    (tests / "server" / "test_a.py").write_text(body)
    (tests / "server" / "beside.py").write_text("from playwright import sync_api\n")
    for listed in ("annzarro/tests/server/test_a.py", "annzarro/tests/server/test_a.py::test_a", "annzarro/tests/server"):
        section = {"os": "ubuntu-24.04", "flags": [], "ids": [listed]}
        assert targeted.is_browser(section, root=str(tmp_path)) is browser, listed


def test_the_browser_tests_of_this_tree_are_recognised():
    def browser(*ids):
        return targeted.is_browser({"flags": [], "ids": list(ids)})
    assert browser(SECOND_PAGE), "the second user's page check, under tests/server"
    assert browser("annzarro/tests/integration/test_render_check.py")
    assert not browser(LISTENERS), "the demonstration needs no browser"
    assert not browser("annzarro/tests/static/test_bundle_size.py")
    for name in ("test_dataset_stale_load.py", "test_address_names_dataset.py", "test_part_step_browser.py"):
        assert browser(f"annzarro/tests/e2e/{name}"), "takes its browser from a module beside it"
    unseen = [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / "annzarro" / "tests" / "browser").glob("test_*.py"))
              if not browser(p.relative_to(ROOT).as_posix())]
    # those that run the page's scripts under Node and open no browser
    assert all("playwright" not in (ROOT / p).read_text(encoding="utf-8") for p in unseen), unseen


# ---- what the second-user action does with sudo --------------------------------------------------------------------------------

def test_every_sudo_of_the_second_user_action_is_one_that_is_needed_and_says_why():
    [step] = load(GITHUB / "actions" / "second-user" / "action.yml")["runs"]["steps"]
    lines = [line.strip() for line in step["run"].splitlines()]
    assert not [line for line in lines if "ldconfig" in line or "ld.so.conf" in line], "the hosted Python is linked with an rpath"
    assert [line for line in lines if re.search(r"\bchmod\b", line)] == [
        "sudo chmod 440 /etc/sudoers.d/annzarro-second-user", 'while [ "$d" != / ]; do sudo chmod o+x "$d"; d=$(dirname "$d"); done']
    opened = next(i for i, line in enumerate(lines) if "chmod o+x" in line)
    guard = [line for line in lines[:opened] if line.startswith("if ")]
    assert guard and 'test -r "$GITHUB_WORKSPACE/pyproject.toml"' in guard[-1], "only when B cannot read the checkout"
    for part in ("useradd", "tee /etc/sudoers.d/", "chmod o+x"):
        at = next(i for i, line in enumerate(lines) if part in line and not line.startswith("#"))
        assert any(line.startswith("#") for line in lines[max(0, at - 4):at]), f"no reason above: {part}"


@pytest.mark.parametrize("workflow, job", [("full-suite.yml", "two-users"), ("targeted.yml", "run")])
def test_a_checkout_the_second_user_can_read_holds_no_token(workflow, job):
    steps = load(WORKFLOWS / workflow)["jobs"][job]["steps"]
    [checkout] = [s for s in steps if str(s.get("uses", "")).startswith("actions/checkout@")]
    assert checkout["with"]["persist-credentials"] is False


# ---- tests.yml: L1 as two jobs and the required check over them ---------------------------------------------------------------

def test_the_two_l1_jobs_run_in_parallel_one_lane_each_on_the_same_setup():
    jobs = load(WORKFLOWS / "tests.yml")["jobs"]
    a, b = jobs["l1-browser"], jobs["l1-rest"]
    assert "needs" not in a and "needs" not in b
    assert a["runs-on"] == b["runs-on"] and a["steps"][1] == b["steps"][1], "same runner, same setup step"
    assert "scripts/gate.py L1 --lane A" in runs(a) and "scripts/gate.py L1 --lane B" in runs(b)
    assert "canary-linux.json" in runs(b) and "canary-linux.json" not in runs(a)


def test_the_l1_check_fails_unless_both_jobs_passed():
    [step] = load(WORKFLOWS / "tests.yml")["jobs"]["l1"]["steps"]
    for a in ("success", "failure", "cancelled", "skipped"):
        for b in ("success", "failure", "cancelled", "skipped"):
            done = subprocess.run(["bash", "-e", "-c", step["run"]], capture_output=True,
                                  env={**os.environ, "BROWSER": a, "REST": b})
            assert (done.returncode == 0) is (a == b == "success"), (a, b)


def test_a_listed_test_belongs_to_the_job_its_folder_says():
    """CI.md: tests/browser and tests/e2e run in job A, every other Python test in job B."""
    lanes = json.loads((ROOT / "annzarro" / "tests" / "layers" / "l1.json").read_text(encoding="utf-8"))["lanes"]
    in_page = ("annzarro/tests/browser/", "annzarro/tests/e2e/")
    assert [t["id"] for t in lanes["browser"]["tests"] if not t["id"].startswith(in_page)] == []
    assert [t["id"] for t in lanes["python"]["tests"] if t["id"].startswith(in_page)] == []


def test_a_run_that_is_stopped_has_already_printed_its_failures(tmp_path):
    (tmp_path / "test_planted.py").write_text(
        "import time\nimport pytest\n\n"
        "@pytest.fixture\ndef broken_end():\n    yield\n    raise OSError('from the teardown')\n\n"
        "def test_one():\n    assert 'planted' == 'failure'\n\n"
        "def test_two(broken_end):\n    pass\n\n"
        "def test_three():\n    time.sleep(30)\n")
    said = tmp_path / "said.txt"
    with open(said, "w") as out:
        run = subprocess.Popen([sys.executable, "-m", "pytest", "-v", "-n", "1", "-p", "no:cacheprovider", "-p", "annzarro.tests.failures_at_once", "--tb=short",
                                "--rootdir", str(tmp_path), "-c", os.devnull, str(tmp_path / "test_planted.py")],
                               cwd=str(ROOT), stdout=out, stderr=subprocess.STDOUT)
    try:
        end = time.monotonic() + 60
        while "ERROR" not in said.read_text() and run.poll() is None and time.monotonic() < end:
            time.sleep(0.1)
        time.sleep(1)
    finally:
        run.kill()
        run.wait(30)
    text = said.read_text()
    assert "short test summary" not in text, "stopped before its end"
    assert "--- failed: test_planted.py::test_one" in text and "assert 'planted' == 'failure'" in text, text
    assert "--- error at teardown: test_planted.py::test_two" in text and "OSError: from the teardown" in text, text
