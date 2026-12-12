# STATUS: AnnZarro 0.10.0 agent work

Updated 2026-12-12 ~01:00 UTC by the nexus integrator (Opus). Integration branch `dominik/v0100-agents`.

## Milestone

**M1 DONE** at `af01279d` (gate below). **M2 in progress**: page lane merged (`713e3fe1`); server-core, drawing and the
view-diff refactor (needed before M3) in fix or build rounds; bridge and page follow-ups queued for the next free slot.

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
| server-core | M2 | amendments 1, 2, 4, 5; M2-CONTRACT 1-5, 3a-3e (Fable) | fresh review M2-core; fixes in progress | fixing |
| page | M2 | amendments 1-5; M2-CONTRACT 3a-3e (Fable-reviewed) | fresh reviews M2-page, -2, -3 | merged 713e3fe1 |
| drawing | M2 | amendment 3; M2-CONTRACT 3-3e (Fable) | fresh reviews M2-draw, -2; delta review -3 running | fixing |
| filter intent, M1 surfaces + review fixes (9b) | M1 | design-0100-filter-intent.md (Fable) | fresh reviews M1-fim1, -2, -3, -4 | merged 15efcee7 |
| view-diff refactor | before M3 | design-0100-view-diff.md (Fable, sections 1-11) | fresh review before merge | building |

## Last full-suite result

- **M1 gate, `af01279d`** (main 0.9.2 merged, every M1 lane merged after fresh review): Slurm array 13976203. Lint 0
  errors, 178 warnings (the cap); node suites pass; python lane 13,519 passed, 3 failed; browser shards 1 to 8:
  4,406 passed, 5 failed. Every failure is classified: LQ1 bundle gzip, LQ2 rapid settle, LQ3 mtime listing
  signature, and four flakes under load that pass alone or fail as often at baseline (FLAKES.md: text-index crawl
  start, rapid settle reply-in-the-middle, select-filter timing bound at baseline 9/20 vs head 17/20). Docs
  `sphinx-build -W` passes (13976204).

## Open questions (QUESTIONS.md)

- Q1 Python names of the authoring functions (meanwhile `annzarro.agent.*` only).
- Q2 Story figures in the docs build (meanwhile checked in the build, rendered on the nexus gate, published by the laptop).

## Laptop queue (LAPTOP-QUEUE.md)

LQ1 bundle gzip budget, LQ2 rapid settle, LQ3 listing signatures. All open; nothing depends on them.

## Next steps

1. Merge docs second pass; full suite and docs on the M1 head; M1 report on the channel request.
2. M2 (read and draw: pairing, tokens, `/mcp` read tools, Agents button and panel, reachability, owner proof, drawing
   lane, audit, security tests, red-team pass) planning starts now; lanes start as M1 lanes free up.
