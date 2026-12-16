"""Stub of the adapters of the family ``groups``: every rule returns its value unchanged (the tests are shown failing on this)."""

NEEDS = {
    'count.count@1': ('factor',),
    'grid.counts@1': ('factor',),
    'groups.build@1': (),
}


def _stub(function, value, step, inputs, ctx):
    return value


ADAPTERS = {
    'count.count@1': _stub,
    'grid.counts@1': _stub,
    'groups.build@1': _stub,
}
