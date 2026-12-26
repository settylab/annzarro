"""A small Chrome DevTools Protocol client over ``--remote-debugging-pipe``.

Standard library only and synchronous (threads, no event loop), so it works inside a notebook. The pipe is
private to this process and the browser: unlike ``--remote-debugging-port`` no other local process can drive the
browser or read the page. Messages are JSON documents each ended by a NUL byte.

Every call has a deadline, and the whole run can have one more (:class:`Watchdog`). Both sit outside the blocked
call: a deadline kills the browser's process tree, which also unblocks a stuck read or write.
"""

from __future__ import annotations

import collections
import json
import os
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Deque, Dict, List, Optional

__all__ = [
    "CdpError", "CdpTimeout", "CdpClosed", "CdpClient", "Watchdog", "Browser", "Page",
    "chrome_args", "launch", "kill_tree",
]

#: Flags for a deterministic render: WebGL in SwiftShader (no GPU), sRGB, no LCD text, no font hinting.
RENDER_FLAGS = [
    "--use-angle=swiftshader",
    "--enable-unsafe-swiftshader",
    "--use-gl=angle",
    "--ignore-gpu-blocklist",
    "--force-color-profile=srgb",
    "--disable-lcd-text",
    "--font-render-hinting=none",
    "--force-device-scale-factor=1",
]
#: Flags that make the browser a quiet, private worker.
QUIET_FLAGS = [
    "--headless=new",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-extensions",
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-sync",
    "--mute-audio",
    "--disable-background-timer-throttling",
    "--disable-renderer-backgrounding",
    "--disable-backgrounding-occluded-windows",
    "--window-size=1600,1000",
    # the page can reach nothing but the local server (remote stores are read by the server, not the page)
    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
]
#: The browser reads the commands from fd 3 and writes its answers to fd 4.
PIPE_FDS = (3, 4)
MAX_BUFFER = 1 << 30


class CdpError(RuntimeError):
    """The browser answered a call with an error (``code`` and ``message`` as it sent them)."""

    def __init__(self, message: str, code: Optional[int] = None):
        super().__init__(message)
        self.code = code


class CdpClosed(CdpError):
    """The pipe to the browser is closed: the browser exited or was killed."""


class CdpTimeout(CdpError):
    """A call or wait passed its deadline; the browser has been killed."""


class Watchdog:
    """Calls ``on_expire`` once, from its own thread, ``seconds`` after it starts, unless cancelled.

    It does not depend on the thread that is blocked, so it works where ``signal.alarm`` cannot
    (a non-main thread, Windows, a blocked pipe read).
    """

    def __init__(self, seconds: float, on_expire: Callable[[], None]):
        self.expired = False
        self._on_expire = on_expire
        self._timer = threading.Timer(seconds, self._fire)
        self._timer.daemon = True

    def _fire(self) -> None:
        self.expired = True
        self._on_expire()

    def start(self) -> "Watchdog":
        self._timer.start()
        return self

    def cancel(self) -> None:
        self._timer.cancel()

    def __enter__(self) -> "Watchdog":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.cancel()


class _Pending:
    __slots__ = ("event", "reply")

    def __init__(self) -> None:
        self.event = threading.Event()
        self.reply: Optional[Dict[str, Any]] = None


class CdpClient:
    """Calls and events over a pair of file descriptors.

    Args:
        read_fd: Where the browser's messages arrive.
        write_fd: Where ours go.
        kill: Called once when a deadline passes, to stop the browser (it must unblock the pipe).
    """

    def __init__(self, read_fd: int, write_fd: int, kill: Optional[Callable[[], None]] = None):
        self._rfd, self._wfd = read_fd, write_fd
        self._kill = kill
        self._next_id = 0
        self._lock = threading.Lock()          # ids and the pending table
        self._write_lock = threading.Lock()
        self._pending: Dict[int, _Pending] = {}
        self._events: Deque[Dict[str, Any]] = collections.deque(maxlen=20000)
        self._cond = threading.Condition()
        self.closed = False
        self._killed = False
        self._reader = threading.Thread(target=self._read_loop, name="cdp-reader", daemon=True)
        self._reader.start()

    # --- reading ---------------------------------------------------------

    def _read_loop(self) -> None:
        buf = bytearray()
        scanned = 0
        try:
            while True:
                chunk = os.read(self._rfd, 1 << 20)
                if not chunk:
                    break
                buf += chunk
                while True:
                    end = buf.find(b"\0", scanned)
                    if end < 0:
                        scanned = len(buf)
                        break
                    raw = bytes(buf[:end])
                    del buf[:end + 1]
                    scanned = 0
                    if raw:
                        self._dispatch(raw)
                if len(buf) > MAX_BUFFER:
                    break
        except OSError:
            pass
        finally:
            self._close()

    def _dispatch(self, raw: bytes) -> None:
        try:
            message = json.loads(raw.decode("utf-8"))
        except ValueError:
            return
        if not isinstance(message, dict):
            return
        if "id" in message:
            with self._lock:
                pending = self._pending.pop(message["id"], None)
            if pending is not None:
                pending.reply = message
                pending.event.set()
        else:
            with self._cond:
                self._events.append(message)
                self._cond.notify_all()

    def _close(self) -> None:
        self.closed = True
        with self._lock:
            waiting = list(self._pending.values())
            self._pending.clear()
        for pending in waiting:
            pending.event.set()
        with self._cond:
            self._cond.notify_all()

    # --- stopping --------------------------------------------------------

    def expire(self) -> None:
        """Stop the browser now (a deadline passed); every waiting call fails with :class:`CdpTimeout`."""
        self._killed = True
        if self._kill is not None:
            try:
                self._kill()
            except Exception:
                pass
        self._close()

    def _gone(self) -> CdpError:
        return CdpTimeout("the browser was stopped after a deadline") if self._killed \
            else CdpClosed("the browser closed the connection")

    # --- calls -----------------------------------------------------------

    def _send(self, message: Dict[str, Any]) -> None:
        data = json.dumps(message, separators=(",", ":")).encode("utf-8") + b"\0"
        view = memoryview(data)
        with self._write_lock:
            try:
                while view:
                    written = os.write(self._wfd, view)
                    view = view[written:]
            except OSError as exc:
                raise self._gone() from exc

    def call(self, method: str, params: Optional[Dict[str, Any]] = None, session: Optional[str] = None,
             timeout: float = 30) -> Dict[str, Any]:
        """Call a protocol method and return its ``result``.

        Raises:
            CdpError: The browser answered with an error.
            CdpClosed: The browser went away first.
            CdpTimeout: No answer within ``timeout`` seconds; the browser is stopped.
        """
        if self.closed:
            raise self._gone()
        pending = _Pending()
        with self._lock:
            self._next_id += 1
            call_id = self._next_id
            self._pending[call_id] = pending
        message: Dict[str, Any] = {"id": call_id, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        try:
            self._send(message)
        except CdpError:
            with self._lock:
                self._pending.pop(call_id, None)
            raise
        if not pending.event.wait(timeout):
            with self._lock:
                self._pending.pop(call_id, None)
            self.expire()
            raise CdpTimeout(f"{method} did not answer within {timeout:g} s")
        reply = pending.reply
        if reply is None:
            raise self._gone()
        if "error" in reply:
            error = reply["error"] if isinstance(reply["error"], dict) else {"message": str(reply["error"])}
            raise CdpError(f"{method}: {error.get('message', 'error')}", error.get("code"))
        return reply.get("result") or {}

    def wait_event(self, method: str, timeout: float = 30, session: Optional[str] = None,
                   predicate: Optional[Callable[[Dict[str, Any]], bool]] = None) -> Dict[str, Any]:
        """The ``params`` of the next event ``method`` (of ``session``) that passes ``predicate``.

        Events that arrived earlier count, so there is no race between starting something and waiting for it.
        """
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                for message in self._events:
                    if message.get("method") == method and (session is None or message.get("sessionId") == session) \
                            and (predicate is None or predicate(message.get("params") or {})):
                        self._events.remove(message)
                        return message.get("params") or {}
                if self.closed:
                    raise self._gone()
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                self._cond.wait(left)
        self.expire()
        raise CdpTimeout(f"no {method} event within {timeout:g} s")

    def take_event(self, method: str, timeout: float, session: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """The ``params`` of the next queued event ``method``, or None when none comes within ``timeout`` seconds.

        Unlike :meth:`wait_event`, running out of time is not an error and does not stop the browser: this is for a thread
        that serves the page's calls to the driver while another thread waits for the page.
        """
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                for message in self._events:
                    if message.get("method") == method and (session is None or message.get("sessionId") == session):
                        self._events.remove(message)
                        return message.get("params") or {}
                left = deadline - time.monotonic()
                if self.closed or left <= 0:
                    return None
                self._cond.wait(left)

    def drain_events(self, method: str, session: Optional[str] = None) -> List[Dict[str, Any]]:
        """Remove and return the ``params`` of every queued event ``method`` (e.g. page exceptions)."""
        with self._cond:
            hit = [m for m in self._events if m.get("method") == method
                   and (session is None or m.get("sessionId") == session)]
            for message in hit:
                self._events.remove(message)
        return [m.get("params") or {} for m in hit]

    def close(self) -> None:
        for fd in (self._wfd, self._rfd):
            try:
                os.close(fd)
            except OSError:
                pass
        self.closed = True


class Page:
    """One tab, driven through a flat session."""

    def __init__(self, client: CdpClient, target_id: str, session: str):
        self.client, self.target_id, self.session = client, target_id, session

    def call(self, method: str, params: Optional[Dict[str, Any]] = None, timeout: float = 30) -> Dict[str, Any]:
        return self.client.call(method, params, session=self.session, timeout=timeout)

    def navigate(self, url: str, timeout: float = 60) -> None:
        result = self.call("Page.navigate", {"url": url}, timeout=timeout)
        if result.get("errorText"):
            raise CdpError(f"could not open {url}: {result['errorText']}")

    def evaluate(self, expression: str, *, await_promise: bool = True, timeout: float = 60) -> Any:
        """Evaluate JavaScript in the page and return the value (JSON-compatible).

        Raises:
            CdpError: The script threw; the message is the exception's text.
        """
        result = self.call("Runtime.evaluate", {"expression": expression, "awaitPromise": await_promise,
                                                "returnByValue": True, "userGesture": True}, timeout=timeout)
        details = result.get("exceptionDetails")
        if details:
            exception = details.get("exception") or {}
            raise CdpError(str(exception.get("description") or exception.get("value") or details.get("text")))
        return (result.get("result") or {}).get("value")

    def page_errors(self) -> List[str]:
        """The texts of uncaught page exceptions seen since the last call."""
        out = []
        for params in self.client.drain_events("Runtime.exceptionThrown", self.session):
            details = params.get("exceptionDetails") or {}
            exception = details.get("exception") or {}
            out.append(str(exception.get("description") or details.get("text") or "exception"))
        return out


def kill_tree(proc: "subprocess.Popen") -> None:
    """Kill a process and everything it started. Safe to call twice."""
    try:
        import psutil
        try:
            parent = psutil.Process(proc.pid)
            victims = parent.children(recursive=True) + [parent]
        except psutil.NoSuchProcess:
            victims = []
        for victim in victims:
            try:
                victim.kill()
            except psutil.NoSuchProcess:
                pass
    except ImportError:
        pass
    if os.name == "posix":
        try:
            os.killpg(proc.pid, 9)      # started with start_new_session
        except (ProcessLookupError, PermissionError, OSError):
            pass
    try:
        proc.kill()
    except OSError:
        pass


class Browser:
    """A running browser and its DevTools connection."""

    def __init__(self, proc: "subprocess.Popen", client: CdpClient):
        self.proc, self.client = proc, client
        self.product: Optional[str] = None
        self.watchdog: Optional[Watchdog] = None
        self.stderr: Any = None          # a file with what the browser wrote to stderr

    def version(self) -> Dict[str, Any]:
        info = self.client.call("Browser.getVersion", timeout=30)
        self.product = info.get("product")
        return info

    def new_page(self, timeout: float = 30) -> Page:
        target = self.client.call("Target.createTarget", {"url": "about:blank"}, timeout=timeout)["targetId"]
        session = self.client.call("Target.attachToTarget", {"targetId": target, "flatten": True},
                                   timeout=timeout)["sessionId"]
        page = Page(self.client, target, session)
        page.call("Page.enable")
        page.call("Runtime.enable")
        return page

    def kill(self) -> None:
        kill_tree(self.proc)

    def close(self) -> None:
        """Ask the browser to quit, then make sure it is gone."""
        if self.watchdog is not None:
            self.watchdog.cancel()
        if not self.client.closed:
            try:
                self.client.call("Browser.close", timeout=5)
            except CdpError:
                pass
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            pass
        self.kill()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            pass
        self.client.close()
        if self.stderr is not None:
            self.stderr.close()

    def __enter__(self) -> "Browser":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def chrome_args(user_data_dir: str, *, gpu: bool = False, sandbox: bool = True,
                extra: Optional[List[str]] = None) -> List[str]:
    """The command line (after the program) for a private headless browser on the pipe."""
    flags = list(QUIET_FLAGS)
    flags.append("--remote-debugging-pipe")
    flags.append(f"--user-data-dir={user_data_dir}")
    flags += [f for f in RENDER_FLAGS if not (gpu and f in ("--use-angle=swiftshader", "--enable-unsafe-swiftshader",
                                                           "--use-gl=angle", "--ignore-gpu-blocklist"))]
    if not sandbox:
        flags.append("--no-sandbox")
    return flags + list(extra or [])


#: Moves the two pipe ends to fd 3 and 4 and becomes the browser (no ``preexec_fn``: it is unsafe in a
#: threaded parent, and the Python API may be called from one).
_POSIX_SHIM = (
    "import fcntl, os, sys\n"
    "r, w = int(sys.argv[1]), int(sys.argv[2])\n"
    "r = fcntl.fcntl(r, fcntl.F_DUPFD, 10)\n"
    "w = fcntl.fcntl(w, fcntl.F_DUPFD, 10)\n"
    "os.dup2(r, 3)\n"
    "os.dup2(w, 4)\n"
    "os.close(r)\n"
    "os.close(w)\n"
    "os.execv(sys.argv[3], sys.argv[3:])\n"
)


def _launch_posix(program: str, args: List[str], err: Any) -> "tuple[subprocess.Popen, int, int]":
    to_browser_r, to_browser_w = os.pipe()       # we write, the browser reads (its fd 3)
    from_browser_r, from_browser_w = os.pipe()   # the browser writes (its fd 4), we read
    try:
        proc = subprocess.Popen(
            [sys.executable, "-I", "-c", _POSIX_SHIM, str(to_browser_r), str(from_browser_w), program] + args,
            pass_fds=(to_browser_r, from_browser_w), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=err, start_new_session=True)
    except BaseException:
        for fd in (to_browser_r, to_browser_w, from_browser_r, from_browser_w):
            os.close(fd)
        raise
    os.close(to_browser_r)
    os.close(from_browser_w)
    return proc, from_browser_r, to_browser_w


def launch(program: str, args: List[str], *, deadline: Optional[float] = None) -> Browser:
    """Start ``program`` with ``args`` (see :func:`chrome_args`) and connect to it.

    Args:
        program: The browser executable.
        args: Its arguments; must include ``--remote-debugging-pipe``.
        deadline: Seconds after which the whole run is stopped (:class:`Watchdog`; cancelled by
            :meth:`Browser.close`).

    Raises:
        CdpError: The browser did not answer on the pipe (it exited, or is too old to speak it).
    """
    import tempfile
    err = tempfile.TemporaryFile()      # not a pipe: nobody reads it while the browser runs
    try:
        if os.name != "posix":
            try:
                from annzarro.headless import cdp_windows
            except ImportError:
                raise CdpError("driving a browser over a pipe is not available on this platform yet")
            proc, rfd, wfd = cdp_windows.launch(program, args, err)
        else:
            proc, rfd, wfd = _launch_posix(program, args, err)
    except BaseException:
        err.close()
        raise
    holder: List[Browser] = []
    client = CdpClient(rfd, wfd, kill=lambda: holder[0].kill() if holder else kill_tree(proc))
    browser = Browser(proc, client)
    browser.stderr = err
    holder.append(browser)
    if deadline:
        browser.watchdog = Watchdog(deadline, client.expire).start()
    try:
        browser.version()
    except CdpError as exc:
        tail = b""
        try:
            proc.wait(2)
            err.seek(0)
            tail = err.read()[-2000:]
        except Exception:
            pass
        browser.close()
        detail = tail.decode("utf-8", "replace").strip().splitlines()[-3:]
        raise CdpError("the browser did not start: " + (" | ".join(detail) or str(exc))) from exc
    return browser
