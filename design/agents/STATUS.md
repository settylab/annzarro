# STATUS: AnnZarro 0.10.0 agent work

Updated 2026-12-18 by the nexus integrator (Opus). Integration branch `dominik/v0100-agents`.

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
- **M3b plot specification** (`design-0100-plot-spec.md`, plan `M3B-PLAN.md`, fifteen lanes). Preparation lanes 1 to 7:
  graph, cases, the binning, statistics and score references and the export are merged after fresh reviews (their
  suites run at L3, DECISIONS 2026-12-15); the request vectors (lane 6) are reviewed and held for Q43. Lanes 8 (the
  builder), 9 (the page references) and 15 (check's loop finding from the element graph) are merged after fresh reviews
  (2026-12-16). Lane 12 (the export joined to the references) is merged after fresh reviews (14 rounds, `cdec15751`).
  The operator answered every question that held lanes 6, 10 and 11 on 2026-12-18 (Q32 to Q39, Q43, Q65, Q74): lane 10
  (numbers; carries lane 6; approved in round 4) merges after a merge round onto the integration head, lane 11 (the
  plot_spec tool, round 12) after its review and a join onto lane 10. Lanes 13 and 14 follow.
- **One source of truth** (`design-0100-one-source.md`): lanes A, B, C, D, E, F and H merged after fresh reviews
  (2026-12-16, `0e72bc044`): descriptors with attributes, the rules registry and `page-facts.json`, `check` reading
  the schema (new findings are warnings, Q44 (a)), tool declarations with one shape gate, the docs generated from the
  code, and checks 1 to 4, 6 and 9 to 12. Lane G (the page-server contract; Q45 (a) on 2026-12-18) has its round 3 in review, then a merge round.
  Decisions of the reviews: DECISIONS 2026-12-15 (a closed panel read through a source). Follow-ups: the Cell Count
  bins bound per mode and axis (lane C), C16, Q62 closed (main 0.9.6).
- **M5 simplification** (operator 2026-12-15, after the one-source work): inventory done (`design-0100-m5-inventory.md`,
  scripts in `m5-tools/`): about 2 % of the product removable, 31 slices in four waves, about 45 agent-days; waves 1
  and 2 recommended (about 13 days). Q48 to Q61 answered 2026-12-18 on their recommendations (Q52 the same evening: no development builds were served, so the 133 lines go once v0.8.0 and v0.9.0 corpus entries confirm no release wrote the forms); slices start in the laptop's order.
- **Main merges** (operator standing rule 2026-12-16: merge main within a day of each tag). v0.9.5 (`47a814302`) merged
  as `e8736a380`, fresh-reviewed; conflicts CHANGELOG and frontend_ratchets only; CI caught the stale schema
  (colorsPast), a check 9 confirm, 108 unlisted tests and five ceilings, all fixed. The replay of v0.9.3..v0.9.5 (54
  changes: a 5, a* 4, b 1, c 12, d 33; 17 silent-drift items, 3 fixed) and the main-first plan
  (`design-0100-main-first.md`, Q66 to Q71) are reported on the laptop requests. M5 inventory ownership recomputed
  against v0.9.5: 23 slices the laptop's, 8 mixed.
- **M4** not started; the operator decides after M5 (may move past 0.10.0).

## Working principles (HANDOVER 9a)

Fable writes designs and design gaps; Sonnet implements to a written design; a fresh Opus reviewer reviews each lane
before it merges (a second or third round reviews each fix delta); the integrator rules where a lane's meanwhile is
fail-closed and queues the wording for the next design pass. Red-team and review write-ups stay off the repository.

## Last full-suite result

See the M2 report. Known baselines: LQ1 bundle gzip, LQ3 listing signatures (with main's
in-place-rewrite test), FLAKES.md.

## Open questions and laptop queue

QUESTIONS.md: every question answered by 2026-12-18 (Q52 included). LAPTOP-QUEUE.md: LQ1 to LQ3, LQ5 to LQ10 open; LQ14 open (the plot specification review).
