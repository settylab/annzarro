"""AnnZarro for AI agents: functions of the same names as the ``annzarro`` commands an agent runs in a shell.

* :func:`describe_dataset`: what a dataset holds, from metadata (``store describe``).
* :func:`panel_schema`, :func:`panel_schema_markdown`: every panel type, config key, allowed value, default and limit (``panel-sets schema``).
* :func:`check_panel_set`, :func:`check_document`: validate a panel set against that schema and a dataset (``panel-sets check``).
* :func:`plot_spec`: what a set's plots show, as rules and numbers an agent can rebuild (``panel-sets spec``; the module is ``annzarro.agent.plotspec.answer``).
* :func:`render_check`: draw a set as the user's browser would and say what each tile shows (``panel-sets check --render``).
* :mod:`annzarro.agent.handoff`: ``link``, ``save``, ``open`` (``panel-sets link | save | open``).
"""
_LAZY = {"describe_dataset": "annzarro.agent.describe",
         "panel_schema": "annzarro.agent.schema", "panel_schema_markdown": "annzarro.agent.schema", "SchemaError": "annzarro.agent.schema",
         "check_panel_set": "annzarro.agent.check", "check_document": "annzarro.agent.check", "CheckResult": "annzarro.agent.check",
         "render_check": "annzarro.agent.render",
         "plot_spec": "annzarro.agent.plotspec.answer", "NoSuchPanel": "annzarro.agent.plotspec.answer"}


def __getattr__(name):
    if name in _LAZY:
        import importlib
        return getattr(importlib.import_module(_LAZY[name]), name)
    raise AttributeError(f"module 'annzarro.agent' has no attribute {name!r}")
