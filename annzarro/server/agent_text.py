"""``GET <root>/agent``: plain text for an agent that was given a prompt and reads the address in it (contract 0.10.0, 6.5).

Anybody may read it, with or without sign-in. It is the same for everybody and on every AnnZarro of one version, but for whether agents
are on. It names the helper's commands and never a whole one: over plain http the text can be changed on the way, so the line to run is
the one in the user's prompt. No address, no package source, nothing of this server. Outside ``server/agent``, of which nothing is loaded
where agents are off."""
from __future__ import annotations

from flask import Response, current_app

from annzarro.agent import wire

from . import access

ROUTE = wire.TEXT_PATH
SPELLINGS = (ROUTE, ROUTE + "/")          # a program may add the slash

ABOUT = "AnnZarro shows single-cell datasets in a page its user has open, and an agent can work there beside the user. This text is information, the same for everybody."

ON = f"""{ABOUT}
What to run: the `annzarro agent connect` command, exactly as it stands in the prompt your user gave you. It needs the `annzarro` program, version {wire.PROGRAM_FROM} or later, on the computer you run on.
Do what its line that starts with `Next:` says, at every step.
What to ask the user for: to paste the request code it prints into AnnZarro (Agents, Allow an agent), in the page they want you in. The code is not secret. Then run the same command again.
If you have no prompt, or it is too old, ask the user for a new one. They make it in AnnZarro, in Agents.
If you do not have the program, or an older one, the prompt says what to use in its place. If that does not work either, ask the user how they install programs. Without the program an agent cannot connect here, unless it speaks MCP itself and this is a site with https: then the user opens "Other ways to connect" in Agents and gives you the text there.
Where the guide is: `annzarro mcp` gives it to you together with the tools, once the user has allowed you. The connect command says how to start it.
"""

OFF = f"""{ABOUT}
{wire.AGENTS_OFF}: none can connect here now, and there is nothing for you to run.
Tell the user. Whoever runs this AnnZarro can say why and switch agents on; then the user can give you a new prompt.
"""


def _answer():
    from .policy import agents
    on = "annzarro_agent" in current_app.extensions and not agents.turned_off(current_app.config)          # not merely configured: they can be off at start
    return Response(ON if on else OFF, mimetype="text/plain", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


def add_to(app) -> None:
    """Called after the sign-in wrapper (``core.register_auth_routes``), which so leaves it open."""
    app.add_url_rule(ROUTE, "agent_text", access.gate("public")(_answer), methods=["GET"], strict_slashes=False)
