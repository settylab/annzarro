"""Stub: the builders are written after their test fails (test first)."""


class NoRequest(Exception):
    """The page sends nothing for this configuration (a plan that is not ready)."""

    def __init__(self, state, reason=None):
        super().__init__(f"{state}: {reason}")
        self.state, self.reason = state, reason


def grid_request(config, ctx):
    return {}


def grouping_request(config, ctx):
    return {}
