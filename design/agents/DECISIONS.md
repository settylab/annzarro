# Decisions (nexus integrator, AnnZarro 0.10.0 agent work)

One entry per decision: what, why, alternative. "Provisional" entries are the design's recommended answer to an open
operator question (HANDOVER section 4); the operator confirms them at release validation.

## Provisional answers to open operator questions

| Q | Taken | Source / why |
|---|---|---|
| A1 Q1 hold the channel for later | settled by the milestone order (M1 tools, M2 read and draw, M3 propose) | HANDOVER section 4 |
| A1 Q2 polling as the push | provisional, yes: 2 s while an agent is active; long poll only if measured too slow | recommended |
| A1 Q3 two confirmations for pairing | provisional, yes | recommended |
| A1 Q4 structure and statistics, no values | provisional, yes; scopes refined by amendment 3 (Structure, Images, Values) | recommended + A3 |
| A1 Q5 view upload for get_view behind a tick, off by default | provisional, yes | recommended |
| A1 Q6 no save tool | provisional, yes | recommended |
| A1 Q7 server rendering | replaced by amendment 3: no server rendering, no setting | operator decision |
| A1 Q8 levels above Ask end with the tab; servers cap at Ask | provisional, yes | recommended |
| A1 Q9 no connections without login beyond loopback | replaced by amendment 4: a signed-in user or owner proof; loopback never counts | operator decision |
| A1 Q10 guides wait for the accessibility layer and never click | provisional, yes (M4) | recommended |
| A1 Q11 button name | provisional, **Agents**, icon alone on narrow windows | recommended |
| A1 Q12 token lifetime | provisional, 30 days, 7 days unused; admin may shorten | recommended |
| A2 Q1 ask at most two questions rather than guess | provisional, yes | recommended |
| A2 Q2 machine name only where /status shows it | provisional, yes | recommended |
| A2 Q3 SOCKS through an optional extra | provisional, yes | recommended |
| A2 Q4 no --insecure ever; pin or CA file only | provisional, yes | recommended + HANDOVER section 5 |
| A2 Q5 hello answers everywhere | replaced by amendment 4 "off means absent": no hello when agents are off | operator decision |
| Original Q2 command names | provisional, `store describe`, `panel-sets schema / check / link / save / open` | recommended |
| Original Q3 `panel-sets save` ignores `dataset.panel_sets.write` | provisional, yes (owner of the file, as `store annotate`) | recommended |
| Original Q4 `description` on the panel set (2,000 chars) | provisional, yes | recommended; A1 makes it part of proposals |
| Original Q5 plot/table defaults from descriptors | provisional, yes | recommended |
| Original Q6 tile screenshots for check | provisional, yes | recommended |
| Original Q9 docs publish llms.txt and Markdown copies | provisional, yes | recommended |

## Implementation decisions

- 2026-12-11 **M1 lane split.** What: four implementer lanes (schema, describe+hand-off, render+run(), diff+cards+policy),
  then check (needs the schema file) and docs (needs all). Why: the design's own dependency note (C and A at once, B
  needs A, D independent, E needs nothing, F needs all) and file ownership that keeps merge conflicts small.
  Alternative: one lane per design letter A to F plus G/H (eight lanes), rejected for the 3 to 4 implementer budget.
- 2026-12-11 **M1 policy keys.** What: M1 declares only `agent.connections` (default off, nothing behind it) and
  the route-reach test skeleton; the other `agent.*` keys are declared with the milestone that gives them behaviour.
  Why: off means absent, and a Settings row with no effect is a user-visible setting the design does not ask for in
  M1. Alternative: declare every key named in amendments 1 to 4 now (rejected: shows dead settings for months).
- 2026-12-11 **`description` and the cards go with view-diff.** What: the `description` field on the set and its
  three cards are built in the same lane as `view-diff.js` and "what will change". Why: both edit the Open link… and
  Load cards. Alternative: with link/save/open (rejected: two lanes in the same card files).
- 2026-12-11 **Test gate on the nexus.** What: `scripts/gate.py` is not run as-is; the Slurm job runs the same
  commands from a `git archive` of a commit: full suite = python lane (`pytest -n 5 annzarro/tests --ignore browser`,
  lint under `ANNZARRO_REQUIRE_LINT=1`, `npm test`) plus eight browser shards (`--shard i/8`); per change = the
  touched tests at `-n 2 --dist loadfile`. Why: CI's full-suite job split, but sharded wider for Slurm. Alternative:
  `gate.py L3` on one node (rejected: hours on one node).
- 2026-12-11 **describe: `matrix_kind` from metadata only** (integer dtype, layer name, `uns/log1p`), saying what it
  rests on. Why: the sampled-value classifier reads the matrix, which describe must not. Alternative: sample values
  (rejected: breaks "metadata only").
- 2026-12-11 **describe: "Load all?" threshold reported as decided in the browser** (`limits.load_all_prompt` says so;
  `limits.memory_guard` gives `ui.memory.enforce`). Why: the threshold is computed from free memory in the page, there
  is no server number to report. Alternative: invent a nominal number (rejected: misleading).
- 2026-12-11 **open: a running server is used only when `/api/v1/health` answers on the configured loopback port and
  the configured `server.data_dir` holds the dataset**; otherwise a server is started on 127.0.0.1 with the dataset's
  folder as data directory and its own state directory `<state>/hand-off`. Why: the design's rule, made checkable.
  Alternative: scan ports for any AnnZarro (rejected: could hand the link to another user's server on a shared host).
- 2026-12-11 **link and save pass the set through `clean_set`**, so a store path in a set never reaches a link.
- 2026-12-11 **`annzarro.agent` loads lazily** (`_LAZY` map). The public Python names are parked (QUESTIONS.md Q1);
  meanwhile they live in `annzarro.agent` only and are not re-exported from `annzarro`.
- 2026-12-11 **render: `export` runs on `annzarroHeadless.run()`**; `tests/headless/test_export_flow.py`'s FakeDriver
  double gained a `run()` that replays the old loop through the double's own calls. No assertion changed. Why: the
  loop moved into the page, so a double of the driver must provide it. Alternative: delete the test (rejected).
- 2026-12-11 **docs: own Sphinx extension for the Markdown copies and `llms.txt`** (`docs/_tools/md_build.py`). Why:
  no Markdown builder is in the pinned toolchain, and a new unpinned docs dependency is avoidable. Alternative:
  `sphinx-markdown-builder` (rejected: new dependency).
- 2026-12-11 **docs: command outputs on the agents page are produced at build time against the repo's fixture store**
  (`agent-command` directive). Why: the 5 GB demonstration store is not available to a docs build. Stories are still
  written for the demonstration store and were exported on it (Slurm). Alternative: download the demo store in the
  build (rejected: size, build time).
- 2026-12-11 **docs: `:stub:` blocks** for `schema`, `check` and `check --render` on the agents page until those lanes
  land; all stubs are removed before M1 is called done.
