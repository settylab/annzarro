"""``annzarro export``: the plots of a panel set as image files, with no browser window and no driver to install.

    annzarro export data.zarr                                  # the dataset's default panel set, PNG, in .
    annzarro export data.zarr --panel-set "Figure 2" --format png,svg --out figures/
    annzarro export data.zarr --panel-set view.json --panels cell-plot-1,"UMAP by cell type"
    annzarro export data.zarr --panel-set 'https://host/?dataset_path=bm.zarr#view=z1....' --out fig.svg
    annzarro export data.zarr --from fig.png --out again.png
    annzarro export data.zarr --list

It starts a local AnnZarro server on the dataset (private to the run), drives the Chrome, Chromium or Edge that is
already on the computer over a DevTools pipe (standard library only), applies the panel set in the real client, waits
until every plot is final, and writes each plot exactly as its Export button would: the size and scale from the
panel's settings, the coverage notice when not every point is shown, and the recipe (the view as a panel set, the
store's fingerprint, the AnnZarro version and the browser) in the file. ``--from`` reads that recipe back from a PNG
or SVG and makes the figure again.

The same store, the same AnnZarro version and the same browser version give the same figure: an SVG identical byte
for byte, a PNG identical pixel for pixel (WebGL is drawn by SwiftShader, the browser's software renderer, so the GPU
does not matter). Another version opens the view, but may draw it differently; the command then names the version
that made the figure.

The older form ``annzarro export SOURCE --store DATASET --out FILE`` still works and will be deprecated at 1.0.

Exit codes: 0 every selected panel written; 1 at least one failed (the others are written); 2 the input cannot be
used; 3 no browser, or it did not start; 4 a deadline passed.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Union

from annzarro.headless import browsers
from annzarro.headless.errors import (EXIT_PANELS_FAILED, ExportError, ExportTimeout, InputError,  # noqa: F401
                                      NoBrowserError)
from annzarro.headless.recipe import (RECIPE_KEY, decode_view_payload, encode_view_payload, png_text,  # noqa: F401
                                      read_recipe, svg_recipe_text, view_from_link)
from annzarro.utils import own_program, private_files

__all__ = [
    "read_recipe",
    "decode_view_payload",
    "encode_view_payload",
    "view_from_link",
    "ExportError",
    "InputError",
    "NoBrowserError",
    "ExportTimeout",
    "ExportResult",
    "export_panels",
    "list_panel_sets",
    "list_panels",
    "find_browser",
    "run_export",
]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _private_dir(path: Path) -> Path:
    """Create ``path`` (and parents) so that only this user can enter it; refuse one that is not ours."""
    private_files.makedirs(path)
    if os.name == "posix":
        info = os.lstat(path)
        if path.is_symlink() or info.st_uid != os.getuid():
            raise ExportError(f"{path} is not a directory of yours; remove it or set ANNZARRO_HOME elsewhere.")
        if info.st_mode & 0o077:
            os.chmod(path, 0o700)
    return path


def _serving_dir(store: Path) -> Path:
    """A data directory holding only a link to the store, at a path that is
    the same on every run for this store (the recipe records the path).

    It lives under the user's own cache directory (``<state dir>/cache/export``, mode 0700), not in the shared
    temporary directory, where another user could have made the directory first.
    """
    from annzarro.utils import paths

    real = store.resolve()
    key = hashlib.sha1(str(real).encode("utf-8")).hexdigest()[:12]
    base = _private_dir(paths.cache_dir() / "export" / key)
    link = base / store.name
    if link.is_symlink() and Path(os.readlink(link)) != real:
        link.unlink()
    if not link.exists():
        try:
            link.symlink_to(real, target_is_directory=real.is_dir())
        except OSError:
            # no symlinks (Windows without the privilege): serve the store's own directory
            return real.parent
    return base


class LocalServer:
    """``annzarro start`` on a free port, in its own state directory.

    The server answers only requests that carry the ``token`` of its start (``X-AnnZarro-Token``, see
    ``server/request_token.py``), so no other process on the machine can read the store through the port. Its
    answers carry an instance id, and only an answer with this run's id counts as "up": a port taken between
    choosing it and binding it is noticed, and another is tried.
    """

    START_TRIES = 3

    def __init__(self, data_dir: Path, verbose: bool = False, config: Optional[str] = None):
        self.data_dir = data_dir
        self.verbose = verbose
        self.config = config
        self.home = Path(tempfile.mkdtemp(prefix="annzarro-export-home-"))
        self.token = ""                # made anew by every try (_spawn)
        self.instance = secrets.token_hex(16)
        self.port = 0
        self.root = ""
        self.proc: Optional[subprocess.Popen] = None

    def _spawn(self) -> None:
        self.port = _free_port()
        self.token = secrets.token_urlsafe(32)
        self.root = f"http://127.0.0.1:{self.port}"
        env = dict(os.environ, ANNZARRO_HOME=str(self.home), ANNZARRO_HEADLESS="1",
                   ANNZARRO_REQUIRE_TOKEN=self.token, ANNZARRO_INSTANCE_ID=self.instance)
        out = None if self.verbose else subprocess.DEVNULL
        self.proc = subprocess.Popen(
            own_program.command("start", "--host", "127.0.0.1", "--port", str(self.port),
                                "--data-dir", str(self.data_dir), "--no-browser", "--auth-disabled")
            + (["--config", str(self.config)] if self.config else []),
            env=env, stdout=out, stderr=subprocess.STDOUT if out is not None else None)

    def _ours(self) -> bool:
        """Does the port answer as this run's server?"""
        request = urllib.request.Request(self.root + "/api/v1/config", headers={"X-AnnZarro-Token": self.token})
        try:
            with urllib.request.urlopen(request, timeout=1) as response:
                return response.headers.get("X-AnnZarro-Instance") == self.instance
        except OSError:
            return False

    def __enter__(self):
        deadline = time.time() + 60
        for _ in range(self.START_TRIES):
            self._spawn()
            while time.time() < deadline:
                if self.proc.poll() is not None:
                    break              # it did not start, perhaps because the port was taken: try another
                if self._ours():
                    return self
                time.sleep(0.25)
            else:
                self.close()
                raise ExportError("The local AnnZarro server did not answer within 60 s.")
            self._stop()
        self.close()
        raise ExportError("The local AnnZarro server did not start (rerun with --verbose to see why).")

    def get(self, path: str, timeout: float = 30):
        request = urllib.request.Request(self.root + path, headers={"X-AnnZarro-Token": self.token})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as exc:           # in the server's own words, where it gives some
            try:
                words = json.loads(exc.read())["error"]
            except (ValueError, KeyError, TypeError):
                raise exc from None
            raise ExportError(words) from exc

    def _stop(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(15)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def close(self):
        self._stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def __exit__(self, *exc):
        self.close()


# --- the result ----------------------------------------------------------------

@dataclass
class WrittenFile:
    """One file written: the panel, its title and type, the format, the path and the size in pixels."""

    panel: str
    title: str
    type: str
    format: str
    path: str
    width: Optional[int] = None
    height: Optional[int] = None
    scale: Optional[float] = None
    coverage: Any = None
    uses: List[str] = field(default_factory=list)
    seconds: Optional[float] = None
    drawn: Optional[str] = None
    why: Optional[str] = None


@dataclass
class ExportResult:
    """What ``export_panels`` did. ``failed`` panels did not stop the others."""

    dataset: str = ""
    panel_set: Dict[str, Any] = field(default_factory=dict)
    browser: Dict[str, Any] = field(default_factory=dict)
    written: List[WrittenFile] = field(default_factory=list)
    skipped: List[Dict[str, str]] = field(default_factory=list)
    failed: List[Dict[str, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """True when no selected panel failed."""
        return not self.failed

    def as_dict(self) -> Dict[str, Any]:
        """The result as plain data: what ``--json`` prints."""
        from annzarro import __version__
        return {"annzarro": __version__, "browser": self.browser, "dataset": self.dataset, "panel_set": self.panel_set,
                "written": [dict(vars(w)) for w in self.written], "skipped": self.skipped, "failed": self.failed}


# --- looking, without a browser --------------------------------------------------

def find_browser(browser: Optional[str] = None) -> Optional["browsers.BrowserInfo"]:
    """The browser an export would use (see :mod:`annzarro.headless.browsers`), or None; nothing is launched.

    Args:
        browser: ``--browser PATH``; default is ``ANNZARRO_BROWSER``, then what is installed.

    Returns:
        BrowserInfo: ``path``, ``source`` and ``name``; or None when no browser is found.

    Raises:
        NoBrowserError: ``browser`` or ``ANNZARRO_BROWSER`` names something that cannot be run.
    """
    try:
        return browsers.find_browser(browser)
    except browsers.BrowserError as exc:
        raise NoBrowserError(str(exc)) from exc


def list_panel_sets(dataset: Union[str, os.PathLike]) -> List[Dict[str, Any]]:
    """The panel sets stored in ``dataset``, without a browser.

    Args:
        dataset: A ``.zarr`` directory or ``.h5ad`` file.

    Returns:
        list: One dict per set: ``key``, ``name``, ``default``, ``open``, ``total`` (and ``problem``, ``message``).

    Raises:
        InputError: ``dataset`` is not a dataset AnnZarro can read.
    """
    from annzarro.headless.sources import list_panel_sets as _list
    return _list(os.fspath(dataset))


def list_panels(dataset: Union[str, os.PathLike], panel_set: Any = None, *, from_figure: Optional[str] = None
                ) -> List[Dict[str, Any]]:
    """The panels of a panel set: ``id``, ``type``, ``title``, ``open``, ``exportable``. No browser is started.

    Args:
        dataset: The dataset.
        panel_set: As for :func:`export_panels`; None is the dataset's default set.
    """
    from annzarro.headless import panels as _panels
    from annzarro.headless.sources import resolve_panel_set
    resolved = resolve_panel_set(panel_set, os.fspath(dataset), from_figure=from_figure)
    return [p.as_dict() for p in _panels.list_panels(resolved.document)]


# --- the export ----------------------------------------------------------------

def _write_atomic(path: Path, data: bytes) -> None:
    """Write beside the target and rename: an interrupted run leaves no half file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".part", dir=str(path.parent))
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.replace(name, path)
    except BaseException:
        try:
            os.unlink(name)
        except OSError:
            pass
        raise


def store_fingerprint(server: "LocalServer", dataset_path: str, budget_s: float = 600) -> Dict[str, Any]:
    """The store's full fingerprint (waits for the names to be hashed)."""
    q = urllib.parse.quote(dataset_path, safe="")
    deadline = time.time() + budget_s
    while True:
        try:
            body = server.get(f"/api/v1/data/fingerprint?dataset_path={q}&wait=10", timeout=40)
        except ExportError as exc:          # not now, says the server: the storage does not answer yet
            again = getattr(exc.__cause__, "headers", {}).get("Retry-After")
            if not again or time.time() > deadline:
                raise
            time.sleep(min(float(again), max(0.0, deadline - time.time())))
            continue
        if body.get("status") == "ready" or time.time() > deadline:
            return body


def compare(saved: Optional[Dict[str, Any]], current: Optional[Dict[str, Any]]) -> str:
    """'unknown', 'same', 'fields' or 'different' (as static/js/utils/view-store.js)."""
    if not saved or not isinstance(saved, dict) or not current or saved.get("v") != current.get("v"):
        return "unknown"
    if (saved.get("n_obs"), saved.get("n_var")) != (current.get("n_obs"), current.get("n_var")):
        return "different"
    if saved.get("data") and current.get("data") and saved["data"] != current["data"]:
        return "different"
    if saved.get("meta") and current.get("meta") and saved["meta"] != current["meta"]:
        return "fields"
    return "same"


def other_cells_note(saved: Dict[str, Any], current: Dict[str, Any]) -> str:
    """What to say of a set drawn from other cells or genes than it was saved on."""
    was, now = ([fp.get("n_obs"), fp.get("n_var")] for fp in (saved, current))
    if was == now or not all(isinstance(n, int) for n in was + now):
        return "Note: this panel set was saved on a dataset of other cells or genes than this one has."
    return (f"Note: this panel set was saved on a dataset of {was[0]:,} cells and {was[1]:,} genes; "
            f"this one has {now[0]:,} cells and {now[1]:,} genes.")


def names_note(saved: Optional[Dict[str, Any]], level: str) -> str:
    """What to say of a view saved before its dataset's names were known ('' when they were): it is not one that was compared."""
    if level not in ("same", "fields") or not saved or saved.get("data"):
        return ""
    return "Note: this view does not record the names of its cells and genes; only how many there are was compared."


def _recorded_options(P, recorded: Dict[str, Any], given, log):
    """``given`` (the command line), filled in from the export a figure's recipe records; a value that cannot be taken is left out."""
    values = {name: getattr(given, name) for name in ("scale", "width", "height", "background")}
    if "width" not in recorded:          # a recipe without a recorded export
        return given
    # "shown" is the plot as it stood on a screen: the page records no true size for it
    for name in () if recorded.get("how") == "shown" else ("scale", "width", "height"):
        # an SVG of an older version records 1 whatever its Scale was
        if values[name] is None and not (name == "scale" and recorded.get("format") == "svg" and recorded.get(name) == 1):
            value = recorded.get(name)          # from a file that may come from anyone
            try:
                P.ExportOptions(**{**values, name: value})
            except (InputError, OverflowError):          # OverflowError: a number too long for the refusal's own words
                with contextlib.suppress(InputError, OverflowError):
                    P.ExportOptions(**{name: value})          # sound by itself
                    log(f"The figure's own {name} {value:g} does not fit the rest of this export and is not taken.")
                continue
            values[name] = value
    if values["background"] is None:     # the recipe says "transparent" only when the figure was
        values["background"] = "transparent" if recorded.get("transparent") is True else "opaque"
    return P.ExportOptions(**values)


def _texture_problems(document: Dict[str, Any], selected, options, limit: int) -> List[str]:
    """Panels whose export would be wider or taller than the drawing context allows, with the numbers.

    Known sizes only: an override, or the panel's own ``exportWidth``/``exportHeight`` with its ``scaleExport``. A Count Plot
    and a Cell-Gene Plot keep theirs under ``look``, the scale as ``export2x``.
    """
    view = document.get("view") if isinstance(document.get("view"), dict) else {}
    layout = view.get("layout") if isinstance(view.get("layout"), dict) else {}
    configs = layout.get("panelConfigs") if isinstance(layout.get("panelConfigs"), dict) else {}
    out = []
    for panel in selected:
        config = configs.get(panel.id) if isinstance(configs.get(panel.id), dict) else {}
        config = config["look"] if isinstance(config.get("look"), dict) else config
        twice = config.get("scaleExport") is True or config.get("export2x") is True
        scale = options.scale if options.scale is not None else (2 if twice else 1)
        for name, override, own in (("width", options.width, config.get("exportWidth")),
                                    ("height", options.height, config.get("exportHeight"))):
            size = override if override is not None else own
            if isinstance(size, (int, float)) and not isinstance(size, bool) and size * scale > limit:
                out.append(f"{panel.id}: {name} {size:g} x scale {scale:g} = {size * scale:g} pixels")
    return out


def _store_message(store: str) -> str:
    return ("The dataset is not the store this view was saved on (other cells or genes). " + store
            + " Pass --allow-other-store to export it anyway.")


def export_panels(dataset: Union[str, os.PathLike], panel_set: Any = None, *, panels: Any = None,
                  formats: Any = None, out: Union[str, os.PathLike, None] = ".", width: Optional[int] = None,
                  height: Optional[int] = None, scale: Optional[float] = None, background: Optional[str] = None,
                  overwrite: bool = True, allow_other_store: bool = False, timeout: float = 600,
                  browser: Optional[str] = None, gpu: bool = False, sandbox: bool = True,
                  config: Optional[str] = None, yes: bool = False, from_figure: Optional[str] = None,
                  verbose: bool = False, log: Optional[Callable[[str], None]] = None,
                  _page_script: Optional[str] = None, _base_window: Optional[tuple] = None) -> ExportResult:
    """Write the plots of a panel set as image files, exactly as each plot's Export button would.

    Synchronous, with no event loop: it is safe in a notebook. Everything that can be wrong with the input is found
    before a server or a browser is started.

    Args:
        dataset: A ``.zarr`` directory or ``.h5ad`` file.
        panel_set: Where the set comes from. None is the dataset's default set. A string is a share link (with
            ``#view=``, decoded locally), an ``https://`` address of a set (fetched), a ``.json`` file, or the name
            of a set stored in the dataset; ``file:PATH`` and ``dataset:NAME`` force one reading. A dict is the
            document itself.
        panels: ``"open"`` (default: the plots open in the saved layout), ``"all"`` (also closed ones), or tile ids
            and titles (``*`` and ``?`` allowed), as one string with commas or a list.
        formats: ``"png"`` (default), ``"svg"``, ``"jpeg"``, ``"webp"``, one or several (one drawing each).
        out: A directory (default ``.``) or a file name ending in an image extension.
        width, height, scale, background: Override the panel's own Export settings for every selected panel;
            ``background`` is ``"transparent"`` or ``"opaque"``.
        overwrite: False refuses (before drawing) when a file exists.
        allow_other_store: Export even if the dataset has other cells or genes than the set was saved on.
        timeout: Seconds each plot may take, from being opened to its files (plots are drawn one at a time).
        browser: Path of a Chrome, Chromium or Edge; default ``ANNZARRO_BROWSER``, then what is installed.
        gpu: Use the machine's GPU instead of SwiftShader: faster for millions of points, not bit-identical.
        sandbox: False passes ``--no-sandbox`` (containers, root); only for a dataset and set you trust.
        config: A site configuration file for the internal server.
        yes: Answer yes when a panel asks whether to load more cells than the guard allows.
        from_figure: Take the set, and the one panel, from the recipe in a figure made by this command.
        verbose: Show the server's log and page errors through ``log``.
        log: Called with each progress line; default silent.

    Returns:
        ExportResult: ``written``, ``skipped``, ``failed`` and the browser used.

    Raises:
        InputError: No such dataset, set or panel; an ambiguous name; other cells without ``allow_other_store``.
        NoBrowserError: No browser found, or it did not start.
        ExportTimeout: A deadline passed.
    """
    from annzarro import __version__
    from annzarro.headless import panels as P
    from annzarro.headless.driver import Driver, image_bytes, image_size
    from annzarro.headless.sources import resolve_panel_set

    log = log or (lambda text: None)
    store_path = Path(dataset).expanduser()
    if not store_path.exists():
        raise InputError(f"{dataset}: no such dataset")

    # everything that can be wrong with the input, before anything is started
    resolved = resolve_panel_set(panel_set, str(store_path), from_figure=from_figure)
    for note in resolved.notes:
        log(f"Note: {note}")
    log(resolved.label[:1].upper() + resolved.label[1:])
    if resolved.version and resolved.version != __version__:
        log(f"Note: this view was saved with AnnZarro {resolved.version}; this is {__version__}. "
            f"It is drawn again, but may look different. For the exact figure use AnnZarro "
            f"{resolved.version} (pip install annzarro=={resolved.version}).")
    available = P.list_panels(resolved.document)
    selector = panels if panels is not None else ([resolved.panel] if resolved.panel else None)
    selected, skipped = P.select_panels(available, selector)
    if not selected:
        raise InputError("There is no plot to export in this panel set.\n" + P.panels_sentence(available))
    options = P.ExportOptions(width=width, height=height, scale=scale, background=background)
    # --from: the recipe is of one plot, so what it records is for that plot alone
    own = _recorded_options(P, resolved.export, options, log)

    def options_of(panel):
        return own if panel.id == resolved.panel else options
    kinds = P.parse_formats(formats)
    files = P.plan_outputs(selected, kinds, out, no_clobber=not overwrite, formats_given=formats is not None)
    kinds = list(dict.fromkeys(fmt for _, fmt, _ in files))       # a file name's extension may set the format
    program = find_browser(browser)
    if program is None:
        raise NoBrowserError(browsers.no_browser_message())

    result = ExportResult(dataset=str(store_path), skipped=skipped,
                          panel_set={"name": resolved.name, "source": resolved.kind, "label": resolved.label})
    data_dir = _serving_dir(store_path)
    dataset_path = str(data_dir / store_path.name) if data_dir != store_path.resolve().parent \
        else str(store_path.resolve())
    deadline = timeout * (2 + len(selected)) + 120
    with LocalServer(data_dir, verbose=verbose, config=config) as server:
        # the figure's recipe carries the store's full fingerprint: let the server finish hashing the names first
        identity = store_fingerprint(server, dataset_path, timeout)
        numbered = server.get(f"/api/v1/data/dataset_structure?dataset_path={urllib.parse.quote(dataset_path, safe='')}").get("numbered")
        if numbered:
            log("Note: " + numbered["message"])
        with Driver(program, server.root, server.token, timeout=timeout, deadline=deadline, gpu=gpu,
                    sandbox=sandbox, log=log, init_script=_page_script, base_window=_base_window) as driver:
            result.browser = {"product": driver.product, "path": program.path, "source": program.source,
                              "name": program.name}
            if verbose:
                log(f"Browser: {driver.product} ({program.path}, from {program.source})")
            driver.load(dataset_path)
            opened = driver.open_set(resolved.document, dataset_path, allow_other_store=allow_other_store, yes=yes,
                                     staged=True)
            result.browser["webgl"] = opened.webgl.get("renderer", "")
            if opened.status == "other-store":
                raise InputError(_store_message(opened.message))
            if opened.status == "question":
                raise InputError(f"The panel set asks a question: {opened.message}\n"
                                 "Pass --yes to answer yes, or save the set with the choice made.")
            if opened.status != "success":
                raise InputError(f"The panel set could not be applied: {opened.message or opened.status}")
            if not opened.webgl.get("ok", True):
                raise NoBrowserError("this browser has no WebGL; try another with --browser PATH")
            limit = int(opened.webgl.get("maxTexture") or 0)
            if limit:
                problems = [line for panel in selected for line in _texture_problems(resolved.document, [panel], options_of(panel), limit)]
                if problems:
                    raise InputError(f"This browser cannot draw an image larger than {limit} pixels a side:\n  "
                                     + "\n  ".join(problems) + "\nLower the size or the scale (--width, --height, --scale).")
            saved = ((resolved.document.get("view") or {}).get("store") or {}).get("fp") \
                if isinstance(resolved.document.get("view"), dict) else None
            level = compare(saved, identity.get("fingerprint"))
            if level == "fields":
                log("Note: the store has the same cells and genes as when the view was saved, but other fields.")
            elif level == "unknown":
                log("Note: this view records no store fingerprint (saved before v0.4.1); the store is not checked.")
            elif level == "different":
                log(other_cells_note(saved, identity["fingerprint"]))
            if names_note(saved, level):
                log(names_note(saved, level))
            if opened.names_aside:
                log("Note: the names and colors given to groups by hand were not used: the set does not say for certain that it was made on this "
                    "dataset. A set saved in the dataset keeps them.")
            page_uses = {p.get("id"): p.get("uses") or [] for p in opened.plots if isinstance(p, dict)}
            by_panel: Dict[str, list] = {}
            for entry in files:
                by_panel.setdefault(entry[0].id, []).append(entry)

            def figure(index: int, panel: "P.PanelInfo") -> None:
                """One plot, alone on the page: open it from the closed list, wait, export, close it again."""
                label = f'{panel.id}' + (f' "{panel.title}"' if panel.title else "")
                started = time.time()

                def fail(why: str) -> None:
                    result.failed.append({"panel": panel.id, "reason": str(why)})
                    log(f"[{index}/{len(selected)}] {label} failed: {why}")

                chosen = options_of(panel)
                size = asked = driver.size_of(panel.id, chosen.as_page())
                if size.get("width"):
                    driver.set_window(size["width"], size["height"])
                staged = driver.stage(panel.id, size)
                if staged.get("status") != "success":
                    return fail(staged.get("message") or "the panel could not be opened")
                try:
                    state = driver.settle([panel.id]).get(panel.id) or {}
                    if state.get("state") == "refused":
                        # refused only if it is too much on its own: what earlier plots left in the cache must not count
                        driver.unstage(panel.id)
                        driver.clear_cache()
                        driver.stage(panel.id)
                        state = driver.settle([panel.id]).get(panel.id) or {}
                    if state.get("state") != "ready":
                        why = state.get("message") or state.get("state") or "not drawn"
                        if state.get("state") == "question" and not yes and not state.get("noYes"):
                            why += " (pass --yes to answer yes)"
                        return fail(why)
                    images = driver.export(panel.id, kinds, chosen.as_page())
                    if images.get("refused"):
                        driver.clear_cache()
                        images = driver.export(panel.id, kinds, chosen.as_page())
                    if images.get("refused") or images.get("error"):
                        return fail(str(images.get("refused") or images.get("error")))
                    sizes, taller = [], ""
                    for _, fmt, path in by_panel[panel.id]:
                        data = image_bytes(images[fmt], fmt)
                        _write_atomic(path, data)
                        size = image_size(data, fmt)
                        result.written.append(WrittenFile(panel.id, panel.title, panel.type, fmt, str(path),
                                                          size[0] if size else None, size[1] if size else None,
                                                          chosen.scale, state.get("coverage"), list(page_uses.get(panel.id, panel.uses)),
                                                          round(time.time() - started, 2), images.get("drawn"), images.get("why")))
                        sizes.append(f"{size[0]} x {size[1]} {fmt}" if size else fmt)
                        high = round((asked.get("height") or 0) * (1 if fmt == "svg" else asked.get("scale") or 1))       # an SVG has no pixels to sharpen
                        if size and high and size[1] > high + 1 and not taller:
                            taller = f"Note: {label} is {size[1]} pixels high, not {high}: it holds its whole legend."
                    log(f"[{index}/{len(selected)}] {label} ... " + ", ".join(sizes))
                    if taller:
                        log(taller)
                    if images.get("drawn") == "twice":
                        log(f"{panel.id}: drawn twice ({images.get('why') or 'no reason given'})")
                finally:
                    driver.unstage(panel.id)

            for index, panel in enumerate(selected, 1):
                figure(index, panel)
            twice = len({w.panel for w in result.written if w.drawn == "twice"})
            if twice:
                done = len({w.panel for w in result.written})
                log(f"{done} plot{'s' if done != 1 else ''} written, {twice} drawn twice")
            if verbose:
                for text in driver.page_errors():
                    log(f"page error: {text}")
    return result


def run_export(source: Optional[str], store: str, out: str, panel: Optional[str] = None,
               from_figure: Optional[str] = None, allow_other_store: bool = False,
               timeout_s: float = 600, verbose: bool = False, log=print) -> List[Path]:
    """The older call: export a view's plots; returns the files written.

    ``source`` is a panel set file or a share link, ``store`` the dataset. It is :func:`export_panels` with the
    arguments in the older order; kept so existing scripts keep working.
    """
    result = export_panels(store, source, panels=panel, out=out, allow_other_store=allow_other_store,
                           timeout=timeout_s, verbose=verbose, from_figure=from_figure, log=log)
    if result.failed:
        raise ExportError("; ".join(f'{f["panel"]}: {f["reason"]}' for f in result.failed))
    return [Path(w.path) for w in result.written]


# --- the command ---------------------------------------------------------------

def add_parser(subparsers) -> None:
    import argparse

    parser = subparsers.add_parser(
        "export", help="Write a panel set's plots as PNG, SVG, JPEG or WEBP, as the Export button does",
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dataset", nargs="?", metavar="DATASET",
                        help="The dataset (.zarr directory or .h5ad file). With --store: the older SOURCE, a panel "
                             "set file or share link")
    parser.add_argument("--panel-set", metavar="SET",
                        help="Where the set comes from: a name in the dataset, a .json file, an https:// address, or a "
                             "share link with #view=. Default: the dataset's default set. file:PATH and dataset:NAME "
                             "force one reading")
    parser.add_argument("--panels", action="append", metavar="SEL",
                        help="open (default), all, or tile ids and titles ('*' and '?' allowed); repeat or use commas")
    parser.add_argument("--format", dest="formats", metavar="FMT[,FMT]",
                        help="png (default), svg, jpeg or webp; several give one file each from one drawing")
    parser.add_argument("--out", default=None,
                        help="A directory (default .) or a file name ending in .png, .svg, .jpg or .webp; "
                             "with several plots, <stem>-<panel id>.<ext>")
    parser.add_argument("--width", type=int, help="Image width in pixels for every panel (default: the panel's own)")
    parser.add_argument("--height", type=int, help="Image height in pixels for every panel")
    parser.add_argument("--scale", type=float, help="Scale factor for every panel")
    parser.add_argument("--background", choices=["transparent", "opaque"], help="Override the panels' transparency")
    parser.add_argument("--from", dest="from_figure", metavar="FIGURE",
                        help="Make a figure again from the recipe in an exported PNG or SVG")
    parser.add_argument("--list", action="store_true", dest="list_only",
                        help="List the dataset's panel sets, or with --panel-set (or the default) the set's panels, "
                             "and exit; no browser is started")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print one JSON document instead of the paths")
    parser.add_argument("--quiet", action="store_true", help="Print only errors on stderr")
    parser.add_argument("--verbose", action="store_true", help="Show the browser, the server's log and page errors")
    parser.add_argument("--no-clobber", action="store_true", help="Refuse, before drawing, to replace an existing file")
    parser.add_argument("--allow-other-store", action="store_true",
                        help="Export even if the dataset has other cells or genes than the set was saved on")
    parser.add_argument("--yes", action="store_true",
                        help="Answer yes when a panel asks whether to load more cells than the guard allows")
    parser.add_argument("--timeout", type=float, default=600, help="Seconds each plot may take, from being opened to its files (default 600)")
    parser.add_argument("--browser", metavar="PATH",
                        help="The Chrome, Chromium or Edge to use (default: ANNZARRO_BROWSER, then what is installed)")
    parser.add_argument("--gpu", action="store_true", help="Draw on the GPU instead of SwiftShader (faster, not bit-identical)")
    parser.add_argument("--no-sandbox", action="store_true",
                        help="Start the browser without its sandbox (containers, root); only for data you trust")
    parser.add_argument("--config", metavar="FILE", help="Site configuration file for the internal server")
    parser.add_argument("--store", help="The older form: the dataset, with DATASET read as the panel set file or link "
                                        "(will be deprecated at 1.0)")
    parser.add_argument("--panel", help="The older spelling of --panels ID")
    parser.set_defaults(func=export_command)


def _emit(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def export_command(args) -> int:
    quiet = bool(args.quiet)
    log = (lambda text: None) if quiet else _emit
    try:
        dataset, panel_set = args.dataset, args.panel_set
        panels = args.panels
        if args.store:                                     # the older form: SOURCE --store DATASET --out FILE
            if panel_set and args.dataset:
                raise InputError("--store is the older form, where the positional argument is the panel set; "
                                 "use DATASET --panel-set SET instead of both.")
            dataset, panel_set = args.store, panel_set or args.dataset
            if not quiet:
                _emit("Note: SOURCE --store DATASET is the older form and will be deprecated at 1.0; "
                      "write: annzarro export DATASET --panel-set SOURCE")
            if args.panel and not panels:
                panels = [args.panel]
            if args.out is None and not args.list_only:
                raise InputError("--out is required with --store.")
        elif args.panel and not panels:
            panels = [args.panel]
        if not dataset:
            raise InputError("Give the dataset: annzarro export DATASET [--panel-set SET] [--out DIR].")
        if args.list_only:
            return _list_command(dataset, panel_set, args)
        result = export_panels(
            dataset, panel_set, panels=panels, formats=args.formats, out=args.out or ".", width=args.width,
            height=args.height, scale=args.scale, background=args.background, overwrite=not args.no_clobber,
            allow_other_store=args.allow_other_store, timeout=args.timeout, browser=args.browser, gpu=args.gpu,
            sandbox=not args.no_sandbox, config=args.config, yes=args.yes, from_figure=args.from_figure,
            verbose=args.verbose, log=log)
    except ExportError as exc:
        print(f"annzarro export: {exc}", file=sys.stderr)
        if args.as_json:
            print(json.dumps({"error": str(exc), "exit_code": exc.exit_code}))
        return exc.exit_code
    if args.as_json:
        print(json.dumps(result.as_dict(), indent=2))
    else:
        for item in result.written:
            print(item.path)
    for item in result.failed:
        print(f'annzarro export: {item["panel"]}: {item["reason"]}', file=sys.stderr)
    return EXIT_PANELS_FAILED if result.failed else 0


def _list_command(dataset: str, panel_set: Any, args) -> int:
    from annzarro.headless import panels as P
    from annzarro.headless.sources import _sets_sentence
    if panel_set is None and not args.from_figure:
        sets = list_panel_sets(dataset)
        if args.as_json:
            print(json.dumps({"dataset": str(dataset), "panel_sets": sets}, indent=2))
        else:
            print(_sets_sentence(sets))
        return 0
    listed = list_panels(dataset, panel_set, from_figure=args.from_figure)
    if args.as_json:
        print(json.dumps({"dataset": str(dataset), "panels": listed}, indent=2))
    else:
        print(P.panels_sentence([P.PanelInfo(**item) for item in listed]))
    return 0
