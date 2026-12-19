"""Whether the process that wrote a record (a run file, the desktop app's endpoint file) still runs.

Asked through psutil and never with ``os.kill(pid, 0)``: on Windows that terminates whatever process has the PID. A PID is used
again after its process ends, so a process that began after the record was written is not the one that wrote it.
"""
from __future__ import annotations

import os
import signal
import socket
import sys
import threading
from datetime import datetime

import psutil

#: how much later than the record a process may seem to have begun and still be its writer: the start time comes from the boot time
#: in whole seconds and the wall clock may be set in between (chosen)
SLACK_S = 5.0


def alive(pid, since=None) -> bool:
    """Whether ``pid`` runs and, with ``since`` (the ISO time the record was written), ran already then."""
    if type(pid) is not int or pid <= 0:
        return False
    try:
        began = psutil.Process(pid).create_time()
    except psutil.NoSuchProcess:
        return False
    except (psutil.Error, OSError, OverflowError, ValueError):
        return psutil.pid_exists(pid)      # it is there but may not be asked
    try:
        written = datetime.fromisoformat(str(since).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return True                        # no time in the record
    return began <= written + SLACK_S


def _sysctl(name: str):
    """A macOS kernel value by name (``sysctlbyname`` through libc), as text; None where it cannot be read."""
    try:
        import ctypes              # a Python built without _ctypes raises here: the caller then falls back
        import ctypes.util
        libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.dylib", use_errno=True)
        size = ctypes.c_size_t(0)
        if libc.sysctlbyname(name.encode("ascii"), None, ctypes.byref(size), None, 0) != 0 or not 0 < size.value <= 4096:
            return None
        buffer = ctypes.create_string_buffer(size.value)
        if libc.sysctlbyname(name.encode("ascii"), buffer, ctypes.byref(size), None, 0) != 0:
            return None
        return buffer.raw[:size.value].rstrip(b"\0").hex() if name == "kern.boottime" else buffer.value.decode("ascii", "replace")
    except (ImportError, OSError, AttributeError, ValueError):
        return None


def machine_id() -> str:
    """Which machine this is, the same for every process of one boot and one network stack, whatever the network does.

    Linux: the boot id (unique per host and boot, as a host name need not be) and the network namespace, so that a container with its own
    network stack is another machine. macOS: the boot session id, else the boot time (a host name follows the network there). Elsewhere the
    host name, which changes only on a rename. A record in a home directory that several machines share (a cluster's login nodes) names a
    pid and a port that mean nothing on another one.
    """
    try:
        with open("/proc/sys/kernel/random/boot_id", encoding="ascii") as handle:
            value = handle.read().strip()
        if value:
            try:
                return f"{value}:{os.stat('/proc/self/ns/net').st_ino}"
            except OSError:
                return value
    except (OSError, ValueError):
        pass
    if sys.platform == "darwin":
        for name in ("kern.bootsessionuuid", "kern.boottime"):
            value = _sysctl(name)
            if value:
                return value
    return socket.gethostname()


def exit_on_sigterm() -> None:
    """Make SIGTERM an ordinary exit, so that exit handlers run: by default it ends Python without them. Only the first one does: a
    second, sent while the handlers run, is ignored (SIGKILL still ends the process). Left alone where something else handles it
    (gunicorn), off the main thread and on Windows."""
    if os.name != "nt" and threading.current_thread() is threading.main_thread() and signal.getsignal(signal.SIGTERM) == signal.SIG_DFL:
        def leave(*_):
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            sys.exit(0)
        signal.signal(signal.SIGTERM, leave)
