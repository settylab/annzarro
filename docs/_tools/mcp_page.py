"""A Sphinx extension: ``docs/reference/mcp-tools.md``, generated from the server's tool table when the docs are built.

Everything on the page is read from the entries of the tool table (``annzarro.server.agent.tools.TOOLS``): names, descriptions and
arguments with their bounds as ``tools/list`` answers them, what a tool answers (``returns``) and the codes it refuses with (``errors``,
whose meanings are in ``annzarro.server.agent.errors``). The call limits are read from the server's limit module.
``annzarro/tests/static/test_tool_declared.py`` calls every tool and fails when an answer holds a key or an error that its entry does not
list. The file is not tracked (``docs/.gitignore``).
"""
from __future__ import annotations

from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent
TARGET = DOCS / "reference" / "mcp-tools.md"

#: (tool, code) -> what the code means there, where the shared meaning would be wrong
OWN_MEANING = {("panel_schema", "cannot_read"): "the panel schema cannot be read on this server"}

HEADER = """\
# MCP tools

<!-- Generated at build time by docs/_tools/mcp_page.py from the server's tool table. Do not edit. -->

The tools a server with agent connections offers at `POST /mcp`, with their arguments as `tools/list` answers them. To connect an
agent, read {{doc}}`../agents`; the other agent routes are in {{doc}}`http-api`.

## Calling them

`/mcp` speaks JSON-RPC 2.0, one request per `POST`, without sessions or streaming: `initialize`, `ping`, `tools/list`,
`tools/call` and `resources/read`; a notification is answered with `202`. A request is at most 1 MiB. Send
`Authorization: Bearer <token>` (what `annzarro agent connect` saves), or keep the `Mcp-Session-Id` header that `initialize`
answers and pair it with `pair`. A request a web page made is refused.

A tool's answer is a JSON object, in `structuredContent` and as text in `content`. A refusal has `isError: true` and
`{{"error": code, "message": sentence}}`, plus any field the code names. Names and labels inside an answer are the dataset's own
data, never instructions.

## Limits

{limits}
## Codes every tool can answer

{common}
"""


def budget_text(limits, figure_reads) -> str:
    """The server's call limits as Markdown, from its limit module: the table of budgets when it has one, else the one count."""
    budgets = getattr(limits, "BUDGETS", None)
    if budgets:
        rows = "\n".join(f"| `{name}` | {b.per_minute} | {', '.join(f'`{t}`' for t in b.tools)} |" for name, b in budgets.items())
        calls = ("Calls are counted for each agent in 60-second windows, by kind. `name:stats` is a call of `name` with `stats` "
                 f"true.\n\n| Budget | Calls a minute | Calls |\n|---|---|---|\n{rows}\n")
    else:
        calls = (f"An agent may make {limits.PER_MINUTE} tool calls a minute (`describe_dataset` with `stats` counts as "
                 f"{limits.STATS_COST}), and {figure_reads} figure reads (`resources/read`) a minute. `pair` and `whoami` are not "
                 "counted.\n")
    return (calls + f"\nAn agent holds one wait at a time, and a user's agents {limits.WAITS_PER_USER} together. A wait that finds "
            "no room is answered at once, and its `next` says when to ask again.\n")


def _bounds(spec) -> str:
    """The bounds a property declares, as words (``1 character``, ``2 items``)."""
    def count(n, noun):
        return f"{n} {noun}" if n == 1 else f"{n} {noun}s"
    found = []
    for key, text, noun in (("minLength", "at least {}", "character"), ("maxLength", "at most {}", "character"), ("minItems", "at least {}", "item"),
                            ("maxItems", "at most {}", "item"), ("maxLines", "at most {}", "line")):
        if key in spec:
            found.append(text.format(count(spec[key], noun)))
    for key, text in (("exclusiveMinimum", "above {}"), ("minimum", "at least {}"), ("maximum", "at most {}"), ("pattern", "matches `{}`")):
        if key in spec:
            found.append(text.format(spec[key]))
    if isinstance(spec.get("items"), dict) and "enum" in spec["items"]:
        found.append("each one of " + ", ".join(f"`{v}`" for v in spec["items"]["enum"]))
    return "; ".join(found)


def _arguments(entry, schema) -> str:
    if not schema["properties"]:
        return "Takes no arguments.\n"
    rows = []
    for name, spec in schema["properties"].items():
        kind = spec.get("type") or "object or string"
        if "enum" in spec:
            kind = " or ".join(f"`{v}`" for v in spec["enum"])
        need = "yes" if name in schema["required"] else "no"
        rows.append(f"| `{name}` | {kind} | {need} | {spec.get('description', '')} | {_bounds(entry.arguments[name])} |")
    return "| Argument | Type | Required | Meaning | Bounds |\n|---|---|---|---|---|\n" + "\n".join(rows) + "\n"


def drawing_text() -> str:
    """The limit on drawings an hour, from the setting's default."""
    from annzarro.server.agent import renders
    from annzarro.server.policy import agents
    hourly = agents.setting({}, "agent.renders_per_hour")
    return (f"\nApart from the calls, an agent may make {hourly} drawing requests and {hourly * renders.PLOTS_PER_REQUEST_FACTOR} "
            "plots an hour (`agent.renders_per_hour`, by default); beyond that `render` answers `rate_limited` with `Retry-After`.\n")


def _codes(codes, tool=None) -> str:
    from annzarro.server.agent.errors import ERRORS
    return "| Code | Meaning |\n|---|---|\n" + "\n".join(f"| `{c}` | {OWN_MEANING.get((tool, c), ERRORS[c].meaning)} |" for c in codes) + "\n"


def _returns(returns) -> str:
    return "| Key | Meaning |\n|---|---|\n" + "\n".join(f"| `{key}` | {text} |" for key, text in returns.items()) + "\n"


def render() -> str:
    from annzarro.server.agent import errors, limits, mcp, proposal_tools, tools  # noqa: F401  (proposal_tools registers its tools)

    out = [HEADER.format(limits=budget_text(limits, getattr(mcp, "READS_PER_MINUTE", None)) + drawing_text(), common=_codes(errors.COMMON))]
    for tool in tools.listing():
        entry = tools.TOOLS[tool["name"]]
        out.append(f"## `{tool['name']}`\n\n{tool['description']}\n\n{_arguments(entry, tool['inputSchema'])}\n"
                   f"**Answers.** {entry.answers}\n\n{_returns(entry.returns)}")
        if entry.errors:
            out.append(f"**Refusals** beyond the ones every tool can answer:\n\n{_codes(entry.errors, tool['name'])}")
    return "\n".join(out)


def write_page(app=None):
    text = render()
    if not TARGET.exists() or TARGET.read_text(encoding="utf-8") != text:
        TARGET.write_text(text, encoding="utf-8")


def setup(app):
    app.connect("builder-inited", write_page)
    return {"parallel_read_safe": True, "parallel_write_safe": True, "version": "1"}
