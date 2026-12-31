# The "What will change" card: one source of truth (0.10.0)

Design agent, 2026-12-11, fourth pass (HANDOVER 9a). Read against filter-intent M1 at its local tip `3b3708aa`
(`origin` holds `b2ec4be6`) and the reviews M1-r2 (M3, L7), M1-fim1 (H1), M1-fim1-2 (H1, L4), M1-fim1-3 (H1, L1).
This replaces DECISIONS-review D1's "compare the two saved forms" as the rule the card is built on. It renames no
status and no route. Amendment 1's proposal preview (M3) is built on the result, so it lands before M3's preview.

## 1. Why it broke four times

| Review | Compare at that time | Wrong answer |
|---|---|---|
| M1-r2 M3, L7 | summary rows only | false Unchanged: what a summary reduces to a count; no layout |
| M1-fim1 H1 | saved forms, raw | false Changed: the page's own view against its own link |
| M1-fim1-2 H1 | saved forms, "a silent key claims nothing" | false Unchanged: a setting reset by omission |
| M1-fim1-3 H1 | saved forms, `summarised` keys dropped | false Unchanged: a table filter with the same count |

Each fix patched the comparison. None changed what is compared: a **capture** of the open page (`captureView`, every
key written, run-time state included) against an **authored** document (sparse, in the author's spelling), with a
model of the page's open path written a second time inside `view-diff.js` and `saved-form.js` (default-fill,
`FOLLOWS_AUTO`, `REFERENCE_SETTINGS`, `NORMALISE`, `covers`). The model is not the page, so every class of key the
model has not met yet is wrong in one direction or the other. Probes of the tip `3b3708aa` (Node, a `git archive`
copy; the page's behaviour in the last column is read from the named function, not run in a browser):

| Case | Card today | What opening does |
|---|---|---|
| live plot with automatic point size; incoming writes `pointSize: 9` and no switch | Unchanged, `same: true` | automatic size goes off, points drawn at 9 (`initAutoPointStyle`, `point-style.js`) |
| the same with `pointOpacity` | Unchanged, `same: true` | the same |
| live chooser-made plot; incoming omits `x`, `y`, `equalAspect` | Changed: `X: X_umap → none`, `Y …`, `Equal aspect: on → default` | the panel fills both axes from the dataset and then turns Equal aspect on (`trySetDefaultAxes`, `panel-ui-make.js`): likely nothing changes |
| a tile the incoming layout lists without a `panelConfigs` entry | Changed, five rows | the open panel is reused with its settings (`restoreLayout`: only `savedConfig && _panels.has(id)` replaces) |
| a plot whose `tableFilter` table changes its filter | the plot is Unchanged | other cells are drawn in full |
| the same with the table closed on both sides | `same: true`, "Nothing on screen changes." | the closed table comes back from the incoming settings (`_restoreClosedOf`), so the plot changes |
| live focus on a gene; incoming `focusedGene: null` | `Focused gene: CD3E → none` | nothing: `_applyConstants` sets only values that are there |
| live plot zoomed; incoming has no viewport | Unchanged | the panel is built again, fitted |
| both on the Default look; incoming carries an old look key | Changed: `Grid: default → off` | the look is the session's default, the written key is not read (`followSessionDefault`) |

Two false Unchanged with `same: true` are in the list. A fifth patch would not end this.

## 2. What the card claims

For each open or incoming panel, one of the design's four words, with this meaning and no other:

- **Unchanged**: after the open, this panel shows the same data with the same settings as now. Zoom and camera
  included; sizes of tiles and the control strip not included (section 5).
- **Changed**: something of that differs. Every difference is listed, in the panel's own words where a summary row
  says it, else by key under "Other settings".
- **New**, **Closed by this**: as today.

"Nothing on screen changes." is said only when no panel is New, Changed or Closed, no view row exists, **and no
closed panel that an open panel follows differs**. The card may say Changed of something that turns out equal only
where it also says that AnnZarro decides the value at the open (section 4, class K4). It never says Unchanged of
something it has not compared.

## 3. The source of truth: what opening does

From `restoreLayout`, `applyView` and the panel constructors at `3b3708aa`. Opening never merges into an open panel.

| Incoming view says of panel id P | The page | Status |
|---|---|---|
| tile and a `panelConfigs` entry; P open now | removes P, builds it from the incoming entry alone | Unchanged or Changed, by section 4 |
| tile, **no** entry; P exists (open or closed) | reuses P with the settings it has | Unchanged if open now, else New |
| tile, no entry; P does not exist | builds P from defaults | New |
| tile; P not open now | builds it | New |
| an entry and no tile (arrives closed); P open now | closes P | Closed by this |
| an entry and no tile; P closed now | replaces the closed settings | not listed; counted; followed by section 5's rule |
| nothing; P open now | closes P | Closed by this |

So what a replaced panel will be depends on the incoming entry, the dataset, the session's default look and the
site's defaults, and on nothing the open panel holds. That is one function:

    openedForm(type, config, env) -> the settings the panel has once it is built from `config`

`env` is `{ siteDefaults, sessionStyle(type), fill(type, config) | null }` (how each side's `env` is made: section 11). **The panels build themselves with this
function**: the constructor's steps that are pure today (`settingsOf(descriptor)`, `Object.assign`,
`restoreColorRange`, `legacyFont`, `shownHoverInfo`, the Default look, `initAutoPointStyle`, the empty table filter)
move into it per type, and the constructor calls it. The card calls the same function. There is then no second
model to keep in step, and a new rule in a panel's open path reaches the card without anyone remembering it.
`fill` is the part that needs the dataset (`chooseDefaultAxes` and Equal aspect after it); the page passes it when
the incoming view is for the dataset that is open, and `null` otherwise.

The comparison is `sameOpened(openedForm(live capture), openedForm(incoming))`. The live side goes through the same
function because a capture, opened again, must give the panel that is on screen: **opening a view's own capture
changes nothing** is the invariant the whole card rests on, and it is now a property of one function
(`openedForm(capture(p)) ≡ settings of p`) instead of a property two modules must share.

## 4. Classes of keys

Every declared key of every type belongs to exactly one class; a Node test fails for a key that has none (so a new
key cannot be added without saying how the card treats it). Classes are told by descriptor attributes where they
exist (`default`, `transient`, kind `dataRef` / `panelRef`), else by a short table in `opened-form.js`.

| | Class | Examples | In the opened form | Compared |
|---|---|---|---|---|
| K1 | setting with a fixed default | `hideNaN`, `flipX`, `colorReversed` | the written value, else the default | by value |
| K2 | setting whose default the site or the session gives | `colorScale`, `pointSize`'s default | `defaultOf(spec)` in this page | by value |
| K3 | value that follows a switch | `pointSize` under `autoPointSize`, `pointOpacity` | the switch as `initAutoPointStyle` sets it (**off when the value is written and the switch is not**); the value only while the switch is off | the switch; the value while off |
| K4 | filled from the dataset when omitted | `x`, `y`, `z`, `color`, `equalAspect` when both axes were filled (section 11.1) | written: as written. Omitted: `fill`'s answer, or the mark *decided at the open* when `fill` is null | by value; the mark differs from any live value and reads "chosen when it opens" |
| K5 | data reference | `x`, `color`, `hoverInfo[]` | `type`, `key`, `column` and the declared settings of a reference (`locked`, `log`, `logFloor`, `layer`, `stat`, hidden levels), omitted ones unset; `history`, `label`, `labelFull`, `groupWas`, `auto` dropped | field by field, numbers as text |
| K6 | several spellings of one meaning | an empty `searchBuilderConfig`; colour bounds with `colorRangeUnits`; a hover entry no picker lists | one spelling, made by the function the panel itself uses | by value |
| K7 | look under the Default style | every look key while `styleDefault` is true | the session's default look; written look keys are not read | by value after that |
| K8 | reference to a panel | `tableFilter`, a section's `source` | the id | the id, **and** section 5's rule |
| K9 | zoom and camera | `viewport2D`, `viewport3D` | `viewOf(config)` of `url-history.js`: ranges or camera, null when fitted | one row, "Zoom: reset" or "Zoom: changed" |
| K10 | run-time state | `history`, `filteredCells`, `currentEntries`, `closedSelection`, `id`, `colourModel`, `signedColourDefault`, `bare`, `tickDensity`, `fontModel` | dropped | never |
| K11 | the user's own strip | `controlsVisible` | dropped | never (section 5) |
| K12 | not declared | anything else | kept from the incoming side only | an incoming one the open panel lacks or holds otherwise is "Other settings: <key>"; the open panel's own are never compared |

`title` is a row of its own, as today. Summaries are computed **from the two opened forms**, never from the raw
configurations, so a summary's own fallback (the `false` of Equal aspect that M1-fim1-2 L4 turned on) cannot
disagree with the compare, and "no key differs" implies "no row differs". Rows: every summary row that differs,
then one line "Other settings: …" naming each differing key that no differing summary row accounts for. Which keys a
row accounts for is declared beside the summary (`{label, keys}`); the early return after the summary rows goes, so
a change no summary names is listed even when another row differs (today it is dropped).

## 5. The view itself

| State | What opening does | The card |
|---|---|---|
| dataset | another store: everything is built again | the dataset line, first, as today |
| cells shown (`subset`) | absent: the open dataset keeps its cells. Present: reload unless `sameSubset(current, incoming)` | a row only when present and `sameSubset` says they differ: the function `applyView` itself calls to decide the reload (the tree has two of that name, in `utils/subset.js` and `utils/subset-carry.js`; the card imports the one `main.js` does). Never a second compare |
| the user's kept filter | replaced only when the incoming subset has conditions or a balance (`intentAfterView`) | "Kept for other datasets", as built; `kept` for a proposal (filter-intent R3) |
| dormant parts of the incoming subset | filter-intent F3: all or nothing | not this card's: `check` says it; the card states the subset as written |
| focus (gene, cell, species) | set only where the incoming value is there; a view cannot clear one | a row only for a value that is there and differs. `null`, `""` and an absent key say nothing |
| arrangement | rebuilt from the incoming hierarchy | "Layout: arrangement changed" when the same panels sit otherwise, compared with `arrangement()` of `url-history.js`, the function history steps use. Not a second walk |
| tile sizes, pane shares, control strips | applied as saved | not reported. They change the screen and no data, and a share differs by a few percent between two windows: reporting them is the false alarm of M1-fim1 H1 |
| the session's default look (`sessionStyles`) | the incoming one replaces it (`session-style.js`) | one view row "Default plot look" when it differs; `env.sessionStyle` of the incoming side is the incoming look, so K7 panels compare right |
| a closed panel an open panel follows (K8) | replaced by the incoming closed settings | the following panel is Changed with the row "Follows <title>, which changes", also when the followed panel is open and Changed, New or Closed by this. One level is enough to end "Nothing on screen changes."; the row is added along the whole chain |

## 6. Words the card gains

"chosen when it opens" (the new side of a K4 row without `fill`: `X: X_pca → chosen when it opens`); "Zoom: reset",
"Zoom: changed"; "Follows <title>, which changes" (the title cleaned and cut as every title on the card); "Default
plot look". All are AnnZarro's fixed text. Listed in QUESTIONS Q3 for confirmation.

## 7. Equal aspect in the summary (M1-fim1-2 L4)

Decided: **hide the row when the value is the one the page itself gives those axes.** The page's rule
(`panel-ui-make.js`) is: on when it filled both axes from one embedding. So the summary's expected value is *on*
when `x` and `y` are `obsm` references of one key, *off* otherwise, and the row appears only against it: "Equal
aspect: off" on an embedding, "Equal aspect: on" elsewhere. The list of "settings that differ from the defaults"
means that again. The compare is by key (K4) and is not affected. The descriptor's sentence "Absent: off." is wrong
for a plot that leaves its axes to the page and becomes: "Absent: off, or on when the panel fills both axes itself
from one embedding." (the published schema follows). Not decided here, and behaviour on `main`: whether an embedding
plot with written axes and no `equalAspect` should open on, as the chooser's does.

`summarised` (queue, dropped): its removal at `3b3708aa` stands. No descriptor attribute is added by this design.

## 8. Modules

- `static/js/panels/schema/opened-form.js`: `openedForm`, the class table, `sameOpened`. Pure: no DOM, no fetch.
- `panels/schema/saved-form.js` and `utils/saved-form.js` go; `covers`, `loose`, `REFERENCE_SETTINGS`,
  `layoutOf` and `settingsOf` leave `view-diff.js`, which keeps the statuses, the rows and the words.
- `utils/url-history.js` keeps `comparable` for history steps in this change (both of its sides are captures, where
  it is right); it takes its list of derived keys from the class table (K3, K9, K10) instead of its own.
- Constructors of the nine types call `openedForm`. This is the part that touches panels; it moves code, it
  changes no behaviour, and the browser round-trip test below is its proof.

## 9. Tests

**The matrix (Node, generated, not hand-written).** For every type and every declared key, from the descriptor: a
non-default value `v` made by kind (a boolean flipped, the next enum value, a number moved inside its bounds, a
reference to another key). Four cases each, `base` being a full configuration of that type:

| | Open now | Incoming | Must read |
|---|---|---|---|
| 1 | `base` + key = `v` | `base` + key = `v` | Unchanged |
| 2 | `base` + key = `v` | `base` without the key | by class: K1, K2, K3, K5, K6, K8 Changed and the key named; K4 Changed, "chosen when it opens" (Unchanged with a `fill` that answers `v`); K9 "Zoom: reset"; K7 as its look key; K10, K11 Unchanged; K12 Unchanged |
| 3 | `base` without the key | `base` + key = `v` | the mirror: Changed for all but K10 and K11; K12 "Other settings" |
| 4 | `base` + key = `v` | `base` + key written at its default | as 2, and the same rows as 2 for K1 and K2 (omitting and writing the default are one thing) |

The test fails for a declared key without a class and for a class without a row here. Each of the nine probes of
section 1 is a named case, with the expected column of that table.

**Properties (Node).** `openedForm` is idempotent; `diffViews(v, v)` is `same` for every fixture view; for every
fixture, the diff of a view against its sparse form (each key at its default removed) is `same`; a difference in
any single K1 to K9 key is never `same`.

**Round trips (browser; these are the ones that failed in the reviews, kept and extended).**
1. For each of the five story sets and one set per panel type: open it, capture, diff the capture against the set
   and against the capture: every panel Unchanged, no view row, in both.
2. The prediction test: for 12 chosen pairs (the nine section 1 probes and the three of section 11.4) the card is read, the view is opened,
   and the test compares `captureView()` before and after panel by panel through `sameOpened`. A panel the card
   called Unchanged must be equal; a panel it called Changed must differ, except rows that say "chosen when it
   opens". This is the test that would have caught all four reviews' findings, since it asks the page.
3. A plot following a closed table whose filter differs: the card does not say "Nothing on screen changes."

**Mutants** (each must fail a test): `openedForm` not called by a constructor (round trip 1 fails for a key with a
rule); K3 read as `!== false`; a K4 mark compared equal to a live value; the K8 row dropped; `sameSubset` replaced
by a text compare; a focus `null` reported; summaries fed raw configurations.

`test_a_view_opened_from_its_own_capture_changes_nothing`, `test_the_same_view_says_nothing_on_screen_changes` and
`test_a_setting_the_incoming_view_omits_is_reset_and_the_card_says_so` stay as they are and must pass unchanged
(HANDOVER 7). The Node tests of `saved-form.js` move to the matrix; each removed assertion is named in the lane's
report with the matrix row that replaces it.

## 10. Lane, order, limits of this note

- **Lane:** filter-intent (it owns `view-diff.js` and the card), as one change after its M1 fixes merge; the
  schema descriptors gain nothing but the corrected Equal aspect sentence. **M3's proposal preview waits for it**:
  it passes `origin: 'proposal'` and reads the same rows.
- Order inside the change: `openedForm` for Cell Plot and Gene Plot with the constructors calling it and round
  trip 1 green; then the tables and the other five types; then the card; then the saved-form modules go.
- **Not verified here:** the page-side column of section 1 is from reading the functions named, at `3b3708aa`.
  Round trip 2 is where the lane proves or corrects each line; a line the browser contradicts is reported, not
  bent. Whether a closed panel's settings are replaced when the incoming view carries the same id closed
  (`restoreClosedPanels`) was read from its caller only.
- Python's `check` has its own account of what a set opens as; holding it to `openedForm` through shared vectors,
  as the subset code is held, is the natural next step and is not part of this change.

## 11. Answers to the build (fifth pass, 2026-12-12)

Asked by the lane building this note (`nexus/v0100-view-diff`). Read at `dominik/v0100-agents` `00dfa763`. Where
this section and an earlier one differ, this one holds.

### 11.1 K4 `fill`: who fetches, and when the card is drawn again

**The page fetches; the card never does; the card is drawn at once and once more.** The same way the card already
gets the kept filter's dormant parts (`changesFor`, `before.dormant` as a function).

- `changesOnScreen` (`app/kept-filter.js`) passes `before.structure`: a function that returns
  `DataManager.getDatasetStructure(open)`, **only when the incoming dataset is the open one**; otherwise it is
  absent. The open dataset's structure is in the data manager's cache (every open panel was built from it), so
  this asks the server nothing in practice. `view-diff.js` and `opened-form.js` stay without imports of the data
  manager.
- `changesFor` draws at once with `fill: null`: K4 rows read "chosen when it opens". When the structure arrives and
  the block is still in the document, it draws again with `fill` made from it, replacing the block (one
  `replaceWith`, as for `dormant`; both answers are awaited together so that the card is replaced once, not twice).
  A structure that does not arrive (rejected, or the card closed first) leaves the first drawing, which is true.
  Not "redraw if cached": there is no synchronous read of the cache and none is added.
- The card's buttons do not wait for the second drawing. Nothing the user can press depends on it.
- **`fill` is the page's own code, not a copy.** `trySetDefaultAxes` and `trySetDefaultColor` of
  `panel-ui-make.js` become one pure exported function beside `chooseDefaultAxes` in `panel-ui-update.js`:

      fillFromDataset(plotType, settings, datasetStructure) -> the keys it sets, as an object (never mutates)

  with today's rules unchanged: `x` filled when absent or without `type`, `y` the same; `equalAspect: true` only
  for a cell plot when both were filled, `equalAspect` is undefined and both come from one `obsm` key; `z` when the
  dataset gives a third column and `z` is undefined (a written `null` stays); `color` when absent or of type
  `none`, to `highly_variable` (gene plot) or `leiden`, `louvain`, the first column containing `cluster` (cell
  plot), with `auto: true`; an `auto` colour whose column the dataset lacks is dropped first and chosen again.
  `panel-ui-make.js` assigns the result to its settings; `env.fill(type, config)` is
  `fillFromDataset(kindOf(type), config, structure)`. Only `cell-plot` and `gene-plot` have a fill; for the other
  seven types `fill` answers `{}`.
- **`color` is K4** (the fourth pass missed it): a plot that omits `color` gets one from the dataset. Without this
  the card says `Color by: leiden → none` of a plot that keeps its colour. `auto` is a mark of who chose the colour,
  not of what is drawn: it is dropped from the compared reference (K5).
- With `fill: null`, an omitted `color` reads "chosen when it opens" like an axis. A dataset where `fill` chooses
  nothing for a key (`chooseDefaultAxes` null; no clustering column) leaves that key unset in the opened form: a
  real value, compared as such.

Tests (lane filter-intent / view-diff). Node: `fillFromDataset` on structures with an embedding of two and of three
columns, with none (annotation columns), with nothing usable, plus colour (present, `none`, `auto` with the column missing), and that it does not mutate; the
matrix's K4 rows with and without `fill`. Browser: probe 3 extended with `color` omitted: the card's first drawing
has "chosen when it opens", its second has the plot Unchanged, and opening changes nothing; with the structure
request made to fail (route intercepted), the first drawing stays and no error is shown. Mutants: the second
drawing removed (the browser case stays at "chosen when it opens"); `panel-ui-make.js` keeping its own copy of the
rule (a Node test reads its imports and fails when `trySetDefaultAxes` or `trySetDefaultColor` is defined there).

### 11.2 K7 `env.sessionStyle(type)`: the incoming look

The lane's reading is right in form (a pure function over a table of styles) and **wrong in one case**: the table
of the incoming side is not "the view's `sessionStyles`, else the page's". It is what `_adoptViewStyle` will set,
which `viewStyleChange(view)` already says:

| Incoming view | The session default after the open | Incoming table |
|---|---|---|
| carries `sessionStyles` (non-empty after `cleanSessionStyles`) | replaced by them | those |
| carries none, has a plot with `styleDefault: true` | **cleared** | `{}` (the built-in look) |
| carries none, no plot on Default | left alone | the page's |

So: `incomingTable = (viewStyleChange(view) || { styles: liveTable }).styles`, `liveTable =
storableSessionStyles() || {}`, read once when the card is made and passed in (`before.sessionStyles`;
`view-diff.js` does not import the module's state). The second row is the one the reading misses: a link from a
sender without a default look resets the receiver's, and every plot on Default here changes.

`session-style.js` gains the pure forms, and its stateful functions become their callers with `_styles`:

    effectiveStyleOf(table, type, base)     // cell-plot, gene-plot: STYLE_KEYS over builtinStyle()
    followLookOf(table, config, type)       // cell-gene, cell-count (LOOK_TYPES): adoptLook by path

Two families, two functions: `effectiveStyle` alone is wrong for the LOOK_TYPES, whose look is kept by path
(`look.fontSize`) and applied by `followLook`. `openedForm` for a panel with `styleDefault: true` uses the one of
its type; `env.sessionStyle(type)` is `table[type] || null`. The `base` of `effectiveStyleOf` is the built-in
look, `builtinStyle()` of `plot-aesthetics-menu.js`. That module reads `window.Config` and builds the menu, so
`opened-form.js` does not import it: the page passes the built-in look in `env.siteDefaults.style` (one call of
`builtinStyle()` when the card is made) and the Node tests pass a fixture.

The view row "Default plot look" appears when `viewStyleChange(view)` is not null and its cleaned styles differ
from `liveTable` (JSON of the cleaned tables). A panel of the live side on Default is read under `liveTable`, of
the incoming side under `incomingTable`, so its rows name the look keys that differ.

A set that is **only a style** (`isStyleOnly`, loaded by `main.js` without touching the panels): the card has the
view row and, for each open plot on Default of a type the table changes, Changed with its look rows; no panel is
Closed by this. `changesOnScreen` passes `styleOnly: true` and section 3's table is not applied. (Read from
`main.js:1638`; not run.)

Tests. Node: the three rows of the table above, each for one STYLE_KEYS type and one LOOK_TYPES type; the stateful
functions give the same answers as before (their existing tests unchanged). Browser: pair 12 of section 11.4.
Mutants: `incomingTable` taken as `view.sessionStyles || liveTable` (row 2 fails); `effectiveStyleOf` used for
`cell-gene` (the LOOK_TYPES case fails).

### 11.3 Section 4's `{label, keys}`: the summarizers' return shape

The lane's reading holds: **`keys` is an optional field of a row**, nothing else in the shape changes.

    inputs / settings rows: { label, value, missing?, keys?: string[] }

- `keys` are top-level names of the type's configuration (`['x']`, `['colorMin', 'colorMax', 'colorRangeUnits']`,
  `['autoPointSize', 'pointSize']`). `normalize` keeps the field. `size` rows and `short` carry none: they are not
  compared.
- A row without `keys` accounts for nothing: a differing key under it is also named in "Other settings". That errs
  to naming twice, never to silence, so a summarizer written later without `keys` cannot make a false Unchanged.
- The six summarizer functions behind the nine types give `keys` on every `inputs` and `settings` row they make.
- A key is taken off "Other settings" only by a row that **differs**. A row whose text is equal while one of its
  keys differs (a count) leaves that key to "Other settings": M1-fim1-3 H1.
- The panel's own card and the lists that show summaries ignore `keys`: no text on screen changes.

Tests (Node): over the matrix's configurations, every `inputs` and `settings` row of the nine types has a
non-empty `keys` and each is a declared key of the type; every K1 to K9 key with a summary row is in some row's
`keys` (else the card would name it twice: the test lists the offenders); the rendered text of
`panel-summary.test.mjs` is unchanged. Mutant: a row's `keys` emptied: the matrix shows the key under "Other
settings" as well, and the "named once" assertion fails.

### 11.4 Round trip 2: the twelve pairs

The nine probes of section 1 (probe 3 with `color` omitted too, 11.1), and:

| | Pair | The card | After the open |
|---|---|---|---|
| 10 | a plot with `hideNaN` on; incoming omits the key | Changed, the row names it | the panel differs (M1-fim1-2 H1, through the page) |
| 11 | the same panels in another arrangement **and** with other tile shares | "Layout: arrangement changed", every panel Unchanged, no row for the shares | every panel equal (M1-r2 L7, M1-fim1 H1) |
| 12 | two cell plots, one on Default and one with its own look; incoming carries no `sessionStyles`, the page has a default look set | view row "Default plot look"; the Default plot Changed with its look rows; the other Unchanged | the first differs, the second is equal (11.2, row 2 of its table) |

In the browser the incoming view is for the open dataset, so `fill` arrives and no row says "chosen when it opens"
on the second drawing: round trip 2 reads the card **after** the second drawing, and its exception for such rows
applies only to the Node cases with `fill: null`.


## 12. Three page-side lines the browser corrected (seventh pass, 2026-12-12)

Asked by the lane after its round trips (job 13977907 at `1696f0d5`). Read at the lane's `b1e05b40` and at
`origin/main` `c635582b`, then run in a browser (job 13977920, the page at `b1e05b40`, Chromium, one probe file beside the suite; what was run is marked
**run**, the rest **read**). Where this section and an earlier one differ, this one holds. No page behaviour of
`main` changes in any of the three.

### 12.1 A tile without a `panelConfigs` entry is a panel built from `{}` (queue A)

**The lane's reading (a) is right; section 3's second row and section 1's fourth probe were wrong.** The reuse
branch of `restoreLayout` (`panel-manager.js`: `let panel = _panels.get(id)`) exists, but neither way a view is
opened reaches it with an open panel. Both `_openLink` and `_applyPanelSetOpen` (`main.js`) close every open panel
and then **remove every id the incoming view names**, tile or closed entry, with or without settings
(`incoming.forEach(id => PanelManager.removePanel(id))`), before `_applyView` runs. `restoreLayout` then finds no
panel and builds one from `{ id }`. The same two lines are on `main` (`main.js:741`, `:1678` at `c635582b`), with
the comment "a panel with an id the set brings is removed, so the set's panel gets that id back unchanged": this
is 0.9.x behaviour, deliberate, and stays. The fourth pass read `restoreLayout` and not its callers.

Section 3's table, corrected (rows 2 and 3 become one):

| Incoming view says of panel id P | The page | Status |
|---|---|---|
| tile, **no** entry; P open now | removes P, builds it from `{}` (defaults, the dataset's fill, the default title) | Unchanged or Changed: `openedForm(type, capture)` against `openedForm(type, {})`, by section 4 |
| tile, no entry; P closed now or not there | builds it from `{}` | New |

- The card treats a missing entry as the entry `{}`: `hasEntry` is no longer a condition of the compare. The
  title is compared as for any panel (the default title of the type against the live one).
- A panel that is closed now and that the incoming view does not name stays registered, closed, with its settings
  (`restoreLayout` deactivates, never deletes). Section 5's K8 rule already reads it so.
- History steps (`history-apply.js`) call `restoreLayout` on captures, which always carry an entry for every
  tile; the reuse branch is theirs (`keep`) and the placeholder path's. The card is not on that path.
- Not a page bug, so nothing to fix. A hand-written set that lists a tile and no settings means "a new panel of
  this type" and has since 0.8; reusing the open panel instead would make what a set opens depend on what was
  open before, which is what the two lines exist to prevent.

Tests (lane view-diff). Node: the matrix gains the case "no entry" for each of the nine types: equal to the case
"entry `{}`", row for row. Browser: probe 4 of round trip 2 expects **Changed** when the live panel differs from a
`{}`-built one (a written title, `hideNaN`, a point size) and **Unchanged** when the live panel is itself
`{}`-built; in both, after the open the captured panel equals `openedForm(type, {})` with the page's fill.
Mutant: the `hasEntry` shortcut put back (the Changed case reads Unchanged).

### 12.2 An axis is never left without a source: the second fallback is folded in (queue B)

**Fold it in, as the lane reads.** What happens today (**read**, and **run** for the case the lane found): when
`chooseDefaultAxes` answers null, `fillFromDataset` sets no axis, `initializeUIState` makes `x` and `y` empty
objects, and each axis row (`setupAxisSelector`, `populateKeySelector`, `populateColumnSelector` of
`panel-ui-update.js`) completes its own: type `defaultAxisType` (the matrix source when the dataset lists one,
else `var` / `obs`); key the first the menu lists, for `var` / `obs` the first that is not `_index` and not
greyed for a large plot, else the first; column by position for a matrix (`x` 0, `y` 1, `z` 2, `_index`
skipped), none for an annotation. The same three steps complete a **written** axis that has a type and no key
(`{"type": "obs"}`). So an axis of a built plot always has a source, and "unset" is not a value the opened form
of an axis may hold: the card's `X: _index → none` states something the page never does.

The rule, in `dataset-fill.js`, pure:

    completeAxis(plotType, axis, reference, datasetStructure, blocked) -> { type, key, column }

It returns what the axis row would settle on for `reference` (absent, `{}`, or a type without a usable key):
the three steps above, **moved, not copied**. `defaultAxisType` moves beside it; the list of keys of a type
(the `switch` of `populateKeySelector`, with its "more than ten are sorted") and the positional column
(`populateColumnSelector`) become pure functions there, and the two selector functions call them for their last
resort. A key the dataset lacks is kept as written, as today ("not in this dataset"). Provider sources, sets and
`grouping` entries are not touched: `completeAxis` answers only for the dataset's own types and returns the
reference unchanged for any other.

`fillFromDataset` then ends with: for `x` and `y`, the value it would leave without a type or key goes through
`completeAxis`. Its answer for the lane's dataset is `x = y = var/_index`, which is what the page shows.
`initializeUIState` assigns the result as it does now, so the axis rows find a complete reference and change
nothing: the page's behaviour is the same by construction, and round trip 1 holds it.

- `blocked` is the set `setupAxisSelector` gives the key menu (`textObsColumns` for a Cell Plot above the
  large-plot threshold, else none). The panel passes its own. The card's `fill` passes the one for the cells
  shown now; **when the card has a cells row** (the subset will differ, so the count may cross the threshold) a
  Cell Plot axis that `completeAxis` would take from `obs` reads "chosen when it opens" instead.
- **Safety rule, independent of the fold:** in `markChosen`, an `x` or `y` that is still without a type after
  `fill` is the mark CHOSEN, never unset. Section 11.1's last sentence ("leaves that key unset in the opened
  form: a real value") stands for `z` and `color` only, where unset is what the page shows (2D; no colour).
  With this rule a gap in the fold can only read "chosen when it opens", not a wrong value.
- Equal aspect is unaffected: it turns on only when `chooseDefaultAxes` filled both axes from one `obsm` key.

Tests (lane view-diff). Node: `completeAxis` on a structure with no matrix and no annotation column but `_index`
(both axes `_index`), with one column (both that column), with a matrix the dataset lists by key only (key 0,
columns `0` and `1`), with a blocked text column, for a written `{type}` without key, and for a provider's type
(unchanged); `fillFromDataset` never returns an `x` or `y` without a type when the structure has any key at
all; it does not mutate. Browser: the lane's sparse Gene Plot case in round trip 2 reads Unchanged on the second
drawing and opening changes nothing; round trip 1 on that dataset. Mutants: `completeAxis` not called by
`fillFromDataset` (the browser case reads Changed, and the Node "never without a type" fails); the selector
keeping its own copy of the key rule (a Node test reads `panel-ui-update.js` and fails when the last-resort
branch does not call the shared function); the safety rule removed with the fold disabled (the card says
`→ none`).

Run for 12.1 and 12.2 (job 13977920): a live plot with a written title, `hideNaN` on and point size 9, then a
pasted link that lists its tile and no entry: after the open the title is "Cell Plot", `hideNaN` off, automatic
size on, Equal aspect on, axes `X_umap`. A Gene Plot built from `{}` in a dataset whose `var` has only `_index`
and whose `varm` is empty: `fillFromDataset` answers `{}`, the panel holds `x = y = var/_index`, colour none.

### 12.3 A reference to a panel is settled against the panels of the view (queue C)

The lane's reading (K4, "chosen when it opens") is safe and is the fallback. The rule is exact, though, and
needs no fetch, so the card computes it. Two rules of the page, both **run** (job 13977920):

**Gene Set, `tableFilter`** (`gene-set.js` `fillSourceOptions`, at build and again on every panel change). The
sources are the gene tables, then the gene signatures, each in the order the page registered them. A written id
that names one of them is kept. **Anything else, also a written `"none"` or an id that names nothing, is replaced**
by the first source that is open, else the first source; with no source at all the written value stays
(`"none"` when omitted). Measured:

| Incoming view | The Gene Set holds |
|---|---|
| tiles T1, T2, H; H omits the key | T1 |
| tiles H, T2, T1; omitted | T2 (tile order, not id order) |
| H writes `"none"`; a table open | that table |
| H writes an id nothing has; a table open | that table |
| tiles H, a signature, T1; omitted | T1 (tables before signatures) |
| H open, T1 only as a closed entry; omitted | T1 |
| H writes T2; tiles H, T1, T2 | T2 |
| H alone, nothing else registered | `none` |
| a table T9 open now, the link brings H and its own T1 | T1 (T9 is closed by the open and stays registered) |
| a table T9 open now, the link brings H alone | **T9**: the panel the open has just closed |

The last row is why "the other panels of the view" is not enough: a panel the incoming view does not name
survives the open, closed, and can be picked. The card today says "New gene-set-H, Closed by this gene-table-T9"
and nothing of the tie.

**Cell Plot and Gene Plot, `tableFilter`** (`updateTableFilterSelect`): an id that names no registered table of
the plot's kind (cell tables; gene tables and gene signatures) is set to `"none"` when the plot is built. Run for
an id nothing has: the plot holds `none`. (That a closed survivor keeps the id valid is **read**, from the same
registry the Gene Set case ran against.)

**The design.** `tableFilter` stays K8 (compared by id, section 5's follow rule), with one step before the
compare, in `openedForm`:

    settleSource(type, tableFilter, sources) -> id | 'none'
    sources: [{ id, type, open }] in the page's order, or absent

- Pure, in `panels/gene-set-utilities/state.js` for the Gene Set rule (`fillSourceOptions` calls it: its three
  lines of choosing move there) and beside `fillFromDataset` for the plots' rule (`updateTableFilterSelect` calls
  it for "is the current table still there"). One exported function per rule is fine; the card reaches both
  through `env.sources`, as it reaches the fill through `env.fill`.
- **`sources` after the open**, built in `view-diff.js` from what it already has, in this order: the panels of
  the live side that the incoming view does not name (they survive, closed), in `before.sourceOrder`; then the
  incoming view's closed entries, in the order `closedPanelsOfView` gives them (the function `main.js` passes to
  `restoreClosedPanels`); then its tiles in `collectTileIds` order, `open: true`. This is the registry's order
  because both open paths remove every named id first (12.1) and `restoreLayout` constructs all tiles before any
  panel's `init` runs.
- **`before.sourceOrder`**: the ids of `PanelManager.getPanelsByType` for `cell-table`, `gene-table` and
  `gene-signature`, passed by `changesOnScreen` (`kept-filter.js`), as `sessionStyles` is. A capture's own order
  is the layout's, not the registry's, so it cannot stand in. When it is absent (Node, a caller that has no
  page) and the choice would fall on a survivor among several, the value is the mark CHOSEN and the row reads
  `Input table: … → chosen when it opens`. Every other case is exact without it.
- The live side is not settled: a capture already holds what the page chose (`openedForm(capture(p)) ≡ settings
  of p`). Another dataset changes nothing here: the rule reads panels, not the dataset.
- With the view's sources known there is **no second drawing** for this key: it is right on the first.
- Section 5's follow rule uses the settled id. In the last row of the table H is New, so it lists no rows. A Gene
  Set that is **open on both sides** and whose settled source differs reads Changed, `Input table: T1 → T9`.
- Section 4's table: K8's "In the opened form" becomes "the id after `settleSource`". Matrix case 2 for a
  `tableFilter`: Gene Set, Changed unless the settled id is the live one; a plot, Changed to none unless the live
  value is none.

Tests (lane view-diff). Node: `settleSource` for the ten rows above and the plots' rule (valid, absent, closed
survivor); the matrix's K8 rows with `sources` and without. Browser, added to round trip 2: (13) a Gene Set
following T1, incoming omits the key and brings T1: Unchanged, and equal after the open; (14) the same, incoming
brings T2 before T1 in tile order: Changed `Input table`, and the panel holds T2 after; (15) the last row of the
table: after the open the Gene Set holds T9, and the card of a second paste of the same link says nothing
changes; (16) a plot that writes a table id nothing has, live `none`: Unchanged, equal after. Mutants:
`fillSourceOptions` keeping its own choice (a Node test reads `gene-set.js`); survivors left out of `sources`
(15 fails); open sources not preferred (the "closed entry and an open table" Node case fails); the plots' rule
dropped (16 reads Changed).

**Lane for all of section 12:** view-diff (filter-intent). No other lane changes. Section 9's count of pairs
becomes sixteen.
