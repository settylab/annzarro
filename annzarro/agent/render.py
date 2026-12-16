"""``panel-sets check --render``: open a panel set once, as the user gets it after **Open**, and say what each tile shows.

``render_check`` is the user's own code path, not a second renderer: it starts a private AnnZarro server on the dataset, drives the
Chrome, Chromium or Edge that is already installed (the machinery of :mod:`annzarro.export`), applies the set unstaged at a window the
caller sets, with every panel computing whether in view or not, and waits until every tile is final. Then it writes

* ``layout.png``: the whole window, as the user sees it;
* ``<panel id>.png``: one image per open tile, cut from the same page (a DevTools screenshot with a clip; a tile below the fold is scrolled
  into the window first, and ``image_rect`` is the part captured), so a tile that shows
  "Filter not applied yet", a refusal or an empty plot has an image too;

and returns one record per tile: its end state and the app's own words, the rectangle, what the status strip says it shows
(``coverage``), the notices by kind, what is drawn (points, traces, ranges), the inputs and the normaliser's problems (the page's
``annzarroHeadless.inspect``), and the derived ``findings`` an agent need not work out for itself. They are the rows of
``FINDING_TABLE`` below: the code, the level, the sentence, the hint and the words of the agents page are written there once.

Nothing is answered for the user: a question is reported with the app's words (``yes`` presses "Load all", as ``export --yes`` does).
There are no staged, export-size images here: that is ``annzarro export``.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple, Union

from annzarro.headless.errors import ExportError, ExportTimeout, InputError, NoBrowserError
from annzarro.agent import filter_intent

__all__ = ["render_check", "parse_window", "findings_of", "join_render", "subset_record", "subset_not_applied", "FINDINGS", "DEFAULT_WINDOW", "FINDING_LEVELS", "FINDING_TABLE", "RenderFinding"]

DEFAULT_WINDOW = "1440x900"
#: Seconds the page may take to apply a set and to settle (``--timeout``).
DEFAULT_TIMEOUT_S = 600
#: Below this share of the cells shown, a plot is "mostly hidden".
MOSTLY_HIDDEN_BELOW = 0.10


class RenderFinding(NamedTuple):
    """One finding of the render check: how a result carries it, and the words the agents page prints for it."""

    code: str
    level: str
    scope: str        # "tile": derived from one tile's record (findings_of); "set": about the set's own subset; "state": a tile that did not end ready
    message: str      # what the finding says (a sentence of AnnZarro's, never the dataset's words)
    hint: str
    meaning: str      # the agents page: the Meaning column
    todo: str         # the agents page: the What to do column


#: The one table of the render check's findings, in the order a record lists them (the agents page prints it from here). A test holds it to
#: ``findings_of`` and ``join_render``: every code a tile can carry is a row, and every row is raised.
FINDING_TABLE = (
    RenderFinding("subset_not_applied", "warning", "set", "The drawing shows other cells than this set's subset asked for.",
                  "Do not describe the image as filtered; fix the subset (see the `subset_not_in_dataset` finding) or leave it out.",
                  "the drawing shows other cells than the set's `subset` asked for (the JSON's `render.subset` holds `requested`, `applied`, `n` and `n_total`)",
                  "do not describe the image as filtered; fix the subset or leave it out"),
    RenderFinding("empty_plot", "warning", "tile", "Nothing is shown: 0 of the cells, or 0 points drawn.", "Check the tile's filters and its data references.",
                  "the panel shows 0 cells or values", "the filter, subset or reference selects nothing: loosen it, or pick another column"),
    RenderFinding("mostly_hidden", "warning", "tile", f"Under {MOSTLY_HIDDEN_BELOW:.0%} of the cells are shown.", "Check the filters that restrict this tile.",
                  f"under {MOSTLY_HIDDEN_BELOW * 100:g} % of the cells are shown", "the plot draws a fraction; say so in the description, or relax the filter"),
    RenderFinding("too_many_levels", "warning", "tile", "A factor has more levels than the level limit allows.", "Group or bin the column, or choose another.",
                  "a categorical axis or colour has more levels than the plot can show",
                  "group the levels (a Cell Grouping), use a coarser column, or say that the plot is a sample"),
    RenderFinding("asks_first", "warning", "tile", "A user would be asked before this tile is drawn (for example \"Load all?\").",
                  "Run with --yes to answer yes, or reduce the cells.", "the user would be asked \"Load all?\" before this panel draws",
                  "choose a smaller subset or another panel; do not answer the question for the user"),
    RenderFinding("not_in_view", "note", "tile", "The tile is not wholly inside the window, so a user would have to scroll.",
                  "Resize the layout or choose a taller --window.", "a tile is not wholly inside the window, so the user would scroll",
                  "put the key panel first, or use fewer rows"),
    RenderFinding("single_colour", "warning", "tile", "The colour scale has zero width: every point has the same colour.",
                  "Colour by a column that varies in the cells shown.", "a colour range of zero width: every point has the same colour",
                  "the column is constant, or the range is locked wrongly; choose another column or fix `colorMin` and `colorMax`"),
    RenderFinding("panel_not_ready", "error", "state", "The tile did not end ready: see `value` for its end state.",
                  "Open the tile's image; `message` of the panel record is the app's own explanation.",
                  "the tile did not end `ready`; its end state is in `value`",
                  "read the record's `message`, then act on the state: `refused` and `question` are the app declining or asking, `nodata` and "
                  "`missing` a tile with nothing to show or not open"),
)
_BY_CODE = {row.code: row for row in FINDING_TABLE}
#: The findings a tile's record lists (``findings_of``), in the table's order.
FINDINGS = tuple(row.code for row in FINDING_TABLE if row.scope == "tile")
#: The level each derived finding has in the check's result (`check --render`): all but a tile out of view are warnings.
FINDING_LEVELS = {row.code: row.level for row in FINDING_TABLE if row.scope == "tile"}
#: The finding about the set's own subset (not a tile's): the drawing shows other cells than the set asked for.
SUBSET_FINDING = (lambda r: (r.level, r.code, r.message, r.hint))(_BY_CODE["subset_not_applied"])
_FINDING_TEXT = {row.code: (row.message, row.hint) for row in FINDING_TABLE if row.scope == "tile"}
#: Source states (utils/source-notices.js) and strip tags that mean the user would be asked first.
_ASKS = ("ask", "awaiting")


def parse_window(window: Union[str, Tuple[int, int], List[int], None]) -> Tuple[int, int]:
    """``"1440x900"`` or ``(1440, 900)`` as a window size.

    Raises:
        InputError: Not two whole numbers from 320 to 8192.
    """
    if window is None:
        window = DEFAULT_WINDOW
    if isinstance(window, str):
        found = re.fullmatch(r"\s*(\d+)\s*[xX*,]\s*(\d+)\s*", window)
        parts = (int(found.group(1)), int(found.group(2))) if found else None
    else:
        parts = tuple(window) if len(window) == 2 and all(isinstance(n, int) and not isinstance(n, bool) for n in window) else None
    if not parts or not all(320 <= n <= 8192 for n in parts):
        raise InputError(f"--window takes WIDTHxHEIGHT in pixels, from 320 to 8192 (for example 1440x900), not {window!r}.")
    return int(parts[0]), int(parts[1])


def unique_stem(stem: str, used: set) -> str:
    """``stem``, or ``stem-2``, ``stem-3``... the first whose lower-case form is not in ``used`` (which it joins). Ids that slug alike
    (``a.b``, ``a-b``) and an id that already ends in ``-2`` must never share an image (review L2)."""
    name, n = stem, 1
    while name.lower() in used:
        n += 1
        name = f"{stem}-{n}"
    used.add(name.lower())
    return name


def _same_json(a: Any, b: Any) -> bool:
    return json.dumps(a, sort_keys=True, separators=(",", ":")) == json.dumps(b, sort_keys=True, separators=(",", ":"))


def subset_record(document: Dict[str, Any], shown: Dict[str, Any]) -> Dict[str, Any]:
    """``{requested, applied, n, n_total}``: the subset the set asked for against the one the page applied (``annzarroHeadless.subset``).

    ``requested`` is the set's ``view.subset`` as written (``None`` for every cell, the text ``"default"`` when the set says nothing);
    ``applied`` is the spec in effect (``None``: every cell). Only what the set's own document says is in it, never the user's kept filter.
    """
    view = document.get("view") if isinstance(document.get("view"), dict) else {}
    return {"requested": view["subset"] if "subset" in view else "default", "applied": shown.get("applied"),
            "n": shown.get("n"), "n_total": shown.get("n_total")}


def subset_not_applied(record: Dict[str, Any]) -> bool:
    """True when the set asked for a subset (an object) and the page applied something else (:func:`filter_intent.same_subset`: the one
    comparison, in the server's canonical form)."""
    return not filter_intent.same_subset(record.get("requested"), record.get("applied"))


def findings_of(record: Dict[str, Any], window: Tuple[int, int]) -> List[str]:
    """The derived findings of one tile's record (see the module's header), from its facts alone."""
    out: List[str] = []
    state = record.get("state")
    coverage = record.get("coverage") or {}
    drawn = record.get("drawn") or {}
    shown, total = coverage.get("shown"), coverage.get("total")
    notices = record.get("notices") or []
    if state not in ("error", "question", "cancelled", "timeout", "missing") and (shown == 0 or drawn.get("points") == 0):
        out.append("empty_plot")
    if state == "ready" and isinstance(shown, (int, float)) and isinstance(total, (int, float)) and total > 0 \
            and 0 < shown / total < MOSTLY_HIDDEN_BELOW:
        out.append("mostly_hidden")
    if any(n.get("reason") == "too_many_levels" or n.get("kind") in ("too_many_levels", "levels") for n in notices):
        out.append("too_many_levels")
    if state == "question" or any(n.get("origin") == "source" and n.get("kind") in _ASKS for n in notices):
        out.append("asks_first")
    rect = record.get("rect") or [0, 0, 0, 0]
    if rect[2] > 0 and rect[3] > 0 and (rect[0] < 0 or rect[1] < 0 or rect[0] + rect[2] > window[0] or rect[1] + rect[3] > window[1]):
        out.append("not_in_view")
    low_high = drawn.get("color_range")
    if low_high and low_high[0] == low_high[1]:
        out.append("single_colour")
    return out


def render_check(dataset: Union[str, "os.PathLike[str]"], document: Any, out_dir: Union[str, "os.PathLike[str]"],
                 window: Union[str, Tuple[int, int]] = DEFAULT_WINDOW, yes: bool = False, *, timeout: float = DEFAULT_TIMEOUT_S,
                 browser: Optional[str] = None, gpu: bool = False, sandbox: bool = True, config: Optional[str] = None,
                 verbose: bool = False, log: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
    """Open ``document`` (a panel set) on ``dataset`` once, at ``window``, and write ``layout.png`` and one image per open tile to ``out_dir``.

    Args:
        dataset: A ``.zarr`` directory or ``.h5ad`` file.
        document: The panel set: the document as a dict, or anything :func:`annzarro.headless.sources.resolve_panel_set` reads.
        out_dir: Where the images go (made if absent); files of the same names are replaced.
        window: ``"WIDTHxHEIGHT"`` (default 1440x900), the browser window the set opens in.
        yes: Answer yes to "Load all N cells?" questions, as ``annzarro export --yes`` does. Nothing else is answered.
        timeout: Seconds the page may take to apply the set and to settle.
        browser, gpu, sandbox, config, verbose, log: As in :func:`annzarro.export.export_panels`.

    Returns:
        ``{"window": [w, h], "layout": path, "panels": [record], "findings": [{"panel", "finding"}], "browser": {...}, "seconds": s}``;
        a record is ``{panel, type, title, state, message, image, image_rect, rect, coverage, notices, drawn, inputs, problems, findings, seconds}``.
        ``"subset"`` is ``{requested, applied, n, n_total}`` (:func:`subset_record`).

    Raises:
        InputError: No such dataset or set, or a set the page cannot apply.
        NoBrowserError: No browser found, or it did not start.
        ExportTimeout: A deadline passed.
    """
    from annzarro import export
    from annzarro.headless import browsers, panels as P
    from annzarro.headless.driver import Driver
    from annzarro.headless.sources import resolve_panel_set

    log = log or (lambda text: None)
    size = parse_window(window)
    store_path = Path(dataset).expanduser()
    if not store_path.exists():
        raise InputError(f"{dataset}: no such dataset")
    resolved = resolve_panel_set(document, str(store_path))
    for note in resolved.notes:
        log(f"Note: {note}")
    program = export.find_browser(browser)
    if program is None:
        raise NoBrowserError(browsers.no_browser_message())
    out = Path(out_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    started = time.time()

    data_dir = export._serving_dir(store_path)
    dataset_path = str(data_dir / store_path.name) if data_dir != store_path.resolve().parent else str(store_path.resolve())
    result: Dict[str, Any] = {"window": list(size), "layout": "", "panels": [], "findings": [], "browser": {}}
    with export.LocalServer(data_dir, verbose=verbose, config=config) as server:
        export.store_fingerprint(server, dataset_path, timeout)
        with Driver(program, server.root, server.token, timeout=timeout, deadline=timeout * 4 + 120, gpu=gpu, sandbox=sandbox,
                    log=log, base_window=size) as driver:
            result["browser"] = {"product": driver.product, "name": program.name}
            driver.load(dataset_path)
            # the set as the user gets it after Open: applied once, unstaged; a store that differs is the check's business, not a reason not to look
            opened = driver.open_set(resolved.document, dataset_path, allow_other_store=True, yes=yes)
            result["browser"]["webgl"] = opened.webgl.get("renderer", "")
            if opened.status not in ("success", "question"):
                raise InputError(f"The panel set could not be applied: {opened.message or opened.status}")
            tiles = list(driver.inspect())
            timed_out = ""
            try:
                driver.settle(tiles, asks_end=True)
            except ExportTimeout as exc:
                timed_out = str(exc)             # a tile that never settles is a record, not the end of the check
                log(f"Note: {exc}")
            result["subset"] = subset_record(resolved.document, driver.subset())
            records = driver.inspect(tiles)
            layout = out / "layout.png"
            export._write_atomic(layout, driver.screenshot())
            result["layout"] = str(layout)
            used: set = set()
            for index, panel_id in enumerate(tiles, 1):
                began = time.time()
                record = dict(records.get(panel_id) or {"panel": panel_id, "state": "missing"})
                record["state"] = {"pending": "timeout"}.get(record.get("state"), record.get("state"))
                if record["state"] == "timeout" and timed_out and not record.get("message"):
                    record["message"] = timed_out
                stem = unique_stem(P.slug(panel_id) or "panel", used)
                rect = record.get("rect") or [0, 0, 0, 0]
                record["image"], record["image_rect"] = None, None
                # the part of the tile that is in the window once it is scrolled to: all of it unless it is taller than the window
                shown = driver.reveal(panel_id) if rect[2] > 0 and rect[3] > 0 else None
                if shown:
                    path = out / f"{stem}.png"
                    export._write_atomic(path, driver.screenshot(tuple(shown)))
                    record["image"], record["image_rect"] = str(path), shown
                record["findings"] = findings_of(record, size)
                record["seconds"] = round(time.time() - began, 2)
                result["panels"].append(record)
                result["findings"] += [{"panel": panel_id, "finding": f} for f in record["findings"]]
                log(f"[{index}/{len(tiles)}] {_cleaned(panel_id)} ... {record['state']}" + (f" ({', '.join(record['findings'])})" if record["findings"] else ""))
            driver.reveal(None)
            if verbose:
                for text in driver.page_errors():
                    log(f"page error: {text}")
    result["seconds"] = round(time.time() - started, 2)
    return result


def _cleaned(value: Any, key: str = "") -> Any:
    """A record of the page with every string leaf cleaned (control characters out) and cut (review M6): titles, messages, labels and notice
    texts are the dataset's and the document's words. The image paths are ours and stay as they are."""
    from annzarro.agent.check import clean
    if key in ("image", "layout"):
        return value
    if isinstance(value, str):
        return clean(value)                      # MAX_CHARS (100), the design's cut for a document or dataset string
    if isinstance(value, dict):
        return {k: _cleaned(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_cleaned(v, key) for v in value]
    return value


def join_render(result: Any, rendered: Dict[str, Any]) -> None:
    """Add a :func:`render_check` result to a :class:`annzarro.agent.check.CheckResult`: its records and its findings.

    Each tile's record goes into ``result.panels``. Each derived finding becomes a finding of the check (``FINDING_LEVELS``), and a tile
    that did not end ``ready`` an error ``panel_not_ready`` (its state in ``value``; the app's own words stay in the record's
    ``message``, never in a finding's). ``result.render`` keeps the window, the layout image and the browser.
    """
    from annzarro.agent.check import finding, pointer
    result.panels = [_cleaned(record) for record in rendered.get("panels") or []]
    result.tiers.append(3)
    result.render = {k: (_cleaned(rendered.get(k)) if k == "subset" else rendered.get(k)) for k in ("window", "layout", "browser", "seconds", "subset")}
    if isinstance(rendered.get("subset"), dict) and subset_not_applied(rendered["subset"]):
        level, code, message, hint = SUBSET_FINDING
        result.add(finding(level, code, message, path=pointer("view", "subset"), hint=hint))
    for record in result.panels:
        panel = record.get("panel")
        path = pointer("view", "layout", "panelConfigs", panel)
        state = record.get("state")
        if state != "ready":
            not_ready = _BY_CODE["panel_not_ready"]
            result.add(finding(not_ready.level, not_ready.code, not_ready.message, panel=panel, path=path, value=state, has_value=True,
                               hint=not_ready.hint))
        for name in record.get("findings") or []:
            message, hint = _FINDING_TEXT[name]
            result.add(finding(FINDING_LEVELS[name], name, message, panel=panel, path=path, hint=hint))
