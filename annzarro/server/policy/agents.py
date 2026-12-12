"""The switch for agent connections (design 0.10.0, "Configuration switch" and amendment 4, "Off means absent").

``agent.connections`` is the one key. Off, which is the default, the server has no agent route (none is registered, not merely
refused), the page ships no Agents button and no agent script, and nothing is written for agents in the state directory. M1 declares
the switch and nothing behind it: the connection itself arrives with the milestone that builds it, and so do the other ``agent.*`` keys
(a setting that does nothing is not shown). The switch is read when the application is built, so a change needs a restart, which is why
it is a configuration key and has no admin control.

``enabled(config)`` is the one reader. The tests that hold "off means absent" are tests/server/test_agents_off_means_absent.py.
"""
from __future__ import annotations

from typing import Any, Mapping

from annzarro.server.policy.registry import Key, declare, policy_guide
from annzarro.server.policy.types import Bool

KEY = "agent.connections"
YAML = "agent.connections"

declare(Key(
    name=KEY, type=Bool(), default=False, scope="config", restart=True, area="features", config_path=YAML, client=False,
    guide=policy_guide(KEY, "deployment/admin.html"), label="Agent connections",
    description="Whether AI agents may connect to this server. Off by default: the server then has no agent address at all, "
                "the page shows no Agents button, and nothing is stored for agents. It is read when the server starts, so "
                "a change needs a restart. Nothing sits behind it in this release; later releases add what an agent may do, "
                "each part behind this switch."))


def enabled(config: Mapping[str, Any]) -> bool:
    """Whether agent connections are on in ``config`` (the configuration of the application being built). Anything but a
    true boolean, a missing key included, is off."""
    from annzarro.server.policy import config_lookup
    found, raw = config_lookup(config, YAML)
    return bool(found and raw is True)
