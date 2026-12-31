# Review M1-fim1-2: re-review of lane nexus/v0100-filter-intent-m1 at 9ba4f827

Reviewer: a fresh, independent agent (HANDOVER 9a). It changed no code.

Scope:
- First-review fixes: `git diff 5518fb09 9ba4f827` (lane commits b48fd368 to 9ba4f827).
- New code: M2-CONTRACT 3c `_index`, L4 cuts at 100, and the kept filter in the saved-set pop-over.
- The whole lane diff `f6761ba9..9ba4f827` was used to check the test-assertion changes.

Inputs: reviews/M1-fim1.md, DECISIONS-review.md D1, M2-CONTRACT 3c, design-0100-filter-intent, and HANDOVER 7, 9a, 9b.

How the findings were verified:
- Python ran on `$W/venv` under `ulimit -v 8G` and `timeout`.
- Node v26 ran the same way.
- Mutations ran in `git archive` copies under `$TMPDIR/rv2`, never in the checkout.
- One mutation needed the browser. It went in as a throwaway commit object, 6f2568db, parented on 9ba4f827. HEAD and the
  tree were not touched. It is not pushed and not for merge.
- Gate jobs (`slurm/gate.sbatch`):
  - **13976155**, pytest at 9ba4f827: `browser/test_what_will_change.py`, `test_subset_cell_names.py`,
    `test_headless_api.py`, `test_dataset_sets_load.py`, `test_dataset_sets_words.py`, `test_subset_filter_carry.py`,
    `test_subset_filter_menu.py` and `test_subset_text_filter.py`, plus `integration/test_check_render.py` and
    `integration/test_render_check.py`. Result: **83 passed, 0 failed**.
  - **13976156**, node mode at 9ba4f827: lint gives **178 warnings (cap 178)** and rc 0; Node passes **5652 of 5652**.
  - **13976158**, mutation A (H1 below) on `test_what_will_change.py`: **1 failed, 8 passed**.
  - Locally, `test_frontend_ratchets.py` passes 39 of 39. `main.js` is at 5094 lines and `selection-tile.js` at 1295,
    neither past its ceiling.

**Counts: high 1, medium 1, low 5.**

## The question: can a set that omits a setting the live panel changed reset it on open, while the card says Unchanged?

**Yes.** This is H1 below.

---

## High

### H1. View-diff: a setting the incoming panel omits is reset on open, but the card says Unchanged. This reopens the hole D1 was written to close.

- **Where:** `static/js/utils/view-diff.js:196`:
  `Object.keys(after).filter(k => k in b && k in before && …)`. The comment at `:192` says "A key the incoming panel
  is silent about claims nothing".
- **Why that premise is false:** opening a view does not merge into the live panel.
  - `PanelManager.restoreLayout` removes a panel whose id the saved view names (`panel-manager.js:1006-1012`: "A saved
    config describes this panel exactly … Replace it").
  - It then builds the panel again from the descriptor's defaults plus the saved config (`cell-plot.js:54-64`,
    `settingsOf(descriptor)` followed by `Object.assign`).
  - So an omitted key opens at its schema default.
- **Node reproduction** (`$TMPDIR/rv2/d1.test.mjs`):
  - Setup: the live `cell-plot-1` has one of `hideNaN: true`, `hideOutliers: true`, `sortByColor: false`,
    `enableZoom: false`, `showHoverInfo: false`, `centeringActive: true`, `removeNonTableEntries: true` or
    `color.log: true`.
  - The incoming panel has the same x, y and color and omits that key.
  - Result for all 8 keys: **`unchanged`, `same === true`**, so the card says "Nothing on screen changes."
  - Writing the same key at its default instead gives `Changed / Other settings: <key>`. The card therefore tells "reset
    by omission" apart from "reset by writing", and only the second shows.
- **Design:**
  - DECISIONS-review D1 says to compare the two saved forms. Its stated motive is the case where "an agent can change
    anything no summary shows and the card says Unchanged".
  - DECISIONS.md records D1 as "(no false Unchanged)".
  - The lane's rule is a different rule, and no decision records it.
  - Proposals in M3 reuse this card, and an agent's sparse set is the normal case there, so this is the defence that
    matters.
- **The H1 false alarm did not need this rule.**
  - Mutation A drops only `k in b && k in before`, so every key of the incoming default-filled saved form is compared.
  - All 39 Node view-diff and summary tests still pass.
  - In the browser (job 13976158), the Cell Plot of `test_a_view_opened_from_its_own_capture_changes_nothing` is
    Unchanged.
  - The one remaining false alarm is `cell-table-T1 / Other settings: searchBuilderConfig`: the live table holds an
    empty filter spelled differently from the schema default `{criteria: []}`.
- **Fix:**
  1. Compare every key of `after` (the saved form already fills defaults), with keys that have no schema default
     skipped when the incoming panel omits them. Those are the panel's own fills: x, y and `colorRangeUnits`.
  2. Normalise `searchBuilderConfig`, so that an empty filter in any spelling is the default. Find any further cases
     with the browser test, one at a time.
  3. In `covers`, read a declared data-reference extra field (`log`, `locked`) that the incoming panel omits as
     false/absent, not as "claims nothing".
  4. Add a Node test: live `hideNaN: true` against a sparse panel gives `Other settings: hideNaN`, plus the same for
     `color.log`.
  5. Add a browser test: open a link with `hideNaN: true`, then paste one without it. The card must say Changed.
  6. Keep `test_a_view_opened_from_its_own_capture_changes_nothing` as it is.

## Medium

### M1. First review's M3 is not fixed: DECISIONS.md has no line for any of the lane's deliberate changes, and the list has grown

- **Evidence:** `git log 5518fb09..9ba4f827 -- design/agents/DECISIONS.md` is empty. A grep of DECISIONS, STATUS and
  QUESTIONS for `equalAspect`, `one_set`, `blind_to_layers`, `claims nothing` and `fim1` finds nothing.
- **Still missing from the first review:**
  - the `equalAspect` fixture in `view-diff.test.mjs`;
  - `one_set` dropping closed configurations;
  - the `blind_to_layers` monkeypatch.
- **New since the first review:**
  - the `panel-summary.test.mjs` fixture change (`equalAspect: true` → `false`; see L4);
  - the "silent key claims nothing" rule, which departs from D1 (H1);
  - the subset finding path moving to `/where/<i>`.
- The test comments say "Deliberate change", but HANDOVER 7 asks for the DECISIONS line.
- **Fix:** one line each. If the integrator owns DECISIONS.md, the lane hands the lines over in its report.

## Low

### L1. The welcome tile's "In this dataset" list has no kept-filter row

- **Where:** `selection-tile.js:68-69` calls `showDatasetSets(…, { compact, sessionManager, notify })` without
  `keptWhere`, so `hooksOf` (`dataset-sets-section.js:47,60`) passes `undefined`.
- **Coverage:** the Load dialog's copy (`main.js:3693`) and the saved-sets strip (`main.js:4218`) do have the row.
  `test_a_saved_sets_panel_list_says_what_its_filter_replaces_of_the_kept_one` uses `home/panel-sets`, the
  `main.js:4218` path, so it does not cover this list.
- **Scenario:** with a dataset open, a user opens the pop-over of a dataset-stored set that has a filter. The user's
  kept conditions for other datasets are dropped without the row.
- **Fix:** pass `keptWhere` there. One way is a `window.App` accessor, or a `keptWhere` option that the tile receives
  from `main.js`.

### L2. "Cell names: n listed" is said of any operator on `_index`

- **Where:** `subset-conditions.js:372-373`.
- **Problem:** `_index not_in [a, b, c]` reads "Cell names: 3 listed", the same as `in`. A `contains` or `==` condition
  reads "1 listed".
- **Design:** M2-CONTRACT 3c gives the wording for the applied, listed case. Excluding names is the opposite selection.
- **Fix:** keep the words for `in`, and use `describeCondition(cond)` for any other operator (or "Cell names: n
  excluded" for `not_in`).

### L3. `FOLLOWS_AUTO` in saved-form.js is not pinned by any test

- **Where:** `panels/schema/saved-form.js:14,25`.
- **Mutation C:** deleting the `FOLLOWS_AUTO` line leaves view-diff and panel-summary at 39 of 39. Under the current
  `k in b` filter, a sparse link never reaches `pointSize`.
- **Why it matters:** with the H1 fix it becomes load-bearing.
- **Fix:** add a Node case where both sides write `autoPointSize: true` with different `pointSize`. It must read
  Unchanged, and read Changed when both sides have `autoPointSize: false`.

### L4. The plot summary now says "Equal aspect: on" for nearly every Cell Plot a user makes

- **Where:** `summaries/plot.js:34`. The fallback became `false`, but `panel-ui-make.js:423-427` sets
  `equalAspect = true` on every chooser-made embedding plot.
- **Diff behaviour is correct:** a live auto-filled plot against an explicit-axes link really does turn Equal aspect
  off.
- **The cost:** every panel list and set card now shows an "Equal aspect: on" row for the default look. "Settings that
  differ from the defaults" stops meaning that.
- **Fix:** a design call, recorded in DECISIONS (M1). For example, hide the row when x and y are one embedding's
  first two columns, or accept the noise.

### L5. M2-CONTRACT 3c's check test asks that `effective` holds the `_index` condition; only the absence of the finding is asserted

- **Where:** `test_check.py`, `test_a_condition_on_the_index_is_a_column_the_server_applies`. The behaviour is right
  (`has` is true, so `page_would_not_apply` is false).
- **Fix:** on a fixture above the subset threshold, assert that `_index` in `where` with `n: 50` gives no
  `default_subset` note.

---

## First-review findings against this tip

| M1-fim1 | Verdict | Evidence |
|---|---|---|
| H1 same view reads Changed | **fixed** for the false alarm, but the fix created H1 above | job 13976155: both formerly failing tests pass, and so do the new `…_own_capture_changes_nothing` and the Node test "view on screen against the link to itself". Mutation B (strict `same` for `covers`) kills 1 test; mutation D/E (old layout compare) kills 1 or 2 |
| H2 canonical compare | **fixed** | `same_subset` uses `parse_spec(...).canonical()`; JS `sameSubset` is held to it by `subset_match_vectors.json` (13 vectors), and `test_the_pages_canonical_form_is_the_servers` checks JS canonical == server canonical. Mutation (raw compare) kills 7 tests. Malformed specs (`where: "x"`, `n: NaN`, `10**400`, a group `any: "q"`) give False without raising |
| M1 `_index` | **fixed**, with 3c both sides | `has` in check.py and `CELL_NAMES` in `dormant_of` / `dormantOf`; shared vector added; dialog row; `test_subset_cell_names.py` passes (13976155). Mutations kill 2 tests each (check `has`, dormant) |
| M2 kept row on cards | **fixed** for Open link…, Load and the saved-sets strip; see L1 for the welcome tile | `kept-filter.js`; `changesFor` redraws when `dormant` resolves, and a detached block is skipped; 2 browser tests pass |
| M3 DECISIONS log | **not fixed** | medium M1 above |
| L1 positions as text | **fixed** | ASCII `fullmatch`; a long digit string is past every dimension; `²` and `٣` are names. Mutation (`isdigit`) kills 1 |
| L2 "(a different filter)" | **fixed** | "(different cells)" |
| L3 the 1.0 vector | **fixed** | the float re-read of every vector (`test_a_whole_number_read_as_a_float…`) |
| L4 cut lengths | **fixed** | `clean()` at `MAX_CHARS` 100 everywhere; `render.subset` goes through `_cleaned`, and the comparison still reads the raw record. Mutation (uncleaned subset) kills 1 |
| L5 path | **fixed** | `/view/subset/where/<i>` |
| L6 churn | **fixed** | trailing line removed |

## Each test assertion changed or removed (lane diff f6761ba9..9ba4f827)

Earlier changes were judged in M1-fim1 and are unchanged here. The changes since then:

| Test | Change | Verdict |
|---|---|---|
| `test_check.py` `test_subset_findings_never_error…` | path `/where/0/col` → `/where/0` | **deliberate** (review L5; design "path at the condition") |
| `test_check.py` `test_render_records_are_cleaned…` | `<= 200` → `<= 100`, plus notices text and `render.subset` | **tightened** |
| `panel-summary.test.mjs` "a default configuration changes nothing" | fixture `equalAspect: true` → `false` | **deliberate** (schema "Absent: off"), with a new test pinning both sides; not in DECISIONS (M1); see L4 |
| `view-diff.test.mjs` seed case | "(a different filter)" → "(different cells)" | **deliberate** (review L2) |
| all others | additions only (new NEGATIVE rows, `_index` rows, match vectors, browser tests) | — |

Nothing was deleted, skipped or marked xfail.

## Design fit, security, ratchets

- **Names:** `sameSubset` / `same_subset`, `CELL_NAMES` and `changesOnScreen` are internal. No new finding code or
  record field is invented, and the "Cell names: n listed" wording is the contract's.
- **Shared vectors:** `filter_intent_vectors.json` and `subset_match_vectors.json` are written by Node and read by
  Python. `test_check.py` and `test_filter_intent.py` pass 180 of 180 locally.
- **Security:**
  - The new code adds no dataset text to finding messages.
  - The kept row prints a count only.
  - The `_index` row prints a count, escaped.
  - `render.subset` is cleaned. Its dict keys are not cleaned (they are spec keys from the document), but they reach
    JSON output only, so the risk is nil.
- **Ratchets:** lint 178 of 178; ratchets 39 of 39.
- **Render path:** `test_check_render.py`, `test_render_check.py` and `test_headless_api.py` pass (13976155).

## Not checked

- 10 of 10 repeats of the new browser tests (HANDOVER 7) were not run.
- That M2 `PUT view` "dormant never counts `_index`" holds. It belongs to the M2 lanes.
