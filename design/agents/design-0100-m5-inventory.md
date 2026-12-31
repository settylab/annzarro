# M5 inventory: what can be simplified in AnnZarro, measured (design for 0.10.0)

Fable design agent, 2026-12-15. Source: the operator's decision of 2026-12-15 on the order of 0.10.0 (M5 rules and
"First deliverable"). Measured at `5c1c5bc92` (the integration branch; merge base with main `834817ee2`, main head
`864cd0ac1`). No product code and no test is changed here. Six measurements ran in parallel, each with its own scripts
under `design/agents/m5-tools/`, planted positive and negative controls, and an independent cross-check of its totals;
I read all six, and checked a sample of their items against the tree myself (A.9).

**Kept current, 2026-12-16** (operator's ruling on ownership): ownership, hot files and the Owner column were recomputed
at `5c0ca041b` against main `47a814302` (v0.9.5). The result is section A.5a, which replaces A.5's table and its
coordination paragraph; the measurements of Part B stay as taken at `5c1c5bc92`.

**How to read.** Part A is the result: the ranking, the slice plan, what must be coordinated with main, and the
questions. Part B (sections 1 to 6) is the measurement behind it, one section per instrument. `DATA/` is the output
folder of a run (`m5-tools/README.md`); every number names its command there. Net cuts and agent-days are **chosen
estimates** from reading; measured numbers are marked by their section.

## A.1 The result in twelve lines

1. **There is no large removable mass.** Everything the six instruments found adds up to about 4,300 product lines
   (1.9 % of 228,750), up to about 5,700 (2.5 %) if the operator answers every open decision with "remove", and to
   3,500 to 4,700 test lines (1.1 to 1.5 % of 311,105) with no assertion touched.
2. **Copied code is rare**: 3.6 % of JavaScript and 4.3 % of Python lines lie in a clone (section 1). Merging all 28
   clusters worth merging nets about 3,300 lines.
3. **Complexity is spread thin**: 62,271 decision points; the 74 functions over 40 hold 7 % of them, and 54 % sit in
   functions of 10 or less (section 2). Rewriting the worst functions cannot give a large reduction; about 540
   decisions (0.9 %) can really go from the worst 25, the rest is true branching or would only move.
4. **Dead code is small**: 468 lines at high confidence, 193 at medium, and 1,212 lines that only tests keep alive
   (section 3). The larger finding is surface: 885 of 3,969 JavaScript exports have no importer in the product.
5. **Legacy code is small**: 905 registered lines; 59 can go now, 310 need an operator decision, 536 stay because
   users' files and links depend on them (section 5).
6. **The tests assert almost nothing twice**: 7 duplicate tests in 14,240. The removable part of the suites is support
   code written again per file: the same import block in 372 files, the same port helper in 98 (section 6).
7. **What does repeat is a pattern, not a block**: code written once for cells and once for genes (and obs/var,
   obsm/varm, obsp/varp), and code written out per axis. It accounts for most of the larger items of sections 1 and 2.
   It is worth one rule for the whole tree (Q57).
8. **Every front-end ratchet has slack 0** (section 4), the length ceiling counts comments, and the idiom ceilings are
   per file: a slice that moves code into a shared module needs a stated accounting, or it reads as a rise (Q58).
9. **Almost everything is main-owned**: 716 of 869 product modules, 90 % of the decisions, and every target of any
   size. The heaviest modules are also the busiest on main (28 of the 30 heaviest changed at least five times in 30
   days). M5 is therefore mostly work on main's code, to be agreed with the laptop slice by slice (A.5, Q48).
10. **Recommended programme**: the deletions, the pure twins, the test support code and the guard fixes first: 17
    slices, about 13 agent-days, about −1,400 product lines (more under Q50) and −2,000 test lines, low risk. Then the
    shared modules (about 17.5 days, −1,400). The cuts in the hottest plot and route code (about 14 days, −1,500) only
    where the laptop agrees, each after a characterisation test (A.4).
11. **What M5 will not do**: it will not make the code base noticeably smaller. At full scope the product shrinks by
    about 2 %. Its value is fewer parallel implementations to keep in step and tighter guards, not line count. The
    maintenance cost of the agent layer, which was the operator's concern, is decided by the one-source work, not here.
12. Fourteen questions for the operator, Q48 to Q61 (A.7), each with a recommendation.

## A.2 Baseline at `5c1c5bc92`

| Measure | Value | Section |
|---|---|---|
| Product modules, lines, code lines | 869; 228,750; 153,586 | 2.2 |
| JavaScript / Python lines | 153,016 / 75,734 | 2.2 |
| Functions; decisions; worst function | 21,149; 62,271; 183 | 2.2 |
| Functions over 10 / 20 / 40 | 1,579 / 401 / 74 | 2.2 |
| Lines in a clone, JavaScript / Python (either pass) | 5,572 (3.64 %) / 3,271 (4.32 %) | 1.2 |
| Dead, high / medium; alive through tests only | 468 / 193; 1,212 lines | 3.1 |
| JavaScript exports without a product importer | 885 of 3,969 | 3.1 |
| Legacy register: keep / ask / remove | 536 / 310 / 59 lines | 5.1 |
| `static/js` files over 600 lines; lines above the floor | 53 of 623; 33,921 | 4.1 |
| Python product files over 600 / 1,000 / 1,500 lines | 36 / 13 / 5 (no ceiling exists) | 4.5 |
| ESLint warnings against the cap | 178 / 178 | 4.2 |
| Test files, test functions, lines | 1,581; 14,240; 311,105 | 6.2 |
| Collected Python ids | 21,417 (0 collection errors) | 6.2 |
| Test support code, identical / with near-identical | 3,500 / 4,679 lines | 6.5 |
| Main-owned product modules; their share of decisions | 716 of 869; 90 % | 2.3 |
| Product files main changed since the merge base | 1 (`plot-make-helper.js`; one more is new on main) | A.5 |

Known fault of the file list: three Electron test files (455 lines) are classed as product JavaScript in
`files.tsv`. Sections 1 and 2 include them (0.3 % of JavaScript lines); section 3 leaves them out (635 modules). The
classifier is left as it is so that a rerun at this commit reproduces these numbers; it is corrected with the first
baseline of slice work.

## A.3 Targets, ranked

Net = product lines removed after the shared code is written (chosen estimate; section 1.6 says the error is easily a
third). Dec = decisions removed where section 2.6 estimated them. Risk L, M, H. ch30 = commits on main in 30 days to
the busiest file touched. Days = agent-days for build and review rounds (chosen). "Per day" ranks the cut against the
cost. All main-owned unless marked B (branch only).

| Rank | Target | Net | Dec | Risk | ch30 | Days | Per day | Section |
|---|---|---|---|---|---|---|---|---|
| 1 | Test support: one module for the Playwright import block, `_free_port`, the `browser` fixture | −1,580 tests | 0 | L (wide: about 400 files) | n/a | 1.5 | 1,050 | 6.5 |
| 2 | Dead JavaScript, high confidence (`jquery-helpers.js` 142, six more files) | −224 | small | L | 78 | 0.5 | 450 | 3.3 |
| 3 | Dead CSS rules in `styles.css` | −199 | 0 | L | 98 | 0.25 | 800 | 3.7 |
| 4 | Dead Python and the three unreachable legacy paths | −104 high, −138 medium | small | L | 14 | 0.5 | 480 | 3.6, 5.3 A |
| 5 | `panel-tracker.js`: `getFixedCells` / `getFixedGenes` as one function | −240 | −100 | L | 1 | 1 | 240 | 1.6 #2, 2.6 |
| 6 | Small JavaScript twins: `table-ui-make`, `plot-aesthetics-menu`, `table-data`, `populateColumnSelector`, pins and ranges | −295 | −45 | L to M | 56 | 2.5 | 120 | 1.6 #12, 19, 20, 25, 27 |
| 7 | Small Python twins: `metadata_extraction`, policies, helpers, uns routes | −220 | −35 | L | 22 | 1.75 | 125 | 1.6 #18, 21, 24, 26 |
| 8 | Code only tests keep alive (102 JavaScript bindings, 30 Python definitions) with the tests of that code | up to −1,212, and their tests | not measured | L per item; needs Q50 | 21 | 1.5 | up to 800 | 3.4, 3.6 |
| 9 | Test support: `server`, `page`, `served`, `large_server` fixtures, identical forms | −770 tests | 0 | M (names resolve per file) | n/a | 2 | 385 | 6.5 |
| 10 | Four source providers on one kit | −200 | not measured | M | 54 | 2 | 100 | 1.6 #5 |
| 11 | `cell-table.js` / `gene-table.js` on one core | −180 | not measured | M | 17 | 2 | 90 | 1.6 #6 |
| 12 | `data-manager.js` loaders per axis | −170 | not measured | M | 30 | 1.5 | 115 | 1.6 #7 |
| 13 | `zarr_reader.py` inside, and the two readers' shared parts | −210 | not measured | M | 14 | 2 | 105 | 1.6 #8, 16 |
| 14 | `group_boxes` family; `compute_stream` shell | −220 | not measured | M | 21 | 3 | 75 | 1.6 #9, 10 |
| 15 | Centring sliders, `drawGuarded`, history buttons, panel shell, element builder, small helpers | −410 | not measured | M | 121 | 5 | 80 | 1.6 #11, 13, 15, 17, 22, 23 |
| 16 | Table split traces of `createPlot` and `updateNow` | −250 to −420 | −100 | H | 78 | 3 | 110 | 1.6 #4, 2.6 rows 1, 8 |
| 17 | `buildPlotLayout` per axis | −200 | −90 | H (no test names it) | 78 | 2 | 100 | 2.6 row 2 |
| 18 | `cell-plot.js` / `gene-plot.js` as one entity panel | −500 | not measured | H | 25 | 4 | 125 | 1.6 #1 |
| 19 | `data_routes.py`: route decorator and per-axis twins | −350 | not measured | H (status codes are the API) | 22 | 3 | 115 | 1.6 #3 |
| 20 | `createFilterMask`, `highlightFocusedEntity`, `loadAxisData` | −170 | −60 | H | 78 | 2 | 85 | 2.6 rows 6, 14, 16 |
| 21 | Legacy that needs a decision (never-released forms, the passed deprecation, unused API, browser fallbacks) | up to −240 | not measured | by decision | 115 | 1.5 | 150 | 5.2 |
| 22 | Tests: 7 duplicates, parametrising, one reader contract class, Node DOM stubs | −60, −30 to −170, 0 to −250, −120 tests | 0 | L to M | n/a | 2.5 | 100 | 6.4, 6.6 |

Not targets: the items of "Not worth merging" (1.6), true domain branching (2.6 rows 5, 9, 11, 15, 19, 23, 25), the
zarr 2 library (Q54), and everything a one-source lane already rewrites (the agent layer's hand lists, `check.py`,
the schema descriptors, the tool modules).

Product total of ranks 2 to 20 without rank 8: about −4,300 lines; with rank 8 in full and rank 21, about −5,700. Decisions: 430 are
estimated; the items without an estimate are mostly mirrored code, where a merged pair loses about half its
decisions, so a total between 1,000 and 1,500 (about 2 %) is plausible and not measured.

## A.4 Slice plan

Rules for every slice (from the operator's M5 rules, with what the measurement adds):

- One slice is one concern and one small diff. It names its modules, its pinning tests, and its measured before and
  after (A.6). No slice waits for another unless the table says so.
- Behaviour is pinned by existing tests. Where no test names the code (marked "char. test first"), the slice begins
  with a characterisation test, committed and green **before** the change, in its own commit.
- No assertion is loosened. A test leaves only as section 4.7 describes (`--lower <file>`, its output in the commit
  message), and only under the answer to Q50.
- Ratchets: ceilings are lowered in the same commit. A per-file rise caused by a move is stated with the totals (Q58).
- Per-change gate: the slice's tests, `annzarro/tests/static`, lint and the Node suites; the full suite before merge.

Sizes: S up to 0.5 day, M 1 to 2, L 3 or more. "Owner": M = main-owned modules (to be agreed with the laptop before
any code is touched, A.5), B = branch only.

**Wave 1: deletions and guards (no behaviour changes).** About 5 days, −665 product lines without slice 1h, the guards tightened.

| # | Slice | Modules | Pinned by | Net | Days | Owner |
|---|---|---|---|---|---|---|
| 1a | Dead exports of `jquery-helpers.js` | `static/js/utils/jquery-helpers.js` | lint, Node suites, `test_new_modules.py`, browser L1 | −142 | 0.25 | M |
| 1b | Other dead JavaScript bindings (3.3), `temp.js` | `table-ui-make.js`, `plot-make.js`, `legend-options.js`, gene-set services, five more | the same | −82 | 0.25 | M |
| 1c | Dead CSS rules (3.7, the high rows) | `static/css/styles.css` | `test_layout_css.py`, browser suite | −199 | 0.25 | M |
| 1d | Dead Python, high (3.6) and the unreachable legacy (5.3 A) | `server/server.py`, `store_confine.py`, `auth.py`, `zarr_reader.py:666-681`, `panel-manager.js:1094-1097`, six more | server and core suites | −104 | 0.5 | M (7 lines B, A.5a) |
| 1e | Dead Python, medium: three `ZarrReader` methods, `validate_session`, `get_output_directory` | `core/zarr_reader.py`, `server/auth.py`, `desktop/builder.py` | core and server suites; each name searched again at the slice's commit | −138 | 0.5 | M |
| 1f | Guards: tests taken over by `import *` and Node subtests enter the test ratchet; unused top level functions fail lint; stale waivers removed (about 228); stale fixed-wait slack (9) lowered | `tests/static/test_test_ratchet.py`, `test_names.json`, `eslint.config.mjs`, `fixed_waits_legacy.json` | their own positive controls | 0 | 1 | M; the test ratchet half B (A.5a) |
| 1g | Surface: `export` removed from 225 names used only in their own module | 118 in `utils`, 70 in `panels`, 37 elsewhere | lint, Node suites (a test importing one fails at once) | 0 lines, −225 exports | 0.5 | M |
| 1h | Code only tests keep alive, with its tests (needs Q50; item by item, the waived ones first) | 67 JavaScript files, `zarr_reader.py` (5 methods, 257 lines), others | the rest of each suite | up to −1,212 and the tests | 1.5 | M; `schema/vocabulary.js` B (A.5a) |

**Wave 2: pure twins and test support.** About 8.5 days, −755 product lines, −1,800 to −2,200 test lines.

| # | Slice | Modules | Pinned by | Net | Days | Owner |
|---|---|---|---|---|---|---|
| 2a | `fixedEntities(entity)` | `panels/table-utilities/panel-tracker.js`; callers `main.js`, `gene-signature.js`, `session-manager.js` | char. test first; then `pairwise-columns.test.mjs`, `table-entity-choices.test.mjs` | −240, −100 dec | 1 | M |
| 2b | Table column population and selected item, one per entity | `table-ui-make.js`, `table-data.js` | table Node suites, browser table tests | −130 | 1 | M |
| 2c | Focused column option; the theme handlers that are one call | `panel-ui-update.js`, `plot-aesthetics-menu.js` | `panel-axis-selector.test.mjs`, plot theme tests | −105, −45 dec | 1 | M |
| 2d | Small twins: remembered lists, range merging, the two `post` clients | `ui/select-filter.js`, `dataset-browser-model.js`, two clients | their Node tests | −60 | 0.5 | M |
| 2e | `metadata_extraction` obs/var and obsm/varm | `core/metadata_extraction.py` | char. test first (only `test_process_file_cache.py` names the module) | −90, −35 dec | 0.75 | M |
| 2f | Python small helpers, the two policies, the uns routes' shared handler | `core/group_boxes*.py`, `server/*_policy.py`, `zarr_routes.py`, `atomic_store.py` | server and core suites | −130 | 1 | M |
| 2g | Test support, self-contained: one module for the Playwright import block, `_free_port`, the `browser` fixture; Node `mkEl` to `fake-dom.mjs`; `_fresh_limits` to a conftest | about 400 browser and e2e files, 19 Node files, 15 server files (B) | every touched test, unchanged | −1,700 tests | 1.5 | M (by script, Q61); `_fresh_limits` and 26 files B (A.5a) |
| 2h | The 7 duplicate tests | `tests/agent/test_error_text.py` (B), `tests/js/cell-gene-model.test.mjs`, `tests/server/test_agent_view_form.py` (B) | the kept tests of 6.4 | −67 tests | 0.25 | B, one M |
| 2i | Parametrising inside one file (13 clusters); the reader contract class after its 8 unread pairs are read | `tests/core/test_h5ad_reader.py`, `test_zarr_reader.py`, seven more | the names merge, none lost | −30 to −400 tests | 1.5 | M; one file B (A.5a) |

**Wave 3: shared modules.** About 17.5 days, −1,390 product lines, −770 test lines. Each is one new module and its first users; a
second slice may move further users.

| # | Slice | Modules | Pinned by | Net | Days | Owner |
|---|---|---|---|---|---|---|
| 3a | `utils/source-kit.js` for the four providers | `group-stat-source.js`, `table-stat-source.js`, `cell-group-source.js`, `score-source.js` | `group-sources.test.mjs` and the provider suites | −200 | 2 | M (ch30 54) |
| 3b | `table-panel-core.js` | `panels/cell-table.js`, `gene-table.js` | table browser tests | −180 | 2 | M |
| 3c | `axisLoader`, `focusHistory` | `data-manager.js` | data-manager Node suites; closure-let ratchet | −170 | 1.5 | M (ch30 30) |
| 3d | Reader parts: sparse branches, pagination, the uns walk, `reader_common.py` | `core/zarr_reader.py`, `h5ad_reader.py` | `test_zarr_reader.py`, `test_h5ad_reader.py`, `test_h5ad_parity.py`, the zarr 2 lane | −210 | 2 | M |
| 3e | `group_boxes_common.py` | `core/group_boxes*.py`, `group_features.py` | group boxes suites (bit-for-bit replies) | −110 | 1.5 | M |
| 3f | Stream shell and error frame | `server/routes/compute_stream.py`, `cell_groups.py`, `gene_score.py` | the two route suites (6.4 lists their shared contract) | −110 | 1.5 | M |
| 3g | Test fixtures `server`, `page`, `served`, `large_server`, identical forms only | browser files | every touched test | −770 tests | 2 | M; 10 files B by the script (A.5a) |
| 3h | Centring sliders; `drawGuarded`; history buttons; panel listeners | `listeners.js`, `cell-gene.js`, `main.js`, the three closure panels | their Node and browser suites | −280 | 3 | M (ch30 121) |
| 3i | One element builder; `fmt`, `isObject`, escape to one home | `ui/dom.js` (new), five builders, about 50 files by one line each | html-sinks test, Node suites | −130 | 2 | M; `agents/dom.js` B (A.5a) |

**Wave 4: the hottest code.** About 14 days, −1,470 product lines, about −250 decisions. Each begins with a
characterisation test, and each needs a quiet window on main for its files.

| # | Slice | Modules | Pinned by | Net | Days | Owner |
|---|---|---|---|---|---|---|
| 4a | Table split traces | `plot-make.js` (`createPlot`), `plot-update.js` (`updateNow`) | char. test first; `plot-generation.test.mjs`, `panel-coverage-live.test.mjs` | −250 to −420, −100 dec | 3 | M (ch30 78) |
| 4b | `buildPlotLayout` | `plot-make.js` | char. test of the layout object first | −200, −90 dec | 2 | M |
| 4c | Scope predicate, focused point accessor, mirrored source branches | `plot-make.js`, `plot-update.js` | `hide-filters.test.mjs`, `focus-highlight.test.mjs`, `axis-coverage.test.mjs` | −170, −60 dec | 2 | M |
| 4d | One entity plot panel | `panels/cell-plot.js`, `gene-plot.js` | plot panel browser suites | −500 | 4 | M (ch30 25) |
| 4e | Route decorator and per-axis handlers | `server/routes/data_routes.py` | `test_server_endpoints.py`, `test_store_conformance.py` (status codes and messages) | −350 | 3 | M (ch30 22) |

**Totals** (chosen estimates): 31 slices, about 45 agent-days; product about −4,300 lines without slice 1h and the
legacy decisions, about −5,700 with them; tests about −2,600 to −2,900 lines. Waves 1 and 2 give about a third of the
product cut and two thirds of the test cut for under a third of the days, at low risk.

**If it must be smaller**: waves 1 and 2 only (about 13 days). **Never first**: wave 4; its files are where main works most.

## A.5 Main-owned modules, and what must be coordinated

A module is main-owned if it exists on `origin/main` (`864cd0ac1`), and hot if main changed it since the merge base
(`git log --name-only 834817ee2..origin/main`). churn30 (commits on main in the 30 days before its head) is the
better measure of contention, because the merge base is one day old. Source: `DATA/files.tsv` (`m5-tools/files.py`).

| Class | Files | Lines | Main-owned | Hot |
|---|---|---|---|---|
| Product JavaScript | 638 | 153,016 | 553 (145,535 lines) | 1 |
| Product Python | 231 | 75,734 | 163 (62,419 lines) | 0 |
| Node tests | 517 | 83,782 | 481 | 0 |
| Python tests | 511 | 105,451 | 414 | 0 |
| Browser and e2e tests | 555 | 121,964 | 533 | 0 |

Since the merge base main changed five files: `CHANGELOG.md`, `docs/user-guide/cell-and-gene-plots.md`,
`static/js/panels/plot-utilities/plot-make-helper.js` (hot), and two new ones, `static/js/utils/scene-drag-capture.js`
and `annzarro/tests/browser/test_3d_drag_outside.py`. No slice names the hot file; slices 4a to 4c work beside it.

**Must be coordinated with the laptop, through the operator, before any code is touched: every slice marked M**, which
is all but 2h (two of its three files) and the `_fresh_limits` part of 2g. In order of contention:

| Contention | Slices | Why |
|---|---|---|
| Highest (ch30 over 50) | 4a, 4b, 4c, 3h, 3a, 1c, 2c | `plot-make.js` 78, `plot-update.js` 47, `cell-gene.js` 121, `main.js` 115, `styles.css` 98, the providers 52 to 54, `panel-ui-update.js` 56 |
| Wide but shallow | 2g, 3g, 3i, 1g | hundreds of files, one mechanical change each; best made by a script on main at a moment the laptop chooses and rebased by rerunning the script (Q61) |
| Low (ch30 under 20) | 1a, 1b, 1d, 1e, 2a, 2b, 2d, 2e, 2f, 3b, 3d, 3e, 1f | few files, rarely touched on main |
| Medium | 3c, 3f, 4d, 4e, 1h, 2i | ch30 20 to 30, or many small files |

**Branch only** (no coordination needed): the agent layer (`static/js/agents`, `annzarro/agent`,
`annzarro/server/agent`: 110 modules, 4,735 decisions) and its tests. The measurement found little there that the
one-source lanes do not already own: 9 dead lines, the duplicate tests of 2h, one shared fixture.

## A.5a Ownership under the ruling of 2026-12-16 (recomputed at `5c0ca041b` against main `47a814302`)

The operator's ruling (2026-12-16, item 4) answers Q48: **a slice on main-owned modules is done by the laptop on main,
chosen by where bugs recur; the nexus keeps this inventory and `m5-tools/` current and may propose slices, and
implements only the branch-owned parts.** "M" in A.4 now means "the laptop's, on main"; "B" means "the nexus's, on
the branch". Measured with `files.py --ref 5c0ca041b --main 47a814302 --base 834817ee2` and `git cat-file -e
origin/main:<path>` for each module a slice names (control: `files.py` at `5c1c5bc92` against `864cd0ac1` reproduces
A.5's table).

| Class | Files | Lines | Main-owned | Hot (changed on main since the merge base) |
|---|---|---|---|---|
| Product JavaScript | 643 | 153,656 | 553 (145,563 lines) | 30 |
| Product Python | 246 | 80,785 | 163 (62,433 lines) | 5 |
| Node tests | 528 | 86,846 | 481 | 2 |
| Python tests | 542 | 114,677 | 414 | 3 |
| Browser and e2e tests | 556 | 122,279 | 533 | 10 |

- **Main-owned product modules: 716 of 889** (was 716 of 869): all 20 product files added since are branch-only.
- **Main moved**: 47 commits since the merge base touch 88 paths (45 product JavaScript, 5 product Python); 26 files
  are new on main and absent on the branch until v0.9.5 is merged (13 product JavaScript, the `colour-entries` family
  among them). `files.py` lists only files present at `--ref`, so **a main-owned slice takes its baseline with `--ref`
  at the main commit**.
- **18 slices now name a hot module**: 1b, 1c, 1d, 1e, 1h, 2a, 2c, 2d, 2g, 3a, 3c, 3d, 3g, 3h, 4a, 4b, 4c, 4e
  (`plot-make.js` 2 commits, `main.js` 2, `cell-group-source.js` 4, `zarr_reader.py` 1, `data_routes.py` 1, …). A.5's
  "no slice names the hot file" no longer holds. churn30 of the files A.5 quotes moved by 0 to 4.

**Owner of each slice.** 23 slices are wholly main-owned; 8 are mixed; none is wholly branch-owned.

| Owner | Slices | Days | Product net | Test net |
|---|---|---|---|---|
| Laptop, on main | 1a, 1b, 1c, 1e, 1g, 2a to 2f, 3a to 3f, 3h, 4a to 4e (23) | 34.5 | about −4,050 | 0 |
| Mixed: the laptop's on main, with a branch part for the nexus | 1d, 1f, 1h, 2g, 2h, 2i, 3g, 3i (8) | 10.25 | −234, and up to −1,212 for 1h | −2,570 to −2,940 |

| Slice | The nexus's part (branch-only) |
|---|---|
| 1d | 7 lines in 4 files: `server/agent/guard.py` 3, `agent/render.py` 2, `server/agent/proposal_form.py` and `renders.py` 2 (A.4 said 2 lines) |
| 1f | `tests/static/test_test_ratchet.py` and `test_names.json` are not on main; `eslint.config.mjs` and `fixed_waits_legacy.json` are |
| 1h | `panels/schema/vocabulary.js` (`kindsUsed`, `KINDS`, 15 lines) |
| 2g | `_fresh_limits` (14 files by `^def _fresh_limits\(`; A.4 said 15), and 26 branch-only Python test files that carry the import block, `_free_port` or `browser`: by rerunning the laptop's script on the branch after the merge |
| 2h | `tests/agent/test_error_text.py`, `tests/server/test_agent_view_form.py` (58 of 67 lines); `cell-gene-model.test.mjs` (9 lines) is main's |
| 2i | `tests/browser/test_agents_page.py` (about 12 lines) |
| 3g | 10 of the 221 browser files, by the script |
| 3i | `static/js/agents/dom.js` (86 lines), one of the five builders |

The nexus's whole implementing share is about 108 product lines, about 130 test lines, the scripted reruns of 2g and
3g, and the test-ratchet half of 1f.

**The test ratchet is branch-only.** `test_test_ratchet.py` and `test_names.json` do not exist on main, so the
`--lower <file>` procedure of 4.7, which A.4 requires of every slice that removes a test (1h, 2i, the main part of
2h), cannot be run on main. Either the ratchet lands on main first (it needs no agent code; proposed in
`design-0100-main-first.md`), or a main slice that removes a test lists the removed names in its commit message and
the branch lowers the ratchet at its next merge of main.

**Not re-measured**: 1g's 225 names and the file lists of 1h (`dead_js.mjs`, `dead_py.py` were not rerun); line
references of section 3.6 in the three branch-only files that moved (`render.py:123`, `proposal_form.py:26`,
`renders.py:62`) and `schema/vocabulary.js` (`kindsUsed` at 110, `KINDS` at 45) are updated when 1d and 1h are
baselined. `legacy_register.tsv` row `set-pre04-check` was moved to `check.py:1098-1099,1206-1208,1212-1214` (the
text is unchanged; `legacy.py --check` passes again).

## A.6 How a slice is measured

Before and after, at the slice's base commit and its head, with the scripts of `m5-tools/` (`README.md` there):

1. `files.py` for both commits (two `DATA` folders).
2. `complexity.py --data AFTER --against BEFORE`: per module lines, code lines, functions, decisions, maximum; every
   function that changed. **The figures a slice reports are code lines and `decisions`**, not physical lines (the
   length ceiling counts comments) and not `cc_sum` (which rises when code is only split).
3. The instrument of the slice's kind: `dup.py` (the cluster is gone), `dead_js.mjs` / `dead_py.py` / `dead_web.py`
   (the item is gone, nothing new appeared), `legacy.py --check` (the register row is deleted or moved),
   `tests_dup.py` and the collected id count (no id lost except those named), `ceilings.py` (every ceiling lowered).
4. The slice's report gives a table: module, lines, code lines, decisions, before and after; the tests removed, by
   name, with the kept test that makes each assertion.

The scripts are deterministic (two runs gave byte-identical outputs) and need no network.

## A.7 Questions for the operator (QUESTIONS.md Q48 to Q61)

Each has a recommended answer, which is the meanwhile for planning; no code is touched on any of them.

1. **Q48. Where M5 lands.** Answered by the ruling of 2026-12-16 as recommended (A.5a). Recommended: slices on main-owned modules are built from main and land on main, in the
   laptop's order; the agents branch takes them by its regular merge of main. Branch-only slices land on the branch.
2. **Q49. How much of M5.** Recommended: waves 1 and 2 now (about 13 agent-days), wave 3 slice by slice as the laptop has
   room, wave 4 only on the laptop's word. Full scope is about 45 days for about 2 % of the product.
3. **Q50. May a test leave with the code it alone keeps alive?** Recommended: yes, item by item, each named in the
   commit with the ratchet's `--lower` output; and the 7 duplicates of 6.4.
4. **Q51. Characterisation tests first.** Recommended: yes; a slice on code no test names starts by adding one.
5. **Q52. Stored forms that no release wrote** (133 lines). Recommended: remove, after corpus entries made from the
   v0.8.0 and v0.9.0 tags show that no release wrote them; keep if a test site served such builds to users.
6. **Q53. The start-directory `config.yaml`**, announced to stop in 0.8. Recommended: remove in 0.10.0 with a
   changelog line.
7. **Q54. The zarr 2 library.** Recommended: keep through 0.10.0; decide at 1.0.
8. **Q55. API no page uses** (`GET /core/datasets`, `dataset_id`, `run_export`, `ZarrReader.load_progressively`).
   Recommended: keep the documented route; remove `run_export` and the alias; keep the public method.
9. **Q56. A stated minimum browser** (23 lines of fallbacks). Recommended: not in M5.
10. **Q57. One rule for mirrored code** (cells and genes, obs and var, per axis). Recommended: a new rule for new
    code now; existing pairs converted in the order of A.4, the two plot panels last.
11. **Q58. Ratchet accounting for a move.** Recommended: a per-file rise is allowed when the total does not rise and
    the commit states both; slices are judged on code lines and decisions.
12. **Q59. Tighten the guards** (slice 1f, 1g). Recommended: yes.
13. **Q60. Order against the one-source work and M3b.** Recommended: waves 1 and 2 beside them now (other files);
    slices that touch a file a one-source lane edits wait for that lane.
14. **Q61. The wide test-support change** (about 400 main-owned test files). Recommended: one scripted change on
    main at a moment the laptop names.

## A.8 What could not be measured

| Not measured | Consequence |
|---|---|
| Logic held in both languages (JavaScript and Python ports) | not in the duplication totals; the one-source design (section 7 there) owns it |
| Clones with inserted statements; duplicates of tests written in different words | the clone and duplicate-test totals are floors |
| Decisions removed by most duplication items | the decision total of A.3 is a range, not a sum |
| Coverage: which tests execute a function | pinning is by name match; "char. test first" marks the known gaps, others may exist |
| Unused parameters, locals, object properties, Python nested functions, names shared by two definitions | dead code is a floor |
| CSS and HTML duplication; template blocks | not in any total |
| Wall time of the suites, and what shared fixtures would save | no estimate; the 7 duplicates save under 1 s |
| Whether test builds were served to users; which external tools call the HTTP API | Q52 and Q55 need the operator's knowledge |
| The yield of fixture factories beyond identical forms (about 8,000 lines is an extrapolation) | not planned |
| The removal estimates themselves | none was tried; each slice measures its own |

## A.9 Checks made on the measurements

- Each section's totals were cross-checked by its author against an independent count (1.3, 2.1, 3.8, 4.9, 5.7, 6.2),
  and each detector has planted positives and negative controls (`--selftest`, `--plant`).
- The sections agree where they overlap: product lines 228,750 in sections 1, 2 and the file list; 635 JavaScript
  modules in section 3 = 638 less the three Electron test files; 14,240 test functions (section 6) against 14,255
  listed names (section 4), the difference explained in 6.2; the tracker twins, the table split traces and the
  per-entity loaders are found independently by sections 1 and 2.
- Checked by me at `5c1c5bc92` with `git grep -w` over the commit: `toggleLoading`, `attachHandlers`,
  `collectFormData`, `createContentWithSubtabs`, `filterDataPoints`, `get_app_instance`, `refusal_in`,
  `_hash_password`, `tile-type-option` and `source-tile-option` each occur in their defining file only; the two
  halves of `panel-tracker.js` (lines 15 to 161 and 167 to 313) are equal line for line once `obsp`/`varp` and
  cell/gene are folded; the first five tests of `tests/agent/test_error_text.py` equal those of
  `tests/server/test_info_error_text.py` but for one unused argument.
- One disagreement between sections, resolved: section 4 suggests a shell for the four closure panels (5,920 lines
  together) by shared function names; section 1 measured those panels' bodies and found under 0.3 shared windows and
  76 + 57 + 26 shared lines. The plan takes section 1's figure (slice 3h, part of −280).

---

# Part B: the measurements

## 1. Duplication in product code

Measured at `5c1c5bc92` on the product classes of `DATA/files.tsv`: `js` (638 files, 153,016 lines) and `py` (231 files,
75,734 lines). Tests are a secondary total only. Nothing in the product was run or changed.

**Result in four lines.** Copied code is rare: 3.6 % of JavaScript lines and 4.3 % of Python lines lie in a clone under either
normalisation. What there is sits in few places: parallel implementations per entity (cells and genes, obs and var) and
long handlers that repeat a branch. Merging every item of 1.6 is estimated to cut about 3,300 lines net (1.4 % of the
product; an estimate from reading, not a measurement). Small helpers repeated per module are many but cost few lines.

### 1.1 Method

| Point | Chosen value |
|---|---|
| Tokens | JavaScript: espree 11.2.0 (`m5-tools/dup_js_tokens.mjs`). Python: `tokenize` (`m5-tools/dup.py`). Comments, blank lines and Python docstrings are dropped, so a licence header is never a token |
| Exact pass | every token by kind and text; window 50 tokens (chosen) |
| Renamed pass | identifiers, strings, numbers, templates and regular expressions become one placeholder per kind; window 70 tokens (chosen) |
| Masked | import statements in both passes; in the renamed pass also every outermost array or object literal (list, dict, set, tuple) of 30 tokens or more that holds no function (data tables) |
| Extension | two equal windows whose preceding tokens differ start a pair, extended forward token by token |
| Repeated shapes | a renamed pair whose variety (distinct 6-grams / 6-grams) is under 0.2 is dropped. Chosen after reading what 0.5 dropped: it removed `panel-tracker.js` (a real clone, variety 0.217); 0.2 drops 30 JS and 5 Python pairs, read as word tables, `argparse` and route registration lists (`DATA/dup_low_variety_*.tsv`) |
| Clusters | union-find over the two ends of each pair and over ends in one file that overlap by more than half of the shorter |
| Lines | lines that carry a token of an instance; redundant = lines of all instances minus the largest; totals count a line once |

Controls: `dup.py --plant` writes twelve files; `--check-plant` passes (exact copy found by both passes with exact line
ranges, renamed copy found by the renamed pass only, unrelated file and 30-row data table not reported). Line and token
totals agree with independent counts: lines with `awk` over `files.tsv`; tokens 1,196,974 + 1,105,815 + 1,117,542 =
3,420,331, the count the token dump prints (the third term is `scripts/plotly/…min.js`, class `tool`).

### 1.2 Totals (`DATA/dup_summary.json`, written by `dup.py`)

| Group | Lines | Exact: lines, % of lines, % of code lines | Renamed: the same | Either pass | Redundant, exact / renamed | Clusters, exact / renamed |
|---|---|---|---|---|---|---|
| js product | 153,016 | 3,407, 2.23 %, 3.33 % | 4,611, 3.01 %, 4.51 % | 5,572, 3.64 %, 5.45 % | 1,832 / 2,493 | 176 / 144 |
| py product | 75,734 | 1,926, 2.54 %, 3.62 % | 2,494, 3.29 %, 4.69 % | 3,271, 4.32 %, 6.15 % | 1,102 / 1,544 | 108 / 84 |
| js tests (`tjs`) | 83,782 | 2,919, 3.48 % | 3,584, 4.28 % | 4,581, 5.47 % | 1,829 / 2,129 | 198 / 191 |
| py tests (`tpy` + `tbrowser`) | 227,304 | 16,204, 7.13 % | 16,527, 7.27 % | 21,665, 9.53 % | 11,829 / 11,734 | 695 / 513 |

Code lines are lines that carry a token (102,329 js, 53,167 py). Redundant is `redundant_union`. 69 of the 176 exact JS
clusters and 58 of the 108 exact Python clusters lie inside one file. Test clusters were not opened.

### 1.3 Independent checks

| Check | Its total | Agreement |
|---|---|---|
| pylint 4.2.0 duplicate-code, 6 lines, imports, docstrings, signatures and comments ignored (`m5-tools/dup_pylint.py`, Slurm) | 18 messages, 38 instances, 429 lines (373 with code); its own figure is 184 lines, 0.243 % | 317 of its 373 code lines (85 %) are in the exact pass, 326 in either. It marks 317 of the 1,926 exact lines: pylint compares files pairwise and never a file with itself (58 of 108 exact clusters are in one file; 890 exact lines are in clusters across files) and needs six whole equal lines where 50 tokens can be four |
| Line windows, 6 stripped lines of 120 characters or more, a file against itself included (`m5-tools/dup_linecheck.py`, no code shared with `dup.py`) | js 2,367 lines; py 1,087 lines | 2,087 of 2,367 (88 %) and 894 of 1,087 (82 %) are in the exact pass. The exact pass is larger (3,407; 1,926) for the same reason |

pylint's 0.24 % is therefore a floor that leaves out duplication inside a file, which is most of Python's.

### 1.4 Largest clusters (renamed pass R, exact pass E; all files main-owned; ch30 = churn30)

Full lists: `DATA/dup_clusters_{js,py}_{exact,renamed}.json`, `DATA/dup_clusters_top.txt`. Paths below `static/js/` and `annzarro/`.

| Id | Instances: file:lines (tokens, lines) | Redundant | ch30 |
|---|---|---|---|
| js R1 | `panels/cell-plot.js:488-637` (388, 70); `gene-plot.js:434-582` (388, 70); `cell-table.js:386-496` (348, 55); `gene-table.js:326-437` (348, 55) | 180 | 25, 12, 12, 17 |
| js R2 | `panels/table-utilities/panel-tracker.js:15-161` and `:167-313` (727, 128 each) | 128 | 1 |
| js R3 | `gene-plot.js:220-293` (336, 41); `cell-plot.js:254-314` (314, 39); `cell-plot.js:314-350` and `gene-plot.js:293-333` (155, 21) | 81 | 25, 12 |
| js R4 | `cell-table.js:226-350`; `gene-table.js:165-287` (575, 80 each) | 80 | 12, 17 |
| js R5 | `panels/plot-utilities/listeners.js:902-978` and `:978-1054` (451, 56); `:675-711` (179, 20) | 76 | 55 |
| js R6 | `utils/vocabulary.js:1137-1192` (507, 56); `:1073-1111`; `:1192-1219` | 67 | 177 |
| js R7 | `cell-plot.js:75-167`; `gene-plot.js:68-161` (379, 61 each) | 61 | 25, 12 |
| js R8 | `plot-utilities/plot-make.js:3305-3326`, `:3474-3495` (133, 20); `:3252-3271`, `:3431-3450` (137, 16) | 52 | 78 |
| js R9 | `utils/table-stat-source.js:294-329` (395, 30); `group-stat-source.js:594-628` (391, 29); `cell-group-source.js:618-641` (149, 15) | 44 | 9, 29, 52 |
| js R11 | `plot-utilities/plot-update.js:564-613` and `:703-751` (323, 41 each) | 41 | 47 |
| js E3 | `utils/score-source.js:264-279`; `cell-group-source.js:436-450`; `group-stat-source.js:386-400`; `table-stat-source.js:171-184` (122, 13 to 14 each) | 39 | 54, 52, 29, 9 |
| js E4 | `data-manager.js:2100-2119`, `:1550-1568`, `:1767-1785`, `:1956-1973` (61 to 96, 11 to 15) | 39 | 30 |
| py R1 | `server/routes/data_routes.py`, 35 instances; largest `:952-1077` (635, 68), `:1913-1972` (318, 41), `:1471-1530` (324, 36) | 607 | 22 |
| py E1 | `core/group_boxes_cells.py:108-134` (264, 22); `group_boxes_groups.py:228-253` (250, 21); `group_boxes.py:173-184` (155, 10); three more of 4 to 5 lines | 45 | 2, 2, 7 |
| py R2 | `core/group_boxes.py:486-507`, `group_boxes_cells.py:318-338` (298, 19); `group_features.py:696-708`; `group_boxes_groups.py:308-318` | 40 | 7, 2, 14, 2 |
| py E3 | `data_routes.py:2756-2795` (194, 19), `:2646-2681`, `:2694-2725`, `:2729-2734` (session routes) | 36 | 22 |
| py E4 | `server/routes/zarr_routes.py:501-530` (179, 22), `:535-573` (161, 21), `:446-464`, `:401-407` | 36 | 10 |
| py R3 | `core/zarr_reader.py:1712-1735`, `:1735-1758` (158, 17), `:1771-1781`, `:1758-1768` | 34 | 14 |
| py R4 | `core/metadata_extraction.py:260-303` and `:303-346` (294, 30 each) | 30 | 3 |
| py E6 | `zarr_reader.py:2526-2545`, `:1867-1885`; `h5ad_reader.py:1025-1044`, `:1001-1019`, `:969-982`; `reader.py:20-22` | 27 | 14, 10, 0 |
| py R7 | `server/routes/cell_groups.py:358-376` (147, 19), `:770-783`, `:551-562` | 26 | 21 |
| py R9 | `core/h5ad_reader.py:252-273`; `zarr_reader.py:1622-1643` (269, 22 each) | 22 | 10, 14 |

py R1 is a chain: 37 route handlers share a preamble and an error tail, and single linkage joins them. Its 607 lines are
an upper bound, not one extractable block.

### 1.5 Function and module level

Functions (`DATA/dup_functions_same_body.tsv`, `dup_functions_same_name.tsv`, `dup_functions_defs.tsv`, `dup_helpers*.tsv`):
11,372 JavaScript and 3,994 Python definitions. Bodies equal exactly in two or more places (8 tokens or more): 216 groups
with 576 redundant lines in JavaScript, 36 with 171 in Python. Equal after renaming only (25 tokens or more): 74 groups
with 625 lines, 36 with 230. Names defined in two or more files: 990 and 433, of which 299 and 67 have a near-identical
group (difflib ratio 0.8 or more on exact tokens).

| Helper | Definitions (command: `dup_helpers_defs.tsv`, or the grep named) | Shared home today |
|---|---|---|
| `fmt` (count with thousands separators) | 26 in 26 files; 18 are `Number(n).toLocaleString('en-US')`; `utils/gene-paste-preview.js:23` says `'en-GB'` | none |
| `isObject` | 18 in 18 files, 3 bodies (11, 6, 1) | none |
| `isNumber`, `isNum`, `finite` | 10 identical bodies in 10 files; the inline form `typeof x === 'number' && Number.isFinite` 53 times in 42 files (grep) | none |
| escape for markup | 10 definitions in 10 files, 8 bodies (`esc` three times in `panels/cell-count/draw-*.js`); `replace(/&/g` 9 times in 8 files (grep) | `utils/escape-html.js`, imported by 6 files (grep) |
| `clamp` | 14 in 12 files, 14 bodies; `Math.max(…Math.min(` inline 130 times in 67 files (grep) | none |
| element builders (`h`, `el`) | five full builders of 200 to 306 tokens (`admin/dom.js:23`, `agents/dom.js:13`, `panels/gene-set-utilities/dom.js:22`, `panels/partition-options/binning-control.js:94`, `panels/plot-utilities/el.js:3`) and six small ones; `document.createElement(` 365 times in 75 files (grep) | `gene-set-utilities/dom.js`, named in 17 files (grep) |
| POST JSON | `post` identical in `utils/cell-groups-client.js:64` and `utils/gene-score-client.js:77`; `'Content-Type': 'application/json'` 12 times in 11 files (grep) | `csrfFetch` |
| deep equality | no shared function; `JSON.stringify(a) === JSON.stringify(b)` 45 times in 32 files (grep); `norm` (`utils/closed-restore.js:80`) and `stableStringify` (`utils/url-history.js:135`) are one body | none |
| debounce | 3 definitions; `clearTimeout(` 139 times in 66 files (grep, call sites not read) | `utils/jquery-helpers.js:240` |
| `listen` and the listener list of a panel | 8 in 7 files, 5 identical | none |
| Python `_bad` | 9 in 9 files, 5 identical (`core/group_boxes*.py`, `group_features.py`, `gene_moments.py`) | none |
| Python `stamp`, `_now` | 12 in 12 files, 10 bodies | none |
| Python fsync of a directory | `core/dataset_panel_sets.py:720`, `core/h5ad_panel_sets.py:501`, `server/atomic_store.py:141`: one body | `server/atomic_store.py` |
| Python `_body`, `_user` of a route module | 3 identical each (`server/admin/*.py`; `server/agent/*_routes.py`, not main-owned) | none |

Modules (`DATA/dup_modules.tsv`: share of the smaller file's renamed 12-token windows found in the other, exact share,
shared function names; `DATA/dup_file_pairs_*.tsv`: lines two files share in clusters). 46 pairs reach 0.3, 16 reach 0.5.

| Pair or family | Lines | Renamed / exact share | Shared lines in clusters | ch30 | Read as |
|---|---|---|---|---|---|
| `panels/cell-plot.js`, `gene-plot.js` | 745, 667 | 0.88 / 0.66, 22 names | 325 | 25, 12 | one module with the entity as a parameter; the cell side has gained table sources, theme, legend levels, hover columns and the large plot |
| `panels/cell-table.js`, `gene-table.js` | 655, 667 | 0.66 / 0.52, 22 names | 221 | 12, 17 | one life cycle, two feature sets (methods against score options) |
| `utils/group-stat-source.js`, `table-stat-source.js`, `cell-group-source.js`, `score-source.js` | 936, 387, 803, 854 | 0.73 / 0.56 for the first two; 0.32 to 0.45 with the third | 174, 100, 87, 54 | 29, 9, 52, 54 | four providers written after one another ("The structure of the provider follows utils/group-stat-source.js", `table-stat-source.js:18-19`) |
| `panels/cell-count.js`, `cell-gene.js`, `cell-grouping.js` | 1,274, 1,782, 1,644 | under 0.3 | 76, 57, 26 | 87, 121, 65 | the same panel shell, different bodies |
| `panels/schema/cell-plot.js`, `gene-plot.js` (not main-owned) | 108, 106 | 0.91 / 0.76 | 84 | 0 | one descriptor twice |
| `core/group_boxes.py`, `group_boxes_cells.py`, `group_boxes_groups.py` | 564, 395, 623 | 0.45 and 0.43, 14 to 15 names | 108, 87, 42 | 7, 2, 2 | three shapes of one request, plan and compute scaffold |
| `server/routes/cell_groups.py`, `gene_score.py` | 916, 289 | 0.39 / 0.25 | 69 | 21, 11 | two streaming routes over `compute_stream.py` |
| `core/h5ad_reader.py`, `zarr_reader.py` | 1,053, 3,707 | under 0.3 | 106 | 10, 14 | two readers of one protocol (`core/reader.py`) |
| `server/dataset_sets_policy.py`, `refresh_policy.py` | 150, 128 | 0.52 / 0.31 | 21 | 4, 3 | two off / admins / all policies |

### 1.6 Proposals

Net is my estimate of lines removed after the shared code and the call sites are written; it is chosen by reading, and
the error is easily a third. All files are main-owned unless marked. Risk: L, M, H.

| # | Where (clusters) | Shared module and its interface | Net | Risk | Why the copies differ |
|---|---|---|---|---|---|
| 1 | cell-plot / gene-plot (R1, R3, R7; 325 shared) | `panels/entity-plot.js`: `createEntityPlotPanel({entity, pairwiseSlot, features})`; the two files become registrations | −500 | H: ch30 25 and 12; the gene side must not silently gain the cell side's features, so each is a named flag | the cell plot was extended (table sources, theme, legend levels, `dropGrant`, `cancelIndexBuild`), the gene plot was not |
| 2 | panel-tracker (R2; 256 lines in two functions) | `fixedEntities(entity)` looping over `x, y, z, color` | −240 | L: pure, ch30 1 | `obsp` against `varp`, cell against gene; each function also repeats one block four times |
| 3 | data_routes (py R1, E3, E5; 720 lines in clusters) | `@dataset_route(axis=…)` giving `dataset_path`, the reader and the error tail; obs/var, obsm/varm, obsp/varp and the `*_dataframe_columns` twins registered from one handler; `_json_body(required)` for the ten session routes | −350 | H: status codes and messages are the public API; ch30 22 | one handler per axis, written by copy; the session routes each word their own error |
| 4 | plot-make `createPlot` and plot-update `updateNow` (R8, R11; 319 + 178 inside, 63 across) | `plot-utilities/table-split.js`: `splitByTable(data, settings)` and `notInTableTrace(…)`, used by the numerical and constant branches of both | −250 | H: ch30 78 and 47, the hottest plot code | the constant and numerical colour branches each build the grey "Not in table" trace; update mirrors make |
| 5 | four source providers (R9, R10, E3, E8, E11; 174 + 100 + 87 + 54 shared) | `utils/source-kit.js`: `panelFacade(type)` (`panelOf`, `list`, `titleOf`), `drawSourcePlaceholder(host, notice, label)`, `refreshPanel(host)`, `openOwner(id, nextTo)` | −200 | M: ch30 up to 54; four notice vocabularies | each provider was written after the previous one; only labels, the type constant and the record's key fields differ |
| 6 | cell-table / gene-table (R4, R1; 221 shared) | `panels/table-utilities/table-panel-core.js`: `createTableCore({entity, hooks})` owning `refreshTable`, `onDataUpdate`, cleanup, getters | −180 | M: the halves diverge (methods; score options, `sourceRenamed`) | two features added on one side each |
| 7 | data-manager (E4, R16, R20, R22; 294 inside) | `axisLoader(axis)` for obs/var and obsm/varm; `focusHistory(entity)` for the two back/forward stacks | −170 | M: ch30 30, every panel calls it | obs and var, cell and gene written twice |
| 8 | zarr_reader inside (R3, E10, E15, E26; 363) | `_sparse_of(format, …)` for the three sparse branches; `_paginate(data, page, page_size)` for six `get_*_paginated`; one uns type walk for `get_uns_structure` and `get_anndata_structure` | −150 | M; several look unused beyond one route (`_load_sparse_matrix` and `load_progressively` are named in no other product file, grep): check the legacy section before merging | early reader code, one method per slot |
| 9 | group_boxes family (E1, R2, E12, E14, E16; 108 + 87 + 42) | `core/group_boxes_common.py`: a plan mixin (`n_cells`, `entries`, `layout`, `missing`, `estimate`), `_bad`, `feature_targets(work)`, `feature_status(…)` | −110 | M: numeric path, bit-for-bit replies are pinned | three request shapes over one engine, each copied with its fields |
| 10 | cell_groups routes inside and with gene_score (R7, R8, E9, E18, E21; 190 + 69) | into `routes/compute_stream.py`: `error_frame(exc, label)`, `stream(job, events, …)` shell, `admit(…)` | −110 | M: streaming error order | three `frames` generators and two route modules repeat the shell |
| 11 | listeners centring sliders (R5) | `centringSliderHandler(which)` and `colouredTraceIndex(plot, settings)` (also in `updateColorRangeDirect`) | −95 | M: ch30 55 | min and max mirror each other; one word differs (`'high'`, `'low'`) |
| 12 | table-ui-make (R17, E18; 149 inside) | `populateColumns(entity, …)`, one `selectedColumnItem` | −90 | L: ch30 21 | cell and gene table |
| 13 | panel shell of cell-count, cell-gene, cell-grouping (E14, E15; 76 + 57 + 26) | `panels/panel-shell.js`: `listeners()` (`listen`, `removeAll`), `datasetUpdate(…)`, `openPanel(id, nextTo)`, the `score-*` action table | −90 | M: ch30 87, 121, 65 | each new panel copied the last |
| 14 | schema cell-plot / gene-plot (84 shared; not main-owned) | `schema/plot-common.js`, as `schema/table-common.js` does for tables | −70 | L; do it inside one-source lane B, which edits these descriptors | slots and one label differ |
| 15 | element builders | `ui/dom.js`: `h(tag, props, ...children)`; the five builders import it | −70 | M: five dialects of props (`on`, `aria`, `data`, `class`) | each area wrote its own |
| 16 | h5ad / zarr readers (E6, R9; 106 shared) | `core/reader_common.py`: `column_position`, `uns_value(node, is_group, read)`, `minor_axis_scan` | −60 | M: h5py and zarr node types differ | the h5ad reader was written "as ZarrReader" (`h5ad_reader.py:411, 422`) |
| 17 | small JavaScript helpers (`fmt`, `isObject`, `isNumber`, escape, `clamp`, `listen`) | `utils/small.js` (or by topic): one export each; escape goes to the existing `utils/escape-html.js` | −60 | L; an import line replaces most one-line definitions, so the gain is one behaviour, not lines | written where needed; `'en-GB'` once |
| 18 | metadata_extraction (R4, R16, R27; 110 inside) | `_matrix_family(metadata, family, path_parts, obj)` for obsm and varm | −55 | L: ch30 3 | obsm and varm branches of one visitor |
| 19 | plot-aesthetics-menu (71 inside) | drop the five functions whose body is `applyThemeColors(plotContainer, settings)`; one handler table | −45 | L | kept as names after their bodies were unified |
| 20 | table-data `_loadColumnValues` (69 inside) | one loader by `{entity, type}` table | −40 | L | cells and genes |
| 21 | zarr_routes uns routes and the info dict shared with data_routes (E4, E7; 84 + 48) | one handler for both uns paths; `dataset_info_of(metadata, path)` | −40 | L; the alt route is "backward compatibility" by its own docstring: legacy section | a second route for an old URL form |
| 22 | cell-gene `redrawNow` / `redrawCells` (60 inside) | `drawGuarded(figure, coverage, tag)` | −35 | M: ch30 121 | two draw paths, one failure handling |
| 23 | main.js history buttons, session-manager panel collection, panel-manager (86, 44, 42 inside) | `wireHistoryButtons(entity)`; `collectPanelConfigs(warn)` | −60 | M: main.js ch30 115 | gene and cell; save and autosave |
| 24 | small Python helpers (`_bad`, `stamp`, `_body`, `_user`, fsync) | `core/errors.py: bad()`, `utils/clock.py: stamp()`, `server/atomic_store.fsync_dir` (exists) | −45 | L | written per module |
| 25 | small JavaScript twins: pins / recents, legend-below / modebar-anchor, `rgba` / `withOpacity`, range merging (`ui/select-filter.js:57`, `utils/dataset-browser-model.js:422, 503`), the two `post` clients | `rememberList(key, stampField)`, `watchAfterPlot(gd, fn)`, `mergeRanges(ranges)`, `postJson(url, dataset, body, signal)` | −60 | L | pairs made by copy |
| 26 | policies (21 shared), admin users password block (30), `core/__init__` reader configuration (23) | `mode_policy.check_config(yaml_key, config)`, `_password_of(body, username)`, `configure(reader, config)` | −45 | L | two of each |
| 27 | populateColumnSelector `obsp` / `varp` / layer cases (R14; 54) | `focusedColumnOption(entity, settings, type)` | −30 | M: ch30 56 | per slot |
| 28 | gene_score.py inside (156 lines, 16 clusters; two fragments opened) | a `_chunked(total, read)` task loop | −40 | H: numeric hot path, ch30 26 | per statistic |

Sum of the Net column: about −3,290 (JavaScript −2,285, Python −1,005).

**Not worth merging.**

| Cluster | Lines | Why not |
|---|---|---|
| `utils/vocabulary.js` (R6) and the `vocabulary-*.js` pairs of `dup_modules.tsv` (renamed share 0.5 to 0.76, exact 0) | 164 | word tables written as functions: equal shape, different words. ch30 177 |
| `utils/colour-info.js:350-404` (R12) | 55 | a table of colour scale notes |
| the getters of ten panel classes (`getId`, `getTitle`, `getType`; part of R1) | about 40 | a base class would couple every panel for one line each |
| `core/reader.py` against both readers; `core/store_confine.py` wrappers | 35 | a protocol's signatures and one-line delegations |
| py R1 beyond item 3 | rest of 607 | handlers share only `try` and the error tail; item 3's decorator takes that, the bodies differ |
| `server/agent/proposals.py` / `renders.py`, `*_routes.py`, `limits.py`, `agent/check.py` (not main-owned; module share 0.30 to 0.49) | under 60 | one-source lanes C, F and G rewrite these files; not opened |
| `utils/venn-euler.js` loss functions, `cell-gene/draw.js` legend parts | 55, 53 | numeric and layout code where two fits differ in terms; merging hides the difference |
| `annzarro/desktop/electron/test/*.js` | 24 | tests, classed `js` in `files.tsv` (the file list's owner may want to move them) |

### 1.7 Not measured, and what was not opened

| Item | State |
|---|---|
| Ports between languages (a rule written in JavaScript and again in Python) | not measured: each pass is per language. The one-source design (section 7, generated vectors) is the place for it |
| Clones with inserted or deleted statements | only through the module shares and the difflib pass on same-name functions |
| Inline idioms without a function (`Math.max(Math.min(`, `clearTimeout(`, `JSON.stringify` equality) | counted by grep only; the call sites were not read, so the counts are occurrences, not confirmed duplicates |
| CSS and HTML, class `web` | not measured |
| Opened by me | every cluster of 1.4, every module pair of 1.5, every proposal row except as marked |
| Not opened | test clusters; `cell-count/controls.js` (50 lines inside), `admin/users.js` (43), `panel-manager.js` (42), `core/cell_sources.py`, `core/subset.py`, `core/h5ad_reader.py` inside (66), the Python `_within` / `is_inside` trio, 14 of the 16 `gene_score.py` clusters, the agent layer pairs |
| Warning in the log | `SyntaxWarning: invalid escape sequence '\d'` from `ast.parse` of one product file; harmless to the count |

### 1.8 Rerun

```
NODE_MODULES=<W>/annzarro/node_modules node --max-old-space-size=2048 m5-tools/dup_js_tokens.mjs --data DATA     (9 s, local)
sbatch --parsable <W>/slurm/m5.sbatch DATA dup-main   python -B TOOLS/dup.py --data DATA                           (job 14110451)
sbatch --parsable <W>/slurm/m5.sbatch DATA dup-pylint python -B TOOLS/dup_pylint.py --data DATA                    (job 14110506, after dup-main)
python -B m5-tools/dup_linecheck.py --data DATA                                                                    (local, under 120 s)
python -B m5-tools/dup.py --plant DIR; node … dup_js_tokens.mjs --data DIR; python -B m5-tools/dup.py --data DIR --check-plant
```

Defaults are the values of 1.1 (`--exact-window 50 --renamed-window 70 --min-variety 0.2`). Earlier jobs 14110143,
14110161, 14110333 and 14110338 ran the 0.5 variety threshold and are superseded.

## 2. Complexity per module

Product code only (cls `py` and `js` of `DATA/files.tsv`, 869 modules); tests appear as one total.

### 2.1 How it was measured

| Tag | Command | Output |
|---|---|---|
| [M] | `python m5-tools/complexity.py --data DATA --check --report 30` (Slurm job 14110437, rc 0) | `DATA/complexity.json` (one row per function), `DATA/complexity-modules.tsv`, `DATA/complexity-areas.tsv`, `DATA/complexity-check.json`, tables in `DATA/logs/complexity.log` |
| [D] | `python m5-tools/complexity.py --data AFTER --against BEFORE` | per module before, after and delta of lines, code, functions, cc_sum, cc_max, decisions; then every function that changed, appeared or vanished; `AFTER/complexity-diff.tsv` |
| [S] | `--selftest` of `complexity_py.py`, `complexity_js.mjs` and `complexity.py` | hand-counted fixtures; planted diff |

`complexity.py` runs `complexity_py.py` (ast) and `complexity_js.mjs` (espree) and joins them. All numbers below are from [M] unless tagged.

**Counted constructs (+1 each).**

| | Python | JavaScript (exactly ESLint 10 `complexity`, variant classic) |
|---|---|---|
| Branches | `if`, `elif`, ternary | `if`, ternary `?:`, each `case` with a test |
| Loops | `for`, `async for`, `while` | `for`, `for in`, `for of`, `while`, `do while` |
| Errors | each `except` handler | `catch` |
| Boolean | each `and` / `or` operator | each `&&`, `\|\|`, `??`, and `&&=`, `\|\|=`, `??=` |
| Other | each comprehension `for` and comprehension `if`; each `case` of `match` except bare `case _`; each guard | each optional chain link `?.`; each default value (`a = 1` in parameters or destructuring) |
| Not counted | `else`, `finally`, `with`, `assert`, `try` | `else`, `finally`, `try`, `switch`, `default` |

- **A nested function is its own function**: its decisions are not added to its parent. In JavaScript every arrow function and callback is a function (10,270 of the 17,155 JavaScript functions are arrows), which is why the JavaScript mean is low. A Python `lambda` is not a function; its decisions count into the enclosing one.
- Per function: `cc` (1 + decisions), `lines` (first to last line, nested functions included), `depth` (deepest nesting of if, loop, try, switch or match; `else if` does not nest), `params`, `path:line`.
- Per module: `lines`, `code` (lines that carry a token other than a comment; Python docstring lines are excluded and reported as `doc`), `functions`, `cc_sum`, `cc_mean`, `cc_max`, counts over 10, 20 and 40, `top_decisions` (decisions outside any function), and **`decisions` = cc_sum − functions + top_decisions**.
- **`decisions` is the figure to quote for a real reduction.** `cc_sum` rises by one for every function added; `decisions` does not move when code is only relocated into more functions. [S] plants exactly that case: a loop moved into a helper reads functions +1, cc_sum +1, decisions 0.
- The two languages are not comparable one to one: JavaScript counts default values (2,430) and `?.` (200), Python counts comprehensions (1,836).

**Cross-checks.**

| Check | Result |
|---|---|
| ESLint's own complexity rule on every product JavaScript file, sorted values per file | 638 of 638 files agree; 17,155 units; sum 62,582 against 62,582 |
| `mccabe` package against this walker run with mccabe's rules (if, loop, except; nested bodies folded in) | 3,539 of 3,539 top level functions and methods agree; 3 more have no mccabe value (a property and its setter share a name, mccabe keeps one). This checks the walk, not the boolean or comprehension counts |
| Line count per file against `files.tsv` | 869 of 869 agree; product lines 228,750 = 153,016 + 75,734 in `files.tsv` |
| Independent text counts over the same files (grep) | `?.` 200 = 200; Python `except` lines 1,072 = 1,072; `def` lines 3,995 against 3,994 functions; `if`/`elif` lines 6,798 against 6,751 (strings and docstrings explain the surplus) |
| Sum of constructs = decisions, per language | enforced by [M] (rc 1 otherwise) |
| Determinism | two full runs (jobs 14110298, 14110437) gave byte identical `complexity.json` |
| Diff, planted positive | +2 decisions in one Python function, one JavaScript function removed, one module added: all rows read exactly as planted [S] |
| Diff, negative control | an identical copy shows 0 modules and 0 functions changed [S] |
| ESLint comparison, negative control | removing one `\|\|=` from the fixture makes the comparison fail [S] |

### 2.2 Totals

| | Modules | Lines | Code lines | Functions | cc_sum | Mean | Max | >10 | >20 | >40 | Decisions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| JavaScript | 638 | 153,016 | 102,730 | 17,155 | 62,582 | 3.65 | 183 | 1,096 | 290 | 57 | 45,499 |
| Python | 231 | 75,734 | 50,856 | 3,994 | 20,697 | 5.18 | 88 | 483 | 111 | 17 | 16,772 |
| **All product** | 869 | 228,750 | 153,586 | 21,149 | 83,279 | 3.94 | 183 | 1,579 | 401 | 74 | **62,271** |
| Tests (total only) | 1,581 | 311,086 | 239,173 | 32,439 | 61,343 | 1.89 | 56 | 247 | 28 | 7 | 29,733 |

Language rows: sums over `DATA/complexity-modules.tsv` by cls. Python also has 11,619 docstring lines. One decision per 2.5 code lines in product, one per 8 in tests. Two of the 1,583 test files in `files.tsv` are neither Python nor JavaScript and are not counted.

Decisions by construct: JavaScript boolean 17,487, if 14,299, ternary 8,159, default 2,430, loop 2,032, catch 608, case 284, optional 200. Python if 6,751, boolean 3,858, ternary 1,975, comprehension 1,836, loop 1,280, except 1,072. **Boolean operators and ternaries are 56% of JavaScript decisions**: much of the count is inline guarding and defaulting (`a && a.b`, `x || d`, `v === null || v === undefined`), not control flow.

### 2.3 By area

"Main" = main-owned modules of the area; "churn" = sum of churn30 over its modules.

| Area | Modules | Main | Churn | Lines | Code | Functions | cc_sum | Mean | Max | >10 | >20 | >40 | Decisions |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| static/js/panels | 194 | 178 | 1,958 | 58,683 | 40,747 | 6,387 | 24,418 | 3.82 | 183 | 433 | 136 | 31 | 18,052 |
| static/js/utils | 276 | 273 | 1,468 | 58,167 | 36,570 | 6,698 | 24,536 | 3.66 | 92 | 437 | 100 | 18 | 17,856 |
| static/js/ui | 37 | 36 | 125 | 6,219 | 4,281 | 783 | 2,588 | 3.31 | 37 | 40 | 7 | 0 | 1,807 |
| static/js/agents | 52 | 0 | 0 | 4,014 | 2,889 | 695 | 2,022 | 2.91 | 54 | 24 | 5 | 2 | 1,327 |
| static/js/admin | 19 | 18 | 4 | 4,309 | 3,284 | 577 | 1,717 | 2.98 | 27 | 21 | 4 | 0 | 1,142 |
| static/js/app | 18 | 9 | 38 | 2,435 | 1,685 | 305 | 1,192 | 3.91 | 65 | 26 | 8 | 2 | 889 |
| static/js (root files) | 26 | 26 | 286 | 15,996 | 10,945 | 1,323 | 5,115 | 3.87 | 55 | 108 | 29 | 4 | 3,794 |
| static/js/stage | 1 | 0 | 0 | 119 | 86 | 24 | 64 | 2.67 | 15 | 1 | 0 | 0 | 40 |
| annzarro/desktop (JavaScript) | 15 | 13 | 13 | 3,074 | 2,243 | 363 | 930 | 2.56 | 22 | 6 | 1 | 0 | 592 |
| annzarro/core | 51 | 51 | 290 | 31,480 | 21,195 | 1,562 | 8,626 | 5.52 | 88 | 213 | 56 | 9 | 7,081 |
| annzarro/server (without agent) | 75 | 71 | 180 | 22,482 | 14,516 | 1,180 | 5,583 | 4.73 | 57 | 120 | 23 | 5 | 4,426 |
| annzarro/server/agent | 38 | 0 | 0 | 7,597 | 5,374 | 617 | 2,651 | 4.30 | 30 | 55 | 7 | 0 | 2,035 |
| annzarro/agent | 20 | 0 | 0 | 4,711 | 3,460 | 259 | 1,632 | 6.30 | 62 | 40 | 10 | 2 | 1,373 |
| annzarro/headless | 9 | 9 | 15 | 2,034 | 1,378 | 117 | 594 | 5.08 | 29 | 12 | 1 | 0 | 479 |
| annzarro/desktop (Python) | 14 | 14 | 3 | 2,309 | 1,501 | 74 | 455 | 6.15 | 42 | 9 | 3 | 1 | 402 |
| annzarro/utils | 12 | 8 | 7 | 1,988 | 1,245 | 98 | 517 | 5.28 | 36 | 13 | 3 | 0 | 420 |
| annzarro (cli and root files) | 6 | 6 | 32 | 2,608 | 1,848 | 67 | 491 | 7.33 | 39 | 16 | 6 | 0 | 426 |
| annzarro/data, annzarro/ui, .github/scripts | 6 | 4 | 0 | 525 | 339 | 20 | 148 | 7.40 | 26 | 5 | 2 | 0 | 130 |

panels and utils hold 58% of all decisions (35,908 of 62,271). 716 of 869 modules are main-owned and hold 56,229 decisions (90%); 583 modules were touched on main in the last 30 days and hold 51,294 (82%). The agent layer (static/js/agents, annzarro/agent, annzarro/server/agent: 110 modules, 4,735 decisions) is branch-only.

### 2.4 Distribution

| cc | Python functions | share | decisions | share | JavaScript functions | share | decisions | share |
|---|---|---|---|---|---|---|---|---|
| 1 | 1,004 | 25.1% | 0 | 0% | 7,404 | 43.2% | 0 | 0% |
| 2 to 5 | 1,794 | 44.9% | 3,838 | 23.0% | 6,853 | 39.9% | 13,478 | 29.7% |
| 6 to 10 | 713 | 17.9% | 4,689 | 28.1% | 1,802 | 10.5% | 11,762 | 25.9% |
| 11 to 20 | 372 | 9.3% | 4,866 | 29.1% | 806 | 4.7% | 10,427 | 23.0% |
| 21 to 40 | 94 | 2.4% | 2,438 | 14.6% | 233 | 1.4% | 6,131 | 13.5% |
| 41 to 80 | 16 | 0.4% | 785 | 4.7% | 47 | 0.3% | 2,417 | 5.3% |
| 81 and over | 1 | 0.0% | 87 | 0.5% | 10 | 0.1% | 1,212 | 2.7% |

| Set | Functions | Decisions held | Lines |
|---|---|---|---|
| over 10 | 1,579 (7.5%) | 28,363 (45.7%) | 67,680 |
| over 20 | 401 (1.9%) | 13,070 (21.0%) | 31,015 |
| over 40 | 74 (0.3%) | 4,501 (7.2%) | 11,214 |
| worst 25 | 25 (0.1%) | 2,214 (3.6%) | 6,090 |
| worst 100 | 100 (0.5%) | 5,475 (8.8%) | 14,442 |

Function length: Python median 8 lines, p90 33, p99 103; JavaScript median 2, p90 17, p99 100. Depth p99 is 4 (Python) and 3 (JavaScript), maximum 7. Parameters p99 7 and 5, maximum 22 and 11.

**Reading.** The tail is steep but thin: rewriting all 74 functions over 40 to nothing would remove 7% of decisions. More than half of all decisions (54%) sit in functions of complexity 10 or less. A programme that only attacks the worst functions cannot reach a large reduction; the bulk has to come from removing duplicated modules and repeated guard idioms (sections on duplication and legacy), with the worst functions as the places where duplication is densest.

### 2.5 The 30 worst functions

M = main-owned (all rows but two), churn = churn30 of the file.

| # | cc | Lines | Depth | Function | Where | M | Churn |
|---|---|---|---|---|---|---|---|
| 1 | 183 | 718 | 6 | `updateNow` > `apply` | static/js/panels/plot-utilities/plot-update.js:195 | 1 | 47 |
| 2 | 145 | 359 | 4 | `buildPlotLayout` | static/js/panels/plot-utilities/plot-make.js:2632 | 1 | 78 |
| 3 | 136 | 577 | 7 | `loadDataAndCreatePlot` | …/plot-make.js:889 | 1 | 78 |
| 4 | 134 | 125 | 4 | `mountPlotOptions` > `paint` | …/plot-utilities/options-popover.js:461 | 1 | 26 |
| 5 | 128 | 419 | 5 | `_drawLargePlot` | …/plot-utilities/large-plot.js:866 | 1 | 52 |
| 6 | 126 | 482 | 7 | `loadAxisData` | …/plot-make.js:372 | 1 | 78 |
| 7 | 101 | 173 | 3 | `populateColumnSelector` | …/plot-utilities/panel-ui-update.js:248 | 1 | 56 |
| 8 | 93 | 560 | 4 | `createPlot` | …/plot-make.js:2992 | 1 | 78 |
| 9 | 92 | 172 | 2 | `describeSource` | static/js/utils/source-notices.js:237 | 1 | 21 |
| 10 | 88 | 280 | 6 | `extract_metadata` > `visitor_function` | annzarro/core/metadata_extraction.py:214 | 1 | 3 |
| 11 | 84 | 185 | 3 | `boxFigure` | static/js/panels/cell-gene/draw-box.js:177 | 1 | 14 |
| 12 | 77 | 256 | 3 | `groupingOrder` | static/js/utils/grouping-order.js:125 | 1 | 18 |
| 13 | 74 | 117 | 2 | `mount` > `paint` | static/js/panels/cell-gene/options.js:855 | 1 | 83 |
| 14 | 74 | 211 | 3 | `createFilterMask` | …/plot-make.js:2109 | 1 | 78 |
| 15 | 71 | 133 | 2 | `CellGenePanel.redrawNow` | static/js/panels/cell-gene.js:1347 | 1 | 121 |
| 16 | 67 | 196 | 4 | `highlightFocusedEntity` | …/plot-update.js:1137 | 1 | 47 |
| 17 | 66 | 120 | 3 | `planLegendColumns` | static/js/utils/legend-options.js:617 | 1 | 5 |
| 18 | 65 | 81 | 6 | `createRun` > `run` | static/js/app/headless-run.js:30 | 0 | 0 |
| 19 | 65 | 134 | 4 | `vennFigure` | static/js/panels/cell-count/draw-sets.js:235 | 1 | 20 |
| 20 | 62 | 77 | 4 | `_Walker.value` | annzarro/agent/check.py:353 | 0 | 0 |
| 21 | 62 | 147 | 3 | `getFixedCells` | static/js/panels/table-utilities/panel-tracker.js:15 | 1 | 1 |
| 22 | 62 | 147 | 3 | `getFixedGenes` | …/panel-tracker.js:167 | 1 | 1 |
| 23 | 62 | 125 | 2 | `createDatasetBrowser` > `renderTable` | static/js/utils/dataset-browser.js:905 | 1 | 10 |
| 24 | 61 | 157 | 4 | `compute` | annzarro/core/gene_score.py:2241 | 1 | 26 |
| 25 | 61 | 139 | 6 | `stream_search` | annzarro/core/name_index.py:959 | 1 | 7 |
| 26 | 60 | 141 | 3 | `setupAxisSelector` | …/panel-ui-update.js:591 | 1 | 56 |
| 27 | 60 | 102 | 2 | `memoryGate` | …/plot-make.js:1525 | 1 | 78 |
| 28 | 58 | 169 | 2 | `updateTableEntities` | …/plot-make.js:2334 | 1 | 78 |
| 29 | 57 | 290 | 5 | `run_server` | annzarro/server/server.py:69 | 1 | 3 |
| 30 | 57 | 64 | 2 | `CellGenePanel.snapshotChanged` | static/js/panels/cell-gene.js:1235 | 1 | 121 |

Thirteen of the 30 are in the Cell Plot code (`plot-utilities/`), seven of them in `plot-make.js`.

### 2.6 Why the worst 25 are complex, and what can really go

Estimates are of **decisions and lines removed net** by a change that keeps behaviour; they are judgements from reading, not measurements, and each is to be confirmed with [D]. "Relocation" marks a split that would lower cc_max but leave decisions unchanged; it is not counted as a reduction. "Pinned by" lists test files that name the function or, where none does, the module; it is a text match, not coverage.

How far each was opened: rows 1, 2 and 4 read in full; the others read as a branch skeleton (every line that carries a decision, call or return), rows 12, 13, 17, 19 and 23 to 25 only for their first 40 to 50 such lines. Rows 26 to 30 of 2.5 were not opened.

| # | Why | Real simplification | Est. decisions / lines | Pinned by |
|---|---|---|---|---|
| 1 | Mixed concerns in one closure (filter, position, colour, layout, styling) and **repeated blocks**: the "in table" and "not in table" trace literals are each written twice (numeric and constant colour), the restyle `update` block twice, the delete all traces loop four times; lines 270 to 296 search the same trace index twice, so the inner fallback cannot differ | One trace builder for the table split, shared with row 8, which holds the same literals; one restyle helper; drop the duplicate search | −60 / −220 | No test names it. 11 Node and 3 browser files name plot-update.js (panel-coverage-live.test.mjs, plot-generation.test.mjs) |
| 2 | **Per axis repetition**: every font, tick, line and grid property is assigned separately for x, y, z, and the 3D and 2D branches are the same statements on different holders; 20 hand-written defaulting lines; guards repeated per axis | One list of axis objects (scene axes or flat axes) and one loop; a defaults table for the settings | −90 / −200 | **No test names it.** Reached only through plot-make.js (19 Node, 12 browser files). Needs a characterisation test of the layout object first |
| 3 | Mixed concerns: axis validation, large plot routing, parallel loads, memory reservation, error to notice mapping. Mostly true sequencing | A table for the per type error hints and for the default column per axis; one loop for the three axis loads. The rest is relocation | −20 / −50 | plot-generation.test.mjs, test_plot_load_race.py |
| 4 | **Per field type switch** inside one loop (check, range, colour, select, text, number) plus dense `v === null \|\| v === undefined` guards | An `isUnset` helper removes about 20 boolean operators. A painter per field type is relocation | −20 / 0 | test_plot_options_additions.py; 33 browser files drive the popover |
| 5 | True domain branching: three colour modes (categorical, numeric, none) times 2D and 3D, with binning loops | Little. One function per colour mode is relocation | −5 / 0 | large-plot.test.mjs, alloc-probe.test.mjs |
| 6 | **Per source type switch** (obs/var, obsm/varm, obsp/varp, layer) beside a provider registry that the `default` case already uses; value coercion to numbers written three times; the blank series literal four times; obsp/varp and the two layer branches are mirror images | Share the coercion and the blank series; fold each mirrored pair into one branch with the entity kind as a parameter. Moving the built-in types behind the provider interface is a larger design step | −30 / −90 | 6 Node files (axis-coverage.test.mjs, bool-colors.test.mjs, focus-row.test.mjs) |
| 7 | **Four copies** of "focused entity from locked setting, else history, else current focus" (obsp, varp, layer for cells, layer for genes) | One helper with the entity kind as parameter | −45 / −60 | panel-axis-selector.test.mjs |
| 8 | Per colour type branches each ending in the same `drawPlot` call (five times, same config fallback); the table split literals of row 1 again, twice | Shared trace builder (row 1); one draw call after the branches | −40 / −200 | **No test names it**; reached through `loadDataAndCreatePlot` |
| 9 | True domain branching: one user notice per source state and refusal reason; already half table driven (`VOCABULARY.reasons`) | Little; the repeated `out('refused', 'warning', …)` calls carry no decisions | −5 / −10 | 6 Node files (group-sources.test.mjs, host-binding.test.mjs), test_progress_bars.py |
| 10 | **Mirrored branches**: obs and var blocks identical but for the slot name; obsm and varm likewise (each about 45 lines) | One block per pair with the slot as a variable | −35 / −90 | Only test_process_file_cache.py names the module; check coverage before touching |
| 11 | True domain branching: violin, swarm and box modes, horizontal or vertical | The orientation ternary is repeated about six times: compute once | −6 / 0 | 5 Node files (cell-gene-box-draw.test.mjs, cell-boxes.test.mjs) |
| 12 | True domain logic (group order with overrides, anchors, a legacy `order.keys` form) wrapped in defensive `Array.isArray(x) ? x : []` guards | Normalise the reading once at entry; the legacy branch belongs to the legacy inventory | −10 / −10 | 11 Node files (add-group.test.mjs, factor-levels.test.mjs) |
| 13 | Control painting with about eight `distributionNow ? wordA : wordB` pairs and chained null guards on the drawn model | Pick the word set once | −10 / −5 | cell-gene-options.test.mjs and 5 more Node files name the module; test_cell_gene_controls_idle.py |
| 14 | `hideNaN` and `hideOutliers` are each written twice, for "all points" and "table points only" | One predicate `inScope(i)`; "all points" is its constant case | −14 / −40 | 5 Node files (hide-filters.test.mjs, colour-coverage.test.mjs): well pinned |
| 15 | Asynchronous state machine: early returns per snapshot state and a staleness check after each await | Little; true sequencing | −3 / 0 | No test names it; 7 Node and 2 browser files name cell-gene.js (test_render_drift.py) |
| 16 | Validity guards repeated for the categorical and the single trace path, which then read x, y, z the same way from two holders | One accessor for the focused point | −15 / −40 | focus-highlight.test.mjs |
| 17 | True layout arithmetic, plus about twelve "relayout only if different" guards | One `setIfChanged` helper | −10 / −10 | test_legend_columns.py, legend-below.test.mjs, export-layout.test.mjs |
| 18 | Retry once sequences written out twice (settle, refused, unstage, settle again; export, refused, export again) and many `x \|\| ''` defaults. Branch-only file | One retry helper | −8 / −10 | headless-run.test.mjs, test_headless_run.py |
| 19 | True domain branching (proportional or fixed geometry, label fitting, leaders) | A small table for the three `side < 0 ? … : side > 0 ? …` ladders | −6 / 0 | 10 Node and 3 browser files name draw-sets (test_count_venn_controls.py) |
| 20 | **Per kind switch** over the nine schema value kinds | **one-source lane C** (its findings C7, C9, C17, C25 are these lines); not proposed again | lane C | test_check.py and the check suite |
| 21, 22 | **Twins**: the two functions differ only in `obsp`/`varp` and cell/gene (diff of the two after renaming shows no other change), and each repeats one block for x, y, z and colour, for two sources | One function taking the entity kind, looping over the four axes. Callers: main.js, gene-signature.js, session-manager.js | −100 / −230 | **No test names either.** pairwise-columns.test.mjs and table-entity-choices.test.mjs name the module. Needs a characterisation test first |
| 23 | One render function for every state of the table (error, empty, searching, more rows, text hits) | Relocation only | 0 / 0 | 23 browser and 8 Node files name the dataset browser |
| 24 | True domain branching (up and down sets, adjusted, share) with `if callback is not None` four times | A no-op default callback | −8 / −5 | test_gene_score_options.py, test_gene_score_layers.py and the gene score suite |
| 25 | Three search modes (regex or empty, exact, prefix and substring) share one chunk loop | Relocation only | 0 / 0 | test_name_index_budget.py, test_name_regex_limits.py |

**Sum of the estimates: about 540 decisions and 1,270 lines** from the worst 25, of which rows 1, 2, 7, 8 and 21/22 give 335 decisions and 910 lines. That is 24% of the 2,214 decisions these functions hold, and 0.9% of the product total. The remaining three quarters is real branching or would only be relocated.

Three patterns recur and are worth one decision each for the whole tree, not per function:
1. **Mirrored entity code** (cells/genes, obs/var, obsm/varm, obsp/varp): rows 6, 7, 10, 21/22 and parts of 1 and 8.
2. **Per axis repetition** (x, y, z, colour written out): rows 2, 3, 21/22.
3. **Inline null and default guards** counted as boolean decisions: rows 4, 12, 13, 17, 18; a tree-wide count of the idiom belongs to the duplication section.

### 2.7 The 30 heaviest modules (by decisions)

| Module | Lines | Code | Functions | cc_sum | Mean | Max | >10 | >20 | >40 | Decisions | M | Churn |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| static/js/main.js | 5,069 | 3,482 | 460 | 1,761 | 3.83 | 55 | 36 | 16 | 3 | 1,301 | 1 | 115 |
| static/js/panels/plot-utilities/plot-make.js | 3,550 | 2,379 | 177 | 1,306 | 7.38 | 145 | 20 | 8 | 7 | 1,130 | 1 | 78 |
| annzarro/core/zarr_reader.py | 3,707 | 2,010 | 94 | 859 | 9.14 | 51 | 25 | 12 | 3 | 769 | 1 | 14 |
| static/js/utils/dataset-browser.js | 1,814 | 1,566 | 207 | 933 | 4.51 | 62 | 20 | 8 | 3 | 726 | 1 | 10 |
| static/js/data-manager.js | 2,745 | 1,679 | 157 | 842 | 5.36 | 38 | 24 | 5 | 0 | 685 | 1 | 30 |
| static/js/panels/cell-gene.js | 1,782 | 1,326 | 273 | 949 | 3.48 | 71 | 13 | 4 | 3 | 676 | 1 | 121 |
| static/js/utils/grouping-order.js | 1,326 | 884 | 258 | 854 | 3.31 | 77 | 15 | 3 | 1 | 596 | 1 | 18 |
| annzarro/server/routes/data_routes.py | 3,304 | 1,920 | 85 | 656 | 7.72 | 45 | 21 | 4 | 1 | 571 | 1 | 22 |
| static/js/panels/gene-set.js | 1,787 | 1,475 | 217 | 780 | 3.59 | 41 | 12 | 4 | 1 | 563 | 1 | 5 |
| static/js/panels/plot-utilities/plot-update.js | 1,733 | 1,173 | 127 | 690 | 5.43 | 183 | 13 | 4 | 2 | 563 | 1 | 47 |
| static/js/panels/cell-grouping/group-grid.js | 1,274 | 1,031 | 161 | 676 | 4.20 | 47 | 13 | 6 | 1 | 515 | 1 | 39 |
| annzarro/core/cell_groups.py | 1,674 | 1,272 | 92 | 589 | 6.40 | 34 | 20 | 4 | 0 | 497 | 1 | 30 |
| annzarro/agent/check.py | 1,103 | 873 | 53 | 536 | 10.11 | 62 | 16 | 4 | 2 | 483 | 0 | 0 |
| static/js/panels/plot-utilities/panel-ui-update.js | 1,349 | 887 | 72 | 547 | 7.60 | 101 | 11 | 7 | 2 | 477 | 1 | 56 |
| static/js/utils/count-plot-model.js | 1,226 | 831 | 161 | 637 | 3.96 | 45 | 11 | 5 | 2 | 476 | 1 | 42 |
| annzarro/core/gene_score.py | 2,401 | 1,773 | 167 | 641 | 3.84 | 61 | 8 | 3 | 1 | 474 | 1 | 26 |
| static/js/panels/cell-grouping.js | 1,644 | 1,308 | 257 | 726 | 2.82 | 21 | 9 | 1 | 0 | 469 | 1 | 65 |
| static/js/panels/cell-count.js | 1,274 | 978 | 206 | 669 | 3.25 | 49 | 9 | 2 | 1 | 463 | 1 | 87 |
| static/js/panels/plot-utilities/large-plot.js | 1,284 | 887 | 100 | 538 | 5.38 | 128 | 11 | 4 | 1 | 438 | 1 | 52 |
| static/js/panels/plot-utilities/plot-make-helper.js | 1,227 | 760 | 112 | 550 | 4.91 | 30 | 15 | 4 | 0 | 438 | 1 | 43 |
| static/js/panels/cell-count/controls.js | 1,236 | 1,030 | 157 | 574 | 3.66 | 39 | 10 | 5 | 0 | 420 | 1 | 72 |
| static/js/panels/cell-gene/draw.js | 1,273 | 919 | 150 | 569 | 3.79 | 36 | 9 | 4 | 0 | 419 | 1 | 55 |
| static/js/utils/legend-options.js | 864 | 603 | 108 | 502 | 4.65 | 66 | 8 | 2 | 2 | 394 | 1 | 5 |
| annzarro/core/subset.py | 1,781 | 1,177 | 117 | 498 | 4.26 | 34 | 10 | 1 | 0 | 381 | 1 | 2 |
| static/js/utils/group-stat-source.js | 936 | 717 | 181 | 558 | 3.08 | 40 | 9 | 2 | 0 | 379 | 1 | 29 |
| static/js/utils/memory-guard.js | 1,294 | 668 | 77 | 451 | 5.86 | 40 | 12 | 3 | 0 | 374 | 1 | 18 |
| static/js/panels/gene-signature.js | 1,220 | 928 | 132 | 501 | 3.80 | 39 | 8 | 3 | 0 | 369 | 1 | 40 |
| static/js/panels/cell-gene/options.js | 985 | 731 | 136 | 491 | 3.61 | 74 | 6 | 5 | 1 | 358 | 1 | 83 |
| static/js/panels/plot-utilities/listeners.js | 1,475 | 1,047 | 85 | 441 | 5.19 | 31 | 15 | 5 | 0 | 356 | 1 | 55 |
| annzarro/core/moments_cache.py | 1,485 | 1,101 | 87 | 428 | 4.92 | 34 | 12 | 3 | 0 | 341 | 1 | 9 |

These 30 modules (3.5% of modules) hold 16,101 decisions (26%; sum of the column). All but `check.py` are main-owned, and 28 of them changed on main at least five times in the last 30 days: **the heaviest code is also the busiest**, so each slice here needs a short freeze window or a rebase plan. `main.js` and `plot-make.js` alone hold 2,431 decisions.

### 2.8 Limits

- Complexity counts syntax. It does not see decisions hidden in data (a table of predicates), in CSS or HTML, or in strings; a move from branches to a table lowers the count while the cases remain to be understood.
- Function `lines` include nested functions, so they do not add up to file lines.
- The removal estimates in 2.6 are judgements; none was tried. Test pinning is by name, not by coverage; no coverage run was made for this section.
- [D] joins functions by path and qualified name: a renamed file or function shows as removed plus added.

## 3. Dead exports and unreachable code

Commit 5c1c5bc92. Product code measured: 635 JavaScript modules with 152,582 lines (623 under `static/js`, 12 under
`annzarro/desktop`), 229 Python files with 75,469 lines, 20 stylesheets with 7,567 lines, 13 templates.

### 3.1 Result

The product holds little dead code. What no product code, test or document reaches is 468 lines at high confidence
and 193 lines at medium confidence, 0.3 % of the 235,618 product lines. A further 1,212 lines are kept alive only
by tests. The larger finding is not removable lines but surplus surface: 885 of 3,969 JavaScript exports (22 %) have
no importer in the product although their code is live, and the guard that should hold this down exempts 195
modules and carries 560 waivers.

| Class | JavaScript | Python | CSS | Lines |
|---|---|---|---|---|
| Used by nothing, high confidence | 22 bindings, 223 lines; 1 empty module, 1 line | 14 definitions, 45 lines | 29 classes, 199 lines | 468 |
| Used by nothing, medium | 6 waived bindings, 46 lines; 6 properties, 9 lines | 8 definitions, 138 lines | none | 193 |
| Used by nothing, low (not counted as removable) | 1 property, 1 line | 3 methods, 44 lines | 3 classes, 29 lines | 74 |
| Used only by tests, tools or docs | 102 bindings, 813 lines; 11 properties, 25 lines | 30 definitions, 365 lines | 7 classes, 9 lines | 1,212 |
| Public API or documented (never removable) | none | 1 method, 66 lines | none | 66 |
| Used only inside their own module | 225 exports (keyword surplus) | 476 public names | not measured | 0 |
| Live, but imported only by tests | 660 exports | not measured | not measured | 0 |

Commands: `m5-tools/dead_js.mjs`, `m5-tools/dead_py.py`, `m5-tools/dead_web.py` write `DATA/dead_js.json`,
`DATA/dead_py.json`, `DATA/dead_web.json`; `m5-tools/dead_tables.py` prints every table below and writes
`DATA/dead_summary.json` (section 3.9 has the exact lines). Every number in this section is a field of one of those
four files.

### 3.2 Method

JavaScript: a tree shake at the grain of top level bindings (espree and eslint-scope). A module is loaded when a
page entry reaches it: the 27 `<script src>` targets in the templates, the Electron `main` and two build scripts
named by `package.json` or a shell script (30 entries), then static imports, `export … from`, `import()` in live
code, and strings naming a sibling file (the Electron preload, the Worker URL in `utils/hclust.js:291`). A binding is
live when live code refers to it; an import is resolved through re-export chains; `import * as ns` counts `ns.name`
as a use of that name and any other use of `ns` as a use of everything; destructured dynamic imports and
`.then(({a}) => …)` count the names taken. CommonJS (`require`, `module.exports = {…}`) is mapped on the same
model. The test pass then adds every test and tool module, and every pair of a module path and an export name that
a Node test, a Python browser test (`page.evaluate` import strings) or a document names. Tests reach modules through
path helpers (`js("utils/x.js")`, `createRequire(...)`), so a string that ends in a product module's path counts as
an import of the names the file mentions.

Python: definitions are top level functions, classes and constants and the methods of top level classes (5,343:
2,490 functions, 302 classes, 1,038 methods, 1,513 constants). References are matched by name, with no import
resolution: a name or attribute load, a string that is exactly the name, or the word in product JS, HTML, YAML, TOML,
shell or a PyInstaller spec is a strong reference; the word in a longer string, a docstring, a comment or design
notes is weak. References owned by dead code are ignored (fixpoint, 3 rounds). Not reported: dunder names (197),
definitions under a registering decorator (56), the attributes of `server/gunicorn_config.py` (26). Routes are
nested functions and are not definitions here.

Confidence: high means the name occurs nowhere outside its definition (checked a second time by hand, section 3.8).
Medium means a waiver comment, a method or property matched by name only, or a weak mention. Low means a base class
from outside the project, or a class name a vendored library may build.

### 3.3 JavaScript: used by nothing

All 635 modules parse. 633 are loaded from a page entry. The two that are not:

| Module | Lines | State | Main / churn30 |
|---|---|---|---|
| `static/js/panels/plot-utilities/temp.js` | 1 | empty file since 2025-04-19, named nowhere | yes / 0 |
| `static/js/panels/schema/document.js` | 94 | not loaded by any page; read by `scripts/gen-panel-schema.mjs` and one Node test. One-source lane B (the schema source), not dead | no / 0 |

Top level bindings no live code and no test reaches (28, 269 lines; `dead_js.json` field `bindings`, class
`nothing`). "Waiver" is an `export-unused-ok` comment, which promises a later consumer.

| File | Name | Line | Lines | Waiver | Main / churn30 |
|---|---|---|---|---|---|
| static/js/utils/jquery-helpers.js | `toggleLoading` | 278 | 39 | | yes / 1 |
| static/js/utils/jquery-helpers.js | `attachHandlers` | 164 | 25 | | yes / 1 |
| static/js/utils/jquery-helpers.js | `collectFormData` | 254 | 22 | | yes / 1 |
| static/js/utils/jquery-helpers.js | `enhancedHover` | 220 | 18 | | yes / 1 |
| static/js/utils/jquery-helpers.js | `toggleClass`, `delegate` | 33, 106 | 20 | | yes / 1 |
| static/js/utils/jquery-helpers.js | `$`, `$$` | 11, 22 | 18 | | yes / 1 |
| static/js/panels/table-utilities/table-ui-make.js | `createContentWithSubtabs` (not exported) | 810 | 27 | | yes / 21 |
| static/js/panels/plot-utilities/plot-make.js | `filterDataPoints` | 2607 | 19 | | yes / 78 |
| static/js/panels/table-utilities/panel-tracker.js | `getLayerColumnsForCellTable` | 446 | 15 | yes | yes / 1 |
| static/js/panels/table-utilities/panel-tracker.js | `getLayerColumnsForGeneTable` | 462 | 14 | yes | yes / 1 |
| static/js/utils/plot-export.js | `finishImage` | 173 | 9 | yes | yes / 13 |
| static/js/utils/legend-options.js | `titleIndent`, `SPACE_EM` (its only reader) | 168, 162 | 8 | | yes / 5 |
| panels/gene-set-utilities: species.js, consent.js, services/{gprofiler,mygene,optional,string}.js | `parseTaxid` (75), `storedAnswers` (113), four `*_ADAPTERS` constants | | 15 | | yes / 0 |
| panels/plot-utilities/large-plot.js, utils/layout-motion.js, utils/memory-guard-ui.js, utils/gene-paste.js | `normalPlotMax` (92), `isHeld` (57), `turnsInUse` (404), `FORMATS` (24) | | 12 | | yes / 52, 4, 19, 6 |
| ui/popover.js, utils/dataset-sets.js, utils/headless-ready.js | `CLOSE_REASONS` (55), `OPEN_SOURCES` (243), `PANEL_STATES` (16) | | 8 | yes | yes / 12, 6, 5 |

`jquery-helpers.js` is the one cluster: 8 of its 15 exports, 142 of 309 lines. Three modules import it as a
namespace and use seven names (`showHide`, `updateButtonState`, `createSelect`, `setSelectValue`, `createElement`,
`debounce`, `findAll`; counted with a search for `$.name` in those three files). For `toggleLoading`, `attachHandlers` and `collectFormData` one commit ever changed their occurrences (`git log -S`,
2025-04-21, the one that added the file), and likewise for `createContentWithSubtabs` (2025-09-12): none ever had a
caller. The last survives because the lint rule `no-unused-vars` is a
warning and `tests/static/test_eslint.py` fails on errors only. It is the only dead binding that is not exported,
apart from `SPACE_EM`.

Function valued properties and methods whose name occurs nowhere else (3,398 examined; 7 found, 10 lines; medium,
because a property name can be read through a variable): `setLockVisible` (agents/panel.js:132), `isAsking`
(cell-grouping/bulk-actions.js:148), `isDone` (ui/inline-rename.js:89), `rowIndexOf` (utils/gene-grid.js:115),
`genesHandlesOf` (utils/group-sources.js:631), `openDatasetPath` (electron/preload.js:140). The seventh,
`resolvePathFn` (electron/main.js:71), is an option of the electron-log library and is live (low).

Code after `return`, `throw`, `break` or `continue`: none in JavaScript, none in Python. Conditions on a literal:
one, `LIST_CHROMA_PALETTES` (`utils/palettes.js:169`, `false`, read at line 217), a deliberate switch that keeps the
chroma list reachable.

### 3.4 JavaScript: alive only through tests

102 bindings, 813 lines, in 67 files; 41 of them (468 lines) carry a waiver. Largest (25 of 10 lines or more are in
`dead_tables.py` output; all rows main owned unless marked):

| File | Name | Line | Lines | Waiver | Main / churn30 | Latest commit that changed its occurrences (`git log -S`) |
|---|---|---|---|---|---|---|
| panels/table-utilities/panel-tracker.js | `entityColumnItems` | 366 | 67 | yes | yes / 1 | 2026-11-24; its callers are the two functions in the last but one row |
| utils/venn-euler.js | `intersectionArea` | 63 | 50 | yes | yes / 7 | 2026-11-30, "Venn: areas from one arrangement" |
| panels/cell-count/states.js | `stripSentence` | 295 | 29 | yes | yes / 11 | 2026-11-29 |
| utils/group-statistics.js | `statisticUsage`, `sizeDefault` | 280, 260 | 47 | yes | yes / 21 | 2026-11-23, "stop gating statistics and layers" |
| utils/try-anyway.js | `tryPrompt` | 93 | 25 | yes | yes / 5 | 2026-12-05, "no popover in the try flow" |
| utils/score-column.js | `followSignatureIds` | 225 | 23 | | yes / 10 | 2026-11-20, "Declare each panel type's references once" |
| utils/plot-export.js | `pngText`, `svgRecipe` | 397, 437 | 27 | | yes / 13 | not traced |
| panels/table-utilities/panel-tracker.js | `getObspColumnsForCellTable`, `getVarpColumnsForGeneTable` | 416, 431 | 28 | yes | yes / 1 | 2026-11-24 |
| utils/subset-carry.js | `sameSubset` | 286 | 17 | yes | yes / 5 | not traced; `agent/filter_intent.py` is its Python mirror |
| panels/schema/vocabulary.js | `kindsUsed`, `KINDS` | 48, 23 | 15 | yes | no / 0 | one-source lane B |

Per directory, exports that the product does not import (`dead_js.json` field `exports`):

| Directory | Dead, nothing | Dead, tests only | Keyword surplus | Live, tests import | Re-export unused | Re-export tests only |
|---|---|---|---|---|---|---|
| static/js/utils | 15 | 68 | 118 | 367 | 17 | 10 |
| static/js/panels | 10 | 30 | 70 | 150 | 1 | 29 |
| static/js/admin | 0 | 0 | 21 | 65 | 0 | 0 |
| static/js/ui | 1 | 1 | 7 | 43 | 0 | 1 |
| static/js/agents, app, top level | 0 | 1 | 3 | 26 | 0 | 0 |
| annzarro/desktop/electron | 0 | 1 | 6 | 9 | 0 | 0 |
| Total | 26 | 101 | 225 | 660 | 18 | 40 |

All but 23 of the 660 and all 225 are in main owned files. "Keyword surplus" costs no line: removing `export`
shrinks the surface only. The 660 are code the product runs, exported so that a unit test can call it.

### 3.5 The existing guard (`annzarro/tests/static/test_new_modules.py`)

What it covers: every `static/js` module not listed in `base_js_modules.json` must have each named export imported
by another `static/js` module, found with regular expressions; `export *` and `import * as` count as using
everything; a test importer does not count; `// export-unused-ok: <reason>` waives one export.

Its rule, rerun over all 623 modules with no base list and waivers ignored (`dead_tables.py`, a copy of its
expressions): 972 exports have no importer. All 972 are among the 1,054 the tree shake reports for `static/js`
(none found by the guard only), so the two agree where the guard looks.

| What the guard misses | Size |
|---|---|
| The 195 base modules are exempt | 640 of the 972; 82 of the 126 dead exports (nothing or tests only) sit there, `jquery-helpers.js` included |
| Waivers | 560 in the source; 332 exports of new modules pass only by waiver; 41 dead exports are waived, 3 are in new modules and unwaived |
| A namespace or bare dynamic import marks every export used | 16 modules; the 82 exports only the tree shake finds |
| An import made by dead code counts as a use | part of the same 82 |
| It cannot tell "used inside its own module" from "used nowhere" | 225 against 26 |
| Not exported code | `createContentWithSubtabs`; lint warns and does not fail |
| `annzarro/desktop` | 12 modules, 16 exports without a product importer |

560 waivers against 332 waived findings leaves about 228 waiver comments on exports that now have an importer
(by subtraction; those comments were not opened).

### 3.6 Python

| Class | Confidence | File | Name | Line | Lines | Note | Main / churn30 |
|---|---|---|---|---|---|---|---|
| nothing | high | server/server.py | `get_app_instance`, `_app_instance` | 487, 31 | 12 | the global is still assigned at line 143 | yes / 3 |
| nothing | high | core/store_confine.py | `refusal_in` | 299 | 9 | calls only itself | yes / 7 |
| nothing | high | server/listing_probes.py | `forget_all` | 343 | 4 | | yes / 4 |
| nothing | high | core/store_check.py | `_chunks_text` | 205 | 3 | | yes / 4 |
| nothing | high | utils/json_utils.py | `save_json` | 62 | 3 | | yes / 0 |
| nothing | high | server/agent/guard.py | `_transport_refusal` | 323 | 3 | | no / 0 |
| nothing | high | agent/render.py | `_same_json` | 92 | 2 | file is in one-source lane H | no / 0 |
| nothing | high | constants: `ENCODED` (core/nested_columns.py:27), `PIPE_FDS` (headless/cdp.py:56), `STATUS_CLIENT_CLOSED` (server/client_gone.py:49), `dataset_fingerprint` (server/http_cache.py:47) | | | 7 | | yes |
| nothing | high | server/agent/proposal_form.py, renders.py | `ENDED`, `PAGE_FACTS` | 25, 60 | 2 | one-source lane C | no / 0 |
| nothing | medium | core/zarr_reader.py | `ZarrReader._get_shape_from_root` | 1286 | 54 | one commit ever names it (2025-04-24) | yes / 14 |
| nothing | medium | core/zarr_reader.py | `ZarrReader._get_dataframe_columns_info` | 1096 | 42 | occurrences last changed 2025-04-24 | yes / 14 |
| nothing | medium | server/auth.py | `AuthManager.validate_session` | 381 | 21 | one commit ever names it (2025-04-14) | yes / 2 |
| nothing | medium | desktop/builder.py | `ElectronBuilder.get_output_directory` | 246 | 8 | | yes / 0 |
| nothing | medium | core/zarr_reader.py, moments_cache.py | `_estimate_size_mb`, `LayerView.rows_needed` | 667, 365 | 8 | | yes |
| nothing | medium | core/gene_score.py, group_features.py | `LIVE_MAX_S`, `MAX_FEATURE_CELLS` | 128, 84 | 5 | named in comments; a test names `LIVE_MAX_S` as text of a JS file | yes |
| nothing | low | utils/json_utils.py, server/core.py, headless/sources.py | `iterencode`, `get_cookie_path`, `redirect_request` | | 44 | overrides the library calls: live | yes |
| tests | medium | core/zarr_reader.py | `_load_chunked_data`, `_get_dataset_shape`, `_downsample_array`, `_get_matrix_info` | 2635, 944, 2588, 1008 | 257 | only `tests/core/test_zarr_reader.py`; occurrences last changed 2025-04 | yes / 14 |
| tests | public API | core/zarr_reader.py | `ZarrReader.load_progressively` | 2747 | 66 | public method of an exported class: not removable without an API decision | yes / 14 |
| tests | medium | headless/cdp.py | `CdpClient.wait_event` | 261 | 22 | | yes / 1 |
| tests | high or medium | 25 others, 1 to 8 lines each | | | 86 | test hooks such as `_reset_for_tests`, `reset_cache`, `_LISTING_PROBE_CACHE` | |

Totals (`dead_py.json` field `totals`): nothing 14 / 45 lines high, 8 / 138 medium, 3 / 44 low; tests only 15 / 45
high, 15 / 320 medium, 1 / 66 flagged public. Eight `ZarrReader` methods hold 423 of the 614 lines outside the low class: five that only
`tests/core/test_zarr_reader.py` still calls and three that nothing calls.

Modules with no product importer: 15. Ten are desktop build scripts run by `.github/workflows/build.yml` or
`builder.py`; `desktop/freeze.py` is read by `desktop/server/annzarro-server.spec`; `server/display.py`,
`server/paste_focus.py` are imported by name from `server/policy/registry.py:156`; `gunicorn_config.py` is loaded
by gunicorn. One is unreferenced: `annzarro/ui/__init__.py` (1 line, a docstring, unchanged since 2025-04-03).

Settings: 208 leaves in `annzarro/config/schema.yaml`; every key occurs as a word in product Python or JS outside
`annzarro/config`, so 0 unread by this rule. CLI: 178 `add_argument` calls, 0 destinations read nowhere. Both rules
match by word and are weak for common names (`host`, `port`); a setting that is only copied into a defaults table
passes.

### 3.7 CSS and templates

1,534 class names in 2,259 rules. 1,374 occur in product JS, HTML or Python; 72 are built from a prefix
(`tone-${…}`, `${BLOCK}--${state}`); 49 are set by a vendored library; 7 occur only in tests (9 lines); 32 occur
nowhere (228 lines of whole rules). All but three one line rules are in `static/css/styles.css` (main owned, churn 98).

| Classes | Rules | Lines | Since | Confidence |
|---|---|---|---|---|
| `tile-type-option`, `tile-type-grid`, `tile-type-selection` | 7 | 44 | 2025-04-19, the first opener | high |
| `source-tile-option`, `source-tile-label`, `source-tile-icon`, `source-tiles-grid`, `source-selection`, `source-controls` | 11 | 61 | 2025-04-19 | high |
| `add-panel-btn` | 3 | 23 | 2025-04-19 | high |
| `feature-item`, `feature-list`, `feature-type-header`, `feature-type-list`, `feature-selection-dropdown` | 6 | 30 | not traced | high |
| `session-action-button`, `session-list-item`, `session-card-body`, `custom-dropdown-menu`, `app-footer` | 7 | 32 | not traced | high |
| 9 one line rules (`sub-levels__*`, `sub-level__tick`, `ccnt-level__tick`, `ccnt-toolbar__gap`, `cgrp-addrow__fixed`, `dataset-aimed`, `subset-levels__absent-list`) | 9 | 9 | not traced | high |
| `dtsb-clear`, `dtsb-selected`, `dtsb-dropdown` | 6 | 29 | | low: SearchBuilder builds `dtsb-` names |

Lines are rule spans; the comment above a rule is not counted. Templates: all 13 are named by product Python or by
another template.

### 3.8 Checks made

| Check | Result |
|---|---|
| Planted positives and negative controls | `dead_js.mjs --selftest` 37 of 37, `dead_py.py --selftest` 26 of 26, `dead_web.py --selftest` 18 of 18 |
| Exports of `static/js`, AST against the guard's expressions | 3,900 against 3,888 |
| Guard rule against tree shake | 972 in both, 0 guard only, 82 tree shake only |
| Python top level `def` and `class`, AST against a line count | 2,792 against 2,804 |
| Settings, parser against a count of `type:` lines, and against a YAML load | 208, 216, 205 |
| JS modules against `files.tsv`; rerun | 635 = 638 rows of class js less 3 Electron test files; the JSON outputs have the same SHA-256 on a second run |

Opened by hand: every row of the tables in 3.3, 3.6 and 3.7 with a word search of the name over the whole commit
(`git grep -w` in the worktree at the same commit; CSS with a substring search), and the 14 rows of 3.4 with 14 lines or more.
The first runs were wrong three times and the hand check found each: an export named `valueOf` was read as an
import (object prototype), immediately invoked panel objects were counted as 4,600 dead lines, and tests that load
modules through a path helper were not seen. Each has a self test case now. Not opened: the 660 and 225 export
rows, the 476 Python names used only in their own module, the 88 tests only rows of 3.4 under 14 lines.

### 3.9 Limits and rerun

Not measured: unused parameters and unused local variables inside functions; object properties that are not
functions; Python nested functions, class attributes and names hidden by a collision (1,749 of the 5,343
definitions share their name with another definition, so a dead `get` cannot be seen); template blocks and Jinja
macros; HTML ids. The vendored libraries are not tracked, so the two detectors that consult them read
`static/vendor` from a sibling checkout (`--vendor`); without it 49 CSS classes and some option names would be
reported in error.

    git -C <worktree> ls-tree -r --name-only 5c1c5bc92 > DATA/allfiles.txt
    NODE_MODULES=<checkout>/node_modules node --max-old-space-size=2048 m5-tools/dead_js.mjs --data DATA --vendor <checkout>/static/vendor/js
    python m5-tools/dead_py.py --data DATA
    python m5-tools/dead_web.py --data DATA --vendor <checkout>/static/vendor
    python m5-tools/dead_tables.py --data DATA

Run times on a login node: 14 s, 45 s, 77 s, 3 s. No Slurm job was needed.

## 4. Files near their line ceilings, and the ratchets a slice must respect

Measured on commit 5c1c5bc92 by `m5-tools/ceilings.py` (Slurm job 14110313, rc 0; outputs `DATA/ceilings.json`,
`ceilings_ratchets.tsv`, `ceilings_files.tsv`, `ceilings_python.tsv`, `ceilings_top20.tsv`). The script imports each
test module under `annzarro/tests/static` from the archive and calls its own functions (`tree`, `compute`,
`over_ceiling`, `unused_exports`, `current`, `missing`, `counts`, `raw_reads`, `sizes`, `hits`), so every live count
is the number the test sees. No product code is imported.

### 4.1 Headline
- **Every front-end ceiling is tight: slack 0 on all 20 checks of `frontend_ratchets.json`.** The file was regenerated on
  2026-12-14 (949b2b42f, "ceilings lowered to what the merged files hold"). No stale slack exists there for a slice to
  lower; every removal lowers a ceiling in the same commit, and every addition to a listed file needs a removal first.
- **53 of 623 `static/js` files are above 600 lines; each is frozen at exactly its own length.** They hold 65,721 lines
  (44% of the 149,961 lines of `static/js`), 33,921 of them above the 600 line floor. All 53 are main-owned; one is hot.
- 16 more files sit between 510 and 600 lines under the general limit; one is at 600 exactly (`app/view-history.js`).
- **Python has no line ceiling at all**, and ESLint has no `max-lines`, `complexity`, `max-depth`, `max-params` or
  `max-statements` rule (`eslint.config.mjs`, 94 lines, read whole). 36 product Python files exceed 600 lines, 13 exceed
  1,000 and 5 exceed 1,500.
- ESLint warnings: 178 live against a cap of 178 (slack 0): 101 `no-console`, 77 `no-unused-vars`.
- The ceiling counts physical lines, comments and blanks included (`len(text.splitlines())`,
  `test_frontend_ratchets.py:175`). In `main.js` 1,193 of 5,070 lines are comment lines. A slice can therefore lower a
  ceiling by deleting comments; M5 should judge slices on code lines (section on complexity), not on this count.

### 4.2 Every ratchet (live count against ceiling)
Paths are under `annzarro/tests/` unless they start elsewhere. "FR" is `static/frontend_ratchets.json`, lowered by
`python annzarro/tests/static/test_frontend_ratchets.py --write`. That command rewrites the whole file from the tree, so
it raises a number as readily as it lowers one; only the reviewer of the JSON diff stops a rise.

| Ratchet | What it counts | Where | Lowered by | Live | Ceiling | Slack |
|---|---|---|---|---|---|---|
| file lines | lines of each `static/js` file over 600; unlisted files are held to 600 | FR `file_lines`, `test_frontend_ratchets.py:241` | `--write` | 53 files, 65,721 | 53 entries, 65,721 | 0 |
| 14 idiom counts | regex matches per file: raw_fetch 38, abort_controller 19, dom_exception 31, abort_name_test 45, window_assign 14, manager_globals 108, plotly_mutation 102, supersede_counter 26, is_connected 66, history_write 4, event_literal 27, body_swallow_chain 2, silent_gap_ok 2, body_swallow_try 1 | FR, `:215` | `--write` | 485 | 485 | 0 |
| closure lets | closure level `let` in the three managers and `main.js` | FR `closure_lets`, `:246` | `--write` | 93 | 93 | 0 |
| expando names | distinct `.__name` properties | FR, `:220` | `--write` | 89 | 89 | 0 |
| event names | distinct `new CustomEvent('…')` names; any new name fails | FR, `:225` | `--write` | 18 | 18 | 0 |
| upward imports | `utils/` or `ui/` importing a panel or a root module | FR, `:236` | `--write` | 24 | 24 | 0 |
| import cycles | modules in cycles (components) | FR, `:231` | `--write` | 17 (5) | 17 (5) | 0 |
| new module exports | exports of a module outside `static/base_js_modules.json` that no `static/js` module imports | `static/test_new_modules.py:114` | remove the export | 0 | 0 | 0 |
| base module list | base modules that must still exist | `static/base_js_modules.json`, `test_new_modules.py:120` | delete the entry | 195 of 195 exist | 195 | 0 |
| test names | source names of tests per test file, exact both ways | `static/test_names.json`, `static/test_test_ratchet.py:124,131` | `--lower <file>` | 14,255 in 1,458 files | 14,255 in 1,458 | 0 |
| source type literals | `'gene-score'`, `'cell-group'`, `'group-stat'` outside providers | `static/test_literal_ratchet.py` `CEILING` | by hand; tightness tested (`:54`) | 1 | 1 | 0 |
| fixed waits | clock waits per browser or e2e test file | `static/fixed_waits_legacy.json`, `test_no_fixed_waits.py:33` | by hand | 900 in 160 files | 909 in 161 | **9** |
| raw figure reads | `wait_for_function` reading `.data`/`.layout` raw | `static/figure_reads_legacy.json` | by hand; tightness tested | 0 | 0 (empty: a ban) | 0 |
| agent type literals | (file, literal) pairs naming a panel or provider type | `static/type_literals_allowlist.txt`, `test_no_type_literals.py` | delete the line; a line matching nothing fails | 13 py + 4 js | 17 lines | 0 |
| ESLint warnings | warnings of `eslint static/js annzarro/tests/js` (1,138 files; errors always fail) | `layers/config.json:2`, `scripts/gate.py:355`, pinned again at `utils/test_layers_plumbing.py:339` | edit both numbers | 178 | 178 | 0 |
| ESLint spread exemption | files exempt from the `Math.max(...x)` rule | `eslint.config.mjs:11` | delete the entry | 3 files, 4 spreads | 3 files | 0 |
| Plotly bundle bytes | size of the built bundle | `static/test_bundle_size.py:17` | by hand | 2,364,883 | 2,370,000 | 5,117 |
| Plotly bundle gzip | gzip level 9 size | `static/test_bundle_size.py:18` | by hand | 741,687 (zlib-ng) / 738,721 (zlib 1.2.11) | 740,000 | −1,687 / 1,279 |
| HTML sinks | reviewed markup pieces, exact (a stale entry fails, `js/html-sinks.test.mjs:99`) | `js/html-sinks.test.mjs` `ALLOW` | delete the entry | not run | 58 entries | n/a |
| host words, Python | allowed literals; an entry matching nothing fails | `utils/host_words_allow.json` | delete the text | not run | 48 texts, 7 files | n/a |
| host words, JS | allowed strings; the list only shrinks | `js/host-words.allow.json` | delete the entry | not run | 12 strings, 1 path | n/a |
| desktop words | texts the desktop walk may meet | `browser/desktop-words.allow.json` | n/a | not run | 0 (a ban) | n/a |
| L1 manifest | test ids picked for L1; an id not collected fails the gate's manifest stage (`scripts/gate.py:469`) | `layers/l1.json` | `gate.py l1 pick` | 7,141 ids = 2,255 source names in 307 files; all collected | planned 759 of 760 s (browser), 1,549 of 1,553 s (python) | n/a |
| L1 wall time | median and p90 of the last 20 runs | `scripts/gate.py:50-51` | n/a | not measured (the ledger is not in the archive) | 480 s, 600 s | n/a |
| Linux canary | CI-only failures; ids must exist (`utils/test_layers_ci.py:149`) | `layers/canary-linux.json`, `.github/workflows/tests.yml:86` | the lead's approval | 9 tests | 180 s (a warning) | n/a |
| L1 pins | tests the pick always takes | `layers/config.json` `l1_pick.pins` | by hand | 17 ids, all collected | n/a | n/a |

Not ceilings, though the brief expected them: **CSS has no size limit** (`static/test_layout_css.py` pins named rules of
`styles.css`, not a count); `pyproject.toml` configures pylint only with `max-line-length = 100`, and neither
`scripts/gate.py` nor any workflow runs pylint, flake8 or ruff; the workflows add no ratchet of their own beyond the
canary's 180 s warning and `ANNZARRO_REQUIRE_LINT` / `ANNZARRO_REQUIRE_STOCK_ZLIB`. `annzarro/desktop/electron/main.js`
(727 lines) is outside `static/js` and under no ceiling.

**Stale slack a slice could lower** (a ceiling above the live count): only the fixed waits, 9 in 5 entries:
`browser/test_axis_flip.py` 9 of 10, `browser/test_gene_score_options.py` 8 of 11, `browser/test_memory_guard.py` 4 of 5,
`browser/test_outbound_policy.py` 4 of 6, and `browser/waits.py` 0 of 2 (the helper, which the test never counts, so its
entry is dead). The agent type literals (17) are **one-source lanes C and D**.

One line for the owner of the suites: on this host (zlib-ng) `test_bundle_within_budget` is 1,687 bytes over its gzip
budget; under stock zlib 1.2.11 it has 1,279 bytes left.

### 4.3 Files above 600 lines (frozen at their own length)
All 53: limit = lines, slack 0, main-owned. Columns: lines, churn30; `H` marks hot. `p/pu/` is
`panels/plot-utilities/`, `p/tu/` is `panels/table-utilities/`. Total above the floor: 33,921 lines.

| File | Lines | Churn30 | File | Lines | Churn30 | File | Lines | Churn30 |
|---|---|---|---|---|---|---|---|---|
| main.js | 5070 | 115 | p/pu/plot-make.js | 3551 | 78 | data-manager.js | 2746 | 30 |
| utils/dataset-browser.js | 1814 | 10 | panels/gene-set.js | 1787 | 5 | panels/cell-gene.js | 1782 | 121 |
| p/tu/table-data.js | 1762 | 11 | p/pu/plot-update.js | 1733 | 47 | panel-manager.js | 1659 | 31 |
| panels/cell-grouping.js | 1644 | 65 | utils/vocabulary.js | 1589 | 177 | p/pu/listeners.js | 1476 | 55 |
| p/pu/plot-aesthetics-menu.js | 1430 | 32 | p/pu/panel-ui-update.js | 1349 | 56 | utils/grouping-order.js | 1326 | 18 |
| p/tu/table-ui-make.js | 1319 | 21 | session-manager.js | 1318 | 14 | selection-tile.js | 1295 | 24 |
| utils/memory-guard.js | 1294 | 18 | p/pu/large-plot.js | 1284 | 52 | panels/cell-count.js | 1274 | 87 |
| panels/cell-grouping/group-grid.js | 1274 | 39 | panels/cell-gene/draw.js | 1273 | 55 | panels/cell-count/controls.js | 1236 | 72 |
| p/pu/plot-make-helper.js | 1228 | 43 H | utils/count-plot-model.js | 1226 | 42 | panels/gene-signature.js | 1220 | 40 |
| utils/coverage.js | 1116 | 10 | utils/panel-surface.js | 1016 | 26 | panels/cell-gene/options.js | 985 | 83 |
| utils/group-stat-source.js | 936 | 29 | subset-dialog.js | 895 | 8 | utils/legend-options.js | 864 | 5 |
| utils/score-source.js | 854 | 54 | utils/cell-group-source.js | 803 | 52 | panels/cell-count/sets.js | 802 | 28 |
| utils/venn-euler.js | 775 | 7 | panels/cell-plot.js | 746 | 25 | panels/cell-count/controls-model.js | 724 | 35 |
| utils/dataset-browser-model.js | 706 | 4 | utils/memory-guard-ui.js | 702 | 19 | utils/group-sources.js | 701 | 34 |
| utils/table-resolver.js | 683 | 6 | panels/gene-plot.js | 668 | 12 | panels/gene-table.js | 668 | 17 |
| panels/cell-table.js | 656 | 12 | utils/derived-store.js | 651 | 12 | p/pu/options-popover.js | 646 | 26 |
| utils/cell-grouping.js | 644 | 34 | utils/cell-gene-model.js | 641 | 23 | utils/deeplink.js | 633 | 5 |
| utils/dataset-info.js | 626 | 4 | panels/cell-gene/sections.js | 621 | 37 |  |  |  |

### 4.4 Files within 15% of the general 600 line limit
16 files with 510 to 600 lines, none listed, all main-owned, none hot (lines, slack, churn30):

| File | Lines | Slack | Churn30 | File | Lines | Slack | Churn30 |
|---|---|---|---|---|---|---|---|
| app/view-history.js | 600 | 0 | 6 | p/pu/large-interact.js | 598 | 2 | 11 |
| panels/cell-grouping/factors.js | 590 | 10 | 12 | utils/derived-sources.js | 585 | 15 | 11 |
| utils/source-notices.js | 574 | 26 | 21 | config.js | 551 | 49 | 23 |
| admin/policy-widgets.js | 550 | 50 | 2 | admin/site-settings.js | 544 | 56 | 0 |
| ui/strip-picker.js | 537 | 63 | 5 | utils/host-binding.js | 530 | 70 | 15 |
| utils/plot-export.js | 527 | 73 | 13 | p/tu/panel-tracker.js | 523 | 77 | 1 |
| p/pu/panel-ui-make.js | 518 | 82 | 27 | utils/colour-info.js | 515 | 85 | 2 |
| p/tu/line-select-ui.js | 514 | 86 | 0 | utils/gl-scene.js | 510 | 90 | 4 |

These are the natural targets of an extraction out of a frozen neighbour, and they cannot take it:
`panels/cell-grouping/factors.js` has 10 lines left while `createFactors` (607 lines) still lives in `cell-grouping.js`.

### 4.5 Python
No ceiling exists (see 4.2). Sizes from `DATA/ceilings_python.tsv` (newline counts, equal to `files.tsv`); churn30 in
brackets; `new` marks a file main does not own.

| Product file over 1,000 lines | Lines | Churn30 | Product file over 1,000 lines | Lines | Churn30 |
|---|---|---|---|---|---|
| annzarro/core/zarr_reader.py | 3707 | 14 | annzarro/server/routes/data_routes.py | 3304 | 22 |
| annzarro/core/gene_score.py | 2401 | 26 | annzarro/core/subset.py | 1781 | 2 |
| annzarro/core/cell_groups.py | 1674 | 30 | annzarro/core/moments_cache.py | 1485 | 9 |
| annzarro/cli.py | 1314 | 5 | annzarro/core/dataset_panel_sets.py | 1250 | 9 |
| annzarro/agent/check.py (new; one-source lane C) | 1103 | 0 | annzarro/core/name_index.py | 1097 | 7 |
| annzarro/server/text_index.py | 1093 | 7 | annzarro/core/store_confine.py | 1080 | 7 |
| annzarro/core/h5ad_reader.py | 1053 | 10 |  |  |  |

The first five exceed 1,500. The 23 between 600 and 1,000: utils/config_manager.py 981 (4), server/access.py 969 (1),
server/core.py 967 (13), core/remote.py 939 (5), server/routes/cell_groups.py 916 (21), server/agent/renders.py 872
(new), core/binning.py 861 (12), core/group_features.py 834 (14), server/routes/compute_stream.py 799 (12),
server/site.py 786 (5), core/store_check.py 748 (4), core/dataset_info.py 727 (7), core/h5ad_panel_sets.py 670 (6),
server/auth.py 656 (2), core/gene_moments.py 649 (8), export.py 648 (12), server/agent/owner.py 644 (new),
core/caching.py 631 (1), core/group_boxes_groups.py 623 (2), core/cell_grid.py 614 (16), core/fingerprint.py 608 (5),
core/read_guard.py 606 (4), core/array_response.py 605 (1). Product Python: 231 files, 75,734 lines, 18,095 of them
above 600. Tests: 1,064 Python files, 227,304 lines; 53 over 600, 10 over 1,000, **none over 1,500** (largest
`tests/browser/test_agents_page.py`, 1,393). Tools over 600: `scripts/gate.py` 1,237, `docs/_tools/shoot_userguide.py`
1,129, `annzarro-install.py` 674, `docs/_tools/shoot_figs13.py` 667, `docs/_tools/make_annzarro_store.py` 663. The
Python files were not opened for this section.

### 4.6 The 20 files with least slack and highest churn30
All have slack 0 and are main-owned (`DATA/ceilings_top20.tsv`: slack ascending, then churn30 descending). Each was
opened: header, declaration spans and inner function list by a scratch outline; bodies read where a claim says so.
"Removes" means fewer lines in total; "moves" means the same lines in another file.

| File (lines, churn30) | Holds | Pinned by | Extraction that removes lines |
|---|---|---|---|
| utils/vocabulary.js (1589, 177) | the interface word tables: `cellGene` 379 lines, `countPlot` 235, `definitions` 201, `orderInList` 179 | real size, one concern, data | none; a split per panel only moves. Only deleting unused words removes. The most contended ceiling: every new word needs a deletion first |
| panels/cell-gene.js (1782, 121) | one closure `CellGenePanel` of 1,552 lines, 90 inner functions, 66 imports | several concerns: lifecycle, config and undo, requests, statistic menus, painting | a shared panel shell: it has 20 lifecycle function names in common with `cell-count.js`; `commit` and `undo` were read in both and are the same skeleton around a different normaliser |
| main.js (5070, 115) | one `App` closure of 4,945 lines, 142 closure functions, 111 imports, 1,193 comment lines | several concerns: init, UI wiring, shortcuts (243 lines), panel-set list and dialog (348), dataset load | splitting by concern moves; also bound by the closure lets ratchet |
| panels/cell-count.js (1274, 87) | one closure `CellCountPanel` of 1,041 lines, 63 inner functions | several concerns, same shape as cell-gene.js | the same panel shell |
| panels/cell-gene/options.js (985, 83) | by its header two halves: pure `figureExtras`/`barSettings`/`tableOf`, and a DOM `mount` of 454 lines with `rangeSlider`, `radios`, `popover` | two concerns | the DOM half moves; its generic widgets remove only if the other panels' controls take them (not verified) |
| p/pu/plot-make.js (3551, 78) | cell plot loading and drawing; `loadDataAndCreatePlot` 592 lines, `createPlot` 560, `loadAxisData` 496, `buildPlotLayout` 360 | several concerns and four very long functions | a split moves; removal needs the long functions' branches unified (complexity section) |
| panels/cell-count/controls.js (1236, 72) | one `createControls` of 1,145 lines, 56 inner functions, one per row of the form | several concerns in one closure | form row widgets shared with `cell-grouping.js` (9 function names in common: `radio`, `option`, `editorOf`, `fillEditor`, …; bodies not compared) |
| panels/cell-grouping.js (1644, 65) | `createFactors` 607 lines, `createSettings`, `createStatus`, and `CellGroupingPanel` 740 lines | several concerns | the panel shell removes; moving `createFactors` only moves, and `cell-grouping/factors.js` has 10 lines left |
| p/pu/panel-ui-update.js (1349, 56) | 39 functions, 25 exports: axis and key selectors, colour slider UI, table filter select | several concerns | a split moves |
| p/pu/listeners.js (1476, 55) | three wiring functions: `setupColorControls` 559 lines, `setupAxisSelectorListeners` 317, `setupPlotControlListeners` 313 | real size of per-control wiring | wiring driven by a table of controls would remove; a split moves |
| panels/cell-gene/draw.js (1273, 55) | pure figure builder, 87 small functions (largest 101 lines) | real size, one concern | legends (about 300 lines) only if the count plot's legends match (not verified) |
| utils/score-source.js (854, 54) | the page side of the `gene-score` provider | real size plus a parallel implementation | a provider base: 10 top-level names in common with `cell-group-source.js`, whose header says "Its structure follows utils/score-source.js" |
| p/pu/large-plot.js (1284, 52) | the path for millions of points; `_drawLargePlot` 420 lines; 348 comment lines | real size, one concern | none seen; it is a deliberate second path beside plot-make.js |
| utils/cell-group-source.js (803, 52) | the `cell-group` provider | parallel implementation | the provider base; 21 top-level names in common with `group-stat-source.js` (936 lines) |
| p/pu/plot-update.js (1733, 47) | `updateNow` 776 lines keyed on nine option flags; `highlightFocusedEntity` 204 | one very long function, several concerns | a split moves |
| p/pu/plot-make-helper.js (1228, 43, hot) | 45 functions, 39 exports: layout, click handler, viewport tracking, kept ranges | several concerns (a helper collection) | a split moves |
| utils/count-plot-model.js (1226, 42) | pure model, 88 small functions, 39 exports, 315 comment lines | real size, one concern | none seen |
| panels/gene-signature.js (1220, 40) | one IIFE panel of 1,128 lines, 72 inner functions | several concerns | the panel shell (12 names in common with cell-gene.js) |
| panels/cell-grouping/group-grid.js (1274, 39) | one `mount` of 1,208 lines, 65 inner functions: rows, menus, cross-table, CSV, requests | several concerns in one closure | a split moves |
| panels/cell-gene/sections.js (621, 37) | "Two parts, one file" by its header: the configuration model and the gene axis | two concerns, 21 lines over the floor | moving either part takes it off the list; nothing removes |

Three extractions would remove rather than move: a panel shell for the four closure panels (cell-gene, cell-count,
cell-grouping, gene-signature; 5,920 lines together), a provider base for the three source providers (2,593 lines), and
shared form row widgets. Whether the bodies are alike enough is the duplication section's measurement; here only names
and two bodies were compared.

### 4.7 Removing a test: what fails, and the sanctioned procedure
The rule, `annzarro/tests/static/test_test_ratchet.py:1-7`:
> No test leaves the suites unnoticed: ``test_names.json`` lists the tests of every test file. A listed one that is gone
> fails here, and so does one the list lacks […] Removing or renaming a test is therefore an edit of the manifest, which
> a reviewer reads. […] To take tests out on purpose (a rename too): ``... --lower <file> [<file> ...]``, which prints
> the names it takes out. A name is what the source says: a parametrised test or a loop that makes many is one name, and
> a skip is not seen.

| Change | What fails | Sanctioned step |
|---|---|---|
| delete or rename a test function or Node `test(...)` | `test_no_listed_test_is_gone` (`:124`), "tests gone (deliberate? then --lower <file>)" | `--lower <file>`; it rewrites that file's entry alone and prints the names taken out |
| merge two tests into one parametrised test | both old names fail `:124`; the new name fails `test_every_test_is_listed` (`:131`) | `--lower <file>` (the file's entry becomes what it holds now) |
| move a test to another file | gone in one file, unlisted in the other | `--lower <old>` then `--write` |
| delete a whole test file | every name of it, `:124` | `--lower <file>` removes the key (`:96-97`) |
| name a file that lost nothing | `--lower` refuses and changes nothing (`:88-91`) | n/a |
| drop parametrised cases, or add a skip | nothing: one source name stays (`:7`) | no trace; a reviewer must see it in the diff |

`--write` never takes a name out (`raised`, `:79-82`). Names are compared as multisets per file, so one of two equal
names counts. The manifest diff must be in the same commit, and the M5 order should require the `--lower` output in the
commit message, since that output is the only list of what left.

Four further lists name tests or test files and are not updated by `--lower`:

- `layers/l1.json`: 2,255 of the 14,255 source names (307 files) are in L1. A deleted one fails the gate's manifest
  stage ("listed tests were not collected", `scripts/gate.py:456-469`); the static test checks only that the files exist
  (`utils/test_layers_gate.py:325`). A re-pick (`gate.py l1 pick`) is needed.
- `layers/canary-linux.json` (9 ids, `utils/test_layers_ci.py:149`) and `l1_pick.pins` (17 ids; a pin that is not a test
  stops the pick).
- `static/fixed_waits_legacy.json`: 161 browser and e2e files; a listed file that is gone fails
  `test_no_fixed_waits.py:39`. `layers/config.json` `provisional_browser_files` names 55 more (all exist).

A gap in the ratchet: a test taken over by `from … import *` is collected but not listed (the walker reads only named
imports, `:36-37`). One file does this, `tests/server/test_listed_members_read_h5ad.py`; 7 of its L1 source names have no entry
in `test_names.json`, so they could leave without a trace.

### 4.8 What a newly extracted shared module must satisfy
A module not in `base_js_modules.json` is "new" (428 of 623 are; 73,886 lines). Rules, each from the test named:

| Rule | Source |
|---|---|
| Every export is imported by another `static/js` module; a test's import does not count. Otherwise `// export-unused-ok: <reason>` on the export line or the line above. `export *` and `import * as` use everything | `test_new_modules.py:3-6, 114` |
| At most 600 lines; it has no entry in `file_lines` | `test_frontend_ratchets.py:241` |
| Ceiling 0 for each of the 14 idioms: no raw `fetch(`, `new AbortController`, `new DOMException(`, `=== 'AbortError'`, `window.x =`, `window.PanelManager`, Plotly mutation verbs, supersede counters, `.isConnected`, history writes, `new CustomEvent('…')`, swallowed bodies, `silent-gap-ok` | `test_frontend_ratchets.py:4, 215` |
| No new expando property name, no new event name, no new import cycle | `:220, 225, 231` |
| In `utils/` or `ui/`: no import of a panel or of a root module other than `config.js` and `policy.js` | `:140-146, 236` |
| No source type literal; in `static/js/agents/` no panel or provider type literal | `test_literal_ratchet.py`, `test_no_type_literals.py` |
| No ESLint error and no new warning (the cap has no slack); no `Math.max(...x)`; no function named confirm, alert or prompt | `eslint.config.mjs`, `scripts/gate.py:355` |
| No `Plotly.newPlot`/`react` outside `utils/panel-surface.js`; markup from strings passes the HTML sinks scan; the four host words stay out | `test_no_silent_gap.py`, `js/html-sinks.test.mjs`, `js/host-words-scan.test.mjs` |

Three consequences for a simplification slice:

1. **The idiom ceilings are per file.** Moving a counted occurrence (a `Plotly.restyle`, an `.isConnected`) from a
   listed file into a new module fails for the new module although the total is unchanged. The JSON must gain an entry,
   which reads as a rise; the docstring's rule is "A number may fall, never rise" (`test_frontend_ratchets.py:4`). A
   slice should state the before and after totals so the reviewer can see a move, not a rise.
2. **Renaming or splitting a base module removes its exemption.** The 195 base modules hold 631 exports that no
   `static/js` module imports, in 136 files (`unused_exports(JS_ROOT, set())` minus the new modules' findings). The part
   that moves to a new file must import-justify each export or drop it; dropping is a removal M5 wants. A renamed base
   module must also leave `base_js_modules.json` (`test_new_modules.py:120`).
3. New modules already carry 548 `export-unused-ok` marks: exports that only tests or a later step use. Whether they
   are dead is the dead code section's question; the count is here because the mark is this ratchet's escape hatch.

### 4.9 Checks on the numbers, and what was not measured
| Number | Independent check |
|---|---|
| 623 JS files | `git ls-files static/js \| grep -c '\.js$'` in the worktree at the same commit: 623 |
| 53 files, 65,721 lines, 33,921 above 600 | a separate scratch count of `splitlines` over the worktree gave the same three numbers; the script asserts the JSON's keys equal the live keys |
| line counts against `files.tsv` | equal for 604 files; 19 files lack a final newline, where the test counts one more than the newline count. The test's count is used |
| 14,255 test names | live equals listed (0 gone, 0 unlisted); pytest collects 21,417 ids (`DATA/tests_collect.txt`), which holds all 7,141 L1 ids, 9 canary ids and 17 pins |
| 178 warnings | per rule sums to 178 (asserted); 1,138 files linted = 623 + 515 `.mjs` under `annzarro/tests/js` |
| gzip size | two Pythons: zlib-ng 741,687, zlib 1.2.11 738,721; raw bytes equal. Detectors: `--selftest` plants a near-ceiling file, one at exactly 85%, two negatives, a stale and an over entry |

Not measured: the L1 wall time (its ledger is outside the archive); the live side of the HTML sinks, host words and
desktop words lists (entry counts only: Node, product-importing and browser tests were not run); CI's own zlib.

Rerun (the job runs in `DATA/src` with it on `PYTHONPATH`): `python m5-tools/ceilings.py --selftest`, then
`sbatch --parsable slurm/m5.sbatch DATA ceilings python TOOLS/ceilings.py --data DATA --node <node> --node-modules
<folder holding node_modules> --eslint --stock-python /usr/bin/python3`.

## 5. Legacy paths kept only for old versions (product code)

Measured at commit 5c1c5bc92 (version 0.9.4). Two instruments, both in `m5-tools/legacy.py`:

- a **keyword survey** over the 905 product files of `DATA/files.tsv` (classes py, js, web) plus `pyproject.toml`,
  `setup.py` and `package.json`: `legacy.py --data DATA` writes `DATA/legacy_survey.tsv` and `.json`;
- a **hand register**, `m5-tools/legacy_register.tsv`, one row per legacy path read in the code, which
  `legacy.py --data DATA --check` validates (file exists, line ranges inside the file, anchor text inside the first
  range, no line claimed twice, each named test file and test name present) and totals into
  `DATA/legacy_register_check.tsv` and `DATA/legacy_register.json`.

### 5.1 Headline

| Measure | Value | Command |
|---|---|---|
| Product files scanned | 908 (905 + 3 build files) | `legacy.py --data DATA`; 905 checked with awk on `files.tsv` |
| Files with a keyword hit | 484 | same |
| Hits / distinct lines | 2,595 / 2,537 | same |
| Register rows / lines | 57 / 905 | `legacy.py --data DATA --check`; 905 recomputed with awk from the ranges |
| keep | 29 rows, 536 lines | same |
| ask the operator | 25 rows, 310 lines | same |
| remove now | 3 rows, 59 lines | same |
| Survey hit lines inside a register range | 165 of 2,537 | same |

The survey is a search aid, not a measure of legacy code: 6.5% of its hit lines fall in a registered range. Most hits are
ordinary words (`fallback` 322; `renamed` 448, of which 147 are "no longer"; `zarr` 365; `format_v` 417, of which 198 are
the `v1` of `/api/v1`; counted with awk on the survey file). The register is the measure. It is a **lower bound**: a row counts only the lines that are cleanly bounded,
and three paths are threaded through more code than their rows count (5.6).

The product is young: v0.1.0 is of 2025-04-15, v0.2.0 of 2026-10-02 and v0.9.4 of 2026-12-15 (`git tag
--sort=creatordate`). Every "old version" below is at most ten weeks old, except 0.1.x and the foreign formats (anndata
0.7, zarr 2).

### 5.2 What one support-window rule would release

Each row names the rule that would release it. The M5 order drops no feature, so every rule here is the operator's to
decide; only `unreachable` needs no decision.

| Rule | Meaning | Rows | Lines | Verdicts in it |
|---|---|---|---|---|
| `unreachable` | nothing can produce the input | 3 | 59 | remove |
| `never-released` | a stored form that no tagged release ever wrote | 10 | 133 | ask |
| `passed-removal` | a deprecation whose announced removal version has passed | 2 | 11 | ask |
| `api-unused` | an HTTP route, parameter or Python function no page or test of the tree needs | 3 | 63 | ask |
| `zarr-library-3` | require the zarr 3 library (zarr format 2 stores stay readable) | 4 | 72 (at least) | ask |
| `browser-floor` | state a minimum browser | 4 | 23 | ask |
| `page-server-skew` | the page never meets an older server | 1 | 2 (at least) | ask |
| `before-0.4` | sets saved before 0.4.0 | 3 | 47 | keep |
| `before-0.8` | files, links, browser state and installs from before 0.8.0 | 13 | 284 | keep (12), ask (1) |
| `before-0.9` | links and sets of 0.8.0 to 0.9.0 | 2 | 24 | keep |
| none | promised without limit, or still produced today | 12 | 187 | keep |

A rule "nothing saved before 0.8.0 is read" would release `before-0.4` + `before-0.8` = 331 lines, of which 216 are the
panel-set folder of installs older than 0.7.2 (5.4), not a file format. "Nothing a release did not write" releases 133.

### 5.3 Findings that need a decision

**A. Three paths nothing can reach (remove now, 59 lines).**

| Row | File:lines | Lines | Why unreachable | Main-owned / churn30 |
|---|---|---|---|---|
| `auth-no-werkzeug` | `annzarro/server/auth.py:452-454, 597-614, 637-654` | 39 | hashing and checking of passwords when Werkzeug cannot be imported; Werkzeug is a declared dependency (`pyproject.toml:37`) and Flask needs it. No test names `_hash_password` (`--find`, 0 lines) | yes / 2 |
| `reader-delegates` | `annzarro/core/zarr_reader.py:666-681` | 16 | three delegates marked `# Deprecated method`; `--find` shows no caller in product or tests. The two that follow (`_add_to_cache`, `_get_from_cache`, lines 683-711) are called by tests only (7 calls in 4 test files) and are not counted | yes / 14 |
| `layout-tiles-noop` | `static/js/panel-manager.js:1094-1097` | 4 | a branch for a layout with `tiles` or `structure` that restores nothing and only logs; code of 2025-04 | yes / 31 |

These are dead code more than version support; the dead-code section owns the general measure.

**B. Stored forms that no release wrote (ask, 133 lines).** The Cell-Gene, Cell Count and Cell Grouping panels and
`annzarro/core/gene_score.py` do not exist at v0.7.6 (`git cat-file -e v0.7.6:<path>`), and first shipped in 0.8.0.
The readers below entered in the same release as their panels (`git log -S`, first tag v0.8.0 or v0.8.2), so the forms
they read were written only by development builds between releases. Their comments say so: "LEGACY (test builds)",
"never written", "written by an earlier 0.8.2 build".

| Form | Rows | Lines | Evidence | Test that pins it |
|---|---|---|---|---|
| `order.keys` (a full list of group keys) | `dev-order-keys-schema`, `dev-order-keys-order` | 57 | absent at v0.8.1; v0.8.2 already calls it legacy | `grouping-anchors.test.mjs` "legacy: order.keys shows what 0.8.2 d090ef98 showed", `grouping-order.test.mjs` "a legacy list (order.keys, read as anchors)" |
| `offered`, `layers` of method options | `dev-offered-layers` | 41 | `options-model.js` absent at v0.7.6; at v0.8.0 "nothing writes them back" | `offered-removal-model.test.mjs` |
| statistic ids `pct_expressing`, `pct_above`, method id `detected` | 5 rows | 25 | the strings occur in 0 files at v0.7.6 (`git grep`) | `fractions.test.mjs`, `test_check_render_cli.py` |
| `dotSizes` (a px range) | `dev-dot-sizes` | 8 | 0 files at v0.7.6 | `cell-gene-options.test.mjs` "a link from before keeps its px range" |
| `style` of a 2D density | `dev-density-style` | 2 | Count Plot absent at v0.7.6 | `cell-count-controls.test.mjs` |

Who can still produce them: links and sets saved from a test build, if a test site was shown to users between 2026-10-28
and 2026-12-01. Only the operator knows. One exception to check before removal: the agents' schema pattern still accepts
`stat:pct_above` (`annzarro/tests/agent/parity_configs.py:26`), so an agent can write that id today (one-source lane B/C
owns that pattern). Not in the count, same class: a stored `true`/`false` for `cluster.dendrograms` ("before 0.8.0",
half of `cell-gene/options.js:114`) and the override field `keep` (`order-schema.js`, about line 200).

**C. A deprecation whose removal version has passed (ask, 11 lines).** `./config.yaml` in the start directory is still
read (`annzarro/utils/config_manager.py:212-217`) and warns "This stops working in 0.8"; the product is at 0.9.4.
CHANGELOG 0.7.2: "this stops working in 0.8". `docs/reference/configuration.md:11` already admits it: "the warning says
it stops working in 0.8, a release that has passed; no later removal is scheduled yet". Pinned by
`annzarro/tests/utils/test_state_paths.py::test_project_config_still_works_but_is_deprecated`. Either remove the layer
(and the test) or correct the sentence in three places (code, `annzarro paths`, the test). This is the only temporary
path with a stated removal version that has passed; the other dated one, `annzarro export SOURCE --store DATASET`, says
"will be deprecated at 1.0" and stays.

**D. The zarr 2 library (ask, at least 72 lines).** zarr **format** 2 stores are the normal case and stay. The legacy
path is the zarr 2 **library** (`zarr>=2.13.0` in `pyproject.toml:35`). Promise, CHANGELOG 0.9.1: "A server on zarr 2
still works on 3.11, with `pip install "zarr<3"`". Four rows are registered (the checking `DirectoryStore` of
`store_confine.py:995-1037`, the remote open of `remote.py:690-703`, one writer branch, the format 3 refusal). The
remaining branches are single conditionals: `--find 'ZARR_V3|_ZARR3|ZARR_LIBRARY_MAJOR|zarr2|…' --cls py` gives 44 lines
in 11 files (one a false match). Pinned by the required CI job "L1 (Python 3.11, zarr 2)" (`.github/workflows/tests.yml:127`) and the full
suite's zarr 2 matrix entry; dropping the library also drops that lane and `annzarro/tests/zarr_compat.py`.

**E. Routes and functions no page needs (ask, 63 lines).** `GET /api/v1/core/datasets`
(`annzarro/server/routes/core.py:38-84`, named `list_legacy_datasets`) is called by no page (`--find 'core/datasets'
--cls js`: 0 lines) but is listed in `docs/reference/http-api.md:1027` and called in 9 test files; it is also the only
caller of `data_manager.list_datasets`. `dataset_id` as a second name of `dataset_path` on `/data/info` (3 lines) has
one test line. `run_export` (`annzarro/export.py:517-529`, "kept so existing scripts keep working") has no caller, test
or documentation line.

### 5.4 Register by category

Lines are the registered ranges. "MO" = main-owned, "ch" = churn30 of the file.

| Category | Rows | Lines | What still produces it | Pinned by | Promise | Verdict |
|---|---|---|---|---|---|---|
| Panel sets in `<data_dir>/sessions` (server, CLI `panel-sets migrate`, `annzarro paths`, desktop offer, health badge) | 6 | 216 | every install made before 0.7.2 that has not copied: it still reads **and saves** there | `test_panel_sets_location.py` (23 tests), `desktop-state.test.mjs` | CHANGELOG 0.7.2: "Nothing moves by itself" | keep; `before-0.8` |
| Ownerless stored sets (`legacy_admin_only`) | 1 | 5 | set files saved before owners were recorded | `test_session_permissions.py` | none | keep |
| Sets saved before 0.4.0 (top-level `panelConfigs`, no `view`): page, `annzarro export`, `panel-sets check` | 3 | 47 | files of 0.2.0 to 0.3.1 (four days) and 0.1.x | `panelset-view.test.mjs`, `test_sources.py::test_a_set_from_before_v040_is_accepted_not_refused`, `test_check.py` | none found | keep; `before-0.4`. `check.py` part: one-source lane C |
| Link forms: `?view=` query, uncompressed payload, flat `view.panels` | 3 | 20 | an external tool (DoLiMap), hand-written links, browsers without deflate | `deeplink.test.mjs` (3 named tests) | `docs/reference/deep-links.md:315`: "Legacy links keep working … permanently supported"; `:382` | keep |
| Saved plot settings: font, margins, colour model | 3 | 30 | links, sets, autosaves of 0.2.0 to 0.7.6 | `fonts.test.mjs`, `plot-options.test.mjs`, `plot-theme.test.mjs` | none found | keep; `before-0.8` |
| Saved grouping settings of releases: `off: true` (0.8.2), `levels` (to 0.9.0) | 2 | 24 | links and sets of those releases | `group-visible.test.mjs` "a 0.8.2 link", `factor-levels.test.mjs` | none found | keep; `before-0.9` |
| Stored forms of test builds (5.3 B) | 10 | 133 | test-build links only | see 5.3 B | none | ask |
| localStorage key `annzarro.recentDatasets:<origin>` | 1 | 17 | a browser that last opened the site before 0.5.2 | `dataset-recents.test.mjs` | `docs/deployment/public-site.md:92` lists the key | keep; `before-0.8` |
| Configuration: start-directory file, three settings of 0.7.2, `ANNZARRO_HOME`, `users.json` in a checkout | 6 | 34 | site files and service units; `ANNZARRO_HOME` is set by the product's own `export.py` | `test_state_paths.py`, `test_limits_registry.py` | CHANGELOG 0.7.2 and 0.7.3 | keep 17, ask 17 |
| CLI: `export SOURCE --store`, `--panel`; `run_export` | 2 | 26 | users' scripts; 6 of the product's integration test calls use `--store` | `test_export_reproducible.py` | `docs/reference/cli.md:299`: "still works, and will be deprecated at 1.0" | keep 13, ask 13 |
| AnnData encodings: 0.7 categoricals (`__categories`), pre-0.7 h5ad shapes | 4 | 62 | stores written by anndata 0.7 and older, on users' disks | `store_corpus.py` (`old_categorical`, `h5ad_old_categorical`), `test_h5ad_parity.py`; the pre-0.7 h5ad branches (4 lines) have **no test** | CHANGELOG 0.8.4: "Datasets written by old versions of anndata show their labels" | keep |
| zarr 2 library (5.3 D) | 4 | 72 | a server installed with `zarr<3` | CI lane, `test_zarr_v3_stores.py` | CHANGELOG 0.9.1 | ask |
| HTTP: `core/datasets`, `dataset_id`, `/datasets/<path>/uns/<key>` | 3 | 93 | external API clients | `test_server_endpoints.py`, `test_store_conformance.py` | `http-api.md:1027-1028` list the routes | keep 43, ask 50 |
| Page against an older server | 1 | 2 | nothing (5.5) | none | none | ask |
| Browser fallbacks | 5 | 65 | plain http (clipboard, 42 lines: keep); old browsers (23 lines) | `clipboard.test.mjs`, `last-sessions.test.mjs` | no browser floor is documented (`--find` over docs: 0 lines) | keep 42, ask 23 |
| Unreachable (5.3 A) | 3 | 59 | nothing | none | none | remove |

Every file in the register is main-owned except `annzarro/agent/check.py`. The rows in the most active files (churn30):
`static/js/main.js` 115 (`link-flat-panels`), `listeners.js` 55, `count-plot-model.js` 42, `cell-gene/sections.js` 37,
`cell-grouping.js` 34, `panel-manager.js` 31; the full list with MO and churn30 per row is
`DATA/legacy_register_check.tsv`.

### 5.5 Categories with nothing to register

| Category | Finding | How checked |
|---|---|---|
| Store versions of AnnZarro's own data | `uns["annzarro"]` has `schema_version` and one reader per major version (`core/dataset_schema.py:13-19`); only version 1 exists, so there is no upgrade path yet | read the module; `--find 'READERS|schema_version'` |
| Policy, access and overlay files | all are `"version": 1` (`server/access.py:54`, `admin/overlay.py:8`, `admin/settings.py:59`); no migration code | `--find '"version"|ACCESS_VERSION'` |
| User database | no schema migration; the only old-format code is the unreachable Werkzeug fallback (5.3 A) | read `server/auth.py:440-454, 597-657` |
| Desktop app against another server version | the app loads its page from its own bundled server (`desktop/electron/main.js:355`, `loadURL(serverUrl)`), so page and server are one version | read `main.js` |
| Page against an older server | 26 comment sites say "an older server" or "a server without the route" (`--find 'older server|an older one|…' --cls js,py`: 40 lines, 26 of that kind by reading the list). The page ships in the same wheel as the server, so no supported set-up produces the skew. Seven sites were opened: six double as error handling for a failed request and cannot be cut cleanly; only the flat `ui_*` keys of `/api/v1/config` (`static/js/config.js:22-23`) are purely for an older server (the server sends none: `--find 'ui_max_cells' --cls py`, 0 lines) | read 7 of 26 |
| Old package layout, import aliases | none found; `annzarro/data/manager.py:5-9` records that the old stateful class was already removed | keyword `alias` (88 hits) read by file |
| Python version branches | one hit (`requires-python = ">=3.11"`); no `sys.version_info` branch in product code | survey keyword `python_ver` = 1 |
| Layout versions | `view.v` is 1 or 2; the normal form (`static/js/utils/layout-tree.js`, `annzarro/agent/layout_form.py`) is applied to every layout, old or new, so it is not a legacy-only path. A view is written as 2 only with a split of three or more, so that 0.8.4 still opens the rest (CHANGELOG 0.9.0 upgrade note) | read both modules' headers |

### 5.6 The compatibility corpora

`annzarro/tests/compat/` holds 8 files, 2,187 lines: `make_corpus.py` (224 lines, run against a release tag) and

| Corpus | Entries | Forms |
|---|---|---|
| `v0.4.0` | `four-panels`, `subset-by-leiden`, `umap-by-cell-type` | a `#view=z1.` link and a panel set file each |
| `v0.8.4` | `layout-shapes` | the same |

Promise (`make_corpus.py:15-16`): "Later releases must open every entry without error and restore its layout and
panels. Same pixels across versions are not promised." CHANGELOG 0.9.0: "Layouts from older links, panel sets and
autosaves open in the new form with the same arrangement".

Tests (`DATA/tests_collect.txt`): `annzarro/tests/browser/test_compat_corpus.py`, 10 ids
(`test_the_corpus_is_there`, `test_the_recorded_tree_in_the_normal_form`, and
`test_an_older_view_opens_with_its_layout_and_panels[…]` for the 8 entry and form pairs);
`annzarro/tests/server/test_agent_view_form.py` (4 ids over the set files);
`annzarro/tests/js/layout-normalise.test.mjs:234`; `annzarro/tests/browser/test_check_layout_sizes.py`.

What the corpora do **not** cover, so that a slice cannot rely on them:

- nothing older than v0.4.0: the pre-0.4 form (47 lines) is pinned only by hand-made fixtures in unit tests;
- nothing between 0.4.0 and 0.8.4: the font, margin and colour-model readers (30 lines) and the 0.8.2 `off: true`
  reader have unit tests only;
- no Cell-Gene, Cell Count or Cell Grouping panel of any release (they shipped in 0.8.0; the 0.8.4 entry is about
  layout shapes), so the readers of 5.3 B and of `levels` have no release-made input at all;
- no 0.9.x entry.

A corpus entry made from the v0.8.0 and v0.9.0 tags with the three new panels would turn the "ask" of 5.3 B into a
measured answer: whatever those entries do not exercise was never written by a release.

### 5.7 Limits of this measurement

- **Lower bounds.** `dotSizes` is read on 8 further lines of 3 files (`--find 'dotSizes' --cls js`), `order.keys` also in
  `static/js/panels/cell-grouping.js:1026-1042` (shared with a current function), and the zarr 2 library in about 30
  further single lines. Their rows count only the bounded cores.
- **Complexity** (branches, nesting) of the registered ranges was not measured; only lines.
- **Not opened:** the `isAutosave` card branch of `static/js/main.js:3754-3865` ("keep logic for backward
  compatibility"; the server still refuses to overwrite a stored autosave, `data_routes.py:2553`, so the form may exist
  on disk); 19 of the 26 "older server" sites; the `else` branches of `core/dataset_annotate.py` past line 110.
- **Dates** are first commits and first tags of the *reader* (`git log -S<string> -- <file>`, then `git tag
  --contains`), which bound when the old form stopped being written; the last writer was confirmed by `git show
  <tag>:<path>` only for the forms of 5.3 B.
- Whether a test site served development builds to users, and which external tools call the HTTP API, cannot be read
  from the repository.
- Detector controls: `legacy.py --selftest` plants seven Python and three JS positives, one negative (0 hits on
  `opacity = 0.5`), and five bad register rows that the validator must reject (moved anchor, range outside the file,
  missing test, missing file, overlap and unknown verdict). The validator also rejected 5 of my first 57 rows.

### 5.8 Rerun

    python m5-tools/legacy.py --selftest
    python m5-tools/legacy.py --data DATA                 # survey
    python m5-tools/legacy.py --data DATA --check         # survey + register; rc 1 when a row no longer matches
    python m5-tools/legacy.py --data DATA --find REGEX --cls py,js,tpy,tjs,tbrowser,docs

After a slice, a row whose code moved fails on its anchor: update its range or delete the row, and the totals follow.
Both commands ran locally in under a second each; no Slurm job was needed.

## 6. Redundant tests (Python, Node, browser)

Measured on the snapshot DATA/src (commit 5c1c5bc92). `T/` stands for `annzarro/tests/`. Scripts: `m5-tools/tests_py.py` (ast,
tokenize), `m5-tools/tests_js.mjs` (espree), `m5-tools/tests_dup.py` (the join), `m5-tools/tests_collect.py` (pytest collection).
Every number below is from `tests_dup.py --data DATA` (outputs DATA/tests_counts.tsv, tests_dup_pairs.tsv, tests_dup_clusters.tsv,
tests_support.tsv, tests_srcread.tsv, tests_dup.json) unless another command is named. mo = main-owned, c30 = churn30.

### 6.1 Result in five lines

1. The assertions are almost free of duplication. Of 14,240 test functions, 8 pairs have identical bodies, and the hand reading
   of 46 pairs found **7 tests (about 60 lines) that are true duplicates**. Parametrising saves 30 to 170 lines mechanically, up
   to about 400 with one reader contract class. Together under 0.2 % of the 311,105 test lines.
2. The removable mass is **support code**: fixtures, helpers and preambles defined again in file after file. Textually identical
   definitions and statements alone are **3,500 lines** (1.1 %), near-identical ones bring it to **4,700**, with no assertion
   touched. Browser and end-to-end files hold 82 % of it (3,853 of 4,679 lines).
3. No cross-suite pair (Node unit test against browser test, core against server route) is a duplicate under the strict rule:
   each pair asserts on a different path (function value against wiring).
4. Source-text tests (100) pin what no behaviour test pins (a constant held in two languages, an absence, a wiring): one is
   implied by another source-text test, none by a behaviour test.
5. Wall time saved by the true duplicates: under 1 s. Recorded durations do not allow an estimate for shared fixtures.

### 6.2 Counts

Test function: Python `test_*` at module level or in a `Test*` class of a `test_*.py` file, fixtures excluded; Node `test()`,
`it()`, their `.skip/.only/.todo`, and `<t>.test()` subtests. Cases: functions times the literal `parametrize` lists.

| Suite | Files | Test files | Lines | Test functions | Static cases | Lines in tests | Lines in helpers | mo files | c30 (sum) |
|---|---|---|---|---|---|---|---|---|---|
| Python (tpy) | 511 | 434 | 105,467 | 5,538 | 9,351 | 54,710 | 21,253 | 414 | 617 |
| Node (tjs) | 517 | 495 | 83,782 | 5,333 | 5,333 | 56,976 | 8,125 | 481 | 1,322 |
| Browser (tbrowser, Playwright in Python) | 553 | 529 | 121,856 | 3,369 | 4,347 | 57,718 | 25,038 | 531 | 1,771 |
| All | 1,581 | 1,458 | 311,105 | 14,240 | 19,031 | 169,404 | 54,416 | 1,426 | 3,710 |

(The two HTML pages of class tbrowser, 111 lines, are not Python and are left out; line totals agree with files.tsv within 0.02 %.)

| Folder | Files | Lines | Test functions | Static cases | Collected ids | mo files | c30 |
|---|---|---|---|---|---|---|---|
| T/browser | 527 | 115,927 | 3,213 | 4,137 | 4,795 | 506 | 1,743 |
| T/e2e | 26 | 5,929 | 156 | 210 | 210 | 25 | 28 |
| T/js (Node) | 505 | 82,784 | 5,333 | 5,333 | n/a | 470 | 1,296 |
| T/js/helpers, fixtures, T/data/oracle, T/static (Node) | 12 | 998 | 0 | 0 | n/a | 11 | 26 |
| T/server | 229 | 53,729 | 3,052 | 5,116 | 9,478 | 180 | 228 |
| T/core | 99 | 25,653 | 1,286 | 2,600 | 4,526 | 98 | 189 |
| T/utils | 47 | 7,216 | 442 | 592 | 661 | 42 | 59 |
| T/agent, T/agent/bridge | 33 | 5,927 | 386 | 582 | 831 | 0 | 0 |
| T/integration | 18 | 2,874 | 86 | 107 | 43 | 15 | 20 |
| T/headless | 10 | 1,981 | 154 | 197 | 197 | 10 | 15 |
| T/static (Python) | 27 | 2,503 | 116 | 135 | 160 | 23 | 31 |
| T/layers (tooling, no tests) | 17 | 2,951 | 0 | 0 | 0 | 17 | 44 |
| T (top), T/data, T/data/oracle, T/compat, T/js (Python), tests/ | 31 | 2,633 | 16 | 22 | 516 | 29 | 31 |

#### Cross-checks

| Check | Static | Independent count | Difference, explained |
|---|---|---|---|
| Python functions against real collection (`pytest --collect-only -q`, Slurm job 14110025, rc 0, DATA/tests_collect.txt) | 8,907 | 8,881 distinct `file::name` | −59: 12 modules skip themselves at import without a browser (11 in T/integration, T/agent/test_stories_render.py); +33: three files take over tests from another module (T/browser/test_agent_lane.py, T/server/test_access_matrix_real.py, T/server/test_listed_members_read_h5ad.py). 8,907 − 59 + 33 = 8,881 |
| Python cases against collected ids | 13,698 | 21,417 | 268 functions have a parametrise list that is not literal; the largest are T/server/test_policy_generated.py (1,729 ids), T/server/test_store_conformance.py (1,345), T/js/test_js_suites.py (496, one per Node file) |
| Modules that fail to collect | | 0 errors | the missing static/vendor broke no import; the 12 modules above are skips, not errors |
| All names against T/static/test_names.json | 14,240 | 14,255 names, 1,458 files | +23 imported tests the manifest lists by design, +1 fixture named `test_client` (T/server/test_cache_endpoints.py:34) that the manifest lists and pytest does not collect, −9 Node tests below |
| Node tests against a second method (line pattern of the ratchet, `count2`) | 5,333 | 5,324 | 5 files; the pattern misses 8 `t.test()` subtests and 1 call that is not at the start of a line |

One line for the owner of the ratchet: the manifest does not see the 10 tests T/server/test_listed_members_read_h5ad.py takes
over from its zarr twin, nor the 9 Node tests above, so those can leave unnoticed.

### 6.3 Detectors and their controls

| Detector | What it reports | Planted positive | Negative control |
|---|---|---|---|
| a. near-identical bodies | token 5-shingles, Jaccard; simN with literals folded, simL with literals kept; the test's own name is not part of the body; bodies under 30 tokens left out (238 of 14,240) | identical pair found as `identical`; a pair differing only in literals found as `literal-only` | an unrelated body is not reported |
| b1. same target, same assertion (one language) | assertion expression text; the smaller test has at least 2 keys, 75 % of them in the other, and both name a common product symbol, route, selector or JS module | pair with the same three assertions and target found | the same assertions on another target are not reported |
| b2. same asserted literals across suites or folders | asserted strings (4 characters or more) and numbers with document frequency up to 25, at least 2 shared, common subject | found | not reported |
| c. source-text tests | a string naming a js, css, html or py file inside a reading call, through same-file helpers and constants | `SRC = open("static/js/…").read()` used by a test is found | a test that reads a JSON fixture and names a module in an import is not reported |
| support | helpers, fixtures, classes: identical body (name folded), same name with Jaccard 0.8 or more, top-level statements verbatim in 3 or more files | identical helper in two files found | a helper defined once is not reported |

(`tests_py.py --selftest` 14 checks, `tests_js.mjs --selftest` 13, `tests_dup.py --selftest` 9: all pass.)

| Detector | Pairs | Read by hand | Duplicates found |
|---|---|---|---|
| a identical (simL = 1) | 8 | 8 | 5 |
| a literal-only (simN = 1) | 19 | 7 | 0 (parametrise candidates) |
| a near (simN 0.8 to 1) | 74 | 19 | 1 (the fifth test of the duplicated file) |
| a weak (simN 0.6 to 0.8), sensitivity band only | 275 | 0 | not read |
| b1 same file / other file / other folder | 139 / 57 / 5 | 3 that a did not report | 0 beyond those of a |
| b2 across suites / across folders | 55 / 69 | 6 | 0 |
| c source-text tests | 100 tests | 13 tests, 3 of them as pairs | 1 (implied by another source-text test) |

### 6.4 Verdicts on the 46 pairs read (both tests read in full)

#### Duplicates: every assertion of the removed test is made by the kept one on the same path

| Remove | Keep | Lines | Why this way round | mo / c30 |
|---|---|---|---|---|
| T/agent/test_error_text.py:35, :43, :55, :61, :175 (5 tests, 13 collected ids) and the `OURS` table at :165 | T/server/test_info_error_text.py:28, :36, :48, :54, :71 | 43 + 9 | Byte-identical bodies and helpers (`boom`, `store`, `MARKER`); :35 differs by an unused `caplog` argument only. The server file is main-owned; the copies live in a branch-only file whose other tests stay | remove 0 / 0, keep 1 / 1 |
| T/js/cell-gene-model.test.mjs:286 | T/js/cell-gene-model.test.mjs:276 | 9 | The same test twice in one file, same title, same eight assertions | 1 / 15 |
| T/server/test_agent_view_form.py:137 | T/agent/test_handoff_3h.py:47 | 6 | Both read `normalizeView` in deeplink.js; :47 asserts set equality with `VIEW_KEYS` (the same tuple, imported through view_form), :137 only that each key occurs in the text. Implied, not textually equal. one-source lane C replaces both | 0 / 0 both |

Total: 7 tests, 58 test lines, about 67 with the table and blank lines.

#### Parametrise

| Tests | What differs | Lines saved | Note | mo / c30 |
|---|---|---|---|---|
| T/core/test_h5ad_reader.py and T/core/test_zarr_reader.py: 10 methods of the same name (`test_get_X` :424 / :312 and `test_get_obs` :213 / :445 read; the other 8 not opened) | the reader class and the path attribute; simN 0.86 to 0.93 | 150 to 250 of 360 + 285 | one contract class run for both readers; the eight unread pairs need the same reading before any merge | 1 / 1, 1 / 0 |
| T/server/test_unified_server.py:63, :75, :87 | the URL | 5 to 7 | `unittest.TestCase`: needs `subTest` or a rewrite; three names become one | 1 / 0 |
| T/browser/test_large_3d.py:713, :736 | the injected script (`SLOW_PICK`, `BLOCK_ON_PRESS`) | about 12 | the two docstrings carry the reason and must survive as ids or comments | 1 / 10 |
| T/browser/test_agents_page.py:901, :967 | the mock's policy and render record | about 12 | | 0 / 0 |
| T/browser/test_home_resets_to_all_data.py:131, :143 | `equalAspect=True` | about 8 | | 1 / 2 |
| T/server/test_cost_limits.py:124, T/server/test_limits_registry.py:50 | the YAML text and the key looked for | about 9 | across two files | 1 / 8, 1 / 0 |
| T/core/test_cell_sources.py:127, :206 (and half of :150) | the source dictionary | about 6 | | 1 / n.r. |

#### Overlap but different: keep both

| Pair | The difference |
|---|---|
| T/js/filter-intent-vectors.test.mjs:59, T/js/layout-form-vectors.test.mjs:48 (identical text) | each file's own `compute()` and vector file; a shared helper would be support code (5 lines) |
| T/server/test_dataset_details.py:351, T/server/test_dataset_info.py:449 (identical text); :155, :322 | the module's `URL`: two routes |
| T/server/test_cell_groups_route.py:790, :740, :782, :761, :878 against T/server/test_gene_score_route.py:288, :249, :275, :258, :456 (5 pairs) | the same contract on two routes (method, body limit, missing dataset, bad request table, forged request); bodies and reasons differ, and :456 has one assertion more. A shared route-contract helper is support code, not removal |
| T/core/test_gene_score.py:125, T/core/test_matrix_kind.py:136 | `run` against `kind_of` |
| T/core/test_oracle_dotplot_json.py:26, T/core/test_oracle_kde_json.py:27 | two exporters |
| T/server/test_dataset_panel_sets_routes.py:540, T/server/test_refresh_policy.py:144 | two command-line flags |
| T/server/test_agent_guards.py:158, :165 | two host lists whose test names state two different reasons |
| T/js/double-click-focus.test.mjs:42, :52; T/server/test_user_cli.py:121, :132; T/agent/bridge/test_check.py:160, :165; T/server/test_path_confinement.py:65, :70 | different scenario in the differing lines |
| T/js/url-history.test.mjs:40, :52; T/js/view-motion.test.mjs:16, :21; T/js/gene-paste.test.mjs:38, :43; T/js/clipboard.test.mjs:61, :68 | 3 to 6 line tests; a table would save at most 2 lines each and lose the titles |
| T/browser/test_plot_options_additions.py:152 against T/js/options-additions.test.mjs:76 | browser: inputs, visibility, Reset through the page; Node: `readMargins` and `writeMargins` values, clamp |
| T/browser/test_palette_follows_level.py:42 against T/js/palettes.test.mjs:24 | browser: the drawn bars carry the colours in category order; Node: the 13 pinned colours |
| T/browser/test_gene_signature_panel.py:527 against T/js/gene-signature.test.mjs:162 | browser: link round trip, closed panel, plot filter; Node: `serializableConfig` drops derived lists |
| T/browser/test_focused_style.py:233 against T/js/focus-style.test.mjs:133 | browser: three panels follow a theme switch; Node: `focusMarker` values |
| T/core/test_h5ad_write_flag.py:234 against T/server/test_write_flag_routes.py:153 | core: the error object; server: status 409 and the JSON reply |
| T/core/test_subset_carry.py:83 against T/server/test_subset_carry_route.py:68 | different specification and different reply; only the report's shape is shared |

#### Source-text tests (detector c)

100 tests read product source as text: T/js 34, T/static 28 (ratchets by purpose), T/utils 24 (13 of them in
T/utils/test_layers_plan.py and its siblings use made-up paths in a synthetic repository: not real reads), T/server 9, T/agent 2,
T/browser 2, T/core 1.

| Test (read) | What it pins | Verdict |
|---|---|---|
| T/utils/test_large_plot_default.py:28, T/utils/test_part_step_defaults.py:33, T/server/test_name_duplicates.py:135, T/core/test_dataset_panel_sets_read.py:320, T/js/select-filter.test.mjs:172 | a constant held in two languages (Python default against the JS fallback, CSS variable against JS) | keep; no behaviour test pins equality across languages. one-source lane G (and check 6) would generate these values |
| T/js/cell-gene-model.test.mjs:373, T/js/view-diff.test.mjs:134 | an absence (no interface word, no DOM use) | keep |
| T/js/cell-count-states.test.mjs:246 against T/js/draw-density.test.mjs:170 | :246 pins the sentence in the vocabulary and that draw-density.js defines none; :170 pins when the sentence appears | overlap in one literal, keep both |
| T/server/test_admin_help_docs.py:67 against T/js/admin-help.test.mjs:74 | Python: every guide is an anchor of the built docs; Node: the catalogue's shape. Two assertions (at least 9 entries, at least 8 words) are made twice | keep both; the two shared assertions could go from the Python side (2 lines) |
| T/js/theme.test.mjs:133 | runs theme-init.js in a sandbox | behaviour test, keep |
| T/server/test_agent_view_form.py:137 | see Duplicates | remove |

### 6.5 Duplicated support code (no assertion touched)

Helpers are 54,416 lines, a third of what the tests themselves are: 7,457 definitions (Python 2,516, browser 3,359, Node 1,582),
of which 6,730 sit inside test files and 1,047 are fixtures. T/browser/conftest.py offers no server, page or browser fixture, so
each browser file brings its own.

| What (groups in DATA/tests_support.tsv) | Definitions | Lines each | Lines saved | Self-contained | Opened | mo defs / c30 |
|---|---|---|---|---|---|---|
| The Playwright import block (`if ANNZARRO_REQUIRE_BROWSER … importorskip`), verbatim in 372 files | 372 | 4 | 1,112 | yes: one shared module | yes (2 files) | n.r. |
| `_free_port()`, identical (a copy exists as `free_port` in T/browser/loading_helpers.py:25) | 98 | 4 | 286 | yes | yes | 94 / 148 |
| `browser` fixture, identical (4 groups) | 40 | 6 to 8 | 184 | yes: a conftest fixture | yes | 38 / 129 |
| `server` fixture, identical (16 groups; the six-line forms calling the module's `_serve` are 51 definitions, 207 lines) | 69 | 6 to 29 | 450 | no: `_serve`, store and arguments are per file | yes (six-line form) | 68 / 211 |
| `server` fixture, near-identical (7 groups) | 36 | 11 to 29 | 472 | no | no | 35 / 51 |
| `page` fixture, identical (11 groups) and near (9 groups) | 25 and 40 | 7 to 16 | 134 + 249 | partly: viewport and routes differ | yes (1) | 24 / 164, 40 / 286 |
| `served` fixture, identical (4 groups) and near (1) | 15 and 12 | 6 to 12 | 103 + 59 | no | yes (1) | 15 / 188, 12 / 135 |
| `large_server` fixture, identical (5 groups) | 21 | 6 to 10 | 86 | no | no | 21 / 96 |
| `_url` and `_link` builders, identical (3 groups) and near (6) | 8 and 24 | 8 to 13 | 54 + 137 | partly | no | 8 / 109, 24 / 199 |
| `_fresh_limits` autouse fixture (T/server agent files), identical (2 groups) | 15 | 5 to 7 | 58 | yes: a conftest fixture | yes | 0 / 0 |
| Node `mkEl` DOM stub, identical (3 groups) and near (1); T/js/fake-dom.mjs exists and 10 files import it | 11 and 8 | 6 to 13 | 64 + 8 | yes | yes (1) | 11 / 10, 8 / 10 |
| Node `El` class, near (1 group) | 2 | 51 | 49 | yes | no | 2 / 3 |

(A near group can include definitions that also sit in an identical group; its saving counts distinct bodies only.)

Totals (`support_totals` in DATA/tests_dup.json; rows in DATA/tests_support.tsv, 265 groups):

| Kind | Python and browser | Node | Sum |
|---|---|---|---|
| Identical definitions (175 + 21 groups, 631 + 55 definitions) | 2,049 | 173 | 2,222 |
| Verbatim top-level statements in 3 or more files (10 + 6 groups) | 1,177 | 103 | 1,280 |
| Same name, Jaccard 0.8 or more (49 + 4 groups) | 1,101 | 76 | 1,177 |
| All three | 4,327 | 352 | 4,679 |

By name, the spread is wider than the clusters show: 17 Python helper names are each defined in 20 or more files (903
definitions, 9,372 lines): `server` 153 files and 2,356 lines, `_link` 106 and 1,256, `page` 97 and 1,224, `_open` 95 and 696,
`_free_port` 92. Most of these differ per file in store, link or viewport, so a shared factory would be a design change; its
yield was not measured.

Caveat on "identical": the comparison is textual. A fixture identical in text can still resolve a module-level name
(`_serve`, `STORE`) that differs per file; the "self-contained" column says where sharing is a plain move.

### 6.6 Totals

| Kind | Lines, low | Lines, high | Tests removed | Basis |
|---|---|---|---|---|
| True duplicates | 58 | 67 | 7 functions (14 collected Python ids, 1 Node test) | hand-verified, table above |
| Parametrising | 30 | 170 | names merge, none lost | low: literal-only clusters within one file (13 clusters, 29 tests, 29 lines); high: simN 0.9 or more across files (43 clusters, 90 tests, 169 lines) |
| Reader contract class (h5ad and zarr) | 0 | 250 | 10 names merge | 2 of 10 pairs read |
| Shared support code | 3,500 | 4,700 | none | low: identical definitions and verbatim statements; high: with near-identical ones |
| Shared support code, with factories for `server`, `page`, `_link`, `_open` | | about 8,000 | none | not measured: an extrapolation from the by-name spread |

Wall time. Recorded durations: T/layers/l1.json has seconds for 7,141 ids (2,308 s; the L1 selection only) and
T/browser/durations.json for 70 of 527 browser files (1,756 s). The five duplicated tests of T/agent/test_error_text.py with a
record sum to 0.23 s; the other two have none. The saving is under 1 s. Sharing support code changes no run time unless fixture
scope changes, which is a behaviour change and outside this measure.

The ratchet: T/static/test_test_ratchet.py fails when a name listed in T/static/test_names.json is gone, so each removal and each
merge by parametrising (names change) needs `--lower <file>` in the same change, which prints the names taken out for review.

### 6.7 Limits of this measure

- Detector a compares token sequences: two tests that pin the same behaviour with different code are found only by b, and b
  needs a shared assertion text or literal. A duplicate written twice in different words is not found by any detector here.
- b works within one file of helpers: an assertion made inside a shared helper module (T/ui_helpers.py and others) is not
  attributed to the calling test.
- The 275 weak pairs (simN 0.6 to 0.8) and 8 of the 10 reader pairs were not read. Of the 325 pairs of b, 9 were read as
  such (the highest by containment and size, none a duplicate); the others read came through a.
- Support rows not opened are marked in the table; all rows of the two verdict tables were opened in both files.

