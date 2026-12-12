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

`env` is `{ siteDefaults, sessionStyle(type), fill(type, config) | null }`. **The panels build themselves with this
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
| K4 | filled from the dataset when omitted | `x`, `y`, `z`, `equalAspect` when both axes were filled | written: as written. Omitted: `fill`'s answer, or the mark *decided at the open* when `fill` is null | by value; the mark differs from any live value and reads "chosen when it opens" |
| K5 | data reference | `x`, `color`, `hoverInfo[]` | `type`, `key`, `column` and the declared settings of a reference (`locked`, `log`, `logFloor`, `layer`, `stat`, hidden levels), omitted ones unset; `history`, `label`, `labelFull`, `groupWas` dropped | field by field, numbers as text |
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
2. The prediction test: for 12 chosen pairs (the section 1 probes among them) the card is read, the view is opened,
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
