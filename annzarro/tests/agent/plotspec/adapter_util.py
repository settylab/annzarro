"""What the tests of the adapter modules share: loading a module as the export copies it, calling an adapter, and the JSON form of a result."""
import importlib
import json

import numpy as np

from annzarro.agent.plotspec import adapters as adapters_package
from annzarro.agent.plotspec import reference


def load(family):
    """The adapter module ``annzarro.agent.plotspec.adapters.<family>``."""
    return importlib.import_module(f"annzarro.agent.plotspec.adapters.{family}")


def ref_module(name):
    """The reference module ``annzarro.agent.plotspec.reference.<name>``."""
    return importlib.import_module(f"annzarro.agent.plotspec.reference.{name}")


def refs_of(module):
    """What ``ctx["refs"]`` is in the script: every top-level function of the reference module, by name."""
    return {k: v for k, v in vars(module).items() if callable(v) and getattr(v, "__module__", None) == module.__name__}


def make_ctx(module, node=None, aspects=(), flows=(), row_input=None, spec=None):
    """A context as the script builds it, for the reference module ``module``."""
    return {"node": node or {}, "node_id": "n#x", "spec": spec or {}, "row_input": row_input, "aspects": list(aspects), "flows": list(flows),
            "refs": refs_of(module)}


def call(family, rule_id, reference_name, ref_module_obj, value, step, inputs=(), aspects=(), flows=(), row_input=None, node=None, spec=None):
    """What the script does for one step: the adapter of ``rule_id`` called with the reference function ``reference_name``."""
    adapter = load(family).ADAPTERS[rule_id]
    ctx = make_ctx(ref_module_obj, node=node, aspects=aspects, flows=flows, row_input=row_input, spec=spec)
    return adapter(ctx["refs"][reference_name], value, step, list(inputs), ctx)


def encodable(value):
    """True when ``--numbers`` can write ``value`` (the rule of the script's ``_encode``): arrays, numbers, text, lists and dicts of those."""
    if isinstance(value, np.ndarray):
        return value.dtype.kind in "biufUS" or (value.dtype.kind == "O" and all(encodable(v) for v in value.ravel().tolist()))
    if isinstance(value, np.generic):
        return True
    if isinstance(value, dict):
        return all(isinstance(k, str) and encodable(v) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return all(encodable(v) for v in value)
    return value is None or isinstance(value, (bool, int, float, str))


def same(a, b):
    """Equality of two results of the same function: arrays by value (NaN equal to NaN), containers by their parts."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        x, y = np.asarray(a), np.asarray(b)
        if x.shape != y.shape:
            return False
        if x.dtype.kind in "fc" or y.dtype.kind in "fc":
            return bool(np.array_equal(x, y, equal_nan=True)) and x.dtype == y.dtype
        return bool(np.array_equal(x, y))
    if isinstance(a, float) and isinstance(b, float) and a != a and b != b:
        return True
    return a == b


def json_roundtrip(value):
    return json.loads(json.dumps(value, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)))
