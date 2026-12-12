# STATUS: AnnZarro 0.10.0 agent work

Updated 2026-12-11 (evening) by the nexus integrator (Opus). Integration branch `dominik/v0100-agents`.

## Milestone

**M1: content complete except the docs second pass (in flight); M1 full-suite gate pending.** M2 to M4 not started.

## Lanes (M1)

| Lane | Branch | State |
|---|---|---|
| describe → hand-off (C, E) | `nexus/v0100-describe`, `nexus/v0100-handoff` | merged |
| render (amendment 3 `run()`, D) | `nexus/v0100-render` | merged |
| diff + cards + policy | `nexus/v0100-diff` | merged |
| schema → check (A, B) | `nexus/v0100-schema`, `nexus/v0100-check` | merged |
| docs, first pass (F) | `nexus/v0100-docs` | merged |
| check-render (`check --render`, walker-vs-page parity; parity class S closed) | `nexus/v0100-check-render` | merged |
| dedupe + set cards (no constant typed twice; "sets in this dataset" cards) | `nexus/v0100-dedupe` | merged |
| ratchets (integration fix) | `nexus/v0100-ratchets` | merged |
| docs, second pass (generated format reference, stubs, stories checked and rendered) | `nexus/v0100-docs2` | in flight |

Integration fixes by the integrator: the headless driver's binding thread caught `BaseException` (test_cancel audit);
`panel-sets check` and its tests disabled logging process-wide (broke five server logging tests in the same worker;
fail-before Slurm 13970263, pass-after 13970264); the schema corpus count now includes the five stories.

## Last full-suite result

- `7a8a96de` (Slurm array 13969604): lint 177 warnings (cap 178), node suites pass; python lane 13,258 passed, 9 failed
  (5 = the logging regression since fixed in 7542676f; the rest known, below); browser shards 1 to 8: 4,385 passed,
  3 failed (all known).
- Known on the nexus, not caused by the agent work (all fail at baseline 687ad2ce too): LQ1 bundle gzip (zlib-ng), LQ2
  `test_rapid_settle` large-three_plots_in_turn, LQ3 mtime listing signatures; load flakes in FLAKES.md.
- Docs: `sphinx-build -W` passes on 7a8a96de (13969605).
- Next full suite: on the pushed head (this commit), running.

## Open questions (QUESTIONS.md)

- Q1 Python names of the authoring functions (meanwhile `annzarro.agent.*` only).
- Q2 Story figures in the docs build (meanwhile checked in the build, rendered on the nexus gate, published by the laptop).

## Laptop queue (LAPTOP-QUEUE.md)

LQ1 bundle gzip budget, LQ2 rapid settle, LQ3 listing signatures. All open; nothing depends on them.

## Next steps

1. Merge docs second pass; full suite and docs on the M1 head; M1 report on the channel request.
2. M2 (read and draw: pairing, tokens, `/mcp` read tools, Agents button and panel, reachability, owner proof, drawing
   lane, audit, security tests, red-team pass) planning starts now; lanes start as M1 lanes free up.
