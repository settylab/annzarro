# Review M1-fim1-4: third re-review (delta) of lane nexus/v0100-filter-intent-m1 at 3b3708aa

Reviewer: a fresh, independent agent (HANDOVER 9a). It changed no code.

Scope: `git diff b2ec4be6 3b3708aa` (5 files: `saved-form.js`, `table-common.js`, `panel-schema.json`, `view-diff.js`,
`view-diff.test.mjs`), against M1-fim1-3's H1 and L1-L3. The view-diff compare's other classes are out of scope
(design-0100-view-diff.md rebuilds them); only a wrong answer this delta newly introduces is reported.

How the findings were verified:
- Node v26 on `git archive` copies of b2ec4be6 and 3b3708aa under `$TMPDIR/rv4.Nto9Z8`, `ulimit -v 8G`, `timeout 300`;
  a 20-case script (`repro.mjs` there) importing `diffViews` the way `view-diff.test.mjs` does. Checkout untouched.
- Seven mutations of the 3b3708aa copy, `view-diff.test.mjs` run after each (table below); files restored and diffed.
- Gate **13976196**, node mode at 3b3708aa: lint **178 warnings (cap 178)**, rc 0; Node **5659 of 5659** (5656 at b2ec4be6, +4 −1 tests).
- Gate **13976197**, pytest at 3b3708aa: `browser/test_what_will_change.py`, `test_headless_api.py`,
  `test_gene_score_layers.py`, `test_cell_table_undo.py`, `test_table_filter_scale.py`,
  `integration/test_check_render.py`, `integration/test_render_check.py`, `tests/agent`,
  `static/test_frontend_ratchets.py`. Result: **555 passed, 6 skipped, 0 failed**, rc 0.

**Counts: high 0, medium 1, low 1.** **Verdict: merge.** M1 below is new, but it errs toward "Changed" (never a false
"Nothing on screen changes"), and the class it lives in is the one design-0100-view-diff.md replaces; it belongs in
that design's test matrix, not in another patch of this compare.

---

## M1-fim1-3 findings at 3b3708aa

| M1-fim1-3 | Verdict | Evidence (Node, b2ec4be6 → 3b3708aa) |
|---|---|---|
| H1 same-count filter reads Unchanged | **fixed** | `leiden = "3"` vs `"5"`: Unchanged → `Other settings: searchBuilderConfig`; OR vs AND: the same; column `leiden` vs `louvain` (not in the lane's tests): the same. Filter vs none, none vs filter: `Filters` row at both shas |
| `summarised` gone everywhere | **yes** | `git grep summarised 3b3708aa`: only unrelated prose (`server/access.py`, `agent/check.py`, a tutorial, server tests). `panel-schema.json` is byte-identical to 9ba4f827 (`git diff --stat 9ba4f827 3b3708aa` empty for it and `table-common.js`) |
| Empty spellings normalised, nothing else hidden | **yes** | `null`, `{}`, `{logic}`, `{criteria: []}`, absent all equal (36 pairs in the lane's test). Non-empty filters still compared by `covers`: the three rows above. `searchText` unaffected (`a` vs `b`, `a` vs absent: `Search` row). An empty *group* (`{criteria: [{logic, criteria: []}]}`) is not normalised and reads `Filters 1 condition → default` at both shas, as the summary counts it: not new |
| L1 reference settings | **fixed as asked**, but see M1 | `logFloor: 0.01` vs omitted, `layer: "magic"` vs omitted: Unchanged → `Other settings: color` |
| L2 welcome-tile test | **not done**, disclosed | lane report "Re-check M1-fim1-3 fixes": a test-only gap handed to the integrator as a follow-up. Acceptable under "decide, then tell"; the integrator should file it |
| L3 `summarised` undocumented | **moot** | the attribute is gone |

Earlier fixes: no regression found. The delta leaves the default-fill compare (`changed`, `view-diff.js:192-207`),
`FOLLOWS_AUTO` and `log`/`locked` handling as they were; the 34 pre-existing Node tests in `view-diff.test.mjs` pass,
and the own-capture browser test is in gate 13976197.

## Medium

### M1. NEW: a data reference's `layer` or `stat` that the page fills in itself now reads Changed when the same link or proposal comes again

- **Where:** `view-diff.js:56-57`: `REFERENCE_SETTINGS` adds `layer` and `stat`, and `unset` reads an omitted one as
  null. That is the page's behaviour for `log`, `locked` and `logFloor`, but not for these two:
  - a gene score with no `layer` is pinned to its signature's input when the panel is built or drawn
    (`utils/score-column.js:284` `pinScoreLayers`, via `score-source.js:205` and `:337`; `cell-plot.js:752`), so the
    live panel carries `layer` that the link never wrote;
  - a group statistic reads an omitted `stat` as `mean` and an omitted `layer` as `X`
    (`utils/group-stat-model.js:39,42`), and a pick writes both (`group-stat-source.js:711`).
- **Reproduction** (Node, same cases at both shas):

  | live `color` | incoming `color` | b2ec4be6 | 3b3708aa | What opening does |
  |---|---|---|---|---|
  | `{gene-score, S, layer: "X"}` (pinned) | `{gene-score, S}` | Unchanged | **Changed, `Other settings: color`** | pins to the same input: nothing changes |
  | `{group-stat, g, c, stat: "mean"}` | `{group-stat, g, c}` | Unchanged | **Changed, `Other settings: color`** | `statOf` gives `mean`: nothing changes |
  | `{gene-score, S, layer: "magic"}` | `{gene-score, S}` | Unchanged | Changed | a change only when the input is not `magic` |

  So an agent proposal or link that omits the layer of a score (the schema does not require it) reads Changed on
  every second showing, after the first open has pinned it. A false Changed, not a false Unchanged, which is why
  this is not blocking.
- **Fix (for whoever owns the compare, likely the rebuild):** an omitted `layer`/`stat` reads as the provider's
  default, not as unset: `statOf`/`layerOf` for `group-stat`, and for `gene-score` the source's input
  (`sourceInput(key)`), or claims nothing when the live layer equals it. design-0100-view-diff.md K5 (line 97 at
  995b1836) currently states "omitted ones unset" for these keys; its matrix should carry the two rows above.
- **Not traced:** whether other provider types pin `layer`/`stat` on open (`cell-count/controls-model.js:425,445` writes
  `layer` into its own output, not a reference).

## Low

### L1. `logFloor` and `stat` are compared strictly while the rest of a reference is compared as loose text

- **Where:** `view-diff.js:65`, `same(unset(live[k]), unset(wanted[k]))`; every other field goes through `covers`,
  which compares `loose` text (`"0.01"` equals `0.01`).
- **Reproduction:** live `logFloor: 0.01` vs incoming `logFloor: "0.01"`: b2ec4be6 Unchanged, 3b3708aa **Changed**.
- **Impact:** low; the listener writes a number (`listeners.js:808`) and the schema declares one, so only an
  authored link with a quoted number hits it. One `loose(...)` around the two sides fixes it. Same disposition as M1.

---

## Tests that would pass with the fix removed

None. Mutations of the 3b3708aa copy, `view-diff.test.mjs` (36 tests) after each:

| Mutation | Fails |
|---|---|
| no `NORMALISE` (raw value) | 1: "an empty table filter is the default in every spelling" |
| drop `searchBuilderConfig` from the saved form (the old `summarised`) | 1: the H1 test |
| `NORMALISE` maps every filter to the default (over-broad) | 1: the H1 test |
| `REFERENCE_SETTINGS = ['locked', 'log']` (b2ec4be6's list) | 2: the reference-settings case and the list-vs-schema test |
| no `REFERENCE_SETTINGS` check | 2: the `log` test and the reference-settings case |
| drop `stat` from the list | 1: list-vs-schema |
| drop the `value === null` clause | **0**: `null` then throws inside `NORMALISE`, and `utils/saved-form.js:20-23` turns a throw into "no saved form", which claims nothing; the answer is still right, so the clause is redundant rather than untested. Noted, not a finding |

The lane's own test-assertion change in this delta: the b2ec4be6 test "a table's filter spelled otherwise from the
default is no difference … (the summary says filters)" is replaced by the empty-spellings test (its `{}` assertion is
kept as one of 36 pairs). The false premise in the old name is gone. No other assertion changed or removed.

## Design fit, security, ratchets

- No new finding code, record field or user-facing word. `REFERENCE_SETTINGS` is held to `DATA_REF_KEYS` by a Node
  test that parses the source with a regex: brittle to reformatting, but it fails loudly rather than silently.
- Security: the "Other settings" row names schema keys only; no dataset text enters it.
- Lint and Node: gate 13976196 above. Ratchets: `test_frontend_ratchets.py` in 13976197. The lane's own gate
  13976188 reported one failure ("baseline bundle size"); it does not reproduce here: `test_frontend_ratchets.py` passes in 13976197.

## Not checked

- Browser repeats (the lane ran 10 of 10 of `test_what_will_change.py` in 13976190; not repeated here).
- M1 in a browser: the pinning is read from `pinScoreLayers` and `group-stat-model.js`, not driven end to end.
