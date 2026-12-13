# STATUS: AnnZarro 0.10.0 agent work

Updated 2026-12-13 by the nexus integrator (Opus). Integration branch `dominik/v0100-agents`.

## Milestones

- **M1 DONE** (`af01279d`).
- **M2 DONE**: pairing, tokens, `/mcp` read tools, the Agents button and panel, reachability, owner proof, the
  drawing lane, audit, the security tests, a red-team pass (on Opus 5.5, Q13) and its fixes. Every high and medium
  finding is fixed, each fix fresh-reviewed. Main `5a620ea1` is merged (links followed by default, with
  `server.follow_symlinks_outside`; no library error text to clients). The not-hosted Host rule ships with 0.10.0.
  The gate on the pushed head is in the M2 report on the channel request.
- **M3 in progress** (M3-CONTRACT.md, Fable design passes 9 and 10): the propose-core, desktop and error-text lanes
  are merged after fresh reviews; the page lane is in its third review round, the levels lane (with Q17's settings and
  Q18's Host test) after it.
- **M4** not started.

## Working principles (HANDOVER 9a)

Fable writes designs and design gaps; Sonnet implements to a written design; a fresh Opus reviewer reviews each lane
before it merges (a second or third round reviews each fix delta); the integrator rules where a lane's meanwhile is
fail-closed and queues the wording for the next design pass. Red-team and review write-ups stay off the repository.

## Last full-suite result

See the M2 report. Known baselines: LQ1 bundle gzip, LQ2 three plots in turn, LQ3 listing signatures (with main's
in-place-rewrite test), FLAKES.md.

## Open questions and laptop queue

QUESTIONS.md: Q1, Q2 open; Q13 meanwhile (a); Q17 to Q20 answered. LAPTOP-QUEUE.md: LQ1 to LQ3, LQ5 to LQ10 open.
