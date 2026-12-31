"""The short matplotlib file of a Cell Count Plot: bars, a histogram or a heatmap (:mod:`annzarro.headless.plain` has the rules).

The page sends the levels in the order it drew them, their labels and colors, and the titles (static/js/utils/plain-count-facts.js).
The counts and the bin edges are not sent: the script computes them from the data, as the page does.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping

from annzarro.headless.errors import InputError
from annzarro.headless.plain import (ADD_LEGEND, MISSING_FILE, SAMPLE, TRIED, NoPlainScript, _color, _number, _plain_number, _subset,
                                     _text, literal, require_said)

__all__ = ["counts_script"]

MAX_LEVELS, MAX_BINS = 100, 2000

COLUMN = '''
def column(name):
    """A cell column as it is stored, for the cells of the figure."""
    if name not in data["obs"]:
        raise SystemExit(f"The data has no cell column {name!r}.")
    return pd.Series(read_elem(data["obs"][name]))
'''

CODES = '''
def codes(name, levels, had, other=None, *beside):
    """For each cell the place of its value among ``levels`` (text; None for the cells without one), or -1.

    At the place ``other`` stands "every value but those named in ``levels``"; a cell without a value is not one of them.
    A level the data has no more is taken out of ``levels`` and of the lists ``beside`` it, so that it gets no empty bar.
    """
    values = column(name)
    has = values.cat.categories if isinstance(values.dtype, pd.CategoricalDtype) else values.dropna().unique()
    known = set(pd.Series(has).astype(str))
    gone = [level for k, level in enumerate(levels) if k != other and level is not None and level not in known]
    keep = [k for k, level in enumerate(levels) if k == other or level is None or level in known]
    other = None if other is None else keep.index(other)
    for listed in (levels, *beside):
        listed[:] = [listed[k] for k in keep]
    called = None if other is None else beside[0][other]
    new = len(known) - had + len(gone)
    if gone:
        warnings.warn(f"{name!r} has no value {gone} any more. The figure leaves it out.")
    if new > 0:
        fate = "not drawn" if other is None else f"counted in {called!r}"
        warnings.warn(f"{name!r} has at least {new} values that were not there when this was written. They are {fate}.")
    elif len(known) != had - len(gone):
        warnings.warn(f"{name!r} had {had} values when this was written and has {len(known)} now.")
    text = values.astype(str).where(values.notna())[shown].reset_index(drop=True)
    place = np.full(len(text), -1)
    for number, level in enumerate(levels):
        if number != other:
            place[(text.isna() if level is None else text == level).to_numpy()] = number
    if other is not None:
        gathered = (place < 0) & text.notna().to_numpy()
        place[gathered] = other
        print(f"{called!r} gathers {text[gathered].nunique()} values of {name!r}: every one but those named in this file.")
    return place
'''

#: The bin of each cell of a number's column, as the page bins: [lower, upper), the last bin closed.
BINS = {
    "equal_width": "low, high = BIN_RANGE or (np.min(finite), np.max(finite))\nedges = np.linspace(low, high, BINS + 1)",
    "equal_count": "edges = np.unique(np.quantile(finite, np.arange(BINS + 1) / BINS))              # as many cells in each bin",
    "manual": "edges = np.array(THRESHOLDS, dtype=float)                                        # the first and last bin are open",
}


def _levels(value: Any, what: str) -> List:
    if not isinstance(value, list) or not value or len(value) > MAX_LEVELS or not all(isinstance(v, dict) for v in value):
        raise NoPlainScript(f"it has more than {MAX_LEVELS} {what}, or none")
    return value


def _block(template: str) -> List[str]:
    return template.strip("\n").split("\n")


def _limit(value: Any):
    return None if value is None else _number(value, -1e308, 1e308)


def _input(settings: Mapping, name: str, structure: Mapping):
    """``(column, its number of values, its entry)`` of the input ``name``."""
    part = settings.get(name) if isinstance(settings.get(name), dict) else {}
    source = part.get("source") if isinstance(part.get("source"), dict) else {}
    if source.get("type") != "obs":
        raise NoPlainScript("one of its inputs is not a cell column (a grouping, a set or a selection)")
    entry = next((c for c in structure["obs"]["columns"] if c.get("name") == source.get("key")), None)
    if entry is None:
        raise NoPlainScript("one of its columns is not one the file can read")
    return _text(source.get("key")), entry


def _categories(settings: Mapping, name: str, value: Any, structure: Mapping, had: Any):
    column, entry = _input(settings, name, structure)
    if entry.get("kind") == "bool" or str(entry.get("dtype", "")).startswith("float"):
        raise NoPlainScript("one of its columns is true/false or decimal numbers")
    groups = _levels(value, "groups")
    levels = [(None if v.get("value") is None or v.get("rest") else _text(v.get("value")), _text(v.get("label"))) for v in groups]
    other = next((k for k, v in enumerate(groups) if v.get("rest") is True), None)        # "other": written by its rule
    if str(entry.get("dtype", "")).startswith(("int", "uint")) and any(v is not None and not _plain_number(v) for v, _ in levels):
        raise NoPlainScript("a group's name is a very large or very small number")
    return column, int(_number(entry.get("categories") or had or len(levels), 0, 1e12)), levels, other


def counts_script(view: Mapping, panel: str, settings: Mapping, drawn: Mapping, *, structure: Mapping, dataset: str, hdf5: bool,
                  version: str) -> str:
    """The file for the Cell Count Plot ``panel``; the arguments are those of :func:`annzarro.headless.plain.plain_script`."""
    mode, kind, base = drawn.get("mode"), drawn.get("value"), drawn.get("base")
    if mode not in ("bar", "histogram", "heatmap"):
        raise NoPlainScript("only bars, a histogram and a heatmap are written so far")
    require_said(drawn)
    if settings.get("viewport2D"):
        raise NoPlainScript("it is zoomed (double-click the plot to show all of it)")
    if kind not in ("count", "share") or base not in ("all", "x", "split", "row", "column", "total"):
        raise InputError("the drawn counts are not ones")
    labels = drawn.get("labels")
    if labels not in ("none", "count", "share", "percent"):
        raise NoPlainScript("its labels are a statistic")
    cells = structure["n_obs"]
    shown = _subset(view, cells)
    values: List = [("DATASET", dataset), ("OUTPUT", f"{panel}.png"), ("N_CELLS", cells)]
    heat = mode == "heatmap"
    histogram = mode == "histogram"
    split = not heat and bool(drawn.get("split"))

    rests: Dict[str, str] = {}      # of each input with levels: the rest of its call of codes()

    def named(prefix: str, name: str, value: Any):
        seen = drawn.get("had") if isinstance(drawn.get("had"), dict) else {}       # how many values the column had, as the page read it
        column, had, levels, other = _categories(settings, name, value, structure, seen.get(name))
        if other is not None:
            values.append((f"{prefix}_OTHER", other))
        aligned = f"{prefix}_LABELS" + (", COLORS" if prefix == "SPLIT" else "")
        rests[prefix] = f", {prefix + '_OTHER' if other is not None else None}, {aligned}"
        values.extend([(f"{prefix}_COLUMN", column), (f"{prefix}_LEVELS", [v for v, _ in levels]),
                       (f"{prefix}_LABELS", [label for _, label in levels]), (f"{prefix}_VALUES", had)])

    if heat:
        named("X", "x", drawn.get("x"))
        named("Y", "y", drawn.get("y"))
    elif histogram:
        column, entry = _input(settings, "x", structure)
        if entry.get("kind") in ("bool", "categorical", "string"):
            raise NoPlainScript("its histogram is not of a column of numbers")
        bins = drawn.get("bins") if isinstance(drawn.get("bins"), dict) else {}
        method = bins.get("method")
        if method not in BINS:
            raise NoPlainScript("its bins are not ones the file can compute")
        values.append(("X_COLUMN", column))
        if method == "manual":
            thresholds = bins.get("thresholds")
            if not isinstance(thresholds, list) or not 0 < len(thresholds) < MAX_BINS:
                raise InputError("the thresholds are not ones")
            values.append(("THRESHOLDS", [_number(t, -1e308, 1e308) for t in thresholds]))
        else:
            values.append(("BINS", int(_number(bins.get("n"), 1, MAX_BINS))))
            if method == "equal_width":
                span = bins.get("range")
                if span is not None and not (isinstance(span, list) and len(span) == 2 and None not in span):
                    raise NoPlainScript("one side of its range is set by hand")
                values.append(("BIN_RANGE", None if span is None else [_number(v, -1e308, 1e308) for v in span]))
    else:
        named("X", "x", drawn.get("x"))
    if split:
        named("SPLIT", "split", drawn.get("split"))
        values.append(("COLORS", [_color(v.get("color")) for v in drawn["split"]]))
    elif not heat:
        values.append(("COLOR", _color(drawn.get("color"))))
    values += [("X_TITLE", _text(drawn.get("xTitle"))), ("Y_TITLE", _text(drawn.get("yTitle")))]
    title = _text(drawn.get("title") or "")
    if title:
        values.append(("TITLE", title))
    legend = split and drawn.get("legend") is not False
    if legend:
        values.append(("LEGEND_TITLE", _text(drawn.get("legendTitle"))))
    if heat:
        stops = drawn.get("stops")
        if not isinstance(stops, list) or not 2 <= len(stops) <= 1024:
            raise InputError("the color scale of the drawn plot is not one")
        values += [("COLOR_TITLE", _text(drawn.get("barTitle"))), ("COLOR_SCALE", [(round(_number(t, 0, 1), 6), _color(c)) for t, c in stops]),
                   ("COLOR_MIN", _limit(drawn.get("min"))), ("COLOR_MAX", _limit(drawn.get("max"))), ("COLOR_CENTER", _limit(drawn.get("center")))]
    values += [("WIDTH", int(_number(drawn.get("width"), 50, 20000))), ("HEIGHT", int(_number(drawn.get("height"), 50, 20000))),
               ("SCALE", _number(drawn.get("scale"), 0.1, 20))]

    lines = [f'"""Cell Count Plot, made by AnnZarro {version}. Needs no AnnZarro; edit freely."""', f"# Tried with {TRIED}."]
    if shown:
        lines.append(f"# The figure shows a sample: {shown['size']:,} of {cells:,} cells. The same cells are taken only while the count is the same.")
    lines += ["import os", "import warnings", "", *(["import h5py"] if hdf5 else []), "import matplotlib.pyplot as plt", "import numpy as np",
              "import pandas as pd", *([] if hdf5 else ["import zarr"]), "from anndata.io import read_elem",
              *(["from matplotlib.colors import LinearSegmentedColormap"] if heat else []),
              *(["from matplotlib.ticker import LogLocator, NullFormatter"] if not heat and drawn.get("log") else []), ""]
    lines += [f"{name} = {literal(value)}" for name, value in values]
    lines += ["", "if not os.path.exists(DATASET):", f"    raise SystemExit({literal(MISSING_FILE)})",
              'data = h5py.File(DATASET, "r")' if hdf5 else 'data = zarr.open(DATASET, mode="r")', "", *_block(COLUMN)]
    if not histogram or split:
        lines += ["", *_block(CODES)]
    if legend:
        lines += ["", ADD_LEGEND.strip("\n")]
    if shown:
        lines += ["", SAMPLE.strip("\n")]
    lines += ["", 'n_cells = len(read_elem(data["obs"][data["obs"].attrs["_index"]]))', "if n_cells != N_CELLS:",
              '    warnings.warn(f"The data has {n_cells:,} cells, {N_CELLS:,} when this was written."'
              + (' " The sample is not the cells the figure showed."' if shown else "") + ")",
              f"shown = sample(n_cells, {literal(shown['size'])}, {literal(shown['seed'])}, {literal(shown['part'])})" if shown
              else "shown = np.arange(n_cells)", ""]

    # each cell's place along x (and across the split, or y); a cell without a place in one of them is in no bar
    if histogram:
        bins = drawn["bins"]
        method = bins["method"]
        lines.append('numbers = np.asarray(column(X_COLUMN), dtype=float)')
        over = "numbers" if bins.get("from") == "all" and shown else "numbers[shown]"
        if method != "manual":
            lines.append(f"finite = {over}[np.isfinite({over})]")
        lines += BINS[method].split("\n")
        lines.append("numbers = numbers[shown]")
        if method == "manual":
            lines.append('i = np.where(np.isfinite(numbers), np.searchsorted(edges, numbers, side="right"), -1)')
            lines.append("nx = len(edges) + 1")
        else:
            lines.append("nx = len(edges) - 1")
            lines.append('i = np.clip(np.searchsorted(edges, numbers, side="right") - 1, 0, nx - 1)')
            inside = "np.isfinite(numbers)" if bins.get("outside") == "clamp" else "(numbers >= edges[0]) & (numbers <= edges[-1])"
            lines.append(f"i = np.where({inside}, i, -1)")
    else:
        lines += [f"i = codes(X_COLUMN, X_LEVELS, X_VALUES{rests['X']})", "nx = len(X_LEVELS)"]
    if heat:
        lines += [f"j, ny = codes(Y_COLUMN, Y_LEVELS, Y_VALUES{rests['Y']}), len(Y_LEVELS)"]
    elif split:
        lines += [f"j, ny = codes(SPLIT_COLUMN, SPLIT_LEVELS, SPLIT_VALUES{rests['SPLIT']}), len(SPLIT_LEVELS)"]
    else:
        lines += ["j, ny = np.zeros(len(i), dtype=int), 1"]
    lines += ["count = np.zeros((nx, ny))", "np.add.at(count, (i[(i >= 0) & (j >= 0)], j[(i >= 0) & (j >= 0)]), 1)",
              "if not count.sum():", '    raise SystemExit("No cell is in any bar or tile of the plot now.")']

    # the denominator of a share: every counted cell, or those with the same level of x (axis 0) or of y and the split (axis 1)
    total = {"x": "count.sum(axis=1, keepdims=True)", "column": "count.sum(axis=1, keepdims=True)",
             "split": "count.sum(axis=0, keepdims=True)", "row": "count.sum(axis=0, keepdims=True)"}.get(base, "count.sum()")
    share = f"np.divide(count, {total}, out=np.full_like(count, np.nan), where={total} > 0)"
    lines.append(f"value = {share}" if kind == "share" else "value = count")
    if labels == "count":
        lines.append('text = np.array([[f"{int(v):,}" for v in row] for row in count.tolist()])')
    elif labels in ("share", "percent"):
        lines.append(f"of_base = {share if kind == 'share' else 'count / count.sum()'}")
        lines.append('text = np.array([["" if np.isnan(v) else '
                     + ('f"{v:.3f}".rstrip("0").rstrip(".") if v else "0"' if labels == "share" else
                        '"0%" if v <= 0 else "<0.1%" if v < 0.0005 else f"{100 * v:.1f}%".replace(".0%", "%")')
                     + ' for v in row] for row in of_base.tolist()])')

    lines += ["", 'plt.rcParams.update({"text.parse_math": False, "font.size": 9})       # a name with $ in it is not a formula',
              "fig, ax = plt.subplots(figsize=(WIDTH / 100, HEIGHT / 100))"]
    if heat:
        lines += ['low = COLOR_MIN if COLOR_MIN is not None else min(np.nanmin(value), np.inf if COLOR_MAX is None else COLOR_MAX)',
                  'high = COLOR_MAX if COLOR_MAX is not None else max(np.nanmax(value), -np.inf if COLOR_MIN is None else COLOR_MIN)',
                  "if high <= low and (COLOR_MIN is None) != (COLOR_MAX is None):    # a lone limit past every value: the data's range, as the page",
                  "    low, high = np.nanmin(value), np.nanmax(value)",
                  "if COLOR_CENTER is not None:", "    half = max(abs(high - COLOR_CENTER), abs(COLOR_CENTER - low))",
                  "    low, high = COLOR_CENTER - half, COLOR_CENTER + half", "if not high > low:", "    low, high = low - 0.5, low + 0.5",
                  'scale = LinearSegmentedColormap.from_list("page", COLOR_SCALE)',
                  'image = ax.imshow(np.ma.masked_invalid(value.T), cmap=scale, vmin=low, vmax=high, aspect="auto", interpolation="nearest")',
                  "fig.colorbar(image).ax.set_title(COLOR_TITLE, fontsize=9)",
                  'ax.set_xticks(range(nx), X_LABELS, rotation=45, ha="right")', "ax.set_yticks(range(ny), Y_LABELS)"]
        if labels != "none":
            lines += ["for a in range(nx):", "    for b in range(ny):", "        if np.isfinite(value[a, b]):",
                      "            red, green, blue, _ = scale((value[a, b] - low) / (high - low))",
                      '            ink = "black" if 0.299 * red + 0.587 * green + 0.114 * blue > 0.6 else "white"',
                      '            ax.text(a, b, text[a, b], ha="center", va="center", color=ink)']
        lines += ["ax.set(xlabel=X_TITLE, ylabel=Y_TITLE)"]
    else:
        arrangement, horizontal = drawn.get("arrangement"), bool(drawn.get("horizontal"))
        even = histogram and bool(drawn.get("even"))
        if arrangement == "fill" and split:
            lines.append("value = np.divide(value, value.sum(axis=1, keepdims=True), out=np.zeros_like(value), where=value.sum(axis=1, keepdims=True) > 0)")
        if histogram and not even:
            if drawn["bins"]["method"] == "manual":
                raise NoPlainScript("its open end bins are drawn at their values")
            lines.append("left, width = edges[:-1], np.diff(edges)")
        elif histogram:
            lines.append("left, width = np.arange(nx) - 0.49, np.full(nx, 0.98)                # bins of one width, their edges as labels")
        else:
            lines.append("left, width = np.arange(nx) - 0.425, np.full(nx, 0.85)")
        draw = "ax.barh" if horizontal else "ax.bar"
        floor, size = ("left", "height") if horizontal else ("bottom", "width")
        lines.append("floor = np.zeros(nx)")
        if legend:
            lines.append("entries = []                                                          # (bars, name) of each group with cells")
        dodge = split and arrangement == "dodge" and not histogram
        stack = split and arrangement in ("stack", "fill")
        order = "reversed(range(ny))" if stack and not horizontal else "range(ny)"
        lines.append(f"for b in {order}:" + ("                                      # the first group on top" if stack and not horizontal else ""))
        where = "left + b * width / ny, value[:, b], width / ny" if dodge else "left, value[:, b], width"
        keywords = "color=COLORS[b]" if split else "color=COLOR"
        if split and arrangement == "overlay":
            keywords += ", alpha=0.6"
        if stack:
            keywords += f", {floor}=floor"
        lines.append(f'    bars = {draw}({where}, align="edge", {keywords})')
        if legend:
            lines += ["    if count[:, b].sum():", "        entries.append((bars, SPLIT_LABELS[b]))"]
        if labels != "none":
            lines.append('    ax.bar_label(bars, labels=[t if v > 0 else "" for t, v in zip(text[:, b], value[:, b])], label_type="center")')
        if stack:
            lines.append("    floor += np.nan_to_num(value[:, b])")
        along, up = ("y", "x") if horizontal else ("x", "y")
        if even:
            lines.append("ticks = np.arange(0, nx + 1, max(1, int(np.ceil((nx + 1) / 12))))")
            if drawn["bins"]["method"] == "manual":
                lines.append("ticks = ticks[(ticks > 0) & (ticks < nx)]")
                lines.append(f'ax.set_{along}ticks(ticks - 0.5, [f"{{edges[k - 1]:.3g}}" for k in ticks])')
            else:
                lines.append(f'ax.set_{along}ticks(ticks - 0.5, [f"{{edges[k]:.3g}}" for k in ticks])')
        elif not histogram:
            lines.append(f"ax.set_{along}ticks(range(nx), X_LABELS" + (")" if horizontal else ', rotation=45, ha="right")'))
        if drawn.get("log"):
            lines += [f'ax.set_{up}scale("log")', f"ax.{up}axis.set_major_locator(LogLocator(subs=(1, 2, 5)))",
                      f'ax.{up}axis.set_major_formatter("{{x:g}}")', f"ax.{up}axis.set_minor_formatter(NullFormatter())"]
        flipped = bool(drawn.get("reverse")) if histogram else horizontal      # a bar's reversed order is in the levels already
        if flipped:
            lines.append(f"ax.invert_{along}axis()")
        lines.append("ax.set(xlabel=X_TITLE, ylabel=Y_TITLE)")
        lines.append('ax.spines[["top", "right"]].set_visible(False)')
        if legend:
            if stack and not horizontal:
                lines.append("entries = entries[::-1]                                              # listed from the top of a bar down")
            lines += ['add_legend(ax, [bars for bars, _ in entries], [name for _, name in entries], title=LEGEND_TITLE, loc="upper left",',
                      "           bbox_to_anchor=(1.01, 1), frameon=False)"]
    if title:
        lines.append("ax.set_title(TITLE)")
    if drawn.get("bare"):
        lines.append("ax.tick_params(labelbottom=False, labelleft=False)                    # tick labels are switched off")
    lines += ["", 'fig.savefig(OUTPUT, dpi=100 * SCALE, bbox_inches="tight")', ""]
    return "\n".join(lines)
