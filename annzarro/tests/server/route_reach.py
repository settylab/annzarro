"""Which routes of the application are the agent interface and which are the rest (design 0.10.0, amendment 1, "What a token reaches").

The rule M2 asserts: a token reaches only ``/mcp``, and the agent blueprint ignores cookies while the rest of the app ignores bearer
tokens. This module is the classification both directions stand on, written in M1 so that the walk over the URL map exists before
there is anything to find in it.

Classification, by the rule itself and nothing else (never by guessing from a name):

* **agent**: the rule is ``/mcp`` or below it, or the endpoint belongs to the blueprint named ``agent`` (``agent.<view>``). M2 adds the
  pairing and owner-proof routes it builds to the agent blueprint, so they are classified by their endpoint without a change here.
* **rest**: every other rule: the page, ``/api/v1/*``, ``/admin``, the static files.

Every rule is exactly one of the two.
"""
import re

#: The one address a token may reach.
AGENT_PREFIX = "/mcp"
#: The blueprint the agent routes live in (M2).
AGENT_BLUEPRINT = "agent"


def classify(rule) -> str:
    """``"agent"`` or ``"rest"`` for a werkzeug rule (anything with ``.rule`` and ``.endpoint``)."""
    path = rule.rule
    if path == AGENT_PREFIX or path.startswith(AGENT_PREFIX + "/"):
        return "agent"
    if rule.endpoint.split(".", 1)[0] == AGENT_BLUEPRINT and "." in rule.endpoint:
        return "agent"
    return "rest"


def rules_of(app, kind):
    return [r for r in app.url_map.iter_rules() if classify(r) == kind]


def agent_rules(app):
    return rules_of(app, "agent")


def rest_rules(app):
    return rules_of(app, "rest")


def concrete(rule) -> str:
    """The rule's path with every converter given a value (``x``)."""
    return re.sub(r"<[^>]+>", "x", rule.rule)


def guard_kind(app, rule):
    """Which guard wraps the view of an agent rule: ``page``, ``agent``, ``open`` or ``proof``; None when it has none."""
    from annzarro.server.agent.guard import guard_of
    return guard_of(app.view_functions[rule.endpoint])
