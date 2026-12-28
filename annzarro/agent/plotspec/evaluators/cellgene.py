"""Evaluators of the family cellgene: the statistics, scalings, one-row steps and colour range of a Cell-Gene Plot (see the package docstring).

The server's part is the moments of each feature in each group: the page's request asks ``core/group_features`` for the five moments of
every gene row (and of the score of a one-row section), and the evaluator runs the product's ``plan_work`` and ``accumulate`` over the
groups of the cell axis, which the grouping's own node made (``groups.build``: ``codes``, ``groups``). What the page derives from the moments
(a statistic, a scaling, a one-row section's combination, the colour range) is JavaScript: the reference functions of
``reference/stats.py`` and ``reference/page.py`` compute it, and the ``core/group_statistics`` port gives a set row's own reference.

The plan (which features the plot asks for, which row reads which) is ``planFeatures`` of ``static/js/panels/cell-gene/sections.js``, ported
here for what a stored configuration holds: sections of a Gene Signature (rows ``genes``, ``set``, ``both``), single genes, the Color, Size and
Height statistics, the grouping's threshold and clip. One panel is computed once per evaluation (``ctx`` keeps it).

Not done, with the reason (``Refused`` with a reason, or the rule gives no step):

- a section whose source is no Gene Signature (a gene table's genes come from the table's own node): ``Refused("unsupported_source")``;
- a cell axis that is an obs column (the axis node holds no groups): ``Refused("input_not_ok")``;
- a group the page does not draw: the grouping's own ``visible`` (or an old ``off`` entry), an upstream grouping's that does, or the plot's own
  ``Choose levels`` (``cellAxis.unticked``, ``fixed``, an older ``levels``). The page narrows the reply by group key before the model, which the
  groups node does not return, so every number across groups would be that of groups the page does not draw: ``Refused("groups_turned_off")``;
- a z Scale under z-score mean: the page's normaliser deletes it, so ``scale.z_*`` has no drawn number (``Refused("scale_not_drawn")``);
- the Height statistic of 3D, a one-row step with no row, several boxes where the registry declares scalars: ``Refused`` with the reason, so no
  declared output is silently absent;
- the boxes over cells (``gene_cells``, ``group_cells``: the server's ``boxes`` shape reads cells) and a plot with a row for a gene the dataset lacks
  (whether the page's boxes hold that row is not traced): ``Refused``. The registry declares each number of a box as a scalar, so a plot of several
  boxes has no place for them (the numbers are given as lists once the registry declares lists, for one box as they are), and the arrays of a box
  (``hist``, ``low``, ``high``, ``outliers``) are given for one box only;
- the swarm's sample (``swarm.sample``): the builder makes no step of that rule.
"""
import json
import math

import numpy as np

from annzarro.agent import facts, names_cache
from annzarro.agent.plotspec import requests
from annzarro.agent.plotspec.reference import page as page_ref
from annzarro.agent.plotspec.reference import stats as stats_ref

_GROUP = requests._GROUP          # read from the server's own list, as the request builder does
DEFAULT_LAYER = "X"
DEFAULT_COLOR = {"stat": "mean", "layer": DEFAULT_LAYER}
DEFAULT_SIZE = {"stat": "fraction_of_cells", "layer": DEFAULT_LAYER}
ZSCORE = "zscore_mean"
THRESHOLDED = ("fraction_of_cells", "mean_expressing")
CHANNELS = ("color", "size", "height")

#: sections.js ROW_RULE: what a one-row section shows under each statistic
ROW_RULE = {
    "mean": {"plan": "rows", "how": "rows_mean", "down_score": "mean", "own_scale": False},
    "mean_vs_rest": {"plan": "rows", "how": "rows_mean", "down_score": "mean", "own_scale": False},
    "zscore_mean": {"plan": "score", "method": "zscore_mean", "own_scale": False},
    "fraction_of_cells": {"plan": "any", "own_scale": False},
    "mean_expressing": {"plan": "rows", "how": "rows_mean", "own_scale": False},
    "sum": {"plan": "rows", "how": "rows_sum", "own_scale": True},
    "sd": {"plan": "rows", "how": "rows_mean", "own_scale": False},
    "count": {"plan": "count", "own_scale": False},
}

#: the keys of a Gene Signature's configuration that the score route reads (utils/gene-signature.js serverRecipe)
_RECIPE_KEYS = ("down_weight", "clip", "seed", "bins", "controls", "detect_above")


def _refused(reason, message=None, limit=None, hint=None):
    from annzarro.agent.plotspec.evaluate import Refused          # imported late: evaluate imports this package
    return Refused(reason, message, limit, hint)


#: the statistics the page cannot compute on a layer with negative values (``statisticAvailability``, utils/cell-gene-model.js)
_NEEDS_NO_NEGATIVES = ("fraction_of_cells", "mean_expressing")


def _refuse_layers_that_cannot(ctx, specs):
    """Refuse the panel where the page draws nothing: a statistic of ``_NEEDS_NO_NEGATIVES`` on a layer whose KIND is signed
    (``core/matrix_kind``, from a sample of the layer, never from the cells asked for), or whose kind cannot be read."""
    from annzarro.core import gene_score
    for spec in specs:
        if not spec or spec["stat"] not in _NEEDS_NO_NEGATIVES:
            continue
        try:
            kind = gene_score.kind_of(ctx.reader, ctx.path, spec.get("layer") or DEFAULT_LAYER)["kind"]
        except Exception as error:                       # a kind that is not known is not taken to be a harmless one
            raise _refused("kind_unknown", str(error), hint="What the layer holds could not be read, so this statistic is not given.") from error
        if kind == "signed":
            raise _refused("negative_values", hint="Fraction of cells and mean of expressing cells cannot be computed on a layer with "
                                                    "negative values: name another layer.")


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _rule_of(step):
    return step["rule"].partition("@")[0]


def _declared(rule_id, name):
    """The kind the registry declares for an output of a rule, or None when it declares none."""
    out = (facts.rules().get(rule_id) or {}).get("outputs") or {}
    return (out.get(name) or {}).get("kind")


def _shaped(rule_id, name, array, shape):
    """``array`` as the output's kind holds it: a grid keeps ``shape``, a list is flat; None when the rule declares no such output."""
    kind = _declared(rule_id, name)
    if kind is None:
        return None
    flat = np.asarray(array, dtype=np.float64).reshape(-1)
    return flat.reshape(shape) if kind == "grid" else flat


def _finite_extent(values):
    finite = np.asarray(values, dtype=np.float64)
    finite = finite[np.isfinite(finite)]
    return (float(finite.min()), float(finite.max())) if finite.size else (None, None)


# ------------------------------------------------------------------------------------------------ the configuration

def _clip_of(fields):
    """utils/group-statistics.js ``clipOf``: a number above 0, null for no clip, else the default."""
    c = (fields or {}).get("clip", "absent")
    if c is None:
        return None
    return float(c) if _is_number(c) and c > 0 else 10.0


def _threshold_of(fields):
    v = (fields or {}).get("detect_above")
    return v if _is_number(v) and v >= 0 else 0


def _statistic(raw):
    """A channel of the normalised configuration (``_normalize``: an old id is its current one, an invalid one the default) as ``{stat, layer?, detect_above?}``."""
    out = {"stat": raw["stat"]}
    if raw["stat"] != "count":
        out["layer"] = raw["layer"]
    if _is_number(raw.get("detect_above")):
        out["detect_above"] = raw["detect_above"]
    return out


def _with_grouping_threshold(spec, threshold):
    """sections.js ``withGroupingThreshold`` for one channel: the grouping's threshold fills a channel with none of its own."""
    if spec is None or not _is_number(threshold) or threshold == 0 or _is_number(spec.get("detect_above")):
        return spec
    return {**spec, "detect_above": threshold}


#: options.js ``SCALES`` (``Config.DEFAULTS.COLOR_SCALES``) and ``DIVERGING_SCALES``; ``utils/signed-colour.js`` for the signed statistics
_COLOR_SCALES = ("Greys", "YlGnBu", "Greens", "YlOrRd", "Bluered", "RdBu", "Reds", "Blues", "Picnic", "Rainbow", "Portland", "Jet", "Hot",
                 "Blackbody", "Earth", "Electric", "Viridis", "Cividis", "Inferno", "Magma", "Plasma")
_DIVERGING = ("RdBu", "Picnic", "Bluered")
_Z_SCALINGS = ("z_groups", "z_pooled")
_SIGNED_STATISTICS = ("zscore_mean", "mean_vs_rest")


def _scaling_of(config):
    """The normalised scale (``_normalize`` drops an unknown one, ``none`` and a z Scale under z-score mean: the page deletes those)."""
    return config.get("scale", "none")


def _centre_of(config, color, scaling):
    """options.js ``styleOf``'s ``center``: a stored Center on a diverging map, 0 on a signed colour with no map picked and no Center, else none.
    ``scaling`` is the normalised one."""
    picked = config.get("colorScale") in _COLOR_SCALES
    signed = scaling in _Z_SCALINGS or color["stat"] in _SIGNED_STATISTICS
    scale = config["colorScale"] if picked else ("RdBu" if signed else "Reds")
    stored = config.get("center") if _is_number(config.get("center")) else None
    if stored is not None and scale in _DIVERGING:
        return stored
    return 0 if not picked and stored is None and signed else None


def _stored_off(visible):
    """group-visible.js: whether a stored ``visible`` can turn a group off (``only`` always may; ``except`` does with a key)."""
    return isinstance(visible, dict) and (visible.get("mode") == "only" or (visible.get("mode") == "except" and bool(visible.get("keys"))))


def _grouping_turns_off(ctx, panel, depth=0):
    """Whether the grouping ``panel``, or one a factor of it is made of, can turn a group off (``visible``; an 0.8.2 entry's ``off``)."""
    config = ctx.config(panel)
    if _stored_off(config.get("visible")):
        return True
    if depth > 8:
        return True
    for part in config.get("partitionings") or []:
        source = part.get("source") if isinstance(part, dict) else None
        if isinstance(source, dict) and source.get("type") == _GROUP and isinstance(source.get("key"), str):
            if _grouping_turns_off(ctx, source["key"], depth + 1):
                return True
    return False


def _axis_turns_off(axis):
    """plot-levels.js ``choice``: the cell axis' own ``unticked`` list, a ``fixed`` list, or an older link's ``levels``."""
    axis = axis if isinstance(axis, dict) else {}
    return bool(axis.get("unticked")) or axis.get("fixed") is True or bool(axis.get("levels"))   # normalised: ``levels`` stays only with no ``ticked``


def _refuse_groups_off(ctx, config, grouping_panel):
    if _axis_turns_off(config.get("cellAxis")) or _grouping_turns_off(ctx, grouping_panel):
        raise _refused("groups_turned_off", "A group the page does not draw is on in the groups node: the numbers across groups are not computed.")


# ------------------------------------------------------------------------------------------------ the sections

def _section_genes(recipe_genes, recipe_down, has_gene):
    """sections.js ``sectionGenes``: the up genes then the down genes, each once, those the dataset has; ``down`` of them are down genes."""
    seen, genes, down = set(), [], 0
    for name in [*recipe_genes, *recipe_down]:
        if not isinstance(name, str) or name in seen:
            continue
        seen.add(name)
        if has_gene(name):
            genes.append(name)
            down += name not in recipe_genes
    return genes, down, len(seen)


def _source_entry(ctx, panel, index, has_gene, per_group=False):
    """The resolved source of section ``index`` (a Gene Signature): genes, down count, the recipe a score of it is asked with."""
    node = ctx.spec["nodes"].get(f"{panel}#section:{index}") or {}
    holder = step = None
    for name in node.get("inputs") or []:
        found = ctx.spec["nodes"].get(name) or {}
        step = next((s for s in found.get("steps") or [] if _rule_of(s) == "signature.genes"), None)
        if step is not None:
            holder = found
            break
    if step is None:
        raise _refused("unsupported_source", "A section whose source is no Gene Signature is not computed.")
    up, down_names = list(step.get("genes") or []), list(step.get("down") or [])
    down_names = [g for g in down_names if g not in set(up)]
    genes, down, total = _section_genes(up, down_names, has_gene)
    fields = ctx.config(holder["panel"])
    base = {"genes": up, "down": down_names, "version": 1, **{k: fields[k] for k in _RECIPE_KEYS if k in fields}}
    from annzarro.core import cost_limits
    over = total > cost_limits.get("genes_per_section") and not per_group
    return {"title": str(fields.get("title") or holder["panel"]), "genes": [] if over else genes, "all_genes": genes, "down": down, "over": over,
            "base": base, "up": up, "down_names": down_names}


def _score_recipe(entry, column, layer, extra=None):
    """source-resolve.js ``scoreRecipe``: the source's recipe read by ``column`` (a method) on ``layer``; ``extra`` asks the any-gene form."""
    base = {**entry["base"], "method": column, "input": layer}
    if extra and extra.get("any_gene"):
        up = entry["up"]
        base.update({"genes": list(up) if up else list(entry["down_names"]), "down": [], "detect_above": extra["detect_above"]})
    return base


def _entries(ctx, panel, config, has_gene, one_row_fits):
    """entry-list.js ``planEntriesOf`` over the configured sections (a ``both`` section is its genes, then its one row)."""
    out = []
    for of, section in enumerate(config.get("sections") or []):
        if not isinstance(section, dict):
            continue
        if isinstance(section.get("gene"), str) and "source" not in section:
            gene = section["gene"]
            out.append({"of": of, "single": True, "genes": [gene] if has_gene(gene) else [], "down": 0, "title": "", "rows": "genes",
                        "entry": None})
            continue
        for rows in (("genes", "set") if section.get("rows") == "both" else (section.get("rows") or "genes",)):
            source = _source_entry(ctx, panel, of, has_gene)
            through = rows == "set" and source["over"] and one_row_fits(source)
            out.append({"of": of, "single": False, "rows": rows, "genes": source["all_genes"] if through else source["genes"],
                        "down": source["down"], "title": section.get("title") or source["title"], "entry": source})
    return out


# ------------------------------------------------------------------------------------------------ the plan (planFeatures)

def _row_rule(stat, down):
    """sections.js ``rowRule``: a source with down genes cannot be combined from its rows, so the rule's down score stands in."""
    rule = ROW_RULE[stat]
    if down > 0 and rule.get("down_score"):
        return {"plan": "score", "method": rule["down_score"], "down_mean": True}
    return rule


def _needs_threshold(stat):
    return stat in THRESHOLDED


def _plan(entries, color, size, height, threshold, clip):
    """sections.js ``planFeatures``: ``(features, rows)``; ``features`` maps a feature's key to its wire, ``rows`` are the matrix rows in order."""
    features = {}
    shared = {}
    own = lambda spec: spec["detect_above"] if _is_number(spec.get("detect_above")) else threshold          # noqa: E731
    for spec in (color, size, height):
        if spec and spec["stat"] != "count" and _needs_threshold(spec["stat"]) and spec.get("layer") not in shared:
            shared[spec.get("layer")] = own(spec)

    def threshold_for(stat, spec):
        return own(spec) if _needs_threshold(stat) else shared.get(spec.get("layer"), threshold)

    def add(wire):
        key = json.dumps(wire, sort_keys=True)
        features.setdefault(key, wire)
        return key

    def gene(name, stat, spec):
        wire = {"kind": "gene", "name": name, "layer": spec.get("layer") or DEFAULT_LAYER, "detect_above": threshold_for(stat, spec)}
        if stat == ZSCORE:
            wire.update({"detect_above": 0, "transform": "zscore", "clip": clip})
        return add(wire)

    def score(entry, column, layer, extra=None):
        recipe = _score_recipe(entry["entry"], column, layer, extra)
        return add({"kind": "score", "recipe": recipe, "column": column, "layer": layer, "above": 0})

    def stat_of(spec, genes):
        if not spec:
            return None
        return [None for _ in genes] if spec["stat"] == "count" else [gene(g, spec["stat"], spec) for g in genes]

    def one_row(spec, entry):
        down = entry["down"]
        rule = _row_rule(spec["stat"], down)
        if rule["plan"] == "count":
            return {"step": "count", "rule": "row.count"}
        layer = spec.get("layer") or DEFAULT_LAYER
        if rule["plan"] == "score":
            name = "row.downMean" if rule.get("down_mean") else f"row.{spec['stat']}"
            return {"step": rule["method"], "key": score(entry, rule["method"], layer), "rule": name}
        if rule["plan"] == "any":
            key = score(entry, "fraction_of_genes", layer, {"any_gene": True, "detect_above": threshold_for("fraction_of_cells", spec)})
            return {"step": "any", "key": key, "any": True, "rule": "row.fraction_of_cells"}
        genes = entry["genes"]
        up = genes[:len(genes) - down] if len(genes) > down else genes
        return {"step": rule["how"], "keys": [gene(g, spec["stat"], spec) for g in up], "rule": f"row.{spec['stat']}"}

    rows = []
    for index, entry in enumerate(entries):
        genes = entry["genes"]
        if not genes:
            if not entry["single"]:
                rows.append({"kind": "empty", "section": index, "label": entry["title"]})
            continue
        if entry["rows"] == "set":
            row = {"kind": "set", "section": index, "label": entry["title"], "up": len(genes) - entry["down"], "down": entry["down"],
                   "color": one_row(color, entry), "size": one_row(size, entry) if size else None}
            if height:
                row["height"] = {"keys": stat_of(height, genes)}
            rows.append(row)
            continue
        c, z, h = stat_of(color, genes), stat_of(size, genes), stat_of(height, genes)
        for k, g in enumerate(genes):
            row = {"kind": "gene", "section": index, "label": g, "color": c[k], "size": z[k] if z else None}
            if h:
                row["height"] = h[k]
            rows.append(row)
    return features, rows


# ------------------------------------------------------------------------------------------------ the moments

def _groups_of(ctx, panel):
    """``(codes, k, grouping panel)``: one code per shown cell in ``0..k-1``, ``k`` for a cell in no group; from the groups node of the cell axis."""
    axis = ctx.spec["nodes"].get(f"{panel}#axis") or {}
    for name in axis.get("inputs") or []:
        made = ctx.result(name, "groups.build")
        if made and "groups" in made and "codes" in made:
            k = len(made["groups"])
            codes = np.asarray(made["codes"]).astype(np.int64)
            codes[(codes < 0) | (codes >= k)] = k
            return codes, k, ctx.spec["nodes"][name]["panel"]
    raise _refused("input_not_ok", "The cell axis has no groups: its grouping gave none.")


def _moments(ctx, features, codes, k):
    """The product's moments of every feature in every group: ``{key: float64 [k, 5] or None}`` (None: the gene or score is not there)."""
    if not features:
        return {}
    from annzarro.core import cell_groups as cg
    from annzarro.core import group_features as gf
    wires = [{"id": f"f{i}", **wire} for i, wire in enumerate(features.values())]
    try:
        work = gf.plan_work(ctx.reader, ctx.path, gf.parse_features(wires), ())
        sizes = np.bincount(codes, minlength=k + 1)[:k]
        result = None
        for event, payload in gf.accumulate(work, ctx.reader, ctx.path, ctx.rows, codes, k, sizes=sizes):
            if event == "result":
                result = payload
    except cg.GroupError as e:
        raise _refused(getattr(e, "reason", "refused"), str(e), (getattr(e, "extra", None) or {}).get("limit")) from e
    out = {}
    for key, status, block in zip(features, result.feature_status, result.features):
        out[key] = None if status["status"] in ("missing", "constant", "no_score") else np.asarray(block, dtype=np.float64)
    return out


# ------------------------------------------------------------------------------------------------ buildMatrix

def _id_of(stat, layer, threshold):
    return f"{stat}|{'' if stat == 'count' else layer}|{threshold if _needs_threshold(stat) else ''}"


def _own_id(step, channel):
    """sections.js ``rowQuantity``'s id: the colour bar or size legend a one-row section's values are on."""
    t = channel.get("detect_above") or 0
    shared = _id_of(channel["stat"], channel.get("layer"), t)
    if channel["stat"] == "count" or step == "count":
        return shared
    if step == ZSCORE:
        return _id_of(ZSCORE, channel.get("layer"), 0)
    if step == "rows_sum":
        return f"rows_sum|{shared}"
    return shared


class _Matrix:
    """What ``buildMatrix`` makes for the Color and Size channels: raw values, rows, references, the scaled colour."""

    def __init__(self):
        self.rows, self.raw, self.size, self.references, self.scaled = [], None, None, [], None


def _build_matrix(plan_rows, moments_of, sizes, color, size, scaling):
    from annzarro.core import group_statistics as core_stats
    G = len(sizes)
    R = len(plan_rows)
    raw = np.full(R * G, np.nan)
    size_values = np.full(R * G, np.nan) if size else None
    references, kept = [], []

    def one(spec, key):
        if spec["stat"] == "count":
            return stats_ref.group_statistic("count", None, sizes)
        m = moments_of(key)
        return stats_ref.group_statistic(spec["stat"], m) if m is not None else None

    def one_row(part, spec):
        if spec["stat"] == "count":
            return stats_ref.group_statistic("count", None, sizes), None
        if "key" in part:
            m = moments_of(part["key"])
            return (stats_ref.group_statistic(spec["stat"], m), m) if m is not None else (None, None)
        listed = [m for m in (moments_of(k) for k in part["keys"]) if m is not None]
        return (stats_ref.row_step(part["step"], spec["stat"], listed, G) if listed else None), None

    for r, row in enumerate(plan_rows):
        at = r * G
        info = {"kind": row["kind"], "label": row["label"], "section": row["section"]}
        if row["kind"] == "gene":
            c = one(color, row["color"])
            if c is not None:
                raw[at:at + G] = c
            if size:
                z = one(size, row["size"])
                if z is not None:
                    size_values[at:at + G] = z
            m = None if color["stat"] == "count" else moments_of(row["color"])
            references.append(stats_ref.pooled_reference(m) if m is not None else None)
        elif row["kind"] == "set":
            values, m = one_row(row["color"], color)
            if values is not None:
                raw[at:at + G] = values
            references.append(stats_ref.pooled_reference(m) if m is not None else None)
            info["own"] = {"color": _own_id(row["color"]["step"], color)}
            info["rule"] = {"color": row["color"]["rule"]}
            if size and row["size"]:
                z, _ = one_row(row["size"], size)
                if z is not None:
                    size_values[at:at + G] = z
                info["rule"]["size"] = row["size"]["rule"]
        else:
            references.append(None)
        kept.append(info)
    made = _Matrix()
    made.rows, made.raw, made.size = kept, raw, size_values
    made.references = [ref if ref is not None else core_stats.across_groups(raw, r, G) for r, ref in enumerate(references)]
    made.fallback = [ref is None for ref in references]
    made.shape = (R, G)
    return made


# ------------------------------------------------------------------------------------------------ one panel

class _Panel:
    """Everything of one Cell-Gene panel the rules read, made once."""


def _panel(ctx, node):
    memo = ctx.__dict__.setdefault("_cellgene_panels", {})
    panel = node["panel"]
    if panel not in memo:
        memo[panel] = _make(ctx, panel)
    return memo[panel]


def _make(ctx, panel):
    config = ctx.config(panel)
    names = names_cache.names(ctx.path, "genes")            # names that are not read (``NotRead``) are ``names_not_read`` in the answer (evaluate.py)
    codes, k, grouping_panel = _groups_of(ctx, panel)
    _refuse_groups_off(ctx, config, grouping_panel)
    grouping = ctx.config(grouping_panel)
    threshold, clip = _threshold_of(grouping), _clip_of(grouping)
    mode = config.get("mode") if config.get("mode") in ("dots", "heatmap", "box", "violin", "swarm") else "dots"
    color = _with_grouping_threshold(_statistic(config["color"]), threshold)
    size = _with_grouping_threshold(_statistic(config["size"]), threshold) if mode == "dots" else None
    height = None
    if config.get("view") == "3d" and isinstance(config.get("height"), dict):
        height = _with_grouping_threshold(_statistic(config["height"]), threshold)
    _refuse_layers_that_cannot(ctx, (color, size, height))

    def fits(source):
        return not height and all(_row_rule(s["stat"], source["down"])["plan"] in ("count", "score", "any") for s in (color, size) if s)

    entries = _entries(ctx, panel, config, names.__contains__, fits)
    features, rows = _plan(entries, color, size, height, threshold, clip)
    held = _moments(ctx, features, codes, k)
    sizes = np.bincount(codes, minlength=k + 1)[:k].astype(np.float64)
    out = _Panel()
    out.config, out.mode, out.color, out.size, out.height = config, mode, color, size, height
    out.entries, out.features, out.rows, out.k, out.sizes = entries, features, rows, k, sizes
    out.scaling = _scaling_of(config)
    out.centre = _centre_of(config, color, out.scaling)
    out.matrix = _build_matrix(rows, lambda key: held.get(key) if key else None, sizes, color, size, out.scaling)
    return out


def _scaled(panel, scaling):
    """The colour matrix under ``scaling`` (page ``scale``), a flat float64 array of rows x groups, and the references it used."""
    m = panel.matrix
    R, G = m.shape
    references = m.references if scaling == "z_pooled" else None
    return stats_ref.group_scaling(m.raw, R, G, scaling, references), (references if scaling == "z_pooled" else None)


# ------------------------------------------------------------------------------------------------ the rules

def _channel_for(panel, stat, step):
    """The channel (name, spec) a statistic step belongs to: the channel with that statistic (and the step's layer when it names one)."""
    layer = step.get("layer")
    found = [(name, spec) for name, spec in zip(CHANNELS, (panel.color, panel.size, panel.height))
             if spec and spec["stat"] == stat and (layer is None or spec.get("layer") in (None, layer))]
    return found[0] if found else None


def _stat(ctx, node_id, node, step):
    rule_id = _rule_of(step)
    stat = rule_id.partition(".")[2]
    panel = _panel(ctx, node)
    found = _channel_for(panel, stat, step)
    if found is None or found[0] == "height":
        raise _refused("not_computed", "The statistic of the Height channel (3D) is not computed.")
    name, _ = found
    m = panel.matrix
    G = m.shape[1]
    index = [r for r, row in enumerate(panel.rows) if row["kind"] == "gene"]
    source = m.raw if name == "color" else m.size
    values = np.asarray(source, dtype=np.float64).reshape(m.shape)[index] if index else np.empty((0, G))
    return {"values": _shaped(rule_id, "values", values, values.shape)}


def _scale(ctx, node_id, node, step):
    rule_id = _rule_of(step)
    scaling = rule_id.partition(".")[2]
    panel = _panel(ctx, node)
    if scaling != panel.scaling:
        raise _refused("scale_not_drawn", "The page does not draw this scaling for this plot (a z Scale under z-score mean is deleted).")
    values, references = _scaled(panel, scaling)
    shape = panel.matrix.shape
    lo, hi = _finite_extent(values)
    made = {"values": _shaped(rule_id, "values", values, shape), "lo": lo, "hi": hi}
    if references is not None:
        made["pooled_mean"] = np.array([r[0] for r in references], dtype=np.float64)
        made["pooled_sd"] = np.array([r[1] for r in references], dtype=np.float64)
    return {name: value for name, value in made.items() if value is not None and _declared(rule_id, name) is not None}


def _row(ctx, node_id, node, step):
    rule_id = _rule_of(step)
    panel = _panel(ctx, node)
    channel = step.get("channel") or "color"
    wanted = {int(i) for i in step.get("sections") or []}
    m = panel.matrix
    G = m.shape[1]
    source = m.raw if channel == "color" else m.size
    if source is None:
        raise _refused("not_computed", "The plot has no such channel.")
    picked = []
    for r, (row, info) in enumerate(zip(panel.rows, m.rows)):
        if row["kind"] != "set" or panel.entries[row["section"]]["of"] not in wanted:
            continue
        if (info.get("rule") or {}).get(channel) == rule_id:
            picked.append(np.asarray(source, dtype=np.float64).reshape(m.shape)[r])
    if not picked:
        raise _refused("not_computed", "No one-row section of the step is drawn under this rule.")
    values = np.vstack(picked)
    return {"values": _shaped(rule_id, "values", values, values.shape)}


def _range(ctx, node_id, node, step):
    panel = _panel(ctx, node)
    m = panel.matrix
    values, _ = _scaled(panel, panel.scaling)
    colour_id = _id_of(panel.color["stat"], panel.color.get("layer"), panel.color.get("detect_above") or 0)
    own = [r for r, info in enumerate(m.rows) if info["kind"] == "set" and panel.scaling == "none" and info["own"]["color"] != colour_id]
    main = [r for r in range(len(m.rows)) if r not in own]
    if not main:
        # drawnColourRange reads ``bars[0]``, the first section's own bar when no row is on the genes' bar: its min..max, no Min, Max or Center
        low, high = page_ref.color_range(np.asarray(values).reshape(m.shape), [own[0]], None, None, None)
        return {"lo": low, "hi": high}
    stored = panel.config.get("limits") is not None             # the page drops the limits an old statistic id stored (``_normalize``)
    limits = step.get("limits") if stored and isinstance(step.get("limits"), (list, tuple)) else (None, None)
    low, high = page_ref.color_range(np.asarray(values).reshape(m.shape), main, *(limits[:2] if len(limits) >= 2 else (None, None)),
                                     panel.centre)
    return {"lo": low, "hi": high}


#: The outputs of a box that are one number: where the registry declares a list of them, it has one entry for each box; where it declares a scalar, the
#: box's own number is given when the plot has one box. The arrays of a box (``hist``, ``low``, ``high``, ``outliers``) are given for one box only: no
#: output kind is a list of lists
_BOX_NUMBERS = ("n", "n_no_value", "n_zero", "n_below", "n_above", "min", "lower", "q1", "median", "q3", "upper", "max", "mean", "sd", "not_drawn")


def _section_of(entries):
    """sections.js ``planFeatures``: the section a row belongs to. A run of consecutive single genes is one section (its first entry's index)."""
    out, run = [], None
    for index, entry in enumerate(entries):
        if not entry["single"]:
            run = None
        elif run is None:
            run = index
        out.append(run if entry["single"] else index)
    return out


def _boxes(ctx, node_id, node, step):
    """The boxes of Box, Violin and Swarm drawn from the matrix, as ``boxesOf`` of utils/box-summary.js makes them: ``gene_groups`` one box per row over
    the groups, ``group_genes`` one box per section and group over the section's rows. The arrangements over cells are the server's ``boxes`` shape
    and are not computed here."""
    from annzarro.agent.plotspec.reference import rows as rows_ref
    panel = _panel(ctx, node)
    arrangement = step.get("boxes") or panel.config.get("boxes") or "gene_groups"
    if panel.mode not in ("box", "violin", "swarm") or arrangement not in ("gene_groups", "group_genes"):
        raise _refused("not_computed", "Only the boxes over the matrix's rows or groups are computed.")
    if any(row["kind"] == "empty" for row in panel.rows):
        raise _refused("not_computed", "A row of a gene the dataset lacks is in the plot: whether the page's boxes hold it is not computed.")
    m = panel.matrix
    values, _ = _scaled(panel, panel.scaling)
    table = np.asarray(values, dtype=np.float64).reshape(m.shape)
    if arrangement == "gene_groups":
        lines = list(table)
    else:
        sections = _section_of(panel.entries)
        order = list(dict.fromkeys(sections[row["section"]] for row in panel.rows))
        lines = [table[[r for r, row in enumerate(panel.rows) if sections[row["section"]] == s], g] for s in order for g in range(table.shape[1])]
    box = panel.config.get("box") if isinstance(panel.config.get("box"), dict) else {}
    whisker = "range" if box.get("whiskers") == "range" else 1.5
    summaries = [rows_ref.box_summary(line, whisker=whisker, extremes=max(table.shape[0], table.shape[1], 20)) for line in lines]
    out = {}
    for name in _BOX_NUMBERS:
        kind = _declared("cellgene.boxes", name)
        if kind is not None and kind.endswith("[]"):
            out[name] = [s[name] for s in summaries]
        elif kind is not None and len(summaries) == 1:           # a scalar output is the box's own number: given when there is one box
            out[name] = summaries[0][name]
    if len(summaries) == 1:
        for name in ("hist", "low", "high", "outliers"):
            if _declared("cellgene.boxes", name) is not None:
                out[name] = summaries[0][name]
    if not out:
        raise _refused("not_computed", "The plot has several boxes and the registry declares a box's numbers as scalars.")
    return out


EVALUATORS = {
    **{f"stat.{s}": _stat for s in stats_ref.STATISTIC_IDS},
    **{f"scale.{s}": _scale for s in stats_ref.SCALINGS if s != "none"},
    **{f"row.{s}": _row for s in (*stats_ref.STATISTIC_IDS, "downMean")},
    "cellgene.range": _range,
    "cellgene.boxes": _boxes,
}
