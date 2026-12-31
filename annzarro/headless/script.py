"""The Python file that makes one plot again: what "Copy Python" and "Save Python" give.

The file holds the view itself, cut to the plot and the panels it reads, and calls :func:`annzarro.export.export_panels`,
so the picture is the one the plot's Export button gives. It is the one generator: the Export options of a plot and
"Drawn for you" both use it, and the two lines an agent is told are its call (:func:`call`).

Every text that comes from the dataset or the user goes into the file through :func:`ascii`, so the file is plain ASCII
and no name, whatever it holds, ends a string early.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Dict, Optional

from annzarro.headless import panels as P
from annzarro.headless.errors import InputError

__all__ = ["call", "cut_view", "export_script", "NO_PATH", "WEB_ADDRESS"]

#: What the script stops with when it holds no path.
NO_PATH = "Put the path of the dataset on the computer this runs on."
WEB_ADDRESS = "The export does not read a dataset at a web address yet. " + NO_PATH

_TILE_ID = re.compile(r"[\w.-]+")


def call(dataset: str, view: str, panel: str, fmt: str, more=(), quote: Callable[[str], str] = ascii) -> str:
    """The ``export_panels(...)`` call. ``dataset`` and ``view`` are Python expressions; ``more`` are ``name=value``."""
    args = [f"panels=[{quote(panel)}]", f"formats=({quote(fmt)},)", *more]
    return f"export_panels({dataset}, {view}, " + ", ".join(args) + ")"


def _node_of(hierarchy: Any, tile: str) -> Optional[Dict[str, Any]]:
    work = list(hierarchy) if isinstance(hierarchy, list) else [hierarchy]
    while work:
        node = work.pop()
        if not isinstance(node, dict):
            continue
        if node.get("type") == "tile" and node.get("id") == tile:
            return {k: v for k, v in node.items() if k not in ("width", "height")}
        work.extend(node.get("children") or [])
    return None


def cut_view(view: Dict[str, Any], panel: str) -> Dict[str, Any]:
    """``view`` with the plot ``panel`` and the panels it reads, directly or through another one, and no other.

    The plot is the only tile; what it reads comes along as closed panels. The store loses its path on the machine
    that saved it (the export compares cells and genes, not paths).

    Raises:
        InputError: The view has no such plot.
    """
    layout = view.get("layout") if isinstance(view, dict) else None
    configs = layout.get("panelConfigs") if isinstance(layout, dict) else None
    if not isinstance(configs, dict) or not isinstance(configs.get(panel), dict):
        raise InputError(f"The view has no panel {panel!r}.")
    if not _TILE_ID.fullmatch(panel) or P.panel_type(panel) not in P.EXPORTABLE_TYPES:
        raise InputError(f"{panel!r} is not a plot that can be exported.")
    ids = [i for i in configs if isinstance(i, str)]
    reads = P._uses(configs, ids, ids)          # the reader of references that ``annzarro export --list`` has
    wanted = [panel]
    for one in wanted:                          # grows while it is walked
        wanted.extend(i for i in reads.get(one, ()) if i not in wanted)
    node = _node_of(layout.get("hierarchy"), panel)
    control = layout.get("controlState") if isinstance(layout.get("controlState"), dict) else {}
    out = dict(view)
    out["layout"] = {**layout, "hierarchy": [node] if node else [],
                     "controlState": {i: control[i] for i in wanted if i in control},
                     "panelConfigs": {i: configs[i] for i in wanted if isinstance(configs.get(i), dict)}}
    store = view.get("store")
    if isinstance(store, dict):
        store = {k: v for k, v in store.items() if k != "abs"}
        path = store.get("path")
        if isinstance(path, str) and (path.startswith(("/", "\\", "~")) or "://" in path or path[1:3] in (":\\", ":/")):
            store["path"] = re.split(r"[\\/]", path.rstrip("\\/"))[-1]
        out["store"] = store
    return out


def export_script(view: Dict[str, Any], panel: str, *, dataset: Optional[str] = None, web_address: bool = False,
                  width: Optional[int] = None, height: Optional[int] = None, scale: Optional[float] = None,
                  background: Optional[str] = None, fmt: str = "png") -> str:
    """The script for the plot ``panel`` of ``view``.

    Args:
        view: A view, as a panel set holds it under ``view``.
        panel: The plot's tile id.
        dataset: The dataset's path, only where the reader may be shown it; None and the script asks for it.
        web_address: The dataset is at a web address, which the export does not read.
        width, height, scale, background: The Export settings; None leaves the panel's own.

    Raises:
        InputError: No such plot, or a size the export does not take.
    """
    from annzarro import __version__
    P.ExportOptions(width=width, height=height, scale=scale, background=background)
    fmt = P.parse_formats(fmt)[0]
    document = json.dumps({"name": "figure", "view": cut_view(view, panel)}, separators=(",", ":"))
    more = [f"{name}={value!r}" for name, value in (("width", width), ("height", height), ("scale", scale),
                                                     ("background", background)) if value is not None]
    more += ['out="figures"', "yes=True"]
    stop = WEB_ADDRESS if web_address else NO_PATH
    return "\n".join([
        f'# AnnZarro {__version__}. Needs: pip install "annzarro=={__version__}", and Chrome, Chromium or Edge.',
        "import json",
        "",
        "from annzarro import export_panels",
        "",
        f"DATASET = {ascii(dataset if dataset and not web_address else '')}"
        "  # where the dataset is on the computer this runs on",
        "if not DATASET:",
        f"    raise SystemExit({ascii(stop)})",
        f"VIEW = json.loads({ascii(document)})  # this plot's view",
        "# yes=True: a view that loads many cells is loaded without the question, as it was when this was written",
        "result = " + call("DATASET", "VIEW", panel, fmt, more),
        'print(*[written.path for written in result.written], sep="\\n")',
        "if result.failed:",
        '    raise SystemExit("\\n".join(failed["reason"] for failed in result.failed))',
        ""])
