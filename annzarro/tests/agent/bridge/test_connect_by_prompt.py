"""The shortest whole connection (contract 0.10.0, 6.3): from the line of a prompt to the first answer of a tool, with a real ``annzarro
start`` and the real helper, each a process of its own."""
import pytest

from annzarro.agent.bridge import key_mcp
from annzarro.tests.agent.bridge.prompt_world import CODE, INITIALIZE, INITIALIZED, WHOAMI, Started, free_port


@pytest.fixture(scope="module")
def started(tmp_path_factory):
    one = Started(tmp_path_factory.mktemp("started"))
    yield one
    one.stop()


@pytest.mark.parametrize("way,words,said", [("entrance", "encrypted", "Encrypted."), ("page", "http", "Not encrypted (http).")])
def test_from_a_pasted_prompt_to_a_first_tool_answer(started, way, words, said):
    """``page``: the door's port cannot be reached, as through a forward of the page's port alone."""
    name = f"Agent {way}"
    text = started.prompt(None if way == "entrance" else free_port())
    first = started.connect(text, name)
    assert first.returncode == 0, first.stderr[-3000:]
    code = CODE.search(first.stdout).group()
    assert first.stdout.splitlines()[-1].startswith("Next: Give the user the request code")
    assert name not in started.grants(), "nothing is allowed, and nothing was stored, before the user pasted the code"

    started.paste(code)
    second = started.connect(text, name)
    assert second.returncode == 0 and f"Connected as '{name}'" in second.stdout and said in second.stdout, second.stdout + second.stderr

    hello, answer = started.mcp(INITIALIZE, INITIALIZED, WHOAMI, name=name)
    assert hello["result"]["serverInfo"]["name"] == "annzarro" and key_mcp.FRAME in hello["result"]["instructions"]
    assert answer["result"]["isError"] is False and answer["result"]["structuredContent"]["datasets"] == ["a.zarr"], answer
    assert started.grants()[name]["way"] == words
