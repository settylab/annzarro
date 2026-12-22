"""AnnZarro and the helper without the calls Python lacks on Windows (``winlike/sitecustomize.py``)."""
import json
import os
import sys
from pathlib import Path

import pytest

from annzarro.agent.bridge import app
from annzarro.tests.agent.bridge import prompt_world as world


@pytest.fixture()
def python(tmp_path):
    """Python as on Windows, its pipes in the code page there."""
    path = tmp_path / "python"
    path.write_text(f'#!/bin/sh\nPYTHONIOENCODING=cp1252 PYTHONPATH="{Path(__file__).parent / "winlike"}:$PYTHONPATH" exec "{sys.executable}" "$@"\n')
    path.chmod(0o700)
    return str(path)


def test_an_agent_connects_and_calls_a_tool(python, tmp_path):
    started = world.Started(tmp_path, python=python)            # which runs `agent unlock`, over the run file
    try:
        text = started.prompt()
        asked = started.connect(text)
        started.paste(world.CODE.search(asked.stdout).group())
        assert started.connect(text).returncode == 0
        find = {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_datasets", "arguments": {"query": "\u00c1\u4e2d"}}}
        out = started.helper("mcp", "--connect", started.address, "--name", "Agent A",
                             stdin="".join(json.dumps(m, ensure_ascii=False) + "\n" for m in (world.INITIALIZE, world.INITIALIZED, world.WHOAMI, find)))
        assert out.returncode == 0, out.stderr[-3000:]
        assert ["result" in json.loads(line) for line in out.stdout.splitlines()] == [True] * 3
    finally:
        started.stop()


def test_the_folder_of_the_running_app_is_looked_at_without_owners(tmp_path, monkeypatch):
    monkeypatch.delattr(os, "getuid")
    app._not_writable_by_others(tmp_path)
