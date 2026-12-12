# STATUS: AnnZarro 0.10.0 agent work

Updated 2026-12-11 by the nexus integrator (Opus). Integration branch `dominik/v0100-agents`.

## Milestone

**M1 (authoring tools, view-diff, policy key, run() in the page): started.** M2 to M4 not started.

## Lanes (M1)

| Lane | Branch | Holds (design part) | Order | State |
|---|---|---|---|---|
| schema → check | `nexus/v0100-schema`, then `nexus/v0100-check` | A: descriptors, `gen-panel-schema.mjs`, `panel-schema.json`, plot/table defaults from descriptors, `panel-sets schema`, drift and property tests; then B: `panel-sets check` tiers 0 to 2, findings, `--write`, positive and negative corpora | wave 1, then B | starting |
| describe → hand-off | `nexus/v0100-describe`, then `nexus/v0100-handoff` | C: `store describe`, `--stats`, `--gene`; then E: `panel-sets link / save / open` (`--print`) | wave 1 | starting |
| render | `nexus/v0100-render` | amendment 3 `annzarroHeadless.run()` (export moves onto it), D: `inspect()`, `check --render`, layout and tile images, coverage, notices, derived findings; `export --json` coverage | wave 1 | starting |
| diff + cards + policy | `nexus/v0100-diff` | A1: `utils/view-diff.js`, "what will change" on Open link… and Load; `description` on the set and its three cards; `agent.connections` declared (off), off-means-absent test, route-reach test skeleton | wave 1 | starting |
| docs | `nexus/v0100-docs` | F: agents page, `llms.txt`, Markdown build, five stories, generated format reference | wave 2 (needs all) | waiting |

## Last full-suite result

Baseline on `687ad2ce` (= v0.9.1 + design files): Slurm array 13965112 (python lane + 8 browser shards), running.

## Open questions

None (QUESTIONS.md).

## Laptop queue

Empty (LAPTOP-QUEUE.md).

## Next steps

1. Baseline full suite on 687ad2ce; record Linux-sensitive failures, if any, before any change lands.
2. Spawn the four wave-1 lanes; integrate each lane by merge into `dominik/v0100-agents` after review and its
   per-change Slurm run.
3. Check lane after schema; docs lane after the other lanes; M1 full suite and `sphinx-build -W`; M1 report.
