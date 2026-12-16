"""Stub of the adapters of the family ``counts``: every rule returns its value unchanged (the tests are shown failing on this)."""

NEEDS = {
    'order.levels@1': (),
    'count.top_level@1': ('counts', 'factor'),
    'bar.height@1': ('counts', 'factor'),
    'count.range@1': (),
    'sets.regions@1': ('counts', 'factor'),
    'density.kde@1': ('factor',),
}


def _stub(function, value, step, inputs, ctx):
    return value


ADAPTERS = {
    'order.levels@1': _stub,
    'count.top_level@1': _stub,
    'bar.height@1': _stub,
    'count.range@1': _stub,
    'sets.regions@1': _stub,
    'density.kde@1': _stub,
}
