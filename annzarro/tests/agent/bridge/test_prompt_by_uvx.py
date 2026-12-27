"""The page's own prompt, by an agent that has uv and no ``annzarro``: the line it copies, through a real shell and a real ``uvx``, to the first
answer of a tool.

THE WHEEL STANDS IN FOR PyPI. ``uvx --no-build "annzarro>=0.10"`` takes the newest AnnZarro there, and PyPI has none from 0.10 on until 0.10.0 is out. So
``ANNZARRO_TEST_UVX`` names a folder with a wheel of this checkout that calls itself 0.10.0. A package index of the test's own offers it, with the
Python it asks for, as PyPI does; every other package comes from PyPI. What this does not show is that PyPI has the version: once it does,
``ANNZARRO_TEST_UVX=pypi`` runs the same with nothing standing in.
WHY ``--no-build``: on a Linux too old for the newest h5py's wheels uv would compile it, which needs the HDF5 library and fails; with the option it takes
the newest version that is ready to use. No setting of uv's is handed on here, so the line itself has to do it.
Not run by itself, since it needs uv and the network."""
import functools
import html
import http.server
import json
import os
import re
import shlex
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from annzarro.agent.bridge import local
from annzarro.tests.agent.bridge.prompt_world import CODE, INITIALIZE, INITIALIZED, REPO, WHOAMI, Started

WHEELS = os.environ.get("ANNZARRO_TEST_UVX")
pytestmark = pytest.mark.skipif(not WHEELS, reason="ANNZARRO_TEST_UVX names no folder with a wheel, nor pypi")
ASK = """
import { firstPrompt } from './static/js/agents/connect-line.js';
const [connect, browserAddress, instance] = process.argv.slice(1);
console.log(firstPrompt({ facts: { loopbackBrowser: false, browserAddress, publicUrl: null, instance, cli: null, platform: null }, connect }).text);
"""


@pytest.fixture
def started(tmp_path):
    one = Started(tmp_path / "one")
    yield one
    one.stop()


@pytest.fixture
def index(tmp_path):
    """The address of a package index with the wheel and nothing else, or None for PyPI alone."""
    if WHEELS == "pypi":
        yield None
        return
    (wheel,) = Path(WHEELS).glob("annzarro-0.10.*.whl")
    needs = re.search(r'^requires-python = "([^"]+)"', (Path(REPO) / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)
    folder = tmp_path / "index" / "annzarro"
    folder.mkdir(parents=True)
    shutil.copy(wheel, folder)
    (folder / "index.html").write_text(f'<!DOCTYPE html><html><body><a href="{wheel.name}" data-requires-python="{html.escape(needs)}">{wheel.name}</a></body></html>', encoding="utf-8")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(folder.parent)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()
    server.server_close()


@pytest.fixture
def computer(tmp_path, index):
    """The environment of an agent whose PATH has ``uvx`` and no ``annzarro``, and nothing of this checkout."""
    tools, home = tmp_path / "tools", tmp_path / "agent"
    tools.mkdir()
    home.mkdir(mode=0o700)
    for name in ("uv", "uvx"):
        (tools / name).symlink_to(os.path.realpath(shutil.which(name)))
    env = {"HOME": str(home), "PATH": f"{tools}:/usr/bin:/bin", "UV_CACHE_DIR": os.environ.get("UV_CACHE_DIR", str(tmp_path / "cache")), "UV_LINK_MODE": "copy",
           "PYTHONIOENCODING": "utf-8", "LANG": "C.UTF-8"}
    if index:
        env["UV_INDEX"] = index          # asked before PyPI
    assert shutil.which("annzarro", path=env["PATH"]) is None
    return env


def test_the_copied_prompt_leads_to_a_first_answer_through_uvx(started, computer):
    def run(command, stdin="", shell=True):
        """``command`` as the agent runs it: a line for ``sh``, or arguments as an MCP client starts them."""
        out = subprocess.run(["sh", "-c", command] if shell else command, input=stdin, capture_output=True, text=True, encoding="utf-8", timeout=600,
                             env=computer, cwd=computer["HOME"])
        assert out.returncode == 0, out.stderr[-3000:]
        return out.stdout

    instance = local.read_run_file(str(started.state)).instance
    prompt = subprocess.run(["node", "--input-type=module", "-e", ASK, started.prompt(), started.address, instance], cwd=REPO, capture_output=True, text=True,
                            encoding="utf-8", timeout=60, check=True).stdout
    uvx = re.search(r"does not know `agent`, use `([^`]+)` in place of `annzarro`", prompt).group(1)
    line = re.search(r"run `annzarro ([^`]+)`", prompt).group(1).replace("<a short name for yourself>", "Claude")
    assert uvx.startswith("uvx ") and "0.10" in run(f"{uvx} --version")

    started.paste(CODE.search(run(f"{uvx} {line}")).group())
    said = run(f"{uvx} {line}").splitlines()[-1]
    server, _, instead = re.findall(r"`([^`]+)`", said)
    assert said.startswith("Next: ") and server.startswith("annzarro mcp ") and instead == uvx
    # as an MCP client's configuration holds it: arguments, no shell
    words = shlex.split(server.replace("annzarro", uvx, 1))
    assert words[:3] == ["uvx", "--no-build", "annzarro>=0.10"]
    hello, answer = (json.loads(text) for text in run(words, "".join(json.dumps(m) + "\n" for m in (INITIALIZE, INITIALIZED, WHOAMI)), shell=False).splitlines())
    assert hello["result"]["serverInfo"]["name"] == "annzarro" and answer["result"]["structuredContent"]["datasets"] == ["a.zarr"], answer
    assert not [name for name in os.listdir(computer["HOME"]) if "0.10" in name], "no shell wrote a file for the >"
