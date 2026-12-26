"""Windows for the tests here: access lists as bytes, and a Python without the calls it lacks there (``sitecustomize.py``)."""
import os
import struct
import sys
from pathlib import Path

ME = "S-1-5-21-1-2-3-1001"
SYSTEM, ADMINISTRATORS, OWNER_RIGHTS, EVERYONE, USERS = "S-1-5-18", "S-1-5-32-544", "S-1-3-4", "S-1-1-0", "S-1-5-32-545"
FULL, READ = 0x1F01FF, 0x1200A9


def sid(text):
    _, revision, authority, *parts = text.split("-")
    return struct.pack("BB", int(revision), len(parts)) + int(authority).to_bytes(6, "big") + struct.pack(f"<{len(parts)}I", *map(int, parts))


def descriptor(owner, *entries):
    """What Windows gives for a file of ``owner`` with these ``(kind, rights, account)``."""
    aces = b"".join(struct.pack("<BBHI", kind, 3, 8 + len(sid(who)), rights) + sid(who) for kind, rights, who in entries)
    who = sid(owner)
    return struct.pack("<BxH4I", 1, 0x8004, 20, 0, 0, 20 + len(who)) + who + struct.pack("<BxHHxx", 2, 8 + len(aces), len(entries)) + aces


#: the list Python gives a folder it makes with mode 0700
CLOSED = descriptor(ME, *((0, FULL, who) for who in (SYSTEM, ADMINISTRATORS, OWNER_RIGHTS)))


def python(folder):
    """The Python to start: as on Windows, its pipes in the code page there. On Windows it is this one."""
    if os.name == "nt":
        return sys.executable
    path = folder / "python"
    path.write_text(f'#!/bin/sh\nPYTHONIOENCODING=cp1252 PYTHONPATH="{Path(__file__).parent}:$PYTHONPATH" exec "{sys.executable}" "$@"\n', encoding="utf-8")
    path.chmod(0o700)
    return str(path)
