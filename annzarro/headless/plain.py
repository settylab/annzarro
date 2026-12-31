"""The short Python file that draws one Cell Plot or Gene Plot with matplotlib, without AnnZarro ("Save plain Python").

The page sends what it drew (colors, names, sizes, titles); the settings of the panel say where the values are; the store's
metadata says how they are stored. The file reads only what the plot uses.

Somebody runs this file, and its names come from a dataset or were typed by a person. Every one of them goes in through
:func:`literal` and nowhere else: not into a comment, not into a file name. matplotlib gets every text with math off, and
the legend gets numbers as labels, the names set after (it leaves out a label that begins with "_").
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Mapping, Optional

from annzarro.headless import panels as P
from annzarro.headless.errors import InputError

__all__ = ["NoPlainScript", "literal", "plain_script", "sample_note"]

#: The versions the script was run with (annzarro/tests and by hand).
TRIED = "Python 3.11; matplotlib 3.7 and 3.11; anndata 0.12; zarr 2.18 and 3.1; h5py 3.15; numpy 1.26 and 2.4; pandas 2.3"
#: More groups than this and the page draws them in color groups (static/js/utils/categories.js GROUP_COLOURS).
MAX_GROUPS = 64
MISSING_FILE = "The dataset was not found. Put its path in the line DATASET = ... at the top of this file."

_PANEL = re.compile(r"[\w-]+", re.ASCII)     # a file is named after it
_COLOR = re.compile(r"#([0-9a-fA-F]{3}){1,2}|rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(,\s*[\d.]+\s*)?\)")


class NoPlainScript(InputError):
    """This plot cannot be written; the message is the reason, a sentence for the page."""


def literal(value: Any) -> str:
    """``value`` as Python source: plain values only, the file stays ASCII, and no text ends its string or its line."""
    if value is None or isinstance(value, bool):
        return repr(value)
    if isinstance(value, str):
        return ascii(str(value))
    if isinstance(value, int):
        return repr(int(value))
    if isinstance(value, float):
        number = float(value)
        return repr(number) if math.isfinite(number) else f'float("{number}")'
    if isinstance(value, (list, tuple)):
        inner = ", ".join(literal(v) for v in value)
        return f"[{inner}]" if isinstance(value, list) else f"({inner}{',' if len(value) == 1 else ''})"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{literal(k)}: {literal(v)}" for k, v in value.items()) + "}"
    raise TypeError(f"not a plain value: {type(value).__name__}")


def _color(value: Any) -> str:
    found = _COLOR.fullmatch(value) if isinstance(value, str) else None
    if not found:
        raise NoPlainScript("a color of this plot is not one the file can hold")
    if found.group(2) is None:
        return value
    return "#" + "".join(f"{min(255, round(float(found.group(i)))):02x}" for i in (2, 3, 4))


def _number(value: Any, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise InputError("the drawn plot's numbers are out of range")
    return float(value)


def _axes(drawn: Mapping) -> List[str]:
    """The lines for a zoomed or flipped plot: the ranges as the page keeps them (high first on a flipped axis), else the axis turned."""
    ranges = drawn.get("ranges") or {}
    if not isinstance(ranges, dict):
        raise InputError("the ranges of the drawn plot are not ranges")
    out = []
    for name, flip in (("x", drawn.get("flipX")), ("y", drawn.get("flipY"))):
        ends = ranges.get(name)
        if ends is not None:
            if not isinstance(ends, list) or len(ends) != 2:
                raise InputError("a range of the drawn plot is not one")
            out.append(f"ax.set_{name}lim({literal(_number(ends[0], -1e308, 1e308))}, {literal(_number(ends[1], -1e308, 1e308))})")
        elif flip:
            out.append(f"ax.invert_{name}axis()")
    return out


def _ring(ring: Any, cell: str) -> List:
    """The settings of the ring around the focused cell, as the page draws it."""
    if not isinstance(ring, dict):
        raise InputError("the ring of the drawn plot is not one")
    style = {"color": "none" if ring.get("color") is None else _color(ring["color"]), "edgecolors": _color(ring.get("edge")),
             "linewidths": round(_number(ring.get("width"), 0, 100) * 0.72, 3), "alpha": round(_number(ring.get("opacity"), 0, 1), 3)}
    return [("FOCUS", _text(cell)), ("RING_SIZE", round(_number(ring.get("size"), 0, 4000), 3)), ("RING", style)]


def _plain_number(name: str) -> bool:
    """Whether the number a group is named after is written the same by the page and by Python."""
    try:
        value = float(name)
    except ValueError:
        return True
    return value == 0 or 1e-4 <= abs(value) < 1e16


def _text(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > 2000:
        raise InputError("a text of the drawn plot is not a text")
    return value


#: The two plots this file can write: what a point is, its table, embeddings and pairs, and what a layer is read along.
PLOTS = {
    "cell-plot": {"title": "Cell Plot", "one": "cell", "table": "obs", "embed": "obsm", "pairs": "obsp", "count": "n_obs",
                  "across": "gene", "focus": "focusedCell", "along": "focusedGene"},
    "gene-plot": {"title": "Gene Plot", "one": "gene", "table": "var", "embed": "varm", "pairs": "varp", "count": "n_vars",
                  "across": "cell", "focus": "focusedGene", "along": "focusedCell"},
}
_WORDS = {"obsp": "a cell-by-cell matrix", "gene-score": "a gene signature", "cell-group": "a cell grouping", "table": "a table",
          "group-stat": "group statistics", "table-stat": "statistics of a table"}


def _source(ref: Any, what: str, structure: Mapping, plot: Mapping, constants: Mapping) -> Dict[str, Any]:
    """Where the values of ``ref`` (the panel's x, y or color) are: ``{"kind": "table"|"embed"|"layer"|"pairs", ...}``."""
    kind, key, column = ((ref.get(name) for name in ("type", "key", "column")) if isinstance(ref, dict) else (None, None, None))
    noun = "cell" if plot["one"] == "cell" else "gene"
    if kind == plot["table"]:
        found = next((c for c in structure[kind]["columns"] if c.get("name") == key), None)
        if found is None:
            raise NoPlainScript(f"the {what} is a {noun} column the file cannot read")
        if found.get("kind") == "bool":
            raise NoPlainScript(f"the {what} is a true/false column")
        if what.endswith("axis") and found.get("kind") not in ("integer", "float"):
            raise NoPlainScript(f"the {what} is a column of groups")
        return {"kind": "table", "table": kind, "key": key, "found": found}
    if kind == plot["embed"]:
        slot = next((s for s in structure[kind]["items"] if s.get("name") == key), None)
        index = str(column)
        if slot is None or slot.get("encoding") != "array" or not index.isdigit():
            raise NoPlainScript(f"the {what} is an embedding that is not stored as a plain array")
        return {"kind": "embed", "slot": kind, "key": key, "column": int(index)}
    # an unlocked source follows the focused gene or cell, whatever column the panel last stored
    if kind == "layer" or kind == plot["pairs"] == "varp":
        if kind == "layer":
            entry = structure["X"] if key == "X" else next((s for s in structure["layers"]["items"] if s.get("name") == key), None)
            focus = constants.get(plot["along"])
        else:       # a gene-by-gene matrix: the row of the focused gene, which is a point of this plot
            entry = next((s for s in structure[kind]["items"] if s.get("name") == key), None)
            focus = constants.get(plot["focus"])
        stored = (entry or {}).get("encoding")
        name = column if ref.get("locked") else focus or column
        if stored not in ("array", "csr_matrix", "csc_matrix") or not name:
            raise NoPlainScript(f"the {what} is a matrix the file cannot read")
        return {"kind": "layer" if kind == "layer" else "pairs", "key": key, "stored": stored, "name": str(name)}
    raise NoPlainScript(f"the {what} comes from {_WORDS.get(kind, 'a source the file does not know')}")


def _read(source: Dict[str, Any], plot: Mapping) -> str:
    """The expression that reads the values of ``source`` for every point."""
    if source["kind"] == "table":
        return f'read_elem(data[{literal(source["table"])}][{literal(source["key"])}])'
    if source["kind"] == "embed":
        return f'data[{literal(source["slot"])}][{literal(source["key"])}][:, {literal(source["column"])}]'
    if source["kind"] == "pairs":
        return f'{source["function"]}(data["varp"][{literal(source["key"])}], {literal(source["name"])})'
    where = 'data["X"]' if source["key"] == "X" else f'data["layers"][{literal(source["key"])}]'
    return f"{source['function']}({where}, {literal(source['name'])})"


def _readers(sources: List[Dict[str, Any]], plot: Mapping) -> Dict[str, str]:
    """The reader functions the sources need, by name; each source is told the name of its own.

    Matrices stored in different ways are read differently: the second such function is ``..._2``.
    """
    out: Dict[str, str] = {}
    for source in sources:
        text = _reader(source, plot)
        base = name = text.split("def ", 1)[1].split("(", 1)[0]
        number = 1
        while name in out and out[name] != text.replace(f"def {base}(", f"def {name}("):
            number += 1
            name = f"{base}_{number}"
        out[name] = text.replace(f"def {base}(", f"def {name}(")
        source["function"] = name
    return out


#: One line of a matrix. ``{along}`` is what is returned (the points), ``{pick}`` the one that is picked.
WHOLE = '''
def {function}(x, {pick}):
    \"\"\"One {pick} of a matrix that is stored whole.\"\"\"
    return np.asarray(x[{index}], dtype=float)
'''
ONE_RUN = '''
def {function}(x, {pick}):
    \"\"\"One {pick} of a sparse matrix stored by {pick}s: only that {pick} is read.\"\"\"
    j = {pick}_number({pick})
    values = np.zeros(x.attrs["shape"][{axis}])
    part = slice(x["indptr"][j], x["indptr"][j + 1])
    values[x["indices"][part]] = x["data"][part]
    return values
'''
SCAN = '''
def {function}(x, {pick}):
    \"\"\"One {pick} of a sparse matrix stored by {other}s, read 20,000 {other}s at a time.\"\"\"
    j, ends = {pick}_number({pick}), x["indptr"][:]
    values = np.zeros(len(ends) - 1)
    for first in range(0, len(values), 20000):
        low, high = ends[first], ends[min(first + 20000, len(values))]
        here = np.flatnonzero(x["indices"][low:high] == j)
        values[np.searchsorted(ends, low + here, side="right") - 1] = x["data"][low:high][here]
    return values
'''


def _reader(source: Dict[str, Any], plot: Mapping) -> str:
    """The function that reads ``source`` out of a matrix, for the way it is stored."""
    if source["kind"] == "pairs":       # a row of a gene-by-gene matrix
        function, pick, other, row = "pair_values", "gene", "gene", True
    else:                               # cells are the rows of X and of a layer
        pick = plot["across"]
        function, other, row = f"{pick}_values", plot["one"], pick == "cell"
    words = {"function": function, "pick": pick, "other": other}
    if source["stored"] == "array":
        index = f"{pick}_number({pick}), :" if row else f":, {pick}_number({pick})"
        return WHOLE.format(index=index, **words)
    if (source["stored"] == "csr_matrix") == row:       # stored along what is picked
        return ONE_RUN.format(axis=1 if row else 0, **words)
    return SCAN.format(**words)


NUMBER = '''
def {name}_number({name}):
    names = read_elem(data["{table}"][data["{table}"].attrs["_index"]])
    found = np.flatnonzero(np.asarray(names, dtype=object) == {name})
    if not len(found):
        raise SystemExit(f"The data has no {name} {{{name}!r}}.")
    return found[0]
'''
SAMPLE = '''
def sample(cells, size, seed, part):
    """The cells AnnZarro's sample holds: a fixed rule of the row number, the same on every computer."""
    def mix(z):
        z = z + np.uint64(0x9E3779B97F4A7C15)
        z = (z ^ (z >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
        z = (z ^ (z >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
        return z ^ (z >> np.uint64(31))
    keys = mix(np.arange(cells, dtype=np.uint64) ^ mix(np.array([seed], dtype=np.uint64)))
    return np.sort(np.argsort(keys)[part * size:(part + 1) * size])
'''


def _subset(view: Mapping, cells: int) -> Optional[Dict[str, int]]:
    """The sample the view draws, or None where it draws every cell."""
    spec = view.get("subset")
    if spec is None:
        return None
    if not isinstance(spec, dict) or spec.get("where") or spec.get("balance"):
        raise NoPlainScript("the cells shown are filtered or balanced")
    size, seed, part = spec.get("n"), spec.get("seed", 0), spec.get("part", 0)
    if not all(isinstance(v, int) and v >= 0 for v in (seed, part)) or not (size is None or isinstance(size, int) and size > 0):
        raise InputError("the sample of the view is not one")
    return None if size is None or size >= cells else {"size": size, "seed": seed, "part": part}


def sample_note(view: Mapping, cells: int) -> str:
    """The sentence for the page where the figure shows a sample, else nothing."""
    shown = _subset(view, cells)
    return f"The figure shows a sample of {shown['size']:,} of {cells:,} cells; the script takes the same ones." if shown else ""


def require_said(drawn: Mapping, *holds: str) -> None:
    """The line beside the buttons says that the file names genes and groups ("shown"), and which cell or focused gene besides: no
    file is written that names more than the line said."""
    told = drawn.get("told") if isinstance(drawn.get("told"), list) else []
    if not {"shown", *holds} <= {t for t in told if isinstance(t, str)}:
        raise NoPlainScript("the line beside the buttons did not yet say every name the file would hold; press the button again")


def plain_script(view: Dict[str, Any], panel: str, drawn: Dict[str, Any], *, structure: Mapping, dataset: str, hdf5: bool,
                 version: str) -> str:
    """The file for the Cell Plot or Gene Plot ``panel``.

    Args:
        view: The view the plot's figure records.
        panel: The plot's tile id.
        drawn: What the page drew: titles, size, groups or color scale (static/js/utils/plain-python.js).
        structure: ``dataset_info.read_info(...)["structure"]`` of the dataset.
        dataset: What stands in ``DATASET``: its path where the reader may be shown it, else its name alone.
        hdf5: The dataset is an .h5ad file.
        version: AnnZarro's.

    Raises:
        NoPlainScript: This plot cannot be written; the message says why.
        InputError: The request is not one the page sends.
    """
    layout = view.get("layout") if isinstance(view, dict) else None
    configs = layout.get("panelConfigs") if isinstance(layout, dict) else None
    settings = configs.get(panel) if isinstance(configs, dict) else None
    if not isinstance(settings, dict) or not _PANEL.fullmatch(panel):
        raise InputError("the view has no such panel")
    if P.panel_type(panel) == "cell-gene":      # dots and heatmap: a module of their own (it takes the helpers from here)
        from annzarro.headless.plain_matrix import matrix_script
        return matrix_script(view, panel, settings, drawn, structure=structure, dataset=dataset, hdf5=hdf5, version=version)
    if P.panel_type(panel) == "cell-count":
        from annzarro.headless.plain_counts import counts_script
        return counts_script(view, panel, settings, drawn, structure=structure, dataset=dataset, hdf5=hdf5, version=version)
    plot = PLOTS.get(P.panel_type(panel))
    if plot is None:
        raise NoPlainScript("only a Cell Plot or a Gene Plot can be written so far")
    if drawn.get("threeD"):
        raise NoPlainScript("this is a 3D plot")
    if settings.get("tableFilter") not in (None, "", "none"):
        raise NoPlainScript(f"a table filters the {plot['one']}s")
    if settings.get("hideOutliers"):
        raise NoPlainScript(f"{plot['one']}s outside the color range are left out")

    constants = view.get("constants") if isinstance(view.get("constants"), dict) else {}
    color_ref = settings.get("color") if isinstance(settings.get("color"), dict) else {}
    count = structure[plot["count"]]
    x = _source(settings.get("x"), "x axis", structure, plot, constants)
    y = _source(settings.get("y"), "y axis", structure, plot, constants)
    color = None if color_ref.get("type") in (None, "", "none") else _source(color_ref, "color", structure, plot, constants)
    shown = _subset(view, count) if plot["one"] == "cell" else None      # a sample is one of cells: a Gene Plot draws every gene
    matrices = [s for s in (x, y, color) if s and s["kind"] in ("layer", "pairs")]
    readers = _readers(matrices, plot)
    groups, numeric = drawn.get("groups"), drawn.get("numeric")
    size = _number(drawn.get("size"), 0, 1000)
    width, height = int(_number(drawn.get("width"), 50, 20000)), int(_number(drawn.get("height"), 50, 20000))
    top: List = [("DATASET", dataset), ("OUTPUT", f"{panel}.png")]
    settings_lines: List = [
        ("X_TITLE", _text(drawn.get("xTitle"))), ("Y_TITLE", _text(drawn.get("yTitle"))),
        ("POINT_SIZE", round(size, 3)),
        ("OPACITY", round(_number(drawn.get("opacity"), 0, 1), 3)),
        ("WIDTH", width), ("HEIGHT", height),
        ("SCALE", _number(drawn.get("scale"), 0.1, 20)),
        (f"N_{plot['one'].upper()}S", count),
    ]
    body: List[str] = []
    if shown:
        body.append(f"shown = sample(n_cells, {literal(shown['size'])}, {literal(shown['seed'])}, {literal(shown['part'])})")
    else:
        body.append(f"shown = np.arange(n_{plot['one']}s)")
    for name, source in (("x", x), ("y", y)):
        body.append(f"{name} = np.asarray(pd.Series({_read(source, plot)}), dtype=float)[shown]")

    if color is None:
        settings_lines.append(("COLOR", _color(drawn.get("color"))))
        body += ["", "fig, ax = figure()",
                 "ax.scatter(x, y, s=(POINT_SIZE * 0.72) ** 2, color=COLOR, alpha=OPACITY, linewidths=0)"]
    elif numeric is not None:
        if not isinstance(numeric, dict) or not isinstance(numeric.get("scale"), list) or not 2 <= len(numeric["scale"]) <= 1024:
            raise InputError("the color scale of the drawn plot is not one")
        stops = [(round(_number(t, 0, 1), 6), _color(c)) for t, c in numeric["scale"]]
        settings_lines += [("COLOR_TITLE", _text(drawn.get("colorTitle"))), ("COLOR_SCALE", stops),
                           ("COLOR_MIN", _number(numeric.get("min"), -1e308, 1e308)),
                           ("COLOR_MAX", _number(numeric.get("max"), -1e308, 1e308))]
        body.append(f"c = np.asarray(pd.Series({_read(color, plot)}), dtype=float)[shown]")
        log = color_ref.get("log")
        if log:       # as on the page: log10, a value at or below the floor at the floor
            floor = color_ref.get("logFloor")
            body.append(f"floor = {literal(_number(floor, 0, 1e308))}" if isinstance(floor, (int, float)) and floor > 0
                        else "floor = c[c > 0].min() if (c > 0).any() else np.nan")
            body.append("c = np.log10(np.where(np.isfinite(c) & np.isfinite(floor), np.fmax(c, floor), np.nan))")
        else:
            body.append("c = np.where(np.isfinite(c), c, np.nan)      # as on the page: what is not finite is no value")
        if settings.get("hideNaN"):
            body.append("every = np.c_[x, y]      # the page frames the cells it takes away, too".replace("cells", plot["one"] + "s"))
            body.append("x, y, c = x[~np.isnan(c)], y[~np.isnan(c)], c[~np.isnan(c)]")
        if numeric.get("order") in ("abs", "value"):     # the strongest colors on top, as on the page
            key = "np.abs(c)" if numeric["order"] == "abs" else "np.clip(c, COLOR_MIN, COLOR_MAX)"
            body.append(f"order = np.argsort(np.nan_to_num({key}, nan=-np.inf), kind=\"stable\")")
            body.append("x, y, c = x[order], y[order], c[order]")
        body += ["", "fig, ax = figure()",
                 'scale = LinearSegmentedColormap.from_list("page", COLOR_SCALE).with_extremes(bad="#444444")',
                 "points = ax.scatter(x, y, s=(POINT_SIZE * 0.72) ** 2, c=c, cmap=scale, vmin=COLOR_MIN, vmax=COLOR_MAX,",
                 "                    alpha=OPACITY, linewidths=0, plotnonfinite=True)",
                 *(["bar = fig.colorbar(points, ax=ax, label=COLOR_TITLE)"] if drawn.get("colorbar", True) else []),
                 *(["bar.set_ticks(TICKS, labels=TICK_LABELS)"] if log and drawn.get("colorbar", True) and numeric.get("ticks") else [])]
        if settings.get("hideNaN"):
            body += ["ax.update_datalim(every[np.isfinite(every).all(1)])", "ax.autoscale_view()"]
        if log and numeric.get("ticks"):
            ticks = numeric["ticks"]
            if not isinstance(ticks, list) or not all(isinstance(t, list) and len(t) == 2 for t in ticks) or len(ticks) > 100:
                raise InputError("the ticks of the color bar are not ticks")
            settings_lines += [("TICKS", [_number(at, -1e308, 1e308) for at, _ in ticks]), ("TICK_LABELS", [_text(t) for _, t in ticks])]
    else:
        if color["kind"] != "table" or not isinstance(groups, list):
            raise NoPlainScript("its colors are not ones the file can draw")
        if len(groups) > MAX_GROUPS:
            raise NoPlainScript(f"it has more than {MAX_GROUPS} groups")
        if not all(isinstance(g, dict) for g in groups):
            raise InputError("the groups of the drawn plot are not groups")
        column = color["found"]
        if column.get("kind") == "categorical" and column.get("categories", 0) > MAX_GROUPS:     # the page joins them into colors
            raise NoPlainScript(f"it has more than {MAX_GROUPS} groups")
        named = {_text(g.get("name")): _color(g.get("color")) for g in groups if not g.get("hidden") and not g.get("missing")}
        if str(column.get("dtype", "")).startswith(("float", "int", "uint")):     # the page and Python spell such numbers apart
            if any(not _plain_number(name) for name in named):
                raise NoPlainScript("a group's name is a very large or very small number")
        missing = next((g for g in groups if g.get("missing")), None)
        others = int(_number(drawn.get("others"), 0, 1e12))
        settings_lines += [
            ("COLOR_TITLE", _text(drawn.get("colorTitle"))),
            ("COLORS", named),
            ("N_OTHER_GROUPS", others),
            ("NO_VALUE", None if missing is None or missing.get("hidden") else (_text(missing.get("name")), _color(missing.get("color")))),
            ("LEGEND", bool(drawn.get("legend", True))),
        ]
        body += ADD_LEGEND.strip("\n").split("\n") + [""]
        body += GROUPS.format(read=_read(color, plot), column="COLOR_TITLE").strip("\n").split("\n")
        if drawn.get("someHidden") or settings.get("hideNaN"):      # the page's frame is that of all points, hidden ones too
            body += ["ax.update_datalim(np.c_[x, y][np.isfinite(x) & np.isfinite(y)])", "ax.autoscale_view()"]

    ring, focus = drawn.get("ring"), constants.get(plot["focus"])
    named = ring is not None and isinstance(focus, str) and bool(focus)
    holds = {name for name, held in (("focused", named), ("values", plot["one"] == "gene" and any(s["kind"] == "layer" for s in matrices)))
             if held}
    require_said(drawn, *holds)
    if named:      # only then does the file name the focused cell or gene
        settings_lines += _ring(ring, focus)
        at = next(i for i, line in enumerate(body) if line.startswith("y = ")) + 1
        body[at - 2:at] = [line.removesuffix("[shown]") for line in body[at - 2:at]]
        body[at:at] = RING_FIND.format(one=plot["one"], table=plot["table"]).strip("\n").split("\n")
        body.append("ax.scatter(*ring, s=(RING_SIZE * 0.72) ** 2, zorder=3, **RING)")
    else:
        ring = None

    lines = [f'"""{plot["title"]}, made by AnnZarro {version}. Needs no AnnZarro; edit freely."""',
             f"# Tried with {TRIED}."]
    if shown:
        lines.append(f"# The figure shows a sample: {shown['size']:,} of {count:,} cells. The same cells are taken only while the count is the same.")
    lines += ["import os", "import warnings", "",
              *(["import h5py"] if hdf5 else []), "import matplotlib.pyplot as plt", "import numpy as np", "import pandas as pd",
              *([] if hdf5 else ["import zarr"]), "from anndata.io import read_elem"]
    if numeric is not None and color is not None:
        lines.append("from matplotlib.colors import LinearSegmentedColormap")
    lines.append("")
    lines += [f"{name} = {literal(value)}" for name, value in top + settings_lines]
    lines += ["", "if not os.path.exists(DATASET):", f"    raise SystemExit({literal(MISSING_FILE)})",
              'data = h5py.File(DATASET, "r")' if hdf5 else 'data = zarr.open(DATASET, mode="r")']
    for name in sorted({"gene" if s["kind"] == "pairs" else plot["across"] for s in matrices}):
        lines += ["", NUMBER.format(name=name, table="var" if name == "gene" else "obs").rstrip("\n")]
    for function in sorted(readers):
        lines += ["", readers[function].rstrip("\n")]
    if shown:
        lines += ["", SAMPLE.rstrip("\n")]
    lines += ["", FIGURE.rstrip("\n"), "",
              'n_ITEMS = len(read_elem(data["TABLE"][data["TABLE"].attrs["_index"]]))'.replace("ITEMS", plot["one"] + "s").replace("TABLE", plot["table"]),
              f"if n_{plot['one']}s != N_{plot['one'].upper()}S:",
              '    warnings.warn(f"The data has {n_ITEMS:,} ITEMS, {N_UPPER:,} when this was written."'
              .replace("ITEMS", plot["one"] + "s").replace("N_UPPER", f"N_{plot['one'].upper()}S")
              + (' " The sample is not the cells the figure showed."' if shown else "") + ")"]
    lines += body
    equal = ['ax.set_aspect("equal", adjustable="datalim")'] if drawn.get("equal") else []
    if drawn.get("grid") is False:
        equal.append("ax.grid(False)")
    if drawn.get("zeroLines"):
        equal += ['ax.axhline(0, color="#999999", linewidth=0.7, zorder=0)', 'ax.axvline(0, color="#999999", linewidth=0.7, zorder=0)']
    if drawn.get("axisLines") is False:
        equal.append('ax.spines[["left", "bottom"]].set_visible(False)')
    if drawn.get("tickLabels") is False:
        equal.append("ax.tick_params(labelbottom=False, labelleft=False)")
    if drawn.get("tickMarks") is False:
        equal.append("ax.tick_params(length=0)")
    lines += ["ax.set_xlabel(X_TITLE)", "ax.set_ylabel(Y_TITLE)", *equal, *_axes(drawn),
              "fig.savefig(OUTPUT, dpi=100 * SCALE" + (", transparent=True)" if drawn.get("transparent") else ")"), ""]
    return "\n".join(lines)


RING_FIND = '''
focus = np.flatnonzero(np.asarray(read_elem(data["{table}"][data["{table}"].attrs["_index"]]), dtype=object) == FOCUS)
if not len(focus):
    warnings.warn(f"The data has no {one} {{FOCUS!r}}: no ring.")
focus = focus[np.argsort(~np.isin(focus, shown), kind="stable")][:1]      # of two of a name the page takes the first it shows
ring = x[focus], y[focus]       # taken from all {one}s: the focused one is ringed also when a sample leaves it out
x, y = x[shown], y[shown]
'''

#: The one way a file writes a legend: numbers as labels first and the names set after, so no name is left out (matplotlib before 3.10
#: drops a label that begins with "_") and two that read alike stay two.
ADD_LEGEND = '''
def add_legend(owner, handles, names, **how):
    legend = owner.legend(handles, [str(k) for k in range(len(handles))], **how)
    for text, name in zip(legend.get_texts(), names):              # a name set afterwards is kept whatever it begins with
        text.set_text(name)
    return legend
'''

FIGURE = '''
def figure():
    plt.rcParams.update({"text.parse_math": False, "font.size": 9})     # a name with $ in it is not a formula
    fig, ax = plt.subplots(figsize=(WIDTH / 100, HEIGHT / 100), layout="constrained")
    ax.grid(color="#eeeeee")
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    return fig, ax
'''

GROUPS = '''
values = pd.Categorical({read})[shown]
# names as the page writes them: 1.0 is "1"; a category that is empty or "nan" is no value there
names = [str(c).lower() if isinstance(c, (bool, np.bool_)) else str(int(c)) if isinstance(c, (float, np.floating)) and float(c).is_integer()
         else str(c) for c in values.categories]
blank = [code for code, name in enumerate(names) if name == "" or name.lower() == "nan"]
codes = np.where(np.isin(values.codes, blank), -1, values.codes)
present = [name for code, name in enumerate(names) if (codes == code).any()]
gone = [name for name in COLORS if name not in names]
others = [name for name in present if name not in COLORS]
if gone:
    warnings.warn(f"These groups are not in the data any more: {{gone}}")
if len(others) != N_OTHER_GROUPS:
    warnings.warn(f"{{N_OTHER_GROUPS}} other groups then, {{len(others)}} now. They are not drawn.")

fig, ax = figure()
entries = []                                                          # (points, name) in the legend's order
for name, color in COLORS.items():
    here = codes == (names.index(name) if name in names else -2)
    entries.append((ax.scatter(x[here], y[here], s=(POINT_SIZE * 0.72) ** 2, color=color, alpha=OPACITY, linewidths=0), name))
if NO_VALUE:
    here = codes < 0
    points = ax.scatter(x[here], y[here], s=(POINT_SIZE * 0.72) ** 2, color=NO_VALUE[1], alpha=OPACITY, linewidths=0, zorder=0.9)
    entries.append((points, NO_VALUE[0]))
if LEGEND and entries:
    legend = add_legend(fig, [points for points, _ in entries], [name for _, name in entries], title=COLOR_TITLE,
                        loc="outside right center", frameon=False, markerscale=10 / max(POINT_SIZE, 1),
                        ncols=1 + (len(entries) - 1) // 25)
    over = legend.get_window_extent().width - 0.35 * fig.bbox.width
    if over > 0:        # long names: the figure grows to the right, so that the plot keeps its room
        fig.set_size_inches(fig.get_figwidth() + over / fig.dpi, fig.get_figheight())
'''
