# What a plot shows, as a specification an agent can rebuild (design for 0.10.0, M3b)

Fable design agent, 2026-12-15. Source: the operator's requirement of 2026-12-15 and its addition (section 5). Read at
`949b2b42f`; five read-only surveys mapped the panel code, and I re-read a sample of their lines (section 8). Two
characterization tests were written and run (section 5); nothing else was run. No product code is changed here.

**Changed 2026-12-15 (Q27 design pass, read at `1931a4a43`).** The operator answered Q27: the numbers the data decides
must be in the specification. Section 11 is that design; decision 2, the rows *Permission*, *Values* and *A loading panel*
of section 2, the `steps` of section 3, tests 7 to 11 and the effort of section 9 changed with it and are marked
"(Q27)". Four read-only surveys mapped the numbers; lines marked * in section 11 were re-read by me.

**Changed 2026-12-15 (the amendments `design-0100-one-source.md` section 11 owes; made in the M3b planning pass, read at
`bcce45b2b`).** The rule registry, the aspects, the key table of test 3, the registry checks of test 6, the code
locations of section 8 and the form of a number's declaration (11.6) are now the one-source design's. Each changed
place is marked "(one-source 11)"; where that design's other sections change a row here, the mark names the section.
Nothing an agent reads in an answer changes, except that the names of numbers are the registry's (11.4). The lanes,
their order and their briefs are in `M3B-PLAN.md`; two changes that plan itself makes (the reference functions as a
package, section 6; a per-cell array of the tolerance class, 11.3) are marked "(M3B-PLAN)".

**The requirement.** An agent must learn what a plot shows well enough to draw an equivalent one in any language, with any
look: the logic and the math, also across panels that feed each other.

## 1. Decisions in ten lines

1. One new read tool, **`plot_spec`**, beside `check_panel_set`: for a panel set, or one panel of it with everything it
   is computed from, it returns a language-neutral specification. `annzarro panel-sets spec` and
   `annzarro.agent.plot_spec` are the same function (as every `/mcp` tool is a thin layer over `annzarro.agent`).
2. (Q27) The specification is built **from the document and the dataset, in Python, with no browser**. Every
   data-dependent value is a rule ("the least finite colour value of the drawn cells") **and its number**. The rules
   need no scope; the numbers need the grant's Values scope and are computed by the server (section 11). A few numbers
   exist only in a page (they depend on pixels or on page-only code): the page that drew them reports them.
3. The unit of dependency is an **element: one aspect of one panel** (a table's filter, a grouping's groups, a plot's
   colour). The element graph is acyclic where the panel graph is not; the specification and the export walk it in
   topological order, and a panel may appear several times (section 5).
4. Each transform is a **rule** with an id and a version (`bin.equal_width@1`): its parameters, its math in words and
   formulae, and where the code computes it. Rules live in one registry; the specification only names them.
   (one-source 11) The registry is `static/js/panels/schema/rules.js`, beside the panel descriptors; Python reads its
   generated copy, `static/js/panels/page-facts.json`, through `annzarro/agent/facts.py`, and holds no list of rules.
   A rule of a menu method takes its words from the page's own method definitions (one-source 5.1, Q41).
5. The **export** is a Python script generated from the same specification: `anndata`, `numpy`, `matplotlib`, nothing of
   AnnZarro. A panel whose every rule has a reference function gets running code; any other gets pseudocode (section 6).
6. **Numbers, not pixels.** The test rule: the exported script reproduces the numbers the product computes (section 7).
7. Look is kept apart from data: `look` carries the resolved settings (palette, sizes, fonts) for the agent to keep or
   replace. Nothing in `data` depends on the window.
8. Off means absent: without `agent.connections` there is no tool, as for every `/mcp` tool. Permission: read.
9. Today's two loop checks disagree in both directions (section 5); making `check` follow the element graph is Q26.
10. About 12 agent-days (chosen estimate; section 9).

## 2. The tool

`plot_spec(dataset, set?, panel?, format?)`. `dataset` and `set` are `check_panel_set`'s (a document, the name of a
stored set, none for the default; never a path or address; `tools.resolve_set`). The user's open view is specified by
passing `{"view": get_view().view}`: no second way in. `panel` narrows the answer to that panel and its ancestors in the
element graph. `format` is `"spec"` (default) or `"python"`.

| Point | Rule | Reason |
|---|---|---|
| Order of work | Tiers 0 to 2 of `check` run first; their findings are returned in `findings` | one validator; a specification of a broken set must say where it is broken |
| Budget | `work` (12 a minute), with `check_panel_set` (`limits.BUDGETS`) | it reads the same metadata and costs about the same |
| Permission | an allowed, unpaused grant with the dataset in scope; no level above read; no scope for the rules | they are the document's own content and fixed rule texts |
| Values (Q27) | read only for a grant with the Values scope of that dataset, where `agent.values` is on (`datasets.values_allowed`). Without it every number is `null` and `numbers.status` is `"not_allowed"`: the answer is the rules alone | invariant: no data values without a permission (HANDOVER 4); Values is that permission (section 11.3) |
| Size | answer at most 256 KiB, Python text at most 128 KiB (chosen). Over it: `graph`, `order` and one line per panel are returned with `truncated: true`, and the agent asks per `panel` | fits one tool result; a whole set of 24 panels may not |
| Dataset text | column, gene and level names appear only as JSON values, cut and cleaned by `describe.label` | as every tool (M2-CONTRACT 3h item 6) |
| A missing source | the node is `status: "unresolved"` with the `check` finding's code; every node computed from it is `"blocked"` with `blocked_by`; the rest is complete | one bad reference must not hide the other panels |
| A loop | section 5: the nodes on it are `"cyclic"`, listed in `cycles`; descendants are `"blocked"` | reported, never an endless walk |
| A value chosen at open | a key the page fills from the dataset when absent (default axes, Equal aspect; view-diff class K4) is `{"decided": "at_open"}` and a finding `decided_at_open` says to write the key or read the open view | the document does not hold the answer; guessing would be a second model of the page. (one-source 4) Which keys these are is the key's `filledAtOpen` in its descriptor, not a list in the builder |
| A loading panel (Q27) | changes no rule and no server number. A number only a page holds is `null` with `why: "loading"` until that page has settled | the server computes from the configuration; only page-held numbers wait (section 11.2) |
| State no document holds | listed per node in `not_captured`: a table's sort order, an open table's live search text, the snapshot of a Gene Set run, a focused cell or gene behind an unlocked reference (the view's `constants` hold it at capture time) | the agent must know what the user saw that the set cannot say. (one-source 4, appendix row P6) The list is the type's `notCaptured: [{what, why}]` in its descriptor; the builder copies it |
| Audit | one activity line, "specified the plots of a panel set of …" | as `check_panel_set` |
| Off | absent with `agent.connections` off; the off-means-absent test lists the tool | HANDOVER section 3 |

## 3. The specification (format version 1)

```json
{"spec": "annzarro.plot-spec", "version": "1.0", "annzarro": "0.10.0", "document_sha256": "…",
 "dataset": {"name": "liver", "n_obs": 8090, "n_var": 2000},
 "view": {"subset": {"rule": "subset.rank@1", "n": 100000, "seed": 0, "where": [], "balance": null, "default": true},
          "focus": {"gene": "CD3E", "cell": null}},
 "nodes": {"cell-plot-a#color": {"panel": "cell-plot-a", "aspect": "color", "status": "ok",
            "inputs": ["view#subset", "cell-plot-a#rows"],
            "source": {"slot": "layer", "key": "X", "column": "CD3E", "axis": "obs"},
            "steps": [{"rule": "color.log10@1", "floor": null}, {"rule": "color.domain@1", "min": null, "max": 4.2, "center": false}],
            "look": {"palette": "Viridis", "reversed": false, "nan": "rgba(200,200,200,1)"}, "not_captured": []}},
 "graph": [["view#subset", "cell-plot-a#rows", "rows"], ["cell-plot-a#rows", "cell-plot-a#color", "rows"]],
 "order": ["view#subset", "cell-plot-a#rows", "cell-plot-a#x", "cell-plot-a#y", "cell-plot-a#color", "cell-plot-a#draw"],
 "cycles": [], "rules": {"color.log10@1": {"math": "v > f ? log10(v) : log10(f); f = floor, else the least positive value", "code": "static/js/utils/array-stats.js#logColorValues"}},
 "findings": [], "truncated": false}
```

- **Selection is exact.** `view.subset` is the effective subset with the site's defaults written in (`default: true`
  when the document names none): the cells are the `n` eligible rows with the smallest
  `splitmix64(splitmix64(seed) ^ row)`, in dataset order (`annzarro/core/subset.py:19-25, 325-337`). `where` and
  `balance` are the view's, in `subset`'s own grammar. Every node says which rows it reads: `view#subset`, then its own
  mask or filter.
- **A source** is `{slot, key, column?, axis}` for the store (`obs`, `var`, `obsm`, `varm`, `obsp`, `varp`, `layer`,
  `X`), or `{node}` for another element. A matrix read by gene says whether the name is locked or follows the focus.
- **Steps** are the transforms in the order the code applies them, each a rule with its parameters resolved from the
  opened form: the configuration with the schema's defaults filled (`panel-schema.json`), so an omitted key is as
  explicit as a written one. A parameter the data decides is `null` in `steps` and the rule says how it is decided;
  its number is in the node's `numbers` (Q27, section 11.4), so `steps` is the same with and without the Values scope.
- **`choice`** (on a node that reads a grouping through a source): the levels the plot itself keeps of that grouping, as
  `{ticked, unticked, fixed, levels}` (only the keys the document sets). The page narrows the groups to them; the values
  are level ids, which are document content.
- **`settings`** (on a node): the configuration values of the node that no step reads, keyed by their normalised name. A
  statistic the builder could not match to a step (for example Cell-Gene `color.stat`) is kept here, so it is not lost.
  `settings.hiddenLevels` (a mask node) lists the levels the Color row hides, as text ids; it is part of the spec for every
  reader, absent when the row hides none. A score node keeps `settings.offered`, the older link's list of offered methods,
  and its steps' `input` is the layer the page reads from the stored pair (`input`/`layers`, or for a gene table
  `scoreOptions`); a Gene Signature keeps these flat and a `scoreOptions` key on it is ignored, as the page does.
- **`keeps`** (on a `factor:value` node of a Cell Count): whether the page keeps the top_level value's factor. It is `false` when the
  stored source is not an object with a non-empty text `type` and a non-empty text `key` (the page then drops the value and
  colours the plain counts), and `true` otherwise, whatever the type names. The export reads it: a dropped factor is not an input
  of the counts, and a kept one the script cannot read is a named stop.
- **Encodings** are the aspects themselves: `x`, `y`, `z`, `color`, `size`, `facet` (`split`), `order` (levels, bars,
  draw order), each a node, joined by the panel's `draw` node, which lists them.
- **Colour scales** give domain (the rule, or the locked bounds in data units), range (the palette by name plus its
  stops), clipping (saturate, or drop under `hideOutliers`), centre, reversal, and the colour of a missing value.
  Categorical colours give the order of the levels and the source of the palette (`uns/<key>_colors` when long enough,
  else the named palette), never the level names' colours themselves unless the document writes them.
- **Rules** used by the answer are returned once, under `rules`. `code` is a path and a symbol, not a line: lines move.
  (one-source 11) Each entry is the registry's, copied from `page-facts.json`: `version`, `short` and `formula` (the
  page's words, for a menu method), `math`, `params`, `outputs`, `code` as `<path>#<symbol>`, and `reference` or
  `pseudocode`. The builder writes no rule text of its own.

**Versioning.** `version` is `MAJOR.MINOR`: a minor version adds keys, aspects or rules; a major one changes the meaning
of something an agent already reads. A rule's `@n` rises when its math changes, so a script written against
`bin.equal_width@1` can tell that the product has moved. (one-source 11) The registry is
`static/js/panels/schema/rules.js` (one-source 5.1), not a table in `annzarro/agent/plotspec/`: a rule's `version` is
written there, and the reference function's `@rule("bin.equal_width", 1)` in `annzarro/agent/plotspec/reference.py`
must carry the same number (one-source check 5). A change of math is one edit in two places, and the check names the
second.

## 4. Aspects and edges

A closed list per panel type. An element is `<panel id>#<aspect>`; `view#subset`, `view#focus.gene` and
`view#focus.cell` belong to no panel.

(one-source 11) **The home of this table is the descriptors.** Each type's descriptor carries `aspects: {<aspect>:
[rule ids, or {family}]}`: the aspects of the type, and for each the rules of its steps in the order the code applies
them (one-source 5.2). A key reaches its aspect through its `role` (a reference, a factor) or through the rule it names
(`rule`, `param`); an edge through a reference's `via` and a provider's `names` (one-source 4). The builder is generic
over these attributes. The table below is the design's statement of what the descriptors must say. Where an aspect
of this table is missing from a descriptor when M3b starts (the aspects another panel reads, `filter`, `score`,
`stat`, `groups`, `genes`, `column:<key>`, `factor:<i>`, `section:<i>`, are the likely ones), the graph lane adds it
to the descriptor, never to a table of its own (M3B-PLAN section 3). A step no attribute can express is a function in
the builder, in one allow-list that a test pins by count, starting at 0.

| Panel type | Aspects others read | Aspects of its own | Reads from other panels through |
|---|---|---|---|
| Cell Table, Gene Table | `filter` (rows passing), `score` (Gene Table: per-cell score of its genes), `stat` (Cell Table: per-gene moments of its cells) | `column:<key>`, `draw` | `columns[]` of type `cell-group`, `gene-score`, `group-stat`; a condition naming such a column makes `column:<key> -> filter` |
| Cell Grouping | `groups` (one code per cell), `stat` (per-gene moments per group), `look` (colours, order) | `factor:<i>` | `partitionings[].source` of type `table`, `gene-score`, `cell-group` |
| Gene Signature | `genes`, `score` | | nothing: its genes are written in the configuration |
| Cell Plot, Gene Plot | none | `rows`, `mask`, `x`, `y`, `z`, `color`, `hover`, `draw` | `tableFilter`; an axis or colour of type `cell-group`, `table`, `gene-score`, `group-stat`, `table-stat` |
| Cell Count | none | `factor:x`, `factor:y`, `factor:split`, `sets`, `measure`, `counts`, `values`, `draw` | the `source` of an input, set or measure |
| Cell-Gene | none | `axis`, `section:<i>`, `matrix`, `scale`, `order`, `draw` | `cellAxis`; `sections[].source` |
| Gene Set | none | `genes`, `run` | `tableFilter` |

An edge carries what flows: `rows`, `filter`, `groups`, `genes`, `score`, `stat`, or `look` (a plot restyled by its
grouping: in the graph, never in `data`).

## 5. The dependency graph: elements, not panels

**What the code does today** (the operator's question of 2026-12-15, answered from the code and pinned by tests).

| Check | Nodes | Edges | On a loop |
|---|---|---|---|
| `check` tier 0, `annzarro/agent/check.py:998-1036` | whole panels (`graph.setdefault(pid, set()).add(target)`, `:1016`) | every `panelRef` (`:425-429`) and every data reference of type `cell-group`, `table`, `gene-score` (`:458-459`, `_PANEL_SOURCES` `:471`). `group-stat` and `table-stat` are not followed; no filter condition is read | error `reference_loop` (`:1029`); a proposal with it is refused (`proposal_tools.py:106-109`) |
| The page, `static/js/utils/panel-references.js` `dependsOn` (`:175-182`) | whole panels, with one refinement by aspect: a table column that is shown and not filtered on is `via: 'source'` (`:347`) and is no edge (`:178`) | every declared reference of every type, `group-stat` and `table-stat` included | prevented at choice (`wouldLoop`, `:236`; menus in `cell-grouping/factors.js:142`, `set-plot-model.js:253`, `table-column.js:149`); a loaded loop computes nothing and shows "Circular references" (`findCycle`, `table-resolver.js:59`; `source-notices.js:281`) |

Plots, Cell Count, Cell-Gene and Gene Set are named by nothing, so a chain "plot A's selection feeds B feeds A's
colour" cannot be written today: there is no lasso selection and no reference to a plot. The chains through one panel
twice that can be written go through a **table**:

| Case | By elements | `check` | The page |
|---|---|---|---|
| D1: Cell Table A's rows make Grouping B; A shows B as a column | `A#filter -> B#groups -> A#column:B`, acyclic | **refused** as `B -> A -> B` | allowed, computed |
| D1 and A filters on that column | `A#column:B -> A#filter` closes it | refused, same finding | refused |
| D2: Gene Table A's score makes Grouping B; A shows B's statistic | `A#score -> B#groups -> B#stat -> A#column:B`, acyclic | allowed (`group-stat` is no edge) | allowed |
| D2 and A filters on that column | a true loop | **allowed: a miss** | refused |

So the granularity today is the panel. The page allows the acyclic chain through its one exception. `check` refuses it,
and with it an agent's proposal of a view the user can build by hand, and it misses a real loop. Pinned as they are by `annzarro/tests/agent/test_check_reference_chains.py` (5 tests) and
`annzarro/tests/js/reference-chains.test.mjs` (4 tests), commit `21480dabe`; neither changes product code.

**The design.** The specification builds the element graph of section 4 and nothing coarser.

- **Inside a panel** an edge exists only where the code computes one aspect from another: a table's `filter` from the
  columns its conditions name; a plot's `draw` from its encodings; a Cell Count's `values` from `counts`. A table's
  shown column feeds its `draw` and nothing else.
- **Order.** Kahn's algorithm; ties are broken by the document's panel order, then by the aspect order of section 4, so
  the same document always gives the same `order`. A panel appears once per aspect.
- **Cycles.** What cannot be ordered is returned in `cycles`, each as the list of elements on it; those nodes are
  `"cyclic"`, their descendants `"blocked"`, and everything else is specified. With today's reference kinds the element
  graph is acyclic exactly when the page's `findCycle` finds nothing; a property test over generated sets holds the two
  together, so a new reference kind that breaks the equivalence fails a test instead of drifting.

The D1 example, as the tool returns it (panel projection `A -> B -> A`; element order with A twice):

```text
view#subset ──rows──> cell-table-a#filter ──filter──> cell-grouping-b#groups ──groups──> cell-table-a#column:cell-grouping-b ──> cell-table-a#draw
order: view#subset, cell-table-a#filter, cell-grouping-b#factor:0, cell-grouping-b#groups, cell-table-a#column:cell-grouping-b, cell-table-a#draw
```

## 6. The export

`format: "python"` returns one script, generated from the specification and from nothing else.

- **Shape.** A header (versions, the document's hash, which nodes are code and which pseudocode); `DATASET = None`, which
  the user sets (the server's path is never written); `SPEC = json.loads("…")`; the reference functions the script
  needs, copied whole from `annzarro/agent/plotspec/reference.py`; then one block per node in `order`, each assigning
  `out["<node>"]`; then one plain `matplotlib` figure per `draw` node. `--numbers FILE` writes every `out` as JSON.
- **No string of a dataset or a document is ever written into code or a comment.** Names travel in the `SPEC` literal
  (written by `json.dumps`) and the code reads them by key. A column called `"); import os` is then data.
- **`reference.py`** imports `numpy` only, so the copy runs anywhere and reads as the definition: one function per rule
  (`subset_rank`, `bin_edges`, `bin_index`, `grid_counts`, `moments`, `gene_score`, `box_summary`, …). Where the
  product's math is Python (`annzarro/core/`), a test holds the two equal; where it is JavaScript, section 7's tests do.
  (one-source 11) A function's name is its rule's `reference` in `rules.js`, and it is marked
  `@rule("<id>", <version>)`; the names in this bullet are examples, the registry's are the names. A rule with
  `pseudocode` has no function. One function may serve several rules (a family's methods), with one marker for each.
  (M3B-PLAN) `reference.py` is the package `annzarro/agent/plotspec/reference/`, one module per family (`bins`,
  `stats`, `scores`, …), so that several lanes can write it at once. A module imports numpy and the standard library
  only (the server's `log` edges need `decimal`) and no other module of the package; the script carries a module
  whole, so a function may call helpers of its own module. Wherever this design says `reference.py`, read the package.
- **Which panel gets which.** A node is **code** when every rule it uses has a reference function and nothing it reads
  is pseudocode. Otherwise it is **pseudocode**: its steps as comments with each rule's `math`, and `out[...] = None`.
  The script still runs to its end, and every node computed from it is pseudocode too.

| Class | What | Why |
|---|---|---|
| Code, exact | Cell Plot and Gene Plot from store sources and from groupings, scores and table filters; the subset; binning (all five methods); Cell Grouping membership; Cell Count counts, shares and measures (bar, histogram, hist2d, heatmap, pie, sets); Cell-Gene matrix statistics and scalings; Gene Signature scores; box summaries; the swarm's sample | integer or closed-form arithmetic, seeded where random |
| Code, to a tolerance | density (Gaussian smoothing of a binned grid); z-scored sums over many cells | floating-point summation order differs between FFT and direct, and between one pass and many |
| Pseudocode | Gene Set Analysis (the statistics are an external service's; results change with its database); Venn area fitting; clustering order of a Cell-Gene plot; swarm offsets, automatic point size and opacity (they depend on pixels and go into `look` with their formula); a table's free-text search (DataTables' matching) | not AnnZarro's math, iterative layout, or dependent on the window |

Other languages are the agent's work: the rules are the contract, and Python is the proof that they suffice.

## 7. Tests

1. **The export reproduces the product's numbers.** For each case below, a test builds the specification, exports the
   script, runs it on the fixture store in a subprocess and compares `--numbers` with what the product computes: the
   server's own reply for server math (`cell_grid.compute`, `gene_score`, `subset` rows), and the drawn plot's arrays
   read in a browser test for page math (as `plot_parity.py` reads them). **Equal** means: integers, row lists, level
   orders and bin indices identical; floats identical after rounding to float32 where the page holds float32, else
   within 1e-9 relative (chosen); the "tolerance" class within 1e-6 (chosen).

   | Case | Must exercise |
   |---|---|
   | Embedding coloured by a gene | a subset smaller than the store with a seed; log colour with zeros; one locked bound; draw order |
   | Embedding masked by a table filter, coloured by a grouping | the mask against `removeNonTableEntries`; `hideNaN`; level order; more levels than the palette |
   | Histogram of a numeric column | `equal_width` with a value on an inner edge and one at the maximum; the zero bin; `outside: exclude`; NaN |
   | `equal_count` and `log` bins | merged equal edges; values at or below zero |
   | Bar with a split | shares on each base; `@other` and `@na`; a measure's mean, SD and fraction above a threshold |
   | A grouping of a binned and a categorical factor | mixed-radix codes; small groups collected; cells in no group |
   | Cell-Gene dots over a signature section | five moments; `z_groups` and `z_pooled`; a one-row section; a group turned off |
   | Signature score | `zscore_mean` with a clip, down genes on each rule, a gene with a non-finite value, `control_adjusted` with its seed |
   | Linked panels | table filter, grouping, plot and count plot in one set; and D1, where the table appears twice in `order` |

2. **Fail first, on the assertion.** Each case is written before its reference function and fails on the comparison,
   not on an import. Each also names one mutation of that function that must make it fail (`side="left"`, ddof 1, the
   last bin open, the wrong share base), which proves the fixture reaches the edge the rule is about.
3. **No key is left out.** (one-source 11) There is no table beside the builder. Every key says in its descriptor
   what it does to a plot: `plots: 'data'` with its rule, `'look'`, or `'none'` with `why` (this design's
   `not_plotted`); most keys get it from their kind. Two checks replace the table: one-source **check 3**
   (`key-plots-classed`, a Node test of the rules lane: a key in no class fails) and **check 7**
   (`spec-reads-every-key`, M3b's own, pytest: for each document of the docs corpus and every fixture view the
   specification builds, and every `data` key present in a configuration was read by the builder). So a new setting
   cannot change a plot without the specification knowing.
4. **Graph.** The cases of section 5; the property test against `findCycle`; a set of 24 panels orders in well under
   the tool's time; `order` is stable under a reordering of JSON keys.
5. **Tool.** Off means absent; out of scope, paused and unpaired are refused as for `check_panel_set`; a column name with
   quotes, newlines and code never appears outside a JSON value in either format; the size limits truncate as stated.
6. **Rule registry.** (one-source 11) These are one-source **check 4** (`rule-coverage`, Node, the rules lane: every
   method and every rule a key names is in `rules.js`, every data-decided parameter has an output, `code` resolves)
   and **check 5** (`rule-reference`, pytest, M3b's own: every rule has a `@rule` function of the same version or
   says `pseudocode`; every `@rule` function names a rule). M3b adds one assertion of its own: the builder emits no
   rule id that `facts.rule()` does not know.

7. **(Q27) Three equal numbers.** Test 1 gains a third party: for every case, the node's `numbers` in the
   specification, the export's `--numbers` and the product's number are equal under section 11.5's rule. Written
   before the evaluator; it fails on the comparison (the specification's number is `null`), not on a missing key.
8. **(Q27) The same request.** For each case with server math a browser test captures the bodies the page sends to
   `data/cell_groups`, `data/gene_score` and `data/subset`, and compares them with the bodies the evaluator builds from
   the same document, key by key (a table sent as a bitset is compared as its row list). Mutations: `edges_from`
   `'all'` for `'shown'`; the subset left out. (one-source 7, check 8) The Python builder is a port, so it is also
   bound by generated vectors: a Node test writes `annzarro/tests/data/request_vectors.json` from the page's own
   mappers, one configuration for each value of each enumeration they read, and a pytest holds the builder to it and
   asserts that coverage. The vectors need no browser and run on every L1; the browser capture stays as the proof
   that the mappers are what the page sends.
9. **(Q27) No number without the scope.** A fixture whose numbers are unmistakable (a bin of 7,919 cells, a maximum of
   1234.5) is specified in every combination of `agent.values` and the grant's scope. Unless both are on, neither
   number is anywhere in the answer's bytes in either format, every `value` is `null`, and no column is read (the
   reader is a spy). Mutation: the check moved after the computation.
10. **(Q27) The page's numbers and the difference.** A browser test opens each case, waits for `settled`, and compares
    the server's numbers with the drawn plot (`inspect().drawn`, `gd.data`) under 11.5: no `page_differs` finding. With
    the page's colour-domain rule mutated in the test the finding appears with both values. A panel held loading gives
    `why: "loading"` for its page numbers and whole server numbers.
11. **(Q27) Bounds.** A column of 300 levels lists 256 with `total` and `truncated`; a 64 by 64 grid is a summary with
    its hash; a per-cell array is never listed; a clock moved past the time budget marks the rest `why: "time"`; a
    second call while one computes is `busy`.

## 8. Where the math lives (read at `949b2b42f`)

`pm` = `static/js/panels/plot-utilities/plot-make.js`, `u/` = `static/js/utils/`, `core/` = `annzarro/core/`. S: computed
on the server; P: in the page. Lines marked * were re-read by me; the others are the surveys' and are "to verify" by
the implementer before a rule is written from them.

(one-source 11) **This table is a record of the survey, not a source.** Where the math lives is each rule's `code`
(`<path>#<symbol>`) in `rules.js`, which a check resolves, so a moved function fails a test where a line number here
would go stale. The table is kept as read at `949b2b42f` and is not maintained; a rule is written from the code, and
`M3B-PLAN.md` section 2 gives the entry points as re-read at `bcce45b2b`.

| Panel type | Transform | Math | Where |
|---|---|---|---|
| All | Subset | the `n` eligible rows with the smallest `splitmix64(splitmix64(seed) ^ row)`; default 100,000 of more than 200,000, seed 0 | S `core/subset.py:19-25*, 325-337*` |
| Cell Plot, Gene Plot | Sources and fetch | `{type, key, column}` over `obs`, `obsm`, `obsp`, `layer` (genes: `var`, `varm`, `varp`, `layer`), values as float32 | P `pm:521-793`; schema `schema/cell-plot.js:43-52, 85`, `schema/gene-plot.js:75-83` |
| | Dropped points | x, y or z missing; `hideNaN`; `hideOutliers` drops `v < cmin` or `v > cmax` | P `pm:2104-2107, 2192-2208, 2218-2229*` |
| | Table filter | passing rows drawn in full, the rest greyed below, or removed | P `pm:2334-2501` |
| | Log colour | `v > f ? log10(v) : log10(f)` | P `u/array-stats.js:121-133*` |
| | Colour domain | `colorMin ?? min`, `colorMax ?? max` of finite drawn values; centred: `±max(abs(v))` | P `pm:3373-3390*`; `plot-utilities/panel-ui-update.js:1001-1045` |
| | Categorical colours | `uns/<key>_colors` if long enough, else the named palette; over 64 levels by count rank mod 64 | P `u/categorical-colours.js:30-61`; S `core/categories.py:133-158` |
| | Draw order | stable ascending sort by `abs(v)` (centred) or by the clamped normalised value; missing first | P `pm:1943-1981*` |
| | Size, opacity (look) | functions of point count and plot area | P `u/point-style.js:66-123`, `u/auto-opacity.js:39-45` |
| | Large mode (over 1M cells; look) | every point; colour in 64 bins; no table filter | P `plot-utilities/large-plot.js:1100-1118` |
| Cell Count | Counts | dense count per level combination, mixed radix, first axis slowest | S `core/cell_grid.py:431-479` |
| | Shares | `count / total`, or `count / sum` over the base's level | P `u/count-plot-model.js:1070-1085*` |
| | Measures | from `[n, sum, sumsq, n_above, sum_above]`: mean, SD (ddof 0), fractions, z-score | S `core/group_features.py:7-16*`; P `u/count-plot-model.js:1094-1120` |
| | Density | range from the 0.001 and 0.999 quantiles padded by `3h`, `h = sigma * n^(-1/(d+4))`; Gaussian product kernel | S `core/cell_grid.py:402-420*`; P `u/kde.js:21-54, 163-166` |
| | Pie slices, sets, order | thin slices to `@other`; exclusive set regions; order by stored order or height | P `u/pie-slices.js:39-91`, `u/set-plot-model.js:278-349`, `u/count-plot-model.js:1156-1192` |
| Binning (Cell Count, Cell Grouping) | Edges | `equal_width`: `linspace(lo, hi, bins+1)`; `equal_count`: linear quantiles, equal edges merged; `log`; `manual`; `categories` | S `core/binning.py:381-415, 451-518` |
| | Index | `[lo, hi)`, the last bin closed: `searchsorted(ed[1:-1], v, side="right")`; outside clamped or excluded; non-finite has no bin | S `core/binning.py:671-673*, 766-812` |
| Cell Grouping | Membership | one level per factor; mixed-radix code; `@other`, `@na`, `@in`, `@out`; small groups kept, collected or hidden | S `core/cell_groups.py:906-921, 1031-1061, 1248-1286, 1594-1611` |
| | Order and colours (look) | the recipe's order rule; override, palette, `uns`, sequential for bins | P `u/grouping-order.js:6-125`, `u/grouping-colours.js:99-126` |
| Cell-Gene | Statistics | mean, fraction above, mean of expressing, SD (ddof 0), mean against the rest | P `u/cell-gene-model.js:169-243*` |
| | Scalings | min-max per row or group; z across groups; z from pooled moments | P `u/cell-gene-model.js:324-406` |
| | Dot size, colour range | `smallest + (largest - smallest) * clamp((v - lo) / (hi - lo))`; data range or `limits`, symmetric about `center` | P `cell-gene/draw.js:165-175, 397-401*` |
| | Boxes | linear quantiles; whiskers at 1.5 IQR; over cells exact, never a sample | P `u/box-summary.js:46-53*, 89-143`; S `core/group_boxes.py:243-374` |
| | Swarm sample | `default_rng([seed, crc32(group key)])`, without replacement | S `core/group_boxes_points.py:74-83*` |
| Gene Signature | Scores | `zscore_mean`: mean over genes of `clip((x - mu) / sd)`, mu and sd over all cells; mean; sum; fractions; `control_adjusted` with seeded controls; down genes by gene or by side | S `core/gene_score.py:2100-2106*, 1729-1765, 2358-2394` |
| Tables | Filter | DataTables SearchBuilder conditions in the page; the passing row indices | P `table-utilities/table-data.js:989-1014, 1355-1364` |
| Gene Set | Run | external services (g:Profiler, STRING, Enrichr, Reactome); no local statistic | P `gene-set-utilities/services/` |

Found on the way, the schema's words differing from the code (the specification states the code): `hideOutliers` removes
points and is described as ignoring tails; a density's `scale: 'level'` gives unit area, described as the same height.

## 9. Scope, effort and what waits

About 12 agent-days (chosen estimates): the element graph, the builder per panel type and test 3's key table, 3; the rule
registry and `reference.py` (about 30 rules), 3; the export, 1.5; tool, command, function, limits, audit and docs, 1.5; the
tests of section 7 with their fixtures, 3. **(Q27) The numbers add about 7.5 agent-days** (chosen estimates; section
11.7), so M3b is about 19.5. (one-source 11) The key table of test 3, the skeleton of the registry and the table of
11.1 are made by the one-source rules lane: about 2 days less, so about 17.5 for M3b itself. `M3B-PLAN.md` splits
them into lanes and re-estimates each.

If it must be smaller, cut in this order: density to pseudocode, boxes and swarm, Cell Count sets. Never the element
graph or test 3 (now one-source checks 3 and 7): without them the specification can be silently wrong, which is
worse than absent. Lanes: graph and builder first; then rules and export in parallel, each rule with its test.

## 10. Open questions for the operator (QUESTIONS.md Q25 to Q31)

Each is taken as recommended meanwhile, except Q26 (a product change).

1. **Q25. Names.** Tool `plot_spec`, command `annzarro panel-sets spec`, function `annzarro.agent.plot_spec`, format
   `annzarro.plot-spec`. Recommended: these.
2. **Q26. Should `check` allow chains through one panel twice?** Recommended: yes in 0.10.0, by taking its loop finding
   from the element graph: D1 passes and D2's true loop is caught, both as on the page. Meanwhile `check` is unchanged
   and pinned, and `plot_spec` reports its own `cycles` beside `check`'s finding.
3. **Q27. Numbers the data decides (bin edges, colour domains, counts) in the answer, under the Values scope?**
   Recommended: not in 0.10.0. **Answered 2026-12-15: they must be in the specification.** Section 11; its questions
   are Q32 to Q39.
4. **Q28. May the exported script import `annzarro`?** Recommended: no; it carries its reference functions.
5. **Q29. What "exactly" means.** Recommended: section 7's rule.
6. **Q30. Pseudocode for Gene Set Analysis and for what depends on pixels.** Recommended: accept.
7. **Q31. Python as the one generated language.** Recommended: yes; other languages are the agent's, from the rules.

## 11. Numbers the data decides (Q27 design pass, 2026-12-15)

**The requirement** (operator, 2026-12-15): "the numbers the data decides (bin edges, colour domains, counts and the
like) must be in the specification."

**Decided, in eight lines.**

1. **The server computes every number whose rule has a reference function** (the "code" classes of section 6), from the
   document, with no page: no open page, a loading page and a closed laptop all give the same numbers.
2. It does so by **one evaluator, which is the export's own walk** of `order`. Where the product's math is Python it
   builds the request the page would send and runs the product's own function; where it is JavaScript it runs the
   reference function that test 1 already holds equal to the page.
3. **A page reports only what only a page can know**: numbers that depend on pixels or the window, or on page-only code
   with no reference function. They ride the two uploads that exist (the view of `get_view`, the facts of a `render`).
4. **One number, one owner.** A server number is never taken from a page and a page number is never computed by the
   server. Where both hold the same number, the page's is a check, reported as a finding, never a replacement.
5. **Permission: the Values scope that exists** (`agent.values` and the grant's per-dataset tick). No new scope, no
   new setting. Without it the answer is section 3's, unchanged, with every number `null`.
6. **Budget `work`**, a time budget of 10 seconds, one computation at a time for a grant, and lists cut at 256 entries.
7. **Per-cell arrays are never listed**: a row list, a code or a score per cell is given as its length and a SHA-256,
   so a script can prove it computed the same cells without the tool handing them out.
8. A number's name is an **output of its rule**, declared where the rule is; there is no second list of numbers (11.6).
   (one-source 11) The form is settled: `out(kind, {by, at})` in `rules.js` (one-source 5.3).

### 11.1 Which numbers, and where they are computed today

S: server Python; P: page JavaScript. **Owner** is who gives the number to the specification: `S` (the evaluator), or
`page`. `pm` = `static/js/panels/plot-utilities/plot-make.js`, `u/` = `static/js/utils/`, `core/` = `annzarro/core/`,
`cpm` = `u/count-plot-model.js`. Lines marked * were re-read by me; the others are the surveys' and are "to verify"
before a rule's outputs are written from them.

(one-source 11, appendix row P7) This table is the design's statement of which numbers there must be. Its home is the
rules' `outputs`: a number exists in an answer only as a declared output, and the list an agent can read is generated
from them. A row here with no output in `rules.js` when the numbers lane starts is that lane's to declare
(`M3B-PLAN.md` section 4 lists them as found at the rules lane's head).

| Panel type | Number | Computed today | Owner |
|---|---|---|---|
| All | Subset: cells eligible after `where`, cells taken, parts, quota per balance group, the defaults in force (100,000 of more than 200,000, seed 0); the rows as length and hash | S `core/subset.py:93-95*, 841-885*`; the page holds the reply, not the rows (`data-manager.js:661`) | S |
| Cell Plot, Gene Plot | Colour domain `[min, max]` of the drawn values; centred `±max(abs(v))`; the locked bounds | P `plot-utilities/panel-ui-update.js:983-1015*, 1030-1047`; fallback `pm:3373-3390` | S |
| | Log floor (the least positive value) | P `u/array-stats.js:121-134*`; held only in `data.colorLog.floor` | S |
| | Points: drawn, shown, and dropped by reason (no x, y or z; `hideNaN`; outliers; table filter; a group turned off; not in the subset) | P `pm:2104-2271, 2283-2300*` (`filterStats`) | S |
| | Categorical colour: levels in drawn order, cells per level, the palette source that won, the rank groups above 64 levels | P `u/categorical-colours.js:25-68`, `plot-utilities/plot-make-helper.js:1011-1061, 1106-1155`; S `core/categories.py:133-162` | S |
| | Draw order (as length and hash) | P `pm:1993-2033`, `plot-make-helper.js:1092-1104` | S |
| | Axis extents (finite extent plus padding by the marker radius) | P `u/axis-fit.js:41-57, 202-241` | page (pixels) |
| | Automatic point size and opacity, with the point count and area in px² they were computed from | P `u/point-style.js:66-123*`, `u/auto-opacity.js:39-45*`, `view-point-style.js:71-110` | page (pixels) |
| | Axes, Equal aspect and colour chosen at open (section 2, `decided_at_open`) | P `dataset-fill.js:101-171` | page: the open view holds them written |
| | Large mode: whether in force; the 64 colour bin edges | P `plot-utilities/large-plot-controls.js:25-63`, `large-plot.js:1087-1128` | S (threshold from the site's configuration) |
| Binning (Cell Count, Cell Grouping) | Edges, the range used, bins asked and made, degenerate value, zeros, negatives, the zero-bin default; cells outside, clamped, without a value, not positive | S `core/binning.py:250-272*, 435-478*`; `core/cell_groups.py:997-999` | S |
| Cell Count | Levels per axis in order; counts per combination; cells counted and shown | S `core/cell_grid.py:431-479, 574-613`; `core/cell_groups.py:1004-1061` | S |
| | The table drawn: padding, `@na`, groups off, shares and their base, bar order by height | P `cpm:908-1015, 1068-1083, 1154-1190` | S |
| | Measure moments; mean, SD, fraction, z-score | S `core/group_features.py:657`; P `cpm:1092-1118` | S |
| | Density: n, sigma, Scott's bandwidth, the two quantiles, the range; the bandwidth used (adjust, floor of 1.5 steps); the grid as a summary | S `core/cell_grid.py:402-420*`; P `u/kde.js:35-39*, 176-198` | S (tolerance class) |
| | Pie: slices collected into `@other` (under 0.5%, or past `slicesMax`) | P `u/pie-slices.js:9-14*, 39-91` | S |
| | Sets: region sizes, cells in no set, regions hidden | P `u/set-plot-model.js:315-389` | S |
| | Venn: fitted areas and the fit's error | P `venn-euler.js:638` | page |
| Cell Grouping | Groups (keys in order), cells per group, cells grouped; small groups (threshold, mode, how many, their cells); codes as length and hash | S `core/cell_groups.py:1533-1591, 1594-1612*` | S |
| | Display order of groups; colours and the source that won | P `u/grouping-order.js:68-380`, `u/grouping-colours.js:99-128, 213-234` | S (colours are `look`) |
| Cell-Gene | Moments per group and gene; the statistic; the pooled reference; scaled values with the row or group minimum and maximum; the colour and size ranges (`lo`, `hi`) | S `core/group_features.py:464, 785`; P `u/cell-gene-model.js:193-420`, `cell-gene/draw.js:165-175, 261-263`; a Python port exists, `core/group_statistics.py:46*-212` | S |
| | Row and group order by clustering, with the merges | P, in a worker: `u/cell-gene-order.js:104-152*`, `u/hclust.js:250`; held in `_shown.order`, never stored | page (Q35) |
| | Boxes: quartiles, whiskers, histogram, outliers drawn and not drawn | S `core/group_boxes.py:243`, `core/group_boxes_groups.py:454-516`; P `u/box-summary.js:89, 184, 262` | S |
| | Swarm sample: cells per box, seed; the sampled rows as length and hash | S `core/group_boxes_points.py:57-83*` | S |
| | Dot sizes in px; swarm offsets | P `cell-gene/draw.js:274-299`, `draw-swarm.js:38-72` | page (pixels) |
| Gene Signature | Genes found, missing, duplicated; per gene mean, SD, status; controls chosen and used (counts; the list is not sent today); cells scored; the score as length and hash, with its minimum and maximum | S `core/gene_score.py:1729-1776, 1840-1853, 2081-2094`; reply `server/routes/gene_score.py:112-120*` | S |
| Tables | Rows passing the conditions (count; the rows as length and hash) | P `table-utilities/table-data.js:1355-1370` | S (the conditions' reference function) |
| | Rows after the live search text; the sort order | P the same; DataTables | page |
| Gene Set | Genes sent, identifiers missing; the run's result | P `gene-set-utilities/state.js:100-167`, `runner.js:295` | page: counts only; the result is `not_captured` |

### 11.2 Who computes

| Point | Rule | Reason |
|---|---|---|
| Server numbers | The evaluator walks `order` and gives each node its `numbers`. For math the server already does, it builds the request body the page sends (`shape: "grid"`, `"grouping"`, `"genes"`, `"boxes"`; a signature's recipe; the subset) and runs the function the route runs (not the route: no HTTP, no page session) with the product's caches and cost limits. For page math it calls the reference function of section 6 | reuse: the numbers are then the product's by construction, and the builder that maps configuration to request is the one the specification needs anyway. Test 8 holds the bodies equal to the page's |
| The page's mappers | `planGrid` (`cpm:512-565`, `:540*`) and `serverRequest` (`u/cell-grouping.js:601-644`) stay the page's. Their Python counterpart is the builder of sections 3 and 4, held to them by test 8 | today only the page maps a stored configuration to a request; the evaluator must not become a second model that drifts |
| Page numbers | `annzarroHeadless.inspect()` gains a fact `numbers` beside `drawn` (`app/headless-inspect.js:85-109*`), keyed `<panel>#<aspect>` and by the rule's output name. It is in the view upload (`agents/view-upload.js`) and in each plot's facts of a `render` (`renders.FACT_KEYS`, `server/agent/renders.py:696-701*`). The page sends it only while a grant with Values for that dataset is active, and the server gives it only to such a grant | the two channels and the settled state exist; "the server sees nothing it need not" is how `see_view` already works. (one-source 11; 5.3, appendix row S7) The allowed keys of `numbers` are the outputs with `by: 'page'`: the page reads `rules.js`, the server `facts.page_outputs()`. `renders.FACT_KEYS` and the view cleaner's record keys are the generated `record` of `page-facts.json` (`schema/inspect-record.js`), which gains the fact `numbers`; no list is typed a second time |
| No page open | Server numbers are whole. A page number is `{"value": null, "why": "needs_page"}`; the agent gets it by `render` (which waits up to 10 minutes for a page) or from the open view | a page number without a page is a guess |
| Which page | `plot_spec({"view": get_view().view})` attaches the page numbers of the upload whose document hash equals this document's; any other document gets none. A `render`'s page numbers are in its own facts and are not copied into a later `plot_spec` | a page number belongs to one drawing at one window size; the hash says which |
| Still loading | The view is uploaded only when settled (`view-upload.js:83-112`), so an upload is whole. A panel `pending` in the upload, or an upload older than the document's hash, gives `why: "loading"` for that panel's page numbers. Server numbers do not wait | `settled()` is the page's one readiness verdict (`u/headless-ready.js:51-77`) |
| Unresolved, blocked, cyclic, pseudocode | no numbers; `why` is the node's `status`, or `"no_reference"` | a number needs its inputs |
| State no document holds | a number that depends on it (`not_captured`, `decided_at_open`) is `null` with `why: "decided_at_open"` unless the document is the open view, which holds the key written | the server does not run the page's defaulting |
| **Consistency** | For the numbers both sides hold (points drawn, colour range, subset `n` and `n_total`, legend entries: today's `drawn` and `subset` facts), `plot_spec` of the open view compares them under 11.5 and adds a note `page_differs` with both values and the upload's age. The specification's number stays the server's | the user's page may be stale, zoomed, or a newer build; the agent must learn of a difference, and the answer must not depend on who is looking |
| What proves it | test 7 (three equal numbers), test 8 (the same request), test 10 (the drawn plot against the server's numbers, and `page_differs` under a mutation) | equality is held by tests on every case, the finding catches what the tests did not foresee |

### 11.3 Scope, switch, budget, bounds

| Point | Rule | Reason |
|---|---|---|
| Switch and scope | `agent.values` on **and** the grant's Values tick for that dataset (`datasets.values_allowed`, `server/agent/datasets.py:181-183*`). The check comes before any column is read. The setting's text already names "tools that return numbers" (`server/policy/agents.py:43-45*`) | counts and means under a filter the agent writes are values: a filter that leaves one cell turns a mean into that cell's value. `describe_dataset`'s statistics (`agent/describe.py:231-258*`) are whole-column and fixed; these are not |
| No new scope | the panel's tick reads "Values (exact coordinates and the numbers of plots)" (today "Values (exact coordinates)", `agents/panel-agents.js:23-28`) | one question to the user about one thing: may this agent learn what the data holds |
| Argument | `plot_spec(…, numbers?)`, default `true`. `false` gives the rules alone and reads nothing | the operator's "must be in the specification"; an agent that only wants the graph should not pay for the data |
| Budget | `work`, one unit, as decided in section 2. Besides it: a time budget of 10 s for the numbers (chosen; `describe`'s `STATS_BUDGET_S`), spent in `order`; a node not reached is `why: "time"` and `numbers.status` is `"partial"`; the agent asks again with `panel` | 12 a minute of at most 10 s is two busy threads at worst; a set of 24 panels on a large store cannot finish in one call and must say so |
| One at a time | one numbers computation for a grant; a second call while it runs is `busy` with `retry_after_s` and spends its unit (3i item 2) | as the one wait per grant: it holds a thread and reads the store |
| Cost limits | the product's own (`core/cost_limits.py`): a request the page would be refused is refused here, `why: "refused"` with the product's reason and limit | the agent learns what the user would see; no second set of limits |
| Lists | at most 256 entries of a list (levels, groups, edges, an order), in drawn order, then `"total"` and `"truncated": true` (chosen) | one plot's bins and levels fit whole; a column of 2,000 levels does not flood the answer |
| Arrays | a grid or matrix of at most 1,024 values is listed; a larger one is `{"shape", "sum", "min", "max", "sha256"}` (chosen) | the export computes the whole array where the data is; the hash proves it is the same |
| Per-cell arrays | never listed: `{"n", "sha256"}` (rows, codes, scores, a draw order, sampled cells) | a value per cell is the dataset, not a number of a plot |
| Hash | SHA-256 of the array's bytes, little-endian, C order, in the type the node states (`int64` rows, `float32` values); only for the "exact" class. (M3B-PLAN) A per-cell array of the tolerance class (a z-scored score) is `{"n", "min", "max"}` with no hash, and `--check` compares the two ends within 1e-6 | defined so that a script in any language can compute it |
| Answer size | the 256 KiB of section 2 holds; over it, `numbers` are dropped from the last panels in `order` first, each with `why: "size"` | the graph and the rules are never the part that is cut |
| Small counts | given as they are (chosen; Q37) | Values is the permission; rounding would break the equality of test 7 |
| Dataset text | level and group names in `numbers` go through `describe.label`, as everywhere | M2-CONTRACT 3h item 6 |
| Audit | the activity line says whether numbers were given: "specified the plots of … with their numbers" | the user sees when values left |

### 11.4 Shape (format version 1, unchanged: keys are added)

```json
{"numbers": {"status": "ok", "seconds": 1.8, "subset_key": "…"},
 "nodes": {"cell-plot-a#color": {"steps": [{"rule": "color.log10@1", "floor": null}, {"rule": "color.domain@1", "min": null, "max": 4.2}],
   "numbers": {"color.log10@1": {"floor": {"value": 0.0183, "by": "server", "type": "float32"}},
               "color.domain@1": {"min": {"value": -1.7375, "by": "server", "type": "float32"}},
               "points@1": {"drawn": {"value": 8090, "by": "server"}, "dropped": {"value": {"no_x": 0, "outliers": 12}, "by": "server"}}}},
  "cell-plot-a#draw": {"numbers": {"point.auto_size@1": {"size": {"value": 3.2, "by": "page", "at": {"points": 8090, "area_px2": 219120}}},
               "axis.extent@1": {"x": {"value": null, "why": "needs_page"}}}}}}
```

(one-source 11) **The names are the registry's.** A number is keyed by its rule's id and version and by the name of
the output the rule declares; a parameter the data decides has an output of the same name (one-source 5.3), so the
`null` in `steps` and the number in `numbers` carry one name. The rule ids and output names in the example above are
illustrative: where `rules.js` says otherwise (it names the colour bounds `lo` and `hi`, the floor `least_positive`,
and the dropped points by `points.drop`), the registry's name is the one an answer carries. `"type"` is the output's
kind; the bounds of 11.3 (256 entries, 1,024 values, per-cell as `{n, sha256}`) follow from the kind (`…[]`, `grid`,
`cells:<dtype>`) and are applied by one function, never per rule.

`numbers.status`: `ok`, `partial` (time or size), `not_allowed`, `off` (`numbers: false`), `busy`. A number is
`{"value", "by"}` with `by` `server` or `page`, or `{"value": null, "why"}` with `why` one of `not_allowed`, `time`,
`size`, `refused`, `needs_page`, `loading`, `decided_at_open`, `no_reference`, or a node status. A locked parameter
(`max: 4.2` above) is in `steps` and has no number. A page number carries `at`: what of the window it was computed
from. NaN and the infinities are `null` with `"nonfinite": "nan" | "inf" | "-inf"`. `format: "python"`: the script is
unchanged and computes its own numbers; with the scope its header carries the same `numbers` as a JSON literal, and
`--check` compares the two and exits non-zero on a difference.

### 11.5 What "equal" means for these numbers (Q29, as answered)

| Kind | In the specification | Equal means |
|---|---|---|
| Counts, level and group lists, orders, bin counts, hashes | integers and strings | identical |
| Numbers the server computes in float64 (edges, ranges, quantiles, moments, sigma, bandwidth) | the float64, shortest text that reads back the same | identical to the product's reply (it is the same function); within 1e-9 relative of the export |
| Numbers the page holds in float32 (colour domain, log floor, scaled values) | computed in float32, written as that float32, `"type": "float32"` | identical after rounding both to float32 |
| The tolerance class (density grid summary, z-scored sums over many cells) | float64 | within 1e-6 relative; no hash |
| Page numbers | as the page reports them, rounded as `inspect` rounds | compared with nothing on the server; test 10 compares them with the drawn plot they came from |

### 11.6 One source of truth (settled by `design-0100-one-source.md` 5.3)

(one-source 11) **Settled.** The four points below were this pass's requirements on the one-source design; it answers
them so: a rule declares `outputs: {name: out(kind, {by, at})}` in `static/js/panels/schema/rules.js`, with `kind`
one of 11.5's kinds, `by` the owner of 11.1 and `cells:<dtype>` for a value per cell; a data-decided parameter with no
output of its name fails one-source check 4; the page's `numbers` keys are the outputs with `by: 'page'`, read from
the same registry by both sides; test 8 is one-source check 8 with its request vectors. "Order of work" is met when
the rules lane is merged; what may start before that is in `M3B-PLAN.md`.

- **A number is an output of a rule.** Each rule declares its outputs (name, kind of 11.5, owner of 11.1, whether it is
  per cell) where the rule is defined. The table of 11.1 is then generated, and a rule with a data-decided parameter
  and no declared output fails a check. Where rules are defined and how they tie to the page's methods is the
  one-source design's; this section needs only that a rule can declare outputs.
- **The page's `numbers` fact has one list of keys.** Today `renders.FACT_KEYS` repeats by hand what
  `headless-inspect.js` reports. The page numbers must not add a third copy: the allowed keys are the rule outputs
  owned by `page`, read from the same registry by the server and by the page. For the one-source design to place.
- **Test 8 is a drift check** of the kind that design asks for: a new option that changes a request and not the
  builder fails it.
- **Order of work:** the registry's place and the form of an output must be settled before the numbers lane starts.

### 11.7 Effort, and found on the way

About 7.5 agent-days on top of section 9's 12 (chosen estimates): the evaluator and the request bodies, 2.5; the page
fact, its gate and the two uploads, 1.5; scope, time budget, one at a time, bounds and hashes, 1; tests 7 to 11 and the
capture of the page's requests, 2; words, docs and the audit line, 0.5. If it must be smaller, cut the page numbers
(they become `needs_page` everywhere) before any server number.

Found on the way (the specification states the code; none is changed here):

- In large mode the colour domain is over all cells, in the normal path over the drawn ones (`large-plot.js:1087-1128`
  against `panel-ui-update.js:983-1015`): one configuration, two domains. `color.domain@1` takes the mode as a parameter.
- An infinite value can set a colour bound when one side is unlocked (`pm:3373-3390`, to verify).
- The server's density bandwidth is Scott's; the page draws with the adjusted, floored one (`u/kde.js:35-39*`). Both
  are numbers of the node, under different names.
- `get_view` and `get_render` give `drawn.points` and `drawn.color_range` today without the Values scope
  (`renders.py:698*`): Q38.
- `cpm:875` says a pie keeps its 12 largest levels; the code uses a smallest share (`u/pie-slices.js:9-14*`).

### 11.8 Open questions for the operator (QUESTIONS.md Q32 to Q39)

Each is taken as recommended meanwhile.

1. **Q32. The numbers under the existing Values scope?** Recommended: yes; no new scope.
2. **Q33. `agent.values` on by default where sign-in is off?** Recommended: yes (as `agent.max_level`); off with sign-in.
3. **Q34. Page-only numbers only from a page that drew them** (the open view, or a `render`)? Recommended: yes.
4. **Q35. Clustering order: from the page in 0.10.0, a reference function later?** Recommended: yes.
5. **Q36. Per-cell arrays as length and hash, never listed?** Recommended: yes.
6. **Q37. Small counts given as they are?** Recommended: yes.
7. **Q38. The `drawn` facts given today without Values: keep?** Recommended: keep in 0.10.0.
8. **Q39. Numbers on by default in a call, on the `work` budget with 10 seconds?** Recommended: yes.
