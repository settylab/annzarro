# STATUS: AnnZarro 0.10.0 agent work

Updated 2026-12-12 ~05:30 UTC by the nexus integrator (Opus). Integration branch `dominik/v0100-agents`.

## Milestone

**M1: content merged; main 0.9.2 merged (6f863488); M1 closes after the fresh reviews, their fixes, the filter-intent changes and a green full suite.** M2: four lanes in flight (bridge merged).

## Working principles (HANDOVER 9a), applied from 2026-12-12

Until 2026-12-12 ~05:00 UTC no Fable agent was used: the designs and amendments 1 to 4 came from the laptop; the M2
contract and the gap decisions in DECISIONS.md were written by the Opus integrator; each lane was reviewed only by the
integrator before merging. From now: the Fable design agent `annz-v0100-design` writes designs and design gaps (first:
the filter-intent design, a review and take-over of M2-CONTRACT.md, a review of DECISIONS.md); a fresh reviewer agent
reviews every lane before it merges (M1's merged lanes are being reviewed retroactively, before M1 is called done);
a Fable red-team pass reviews M2's security before M2 ends.

## Lanes: design, review, result

| Lane | Milestone | Design doc | Review | Result |
|---|---|---|---|---|
| describe → hand-off (C, E) | M1 | design-092-agents 1c, 1e (laptop) | integrator; fresh review M1-r2 running | merged |
| render: `run()`, inspect, render_check (D, A3) | M1 | design 1d, amendment 3 "One driver" (laptop) | integrator; fresh review M1-r1 running | merged |
| diff + cards + policy key | M1 | amendment 1 "Preview", amendment 4 "Off means absent" (laptop) | integrator; M1-r2 running | merged |
| schema → check (A, B) | M1 | design 1a, 1b (laptop) | integrator; M1-r1 running | merged |
| docs, first and second pass (F) | M1 | design Part 3 (laptop) | integrator; M1-r2 running | merged |
| check-render, parity class S | M1 | design 1b, 1d, Part 4 (laptop) | integrator; M1-r1 running | merged |
| dedupe + set cards | M1 | design 1a "nothing typed twice" (laptop) | integrator; M1-r1 running | merged |
| ratchets (integration fix) | M1 | none needed (static ratchets) | integrator; M1-r1 running | merged |
| render fix (hand-written sets; 0.9.1 bug) | M1 | none needed (bug fix, test-first) | integrator; M1-r1 running | merged |
| bridge (`agent check / connect / unlock`, `mcp --connect`) | M2 | amendments 2, 4; M2-CONTRACT 4a, 6 (integrator) | integrator; M1-r2 covers it; Fable contract review running | merged |
| server-core | M2 | amendments 1, 2, 4; M2-CONTRACT 1-5 (integrator, Fable review running) | fresh review before merge | building |
| page | M2 | amendments 1, 2, 3, 4; M2-CONTRACT 3a, 7 | fresh review before merge | building |
| drawing | M2 | amendment 3; M2-CONTRACT 3, 3a, 5 | fresh review before merge | building |
| filter intent across agent tools (9b) | M1-M3 | design-0100-filter-intent.md (Fable, being written) | fresh review before merge | design |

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
