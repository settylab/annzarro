"""The DevTools pipe on Windows: inheritable handles instead of fds 3 and 4.

Chrome and Edge take ``--remote-debugging-io-pipes=<read>,<write>``, the numbers of two handles they inherit
(with ``--remote-debugging-pipe``). The handles are passed in the process's ``handle_list`` so that nothing
else leaks into the browser. This path has been checked on a Windows runner only by the CI smoke test; if it
proves unreliable the fallback is ``--remote-debugging-port=0`` on loopback with a small WebSocket client.
"""

from __future__ import annotations

import os
import subprocess
from typing import Any, List, Tuple


def io_pipes_flag(read_handle: int, write_handle: int) -> str:
    """The flag that names the browser's ends: it reads commands from ``read_handle``, answers on ``write_handle``."""
    return f"--remote-debugging-io-pipes={int(read_handle)},{int(write_handle)}"


def launch_line(program: str, args: List[str], read_handle: int, write_handle: int) -> List[str]:
    """The command line: the program, the caller's arguments, the pipe flag last."""
    return [program] + [a for a in args if not a.startswith("--remote-debugging-io-pipes=")] + [
        io_pipes_flag(read_handle, write_handle)]


def launch(program: str, args: List[str], err: Any) -> Tuple["subprocess.Popen", int, int]:
    """Start the browser; returns ``(process, fd to read its answers, fd to write commands)``."""
    import msvcrt

    to_browser_r, to_browser_w = os.pipe()       # we write, the browser reads
    from_browser_r, from_browser_w = os.pipe()   # the browser writes, we read
    browser_read = msvcrt.get_osfhandle(to_browser_r)
    browser_write = msvcrt.get_osfhandle(from_browser_w)
    os.set_handle_inheritable(browser_read, True)
    os.set_handle_inheritable(browser_write, True)
    startup = subprocess.STARTUPINFO()
    startup.lpAttributeList = {"handle_list": [browser_read, browser_write]}
    try:
        proc = subprocess.Popen(
            launch_line(program, args, browser_read, browser_write), startupinfo=startup, close_fds=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW)
    except BaseException:
        for fd in (to_browser_r, to_browser_w, from_browser_r, from_browser_w):
            os.close(fd)
        raise
    os.close(to_browser_r)
    os.close(from_browser_w)
    return proc, from_browser_r, to_browser_w
