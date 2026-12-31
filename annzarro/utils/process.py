"""Whether the process that wrote a record (a run file, the desktop app's endpoint file) still runs.

Asked through psutil and never with ``os.kill(pid, 0)``: on Windows that terminates whatever process has the PID. A PID is used
again after its process ends, so a process that began after the record was written is not the one that wrote it.
"""
from __future__ import annotations

import atexit
import os
import signal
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


def exit_on_sigterm() -> None:
    """Make SIGTERM an ordinary exit, so that exit handlers run: by default it ends Python without them. One that comes while
    the handlers run is ignored (SIGKILL still ends the process). Not before: Python drops an exit raised in a ``__del__``, and then the next
    SIGTERM has to work. Left alone where something else handles it (gunicorn), off the main thread and on Windows."""
    if os.name != "nt" and threading.current_thread() is threading.main_thread() and signal.getsignal(signal.SIGTERM) == signal.SIG_DFL:
        def leave(*_):
            atexit.register(signal.signal, signal.SIGTERM, signal.SIG_IGN)      # the newest handler, so the first to run
            sys.exit(0)
        signal.signal(signal.SIGTERM, leave)
