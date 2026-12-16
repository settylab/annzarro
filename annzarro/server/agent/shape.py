"""The declared shape of a page route's body, and the one pure validator made from it.

A route that takes a body declares a :class:`Shape` beside itself, in the property vocabulary of the tool table
(``annzarro/server/agent/tools.py``): ``type``, ``enum``, ``minLength``, ``maxLength``, ``pattern``, ``minimum``, ``maximum``,
``exclusiveMinimum``, ``minItems``, ``maxItems`` and ``items``. A property may also say ``default`` (what an absent key means). The
route reads :meth:`Shape.refusal` and :meth:`Shape.clean`; ``python -m annzarro.server.agent.contract`` publishes :meth:`Shape.published`
to the page, which checks its own upload against the same description.

Two differences from the tool table, both on purpose: a key that is present and ``null`` is a value (refused unless its ``type`` lists
``"null"``), where a tool treats it as absent; and a refusal names the key, because a route answers each key with a code of its own.

The validator is pure: it reads nothing but its argument and the shape, and raises nothing.
"""
from __future__ import annotations

import math
import re
from typing import Any, Mapping, NamedTuple, Optional

from annzarro.agent import wire

_TYPES = {"string": str, "boolean": bool, "integer": int, "number": (int, float), "array": list, "object": dict, "null": type(None)}
#: The id forms the page and the server both write (``re.search`` on the whole string, as every pattern of the tool table is read)
PAGE_ID = r"^[0-9a-f]{16}$"
SHA256 = wire.HEX64_PATTERN
INSTANCE_ID = wire.HEX32_PATTERN
#: What a refusal names when the body as a whole is wrong (not an object, or it holds a key the shape does not know)
WHOLE = ""


def _kinds(spec) -> tuple:
    kind = spec.get("type")
    return () if kind is None else (tuple(kind) if isinstance(kind, (list, tuple)) else (kind,))


def _is(value, kind) -> bool:
    if kind == "null":
        return value is None
    if isinstance(value, bool):
        return kind == "boolean"
    return isinstance(value, _TYPES[kind])


def fits(spec: Mapping[str, Any], value) -> bool:
    """Whether ``value`` is inside everything the property ``spec`` declares. A spec with no ``type`` takes any value."""
    kinds = _kinds(spec)
    if kinds and not any(_is(value, kind) for kind in kinds):
        return False
    if "enum" in spec and value not in spec["enum"]:
        return False
    if isinstance(value, str):
        return (spec.get("minLength", 0) <= len(value) <= spec.get("maxLength", math.inf)
                and ("pattern" not in spec or re.search(spec["pattern"], value) is not None))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        # written so that a NaN fails every bound
        return ("exclusiveMinimum" not in spec or value > spec["exclusiveMinimum"]) and (
            "minimum" not in spec or value >= spec["minimum"]) and ("maximum" not in spec or value <= spec["maximum"])
    if isinstance(value, list):
        return (spec.get("minItems", 0) <= len(value) <= spec.get("maxItems", math.inf)
                and all(fits(spec["items"], element) for element in value if "items" in spec))
    return True


class Route(NamedTuple):
    """One page route: the endpoint's name, its method, its path below the interface's root, its view and the body it takes (a
    :class:`Shape`, or None where it takes none or its body is read by the module that owns it)."""
    endpoint: str
    method: str
    path: str
    view: Any
    body: Optional["Shape"] = None


class Shape:
    """``properties`` (key -> property), ``required`` (keys that must be present) and ``closed`` (a key that is not a property refuses the
    whole body). Properties are checked in the order given, so the first key a body fails is the one named."""

    def __init__(self, properties: Mapping[str, Mapping[str, Any]], required=(), closed=True, about=""):
        self.properties = {key: dict(spec) for key, spec in properties.items()}
        self.required = tuple(required)
        self.closed = closed
        self.about = about
        unknown = [key for key in self.required if key not in self.properties]
        if unknown:
            raise ValueError(f"required keys without a property: {unknown}")

    def refusal(self, body) -> Optional[str]:
        """None when ``body`` is acceptable, else the key it fails (:data:`WHOLE` when the body is not an object or holds an unknown key
        of a closed shape)."""
        if not isinstance(body, dict):
            return WHOLE
        if self.closed and set(body) - set(self.properties):
            return WHOLE
        for key, spec in self.properties.items():
            if key not in body:
                if key in self.required:
                    return key
            elif not fits(spec, body[key]):
                return key
        return None

    def clean(self, body: Mapping[str, Any]) -> dict:
        """The declared keys of an acceptable body, an absent key with a ``default`` given it. Any other key is dropped."""
        out = {}
        for key, spec in self.properties.items():
            if key in body:
                out[key] = body[key]
            elif "default" in spec:
                out[key] = spec["default"]
        return out

    def published(self) -> dict:
        """The shape as the contract holds it: JSON Schema's vocabulary, a key of the vocabulary above or ``default``."""
        out = {"type": "object", "properties": {key: dict(spec) for key, spec in self.properties.items()},
               "required": list(self.required), "additionalProperties": not self.closed}
        if self.about:
            out["about"] = self.about
        return out
