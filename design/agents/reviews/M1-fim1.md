# Review M1-fim1: lane nexus/v0100-filter-intent-m1 (filter intent M1, review r1 fixes, D1/D2a/D8)

Reviewer: a fresh, independent agent (HANDOVER 9a). It changed no code.
Scope: `git diff 2641c1a8 5518fb09`, 12 commits, 35 files. Inputs: design-0100-filter-intent.md sections 2 to 5 and 7.1,
reviews/M1-r1.md (H1, M1-M4, M6, M7, L1-L4), DECISIONS-review.md D1, D2(a), D8 (r2 M1, M3, L7), and HANDOVER 5, 7, 9a, 9b.

How the findings were verified:
- Python ran on the repo venv under `ulimit -v 8G` and `timeout`, against `annzarro/tests/data/fixture_small.zarr`.
- Node ran the same way.
- Mutations ran in a `git archive` copy of the tip at `$TMPDIR/rv/tree`, never in the checkout.
- Browser runs went through `slurm/gate.sbatch`:
  - job 13974171: pytest at 5518fb09 on `browser/test_what_will_change.py`, `integration/test_check_render.py`,
    `integration/test_render_check.py` and `browser/test_headless_api.py`. Result: **2 failed, 46 passed**.
  - job 13974172: node mode at 5518fb09. Lint gave 178 warnings (cap 178, rc 0) and the Node suites passed 5647 of 5647.
  - job 13974213: baseline at 2641c1a8 for `test_what_will_change.py`. Result: 6 passed (see H1).

**Counts: high 2, medium 3, low 6.**

---

## High

### H1. D1's saved-form compare reports the same view as Changed. Two existing browser tests fail at the tip.

- **Where:**
  - `static/js/utils/view-diff.js:156-166`: the saved-form compare.
  - `:120-121`: the layout row.
  - `static/js/panels/schema/saved-form.js:35-43`.
- **Browser result (job 13974171, at 5518fb09):**
  - `test_what_will_change.py::test_the_same_view_says_nothing_on_screen_changes` fails. Pasting the link of the view
    already on screen gives the card `What will change / Layout: arrangement changed / Changed cell-plot-P1 / Other
    settings: color, colorRangeUnits, pointSize, x, y`. The test expects "Nothing on screen changes."
  - `test_a_link_to_another_dataset_states_it_first_and_closes_what_is_open` fails. The view rows gain a "Layout:
    arrangement changed" line, so the "Focused gene" text no longer ends where the test expects.
  - Baseline: job 13974213 ran the same file at 2641c1a8 and got **6 passed**. Both failures are **regressions from
    this lane**.
- **Cause:**
  - `before` is `SessionManager.captureView()`, the live page's state. A live panel writes runtime values under
    declared, non-transient keys:
    - `point-style.js:173-178` sets `settings.pointSize` and `pointOpacity` to the automatic value for the window while
      `autoPointSize` is on.
    - The panel fills `x`, `y` and `color` in its own normal form, and it adds `colorRangeUnits`.
  - The incoming link is sparse. Every such key differs, even though nothing on screen would change.
  - `recipe-view.js:10-27` already strips the automatic `pointSize` and `pointOpacity` for this exact reason.
  - The layout row compares the live `savedLayout` (with `controlsVisible`, panes and sizes) against the link's.
- **Node reproduction** (`$TMPDIR/rv/vd_auto.test.mjs`):
  - live `{autoPointSize: true, pointSize: 3.2, pointOpacity: 0.41}` against the same panel with `pointSize: 6.1`
    gives `changed` and `Other settings: pointOpacity, pointSize`;
  - against a sparse panel it gives the same result.
- **Why the lane's tests miss it:** the Node fixtures are hand-written configurations, never a captured live one.
- **Scenario:** every Open link…, Load and dataset-set card for a Cell Plot says Changed. That is exactly the false alarm
  DECISIONS-review D1 says the schema now prevents, and it is the trust surface M3's preview reuses.
- **Fix:**
  - Compare saved forms of a **normalised** configuration on both sides, the way the page would open each.
  - At minimum, drop `pointSize` while `autoPointSize !== false`, and `pointOpacity` while `autoPointOpacity !== false`,
    as `recipeView` does.
  - Find the rest from the browser failure: `x`, `y`, `color` and `colorRangeUnits` differ in form, not in meaning.
  - Compare layouts without the per-window fields.
  - Add a browser test that opens a set, captures the view and diffs it against the set. Every panel must be Unchanged,
    with no layout row. The two failing tests are not to be loosened (HANDOVER 7).

### H2. `subset_not_applied` fires on subsets the page applied exactly. The server's canonical form is compared with the raw document.

- **Where:** `annzarro/agent/render.py:403-411`, with `applied` taken from `DataManager.getSubset().subset`. That value
  is the server's `SubsetSpec.canonical()`.
- **Cause:** `canonical()` changes a spec without changing what it selects:
  - it sorts and de-duplicates `in` / `not_in` values;
  - it turns numbers into text on a text column;
  - it drops an empty `where`.
  
  The lane's comparison is key by key on raw JSON.
- **Reproduced** (`$TMPDIR/rv/probe_canon.py`, `parse_spec(req).canonical()` against `subset_not_applied`). Each of these
  is flagged True:
  - `{"n":50,"where":[{"col":"cell_type","op":"in","values":["Kupffer","Hepatocyte"]}]}`: canonical values are
    `["Hepatocyte","Kupffer"]`;
  - `values: [1, 2]` on `leiden`: canonical values are `["1","2"]`;
  - `{"n":50,"where":[]}`: canonical has no `where`.
- **Scenario:** an agent filters to two cell types in non-alphabetical order. `check --render` warns "The drawing shows
  other cells than this set's subset asked for" and "Do not describe the image as filtered", but the image is filtered.
  `--strict` then exits 1. This is the most common shape of a filter.
- **Why the tests miss it:** the browser test uses `{"n": 50}` only. The unit test's "applied" fixtures are hand-made and
  never come from `canonical()`.
- **Fix:** compare `annzarro.core.subset.parse_spec(requested).canonical()` with `applied`, on the keys the set wrote. A
  spec that does not parse is "not applied". Add the three cases above, with `applied` produced by `canonical()`.

## Medium

### M1. `_index` in a subset is now "not in this dataset", but the server applies it

- **Where:** `annzarro/agent/check.py:133` (`has`). The old code exempted `col != "_index"`, and the lane removed that.
- **Reproduced:**
  - `where: [{col: "_index", op: "in", values: [...]}]` now gives **W `subset_not_in_dataset`**, which says "none of the
    subset applies and the default is shown". `effective` is then computed as the default.
  - The server lists `_index` in `obs_columns` (`nested_columns.columns_of`), and `get_subset` applies the filter
    (`$TMPDIR/rv/probe_index.py`: no `key_not_found`).
- **The design's "to verify":**
  - The dialog drops `_index` from its column list (`subset-dialog.js:344`), so for dormancy JS treats it as absent.
  - The F3 question ("does the page apply it") is answered by the server, and the server says yes.
  - The lane merged the two questions without recording either answer.
- **Fix:** answer `has("_index")` as present for `subset_not_in_dataset` and for `effective`, which keeps the old
  behaviour. Whether `_index` is dormant for the intent is a question for the design agent; park it, as the design's
  "to verify" asks. Add a negative-corpus row for it.

### M2. The "Kept for other datasets" row exists only in the module: no card passes `before.dormant`

- **Where:** `static/js/ui/change-card.js:114-117` and `main.js:757-758` (`_changesFor`). Neither passes `dormant` or
  `origin`. A grep of `static/js` for `dormant` outside `subset-*` and `view-diff.js` finds nothing.
- **Design:** section 6 Q-FI-1 says "Meanwhile: unchanged, and **the card says** 'replaced by this view's filter'". That
  is the user's only warning that opening a link drops the parts of their filter kept for other datasets (F3).
- **Scenario:** a user keeps `batch in {x}` for another dataset and opens a link with a filter. The card says nothing,
  and the kept condition is gone.
- **Fix:** in `_changesFor`, pass `before.dormant = await findDormant(intent.where, columns)` and `after.origin = 'view'`.
  If the integrator rules that this belongs to the page lane, record that in DECISIONS.md.

### M3. A DECISIONS-required log is missing for this lane's deliberate test and fixture changes

HANDOVER 7 says: where a test encodes behaviour the design deliberately changes, update the assertion and say so in
DECISIONS.md. Only the subset `field_missing` change is logged, and the integrator logged it before the lane. These are
not logged:
- the `equalAspect` fixture change in `view-diff.test.mjs`;
- `one_set` now drops closed configurations;
- `blind_to_layers` monkeypatches `slot_complete`;
- the `_index` exemption was removed (M1 above);
- the lane found a `summaries/plot.js` `equalAspect` default bug and "reported" it, with no record of where.

Ranked medium because H1 shows that one of these choices was not checked against the live page. Fix: one DECISIONS
line each.

## Low

### L1. `column_name_not_checked` says "only a position is checked", but positions written as text are never checked

`check.py:564-571`. The lane decided, correctly, that a digit string is a position: the page does so in
`view-descriptor.js:42` and `data-manager.js:1697`, and the page itself writes `"0"`. Only a JSON number is
bounds-checked, though. `x: {type: obsm, key: X_umap, column: "5"}` on a 2-D embedding gives `[]` and rc 0 (reproduced
through the CLI). The gap predates the lane, but the new note's text now claims the opposite. Separately, Python's
`str.isdigit()` accepts `"²"` and Arabic-Indic digits, which JS `/^\d+$/` does not.

Fix: treat `re.fullmatch(r"[0-9]+", column)` as `int(column)` in the `dimension_missing` check.

### L2. L7's "(a different filter)" is said of a different seed

`view-diff.js:121-124`. `{n: 1000, seed: 0}` against `{n: 1000, seed: 1}` gives "1,000 cells (a different filter)"
(reproduced). It is a different sample, not a different filter.

Fix: say "different cells", or name the seed.

### L3. The shared vector "1.0" does not test 1.0

`filter-intent-vectors.test.mjs` writes `[1.0, 3.0]` through `JSON.stringify`, so the file holds `[1, 3]` and Python
reads integers. A float from a set file is pinned only by the unit test `test_js_string`, not by the vectors.

Fix: a vector with a value that stays fractional, which the 1.5 case already covers, plus a note. Or have the Python
test add a float-input case derived from the 1.0 vector.

### L4. The render record cut lengths are not the design's

`render.py:470` cuts at 200 characters, and at 500 for `message`, `text` and `headline`. Design 1b says to cut document
and dataset text at 100. `render.subset` (`requested`, `applied`) is not cut or cleaned at all. It is the set's own
text, JSON-escaped, so the risk is low, but M2 will reuse the record.

Fix: label the cut lengths as chosen in DECISIONS, and pass `render.subset` through `_cleaned`.

### L5. The `subset_not_in_dataset` path points at `.../col`, not at the condition

`check.py:154`. The design says "`path` at the condition". This is minor, but it is a published finding shape, and the
test pins `/where/0/col`.

### L6. Churn

`panels/summaries/index.js` gains a stray trailing blank line, left over from the 829c0821 and 5518fb09 back-and-forth.

---

## Each test assertion this lane changed or removed

| Test | Change | Verdict |
|---|---|---|
| `test_check.py` NEGATIVE "subset column missing" | `error field_missing` → `warning subset_not_in_dataset` | **deliberate** (design section 3; DECISIONS 2026-12-12) |
| `test_check.py` NEGATIVE "reference loop" | the fixture went from two Cell Plots (code `None`) to two groupings (exact `reference_loop`) | **tightened** (r1 M7); the old fixture's `reference_wrong_type` is still asserted by the new Gene Plot test |
| `test_check.py` `test_negative_corpus_size` | `>= 25` → `>= 30` | tightened |
| `test_schema.py` `tableFilter` | `panelType: "cell-table"` → `panelTypes: ["cell-table"]` | **deliberate** (r1 M3, one encoding) |
| `panel-schema-values.mjs` | reads `panelTypes[0]` | follows M3; neutral |
| `test_render_check.py:154` (r1 L4) | `in … or any(label)` → exactly one record with value `cell_type` | **tightened** |
| `test_check_render.py` `one_set` | closed configurations are no longer included | deliberate: tier 2 now checks closed Cell-Gene configurations. No assertion relied on them. Not in DECISIONS (M3) |
| `test_check_render.py` `failed_run`, CLI test | `blind_to_layers` monkeypatch so the bad layer reaches the browser | **acceptable**: the purpose (an error tile and its record) is kept, and a new test asserts that the unblinded check stops at tier 2. Not in DECISIONS (M3) |
| `view-diff.test.mjs` "sparse incoming panel" | `equalAspect: true` removed from the live fixture so `same === true` still holds | **deliberate and correct in isolation**: `panel-ui-make.js:424` sets `equalAspect` only when the panel fills x and y itself, so an explicit-axis link really is off. A stronger assertion was added. H1 shows the premise ("the summaries' false alarms came only from undeclared keys") does not hold for live configurations. Not in DECISIONS (M3) |

No assertion was deleted outright, and nothing was skipped or marked xfail.

## Each r1 finding against this tip

| r1 | Reproduced at the tip | New test fails with the fix removed (mutation) |
|---|---|---|
| H1 grouping source | CLI: grouping↔grouping gives `reference_loop`; a missing column gives `field_missing`; slot `bogus` gives `bad_source_type` | yes: 5 tests fail without the `elif "type" in value` branch |
| M1 non-finite column | CLI on `1e999` gives `wrong_type`, rc 1, with JSON | yes: 2 fail |
| M2 depth | CLI at depth 300 gives `document_too_deep`, rc 1, with JSON | yes: depth 300 fails. Depth 5000 passes either way, because it is caught as `not_json` |
| M3 / L1 one encoding | `gene-plot.tableFilter = gene-signature` gives no finding (CLI) | Node and Python tests pin it |
| M4 cell-gene names | per the test corpus | yes: 3 fail |
| M6 ids and records | `bad_panel_id` comes before the render; records are cleaned | yes (the id test). See L4 for the cut lengths |
| M7 loop test | exact code | yes: it fails with `reference_loop` suppressed |
| L2 stems | unit test | — |
| L3 five normalisers | Node test (5 types) | by reading |
| L4 exact input | browser test passes (job 13974171) | — |

Design and decision items:
- D2(a): `_tail` copies the description, and the round-trip test covers `link` and `open`.
- D8: the note is present (but see L1).
- r2 L7: done (but see L2).
- r2 M3 / D1: done, but regresses (H1).

The subset `effective` change: its test fails when `page_would_not_apply` is removed.

## Design fit, security, ratchets

- `filter_intent.dormant_of` is a faithful line-for-line port of `dormantOf`. The shared vectors (21 cases, Node green)
  cover every case in design section 4, apart from L3.
- No invented names: the finding codes, `render.subset` and `annzarroHeadless.subset` are the design's. `name_missing`
  for a Cell-Gene section gene reuses an existing code.
- Security:
  - finding messages carry no dataset text: columns and values appear only in `value`, cleaned (verified with control
    characters in a column name and in `values`);
  - the "Other settings" key names come from the descriptor, never from the document;
  - R1 holds: `subset_record` takes only the document and the applied spec (test `..._holds_the_sets_own_words_only`).
- Ratchets: ESLint gives 178 warnings at cap 178 (job 13974172). `test_frontend_ratchets.py` passes 39 of 39, and no
  ceiling or legacy file changed. `selection-tile.js` stays at 1295 lines, `main.js` at 5094 lines (untouched).
- Render path: `test_check_render.py`, `test_render_check.py` (including the new small-window image test) and
  `test_headless_api.py` all pass in job 13974171. Only the two view-diff card tests fail (H1).

## Not checked

- The page wiring of `headless-subset.js` for a refused subset on a dataset **above** the subset threshold. The
  browser test uses the small fixture, where the default is every cell.
- `levelsOf` (JS, up to `VALUE_LIST_MAX`) against `_levels_of` (Python, the describe labels). Python knows the levels of
  fewer columns, so it can only miss a note, never give a false one.
