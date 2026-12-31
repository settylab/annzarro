"""The numbers an agent gets for a store as ``adata.write_zarr(path)`` writes it with the installed anndata, no option set: those of the same data without shards."""
import glob
import json

import pytest

from annzarro.core import names_gateway
from annzarro.tests import zarr_compat
from annzarro.tests.agent.plotspec import cases, numbers_helpers, store
from annzarro.tests.agent.plotspec.test_numbers_cellgene import down_document

DOCUMENTS = {**{c["name"]: c["document"] for c in cases.CASES}, "dots": down_document()}


def _numbers(path):
    """``{document: {node: its numbers}}`` as an agent's tool reads them."""
    out = {}
    for name, document in DOCUMENTS.items():
        with names_gateway.bounded():
            nodes = numbers_helpers.run(document, path, strict=False)["nodes"]
        out[name] = {k: node.get("numbers") for k, node in nodes.items()}
    return out


def _given(numbers):
    return sum(got.get("value") is not None for nodes in numbers.values() for made in nodes.values() for outputs in (made or {}).values() for got in outputs.values())


def _first_codecs(path):
    """The first codec of every array of the gene index."""
    return {json.load(open(f)).get("codecs", [{}])[0].get("name") for f in glob.glob(path + "/var/_index/**/zarr.json", recursive=True)} - {None}


@pytest.mark.skipif(not zarr_compat.anndata_shards(), reason="the installed anndata writes no shards by default")
def test_the_numbers_of_a_store_as_anndata_writes_it(tmp_path):
    import anndata
    data = anndata.read_zarr(str(store.make_store(tmp_path / "src.zarr")))
    default, plain = str(tmp_path / "default.zarr"), str(tmp_path / "plain.zarr")
    data.write_zarr(default)
    with anndata.settings.override(auto_shard_zarr_v3=False):
        data.write_zarr(plain)
    assert _first_codecs(default) == {"sharding_indexed"} and "sharding_indexed" not in _first_codecs(plain), "control"
    got, expected = _numbers(default), _numbers(plain)
    print(f"\nNUMBERS default {_given(got)}, without shards {_given(expected)}, of {len(DOCUMENTS)} documents")
    assert _given(expected) > 400, "control: the documents ask for numbers"
    for name in DOCUMENTS:
        assert got[name] == expected[name], name
