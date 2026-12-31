"""The handshake encoding of M2-CONTRACT 4a, held by shared vectors: this file holds the Python client and server to them,
annzarro/tests/js/desktop-agents.test.mjs holds the desktop app's (M3-CONTRACT 10.2)."""
import json
from pathlib import Path

import pytest

from annzarro.agent.bridge import local
from annzarro.server.agent import owner

VECTORS = json.loads((Path(__file__).with_name("handshake_vectors.json")).read_text(encoding="utf-8"))


@pytest.mark.parametrize("row", VECTORS["vectors"], ids=lambda r: r["fields"][0])
def test_client_and_server_give_the_vector(row):
    assert local.proof(bytes.fromhex(VECTORS["secret"]), *row["fields"]) == row["mac"]
    assert owner.mac({"secret": VECTORS["secret"]}, *row["fields"]) == row["mac"]
