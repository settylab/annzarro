"""The one place that reads the JSON body of a request.

A body nested deeper than ``json_bounds.DEEPEST``, the same on every Python, is answered the same on every route: 400 ``bad_request`` with ``TOO_DEEP``. The answer is an
error handler (``register``), so a route with a catch-all ``except`` lets ``NestedTooDeeply`` pass.
"""
import json

from flask import jsonify, request

from annzarro.utils import json_bounds

TOO_DEEP = "The request is nested too deeply."


class NestedTooDeeply(Exception):
    """The JSON of the request is nested too deeply."""


def _bounded(value):
    if json_bounds.too_deep(value):
        raise NestedTooDeeply(TOO_DEEP)
    return value


def parse(text):
    """The value the JSON ``text`` holds; ``ValueError`` for anything else."""
    try:
        return _bounded(json.loads(text))
    except RecursionError:
        raise NestedTooDeeply(TOO_DEEP) from None


def json_value():
    """What the request carries as JSON, or None (a form, broken JSON, nothing)."""
    try:
        return _bounded(request.get_json(silent=True))
    except RecursionError:
        raise NestedTooDeeply(TOO_DEEP) from None


def json_object():
    """The JSON object the request carries; ``{}`` where it carries anything else."""
    body = json_value()
    return body if isinstance(body, dict) else {}


def register(app):
    app.register_error_handler(NestedTooDeeply, lambda exc: (jsonify({"error": TOO_DEEP, "reason": "bad_request"}), 400))
