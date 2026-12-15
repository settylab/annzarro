# STATUS: AnnZarro 0.10.0 agent work

Updated 2026-12-15 by the nexus integrator (Opus). Integration branch `dominik/v0100-agents`.

## Milestones

- **M1 DONE** (`af01279d`).
- **M2 DONE**, confirmed by the operator on 2026-12-14 after the evaluation of 2026-12-13 and its 17 items. Item 6's design
  text follows with Q23 (a). Contents: pairing, tokens, `/mcp` read tools, the Agents button and panel, reachability, owner proof, the
  drawing lane, audit, the security tests, a red-team pass (on Opus 5.5, Q13) and its fixes. Every high and medium
  finding is fixed, each fix fresh-reviewed. Main `5a620ea1` is merged (links followed by default, with
  `server.follow_symlinks_outside`; no library error text to clients). The not-hosted Host rule ships with 0.10.0.
  The gate on the pushed head is in the M2 report on the channel request.
- **M3 in progress**, resumed 2026-12-14 after a pause from 2026-12-13 while M2 was evaluated (M3-CONTRACT.md, Fable
  design passes 9 and 10). The propose-core, desktop and error-text lanes are merged after fresh reviews. The page lane
  is in its fourth review round. The levels lane (Q17's settings, Q18's Host test) follows it. Q23 (a) is built and pushed
  (`5546e353a`, eight review rounds); the review lows and main 0.9.4 (tag merge `58640d1ad`) are merged.
- **M3b plot specification** designed 2026-12-15 (`design-0100-plot-spec.md`; operator requirement of the same day): not started.
  Two characterization tests pin today's loop checks (`21480dabe`): `check` refuses a chain through one table twice that the
  page allows, and misses a true loop through a `group-stat` filter. Q25 to Q31 open, each with a meanwhile.
  Implementation waits on the operator's review (LQ14).
- **M4** not started.

## Working principles (HANDOVER 9a)

Fable writes designs and design gaps; Sonnet implements to a written design; a fresh Opus reviewer reviews each lane
before it merges (a second or third round reviews each fix delta); the integrator rules where a lane's meanwhile is
fail-closed and queues the wording for the next design pass. Red-team and review write-ups stay off the repository.

## Last full-suite result

See the M2 report. Known baselines: LQ1 bundle gzip, LQ3 listing signatures (with main's
in-place-rewrite test), FLAKES.md.

## Open questions and laptop queue

QUESTIONS.md: Q1, Q2 open; Q13 meanwhile (a); Q17 to Q20 answered; Q25 to Q31 open (plot specification). LAPTOP-QUEUE.md: LQ1 to LQ3, LQ5 to LQ10 open; LQ14 open (the plot specification review).
