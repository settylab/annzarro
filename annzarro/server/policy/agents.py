"""The settings of agent connections (design 0.10.0, amendments 1 to 4).

``agent.connections`` is the switch. Off, which is the default, the server has no agent route (none is registered, not merely
refused), the page ships no Agents button and no agent script, and nothing is written for agents in the state directory. The other
``agent.*`` keys say what an agent may be given and how often; they do nothing while the switch is off. They are configuration keys read
when the server starts (``restart``): the admin pages show them read-only.

An administrator can turn off, and on again, what the configuration has on: the admin page writes it into ``overlay.json``, and
``turned_off(config)`` looks there anew at each call (``server/agent/switch.py`` asks it for every request). What the configuration has not on,
the page cannot turn on: the server started without agents.

``enabled(config)`` is the reader of the configuration's switch and ``setting(config, name)`` of the others (the validated value, or the key's default
where the operator set nothing or something invalid). The tests that hold "off means absent" are
tests/server/test_agents_off_means_absent.py.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Mapping

from annzarro.agent import versions
from annzarro.server.policy.registry import Key, declare, policy_guide
from annzarro.server.policy.types import Bool, Enum, Int, PolicyValueError, Text

logger = logging.getLogger(__name__)

KEY = "agent.connections"
YAML = "agent.connections"

_GUIDE = "deployment/admin.html"

#: The newest protection version of the entrance: TLS 1.3, its suite, its key exchange and the kind of key (contract 0.10.0, 8.1)
PROTECTION_VERSION = versions.KNOWN[-1]

#: The levels an agent can hold, lowest first: each includes the ones before it (the server's ladder, ``server/agent/levels.py``, and the page read this)
LEVELS = ("ask", "add", "change")


def _declare(name, type_, default, label, description):
    declare(Key(name=name, type=type_, default=default, scope="config", restart=True, area="features", config_path=name, client=False,
                guide=policy_guide(name, _GUIDE), label=label, description=description))


declare(Key(
    name=KEY, type=Bool(), default=False, scope="server", combine="restrict", area="features", config_path=KEY,
    client=False, guide=policy_guide(KEY, _GUIDE), label="Agent connections",
    description="Whether AI agents may connect to this server. The configuration file has to turn them on, which it does not by default; where it "
                "does, you can turn them off here, and on again. Off holds at once for everybody: no Agents button, no answer to any agent, and what "
                "waited for a user ends. On again, every agent is paused until its user resumes it. The port stays reserved until a restart; nobody "
                "is answered on it."))
_declare("agent.images", Enum(["on", "ask", "off"], off=("off",), aliases={True: "on", False: "off"}), "on", "Images for agents",
         "Whether a user may let an agent receive drawings of a dataset. on: the user may choose, per agent and dataset, to be asked "
         "each time or to allow them; ask: every drawing asks the user and 'always' is not offered; off: no drawing is sent to an "
         "agent. Default on (each user still has to allow it, and every dataset starts at ask: each drawing shows the user a card first).")
def _values_by_default(config) -> bool:
    if not config.get("auth_enabled", False):
        return True
    from annzarro.server import one_person
    return one_person.alone(config)


_declare("agent.values", Bool(), _values_by_default, "Values for agents",
         "Whether a user may let an agent receive Values (exact coordinates and the numbers of plots): SVG drawings and the numbers of the plot specification tool. "
         "Not set, it is on without sign-in, and with sign-in only where AnnZarro can tell that one person alone reaches it: it listens on this "
         "computer only (server.hosted: false says the same), server.proxy_count is 0, agent.public_url is not set, there is exactly one account, and no "
         "signed-in request ever came through a proxy. In doubt it is off, and the tick is not offered to users. A value set here wins over all of that. "
         "Each grant's tick per dataset starts off either way.")
_declare("agent.every_dataset", Bool(), _values_by_default, "Every dataset for agents",
         "Whether a user may let an agent read every dataset the user can open, new ones included, in place of naming them. It ends after 7 days; "
         "drawings begin at asking each time, and Values are never part of it. Not set, it follows the same rule as agent.values: on without sign-in, and with sign-in only where "
         "AnnZarro can tell that one person alone reaches it. A value set here wins. Turned off, it ends at the next call of an agent.")
_declare("agent.max_level", Enum(list(LEVELS)), lambda config: "ask" if config.get("auth_enabled", False) else "change",
         "Highest level for agents",
         "The most a user may let an agent do without asking. ask: every proposal waits for the user; add: an agent's added panels may "
         "arrive closed in the open tab; change: it may also replace the view there, as one step Undo takes back. Default ask with "
         "sign-in and change without; every agent still starts at ask.")
_declare("agent.guides", Bool(), False, "Guides by agents",
         "Whether an agent may offer to show a user where to press: up to five steps, each at a control from a fixed list, with a text of the "
         "agent's. The user starts or declines each guide, and presses everything. Off by default.")
_declare("agent.owner_max_age_h", Int(min=1, max=2160, restrictive="low"), 168, "Hours a page stays unlocked",
         "Without sign-in: the hours after an unlock at which a page is locked again whatever it does. Default 168, which is 7 days.")
_declare("agent.owner_idle_h", Int(min=1, max=720, restrictive="low"), 24, "Hours an unused unlock lasts",
         "Without sign-in: the hours without a request from the page after which it is locked again. Default 24. Not above "
         "agent.owner_max_age_h.")
_declare("agent.renders_per_hour", Int(min=1, max=1000, restrictive="low"), 20, "Drawing requests per agent and hour",
         "Drawing requests one agent may make in an hour; it may ask for three times as many plots. Default 20.")
_declare("agent.render_plot_s", Int(min=10, max=3600, restrictive="low"), 120, "Seconds per drawn plot",
         "Seconds one plot of a drawing request may take; a whole request may take five times as long. Default 120.")
_declare("agent.render_max_mb", Int(min=1, max=64, restrictive="low"), 8, "Largest drawing in MB",
         "The largest image a page may upload for one plot, in MB; a request may carry four times as much. Default 8.")
_declare("agent.render_keep_min", Int(min=1, max=1440, restrictive="low"), 30, "Minutes drawings are kept",
         "How long the server keeps the drawings made for an agent before it deletes them. Default 30.")
_declare("agent.public_url", Text(max_length=300), "", "Address agents should use",
         "The address to advertise to agents instead of the one in the browser, for sites whose agents use another name or port "
         "(https://lab.example.org/annzarro). Its host is also a name this server answers to on agent requests; behind a reverse "
         "proxy set it, or agents are refused as coming to an unknown host. Not set by default.")
_declare("agent.reach_note", Text(max_length=300), "", "Note for agents' connect text",
         "One plain-text line shown to users in the text they hand to an agent, for example 'Agents outside the campus network "
         "need the VPN'. Not set by default.")

_declare("agent.entrance", Bool(), True, "Encrypted entrance for agents",
         "Whether AnnZarro opens an address of its own for agents beside the page: TLS 1.3 with AnnZarro's own key, which agents check. "
         "Default on. Off, there is no such address; the key is made all the same.")
_declare("agent.plain_http", Bool(), True, "Signed requests over plain HTTP",
         "Whether agents that cannot reach that address may use the page's own port over plain HTTP. Each request is then signed by the agent "
         "and each answer by AnnZarro, so nobody on the way can change them or act as the agent; others on the network can read them. Default "
         "on. Off, such agents need the encrypted entrance or a site with HTTPS.")
_declare("agent.port", Int(min=0, max=65535), 0, "Port of the agents' entrance",
         "The port agents connect to, on every address the page has and on this computer's own (127.0.0.1 and ::1). 0, the default: the port used last, else the next free one after "
         "the page's. With a port set here and in use, agents are off until it is free.")
_declare("agent.min_version", Int(min=1, max=PROTECTION_VERSION, restrictive="high"), 1, "Oldest protection version for agents",
         "The oldest protection version agents may use at the entrance. This AnnZarro has version 1 alone.")
_declare("agent.visitors", Bool(), False, "Agents of visitors",
         "Without sign-in: whether everybody who can open this AnnZarro may connect agents of their own, and not only the person who started it. "
         "You allow people nobody identified to use this computer's processor and memory through their agents, within the limits each agent has. "
         "Such an agent reads what any page of this AnnZarro shows, and nothing of the agents of others. Off by default. With sign-in it does "
         "nothing: each user has agents of their own there.")
_declare("agent.max_visitors", Int(min=1, max=1000, restrictive="low"), 32, "Most visitors with agents",
         "With agent.visitors: how many visitors are kept at one time, each with up to five agents. A visitor without an agent makes room for "
         "a new one; where all have agents, a new one is refused. A visitor and their agents end 12 hours after their last page was closed. Default 32.")

SETTINGS = ("agent.images", "agent.values", "agent.every_dataset", "agent.max_level", "agent.guides", "agent.owner_max_age_h", "agent.owner_idle_h", "agent.renders_per_hour", "agent.render_plot_s", "agent.render_max_mb",
            "agent.render_keep_min", "agent.public_url", "agent.reach_note", "agent.entrance", "agent.plain_http", "agent.port",
            "agent.min_version", "agent.visitors", "agent.max_visitors")


def enabled(config: Mapping[str, Any]) -> bool:
    """Whether agent connections are on in ``config`` (the configuration of the application being built). Anything but a
    true boolean, a missing key included, is off."""
    from annzarro.server.policy import config_lookup
    found, raw = config_lookup(config, YAML)
    return bool(found and raw is True)


def turned_off(config: Mapping[str, Any]) -> bool:
    """Whether an administrator has agents turned off now, read anew, also within one request. A file that does not say clearly that they are on, or that
    cannot be read, is off."""
    from annzarro.server.admin import overlay
    from annzarro.server.policy import config_lookup
    layer = overlay.read_now(config)
    if layer is None:
        return True
    found, locked = config_lookup(config, "policy.locked")
    return layer.get(KEY, True) is not True and not (found and isinstance(locked, (list, tuple)) and KEY in locked)


def setting(config: Mapping[str, Any], name: str) -> Any:
    """The value of agent setting ``name``: the operator's, when it is valid, else the key's default."""
    from annzarro.server.policy import REGISTRY, config_lookup
    key = REGISTRY.get(name)
    found, raw = config_lookup(config, key.config_path)
    if found and raw is not None:
        try:
            value = key.type.validate(raw)
            if name == "agent.public_url" and value and not _plain_url(value):
                raise PolicyValueError("bad_type", "expected an http(s) address without a user name, password, query or fragment")
            return value
        except PolicyValueError as exc:
            logger.warning("%s is ignored: %s; the default %r applies.", name, exc, key.default_value(dict(config)))
    return key.default_value(dict(config))


#: ``ANNZARRO_AGENT_*`` variables that are the bridge's own and name no key
_NOT_KEYS = ("ANNZARRO_AGENT_HOME",)


def unknown_keys(config: Mapping[str, Any]) -> list:
    """One sentence for each key under ``agent.`` that AnnZarro does not know, from the configuration or from an ``ANNZARRO_AGENT_*``
    variable. Looked at with agents off too: a mistyped ``agent.connections`` is why they are off."""
    from annzarro.server.policy import config_lookup
    known = {name.split(".", 1)[1] for name in (KEY, *SETTINGS)}
    section = config_lookup(config, "agent")[1]     # a server's flat configuration holds the section in its tree only
    found = [f"agent.{name}" for name in sorted(map(str, section)) if name not in known] if isinstance(section, Mapping) else []
    found += [name for name in sorted(os.environ) if name.startswith("ANNZARRO_AGENT_") and name not in _NOT_KEYS
              and name[len("ANNZARRO_AGENT_"):].lower() not in known]
    return [f"Unknown setting {name}: it is ignored (the agent.* settings are listed under Agent connections in the configuration "
            "reference)." for name in found]


def lifetime_problems(config: Mapping[str, Any]) -> list:
    """Why the lifetimes of an unlocked page do not allow a start, one sentence each. Unlike a bad value of another
    ``agent.*`` key, which is ignored with a warning, these stop it: a lifetime an administrator meant to shorten must not silently
    stay long."""
    from annzarro.server.policy import REGISTRY, config_lookup
    if not enabled(config):
        return []
    problems, values = [], []
    absolute, idle = "agent.owner_max_age_h", "agent.owner_idle_h"
    for name in (absolute, idle):
        key = REGISTRY.get(name)
        found, raw = config_lookup(config, key.config_path)
        try:
            values.append(key.type.validate(raw) if found and raw is not None else key.default_value(dict(config)))
        except PolicyValueError:
            problems.append(f"{name} must be a whole number of hours from {key.type.min} to {key.type.max}, not {raw!r}")
    if len(values) == 2 and values[1] > values[0]:
        problems.append(f"{idle} ({values[1]}) must not be above {absolute} ({values[0]})")
    return problems


def entrance_problems(config: Mapping[str, Any]) -> list:
    """What is wrong with the settings of the entrance, one clause each. They keep agents off: a value that was meant to close something
    must not silently leave it open."""
    from annzarro.server.policy import REGISTRY, config_lookup
    expected = {"agent.entrance": "true or false", "agent.plain_http": "true or false", "agent.port": "a port from 1 to 65535, or 0",
                "agent.min_version": f"{PROTECTION_VERSION}, the only protection version this AnnZarro has"}
    problems = []
    for name, what in expected.items():
        key = REGISTRY.get(name)
        found, raw = config_lookup(config, key.config_path)
        try:
            if found and raw is not None:
                key.type.validate(raw)
        except PolicyValueError:
            problems.append(f"`{name}` must be {what}, not {raw!r}")
    return problems


def visitors_on(config: Mapping[str, Any]) -> bool:
    """Whether visitors may connect agents: the switch, on a server without sign-in."""
    return not config.get("auth_enabled", False) and setting(config, "agent.visitors")


def _plain_url(text: str) -> bool:
    from urllib.parse import urlsplit
    try:
        parts = urlsplit(text)
        return (parts.scheme in ("http", "https") and bool(parts.hostname) and not parts.username and not parts.password
                and not parts.query and not parts.fragment)
    except ValueError:
        return False
