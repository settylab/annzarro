"""The "open for writing" mark of an .h5ad file, who holds a file open, and clearing a stale mark.

A file with a version 2 or 3 superblock (written with ``libver="latest"`` or for SWMR; not what anndata writes by
default) carries consistency flags in its superblock. A writer that is killed leaves the write flag set, and HDF5 then
refuses every open, reading included ("file is already open for write"), although nobody holds the file. ``h5clear -s``
clears it, but that tool is not part of h5py's wheels and h5py has no call for it, so AnnZarro rewrites the flag byte and
the superblock checksum itself (5 bytes), as the format specification defines them.

Nothing here runs on its own: clearing is the owner's decision (``annzarro store repair --clear-write-flag``, and the
desktop app's confirmed action), only where no program has the file open, and the old bytes are kept in an undo
record so ``--restore-write-flag`` can put them back.

Holder names (``holders``) are information for the desktop app only; nothing acts on them.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import shutil
import struct
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple

from . import store_confine
from annzarro.utils import private_files

__all__ = ["StaleWriteFlagError", "SIGNATURE", "lookup3", "read_superblock", "write_flag_set", "holders", "clear_write_flag", "restore_write_flag",
           "undo_path", "prune_undo_records", "UNDO_DAYS", "STALE_MESSAGE"]

SIGNATURE = b"\x89HDF\r\n\x1a\n"
#: Undo records older than this are dropped (at server start).
UNDO_DAYS = 90
#: The write flag (bit 0) and the SWMR write flag (bit 1) of the superblock's file consistency flags.
_WRITE_BITS = 0x03
_M = 0xFFFFFFFF

class StaleWriteFlagError(OSError):
    """The file cannot be opened because its superblock says it is open for writing (``STALE_MESSAGE``)."""

    own_words = True            # user_error.client_text


STALE_MESSAGE = ("This file is marked as open for writing. If a program is writing it, wait for it to finish. If that program "
                 "crashed, the mark is stale: run `annzarro store repair --clear-write-flag {file}`.")


# ---- the checksum -----------------------------------------------------------------------------------

def _rot(x: int, k: int) -> int:
    return ((x << k) | (x >> (32 - k))) & _M


def lookup3(data: bytes, initval: int = 0) -> int:
    """Bob Jenkins' ``lookup3`` ``hashlittle``, the checksum HDF5 stores in version 2 and 3 superblocks."""
    length = len(data)
    a = b = c = (0xDEADBEEF + length + initval) & _M
    i = 0
    while length - i > 12:
        a = (a + int.from_bytes(data[i:i + 4], "little")) & _M
        b = (b + int.from_bytes(data[i + 4:i + 8], "little")) & _M
        c = (c + int.from_bytes(data[i + 8:i + 12], "little")) & _M
        a = (a - c) & _M; a ^= _rot(c, 4); c = (c + b) & _M
        b = (b - a) & _M; b ^= _rot(a, 6); a = (a + c) & _M
        c = (c - b) & _M; c ^= _rot(b, 8); b = (b + a) & _M
        a = (a - c) & _M; a ^= _rot(c, 16); c = (c + b) & _M
        b = (b - a) & _M; b ^= _rot(a, 19); a = (a + c) & _M
        c = (c - b) & _M; c ^= _rot(b, 4); b = (b + a) & _M
        i += 12
    rest = data[i:]
    if not rest:
        return c
    rest = rest + b"\x00" * (12 - len(rest))
    a = (a + int.from_bytes(rest[0:4], "little")) & _M
    b = (b + int.from_bytes(rest[4:8], "little")) & _M
    c = (c + int.from_bytes(rest[8:12], "little")) & _M
    c ^= b; c = (c - _rot(b, 14)) & _M
    a ^= c; a = (a - _rot(c, 11)) & _M
    b ^= a; b = (b - _rot(a, 25)) & _M
    c ^= b; c = (c - _rot(b, 16)) & _M
    a ^= c; a = (a - _rot(c, 4)) & _M
    b ^= a; b = (b - _rot(a, 14)) & _M
    c ^= b; c = (c - _rot(b, 24)) & _M
    return c


# ---- the superblock --------------------------------------------------------------------------------------

def read_superblock(path: str) -> Optional[Dict[str, Any]]:
    """The superblock of the file at ``path`` when it is version 2 or 3, else None (older superblocks carry no flags).

    The signature is looked for at offset 0, 512, 1024, 2048, ... (a user block may precede it). Returns ``{"offset",
    "version", "flags", "flag_at", "checksum_at", "checksum", "checksum_ok", "marked"}``; ``marked`` is whether a write
    flag is set, ``checksum_ok`` whether the stored checksum matches the bytes.
    """
    try:
        store_confine.check_h5_path(path)
        size = os.path.getsize(path)
        with store_confine.open_checked(path, "rb") as fh:
            offset = 0
            while offset + 48 <= size:
                fh.seek(offset)
                head = fh.read(12)
                if head[:8] == SIGNATURE:
                    break
                offset = 512 if offset == 0 else offset * 2
            else:
                return None
            version, osize = head[8], head[9]
            if version not in (2, 3) or osize not in (2, 4, 8):
                return None
            body_len = 12 + 4 * osize
            fh.seek(offset)
            body = fh.read(body_len + 4)
    except OSError:
        return None
    if len(body) < body_len + 4:
        return None
    flags = body[11]
    stored = struct.unpack("<I", body[body_len:body_len + 4])[0]
    return {"offset": offset, "version": version, "flags": flags, "flag_at": offset + 11,
            "checksum_at": offset + body_len, "checksum": stored, "checksum_ok": lookup3(body[:body_len]) == stored,
            "marked": bool(flags & _WRITE_BITS)}


def write_flag_set(path: str) -> bool:
    """Whether the file's superblock carries the write flag (True only for a version 2 or 3 superblock that does)."""
    sb = read_superblock(path)
    return bool(sb and sb["marked"])


# ---- who has the file open --------------------------------------------------------------------------------

def holders(path: str) -> Optional[List[Dict[str, Any]]]:
    """Programs that have the file open, ``[{"pid", "name"}]``, or None when none is found or this is not the desktop app.

    Desktop app only (``ANNZARRO_ELECTRON_MODE=1``): any server may be shared, and other users' processes are not this
    user's business. ``lsof -F pcn`` when it is on the PATH (1 s timeout), else the links in ``/proc/<pid>/fd`` on
    Linux; this server's own pid is removed. Sees only what the user may see, never a program on another machine using a
    network mount. Windows: no names. Information only; nothing acts on it.
    """
    if os.environ.get("ANNZARRO_ELECTRON_MODE") != "1" or os.name == "nt":
        return None
    path = os.path.realpath(path)
    found: Dict[int, str] = {}
    if shutil.which("lsof"):
        try:
            out = subprocess.run(["lsof", "-F", "pcn", "--", path], capture_output=True, text=True, timeout=1).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        pid = None
        for line in out.splitlines():
            if line.startswith("p") and line[1:].isdigit():
                pid = int(line[1:])
            elif line.startswith("c") and pid is not None:
                found.setdefault(pid, line[1:])
    elif os.path.isdir("/proc"):
        for entry in os.listdir("/proc"):
            if not entry.isdigit():
                continue
            fd_dir = f"/proc/{entry}/fd"
            try:
                for fd in os.listdir(fd_dir):
                    if os.path.realpath(os.path.join(fd_dir, fd)) == path:
                        with open(f"/proc/{entry}/comm", encoding="utf-8", errors="replace") as fh:
                            found[int(entry)] = fh.read().strip()
                        break
            except OSError:
                continue
    found.pop(os.getpid(), None)
    return [{"pid": pid, "name": found[pid]} for pid in sorted(found)] or None


# ---- the undo record -----------------------------------------------------------------------------------------

def undo_path(path: str, state_dir: Optional[str] = None) -> str:
    from . import h5ad_gate
    real = os.path.realpath(path)
    return os.path.join(h5ad_gate.state_root(state_dir), "write-flag-undo",
                        hashlib.sha1(real.encode("utf-8", "replace")).hexdigest() + ".json")


def prune_undo_records(state_dir: Optional[str] = None, days: float = UNDO_DAYS) -> int:
    """Delete undo records older than ``days`` days (the server calls this at start); how many."""
    from . import h5ad_gate
    directory = os.path.join(h5ad_gate.state_root(state_dir), "write-flag-undo")
    dropped = 0
    cutoff = time.time() - days * 86400
    try:
        names = os.listdir(directory)
    except OSError:
        return 0
    for name in names:
        full = os.path.join(directory, name)
        try:
            if os.path.getmtime(full) < cutoff:
                os.remove(full)
                dropped += 1
        except OSError:
            continue
    return dropped


def _spans(sb: Dict[str, Any]) -> Tuple[Tuple[int, int], Tuple[int, int]]:
    return (sb["flag_at"], 1), (sb["checksum_at"], 4)


def _read_bytes(path: str, sb_offset: int, sb: Dict[str, Any]) -> bytes:
    with store_confine.open_checked(path, "rb") as fh:
        out = b""
        for at, length in _spans(sb):
            fh.seek(at)
            out += fh.read(length)
    return out


def _write_bytes(path: str, sb: Dict[str, Any], data: bytes) -> None:
    with store_confine.open_checked(path, "r+b") as fh:
        pos = 0
        for at, length in _spans(sb):
            fh.seek(at)
            fh.write(data[pos:pos + length])
            pos += length
        fh.flush()
        os.fsync(fh.fileno())


def _refusal(reason: str, message: str, **extra):
    from . import dataset_panel_sets as ps
    err = ps.PanelSetError(reason, message)
    err.extra = extra
    return err


def _cleared_bytes(sb: Dict[str, Any], path: str) -> bytes:
    """The 5 bytes the file gets: the flag byte with the write bits cleared, and the checksum recomputed over the header."""
    with store_confine.open_checked(path, "rb") as fh:
        fh.seek(sb["offset"])
        body = bytearray(fh.read(sb["checksum_at"] - sb["offset"]))
    body[11] &= ~_WRITE_BITS & 0xFF
    return bytes([body[11]]) + struct.pack("<I", lookup3(bytes(body)))


def clear_write_flag(path: str, state_dir: Optional[str] = None, no_lock_check: bool = False) -> Dict[str, Any]:
    """Clear a stale "open for writing" mark of the .h5ad file at ``path``.

    Conditions, all required (PanelSetError with ``reason`` otherwise, nothing changed): the file has a version 2 or 3
    superblock with a write flag set (``not_flagged``); its checksum is valid before the change (``bad_checksum``); no
    program has the file open (``in_use``, with ``holders`` in the error's ``extra``; ``cannot_lock`` where locking cannot
    be detected, unless ``no_lock_check``). Writes the undo record first and fsyncs it, rewrites the 5 bytes, fsyncs,
    reopens the file read-only and walks its top-level groups, and runs the repair of an interrupted save when a
    write-intent marker exists. Returns ``{"status": "cleared", "reads", "error", "offset", "old", "new", "record"}``.
    """
    from . import dataset_panel_sets as ps, h5ad_gate, h5ad_panel_sets as hp
    path = str(path)
    store_confine.check_h5_path(path)               # nothing is written through a link out of the data folders
    if not os.path.isfile(path):
        raise ps.PanelSetError("unsupported_store", f"{path} is not a file.")
    with h5ad_gate.exclusive(path, state_dir):
        sb = read_superblock(path)
        if sb is None or not sb["marked"]:
            raise _refusal("not_flagged", "This file is not marked as open for writing.")
        if not sb["checksum_ok"]:
            raise _refusal("bad_checksum", "The file's header is damaged, so AnnZarro will not change it.")
        state = hp.lock_state(path, state_dir)
        if state == "in_use":
            raise _refusal("in_use", ps.REFUSALS["in_use"], holders=holders(path))
        if state == "undetectable" and not no_lock_check:
            raise _refusal("undetectable", "On this storage AnnZarro cannot tell whether a program is still writing this file, "
                                           "so it will not clear the mark here.")
        if state == "unknown":
            raise ps._refuse("gate_busy")
        old = _read_bytes(path, sb["offset"], sb)
        new = _cleared_bytes(sb, path)
        record = undo_path(path, state_dir)
        from ..server import atomic_store
        private_files.private_dir(os.path.dirname(record))
        atomic_store.write_json(record, {"path": os.path.realpath(path), "offset": sb["offset"], "old": old.hex(), "new": new.hex(),
                                         "cleared_at": time.time(), "annzarro": _version()})
        _write_bytes(path, sb, new)
        reads, error = _reads_after(path)
        if reads and os.path.exists(hp.marker_path(path, state_dir)):
            with contextlib.suppress(Exception):
                hp.repair(path, state_dir, no_lock_check=True) if hp.interrupted_write(path, state_dir) else None
        return {"status": "cleared", "reads": reads, "error": error, "offset": sb["offset"], "old": old.hex(), "new": new.hex(),
                "record": record}


def _reads_after(path: str) -> Tuple[bool, Optional[str]]:
    """Whether the file opens read-only now and its top-level groups list: ``(True, None)`` or ``(False, why)``, in our own words (the
    library's go to the log)."""
    import h5py
    try:
        store_confine.check_h5_path(path)
        with h5py.File(path, "r", locking=False, driver="sec2") as f:
            store_confine.verify_h5(f, path)
            for name in list(f.keys()):
                member = f[name]
                if isinstance(member, h5py.Group):
                    list(member.keys())
        return True, None
    except store_confine.StoreEscapeError as exc:
        return False, str(exc)
    except Exception as exc:
        logging.getLogger(__name__).warning("%s does not read after its mark was cleared: %s", path, exc)
        return False, "the file does not open for reading"


def restore_write_flag(path: str, state_dir: Optional[str] = None, no_lock_check: bool = False) -> Dict[str, Any]:
    """Put the old 5 bytes back (the undo of ``clear_write_flag``); the file is marked open for writing again.

    Runs only when no program has the file open and the 5 bytes in the file still equal the record's ``new`` (nothing
    rewrote the superblock since); otherwise ``changed_since``: "The file changed since the mark was cleared, so it
    cannot be put back." A record whose ``new`` bytes were never written (a crash between the record and the file) is
    discarded (``not_cleared``). The record is deleted after a restore. Returns ``{"status": "restored"}``.
    """
    from . import dataset_panel_sets as ps, h5ad_gate, h5ad_panel_sets as hp
    path = str(path)
    store_confine.check_h5_path(path)
    record = undo_path(path, state_dir)
    try:
        with open(record, encoding="utf-8") as fh:
            saved = json.load(fh)
        old, new, offset = bytes.fromhex(saved["old"]), bytes.fromhex(saved["new"]), int(saved["offset"])
    except (OSError, ValueError, KeyError, TypeError):
        raise _refusal("no_record", "There is no cleared mark of this file to put back.") from None
    with h5ad_gate.exclusive(path, state_dir):
        state = hp.lock_state(path, state_dir)
        if state == "in_use":
            raise _refusal("in_use", ps.REFUSALS["in_use"], holders=holders(path))
        if state == "undetectable" and not no_lock_check:
            raise _refusal("undetectable", "On this storage AnnZarro cannot tell whether a program has this file open, so it will not change it.")
        if state == "unknown":
            raise ps._refuse("gate_busy")
        sb = {"flag_at": offset + 11, "checksum_at": None}
        with store_confine.open_checked(path, "rb") as fh:
            fh.seek(offset + 9)
            osize = fh.read(1)
        if not osize or osize[0] not in (2, 4, 8) or len(old) != 5:
            raise _refusal("changed_since", "The file changed since the mark was cleared, so it cannot be put back.")
        sb["checksum_at"] = offset + 12 + 4 * osize[0]
        current = _read_bytes(path, offset, sb)
        if current == old:
            with contextlib.suppress(OSError):
                os.remove(record)
            raise _refusal("not_cleared", "The mark was never cleared in this file, so there is nothing to put back.")
        if current != new:
            raise _refusal("changed_since", "The file changed since the mark was cleared, so it cannot be put back.")
        _write_bytes(path, sb, old)
        with contextlib.suppress(OSError):
            os.remove(record)
        return {"status": "restored", "offset": offset, "old": old.hex(), "new": new.hex()}


def _version() -> str:
    try:
        from annzarro import __version__
        return str(__version__)
    except Exception:
        return ""
