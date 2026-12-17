"""One browser, one page, and the calls ``annzarro export`` makes on ``window.annzarroHeadless``.

The page side is ``static/js/app/headless.js``: ``open`` applies a panel set document onto the dataset, ``settled``
says when figures are final, ``reopen`` opens a closed panel, ``exportPanel`` makes the images as the Export button
does. This module starts the browser (standard library only, over a pipe), keeps it confined to the run's own server,
and turns the page's answers into values and errors. It never answers a question for the user: a question the page
asks comes back as a panel state, unless ``yes`` was given to :meth:`Driver.open_set`.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import tempfile
import threading
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from annzarro.headless import browsers, cdp
from annzarro.headless.errors import ExportError, ExportTimeout, InputError, NoBrowserError

__all__ = ["Driver", "OpenResult", "RunResult", "image_bytes", "image_size", "HOOK_WAIT_S"]

VIEWPORT = {"width": 1600, "height": 1000}
#: How long the page gets to define ``window.annzarroHeadless`` after it has been asked for.
HOOK_WAIT_S = 120


@dataclass
class OpenResult:
    status: str
    message: str = ""
    store: Optional[str] = None
    webgl: Dict[str, Any] = field(default_factory=dict)
    waiting: List[Dict[str, Any]] = field(default_factory=list)
    plots: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class RunResult:
    """What ``annzarroHeadless.run`` answered: one record per plot it finished (the images went to ``progress``)."""

    panels: List[Dict[str, Any]] = field(default_factory=list)


#: The page's two calls into this process, as promises: ``window.__azCall`` is a DevTools binding, and the answer to
#: each call is ``window.__azReply(id, keepGoing)``. Installed by :meth:`Driver.run`, never by the page's own code.
_HOOKS = ("(() => { const waits = new Map(); let n = 0; "
          "const call = (kind, args) => new Promise((resolve) => { const id = ++n; waits.set(id, resolve); "
          "window.__azCall(JSON.stringify({id, kind, args})); }); "
          "window.__azReply = (id, more) => { const w = waits.get(id); if (w) { waits.delete(id); w(more); } }; "
          "return {resize: (w, h) => call('resize', [w, h]), progress: (r) => call('progress', [r])}; })()")


class _PageCalls(threading.Thread):
    """Serves the calls a running page makes to the driver (a window to resize, a finished plot to take) one at a time."""

    def __init__(self, page: "cdp.Page", resize, progress):
        super().__init__(name="page-calls", daemon=True)
        self.page, self.resize, self.progress = page, resize, progress
        self.halt = threading.Event()
        self.error: Optional[BaseException] = None

    def run(self) -> None:
        while not self.halt.is_set():
            params = self.page.client.take_event("Runtime.bindingCalled", 0.05, self.page.session)
            if params is None or params.get("name") != "__azCall":
                continue
            more = True
            try:
                call = json.loads(params.get("payload") or "{}")
                if self.error is None:
                    if call.get("kind") == "resize":
                        self.resize(*call["args"])
                    elif call.get("kind") == "progress":
                        more = self.progress(call["args"][0]) is not False
                else:
                    more = False
            except Exception as exc:                 # reported by the caller once the page has stopped
                self.error, more = exc, False
            try:
                self.page.evaluate(f"window.__azReply({int(call.get('id', 0))}, {json.dumps(more)})", timeout=30)
            except cdp.CdpError:
                return

    def stop(self) -> None:
        self.halt.set()
        self.join(5)


def _waiting_text(waiting: List[Dict[str, Any]], fallback: str = "") -> str:
    """``cell-plot-1: not drawn yet; the page: 2 loads in flight`` from the page's list of what it waits for."""
    return "; ".join(f'{w.get("panel") or "the page"}: {w.get("why")}' for w in waiting) or fallback or "nothing was reported"


def _js(call: str, *args: Any) -> str:
    return "window.annzarroHeadless." + call + "(" + ", ".join(json.dumps(a) for a in args) + ")"


class Driver:
    """Starts the browser and the page; use as a context manager.

    Args:
        browser: Which program to start (from :func:`annzarro.headless.browsers.find_browser`).
        root: The run's server, ``http://127.0.0.1:PORT``.
        token: Its ``X-AnnZarro-Token``, sent with every request the page makes.
        timeout: Seconds each wait may take (the view, one export). The whole run is stopped by a watchdog after
            ``deadline`` seconds.
    """

    def __init__(self, browser: "browsers.BrowserInfo", root: str, token: str, *, timeout: float = 600,
                 deadline: Optional[float] = None, gpu: bool = False, sandbox: bool = True, log=None,
                 init_script: Optional[str] = None, base_window: Optional[tuple] = None):
        self.info, self.root, self.token = browser, root, token
        self.base_window = base_window or (VIEWPORT["width"], VIEWPORT["height"])      # the window a plot is never staged in a smaller one than
        self.init_script = init_script          # run before the page's own scripts (tests hold a load or an allocator)
        self.timeout, self.deadline = timeout, deadline
        self.gpu, self.sandbox = gpu, sandbox
        self.log = log or (lambda text: None)
        self.profile: Optional[str] = None
        self.browser: Optional[cdp.Browser] = None
        self.page: Optional[cdp.Page] = None
        self.product = ""

    # --- life ----------------------------------------------------------------

    def __enter__(self) -> "Driver":
        self.profile = tempfile.mkdtemp(prefix="annzarro-export-profile-")
        os.chmod(self.profile, 0o700)
        args = cdp.chrome_args(self.profile, gpu=self.gpu, sandbox=self.sandbox)
        try:
            self.browser = cdp.launch(self.info.path, args, deadline=self.deadline)
            info = self.browser.version()
            self.product = str(info.get("product") or "")
            browsers.check_version(self.product)
        except cdp.CdpError as exc:
            self.close()
            hint = ""
            text = str(exc)
            if "sandbox" in text.lower() or "root" in text.lower():
                hint = ("\n  If this is a container or you are root, and you trust this dataset and panel set, "
                        "pass --no-sandbox.")
            raise NoBrowserError(f"{self.info.name or self.info.path} did not start: {text}{hint}") from exc
        except browsers.BrowserError as exc:
            self.close()
            raise NoBrowserError(str(exc)) from exc
        except BaseException:
            self.close()
            raise
        self.page = self.browser.new_page()
        self.page.call("Network.enable")
        self.page.call("Network.setExtraHTTPHeaders", {"headers": {"X-AnnZarro-Token": self.token}})
        script = self.init_script or ""
        forced = os.environ.get("ANNZARRO_EXPORT_PATH", "")       # not documented: the tests switch the paths with it
        if forced in ("staged", "full"):
            script += f"window.__azExportPath = {json.dumps(forced)};"
        if script:
            self.page.call("Page.addScriptToEvaluateOnNewDocument", {"source": script})
        self.page.call("Emulation.setDeviceMetricsOverride", {"width": self.base_window[0], "height": self.base_window[1],
                                                              "deviceScaleFactor": 1, "mobile": False})
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        if self.browser is not None:
            try:
                self.browser.close()
            except Exception:
                pass
            self.browser = None
        if self.profile:
            shutil.rmtree(self.profile, ignore_errors=True)
            self.profile = None

    # --- calls ---------------------------------------------------------------

    def _eval(self, expression: str, timeout: float) -> Any:
        assert self.page is not None
        try:
            return self.page.evaluate(expression, timeout=timeout)
        except cdp.CdpTimeout as exc:
            raise ExportTimeout(f"The browser did not answer within {timeout:.0f} s and was stopped.") from exc
        except cdp.CdpClosed as exc:
            raise NoBrowserError("The browser closed unexpectedly.") from exc
        except cdp.CdpError as exc:
            raise ExportError(f"The page failed: {exc}") from exc

    def page_errors(self) -> List[str]:
        return self.page.page_errors() if self.page else []

    def load(self, dataset_path: str) -> None:
        """Open the app on ``dataset_path`` and wait for ``window.annzarroHeadless``."""
        import urllib.parse

        assert self.page is not None
        try:
            self.page.navigate(f"{self.root}/?dataset_path={urllib.parse.quote(dataset_path, safe='/')}", timeout=60)
        except cdp.CdpTimeout as exc:
            raise ExportTimeout("The page did not open within 60 s.") from exc
        except cdp.CdpError as exc:
            raise ExportError(f"The page could not be opened: {exc}") from exc
        wait = HOOK_WAIT_S * 1000
        self._eval("new Promise((resolve, reject) => { const t0 = Date.now(); (function look() { "
                   "if (window.annzarroHeadless) return resolve(true); "
                   f"if (Date.now() - t0 > {wait}) return reject(new Error('this AnnZarro page has no headless export hook')); "
                   "setTimeout(look, 50); })(); })", HOOK_WAIT_S + 30)

    def open_set(self, document: Dict[str, Any], dataset_path: str, *, allow_other_store: bool = False,
                 yes: bool = False, staged: bool = False) -> OpenResult:
        """Apply the panel set document onto the dataset; the page compares the store and may refuse it."""
        answer = self._eval(_js("open", document, {"dataset": dataset_path, "allowOtherStore": allow_other_store,
                                                   "answerYes": yes, "browser": self.product, "staged": staged,
                                                   "timeoutMs": int(self.timeout * 1000)}), self.timeout + 30)
        answer = answer or {}
        result = OpenResult(str(answer.get("status") or "error"), str(answer.get("message") or ""),
                            answer.get("store"), answer.get("webgl") or {}, answer.get("waiting") or [],
                            answer.get("plots") or [])
        if result.status == "timeout":
            raise ExportTimeout(f"The panel set did not finish loading within {self.timeout:.0f} s ("
                                + _waiting_text(result.waiting, result.message) + ").")
        return result

    def settle(self, ids: List[str], asks_end: bool = False) -> Dict[str, Dict[str, Any]]:
        """``{id: {state, message, coverage?}}`` once the figures of ``ids`` are final.

        ``asks_end``: a computation that waits for the user's go-ahead ends its panel as ``question`` (nothing answers it).

        Raises:
            ExportTimeout: Not final within the timeout; the message says which panel was still doing what.
        """
        options = {"timeoutMs": int(self.timeout * 1000), **({"asksEnd": True} if asks_end else {})}
        answer = self._eval(_js("settled", ids, options), self.timeout + 30) or {}
        if not answer.get("ok"):
            raise ExportTimeout(f"The figures did not finish drawing within {self.timeout:.0f} s ("
                                + _waiting_text(answer.get("waiting") or []) + ").")
        return answer.get("panels") or {}

    def size_of(self, panel_id: str, overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """``{width, height, scale}`` the plot is exported at: its own Export settings, with the overrides."""
        return self._eval(_js("sizeOf", panel_id, overrides or {}), 60) or {}

    def set_window(self, width: int, height: int) -> None:
        """The window is as large as the plot being staged needs, never smaller than the base one: a plot is then fully inside it."""
        assert self.page is not None
        self.page.call("Emulation.setDeviceMetricsOverride", {"width": max(self.base_window[0], int(width) + 100),
                                                              "height": max(self.base_window[1], int(height) + 300),
                                                              "deviceScaleFactor": 1, "mobile": False})

    def stage(self, panel_id: str, size: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Open one plot from the closed list (a staged run): it is then the only plot on the page.

        With ``size`` (``width`` and ``height`` in CSS pixels) its first draw is at that size."""
        args = {"width": size.get("width"), "height": size.get("height"), "scale": size.get("scale") or 1} if size and size.get("width") else {}
        return self._eval(_js("stage", panel_id, args), 60) or {"status": "error", "message": "no answer"}

    def unstage(self, panel_id: str) -> None:
        """Close a staged plot, releasing its graph, and wait until the page is quiet again."""
        answer = self._eval(_js("unstage", panel_id, {"timeoutMs": int(self.timeout * 1000)}), self.timeout + 30) or {}
        if answer.get("status") == "timeout":
            raise ExportTimeout(f"The page did not go quiet within {self.timeout:.0f} s after {panel_id} was closed ("
                                + _waiting_text(answer.get("waiting") or []) + ").")

    def clear_cache(self) -> Dict[str, Any]:
        """Empty the page's data cache; returns the bytes it held before and after."""
        return self._eval(_js("clearCache"), 60) or {}

    def run(self, ids: List[str], formats: List[str], overrides: Dict[str, Any], progress=None) -> RunResult:
        """Every plot of ``ids`` in turn, on the page (``annzarroHeadless.run``): size, stage, settle, export, unstage.

        The window is resized as each plot needs it. ``progress(record)`` is called once for each plot, as soon as it is
        finished and closed again, with the page's record (``panel``, ``ok``, ``state``, ``message``, ``reason``,
        ``coverage``, ``images`` as the page makes them, ``drawn``, ``why``, ``seconds``); return False to stop the run.
        An exception in it stops the run and is raised here.

        Raises:
            ExportTimeout: A plot was not final, or the page not quiet after closing one, within the timeout.
        """
        assert self.page is not None
        self.page.call("Runtime.addBinding", {"name": "__azCall"})
        calls = _PageCalls(self.page, self.set_window, progress or (lambda record: True))
        calls.start()
        options = {"ids": list(ids), "formats": list(formats), "timeoutMs": int(self.timeout * 1000), **overrides}
        try:
            answer = self._eval(f"window.annzarroHeadless.run(null, {json.dumps(options)}, {_HOOKS})",
                                self.timeout * (len(ids) + 2) + 60) or {}
        finally:
            calls.stop()
        if calls.error is not None:
            raise calls.error
        stopped = answer.get("timeout")
        if stopped:
            waiting = _waiting_text(stopped.get("waiting") or [])
            if stopped.get("phase") == "unstage":
                raise ExportTimeout(f"The page did not go quiet within {self.timeout:.0f} s after {stopped.get('panel')} was closed ("
                                    + waiting + ").")
            raise ExportTimeout(f"The figures did not finish drawing within {self.timeout:.0f} s (" + waiting + ").")
        return RunResult(answer.get("panels") or [])

    def inspect(self, ids: Optional[List[str]] = None) -> Dict[str, Dict[str, Any]]:
        """``{id: record}`` of what each tile states (``annzarroHeadless.inspect``): every open tile, in layout order, when ``ids`` is None."""
        return self._eval(_js("inspect", list(ids) if ids else None), 60) or {}

    def subset(self) -> Dict[str, Any]:
        """``{applied, n, n_total}``: the subset spec the page applied (None: every cell) and the cell counts (``annzarroHeadless.subset``)."""
        return self._eval(_js("subset"), 60) or {}

    def reveal(self, panel_id: Optional[str] = None) -> Optional[List[int]]:
        """Scroll a tile into the window; ``[x, y, width, height]`` of the part in view (None if none). Without an id: scroll back to the top."""
        return self._eval(_js("reveal", panel_id), 60)

    def screenshot(self, clip: Optional[tuple] = None) -> bytes:
        """The page as the browser paints it, as PNG bytes: the window, or the ``(x, y, width, height)`` rectangle of the page (CSS pixels, scale 1)."""
        assert self.page is not None
        params: Dict[str, Any] = {"format": "png", "fromSurface": True}
        if clip is not None:
            params["clip"] = {"x": clip[0], "y": clip[1], "width": clip[2], "height": clip[3], "scale": 1}
            params["captureBeyondViewport"] = True
        try:
            result = self.page.call("Page.captureScreenshot", params, timeout=60)
        except cdp.CdpClosed as exc:
            raise NoBrowserError("The browser closed unexpectedly.") from exc
        except cdp.CdpTimeout as exc:
            raise ExportTimeout("The browser did not answer a screenshot within 60 s and was stopped.") from exc
        except cdp.CdpError as exc:
            raise ExportError(f"The screenshot failed: {exc}") from exc
        return base64.b64decode(result.get("data") or "")

    def reopen(self, panel_id: str) -> None:
        answer = self._eval(_js("reopen", panel_id), 60) or {}
        if answer.get("status") != "success":
            raise ExportError(str(answer.get("message") or f"Panel {panel_id} could not be opened."))

    def export(self, panel_id: str, formats: List[str], overrides: Dict[str, Any]) -> Dict[str, Any]:
        """``{format: image}``; or ``{"refused": text}``, or ``{"error": text}``."""
        options = {"formats": formats, **overrides}
        return self._eval(_js("exportPanel", panel_id, options), self.timeout + 30) or {"error": "no answer"}


# --- images ---------------------------------------------------------------------

def image_bytes(image: str, fmt: str) -> bytes:
    """The file's bytes from what the page returns: a data URL for bitmaps, the text of an SVG."""
    if fmt == "svg":
        return image.encode("utf-8")
    return base64.b64decode(image.split(",", 1)[1])


def image_size(data: bytes, fmt: str) -> Optional[tuple]:
    """``(width, height)`` of an image file in pixels (SVG: its width and height attributes), or None."""
    import re
    import struct
    try:
        if fmt == "png" and data[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", data[16:24])
        if fmt == "svg":
            head = data[:2000].decode("utf-8", "replace")
            w, h = (re.search(rf'<svg[^>]*\s{n}="([\d.]+)', head) for n in ("width", "height"))
            return (int(float(w.group(1))), int(float(h.group(1)))) if w and h else None
        if fmt == "jpeg" and data[:2] == b"\xff\xd8":
            at = 2
            while at + 9 < len(data):
                if data[at] != 0xFF:
                    at += 1
                    continue
                marker = data[at + 1]
                if marker in (0xC0, 0xC1, 0xC2):
                    h, w = struct.unpack(">HH", data[at + 5:at + 9])
                    return w, h
                at += 2 + struct.unpack(">H", data[at + 2:at + 4])[0]
        if fmt == "webp" and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            kind = data[12:16]
            if kind == b"VP8X":
                return (int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1)
            if kind == b"VP8 ":
                w, h = struct.unpack("<HH", data[26:30])
                return w & 0x3FFF, h & 0x3FFF
            if kind == b"VP8L":
                bits = int.from_bytes(data[21:25], "little")
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    except (struct.error, ValueError, IndexError):
        return None
    return None
