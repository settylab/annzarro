"""A Sphinx extension: ``docs/reference/mcp-tools.md``, generated from the server's tool table when the docs are built.

Names, descriptions and arguments are what ``tools/list`` answers (``annzarro.server.agent.tools.listing``), and the call limits are
read from the server's own limit module. What a tool answers and the codes it refuses with are written here, in ``TOOL_NOTES``;
``annzarro/tests/server/test_docs_mcp.py`` calls every tool and fails when an answer holds a field or an error that is not listed,
and when a tool has no notes. The file is not tracked (``docs/.gitignore``).
"""
from __future__ import annotations

from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent
TARGET = DOCS / "reference" / "mcp-tools.md"

#: Codes any tool but ``pair`` can answer (``pair`` needs no grant)
COMMON_ERRORS = ("unauthorized", "not_allowed", "paused", "rate_limited", "bad_arguments", "unknown_tool", "failed")

ERRORS = {
    "unauthorized": "no paired session or token, or one that has ended. Answered as HTTP 401, not as a tool result",
    "not_allowed": "the user has not pressed **Allow** yet",
    "paused": "the user paused this agent, or all agents. Wait; do not retry in a loop",
    "rate_limited": "a call limit (below). HTTP 429 with `Retry-After`",
    "bad_arguments": "an argument is missing, unknown or of the wrong type",
    "unknown_tool": "no tool of that name",
    "failed": "the tool failed; the message names the kind of error and nothing of the dataset",
    "name_required": "`name` is empty",
    "session_required": "the request carried no `Mcp-Session-Id`; call `initialize` first",
    "already_paired": "this session is paired",
    "invalid_code": "the code is wrong, used or older than ten minutes",
    "too_many_agents": "the user has as many agents as are allowed",
    "not_in_scope": "the dataset is not one this agent was given (or, for `get_view`, the user did not let it see the view)",
    "dataset_not_in_grant": "the dataset is not one this agent was given",
    "cannot_read": "the dataset cannot be read",
    "cannot_check": "the panel set or the dataset cannot be read",
    "unknown_panel_type": "no panel type of that name; `panel_types` lists them",
    "set_not_found": "the dataset stores no set of that name; `sets` lists the ones it has",
    "source_refused": "`set` is an address or a path; only a document or the name of a stored set is accepted",
    "bad_set": "the panel set or the dataset cannot be read",
    "not_available": "this server cannot draw",
    "not_found": "no such drawing or proposal of this agent",
    "images_off": "the user turned drawings of this dataset off",
    "images_not_offered": "the server does not let agents receive drawings",
    "values_scope_needed": "SVG needs the Values scope, which the user has not given",
    "too_many_requests": "one drawing is running and one is waiting",
    "too_many_plots": "more than 12 plots",
    "no_plots": "the set opens no plot",
    "unknown_panel": "`panels` names something that is not a plot of the set",
    "bad_panels": "`panels` is not a list of panel ids",
    "bad_purpose": "`purpose` is not `figure` or `check`",
    "bad_formats": "`formats` holds something else than the formats offered",
    "bad_width": "`width` is out of range",
    "bad_height": "`height` is out of range",
    "bad_scale": "`scale` is out of range",
    "text_required": "`description` or `reason` is empty",
    "text_too_long": "`description` or `reason` is too long",
    "check_failed": "the set has errors; `findings` lists them and nothing is kept",
    "legacy_panels_refused": "write panels under `view.layout`",
    "render_mismatch": "the drawing named by `render` does not show this set; `failed` says which way",
    "being_reviewed": "the user is looking at this agent's pending proposal",
    "too_many_pending": "too many proposals wait for the user",
    "store_full": "the store of proposals is full",
}

#: (tool, code) -> what the code means there, where the shared meaning would be wrong
OWN_MEANING = {("panel_schema", "cannot_read"): "the panel schema cannot be read on this server"}

_SCOPE = ("not_in_scope",)
_DRAW = ("not_in_scope", "not_found")
_PROPOSAL = ("not_found", "not_in_scope")
_RENDER = ("id", "grant", "agent", "dataset", "status", "status_why", "why", "purpose", "reason", "panels", "done", "ok", "total",
           "current", "created", "formats", "next")
_PROPOSED = ("proposal", "dataset", "mode", "status", "created", "expires", "sha256", "reviewing", "decided", "applied", "why",
             "result", "next")

#: tool -> (fields of the answer, what they say, codes it refuses with beyond COMMON_ERRORS)
TOOL_NOTES = {
    "pair": (("grant", "status", "note", "transport", "transport_note"),
             "The grant's id and `pending`: the user must still allow it. `transport` says how the request came (`https`, `loopback` "
             "or `http`); over plain HTTP `transport_note` is one sentence for the user about the shorter lifetime.",
             ("name_required", "session_required", "already_paired", "invalid_code", "too_many_agents")),
    "whoami": (("grant", "name", "status", "paused", "datasets", "see_view", "scopes", "level", "max_level", "expires", "limits"),
               "Who the token is, whether it is allowed and not paused, the datasets by name, what each lets it do, and when it ends. "
               "`limits`, where the server reports it, is the calls a minute it allows.",
               ()),
    "describe_dataset": (("dataset", "format", "n_obs", "n_vars", "X", "raw", "layers", "obs", "var", "obsm", "varm", "obsp", "varp",
                          "uns", "panel_sets", "about_present", "free_text", "caps", "capped", "limits", "stats"),
                         "The document `annzarro store describe --json` prints, without any path.", _SCOPE + ("cannot_read",)),
    "panel_schema": (("panelTypes", "commonKeys", "vocabulary", "dataRef", "document", "tileIds", "limits", "schema", "slots", "sources", "reservedTypes", "_comment"),
                     "The document `annzarro panel-sets schema [TYPE] --json` prints.", ("unknown_panel_type", "cannot_read")),
    "list_panel_sets": (("sets",), "One entry for each set stored in the dataset.", _SCOPE + ("cannot_read",)),
    "check_panel_set": (("ok", "strict", "counts", "set", "tiers", "findings", "dataset"),
                        "The document `annzarro panel-sets check --json` prints, findings with errors first.",
                        _SCOPE + ("set_not_found", "source_refused", "cannot_check")),
    "get_view": (("dataset", "age_s", "view", "panels", "dormant", "note"),
                 "The newest view of a dataset this agent holds; `dataset` is null until the page has sent one.", _SCOPE),
    "render": (_RENDER + ("findings",),
               "The queued request: `id` and `status`. A set with errors answers `status: invalid` with `findings` and queues nothing.",
               _DRAW + ("dataset_not_in_grant", "set_not_found", "source_refused", "bad_set", "not_available", "images_not_offered",
                        "values_scope_needed", "too_many_requests", "too_many_plots", "no_plots", "unknown_panel", "bad_panels",
                        "bad_purpose", "bad_formats", "bad_width", "bad_height", "bad_scale")),
    "get_render": (_RENDER + ("results", "layout"),
                   "The request's state and, once drawn, `results`: for each plot its title, whether it drew, its notices and image "
                   "references (`annzarro-render://…`, read with `resources/read`). A `check` drawing also attaches the images.",
                   _DRAW + ("images_off", "images_not_offered", "values_scope_needed")),
    "wait_for_render": (_RENDER + ("results", "layout"),
                        "What `get_render` answers, after waiting up to 25 seconds for the request to change or end.",
                        _DRAW + ("images_off", "images_not_offered", "values_scope_needed")),
    "cancel_render": (_RENDER, "The request as it stands after the cancel.", _DRAW),
    "propose_view": (("proposal", "status", "sha256", "expires", "findings", "replaces", "next"),
                     "The new proposal, pending. `findings` holds warnings and notes; `replaces` names the proposal it superseded.",
                     _SCOPE + ("set_not_found", "source_refused", "cannot_check", "text_required", "text_too_long", "check_failed",
                               "legacy_panels_refused", "render_mismatch", "being_reviewed", "too_many_pending", "store_full")),
    "get_proposal": (_PROPOSED, "`status` (pending, accepted, declined, expired, superseded or withdrawn), whether the user is "
                                "looking, and what the page reported.", _PROPOSAL),
    "wait_for_decision": (_PROPOSED, "What `get_proposal` answers, after waiting up to 25 seconds for a change.", _PROPOSAL),
    "withdraw_proposal": (("proposal", "status"), "The proposal and its state now.", _PROPOSAL),
}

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


def _arguments(schema) -> str:
    if not schema["properties"]:
        return "Takes no arguments.\n"
    rows = []
    for name, spec in schema["properties"].items():
        kind = spec.get("type") or "object or string"
        if "enum" in spec:
            kind = " or ".join(f"`{v}`" for v in spec["enum"])
        need = "yes" if name in schema["required"] else "no"
        rows.append(f"| `{name}` | {kind} | {need} | {spec.get('description', '')} |")
    return "| Argument | Type | Required | Meaning |\n|---|---|---|---|\n" + "\n".join(rows) + "\n"


def drawing_text() -> str:
    """The limit on drawings an hour, from the setting's default."""
    from annzarro.server.agent import renders
    from annzarro.server.policy import agents
    hourly = agents.setting({}, "agent.renders_per_hour")
    return (f"\nApart from the calls, an agent may make {hourly} drawing requests and {hourly * renders.PLOTS_PER_REQUEST_FACTOR} "
            "plots an hour (`agent.renders_per_hour`, by default); beyond that `render` answers `rate_limited` with `Retry-After`.\n")


def _codes(codes, tool=None) -> str:
    return "| Code | Meaning |\n|---|---|\n" + "\n".join(f"| `{c}` | {OWN_MEANING.get((tool, c), ERRORS[c])} |" for c in codes) + "\n"


def render() -> str:
    from annzarro.server.agent import limits, mcp, proposal_tools, tools  # noqa: F401  (proposal_tools registers its tools)

    out = [HEADER.format(limits=budget_text(limits, getattr(mcp, "READS_PER_MINUTE", None)) + drawing_text(), common=_codes(COMMON_ERRORS))]
    for tool in tools.listing():
        fields, meaning, errors = TOOL_NOTES[tool["name"]]
        out.append(f"## `{tool['name']}`\n\n{tool['description']}\n\n{_arguments(tool['inputSchema'])}\n"
                   f"**Answers.** {meaning} Fields: {', '.join(f'`{f}`' for f in fields)}.\n")
        if errors:
            out.append(f"**Refusals** beyond the ones every tool can answer:\n\n{_codes(errors, tool['name'])}")
    return "\n".join(out)


def write_page(app=None):
    text = render()
    if not TARGET.exists() or TARGET.read_text(encoding="utf-8") != text:
        TARGET.write_text(text, encoding="utf-8")


def setup(app):
    app.connect("builder-inited", write_page)
    return {"parallel_read_safe": True, "parallel_write_safe": True, "version": "1"}
