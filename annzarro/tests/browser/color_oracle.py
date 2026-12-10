"""The colour and position ORACLE for a Cell Plot (0.9.1, s17).

Every drawn point carries its cell's name (customdata). For each point the page's x, y, z and colour must equal what the
DATASET holds for that cell, which this module reads from the fixture's own arrays (``grouping_store.make_data``), never
from the app or from another render. A drawing that shares a bug with a fresh drawing of the same config is still caught.

``read_plot(page, tile)`` returns what the figure holds (the traces Plotly resolved and the regl scene's positions);
``truth(config, ...)`` resolves an axis field to a per-cell array; ``check(...)`` returns the mismatches (empty = right).
"""
import math

import numpy as np

from annzarro.tests.core import grouping_store as gstore

DATA = gstore.make_data()

READ = """(sel) => {
  const tile = document.querySelector(sel);
  const gd = tile && tile.querySelector('.js-plotly-plot');
  if (!gd || !gd._fullData) return null;
  const arr = (a) => (a === undefined || a === null) ? null : (Array.isArray(a) || ArrayBuffer.isView(a)) ? Array.from(a) : a;
  const traces = gd._fullData.map((t, i) => {
    const m = t.marker || {};
    const mc = m.color;
    return { i, type: t.type, name: t.name, visible: t.visible, cd: arr(t.customdata), x: arr(t.x), y: arr(t.y), z: arr(t.z),
             color: (Array.isArray(mc) || ArrayBuffer.isView(mc)) ? arr(mc) : null, flat: (typeof mc === 'string') ? mc : null,
             cmin: m.cmin, cmax: m.cmax, isLarge: !!gd.__isLarge };
  });
  const sc = gd._fullLayout && gd._fullLayout._plots && gd._fullLayout._plots.xy && gd._fullLayout._plots.xy._scene;
  const regl = sc && Array.isArray(sc.markerOptions) ? sc.markerOptions.map((o) => o ? { positions: arr(o.positions), colors: arr(o.colors), color: arr(o.color) } : null) : null;
  return { traces, regl, large: !!gd.__isLarge };
}"""

CONFIG = """([id]) => { const p = window.PanelManager.getPanel(id); const c = JSON.parse(JSON.stringify(p.getConfig()));
  return { config: c, gene: window.__azGene || null }; }"""


def cell_index(name):
    return int(name[4:])


def field_values(field, gene):
    """One axis field resolved from the fixture: ('num', float array) | ('cat', str array) | None (not checkable)."""
    if not field or field.get("type") in (None, "none"):
        return None
    t, key, col = field.get("type"), field.get("key"), field.get("column") or ""
    if t == "obs":
        s = DATA.obs[key]
        if str(s.dtype) == "category":
            return "cat", np.array([str(v) if v == v else None for v in s.astype(object)], dtype=object)
        if s.dtype == bool:
            return "num", s.to_numpy().astype(float)
        return "num", s.to_numpy().astype(float)
    if t == "obsm":
        return "num", DATA.obsm[key][:, int(col)].astype(float)
    if t == "layer" and gene in DATA.var_names:
        return "num", DATA.layer(key)[:, DATA.var_names.index(gene)].astype(float)
    return None


def _close(a, b, tol=1e-4):
    if a is None or b is None:
        return (a is None or (isinstance(a, float) and math.isnan(a))) and (b is None or (isinstance(b, float) and math.isnan(b)))
    if isinstance(a, float) and isinstance(b, float) and (math.isnan(a) or math.isnan(b)):
        return math.isnan(a) and math.isnan(b)
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def check_large(read, config, gene):
    """Large-plot mode draws typed buffers with no per-point names: a point is found by its (x, y) as float32 (unique in the
    fixture), and the group it was drawn in must be the group of its cell (categorical colour), or the colour steps must be
    ordered in the values (numeric colour: the traces' value ranges do not overlap)."""
    fx, fy = field_values(config.get("x"), gene), field_values(config.get("y"), gene)
    fc = field_values(config.get("color"), gene)
    if not fx or not fy or fx[0] != "num" or fy[0] != "num":
        return []
    xs, ys = fx[1].astype(np.float32), fy[1].astype(np.float32)
    where = {(float(a), float(b)): i for i, (a, b) in enumerate(zip(xs, ys))}
    out, ranges = [], []
    for tr in read["traces"]:
        if tr["x"] is None or tr["name"] == "Focused Cell" or len(tr["x"]) < 2:
            continue
        rows = [where.get((float(a), float(b))) for a, b in zip(tr["x"], tr["y"])]
        lost = sum(1 for r in rows if r is None)
        if lost:
            out.append(f"large trace {tr['i']} {tr['name']!r}: {lost}/{len(rows)} points are at no cell's x/y (positions of other cells or stale)")
            continue
        if fc is None:
            continue
        kind, truth = fc
        if kind == "cat":
            bad = [r for r in rows if truth[r] is not None and truth[r] != tr["name"]]
            if bad and tr["name"] in set(v for v in truth if v is not None):
                out.append(f"large trace {tr['i']} {tr['name']!r}: {len(bad)}/{len(rows)} points belong to other categories")
        else:
            v = [float(truth[r]) for r in rows if truth[r] == truth[r]]
            if v:
                ranges.append((min(v), max(v), tr["i"]))
    ranges.sort()
    for (lo1, hi1, i1), (lo2, hi2, i2) in zip(ranges, ranges[1:]):
        if lo2 < hi1 - 1e-6 and (config.get("color") or {}).get("log") is not True:
            out.append(f"large colour steps overlap in value: trace {i1} [{lo1:.4g}, {hi1:.4g}] and trace {i2} [{lo2:.4g}, {hi2:.4g}]")
            break
    return out


def check(read, config, gene, subset=None):
    """The mismatches between the figure and the dataset: a list of short strings."""
    out = []
    if read is None:
        return ["no figure"]
    if read.get("large"):
        return check_large(read, config, gene)
    fields = {a: field_values(config.get(a), gene) for a in ("x", "y", "z", "color")}
    if config.get("color") and config["color"].get("type") not in (None, "none") and fields["color"] is None:
        fields["color"] = None
    seen = 0
    for tr in read["traces"]:
        cd = tr["cd"]
        if not cd:
            continue
        idx = [cell_index(n) for n in cd]
        seen += len(idx)
        lengths = {k: len(tr[k]) for k in ("x", "y", "z", "color") if isinstance(tr.get(k), list)}
        off = {k: n for k, n in lengths.items() if n != len(cd)}
        if off:
            out.append(f"trace {tr['i']} {tr['name']!r} has {len(cd)} points (customdata) but arrays of other lengths {off}: values land on the wrong cells")
            continue
        for ax in ("x", "y", "z"):
            f, vals = fields[ax], tr[ax]
            if f is None or vals is None:
                continue
            kind, truth = f
            if kind != "num":
                continue
            bad = [(n, v, truth[j]) for n, v, j in zip(cd, vals, idx) if not _close(v, float(truth[j]))]
            if bad:
                out.append(f"{ax} wrong for {len(bad)}/{len(idx)} points of trace {tr['i']} {tr['name']!r}, e.g. {bad[:3]}")
        f = fields["color"]
        if (config.get("color") or {}).get("type") in (None, "none") and tr["color"] is not None and tr["name"] != "Focused Cell":
            out.append(f"no colour is drawn but trace {tr['i']} has per-point colour values (the colour became numbers with no scale)")
        if f is None:
            continue
        kind, truth = f
        if kind == "num" and tr["color"] is not None:
            tv = [float(truth[j]) for j in idx]
            if (config.get("color") or {}).get("log"):
                # log10(max(v, floor)): the colours follow the data's order (NaN where the scale has no value, e.g. an all-zero gene)
                if not _monotone_ok(tr["color"], tv):
                    sample = sorted(zip(tv, tr["color"]))
                    out.append(f"log colour not monotone in the data on trace {tr['i']} (colours on the wrong cells); (truth, colour) low {sample[:4]} high {sample[-4:]}")
            else:
                bad = [(n, v, t) for n, v, t in zip(cd, tr["color"], tv) if not _close(v, t)]
                if bad:
                    out.append(f"colour wrong for {len(bad)}/{len(idx)} points of trace {tr['i']}, e.g. {bad[:3]}")
        elif kind == "cat":
            name = tr["name"]
            if name in ("Not in table", "In table"):
                continue
            bad = [(n, truth[j]) for n, j in zip(cd, idx) if (truth[j] if truth[j] is not None else "NA") != name and truth[j] is not None]
            if bad and tr["color"] is None:
                out.append(f"category wrong for {len(bad)}/{len(idx)} points of trace {tr['i']} {name!r}, e.g. {bad[:3]}")
    # the regl scene's positions equal the trace's x and y (a stale GPU buffer)
    if read.get("regl"):
        for tr, rg in zip(read["traces"], read["regl"]):
            if not rg or not rg.get("positions") or not tr["x"] or tr["visible"] is not True:
                continue
            p = rg["positions"]
            n = min(len(tr["x"]), len(tr["y"]))
            if len(p) != 2 * n:
                out.append(f"regl positions of trace {tr['i']}: {len(p) // 2} points, the trace has {n}")
                continue
            bad = [k for k in range(n) if not (_close(p[2 * k], tr["x"][k], 1e-5) and _close(p[2 * k + 1], tr["y"][k], 1e-5))]
            if bad:
                out.append(f"regl positions differ from the trace's x/y at {len(bad)}/{n} points of trace {tr['i']}, first {bad[:3]}")
    return out


def _monotone_ok(colors, truth):
    """colors is a non-decreasing function of truth (equal truth, equal colour)."""
    pairs = sorted((t, c) for t, c in zip(truth, colors) if t == t and c is not None and c == c)
    last_t, last_c = None, None
    for t, c in pairs:
        if last_c is not None and c < last_c - 1e-9:
            return False
        if last_t is not None and t == last_t and abs(c - last_c) > 1e-9:
            return False
        last_t, last_c = t, c
    return True
