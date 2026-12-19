"""Round-3 review probes of the cellgene evaluator (M3b lane 10): B3, B4, B5 and the nameless 0.8.2 off entry, end to end on RAW stored configs.

Each expected number is derived without the evaluator: moments from the product's grouping request, statistics from ``core/group_statistics``,
and the page's rules written out where stated (sections.js normalizeCellGene/oldOf, options.js barSettings/styleOf, draw.js colourBars,
colourRange and drawnColourRange, plot-levels.js axisWithLevels/levelState, cell-grouping.js normalizeGroupOverrides).
"""
import numpy as np
import pytest

from annzarro.core import group_statistics as core
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec.numbers_helpers import held, number, run
from annzarro.tests.agent.plotspec.test_review2_cellgene import (GENES, f32, gene, given_or_why, grouping, moments, pair, path, plot,  # noqa: F401
                                                                  reader, document)


def _fractions(reader, path, genes):
    sizes, m = moments(reader, path, grouping(), [gene(g, "counts") for g in genes])
    G = len(sizes)
    return np.ravel([core.statistic_column("fraction_of_cells", m[i], G, sizes) for i in range(len(genes))])


def _given(lo, hi):
    assert not given_or_why(lo) and not given_or_why(hi), (lo, hi)
    return lo["value"], hi["value"]


# ------------------------------------------------------------------------------------------------ B3: an old id drops limits and center

def test_b3_old_id_drops_both_limits_and_a_centre_on_a_diverging_map(path, reader):
    """normalizeCellGene: ``pct_expressing`` -> fraction_of_cells; ``oldOf(color)`` deletes ``limits`` and ``center``. barSettings then has no
    min, max or center (fraction is not signed, so styleOf gives no centre). The bar is the plain min..max."""
    genes = GENES[20:23]
    plots = {"cell-gene-p": plot("cell-gene-p", [{"gene": g} for g in genes], color={"stat": "pct_expressing", "layer": "counts"},
                                 limits=[0.6, 0.65], colorScale="RdBu", center=0.5, dotMin=0.2, dotMax=0.9, heightLimits=[0, 1])}
    answer = run(document("r3_alias_all", plots, grouping()), path, strict=False)
    raw = _fractions(reader, path, genes)
    assert _given(*pair(answer, "cell-gene-p#range")) == (f32(raw.min()), f32(raw.max())), raw


def test_b3_control_the_current_id_keeps_limits_and_centre(path, reader):
    """The same configuration under the current id: limits [0.6, 0.65] and Center 0.5 on RdBu apply: half = max(0.15, 0.1)."""
    genes = GENES[20:23]
    plots = {"cell-gene-p": plot("cell-gene-p", [{"gene": g} for g in genes], color={"stat": "fraction_of_cells", "layer": "counts"},
                                 limits=[0.6, 0.65], colorScale="RdBu", center=0.5)}
    answer = run(document("r3_alias_ctl", plots, grouping()), path, strict=False)
    assert _given(*pair(answer, "cell-gene-p#range")) == (f32(0.35), f32(0.65))


def test_b3_old_id_on_size_only_keeps_the_colour_limits(path, reader):
    """``oldOf(size)`` drops dotMin/dotMax only: the colour's Max 0.65 stays."""
    genes = GENES[20:23]
    plots = {"cell-gene-p": plot("cell-gene-p", [{"gene": g} for g in genes], color={"stat": "fraction_of_cells", "layer": "counts"},
                                 size={"stat": "pct_expressing", "layer": "counts"}, limits=[None, 0.65], dotMin=0.1)}
    answer = run(document("r3_alias_size", plots, grouping()), path, strict=False)
    raw = _fractions(reader, path, genes)
    assert _given(*pair(answer, "cell-gene-p#range")) == (f32(raw.min()), f32(0.65))


def test_b3_old_id_on_bluered_with_a_centre_has_no_centre(path, reader):
    genes = GENES[20:23]
    plots = {"cell-gene-p": plot("cell-gene-p", [{"gene": g} for g in genes], color={"stat": "pct_expressing", "layer": "counts"},
                                 colorScale="Bluered", center=0.9)}
    answer = run(document("r3_alias_bluered", plots, grouping()), path, strict=False)
    raw = _fractions(reader, path, genes)
    assert _given(*pair(answer, "cell-gene-p#range")) == (f32(raw.min()), f32(raw.max()))


# ------------------------------------------------------------------------------------------------ B4: no genes' bar

def _sums(reader, path, genes):
    sizes, m = moments(reader, path, grouping(), [gene(g, "counts") for g in genes])
    return np.asarray(core.combine_rows("rows_sum", "sum", [m[i] for i in range(len(genes))], len(sizes)), dtype=np.float64)


@pytest.mark.parametrize("first", [0, 1])
def test_b4_two_own_bars_the_first_drawn_one(path, reader, first):
    """colourBars makes one bar per own row (key ``s<title>\\0<row>``), in row order; drawnColourRange reads bars[0]: the FIRST section's
    min..max, not the union, with no Min, Max or Center (``isOwn ? {}``), even with locked limits and a Center on a diverging map."""
    sets = [GENES[26:29], GENES[36:40]]
    order = [sets[first], sets[1 - first]]
    more = {f"gene-signature-{i}": cs.signature(f"gene-signature-{i}", s, ()) for i, s in enumerate(order)}
    sections = [{"source": f"gene-signature-{i}", "rows": "set"} for i in range(2)]
    plots = {"cell-gene-s": plot("cell-gene-s", sections, color={"stat": "sum", "layer": "counts"}, limits=[1, 50], colorScale="RdBu",
                                 center=3)}
    answer = run(document(f"r3_twoown_{first}", plots, grouping(), **more), path, strict=False)
    one = _sums(reader, path, order[0])
    other = _sums(reader, path, order[1])
    print("B4 first", first, np.nanmin(one), np.nanmax(one), "other", np.nanmin(other), np.nanmax(other))
    assert _given(*pair(answer, "cell-gene-s#range")) == (f32(np.nanmin(one)), f32(np.nanmax(one))), (one, other)


def test_b4_an_empty_section_first_makes_a_genes_bar(path, reader):
    """A signature with no gene the dataset holds is an ``empty`` row: sectionsOf puts it in the genes' section, so there IS a MAIN bar, all NaN:
    colourRange -> Min 2, Max 50 applied (both finite) -> (2, 50). Not the own bar's range."""
    more = {"gene-signature-0": cs.signature("gene-signature-0", ["NO_SUCH_GENE_X"], ()),
            "gene-signature-1": cs.signature("gene-signature-1", GENES[26:29], ())}
    sections = [{"source": "gene-signature-0", "rows": "set"}, {"source": "gene-signature-1", "rows": "set"}]
    plots = {"cell-gene-s": plot("cell-gene-s", sections, color={"stat": "sum", "layer": "counts"}, limits=[2, 50])}
    answer = run(document("r3_emptyfirst", plots, grouping(), **more), path, strict=False)
    lo, hi = pair(answer, "cell-gene-s#range")
    assert given_or_why(lo) or (lo["value"], hi["value"]) == (2.0, 50.0), (lo, hi)


def test_b4_z_scaled_set_rows_are_on_one_bar(path, reader):
    """Under z_groups no bar is own: MAIN over the set row, Max 50, centred on 0 (signed scale, no map picked) -> (-50, 50)."""
    more = {"gene-signature-1": cs.signature("gene-signature-1", GENES[26:29], ())}
    plots = {"cell-gene-s": plot("cell-gene-s", [{"source": "gene-signature-1", "rows": "set"}], color={"stat": "sum", "layer": "counts"},
                                 limits=[None, 50], scale="z_groups")}
    answer = run(document("r3_zown", plots, grouping(), **more), path, strict=False)
    assert _given(*pair(answer, "cell-gene-s#range")) == (-50.0, 50.0)


def test_b4_a_rows_mean_set_row_shares_the_genes_bar(path, reader):
    """Under mean a set row is rows_mean, id = the genes' id: on MAIN, so Max 50 applies -> (min, 50)."""
    genes = GENES[26:29]
    more = {"gene-signature-1": cs.signature("gene-signature-1", genes, ())}
    plots = {"cell-gene-s": plot("cell-gene-s", [{"source": "gene-signature-1", "rows": "set"}], color={"stat": "mean", "layer": "counts"},
                                 limits=[None, 50])}
    answer = run(document("r3_meanrow", plots, grouping(), **more), path, strict=False)
    sizes, m = moments(reader, path, grouping(), [gene(g, "counts") for g in genes])
    one = np.asarray(core.combine_rows("rows_mean", "mean", [m[i] for i in range(len(genes))], len(sizes)), dtype=np.float64)
    assert _given(*pair(answer, "cell-gene-s#range")) == (f32(np.nanmin(one)), 50.0), one


# ------------------------------------------------------------------------------------------------ B5: levels beside a dropped ticked list

def _mvr(reader, path, genes, on):
    sizes, m = moments(reader, path, grouping(), [gene(g, "X") for g in genes])
    on = list(on)
    return np.ravel([core.statistic_column("mean_vs_rest", m[i][on], len(on), sizes[on]) for i in range(len(genes))])


@pytest.mark.parametrize("name, axis, on", [
    ("ticked blank", {"ticked": [""], "levels": ["c:group_b", "c:group_c"]}, [1, 2]),
    ("ticked number", {"ticked": [3], "levels": ["c:group_b", "c:group_c"]}, [1, 2]),
    ("ticked string", {"ticked": "c:group_a", "levels": ["c:group_b", "c:group_c"]}, [1, 2]),
    ("ticked null", {"ticked": None, "levels": ["c:group_b", "c:group_c"]}, [1, 2]),
    ("levels invalid", {"levels": ["", "c:group_b"]}, [0, 1, 2]),
    ("levels empty", {"levels": []}, [0, 1, 2]),
    ("ticked wins", {"ticked": ["c:group_a"], "levels": ["c:group_b"]}, [0, 1, 2]),
])
def test_b5_levels_as_the_page_reads_them(path, reader, name, axis, on):
    genes = GENES[24:26]
    plots = {"cell-gene-l": plot("cell-gene-l", [{"gene": g} for g in genes], axis=axis, color={"stat": "mean_vs_rest", "layer": "X"})}
    answer = run(document("r3_levels_" + name.replace(" ", "_"), plots, grouping()), path, strict=False)
    out = number(answer, "cell-gene-l#matrix", "stat.mean_vs_rest", "values")
    print("B5", name, "refused" if given_or_why(out) else "given", out.get("why"))
    assert given_or_why(out) or out == held("float64[]", _mvr(reader, path, genes, on)), out


# ------------------------------------------------------------------------------------------------ 0.8.2 off entries the page drops

@pytest.mark.parametrize("entry", [{"name": "", "key": ["c:group_a"], "off": True}, {"name": 5, "key": ["c:group_a"], "off": True}])
def test_an_off_entry_with_no_usable_name_draws_every_group(path, reader, entry):
    """normalizeGroupOverrides: an entry whose name is not a non-empty string is skipped before its ``off`` is read: every group is drawn."""
    genes = GENES[24:26]
    plots = {"cell-gene-o": plot("cell-gene-o", [{"gene": g} for g in genes], color={"stat": "mean_vs_rest", "layer": "X"})}
    answer = run(document("r3_off_noname", plots, grouping(groupOverrides=[entry])), path, strict=False)
    out = number(answer, "cell-gene-o#matrix", "stat.mean_vs_rest", "values")
    assert given_or_why(out) or out == held("float64[]", _mvr(reader, path, genes, [0, 1, 2])), out


def test_a_named_off_entry_is_refused_or_drawn_without_the_group(path, reader):
    genes = GENES[24:26]
    plots = {"cell-gene-o": plot("cell-gene-o", [{"gene": g} for g in genes], color={"stat": "mean_vs_rest", "layer": "X"})}
    answer = run(document("r3_off_named", plots, grouping(groupOverrides=[{"name": "A", "key": ["c:group_a"], "off": True}])), path, strict=False)
    out = number(answer, "cell-gene-o#matrix", "stat.mean_vs_rest", "values")
    assert given_or_why(out) or out == held("float64[]", _mvr(reader, path, genes, [1, 2])), out
