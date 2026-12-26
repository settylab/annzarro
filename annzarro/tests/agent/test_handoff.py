"""annzarro.agent.handoff: ``panel-sets link``, ``save`` and ``open --print``, in every store format."""
import json
import os
import socket
import subprocess
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from annzarro.agent import handoff
from annzarro.cli import main
from annzarro.core import dataset_panel_sets
from annzarro.export import list_panel_sets
from annzarro.headless.recipe import view_from_link
from annzarro.tests.core.panel_sets_store import KINDS, make_store, sample_set


REAL_POPEN = subprocess.Popen          # the double of `no_window` replaces subprocess.Popen; these tests make their own helper processes


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def config_for(tmp_path, port=None, data_dir=None):
    path = tmp_path / "site.yaml"
    path.write_text(f"server:\n  host: 127.0.0.1\n  port: {port or free_port()}\n  data_dir: {data_dir or tmp_path}\n"
                    f"  state_dir: {tmp_path / 'state'}\n")
    return str(path)


def set_file(tmp_path, name="Agent figure", **extra):
    path = tmp_path / "agent-set.json"
    path.write_text(json.dumps(sample_set(name, **extra)))
    return str(path)


@pytest.fixture(autouse=True)
def own_state_dir(tmp_path, monkeypatch):
    """The user's state directory ("your own") is tmp_path/state in every test here (the environment ranks above a configuration file)."""
    monkeypatch.setenv("ANNZARRO_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("ANNZARRO_SERVER_STATE_DIR", raising=False)


@pytest.fixture(params=KINDS)
def dataset(request, tmp_path):
    return make_store(request.param, tmp_path)


def test_link_round_trips_through_view_from_link(dataset, tmp_path):
    cfg = config_for(tmp_path)
    text = handoff.link(dataset, set_file(tmp_path), config_path=cfg)
    assert text.startswith("?dataset_path=") and "#view=z1." in text
    path, view = view_from_link("http://x/" + text)
    assert path == dataset.rsplit("/", 1)[1]                       # inside the data directory: the relative path
    original = sample_set()["view"]
    assert view["layout"] == original["layout"] and view["constants"] == original["constants"]
    assert "path" not in view["store"] and "abs" not in view["store"]      # no place of the author's leaks into the link
    assert "someone" not in text and "/home" not in urllib.parse.unquote(text)


LOST = {"n": 20, "where": [{"col": "ghost", "op": "in", "values": ["a", "b"]}, {"col": "cluster", "op": "in", "values": ["1", "gone"]}], "balance": "ghost"}


def test_link_and_save_pass_the_subset_whole(dataset, tmp_path):
    """A column the dataset lacks and values it lacks stay in the set a link carries and a stored set holds (design-0100-filter-intent, M1)."""
    base = sample_set("Filtered")
    path = tmp_path / "subset-set.json"
    path.write_text(json.dumps({**base, "view": {**base["view"], "subset": LOST}}))
    _, view = view_from_link("http://x/" + handoff.link(dataset, str(path), config_path=config_for(tmp_path)))
    assert view["subset"] == LOST
    handoff.save(dataset, str(path), "Filtered")
    assert dataset_panel_sets.read_set(dataset, "Filtered")["set"]["view"]["subset"] == LOST


def test_the_sets_top_level_description_travels_in_the_links_view(dataset, tmp_path):
    """Design D2(a), review r2 M1: `link` and `open` copied only `view`, so a description written the authoring way was lost."""
    cfg = config_for(tmp_path)
    path = tmp_path / "described.json"
    path.write_text(json.dumps({**sample_set("Described"), "description": "Two ages, one colour range."}))
    _, view = view_from_link("http://x/" + handoff.link(dataset, str(path), config_path=cfg))
    assert view["description"] == "Two ages, one colour range."
    _, via_open = view_from_link(handoff.open(dataset, str(path), print_only=True, config_path=cfg)["url"])
    assert via_open["description"] == "Two ages, one colour range."
    # a view's own description wins, and a set with none adds none
    base = sample_set("Both")
    path.write_text(json.dumps({**base, "description": "top", "view": {**base["view"], "description": "inner"}}))
    assert view_from_link("http://x/" + handoff.link(dataset, str(path), config_path=cfg))[1]["description"] == "inner"
    assert "description" not in view_from_link("http://x/" + handoff.link(dataset, set_file(tmp_path), config_path=cfg))[1]


def test_link_with_base_is_the_whole_address(dataset, tmp_path):
    cfg = config_for(tmp_path)
    tail = handoff.link(dataset, set_file(tmp_path), config_path=cfg)
    assert handoff.link(dataset, set_file(tmp_path), base="https://annzarro.example.org/", config_path=cfg) == \
        "https://annzarro.example.org/" + tail
    assert handoff.link(dataset, set_file(tmp_path), base="https://annzarro.example.org/app", config_path=cfg) == \
        "https://annzarro.example.org/app/" + tail
    for bad in ("ftp://x/", "annzarro.example.org", "https://x/?a=1", "https://x/#f"):
        with pytest.raises(handoff.HandoffError, match="--base"):
            handoff.link(dataset, set_file(tmp_path), base=bad, config_path=cfg)


def test_link_outside_the_data_directory_names_the_absolute_path(dataset, tmp_path):
    other = tmp_path / "elsewhere"
    other.mkdir()
    path, _ = view_from_link("http://x/" + handoff.link(dataset, set_file(tmp_path), config_path=config_for(tmp_path, data_dir=other)))
    assert path.startswith("/") and path.endswith(dataset.rsplit("/", 1)[1])


def test_link_with_base_refuses_a_dataset_outside_the_data_directory(dataset, tmp_path):
    """Review M1-r2 L5: a local absolute path (user name, folder layout) must not land in an address made for a remote server."""
    other = tmp_path / "elsewhere"
    other.mkdir()
    cfg = config_for(tmp_path, data_dir=other)
    with pytest.raises(handoff.HandoffError, match="data directory"):
        handoff.link(dataset, set_file(tmp_path), base="https://annzarro.example.org/", config_path=cfg)
    # without --base the address is for this machine's own server: the absolute path stays as before
    assert handoff.link(dataset, set_file(tmp_path), config_path=cfg).startswith("?dataset_path=")
    # inside the data directory it works, and says only the relative path
    text = handoff.link(dataset, set_file(tmp_path), base="https://annzarro.example.org/", config_path=config_for(tmp_path))
    assert str(tmp_path) not in urllib.parse.unquote(text) and "/home" not in urllib.parse.unquote(text)


def test_link_with_base_names_no_path_of_this_machine_in_any_case(dataset, tmp_path):
    for data_dir in (None, tmp_path / "nowhere"):
        cfg = tmp_path / "c.yaml"
        cfg.write_text("server:\n  host: 127.0.0.1\n" + (f"  data_dir: {data_dir}\n" if data_dir else ""))
        try:
            text = handoff.link(dataset, set_file(tmp_path), base="https://h.example.org/", config_path=str(cfg))
        except handoff.HandoffError:
            continue
        assert str(tmp_path) not in urllib.parse.unquote(text)


def test_link_of_a_stored_set_and_of_a_set_without_a_view(tmp_path):
    stored = make_store("v2", tmp_path, sets={"fig": sample_set("Figure 2")}, default="fig")
    cfg = config_for(tmp_path)
    assert view_from_link("http://x/" + handoff.link(stored, "dataset:Figure 2", config_path=cfg))[1]["layout"]
    old = tmp_path / "old.json"
    old.write_text(json.dumps({"name": "old", "panelConfigs": {"a": {"id": "a"}}}))
    with pytest.raises(handoff.HandoffError, match="no view"):
        handoff.link(stored, str(old), config_path=cfg)
    with pytest.raises(handoff.HandoffError):
        handoff.link(stored, "no such set", config_path=cfg)
    with pytest.raises(handoff.HandoffError, match="Name the panel set"):
        handoff.link(stored, "", config_path=cfg)


def test_link_too_long_is_refused(dataset, tmp_path, monkeypatch):
    monkeypatch.setattr(handoff, "MAX_LINK_CHARS", 100)
    with pytest.raises(handoff.HandoffError, match="characters"):
        handoff.link(dataset, set_file(tmp_path), config_path=config_for(tmp_path))


def test_save_then_list_panel_sets(dataset, tmp_path):
    out = handoff.save(dataset, set_file(tmp_path, "Whatever it was called"), "Agent figure", default=True)
    assert out["created"] is True and out["default"] == out["key"] and out["name"] == "Agent figure"
    listed = list_panel_sets(dataset)
    assert [(s["name"], s["default"]) for s in listed] == [("Agent figure", True)]
    stored = dataset_panel_sets.read_set(dataset, out["key"])["set"]
    assert "path" not in stored["view"]["store"] and "datasetAbs" not in stored        # cleaned as Save in dataset does


def test_save_refuses_a_taken_name_unless_overwrite(dataset, tmp_path):
    handoff.save(dataset, set_file(tmp_path), "Figure")
    with pytest.raises(handoff.HandoffError) as caught:
        handoff.save(dataset, set_file(tmp_path), "Figure")
    assert caught.value.reason == "exists"
    again = handoff.save(dataset, set_file(tmp_path), "Figure", overwrite=True)
    assert again["created"] is False and len(list_panel_sets(dataset)) == 1


def test_save_without_default_leaves_the_default_alone(dataset, tmp_path):
    handoff.save(dataset, set_file(tmp_path), "First", default=True)
    handoff.save(dataset, set_file(tmp_path), "Second")
    assert {s["name"]: s["default"] for s in list_panel_sets(dataset)} == {"First": True, "Second": False}


def test_save_refuses_what_is_not_a_set(dataset, tmp_path):
    junk = tmp_path / "junk.json"
    junk.write_text("{}")
    with pytest.raises(handoff.HandoffError):
        handoff.save(dataset, str(junk), "Junk")
    assert list_panel_sets(dataset) == []


class Healthy(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'{"status": "ok"}' if self.path == handoff.HEALTH else b"{}"
        self.send_response(200 if self.path == handoff.HEALTH else 404)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def no_window(monkeypatch):
    """The browser, a started server and any child process are doubles that fail the test when used."""
    import subprocess
    import webbrowser
    monkeypatch.setattr(webbrowser, "open", lambda *a, **k: pytest.fail("a browser window was opened"))
    monkeypatch.setattr(handoff, "_start", lambda *a, **k: pytest.fail("a server was started"))
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("a child process was run"))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("a child process was started"))


@pytest.fixture
def health_server():
    """A program that answers /api/v1/health on a loopback port, as any AnnZarro (or a foreigner) does."""
    server = HTTPServer(("127.0.0.1", 0), Healthy)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()


def hand_off_files(tmp_path):
    return list((tmp_path / "state" / "hand-off").rglob("*")) if (tmp_path / "state" / "hand-off").exists() else []


def test_open_print_without_a_running_server_starts_nothing(dataset, tmp_path, no_window):
    port = free_port()
    out = handoff.open(dataset, set_file(tmp_path), print_only=True, config_path=config_for(tmp_path, port=port))
    assert out["server"] == "would_start" and out["browser_opened"] is False
    assert out["url"].startswith(f"http://127.0.0.1:{port}/?dataset_path=") and "#view=z1." in out["url"]
    path, _ = view_from_link(out["url"])
    assert path == dataset.rsplit("/", 1)[1]
    assert hand_off_files(tmp_path) == []


def test_open_without_start_and_without_a_server_opens_and_starts_nothing(dataset, tmp_path, no_window):
    """Amendment 5 B1: no child process, no file under <state>/hand-off/, not_running, the browser double not called."""
    port = free_port()
    out = handoff.open(dataset, set_file(tmp_path), config_path=config_for(tmp_path, port=port))
    assert out["server"] == "not_running" and out["browser_opened"] is False
    assert out["url"].startswith(f"http://127.0.0.1:{port}/?dataset_path=") and "#view=z1." in out["url"]
    assert "--start" in out["note"] and "nothing was opened" in out["note"]
    assert hand_off_files(tmp_path) == []
    assert not (tmp_path / "state" / "hand-off").exists()


def test_a_foreign_program_answering_health_is_not_a_running_server(dataset, tmp_path, no_window, health_server):
    """Amendment 5 B2: a health answer alone never counts, here on the configured port with the dataset in the data directory."""
    out = handoff.open(dataset, set_file(tmp_path), config_path=config_for(tmp_path, port=health_server))
    assert out["server"] == "not_running" and out["browser_opened"] is False


def make_record(tmp_path, port, data_dir=None, pid=None, host="127.0.0.1", state="state"):
    from annzarro.utils import server_record
    path = tmp_path / state
    path.mkdir(exist_ok=True)
    (path / "server.json").write_text(json.dumps({"pid": pid or os.getpid(), "host": host, "port": port,
                                                  "data_dir": str(data_dir or tmp_path), "started": "now"}))
    return path


def test_open_uses_your_running_server_that_holds_the_dataset(dataset, tmp_path, no_window, health_server, monkeypatch):
    """The record is in your state directory, its process is yours and listens on the port, and it holds the dataset."""
    make_record(tmp_path, health_server)       # this process is the program that listens: alive, yours, listening
    cfg = config_for(tmp_path, port=free_port())            # the configured port is NOT the record's: the record decides
    out = handoff.open(dataset, set_file(tmp_path), print_only=True, config_path=cfg)
    assert out["server"] == "running" and out["url"].startswith(f"http://127.0.0.1:{health_server}/?dataset_path=")
    assert view_from_link(out["url"])[0] == dataset.rsplit("/", 1)[1]
    opened = []
    import webbrowser
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: opened.append(url) or True)
    out = handoff.open(dataset, set_file(tmp_path), config_path=cfg)
    # the browser is given a 0600 file that sends it on, never the link itself (M2-CONTRACT 3h item 4, L21; was: opened == [out["url"]])
    assert out["server"] == "running" and out["browser_opened"] is True and len(opened) == 1 and opened[0].startswith("file://")
    assert opened[0] != out["url"] and "dataset_path" not in opened[0]


def test_a_running_server_whose_data_directory_lacks_the_dataset_is_not_used(dataset, tmp_path, no_window, health_server):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    make_record(tmp_path, health_server, data_dir=elsewhere)
    out = handoff.open(dataset, set_file(tmp_path), print_only=True, config_path=config_for(tmp_path))
    assert out["server"] == "would_start" and not out["url"].startswith(f"http://127.0.0.1:{health_server}/")


def test_a_record_of_a_process_that_is_not_yours_is_not_used(dataset, tmp_path, no_window, health_server, monkeypatch):
    import psutil
    from types import SimpleNamespace
    make_record(tmp_path, health_server)
    cfg = config_for(tmp_path)
    assert handoff.open(dataset, set_file(tmp_path), print_only=True, config_path=cfg)["server"] == "running"
    monkeypatch.setattr(psutil.Process, "uids", lambda self: SimpleNamespace(real=os.getuid() + 1))
    assert handoff.open(dataset, set_file(tmp_path), print_only=True, config_path=cfg)["server"] == "would_start"


def test_a_record_of_a_process_that_does_not_listen_there_is_not_used(dataset, tmp_path, no_window, health_server):
    """A live process of yours that is not the one holding the port (a foreigner answers there) does not make it running."""
    sleeper = REAL_POPEN([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        make_record(tmp_path, health_server, pid=sleeper.pid)
        out = handoff.open(dataset, set_file(tmp_path), print_only=True, config_path=config_for(tmp_path))
        assert out["server"] == "would_start"
    finally:
        sleeper.kill()
        sleeper.wait()


def test_a_dead_process_and_a_record_that_is_a_link_are_not_used(dataset, tmp_path, no_window, health_server):
    done = REAL_POPEN([sys.executable, "-c", "pass"])
    done.wait()
    make_record(tmp_path, health_server, pid=done.pid)
    cfg = config_for(tmp_path)
    assert handoff.open(dataset, set_file(tmp_path), print_only=True, config_path=cfg)["server"] == "would_start"
    good = make_record(tmp_path, health_server, state="other") / "server.json"
    (tmp_path / "state" / "server.json").unlink()
    (tmp_path / "state" / "server.json").symlink_to(good)               # a link to a good record is not a record of yours
    assert handoff.open(dataset, set_file(tmp_path), print_only=True, config_path=cfg)["server"] == "would_start"


def test_a_live_process_of_yours_holding_the_port_that_does_not_answer_as_annzarro_is_not_used(dataset, tmp_path, no_window):
    with socket.socket() as silent:                      # this process listens on the recorded port, and says nothing
        silent.bind(("127.0.0.1", 0))
        silent.listen()
        make_record(tmp_path, silent.getsockname()[1])
        out = handoff.open(dataset, set_file(tmp_path), print_only=True, config_path=config_for(tmp_path))
    assert out["server"] == "would_start"


def test_a_record_of_a_server_on_another_address_is_not_used(dataset, tmp_path, no_window, health_server, monkeypatch):
    monkeypatch.setattr(handoff, "_healthy", lambda *a, **k: True)          # only the address decides here
    make_record(tmp_path, health_server, host="10.1.2.3")           # a login server of the network is not the one on your loopback
    assert handoff.open(dataset, set_file(tmp_path), print_only=True, config_path=config_for(tmp_path))["server"] == "would_start"


def test_print_reports_the_configured_port_without_asking_the_host_about_ports(dataset, tmp_path, no_window, monkeypatch):
    """Review M1-r2 L9: the docs run `open --print`; its address must not change with what else runs on the machine that builds them."""
    monkeypatch.setattr(handoff, "_pick_port", lambda *a, **k: pytest.fail("a port was looked for"))
    monkeypatch.setattr(handoff, "_free", lambda *a, **k: pytest.fail("a port was probed"))
    with socket.socket() as busy:                                   # the configured port is taken by something else
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        cfg = config_for(tmp_path, port=port)
        for kwargs in ({"print_only": True}, {}):
            out = handoff.open(dataset, set_file(tmp_path), config_path=cfg, **kwargs)
            assert out["url"].startswith(f"http://127.0.0.1:{port}/?dataset_path=")
    other = free_port()
    out = handoff.open(dataset, set_file(tmp_path), print_only=True, config_path=config_for(tmp_path, port=other))
    assert out["url"].split("/")[2] == f"127.0.0.1:{other}"


def test_a_remote_dataset_cannot_be_opened_from_here(tmp_path, no_window):
    with pytest.raises(handoff.HandoffError, match="remote"):
        handoff.open("s3://bucket/x.zarr", set_file(tmp_path), config_path=config_for(tmp_path))


def test_cli_link_save_open(dataset, tmp_path, capsys, no_window):
    cfg, file = config_for(tmp_path), set_file(tmp_path)
    assert main(["panel-sets", "link", dataset, file, "--config", cfg, "--base", "https://h.example.org"]) == 0
    assert capsys.readouterr().out.startswith("https://h.example.org/?dataset_path=")
    assert main(["panel-sets", "save", dataset, file, "--name", "Agent figure", "--default"]) == 0
    assert 'Saved panel set "Agent figure"' in capsys.readouterr().out
    assert main(["panel-sets", "save", dataset, file, "--name", "Agent figure"]) == 2
    assert "--overwrite" in capsys.readouterr().err
    assert main(["panel-sets", "save", dataset, file, "--name", "Agent figure", "--overwrite"]) == 0
    capsys.readouterr()
    assert main(["panel-sets", "open", dataset, "dataset:Agent figure", "--print", "--config", cfg]) == 0
    captured = capsys.readouterr()
    assert captured.out.startswith("http://127.0.0.1:") and "would be started" in captured.err
    assert main(["panel-sets", "open", dataset, "dataset:Agent figure", "--config", cfg]) == 0          # no --start: nothing starts
    captured = capsys.readouterr()
    assert captured.out.startswith("http://127.0.0.1:") and "nothing was opened" in captured.err and "--start" in captured.err
    assert "No browser could be opened" not in captured.err
    with pytest.raises(SystemExit):                                                                 # one or the other
        main(["panel-sets", "open", dataset, "dataset:Agent figure", "--config", cfg, "--print", "--start"])
    assert main(["panel-sets", "link", dataset, "nothing", "--config", cfg]) == 2


def test_cli_link_save_open_print_json(dataset, tmp_path, capsys, no_window):
    cfg, file = config_for(tmp_path), set_file(tmp_path)

    def printed(*argv):
        try:
            status = main(["panel-sets", *argv, "--json"])
        except SystemExit as refused:                # a command without the option is a usage error
            status = refused.code
        assert status == 0, argv
        return json.loads(capsys.readouterr().out)

    assert printed("link", dataset, file, "--config", cfg) == {"link": handoff.link(dataset, file, config_path=cfg)}
    saved = printed("save", dataset, file, "--name", "Agent figure", "--default")
    assert saved["name"] == "Agent figure" and saved["created"] is True and saved["default"] and saved["key"] and saved["bytes"] > 0
    opened = printed("open", dataset, "dataset:Agent figure", "--print", "--config", cfg)
    assert set(opened) == {"url", "server", "browser_opened", "note"} and opened["server"] == "would_start"
    assert main(["panel-sets", "link", dataset, "nothing", "--config", cfg, "--json"]) == 2
    assert capsys.readouterr().out == ""                                       # a failure prints no document


def test_a_start_that_takes_too_long_is_said_and_has_the_time_the_command_itself_takes(tmp_path, monkeypatch):
    from annzarro.server.server import DETACH_WAIT_S

    def slow(command, timeout=None, **more):
        assert timeout > DETACH_WAIT_S
        raise subprocess.TimeoutExpired(command, timeout)
    monkeypatch.setenv("ANNZARRO_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(subprocess, "run", slow)
    with pytest.raises(handoff.HandoffError, match="did not start within"):
        handoff._start(make_store("v2", tmp_path, name="mine"), 1)
