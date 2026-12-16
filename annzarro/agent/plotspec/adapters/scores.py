"""Stub of the adapters of the family ``scores``: every rule returns its value unchanged (the tests are shown failing on this)."""

NEEDS = {
    'signature.genes@1': ('@var_names',),
    'score.zscore_mean@1': ('genes', '@matrix'),
    'score.mean@1': ('genes', '@matrix'),
    'score.sum@1': ('genes', '@matrix'),
    'score.control_adjusted@1': ('genes', '@matrix'),
    'score.fraction_of_genes@1': ('genes', '@matrix'),
    'score.fraction_of_total@1': ('genes', '@matrix'),
}


def _stub(function, value, step, inputs, ctx):
    return value


ADAPTERS = {
    'signature.genes@1': _stub,
    'score.zscore_mean@1': _stub,
    'score.mean@1': _stub,
    'score.sum@1': _stub,
    'score.control_adjusted@1': _stub,
    'score.fraction_of_genes@1': _stub,
    'score.fraction_of_total@1': _stub,
}
