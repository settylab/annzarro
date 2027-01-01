"""The addresses that read zarr stores, asked for an .h5ad file, say so instead of failing without a reason."""
import anndata as ad
import numpy as np
import pytest

from annzarro.server.core import create_app


@pytest.fixture
def client_and_file(tmp_path):
    a = ad.AnnData(X=np.ones((4, 3), dtype="float32"), uns={"note": "made up"})
    a.write_h5ad(tmp_path / "s.h5ad")
    app = create_app({"TESTING": True, "DEBUG": False, "auth_enabled": False, "data_dir": str(tmp_path)})
    return app.test_client(), str(tmp_path / "s.h5ad")


@pytest.mark.parametrize("address", [
    "/api/v1/zarr/to_anndata?dataset_path={path}",
    "/api/v1/datasets/s.h5ad/uns/note",
    "/api/v1/datasets/uns/note?dataset_path={path}",
    "/api/v1/datasets/s.h5ad/uns/structure",
])
def test_a_zarr_address_says_why_it_does_not_read_an_h5ad_file(client_and_file, address):
    client, path = client_and_file
    resp = client.get(address.format(path=path))
    said = resp.get_json()
    assert (resp.status_code, said.get("reason")) == (400, "unsupported_type"), (resp.status_code, said)
