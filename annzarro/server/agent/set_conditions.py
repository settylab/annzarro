"""Which cells a set chooses, in words made of the set itself: :func:`words`, the one function for the card of a drawing, the finished one and
Activity. An agent's reason may leave it out, and a picture of few cells tells their values. For the user's own pages: a set the dataset stores
names values, so an agent's answer does not carry them. Not said: bins that leave no cell out, colour limits that leave every point in, the smallest group kept, a 3D camera."""
from __future__ import annotations

import json
import re

from annzarro.agent.describe import label
from annzarro.agent.filter_intent import CELL_NAMES, js_string, stored_subset

SHOWN = 4             # chosen: conditions named of one list; the rest is counted
VALUES = 3            # chosen: values named of one condition
TEXT = 60             # chosen: characters of a column or a value
LONGEST = 300         # chosen: characters of one sentence, a list in lists included
SENTENCES = 6         # chosen: sentences of one set; the rest is counted
FEW = 100             # chosen: a sample of fewer cells is said

_WORDS = {"in": "is", "not_in": "is not", "contains": "contains", "not_contains": "does not contain", "starts_with": "starts with",
          "not_starts_with": "does not start with", "ends_with": "ends with", "not_ends_with": "does not end with", "empty": "is empty",
          "not_empty": "is not empty", ">=": "≥", "<=": "≤", "==": "=", "!=": "≠",
          # as the filter of a table writes them
          "null": "is empty", "!null": "is not empty", "!between": "not between", "!contains": "does not contain", "starts": "starts with",
          "!starts": "does not start with", "ends": "ends with", "!ends": "does not end with"}


def _quoted(value) -> str:
    return "“" + re.sub("[“”\"]", "'", label(js_string(value), TEXT)) + "”"


def _name(text) -> str:
    """A column: as it is where it is one plain word, else in quotes, which it cannot end."""
    return "the cell name" if text == CELL_NAMES else text if isinstance(text, str) and re.fullmatch(r"[\w.:-]{1,60}", text) else _quoted(text)


def _value(value) -> str:
    text = js_string(value)
    return text if re.fullmatch(r"-?[\d.]{1,30}(e[+-]?\d{1,3})?", text) else _quoted(value)


def _joined(conditions, said, word) -> str:
    more = len(conditions) - SHOWN
    return f" {word} ".join([*map(said, conditions[:SHOWN]), *([f"{more} more condition{'s' if more > 1 else ''}"] if more > 0 else [])])


def _of_subset(c) -> str:
    for group, word in (("any", "or"), ("all", "and")):
        if group in c:
            return f"({_joined(c[group], _of_subset, word)})"
    column, op, value = _name(c["col"]), c["op"], c.get("value")
    if "values" in c:
        return f"{column} {_WORDS[op]} {_listed(c['values'])}"
    if op == "between":
        return f"{column} between {_value(value[0])} and {_value(value[1])}"
    said = "" if value is None else f" {_quoted(value) if isinstance(value, str) else _value(value)}"
    return f"{column} {_WORDS.get(op, op)}{said}"


def _form(c) -> str:
    return json.dumps(c, sort_keys=True, default=str)


def _forms(rows) -> set:
    """Every condition of a table's filter, at any depth, as one text each."""
    inside = [c for c in rows.get("criteria") or [] if isinstance(c, dict)] if isinstance(rows, dict) and isinstance(rows.get("criteria"), list) else []
    return {_form(c) for c in inside}.union(*map(_forms, inside))


def _of_table(c, beside=frozenset()) -> str:
    if isinstance(c.get("criteria"), list):
        return f"({_rows(c, beside)})"
    values = c["value"] if isinstance(c.get("value"), list) else [c[k] for k in ("value", "value1", "value2") if c.get(k) is not None]
    op = js_string(c.get("condition", ""))
    return " ".join(filter(None, [_name(c.get("data")), _WORDS.get(op) or (op if op in ("=", ">", "<", "between") else _quoted(op)),
                                  " and ".join(map(_value, values[:VALUES]))]))


def _rows(rows, beside=frozenset()) -> str:
    conditions = [c for c in rows["criteria"] if isinstance(c, dict)]
    if beside:         # the ones the other side has too come last: the count of the rest never hides what changed
        conditions.sort(key=lambda c: _form(c) in beside)
    return _joined(conditions, lambda c: _of_table(c, beside), "or" if rows.get("logic") == "OR" else "and")


def of_table(config, beside=None) -> dict:
    """``{"filter", "search"}`` of a table in words, None for what it has not. ``beside``: the settings it is told against."""
    rows, search = config.get("searchBuilderConfig"), config.get("searchText")
    beside = _forms(beside.get("searchBuilderConfig")) if beside else frozenset()
    filtered = _rows(rows, beside) if isinstance(rows, dict) and isinstance(rows.get("criteria"), list) else ""
    return {"filter": label(filtered, LONGEST) if filtered else None, "search": _quoted(search) if search and isinstance(search, str) else None}


def _range(ends):
    return isinstance(ends, list) and len(ends) == 2 and f"{_value(ends[0])} to {_value(ends[1])}"


def _listed(values) -> str:
    more = len(values) - VALUES
    return ", ".join(map(_quoted, values[:VALUES])) + (f" or {more} more" if more > 0 else "")


def _factors(value) -> list:
    """Every row of a panel's settings that can leave levels out: a factor with its source, and a row with levels hidden in the legend."""
    inside = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    own = [value] if isinstance(value, dict) and ("source" in value or "hiddenLevels" in value) else []
    return own + [f for v in inside for f in _factors(v)]


def _of_factor(factor) -> list:
    kept, out = factor.get("ticked") if factor.get("fixed") is True else None if factor.get("ticked") else factor.get("levels"), factor.get("unticked")
    return _groups("Only", kept) + _groups("Without", out) + _groups("Without", factor.get("hiddenLevels"))


def _plain(ids) -> list:
    """The names behind level ids (``c:`` before a name of the data); a group of several factors has a list of them for its key."""
    return [", ".join(js_string(v).removeprefix("c:") for v in (i if isinstance(i, list) else [i])) for i in ids]


def _groups(said, ids) -> list:
    names = _plain(ids) if isinstance(ids, list) else []
    return [f"{said} the groups {_listed(names)}"] if names else []


def _source(source) -> str:
    column = source.get("column")
    return _name(column if source.get("type") == "layer" and column else " ".join(js_string(v) for v in (source.get("key"), column) if v is not None))


def _left_out(config) -> list:
    """The inputs (of a count plot; no other has a range at one) whose range leaves cells out: unless the set keeps them in the end bins, which the axes of a density never do."""
    out, value = [], config.get("value")
    for axis, one in (*((k, config.get(k)) for k in ("x", "y", "split")), ("value", value.get("factor") if isinstance(value, dict) else None)):
        source, bins = (one.get(k) if isinstance(one.get(k), dict) else {} for k in ("source", "binning")) if isinstance(one, dict) else ({}, {})
        ends, always = bins.get("range"), config.get("mode") in ("density", "density2d") and axis in ("x", "y")
        if bins.get("method") in ("equal_count", "manual", "categories"):
            continue
        kept = bins.get("outside") == "clamp" and not always
        low, high = ends if isinstance(ends, list) and len(ends) == 2 and not kept else (None, None)
        said = _range(ends) if None not in (low, high) else f"below {_value(low)}" if low is not None else f"above {_value(high)}" if high is not None else ""
        if bins.get("method") == "log" and not bins.get("zero_bin") and low is None:          # no such bin has a place for them
            out.append(f"Without cells where {_source(source)} is 0 or below")
        if said:
            out.append(f"Without cells where {_source(source)} is {'outside ' if None not in (low, high) else ''}{said}")
    return out


def _members(config) -> list:
    """The sets of a Venn or an UpSet plot: a comparison, or the levels or groups that are in."""
    out = []
    for one in config["sets"] if isinstance(config.get("sets"), list) else ():
        source, member = (one.get(k) if isinstance(one.get(k), dict) else {} for k in ("source", "member")) if isinstance(one, dict) else ({}, {})
        name, ids = _source(source), member.get("levels") or member.get("group")
        said = (f"is {_listed(_plain(ids))}" if isinstance(ids, list) and ids
                else f"{_WORDS.get(member['op'], js_string(member['op']))} {_value(member.get('value'))}" if member.get("op") in (">", ">=", "<", "<=") else "")
        if said:
            out.append(f"A set holds only cells where {name} {said}")
    return out


def _outside(config) -> str:
    low, high = (None if config.get(k) is None else _value(config[k]) for k in ("colorMin", "colorMax"))
    return f"{low} to {high}" if low and high else f"its range (from {low})" if low else f"its range (up to {high})" if high else "its range"


def words(document, drawn) -> list:
    """One sentence for the subset's filter, one for each table's filter and search, one for each zoom of the plots ``drawn`` (ids). A table
    and a grouping are named whether a plot follows them or not. A condition that is refused chooses nothing and is not said."""
    view = document.get("view") if isinstance(document.get("view"), dict) else {}
    layout = view.get("layout") if isinstance(view.get("layout"), dict) else {}
    configs = layout.get("panelConfigs") if isinstance(layout.get("panelConfigs"), dict) else {}
    out, zoomed, subset = [], [], view.get("subset")
    where = [c for c in stored_subset(subset)["where"] if "refused" not in c] if isinstance(subset, dict) else []
    if where:
        out.append(f"Only cells where {_joined(where, _of_subset, 'and')}")
    few = stored_subset(subset)["n"] if isinstance(subset, dict) else None
    if type(few) is int and 0 < few < FEW:
        out.append(f"Only {few} cell{'s' if few > 1 else ''}, picked by chance")
    for tile, config in configs.items():
        if not isinstance(config, dict):
            continue
        table, zoom = of_table(config), config.get("viewport2D")
        out += [f"A table keeps only rows {word} {table[part]}" for part, word in (("filter", "where"), ("search", "with")) if table[part]]
        out += [s for factor in _factors(config) for s in _of_factor(factor)]
        out += _members(config) + _left_out(config)
        if isinstance(single := config.get("groupOverrides"), list):
            out += _groups("Without", [g.get("key") for g in single if isinstance(g, dict) and g.get("off") is True])
        if isinstance(visible := config.get("visible"), dict):
            out += _groups("Only" if visible.get("mode") == "only" else "Without", visible.get("keys"))
        if tile in drawn and config.get("hideOutliers") is True:
            zoomed.append(f"A plot leaves out points whose color is outside {_outside(config)}")
        if tile in drawn and isinstance(zoom, dict):
            ends = [f"{axis} {said}" for axis in "xy" if (said := _range(zoom.get(f"{axis}range")))]
            if ends:
                zoomed.append(f"A plot is zoomed to {', '.join(ends)}")
    said = out + zoomed
    more = len(said) - SENTENCES
    return [label(s, LONGEST) + "." for s in said[:SENTENCES]] + ([f"And {more} more condition{'s' if more > 1 else ''}."] if more > 0 else [])
