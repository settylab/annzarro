"""Reference functions of a Gene Signature's score: the definition in Python of what ``annzarro/core/gene_score.py``
computes. The page computes no score; these are the rules ``signature.genes`` and ``score.<method>``.

They work on a dense float array of cells by genes (the export reads the matrix with anndata) and return the score of
each cell shown, in float32, or ``None`` where the product has none (no gene of the signature is in the dataset, none
is usable, no control gene could be drawn). Plain definitions, written for reading, with three places where the product's
own rounding is followed so that the two agree to the last bit where the plot specification asks for it (11.5):

* a side's score is rounded to float32 before the two sides, or the controls, are combined;
* the cells' totals of ``fraction_of_total`` are sums of the finite values, in float64;
* the genes are summed in ascending column order.

A gene's mean and SD are taken over ALL cells of the dataset (``x``), however few are shown (``rows``).

Where the reference and the product differ, or the reference does not model the product:

* The figure that bins the genes for ``control_adjusted`` is the share of cells holding a non-zero value
  (``detection_rate``; a missing value is left out). The product counts that on a dense store, but on a CSC or CSR
  store it counts STORED ENTRIES, so a store that keeps explicit zeros gets other control genes than this function
  finds (pinned by an ``xfail(strict=True)`` test). Which definition is the rule is the operator's to decide.
* Above 20 million cells shown the product sums in float32 (``FLOAT64_CELLS``), so ``mean`` and ``sum`` stop being
  bit for bit equal to this float64 sum.
* The product works a gene of more than 4 million stored entries in segments (``SEGMENT_ENTRIES``), which moves
  ``zscore_mean`` in the last bits, inside the 1e-6 of the tolerance class.
"""
import math

import numpy as np

from . import rule

METHODS = ("zscore_mean", "mean", "sum", "control_adjusted", "fraction_of_genes", "fraction_of_total")
#: the methods with a signed score (down genes)
DOWN_METHODS = ("zscore_mean", "mean", "control_adjusted")
DOWN_WEIGHTS = ("gene", "side")


@rule("signature.genes", 1)
def resolve_genes(var_names, up, down):
    """``(found, missing, duplicated)`` of the names a signature asks for.

    ``found`` maps a name to its column, the first one when ``var_names`` repeats it; ``missing`` lists the names not in
    ``var_names``; ``duplicated`` those that ``var_names`` holds more than once. A name asked for twice counts once,
    and a name on both lists counts as up (it is left out of the down names). The up names come first.
    """
    wanted, on_up = [], set(up)
    for name in list(up) + [n for n in down if n not in on_up]:
        if name not in wanted:
            wanted.append(name)
    first, repeated = {}, set()
    for column, name in enumerate(var_names):
        if name in first:
            repeated.add(name)
        else:
            first[name] = column
    found = {name: first[name] for name in wanted if name in first}
    missing = [name for name in wanted if name not in first]
    return found, missing, [name for name in wanted if name in repeated]


def detection_rate(x):
    """The share of cells whose value is not zero, of each gene, over the cells that have a value: what the genes are
    binned by for the control genes. A NaN value is left out of both the count and the cells; an infinity is detected;
    a gene that is NaN in every cell has no rate (NaN, so it is in no bin)."""
    x = np.asarray(x, dtype=np.float64)
    has = ~np.isnan(x)
    n = has.sum(axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(n > 0, (has & (x != 0)).sum(axis=0) / np.maximum(n, 1), np.nan)


def _moments(values):
    """Mean and standard deviation (divided by n, not n - 1) of the finite values of a gene."""
    n = values.size
    mean = float(values.sum()) / n
    squares = float(((values - mean) ** 2).sum())
    return mean, math.sqrt(squares / n)


def _side(x, cols, method, clip, detect_above, rows):
    """What the genes ``cols`` add up to in each cell shown, as ``(sum, genes with a value, genes used)``.

    A gene with no finite value is not used; a constant gene is not used by ``zscore_mean`` (it has no z-score). A
    cell whose value is not finite adds nothing and does not count the gene."""
    n_cells = x.shape[0]
    shown = n_cells if rows is None else len(rows)
    total = np.zeros(shown, dtype=np.float64)
    has_value = np.zeros(shown, dtype=np.int64)
    used = 0
    for col in sorted(set(int(c) for c in cols)):
        v = x[:, col].astype(np.float64)                      # the whole dataset
        finite = np.isfinite(v)
        if not finite.any():
            continue
        vf = v[finite]
        if method == "zscore_mean":
            mean, sd = _moments(vf)
            if vf.min() == vf.max() or not (sd > 0 and math.isfinite(sd)):
                continue
            t = (vf - mean) / sd
            if clip is not None:
                t = np.clip(t, -clip, clip)
        elif method == "fraction_of_genes":
            t = (vf > detect_above).astype(np.float64)
        else:
            t = vf
        column = np.zeros(n_cells, dtype=np.float64)
        column[finite] = t
        if rows is not None:
            column, finite = column[rows], finite[rows]
        total += column
        has_value += finite
        used += 1
    return total, has_value, used


def _side_score(total, has_value, used, divide):
    """A side's score in float32: the sum, divided by the genes the cell has a value for when ``divide``; NaN where
    it has none. None when no gene was used."""
    if used == 0:
        return None
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(has_value > 0, total / np.maximum(has_value, 1) if divide else total, np.nan)
    return np.ascontiguousarray(out, dtype=np.float32)


def _rank_keys(n, seed):
    """One distinct uint64 key per position for ``seed`` (splitmix64, as ``annzarro.core.subset.rank_keys``)."""
    def splitmix(z):
        with np.errstate(over="ignore"):
            z = z + np.uint64(0x9E3779B97F4A7C15)
            z = (z ^ (z >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
            z = (z ^ (z >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
            return z ^ (z >> np.uint64(31))
    salt = splitmix(np.array([seed], dtype=np.uint64))[0]
    return splitmix(np.arange(n, dtype=np.uint64) ^ salt)


def _gene_bins(stat, n_bins):
    """The bin of each gene, as scanpy's ``score_genes`` cuts them: the rank (ties take the lowest, from 1) divided by
    ``round(n / (n_bins - 1))``, over the genes with a finite figure; -1 for the others."""
    stat = np.asarray(stat, dtype=np.float64)
    bins = np.full(stat.size, -1, dtype=np.int64)
    pool = np.flatnonzero(np.isfinite(stat))
    if pool.size == 0:
        return bins
    values = stat[pool]
    ranks = np.searchsorted(np.sort(values), values, side="left") + 1
    per_bin = max(int(np.round(pool.size / (n_bins - 1))), 1)
    bins[pool] = ranks // per_bin
    return bins


def control_genes(stat, cols, seed, bins, controls):
    """The control genes (columns, ascending) of the signature ``cols`` for the figure ``stat`` of every gene.

    For each bin that holds a signature gene, the ``controls`` genes of that bin outside the signature that have the
    smallest key of ``seed``, or all of them when the bin holds fewer."""
    bin_of = _gene_bins(stat, bins)
    signature = np.unique(np.asarray(cols, dtype=np.int64))
    cuts = np.unique(bin_of[signature][bin_of[signature] >= 0])
    if cuts.size == 0:
        return np.empty(0, dtype=np.int64)
    keys = _rank_keys(bin_of.size, seed)
    inside = np.zeros(bin_of.size, dtype=bool)
    inside[signature] = True
    candidates = np.flatnonzero((bin_of >= 0) & ~inside & np.isin(bin_of, cuts))
    chosen = []
    for cut in cuts:
        members = candidates[bin_of[candidates] == cut]
        if members.size > controls:
            members = members[np.argsort(keys[members], kind="stable")[:controls]]
        chosen.append(members)
    return np.sort(np.concatenate(chosen))


@rule("score.zscore_mean", 1)
@rule("score.mean", 1)
@rule("score.sum", 1)
@rule("score.control_adjusted", 1)
@rule("score.fraction_of_genes", 1)
@rule("score.fraction_of_total", 1)
def gene_score(x, up_cols, down_cols, method, rows=None, clip=10.0, detect_above=0.0, down_weight="gene",
               seed=0, bins=25, controls=50):
    """The score of the cells ``rows`` (sorted dataset rows; None: all) of the dense matrix ``x`` (cells by genes), as a
    float32 array, or None where there is no score.

    ``zscore_mean``: each gene is centred and scaled by its mean and SD over all cells of ``x`` (a gene without spread
    is left out), clipped to ``clip`` (None: not clipped), and the genes are averaged. ``mean``, ``sum``: the plain
    average and sum. ``fraction_of_genes``: the share of genes above ``detect_above``. ``fraction_of_total``: the sum
    in percent of the cell's total over all genes. ``control_adjusted``: the mean of the signature less the mean of
    its control genes (``control_genes`` of the detection rate), ``seed``, ``bins`` and ``controls`` as there.
    Down genes (``zscore_mean``, ``mean``, ``control_adjusted``) are subtracted: ``down_weight="gene"`` weighs every
    gene equally, ``"side"`` takes the mean of the up genes less the mean of the down genes. A gene on both
    sides counts as up. The page's "any gene" recipe of a down-only signature (``source-resolve.js``: the down genes
    become the genes, ``method`` ``fraction_of_genes``, ``detect_above`` the channel's threshold) is
    ``gene_score(x, down_cols, [], "fraction_of_genes", detect_above=t)``: the caller does that mapping. A value that is not finite is missing: the cell's score averages the genes that have one."""
    if method not in METHODS:
        raise ValueError(f"Unknown method {method!r}; use one of {', '.join(METHODS)}.")
    if down_weight not in DOWN_WEIGHTS:
        raise ValueError(f"down_weight must be one of {', '.join(DOWN_WEIGHTS)}.")
    x = np.asarray(x)
    rows = None if rows is None else np.asarray(rows, dtype=np.int64)
    up_cols = sorted(set(int(c) for c in up_cols))
    down_cols = sorted(set(int(c) for c in down_cols) - set(up_cols))
    if down_cols and method not in DOWN_METHODS:
        raise ValueError(f"Down genes can be scored with {', '.join(DOWN_METHODS)}; {method} has no signed version.")
    if not up_cols and not down_cols:
        return None
    own = "mean" if method == "control_adjusted" else "sum" if method == "fraction_of_total" else method
    divide = own in ("zscore_mean", "mean", "fraction_of_genes")           # a sum and a share of the total are not averages
    clip = clip if method == "zscore_mean" else None
    sides = {}
    for side, cols in (("up", up_cols), ("down", down_cols)):
        sides[side] = _side(x, cols, own, clip, detect_above, rows) if cols else None
    scores = {side: None if got is None else _side_score(*got, divide) for side, got in sides.items()}
    if scores["up"] is None and scores["down"] is None:
        return None
    if method == "fraction_of_total":
        x64 = x.astype(np.float64)
        totals = np.where(np.isfinite(x64), x64, 0.0).sum(axis=1)
        totals = totals if rows is None else totals[rows]
        with np.errstate(divide="ignore", invalid="ignore"):
            ratio = scores["up"].astype(np.float64) / totals
        return np.ascontiguousarray(np.where(totals > 0, 100.0 * ratio, np.nan), dtype=np.float32)
    values = {side: None if s is None else s.astype(np.float64) for side, s in scores.items()}
    if method == "control_adjusted":
        stat = detection_rate(x)
        for side, cols in (("up", up_cols), ("down", down_cols)):
            if not cols:
                continue
            chosen = control_genes(stat, cols, seed, bins, controls)
            if chosen.size == 0:
                return None                                   # no control gene could be drawn
            if values[side] is None:
                continue
            base = _side_score(*_side(x, chosen, "mean", None, 0.0, rows), True)
            if base is None:
                return None
            values[side] = values[side] - base.astype(np.float64)
    up, down = values["up"], values["down"]
    by_gene = down_weight == "gene" and method in ("zscore_mean", "mean")
    if by_gene and up is not None and down is not None:
        (su, nu, _), (sd, nd, _) = sides["up"], sides["down"]
        n = nu + nd
        with np.errstate(divide="ignore", invalid="ignore"):
            combined = np.where(n > 0, (su - sd) / np.maximum(n, 1), np.nan)
    elif up is not None and down is not None:
        combined = up - down
    elif up is not None:
        combined = up
    else:
        combined = -down
    return np.ascontiguousarray(combined, dtype=np.float32)
