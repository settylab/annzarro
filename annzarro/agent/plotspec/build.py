"""Stub of the plot specification builder: it reads nothing (the tests of M3b lane 8 fail against it, on their assertions)."""
ALLOWED_SPECIAL_STEPS = ()


def build(document, *, dataset=None, site=None, reads=None, max_nodes=400):
    return {"spec": "annzarro.plot-spec", "nodes": {}, "graph": [], "order": [], "cycles": [], "rules": {}, "findings": [], "truncated": False}
