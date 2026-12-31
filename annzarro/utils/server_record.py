"""The record a running ``annzarro start`` keeps in its state directory: ``server.json``.

``server.pid`` (written by ``--detach``) holds a process id only. ``panel-sets open`` has to know which server of yours
is running, where, and on which data directory, without trusting whatever answers on a port: another user's AnnZarro
answers the health probe just as well. So the server writes this record itself, with the process id, address, port and
data directory, into its own state directory (mode 0600, removed when it ends), and ``open`` believes a server only when
the record is yours, its process is alive and yours, and that process is the one listening on the port.
"""
from __future__ import annotations

import json
import os
import stat
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Optional
from annzarro.utils import file_lock, private_files

FILE = "server.json"
SERVE_FILE = "serve.json"  # `annzarro serve` with sign-in and agents: a file of its own, so `panel-sets open` never takes it


def record_path(state_dir, name: str = FILE) -> Path:
    return Path(state_dir) / name


def write(state_dir, host: str, port: int, data_dir: str, sign_in: bool = False, name: str = FILE) -> Optional[Path]:
    """Write the record of this process (mode 0600); ``None`` when the state directory cannot be written."""
    path = record_path(state_dir, name)
    body = {"pid": os.getpid(), "host": host, "port": int(port), "data_dir": os.path.realpath(os.path.expanduser(str(data_dir))),
            "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "sign_in": bool(sign_in)}
    try:
        private_files.makedirs(path.parent)
        # a random name made 0600 with O_EXCL | O_NOFOLLOW: a name another account planted (a link to one of your files, in a
        # group-writable state directory) is never opened, let alone truncated (review M2-bridgefix M1)
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + name + ".", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:  # the descriptor is the handle's from here: nothing below leaks it
                json.dump(body, handle)
            file_lock.patiently(os.replace, tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except OSError:
        return None
    return path


def remove(state_dir, only_pid: Optional[int] = None, name: str = FILE) -> None:
    """Delete the record (of ``only_pid`` when given: a server never removes the record of its successor)."""
    path = record_path(state_dir, name)
    try:
        if only_pid is not None and (read(state_dir, name) or {}).get("pid") != only_pid:
            return
        path.unlink()
    except OSError:
        pass


def read(state_dir, name: str = FILE) -> Optional[Dict[str, Any]]:
    """The record in ``state_dir``, or ``None``: absent, not a plain file of yours, or not shaped as written."""
    path = record_path(state_dir, name)
    try:
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode) or (hasattr(os, "getuid") and st.st_uid != os.getuid()):
            return None
        body = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if (not isinstance(body, dict) or type(body.get("pid")) is not int or type(body.get("port")) is not int
            or not isinstance(body.get("host"), str) or not isinstance(body.get("data_dir"), str)):
        return None
    return body


def process_is_mine(pid: int) -> bool:
    """Whether ``pid`` is a live process of this user (not a zombie)."""
    import psutil
    try:
        proc = psutil.Process(pid)
        if hasattr(os, "getuid") and proc.uids().real != os.getuid():
            return False
        return proc.status() != psutil.STATUS_ZOMBIE
    except (psutil.Error, OSError):
        return False


def listens_on(pid: int, port: int) -> Optional[bool]:
    """Whether process ``pid`` listens on ``port``: ``True``, ``False``, or ``None`` when the system will not say."""
    import psutil
    try:
        proc = psutil.Process(pid)
        found = proc.net_connections(kind="inet") if hasattr(proc, "net_connections") else proc.connections(kind="inet")
    except (psutil.AccessDenied, NotImplementedError):
        return None
    except (psutil.Error, OSError):
        return False
    return any(c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.port == port for c in found)
