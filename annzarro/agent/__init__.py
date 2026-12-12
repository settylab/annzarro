"""What an AI agent (or a script) needs to write, check and hand over a panel set.

The functions here take no browser and no running server. They are the Python form of the ``annzarro panel-sets``
commands, so a model with a shell and a model with a Python tool read the same JSON:

* :func:`panel_schema`: every panel type, config key, allowed value, default and limit (``panel-sets schema``).
* :func:`check_panel_set`: validate a panel set against that schema and a dataset (``panel-sets check``).
"""
from annzarro.agent.check import check_document, check_panel_set, CheckResult
from annzarro.agent.schema import panel_schema, panel_schema_markdown, SchemaError

__all__ = ["panel_schema", "panel_schema_markdown", "SchemaError", "check_panel_set", "check_document", "CheckResult"]
