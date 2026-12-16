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
- **M3b plot specification** designed 2026-12-15 (`design-0100-plot-spec.md`, section 11 for the numbers, Q27; amended
  from the one-source design). Plan: `M3B-PLAN.md`, fifteen lanes, about 21 agent-days. Lanes 1 to 7 (reference
  functions, cases, graph, request vectors, export skeleton) started 2026-12-15 on the operator's go-ahead to broaden;
  lanes 8 to 15 wait for the one-source lanes B and D. Q25 to Q31 answered as recommended except Q27; Q32 to Q39 open,
  each lane naming the question that would change it.
- **One source of truth** (operator requirement 2026-12-15, `design-0100-one-source.md`, 14.5 agent-days; first in the
  operator's order of the same day): lane A merged (`0ae300dd4`: Cell-Gene counted as a plot by `render`, the drawing
  lane's real types and threshold, check 11). Lane H (docs, check 12) merged (`309718844`). B, C, D, E, F and G running on the
  recommended answers of Q40 to Q47 (G on Q45 (a); its merge waits if the operator answers (b)). The `.h5ad` external-link setting (Q23 follow-up,
  `server.follow_h5ad_external_files`, off) is merged (`59bd07866`). Deferred from lane A's reviews: a Gene Plot costed
  by cells, check 11 blind to regular expressions and longer strings, the source-type parity test compares counts,
  the Cell-Gene tile height measured on a configured tile.
- **M5 simplification** (operator 2026-12-15, after the one-source work): inventory done (`design-0100-m5-inventory.md`,
  scripts in `m5-tools/`): about 2 % of the product removable, 31 slices in four waves, about 45 agent-days; waves 1
  and 2 recommended (about 13 days). Q48 to Q61 open; no code before the operator and the laptop agree the slice plan.
- **M4** not started; the operator decides after M5 (may move past 0.10.0).

## Working principles (HANDOVER 9a)

Fable writes designs and design gaps; Sonnet implements to a written design; a fresh Opus reviewer reviews each lane
before it merges (a second or third round reviews each fix delta); the integrator rules where a lane's meanwhile is
fail-closed and queues the wording for the next design pass. Red-team and review write-ups stay off the repository.

## Last full-suite result

See the M2 report. Known baselines: LQ1 bundle gzip, LQ3 listing signatures (with main's
in-place-rewrite test), FLAKES.md.

## Open questions and laptop queue

QUESTIONS.md: Q1, Q2 open; Q13 meanwhile (a); Q17 to Q20 answered; Q32 to Q61 open (plot specification numbers, one source, M5). LAPTOP-QUEUE.md: LQ1 to LQ3, LQ5 to LQ10 open; LQ14 open (the plot specification review).
