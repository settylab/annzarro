# What a plot shows, as a specification an agent can rebuild (design for 0.10.0, M3b)

Fable design agent, 2026-12-15. Source: the operator's requirement of 2026-12-15 and its addition (section 5). Read at
`949b2b42f`; five read-only surveys mapped the panel code, and I re-read a sample of their lines (section 8). Two
characterization tests were written and run (section 5); nothing else was run. No product code is changed here.

**The requirement.** An agent must learn what a plot shows well enough to draw an equivalent one in any language, with any
look: the logic and the math, also across panels that feed each other.

## 1. Decisions in ten lines

1. One new read tool, **`plot_spec`**, beside `check_panel_set`: for a panel set, or one panel of it with everything it
   is computed from, it returns a language-neutral specification. `annzarro panel-sets spec` and
   `annzarro.agent.plot_spec` are the same function (as every `/mcp` tool is a thin layer over `annzarro.agent`).
2. The specification is built **from the document and the dataset's metadata, in Python, with no browser and no data
   values**. It states every data-dependent value as a rule ("the least finite colour value of the drawn cells"), not
   as a number. So it needs no Values scope, and a panel that is still loading on the user's page changes nothing.
3. The unit of dependency is an **element: one aspect of one panel** (a table's filter, a grouping's groups, a plot's
   colour). The element graph is acyclic where the panel graph is not; the specification and the export walk it in
   topological order, and a panel may appear several times (section 5).
4. Each transform is a **rule** with an id and a version (`bin.equal_width@1`): its parameters, its math in words and
   formulae, and where the code computes it. Rules live in one registry; the specification only names them.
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
| Permission | an allowed, unpaused grant with the dataset in scope; no level above read; no scope | it returns the document's own content and fixed rule texts |
| Values | never read. A value the data decides is `{"rule": …, "value": null}` | invariant: no data values without a later permission (HANDOVER 4) |
| Size | answer at most 256 KiB, Python text at most 128 KiB (chosen). Over it: `graph`, `order` and one line per panel are returned with `truncated: true`, and the agent asks per `panel` | fits one tool result; a whole set of 24 panels may not |
| Dataset text | column, gene and level names appear only as JSON values, cut and cleaned by `describe.label` | as every tool (M2-CONTRACT 3h item 6) |
| A missing source | the node is `status: "unresolved"` with the `check` finding's code; every node computed from it is `"blocked"` with `blocked_by`; the rest is complete | one bad reference must not hide the other panels |
| A loop | section 5: the nodes on it are `"cyclic"`, listed in `cycles`; descendants are `"blocked"` | reported, never an endless walk |
| A value chosen at open | a key the page fills from the dataset when absent (default axes, Equal aspect; view-diff class K4) is `{"decided": "at_open"}` and a finding `decided_at_open` says to write the key or read the open view | the document does not hold the answer; guessing would be a second model of the page |
| A loading panel | not asked. The specification never waits for or reads a page | it is built from the configuration, which loading does not change |
| State no document holds | listed per node in `not_captured`: a table's sort order, an open table's live search text, the snapshot of a Gene Set run, a focused cell or gene behind an unlocked reference (the view's `constants` hold it at capture time) | the agent must know what the user saw that the set cannot say |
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
 "cycles": [], "rules": {"color.log10@1": {"math": "v > f ? log10(v) : log10(f); f = floor, else the least positive value", "code": "static/js/utils/array-stats.js logColorValues"}},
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
  explicit as a written one. A parameter the data decides is `null` and the rule says how it is decided.
- **Encodings** are the aspects themselves: `x`, `y`, `z`, `color`, `size`, `facet` (`split`), `order` (levels, bars,
  draw order), each a node, joined by the panel's `draw` node, which lists them.
- **Colour scales** give domain (the rule, or the locked bounds in data units), range (the palette by name plus its
  stops), clipping (saturate, or drop under `hideOutliers`), centre, reversal, and the colour of a missing value.
  Categorical colours give the order of the levels and the source of the palette (`uns/<key>_colors` when long enough,
  else the named palette), never the level names' colours themselves unless the document writes them.
- **Rules** used by the answer are returned once, under `rules`. `code` is a path and a symbol, not a line: lines move.

**Versioning.** `version` is `MAJOR.MINOR`: a minor version adds keys, aspects or rules; a major one changes the meaning
of something an agent already reads. A rule's `@n` rises when its math changes, so a script written against
`bin.equal_width@1` can tell that the product has moved. The registry is a table in `annzarro/agent/plotspec/`.

## 4. Aspects and edges

A closed list per panel type. An element is `<panel id>#<aspect>`; `view#subset`, `view#focus.gene` and
`view#focus.cell` belong to no panel.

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
3. **No key is left out.** Every key of every panel type in `panel-schema.json` is, in a table beside the builder, one
   of `data` (read by a named rule), `look`, or `not_plotted` with a reason. A key in none fails; so a new setting
   cannot change a plot without the specification knowing.
4. **Graph.** The cases of section 5; the property test against `findCycle`; a set of 24 panels orders in well under
   the tool's time; `order` is stable under a reordering of JSON keys.
5. **Tool.** Off means absent; out of scope, paused and unpaired are refused as for `check_panel_set`; a column name with
   quotes, newlines and code never appears outside a JSON value in either format; the size limits truncate as stated.
6. **Rule registry.** Every rule's `code` symbol exists; every rule the builder can emit is in the registry; every
   reference function is named by a rule.

## 8. Where the math lives (read at `949b2b42f`)

`pm` = `static/js/panels/plot-utilities/plot-make.js`, `u/` = `static/js/utils/`, `core/` = `annzarro/core/`. S: computed
on the server; P: in the page. Lines marked * were re-read by me; the others are the surveys' and are "to verify" by
the implementer before a rule is written from them.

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
tests of section 7 with their fixtures, 3.

If it must be smaller, cut in this order: density to pseudocode, boxes and swarm, Cell Count sets. Never the element
graph or test 3: without them the specification can be silently wrong, which is worse than absent. Lanes: graph and
builder first; then rules and export in parallel, each rule with its test.

## 10. Open questions for the operator (QUESTIONS.md Q25 to Q31)

Each is taken as recommended meanwhile, except Q26 (a product change).

1. **Q25. Names.** Tool `plot_spec`, command `annzarro panel-sets spec`, function `annzarro.agent.plot_spec`, format
   `annzarro.plot-spec`. Recommended: these.
2. **Q26. Should `check` allow chains through one panel twice?** Recommended: yes in 0.10.0, by taking its loop finding
   from the element graph: D1 passes and D2's true loop is caught, both as on the page. Meanwhile `check` is unchanged
   and pinned, and `plot_spec` reports its own `cycles` beside `check`'s finding.
3. **Q27. Numbers the data decides (bin edges, colour domains, counts) in the answer, under the Values scope?**
   Recommended: not in 0.10.0; the rules are complete without them and the export computes them where the data is.
4. **Q28. May the exported script import `annzarro`?** Recommended: no; it carries its reference functions.
5. **Q29. What "exactly" means.** Recommended: section 7's rule.
6. **Q30. Pseudocode for Gene Set Analysis and for what depends on pixels.** Recommended: accept.
7. **Q31. Python as the one generated language.** Recommended: yes; other languages are the agent's, from the rules.
