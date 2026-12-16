"""Stub of the adapters of the family ``rows``: every rule returns its value unchanged (the tests are shown failing on this)."""

NEEDS = {
    'table.filter@1': (),
    'cellgene.boxes@1': ('values',),
}


def _stub(function, value, step, inputs, ctx):
    return value


ADAPTERS = {
    'table.filter@1': _stub,
    'cellgene.boxes@1': _stub,
}
