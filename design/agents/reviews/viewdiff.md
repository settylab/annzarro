# Review: view-diff refactor (HANDOVER 9a), fresh reviewer

Reviewed `git diff bb15e5fd..6f03d71c` against design-0100-view-diff.md sections 1 to 12. Reviewer changed no lane code. Probes and the
candidate fix live only on local scratch branches in `wt-review-fim1` (`review/viewdiff-probes` 5e90e101, `review/mutant-second-drawing`
bb66f83f, `review/fix-live-unmarked` 7db919c3). None of them was pushed.

**Verdict: do not merge yet.** The card can still say "Nothing on screen changes." when opening changes the screen. The browser confirms two
cases. Both fixes are small (about 6 lines) and I ran them: the probes pass and the lane's prediction suite stays green. Merge once they land
with tests. Counts: 1 high, 2 medium, 3 low.

## Verification runs (all at sha, through `slurm/gate.sbatch`)

| Job | Commit | What | Result |
|---|---|---|---|
| 13977984 | 6f03d71c | node lane | lint 177 warnings (cap 178), Node 5990/5990, rc 0 |
| 13977985 | 6f03d71c | `test_view_diff_prediction.py` | 17 passed |
| 13977993 | 5e90e101 (6f03d71c + probe file) | `test_review_viewdiff_probe.py` | A1 **FAILED**, B1 **FAILED**, A3 passed on status but the rows are wrong (see H1) |
| 13977994 | bb66f83f (mutant: second drawing removed) | `test_view_diff_prediction.py` | 3 failed (probe 3, 4a, 4b: the wait for the second drawing times out after 30 s): **mutant killed** |
| 13977995 | 7db919c3 (probe + candidate fix A and B) | probe file + prediction | 20 passed |

The probe file is `annzarro/tests/browser/test_review_viewdiff_probe.py` on 5e90e101. It uses the lane's `_store` plus an obs `leiden`
categorical. The lane's fixture store has no `leiden`, `louvain` or `*cluster*` column, so in the browser the colour half of
`fillFromDataset` never runs. That is the blind spot the high finding sits in. Node probe script:
`/tmp/claude-71780/tmp/agent-annz-v0100-r-2985522915/claude-71780/s/100813834994/scratchpad/probe.mjs` (run with `R=<checkout>`).

## High

### H1. The live side is filled and marked like an incoming one, so a live "None" colour is compared as the dataset's clustering colour

- **Where:** `static/js/utils/view-diff.js:252` gives `env.old` the same `envOf(...)` as `env.new` (`card: true`, `fill`).
  `static/js/panels/schema/opened-form.js` `markChosen` then runs on the live capture. Its colour rule (`!config.color || config.color.type === 'none'`)
  replaces the colour the panel actually draws with `fill`'s `leiden`. Without `fill` (the first drawing) it puts the mark `CHOSEN` on the live side.
  Section 3 says the opposite ("The live side is not settled: a capture already holds what the page chose") and so does K4 ("the mark differs
  from any live value").
- **Run (browser, job 13977993, store with `leiden`):**
  - A1: a Cell Plot whose user picked colour *None*, with its own capture pasted. The card says **"Nothing on screen changes."** After the
    open the plot is coloured by `obs/leiden` (`auto: true`). This is the section 2 invariant failing through the page itself.
    `test_a_view_opened_from_its_own_capture_changes_nothing` passes only because its store has no clustering column.
  - A3: the same live plot, and a link that writes `color: obs/leiden`. The card says Changed but its only row is
    `Color range: 1 to 1 → default`. "Color by" is never named, although the colour is what changes.
- **Node (same root cause):** with the incoming view on another dataset (`fill` null), a live `auto` colour and an incoming one that omits
  the colour or writes `none` give `CHOSEN === CHOSEN`. The colour reads Unchanged.
- **Fix (run):** the live side keeps its colour as captured. `env.old = { ...envOf(...), live: true }`, and `markChosen` iterates
  `['x','y','z']` when `env.live`. With it, A1 reads `Color by: none → leiden`, A3 reads `Color by: none → leiden` (plus the range row), and
  A4/A5 read "chosen when it opens". Job 13977995: all probes pass, and the prediction suite has 17/17.
  Locally, Node gives 5989/5990. The one failure is `view-diff-section12.test.mjs:128` (pair 16). Its "live" side is `{tableFilter:'none'}`
  with no colour, which no capture is. The fixture should take a capture-shaped live plot (axes and `color` written).
- **Out of scope, one line for the orchestrator:** the page's own refill of a captured `color: none` (`fillFromDataset`'s colour rule, the
  same rule `trySetDefaultColor` had on `main`) means a user's "None" does not survive a link of their own view. That is pre-existing page
  behaviour. With the fix the card states it truthfully. Whether the page should keep a written `none` is a design question.

## Medium

### M1. The follow rule (K8) reads the raw `tableFilter`, not the settled id

- **Where:** `static/js/utils/view-diff.js` `followsOf` and its use in the follow loop (`followsOf(p)`). Design 12.3 says "Section 5's follow
  rule uses the settled id."
- **Run (browser, job 13977993, B1):** a Gene Set that follows `gene-table-T1`, where T1 is closed with `searchText: "G1"`. The link brings
  the Gene Set with no `tableFilter` and T1 closed with `searchText: ""`. The card says **"Nothing on screen changes."** After the open, the Gene
  Set holds T1, and T1's filter is `""`. With `tableFilter` written on both sides, the lane's code gives the Follows row (Node B2).
- **Fix (run):** `followsOf(panel, env.new)` takes `openedForm(panel.type, panel.config, env).tableFilter` when it is a string.
  Job 13977995: B1 passes ("Follows gene-table-T1, which changes").

### M2. The prediction test would not catch H1 or M1, and several design-required browser checks are absent

- The fixture store has no clustering column (see above), so design 11.1's "probe 3 extended with `color` omitted" was not built. The browser
  probe 3 writes `color: GRP`.
- `SAME_OPENED` (`test_view_diff_prediction.py`) opens both captures with `env {}`. A plot on Default then gets no adopted look, and
  `valueFor` drops its K7 keys. The after-open check cannot see a wrong look prediction.
- Pairs 5 and 12 read the card but never open the view. Probe 9 (an old look key under Default) is not in the browser at all. Round trip 2
  checks only P1. Section 9 asks for card and after-open checks for every pair.
- Design 11.1 also asks for a browser test that intercepts the structure request so it fails, and checks that the first drawing stays with
  no error. I found none (`grep page.route` finds nothing in the view-diff tests).
- **Fix:** add a `leiden` column to a fixture store, with A1, A3 and B1 as pairs (or adopt the probe file). Pass the page's `siteDefaults` and
  `sessionStyle` into `SAME_OPENED`. Open pairs 5 and 12, add probe 9, and add the route-failure case.

## Low

### L1. `blocked` is passed by neither the panel nor the card (design 12.2)

`panel-ui-make.js` calls `fillFromDataset(plotType, settings, datasetStructure)`, and `app/kept-filter.js`'s `fill` makes the same call, both
without `blocked`. Design 12.2 says "The panel passes its own" (`textObsColumns` above the large-plot threshold). Take a large Cell Plot with
no `obsm` where `chooseDefaultAxes` answers null. `completeAxis` can now settle an axis on a text obs column that the axis row would have
skipped. That is a possible page behaviour change. I only read this; it was not run, and the case is rare. Fix: pass the panel's blocked set,
and for the card the set for the cells shown now.

### L2. `registerOpenedForm` falls back silently

`view-diff.js` defaults to `openedForm = () => null` and `compareOpened = () => ({keys: []...})`. Without registration, every open panel
reads Unchanged. Registration reaches the page only through a side-effect chain (`panel-manager.js` → `selection-tile.js` →
`panels/registrations.js`). It works today. The deviation itself is sound: the ratchet forbids `utils/ → panels/`, constructors and the card
call the same functions, and an absent `registerSourceOrder` leaves `sourceOrder` undefined, which reads CHOSEN (safe). Fix: the default stub
throws, or a static test asserts that `main.js`'s import graph reaches `registrations.js`.

### L3. Stale TODOs that describe gaps that are now closed

These describe the code as it was before sections 11 and 12:
- `opened-form.js` header: `TODO(design gap 2 …)` and `TODO(design gap 1 …)`.
- `opened-form.js` above `OPENERS`: `TODO(gap C, view-diff)`.
- `dataset-fill.js` `fillFromDataset`: `TODO(gap B, view-diff)`.

They will mislead the next reader. Delete them.

## Checked and sound

- Constructors (cell-plot, gene-plot, tables, gene-set, cell-gene, cell-count) are equivalent to `bb15e5fd`. `openPlot`'s
  `effectiveStyleOf({[type]: sessionStyle(type)}, type, builtinStyle())` equals `followSessionDefault`. Cell-Gene's second `legacyFont`
  in `configFrom` is idempotent on every caller (whole configurations carry `fontModel`).
- The `panel-ui-update.js` moves (`keyList`, `firstKey`, `positionalColumn`, `settlePlotSource` in `updateTableFilterSelect`) are
  equivalent. The removed `idx === 0 && columns[0] === '_index'` branch was dead code.
- Gene Set `fillSourceOptions` now calls `settleSource`, which matches the 12.3 table.
- Ratchets: lint 177 ≤ 178. `main.js` has 5094 lines, under the 5095 ceiling. The lane reached that by putting `registerSourceOrder(...)` on
  the same line as `setDatasetSetApplier(...)` (cosmetic).
- Mutant "second drawing removed" (browser only, not run by the lane): killed by probe 3, 4a and 4b (job 13977994).
