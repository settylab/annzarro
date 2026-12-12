"""AnnZarro for AI agents: functions of the same names as the ``annzarro`` commands an agent runs in a shell."""
_LAZY = {"describe_dataset": "annzarro.agent.describe", "render_check": "annzarro.agent.render"}


def __getattr__(name):
    if name in _LAZY:
        import importlib
        return getattr(importlib.import_module(_LAZY[name]), name)
    raise AttributeError(f"module 'annzarro.agent' has no attribute {name!r}")
