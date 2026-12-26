"""What the helper says while an administrator has agents turned off: that, and nothing that makes the user connect anew. The connection stays."""
import os

import pytest

from annzarro.agent.bridge import sentences
from annzarro.server.admin import overlay
from annzarro.tests.agent.bridge.key_world import make, site      # noqa: F401  (fixtures)
from annzarro.tests.agent.bridge.prompt_world import WHOAMI
from annzarro.tests.server.test_agent_entrance import free_port
from annzarro.tests.server.test_agent_switch import switch_off


@pytest.mark.parametrize("way", ["encrypted", "page"])
def test_it_says_that_agents_are_off_and_goes_on_when_they_are_on_again(site, way):      # noqa: F811
    port = {"port": free_port()} if way == "page" else {}
    used = site.connected(**port)
    new = site.prompt(**port)
    running, before = site.mcp(), site.files()
    assert "result" in running.forward(WHOAMI) and site.row()["way"] == {"encrypted": "encrypted", "page": "http"}[way]
    switch_off(site.app)
    for forwarder in (running, site.mcp()):
        assert forwarder.forward(WHOAMI)["error"]["message"] == sentences.SWITCHED_OFF.text
    for text in (used, new):
        said, failed = site.connect(text)
        assert failed and said.endswith("\n".join(sentences.SWITCHED_OFF.lines())) and "new prompt" not in said, said
    assert site.files() == before
    os.unlink(overlay.path(site.app.config))
    assert "result" in running.forward(WHOAMI) and "result" in site.mcp().forward(WHOAMI)


@pytest.mark.parametrize("way", ["encrypted", "page"])
def test_an_agent_that_connects_for_the_first_time_hears_it_too(site, way):      # noqa: F811
    text = site.prompt(**({"port": free_port()} if way == "page" else {}))
    switch_off(site.app)
    said, failed = site.connect(text)
    assert failed and sentences.SWITCHED_OFF.text in said
