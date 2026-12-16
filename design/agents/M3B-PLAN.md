# M3b: the implementation plan of the plot specification

Fable design agent, 2026-12-15. Sources: `design-0100-plot-spec.md` (the design; section 11 for the numbers),
`design-0100-one-source.md` sections 1, 5, 7, 9 and 11, QUESTIONS.md Q25 to Q39 and Q43. Read at `bcce45b2b` (the
integration branch); the rule registry was read at the rules lane's head `8ab74cf24`, which is not merged, so every
rule id, output name and `reference` name below is that head's and may change in its review. Four read-only surveys
mapped the page's math, `annzarro/core`, the reference graph and the tool and test infrastructure; lines marked * I
opened or re-checked by symbol myself, the others are the surveys' and are "to verify" by the lane that writes from
them. Nothing was run. No product code is changed here.

**The operator's rule for this plan** (2026-12-15): M3b's implementation waits until the one-source lanes B
(descriptors) and D (rules registry) are merged; its preparation may start now, and every lane not blocked on an
operator answer runs in parallel.

## 1. The plan in ten lines

1. **Fifteen lanes, about 21 agent-days** (chosen estimates): seven can start now (8 days), eight wait for B and D
   (13 days). The design's own figure is 17.5 (`design-0100-plot-spec.md` section 9); the difference is in section 7.
2. **What starts now touches no file of B or D**: reference functions for the page's menu methods (binning,
   statistics, scalings, scores) with their equality tests, the fixture store and case documents, the ordering core
   of the element graph with the page's cycle verdicts as vectors, the request vectors of Q43 (a) with their Python
   port, and the export's skeleton.
3. **No lane that starts now depends on an open question.** Q32 to Q39 change the numbers, tool and page lanes; two
   start-now lanes gain a fixture or a function if Q35 is answered (b) (section 6).
4. **The reference functions are a package**, `annzarro/agent/plotspec/reference/`, one module per family, so that
   three lanes can write them at once; its marker file is given verbatim (appendix B.0).
5. **The registry at `8ab74cf24` declares about half of the numbers of 11.1.** The numbers lane declares the rest in
   `rules.js`; the table is section 4.
6. **Vectors run both ways, by who owns the math.** The page writes vectors for page math and for its request
   mappers; Python writes them for server math (as `binning_recipe_vectors.json` already is). A reference function
   is held to the owner's vectors.
7. **Three findings change the design's words, not its shape** (section 5): a per-cell output of the tolerance class
   has no hash; the Cell Count's SD and "% of total" are not the Cell-Gene's; the page has no whole-set cycle check.
8. Critical path after B and D merge: builder (2.5 days), numbers (2.5), then the page numbers and the browser
   parity (1.5 each, in parallel): about 6.5 days of work plus reviews.
9. Each lane that can start now has a brief of at most 25 lines in appendix A.
10. The amendments `design-0100-one-source.md` section 11 owes are made in `design-0100-plot-spec.md`, each marked
    "(one-source 11)"; they are listed in section 2.

## 2. Amendments made to `design-0100-plot-spec.md`

Each is marked in that file. The first six are the "Amendments owed" paragraph of one-source section 11; the others
follow from the section the mark names.

| Where | What changed | Follows from |
|---|---|---|
| Decision 4; section 3 "Versioning" | the registry is `static/js/panels/schema/rules.js`, read through `page-facts.json` by `annzarro/agent/facts.py`; the version is the rule's and the `@rule` marker's | one-source 11 (5.1) |
| Section 3, "Rules" bullet and the example | a rule entry in an answer is the registry's entry; `code` is `<path>#<symbol>` | one-source 11 (5.1) |
| Section 4 | the aspect table's home is the descriptors' `aspects`; a missing aspect is added to the descriptor, never to a second table | one-source 11 (5.2) |
| Test 3 | no table beside the builder: check 3 (rules lane) and check 7 (M3b) | one-source 11 |
| Test 6 | checks 4 (rules lane) and 5 (M3b) | one-source 11 |
| Section 8 | a record of the survey; the source is each rule's `code` | one-source 11 |
| 11.6; decision 8 of section 11 | settled by one-source 5.3: `out(kind, {by, at})` | one-source 11 |
| Section 9 | about 2 days less: 17.5 | one-source 11 |
| Section 2, rows "A value chosen at open" and "State no document holds" | `filledAtOpen` and `notCaptured` of the descriptors | one-source 4, row P6 |
| Section 6 | a reference function's name is the rule's `reference`; marked `@rule` | one-source 5.1, 5.3 |
| Test 8 | the builder is a port bound by `request_vectors.json` | one-source 7 |
| 11.1 | the table's home is the rules' `outputs` | one-source 5.3, row P7 |
| 11.2, "Page numbers" | the keys of the `numbers` fact are the page outputs; `FACT_KEYS` is the generated `record` | one-source 5.3, row S7 |
| 11.4 | the names of numbers are the registry's output names | one-source 5.3 |

**Not made here:** the one sentence owed to M3-CONTRACT 3a and its tool tables ("shapes are declared as one-source
section 6 says") belongs with lane F (`sot-tools`), which changes those tables; this pass left M3-CONTRACT alone.

**Two amendments of this plan's own**, marked "(M3B-PLAN)" in the design. Section 6: the reference functions live in
the package `annzarro/agent/plotspec/reference/`, one module per family, not in one file, because three lanes write
them at once; the export copies whole modules. 11.3: a per-cell array of the tolerance class has no hash (section 5,
"Decided here").

## 3. The lanes

Size in agent-days (chosen estimates). "Tests" names the design's tests 1 to 11 (`design-0100-plot-spec.md` section
7) and the one-source checks 5, 7 and 8. Worktree `wt-m3b-<lane>`, branch `local/v0100-m3b-<lane>`, off the
integration head. `P/` is `annzarro/agent/plotspec/`, `T/` is `annzarro/tests/`.

### 3.1 Lanes that can start now

| # | Lane | Builds | Files | Tests | Days | Depends on | Now? |
|---|---|---|---|---|---|---|---|
| 1 | `ref-bins` | `bin_edges`, `bin_index` (five methods, the zero bin, `outside`, the counters), `subset_rows` (rank keys, parts, balance), `array_sha256` | `P/__init__.py`, `P/reference/__init__.py` (B.0), `P/reference/bins.py`, `T/agent/plotspec/test_reference_bins.py` | test 2 (fail first, one mutation per function); the server half of the equality that test 1 needs | 1 | nothing; rule names from `8ab74cf24` | **yes** |
| 2 | `ref-stats` | `group_statistic` (8), `group_scaling` (5), `row_step` (9), `count_share` (6 bases), `count_measure` | `P/reference/__init__.py` (B.0), `P/reference/stats.py`, `T/js/count-value-vectors.test.mjs`, `T/data/count_value_vectors.json`, `T/agent/plotspec/test_reference_stats.py` | test 2; the page half of test 1's equality, by vectors the page writes | 1 | nothing | **yes** |
| 3 | `ref-scores` | `gene_score` (6 methods, both down rules, controls with their seed), `resolve_genes` | `P/reference/__init__.py` (B.0), `P/reference/scores.py`, `T/agent/plotspec/test_reference_scores.py` | test 2; test 1's "Signature score" case against `annzarro/core` | 1 | nothing | **yes** |
| 4 | `cases` | the fixture store and the case documents of section 7 (nine cases, D1, and the fixtures of tests 9 and 11) | `T/agent/plotspec/__init__.py`, `T/agent/plotspec/store.py`, `T/agent/plotspec/cases.py`, `T/agent/plotspec/test_cases.py` | the corpus of tests 1, 7, 9, 10, 11 and of check 7; test 2's "the fixture reaches the edge" | 1.5 | nothing | **yes** |
| 5 | `graph` | the ordering core (Kahn, ties, cycles, `cyclic` and `blocked`), and the page's cycle verdicts as vectors | `P/graph.py`, `T/js/reference-cycle-vectors.test.mjs`, `T/data/reference_cycle_vectors.json`, `T/agent/plotspec/test_graph.py` | test 4 except the element-level property test (lane 8) | 1 | nothing | **yes** |
| 6 | `reqvec` | the request vectors of Q43 (a), and the Python builder of a grid's and a grouping's request | `T/js/request-vectors.test.mjs`, `T/data/request_vectors.json`, `P/requests.py`, `T/agent/plotspec/test_requests.py` | the vector half of test 8 and of check 8 | 1.5 | nothing; Q43 (a) is the meanwhile | **yes** |
| 7 | `export` | the script generator's skeleton, from a specification given to it | `P/export.py`, `T/agent/plotspec/test_export.py` | test 5's "a name never leaves a JSON value" for the script; the size limit; test 1's harness (a subprocess, `--numbers`) | 1 | nothing; Q28 and Q31 are answered | **yes** |

Why these need neither B nor D: lanes 1 to 3 write functions whose rule ids are the method ids of the page's menus
(`<prefix>.<method>`), which exist today (`static/js/utils/definitions.js:39-46`); the marker only records an id and
a version, and check 5 compares it with the registry once D is merged. Lanes 4, 5 and 6 read documents, the page's
own functions and `annzarro/core`; lane 7 reads a specification as data. None reads a descriptor attribute.

### 3.2 Lanes that wait for B and D

| # | Lane | Builds | Files | Tests | Days | Depends on | Now? |
|---|---|---|---|---|---|---|---|
| 8 | `builder` | the specification without numbers: nodes and edges from the descriptors (`aspects`, `role`, `via`, providers' `names`), `steps`, `look`, `not_captured`, `decided_at_open`, statuses, findings, truncation; the aspects of section 4 that the descriptors lack | `P/build.py`, `P/elements.py`, `static/js/panels/schema/*.js` (aspects only), `T/agent/plotspec/test_build.py`, `test_spec_reads_every_key.py`, `test_graph_property.py` | **check 7**; test 4's property test against lane 5's vectors; the one assertion of test 6 that is M3b's | 2.5 | **B, D merged**; lanes 4, 5 | no |
| 9 | `ref-page` | the other reference functions: log colour, colour domain, dropped points, draw order, categorical colours, the Count table (levels, padding, order), pie, sets, boxes, the swarm sample, density, table conditions, grid counts, grouping codes, level order | `P/reference/page.py`, `P/reference/counts.py`, Node vector writers under `T/js/`, `T/agent/plotspec/test_rule_reference.py` | **check 5**; test 2 | 2 | **D merged** (these rules are D's own names, and some are missing: section 4); lanes 1 to 3 | no |
| 10 | `numbers` | the evaluator over `order`; the request bodies run through the route's own functions; bounds, hashes, the time budget, one at a time, cost limits; the outputs of section 4 declared in `rules.js` | `P/evaluate.py`, `P/bounds.py`, `static/js/panels/schema/rules.js`, `T/agent/plotspec/test_numbers*.py` | tests 7, 9 and 11 | 2.5 | lanes 6, 8, 9; D; **Q32, Q36, Q37, Q39** | no |
| 11 | `tool` | `annzarro.agent.plot_spec`, `annzarro panel-sets spec`, the `/mcp` tool with its budget and audit line, the Values tick's words, the docs | `annzarro/agent/__init__.py`, `annzarro/panel_sets_command.py`, `annzarro/server/agent/tools.py`, `limits.py`, `static/js/agents/panel-agents.js`, `docs/` | test 5 | 1.5 | lane 8; **F** (the tool entry's form: whichever is merged when it starts); **Q32, Q33, Q39** | no |
| 12 | `export-full` | the export joined to the builder and the references: code or pseudocode per node, the header's numbers and `--check` | `P/export.py`, `T/agent/plotspec/test_export_cases.py` | test 1 for server math; **check 8** (its export half) | 1 | lanes 7, 8, 9; lane 10 for `--check` | no |
| 13 | `page-numbers` | the fact `numbers` in `inspect()`, its gate, the two uploads, `page_differs` | `static/js/app/headless-inspect.js`, `static/js/panels/schema/inspect-record.js`, `static/js/agents/view-upload.js`, `annzarro/server/agent/renders.py`, `view_form.py`, `T/browser/` | test 10 | 1.5 | D; lane 10; G if merged (the upload's body is then a declared `Shape`); **Q34, Q35, Q38** | no |
| 14 | `parity` | the browser side: the drawn plot's arrays against the export, and the capture of the page's requests | `T/browser/test_plot_spec_*.py` | test 1 for page math; the browser half of test 8 and check 8 | 1.5 | lanes 6, 10, 12 | no |
| 15 | `check-loop` | `check` takes its loop finding from the element graph (Q26 (a)); the two characterization tests change | `annzarro/agent/check.py`, `T/agent/test_check_reference_chains.py` | the four cases of section 5 | 0.5 | lane 8; **C merged** (it rewrites `check.py`) | no |

**Order.** Now: lanes 1 to 7 at once. When B and D are merged: 8 and 9 at once; then 10, 11, 12 and 15; then 13 and
14. A lane that lands is merged before the next that touches its files starts.

**If it must be smaller**, cut in the design's order (density to pseudocode, boxes and swarm, Cell Count sets: all
in lane 9), then lane 13 (every page number becomes `needs_page`). Never lanes 5, 8 or check 7.

## 4. Numbers of 11.1 that the registry does not yet declare (read at `8ab74cf24`)

The rules lane built the form and a first set of outputs. The numbers lane (10) declares the rest in `rules.js`,
with the page lane (13) for the outputs owned by `page`. "Has" and "lacks" compare `rules.js` at `8ab74cf24*` with
the rows of `design-0100-plot-spec.md` 11.1.

| Rule | Has | Lacks |
|---|---|---|
| `subset.rank` | `eligible`, `taken`, `rows` | parts, the quota per balance group, the defaults in force |
| `points.drop` | `drawn`, `no_xyz`, `no_color` | shown; dropped as outliers, by the table filter, by a group turned off, as not in the subset |
| `bin.*` | `edges`, `lo`, `hi`, `n_below`, `n_above`, `bins_made` (`equal_count`), `n_not_positive` (`log`) | the range used, bins asked, the degenerate value, zeros, negatives, the zero-bin default, cells without a value, clamped; `outside`: cells below and above the range (the server reports `n_outside = [below, above]`, `annzarro/core/binning.py:652-664`) |
| `grid.counts` | `counts`, `cells_counted`, `cells_shown` | the levels per axis in order |
| `density.kde` | `n`, `sigma`, `bandwidth`, `density` | the two quantiles, the range, and the bandwidth the page draws with under a second name (11.7) |
| `groups.build` | `groups`, `sizes`, `cells_grouped`, `codes` | small groups: threshold, mode, how many, their cells |
| `score.*`, `signature.genes` | `score`, `genes_found`, `controls_used`; `found`, `missing`, `duplicated` | per gene mean, SD and status; cells scored; the score's minimum and maximum |
| `cellgene.boxes` | `quartiles`, `n` | whiskers, histogram, outliers drawn and not drawn |
| `sets.regions` | `region_sizes`, `in_no_set` | regions hidden |
| `stat.*`, `scale.*` | `values`; `lo`, `hi` | the pooled reference (mean and SD) |
| no rule yet | | categorical colour (levels in drawn order, cells per level, the palette source, rank groups above 64 levels); axis extents (page); large mode (in force, the 64 edges); pie slices collected; the swarm sample (per box, seed, rows); dot sizes and swarm offsets (page); a table's live search and sort (page); Gene Set counts (page) |

The descriptors' `aspects` at that head name the aspects with a rule (`cell-plot`: `rows`, `mask`, `color`, `draw`,
`static/js/panels/schema/cell-plot.js:40*` there). The aspects without one (`x`, `y`, `z`, `hover`) and those other
panels read (`filter`, `score`, `stat`, `groups`, `genes`, `column:<key>`) are lane 8's to add.

## 5. What the surveys found (read at `bcce45b2b`)

Each row is what a lane must know before it writes; none changes product code.

| # | Finding | Where | Consequence |
|---|---|---|---|
| 1 | The page computes no bin edge from data and no bin index: `recipeEdges` gives edges only for `manual` and for a stored range | `static/js/utils/binning.js:186` (header `:2-4`) | binning is server math; the reference is held to `annzarro/core/binning.py` (`parse` `:124*`, `edges` `:405*`, `assign` `:729*`), which runs on a plain array: `edges(lambda: [a], parse(raw, numeric=True))` |
| 2 | `binning_recipe_vectors.json` is written by Python and read by Node, not the reverse as one-source section 7 says | `annzarro/tests/core/binning_vectors.py:137-151`; `annzarro/tests/js/binning-model.test.mjs:15` | vectors run from the owner of the math; decision 6 of section 1 |
| 3 | `log` edges are computed with `Decimal` at 40 digits | `annzarro/core/binning.py:392-402` | a reference function may import the standard library beside numpy; "numpy only" in the design means no third package |
| 4 | Group statistics and scalings exist in both languages, held equal by a file the page writes | `static/js/utils/cell-gene-model.js:272*, 324*, 397*, 438*`; `annzarro/core/group_statistics.py:46*, 82*, 96*, 161*, 212*`; `annzarro/tests/data/oracle/export_group_statistics_json.mjs` | lane 2 reads that file; it writes a new one only for the Cell Count's values |
| 5 | The Cell Count's SD has no flat rule and its z-score is 0 for a pooled SD of 0; the Cell-Gene's SD is 0 below `1e-12` relative. The Count's "% of total" is times 100 | `static/js/utils/count-plot-model.js:1092*-1118`; `cell-gene-model.js:174-179` | two reference functions, `count_measure` and `group_statistic`; never one for both |
| 6 | Signature scores are server math only; the page grades thresholds and computes no score | `static/js/utils/signature-options.js:98-112`; `annzarro/core/gene_score.py:2241*` | no page vectors for scores |
| 7 | A sparse z-scored sum is a baseline plus corrections, summed per segment; the score is returned in float32 | `annzarro/core/gene_score.py:2147-2170, 2186-2196` | `zscore_mean` and `control_adjusted` are the tolerance class (1e-6); see the decision below |
| 8 | The page has no whole-set cycle check: `findCycle(id, depends)` searches from one panel | `static/js/utils/table-resolver.js:59*-76` | "the page finds nothing" is: `findCycle(id, dependsOn)` is null for every id |
| 9 | The reference declarations of three panel types are registered in modules that need a page | `static/js/panels/cell-grouping.js:87`, `cell-count.js:93`, `cell-gene.js:125`; the declaring functions are in `cell-grouping/factors.js:57`, `cell-count/controls-model.js:437-440`, `cell-gene/sections.js:260-264` | lane 5 imports the declaring functions where they load without a page and names any stand-in in its report |
| 10 | `check`'s loop test moved: it is `_references`, with `_PANEL_SOURCES` at `:578*` | `annzarro/agent/check.py:1105*-1143` | section 5 of the design cites `:998-1036` as read at `949b2b42f`; the behaviour is unchanged |
| 11 | The unlocked colour domain is the finite minimum and maximum; the fallback that keeps an infinite value runs only when the slider code left a bound unset | `static/js/panels/plot-utilities/panel-ui-update.js:983-1015`; `slider-scales.js:271-299`; `plot-make.js:3373-3390` | answers the "to verify" of 11.7; `color.domain` is over finite values |
| 12 | The server's density sigma is a sample SD (ddof 1) | `annzarro/core/cell_grid.py:390-420` | the rule's `math` must say so |
| 13 | The request mappers are pure: `planGrid` and `serverRequest` load in Node; a table is sent as `{encoding: 'bitset-base64', length, data}` inside JSON; `data/subset` is a GET | `static/js/utils/count-plot-model.js:512*`; `cell-grouping.js:637*, 565-580`; `data-manager.js:643-676` | lane 6 needs no browser |
| 14 | The routes call `parse_request`, `plan`, then a generator `compute` whose last event is the result; the subset is resolved first | `annzarro/server/routes/cell_groups.py:831-916, 343-358`; `routes/gene_score.py:186-233` | the evaluator's call chain; outside a request the cost limits are the defaults (`annzarro/core/cost_limits.py:230-233`) |
| 15 | Two canonical forms hash a document, and they differ on non-ASCII text | `annzarro/server/agent/renders.py:340-341`; `proposal_form.py:104-110` | `document_sha256` is M3-CONTRACT 3a's (`proposal_form.canonical`); lanes 11 and 13 use that one function |
| 16 | A fact of a `render` is cut at 8,192 bytes and 50 list entries | `annzarro/server/agent/renders.py:703` | the page's `numbers` fact needs its own bound in lane 13 (a clustering order is up to 256 names) |
| 17 | A new pytest file runs in L1 only when listed in the L1 manifest; `tools/list` is asserted in order | `scripts/gate.py:478-518`; `annzarro/tests/layers/l1.json`; `annzarro/tests/server/test_agent_mcp.py:88-90` | every brief names the manifest; lane 11 changes that assertion |
| 18 | Oracles for the page's clustering and density exist | `annzarro/tests/data/oracle/linkage.json.gz`, `kde.json.gz` | Q35 (b) would start from an existing oracle |

**Decided here** (design choices, taken by this pass):

- **A per-cell output of the tolerance class has no hash.** 11.3 gives a hash "only for the exact class", and the
  registry's `score: out('cells:float32')` makes no difference between a plain mean (exact) and a z-scored sum
  (tolerance). The rule: such an output is `{n, min, max}`, and the export's `--check` compares `min` and `max`
  within 1e-6. The numbers lane marks it in the registry (`approx: true` on the output; chosen form).
- **The export copies whole modules of the reference package**, not single functions: a function may then call
  helpers of its own module, and no module of the package imports another.
- **A reference function may serve several rules** (a family's methods), with one marker for each rule, as the
  registry names one `reference` per family.

## 6. What an answer against the recommendation changes, lane by lane

Each of Q32 to Q39 is taken as recommended meanwhile. "Changes" is what a lane must do differently if the operator
answers otherwise; a lane not named is untouched.

| Question (recommended) | Lanes whose design changes | What changes |
|---|---|---|
| Q32 the numbers under the existing Values scope ((b) a new scope; (c) none) | 10, 11, 13 | (b): a second setting and tick, a second gate in the evaluator, the page fact and test 9's matrix; (c): the gate and test 9 go, the audit line stays. Lanes 1 to 9 untouched |
| Q33 `agent.values` on without sign-in | 11 | one default and one docs sentence; no test of M3b depends on the default |
| Q34 page-only numbers only from a page ((otherwise) a standard window on the server) | 9, 10, 13 | lane 9 gains reference functions for automatic size, opacity and axis extents (about 1 day); the rules' `pseudocode` becomes `reference` and their outputs `by: 'server'`; lane 13 loses those numbers |
| Q35 clustering order from the page ((b) a reference function in 0.10.0) | 4, 9, 13 | lane 9 gains the clustering port with its equality test (about 2 days, from `linkage.json.gz`); lane 4's Cell-Gene case gains a clustered order; lane 13 loses that number |
| Q36 a value per cell is never listed ((otherwise) a separate value tool) | none of these | `plot_spec` is unchanged; a new tool with its own design. `array_sha256` of lane 1 stays |
| Q37 small counts as they are ((otherwise) a smallest count by setting) | 10, 12 | the evaluator rounds, test 7 and `--check` compare the rounded form. Lane 4 holds a group of one cell either way |
| Q38 the `drawn` facts stay without Values ((b) only with Values) | 13 | `get_view` and `get_render` gate the `drawn` fact; `page_differs` is then given only with Values |
| Q39 numbers on by default, on `work`, 10 seconds ((otherwise) a budget of its own, or on request) | 10, 11 | the property's default, the budget entry, the time constant |

Answered or meanwhile, and already built into the lanes: Q26 (a) is lane 15; Q28 and Q31 are lane 7; Q43 (a) is
lane 6 (answered (b), its port is replaced after 0.10.0 and its vectors stay); Q45 decides whether lane 13 finds a
declared upload shape.

**Lanes 1, 2, 3, 5, 6 and 7 change with no answer to Q32 to Q39. Lane 4 gains one fixture under Q35 (b).**

## 7. The estimate against the design's

| | Days |
|---|---|
| The design: 12 (section 9) + 7.5 (11.7) − 2 (made by the rules lane) | 17.5 |
| The request vectors and their Python port (one-source appendix row E15, "in M3b"; in neither estimate) | 1.5 |
| `check`'s loop finding from the element graph (Q26 (a); row C2, "in M3b") | 0.5 |
| The outputs of section 4 that the registry lacks | 0.5 |
| Fifteen lanes in place of the design's three: a gate, a report and a review round each | 1 |
| **This plan** | **21** |

All figures are chosen estimates. By group: start now, lanes 1 to 7: 8 days; after B and D, lanes 8 to 15: 13 days.

## Appendix A. Briefs for the lanes that can start now

Each brief is whole: the integrator creates the worktree and branch it names off the integration head, pastes the
brief, and appends `notes/brief-common-impl.txt` (log paths, known baselines, the parallel lanes, the final gate).
`W` is `/fh/fast/setty_m/user/dotto/nexus/work/annzarro-v0100`. The last four lines of every brief are the same
rules.

### A.1 `ref-bins`

```text
You are lane m3b-ref-bins (Sonnet) for annz-v0100. Worktree W/wt-m3b-ref-bins, branch local/v0100-m3b-ref-bins, off the integration head. W = /fh/fast/setty_m/user/dotto/nexus/work/annzarro-v0100.
Read design/agents/M3B-PLAN.md sections 3 and 5 and appendix B.0; design-0100-plot-spec.md sections 6, 7 (tests 1, 2) and 11.5.
Task: Python reference functions for binning and the subset, each equal to annzarro/core number for number. No product behaviour changes; you add files only.
Build:
- annzarro/agent/plotspec/__init__.py (a docstring only) and annzarro/agent/plotspec/reference/__init__.py, byte for byte as appendix B.0 (two other lanes create the same file).
- annzarro/agent/plotspec/reference/bins.py: numpy and the standard library only; it imports nothing of annzarro and no other module of the package (the export copies the module whole).
  - bin_edges(values, recipe) for equal_width, equal_count, log, manual, categories: the edges, the range used, bins made, the degenerate value, zeros, negatives. Marked @rule("bin.<method>", 1), one marker per method.
  - bin_index(values, edges, recipe): [lo, hi) with the last bin closed, the zero bin, outside clamp or exclude, no bin for a non-finite value; the counters below, above, no value, not positive.
  - subset_rows(n_obs, n, seed, eligible, part=0, balance=None): the rows with the smallest splitmix64(splitmix64(seed) ^ row), in dataset order. Marked @rule("subset.rank", 1).
  - array_sha256(array, dtype): SHA-256 of the bytes, little-endian, C order.
- annzarro/tests/agent/plotspec/__init__.py if absent, and test_reference_bins.py.
The product's functions (open them; do not copy them): annzarro/core/binning.py parse :124, edges :405, assign :729, Counts :652 (on a plain array: edges(lambda: [a], parse(raw, numeric=True))); annzarro/core/subset.py rank_keys :334, select_indices :841. The log edges use Decimal at 40 digits (:392-402): match them exactly.
Tests: for every data case of annzarro/tests/data/binning_recipe_vectors.json and for arrays of your own (a value on an inner edge, one at the maximum, zeros with the zero bin, NaN and infinities, equal_count with merged edges, log with values at or below 0, a degenerate range, float32 input): edges identical as float64, indices identical, counters identical. The subset: rows identical to select_indices for five seeds, with a where mask, a second part, and a balance column.
Equal means identical; no tolerance in this lane. A test asserts that every id of annzarro.core.binning.METHODS has a marker.
For each function name one mutation that must fail a test, and show it failing (side="left"; the last bin open; a zero counted as a value; the seed not hashed).
Test first: write each test before its function; show it failing on its assertion (start from a stub that returns a wrong value, never from a missing import) with the job id, then passing. List every test you remove or change, with the reason.
Tests on Slurm only: sbatch --parsable W/slurm/gate.sbatch W/annzarro <sha> <mode> (pytest <ids> | node | full with --array=0-8); wait with a background loop on sacct -X -n -P -o JobID,State -j <id>; no sbatch --wait, no foreground srun. Local: quick checks only, W/venv/bin/python under ulimit -v 4194304 and timeout 120; never pip. List new pytest files in annzarro/tests/layers/l1.json; run W/venv/bin/python annzarro/tests/static/test_test_ratchet.py --write and commit test_names.json.
Identity: commit and merge with git -c user.name="Dominik Otto" -c user.email=dominik.otto@gmail.com; no --no-verify, no stash, no attribution lines; never push; neutral commit words.
Report: W/notes/PRIVATE-m3b-ref-bins-report.md: head, commits, fail-first and green job ids, the mutations, lines per file, what could not run, deviations. Last line: M3B-REF-BINS DONE <head>.
```

### A.2 `ref-stats`

```text
You are lane m3b-ref-stats (Sonnet) for annz-v0100. Worktree W/wt-m3b-ref-stats, branch local/v0100-m3b-ref-stats, off the integration head. W = /fh/fast/setty_m/user/dotto/nexus/work/annzarro-v0100.
Read design/agents/M3B-PLAN.md sections 3 and 5 (rows 4 and 5) and appendix B.0; design-0100-plot-spec.md sections 6, 7 (tests 1, 2) and 11.5.
Task: Python reference functions for the statistics, scalings and Cell Count values the page computes, each equal to the page number for number. No product behaviour changes; you add files only.
Build:
- annzarro/agent/plotspec/__init__.py (a docstring only) and annzarro/agent/plotspec/reference/__init__.py, byte for byte as appendix B.0 (two other lanes create the same file).
- annzarro/agent/plotspec/reference/stats.py: numpy and the standard library only; no import of annzarro or of another module of the package. Moments are float64 [groups, 5]: n, sum, sumsq, n_above, sum_above.
  - group_statistic(stat, moments, sizes=None) for the 8 ids of STATISTIC_IDS: @rule("stat.<id>", 1) each.
  - group_scaling(values, rows, groups, scaling, references=None) for none, var, group, z_groups, z_pooled, with pooled_reference(moments, counted=None): @rule("scale.<id>", 1) each.
  - row_step(step, stat, inputs, groups) for the ids of the page's rowStep family (static/js/utils/definitions.js:44): @rule("row.<id>", 1) each.
  - count_share(counts, axes, base) for the six SHARE_BASES and count_measure(moments, pooled, stat) for MEASURE_STATS: @rule("count.<id>", 1) each.
- annzarro/tests/js/count-value-vectors.test.mjs: writes annzarro/tests/data/count_value_vectors.json from the page's own shareValues and measureValues (static/js/utils/count-plot-model.js:1068, :1092) through countTable (:884), one vector for each base and each statistic; UPDATE_VECTORS=1 writes, the default compares (the pattern of annzarro/tests/js/layout-form-vectors.test.mjs:50). It asserts that every base and every statistic is covered.
- annzarro/tests/agent/plotspec/__init__.py if absent, and test_reference_stats.py.
The page's functions: static/js/utils/cell-gene-model.js statisticColumn :272, pooledReference :324, scale :397, combineRows :438, meanVsRest :231. The page's own vectors exist: annzarro/tests/data/oracle/group_statistics.json (written by export_group_statistics_json.mjs). Python's port is annzarro/core/group_statistics.py; hold your functions equal to it too, and do not import it in stats.py.
Mind: the Cell Count's SD has no flat rule, its z-score is 0 where the pooled SD is not above 0, and its "% of total" is times 100 (count-plot-model.js:1099-1112); the Cell-Gene's SD is 0 below 1e-12 relative (cell-gene-model.js:174-179); mean_expressing is 0 where nothing is above. Two functions, never one for both.
Tests: against group_statistics.json and count_value_vectors.json, floats within 1e-12 relative and NaN in the same places; against annzarro.core.group_statistics identical. Cases of your own: a group of one cell, an empty group, a constant row, a row of NaN, a group turned off in pooled_reference.
For each function name one mutation that must fail (ddof 1; the wrong share base; the flat rule applied to the Count's SD; a rest that includes the group) and show it failing.
Test first: write each test before its function; show it failing on its assertion (start from a stub that returns a wrong value, never from a missing import) with the job id, then passing. List every test you remove or change, with the reason.
Tests on Slurm only: sbatch --parsable W/slurm/gate.sbatch W/annzarro <sha> <mode> (pytest <ids> | node | full with --array=0-8); wait with a background loop on sacct -X -n -P -o JobID,State -j <id>; no sbatch --wait, no foreground srun. Local: quick checks only, W/venv/bin/python under ulimit -v 4194304 and timeout 120; never pip. List new pytest files in annzarro/tests/layers/l1.json; run W/venv/bin/python annzarro/tests/static/test_test_ratchet.py --write and commit test_names.json.
Identity: commit and merge with git -c user.name="Dominik Otto" -c user.email=dominik.otto@gmail.com; no --no-verify, no stash, no attribution lines; never push; neutral commit words.
Report: W/notes/PRIVATE-m3b-ref-stats-report.md: head, commits, fail-first and green job ids, the mutations, lines per file, what could not run, deviations. Last line: M3B-REF-STATS DONE <head>.
```

### A.3 `ref-scores`

```text
You are lane m3b-ref-scores (Sonnet) for annz-v0100. Worktree W/wt-m3b-ref-scores, branch local/v0100-m3b-ref-scores, off the integration head. W = /fh/fast/setty_m/user/dotto/nexus/work/annzarro-v0100.
Read design/agents/M3B-PLAN.md sections 3 and 5 (rows 6 and 7, and "Decided here") and appendix B.0; design-0100-plot-spec.md sections 6, 7 (tests 1, 2; the case "Signature score") and 11.5.
Task: Python reference functions for a Gene Signature's score, equal to annzarro/core. The page computes no score. No product behaviour changes; you add files only.
Build:
- annzarro/agent/plotspec/__init__.py (a docstring only) and annzarro/agent/plotspec/reference/__init__.py, byte for byte as appendix B.0 (two other lanes create the same file).
- annzarro/agent/plotspec/reference/scores.py: numpy and the standard library only; no import of annzarro or of another module of the package. It works on a dense float array of cells by genes (the export reads the matrix with anndata).
  - resolve_genes(var_names, up, down): found, missing, duplicated; a gene in both lists counts as up; the first occurrence of a name wins. @rule("signature.genes", 1).
  - gene_score(x, up_cols, down_cols, method, rows=None, clip=10.0, detect_above=0.0, down_weight="gene", seed=0, bins=25, controls=50): the six ids of annzarro.core.gene_score.METHODS, @rule("score.<id>", 1) each. mu and sd of zscore_mean are over all cells of the dataset, not the shown ones; the result is float32.
  - control_genes(stat, cols, seed, bins, controls): the controls of control_adjusted, the same genes as the product's.
- annzarro/tests/agent/plotspec/__init__.py if absent, and test_reference_scores.py.
The product's functions (open them; do not copy them): annzarro/core/gene_score.py parse_recipe :304, plan :1856, compute :2241 (a generator: its last event is the result), gene_reference :1983, gene_bins :1729, choose_controls :1744, _resolve_names :1840; the score's arithmetic :2147-2196, :2358-2394. Controls take the smallest annzarro.core.subset.rank_keys(n_var, seed) in each bin.
Tests: build stores as annzarro/tests/core/test_gene_score_control.py:49-58 does (gene_score_store.make_store, get_reader), dense and sparse; run the product through plan and compute, and your function on the same matrix.
Equal means: mean, sum, fraction_of_genes, fraction_of_total: identical after rounding both to float32. zscore_mean and control_adjusted: within 1e-6 relative (the product sums a sparse matrix as a baseline plus corrections); NaN in the same cells. The control genes: identical lists.
Cases: a clip that bites, down genes with down_weight gene and side, a down-only signature, a gene with a non-finite value, a constant gene, a missing and a repeated name, shown rows smaller than the dataset, two seeds. A test asserts that every id of METHODS has a marker.
For each method name one mutation that must fail (mu over the shown cells; ddof 1; the clip before the centring; controls from the wrong bin; side for gene) and show it failing.
Test first: write each test before its function; show it failing on its assertion (start from a stub that returns a wrong value, never from a missing import) with the job id, then passing. List every test you remove or change, with the reason.
Tests on Slurm only: sbatch --parsable W/slurm/gate.sbatch W/annzarro <sha> <mode> (pytest <ids> | node | full with --array=0-8); wait with a background loop on sacct -X -n -P -o JobID,State -j <id>; no sbatch --wait, no foreground srun. Local: quick checks only, W/venv/bin/python under ulimit -v 4194304 and timeout 120; never pip. List new pytest files in annzarro/tests/layers/l1.json; run W/venv/bin/python annzarro/tests/static/test_test_ratchet.py --write and commit test_names.json.
Identity: commit and merge with git -c user.name="Dominik Otto" -c user.email=dominik.otto@gmail.com; no --no-verify, no stash, no attribution lines; never push; neutral commit words.
Report: W/notes/PRIVATE-m3b-ref-scores-report.md: head, commits, fail-first and green job ids, the mutations, lines per file, what could not run, deviations. Last line: M3B-REF-SCORES DONE <head>.
```

### A.4 `cases`

```text
You are lane m3b-cases (Sonnet) for annz-v0100. Worktree W/wt-m3b-cases, branch local/v0100-m3b-cases, off the integration head. W = /fh/fast/setty_m/user/dotto/nexus/work/annzarro-v0100.
Read design/agents/M3B-PLAN.md section 3; design-0100-plot-spec.md sections 5 (case D1) and 7 (the table of nine cases; tests 9 and 11).
Task: the fixture store and the panel-set documents that every later M3b test reads. Test code only; no product file changes.
Build, under annzarro/tests/agent/plotspec/ (with __init__.py if absent):
- store.py: make_data(seed) and make_store(path, layout="csc"): one synthetic store, built with the writers of annzarro/tests/core/grouping_store.py (_write_store :193, _write_obs :166) or annzarro/tests/zarr_compat.py. 9,000 cells by 40 genes (chosen), every random draw from numpy.random.default_rng(seed), seed 20261215 (chosen). All names are invented (gene_01, group_a); no name or value of a real dataset.
- cases.py: CASES, one entry per row of section 7's table plus D1: {name, document, exercises: [...]}; the documents are panel sets as annzarro/tests/agent/test_check.py:39-48 builds them (panel ids <type>-<x>).
- test_cases.py.
The store must hold, each by construction and each named in `exercises` of the case that needs it:
- an embedding; a numeric column with a value exactly on an inner equal_width edge, one at the maximum, zeros, NaN and an infinity; a column with values at or below 0 (log); a column whose equal_count edges merge.
- a categorical column of 70 levels (more than the palette's 64), one of 300 levels (test 11), one with a level of exactly one cell, one with missing values.
- a column with one bin of exactly 7,919 cells and a maximum of exactly 1234.5 (test 9: numbers no other value of the store equals).
- genes for a signature: one constant, one with a non-finite value, up and down genes; a subset smaller than the store with a seed (3,000 cells, seed 7; chosen).
The documents: the nine cases; D1 shown and D1 filtered (annzarro/tests/agent/test_check_reference_chains.py:23-35 has the shapes); a set of 24 panels; a Cell Count over a 64 by 64 grid (test 11).
Tests: every document passes annzarro.agent.check.check_document with the store's facts with no error finding, except D1 (pinned as refused today: one reference_loop) and D1 filtered; each `exercises` entry is proved on the data by brute-force numpy in the test (the value is on the edge and falls in the upper bin of annzarro.core.binning.assign; the level has one cell; the bin has 7,919 cells); make_store is deterministic (two builds give the same array hashes); the store opens with annzarro.core.get_reader.
Run the product once per case kind in a test, in process, and pin what proves the edge is reached: annzarro.core.cell_grid parse_request :119, plan :321, compute :528 for the histogram case (a hand-written request body; the last event of compute is the result).
Keep it small: the store builds in under 5 seconds (chosen) and is cached per session as grouping_store's is.
Report which rows of section 7's table your store cannot exercise without a later lane (the page-only ones), by name.
Test first: write each test before the data or document it tests; show it failing on its assertion (a store without the property, never a missing import) with the job id, then passing. List every test you remove or change, with the reason.
Tests on Slurm only: sbatch --parsable W/slurm/gate.sbatch W/annzarro <sha> <mode> (pytest <ids> | node | full with --array=0-8); wait with a background loop on sacct -X -n -P -o JobID,State -j <id>; no sbatch --wait, no foreground srun. Local: quick checks only, W/venv/bin/python under ulimit -v 4194304 and timeout 120; never pip. List new pytest files in annzarro/tests/layers/l1.json; run W/venv/bin/python annzarro/tests/static/test_test_ratchet.py --write and commit test_names.json.
Identity: commit and merge with git -c user.name="Dominik Otto" -c user.email=dominik.otto@gmail.com; no --no-verify, no stash, no attribution lines; never push; neutral commit words.
Report: W/notes/PRIVATE-m3b-cases-report.md: head, commits, fail-first and green job ids, the store's columns with what each exercises, lines per file, what could not run, deviations. Last line: M3B-CASES DONE <head>.
```

### A.5 `graph`

```text
You are lane m3b-graph (Sonnet) for annz-v0100. Worktree W/wt-m3b-graph, branch local/v0100-m3b-graph, off the integration head. W = /fh/fast/setty_m/user/dotto/nexus/work/annzarro-v0100.
Read design/agents/M3B-PLAN.md sections 3 and 5 (rows 8 to 10); design-0100-plot-spec.md sections 4, 5 and 7 (test 4).
Task: the ordering core of the element graph, and the page's own cycle verdicts as a vector file. You do NOT read a panel set's references in Python: nodes and edges are given to your function (the builder lane derives them from the descriptors after lanes B and D). No product behaviour changes.
Build:
- annzarro/agent/plotspec/__init__.py (a docstring only) and annzarro/agent/plotspec/graph.py, pure Python, no import of annzarro:
  order(nodes, edges, unresolved=()) -> {"order", "cycles", "status", "blocked_by"}. `nodes` is the list of element ids in tie-break order (the document's panel order, then the aspect order); `edges` is [(from, to, what)].
  Kahn's algorithm, ties by position in `nodes`. What cannot be ordered: each strongly connected part with more than one node, or with an edge to itself, is one entry of `cycles`, its elements in `nodes` order; those are "cyclic". A node in `unresolved` is "unresolved". Every node reachable from a cyclic or unresolved node and not itself one is "blocked", with blocked_by the nearest such ancestors. Everything else is "ok" and in `order`.
- annzarro/tests/js/reference-cycle-vectors.test.mjs: writes annzarro/tests/data/reference_cycle_vectors.json; UPDATE_VECTORS=1 writes, the default compares (the pattern of annzarro/tests/js/layout-form-vectors.test.mjs:50). A seeded generator (a PRNG written in the file, seed 20261215, chosen) makes at least 200 panel sets (chosen) of tables, groupings, signatures, plots, Cell Count and Cell-Gene panels with references between them. For each set the file holds panels [{id, type, config}], depends {id: dependsOn(id)} and cyclic: the sorted ids for which findCycle(id, dependsOn) is not null.
  The page's functions: static/js/utils/panel-references.js setReferenceHost :160, dependsOn :175, VIAS :47; static/js/utils/table-resolver.js findCycle :59; annzarro/tests/js/reference-chains.test.mjs shows the host and a stand-in declaration (:18-35). Use the page's real declaring functions where their module loads without a page (cell-grouping/factors.js:57, cell-count/controls-model.js:437-440, cell-gene/sections.js:260-264); name every stand-in in your report.
  The test asserts coverage: every member of VIAS, every panel source type (cell-group, table, gene-score, group-stat, table-stat), a shown column and a filtered column, at least a fifth of the sets cyclic, and D1 and D2 of section 5 in both forms, verbatim.
- annzarro/tests/agent/plotspec/__init__.py if absent, and test_graph.py.
Tests (pytest): the four rows of section 5's case table as hand-written element lists (D1 shown orders with the table twice, exactly the `order` line the design prints; D1 filtered and D2 filtered are cycles; D2 shown orders); for every vector, order() over the panels with the edges of `depends` is cyclic exactly where the page says, and every id the page calls cyclic is cyclic or blocked; the same input with shuffled dict and edge order gives the same answer; 24 panels of 8 aspects order in under 50 ms (chosen); a self-edge; two separate cycles; a descendant of a cycle is blocked, a sibling is ok; an unresolved node blocks its descendants only.
Mutations that must fail a test, shown failing: ties broken by name instead of position; a blocked node left in `order`; a cycle reported once per member.
Test first: write each test before the code it tests; show it failing on its assertion (start from a stub that returns a wrong value, never from a missing import) with the job id, then passing. List every test you remove or change, with the reason.
Tests on Slurm only: sbatch --parsable W/slurm/gate.sbatch W/annzarro <sha> <mode> (pytest <ids> | node | full with --array=0-8); wait with a background loop on sacct -X -n -P -o JobID,State -j <id>; no sbatch --wait, no foreground srun. Local: quick checks only, W/venv/bin/python under ulimit -v 4194304 and timeout 120; never pip. List new pytest files in annzarro/tests/layers/l1.json; run W/venv/bin/python annzarro/tests/static/test_test_ratchet.py --write and commit test_names.json.
Identity: commit and merge with git -c user.name="Dominik Otto" -c user.email=dominik.otto@gmail.com; no --no-verify, no stash, no attribution lines; never push; neutral commit words.
Report: W/notes/PRIVATE-m3b-graph-report.md: head, commits, fail-first and green job ids, the mutations, the stand-ins, lines per file, what could not run, deviations. Last line: M3B-GRAPH DONE <head>.
```

### A.6 `reqvec`

```text
You are lane m3b-reqvec (Sonnet) for annz-v0100. Worktree W/wt-m3b-reqvec, branch local/v0100-m3b-reqvec, off the integration head. W = /fh/fast/setty_m/user/dotto/nexus/work/annzarro-v0100.
Read design/agents/M3B-PLAN.md sections 3 and 5 (rows 13 and 14); design-0100-one-source.md section 7; design-0100-plot-spec.md 11.2 and test 8; QUESTIONS.md Q43 (taken as (a)).
Task: the request vectors, and the Python builder they bind. How a stored configuration becomes the request for a grid or a grouping is known only to the page; the plot specification needs it in Python, held to the page by vectors the page writes. No product behaviour changes; the page's files are not edited.
Build:
- annzarro/tests/js/request-vectors.test.mjs: writes annzarro/tests/data/request_vectors.json; UPDATE_VECTORS=1 writes, the default compares (the pattern of annzarro/tests/js/layout-form-vectors.test.mjs:50). Each vector is {kind, config, ctx, request}: `request` is what the page's own mapper returns for `config`.
  The mappers: planGrid(config, ctx), static/js/utils/count-plot-model.js:512 (shape "grid"); serverRequest(recipe, ctx, want, {edgesDefault}), static/js/utils/cell-grouping.js:637 (shape "grouping"), with normalizeGrouping and effectiveBinning (static/js/utils/binning.js:164). Both load in Node without a page.
  Find, and report with path:line, the page's mappers for shape "boxes" and "genes", for a signature's recipe (static/js/utils/gene-score-client.js:74-91 sends it) and for the subset (a GET, static/js/data-manager.js:643-676). Add vectors for each that is a pure function; list the others as not covered, with the reason.
  Coverage, asserted in the test from the page's own lists (never typed): every COUNT_MODES member; every BINNING_METHODS member with each OUTSIDE, EDGES_FROM and EDGES_WITHIN value and the zero bin; a split; a measure of each MEASURE_STATS; sets; groups turned off; a grouping of two and of four factors with small-group modes and `rest`; a factor from a table (sent as a bitset: static/js/utils/cell-grouping.js:565-580), from a signature and from another grouping; a subset.
- annzarro/agent/plotspec/__init__.py (a docstring only) and annzarro/agent/plotspec/requests.py: grid_request(config, ctx) and grouping_request(config, ctx), pure functions of a stored configuration and a context, returning the body the page sends. No panel type or source type as a string literal: read enumerations from annzarro.agent.schema's panel schema or from annzarro.core (binning.METHODS, cell_grid's modes).
- annzarro/tests/agent/plotspec/__init__.py if absent, and test_requests.py.
Tests (pytest): for every vector the builder's body equals `request` key by key (a bitset is compared as its row list; number 1 equals 1.0); the coverage above is asserted again in Python from annzarro.core's lists, so a method added on either side fails; every body is accepted by the product's own parser (annzarro.core.cell_grid.parse_request :119, annzarro.core.cell_groups.parse_request :384).
Mutations that must fail a test, shown failing: edges_from 'all' for 'shown' (planGrid passes edgesDefault 'shown', count-plot-model.js:540); the subset left out; a factor's `rest` dropped.
Where the page's mapper needs page state you cannot give it in Node, stop and report it; do not write a second mapper in JavaScript.
Test first: write the vector test and the pytest before requests.py; show the pytest failing on its comparison (a stub that returns an empty body, never a missing import) with the job id, then passing. List every test you remove or change, with the reason.
Tests on Slurm only: sbatch --parsable W/slurm/gate.sbatch W/annzarro <sha> <mode> (pytest <ids> | node | full with --array=0-8); wait with a background loop on sacct -X -n -P -o JobID,State -j <id>; no sbatch --wait, no foreground srun. Local: quick checks only, W/venv/bin/python under ulimit -v 4194304 and timeout 120; never pip. List new pytest files in annzarro/tests/layers/l1.json; run W/venv/bin/python annzarro/tests/static/test_test_ratchet.py --write and commit test_names.json.
Identity: commit and merge with git -c user.name="Dominik Otto" -c user.email=dominik.otto@gmail.com; no --no-verify, no stash, no attribution lines; never push; neutral commit words.
Report: W/notes/PRIVATE-m3b-reqvec-report.md: head, commits, fail-first and green job ids, the mutations, the mappers found and not covered, lines per file, what could not run, deviations. Last line: M3B-REQVEC DONE <head>.
```

### A.7 `export`

```text
You are lane m3b-export (Sonnet) for annz-v0100. Worktree W/wt-m3b-export, branch local/v0100-m3b-export, off the integration head. W = /fh/fast/setty_m/user/dotto/nexus/work/annzarro-v0100.
Read design/agents/M3B-PLAN.md section 3 and "Decided here" of section 5; design-0100-plot-spec.md sections 3, 6, 7 (tests 1 and 5) and 11.4 (its last sentence).
Task: the skeleton of the export: a function that turns a specification (a dict of format version 1, section 3) into one Python script. The builder that makes specifications comes later; your tests write small specifications by hand. No product behaviour changes; you add files only.
Build:
- annzarro/agent/plotspec/__init__.py (a docstring only) and annzarro/agent/plotspec/export.py:
  script(spec, modules, numbers=None) -> str. `modules` maps a reference function's name to (module source text, rule ids); the caller gives them, so export.py imports no reference module. Your tests pass two toy modules of their own.
  The script, in order: a header comment (versions, the document's hash, which nodes are code and which pseudocode; fixed words only); imports of json, sys, argparse, numpy, anndata, matplotlib and nothing else; a no-op `rule` decorator; DATASET = None; SPEC = json.loads(<a string literal made by json.dumps>); the source of each module a code node needs, whole, once; one block per node in spec["order"] that assigns out["<node id>"]; one plain matplotlib figure per draw node; `--numbers FILE` writes every out as JSON (arrays as lists, NaN and the infinities as null with "nonfinite"); with `numbers` given, a NUMBERS literal and `--check`, which compares and exits non-zero on a difference.
  A node is code when every rule of its steps has a function in `modules` and no input of it is pseudocode; otherwise pseudocode: its steps as comments carrying only each rule's id and the registry's `math`, and out[...] = None. Every node computed from it is pseudocode too. The script runs to its end either way.
  No string of a dataset or a document is ever written into code or a comment: names travel in SPEC and the code reads them by key. Node ids appear in code only as json.dumps literals.
  Over 128 KiB of text (a named constant; chosen by the design): raise a named error the tool lane turns into `truncated`.
- annzarro/tests/agent/plotspec/__init__.py if absent, and test_export.py.
Tests: the script of a hand-written specification compiles (compile()) and runs in a subprocess under a timeout on a small store written in the test, and `--numbers` holds what the toy function computes; a column, a gene, a level and a panel title of `"); import os; os.system("x")  #`, with quotes, newlines and a triple quote, appear nowhere in the script outside the SPEC literal (assert on the text with the literal cut out, and that the run creates no file); a pseudocode node gives None and makes its descendant pseudocode while a sibling stays code; the same specification gives the same bytes twice and under a reordering of its keys; the script names no module but the six above (parse it with ast) and never the word annzarro outside SPEC and the header's version line; the size limit raises; `--check` exits 0 on equal numbers and non-zero on one changed number.
If anndata or matplotlib is missing from W/venv, do not skip silently: mark the subprocess tests with a visible reason and say so first in your report.
Mutations that must fail a test, shown failing: a name written with repr() into code; a descendant of a pseudocode node left as code; module source emitted twice.
Test first: write each test before the code it tests; show it failing on its assertion (start from a stub that returns a wrong script, never from a missing import) with the job id, then passing. List every test you remove or change, with the reason.
Tests on Slurm only: sbatch --parsable W/slurm/gate.sbatch W/annzarro <sha> <mode> (pytest <ids> | node | full with --array=0-8); wait with a background loop on sacct -X -n -P -o JobID,State -j <id>; no sbatch --wait, no foreground srun. Local: quick checks only, W/venv/bin/python under ulimit -v 4194304 and timeout 120; never pip. List new pytest files in annzarro/tests/layers/l1.json; run W/venv/bin/python annzarro/tests/static/test_test_ratchet.py --write and commit test_names.json.
Identity: commit and merge with git -c user.name="Dominik Otto" -c user.email=dominik.otto@gmail.com; no --no-verify, no stash, no attribution lines; never push; neutral commit words.
Report: W/notes/PRIVATE-m3b-export-report.md: head, commits, fail-first and green job ids, the mutations, lines per file, what could not run, deviations. Last line: M3B-EXPORT DONE <head>.
```

## Appendix B. Seams between the lanes that start now

### B.0 The marker file, `annzarro/agent/plotspec/reference/__init__.py`

Lanes 1, 2 and 3 each create this file with exactly this content, so that the three merge without a conflict.
`annzarro/agent/plotspec/__init__.py` is likewise one line in every lane that creates it:
`"""The plot specification: what a plot shows, as rules and numbers (design-0100-plot-spec.md)."""`

```python
"""Reference functions of the plot specification: for each rule, the function that is its definition in Python.

A module of this package imports numpy and the standard library only, and no other module of the package: the
exported script carries a module whole. A function is marked with the rule it defines, ``@rule("bin.equal_width", 1)``;
one function may carry several markers. The rules themselves live in static/js/panels/schema/rules.js.
"""
REFERENCES = {}


def rule(rule_id, version):
    """Mark a function as the reference of the rule ``rule_id`` at ``version``."""
    def mark(function):
        if rule_id in REFERENCES and REFERENCES[rule_id][1] is not function:
            raise ValueError(f"The rule {rule_id} has two reference functions.")
        REFERENCES[rule_id] = (version, function)
        return function
    return mark
```

A module of the package starts with `from . import rule`; the exported script replaces that line with a decorator
that does nothing. Check 5 (lane 9) imports every module of the package and compares `REFERENCES` with
`facts.rules()`: the same ids, the same versions, and for each rule its `reference` name equal to the function's.

### B.1 Who owns which file among lanes 1 to 7

| File | Owner | Others |
|---|---|---|
| `annzarro/agent/plotspec/__init__.py` | whichever lane merges first | every lane creates the same one line |
| `annzarro/agent/plotspec/reference/__init__.py` | B.0 | lanes 1, 2, 3 create it byte for byte |
| `annzarro/tests/agent/plotspec/__init__.py` | empty | every lane creates it empty |
| `annzarro/tests/layers/l1.json`, `annzarro/tests/static/test_names.json` | each lane adds its own lines | a conflict there is resolved by keeping both sides |

No two of these lanes write the same module of code, and none edits a file under `static/js/` outside
`annzarro/tests/js/`.
