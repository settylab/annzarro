# Parked questions (conservative option taken meanwhile)

Each: the question, why it is parked, the option taken meanwhile, what changes if answered otherwise.

## Q1 (2026-12-11, M1) Python names of the authoring functions

The original design says each command is "a Python function of the same name in `annzarro.agent` (re-exported from
`annzarro`)" but gives no names; amendment 1 names the later MCP tools `describe_dataset`, `panel_schema`,
`check_panel_set`, `share_link`, `open_for_user`, `save_in_dataset`. A public API name the design does not give is
parked (HANDOVER section 5).
**Meanwhile:** `annzarro.agent.describe_dataset`, `annzarro.agent.panel_schema`, `annzarro.agent.check_panel_set`
(MCP tool names, where they exist) and `annzarro.agent.handoff.link / save / open`; nothing is added to the top-level
`annzarro` namespace or `annzarro.__all__` (fewer public names until confirmed).
**If answered otherwise:** renames inside `annzarro.agent` plus the docs page; no data format changes.

## Q2 (2026-12-11, M1) Story figures in the docs build

Part 3 says each story "is checked and rendered in the docs build, and its `layout.png` is the figure on the page, so a
story that stops drawing breaks the build". The docs build (Read the Docs) has no browser, the repository forbids
tracked figures (`test_repo_hygiene`), and screenshots live in `settylab/annzarro-docs-assets`, which the nexus may
not push to. Parked: it touches where docs figures live and the docs-assets workflow.
**Meanwhile:** the docs build runs `check` tiers 0 to 2 on every story (a broken story fails the build); a browser test
on the nexus gate renders every story with `check --render` and fails on any panel not `ready`; a docs tool writes
the five `layout.png` files, which the laptop publishes to the docs-assets repo and pins in `docs/assets.lock`
(LAPTOP-QUEUE). The page shows the figure once it is published.
**If answered otherwise** (e.g. a browser in the docs build): move the render step into the build; the tool stays.

## Q3 (2026-12-11, M2) Page-route names the design does not give

Amendment 1 names `grants/<id>/allow | deny | revoke | level | pause`; amendment 4 names `local/hello` and `owner`.
The design's UI and flows also need: `grants/<id>/resume`, `grants/<id>/scope` (the per-dataset Images and Values
scopes of amendment 3), `pause-all` and `revoke-all` (the panel foot of amendment 1), and the two A4 requests that
carry the client's proof, named `local/unlock` (make an unlock key) and `local/connect` (start a pending grant without
a code), and `renders/<id>/consent` (records the user's Draw on amendment 3's consent card; a claim is never consent). These are page-only or proof-only routes behind the same guards; none widens what an agent can reach.
**Meanwhile:** built with these names (M2-CONTRACT.md section 3), listed in VALIDATION.md for confirmation.
**If answered otherwise:** renames of internal routes; the page and the bridge are the only callers.

## Q4 (2026-12-11, M2) `ANNZARRO_AGENT_HOME`

The bridge reads `ANNZARRO_AGENT_HOME` to move its token directory away from `~/.annzarro/agents/` (tests, and users
with a non-standard home). The design names no such variable. It does not widen what an agent reaches: the token
files keep mode 0600 and the same checks.
**Meanwhile:** kept, undocumented in user docs, listed in VALIDATION.md. **If answered otherwise:** removed; the
tests then use a temporary `HOME`.
