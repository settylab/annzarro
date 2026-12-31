"""``annzarro panel-sets check DATASET SET``: is a panel set valid, before anything is drawn.

Three tiers, none of which needs a browser (a fourth, the render check, is added by the render lane through the hook at the
end of this docstring):

====  =========  ==========================================================================================
Tier  Name       Checks
====  =========  ==========================================================================================
0     Document   JSON size and depth (the limits of ``clean_set``), a view, a readable version, the hierarchy (normal
                 form, panes), every tile has a configuration and a known panel type, at most 24 open panels, panel
                 references point at a panel of the right type, no reference loop
1     Config     each panel against ``panel-schema.json``: unknown key (with the nearest known key), wrong type,
                 value not allowed (with the allowed list), out of range
2     Dataset    every data reference exists in this dataset and is of a kind the role takes; the focused cell and
                 gene exist; levels against the level limit; cells against the large-plot and "Load all?" lines
====  =========  ==========================================================================================

**A finding** is ``{level, code, panel, path, message, hint, allowed?, value?}``. ``level`` is ``error``, ``warning`` or
``note``; ``path`` is a JSON pointer into the document. ``message`` and ``hint`` are made of schema words, codes and
numbers only. Everything that came from the document or the dataset (a panel id, a key, a column or gene name, a label)
is in ``panel``, ``path`` or ``value``, cleaned and cut at 100 characters, never inside ``message``: an agent reads the
message as guidance and the rest as data.

**Exit status** follows ``annzarro export``: 0 no error, 1 errors (with ``--strict``, warnings too), 2 the input cannot be
used (no such dataset, set not found or not a panel set), 3 no browser and 4 a deadline (only the render check).

**Tier 3** (``--render DIR``, ``render=DIR`` in Python). After tiers 0 to 2, and only when they found no error (no browser starts
otherwise), ``check_panel_set`` calls :func:`annzarro.agent.render.render_check`; :func:`~annzarro.agent.render.join_render` puts the
per-panel records in ``result.panels`` and the derived findings (and ``panel_not_ready``, an error for a tile that did not end
``ready``) through ``result.add(...)``, so ``result.exit_code(strict)`` counts them and ``result.as_dict()`` prints them with a
``render`` object (window, layout image, browser). Exit 3 is no browser, 4 a deadline (the exceptions carry ``exit_code``).
"""
from __future__ import annotations

import contextvars
import copy
import difflib
import json
import logging
import math
import os
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, NamedTuple, Optional, Sequence, Set, Tuple

from annzarro.agent import describe, filter_intent, layout_form
from annzarro.agent.schema import SchemaError, panel_schema
from annzarro.core import names_gateway
from annzarro.core.store_details import NUMERIC_KINDS
from annzarro.core.user_error import UserFacingError

logger = logging.getLogger(__name__)

__all__ = ["CheckResult", "DatasetFacts", "check_document", "check_panel_set", "finding", "normal_form", "EXIT_OK", "EXIT_ERRORS", "EXIT_INPUT"]

EXIT_OK, EXIT_ERRORS, EXIT_INPUT = 0, 1, 2

LEVELS = ("error", "warning", "note")
MAX_CHARS = describe.LABEL_CHARS   # a document or dataset string in a finding: the cut of every label (one constant, in describe)
MAX_ALLOWED = 60                # entries of an `allowed` list
MAX_FINDINGS_PER_CODE = 25      # a set of 300 panels with the same slip says it 25 times, then once more with the count
NAMES_CAP = 3_000_000           # names read to look a focused cell or gene up; a larger axis is not read
_COLOR = re.compile(r"^#[0-9a-f]{3}([0-9a-f]{3})?([0-9a-f]{2})?$", re.I)


# ------------------------------------------------------------------------------------------------ the finding table

def million_text(n: int) -> str:
    """``3 million`` for 3_000_000, ``2.5 million`` for 2_500_000 (the table says the cap in words)."""
    return f"{n / 1_000_000:g} million"


class Row(NamedTuple):
    """Codes that share a meaning: what the agents page prints for them (``docs/_tools/one_source.py``)."""

    codes: Tuple[str, ...]
    levels: Tuple[str, ...]      # one level for all of the codes, or one for each
    meaning: str
    todo: str


#: What ``get_view`` writes into a table's filter in place of its conditions (``server/agent/view_form.py``). A set that still holds a mark without the
#: conditions is refused: opened, it would take the user's filter away.
FILTER_MARKS = ("criteria_total", "withheld")
#: What stands for a cell's name where Values are off: in the answers (``plotspec/redact.py``) and in the view ``get_view`` tells.
CELL_STANDIN = "<cell name>"
CELL_NAMED = ("error", "cell_named", "This names a single cell, or reads the cell names. That needs Values, whether the cell is there or not.")
CELL_KEPT = ("note", "cell_withheld", "`get_view` withheld a cell's name here: a proposal keeps what the user has, and a drawing cannot be made of it.")
CELLS_PRINTED = ("note", "cell_withheld", "This set of the dataset prints the names of the cells. It can be proposed; a drawing of it for an agent needs Values.")
CELLS_PRINTED_HINT = "For a drawing, write a set without this input, or ask the user to turn Values on."
CELL_NAMED_HINT = "Leave it out: the user's own focused and locked cells stay. Choose cells by a column, or ask the user to turn Values on."
FILTER_WITHHELD = ("This table has a filter, and its conditions are withheld: it may show fewer rows than the dataset has. A view sent back without them "
                   "would delete the filter.")


def without_focus_standin(document: Any) -> Any:
    """``document`` without a focused cell that is only the stand-in: the page keeps the user's own, and a drawing marks none."""
    view = document.get("view") if isinstance(document, dict) else None
    constants = view.get("constants") if isinstance(view, dict) else None
    if not isinstance(constants, dict) or constants.get("focusedCell") != CELL_STANDIN:
        return document
    return {**document, "view": {**view, "constants": {k: v for k, v in constants.items() if k != "focusedCell"}}}


def filter_conditions(node: Any) -> int:
    """How many conditions a saved filter holds, those of its groups at any depth included."""
    count, stack = 0, [node.get("criteria") if isinstance(node, dict) else None]
    while stack:
        for entry in stack.pop() or ():
            if isinstance(entry, dict) and isinstance(entry.get("criteria"), list):
                stack.append(entry["criteria"])
            else:
                count += 1
    return count


#: Every code this module raises, the ones the agents page lists as its rows (in the page's order). A test reads the raise sites and
#: fails when a code raised is not here, when a level differs, or when a code here is raised nowhere.
FINDING_ROWS: Tuple[Row, ...] = (
    Row(("unknown_key",), ("warning",), "the panel does not read this key (the hint names the nearest key)", "correct the spelling, or delete the key"),
    Row(("value_not_allowed",), ("error",), "the value is not one of `allowed`", "take one of them"),
    Row(("out_of_range", "wrong_type", "not_integer"), ("error",), "the value is a number outside its range, of the wrong kind or not whole",
        "`allowed` holds [least, greatest] for a range"),
    Row(("field_missing",), ("error",), "the dataset has no such column, or no such entry in an `obsm`, `obsp`, `varm`, `varp` or layer slot "
        "(`allowed` then lists the entries)", "take the name from `store describe`"),
    Row(("column_name_not_checked",), ("note",), "an `obsm` or `varm` column is given by name; only a position is checked",
        "look at the render to see that the page found it"),
    Row(("equal_aspect_unset",), ("note",), "a Cell Plot's `x` and `y` are two columns of one `obsm` entry and `equalAspect` is not written, so it "
        "opens with Equal aspect off", "write `equalAspect: true` to keep the embedding's proportions; a value written as `false` gets no note"),
    Row(("name_missing",), ("error",), "a locked reference names a cell or gene the dataset does not have", "the same"),
    Row(("dimension_missing",), ("error",), "the embedding has fewer dimensions than the number asked for (counted from 0)",
        "take a dimension the embedding has; `store describe` gives its shape"),
    Row(("bad_source_type", "missing_key"), ("error",), "a data reference with no slot or key, or a slot this panel does not take here",
        "see {ref}`data references <agents-data-references>`"),
    Row(("many_levels",), ("warning",), "a categorical column of a Cell Count or Cell-Gene Plot has more levels than the plot draws",
        "bin or group the levels, or take a coarser column"),
    Row(("few_values",), ("warning",), "a box or violin of group values (`boxes: gene_groups`, the default, or `group_genes`) holds fewer than "
        "10 values (violin) or 5 (box), so its shape is not a distribution of cells", 'draw cells (`boxes: "group_cells"`, or `"gene_cells"` with '
        '`cells: "groups"`), or mode "swarm"'),
    Row(("key_ignored",), ("warning",), "a key of a Box, Violin or Swarm that the arrangement of its boxes leaves without effect, such as `cellAxis` "
        "under `boxes: gene_cells` without `cells`, or `box.violinPoints` in a plot of more points than it draws; or `subset`, `filter` or `where` in a place where nothing reads it", "write what the hint names, or delete the key"),
    Row(("numeric_without_binning",), ("warning",), "a numeric column groups cells only when it is binned", "add `binning` to the factor"),
    Row(("reference_missing", "reference_wrong_type", "reference_loop"), ("error",),
        "a panel reference points at nothing, at the wrong type, or in a circle; or a formula reads a column that the table lacks, or itself", "fix the id, or the column's key"),
    Row(("reference_closed",), ("warning",), "a table it points at is not open: the page builds a closed table in the background when the set opens, and asks first "
        "or refuses when it is large (a closed grouping or signature is read as it was, and says nothing)", "open the table (give it a tile)"),
    Row(("asks_first", "large_plot_mode"), ("warning",), "more cells would open than the \"Load all?\" line allows (the user is asked first), or than "
        "the large-plot line allows (Cell Plots then take no table filter and no extra hover columns)", "choose a smaller subset (`value` is the number of cells)"),
    Row(("subset_not_in_dataset",), ("warning",), "a condition or the `balance` of the set's `subset` names a column this dataset lacks. Opened as a "
        "link, none of the subset applies here and the default is shown (the hint names the nearest column)", "fix the name, or drop the condition"),
    Row(("subset_values_not_in_dataset",), ("note",), "values of an `in` or `not_in` condition that this dataset's column lacks; they select nothing here",
        "check the spelling against `store describe`"),
    Row(("subset_sets_filter",), ("note",), "the set carries a filter: opening it changes which cells every panel shows, and the filter the user "
        "carries to other datasets", "leave `subset` out unless that is the point, and say so in `description`"),
    Row(("focus_not_found",), ("warning",), "`focusedGene` or `focusedCell` is not in the dataset", "take a name from the dataset"),
    Row(("panes_sum", "panes_mismatch"), ("warning",), "a split's percentages do not sum to 100, or there are not as many as children",
        "the page rescales them; write what you mean"),
    Row(("hierarchy_not_normal",), ("warning",), "a split holds a split of its own direction, or a stacked split is a row; the page rearranges it on "
        "opening", "write the normal form, or let `--write` do it"),
    Row(("bad_panel_id",), ("error",), "a panel id holds characters other than letters, digits and `. : _ -`", "write `<panel type>-<unique>`"),
    Row(("unknown_panel_type", "duplicate_tile", "tile_without_config"), ("error", "error", "warning"),
        "the id's prefix is not a panel type, an id appears twice, a tile has no configuration (the panel opens with its defaults)",
        "fix the id, or write the configuration"),
    Row(("bad_format",), ("error",), "a text key does not match the format it reads (the hint names the expression)", "write the text in that format"),
    Row(("key_required",), ("error",), "a key that another key's value makes necessary is missing (`message` names it)", "add the key"),
    Row(("free_text_withheld",), ("note",), "without Values, the check could not read the cell names (`message` gives the reason), so no text the set holds "
        "is repeated: it is written as `<free text N>`", "ask again when `message` says so; else say so when you report; with Values the text is shown"),
    Row(("filter_left_out",), ("error",), "the set holds a table whose filter `get_view` left out (`criteria_total`, `withheld`): opened like this it would lose the filter",
        "write the whole filter and delete the two marks, propose new panels with `add`, or ask the user"),
    Row(("cell_withheld",), ("note",), "the set holds `<cell name>`, which `get_view` writes for a cell while Values are off: in a proposal the page keeps the "
        "user's own cell there; or the dataset stores the set and a plot of it prints the names of the cells. `render` refuses the set",
        "for a drawing, leave out the locked cell, the condition, the search or the input that prints the names"),
    Row(("cell_named",), ("error",), "without Values, a set you write names no single cell: no focused or locked cell, no condition on the cell names, no plot "
        "colored or placed by them (or by a column with a group for each cell), no search in a Cell Table (it reads them)", "leave it out (the user's own focus stays), choose cells by a column, or ask the user to turn Values on"),
    Row(("typed_text_withheld",), ("note",), "without Values, the text typed into the filter or search of a table is not repeated", "the table may show fewer rows than the dataset has: "
        "do not read it as unfiltered, and say so when you report"),
    Row(("names_not_checked",), ("note",), f"the cell or gene names of the dataset were not read (`message` gives the reason; the check reads no more than "
        f"({million_text(NAMES_CAP)}) of them), so names in the set are not looked up", "ask again when `message` says so; else say so when you report"),
)

#: The codes the agents page does not list: ``code -> (level, meaning)``.
OTHER_FINDINGS: Dict[str, Tuple[str, str]] = {
    "not_json": ("error", "the set cannot be written as JSON"),
    "document_too_large": ("error", "the set is larger than the most a dataset keeps"),
    "document_too_deep": ("error", "the set nests deeper than the most a dataset keeps"),
    "description_too_long": ("error", "the description is longer than the most the card shows"),
    "no_view": ("error", "the set has no `view` object and no pre-0.4 `panelConfigs`"),
    "no_version": ("note", "the view has no `v`; the page stamps it"),
    "bad_version": ("error", "`v` is not a whole number from 1"),
    "newer_version": ("error", "the view is in a newer format than this AnnZarro reads"),
    "legacy_panel_configs": ("note", "the set is in the pre-0.4 form, a top-level `panelConfigs` and no `view`"),
    "legacy_panel_configs_ignored": ("note", "a top-level `panelConfigs` beside a `view` is not read"),
    "legacy_panels": ("note", "`view.panels` is the flat shorthand; `view.layout` has splits and sizes"),
    "no_hierarchy": ("error", "a layout has no `hierarchy`"),
    "hierarchy_not_a_list": ("error", "the layout hierarchy is not a list"),
    "node_not_an_object": ("error", "a layout node is not an object"),
    "unknown_node_type": ("error", "a layout node is not a tile, a split or a selector"),
    "tile_without_id": ("error", "a tile has no panel id"),
    "height_not_on_row": ("note", "`height` is read on top-level nodes only"),
    "bad_direction": ("error", "a split is neither horizontal nor vertical"),
    "split_too_small": ("warning", "a split holds fewer than two children"),
    "bad_pane_share": ("error", "a pane's `percentage` is not a number above 0"),
    "many_panels": ("warning", "more panels are open than the page handles comfortably"),
    "config_not_object": ("error", "a panel's configuration is not an object"),
    "id_mismatch": ("warning", "the `id` inside a configuration is not the id of its key"),
    "bad_color": ("warning", "a color is not written #rgb, #rrggbb or #rrggbbaa"),
    "too_long": ("warning", "a text is longer than the key reads"),
    "too_many_items": ("warning", "a list holds more entries than the panel reads"),
    "bad_subset": ("warning", "a subset is not an object, null or \"all\", the page or the server refuses a value in it, or the page does not read a part of it"),
    "focus_not_checked": ("note", "a focused cell was not looked up: the connection does not read data values"),
    "default_subset": ("note", "the dataset has more cells than the default subset threshold, so it opens on a subset"),
    "source_note": ("note", "the set was found with a note"),
    "findings_truncated": ("note", "more findings with one code were left out; `value` names the code and `count` says how many"),
}


#: Codes that are also raised as a ``warning``, for a key that ``check`` began to read from the schema in 0.10.0 (Q44: a derived check
#: that is stricter than the one before is a warning first, unless the page itself refuses the value). The table's level is the level
#: the code had before; a test reads the raise sites against both. The set shrinks to nothing when these become the table's level.
NEWLY_READ: Dict[str, str] = {
    "wrong_type": "null for a key that is not nullable; the `pad` of a margin; a data reference's own `logFloor`, `layer`, `stat`, `label`; a factor's `locked`",
    "out_of_range": "a data reference's `logFloor` below 0; the `bins` of a Cell Count input above the grouping's bound (the page allows more)",
    "value_not_allowed": "a key of a data reference or a factor that is read for the first time and holds an enumeration",
    "not_integer": "a key of a data reference or a factor that is read for the first time and holds a whole number",
    "key_required": "a key of a data reference or a factor that is read for the first time and needs another key",
    "bad_format": "a key of a data reference or a factor that is read for the first time and holds text in a format",
    "field_missing": "the `layer` named by the `height` of a Cell-Gene Plot, a key whose spec says `names: layer` (Color and Size were looked up before)",
    "name_missing": "a key whose spec says `names: var` or `names: obs`, other than the sections of a Cell-Gene Plot",
    "reference_missing": "a data reference of type `table-stat` or `group-stat` that names a panel the set does not hold",
    "reference_wrong_type": "a data reference of type `table-stat` or `group-stat` that names a panel of the wrong type",
}


def level_of(code: str) -> Optional[str]:
    """The level a code is raised at, or None for a code that is not in the table (the first level of a row that has one for each code)."""
    for row in FINDING_ROWS:
        if code in row.codes:
            return row.levels[row.codes.index(code)] if len(row.levels) == len(row.codes) else row.levels[0]
    return OTHER_FINDINGS[code][0] if code in OTHER_FINDINGS else None


# ------------------------------------------------------------------------------------------------ findings

#: The redaction of the INPUT side (``check_document``, a stored set without Values): ``clean`` writes every string, and every string inside a container,
#: through it BEFORE the string is cleaned, cut, joined or JSON-encoded, so no name is ever cut in the middle or escaped into another text.
_SHOWN: contextvars.ContextVar = contextvars.ContextVar("check_shown", default=None)


def clean(value: Any, limit: int = MAX_CHARS) -> Any:
    """A document or dataset value made safe to show: control characters out, strings cut, containers summarised. Where a stored set's text is
    redacted (``_SHOWN``) it is redacted first, whole, and only then cleaned and cut."""
    shown = _SHOWN.get()
    if shown is not None and not isinstance(value, (bool, int, float)) and value is not None:
        value = shown(value)
    if isinstance(value, str):
        return describe.label(value, limit)  # one rule for every string out of a dataset or a document (M2-CONTRACT 3h item 6 C1)
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    try:
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError):
        text = type(value).__name__
    return clean(text, limit)


def pointer(*parts: Any) -> str:
    """A JSON pointer from its parts (``~`` and ``/`` escaped)."""
    return "".join("/" + str(p).replace("~", "~0").replace("/", "~1") for p in parts)


def shown_panel(pid: str, shown: Callable[[Any], Any]) -> str:
    """A panel id as an answer shows it: the id redacted as a whole, and, if that rewrote the panel type the code wrote at its start (``cell-plot`` of
    ``cell-plot-a``), the type put back before the rest, redacted on its own. (Redacted by parts always, a cell named ``1`` would rewrite the ``1`` of
    ``cell-plot-1``.) One form for a node id, a finding's ``panel`` and a segment of its ``path``, so two forms of one id never show which characters are the name."""
    from annzarro.agent.plotspec.redact import is_protected
    out = shown(pid)
    kind = panel_type_of(pid) if isinstance(pid, str) else ""
    if kind and pid.startswith(kind + "-") and is_protected(kind) and not str(out).startswith(kind + "-"):
        rest = shown(pid[len(kind) + 1:])
        if str(out).endswith(str(rest)):    # only a redaction that found a name INSIDE the id (a table of whole strings, as free text has, writes the id as one label)
            return kind + "-" + str(rest)
    return out


def _path_shown(path: Any, shown: Callable[[Any], Any]) -> Any:
    """``path`` (a JSON pointer) with each segment written as :func:`shown_panel` writes it (a plain string is returned as it is)."""
    if not isinstance(path, str) or not path.startswith("/"):
        return path
    return "".join("/" + str(shown_panel(part, shown)).replace("~", "~0").replace("/", "~1") for part in (seg.replace("~1", "/").replace("~0", "~") for seg in path.split("/")[1:]))


def _shown_path(path: Any) -> Any:
    """A JSON pointer with each of its segments redacted (``_SHOWN``) before they are joined, so a short name stands in no segment while its value is hidden
    (redacting the joined text finds a name of under four characters only as a whole string, never as one segment of it)."""
    shown = _SHOWN.get()
    if shown is None or not isinstance(path, str) or not path.startswith("/"):
        return path
    return "".join("/" + str(shown_panel(part, shown)).replace("~", "~0").replace("/", "~1") for part in (seg.replace("~1", "/").replace("~0", "~") for seg in path.split("/")[1:]))


def _clean_panel(panel: Optional[str]) -> Any:
    """A finding's panel id, written as :func:`shown_panel` writes it (the one form of an id) where a stored set's text is redacted."""
    shown = _SHOWN.get()
    if panel is None or shown is None or not isinstance(panel, str):
        return clean(panel) if panel is not None else None
    token = _SHOWN.set(None)            # already redacted: redacting the result again would find a name inside the type word put back
    try:
        return clean(shown_panel(panel, shown))
    finally:
        _SHOWN.reset(token)


def _clean_path(path: Any) -> Any:
    """A finding's path with each segment redacted as :func:`_shown_path` does, then cleaned without redacting the whole again (a name inside a type word
    put back would be found twice and the id would show in two forms)."""
    shown = _SHOWN.get()
    if shown is None or not isinstance(path, str) or not path.startswith("/"):
        return clean(path, 300)
    shown_path = _shown_path(path)
    token = _SHOWN.set(None)
    try:
        return clean(shown_path, 300)
    finally:
        _SHOWN.reset(token)


def finding(level: str, code: str, message: str, *, panel: Optional[str] = None, path: str = "", hint: str = "",
            allowed: Optional[Sequence[Any]] = None, value: Any = None, has_value: bool = False,
            suggest: Optional[Sequence[Any]] = None, count: Optional[int] = None) -> Dict[str, Any]:
    """One finding. ``value`` (a document or dataset string, cleaned) is written only when ``has_value`` or not None. ``count`` (a number) is
    written only by the ``findings_truncated`` note: how many findings of the code ``value`` were left out."""
    assert level in LEVELS, level
    out: Dict[str, Any] = {"level": level, "code": code, "panel": _clean_panel(panel),
                           "path": _clean_path(path), "message": message, "hint": hint}
    if allowed is not None:
        listed = [clean(a) for a in list(allowed)[:MAX_ALLOWED]]
        out["allowed"] = listed
        if len(allowed) > MAX_ALLOWED:
            out["allowed_truncated"] = len(allowed) - MAX_ALLOWED
    if has_value or value is not None:
        out["value"] = clean(value)
    if suggest:  # names from the dataset stand alone as labels, never inside a sentence (item 6 C2)
        out["suggest"] = [clean(x) for x in list(suggest)[:3]]
    if count is not None:
        out["count"] = int(count)
    return out


@dataclass
class CheckResult:
    """What ``check_panel_set`` found. ``findings`` and ``panels`` are open to the render lane (see the module docstring)."""

    set_name: str = ""
    source: str = ""
    document: Dict[str, Any] = field(default_factory=dict)
    findings: List[Dict[str, Any]] = field(default_factory=list)
    panels: List[Dict[str, Any]] = field(default_factory=list)
    tiers: List[int] = field(default_factory=list)
    dataset: Dict[str, Any] = field(default_factory=dict)
    render: Dict[str, Any] = field(default_factory=dict)               # window, layout image and browser of the render check (tier 3)
    walkers: List[Any] = field(default_factory=list, repr=False)       # (panel id, type, config, walker) of tier 1, read by tier 2
    redaction: Optional[Callable[[Any], Any]] = field(default=None, repr=False)   # set without Values: ``as_dict`` and the plot specification pass what they say through it
    shown: Optional[Callable[[Any], Any]] = field(default=None, repr=False)       # the same redaction for one value of the document, before it is cleaned (the input side)
    structure: Set[str] = field(default_factory=set, repr=False)                  # the dataset's own structure names (columns, slot items, layers): written as they are
    stored: bool = False          # the set is one the dataset stores (not text the caller wrote): without Values it is redacted
    facts: Optional["DatasetFacts"] = field(default=None, repr=False)              # the facts it was checked against: ``stored_redaction`` reads the names through them
    _seen: Dict[str, int] = field(default_factory=dict, repr=False)

    def add(self, item: Dict[str, Any]) -> None:
        """Add a finding; the same code more than 25 times is counted, not repeated (a summary note says how many)."""
        n = self._seen.get(item["code"], 0) + 1
        self._seen[item["code"]] = n
        if n <= MAX_FINDINGS_PER_CODE:
            self.findings.append(item)

    def close(self) -> None:
        """Say how many findings of a code were left out."""
        for code, n in self._seen.items():
            if n > MAX_FINDINGS_PER_CODE:
                self.findings.append(finding("note", "findings_truncated", f"{n - MAX_FINDINGS_PER_CODE} more findings with this code are not listed.",
                                             value=code, count=n - MAX_FINDINGS_PER_CODE))
        self._seen = {}

    def count(self, level: str) -> int:
        return sum(1 for f in self.findings if f["level"] == level)

    def exit_code(self, strict: bool = False) -> int:
        """0 no error (with ``strict``, no warning either), 1 otherwise."""
        return EXIT_ERRORS if self.count("error") or (strict and self.count("warning")) else EXIT_OK

    def as_dict(self, strict: bool = False) -> Dict[str, Any]:
        order = {"error": 0, "warning": 1, "note": 2}
        ordered = sorted(self.findings, key=lambda f: order[f["level"]])      # stable: document order inside a level
        out = {"ok": self.exit_code(strict) == EXIT_OK, "strict": bool(strict),
               "counts": {lv: self.count(lv) for lv in LEVELS},
               "set": {"name": clean(self.set_name), "source": clean(self.source)},
               "tiers": list(self.tiers), "findings": ordered}
        if self.dataset:
            out["dataset"] = self.dataset
        if self.panels:
            out["panels"] = self.panels
        if self.render:
            out["render"] = self.render
        return self._redacted(out) if self.redaction is not None else out

    def _redacted(self, out: Dict[str, Any]) -> Dict[str, Any]:
        """``out`` through the redaction, but for the ``panel`` and ``path`` of each finding: ``finding`` wrote them already, in the one form of a panel id
        (:func:`shown_panel`), and a second plain redaction would find a name inside the type word it put back. Written here in that form again (it is
        its own fixed point), so a finding made outside the redaction is written in it too."""
        found = out.get("findings")
        if not isinstance(found, list) or not callable(self.shown):
            return self.redaction(out)
        held = [(f.get("panel"), f.get("path")) if isinstance(f, dict) else None for f in found]
        bare = [{k: v for k, v in f.items() if k not in ("panel", "path")} if isinstance(f, dict) else f for f in found]
        red = self.redaction({**out, "findings": bare})
        if not isinstance(red, dict) or not isinstance(red.get("findings"), list) or len(red["findings"]) != len(found):
            return self.redaction(out)
        shown = self.shown
        for i, (f, kept) in enumerate(zip(found, held)):
            if kept is None or not isinstance(red["findings"][i], dict):
                continue
            panel, path = kept
            now = {**red["findings"][i]}
            ordered = {}
            for k in f:
                if k == "panel":
                    ordered[k] = shown_panel(panel, shown) if isinstance(panel, str) else panel
                elif k == "path":
                    ordered[k] = _path_shown(path, shown)
                elif k in now:
                    ordered[k] = now[k]
            red["findings"][i] = ordered
        return red


# ------------------------------------------------------------------------------------------------ the document

PANES_TOLERANCE = 0.5    # chosen: panes within half a percentage point of the schema's `sumsTo` are not said to be off (the page rescales anyway)
_NUMBER_WORDS = {1: "one", 2: "two", 3: "three", 4: "four"}
_DIRECTION_GLOSS = {"horizontal": " (side by side)", "vertical": " (stacked)"}


def _layout_nodes(schema: Dict[str, Any]) -> Dict[str, Any]:
    """The keys of a layout node (``view.layout.hierarchy`` items) in the schema: what tier 0 reads its rules from."""
    return schema["document"]["view"]["keys"]["layout"]["keys"]["hierarchy"]["items"]["keys"]


def panel_id_rule(schema: Optional[Dict[str, Any]] = None) -> Tuple["re.Pattern[str]", int]:
    """The rule for a tile id, from the schema's ``id`` key of a layout node: ``(compiled pattern, greatest length)``."""
    spec = _layout_nodes(schema if schema is not None else panel_schema())["id"]
    return re.compile(spec["pattern"]), int(spec["maxLength"])


def _words(n: int) -> str:
    return _NUMBER_WORDS.get(n, str(n))


def _num(n: Any) -> str:
    return f"{n:g}" if isinstance(n, (int, float)) and not isinstance(n, bool) else str(n)
_POSITION = re.compile(r"[0-9]+")        # ASCII digits only, as the page's /^\d+$/ (str.isdigit also takes superscripts and other scripts)


def _position_of(text: str) -> int:
    """The position a digit string names; one too long to be a position is past every dimension."""
    return int(text) if len(text) <= 18 else 10 ** 18


def panel_type_of(tile_id: Any) -> str:
    """The panel type a tile id encodes: the prefix before its last dash segment (``cell-plot-a`` is ``cell-plot``)."""
    return "-".join(str(tile_id).split("-")[:-1])


def _depth(value: Any, limit: int = 100) -> int:
    best, stack = 0, [(value, 1)]
    while stack:
        item, d = stack.pop()
        best = max(best, d)
        if best > limit:
            return best
        if isinstance(item, dict):
            stack.extend((v, d + 1) for v in item.values() if isinstance(v, (dict, list)))
        elif isinstance(item, list):
            stack.extend((v, d + 1) for v in item if isinstance(v, (dict, list)))
    return best


def _tiles(hierarchy: Any, base: Tuple[Any, ...], add: Callable[[Dict[str, Any]], None], found: List[Tuple[str, str]],
           top: bool = True, nodes: Optional[Dict[str, Any]] = None) -> None:
    """Tiles of a hierarchy as ``(id, pointer)``; findings about the nodes themselves. ``nodes`` is the schema's keys of a layout node."""
    if nodes is None:
        nodes = _layout_nodes(panel_schema())
    kinds = nodes["type"]["values"]
    if not isinstance(hierarchy, list):
        add(finding("error", "hierarchy_not_a_list", "The layout hierarchy must be a list of nodes.", path=pointer(*base)))
        return
    for i, node in enumerate(hierarchy):
        here = base + (i,)
        if not isinstance(node, dict):
            add(finding("error", "node_not_an_object", "A layout node must be an object.", path=pointer(*here)))
            continue
        kind = node.get("type")
        if kind == "tile":
            if not isinstance(node.get("id"), str) or not node["id"]:
                add(finding("error", "tile_without_id", "A tile needs the id of its panel.", path=pointer(*here)))
            else:
                found.append((node["id"], pointer(*here, "id")))
            if "height" in node and not top and nodes["height"].get("topLevelOnly"):
                add(finding("note", "height_not_on_row", "`height` is read on top-level nodes only.", path=pointer(*here, "height")))
        elif kind == "split":
            _split(node, here, add, found, nodes)
        elif kind in kinds:
            continue                 # a node kind the schema names and tier 0 has no rule for (a selector holds no tile)
        else:
            add(finding("error", "unknown_node_type", "A layout node is " + _either([f"a {k}" for k in kinds]) + ".", path=pointer(*here, "type"),
                        allowed=list(kinds), value=kind, has_value=True))


def _either(words: Sequence[str]) -> str:
    """``a, b or c`` (``a`` alone, ``a or b``)."""
    words = list(words)
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " or " + words[-1]


def _split(node: Dict[str, Any], here: Tuple[Any, ...], add: Callable[[Dict[str, Any]], None], found: List[Tuple[str, str]],
           nodes: Dict[str, Any]) -> None:
    directions = nodes["direction"]["values"]
    if node.get("direction") not in directions:
        add(finding("error", "bad_direction", "A split is " + _either([d + _DIRECTION_GLOSS.get(d, "") for d in directions]) + ".",
                    path=pointer(*here, "direction"), allowed=list(directions), value=node.get("direction"), has_value=True))
    children = node.get("children")
    least = nodes["children"]["minItems"]
    if not isinstance(children, list) or len(children) < least:
        add(finding("warning", "split_too_small", f"A split holds {_words(least)} or more children; one child is the child itself.",
                    path=pointer(*here, "children")))
    panes_spec = nodes["panes"]
    share_spec = panes_spec["items"]["keys"]["percentage"]
    panes = node.get("panes")
    same = node.get(panes_spec["sameLengthAs"]) if "sameLengthAs" in panes_spec else None
    count = len(same) if isinstance(same, list) else 0
    if not isinstance(panes, list) or ("sameLengthAs" in panes_spec and len(panes) != count):
        add(finding("warning", "panes_mismatch", "A split needs one `panes` entry for each child.", path=pointer(*here, "panes")))
    else:
        least_share = share_spec["min"]
        shares = []
        for j, pane in enumerate(panes):
            share = pane.get("percentage") if isinstance(pane, dict) else None
            too_small = share is not None and not isinstance(share, bool) and isinstance(share, (int, float)) and \
                (share <= least_share if share_spec.get("exclusiveMin") else share < least_share)
            if not isinstance(share, (int, float)) or isinstance(share, bool) or too_small:
                add(finding("error", "bad_pane_share", f"A pane's `percentage` is a number above {_num(least_share)}.",
                            path=pointer(*here, "panes", j, "percentage")))
            else:
                shares.append(float(share))
        total = float(panes_spec["sumsTo"])
        if len(shares) == len(panes) and abs(sum(shares) - total) > PANES_TOLERANCE:
            add(finding("warning", "panes_sum", f"The `percentage` of a split's panes sums to {_num(panes_spec['sumsTo'])}; the page rescales them.",
                        path=pointer(*here, "panes"), value=round(sum(shares), 3)))
    if isinstance(children, list):
        _tiles(children, here + ("children",), add, found, top=False, nodes=nodes)


# ------------------------------------------------------------------------------------------------ the schema walker (tier 1)

def _nearest(key: str, known: Iterable[str]) -> Optional[str]:
    close = difflib.get_close_matches(str(key), sorted(known), n=1, cutoff=0.6)
    if not close:
        folded = {k.lower().replace("_", ""): k for k in known}
        close = [folded[str(key).lower().replace("_", "")]] if str(key).lower().replace("_", "") in folded else []
    return close[0] if close else None


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


#: What ``check`` read of the schema before 0.10.0, as names. A transitional table: a finding about anything NOT named here is new, so it is
#: raised as a warning (Q44) and its code is in ``NEWLY_READ``; the table goes with ``NEWLY_READ`` when those findings become the table's level.
_READ_BEFORE = {
    "ref_keys": ("locked", "log"),          # the keys of a data reference the walker checked
    "margin_sides": ("t", "r", "b", "l"),   # the sides of a margin it checked
    "named": (("cell-gene", "color"), ("cell-gene", "size"), ("cell-gene", "sections")),    # (panel type, key) whose `names` it looked up
    "sources": ("cell-group", "table", "gene-score"),     # the provider sources whose panel it looked for
}
#: The keys of a factor the page's normaliser keeps as they are and never refuses (a finding about one is a warning, Q44).
_PAGE_KEEPS = ("locked",)
#: The keys of a data reference's own whose wrong type the page's normaliser refuses, in a factor's source (``normalizeSource``).
_PAGE_REFUSES_IN_FACTOR = ("column", "layer")
#: A number the page limits by a site setting that is larger than the schema's bound (the bins of a Cell Count input: ``limits.grid_1d_bins``).
_SITE_LIMITED = ("bins",)
#: The slot of the data reference to the entries the dataset's structure lists them under, where the names differ.
_STRUCTURE_KEY = {"layer": "layers"}


class _Walker:
    """One panel's configuration against its schema entry: tier 1, and the data references tier 2 reads."""

    #: The kinds of a spec, one reader each (``_kind_<kind>``). A schema with a kind that is not here is refused when a panel is read.
    KINDS = ("string", "number", "boolean", "enum", "list", "object", "dataRef", "panelRef", "factor")

    def __init__(self, schema: Dict[str, Any], ptype: str, panel_id: str, base: Tuple[Any, ...], add: Callable[[Dict[str, Any]], None]):
        self.schema, self.ptype, self.panel_id, self.base, self.add = schema, ptype, panel_id, base, add
        self.entry = schema["panelTypes"][ptype]
        self.label = self.entry["label"]
        providers = {t for types in (self.entry.get("providers") or {}).values() for t in types}
        self.provider_types = providers
        self.look: Dict[str, Dict[str, Any]] = {}
        self.look_tops: Set[str] = set()
        for opt in (self.entry.get("look") or {}).get("options", []):
            self.look[opt["key"]] = opt
            self.look_tops.add(opt["key"].split(".")[0])
            if opt.get("unlinkedKey"):
                self.look[opt["unlinkedKey"]] = {"kind": "boolean", "key": opt["unlinkedKey"]}
                self.look_tops.add(opt["unlinkedKey"].split(".")[0])
        self.refs: List[Dict[str, Any]] = []       # data references seen: {path, ref, role, factor, parent}
        self.panel_refs: List[Dict[str, Any]] = []  # references to other panels: {path, target, allowed}
        self.named: List[Dict[str, Any]] = []      # strings that name something in the dataset (the `names` of their spec): {parts, kind, value, owner}
        self.name_kinds: Set[str] = set()          # the `names` the type's keys declare
        self._soft: Optional[Callable[..., bool]] = None     # while set, says of a finding that it is a warning here (Q44)
        self._read_kinds()

    def _read_kinds(self) -> None:
        """Refuse a schema with a kind this walker has no reader for (a spec of it would pass unread), and note which `names` the keys declare."""
        kinds: Set[Any] = set(self.schema.get("vocabulary") or ())
        kinds |= {opt.get("kind") for opt in self.look.values()}

        def walk(spec: Any) -> None:
            if not isinstance(spec, dict):
                return
            kinds.add(spec.get("kind"))
            if spec.get("names"):
                self.name_kinds.add(spec["names"])
            for inner in (spec.get("keys") or {}).values():
                walk(inner)
            walk(spec.get("items"))
        for group in (self.entry["keys"], self.schema["commonKeys"], self.schema["dataRef"]["keys"]):
            for spec in group.values():
                walk(spec)
        unknown = sorted(str(k) for k in kinds - set(self.KINDS))
        if unknown:
            raise SchemaError(f"The panel schema has a kind of value this check does not read: {', '.join(unknown)}. "
                              f"Add a reader `_kind_<kind>` to _Walker (annzarro/agent/check.py) and the kind to _Walker.KINDS.")

    # -- reporting
    def at(self, *parts: Any) -> str:
        return pointer(*self.base, *parts)

    def say(self, level: str, code: str, message: str, *parts: Any, hint: str = "", allowed: Optional[Sequence[Any]] = None,
            value: Any = None, has_value: bool = False) -> None:
        if level == "error" and code in NEWLY_READ and self.soft(code, parts, value, allowed):       # a key read for the first time that the page does not refuse (Q44)
            level = "warning"
        self.add(finding(level, code, message, panel=self.panel_id, path=self.at(*parts), hint=hint, allowed=allowed, value=value,
                         has_value=has_value))

    def soft(self, code: str, parts: Tuple[Any, ...], value: Any = None, allowed: Optional[Sequence[Any]] = None) -> bool:
        """Whether a finding of ``code`` at ``parts`` is a warning here (a key read for the first time that the page does not refuse)."""
        return self._soft is not None and bool(self._soft(code, parts, value, allowed))

    def wrong_type(self, message: str, *parts: Any, hint: str = "", value: Any = None, has_value: bool = False) -> None:
        self.say("error", "wrong_type", message, *parts, hint=hint, value=value, has_value=has_value)

    def out_of_range(self, message: str, *parts: Any, hint: str, allowed: Sequence[Any], value: Any) -> None:
        self.say("error", "out_of_range", message, *parts, hint=hint, allowed=allowed, value=value)

    # -- the configuration
    def config(self, cfg: Dict[str, Any]) -> None:
        keys, common = self.entry["keys"], self.schema["commonKeys"]
        known = set(keys) | set(common) | self.look_tops
        for key, value in cfg.items():
            if key in keys and key in self.look_tops and isinstance(value, dict):       # `rings`: the panel's keys and Plot Options
                own = keys[key].get("keys") or {}
                self.value(keys[key], {k: v for k, v in value.items() if k in own}, (key,), cfg)
                self.look_value(key, {k: v for k, v in value.items() if k not in own}, (key,))
            elif key in keys:
                self.value(keys[key], value, (key,), cfg)
            elif key in common:
                self.value({**common[key], "doc": ""}, value, (key,), cfg)
            elif key in self.look_tops:
                self.look_value(key, value, (key,))
            else:
                near = _nearest(key, known)
                self.say("warning", "unknown_key", f"{self.label} has no such configuration key; the panel ignores it.", key,
                         hint=(f'Did you mean "{near}"?' if near else f"Run `annzarro panel-sets schema {self.ptype}` for the keys."),
                         value=key, has_value=True)
        if (keys.get("columns", {}).get("items") or {}).get("computed") and isinstance(cfg.get("columns"), list):
            self._formulas(cfg["columns"])
        if self.ptype == "cell-gene":
            self._left_without_effect(cfg)

    def _left_without_effect(self, cfg: Dict[str, Any]) -> None:
        """A key of a Box, Violin or Swarm that the arrangement of its boxes leaves without effect (the page's ``cellsKind``, ``scaleBox`` and
        ``draw-box.js``). Keys kept for another mode are not named: the schema says of each that it is."""
        mode, boxes = cfg.get("mode"), cfg.get("boxes") or "gene_groups"
        if mode not in _BOX_MODES:
            return
        def ignored(message: str, *parts: str, hint: str) -> None:
            self.say("warning", "key_ignored", message, *parts, hint=hint)
        split, axis = cfg.get("cells") == "groups", _is_axis(cfg.get("cellAxis"))
        if boxes == "gene_cells" and axis and not split:
            ignored("With `boxes: gene_cells` a box holds every cell shown of one gene: `cellAxis` does not split it.", "cellAxis",
                hint='Write `cells: "groups"` for one box per gene in each group, or `boxes: "group_cells"` for one box per group.')
        elif split and boxes == "gene_cells" and not axis:
            ignored("There are no groups to split by.", "cells", hint="Write `cellAxis`, or leave `cells` out.")
        elif split and boxes in ("gene_groups", "group_genes"):
            ignored("Only `boxes: gene_cells` reads `cells`; these boxes hold group values, not cells.", "cells",
                hint='For boxes of cells write `boxes: "gene_cells"` with `cells: "groups"`, or `boxes: "group_cells"`.')
        over = boxes in ("gene_cells", "group_cells")
        color = cfg.get("color")
        if over and isinstance(color, dict) and color.get("stat") not in (None, "mean"):
            ignored("Boxes of cells hold each cell's own value: no statistic of a group is computed, only `color.layer` is read.", "color", "stat",
                hint="Leave `stat` out, or take boxes over groups.")
        if over and cfg.get("scale") == "group":
            ignored("Single cells have no scaling per group: the values are drawn unscaled.", "scale", hint='Take `"var"` (per gene), or leave `scale` out.')
        look = cfg.get("box")
        if isinstance(look, dict) and look.get("points") == "all" and mode == "violin":
            ignored("A violin does not read `box.points`.", "box", "points", hint='Write `box.violinPoints: "all"` for its values as dots.')

    def _formulas(self, columns: List[Any]) -> None:
        """What a formula reads: ``$0``, ``$1`` are its operands, and ``{col}`` is another column of the table (the page refuses one that is not
        there, and the column itself; a circle over other columns is left to the page). The formula's own text is not read."""
        from annzarro.agent.plotspec.elements import column_key
        formulas = [c["formula"] if isinstance(c, dict) and c.get("type") == "derived" and isinstance(c.get("formula"), dict) else {} for c in columns]
        keys = [column_key(c) if isinstance(c, dict) else None for c in columns]
        for i, (key, formula) in enumerate(zip(keys, formulas)):
            operands = [o.get("col") if isinstance(o, dict) else None for o in formula["of"]] if isinstance(formula.get("of"), list) else []
            for n, col in enumerate(operands):
                at = ("columns", i, "formula", "of", n, "col")
                if isinstance(col, str) and col and col not in keys:
                    self.say("error", "reference_missing", "The table has no such column.", *at, value=col, has_value=True, allowed=sorted(k for k in keys if k)[:MAX_ALLOWED])
                if col is not None and col == key:
                    self.say("error", "reference_loop", "The formula reads itself.", *at)
            f = formula.get("f")
            slots = re.findall(r"\$(\d+)", re.sub(r"\[(?:[^\]]|\]\])*\]", "", f)) if isinstance(f, str) and isinstance(formula.get("of"), list) else []
            if any(len(s) > 6 or int(s) >= len(operands) for s in slots):
                self.say("error", "bad_format", "The formula names an operand that is not in `of`.", "columns", i, "formula", "f", value=f, has_value=True,
                         hint="`$0` is the first one.")

    def look_value(self, key: str, value: Any, parts: Tuple[Any, ...]) -> None:
        dotted = ".".join(str(p) for p in parts)
        opt = self.look.get(dotted)
        if opt is not None:
            self.look_option(opt, value, parts)
            return
        prefix = dotted + "."
        children = {k for k in self.look if k.startswith(prefix)}
        if not children:
            return
        if not isinstance(value, dict):
            if value is not None:
                self.say("error", "wrong_type", "This key holds an object of options.", *parts, hint="See the Plot options of the schema.", value=value)
            return
        for sub, inner in value.items():
            nxt = parts + (sub,)
            nested = ".".join(str(p) for p in nxt)
            if nested in self.look or any(k.startswith(nested + ".") for k in self.look):
                self.look_value(key, inner, nxt)
            else:
                known = {k[len(prefix):].split(".")[0] for k in children}
                near = _nearest(sub, known)
                self.say("warning", "unknown_key", f"{self.label} has no such option here; the panel ignores it.", *nxt,
                         hint=(f'Did you mean "{near}"?' if near else "See the Plot options of the schema."), value=sub, has_value=True)

    def look_option(self, opt: Dict[str, Any], value: Any, parts: Tuple[Any, ...]) -> None:
        spec: Dict[str, Any] = {"kind": opt["kind"], "doc": ""}
        for k in ("min", "max", "values", "nullable", "maxLength", "orValues"):
            if k in opt:
                spec[k] = opt[k]
        if opt.get("default") is None:
            spec["nullable"] = True                           # an option whose default is null is "not set" when null
        if opt["kind"] == "string":
            spec["nullable"] = True
            if value is not None and isinstance(value, str) and opt.get("format") == "color" and not _COLOR.match(value):
                self.say("warning", "bad_color", "A color is written #rgb, #rrggbb or #rrggbbaa; anything else is ignored.", *parts, value=value)
                return
        if opt["kind"] == "object":
            if value is None:
                return
            if not isinstance(value, dict):
                self.say("error", "wrong_type", "This option holds an object.", *parts, value=value)
                return
            for side in opt.get("keys") or ():                # the sides of a margin, and its padding
                if side in value and not _is_number(value[side]):
                    if side in _READ_BEFORE["margin_sides"]:
                        self.say("error", "wrong_type", "A margin is a number of pixels.", *parts, side, value=value[side])
                    else:
                        self.say("warning", "wrong_type", "A margin is a number of pixels.", *parts, side, value=value[side])
            return
        self.value(spec, value, parts)

    # -- one value against one spec
    def value(self, spec: Dict[str, Any], value: Any, parts: Tuple[Any, ...], owner: Optional[Dict[str, Any]] = None) -> None:
        """``owner`` is the object the value is a key of, when it is one (a name that is a layer is read beside its statistic)."""
        if value is None:
            if not (spec.get("nullable") or ("default" in spec and spec["default"] is None) or spec.get("transient")):
                self.say("warning", "wrong_type", "This key does not take null; leave it out to have its default.", *parts, hint="The schema does not list it as nullable.")
            return
        reader = getattr(self, "_kind_" + str(spec.get("kind")), None)
        if reader is None:
            raise SchemaError(f"The panel schema has a kind of value this check does not read: {spec.get('kind')}.")
        reader(spec, value, parts, owner)

    def _kind_string(self, spec: Dict[str, Any], value: Any, parts: Tuple[Any, ...], owner: Optional[Dict[str, Any]]) -> None:
        accepts = spec.get("accepts") or []
        if isinstance(value, str):
            if spec.get("maxLength") and len(value) > spec["maxLength"]:
                self.say("warning", "too_long", f"Longer than {spec['maxLength']} characters.", *parts)
            if spec.get("pattern") and not re.fullmatch(spec["pattern"], value):
                self.say("error", "bad_format", "The text is not in the format this key reads (see the key's description in the schema).", *parts,
                         value=value, hint=f"The format is the expression {spec['pattern']}")
            if spec.get("names"):
                self.named.append({"parts": parts, "kind": spec["names"], "value": value, "owner": owner or {}})
        elif not (("number" in accepts and _is_number(value)) or ("list" in accepts and isinstance(value, list))):
            self.wrong(spec, value, parts, "text")

    def _kind_number(self, spec: Dict[str, Any], value: Any, parts: Tuple[Any, ...], owner: Optional[Dict[str, Any]]) -> None:
        accepts = spec.get("accepts") or []
        if isinstance(value, str) and value in (spec.get("orValues") or ()):
            return                                            # a word the number also takes (Entries, at most: "all")
        if not _is_number(value) and not (("string" in accepts) and isinstance(value, str)):
            self.wrong(spec, value, parts, "number" + "".join(f' or "{w}"' for w in spec.get("orValues") or ()))
        elif _is_number(value):
            if value != value or value in (float("inf"), float("-inf")):
                self.wrong_type("A number must be finite.", *parts)
            elif spec.get("integer") and value != int(value):
                self.say("error", "not_integer", "A whole number is needed.", *parts, value=value)
            elif ("min" in spec and value < spec["min"]) or ("max" in spec and value > spec["max"]):
                self.out_of_range("The number is outside the allowed range.", *parts, allowed=[spec.get("min"), spec.get("max")], value=value,
                                  hint="`allowed` is [least, greatest]; null is no bound.")

    def _kind_boolean(self, spec: Dict[str, Any], value: Any, parts: Tuple[Any, ...], owner: Optional[Dict[str, Any]]) -> None:
        if not isinstance(value, bool):
            self.wrong(spec, value, parts, "true or false")

    def _kind_enum(self, spec: Dict[str, Any], value: Any, parts: Tuple[Any, ...], owner: Optional[Dict[str, Any]]) -> None:
        values = spec.get("values", [])
        if not any(type(v) is type(value) and v == value for v in values):
            self.say("error", "value_not_allowed", "The value is not one of the allowed ones.", *parts, allowed=values, value=value)

    def _kind_list(self, spec: Dict[str, Any], value: Any, parts: Tuple[Any, ...], owner: Optional[Dict[str, Any]]) -> None:
        if not isinstance(value, list):
            self.wrong(spec, value, parts, "a list")
            return
        if spec.get("maxItems") and len(value) > spec["maxItems"]:
            self.say("warning", "too_many_items", f"At most {spec['maxItems']} entries are read.", *parts)
        for i, item in enumerate(value):
            self.value(spec["items"], item, parts + (i,))

    def _kind_object(self, spec: Dict[str, Any], value: Any, parts: Tuple[Any, ...], owner: Optional[Dict[str, Any]]) -> None:
        if not isinstance(value, dict):
            self.wrong(spec, value, parts, "an object")
            return
        if parts == ("searchBuilderConfig",) and any(mark in value for mark in FILTER_MARKS):
            total, written = value.get("criteria_total"), filter_conditions(value)
            if written < total if isinstance(total, (int, float)) else not written:
                self.say("error", "filter_left_out", "This table has a filter whose conditions `get_view` left out: opened like this, the view would lose the filter.", *parts,
                         hint="Write the whole filter and delete `criteria_total` and `withheld`, propose new panels with `add`, or ask the user.")
            value = {k: v for k, v in value.items() if k not in FILTER_MARKS}
        keys = spec.get("keys") or {}
        for rule in spec.get("requires") or []:
            if all(value.get(k) == v for k, v in rule["when"].items()) and value.get(rule["key"]) is None:
                when = ", ".join(f"{k} is {json.dumps(v)}" for k, v in rule["when"].items())
                self.say("error", "key_required", f"When {when}, the key `{rule['key']}` is needed.", *parts, rule["key"])
        if spec.get("open") or not keys:
            for k, inner in value.items():
                if k in keys:
                    self.value(keys[k], inner, parts + (k,), value)
            return
        for k, inner in value.items():
            if k in keys:
                self.value(keys[k], inner, parts + (k,), value)
            else:
                near = _nearest(k, keys)
                self.say("warning", "unknown_key", f"{self.label} has no such key here; the panel ignores it.", *(parts + (k,)),
                         hint=(f'Did you mean "{near}"?' if near else f"Run `annzarro panel-sets schema {self.ptype}` for the keys."),
                         value=k, has_value=True)

    def _kind_dataRef(self, spec: Dict[str, Any], value: Any, parts: Tuple[Any, ...], owner: Optional[Dict[str, Any]]) -> None:
        self.data_ref(spec, value, parts, factor=False)

    def _kind_factor(self, spec: Dict[str, Any], value: Any, parts: Tuple[Any, ...], owner: Optional[Dict[str, Any]]) -> None:
        if not isinstance(value, dict):
            self.wrong(spec, value, parts, "an object")
            return
        keys = spec.get("keys") or {}
        if isinstance(value.get("source"), dict):                  # a Cell Count input: {source: {type, key}, ...}, then the keys of a factor
            for k, inner in value.items():
                if k == "source":
                    self.data_ref(spec, inner, parts + ("source",), factor=True)
                elif k in keys:
                    outer, self._soft = self._soft, self._factor_soft
                    try:
                        self.value(keys[k], inner, parts + (k,), value)
                    finally:
                        self._soft = outer
                elif keys:
                    near = _nearest(k, keys)
                    self.say("warning", "unknown_key", f"{self.label} has no such key here; the panel ignores it.", *(parts + (k,)),
                             hint=(f'Did you mean "{near}"?' if near else f"Run `annzarro panel-sets schema {self.ptype}` for the keys."),
                             value=k, has_value=True)
        elif "type" in value:                                       # a Cell Grouping's `source` is the reference itself
            self.data_ref(spec, value, parts, factor=True)

    @staticmethod
    def _factor_soft(code: str, parts: Tuple[Any, ...], value: Any, allowed: Optional[Sequence[Any]]) -> bool:
        """A finding inside a factor that is a warning: a key the page keeps as it is, and a number above the schema's bound that the page
        limits by a site setting; the rest the page's normaliser refuses (``normalizePartitioning``), so it stays an error."""
        if parts and parts[-1] in _PAGE_KEEPS:
            return True
        return bool(code == "out_of_range" and parts and parts[-1] in _SITE_LIMITED and _is_number(value) and allowed and allowed[1] is not None
                    and value > allowed[1])

    def _kind_panelRef(self, spec: Dict[str, Any], value: Any, parts: Tuple[Any, ...], owner: Optional[Dict[str, Any]]) -> None:
        if not isinstance(value, str):
            self.wrong(spec, value, parts, "a panel id")
        elif value not in ("", spec.get("noneValue", "none")):       # the empty text, and the value the spec writes for "no panel", mean none
            self.panel_refs.append({"parts": parts, "target": value, "types": list(spec.get("panelTypes") or []), "new": False, "reads_closed": True})

    def wrong(self, spec: Dict[str, Any], value: Any, parts: Tuple[Any, ...], wanted: str) -> None:
        self.wrong_type(f"This key holds {wanted}.", *parts, value=value, hint=f"Found a value of type {_json_type(value)}.")

    def data_ref(self, spec: Dict[str, Any], ref: Any, parts: Tuple[Any, ...], factor: bool) -> None:
        if not isinstance(ref, dict):
            self.wrong(spec, ref, parts, "a data reference {type, key, ...}")
            return
        if ref.get("col") and "col" in (spec.get("keys") or {}):    # an operand that is another column of the table
            self.value(spec["keys"]["col"], ref["col"], parts + ("col",), ref)
            return
        slots = list(spec.get("slots") or []) + ([spec["computed"]] if spec.get("computed") else [])
        allowed = ["none"] + slots + sorted(t for t in self.provider_types if t not in slots)
        kind = ref.get("type")
        if not isinstance(kind, str):
            self.say("error", "bad_source_type", "A data reference names its slot in `type`.", *parts, "type", allowed=allowed, value=kind, has_value=True)
            return
        if kind not in allowed:
            self.say("error", "bad_source_type", "This panel does not take that data slot here.", *parts, "type", allowed=allowed, value=kind)
            return
        if kind != "none" and not isinstance(ref.get("key"), str):
            self.say("error", "missing_key", "A data reference names its key in `key`.", *parts, "key", value=ref.get("key"), has_value=True)
            return
        column = ref.get("column")
        if _is_number(column) and (column != column or column in (float("inf"), float("-inf"))):
            self.say("error", "wrong_type", "A number must be finite.", *parts, "column")
        own = spec.get("keys") or {}                               # what a table's column holds beside a data reference
        if kind == spec.get("computed"):
            self._computed(ref, parts, "formula" in own)
        for sub, inner in ref.items():                             # every key of a data reference the schema describes
            if sub in own and (inner is not None or sub == "name"):
                self.value(own[sub], inner, parts + (sub,), ref)
            ds = self.schema["dataRef"]["keys"].get(sub)
            if ds is None or sub in ("type", "key") or ds.get("transient"):
                continue
            first_time = sub not in _READ_BEFORE["ref_keys"] and not (factor and sub in _PAGE_REFUSES_IN_FACTOR)
            outer, self._soft = self._soft, ((lambda code, p, v, a: True) if first_time else None)
            try:
                self.value(ds, inner, parts + (sub,), ref)
            finally:
                self._soft = outer
        self.refs.append({"parts": parts, "ref": ref, "factor": factor, "role": spec.get("role"), "spec": spec})
        source = self.schema["sources"].get(kind)
        if source is not None and isinstance(ref.get("key"), str) and ref["key"]:
            self.panel_refs.append({"parts": parts + ("key",), "target": ref["key"], "types": list(source["panelTypes"]),
                                    "new": kind not in _READ_BEFORE["sources"], "reads_closed": bool(source.get("readsClosed"))})


    def _computed(self, ref: Dict[str, Any], parts: Tuple[Any, ...], column: bool) -> None:
        """A computed column holds a formula, or the line of the selection tool, and each of these its parts (the page computes nothing else); an
        operand (not ``column``) may be a line only."""
        how = "formula" if column and ref.get("formula") else "expr" if ref.get("expr") else None
        if how is None:
            say = "A computed column holds its `formula` (or `expr`, a line)." if column else "An operand that is computed is a line: it holds `expr`."
            self.say("error", "missing_key", say, *parts, "formula" if column else "expr", value=None, has_value=True)
        elif isinstance(ref[how], dict):
            for part in ("f", "of") if how == "formula" else ("y", "x", "m"):
                if ref[how].get(part) in (None, ""):
                    self.say("error", "missing_key", f"A computed column names `{part}` in `{how}`.", *parts, how, part, value=None, has_value=True)


def _json_type(value: Any) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    return {"str": "string", "list": "list", "dict": "object", "NoneType": "null"}.get(type(value).__name__, type(value).__name__)


# ------------------------------------------------------------------------------------------------ the dataset (tier 2)

@dataclass
class DatasetFacts:
    """What tier 2 knows of the dataset: metadata and names only; no matrix is read."""

    path: str
    structure: Dict[str, Any]
    n_obs: int
    n_vars: int
    _names: Dict[str, Optional[Set[str]]] = field(default_factory=dict)
    skipped_names: Set[str] = field(default_factory=set)
    _causes: Dict[str, names_gateway.Cause] = field(default_factory=dict)

    @classmethod
    def read(cls, path: str) -> "DatasetFacts":
        from annzarro.core import dataset_info
        info = dataset_info.read_info(path, parts=("structure",))["structure"]
        return cls(path, info, int(info.get("n_obs") or 0), int(info.get("n_vars") or 0))

    def without_names(self) -> "DatasetFacts":
        """The same facts with no name of a cell or a gene, and none is read: for what the columns and their numbers of groups settle."""
        return DatasetFacts(self.path, self.structure, self.n_obs, self.n_vars, _names={"cells": set(), "genes": set()})

    def columns(self, axis: str) -> Dict[str, Dict[str, Any]]:
        table = self.structure.get(axis) or {}
        return {c["name"]: c for c in table.get("columns", []) if isinstance(c, dict) and "name" in c}

    def columns_complete(self, axis: str) -> bool:
        table = self.structure.get(axis) or {}
        cols = table.get("columns", [])
        total = table.get("n_columns") or table.get("columns_total")
        cap = (self.structure.get("caps") or {}).get("columns")
        return not (total and total > len(cols)) and not (cap and len(cols) >= cap)

    def slot(self, name: str) -> Dict[str, Dict[str, Any]]:
        sl = self.structure.get(name) or {}
        return {i["name"]: i for i in sl.get("items", []) if isinstance(i, dict) and "name" in i}

    def slot_complete(self, name: str) -> bool:
        sl = self.structure.get(name) or {}
        total = sl.get("total")
        return not (isinstance(total, int) and total > len(sl.get("items", [])))

    def names(self, entity: str) -> Optional[Set[str]]:
        """The cell or gene names, or None when they are not read (then ``skipped_names`` says so, and :meth:`why_not` why)."""
        if entity in self._names:
            return self._names[entity]
        from annzarro.agent import names_cache
        try:
            self._names[entity] = names_cache.names(self.path, entity, NAMES_CAP)
        except names_gateway.NotRead as exc:
            self._names[entity], self._causes[entity] = None, exc.cause
            self.skipped_names.add(entity)
        return self._names[entity]

    def why_not(self, entity: str) -> str:
        """Why the names of ``entity`` were not read: the one cause, as the end of a sentence."""
        return self._causes.get(entity, names_gateway.Cause.FAILED).value.format(most=NAMES_CAP)


def config_ref_entity(schema: Dict[str, Any], entry: Dict[str, Any], slot: Any) -> Optional[str]:
    """What the ``column`` of a reference that names a cell or a gene names: for a slot whose ``column`` is a name, the axis the slot is
    indexed by (a cell for ``obsp``, a gene for ``varp``); for one that is both (a layer), a gene when the panel works along cells, else a cell."""
    spec = schema["slots"].get(slot) if isinstance(slot, str) else None
    if not spec or spec["column"] != "name":
        return None
    if spec["axis"] in ("cells", "genes"):
        return spec["axis"]
    return "genes" if entry.get("entity") == "cells" else "cells"


CELL_KEPT_HINT = "For a drawing, leave this locked cell, condition or search out of the set."


def _reads_cell_names(node: Any) -> bool:
    """Whether a table's saved filter has a condition on the column of the cell names (its key, or its title where no key is written)."""
    stack = [node]
    while stack:
        entry = stack.pop()
        if isinstance(entry, dict) and isinstance(entry.get("criteria"), list):
            stack.extend(entry["criteria"])
        elif isinstance(entry, dict) and (entry.get("origData") == filter_intent.CELL_NAMES or entry.get("data") == "Cell ID"):
            return True
    return False


def _check_cells_named(walker: _Walker, cfg: Dict[str, Any]) -> None:
    """The places of a panel, beyond its references and its named strings, where a set the caller wrote picks cells by name."""
    if walker.entry.get("entity") != "cells" or "searchBuilderConfig" not in walker.entry["keys"]:
        return
    if cfg.get("searchText") == CELL_STANDIN:
        walker.say(*CELL_KEPT, "searchText", hint=CELL_KEPT_HINT)
    lists = [k for k, spec in walker.entry["keys"].items() if spec.get("holds") == "names" and cfg.get(k)]
    for key in lists + ["searchText"] * (cfg.get("searchText") not in (None, "", CELL_STANDIN)) + ["searchBuilderConfig"] * _reads_cell_names(cfg.get("searchBuilderConfig")):
        walker.say(*CELL_NAMED, key, hint=CELL_NAMED_HINT)


def _is_cell_ids(col: Optional[Dict[str, Any]], facts: DatasetFacts) -> bool:
    """Whether a column has a group for each cell, so that it names them; more groups than cells where the dataset was cut down."""
    return bool(col) and col.get("kind") == "categorical" and (col.get("categories") or 0) >= facts.n_obs > 1


def _check_refs(walker: _Walker, facts: DatasetFacts, limits: Dict[str, Any], cfg: Dict[str, Any], add: Callable[[Dict[str, Any]], None],
                values: bool = True, stored: bool = False) -> None:
    slots = walker.schema["slots"]
    tables = {name: (facts.columns(name), facts.columns_complete(name)) for name, s in slots.items() if _is_table_slot(s)}
    levels_max = limits.get("limits.grid_categorical_levels", 200)
    mode = cfg.get("mode") if isinstance(cfg.get("mode"), str) else None
    for item in walker.refs:
        ref, parts = item["ref"], item["parts"]
        slot, key = ref.get("type"), ref.get("key")
        entry = slots.get(slot) if isinstance(slot, str) else None
        if slot in (None, "none") or not isinstance(key, str) or entry is None:
            continue
        say = lambda level, code, message, *extra, **kw: walker.say(level, code, message, *(parts + extra), **kw)    # noqa: E731
        if _is_table_slot(entry):
            cols, full = tables[slot]
            # a figure prints them: a tick, a legend entry or a group for each cell. A plot's hover and a table's column are in no figure
            drawn = item["factor"] or ref.get("hiddenLevels") or (walker.entry.get("plot") and parts[0] != "hoverInfo")
            if drawn and entry["axis"] == "cells" and not values and (entry["indexKey"] and key == "_index" or _is_cell_ids(cols.get(key), facts)):
                if not stored:
                    say(*CELL_NAMED, "key", hint=CELL_NAMED_HINT)
                    continue
                say(*CELLS_PRINTED, "key", hint=CELLS_PRINTED_HINT)
            if (entry["indexKey"] and key == "_index") or key in cols:
                col = cols.get(key)
                if col and item["factor"] and col.get("kind") == "categorical":
                    n = col.get("categories")
                    if isinstance(n, int) and n > levels_max and walker.entry.get("plot"):
                        say("warning", "many_levels", f"The column has more than {levels_max} levels; this plot type draws at most that many.",
                            "key", value=key, has_value=True, hint=f"It has {n} levels; bin it or pick another column.")
                if col and item["factor"] and col.get("kind") in NUMERIC_KINDS and not _has_binning(walker, item, cfg, mode):
                    say("warning", "numeric_without_binning", "A numeric column groups cells by value only when it is binned.", "key",
                        value=key, has_value=True, hint="Add `binning` to the input, or use a categorical column.")
                continue
            if full:
                say("error", "field_missing", f"This dataset has no such {'cell' if entry['axis'] == 'cells' else 'gene'} annotation column.", "key",
                    value=key, has_value=True, hint="The dataset's own column list is in its structure (the Structure tab of the dataset's details).")
        elif entry["column"] in ("dimension", "name"):
            structure = _STRUCTURE_KEY.get(slot, slot)
            items = facts.slot(structure)
            if key not in items and key not in entry["implicit"]:
                if facts.slot_complete(structure):
                    say("error", "field_missing", f"This dataset has no such `{slot}` entry.", "key", value=key, has_value=True,
                        allowed=sorted(items)[:MAX_ALLOWED], hint="`allowed` lists the entries of this slot.")
                continue
            if entry["column"] == "dimension":
                column = ref.get("column")
                shape = (items.get(key) or {}).get("shape")
                # a column is a position (a number, or digits as text, as the page reads them: /^\d+$/) or the name of a column of a labelled
                # matrix (names are not looked up here)
                text_position = isinstance(column, str) and _POSITION.fullmatch(column) is not None
                numeric = _is_number(column) and (isinstance(column, int) or math.isfinite(column))
                if (numeric or text_position) and shape and len(shape) > 1 and not 0 <= (int(column) if numeric else _position_of(column)) < int(shape[1]):
                    say("error", "dimension_missing", f"The entry has {shape[1]} dimensions, counted from 0.", "column", value=column, has_value=True)
                elif isinstance(column, str) and column and not text_position:
                    say("note", "column_name_not_checked", "A column of this entry given by name is not looked up (only a position is checked).", "column",
                        value=column, has_value=True, hint="Look at the render to see whether the page found it.")
            elif ref.get("locked") is True and ref.get("column"):
                entity = config_ref_entity(walker.schema, walker.entry, slot)
                if entity == "cells" and not values:  # a cell's name is neither confirmed nor denied with data values off (Q15 (a), L24)
                    if stored:
                        say("note", "focus_not_checked", "A locked reference names a cell; it was not looked up: this connection does not read data values.", "column")
                    elif ref["column"] == CELL_STANDIN:
                        say(*CELL_KEPT, "column", hint=CELL_KEPT_HINT)
                    else:
                        say(*CELL_NAMED, "column", hint=CELL_NAMED_HINT)
                    continue
                names = facts.names(entity) if entity else None
                if names is not None and str(ref["column"]) not in names:
                    say("error", "name_missing", f"A locked reference names a {'cell' if entity == 'cells' else 'gene'} this dataset does not have.",
                        "column", value=ref["column"], has_value=True)


def _is_table_slot(entry: Dict[str, Any]) -> bool:
    """A slot of annotation columns of the cells or the genes (``obs``, ``var``): its ``column`` means nothing, and its keys are column names."""
    return entry["column"] == "none" and entry["axis"] in ("cells", "genes")


def _entity_of(schema: Dict[str, Any], slot: Any) -> Optional[str]:
    """What a slot of the dataset indexes, ``cells`` or ``genes``, from the slot table (``None`` for a slot of both: a layer, or for no slot)."""
    axis = (schema["slots"].get(slot) or {}).get("axis") if isinstance(slot, str) else None
    return axis if axis in ("cells", "genes") else None


def _check_names(walker: _Walker, facts: DatasetFacts, values: bool, stored: bool = False) -> None:
    """The strings the schema says name something in the dataset (the ``names`` of their spec): a layer, a gene, a cell. The Cell-Gene Plot's
    Color and Size statistics read a layer (absent is the implicit one; "count" reads none) and its sections name genes one by one; the
    descriptor holds them as plain strings, so tier 1 cannot know they are names (review M4)."""
    entities = {_entity_of(walker.schema, k) for k in walker.name_kinds}
    genes = facts.names("genes") if "genes" in entities else None
    cells = facts.names("cells") if "cells" in entities and values else None
    for item in walker.named:
        parts, kind, name, owner = item["parts"], item["kind"], item["value"], item["owner"]
        before = (walker.ptype, parts[0]) in _READ_BEFORE["named"]
        if kind in walker.schema["slots"] and walker.schema["slots"][kind]["column"] == "name":     # `layer`: the name of an entry of a slot
            structure = _STRUCTURE_KEY.get(kind, kind)
            entries = facts.slot(structure)
            if name in ("",) + tuple(walker.schema["slots"][kind]["implicit"]) or owner.get("stat") == "count" or name in entries \
                    or not facts.slot_complete(structure):
                continue
            where = dict(hint="`allowed` lists the entries of this slot.", allowed=sorted(entries)[:MAX_ALLOWED], value=name, has_value=True)
            if before:
                walker.say("error", "field_missing", f"This dataset has no such `{kind}` entry.", *parts, **where)
            else:
                walker.say("warning", "field_missing", f"This dataset has no such `{kind}` entry.", *parts, **where)
        elif _entity_of(walker.schema, kind) == "genes" and genes is not None and name and name not in genes:
            if before:
                walker.say("error", "name_missing", "A section names a gene this dataset does not have.", *parts, value=name, has_value=True)
            else:
                walker.say("warning", "name_missing", "This key names a gene this dataset does not have.", *parts, value=name, has_value=True)
        elif _entity_of(walker.schema, kind) == "cells" and name:
            if not values and stored:
                walker.say("note", "focus_not_checked", "A cell named here was not looked up: this connection does not read data values.", *parts)
            elif not values:
                if name != CELL_STANDIN:
                    walker.say(*CELL_NAMED, *parts, hint=CELL_NAMED_HINT)
            elif cells is not None and name not in cells:
                walker.say("warning", "name_missing", "This key names a cell this dataset does not have.", *parts, value=name, has_value=True)


def _check_equal_aspect(walker: _Walker, cfg: Dict[str, Any]) -> None:
    """A plot whose first two axes are two columns of one embedding and that says nothing of the switch the page fills at open (`filledAtOpen`:
    Equal aspect) opens with one unit on x shorter than one on y: the page turns it on only for a plot it chose the axes of itself (the chooser).
    A value written, true or false, is the author's and gets no note (design-0100-view-diff.md 7; M2-CONTRACT 3e item 4)."""
    keys = walker.entry["keys"]
    switches = [k for k, s in keys.items() if s.get("kind") == "boolean" and s.get("filledAtOpen")]
    axes = [k for k, s in keys.items() if s.get("kind") == "dataRef" and s.get("role") == "axis" and s.get("nullable") is False]
    if not switches or len(axes) < 2 or any(k in cfg for k in switches):
        return
    x, y = cfg.get(axes[0]), cfg.get(axes[1])
    if not (isinstance(x, dict) and isinstance(y, dict)):
        return
    slots = walker.schema["slots"]
    if (x.get("type") == y.get("type") and x.get("type") in slots and slots[x["type"]]["column"] == "dimension" and isinstance(x.get("key"), str)
            and x.get("key") == y.get("key")):
        walker.say("note", "equal_aspect_unset", f"The axes are one embedding and `{switches[0]}` is not written, so the plot opens with Equal aspect off.",
                   hint=f"Write `{switches[0]}: true` for a plot that keeps the embedding's proportions; the chooser's plots do.")


def _has_binning(walker: _Walker, item: Dict[str, Any], cfg: Dict[str, Any], mode: Optional[str]) -> bool:
    """Whether a numeric factor is fine as it is: it carries `binning`, or the plot reads numbers there (histograms, densities: the
    ``numeric`` fact of the `mode` key lists, per mode, the inputs it reads as numbers; a Color by (`split`) is always levels)."""
    parts = item["parts"]
    owner: Any = cfg
    for p in (parts[:-1] if parts and parts[-1] == "source" else parts):
        owner = owner.get(p) if isinstance(owner, dict) else None
    if isinstance(owner, dict) and owner.get("binning"):
        return True
    numeric = (walker.entry["keys"].get("mode") or {}).get("numeric") or {}
    return bool(parts) and mode is not None and parts[0] in (numeric.get(mode) or ())


#: The modes that draw one shape of many values, and the fewest values that shape says more about than it invents. A violin is a density: from
#: fewer than ten it is mostly the smoothing. A box draws five numbers: from fewer than five it shows more than it was given.
FEW_VALUES = {"violin": 10, "box": 5}
_BOX_MODES = ("box", "violin", "swarm")


def _is_axis(value: Any) -> bool:
    return isinstance(value, dict) and value.get("type") not in (None, "none") and isinstance(value.get("key"), str) and value["key"] != ""


def _levels_on(facts: DatasetFacts, factor: Any, column: Any) -> Optional[int]:
    """How many levels of an obs column a factor (or a cell axis) leaves on, at most; None when that takes computing (a number, binned or not)."""
    col = facts.columns("obs").get(column) if isinstance(column, str) else None
    n = col.get("categories") if col and col.get("kind") == "categorical" else None
    if not isinstance(n, int) or not isinstance(factor, dict):
        return None
    ticked, unticked = factor.get("ticked"), factor.get("unticked")
    if factor.get("fixed") is True and isinstance(ticked, list):
        return min(n, len(ticked))
    return max(0, n - len(unticked)) if isinstance(unticked, list) else n


def _groups_at_most(facts: DatasetFacts, axis: Any, configs: Dict[str, Dict[str, Any]]) -> Optional[int]:
    """The most groups a cell axis can give: 1 without one, the levels of its column, or the combinations of its Cell Grouping's factors."""
    if not _is_axis(axis):
        return 1
    if axis["type"] == "obs":
        return _levels_on(facts, axis, axis["key"])
    grouping = configs.get(axis["key"]) if axis["type"] == "cell-group" else None
    factors = grouping.get("partitionings") if isinstance(grouping, dict) else None
    if not isinstance(factors, list) or not factors:
        return None
    most = 1
    for factor in factors:
        source = factor.get("source") if isinstance(factor, dict) else None
        n = _levels_on(facts, factor, source.get("key")) if isinstance(source, dict) and source.get("type") == "obs" else None
        if n is None:
            return None
        most *= n
    return most


def _rows_of_sections(entries: Any, configs: Dict[str, Dict[str, Any]]) -> List[int]:
    """The rows of each section whose genes the set itself names: single genes that follow one another are one section; a Gene Table's rows
    are its filter's and are left out."""
    out: List[int] = []
    run = 0
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        if isinstance(entry.get("gene"), str):
            run += 1
            continue
        out, run = out + ([run] if run else []), 0
        source, how = entry.get("source"), entry.get("rows", "genes")
        recipe = configs.get(source) if isinstance(source, str) else None      # a signature writes its genes; a table writes none
        if how == "set":
            out.append(1)
        elif isinstance(recipe, dict):
            genes = [g for key in ("genes", "down") for g in (recipe.get(key) if isinstance(recipe.get(key), list) else []) if isinstance(g, str)]
            if genes:
                out.append(len(set(genes)) + (1 if how == "both" else 0))
    return out + ([run] if run else [])


def _check_few_values(walker: _Walker, facts: DatasetFacts, cfg: Dict[str, Any], configs: Dict[str, Dict[str, Any]]) -> None:
    """A box or violin of the group values that looks like a distribution of cells and is made of a handful of them."""
    mode, boxes = cfg.get("mode"), cfg.get("boxes") or "gene_groups"
    line = FEW_VALUES.get(mode) if isinstance(mode, str) else None
    if walker.ptype != "cell-gene" or line is None or boxes not in ("gene_groups", "group_genes"):
        return
    if boxes == "gene_groups":
        held, what = _groups_at_most(facts, cfg.get("cellAxis"), configs), "one value of each group"
    else:
        rows = _rows_of_sections(cfg.get("sections"), configs)
        held, what = min(rows) if rows else None, "one value of each row of its section"
    if held is None or not 0 < held < line:
        return
    hint = ('For the cells themselves write `boxes: "group_cells"` (one box per group) or `boxes: "gene_cells"` with `cells: "groups"`; '
            'mode "swarm" draws each value as a point.')
    if not _is_axis(cfg.get("cellAxis")):
        hint += " Without `cellAxis` there is one group: write it."
    walker.say("warning", "few_values", f"A {mode} holds {what}, not the cells: here at most {held} value{'' if held == 1 else 's'}, too few for "
               "its shape to show a distribution.", "boxes", hint=hint)


def _check_violin_points(walker: _Walker, facts: DatasetFacts, cfg: Dict[str, Any], configs: Dict[str, Dict[str, Any]], most: int) -> None:
    """All values on a violin that the page may leave out. Judged by the whole dataset and the genes the set names, and said without a count: what a
    condition of the set leaves is never told here."""
    look, boxes = cfg.get("box"), cfg.get("boxes") or "gene_groups"
    if walker.ptype != "cell-gene" or cfg.get("mode") != "violin" or not isinstance(look, dict) or look.get("violinPoints") != "all":
        return
    held = facts.n_obs if boxes in ("gene_cells", "group_cells") else _groups_at_most(facts, cfg.get("cellAxis"), configs)
    if held is None or held * max(1, sum(_rows_of_sections(cfg.get("sections"), configs))) <= most:
        return
    walker.say("warning", "key_ignored", f"All values draws up to {most:,} points in the whole plot; with more, the violins are drawn without them.",
               "box", "violinPoints", hint='Use mode "swarm" for more points.')


def _levels_of(facts: DatasetFacts) -> Callable[[Any], Optional[Set[str]]]:
    """The complete level texts of an obs column, or None when the facts do not hold every level (as ``levelsOf`` in subset-levels.js)."""
    obs_cols = facts.columns("obs")

    def levels(col: Any) -> Optional[Set[str]]:
        column = obs_cols.get(col) if isinstance(col, str) else None
        labels = column.get("labels") if column else None
        if not column or column.get("kind") != "categorical" or not isinstance(labels, list) or len(labels) != column.get("categories"):
            return None
        return {filter_intent.js_string(label) for label in labels}
    return levels


def _subset_cells_named(subset: Dict[str, Any], add: Callable[[Dict[str, Any]], None]) -> None:
    """A subset the caller wrote that reads the cell names, in a condition at any depth or to balance by."""
    def read(c: Any, path: Tuple[Any, ...]) -> None:
        if filter_intent.is_group(c):
            for logic in ("any", "all"):
                for i, member in enumerate(c[logic] if isinstance(c.get(logic), list) else ()):
                    read(member, path + (logic, i))
        elif isinstance(c, dict) and c.get("col") == filter_intent.CELL_NAMES:
            kept = c.get("values") == [CELL_STANDIN] or c.get("value") == CELL_STANDIN
            add(finding(*(CELL_KEPT if kept else CELL_NAMED), path=pointer("view", "subset", *path), hint=CELL_KEPT_HINT if kept else CELL_NAMED_HINT))
    for i, condition in enumerate(subset.get("where") if isinstance(subset.get("where"), list) else ()):
        read(condition, ("where", i))
    if filter_intent.stored_subset(subset)["balance"] == filter_intent.CELL_NAMES:
        add(finding(*CELL_NAMED, path=pointer("view", "subset", "balance"), hint=CELL_NAMED_HINT))


def _subset_findings(facts: DatasetFacts, subset: Any, add: Callable[[Dict[str, Any]], None]) -> bool:
    """The findings of a set's own subset against the dataset (design-0100-filter-intent, section 3), from the page's own reading of what a
    dataset lacks (:func:`annzarro.agent.filter_intent.dormant_of`). Warnings and notes only: a filter that names what this dataset lacks is
    kept for others by the page, never an error. Returns True when the page would not apply the subset here (a column is missing), so that
    the set opens on the default."""
    if not isinstance(subset, dict):
        return False
    where = subset.get("where") if isinstance(subset.get("where"), list) else []      # the document's own words: the findings point into it
    balance = filter_intent.stored_subset(subset)["balance"]
    if where or balance:
        add(finding("note", "subset_sets_filter", "This set carries a filter: opening it changes which cells every panel shows, and the filter "
                    "the user carries to other datasets.", path=pointer("view", "subset"),
                    hint="Leave `subset` out unless changing the cells shown is the point, and say so in `description`."))
    obs_cols = facts.columns("obs")
    known = facts.columns_complete("obs")
    # an incomplete column list cannot say a column is missing (as the old error was not raised then)
    # `_index` (the cell names) is present in every dataset and applied by the server; never dormant either (design/agents/M2-CONTRACT.md 3c)
    has = (lambda col: not known or (isinstance(col, str) and (col == "_index" or col in obs_cols)))
    levels = _levels_of(facts)
    not_applied = False

    def missing(path: Tuple[Any, ...], col: Any) -> None:
        nonlocal not_applied
        not_applied = True
        near = _nearest(col, obs_cols) if isinstance(col, str) else None
        add(finding("warning", "subset_not_in_dataset", "The subset names a cell annotation column this dataset does not have: opened here, "
                    "none of the subset applies and the default is shown.", path=pointer("view", "subset", *path), value=col, has_value=True,
                    hint=("A column with a similar name exists (see `suggest`). Or drop the condition." if near
                          else "Take the name from `store describe`, or drop the condition."),
                    suggest=[near] if near else None))

    def walk(items: Any, where_path: Tuple[Any, ...]) -> None:
        for i, c in enumerate(items):
            if filter_intent.is_group(c):
                logic = "any" if isinstance(c.get("any"), list) else "all"      # of two keys the page reads `any`
                walk(c[logic], where_path + (i, logic))
            elif isinstance(c, dict) and c.get("col") and isinstance(c["col"], str) and not has(c["col"]):      # no name at all: `bad_subset`
                missing(where_path + (i,), c.get("col"))

    if balance is not None and not has(balance):
        missing(("balance",), balance)
    walk(where, ("where",))
    for i, c in enumerate(where):
        if not isinstance(c, dict) or filter_intent.is_group(c) or not has(c.get("col")):
            continue
        for part in filter_intent.dormant_of([c], has, levels):
            gone = part.get("values") or []
            add(finding("note", "subset_values_not_in_dataset", "Some values of this condition are not levels of its column here; they select nothing.",
                        path=pointer("view", "subset", "where", i, "values"), value=", ".join(str(clean(v, 30)) for v in gone[:20]), has_value=True,
                        hint="Check the spelling against `store describe`."))
    return not_applied


def _tier2(schema: Dict[str, Any], facts: DatasetFacts, doc_view: Dict[str, Any], panels: List[Tuple[str, str, Dict[str, Any], "_Walker"]],
           add: Callable[[Dict[str, Any]], None], values: bool = True, site: Optional[Dict[str, Any]] = None, stored: bool = False) -> None:
    limits = schema.get("limits", {})
    configs = {pid: cfg for pid, _, cfg, _ in panels}
    for panel_id, ptype, cfg, walker in panels:
        _check_few_values(walker, facts, cfg, configs)
        _check_violin_points(walker, facts, cfg, configs, schema["document"]["limits"]["allValuesPoints"])
        _check_refs(walker, facts, limits, cfg, add, values, stored)
        _check_names(walker, facts, values, stored)
        if not (values or stored):
            _check_cells_named(walker, cfg)
        _check_equal_aspect(walker, cfg)
    constants = doc_view.get("constants") if isinstance(doc_view.get("constants"), dict) else {}
    constant_specs = schema["document"]["view"]["keys"]["constants"].get("keys") or {}
    for key, entity in ((k, _entity_of(schema, sp.get("names"))) for k, sp in constant_specs.items() if _entity_of(schema, sp.get("names"))):
        name = constants.get(key)
        if isinstance(name, str) and name and entity == "cells" and not values:
            # with data values off a cell's name is neither confirmed nor denied: cell names are often sample or patient ids (Q15 (a), L24)
            if stored:
                add(finding("note", "focus_not_checked", f"The cell named in `constants.{key}` was not looked up: this connection does not read data values.",
                            path=pointer("view", "constants", key)))
            elif name != CELL_STANDIN:
                add(finding(*CELL_NAMED, path=pointer("view", "constants", key), hint=CELL_NAMED_HINT))
        elif isinstance(name, str) and name:
            names = facts.names(entity)
            if names is not None and name not in names:
                add(finding("warning", "focus_not_found", f"The {'gene' if entity == 'genes' else 'cell'} named in `constants.{key}` is not in this dataset.",
                            path=pointer("view", "constants", key), value=name, hint="The panels will say it is missing; pick one the dataset has."))
    subset = doc_view.get("subset")
    if not (values or stored) and isinstance(subset, dict):
        _subset_cells_named(subset, add)
    page_would_not_apply = _subset_findings(facts, subset, add) or (isinstance(subset, dict) and filter_intent.subset_refused(subset) is not None)
    # the cells that open, against the lines the page asks at (the defaults of the base configuration)
    defaults = {**site_defaults(), **(site or {})}        # the site's lines when the caller has them, else the built-in ones
    effective = facts.n_obs
    if "subset" not in doc_view or page_would_not_apply:      # a subset the page refuses shows the default, as an absent one
        if facts.n_obs > defaults["subset_threshold"]:
            effective = defaults["subset_size"]
            add(finding("note", "default_subset", f"The dataset has more than {defaults['subset_threshold']:,} cells, so it opens on a "
                        f"{defaults['subset_size']:,}-cell subset unless the set says `subset: null` or its own.", path=pointer("view", "subset")))
    elif subset is None:
        effective = facts.n_obs
    elif isinstance(subset, dict):
        n = filter_intent.stored_subset(subset)["n"]
        effective = facts.n_obs if n is None else min(facts.n_obs, n)
    conditions = isinstance(subset, dict) and subset.get("where") and not page_would_not_apply      # what they leave is not counted here
    at_most = f" Up to {effective:,} cells open: the conditions of the subset may leave fewer." if conditions else ""
    large = {t for t, e in schema["panelTypes"].items() if e.get("largeMode")}      # the types that draw in large-plot mode
    n_cell_plots = sum(1 for _, t, _, _ in panels if t in large)
    if n_cell_plots and effective > defaults["large_plot_points"]:
        add(finding("warning", "large_plot_mode", f"Cell Plots draw above {defaults['large_plot_points']:,} cells in large-plot mode: "
                    "no table filter and no extra hover columns." + at_most, path=pointer("view", "subset"), value=effective))
    if effective > defaults["subset_threshold"] and effective > defaults["large_plot_points"]:
        add(finding("warning", "asks_first", "A link that opens this many cells asks before loading them (\"Load all?\")." + at_most,
                    path=pointer("view", "subset"), value=effective, hint="Choose a subset of at most the large-plot line to open without a question."))


_SITE: Optional[Dict[str, int]] = None


def site_defaults() -> Dict[str, int]:
    """The built-in lines (a site may move them): the subset threshold, size and seed, and the large-plot points."""
    global _SITE
    if _SITE is None:
        out = {"subset_threshold": 200_000, "subset_size": 100_000, "subset_seed": 0, "large_plot_points": 1_000_000}
        try:
            import yaml
            from annzarro.utils import paths
            with open(paths.DEFAULTS_DIR / "base.yaml", encoding="utf-8") as fh:
                defaults = ((yaml.safe_load(fh) or {}).get("ui") or {}).get("defaults") or {}
            for key in out:
                if isinstance(defaults.get(key), int):
                    out[key] = defaults[key]
        except Exception:                                    # no yaml or no file: the numbers above are the same
            pass
        _SITE = out
    return _SITE


# ------------------------------------------------------------------------------------------------ the entry points

FREE_TEXT_CODE = "free_text_withheld"


def _keeping_note(redact_all: Callable[[Any], Any]) -> Callable[[Any], Any]:
    """``redact_all`` applied to everything but the findings coded :data:`FREE_TEXT_CODE` (the sentence that says what was withheld stays whole)."""
    def run(obj: Any) -> Any:
        found = obj.get("findings") if isinstance(obj, dict) else None
        if not isinstance(found, list):
            return redact_all(obj)
        kept = {i: f for i, f in enumerate(found) if isinstance(f, dict) and f.get("code") == FREE_TEXT_CODE}
        out = redact_all({**obj, "findings": [f for i, f in enumerate(found) if i not in kept]})
        rest = out.get("findings") if isinstance(out, dict) else None
        if isinstance(rest, list):                          # the answer's own key stays (redact.is_protected), but nothing here may depend on it
            for i in sorted(kept):
                rest.insert(i, kept[i])
        return out
    return run


def _keeping_set(redact_all: Callable[[Any], Any]) -> Callable[[Any], Any]:
    """``redact_all`` applied to everything but the answer's top-level ``set`` (the set's name and source): a set's name is the user's handle,
    which the agent needs to call the set and which the listing shows whole, so the check shows it whole too. A cell name inside the stored
    document's own values is still redacted wherever else it stands."""
    def run(obj: Any) -> Any:
        if not isinstance(obj, dict) or "set" not in obj:
            return redact_all(obj)
        kept = obj["set"]
        out = redact_all({k: v for k, v in obj.items() if k != "set"})
        if not isinstance(out, dict):
            return out
        return {**out, "set": kept} if "set" in obj else out
    return run


def _set_redaction(result: "CheckResult", document: Any, facts: Optional[DatasetFacts]) -> None:
    """Without Values a cell's name is a data value and is kept out of what the check says (plotspec/redact.py), for a set the dataset STORES (a
    document the caller passes is text the caller wrote: nothing is read for it and nothing is redacted, ``check_document``). The names are read
    through ``DatasetFacts.names("cells")`` and used only to look up the strings of the stored document (``redact.stored_table``): nothing derived
    from them is said. When they cannot be read (the axis is over :data:`NAMES_CAP`, the store does not list them, no dataset), every free text of
    the set is withheld instead, and one note says so; the gene names the store lists are dataset structure, not free text (Q15). The reads leave
    ``skipped_names`` as they found it: the note below says what ``names_not_checked`` would."""
    from annzarro.agent.plotspec.redact import free_text, is_protected, redactor, stored_table, structure_names, typed_to_find
    result.structure = structure_names(facts) if facts is not None else set()
    configs, at, _ = _panel_configs(document) if isinstance(document, dict) else ({}, (), False)
    for panel in configs:
        if any(t and not is_protected(t) for t in typed_to_find({"panelConfigs": {panel: configs[panel]}}, structure=result.structure)):
            result.add(finding("note", "typed_text_withheld", "This table has a filter or a search, or a setting this version does not know, and the text typed there is "
                               "withheld (Values are off): it may show fewer rows than the dataset has.", panel=str(panel), path=pointer(*at, panel)))
    document = describe.cut_paths(document)              # the names are looked for in what is left once the paths are gone, as the redaction does
    skipped = set(facts.skipped_names) if facts is not None else set()
    names = facts.names("cells") if facts is not None else None
    genes = facts.names("genes") if facts is not None and names is None else None
    if facts is not None:
        facts.skipped_names.clear()
        facts.skipped_names.update(skipped)
    if names is not None:
        obs = (facts.structure.get("obs") or {}) if isinstance(facts.structure, dict) else {}
        index = obs.get("index") if isinstance(obs, dict) else None
        own = (index, describe.label(index), describe.label(index, 10 ** 6)) if isinstance(index, str) and index else ()       # the index's own name as stored and as shown
        typed = {t for t in typed_to_find(document, ("_index",) + own, result.structure) if t and not is_protected(t)}
        made = redactor(stored_table(document, names, structure=result.structure), protect=is_protected, exact=typed)
        result.redaction, result.shown = _keeping_set(made), made                   # built once: every as_dict and the plot specification reuse it
        return
    made = redactor(free_text(document, facts, extra_allowed=genes or ()), protect=is_protected)
    result.redaction, result.shown = _keeping_set(_keeping_note(made)), made
    why = facts.why_not("cells") if facts is not None else names_gateway.Cause.NO_DATASET.value
    result.add(finding("note", FREE_TEXT_CODE, "This answer does not repeat any text the set holds (titles, names, labels, keys it does not know): the "
                       "free text is written as <free text N>. The check cannot tell a cell name from other text, because the cell names of this dataset "
                       f"were not read: {why}."))


def _panel_configs(doc: Dict[str, Any]) -> Tuple[Dict[str, Any], Tuple[Any, ...], bool]:
    """The configurations, where they are, and whether this is the pre-0.4 form."""
    view = doc.get("view")
    if isinstance(view, dict) and isinstance(view.get("layout"), dict):
        configs = view["layout"].get("panelConfigs")
        return (configs if isinstance(configs, dict) else {}), ("view", "layout", "panelConfigs"), False
    legacy = doc.get("panelConfigs")
    return (legacy if isinstance(legacy, dict) else {}), ("panelConfigs",), True


def stored_redaction(checked: "CheckResult") -> Callable[[Any], Any]:
    """The redaction of one value (``CheckResult.shown``) of a stored set that was ``checked``, also where Values were on and the check made none:
    for the withheld form that is stored beside a drawing or a proposal. ``checked`` says nothing more for it (no note is added)."""
    if checked.shown is None:
        held = CheckResult(document=checked.document, stored=True)
        _set_redaction(held, checked.document, checked.facts)
        return held.shown
    return checked.shown


def check_document(document: Dict[str, Any], facts: Optional[DatasetFacts] = None, *, name: str = "", source: str = "",
                   values: bool = True, site: Optional[Dict[str, Any]] = None, stored: bool = False) -> CheckResult:
    """Tiers 0 and 1 of a document in hand, and tier 2 when ``facts`` (a dataset's metadata) are given. Nothing is read from disk.

    Args:
        document: The panel set document.
        facts: The dataset's facts (``DatasetFacts.read(path)``), or None to leave tier 2 out.
        name: The set's name, for the result.
        source: Where the set came from, for the result.
        values: Whether the caller may learn data values (``agent.values`` and the grant's scope). Off, a focused cell is not looked up.
        site: The lines the page reads (:func:`annzarro.agent.plotspec.answer.site_lines`); None: the built-in ones.
        stored: True when the dataset stored this document (the caller did not write it). Without Values only such a document is redacted
            (a cell's name, or free text when the names cannot be read); a document the caller wrote is returned as written, and no name is read.
    """
    result = CheckResult(set_name=name, source=source, document=document, stored=bool(stored), facts=facts)
    if not values and stored:
        _set_redaction(result, document, facts)
    schema = panel_schema()
    token = _SHOWN.set(result.shown)
    try:
        too_deep = _tier0_and_1(result, schema)
        result.tiers = [0, 1]
        if facts is not None and not too_deep:       # past ``setDepth`` the set is not walked again (tier 2's walks recurse over any/all groups)
            view = document.get("view") if isinstance(document.get("view"), dict) else {}
            _tier2(schema, facts, view, result.walkers, result.add, values, site, bool(stored))
            result.tiers.append(2)
            result.dataset = {"cells": facts.n_obs, "genes": facts.n_vars}
            for entity in sorted(facts.skipped_names):
                result.add(finding("note", "names_not_checked", f"Names in the set are not looked up, because the {'cell' if entity == 'cells' else 'gene'} names "
                                   f"of this dataset were not read: {facts.why_not(entity)}."))
        result.close()
    finally:
        _SHOWN.reset(token)
    return result


def check_panel_set(dataset: str, panel_set: Any, *, strict: bool = False, facts: Optional[DatasetFacts] = None,
                    render: Optional[str] = None, window: Any = None, yes: bool = False, values: bool = True,
                    site: Optional[Dict[str, Any]] = None, stored: bool = False, **render_options: Any) -> CheckResult:
    """Check a panel set: document, configuration and dataset (tiers 0 to 2); nothing is drawn unless ``render`` is given.

    Args:
        dataset: The dataset (a zarr store or .h5ad file); stored sets are read from it.
        panel_set: Any source ``annzarro export`` takes: a name in the dataset, a file, an ``https://`` address, a share
            link, a figure's recipe; or the document itself as a dict.
        strict: Unused here (``CheckResult.exit_code(strict)`` counts warnings); kept so callers pass one flag around.
        facts: The dataset's facts, when the caller has them (tests); read from ``dataset`` otherwise.
        render: A directory: tier 3, :func:`annzarro.agent.render.render_check`, runs after tiers 0 to 2 and writes ``layout.png``
            and one image per open tile there. It does not run (and no browser starts) when tiers 0 to 2 found an error.
        window: ``"WIDTHxHEIGHT"`` of the render (default 1440x900); only with ``render``.
        yes: Answer yes to "Load all N cells?" in the render; nothing else is ever answered for the user.
        values: False when the caller (an agent without Values (exact coordinates and the numbers of plots)) may not learn data values: a focused cell is then not looked up.
        site: The lines the page reads, for the subset and large-plot notes (None: the built-in ones).
        stored: True when ``panel_set`` is a dict the caller loaded from the dataset's own stored sets (not text the caller wrote), so it
            is redacted without Values like a set named in the dataset.
        render_options: ``timeout``, ``browser``, ``gpu``, ``sandbox``, ``config``, ``verbose``, ``log`` as in ``render_check``.

    Returns:
        A :class:`CheckResult`; ``as_dict()`` is the JSON ``--json`` prints, ``exit_code()`` the command's status (1 also for a tile
        that did not end ``ready``).

    Raises:
        InputError: The set cannot be found or read, the dataset cannot be read, or ``window`` or ``yes`` is given without ``render``
            (exit status 2).
        NoBrowserError: ``render`` is given and no browser was found (exit status 3).
        ExportTimeout: The render passed its deadline (exit status 4).
    """
    from annzarro.headless.errors import InputError
    from annzarro.headless.sources import resolve_panel_set
    del strict
    if render is None and (window is not None or yes or render_options):
        raise InputError("--window, --yes and the render options need --render DIR.")
    if render is not None and window is not None:
        from annzarro.agent.render import parse_window
        parse_window(window)                       # a bad window is exit status 2 before anything is read
    resolved = resolve_panel_set(panel_set, dataset)
    try:
        panel_schema()
    except SchemaError as e:
        raise InputError(str(e)) from e
    if facts is None:
        from annzarro.core import dataset_info
        try:
            facts = DatasetFacts.read(dataset)
        except (dataset_info.InfoError, OSError, ValueError) as e:
            # InfoError and UserFacingError carry our own words; anything else is a library's text, for the log only
            ours = isinstance(e, (dataset_info.InfoError, UserFacingError))
            if not ours:
                logger.error("The dataset cannot be read: %s", e)
            raise InputError(f"The dataset cannot be read: {e}" if ours else "The dataset cannot be read.") from e
    # ``dataset`` is a set the dataset stores (None, ``dataset:<name>`` or a bare name that finds one): its text is not the caller's
    result = check_document(resolved.document, facts, name=resolved.name, source=resolved.label, values=values, site=site,
                            stored=stored or resolved.kind == "dataset")
    for note in resolved.notes:
        result.findings.append(finding("note", "source_note", "The set was found with a note.", value=note, has_value=True))
    if render is not None and not result.count("error"):
        from annzarro.agent.render import DEFAULT_WINDOW, join_render, render_check
        join_render(result, render_check(dataset, result.document, render, window=window or DEFAULT_WINDOW, yes=yes, **render_options))
        result.close()
    return result


def _tier0_and_1(result: CheckResult, schema: Dict[str, Any]) -> bool:
    """Tiers 0 and 1. True when the set nests deeper than ``setDepth`` (the one bound of every walk over the set: the walkers of tier 2 recurse
    over any/all groups, and a set past the bound is not walked at all, so no walk is deeper than the bound). The error is ``document_too_deep``,
    or ``not_json`` when it is too deep for the encoder to write."""
    add, doc = result.add, result.document
    limits = schema["document"]["limits"]
    try:
        size = len(json.dumps(doc, ensure_ascii=False))
    except (TypeError, ValueError, RecursionError):
        add(finding("error", "not_json", "The set cannot be written as JSON."))
        return _depth(doc) > limits["setDepth"]       # a set too deep to be written (the encoder's own recursion) is one error, ``not_json``, and is not walked
    if size > limits["setBytes"]:
        add(finding("error", "document_too_large", f"The set is larger than {limits['setBytes'] // 1024} KiB, the most a dataset keeps.", value=size))
    if _depth(doc) > limits["setDepth"]:
        add(finding("error", "document_too_deep", f"The set nests deeper than {limits['setDepth']} levels, the most a dataset keeps."))
        return True                                  # nothing below is meaningful past the limit the app itself refuses, and the walkers recurse
    view = doc.get("view")
    configs, config_base, legacy = _panel_configs(doc)
    if not isinstance(view, dict):
        if isinstance(doc.get("panelConfigs"), dict):
            add(finding("note", "legacy_panel_configs", "This set has no `view`: it is in the pre-0.4 form with a top-level `panelConfigs`; "
                        "the panels open closed, with no layout. Write `view.layout` (see the schema).", path=pointer("panelConfigs")))
        else:
            add(finding("error", "no_view", "A panel set needs a `view` object (or the pre-0.4 `panelConfigs`).", path=pointer("view")))
            return
    elif isinstance(doc.get("panelConfigs"), dict):
        add(finding("note", "legacy_panel_configs_ignored", "The top-level `panelConfigs` is the pre-0.4 form; `view.layout.panelConfigs` is read.",
                    path=pointer("panelConfigs")))
    if isinstance(doc.get("description"), str) and len(doc["description"]) > schema["document"]["limits"]["descriptionChars"]:
        add(finding("error", "description_too_long", f"The description is at most {limits['descriptionChars']} characters.", path=pointer("description")))
    if isinstance(view, dict):
        _document_keys(result, schema, doc, view)
        version = view.get("v")
        if version is None:
            add(finding("note", "no_version", "The view has no `v`; the page stamps it.", path=pointer("view", "v")))
        elif not isinstance(version, int) or isinstance(version, bool) or version < 1:
            add(finding("error", "bad_version", "`v` is a whole number from 1.", path=pointer("view", "v"), value=version))
        elif version > schema["document"]["view"]["keys"]["v"]["max"]:
            add(finding("error", "newer_version", "The view is in a newer format than this AnnZarro reads.", path=pointer("view", "v"), value=version))
    # the hierarchy
    layout = view.get("layout") if isinstance(view, dict) else None
    tiles: List[Tuple[str, str]] = []
    if isinstance(layout, dict):
        hierarchy = layout.get("hierarchy")
        if hierarchy is None:
            add(finding("error", "no_hierarchy", "A layout needs a `hierarchy`.", path=pointer("view", "layout", "hierarchy")))
        else:
            _tiles(hierarchy, ("view", "layout", "hierarchy"), add, tiles, nodes=_layout_nodes(schema))
            if isinstance(hierarchy, list) and not layout_form.is_normal_form(hierarchy):
                add(finding("warning", "hierarchy_not_normal", "The layout is not in normal form (a split inside a split of its own direction, or a stacked "
                            "split as a row); the page rearranges it on opening. `--write` writes the normal form.",
                            path=pointer("view", "layout", "hierarchy")))
    elif isinstance(view, dict) and isinstance(view.get("panels"), list):
        add(finding("note", "legacy_panels", "`view.panels` is the flat shorthand; use `view.layout` for splits and sizes.", path=pointer("view", "panels")))
    seen: Set[str] = set()
    for tid, where in tiles:
        if tid in seen:
            add(finding("error", "duplicate_tile", "A panel id appears in two tiles.", panel=tid, path=where))
        seen.add(tid)
    if len(tiles) > limits["openPanelsWarn"]:
        add(finding("warning", "many_panels", f"More than {limits['openPanelsWarn']} open panels; the page gets slow and each is small.", value=len(tiles)))
    # each tile, then each configuration (closed panels have a configuration and no tile)
    walkers: List[Tuple[str, str, Dict[str, Any], _Walker]] = []
    order = [t for t, _ in tiles] + [k for k in configs if k not in seen]
    types = schema["panelTypes"]
    id_pattern, id_max = panel_id_rule(schema)
    for pid in order:
        ptype = panel_type_of(pid)
        base = config_base + (pid,)
        cfg = configs.get(pid)
        open_tile = pid in seen
        if not isinstance(pid, str) or len(pid) > id_max or not id_pattern.fullmatch(pid):
            add(finding("error", "bad_panel_id", f"A panel id is at most {id_max} characters: letters a-z and A-Z, digits and `. : _ -` only.", panel=pid, path=pointer(*base), value=pid, has_value=True,
                        hint="A tile id is `<panel type>-<unique>`, for example `cell-plot-a`."))
            continue
        if ptype not in types:
            reserved = ptype in schema["reservedTypes"]
            add(finding("error", "unknown_panel_type", ("This panel type is reserved and not available." if reserved else "The id's prefix is not a panel type."),
                        panel=pid, path=pointer(*base), allowed=list(types), hint="A tile id is `<panel type>-<unique>`, for example `cell-plot-a`.",
                        value=ptype, has_value=True))
            continue
        if cfg is None:
            if open_tile:
                add(finding("warning", "tile_without_config", f"This {types[ptype]['label']} has no configuration and opens with its defaults.",
                            panel=pid, path=pointer(*base)))
            continue
        if not isinstance(cfg, dict):
            add(finding("error", "config_not_object", "A panel's configuration is an object.", panel=pid, path=pointer(*base)))
            continue
        if isinstance(cfg.get("id"), str) and cfg["id"] != pid:
            add(finding("warning", "id_mismatch", "The `id` inside a configuration is the id of its key.", panel=pid, path=pointer(*base, "id"),
                        value=cfg["id"]))
        w = _Walker(schema, ptype, pid, base, add)
        w.config(cfg)
        walkers.append((pid, ptype, cfg, w))
    _references(result, walkers, seen, schema)
    result.walkers = walkers


#: What a choice of cells is called where nothing reads it, besides `view.subset` itself.
_CELLS_KEYS = ("subset", "filter", "where")


def refusing(findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The findings that end an agent's drawing or proposal: every error, and a subset that cannot be read. The page would open such a set
    with other cells than the agent then speaks of."""
    return [{**f, "level": "error"} for f in findings if f["level"] == "error" or f["code"] == "bad_subset"]


def _document_keys(result: CheckResult, schema: Dict[str, Any], doc: Dict[str, Any], view: Dict[str, Any]) -> None:
    """Unknown keys of the envelope and the view (the panels' keys are the walker's)."""
    for scope, obj, spec, where in (("set", doc, schema["document"]["envelope"], ()), ("view", view, schema["document"]["view"], ("view",))):
        keys = spec["keys"]
        for key, value in obj.items():
            if key in keys or key in _CELLS_KEYS:
                continue
            near = _nearest(key, keys)
            result.add(finding("warning", "unknown_key", f"The {scope} has no such key; it is ignored.", path=pointer(*where, key),
                               hint=(f'Did you mean "{near}"?' if near else "See the document format in the schema."), value=key, has_value=True))
    # a choice of cells where nothing reads it: the set opens with other cells than its maker thinks
    for where, obj in (((), doc), (("view",), view), (("view", "layout"), view.get("layout")), (("view", "constants"), view.get("constants"))):
        for key in _CELLS_KEYS:
            if isinstance(obj, dict) and key in obj and (where, key) != (("view",), "subset"):
                result.add(finding("warning", "key_ignored", "Nothing reads this here: `view.subset` alone says which cells are shown.", path=pointer(*where, key),
                                   hint='Move the conditions to `view.subset`, as `{"n": null, "where": [...]}`, or delete the key.'))
    for key in ("description", "name"):
        if key in doc and not isinstance(doc[key], str):
            result.add(finding("error", "wrong_type", "This key holds text.", path=pointer(key), value=doc[key]))
    subset = view.get("subset")
    if subset is not None and subset != "all" and "subset" in view and not isinstance(subset, dict):
        result.add(finding("warning", "bad_subset", "A subset is an object, or null or \"all\" for every cell; the page drops anything else.", path=pointer("view", "subset"), value=subset))
    elif isinstance(subset, dict):
        refused = filter_intent.subset_refused(subset)
        if refused:
            result.add(finding("warning", "bad_subset", f"The page does not apply this subset and shows the default: {refused}.", path=pointer("view", "subset")))
        sub = schema["document"]["view"]["keys"]["subset"]["keys"]
        for at in filter_intent.unread_parts(subset, sub):
            near = _nearest(at[0], sub) if len(at) == 1 and at[0] not in sub else None
            result.add(finding("warning", "bad_subset", "The page does not read this part of the subset, so it shows other cells than the subset says.",
                               path=pointer("view", "subset", *at), value=at[-1], has_value=True,
                               hint=(f'Did you mean "{near}"?' if near else "`where` is a list of conditions `{\"col\", \"op\", \"value\" or \"values\"}`.")))


def _references(result: CheckResult, walkers: List[Tuple[str, str, Dict[str, Any], _Walker]], open_ids: Set[str], schema: Dict[str, Any]) -> None:
    ids = {pid: ptype for pid, ptype, _, _ in walkers}
    tables = {name for name, entry in schema["panelTypes"].items() if any(k.get("holds") == "names" for k in entry["keys"].values())}   # the types that keep rows
    for pid, ptype, _, w in walkers:
        for ref in w.panel_refs:
            target = ref["target"]
            where = w.at(*ref["parts"])
            if target not in ids:       # a source that was not looked up before 0.10.0 (`new`) gets a warning (Q44)
                said = dict(panel=pid, path=where, value=target, has_value=True)
                text = f"This {w.label} points at a panel the set does not hold."
                result.add(finding("warning", "reference_missing", text, **said) if ref.get("new") else finding("error", "reference_missing", text, **said))
                continue
            if ref["types"] and ids[target] not in ref["types"]:
                said = dict(panel=pid, path=where, allowed=ref["types"], value=target, has_value=True, hint="`allowed` lists the panel types it may name.")
                text = "This reference needs a panel of another type."
                result.add(finding("warning", "reference_wrong_type", text, **said) if ref.get("new")
                           else finding("error", "reference_wrong_type", text, **said))
                continue
            if target not in open_ids:
                if not ref.get("reads_closed"):        # a provider that does not read a closed panel: its source is not applied until it is reopened
                    result.add(finding("warning", "reference_closed", "The panel it points at is closed; the page says the filter is not applied until it is reopened.",
                                       panel=pid, path=where, value=target, has_value=True))
                elif ids[target] in tables:            # the page reads every closed panel, but a closed table keeps no rows in a set (closed-table.js)
                    result.add(finding("warning", "reference_closed", "The table it points at is closed: the page builds it in the background when the set opens, "
                                       "and asks first or refuses when it is large.", panel=pid, path=where, value=target, has_value=True,
                                       hint="Give the table a tile to have it read when the set opens."))
    _loops(result, result.document, ids)


def _loops(result: CheckResult, document: Dict[str, Any], ids: Dict[str, str]) -> None:
    """One ``reference_loop`` for each strongly connected part of the plot specification's element graph (design-0100-plot-spec.md
    section 5), not for each loop in it: two loops that share an element give one finding, which names one of them, so an agent may need
    another round to see the next. A chain that passes through one panel twice by different parts is no loop, and one through a
    ``group-stat`` column a table filters on is. The value is the loop's walk in the direction each panel points at the next, projected
    to its panels. A document the first tiers refuse for a malformed value may not be read by the builder: it then adds no loop finding,
    the error already says what is wrong."""
    from annzarro.agent.plotspec.build import build        # lazily: the builder imports this module
    try:
        spec = build(document)
    except Exception:                                   # noqa: BLE001  (the builder assumes a well-formed document; tiers 0 and 1 explain the rest)
        return
    reported: Set[str] = set()
    for walk in (_walk(cycle, spec["graph"]) for cycle in spec["cycles"]):
        panels = [element.split("#")[0] for element in walk]
        panels.append(panels[0])
        seq = [p for i, p in enumerate(panels) if i == 0 or p != panels[i - 1]]
        if len(seq) == 1:
            seq.append(seq[0])
        value = " -> ".join(seq)
        if value not in reported and seq[0] in ids:
            reported.add(value)
            result.add(finding("error", "reference_loop", "Panels point at each other in a circle.", panel=seq[0], path="", value=value, has_value=True))


def _walk(cycle: List[str], graph: List[List[str]]) -> List[str]:
    """The elements of one cycle in the order each points at the next (an edge of the graph runs from the element computed first to the one
    that reads it, so the walk follows it backwards), from the element of the panel whose id sorts first (the shortest way round)."""
    inside = set(cycle)
    after: Dict[str, List[str]] = {}
    for a, b, _ in graph:
        if a in inside and b in inside:
            after.setdefault(b, []).append(a)
    start = min(cycle, key=lambda e: (e.split("#")[0], cycle.index(e)))
    came: Dict[str, Optional[str]] = {start: None}
    todo = [start]
    while todo:
        node = todo.pop(0)
        for nxt in after.get(node, ()):
            if nxt == start:
                walk = [node]
                while came[walk[-1]] is not None:
                    walk.append(came[walk[-1]])
                return walk[::-1]
            if nxt not in came:
                came[nxt] = node
                todo.append(nxt)
    return list(cycle)


# ------------------------------------------------------------------------------------------------ --write

def normal_form(document: Dict[str, Any]) -> Dict[str, Any]:
    """The document as the app would save it: the cleaning ``Save in dataset`` applies, the hierarchy in normal form, the view
    version it needs, and Plot Options at their default left out (a value at its default is written as absent)."""
    from annzarro.core import dataset_panel_sets
    out = dataset_panel_sets.clean_set(copy.deepcopy(document))
    if isinstance(out.get("view"), dict):
        out.pop("panelConfigs", None)           # the pre-0.4 form: the view's own is read
    view = out.get("view")
    if isinstance(view, dict):
        layout = view.get("layout")
        if isinstance(layout, dict) and isinstance(layout.get("hierarchy"), list):
            layout["hierarchy"] = layout_form.saved_layout(layout["hierarchy"])
            view["v"] = layout_form.view_version(layout["hierarchy"])
            schema = panel_schema()
            for pid, cfg in list((layout.get("panelConfigs") or {}).items()):
                ptype = panel_type_of(pid)
                if isinstance(cfg, dict) and ptype in schema["panelTypes"]:
                    _drop_default_look(schema["panelTypes"][ptype], cfg)
    return out


def _drop_default_look(entry: Dict[str, Any], cfg: Dict[str, Any]) -> None:
    """Remove the Plot Options whose value is the option's default (the app writes them as absent), and the objects that empties."""
    options = (entry.get("look") or {}).get("options", [])
    for opt in options:
        if opt.get("defaultDependsOn") or opt["kind"] == "object" or "default" not in opt:
            continue
        parts = opt["key"].split(".")
        holder: Any = cfg
        for p in parts[:-1]:
            holder = holder.get(p) if isinstance(holder, dict) else None
        if isinstance(holder, dict) and parts[-1] in holder and holder[parts[-1]] == opt["default"] \
                and type(holder[parts[-1]]) is type(opt["default"]):
            del holder[parts[-1]]
    for top in {o["key"].split(".")[0] for o in options if "." in o["key"]}:
        if isinstance(cfg.get(top), dict) and not cfg[top]:
            del cfg[top]


# ------------------------------------------------------------------------------------------------ text

def format_text(result: CheckResult, strict: bool = False) -> str:
    """The findings as lines for a terminal: level, code, where, the message, the hint; the data in quotes."""
    lines: List[str] = []
    order = {"error": 0, "warning": 1, "note": 2}
    for f in sorted(result.findings, key=lambda f: order[f["level"]]):
        where = f["path"] or (f["panel"] or "")
        line = f"{f['level']:<7} {f['code']}"
        if where:
            line += f" at {where}"
        line += f": {f['message']}"
        if "value" in f:
            line += f" value={json.dumps(f['value'], ensure_ascii=False)}"
        if f.get("allowed") is not None:
            line += f" allowed={json.dumps(f['allowed'], ensure_ascii=False)}"
        if f.get("hint"):
            line += f" ({f['hint']})"
        lines.append(line)
    counts = {lv: result.count(lv) for lv in LEVELS}
    verdict = "ok" if result.exit_code(strict) == EXIT_OK else "not ok"
    lines.append(f"{counts['error']} errors, {counts['warning']} warnings, {counts['note']} notes: {verdict}"
                 + (" (strict: warnings count)" if strict else ""))
    return "\n".join(lines) + "\n"
