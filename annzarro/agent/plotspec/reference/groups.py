"""Reference functions of the grid and of the grouping: the definition in Python of what the server counts.

``cell_grid`` is the rule ``grid.counts`` (and ``count.count``, the Cell Count's value kind ``count``) as
``annzarro/core/cell_grid.py`` computes it; ``group_cells`` is the rule ``groups.build`` as ``annzarro/core/cell_groups.py``
computes it. Both start from LEVEL CODES, one per cell and factor: they do NOT take the rules' params that make levels
(``unticked``, ``ticked``, ``fixed``, ``levels``, ``rest``; ``cell_groups.py`` ``_set_categories``). The evaluator makes the
codes first: for a binned factor with ``bins.py``'s ``bin_index`` (the rules ``bin.<method>``), for a categorical factor
as the position of the cell's category in the factor's level list. A code is the position of the cell's level in that
factor's list of level names, or -1 where the cell is in no level of the factor. The hand-off from ``bin_index``, which
returns ``uint16`` with ``NO_LEVEL`` (65535) for a value that has no level, is ``codes_of_levels``: ``NO_LEVEL`` becomes
-1 (the factor drops the cell, as under ``rest: "exclude"``), or, for a factor that keeps missing values, the position
of its ``@na`` level. The level list is what the product's axis lists: ``@na``, ``@other`` and ``@zero`` only when a
cell is in them, ``@in`` and ``@out`` always (``cell_groups.py`` ``reply``, which ``cell_grid.py`` numbers its grid over).
The reserved levels are levels like any other, in the list the evaluator passes. Plain arrays and lists; integers and
names are identical to the product's (design 11.5).

Parameters marked "chosen" are this module's own way to say what the product leaves to its caller:

* ``mask`` (chosen): a bool per dataset cell, the cells shown; ``None`` is every cell. The product takes the sorted
  rows shown, and the codes it returns are of those cells alone, as here.
* the group codes are ``int32`` with -1 for a cell in no group (the product narrows to ``uint8``/``uint16`` and marks
  such a cell 255/65535).
* ``separator``, ``visible`` and the names are the page's (``static/js/utils/cell-grouping.js``,
  ``group-visible.js``); the server does not know them. A name is the level names joined by ``separator`` and the
  collected group is ``@small``. What the page adds (a user's rename, the ``(2)`` that tells two equal names apart, a
  level's title) is not modelled: pass the names as they are to be joined.
"""
import numpy as np

from . import rule

#: ``bins.NO_LEVEL``: the ``uint16`` that ``bin_index`` gives a value with no level (not imported: no module imports another).
NO_LEVEL = 0xFFFF

#: The fewest and most axes of each mode (``cell_grid.AXES``; the most sets is the default limit ``grid_sets``).
AXES = {"1d": (1, 2), "2d": (2, 3), "categorical": (1, 3), "sets": (2, 16)}
#: ``cell_groups.SMALL_THRESHOLD``, ``SMALL_MODES`` and ``SMALL_KEY``
SMALL_THRESHOLD = 10
SMALL_MODES = ("keep", "collect", "hide")
SMALL_KEY = "@small"


def codes_of_levels(levels, na=-1):
    """The level codes of ``bin_index``'s ``uint16`` levels: ``NO_LEVEL`` becomes ``na``, every other level stays.

    ``na`` is -1 for a factor that leaves a cell with no level out of its groups (``rest: "exclude"``), or the position
    of the ``@na`` level in the factor's list for a factor that keeps missing values. Returns ``int64``.
    """
    v = np.asarray(levels)
    return np.where(v == NO_LEVEL, na, v.astype(np.int64))


def _shown(codes, mask):
    """The codes of the cells shown, as int64."""
    c = np.asarray(codes, dtype=np.int64)
    return c if mask is None else c[np.asarray(mask, dtype=bool)]


def _checked(codes, levels, mask):
    """The codes of each factor over the cells shown, and which cells have a level in every factor."""
    if len(codes) != len(levels) or not len(codes):
        raise ValueError("One list of level names per factor, and at least one factor.")
    axes = [_shown(c, mask) for c in codes]
    n = axes[0].size
    ok = np.ones(n, dtype=bool)
    for c, names in zip(axes, levels):
        if c.size != n:
            raise ValueError("Every factor has one code per cell.")
        if c.size and (c.min() < -1 or c.max() >= len(names)):
            raise ValueError("A code is a position in the level names, or -1.")
        ok &= c >= 0
    return axes, n, ok


@rule("count.count", 1)
@rule("grid.counts", 1)
def cell_grid(codes, levels, mode="categorical", mask=None):
    """The dense count of the cells shown per combination of levels (``cell_grid.compute``).

    ``codes``: one int array per axis, made by the evaluator (module docstring: the grid does not bin);
    ``levels``: one list of level names per axis, the levels the product's axis lists (``@na``, ``@other``, ``@zero``
    only when a cell is in them, ``@in`` and ``@out`` always); ``mode`` says how many axes are read (``AXES``). Returns ``counts`` (uint32, one per combination,
    mixed radix, the FIRST axis slowest), ``shape`` (the levels per axis), ``cells_counted`` (the cells with a level on
    every axis) and ``cells_shown`` (the cells shown).
    """
    fewest, most = AXES[mode]
    if not fewest <= len(levels) <= most:
        raise ValueError(f"A {mode} grid takes {fewest} to {most} axes; this one has {len(levels)}.")
    axes, n, ok = _checked(codes, levels, mask)
    shape = [len(v) for v in levels]
    flat = np.zeros(n, dtype=np.int64)
    for c, width in zip(axes, shape):
        flat = flat * width + c
    counts = np.bincount(flat[ok], minlength=int(np.prod(shape, dtype=np.int64)))
    return {"counts": counts.astype(np.uint32), "shape": shape, "cells_counted": int(ok.sum()), "cells_shown": n}


def _is_shown(key, visible):
    """Whether the page shows the group ``key``: the collected group always, else as ``visible`` lists it."""
    if visible is None or key == [SMALL_KEY]:
        return True
    on = [str(k) for k in key] in [[str(k) for k in listed] for listed in visible.get("keys", [])]
    return on if visible["mode"] == "only" else not on


@rule("groups.build", 1)
def group_cells(codes, levels, small=None, separator=" | ", visible=None, mask=None):
    """The groups of the cells shown, a group being the joint level of the factors in order (``cell_groups.compute``).

    Starts from per-factor ``codes`` (module docstring), not from the rule's params ``unticked``, ``ticked``, ``fixed``,
    ``levels``, ``rest``. ``codes``, ``levels``, ``mask`` as for ``cell_grid``. ``small``: ``{"threshold": 10, "mode": "keep"}``; a group with
    FEWER cells than the threshold is small, and ``collect`` joins the small groups into one, ``@small``, last, ``hide``
    leaves their cells in no group. ``visible``: ``{"mode": "only" | "except", "keys": [[level names]]}``, a display field.
    Groups are the occupied combinations in mixed-radix order, the first factor slowest. Returns ``groups`` (names),
    ``keys``, ``sizes``, ``cells_grouped``, ``codes`` (int32, -1 in no group), ``shown`` (per group), and ``n_small`` and
    ``n_small_cells`` (the small groups and their cells, whatever the mode).
    """
    small = small or {}
    threshold, mode = small.get("threshold", SMALL_THRESHOLD), small.get("mode", "keep")
    if mode not in SMALL_MODES:
        raise ValueError(f"small.mode is one of {', '.join(SMALL_MODES)}.")
    axes, n, ok = _checked(codes, levels, mask)
    joint = np.stack(axes, axis=1)[ok]
    if joint.shape[0]:
        slots, inverse, counts = np.unique(joint, axis=0, return_inverse=True, return_counts=True)
        inverse = np.asarray(inverse).reshape(-1)
    else:
        slots, inverse, counts = np.zeros((0, len(axes)), dtype=np.int64), np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
    keys = [[levels[f][s] for f, s in enumerate(row)] for row in slots.tolist()]
    is_small = counts < threshold
    new_of = np.arange(len(keys), dtype=np.int64)
    out_keys, sizes = keys, counts.tolist()
    if mode != "keep" and is_small.any():
        big = np.flatnonzero(~is_small)
        new_of = np.full(len(keys), -1, dtype=np.int64)
        new_of[big] = np.arange(big.size)
        out_keys, sizes = [keys[i] for i in big], counts[big].tolist()
        if mode == "collect":
            new_of[is_small] = big.size
            out_keys.append([SMALL_KEY])
            sizes.append(int(counts[is_small].sum()))
    out = np.full(n, -1, dtype=np.int32)
    out[ok] = new_of[inverse]
    return {"groups": [separator.join(key) for key in out_keys], "keys": out_keys, "sizes": [int(s) for s in sizes],
            "cells_grouped": int(sum(sizes)), "codes": out, "shown": [_is_shown(key, visible) for key in out_keys],
            "n_small": int(is_small.sum()), "n_small_cells": int(counts[is_small].sum())}
