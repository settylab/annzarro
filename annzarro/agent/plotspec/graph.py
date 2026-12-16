"""The ordering core of the element graph (design-0100-plot-spec.md section 5). STUB: returns a wrong value, to show the tests fail."""


def order(nodes, edges, unresolved=()):
    return {"order": list(nodes), "cycles": [], "status": {n: "ok" for n in nodes}, "blocked_by": {}}
