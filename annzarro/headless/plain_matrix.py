"""The short matplotlib file of a Cell-Gene Plot, dots or a heatmap (:mod:`annzarro.headless.plain` has the rules).

The page sends what it drew: the genes and the groups in their order, the colors, the titles (static/js/utils/plain-python-matrix.js).
The numbers are not sent: the script computes them from the data, as the page does, so data that changed is drawn as it is now.
Written so far: single genes as rows, one column of ``obs`` as the groups. What it cannot draw it refuses.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping

from annzarro.headless.errors import InputError
from annzarro.headless.plain import (ADD_LEGEND, MISSING_FILE, SAMPLE, TRIED, NoPlainScript, _color, _number, _plain_number, _subset,
                                     _text, literal, require_said)

__all__ = ["matrix_script"]

#: As many genes and groups as a file a person reads can list.
MAX_GENES, MAX_GROUPS = 200, 100

#: One group's value of every gene, from ``v`` (cells x genes, NaN where a value is not finite) and ``group`` (its cells).
STATISTICS = {
    "mean": "np.nanmean(v[group], axis=0)",
    "sum": "np.nansum(v[group], axis=0)",
    "sd": "np.where(np.nanvar(v[group], axis=0) > 1e-12 * np.nanmean(v[group] ** 2, axis=0), np.nanstd(v[group], axis=0), 0)",
    "fraction_of_cells": "(v[group] > {above}).sum(axis=0) / np.isfinite(v[group]).sum(axis=0)",
    "mean_expressing": "np.where(v[group] > {above}, v[group], 0).sum(axis=0) / np.maximum((v[group] > {above}).sum(axis=0), 1)",
    "mean_vs_rest": "np.nanmean(v[group], axis=0) - np.nanmean(v[grouped & ~group], axis=0)",
    "count": "np.full(v.shape[1], group.sum(), dtype=float)",
}

#: The statistics that give 0 for a group in which no cell has a value of the gene; the page draws none there (the rest give NaN).
ZERO_OF_NOTHING = ("sum", "sd", "mean_expressing")

READ = {
    "array": '''
def gene_values(x, columns):
    """These genes of a matrix that is stored whole, as cells x genes."""
    return np.stack([np.asarray(x[:, j], dtype=float) for j in columns], axis=1)
''',
    "csc_matrix": '''
def gene_values(x, columns):
    """These genes of a sparse matrix stored by genes, as cells x genes: only they are read."""
    values = np.zeros((x.attrs["shape"][0], len(columns)))
    for k, j in enumerate(columns):
        part = slice(x["indptr"][j], x["indptr"][j + 1])
        values[x["indices"][part], k] = x["data"][part]
    return values
''',
    "csr_matrix": '''
def gene_values(x, columns):
    """These genes of a sparse matrix stored by cells, as cells x genes: all of it is read, 20,000 cells at a time."""
    wanted, back = np.unique(columns, return_inverse=True)            # a gene listed twice is read once
    ends = x["indptr"][:]
    values = np.zeros((len(ends) - 1, len(wanted)))
    for first in range(0, len(ends) - 1, 20000):
        last = min(first + 20000, len(ends) - 1)
        part = slice(ends[first], ends[last])
        gene, cell = x["indices"][part], np.repeat(np.arange(first, last), np.diff(ends[first:last + 1]))
        keep = np.isin(gene, wanted)
        values[cell[keep], np.searchsorted(wanted, gene[keep])] = x["data"][part][keep]
    return values[:, back]
''',
}

GENES = '''
names = read_elem(data["var"][data["var"].attrs["_index"]])
column = {}
for number, name in enumerate(names):
    column.setdefault(name, number)                                  # of two genes of a name, the first, as on the page
left_out = [gene for gene in GENES if gene not in column]
if left_out:
    warnings.warn(f"Genes the data does not have, left out: {left_out}")
genes = [gene for gene in GENES if gene in column]
if not genes:
    raise SystemExit("The data has none of the genes of the plot.")
'''

MEMBERS = '''
if GROUP_COLUMN not in data["obs"]:
    raise SystemExit(f"The data has no cell column {GROUP_COLUMN!r}.")
column_values = pd.Series(read_elem(data["obs"][GROUP_COLUMN]))
of_cell = column_values.astype(str).where(column_values.notna())[shown].reset_index(drop=True)
drawn, there = [], set()                                             # (name, color, cells) of each group, in the plot's order
for number, (name, value, color) in enumerate(GROUPS):
    cells = (of_cell.isna() if value is None else of_cell == value).to_numpy()
    if cells.any():
        drawn.append((name, color, cells))
        there.add(number)
    else:
        warnings.warn(f"No cell of the group {name!r} now: it is not drawn.")
if not drawn:
    raise SystemExit("None of the groups of the plot has a cell now.")
categorical = isinstance(column_values.dtype, pd.CategoricalDtype)   # a category no cell has counts, as when this was written
found = len(column_values.cat.categories) if categorical else column_values.nunique()
if found != N_VALUES:
    warnings.warn(f"{GROUP_COLUMN!r} had {N_VALUES} values when this was written and has {found} now. New ones are not drawn.")
grouped = np.any([cells for _, _, cells in drawn], axis=0)
'''

# a row or column whose values differ only by rounding is flat, by the page's rule, and drawn as 0
WIDE = "wide = high - low > 1e-12 * np.maximum(np.abs(low), np.abs(high))"
SCALINGS = {
    "var": ["low, high = np.nanmin(color, axis=0), np.nanmax(color, axis=0)                  # each gene from 0 to 1", WIDE,
            "color = np.where(wide, (color - low) / np.where(wide, high - low, 1), 0 * color)"],
    "group": ["low, high = np.nanmin(color, axis=1, keepdims=True), np.nanmax(color, axis=1, keepdims=True)      # each group from 0 to 1", WIDE,
              "color = np.where(wide, (color - low) / np.where(wide, high - low, 1), 0 * color)"],
    "z_groups": ["low, high = np.nanmin(color, axis=0), np.nanmax(color, axis=0)                  # z-scores of each gene's groups", WIDE,
                 "color = np.where(wide, (color - np.nanmean(color, axis=0)) / np.where(wide, np.nanstd(color, axis=0), 1), 0 * color)"],
    "z_pooled": ["mean, sd = np.nanmean(v[grouped], axis=0), np.nanstd(v[grouped], axis=0)       # z-scores against all grouped cells",
                 "wide = sd ** 2 > 1e-12 * np.nanmean(v[grouped] ** 2, axis=0)",
                 "color = np.where(wide, (color - mean) / np.where(wide, sd, 1), 0 * color)"],
}

RANGE = '''
low = COLOR_MIN if COLOR_MIN is not None else np.nanmin(color)
high = COLOR_MAX if COLOR_MAX is not None else np.nanmax(color)
if COLOR_CENTER is not None:
    half = max(abs(high - COLOR_CENTER), abs(COLOR_CENTER - low))
    low, high = COLOR_CENTER - half, COLOR_CENTER + half
if not high > low:
    low, high = low - 0.5, low + 0.5
scale = LinearSegmentedColormap.from_list("page", COLOR_SCALE).with_extremes(bad=NO_VALUE)
'''

FIGURE = '''
plt.rcParams.update({"text.parse_math": False, "font.size": 9})       # a name with $ in it is not a formula
fig = plt.figure(figsize=(WIDTH / 100, HEIGHT / 100))                # long names make the saved picture larger, not the plot smaller
ax = fig.add_axes([0.08, 0.04, 0.7, 0.84])
side = [fig.add_axes([0.82, bottom, 0.16, height]) for bottom, height in ((0.68, 0.2), (0.4, 0.24), (0.04, 0.32))]
for panel in side:
    panel.axis("off")
'''

DOTS = '''
col, row = np.meshgrid(np.arange(len(across)), np.arange(len(down)))
keep = np.isfinite(color){and_size}                                  # no value, no dot
dots = ax.scatter(col[keep], row[keep], c=color[keep], cmap=scale, vmin=low, vmax=high, alpha=DOT_OPACITY,
                  edgecolors=OUTLINE, linewidths=OUTLINE_WIDTH)
ax.set(xlim=(-0.5, len(across) - 0.5), ylim=(len(down) - 0.5, -0.5))
'''

SIZES = '''
box = ax.get_window_extent()                                          # fit the dots to a cell of the matrix
cell = min(box.width / len(across), box.height / len(down))          # pixels
largest = max(4, DOT_SCALE * (cell - 2)) if LARGEST_DOT is None else LARGEST_DOT
smallest = min(SMALLEST_DOT, largest)
small = SIZE_MIN if SIZE_MIN is not None else np.nanmin(size)
big = SIZE_MAX if SIZE_MAX is not None else np.nanmax(size)

def diameter(value):
    """A dot's width in points for a value: from the smallest to the largest dot over SIZE_MIN to SIZE_MAX."""
    share = np.clip((value - small) / (big - small), 0, 1) if big > small else np.full(np.shape(value), 0.5)
    return (smallest + (largest - smallest) * share) * 72 / fig.dpi

dots.set_sizes(diameter(size[keep]) ** 2)
'''

SIZE_LEGEND = '''
values = np.unique(small + (big - small) * np.array([0.25, 0.6, 1]))          # the smallest dot itself is hardly to be seen
shrink = max(1, int(np.ceil(diameter(big) / 16)))                      # the legend's dots, smaller where they are large
handles = [plt.scatter([], [], s=(diameter(value) / shrink) ** 2, color="#777777", edgecolors=OUTLINE, linewidths=OUTLINE_WIDTH)
           for value in values]
add_legend(side[1], handles, [f"{value:.3g}" for value in values], loc="center left", frameon=False, labelspacing=0.8,
           title=SIZE_TITLE + (f"\\n(dots drawn 1:{shrink})" if shrink > 1 else ""))
'''

HEATMAP = '''
ax.imshow(np.ma.masked_invalid(color), cmap=scale, vmin=low, vmax=high, aspect="auto", interpolation="nearest")
'''

PRINT = '''
for i, j in zip(*np.nonzero(np.isfinite(color))):
    red, green, blue, _ = dots_colors((color[i, j] - low) / (high - low))
    ink = "black" if 0.299 * red + 0.587 * green + 0.114 * blue > 0.6 else "white"
    ax.text(j, i, f"{color[i, j]:.2f}".rstrip("0").rstrip("."), ha="center", va="center", color=ink)
'''

STRIP = '''
for i, (_, color_of_group, _) in enumerate(drawn):                    # the groups' colors, beside their names
    ax.add_patch(Rectangle({where}, color=color_of_group, transform=ax.get_{axis}axis_transform(), clip_on=False, linewidth=0))
'''

STRIP_LEGEND = '''
listed = [GROUPS[k] for k in LEGEND_ORDER if k in there]
add_legend(side[2], [Rectangle((0, 0), 1, 1, color=color) for _, _, color in listed], [name for name, _, _ in listed], title=GROUP_TITLE,
           loc="upper left", frameon=False)
'''


def _text_list(value: Any, most: int, what: str) -> List[str]:
    if not isinstance(value, list) or len(value) > most:
        raise NoPlainScript(f"it has more than {most} {what}")
    return [_text(v) for v in value]


def _limit(value: Any):
    return None if value is None else _number(value, -1e308, 1e308)


def _block(template: str) -> List[str]:
    return template.strip("\n").split("\n")


def matrix_script(view: Mapping, panel: str, settings: Mapping, drawn: Mapping, *, structure: Mapping, dataset: str, hdf5: bool,
                  version: str) -> str:
    """The file for the Cell-Gene Plot ``panel``; the arguments are those of :func:`annzarro.headless.plain.plain_script`."""
    mode, color, size = drawn.get("mode"), drawn.get("color"), drawn.get("size")
    if mode not in ("dots", "heatmap"):
        raise NoPlainScript("only dots and a heatmap are written so far")
    if not isinstance(color, dict) or not (size is None or isinstance(size, dict)) or (mode == "dots" and size is None and not drawn.get("oneSize")):
        raise InputError("the drawn matrix is not one")

    require_said(drawn)
    if settings.get("viewport2D"):
        raise NoPlainScript("it is zoomed (double-click the plot to show all of it)")
    axis = settings.get("cellAxis") if isinstance(settings.get("cellAxis"), dict) else {}
    if axis.get("type") != "obs":
        raise NoPlainScript("its groups are those of a Cell Grouping")
    column = next((c for c in structure["obs"]["columns"] if c.get("name") == axis.get("key")), None)
    if column is None:
        raise NoPlainScript("the column of its groups is not one the file can read")
    if column.get("kind") == "bool" or str(column.get("dtype", "")).startswith("float"):     # the page and Python spell these apart
        raise NoPlainScript("its groups are true/false or decimal numbers")

    stats = [color] + ([size] if size else [])
    for s in stats:
        if s.get("stat") not in STATISTICS:
            raise NoPlainScript("its statistic is not one the file can compute yet")
    # the matrices read, each once: the color's is ``v``, the size's ``v`` too or ``w``; a count reads none but needs the cells
    layers: Dict[str, str] = {}
    for s in sorted(stats, key=lambda s: s.get("stat") == "count"):
        layer = s.get("layer") or "X"
        if s.get("stat") != "count" or not layers:
            layers.setdefault(layer, "v" if not layers else "w")
    readers: Dict[str, str] = {}     # one function per way of storage
    calls = []
    for layer, name in layers.items():
        entry = structure["X"] if layer == "X" else next((s for s in structure["layers"]["items"] if s.get("name") == layer), None)
        stored = (entry or {}).get("encoding")
        if stored not in READ:
            raise NoPlainScript("its values are a matrix the file cannot read")
        function = readers.setdefault(stored, "gene_values" if not readers else "gene_values_2")
        calls.append((name, layer, function))

    genes = _text_list(drawn.get("genes"), MAX_GENES, "genes")
    groups = drawn.get("groups")
    if not isinstance(groups, list) or len(groups) > MAX_GROUPS or not all(isinstance(g, dict) for g in groups):
        raise NoPlainScript(f"it has more than {MAX_GROUPS} groups")
    named = [(_text(g.get("name")), None if g.get("value") is None else _text(g.get("value")), _color(g.get("color"))) for g in groups]
    if str(column.get("dtype", "")).startswith(("int", "uint")) and any(v is not None and not _plain_number(v) for _, v, _ in named):
        raise NoPlainScript("a group's name is a very large or very small number")

    scaling = color.get("scaling")
    if scaling != "none" and scaling not in SCALINGS:
        raise NoPlainScript("its scaling is not one the file can compute yet")
    stops = color.get("stops")
    if not isinstance(stops, list) or not 2 <= len(stops) <= 1024:
        raise InputError("the color scale of the drawn plot is not one")
    stops = [(round(_number(t, 0, 1), 6), _color(c)) for t, c in stops]
    swap, strip = bool(drawn.get("swap")), bool(drawn.get("strip"))
    cells = structure["n_obs"]
    shown = _subset(view, cells)

    values: List = [
        ("DATASET", dataset), ("OUTPUT", f"{panel}.png"), ("GROUP_COLUMN", _text(axis.get("key"))), ("GENES", genes),
        ("GROUPS", named), ("N_VALUES", int(_number(column.get("categories", len(named)), 0, 1e12))),
        ("COLOR_TITLE", _text(color.get("title"))), ("COLOR_SCALE", stops), ("COLOR_MIN", _limit(color.get("min"))),
        ("COLOR_MAX", _limit(color.get("max"))), ("COLOR_CENTER", _limit(color.get("center"))),
        ("NO_VALUE", _color(drawn.get("noValue"))), ("PLOT_TITLE", _text(drawn.get("title"))), ("WIDTH", int(_number(drawn.get("width"), 50, 20000))),
        ("HEIGHT", int(_number(drawn.get("height"), 50, 20000))), ("SCALE", _number(drawn.get("scale"), 0.1, 20)), ("N_CELLS", cells),
    ]
    if mode == "dots":
        outline = drawn.get("outline")
        values += [("OUTLINE", _color(outline.get("color")) if outline else "none"),
                   ("OUTLINE_WIDTH", round(_number(outline.get("width"), 0, 20) * 0.72, 3) if outline else 0.0),
                   ("DOT_OPACITY", round(_number(drawn.get("opacity"), 0, 1), 3))]
        if size:
            values += [("SIZE_TITLE", _text(size.get("title"))), ("SIZE_MIN", _limit(size.get("min"))), ("SIZE_MAX", _limit(size.get("max"))),
                       ("DOT_SCALE", _number(size.get("scale"), 0, 10)),
                       ("LARGEST_DOT", None if size.get("largest") is None else _number(size.get("largest"), 0, 1000)),
                       ("SMALLEST_DOT", _number(size.get("smallest"), 0, 1000))]
    if strip:
        order = drawn.get("legendOrder") if isinstance(drawn.get("legendOrder"), list) else []
        values += [("GROUP_TITLE", _text(drawn.get("stripTitle"))), ("LEGEND_ORDER", [k for k in order[:MAX_GROUPS] if type(k) is int and 0 <= k < len(named)])]

    lines = [f'"""Cell-Gene Plot, made by AnnZarro {version}. Needs no AnnZarro; edit freely."""', f"# Tried with {TRIED}."]
    if shown:
        lines.append(f"# The figure shows a sample: {shown['size']:,} of {cells:,} cells. The same cells are taken only while the count is the same.")
    lines += ["import os", "import warnings", "",
              *(["import h5py"] if hdf5 else []), "import matplotlib.pyplot as plt", "import numpy as np", "import pandas as pd",
              *([] if hdf5 else ["import zarr"]), "from anndata.io import read_elem", "from matplotlib.colors import LinearSegmentedColormap",
              *(["from matplotlib.patches import Rectangle"] if strip else []), ""]
    lines += [f"{name} = {literal(value)}" for name, value in values]
    lines += ["", "if not os.path.exists(DATASET):", f"    raise SystemExit({literal(MISSING_FILE)})",
              'data = h5py.File(DATASET, "r")' if hdf5 else 'data = zarr.open(DATASET, mode="r")', *[line for stored, function in readers.items() for line in ["", *_block(READ[stored].replace("def gene_values(", f"def {function}("))]]]
    if (strip and drawn.get("stripLegend", True)) or (mode == "dots" and size and drawn.get("sizeLegend", True)):
        lines += ["", ADD_LEGEND.strip("\n")]
    if shown:
        lines += ["", SAMPLE.strip("\n")]
    lines += ["", 'n_cells = len(read_elem(data["obs"][data["obs"].attrs["_index"]]))', "if n_cells != N_CELLS:",
              '    warnings.warn(f"The data has {n_cells:,} cells, {N_CELLS:,} when this was written."'
              + (' " The sample is not the cells the figure showed."' if shown else "") + ")",
              f"shown = sample(n_cells, {literal(shown['size'])}, {literal(shown['seed'])}, {literal(shown['part'])})" if shown
              else "shown = np.arange(n_cells)"]
    lines += _block(GENES) + _block(MEMBERS)

    lines.append("")
    for name, layer, function in calls:
        where = 'data["X"]' if layer == "X" else f'data["layers"][{literal(layer)}]'
        lines += [f"{name} = {function}({where}, [column[gene] for gene in genes])[shown]", f"{name}[~np.isfinite({name})] = np.nan"]

    def table(name: str, s: Mapping) -> List[str]:
        above = s.get("detectAbove")
        expression = STATISTICS[s["stat"]].format(above=literal(0.0 if above is None else _number(above, -1e308, 1e308)))
        matrix = layers.get(s.get("layer") or "X", "v")
        made = [f"{name} = np.array([{expression.replace('v[', matrix + '[')} for _, _, group in drawn])      # groups x genes"]
        if s["stat"] in ZERO_OF_NOTHING:                               # before any scaling: it would take such a 0 into its range
            made.append(f"{name}[np.array([~np.isfinite({matrix}[group]).any(axis=0) for _, _, group in drawn])] = np.nan"
                        "      # no value: none, not 0")
        return made

    # numpy's notes on a group with no value of a gene, which is drawn as none
    lines.append('warnings.filterwarnings("ignore", "Mean of empty|Degrees of freedom|All-NaN|invalid value", RuntimeWarning)')
    lines += table("color", color)
    lines += SCALINGS.get(scaling, [])
    if mode == "dots":
        lines += table("size", size) if size else ["size = None"]
    under = int(_number(drawn.get("smallUnder") or 0, 0, 1e12))
    if under:                                                          # the page's word for a group of few cells
        lines += [f"SMALL_UNDER = {under}                                                    # a group of fewer cells is marked",
                  'across, down = genes, [name + (" small" if cells.sum() < SMALL_UNDER else "") for name, _, cells in drawn]']
    else:
        lines.append("across, down = genes, [name for name, _, _ in drawn]")
    if swap:
        lines.append("color, across, down = color.T, down, across                          # the axes are swapped")
        if mode == "dots" and size:
            lines.append("size = size.T")
    lines += _block(RANGE) + _block(FIGURE)
    lines += _block(DOTS.replace("{and_size}", " & np.isfinite(size)" if size else "") if mode == "dots" else HEATMAP)
    if mode == "heatmap" and color.get("printValues"):
        lines += ["dots_colors = scale"] + _block(PRINT)
    lines += ["ax.set_title(PLOT_TITLE)", "ax.spines[:].set_visible(False)",
              "ax.tick_params(length=0)"]
    if swap:
        lines.append("ax.set_xticks(range(len(across)), across, rotation=90)" if drawn.get("groupLabels", True) else "ax.set_xticks([])")
        lines.append("ax.set_yticks(range(len(down)), down)" if drawn.get("geneLabels", True) else "ax.set_yticks([])")
    else:
        lines.append("ax.set_xticks(range(len(across)), across, rotation=90)" if drawn.get("geneLabels", True) else "ax.set_xticks([])")
        lines.append("ax.set_yticks(range(len(down)), down)" if drawn.get("groupLabels", True) else "ax.set_yticks([])")
        lines.append("ax.xaxis.tick_top()")
    focused = drawn.get("focused")
    if focused in genes and drawn.get("geneLabels", True):     # a gene that is no row is not named
        axis_name = "y" if swap else "x"
        lines += [f"for label in ax.get_{axis_name}ticklabels():",
                  f"    if label.get_text() == {literal(_text(focused))}:                            # the focused gene",
                  '        label.set_fontweight("bold")']
    if strip:
        where_strip = "(i - 0.5, -0.035), 1, 0.025" if swap else "(-0.025, i - 0.5), 0.018, 1"
        lines += _block(STRIP.format(where=where_strip, axis="x" if swap else "y"))
        if drawn.get("groupLabels", True):
            lines.append(f'ax.tick_params(axis="{"x" if swap else "y"}", pad={18 if swap else 14})')
    if drawn.get("colorBar", True):
        lines += ["bar = fig.colorbar(plt.cm.ScalarMappable(plt.Normalize(low, high), scale), cax=side[0].inset_axes([0, 0, 0.12, 0.9]))",
                  'bar.ax.set_title(COLOR_TITLE, loc="left", fontsize=9)']
    if mode == "dots":
        if size:
            lines += _block(SIZES)
            if drawn.get("sizeLegend", True):
                lines += _block(SIZE_LEGEND)
        else:
            lines.append("dots.set_sizes(np.full(keep.sum(), (9 * 72 / fig.dpi) ** 2))")
    if strip and drawn.get("stripLegend", True):
        lines += _block(STRIP_LEGEND)
    lines += ["", 'fig.savefig(OUTPUT, dpi=100 * SCALE, bbox_inches="tight")', ""]
    return "\n".join(lines)
