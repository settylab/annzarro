"""annzarro.agent.handoff: ``panel-sets link``, ``save`` and ``open --print``, in every store format."""
import json
import socket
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


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def config_for(tmp_path, port=None, data_dir=None):
    path = tmp_path / "site.yaml"
    path.write_text(f"server:\n  host: 127.0.0.1\n  port: {port or free_port()}\n  data_dir: {data_dir or tmp_path}\n")
    return str(path)


def set_file(tmp_path, name="Agent figure", **extra):
    path = tmp_path / "agent-set.json"
    path.write_text(json.dumps(sample_set(name, **extra)))
    return str(path)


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
    import webbrowser
    monkeypatch.setattr(webbrowser, "open", lambda *a, **k: pytest.fail("a browser window was opened"))
    monkeypatch.setattr(handoff, "_start", lambda *a, **k: pytest.fail("a server was started"))


def test_open_print_without_a_running_server_starts_nothing(dataset, tmp_path, no_window):
    port = free_port()
    out = handoff.open(dataset, set_file(tmp_path), print_only=True, config_path=config_for(tmp_path, port=port))
    assert out["server"] == "would_start" and out["browser_opened"] is False
    assert out["url"].startswith(f"http://127.0.0.1:{port}/?dataset_path=") and "#view=z1." in out["url"]
    path, _ = view_from_link(out["url"])
    assert path == dataset.rsplit("/", 1)[1]


def test_open_print_uses_the_running_server_that_holds_the_dataset(dataset, tmp_path, no_window):
    server = HTTPServer(("127.0.0.1", 0), Healthy)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        port = server.server_address[1]
        out = handoff.open(dataset, set_file(tmp_path), print_only=True, config_path=config_for(tmp_path, port=port))
        assert out["server"] == "running" and out["url"].startswith(f"http://127.0.0.1:{port}/?dataset_path=")
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        other = handoff.open(dataset, set_file(tmp_path), print_only=True,
                             config_path=config_for(tmp_path, port=port, data_dir=elsewhere))
        assert other["server"] == "would_start"                       # its data directory does not hold the dataset
        assert not other["url"].startswith(f"http://127.0.0.1:{port}/")      # and the busy port is not reused
    finally:
        server.shutdown()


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
    assert main(["panel-sets", "link", dataset, "nothing", "--config", cfg]) == 2
