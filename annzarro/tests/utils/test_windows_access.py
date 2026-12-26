"""Who can open a file on Windows, from the bytes of its owner and access list."""
import os
import subprocess

import pytest

from annzarro.tests.agent.bridge.winlike import ADMINISTRATORS, CLOSED, EVERYONE, FULL, ME, OWNER_RIGHTS, READ, SYSTEM, USERS, descriptor
from annzarro.utils import windows_access

OTHER = "S-1-5-21-1-2-3-1002"
#: O:BA, D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;OW), written out by hand
BYTES = bytes.fromhex("01000490 14000000 00000000 00000000 24000000" "01020000 00000005 20000000 20020000" "02004C00 03000000"
                      "00031400 FF011F00 01010000 00000005 12000000" "00031800 FF011F00 01020000 00000005 20000000 20020000"
                      "00031400 FF011F00 01010000 00000003 04000000")


def judge(monkeypatch, tmp_path, data, writing=False):
    monkeypatch.setattr(windows_access, "_me", lambda: ME)
    monkeypatch.setattr(windows_access, "_descriptor", lambda path: data)
    return windows_access.problem(tmp_path, writing)


def test_the_bytes_are_read_as_windows_writes_them():
    assert windows_access._parsed(BYTES) == (ADMINISTRATORS, [(0, FULL, SYSTEM), (0, FULL, ADMINISTRATORS), (0, FULL, OWNER_RIGHTS)])


@pytest.mark.parametrize("data", [CLOSED, BYTES, descriptor(ME), descriptor(ME, (0, FULL, ME), (1, FULL, EVERYONE), (0, FULL, "S-1-3-0"))],
                         ids=["made-0700", "of-administrators", "empty-list", "deny-and-creator"])
def test_a_folder_only_this_account_and_administrators_open_is_closed(monkeypatch, tmp_path, data):
    assert judge(monkeypatch, tmp_path, data) is None


NO_LIST = b"\1\0\0\x80" + descriptor(ME)[4:]
NULL_LIST = descriptor(ME)[:16] + bytes(4) + descriptor(ME)[20:]


@pytest.mark.parametrize("data, said", [
    (descriptor(ME, (0, FULL, ME), (0, READ, USERS), (0, 0x100000, EVERYONE)), f"is open to other accounts of this computer ({EVERYONE}, {USERS})"),
    (NO_LIST, f"({EVERYONE})"), (NULL_LIST, f"({EVERYONE})"),
    (descriptor(OTHER, (0, FULL, ME)), f"belongs to another account ({OTHER})"),
    (descriptor(ME, (9, FULL, ME)), "cannot be read"), (CLOSED[:-6], "cannot be read"), (b"", "cannot be read"),
], ids=["others", "no-list", "null-list", "owner", "unknown-kind", "cut", "nothing"])
def test_what_others_can_open_or_nobody_can_read_is_said(monkeypatch, tmp_path, data, said):
    assert said in judge(monkeypatch, tmp_path, data).what


def test_the_command_leaves_the_folder_to_this_account_and_administrators(monkeypatch, tmp_path):
    full = " ".join(f'"*{who}:(OI)(CI)F"' for who in (ME, SYSTEM, ADMINISTRATORS))
    assert judge(monkeypatch, tmp_path, descriptor(ME, (0, READ, USERS))).command == f'icacls "{tmp_path}" /inheritance:r /grant:r {full} /remove:g "*{USERS}"'


@pytest.mark.parametrize("path", ["C:\\a$b", "C:\\a`b", "C:\\%TEMP%", "C:\\a\u201cb", "D:\\"])
def test_a_path_a_shell_would_read_otherwise_gets_no_command(monkeypatch, path):
    monkeypatch.setattr(os.path, "realpath", str)
    found = judge(monkeypatch, path, descriptor(ME, (0, READ, USERS)))
    assert f"({USERS})" in found.what and "Properties" in found.what and found.command is None


@pytest.mark.parametrize("right", [0x2, 0x4, 0x10, 0x40, 0x100, 0x10000, 0x40000, 0x80000, 0x10000000, 0x40000000])
def test_reading_is_no_writing_and_each_right_to_change_is(monkeypatch, tmp_path, right):
    assert judge(monkeypatch, tmp_path, descriptor(ME, (0, READ, USERS)), writing=True) is None
    assert judge(monkeypatch, tmp_path, descriptor(ME, (0, READ | right, USERS)), writing=True)


@pytest.mark.skipif(os.name != "nt", reason="asks Windows itself")
def test_windows_itself_a_new_folder_is_closed_an_opened_one_is_not_and_the_command_closes_it(tmp_path):
    folder = tmp_path / "keys"
    folder.mkdir(mode=0o700)
    (folder / "key").write_text("x", encoding="utf-8")
    assert windows_access.problem(folder) is None and windows_access.problem(folder / "key") is None
    subprocess.run(["icacls", str(folder), "/grant", f"*{USERS}:(OI)(CI)R"], check=True)
    for path in (folder / "key", folder):
        found = windows_access.problem(path)
        assert f"({USERS})" in found.what
    subprocess.run(found.command, check=True)
    assert windows_access.problem(folder) is None and windows_access.problem(folder / "key") is None
