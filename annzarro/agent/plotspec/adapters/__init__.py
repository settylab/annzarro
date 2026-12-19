"""The join of the export with the reference package (M3B-PLAN lane 12).

A module of this package is one family of adapters: plain Python with ``NEEDS`` and ``ADAPTERS`` (see ``annzarro.agent.plotspec.export``),
copied whole into the exported script, so it imports numpy and the standard library only, imports no other module of the package and never
names the product. This file is not copied: it reads the reference package and the adapter modules as text and gives them to the export.
"""
import importlib
import inspect
import pkgutil
from pathlib import Path

from annzarro.agent.plotspec import export, reference


#: Rules with a marked reference function that the builder never makes a step of, so no node of a specification names them and the script has
#: nothing to run them on. Only the count table has a server evaluator that makes its numbers (``_grids_context.count_table``); nothing in the numbers
#: path makes the colour levels, the pie's slices or the swarm's sample (their functions are oracles held to the page by their tests).
#: They get no adapter and are not copied into a script; a test holds that no case of the corpus builds a step of one, and another that no key of
#: the schema and no family reaches one.
NO_STEP = {
    "colour.categorical@1": "the colour levels of a categorical column are made by the server's evaluator; no node holds a step of this rule",
    "count.table@1": "the table of the page's count plot is made by the server's evaluator over its grid; no node holds a step of this rule",
    "pie.slices@1": "the pie's slices are made by the server's evaluator over its grid; no node holds a step of this rule",
    "swarm.sample@1": "the swarm's sample is made by the server's evaluator; the builder makes no step of this rule",
}


def reference_modules():
    """``{function name: (module source text, rule ids)}`` for every marked reference function that a step can name, rule ids as a step names them
    (``bin.log@1``); the rules of ``NO_STEP`` are left out."""
    for info in pkgutil.iter_modules(reference.__path__):
        importlib.import_module(f"{reference.__name__}.{info.name}")
    modules = {}
    for rule_id, (version, function) in sorted(reference.REFERENCES.items()):
        if f"{rule_id}@{version}" in NO_STEP:
            continue
        text = Path(inspect.getsourcefile(function)).read_text(encoding="utf-8")
        modules.setdefault(function.__name__, (text, []))[1].append(f"{rule_id}@{version}")
    return modules


def adapter_modules():
    """``{module name: source text}`` of the adapter modules of this package."""
    return {path.stem: path.read_text(encoding="utf-8") for path in sorted(Path(__file__).parent.glob("*.py")) if path.stem != "__init__"}


#: The rules whose input no node of a built specification supplies: the statistics need the per-group moments, which the page and the server
#: compute and no node holds, and the colour bar of a Cell-Gene panel needs a matrix of them. Their nodes are pseudocode (a prefix ends at ``@``).
UNFED = ("stat.", "scale.", "row.", "count.stat@", "count.fraction_of_total@", "count.zscore@", "cellgene.range@")


def _large_plot_panels(spec):
    """The panels of the specification of a type that the page draws in large-plot mode (a Cell Plot)."""
    from annzarro.agent.check import panel_type_of
    from annzarro.agent.schema import panel_schema
    types = {t for t, entry in panel_schema()["panelTypes"].items() if entry.get("largeMode")}
    return {n["panel"] for n in spec["nodes"].values() if isinstance(n.get("panel"), str) and panel_type_of(n["panel"]) in types}


def full_script(spec, numbers=None, classes=None, limit=None, site=None):
    """The export of ``spec`` with every reference function and adapter this version has.

    ``site`` is the one ``build`` took (``{"subset_threshold", "subset_size", "large_plot_points"}``): its ``large_plot_points`` is the line the page
    draws a Cell Plot in large-plot mode above; None, or no such number in it, reads the built-in line. ``site["limits"]`` is a dict of the limits a site set
    (``grid_2d_bins``, ``grid_2d_split``, ``grid_1d_bins``, ``grid_1d_split``, ``grid_categorical_levels``, ``groups``; whole numbers above 0): the
    axis and grouping limits of the script; a limit it does not name is the default. The grid's cell cap is not read."""
    from annzarro.agent.check import site_defaults
    rules = {step["rule"] for node in spec["nodes"].values() for step in node.get("steps") or [] if isinstance(step.get("rule"), str)}
    unfed = {r for r in rules if r.startswith(UNFED)}
    line = (site or {}).get("large_plot_points")
    if not isinstance(line, int) or isinstance(line, bool):
        line = site_defaults()["large_plot_points"]
    given = (site or {}).get("limits")
    names = ("grid_2d_bins", "grid_2d_split", "grid_1d_bins", "grid_1d_split", "grid_categorical_levels", "groups")
    whole = {k: int(v) if isinstance(v, float) and v.is_integer() else v for k, v in (given if isinstance(given, dict) else {}).items()}      # a whole float is a limit, as the product's check says
    limits = {k: v for k, v in whole.items() if k in names and isinstance(v, int) and not isinstance(v, bool) and v > 0}
    return export.script(spec, reference_modules(), numbers=numbers, classes=classes, adapters=adapter_modules(), limit=limit, unfed=unfed,
                         large=(line, _large_plot_panels(spec)), limits=limits)
