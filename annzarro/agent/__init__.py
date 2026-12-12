"""AnnZarro for AI agents: functions of the same names as the ``annzarro`` commands an agent runs in a shell.

* :func:`panel_schema`, :func:`panel_schema_markdown`: every panel type, config key, allowed value, default and limit (``panel-sets schema``).
* :func:`check_panel_set`, :func:`check_document`: validate a panel set against that schema and a dataset (``panel-sets check``).
"""
_LAZY = {"panel_schema": "annzarro.agent.schema", "panel_schema_markdown": "annzarro.agent.schema", "SchemaError": "annzarro.agent.schema",
         "check_panel_set": "annzarro.agent.check", "check_document": "annzarro.agent.check", "CheckResult": "annzarro.agent.check"}


def __getattr__(name):
    if name in _LAZY:
        import importlib
        return getattr(importlib.import_module(_LAZY[name]), name)
    raise AttributeError(f"module 'annzarro.agent' has no attribute {name!r}")
