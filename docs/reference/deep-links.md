# Deep links

A deep link is one URL that opens a dataset with a given focus and arrangement of panels. Share
link in the header produces one; you can also build them by hand or from a script. This page
specifies the grammar, gives a minimal working example, and records why it is shaped this way,
so the next contributor extends it without forking a second serialization. For how to use links
in the app, see {doc}`../user-guide/share-links`.

## Grammar

```text
?dataset_path=<path>#view=<payload>             what Share link emits
?dataset_path=<path>&view=<base64url(JSON)>     legacy, still accepted
```

`dataset_path` (required, query)
: The dataset to open, URL-encoded. A bare `?dataset_path=…` with no `view` opens the dataset
  into the Welcome tile.

`view` (optional, fragment)
: The serialized `view` object. `<payload>` is either
  - `z1.<base64url(deflate-raw(UTF-8 JSON))>`: compressed; `z1.` is the codec marker (`.` never
    occurs in base64url, so it is unambiguous), or
  - `<base64url(UTF-8 JSON)>`: uncompressed, the original format.

  base64url is RFC 4648 §5: `-` and `_` for `+` and `/`, no padding. If a URL carries `view` in
  both places, the fragment wins.

## Minimal example

One Cell Plot on the UMAP, coloured by the fold change of the focused gene S100a9. Built in
Python and opened in Chromium against the demonstration store; the app fetched exactly the two
`X_umap` axes and the one layer column (`cols=2551`):

```python
import base64, json, urllib.parse

view = {
    "v": 1,
    "constants": {"focusedGene": "S100a9"},
    "layout": {
        "v": 1,
        "hierarchy": [{"type": "tile", "id": "cell-plot-fc", "controlsVisible": False}],
        "controlState": {"cell-plot-fc": False},
        "panelConfigs": {"cell-plot-fc": {
            "id": "cell-plot-fc",
            "title": "S100a9 fold change",
            "x": {"type": "obsm", "key": "X_umap", "column": "0"},
            "y": {"type": "obsm", "key": "X_umap", "column": "1"},
            "color": {"type": "layer", "key": "kompot_de_Young_to_Old_fold_change",
                      "column": "S100a9"},
        }},
    },
}
payload = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
store = "/data/datasets/bm_aging_annzarro.zarr"
print(f"http://localhost:8000/?dataset_path={urllib.parse.quote(store)}#view={payload}")
```

This is the uncompressed form, which every build reads; the URL is 677 characters. Settings a
config leaves out take their defaults. The docs' screenshot views are in `docs/_tools/views/`.

(deep-links-protocol-views)=
### The paper's five protocol views

The paper's protocol views of `bm_aging_annzarro.zarr` are complete examples with two or three panels,
colour scales, a lock and a table filter (`*.view.json` in {repro-tree}`data_prep/demo_panelsets` of the
{ref}`companion repository <paper-companion>`; the panel set files below are all you need). Each link is ready for a local server with `bm_aging_annzarro.zarr` in
its data directory ({ref}`tut-start-links` says what to change otherwise); the panel set file loads
the same view with **Load panel set** > **Upload file** (**Open file…** in the desktop app). Each of the five is built step by step in the tutorial named for it on {doc}`../paper/procedure`.

::::{dropdown} A: five-step diffusion walk and the kernel row of the focused cell
```{literalinclude} ../_static/panelsets/protocol/protocol-A-kernel-walk.url.txt
:language: text
```
{download}`protocol-A-kernel-walk.json <../_static/panelsets/protocol/protocol-A-kernel-walk.json>`
::::

::::{dropdown} B: volcano coloured by H2-Q7's Spearman rows (smoothed, fold change)
```{literalinclude} ../_static/panelsets/protocol/protocol-B-volcano-spearman.url.txt
:language: text
```
{download}`protocol-B-volcano-spearman.json <../_static/panelsets/protocol/protocol-B-volcano-spearman.json>`
::::

::::{dropdown} C: the focused gene's fold change, Young and Old smoothed expression on one locked range
```{literalinclude} ../_static/panelsets/protocol/protocol-C-foldchange-umap.url.txt
:language: text
```
{download}`protocol-C-foldchange-umap.json <../_static/panelsets/protocol/protocol-C-foldchange-umap.json>`
::::

::::{dropdown} D: fold-change rows of a locked HSC against the focused cell, coloured by a varp row
```{literalinclude} ../_static/panelsets/protocol/protocol-D-locked-vs-focused-cell.url.txt
:language: text
```
{download}`protocol-D-locked-vs-focused-cell.json <../_static/panelsets/protocol/protocol-D-locked-vs-focused-cell.json>`
::::

::::{dropdown} E: HSCs with a DA z-score above 2, masking a UMAP
```{literalinclude} ../_static/panelsets/protocol/protocol-E-table-filter.url.txt
:language: text
```
{download}`protocol-E-table-filter.json <../_static/panelsets/protocol/protocol-E-table-filter.json>`
::::

`docs/_tools/start_links.py` imports them from the {ref}`companion repository <paper-companion>`, writes every link of the
docs from its panel set file, and opens each one in a headless browser.

## The `view` object

```text
{
  "v": 1,                          // schema version (always present after normalize)

  "constants": {                   // global focus state, all optional
    "focusedGene":  "GeneA",
    "focusedCell":  "cell-123",
    "taxonomyId":   "tax-1",
    "cellRows":     { "cell-123": 4711 }   // dataset rows of the focused and locked cells, a hint
  },

  // the store it was saved on, optional (v0.4.1 on; see "Store and version" below)
  "store": { "path": "bm_aging_annzarro.zarr", "abs": "/data/bm_aging_annzarro.zarr", "name": "bm_aging_annzarro.zarr",
             "fp": { "v": 1, "n_obs": 8090, "n_var": 16285, "cells": "…", "genes": "…", "data": "…",
                     "meta": "…", "groups": { "obs": "…", … }, "fields": { "obs": [ … ], … } } },
  "annzarro": "0.4.1",             // the version that saved it

  // the cells every panel shows, optional (see "Cell subset" below)
  "subset": { "n": 100000, "seed": 0 },  // null: every cell; absent: server default; optional "part"

  // the session's default plot style, optional: only the keys that differ from the built-in look
  "sessionStyles": { "cell-plot": { "fontSize": 16, "showGrid": false } },   // and/or "gene-plot", "cell-gene", "cell-count", "cell-gene", "cell-count"

  // PREFERRED: a full layout tree
  "layout": {                      // exactly what PanelManager.saveLayout() emits
    "v": 1,
    "hierarchy":    [ <node>, … ], // forest of split/tile/selector nodes
    "controlState": { "<tileId>": true },   // per-panel controls visibility
    "panelConfigs": { "<tileId>": { … } }   // per-panel config (getConfig() shape)
  },

  // LEGACY / SHORTHAND: a flat panel list
  "panels": [                      // no split/size control; kept for back-compat
    { "type": "cell_plot", "config": { … }, "title": "My plot" }
  ]
}
```

A link carries **`layout` or `panels`** (or neither). If both are present, `layout` wins;
`panels` is the simple shorthand. `normalizeView` enforces this and stamps `v`.

`subset` names the cells every panel shows: `{n, seed, balance?, where?}`. `n` is the number
of cells, or `null` for every cell that passes `where`; `balance` is an obs column to sample
evenly across; `where` is a list of conditions on obs columns (see
`static/js/utils/subset.js`). The same spec always names the same cells, on any machine, and a
larger `n` only adds cells. A share link records the subset whenever one is shown, and
`null` when every cell of a dataset above the subset threshold is shown. A link without
`subset` opens on the server's default (a 100,000-cell subset above 200,000 cells, otherwise
every cell); a malformed one is dropped, so the link still opens. A hand-written link can ask
for a subset of an atlas directly, e.g. `"subset": {"n": 50000, "seed": 1, "balance": "batch"}`.

`subset.part` (0-based) picks one of the disjoint parts that the spec splits the cells into
({doc}`../user-guide/subsets`): `{"n": 100000, "seed": 0, "part": 2}` is the third part, shown
as "Part 3 of …". A link records the part it was made on; part 0 is written without the field,
so a link without `part`, including every link made before parts existed, opens on part 0 with
the same cells as before. A part past the last one is refused by the server (`400
part_out_of_range`) and the link opens on the dataset's default, with a notice.

`sessionStyles` is the session's default plot style ({ref}`the session default <session-default-style>`),
one entry per plot kind, with only the options whose value is not the built-in one. A panel config with
`"styleDefault": true` is a plot on Default: it takes the look of the session it opens in, and the
link's `sessionStyles` are made that session's default when the link opens, so it looks as the sender
saw it. A link with plots on Default and no `sessionStyles` ends the opener's default for the same
reason; a link with no plot on Default (every link made before this existed) leaves it alone.

`focusedCell` and `focusedGene` are names (`obs_names`, `var_names`), not indices. Cell names
may contain `#` (the demonstration data's do); inside the base64 payload that is harmless.

The focused cell is kept when the link's subset does not show it, for example a cell of part 1
in a link to part 3, or one its `where` filter leaves out: panels read its rows by dataset row
and the header says "not shown" ({doc}`../user-guide/focus-and-lock`). It is dropped only when
the dataset does not have the name (the panels then say so), or when the server is too old to
read a cell outside the subset (a notice says so).

`cellRows` maps the focused and locked cells to their dataset rows, where the app knew them when
the link was made. It is only a hint: on opening, the name at that row (`obs/_index`) is read
and must equal the key, or the hint is ignored. Names stay authoritative. The hint matters on
very large datasets: finding a cell the subset does not show by name needs the server's
dataset-wide name index, which takes 6.2 s to build at 50 million cells, and the hint replaces
that with a one-row read (0.07 s). On the 50-million-cell Tahoe store, a link to part 2 of
500 whose focused cell is in part 1 was restored in 13.4 s with the hint and 19.3 s without it,
from page load to the focused cell's panels drawn on a server that had not built its name index
yet. Links without the hint, including every link made before it existed, find the cell by name.

### Hierarchy nodes

```text
// a panel ("height": optional, top-level nodes only, px)
{ "type": "tile", "id": "cell-plot-1718000000000", "controlsVisible": true, "height": 1000 }

// the bottom "add a panel" selector (accepted at top level, always restored anyway)
{ "type": "selector" }

// a split of two or more children, horizontal or vertical
{
  "type": "split",
  "direction": "horizontal",       // "horizontal" = side by side; "vertical" = stacked
  "panes": [                       // one per child; the percentages sum to 100
    { "percentage": 60, "controlsVisible": true },
    { "percentage": 40, "controlsVisible": false }
  ],
  "children": [ <node>, <node>, … ]   // the panes in order (two or more)
}
```

A top-level tile or split may carry `"height": 760`, the height in px of its row (the panel and
its resize handle under it, as dragged). It is optional and only read on top-level nodes; a
node without it gets the default panel height. Either way a row is at most the visible tile
area less 5rem, so the "Create new panel" chooser below the last row stays in view. A
top-level `{"type": "selector"}` is accepted and ignored: every restored layout ends with
exactly one such chooser.

A child may itself be a split, to any depth, but in one **normal form**: a split never sits in a
split of its own direction (side by side panels are one split of three, not a split of two inside
a split of two), and a stacked split (`"vertical"`) is never a row of the page: a stack with
nothing beside it is rows. Loading puts older links, panel sets and autosaves in that form, with
the same arrangement: a nested same-direction split is flattened with its shares multiplied, and a
stacked row becomes rows that share its height. A chooser row (the empty "Add new panel" row a
stacked split of a full-width panel opens) is never saved.

A view is written with `"v": 2` only when it holds a split of three or more children; every other
view is written `"v": 1` and opens in 0.8.4 as well. 0.8.4 refuses a `"v": 2` view (it opens the
dataset only).

A tile's **panel type is encoded in its id prefix**: `cell-plot-1718…` is type `cell-plot`.
`panelTypeFromTileId` (in `deeplink.js`) is the single definition of that derivation, shared
with `restoreLayout`. To pre-register a cell plot in a split, give its tile node
`id: "cell-plot-<anything-unique>"` and put its settings under
`panelConfigs["cell-plot-<…>"]`. Registered panel types live in `Config.PANEL_TYPES`
(`cell-plot`, `gene-plot`, `cell-table`, `gene-table`, `gene-set`, `gene-signature`,
`cell-grouping`, `cell-gene`, `cell-count`; `gene-count` and `group-stat` are reserved names).

**Closed panels.** A `panelConfigs` entry whose id is not in the `hierarchy` has no tile: it
is restored as a closed panel, listed under the dataset bar's closed panels and ready to reopen with its
settings. Links and panel sets save every panel that was open or closed when they were made, whatever its type. A plot
filtered by a closed table says "Filter not applied yet" until the table is reopened.

### Panel configuration

`panelConfigs[id]` is the panel's `getConfig()` output. For plots, each of `x`, `y`, `z`
(or `null`) and `color` is a data reference:

| Field | Meaning |
|---|---|
| `type` | the slot: `obs`, `obsm`, `obsp`, `layer` (Cell Plot); `var`, `varm`, `varp`, `layer` (Gene Plot); `none` for constant colour |
| `key` | the key in that slot, e.g. `X_umap`, `diffusion_distance`, `kompot_de_Young_to_Old_fold_change` |
| `column` | for obsm/varm the column; for obsp, varp and layer the row or column name, which follows the focused cell or gene |
| `locked` | `true` pins `column`: the axis keeps that cell or gene instead of following the focus |

A link that names no `focusedGene` (or `focusedCell`) takes it from the first unlocked column that names one; other unlocked columns
follow that focus, so lock them to draw two different genes.

Cell and Gene Plots also store `viewport2D` and `viewport3D` (the zoom and pan of a 2D plot,
the camera of a 3D one: Back and Forward steps restore them), `equalAspect` (a new Cell Plot opens with it on) and
`heightLimits` (the 3D bars' range, Cell-Gene Plot). A table's search box stores its toggles as `searchText`,
`searchRegex`, `searchSmart` and `searchCaseInsensitive`.

Other fields (`pointSize`, `pointOpacity`, `colorScale`, `colorReversed`, `hoverInfo`,
`highlightFocusedCell`, `tableFilter`, ...) are whatever the panel saved; copy them from a link
the app produced rather than writing them from scratch. A plot config without `pointSize` or
`pointOpacity` gets automatic values that follow the number of points drawn (in a zoomed 2D
view, the points in view) per plot area; one with them keeps
them (`autoPointSize: true` / `autoPointOpacity: true` mark a saved value as automatic).

A Gene Set Analysis panel (`gene-set-…`) saves its settings and nothing derived from the
data: never the genes or a result.

| Field | Meaning |
|---|---|
| `tableFilter` | id of the source Gene Table, or `none`; remapped with the table's id like a plot's |
| `idColumn` | the `var` column whose values are sent and linked; `_index` for the var index; `auto` (default) finds one (`gene_id`, `gene_ids`, `gene_name`, `symbol`, ...) |
| `idType` | how those values are read: `auto` (default, from the values), `symbol`, `ensembl` or `entrez` |
| `consent` | optional `{selection, hosts}`: the services agreed to for the selection whose gene-id hash is `selection`; applies to that selection only (see the user guide's Consent) |
| `autoUpdate` | `true`: refresh when the table changes (from the first Run after opening) |
| `sections` | `{<section id>: {visible, params}}`; params at their default are left out; ids this build does not know are kept |
| `sectionOrder` | section ids in the order shown; `links` is the Links section |
| `links` | `{columns, listOpen}`: the resources of the Links list (`null`: the species' default), and whether the list is open |

Section ids: `mygene-card`, `string-enrichment`, `gprofiler-gost`, `string-network`,
`mygene-mapping`, `string-partners`, `hpa`, `enrichr`, `reactome`, `links`. The species is
not a panel field: it is `constants.taxonomyId`.

### The four panels new in 0.8.0

Each stores exactly what its normaliser keeps (a field at its default is left out, an unknown
field is kept, an invalid one is replaced by its default so that a hand-edited link still opens). Every one also
has `title` and, when the controls were hidden, `controlsVisible`. Copy a link the app made rather than writing
these from scratch.

**Gene Signature** (`gene-signature-…`): the recipe the score route takes.

| Field | Meaning |
|---|---|
| `genes`, `down` | the up and the down genes, sorted by code point, no duplicates; a gene in both lists counts as an up gene |
| `method` | `zscore_mean` (default), `mean`, `sum`, `control_adjusted`, `fraction_of_genes` (shown as **Fraction of genes**; `detected` is accepted as an older name) or `fraction_of_total` |
| `input` | the layer the score is read from (`X` by default) |
| `clip`, `seed`, `bins`, `controls`, `detect_above` | the method's parameters (**Methods ▾**); `clip` is `null` for no clip |
| `down_weight` | `gene` (default, left out) or `side` |
| `directions` | `true` while the panel's **Up/Down** switch is on (absent when off) |
| `version` | the recipe version, `1` |

**Cell Grouping** (`cell-grouping-…`): the factors and how they are cut.

| Field | Meaning |
|---|---|
| `partitionings` | the factors: each `{source, levels?, rest?, labels?, binning?, colors?}`, a source being `{type, key, column?, layer?}` |
| `separator`, `small` | the separator of a combined group's name; `{threshold, mode}` for the small-groups rule |
| `detect_above` | the **Expressed above** value of **Methods ▾**, in data units (absent at 0) |
| `colors`, `groupOverrides` | a palette for the groups, and per-group `{name, label, color}` overrides |
| `version` | `1` |

**Cell-Gene Plot** (`cell-gene-…`).

| Field | Meaning |
|---|---|
| `mode` | `dots` (default) or `heatmap` |
| `cellAxis` | the groups on the other axis: `{type: "obs", key}` or `{type: "cell-group", key: <grouping panel id>}`, with the plot's remembered choice of groups: `unticked: [<group id>, …]` and `ticked: [<group id>, …]` (a group is in at most one; the ids are level ids such as `c:T cell`) and `fixed: true` when groups in neither list start unticked instead of ticked (absent: all drawn). A `levels` list alone reads as `ticked` with `fixed: true` |
| `sections` | the entries of the list, each `{source: <signature or gene table id>, rows: "genes", "set" or "both", title?}` (`set` is **One row**, `both` is **Split**: the genes then one row, one entry) or `{gene: <gene name>}`, a single gene on a row of its own |
| `color`, `size`, `height` | each a statistic `{stat, layer?, detect_above?}`; `height` (the 3D bars) absent means **Same as Color** |
| `scale`, `swap` | **Scale** (`var`, `group`, `z_groups`, `z_pooled`) and **Swap axes**, left out at their defaults |
| `view`, `camera`, `labels3d` | `"3d"` and the 3D camera and label placement |
| `cluster` | the clustering settings, with `cluster.dendrograms` `{genes, groups}` |
| style fields | `colorScale`, `reverse`, `limits`, `center`, `printValues`, `heightLimits`, `valueScale` (`log` for a Box's value axis), `valueRef` (a Box's reference line), `printMedians`, `dotScale`, `dotSmallest`, `dotOpacity`, `gap`, `sectionTitles`, `labels`, `titles`, `legend`, `totals`, `sortGroups` |

**Cell Count Plot** (`cell-count-…`).

| Field | Meaning |
|---|---|
| `mode` | `bar` (default), `histogram`, `hist2d`, `density`, `density2d`, `pie`, `heatmap`, `venn` or `upset` |
| `x`, `y`, `split` | the inputs, each a factor as in a grouping: `{source, binning?, levels?, ...}` |
| `sets` | the sets of a Venn or an UpSet |
| `value`, `measure` | what a bar shows (`{kind: "count" or "share" or "measure" or "top_level"}`) and the measure of a Height |
| `arrangement`, `binSpacing`, `color` | stacked, side by side, overlaid or filled; the spacing of bins; the colouring |
| `view`, `height`, `camera` | `"3d"`, the bars' height, and the 3D camera |

A saved panel set or link of a newer version than the build reads is kept as it is and reported, not rewritten.

## Why the fragment, and why compressed

In the query string the view is part of the HTTP request line, which gunicorn caps at 4,094
bytes by default; a link with two fully configured panels (about 4.7 KB) failed with "Request Line is too
large". The fragment is never sent to the server, so there is no size limit on it and the view does not
land in access logs; the server only needs `dataset_path`. Share link notes a link over 8,000 characters ("This link is long
(N characters) and chat or email programs may cut it"), since mail and chat programs cut long lines: a large gene list is shared
reliably as a saved panel set. The page notes a link over 8,000 characters ("This link is long
(N characters) and chat or email programs may cut it"): a large gene list is shared reliably as a saved panel set. Deflate shrinks a typical two-panel
view 4-6× (e.g. 4.5 KB to 1.2 KB), which keeps links pasteable. A runtime without
`CompressionStream('deflate-raw')` (Node < 21.2, very old browsers) emits the uncompressed form
instead, which every build can read.

**Legacy links keep working.** The uncompressed `?view=` query form is what DoLiMap emits and
what older shared links contain; it is decoded the same way and is permanently
supported. Producers that build links by hand may keep emitting it (or move the same payload
into `#view=`); only links with large layouts need the compressed fragment form.

Because only the fragment differs between two share links for the same dataset, opening one in
a tab already showing the other would be in-page navigation; the app listens for `hashchange`
and reloads so the new view is applied.

The app also writes the current view back into the address (`syncedLocation` in the same
module, applied with `history.replaceState` about 600 ms after the view stops changing, never
during a dataset load): `#view=` is replaced, `dataset_path` follows the store, other query
parameters are kept, and the legacy `?view=` is dropped. With no panel open the `view` is
removed, which is the clean link: `?dataset_path=` alone opens the blank dashboard of that
dataset and ignores the browser's autosave. Writing the address fires no `hashchange`.

Encode, decode, normalize and the URL parse/build helpers live in
**`static/js/utils/deeplink.js`** (`encodeViewPayload`, `decodeViewPayload`,
`parseDeepLinkLocation`, `buildDeepLinkUrl`): a pure, isomorphic module imported by both the
browser entry point (`main.js`) and the Node guard (`annzarro/tests/js/deeplink.test.mjs`, run
with `node --test annzarro/tests/js/deeplink.test.mjs` or via the pytest wrapper
`annzarro/tests/js/test_js_suites.py`). There is exactly one encoder and one decoder; the
browser and the tests cannot drift.

## Why one serialization, not two

The layout manager already serializes a split/size/panel hierarchy: `buildLayoutHierarchy` /
`rebuildLayoutFromHierarchy` (`static/js/layout-manager.js`) and `saveLayout` / `restoreLayout`
(`static/js/panel-manager.js`). Before deep links those functions were defined but had no live
consumer. The deep link adopts that exact tree as its `layout` key:

- **One source of truth.** "Save current layout as a shareable link" (`App.buildShareView`,
  behind Share link) and "open link, reconstruct layout" (`_applyDeepLink` →
  `PanelManager.restoreLayout`) are the same serialization read forwards and backwards. Any
  layout the app can build is expressible as a link, and any valid link reconstructs a layout
  the app could have built.
- **No parallel re-implementation.** `_applyDeepLink` does not walk the tree itself; it hands
  `view.layout` to `restoreLayout`, the same path a session restore uses. New panel types, split
  behaviours and layout-manager fixes reach deep links for free.
- **`saveLayout` emits `panelConfigs`.** `restoreLayout` already read `layout.panelConfigs[id]`
  when re-instantiating a panel; `saveLayout` produces it (each panel's `getConfig()` plus its
  id), so a serialized layout reopens with real settings, not defaults.

## Store and version

`store.path` is the store relative to the data directory when it is inside it (and then also the
link's `dataset_path`), else its absolute path; `abs` is the absolute path where the view was
saved, a hint tried last. A link copied with Share link carries neither `abs` nor an absolute path (0.8.3 on): a store outside the
data directory goes by its file name, found again in the opener's Recent list when its fingerprint matches (the address bar keeps the
full view, which a refresh needs). `fp` is the fingerprint from `GET /api/v1/data/fingerprint`
(`annzarro/core/fingerprint.py`): `n_obs`, `n_var`, and `cells`, `genes`, `data` (digests of the
cell and gene names by content, so independent of chunking, compression and zarr against h5ad)
say which cells and genes the store has; `meta` (every metadata document), `groups` (one short
digest per top-level group) and `fields` (the member names of obs, var, obsm, varm, obsp, varp,
layers, uns) say which fields. `cells`, `genes` and `data` are missing when the view was saved
before a large store's names were hashed. `annzarro` is the version that saved the view. How a
view uses them on opening is in {doc}`../user-guide/reproducing`; the comparison is
`static/js/utils/view-store.js`. Views without them (made before v0.4.1) open without that comparison.

## Versioning and compatibility

- `v` is stamped on every normalized `view` and on every `saveLayout` output (2 only for a split of three or
  more, 1 otherwise: `viewVersion` in `utils/layout-tree.js`). Bump it on a
  breaking change to the tree shape, and teach `normalizeView` to migrate older values.
- `normalizeView` never throws on a structurally odd link. A malformed or empty/selector-only
  `layout` degrades to the Welcome tile rather than hanging the boot; the spinner-suppression
  invariant is guarded by `annzarro/tests/static/test_deeplink_no_spinner_hang.py`.
- The flat `panels: []` form is permanently supported as the legacy shorthand.
- A view of a format newer than this version's (`v` above `VIEW_SCHEMA_VERSION`) and a payload with an unknown codec (`z2.`) are
  not applied: the dataset opens with "This link needs a newer AnnZarro", and Open link… refuses them in its preview.
  A view saved by a newer *version* of the same format opens, with a notice.

## Boot invariants (do not regress)

A deep link is parsed *before* `PanelManager.init`, so the autosave-restore spinner is
suppressed for the deep-link case, and `ensureWelcomeFallback()` runs after apply, so an empty
or failed restore drops back to the Welcome tile instead of spinning forever. See
`annzarro/tests/static/test_deeplink_no_spinner_hang.py`.

## Open link…: what is read, and the limits

Pasted into **Open link…** a link is text: `dataset_path` (query) and the payload (`#view=`, or the legacy `?view=`) are read; the
scheme, user, host, port and path (a proxy's base path) and every other parameter are ignored, so the link opens on the
current server. A tail (`?dataset_path=…#view=…`) or a bare payload (`z1.…`) is accepted too, and a text starting with `{` is a panel set.

- The pasted text is at most 1,000,000 characters, a pasted panel set at most 8 MB, and a view inflates to at most 8 MB; the inflation is cut off while it
  streams, in the address bar as well.
- A link that opens more than 24 panels lists them closed, as loading a panel set does.
- Every request goes to the current origin, the same requests as opening a dataset by hand.

## Limits of a link

A link refers to the dataset by its name in the data directory (an absolute path for a store
outside it) and records the store's fingerprint, so it reproduces a view on any server with the
same store and the same AnnZarro version ({doc}`../user-guide/reproducing`). The server logs
`dataset_path` (it is in the query string) but never sees the view.
