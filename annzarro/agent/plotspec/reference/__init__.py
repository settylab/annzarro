"""Reference functions of the plot specification: for each rule, the function that is its definition in Python.

A module of this package imports numpy and the standard library only, and no other module of the package, so that
each definition can be read and run on its own. A function is marked with the rule it defines, ``@rule("bin.equal_width", 1)``;
one function may carry several markers. The rules themselves live in static/js/panels/schema/rules.js.
"""
REFERENCES = {}


def rule(rule_id, version):
    """Mark a function as the reference of the rule ``rule_id`` at ``version``."""
    def mark(function):
        if rule_id in REFERENCES and REFERENCES[rule_id][1] is not function:
            raise ValueError(f"The rule {rule_id} has two reference functions.")
        REFERENCES[rule_id] = (version, function)
        return function
    return mark
