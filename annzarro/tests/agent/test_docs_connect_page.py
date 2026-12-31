"""The docs on connecting an agent show the prompt and the words of the Agents panel as the page has them."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from annzarro.agent import fingerprint, wire

ROOT = Path(__file__).resolve().parents[3]
AGENTS = (ROOT / "docs" / "agents.md").read_text(encoding="utf-8")
CONNECT = fingerprint.connect_string(fingerprint.of(b"a key", wire.SERVER_KEY_PREFIX), "A" * wire.PAIRING_LENGTH, 8001)
ASK = """
import { firstPrompt } from './static/js/agents/connect-line.js';
import { WAY } from './static/js/agents/connect-words.js';
const facts = { loopbackBrowser: true, browserAddress: 'http://127.0.0.1:8000', serverPort: 8000, prefix: '', listensBeyond: true, hostElsewhere: 'lab-server',
    instance: 'f0a55bd1' + '0'.repeat(24), cli: '/opt/annzarro/bin/annzarro', platform: 'linux' };
console.log(JSON.stringify({ way: Object.values(WAY), prompt: firstPrompt({ facts, connect: process.argv[1] }).text }));
"""


@pytest.fixture(scope="module")
def page():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    out = subprocess.run(["node", "--input-type=module", "-e", ASK, CONNECT], cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         universal_newlines=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr[-800:]
    return json.loads(out.stdout)


def test_the_prompt_in_the_docs_is_the_one_the_page_gives(page):
    assert CONNECT in page["prompt"]
    assert page["prompt"].replace(CONNECT, "AZC1-...") in AGENTS


def test_the_table_of_ways_has_the_words_of_the_page(page):
    part = AGENTS.split("(agents-ways)=")[1].split("(agents-own-computer)=")[0]
    assert re.findall(r"^\| [^|]+ \| ([^|]+) \| [^|]+ \|$", part, re.M)[1:] == page["way"]
