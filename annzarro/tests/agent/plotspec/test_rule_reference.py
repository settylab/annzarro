"""Check 5 of one-source section 9, ``rule-reference``: the rules of the page and the reference functions name each other.

Every rule of ``static/js/panels/schema/rules.js`` (read through ``annzarro.agent.facts``) has a ``@rule`` function of the same version
whose name is the rule's ``reference``, or says ``pseudocode`` and has none; and every ``@rule`` marker names a rule. ``problems`` is the
check; the live test runs it on the registry and on the package, and the others run it on a copy that one mutation has broken, so each
branch of the check is shown to fire.
"""
import ast
import importlib
import pkgutil
from pathlib import Path

import pytest

from annzarro.agent import facts
from annzarro.agent.plotspec import reference as package


def load_references():
    """``REFERENCES`` after every module of the package is imported: ``{rule id: (version, function)}``."""
    for module in pkgutil.iter_modules(package.__path__):
        importlib.import_module(f"{package.__name__}.{module.name}")
    return package.REFERENCES


def module_of(function):
    return function.__module__.rsplit(".", 1)[-1] + ".py"


def problems(rules, references):
    """The disagreements between the registry's rules and the markers, each a sentence that says what to do.

    Args:
        rules: ``facts.rules()``: ``{rule id: entry}``, an entry with ``version`` and ``reference`` or ``pseudocode``.
        references: ``{rule id: (version, function)}``.
    """
    found = []
    for rule_id, entry in rules.items():
        if "version" not in entry:
            found.append(f"{rule_id} has no version in rules.js: give it one with rule(<version>, {{…}})")
            continue
        marked = references.get(rule_id)
        name, why = entry.get("reference"), entry.get("pseudocode")
        if bool(name) == bool(why):
            found.append(f"{rule_id} names its reference function or says why it has none, not both and not neither: fix its entry in rules.js")
        elif why:
            if marked:
                found.append(f"{rule_id} says pseudocode in rules.js and {module_of(marked[1])} marks `{marked[1].__name__}` for it: remove the marker, or the pseudocode")
        elif marked is None:
            found.append(f"{rule_id} names the reference function `{name}` in rules.js and no function is marked @rule(\"{rule_id}\", {entry['version']}): write it in annzarro/agent/plotspec/reference/")
        else:
            version, function = marked
            if version != entry["version"]:
                found.append(f"{rule_id} is version {entry['version']} in rules.js and {version} in {module_of(function)}: update the function, then its number")
            if function.__name__ != name:
                found.append(f"{rule_id} names `{name}` in rules.js and {module_of(function)} marks `{function.__name__}` for it: rename one of them")
    for rule_id, (version, function) in references.items():
        if rule_id not in rules:
            found.append(f"{module_of(function)} marks `{function.__name__}` as the reference of {rule_id}, which rules.js does not have: mark a rule of the registry, or remove the marker")
    return found


def real():
    return facts.rules(), dict(load_references())


def test_every_rule_has_its_reference_function_or_says_pseudocode_and_every_marker_names_a_rule():
    rules, references = real()
    assert problems(rules, references) == []


def test_the_registry_and_the_package_are_not_empty_and_the_check_reads_both():
    """A check that read nothing would pass: there are rules, there are markers, and a rule with a reference has its marker."""
    rules, references = real()
    assert len(rules) > 50 and len(references) > 50
    with_reference = [i for i, e in rules.items() if e.get("reference")]
    assert with_reference and all(i in references for i in with_reference)


def test_a_rule_that_is_pseudocode_has_a_reason_and_no_function():
    rules, references = real()
    pseudo = [i for i, e in rules.items() if e.get("pseudocode")]
    assert {"point.auto_size", "point.auto_opacity", "venn.fit", "cellgene.cluster", "count.none"} <= set(pseudo)
    assert not [i for i in pseudo if i in references]


# --- one mutation of each branch of the check, which must make it fire ---------------------------------------------

def mutated(mutation):
    """The problems one mutation adds to those the live registry and package already have (none, once every function is written)."""
    rules, references = real()
    before = problems(rules, references)
    rules = {k: dict(v) for k, v in rules.items()}
    if mutation == "version bumped in the registry":
        rules["bin.equal_width"]["version"] += 1
    elif mutation == "marker version bumped":
        references["bin.equal_width"] = (references["bin.equal_width"][0] + 1, references["bin.equal_width"][1])
    elif mutation == "function missing":
        del references["bin.log"]
    elif mutation == "function of another name":
        references["bin.log"] = (references["bin.log"][0], references["subset.rank"][1])
    elif mutation == "marker names no rule":
        references["bin.quantile_log"] = references["bin.log"]
    elif mutation == "pseudocode with a function":
        rules["bin.log"]["pseudocode"] = "a reason"
        del rules["bin.log"]["reference"]
    elif mutation == "neither reference nor pseudocode":
        del rules["bin.log"]["reference"]
    elif mutation == "rule without a version":
        del rules["bin.log"]["version"]
    elif mutation == "both reference and pseudocode":
        rules["point.auto_size"]["reference"] = "auto_size"
    return [p for p in problems(rules, references) if p not in before]


EXPECTED = {
    "version bumped in the registry": "bin.equal_width is version 2 in rules.js and 1 in bins.py: update the function, then its number",
    "marker version bumped": "bin.equal_width is version 1 in rules.js and 2 in bins.py: update the function, then its number",
    "function missing": "bin.log names the reference function `bin_edges` in rules.js and no function is marked @rule(\"bin.log\", 1)",
    "function of another name": "bin.log names `bin_edges` in rules.js and bins.py marks `subset_rows` for it",
    "marker names no rule": "bins.py marks `bin_edges` as the reference of bin.quantile_log, which rules.js does not have",
    "pseudocode with a function": "bin.log says pseudocode in rules.js and bins.py marks `bin_edges` for it",
    "neither reference nor pseudocode": "bin.log names its reference function or says why it has none, not both and not neither",
    "rule without a version": "bin.log has no version in rules.js",
    "both reference and pseudocode": "point.auto_size names its reference function or says why it has none, not both and not neither",
}


@pytest.mark.parametrize("mutation", list(EXPECTED))
def test_a_broken_registry_or_package_is_named_by_the_check(mutation):
    found = mutated(mutation)
    assert len(found) == 1, found
    assert found[0].startswith(EXPECTED[mutation]), found[0]


def test_the_check_reports_the_registry_as_it_is_when_nothing_is_broken():
    """The negative control of the mutations: the copy the harness makes is clean until a mutation touches it."""
    assert mutated("none") == []


def test_every_module_of_the_package_imports_numpy_and_the_standard_library_only():
    """Package-wide purity (the exported script carries a module whole): a new module is guarded here without its own test."""
    allowed = {"numpy", "math", "typing", "__future__", "decimal", "collections", "itertools", "functools", "hashlib", "struct", "re", "zlib", "unicodedata", "fractions", "bisect", "operator", "numbers"}
    modules = [m.name for m in pkgutil.iter_modules(package.__path__)]
    assert modules
    for name in modules:
        tree = ast.parse((Path(package.__path__[0]) / f"{name}.py").read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(a.name.split(".")[0] in allowed for a in node.names), f"{name}.py: {ast.dump(node)}"
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    assert node.module is None and [a.name for a in node.names] == ["rule"], f"{name}.py may import only `from . import rule`: {ast.dump(node)}"
                else:
                    assert node.module.split(".")[0] in allowed, f"{name}.py: {ast.dump(node)}"
