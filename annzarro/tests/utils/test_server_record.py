"""``server.json``: written by every foreground server into its state directory (review M2-bridgefix M1, L4)."""
import os
import stat

from annzarro.utils import server_record


def test_a_link_planted_at_the_old_temporary_name_is_never_followed(tmp_path):
    """M1: another account plants ``server.json.<pid>.tmp -> a file of yours`` in a group-writable state directory."""
    state = tmp_path / "state"
    state.mkdir()
    victim = tmp_path / "bashrc"
    victim.write_text("precious\n", encoding="utf-8")
    for name in (f"server.json.{os.getpid()}.tmp", "server.json.tmp", f".server.json.{os.getpid()}.tmp"):
        os.symlink(victim, state / name)
    assert server_record.write(state, "127.0.0.1", 8765, str(tmp_path)) == state / "server.json"
    assert victim.read_text(encoding="utf-8") == "precious\n"
    assert server_record.read(state)["port"] == 8765


def test_a_link_planted_at_server_json_itself_is_replaced_not_followed(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    victim = tmp_path / "target"
    victim.write_text("precious\n", encoding="utf-8")
    os.symlink(victim, state / "server.json")
    server_record.write(state, "127.0.0.1", 1, str(tmp_path))
    assert victim.read_text(encoding="utf-8") == "precious\n" and not (state / "server.json").is_symlink()


def test_the_record_is_mode_0600_and_leaves_no_temporary_file(tmp_path):
    """L4: a record readable by others would tell them which port and folder to aim at."""
    state = tmp_path / "state"
    path = server_record.write(state, "127.0.0.1", 8765, str(tmp_path))
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert [p.name for p in state.iterdir()] == ["server.json"]


def test_an_unwritable_state_directory_gives_none_and_no_leftovers(tmp_path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setattr(os, "replace", lambda *a, **k: (_ for _ in ()).throw(OSError("full")))
    assert server_record.write(state, "127.0.0.1", 1, str(tmp_path)) is None
    assert list(state.iterdir()) == []
