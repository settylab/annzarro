"""Evaluators of the family groups: the rule ``groups.build`` (see the package docstring).

The groups of a Cell Grouping are server math (``annzarro/core/cell_groups.py``): the function builds the body the page sends from the panel's
stored configuration (``requests.grouping_request``) and runs the product's own ``parse_request``, ``plan`` and ``compute`` in process, as
``annzarro/server/routes/cell_groups.py`` does, over the cells shown (``ctx.rows``; the body's ``subset`` stays empty: the rows are what
the subset resolved to). Nothing is binned or grouped here; the reference ``group_cells`` is the second party of the tests.

What the request needs from other elements, read as what they returned: a table source's rows passing (``table.filter`` ``rows``, positions among
the cells shown, sent as a bitset), a signature source's recipe (the panel's stored configuration, as the page sends it) and a grouping source's
stored recipe. A factor element carries a ``groups.build`` step too (its own ``rest`` and levels): its numbers are the grouping's, so a factor
returns nothing.

Chosen, because the server does not name a group (it keys a group by level ids): a group's name is its key's level ids joined by the step's
``separator`` (`` | ``), a category's ``c:`` dropped; the page's own titles (a rename, a bin's label) are not modelled.
"""
import numpy as np

from annzarro.agent.plotspec import page_recipe, requests
from annzarro.core import cell_sources

SEPARATOR = " | "
_GROUPS_ASPECT = "groups"
_TABLE, _GROUP = requests._TABLE, requests._GROUP          # read from the server's own lists, as the request builder does
_SCORE = next(t for t in cell_sources.NOT_STORED if t != _GROUP)


def _refused(reason, message=None, limit=None):
    from annzarro.agent.plotspec.evaluate import Refused
    return Refused(reason, message, limit)


def _shown_rows(ctx):
    """The cells shown, sorted dataset rows (None: every cell)."""
    return ctx.rows


def _int32_codes(codes):
    """The product's codes (``uint8`` 255 or ``uint16`` 65535 for a cell in no group) as ``int32`` with -1 there."""
    codes = np.asarray(codes)
    none = np.iinfo(codes.dtype).max
    return np.where(codes == none, -1, codes.astype(np.int64)).astype(np.int32)


def _level_name(level_id):
    return level_id[2:] if level_id.startswith("c:") else level_id


def _n_shown(ctx, rows):
    from annzarro.core import cell_sources
    if rows is not None:
        return int(rows.size)
    with cell_sources.root(ctx.reader, ctx.path) as root:
        return int(cell_sources.n_cells(root))


def _table_rows(ctx, panel, n_shown):
    """The cells of the table ``panel`` that pass its filter, as positions among the cells shown."""
    nodes = [n for n, node in ctx.spec["nodes"].items() if node.get("panel") == panel]
    filtered = [n for n in nodes if any(s["rule"].split("@")[0] == "table.filter" for s in ctx.spec["nodes"][n].get("steps") or [])]
    if not nodes:
        raise _refused("input_not_ok", f"The table {panel!r} is not in the specification.")
    if not filtered:
        return np.arange(n_shown, dtype=np.int64)                  # a table with no filter passes every cell
    made = ctx.result(filtered[0], "table.filter")
    if made is None or made.get("rows") is None:
        raise _refused("input_not_ok", f"The rows of the table {panel!r} were not computed.")
    rows = np.asarray(made["rows"], dtype=np.int64)
    if rows.size and (rows.min() < 0 or rows.max() >= n_shown):
        raise _refused("input_not_ok", f"The rows of the table {panel!r} are not positions among the {n_shown} cells shown.")
    return rows


def _recipe_of(config, source):
    """The recipe the page sends for a signature used as a factor: its stored configuration cleaned as the page does, scored by the source's
    ``column`` (the method) and ``layer`` where it names them (``utils/group-host.js`` ``scoreUpstream``)."""
    return page_recipe.page_recipe(config, source.get("column") or None, layer=source.get("layer") or None)


def _collect(ctx, config, n_shown, tables, inline, depth):
    """The tables and inline recipes the partitionings of ``config`` (and of the groupings they use) need, by ``requests.source_id``."""
    if depth > requests.MAX_NESTING:
        raise _refused("grouping_nesting", f"Groupings nest at most {requests.MAX_NESTING} deep.", requests.MAX_NESTING)
    for part in config.get("partitionings") or []:
        source = part.get("source") or {}
        kind, sid = source.get("type"), requests.source_id(source) if source.get("type") else None
        if kind == _TABLE:
            tables[sid] = {"length": n_shown, "rows": _table_rows(ctx, source.get("key"), n_shown)}
        elif kind == _SCORE:
            panel = ctx.config(source.get("key"))
            if not panel:
                raise _refused("input_not_ok", f"The signature {source.get('key')!r} has no stored configuration.")
            inline[sid] = {"recipe": _recipe_of(panel, source)}
        elif kind == _GROUP:
            inner = ctx.config(source.get("key"))
            if not inner:
                raise _refused("input_not_ok", f"The grouping {source.get('key')!r} has no stored configuration.")
            inline[sid] = {"grouping": inner}
            _collect(ctx, inner, n_shown, tables, inline, depth + 1)


def _grouping_of(ctx, config, rows):
    """The product's ``GroupingResult`` of the grouping ``config`` over ``rows``, as the route computes it; ``Refused`` where it refuses."""
    from annzarro.core import cell_groups, group_features
    from annzarro.core.gene_score import ScoreError
    n_shown = _n_shown(ctx, rows)
    tables, inline = {}, {}
    _collect(ctx, config, n_shown, tables, inline, 1)
    try:
        body = requests.grouping_request(config, {"tables": tables, "inline": inline, "want": {"codes": True}})
        parsed = cell_groups.parse_request(body)
        plan = group_features.plan(ctx.reader, ctx.path, parsed)
        if plan.groups.tier == "refused":
            raise _refused("groups_too_expensive", "The grouping is estimated past the limit of the cost tiers.")
        if plan.groups.tier == "confirm":
            raise _refused("confirmation_required", "The grouping asks for a confirmation the evaluator does not give.")
        events = group_features.compute(plan, rows, grouping_event=True)
        try:
            grouping = next((payload for kind, payload in events if kind == "grouping"), None)
        finally:
            events.close()
    except ScoreError as e:
        raise _refused(e.reason, e.message, e.extra.get("limit")) from e
    except ValueError as e:                                       # a body the page's mapper does not make (nesting)
        raise _refused("bad_request", str(e)) from e
    if grouping is None:
        raise _refused("failed", "The product gave no grouping.")
    if grouping.refused is not None:
        raise _refused(grouping.refused.get("reason", "refused"), str(grouping.refused), grouping.refused.get("limit"))
    return grouping


NOT_IN_ANY_GROUP = "Not in any group"                      # what the page writes for a cell in no group (utils/vocabulary.js ``notInAnyGroup``)


def named_cells(config, grouping):
    """The group of each cell as a table's column names it. Known here for one factor whose groups are categories with no name or level of the
    user's: a group is then called by its category. Any other name (several factors, bins, a rename) is the page's: ``needs_page``."""
    parts = config.get("partitionings") or []
    named = len(parts) != 1 or parts[0].get("labels") or config.get("groupOverrides") or config.get("visible")
    if named or grouping.partitionings[0].get("boolean") or not all(len(g["key"]) == 1 and g["key"][0].startswith("c:") for g in grouping.groups):
        raise _refused("needs_page", "The names of this grouping's groups are the page's.")
    names = [g["key"][0][2:] for g in grouping.groups] + [NOT_IN_ANY_GROUP]
    return [names[c] for c in _int32_codes(grouping.codes).tolist()]


def groups_build(ctx, node_id, node, step):
    """``groups.build`` of a grouping's ``groups`` element: groups (names), sizes, cells_grouped and the codes (int32, -1 in no group)."""
    if node.get("aspect") != _GROUPS_ASPECT:
        return {}
    config = ctx.config(node.get("panel"))
    grouping = _grouping_of(ctx, config, _shown_rows(ctx))
    separator = step.get("separator") if step.get("separator") is not None else SEPARATOR
    return {"groups": [separator.join(_level_name(i) for i in g["key"]) for g in grouping.groups],
            "sizes": [int(g["n"]) for g in grouping.groups], "cells_grouped": int(grouping.n_grouped),
            "codes": _int32_codes(grouping.codes), "n_small": int(grouping.small["n_small"]),
            "n_small_cells": int(grouping.small["n_cells"])}


EVALUATORS = {"groups.build": groups_build}
