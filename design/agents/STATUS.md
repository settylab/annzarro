# STATUS: AnnZarro 0.10.0 agent work

Updated 2026-12-12 ~12:30 UTC by the nexus integrator (Opus). Integration branch `dominik/v0100-agents` (LOCAL ahead of origin; see below).

## Milestone

**M1 DONE** (`af01279d`). **M2: all lanes merged and the red-team findings fixed; held LOCAL.** A red-team pass found
holes in the agent channel and two in released 0.9.3; the 0.9.x patch and the 0.10 fixes are built and fresh-reviewed,
and nothing about them is pushed until the operator releases the patch (the tests describe the holes). M2 closes with
that push and the M2 report. M3 not started.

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

- **0.10 integration with the red-team fixes, `17f6739f` (local)**: Slurm array 13987674. Lint 177 (cap 178); node
  suites pass; python 14,876 passed, 3 failed; browser shards 1 to 8 all pass but 5. Every failure classified: LQ1
  bundle gzip, LQ2 three plots in turn, LQ3 mtime listing signatures (2), flakes `split_motion[h]` and
  `test_site_admin_page[webkit]` (FLAKES.md). Real-route view test 10/10 (13984627). Docs pass (13984626).
- **M1 gate, `af01279d`**: see the M1 report.

## Open questions (QUESTIONS.md)

- Q1 Python names of the authoring functions (meanwhile `annzarro.agent.*` only).
- Q2 Story figures in the docs build (meanwhile checked in the build, rendered on the nexus gate, published by the laptop).

## Laptop queue (LAPTOP-QUEUE.md)

LQ1 bundle gzip budget, LQ2 rapid settle, LQ3 listing signatures. All open; nothing depends on them.

## Next steps

1. Merge docs second pass; full suite and docs on the M1 head; M1 report on the channel request.
2. M2 (read and draw: pairing, tokens, `/mcp` read tools, Agents button and panel, reachability, owner proof, drawing
   lane, audit, security tests, red-team pass) planning starts now; lanes start as M1 lanes free up.
