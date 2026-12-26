# The filter intent on every agent surface (design for 0.10.0)

Fable design agent, 2026-12-11. Binding source: HANDOVER 9b ("never shrink the intent to what one dataset applies") and
9a (the filter intent is a user-visible contract). Read against the integration head `6f863488` (main 0.9.2 merged).
Nothing was run. Two points I could only read are marked "to verify".

## 1. The model, as 0.9.2 has it (read from the code)

| Term | What it is | Where |
|---|---|---|
| **Intent** | the user's choice `{size?, where?, balance?}`, kept per tab, server and user | `utils/subset-carry.js`, key `annzarro.subsetSize:<origin>\|<user>` in `sessionStorage` |
| **Applied subset** | what the open dataset shows; a view's `subset` is this, never the intent | `view.subset` (`utils/deeplink.js`) |
| **Dormant parts** | `dormantOf(intent.where, dataset)`: conditions on a column the dataset lacks (a group naming one: whole), and the values of `in` / `not_in` its column lacks | `subset-carry.js`, `subset-levels.js findDormant` |

Four paths write or apply a filter today:

- **F1 Dialog.** `intentAfterChoice` with `carry`: the applied filter plus the dormant parts left standing. Only Forget, or
  "every cell", removes a dormant part.
- **F2 Dataset switch.** `GET /data/subset?carry=1` prunes the intent to the dataset (`core/subset.py carry_spec`); the
  intent is not changed; `lossSentences` says what did not apply.
- **F3 A view (link, set, session) with `subset`.** Applied as saved, all or nothing: a column the dataset lacks makes
  the server refuse (`404 key_not_found`), the page shows the default and says "Cell subset not applied"
  (`data-manager.js _resolveSubset`). Then `intentAfterView` **replaces** the intent's `where` and `balance` with the
  view's, whenever the view has either (`main.js _keepViewFilter`, called whether or not the subset applied). A view
  with `subset: null` leaves the intent alone. A view without the key touches neither subset nor intent.
- **F4 Balance** is not held dormant by 0.9.2: there is no dormant balance. This design does not add one.

**The hole.** An agent reads the applied subset (it has no other), sends it back changed, and on opening F3 replaces
the intent: every dormant part is gone, with no Forget from the user. Agents cannot be trusted to carry what they
cannot see, so the page closes this at the point of acceptance, by construction.

## 2. Rules

- **R1. An agent sees the applied subset and a count, never the intent.** Dormant parts name columns and levels of other
  datasets, which may lie outside the grant. Every read gives `view.subset` (applied here) and `dormant: <n>`
  (conditions and value lists kept for other datasets). No tool returns their content.
- **R2. Silence changes nothing.** A set or proposal without the `subset` key changes neither the cells shown nor the
  intent. Agents are told to leave it out unless the cells shown are the point (schema text, agents page, a finding).
- **R3. An agent's filter is merged, never substituted.** When the user accepts an agent's view that has a filter, the
  intent becomes that filter **plus the user's dormant parts** (`mergeDormant`), exactly as if the user had edited the
  applicable rows in the dialog and left "Not in this dataset" alone. An agent cannot Forget and cannot clear:
  `subset: null` shows every cell here and leaves the intent as it was (F3's rule).
- **R4. An agent's filter is applied as a carried spec.** The page applies a proposal's `subset` through
  `?carry=1` (F2's machinery), not all or nothing (F3). What the prune drops is stated with `lossSentences` and
  **does not enter the intent**: an agent must not plant a condition that this dataset ignores and another dataset,
  possibly outside its grant, would later apply.
- **R5. A dormant part is never a finding against the agent's document.** Findings concern only what the document
  itself says. The part of a document's own subset that this dataset cannot apply is a warning or note, never an error.
- **R6. A drawing never reads or writes the intent.** Rendering for an agent is the same whatever filter the user keeps,
  and leaves it byte-identical.
- **R7. One reading.** Python decides "this dataset lacks it" with a port of `dormantOf`, held to the JS by shared
  vectors (section 4).

## 3. Surfaces

Levels: E error, W warning, N note. New codes are in section 5.

### M1 (merged; these are changes to merged code)

| Surface | Now | Required | Tests |
|---|---|---|---|
| `check` tiers 0 and 1 (`bad_subset`, `unknown_key` under `subset`) | shape only | unchanged | existing |
| `check` tier 2, subset (`check.py _tier2`) | a `where` or `balance` column the dataset lacks is **E `field_missing`**; values are not looked at; `effective` cells use the subset's `n` even when the page would not apply it | **W `subset_not_in_dataset`** per condition (or `balance`) on a missing column, `path` at the condition, `value` the column, nearest-column `hint` (`difflib`, as unknown keys); **N `subset_values_not_in_dataset`** per `in` / `not_in` condition with values the column lacks, where every level is known (`value`: at most 20, cleaned). Both from `filter_intent.dormant_of`. When any `subset_not_in_dataset` fires, `effective` is computed as for an absent `subset` (F3: the page shows the default), so `asks_first`, `large_plot_mode` and `default_subset` stay true. **N `subset_sets_filter`** once when the document has `where` or `balance` (R2's advice). Exit status: 0 unless `--strict` | negative-corpus rows: missing `where` column, missing `balance`, a group naming a missing column, `in` with gone values, levels unknown (no finding), numeric op (no value finding); the old assertion `("subset column missing", …, "error", "field_missing")` becomes `"warning", "subset_not_in_dataset"` (a deliberate change: log it in DECISIONS); `effective` case: 2,000,000 cells, subset `n: 50,000` on a missing column gives `default_subset`-size results |
| `check --write` | writes `clean_set`'s normal form | `subset` is written canonical and **whole**: never pruned to DATASET | write a set whose `where` has a missing column and gone values; read back equal |
| `store describe` | reports sizes, thresholds, stored set names; reads no filter | unchanged. If it ever summarises a stored set, it gives that set's `subset` whole | none new |
| `link`, `save`, `open` (through `clean_set`) | pass the view through `_view_of`; no dataset-dependent step (to verify: that `_view_of` copies `subset` untouched) | `subset` passes whole; no pruning; `save` into a dataset that lacks a column still saves it | round trip `link` → `view_from_link` and `save` → read, with a missing column and gone values: equal |
| `view-diff.js`, "subset changes first" | row `Cells shown: 100,000 cells, filtered → …`; knows only the two applied subsets | (a) the row names the conditions with `describeCondition` (`utils/subset.js`), first three then "and n more"; (b) new optional inputs `before.dormant` (from `findDormant`) and `after.origin: 'view' \| 'proposal'`: when the incoming view has a filter and `before.dormant` is not empty, one more row, key `filter-kept`, label "Kept for other datasets", `old` "n conditions", `new` **"replaced by this view's filter"** for `origin: 'view'` (true of F3 today) or **"kept"** for `'proposal'` (R3). The module stays pure | Node: both origins; no row without dormant parts; no row when the incoming view is silent or `subset: null`; condition text |
| `check --render`, `render_check` | a fresh headless profile: no intent exists; F3 applies the set's subset; a subset that did not apply is visible only as a notice in the page | the run's result gains `subset: {requested, applied, n, n_total}` (from the `/data/subset` reply in effect) and the derived finding **W `subset_not_applied`** when `requested` is an object and `applied` differs. No storage assertion here: the run's profile is private and discarded, it starts with no intent, and F3 writes the key inside it harmlessly. R6 is tested where it matters, in the M2 stage frame | fixture set with a missing-column subset: finding present, panels drawn on the default |

### M2 (lanes are building)

| Surface | Now (M2-CONTRACT) | Required | Tests |
|---|---|---|---|
| `PUT view` | `{view, panels}`; `view.subset` is the applied subset | body gains `"dormant": <int>` (0 when none): `findDormant(intent.where, columns).length`. Nothing else of the intent is uploaded | page test: with a dormant condition and a dormant value list, the body has `dormant: 2` and no dormant column or value anywhere in it |
| `get_view` | returns the upload | returns `{view, panels, dormant}`; the tool description carries the fixed sentence: "`view.subset` is what this dataset applies. The user's filter may keep more for other datasets (`dormant` counts them). You cannot see or change those, and a proposal never removes them. Leave `subset` out of a set unless changing the cells shown is the point." | tool test: shape; a string search of the result for the dormant column and levels finds nothing |
| `check_panel_set` | tiers 0 to 2 | the tier 2 codes above, same levels | one tool test per new code |
| `render` (server) | tiers 0 to 2 first; "an error ends here" | subset findings are W / N, so they never end a request; they travel with the result | a set with a missing-column subset is queued, not refused |
| The stage frame | "stage mode writes nothing that persists" through the storage helpers | R6, stated because a same-origin frame **shares the tab's `sessionStorage`** and `main.js` reads and writes the intent key directly (`_keptIntent`, `_keepSubsetSize`, `_keepViewFilter`, the growth guard's save): in stage mode `_keptIntent()` is `{}` and the three writers do nothing. Without this, drawing a set with a filter replaces the user's intent (F3). The result carries the `subset` record and `subset_not_applied` as `check --render` | browser test: the page keeps an intent with a dormant part; a drawing of a set with `where` runs; the parent's key is byte-identical after; the same set drawn with and without a kept intent gives equal `subset` records |
| Drawn for you ▸ **Add to view** | panels arrive closed (an `add`) | an `add` never applies the set's `subset` and never touches the intent (as Load's "Add panels closed") | page test |
| `describe_dataset`, `list_panel_sets`, `panel_schema` | no filter read | unchanged; the schema's `subset` doc line gains R2's sentence (descriptor text, schema regenerated) | schema drift test |
| Activity and audit | the view is never logged | filter columns and values never enter a record; `dormant` is not logged either | existing "never logged" test extended to the subset |

### M3 (not started)

| Surface | Required | Tests |
|---|---|---|
| `propose_view` | checked as `check_panel_set`. `mode: "add"` with a `subset` key: **N `subset_ignored_in_add`**. Subset findings are shown on the card as the other warnings | tool tests |
| Card and preview diff | `diffViews` with `after.origin: 'proposal'` and `before.dormant` | Node (above) |
| **Preview** | applies the proposal's `subset` through `previewSubset(dataset, subset, {carry: true})` and loads the pruned spec (R4); the notice uses `lossSentences`. Preview writes **no** intent (`_keepViewFilter` is not called on this path) | browser: Preview then Discard leaves the applied subset and the intent as before |
| **Keep / Accept** | the intent becomes `intentAfterProposal(intent, pruned, dataset)` (section 4); one history step, and Undo treats the intent as it does for a filter applied in the dialog (`app/history-apply.js`; to verify what 0.9.2 does, then match it) | browser, end to end: intent `{where: [A in {x, y(gone)}, B(missing column) > 1]}`; proposal `where: [A in {x}, C == 1, D(missing) == 2]`; after Accept the intent is `[A in {x, y}, C == 1, B > 1]`, `D` is nowhere, the dialog shows `y` and `B` under "Not in this dataset" |
| Levels above Ask | a `replace` whose `subset` differs from the applied one **always asks**, at every level: it changes which cells are shown here and the filter that travels to other datasets. Added to amendment 1's "never without the user" list | page test at "Change this view without asking" |
| `get_proposal`, the page's `result` | carries the `subset` record `{requested, applied, n, n_total}`, so the agent learns what was pruned, in numbers and conditions of its own document only | tool test |

**M4.** Guides may point at the subset dialog's controls by accessible name, Forget and Clear filter included: the user
clicks, sees the row go, and Reset recovers it before Apply.

## 4. Code to add

**`static/js/utils/subset-carry.js`** (M3, with its Node tests):

```js
/** The intent after the user accepted an agent's view whose carried subset is `pruned` (null: every cell). Null: leave the intent alone. */
export function intentAfterProposal(intent, pruned, dataset) {
    const applied = filterOf(pruned);
    if (!applied.where && !applied.balance) return null;
    const kept = cleanIntent(intent);
    const where = cleanWhere(mergeDormant(applied.where, dormantOf(kept.where, dataset)));
    const out = {};
    if (kept.size !== undefined) out.size = kept.size;          // the size stays the user's, as intentAfterView
    if (where) out.where = where;
    if (applied.balance) out.balance = applied.balance;         // F4: balance follows 0.9.2's view rule
    return out;
}
```

`dataset` is `dormantOf`'s `{has, levels}`. No other function of the module changes.

**`annzarro/agent/filter_intent.py`** (M1 fix lane): `dormant_of(where, has, levels) -> list`, a line-for-line port of
`dormantOf` (`TEXT_OPS`, `isGroup`, `columnsOf` included). `levels(col)` returns the complete set of level texts, or
`None` when the facts do not hold every level (then values count as present, the JS rule). A value is compared as the
JS `String(v)` gives it: `1` and `1.0` are `"1"`, `true` is `"true"`; the vectors pin this. `has` answers true for
`_index` on both sides: it is in every dataset and the server applies it, so it is never dormant, although the
dialog offers no such column (settled 2026-12-11, M2-CONTRACT 3c item 3; the page's `findDormant` changes).
Python needs no `merge_dormant`: the server never holds an intent (R1).

**Shared vectors** (the `layout_form.py` pattern): `annzarro/tests/js/filter-intent-vectors.test.mjs` computes
`{name, where, columns, levels, dormant}` from `dormantOf` and, once it exists, `{intent, pruned, after}` from
`intentAfterProposal`, and compares with `annzarro/tests/data/filter_intent_vectors.json` (`UPDATE_VECTORS=1` rewrites);
`annzarro/tests/agent/test_filter_intent.py` runs `dormant_of` over the same file. Cases, at least: empty and absent
`where`; a missing column; a group (`any`, nested `all`) naming one missing column; a group with all columns present;
`in` with some values gone; `not_in` with all gone; levels unknown; a numeric and a string operator on a present column;
number values against text levels (`1`, `1.0`, `1.5`); two conditions on one column and operator; a column present with
an empty level set.

## 5. Finding codes

| Code | Level | Tier | Means | The agent should |
|---|---|---|---|---|
| `subset_not_in_dataset` | W | 2 | a condition or `balance` of the set's subset names a column this dataset lacks. Opened as a link, none of the subset applies here and the default is shown; in a proposal the condition is left out | fix the name (`hint`), or drop the condition |
| `subset_values_not_in_dataset` | N | 2 | values of an `in` / `not_in` this dataset's column lacks; they select nothing here | check the spelling against `describe` |
| `subset_sets_filter` | N | 2 | the set carries a filter; opening it changes which cells every panel shows and the filter the user carries | leave `subset` out unless that is the point; say so in `description` |
| `subset_ignored_in_add` | N | propose | an `add` proposal does not change the cells shown | drop `subset`, or propose a `replace` |
| `subset_not_applied` | W | render | the drawing shows other cells than the set asked for (`subset.requested` against `subset.applied`) | do not describe the image as filtered |

`field_missing` no longer fires for the subset; it stays an error for panel data references. Messages carry no
dataset text (column and values only in `value`), as every finding.

## 6. For QUESTIONS.md (main's contract; conservative option taken meanwhile)

- **Q-FI-1. Should opening any link or set keep the user's dormant parts, as proposals will (R3)?** Today
  `intentAfterView` replaces them (F3). Changing it changes 0.9.2 behaviour on `main`, which is the laptop's to decide.
  Meanwhile: unchanged, and the card says "replaced by this view's filter". Recommended: yes, by having
  `intentAfterView` take the dataset and merge as `intentAfterProposal` does.
- **Q-FI-2. Should a view's subset be applied as a carried spec (pruned, with the loss sentences) rather than all or
  nothing (F3)?** Meanwhile: unchanged for links and sets; `check` warns; proposals use the carry path (R4).
  Recommended: yes.
- **Q-FI-3. A dormant balance column (F4).** Not designed here; if `main` adds it, `intentAfterProposal` follows through
  the shared helpers.

## 7. Work packages

1. **M1 fix lane** (one implementer, about 1 day): `filter_intent.py`, the vectors, tier 2 codes and `effective`,
   `--write` and hand-off round-trip tests, the `subset` record and `subset_not_applied` in `run()` / `check --render`,
   `view-diff.js` rows, agents page and schema text.
2. **M2**, inside the lanes that own the files: page lane `PUT view` `dormant`; server-core `get_view` and the tool text;
   drawing lane the stage-mode intent switch and its test (this one is a correctness bug without it: do it first).
3. **M3**: `intentAfterProposal`, the carry path in Preview, Keep / Accept, the level rule.
