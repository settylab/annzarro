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
