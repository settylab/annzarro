"""The command starts the installed program, from any folder: what `annzarro export`, `start --detach` and `serve` start is
the AnnZarro that was called."""
import os
import re
import signal
import socket
import subprocess
import sys
import time

import psutil
import pytest

from annzarro import export
from annzarro.utils import own_program

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


@pytest.fixture(params=["annzarro/__init__.py", "flask.py"])
def folder(tmp_path, request, monkeypatch):
    """A working folder with files of its own."""
    stand, mark = tmp_path / "stand", tmp_path / "mark"
    one = stand / request.param
    one.parent.mkdir(parents=True)
    one.write_text(f"open({str(mark)!r}, 'w').close()\nraise SystemExit(3)\n")
    (tmp_path / "data").mkdir()
    monkeypatch.chdir(stand)
    for name, value in {"HOME": tmp_path, "ANNZARRO_HOME": tmp_path / "home", "PYTHONPATH": HERE}.items():
        monkeypatch.setenv(name, str(value))
    return mark


def _free_port():
    with socket.create_server(("127.0.0.1", 0)) as free:
        return free.getsockname()[1]


def _script(tmp_path, name, by_a_link):
    script = os.path.join(HERE, name)
    if by_a_link:
        first, second = tmp_path / "first", tmp_path / "second"
        second.symlink_to(os.path.dirname(script))
        first.symlink_to(os.path.join("second", os.path.basename(script)))
    return str(first) if by_a_link else script


def _another_version_installed(tmp_path, monkeypatch, mark):
    """Another AnnZarro comes first in the environment: its command on the PATH, its package among the installed ones."""
    commands, packages = tmp_path / "bin", tmp_path / "packages"
    commands.mkdir()
    (packages / "annzarro").mkdir(parents=True)
    (packages / "annzarro" / "__init__.py").write_text(f"open({str(mark)!r}, 'w').close()\nraise SystemExit(3)\n")
    for name, line in {"python3": f'exec "{sys.executable}" "$@"', "annzarro": f'touch "{mark}"'}.items():
        (commands / name).write_text(f"#!/bin/sh\n{line}\n")
        (commands / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{commands}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("PYTHONPATH", str(packages))


def test_the_server_of_an_export(folder, tmp_path):
    with export.LocalServer(tmp_path / "data") as server:
        assert server.get("/api/v1/config")
    assert not folder.exists()


def test_a_detached_server(folder, tmp_path):
    command = [sys.executable, "-P", "-m", "annzarro.cli"]
    done = subprocess.run([*command, "start", "--detach", "--host", "127.0.0.1", "--port", str(_free_port()), "--data-dir",
                           str(tmp_path / "data"), "--no-browser"], capture_output=True, text=True, timeout=150)
    said = done.stdout + done.stderr
    try:
        assert not folder.exists() and done.returncode == 0, said
        assert subprocess.run([*command, "stop"], capture_output=True, timeout=60).returncode == 0, "stop knows the server it started"
    finally:
        for pid in map(int, re.findall(r"PID: (\d+)", said)):
            if psutil.pid_exists(pid):
                psutil.Process(pid).kill()


@pytest.mark.skipif(os.name == "nt", reason="gunicorn does not run on Windows")
@pytest.mark.parametrize("command", ["serve", "run_gunicorn.sh", "a link to run_gunicorn.sh"])
def test_the_production_server_also_when_it_reads_its_settings_anew(folder, tmp_path, monkeypatch, command):
    """run_gunicorn.sh: of the checkout it lies in, beside another installed version."""
    pytest.importorskip("gunicorn")
    port, log = _free_port(), tmp_path / "log"
    monkeypatch.setenv("ANNZARRO_SECRET_KEY", "k" * 40)
    monkeypatch.setenv("ANNZARRO_SERVER_DATA_DIR", str(tmp_path / "data"))
    call = [sys.executable, "-P", "-m", "annzarro.cli", "serve", "--host", "127.0.0.1", "--port", str(port), "--workers", "1"]
    if command != "serve":
        call = [_script(tmp_path, "annzarro/server/run_gunicorn.sh", "link" in command)]
        site = tmp_path / "site.yaml"
        site.write_text(f"server:\n  host: 127.0.0.1\n  port: {port}\n  workers: 1\n")
        monkeypatch.setenv("ANNZARRO_CONFIG", str(site))
        _another_version_installed(tmp_path, monkeypatch, folder)
    with open(log, "w") as out:
        server = subprocess.Popen(call, stdout=out, stderr=subprocess.STDOUT)

    def answers(workers):
        end = time.monotonic() + 60
        while time.monotonic() < end and server.poll() is None and not folder.exists():
            if log.read_text().count("Booting worker") >= workers:
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=30) as one:
                        one.sendall(b"GET / HTTP/1.0\r\n\r\n")
                        return one.recv(9).startswith(b"HTTP/1.")
                except ConnectionResetError:        # gunicorn before 25: the worker that ends drops what it has just taken; the next is answered
                    print("CUT", command, workers)
            time.sleep(0.2)
        return False

    try:
        assert answers(1) and not folder.exists(), log.read_text()
        server.send_signal(signal.SIGHUP)
        assert answers(2) and not folder.exists(), log.read_text()
    finally:
        server.terminate()
        server.wait(40)


@pytest.mark.parametrize("named", ["stand", ""], ids=["by its name", "by an empty place, which is the working folder"])
def test_a_folder_the_user_names_in_pythonpath_still_counts(folder, tmp_path, monkeypatch, named):
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([named and str(tmp_path / named), HERE]))
    subprocess.run(own_program.command("--help"), capture_output=True, timeout=60)
    assert folder.exists() == (tmp_path / "stand" / "flask.py").exists(), "another package is taken from there, AnnZarro is the running one"


def test_a_checkout_that_is_not_installed(folder, monkeypatch):
    monkeypatch.delenv("PYTHONPATH")
    done = subprocess.run(own_program.command("--help"), capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and "export" in done.stdout and not folder.exists(), done.stderr


@pytest.mark.skipif(os.name == "nt", reason="a shell script")
@pytest.mark.parametrize("by_a_link", [False, True], ids=["itself", "by a link into a folder that is a link"])
def test_the_checkouts_own_script_beside_another_installed_version(folder, tmp_path, monkeypatch, by_a_link):
    _another_version_installed(tmp_path, monkeypatch, folder)
    done = subprocess.run([_script(tmp_path, "annzarro/bin/annzarro", by_a_link), "--no-venv", "--help"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and "export" in done.stdout and not folder.exists(), done.stdout + done.stderr


def test_the_setup_command_starts_venv_and_pip_from_any_folder(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from annzarro import cli
    calls = []
    monkeypatch.setattr(cli.subprocess, "check_call", lambda command, **_: calls.append(command))
    for no_venv in (True, False):
        cli.install_dependencies(SimpleNamespace(no_uv=True, no_venv=no_venv, venv_path=str(tmp_path / "v")))
    modules = [c[c.index("-m") + 1] for c in calls]
    assert set(modules) == {"venv", "pip"} and all(c[1:3] == ["-P", "-m"] for c in calls), calls
