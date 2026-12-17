# Review M1-fim1-3: second re-review of lane nexus/v0100-filter-intent-m1 at b2ec4be6

Reviewer: a fresh, independent agent (HANDOVER 9a). It changed no code.

Scope: the fix commit `9ba4f827..b2ec4be6` (re-review M1-fim1-2 H1, L1, L2, L3, L5), read as new code, plus the
lane's test-assertion changes over `f6761ba9..b2ec4be6`. M1-fim1's findings were verified at 9ba4f827 by M1-fim1-2;
the files they rest on are untouched by b2ec4be6 except where noted below.

How the findings were verified:
- Node v26 ran on `git archive` copies under `$TMPDIR/rv3.aRK2h9` (b2ec4be6) and `$TMPDIR/rv3prev.u7bIZJ`
  (9ba4f827), under `ulimit -v 8G` and `timeout 300`. The checkout was not touched.
- Gate **13976178**, pytest at b2ec4be6: `browser/test_what_will_change.py`, `test_subset_cell_names.py`,
  `test_headless_api.py`, `test_dataset_sets_load.py`, `test_dataset_sets_words.py`, `test_subset_filter_carry.py`,
  `test_subset_filter_menu.py`, `test_subset_text_filter.py`, `test_set_preview_details.py`, `test_open_link.py`,
  `integration/test_check_render.py`, `integration/test_render_check.py`, `tests/agent`,
  `static/test_frontend_ratchets.py`. Result: **584 passed, 6 skipped, 0 failed**.
- Gate **13976179**, node mode at b2ec4be6: lint **178 warnings (cap 178)**, rc 0; Node **5656 of 5656**.

**Counts: high 1, medium 0, low 3.**

---

## High

### H1. `summarised: true` on `searchBuilderConfig` hides every table-filter change that keeps the condition count: the card says Unchanged. A regression of this commit.

- **Where:** `static/js/panels/schema/table-common.js:18` (and `panel-schema.json:2703,2862`) marks the filter
  `summarised`; `static/js/panels/schema/saved-form.js:24` drops such keys from the saved form, so
  `view-diff.js:201` never compares it.
- **Why the premise is false:** the table summary does not say the filter. `summaries/table.js:7-16` reduces it to
  a count ("Filters: 1 condition"). Two filters with the same number of conditions give identical summary rows,
  and the saved form no longer sees them. This is the exact case D1 was written for ("a setting the summaries
  reduce to a count"; `utils/saved-form.js:4-5` says so itself). The new Node test's name, "(the summary says
  filters)", states the false premise.
- **Reproduction** (Node, same scenario run at both shas):

  | live `cell-table-1` | incoming | 9ba4f827 | b2ec4be6 |
  |---|---|---|---|
  | `leiden = "3"` | `leiden = "5"` | Changed, `Other settings: searchBuilderConfig` | **Unchanged, `same: true`** |
  | `leiden = "3"`, logic OR | same, logic AND | Changed | **Unchanged, `same: true`** |
  | `leiden = "3"` | no filter | Changed, `Filters` | Changed, `Filters` |

  So "Nothing on screen changes" is said of a link that changes which rows a table shows. In M3 an agent
  proposal that rewrites a table filter's value reads Unchanged.
- **The attribute was not needed.** Mutation (drop `spec.summarised` from `saved-form.js:24`) fails exactly one
  Node test: the `searchBuilderConfig: {}` spelling test. The problem was only that an empty filter has several
  spellings, which M1-fim1-2 H1 fix step 2 asked to normalise.
- **Fix:**
  1. Remove `summarised` from `searchBuilderConfig` (and the attribute, unless the design agent wants it for a key
     a summary really states in full).
  2. Normalise the filter before the compare: `null`, `{}`, `{logic: X}` and `{criteria: []}` in any spelling read as
     the default `{criteria: []}`. A non-empty filter is compared by `covers` as before.
  3. Node tests: the two Unchanged rows above must read `Other settings: searchBuilderConfig`; keep the `{}` test.
  4. Rerun `test_a_view_opened_from_its_own_capture_changes_nothing` to confirm the browser's live empty filter is
     one of the normalised spellings.

## Low

### L1. `REFERENCE_FLAGS` is a hand list of two; other declared settings of a data reference omitted by the incoming panel still "claim nothing"

- **Where:** `view-diff.js:56`, `['log', 'locked']`. `DATA_REF_KEYS` (`panels/schema/vocabulary.js:65-78`) also
  declares `logFloor` (a setting: "the value zeros are drawn at") and `layer` / `stat` (which provider data is read).
- **Reproduction** (Node, b2ec4be6; also Unchanged at 9ba4f827):
  - live color `{obsp, connectivities, c1, log: true, logFloor: 0.01}` against the same without `logFloor`: **Unchanged**.
  - live color `{type: "gene-score", key: "S", layer: "magic"}` against the same without `layer`: **Unchanged**.
- **Fix:** derive the list from `DATA_REF_KEYS` minus `type`, `key`, `column` and the `transient` ones (or ask the
  design agent which provider keys a page defaults on open), and add a Node case for `logFloor`.

### L2. The welcome tile's kept-filter row (M1-fim1-2 L1) is fixed in code but has no test

- **Where:** `main.js:291` registers `() => _keptIntent().where` with `setDatasetSetApplier`;
  `dataset-sets-section.js:62` falls back to it, so `selection-tile.js:68` now gets the row. Read and correct.
- **Gap:** no browser test opens the welcome tile's "In this dataset" pop-over, so removing the second argument at
  `main.js:291` fails nothing that the gate runs (the Load dialog no longer passes `keptWhere` either, so the one
  existing kept-row test via `home/panel-sets` exercises the same fallback; it does not reach the tile).
- **Fix:** one browser case through the tile, or a follow-up issue (a test-only gap; HANDOVER "decide, then tell").

### L3. `summarised` is undocumented where the descriptor attributes are listed

- **Where:** `panels/schema/vocabulary.js:17` lists `transient` and the other attributes; `summarised` is not there,
  and `panel-schema.json` now carries it to agents with no meaning attached. Correctness and safety: Python
  (`agent/schema.py`) ignores unknown attributes and `savedFormOf` is used only by `view-diff.js`, so nothing that is
  written or saved changes. Moot if H1's fix removes the attribute; otherwise document it. Whether it is the right
  design is the design agent's call.

---

## M1-fim1-2 findings against this tip

| M1-fim1-2 | Verdict | Evidence |
|---|---|---|
| H1 omitted setting reads Unchanged | **fixed** for the plot keys and `color.log`, but the fix created H1 above | the predecessor's 8-key reproduction now gives `Other settings: <key>`; browser `test_a_setting_the_incoming_view_omits_is_reset_and_the_card_says_so` and the own-capture test pass (13976178). Mutation (old `k in b && k in before` filter): 1 Node test fails. Mutation (no `REFERENCE_FLAGS` line): 1 fails |
| M1 DECISIONS lines | **handed over** | the lane's report (`annz-v0100-fim1_2026-12-11_224038…`, "Deliberate test changes (for DECISIONS.md)" and line 77) gives the lines; DECISIONS.md is unchanged, so the integrator still has to land them, now including the omitted-key rule and `summarised` |
| L1 welcome tile | **fixed**, untested (L2 above) | `main.js:291`, `dataset-sets-section.js:62` |
| L2 "n listed" for any op | **fixed** | `subset-conditions.js:229`: `in` with a list only; `not_in` goes through `describeCondition` (capped at 3 values, escaped). Browser `test_excluding_cell_names_is_said_in_words_not_as_listed` passes |
| L3 `FOLLOWS_AUTO` unpinned | **fixed** | mutation (delete the `FOLLOWS_AUTO` line): 2 Node tests fail |
| L4 "Equal aspect: on" noise | **open, deferred** to the design agent (lane report line 78) | unchanged code |
| L5 `_index` counted as applied | **fixed** | `test_a_condition_on_the_cell_names_is_counted_as_applied` (2,000,000 cells, `n` 1,500,000: no `default_subset`, large-plot warnings) passes |

M1-fim1 (first review): H1, H2, M1, M2, L1-L6 were verified fixed at 9ba4f827 by M1-fim1-2; b2ec4be6 touches none
of their code except `view-diff.js` (H1, re-verified above: the own-capture test passes) and `dataset-sets-section.js`
(M2, the kept row: `test_the_card_says_when_a_links_filter_replaces…` and the saved-sets test pass in 13976178).
M3 is the handed-over DECISIONS item.

## Each test assertion changed or removed (f6761ba9..b2ec4be6)

b2ec4be6 changes or removes **no** existing assertion: its test diff is additions only (4 Node tests, 2 browser
tests, 1 check test, and a defaulted `where` parameter on `_link` in `test_subset_cell_names.py` that keeps the old
call identical). The earlier changes stand as judged in M1-fim1 and M1-fim1-2:

| Test | Change | Verdict |
|---|---|---|
| `test_check.py` subset findings | path `/where/0/col` → `/where/0` | deliberate (M1-fim1 L5) |
| `test_check.py` cleaned render records | `<= 200` → `<= 100`, more fields | tightened |
| `panel-summary.test.mjs` default configuration | `equalAspect: true` → `false` | deliberate (schema "Absent: off"); L4 still open |
| `view-diff.test.mjs` sparse incoming | `equalAspect: true` removed from the live fixture, `away` assertion added | deliberate; now consistent with the omitted-key rule |
| `view-diff.test.mjs` seed case | "(a different filter)" → "(different cells)" | deliberate (M1-fim1 L2) |

New tests that would pass with their fix removed: none found. Each of H1-plot, `REFERENCE_FLAGS`, `FOLLOWS_AUTO`
and the `summarised` strip is killed by a mutation (above). The one test that encodes a wrong behaviour is the
table-spelling test's *name*; its assertion (`{}` equals absent) is right and should stay.

## Design fit, security, ratchets

- **Names:** no new finding code, record field or user-facing word beyond the contract's "Cell names: n listed".
  `summarised` is a new descriptor attribute; H1 and L3.
- **Security:** no dataset text enters a finding message. The `not_in` row prints cell names through
  `describeCondition` (3 shown, then "… n more") inside `escapeHtml`. The "Other settings" row names schema keys only.
- **Ratchets:** lint 178 of 178; `test_frontend_ratchets.py` passes in 13976178; `main.js` line count unchanged
  (one argument moved).
- **Render path and view-diff:** `test_check_render.py`, `test_render_check.py`, `test_headless_api.py` and
  `test_what_will_change.py` pass (13976178); the H1 regression is the one view-diff defect.

## Not checked

- 10 of 10 repeats of the two new browser tests (HANDOVER 7).
- A `_index` `in` condition whose `values` is not a list reaching the dialog row (it now goes to `describeCondition`,
  which reads `c.values.length`); whether the page's subset parser rejects it first was not traced.
