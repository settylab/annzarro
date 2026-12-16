"""Stub of the adapters of the family ``bins``: every rule returns its value unchanged (the tests are shown failing on this)."""

NEEDS = {
    'bin.equal_width@1': (),
    'bin.equal_count@1': (),
    'bin.log@1': (),
    'bin.manual@1': (),
    'bin.categories@1': (),
    'subset.rank@1': (),
}


def _stub(function, value, step, inputs, ctx):
    return value


ADAPTERS = {
    'bin.equal_width@1': _stub,
    'bin.equal_count@1': _stub,
    'bin.log@1': _stub,
    'bin.manual@1': _stub,
    'bin.categories@1': _stub,
    'subset.rank@1': _stub,
}
