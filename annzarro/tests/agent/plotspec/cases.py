"""The panel sets of the plot specification's tests: one entry for each row of design-0100-plot-spec.md section 7's table (nine), D1 shown and D1
filtered (section 5), a set of 24 panels (test 4) and a Cell Count over a 64 by 64 grid (test 11).

An entry is ``{name, document, exercises}``: ``document`` is a panel set as ``annzarro/tests/agent/test_check.py`` builds them (panel ids are
``<type>-<x>``) and ``exercises`` names the properties of ``store.PROPERTIES`` the case needs the store to hold.
"""
from annzarro.tests.agent.plotspec import store as st

UP, DOWN, CONSTANT, NON_FINITE = st.SIGNATURE["up"], st.SIGNATURE["down"], st.SIGNATURE["constant"], st.SIGNATURE["non_finite"]


def panel_set(name, configs, subset=None):
    """A valid panel set holding ``configs`` (panel id to configuration), one tile each."""
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": k} for k in configs], "controlState": {}, "panelConfigs": configs}}
    if subset is not None:
        view["subset"] = subset
    return {"name": name, "view": view}


def obs(key):
    return {"type": "obs", "key": key}


def source(key, **binning):
    """A Cell Count axis over the obs column ``key``, binned when ``binning`` says how."""
    return {"source": obs(key), **({"binning": binning} if binning else {})}


def umap(**extra):
    return {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}, **extra}


def rows_where(column, value):
    """A Cell Table filter: the rows whose ``column`` is ``value``."""
    return {"logic": "AND", "criteria": [{"condition": "=", "data": column, "origData": f"obs_{column}_main", "type": "string", "value": [value]}]}


def signature(panel_id, genes, down=(), **recipe):
    return {"id": panel_id, "title": panel_id, "genes": list(genes), "down": list(down), "input": "X", "method": "zscore_mean", "version": 1, **recipe}


def case(name, configs, exercises, subset=None):
    return {"name": name, "document": panel_set(name, configs, subset), "exercises": list(exercises)}


def embedding_gene():
    """A subset smaller than the store with a seed; log colour of a gene with zeros; one locked bound; the draw order."""
    return case("embedding_gene", {"cell-plot-a": {
        "id": "cell-plot-a", **umap(color={"type": "layer", "key": "X", "column": UP[0], "log": True, "logFloor": 0.5}),
        "colorMin": 0.5, "colorRangeUnits": "data", "lockColorRange": True, "sortByColor": True}},
        ["embedding", "subset", "gene_zeros"], subset={"n": st.SUBSET_N, "seed": st.SUBSET_SEED})


def embedding_masked():
    """The mask of a table filter against ``removeNonTableEntries``, ``hideNaN``, level order, more levels than the palette."""
    return case("embedding_masked", {
        "cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
                         "searchBuilderConfig": rows_where("population", "group_a")},
        "cell-grouping-b": {"id": "cell-grouping-b", "version": 1, "partitionings": [{"source": obs("levels70")}, {"source": obs("with_na")}]},
        "cell-plot-c": {"id": "cell-plot-c", **umap(color={"type": "cell-group", "key": "cell-grouping-b"}), "tableFilter": "cell-table-a",
                        "removeNonTableEntries": True, "hideNaN": True}},
        ["embedding", "levels_over_palette", "missing_values"])


def histogram_numeric():
    """Equal width with a value on an inner edge and one at the maximum; the zero bin (one panel with it, one without); outside excluded; NaN."""
    return case("histogram_numeric", {
        "cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "histogram", "x": source("measure", method="equal_width", bins=4, outside="exclude")},
        "cell-count-b": {"id": "cell-count-b", "version": 1, "mode": "histogram",
                         "x": source("measure", method="equal_width", bins=4, zero_bin=True, outside="exclude")},
        # test 9's numbers: the first of four bins holds 7,919 cells and the maximum is 1234.5
        "cell-count-c": {"id": "cell-count-c", "version": 1, "mode": "histogram", "x": source("weights", method="equal_width", bins=4)},
        # a range inside the data: finite values fall outside it on both sides, and outside: exclude leaves them out
        "cell-count-d": {"id": "cell-count-d", "version": 1, "mode": "histogram",
                         "x": source("measure", method="equal_width", bins=4, range=[30, 70], outside="exclude")}},
        ["edge_inner", "edge_max", "zeros", "nan", "infinity", "bin_7919", "max_1234_5", "outside_range"])


def equal_count_and_log():
    """Edges that merge; values at or below zero under log bins."""
    return case("equal_count_and_log", {
        "cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "histogram", "x": source("ties", method="equal_count", bins=4)},
        "cell-count-b": {"id": "cell-count-b", "version": 1, "mode": "histogram", "x": source("signed", method="log", bins=4)}},
        ["edges_merge", "log_nonpositive"])


def bar_split():
    """Shares on each of the six bases; ``@other`` and ``@na``; a measure's mean, SD and fraction above a threshold. A column of 300 levels beside them (test 11)."""
    def measure(panel_id, stat, **extra):
        return {"id": panel_id, "version": 1, "mode": "bar", "x": source("population"), "value": {"kind": "measure"},
                "measure": {"source": obs("measure"), "stat": stat, **extra}}
    def share(panel_id, of):
        """A bar of the kept level, the rest and the missing, split by population; a heatmap of with_na by population for the bases of a grid."""
        if of in ("row", "column", "total"):
            return {"id": panel_id, "version": 1, "mode": "heatmap", "x": source("population"), "y": source("with_na"), "value": {"kind": "share", "of": of}}
        return {"id": panel_id, "version": 1, "mode": "bar", "x": {"source": {**obs("with_na"), "levels": ["c:group_a"], "rest": "other"}},
                "split": source("population"), "value": {"kind": "share", "of": of}}
    bases = {f"cell-count-{k}": share(f"cell-count-{k}", of) for k, of in zip("afghij", ("split", "all", "x", "row", "column", "total"))}
    return case("bar_split", {
        **bases,
        "cell-count-b": measure("cell-count-b", "mean"), "cell-count-c": measure("cell-count-c", "sd"),
        "cell-count-d": measure("cell-count-d", "fraction_of_cells", above=50),
        "cell-count-e": {"id": "cell-count-e", "version": 1, "mode": "bar", "x": source("levels300")}},
        ["missing_values", "share_bases", "levels_300", "nan", "infinity", "value_at_threshold"])


def grouping_mixed():
    """A categorical and a binned factor: mixed-radix codes, small groups collected, cells (NaN, infinite) in no group."""
    return case("grouping_mixed", {"cell-grouping-a": {
        "id": "cell-grouping-a", "version": 1, "small": {"threshold": 10, "mode": "collect"},
        "partitionings": [{"source": obs("rare")}, {"source": obs("measure"), "binning": {"method": "equal_width", "bins": 3, "zero_bin": True}, "rest": "exclude"}]}},
        ["level_one_cell", "nan", "infinity"])


def dots_signature():
    """Dots over a signature section: five moments, ``z_groups`` and ``z_pooled``, a one-row section, a group turned off."""
    def dots(panel_id, scale):
        return {"id": panel_id, "version": 1, "mode": "dots", "scale": scale, "color": {"stat": "mean", "layer": "X"},
                "size": {"stat": "fraction_of_cells", "layer": "counts"}, "cellAxis": {"type": "cell-group", "key": "cell-grouping-g"},
                "sections": [{"source": "gene-signature-up", "rows": "genes"}, {"source": "gene-signature-one", "rows": "set"}]}
    return case("dots_signature", {
        "gene-signature-up": signature("gene-signature-up", UP), "gene-signature-one": signature("gene-signature-one", UP[:1]),
        "cell-grouping-g": {"id": "cell-grouping-g", "version": 1, "partitionings": [{"source": obs("population"), "unticked": ["c:group_c"]}]},
        "cell-gene-a": dots("cell-gene-a", "z_groups"), "cell-gene-b": dots("cell-gene-b", "z_pooled")},
        ["signature_up_down"])


def signature_score():
    """A clipped z-score mean with down genes on each rule, a constant and a non-finite gene, and the control-adjusted score with its seed."""
    return case("signature_score", {
        "gene-signature-a": signature("gene-signature-a", UP, DOWN, clip=2),
        "gene-signature-b": signature("gene-signature-b", UP, DOWN, clip=2, down_weight="side"),
        "gene-signature-c": signature("gene-signature-c", [*UP[:3], CONSTANT, NON_FINITE]),
        "gene-signature-d": signature("gene-signature-d", UP, method="control_adjusted", seed=3, bins=5, controls=3)},
        ["signature_constant", "signature_non_finite"])


def linked_panels():
    """A table filter, a grouping made from it, a plot and a count plot, in one set."""
    return case("linked_panels", {
        "cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
                         "searchBuilderConfig": rows_where("population", "group_b")},
        "cell-grouping-b": {"id": "cell-grouping-b", "version": 1,
                            "partitionings": [{"source": {"type": "table", "key": "cell-table-a"}}, {"source": obs("population")}]},
        "cell-plot-c": {"id": "cell-plot-c", **umap(color={"type": "cell-group", "key": "cell-grouping-b"}), "tableFilter": "cell-table-a"},
        "cell-count-d": {"id": "cell-count-d", "version": 1, "mode": "bar", "x": {"source": {"type": "cell-group", "key": "cell-grouping-b"}}}},
        [])


def d1(filtered):
    """D1: the rows passing table A's filter make grouping B, and A shows B as a column; filtered, A also filters on that column (section 5)."""
    table = {"id": "cell-table-a", "columns": [{"type": "cell-group", "key": "cell-grouping-b"}]}
    if filtered:
        table["searchBuilderConfig"] = rows_where("cell-group_cell-grouping-b_main", "x")
        table["searchBuilderConfig"]["criteria"][0]["origData"] = "cell-group_cell-grouping-b_main"
    return case("d1_filtered" if filtered else "d1_shown", {
        "cell-table-a": table,
        "cell-grouping-b": {"id": "cell-grouping-b", "version": 1, "partitionings": [{"source": {"type": "table", "key": "cell-table-a"}}]}}, [])


def panels_24():
    """Twelve tables and twelve groupings in a chain, each reading the one before it: acyclic, and 24 panels for the ordering to carry."""
    configs = {}
    for i in range(1, 25):
        panel_id = f"cell-table-{i:02d}" if i % 2 else f"cell-grouping-{i:02d}"
        if i % 2:
            columns = [{"type": "obs", "key": "population"}] if i == 1 else [{"type": "cell-group", "key": f"cell-grouping-{i - 1:02d}"}]
            configs[panel_id] = {"id": panel_id, "columns": columns, "searchBuilderEnabled": True}
        else:
            configs[panel_id] = {"id": panel_id, "version": 1, "partitionings": [{"source": {"type": "table", "key": f"cell-table-{i - 1:02d}"}}]}
    return case("panels_24", configs, [])


def grid_64():
    """A Cell Count over 64 by 64 bins: test 11's summary of a grid."""
    return case("grid_64", {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "hist2d",
                                              "x": source("ties", method="equal_width", bins=64), "y": source("signed", method="equal_width", bins=64)}}, [])


def top_level_factor():
    """A top_level value on a hist2d and a heatmap, its factor a store column (the plain and the binned grid) and a Cell Grouping panel."""
    def counted(panel_id, mode, factor):
        axes = {"x": source("t12"), "y": source("t9")} if mode == "heatmap" else {"x": source("ties", method="equal_width", bins=3), "y": source("signed", method="equal_width", bins=2)}
        return {"id": panel_id, "version": 1, "mode": mode, **axes, "value": {"kind": "top_level", "factor": {"source": factor}}}
    grouping = {"id": "cell-grouping-g", "version": 1, "partitionings": [{"source": obs("population")}]}
    return case("top_level_factor", {
        "cell-grouping-g": grouping,
        "cell-count-a": counted("cell-count-a", "hist2d", obs("population")), "cell-count-b": counted("cell-count-b", "heatmap", obs("population")),
        "cell-count-c": counted("cell-count-c", "hist2d", {"type": "cell-group", "key": "cell-grouping-g"}),
        "cell-count-d": counted("cell-count-d", "heatmap", {"type": "cell-group", "key": "cell-grouping-g"})}, [])


CASES = [embedding_gene(), embedding_masked(), histogram_numeric(), equal_count_and_log(), bar_split(), grouping_mixed(), dots_signature(),
         signature_score(), linked_panels(), d1(False), d1(True), panels_24(), grid_64(), top_level_factor()]
