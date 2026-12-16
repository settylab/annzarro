"""Stub of the adapters of the family ``page``: every rule returns its value unchanged (the tests are shown failing on this)."""

NEEDS = {
    'color.log10@1': (),
    'points.drop@1': ('x', 'y'),
    'color.domain@1': ('mask',),
    'draw.order@1': ('color',),
    'cellgene.range@1': (),
}


def _stub(function, value, step, inputs, ctx):
    return value


ADAPTERS = {
    'color.log10@1': _stub,
    'points.drop@1': _stub,
    'color.domain@1': _stub,
    'draw.order@1': _stub,
    'cellgene.range@1': _stub,
}
