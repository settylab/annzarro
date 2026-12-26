# One source of truth for the agent interface (design for 0.10.0)

Fable design agent, 2026-12-15. Source: the operator's requirement of 2026-12-15 (QUESTIONS.md, the answer to Q25 to
Q31; LQ14). Read at `7244c7e63` (the integration branch with the Q27 pass). Seven read-only surveys mapped the agent
layer; every row of the appendix cites lines I opened myself. Nothing was run and no product code is changed here.

**The requirement.** The agent layer must not hinder or massively add to the work of developing AnnZarro's features.
The agent interface comes from the definitions of the structures themselves; a description is written where the
structure is defined; a check fails when a structure changes and its description or specification does not; a new
option works in the agent interface automatically, or fails such a check.

## 1. Decisions in twelve lines

1. **Much of this exists.** The panel descriptors (`static/js/panels/schema/*.js`) already hold one sentence per key,
   take their allowed values from the modules that validate them, and are generated into `panel-schema.json`, which
   `check`, the view cleaner and the `panel_schema` tool read. The design extends that pipeline; it adds no second one.
2. **A fact has one home, in the language that owns it, and is generated for the other language.** Page facts are
   written in JavaScript and generated into JSON that Python reads; server facts are written in Python and generated
   into JSON that the page reads. Each generated file is committed and has a drift test in the language that writes it.
3. **Three generated files.** `panel-schema.json` (what an author may write; exists), `page-facts.json` (how the page
   computes and what it reports: rules, methods, the inspect record, panel states; new), `agents/contract.json` (the
   server's routes, shapes, words and limits for the page; new).
4. **Attributes, not tables.** Every hand list of panel types or keys in the agent layer becomes an attribute on the
   descriptor of that type or key (section 4). A reader that needs "the plots", "the keys that hold row names", "the
   keys the page fills at open" asks the schema.
5. **The rule registry is `static/js/panels/schema/rules.js`**, beside the descriptors, and its words are the page's
   own method definitions (`static/js/utils/definitions.js` `FAMILIES`, which a test already holds complete). Python
   reads the generated copy and adds only the reference functions (section 5).
6. **A number is an output of a rule**, declared in the rule: name, kind, owner, per cell or not (section 5.3). This
   settles what `design-0100-plot-spec.md` 11.6 leaves open; the numbers lane builds on it.
7. **A key says what it does to a plot**: `data` with a rule, `look`, or `none` with a reason. Most keys get this from
   their kind; a plain scalar must say it, or a check fails. This replaces the plot specification's "table beside the
   builder" (its test 3).
8. **A tool is declared once**: description, arguments with their bounds, budget, errors and answer keys, in the
   entry of the tool table. The published schema, the validation, the limit words and the reference page all come
   from that entry (section 6). No new dependency: no pydantic (Q40).
9. **A port is allowed only with generated vectors.** Where Python must repeat page logic (the layout's normal form,
   the filter's dormant conditions, the request the page sends for a grid), the page's function writes a vector file
   and a Python test reads it; the vectors must cover every member of every enumeration involved (section 7).
10. **Twelve checks** (section 9), all in Node or pytest lanes that run whole on every L1. None needs git history.
11. **A developer who adds a panel option writes in one place**: the descriptor (section 10).
12. About 14.5 agent-days in eight lanes; 5.5 of them before M3b starts (chosen estimates; section 11).

**The audit in one paragraph** (appendix A, 114 rows): 75 can be derived from a definition that exists, 35 must be
described in place because the knowledge is machine-readable nowhere, 4 stay as they are. Five rows are defects that
drift has already caused; the worst is that `render` does not count a Cell-Gene Plot as a plot (A.3 row S1; read, not
run). The panel knowledge is in better shape than the interface knowledge: no tool, route or error has a declared shape.

## 2. What exists, and what it already guarantees

| Guarantee | Held by |
|---|---|
| The committed `panel-schema.json` is what the generator writes | `annzarro/tests/js/panel-schema.test.mjs:21` |
| Every key of every descriptor and of the document grammar carries a sentence | `panel-schema.test.mjs:38-55` |
| A descriptor takes each allowed value from the module that owns it | `annzarro/tests/js/panel-schema-dedupe.test.mjs:29, 47, 64` |
| A value from a descriptor passes the panel's normaliser; every key a normaliser writes is declared | `annzarro/tests/js/panel-schema-normalisers.test.mjs:75, 88, 99` |
| 191 documents of the docs hold no undeclared key | `panel-schema.test.mjs:124` |
| The panels build their settings through one function that the "What will change" card also uses | `annzarro/tests/js/opened-form-wiring.test.mjs:13` |
| Python's `check` and the page's normalisers agree on generated configurations | `annzarro/tests/browser/test_schema_parity.py` |
| Every method a menu offers has a definition (short line, formula, notes) | `annzarro/tests/js/definitions-registry.test.mjs:16-35` |
| The tool reference page lists every tool and argument of the tool table | `annzarro/tests/server/test_docs_mcp.py:32-44` |
| The limits file of the page is what the Python table writes | `annzarro/tests/server/test_cost_limits.py:472` |

So the first example of the requirement ("every stored key has a description") holds today. What does not hold: the
attributes the agent layer needs beyond a sentence, the rules, the tools' shapes, and everything between page and server.

## 3. Where a description lives

| What | Its one home | Generated into | Read by |
|---|---|---|---|
| A panel key: kind, sentence, label, default, bounds, what it does to a plot | its spec in `static/js/panels/schema/<type>.js` | `panel-schema.json` | `check`, the view cleaner, `panel_schema`, the card, the plot specification, the schema page of the docs |
| A Plot Options field | the registry, `static/js/panels/plot-utilities/options-schema.js` (label and help exist) | `panel-schema.json` (`look.options`) | the same |
| A panel type: label, summary, entity, whether it is a plot, default title | its descriptor | `panel-schema.json` | `render`, the card, the drawing lane, the docs' type table |
| The document, view and layout grammar | `static/js/panels/schema/document.js` | `panel-schema.json` | `check` tier 0, the view cleaner, proposals |
| A data slot (`obs`, `obsm`, `layer`, …) and a provider source type | one slot table in `schema/vocabulary.js`; the provider's own `registerSource` call | `panel-schema.json` (`dataRef.slots`, `sources`) | `check` tier 2, the plot specification's edges |
| A method (binning, statistic, score, scaling): its words | `VOCABULARY.definitions`, through `definitions.js` | `page-facts.json` (`methods`, `rules`) | the menus' hover (today), the plot specification |
| A rule: math, parameters, outputs, where the code is | `static/js/panels/schema/rules.js` | `page-facts.json` (`rules`) | the plot specification, the evaluator, the page's `numbers` fact |
| What the page reports of a tile (the inspect record) and a tile's states | `static/js/panels/schema/inspect-record.js`, `utils/headless-ready.js` | `page-facts.json` (`record`, `states`) | the view upload, the drawing upload, `render`'s findings |
| A tool: description, arguments, budget, errors, answer keys | its entry in the tool table (`annzarro/server/agent/tools.py`) | nothing (read at run time) | `tools/list`, validation, the reference page |
| A page route's body, an enumeration the server owns (levels, modes, phases), a limit, a header name | beside the route or constant in `annzarro/server/agent/` | `static/js/agents/contract.json` | the page's agent code, the desktop app |
| A `check` finding: code, level, meaning, what to do | one table in the module that raises it (`check.py`, `render.py`) | nothing | the finding itself, `--help`, the docs' tables |
| A setting | the policy registry (`annzarro/server/policy/agents.py`) | nothing | the admin page (today), the docs' tables |

**Build step or run time.** JavaScript facts need a build step, because the server has no Node at run time: the
generator is `node scripts/gen-panel-schema.mjs`, which now writes two files in one run. Python facts are read at run
time by Python, and need a build step only for the page: `python -m annzarro.server.agent.contract`, modelled on
`python -m annzarro.core.cost_limits` (`annzarro/core/cost_limits.py:283-299`). Both generated files ship in the wheel
as `panel-schema.json` does.

## 4. Attributes the descriptors gain

Each row retires the hand lists named in the appendix. An attribute is optional unless "required" says otherwise.

| On | Attribute | Meaning | Retires (appendix rows) |
|---|---|---|---|
| a type | `plot: true` | it draws a graph with an image export | S1, J1, J18 |
| a type | `entity: 'cells' \| 'genes'` | which axis of the dataset the panel works along: 'cells' (what it draws, lists, counts, groups or scores is cells, so a layer reference's `column` names a gene) or 'genes' (the reverse: `column` names a cell) | C3, J8 |
| a type | `defaultTitle`, `tileMinHeight`, `largeMode`, `notCaptured: [{what, why}]` | as named | J4, J1, C22, P6 |
| a key | `label` (required unless `transient`) | two or three words for a card and a table heading | J7 |
| a key | `plots: 'data' \| 'look' \| 'none'`, with `rule` or `why` (section 5.2) | what the key does to a plot | P3 |
| a key | `names: 'obs' \| 'var' \| 'layer'` | the string is a name in the dataset; `check` looks it up | C6, C21 |
| a key | `holds: 'names'` | the app writes dataset names here; never kept from an agent | S4 |
| a key | `filledAtOpen`, `followsSwitch: <key>`, `spellings`, `zoom` | the classes of the view comparison that are lists today | J5, J10, C20 |
| a panel reference, a provider | `via: 'filter' \| 'source' \| …` (the page's own list, `panel-references.js:47`) | what flows, and whether it is a dependency | C2 |
| kind `factor` | `keys` (its `source` a data reference, its `binning` the object a Cell Grouping declares) | the structure that is prose today (`schema/cell-count.js:21-26`) | C7, S5, E10 |
| a data slot | one table `SLOTS` in `vocabulary.js`: per slot `axis`, `column: 'dimension' \| 'name' \| none`, `indexKey`, `implicit` | what `column` means; `_index`; layer `X` | C18, C19, E12, G6 |
| a provider | `names: [panel types]` on its `registerSource` call | which panels its `key` may name | C1 |
| the grammar | `pattern`, `minItems`, `sameLengthAs`, `sumsTo`, `exclusiveMin`, `topLevelOnly` | the rules `check` tier 0 hand-codes | C11, C13, C14 |
| a method enumeration | `numeric: [inputs]` and the like, copied from the module's own table next to each value | which Cell Count modes read numbers | C4 |

The view comparison keeps its classes K1 to K12; only where a class is told by a list of key names does the name move
into the key's spec. The matrix test (`annzarro/tests/js/opened-form-matrix.test.mjs:66`) keeps holding every key to
its class.

## 5. Rules: the registry, its tie to the page's methods, and the form of an output

### 5.1 Where rules live

`static/js/panels/schema/rules.js`: one pure module, no DOM, imported by the generator and by the page.

| Point | Rule | Reason |
|---|---|---|
| Place | JavaScript, beside the descriptors; not `annzarro/agent/plotspec/` (which `design-0100-plot-spec.md:100` named) | the method lists and their definitions are JavaScript modules; a check that "every method has a rule" is then an import, and the key that switches a rule sits in the next file |
| Words | a rule of a method names its family and id; its short line and formula are `definitionOf(family, id)`. `math` is written in the rule only where an agent needs more than the user's formula (which edge is closed, ddof), and for a rule that is no menu method | one text for the user's hover and the agent; nothing typed twice |
| Python | `annzarro/agent/facts.py` reads `page-facts.json`. `annzarro/agent/plotspec/reference.py` holds the reference functions, each marked `@rule("bin.equal_width", 1)` | Python adds code, never a second list of rules |
| Version | `version` in the rule; the id an agent sees is `bin.equal_width@1`. The decorator's number must equal the rule's | a change of math is one edit in two places, and the check names the second |
| Where the code is | `code: '<path>#<symbol>'`, JavaScript or Python; a check resolves it | section 8 of the plot specification becomes data, and a moved function fails a test instead of a line number going stale |

### 5.2 How a key reaches its rule

| Kind of key | `plots` | How the rule is found |
|---|---|---|
| a Plot Options field | `look` (always) | none needed |
| `transient`, `owner: 'user'` | `none` (always) | none needed |
| a data reference, a panel reference, a factor | `data` (always) | the aspect it feeds is its `role`; the edge comes from its slot or provider |
| an enumeration of a method family (`binning.method`, a statistic, a score method, a scaling) | `data` | the spec says `family: 'binning'`; each value must have a rule `<prefix>.<value>` |
| a switch or number that changes what is computed (`centeringActive`, `hideNaN`, `colorMin`, `adjust`) | `data`, **required** | the spec says `rule: 'color.domain'` and, where it is a parameter, `param: 'min'` |
| a colour scale or palette by name | `look` | its name and stops go into the node's `look`; a check holds that every offered scale has stops |
| anything else | **required**: `look`, or `none` with `why` | a new setting cannot change a plot unseen |

A data-reference field is a key too: `log` and `logFloor` of `DATA_REF_KEYS` (`schema/vocabulary.js:71-72`) carry
`rule: 'color.log10'`. The order of a node's steps is the type's: `aspects: {color: ['color.log10', 'color.domain',
'color.order'], …}` in the descriptor. The builder of the specification is then generic: for each aspect, each rule in
order, the parameters from the keys that name it. A step that no attribute can express is a function in the builder,
listed in one allow-list that a test pins by count (chosen: start at 0; each entry needs a reason).

### 5.3 The form of a rule, and of an output (for the numbers lane)

```js
'bin.equal_width': rule(1, {
    family: ['binning', 'equal_width'],                        // words from definitionOf; `math` adds what an agent needs
    math: 'edges = linspace(lo, hi, bins + 1); bin i is [e_i, e_i+1), the last bin closed',
    params: { bins: 'binning.bins', range: 'binning.range', lo: DATA, hi: DATA },
    outputs: { edges: out('float64[]'), lo: out('float64'), hi: out('float64'), n_below: out('int'), n_above: out('int') },
    code: 'annzarro/core/binning.py#edges', reference: 'bin_edges' }),                 // symbols: illustrative
'point.auto_size': rule(1, {
    math: 'a function of the point count and the plot area in px²',
    outputs: { size: out('float64', { by: 'page', at: ['points', 'area_px2'] }) },
    code: 'static/js/utils/point-style.js#autoSize', pseudocode: 'depends on the window' })
```

- **A parameter** is a key path (its value is in the document) or `DATA` (the data decides it).
- **An output** is `out(kind, {by, at})`. `kind` is one of `int`, `float64`, `float32`, `approx` (the tolerance class),
  `text`; a list of one of them (`int[]`, `float64[]`, `text[]`: cut at 256 entries); `grid` (listed up to 1,024
  values, else its summary); `cells:<dtype>` (per cell: never listed, given as `{n, sha256}`). `by` is `server`
  (default) or `page`; a page output says in `at` what of the window it was computed from. These are the kinds, owners
  and bounds of `design-0100-plot-spec.md` 11.3 to 11.5, named once.
- **In `page-facts.json`:** `"rules": {"bin.equal_width": {"version": 1, "short": …, "formula": …, "math": …,
  "params": {…}, "outputs": {"edges": {"kind": "float64[]", "by": "server"}}, "code": …, "reference": "bin_edges"}}`.
- **In an answer** nothing changes from 11.4: `numbers["bin.equal_width@1"]["edges"] = {"value": […], "by": "server"}`.
- **Every `DATA` parameter has an output of the same name**, or the rule fails a check: so a number the data decides
  cannot be missing from the specification. The table of 11.1 is generated from the outputs.
- **The page's `numbers` fact** takes its allowed keys from the outputs with `by: 'page'`: the page reads `rules.js`,
  the server reads `page-facts.json`. `renders.FACT_KEYS` and the view cleaner's record keys become the generated
  `record` of the same file (appendix row S7); there is no third copy.
- **`reference` or `pseudocode`, never neither.** A rule names its reference function, or says why it has none.

### 5.4 The tie to the page's methods

`FAMILIES` (`static/js/utils/definitions.js:39-46`) lists, per family, where its ids come from. Each family gains
`prefix` (`bin`, `stat`, `score`, `scale`, `count`, `row`) and `python`: the server's constant for the same list
(`'annzarro.core.binning:METHODS'`), or `null` where the server computes nothing. Then:

- a binning method added to `BINNING_METHODS` fails the existing definitions test until it has words, fails
  `rule-coverage` until it has a rule, fails `rule-reference` until it has a reference function or a stated reason,
  and fails `method-parity` until `annzarro/core/binning.py` lists it too;
- a statistic, a score method or a scaling: the same four;
- a new switch on a colour scale (a key): fails `key-plots-classed` until it names its rule;
- a new colour scale or palette: is `look`, appears in the schema's values by itself, and fails
  `look-scales-have-stops` if the specification cannot give its stops.

## 6. Tools, shapes and words

| Point | Rule | Reason |
|---|---|---|
| One entry per tool | `Tool(function, description, properties, required, budget, needs, errors, returns)` in the table that exists (`annzarro/server/agent/tools.py:291-308`, `register` at `:338`) | the table is already the source of `tools/list` and of the type check (`_shape`, `:119-137`) |
| Bounds in the entry | a property carries `enum`, `minimum`, `maximum`, `maxLength`, `maxItems`, `pattern`, `items`; `_shape` enforces all of them and hands the handler cleaned arguments | today `render`'s limits live in `renders.py:349-363` and `propose_view`'s in `proposal_form.py:73-86`, and the published schema states neither |
| Limit words | a description says `{maxLength}`; the listing fills it from the property | `proposal_tools.py:230-231` types "2000 characters, 20 lines" beside `proposal_form.py:26-28` |
| Budget | on the entry; `limits.BUDGETS` is built from the entries. `budget: None` must be written | a tool missing from the reverse table (`limits.py:30-38`) is unmetered today, silently |
| Errors | one registry `code -> (status, sentence)`; an entry lists its codes | `render_tools.py:48` turns an unlisted code into words by replacing underscores |
| Answer keys | `returns`: each top-level key with one sentence; the reference page is generated from it | `docs/_tools/mcp_page.py:76-117` is a hand table that a test holds one way only |
| A page route | `Shape` beside the route, in the same property vocabulary, with a pure validator made from it | `page_routes.py:269-281` and `view-upload.js:25-30` check the same body by hand twice |
| The contract | `python -m annzarro.server.agent.contract` writes `static/js/agents/contract.json`: routes and bodies, enumerations (levels, modes, phases, claim kinds, render states), limits and lifetimes, header names, id patterns, command templates | the page restates the server's numbers and names in some 15 rows of the audit (appendix A.3, A.4) |
| Words keyed by an enumeration | a page map of words (`CHOICES`, `ENDED_WORDS`, `MODE_WORDS`) is made with `wordsFor(contract.enum, {…})`, which throws when a member is missing or extra | the words stay the page's; their keys cannot drift |
| The bridge | constants both sides of the wire share move to one module, as `annzarro/agent/wait.py` already is | `PROOF_MESSAGE` is typed in `bridge/mcp_stdio.py:41` and `server/agent/grants.py:71` |

## 7. Ports

Python repeats page logic in three places today, and the numbers lane adds a fourth. The rule for all four:

| Port | Page function | Vector file | State |
|---|---|---|---|
| `annzarro/agent/layout_form.py` | `layout-tree.js` | `annzarro/tests/data/layout_form_vectors.json` | exists |
| `annzarro/agent/filter_intent.py` | `subset-carry.js` `dormantOf` | `filter_intent_vectors.json` | exists |
| binning recipes | `binning.js` | `binning_recipe_vectors.json`, which a test holds to every method (`annzarro/tests/core/test_binning_recipe_vectors.py:21`) | exists; the model for the others |
| the request the page sends for a grid, a grouping, boxes | `planGrid` (`static/js/utils/count-plot-model.js:512`), `serverRequest` (`static/js/utils/cell-grouping.js:600`) | `request_vectors.json`, new | plot specification test 8 |

- A port has a vector file written by a Node test from the page's own function, and a pytest that reads it.
- The vectors are generated from the descriptors: one configuration for each value of each enumeration the function
  reads. A test asserts that coverage (as `test_binning_recipe_vectors.py:21` does). So a new Cell Count mode changes
  the vectors and the Python builder fails until it follows.
- This is the one place where a feature costs a second edit. The durable cure, the server mapping a stored
  configuration to its own request so that the page and the evaluator share one mapper, is a product change and is not
  in 0.10.0 (Q43).

## 8. Docs

`docs/reference/panel-schema.md` and `mcp-tools.md` are generated already. `docs/agents.md` is mostly hand prose that
restates structure, and three drifts are live (appendix O6). The rule: prose may explain; a name or a number comes
from the code.

- **Generated blocks**: the panel type table, the data reference table, the finding tables and the settings rows are
  written by directives of `docs/_tools/` from the schema, the finding tables and the policy registry.
- **Numbers**: a role `{limit}` prints a named constant (`{limit}`proposal_form.DESCRIPTION_CHARS``); a bare number
  that equals a registered limit is not allowed in the agent pages.
- **Commands**: usage lines come from argparse (`format_usage`).
- **Checked in pytest, not in a docs build.** No CI job builds the docs (no workflow or gate stage names sphinx), so
  each directive is a plain function that a pytest calls, as `test_docs_mcp.py` already does for the tool page.

## 9. The checks

All run on every L1: Node suites run whole, and the pytest files go under `annzarro/tests/static/` or are pinned
(`scripts/gate.py:509`). "Text" is the failure message, written to say what to do.

| # | Name | Compares | Failure text | Where |
|---|---|---|---|---|
| 1 | `generated-current` (exists, extended) | each committed generated file with its generator's output | "page-facts.json is stale: run `node scripts/gen-panel-schema.mjs`" | Node (`panel-schema.test.mjs`); pytest for `contract.json` |
| 2 | `key-described` (exists, extended) | every key has a sentence; every key an author writes has a `label` | "cell-count.adjust has no label (static/js/panels/schema/cell-count.js)" | Node |
| 3 | `key-plots-classed` | every key resolves to `data` with a rule, `look`, or `none` with `why` (5.2) | "cell-plot.newKey: say what it does to the plot: `plots: 'data'` with `rule`, `'look'`, or `'none'` with `why`" | Node |
| 4 | `rule-coverage` | every id of every family, and every `rule` a key names, is in `rules.js`; every rule is named by a family or a key; every `DATA` parameter has an output; `code` resolves | "binning.quantile_log is offered and has no rule `bin.quantile_log` (static/js/panels/schema/rules.js)" | Node |
| 5 | `rule-reference` | every rule has a `@rule` function of the same version, or `pseudocode`; every `@rule` function names a rule | "bin.equal_width is version 2 in rules.js and 1 in reference.py: update the function, then its number" | pytest |
| 6 | `method-parity` | each family's ids with the Python constant it names | "binning: the page offers ['quantile_log'] that annzarro.core.binning:METHODS lacks" | pytest |
| 7 | `spec-reads-every-key` | for each of the 191 corpus documents and every fixture view: the specification builds, and every `data` key present in a configuration was read by the builder | "cell-count-a: `value.of` is a data key and no rule read it" | pytest |
| 8 | `spec-round-trips` | plot specification test 1 (the exported script reproduces the numbers) and test 8 (the request vectors) | theirs | pytest, browser |
| 9 | `words-follow-shape` | a committed snapshot `panel-schema.words.json`: per key, a hash of its shape (kind, values, bounds, attributes) and of its words (sentence, label). Shape changed and words not: fail | "cell-plot.colorMin changed shape and its sentence did not. Read the sentence; change it, or confirm it: `node scripts/gen-panel-schema.mjs --confirm cell-plot.colorMin`" | Node; the same for tools in pytest |
| 10 | `tool-declared` | every tool has a budget (or `None` written), `returns` equal to the keys a live call answers, `errors` in the registry; every bound of a property is refused by `_shape` before the handler runs; every code raised is registered | "render: `width` 8193 reached the handler: put `maximum` on the property" | pytest |
| 11 | `no-type-literals` | no panel type or provider source type as a string literal in `annzarro/agent/`, `annzarro/server/agent/`, `static/js/agents/`, outside an allow-list with reasons | "renders.py:311 names 'cell-gene-plot': ask the schema (`plot: true`), or add the line to the allow-list with a reason" | pytest (static) |
| 12 | `docs-name-what-exists` | every tool, flag, setting, finding code and panel key in backticks on the agent pages exists; no bare number equals a registered limit | "docs/agents.md:127 names no `https://` form that `panel-sets check` accepts" | pytest |

Check 9 is the operator's "a schema snapshot diff must be accompanied by a description change", without git: the
snapshot is the memory. The confirm command is the deliberate act for a change that leaves the sentence true (Q42).
Check 11 would have caught the Cell-Gene defect. Checks 3, 4 and 7 together are "the rule set covers every binning
method and statistic the page offers"; check 8 is "the plot spec of every fixture view round-trips".

## 10. What a developer does

**Adding a panel option** (a key of a panel's stored configuration):

1. Write the key in the descriptor, `static/js/panels/schema/<type>.js`: kind, sentence, label, default, bounds. A
   Plot Options field goes into the registry instead, where it already needs a label.
2. If the key changes what is computed, name its rule there (`rule`, `param`); if it is only look or bookkeeping, say
   `plots: 'look'` or `plots: 'none'` with a reason. A reference, a factor and a method enumeration need nothing.
3. Run `node scripts/gen-panel-schema.mjs`.

That is the whole of it. The `panel_schema` tool, `check` (types, bounds, references, dataset names), the cleaner that
decides what an agent's set may carry, the card's label, the docs' schema page and the plot specification follow.
What fails if a step is skipped: check 1 (not regenerated), 2 (no sentence or label), 3 (a scalar with no `plots`).

**Adding a method** (a binning method, a statistic): the method's own list and words (as today), a rule in `rules.js`
with its outputs, a reference function or the reason there is none, and the server's list where the server computes
it. Checks 4, 5 and 6 name each missing piece in turn.

**Adding a panel type**: a descriptor and its row in `panel-types.json` (as today), with `plot`, `entity` and
`aspects`. Nothing in the agent layer is edited; check 11 keeps it so.

**Adding or changing a tool or a route**: its entry or `Shape`; `python -m annzarro.server.agent.contract` for a route.

**What an M3 lane in review does now**: finishes as it is (the operator's ruling), and lists in its report the
literals of appendix A it adds. Lanes that start after this design build in the new form.

## 11. Lanes, order and estimate

Agent-days are chosen estimates. Sizes: S up to 1 day, M 1.5 to 2, L 3.

| # | Lane | Size | Days | Touches | Before M3b? |
|---|---|---|---|---|---|
| A | `sot-fixes`: three of the defects (S1, J1, J2; C1 goes with lane C, O6 with H), each with a test that fails first; check 11 with its allow-list | S | 0.5 | `renders.py`, `draw-plan.js`, `draw-guard.js`, one static test | yes; can start today, needs no answer |
| B | `sot-descriptors`: the attributes of section 4, the slot table, the structured `factor`, the grammar's attributes, one descriptor index; the generator; the page's readers (`opened-form.js`, `view-diff.js`, `panel-kinds.js`, `url-history.js`, `stage-plan.js`); check 2 | L | 3 | `static/js/panels/schema/`, `scripts/gen-panel-schema.mjs`, five page modules | yes: the specification reads these attributes |
| C | `sot-check`: `check.py`, `view_form.py`, `renders.py`, `proposal_form.py` read the schema instead of their lists (A.1, A.3); the parity test's classes updated | M | 2 | `annzarro/agent/check.py`, `annzarro/server/agent/` | no; after B. Its loop finding waits for M3b (Q26 (a)) |
| D | `sot-rules`: `rules.js`, the families' `prefix` and `python`, `plots` / `rule` / `aspects`, `inspect-record.js`, `page-facts.json`, `annzarro/agent/facts.py`; checks 1, 3, 4, 6 | M | 2 | `static/js/panels/schema/`, `static/js/utils/definitions.js`, the generator | yes: the registry and the form of an output |
| E | `sot-words`: check 9 and its confirm command | S | 0.5 | the generator, one Node test | no |
| F | `sot-tools`: the `Tool` entry, `_shape`, the error registry, budgets from entries, the reference page from `returns`; check 10 | M | 2 | `annzarro/server/agent/tools.py` and the tool modules, `docs/_tools/mcp_page.py` | no; M3b declares `plot_spec` in whichever form is merged when it reaches its tool step |
| G | `sot-contract`: `Shape` per route, `contract.json`, the page's and the desktop app's readers, the bridge's shared module | L | 3 | `annzarro/server/agent/*_routes.py`, `static/js/agents/`, `annzarro/desktop/electron/` | no; in parallel with M3b |
| H | `sot-docs`: directives, the `{limit}` role, usage from argparse, the finding tables; check 12 | M | 1.5 | `docs/`, `docs/_tools/`, `check.py`, `render.py` | no |

**Total 14.5 agent-days. Before M3b starts: A, B and D, 5.5 days**; B and D touch the same folder and run one after
the other, A beside them. C, E, F, G and H run beside M3b. Checks 5, 7 and 8 are M3b's own (they need the builder).

**What M3b saves.** Its key table (test 3), the skeleton of its registry and the table of 11.1 are made by D:
about 2 of its 19.5 days (12 and 7.5, `design-0100-plot-spec.md` sections 9 and 11.7). Net, the programme grows by
about 12.5 agent-days.

**Amendments owed to `design-0100-plot-spec.md`** (not made here; that file was another designer's during this pass):
section 3 "Versioning" and decision 4 (the registry is `rules.js`, read through `page-facts.json`); section 4 (the
aspect table is the descriptors' `aspects`); test 3 (check 3 and 7 here); test 6 (checks 4 and 5); section 8 (becomes
each rule's `code`); 11.6 (settled by 5.3 here). M3-CONTRACT 3a and its tool tables gain one sentence: shapes are
declared as section 6 says.

**If it must be smaller**, cut in this order: H to the three live drifts and check 12 alone (1 day less); G to the
enumerations and limits, leaving bodies hand-checked (1.5 days less); E. Never A, B, D or checks 3, 4 and 11: without
them the specification and `render` drift silently, which is what the requirement forbids.

## 12. Open questions for the operator (QUESTIONS.md Q40 to Q47)

Each is taken as recommended meanwhile, except where a meanwhile is given.

1. **Q40. Declared shapes without pydantic?** Recommended: yes; the tool table's own JSON-Schema subset, enforced.
2. **Q41. One text for the user's hover and the agent's rule?** Recommended: yes; a rule adds `math` only for precision.
3. **Q42. The confirm command of check 9** (a shape changed, the sentence is still true). Recommended: accept.
4. **Q43. The page's request mapping stays a vector-bound port in 0.10.0?** Recommended: yes; one shared mapper later.
5. **Q44. Where a derived `check` becomes stricter than today, warnings first?** Recommended: yes, in 0.10.0.
6. **Q45. The page-to-server contract (lane G) in 0.10.0, beside M3b?** Recommended: yes. Meanwhile: not started.
7. **Q46. Fix the three defects now (lane A)?** Recommended: yes. Meanwhile: yes; it changes no design.
8. **Q47. A, B and D before M3b (5.5 days), the rest beside it?** Recommended: yes. Meanwhile: M3b stays held.

## Appendix A. The audit

Read at `7244c7e63`. A row cites lines I opened. **Verdict**: DERIVE (from what) or DESCRIBE (where the text or
attribute moves); KEEP where the place is already the one home. **Effort** S, M, L as in section 11; "-> X" means the
work is row X's. `schema/` is `static/js/panels/schema/`; `server/` is `annzarro/server/agent/`; `agents/` is
`static/js/agents/`; `u/` is `static/js/utils/`; `T/` is `annzarro/tests/`. A defect is marked **defect**.

### A.1 `annzarro/agent/check.py`

Its tier 1 walker already reads the schema (`check.py:258-272`, `353-414`): kinds, bounds, values, options, reference
types. What remains by hand is tier 0, tier 2 and one dict.

| # | Where | What it knows | Truth today | Verdict | Effort |
|---|---|---|---|---|---|
| C1 | `check.py:471` `_PANEL_SOURCES` | source type to panel types; omits `group-stat`, `table-stat` (**defect**: no finding for a deleted grouping named through them) | `u/cell-group-source.js:766-771`, `u/group-stat-source.js:757`, `u/panel-references.js:52-54` | DESCRIBE: `names` on each `registerSource`; generator emits `sources` | M |
| C2 | `check.py:1016` | every panel reference is a dependency edge (the page excludes a shown column) | `u/panel-references.js:47` (`VIAS`), `:361-368` | DESCRIBE: `via` on references; the loop finding moves to the element graph (Q26 (a)) | M, in M3b |
| C3 | `check.py:538` | six panel types read a layer by cells | `u/source-registry.js:89-90` | DESCRIBE: type `entity` | S |
| C4 | `check.py:560`, `:640` | which types have a level limit; which Cell Count modes read numbers | `u/count-plot-model.js:92-98` (`MODES`, `numeric`), prose at `schema/cell-count.js:38-39` | DERIVE: generator emits the module's per-mode facts on `mode` | M |
| C5 | `check.py:563` | numeric column kinds; `"numeric"` and `"number"` are emitted by nothing | `annzarro/core/store_details.py:38-57` | DERIVE: a constant exported there | S |
| C6 | `check.py:613-628` | Cell-Gene keys that name a layer (`color`, `size`; `height` is missed) and a gene | `schema/cell-gene.js:27-31` | DESCRIBE: `names` on the string spec; the walker looks it up for any type | M |
| C7 | `check.py:416-424` | the structure of a factor; binning inside it is unchecked | prose only, `schema/cell-count.js:21-26`, which retypes the binning methods | DESCRIBE: `factor` gets `keys` | L |
| C8 | `check.py:455` | only `locked` and `log` of twelve data-reference keys are checked | `schema/vocabulary.js:66-79` | DERIVE: walk them all | S |
| C9 | `check.py:428` | the empty values of a panel reference | `schema/cell-plot.js:85-86` (`noneValue`) | DERIVE | S |
| C10 | `check.py:60`, `:337` | the colour pattern | `static/js/panels/plot-utilities/options-schema.js:146` (the same regex) | DERIVE: generator emits `pattern` on colour options | S |
| C11 | `check.py:157-158`; `server/view_form.py:37` | the panel id pattern, twice | nowhere in the schema | DESCRIBE: `pattern`, `maxLength` on `schema/document.js:48` | S |
| C12 | `check.py:167-169`; `server/view_form.py:60`; `agents/draw-plan.js:29` | a tile id's type is its prefix, three times | `u/deeplink.js:321-324`; prose at `schema/document.js:48` | DERIVE: one function in each language | S |
| C13 | `check.py:198-217` | node kinds and split directions as literals | `schema/document.js:47`, `:51` | DERIVE: the schema's `values` | S |
| C14 | `check.py:219-236` | a split's rules (two children, one pane each, a share above 0, a sum of 100) | prose and `min: 0` at `schema/document.js:42`, `:52-53` | DESCRIBE: `minItems`, `sameLengthAs`, `sumsTo`, `exclusiveMin` | S |
| C15 | `check.py:346`; `server/view_form.py:142` | a margin's sides `t r b l` (`pad` unchecked) | `scripts/gen-panel-schema.mjs:73` | DERIVE: the option's `keys` | S |
| C16 | `check.py:269-271` | an unlinked key is a boolean | `gen-panel-schema.mjs:73` (name only) | DERIVE: emitted as an option | S |
| C17 | `check.py:355-356` | null passes for every key | `schema/vocabulary.js:16-17` (`nullable`) | DERIVE: honour `nullable` (Q44) | M |
| C18 | `check.py:556`, `:572` | `_index` and layer `X` always exist | prose `schema/vocabulary.js:68`; `schema/cell-gene.js:29` | DESCRIBE: the slot table | S |
| C19 | `check.py:533-538`, `:570-598` | what `column` means per slot | prose `schema/vocabulary.js:69` | DESCRIBE: the slot table | M |
| C20 | `check.py:603-610` | Equal aspect is filled at open | `schema/cell-plot.js:92`; `schema/opened-form.js:204` | DERIVE: `filledAtOpen` (J5) | -> J5 |
| C21 | `check.py:722` | which constants name a gene and a cell | `schema/document.js:73-74` | DESCRIBE: `names` | S |
| C22 | `check.py:747-753`, `:763` | large-plot mode, when the page asks first, three fallback numbers | `static/js/panels/plot-utilities/large-plot-controls.js:25-28` | DESCRIBE: type `largeMode`; numbers from the loaded configuration | M |
| C23 | `check.py:950` | the reserved panel types | `static/js/panels/panel-types.json:11-12` | DERIVE: generator emits them | S |
| C24 | `check.py:56` | the label cut, 100 | `annzarro/agent/describe.py:34` | DERIVE: one constant | S |
| C25 | `check.py:358-425` | the nine kinds; an unknown kind passes | `schema/vocabulary.js:23` | DERIVE: assert at load | S |

### A.2 `annzarro/agent/` beside `check.py`, the bridge, the commands

| # | Where | What it knows | Truth today | Verdict | Effort |
|---|---|---|---|---|---|
| G1 | `annzarro/agent/layout_form.py` (whole) | the layout's normal form | `layout-tree.js`; `T/data/layout_form_vectors.json` | KEEP: a port bound by vectors (section 7) | - |
| G2 | `annzarro/agent/filter_intent.py:14` | the text operators | `annzarro/core/subset.py:74` | DERIVE: import | S |
| G3 | `filter_intent.py:15` and the port | `_index`; `dormantOf` | `u/subset-carry.js:33`; `T/data/filter_intent_vectors.json` | KEEP: a port bound by vectors | - |
| G4 | `annzarro/agent/describe.py:51`, `:105-114` | what a matrix holds, by name and dtype | `annzarro/core/matrix_kind.py:33` (decides by values) | DESCRIBE: one function in `matrix_kind.py` | M |
| G5 | `describe.py:96-97` | two limits under names of its own | the schema's `limits` (from `annzarro/core/cost_limits.py:283-288`) | DERIVE: the registry's names | S |
| G6 | `describe.py:372` | `raw` is not shown in plots | nowhere | DESCRIBE: the slot table | S |
| G7 | `annzarro/agent/render.py:42-56`; `annzarro/panel_sets_command.py:90` | the render findings in three dicts, a docstring and a help text | `render.py` itself | DERIVE: one table; help and docs from it | S |
| G8 | `render.py:121` | a tile's end states; `refused` and `nodata` are missing | `u/headless-ready.js:16` | DERIVE: `page-facts.json` `states` | S |
| G9 | `render.py:60`, `:126` | the notice kinds that mean "asks first" | the record's notices, `static/js/app/headless-inspect.js:16-18` | DERIVE: the record marks an asking notice | M |
| G10 | `render.py:40`; `server/render_tools.py:112`; `panel_sets_command.py:54`; `agents/draw-plan.js:18` | the check window, 1440 by 900, four times | `render.py:40` | DERIVE: the constant; the page from the contract | S |
| G11 | `panel_sets_command.py:41`, `:80-96` | a panel type as an example; levels, the finding's keys, exit codes in prose | `check.py:53-55`; the schema | DERIVE | S |
| G12 | `annzarro/agent/handoff.py:48` | the longest link | `u/portable-link.js:15` | DERIVE: a document limit | S |
| G13 | `bridge/mcp_stdio.py:25`, `:40-41`; `bridge/connect.py:15`, `:24`; `bridge/code_file.py:18`; `bridge/figures.py:28-29` | paths, the proof message, the code's shape and life, the figure address and formats | `server/mcp.py:160`, `server/grants.py:71`, `server/pairing.py:22-25`, `server/render_tools.py:22`, `server/render_images.py:18` | DERIVE: one shared module, as `annzarro/agent/wait.py` | S |
| G14 | `annzarro/agent/schema.py:189` | the document grammar as a prose line | the schema's keys | DERIVE | S |

### A.3 `annzarro/server/agent/`, the tools, the policy

| # | Where | What it knows | Truth today | Verdict | Effort |
|---|---|---|---|---|---|
| S1 | `server/renders.py:311` | which tiles are plots; names `cell-gene-plot`, so a `cell-gene` tile is no plot (**defect**) | `panel-types.json:9`; `u/stage-plan.js:17` | DERIVE: type `plot` | S |
| S2 | `server/renders.py:305-316`; `server/proposal_form.py:113-146` | the tile walk, a second and third time | `check.py:186`, `:780` | DERIVE: one walker | S |
| S3 | `server/view_form.py:27` | the user's own keys, by name | `annzarro/agent/schema.py:65-68` (from `owner: 'user'`) | DERIVE | S |
| S4 | `server/view_form.py:29` | keys that hold row names | `schema/table-common.js:24-25` (only `transient`) | DESCRIBE: `holds: 'names'` | S |
| S5 | `server/view_form.py:67`, `:98` | a factor's keys, borrowed from the Cell Grouping; a Count input's lock | `schema/cell-grouping.js:22-31` | DESCRIBE | -> C7 |
| S6 | `server/view_form.py:94` | `history` is not kept | `schema/vocabulary.js:78` (`transient`) | DERIVE | S |
| S7 | `server/view_form.py:38-41`; `server/renders.py:696-700`; `agents/view-upload.js:39`; `agents/draw-record.js:18-26` | the inspect record's keys, four times | a comment, `static/js/app/headless-inspect.js:6-10` | DESCRIBE: `schema/inspect-record.js`; `page-facts.json` `record` | M |
| S8 | `server/tools.py:291-308`, `:444-455`; `server/proposal_tools.py:224-238` | each tool's arguments; the bounds are elsewhere (`renders.py:349-363`, `proposal_form.py:73-86`, `tools.py:146-161`) | the handlers | DESCRIBE: bounds on the property (section 6) | M |
| S9 | `server/proposal_form.py:41` | the argument names of `propose_view`, again | `server/proposal_tools.py:228-232` | DERIVE | S |
| S10 | `server/proposal_tools.py:230-231`; `server/render_tools.py:41`, `:112-117` | limits in sentences | `proposal_form.py:26-28`; `renders.py:41` | DERIVE: filled from the constant | S |
| S11 | `server/limits.py:30-38` | which tool spends which budget, as a reverse table | the tool table | DESCRIBE: `budget` on the entry | S |
| S12 | `server/render_tools.py:35-48`; `server/proposal_tools.py:22-29`; `docs/_tools/mcp_page.py:18-22` | error sentences in two partial tables, a fallback that invents words, and a third table for the docs | the raise sites | DESCRIBE: one registry | M |
| S13 | `server/levels.py:24`; `agents/panel-levels.js:10-11` | the levels and their order | `annzarro/server/policy/agents.py:46` | DERIVE: the registry; the page from the contract | S |
| S14 | `server/levels.py:27`; `agents/proposal-card.js:17`; `schema/document.js:18` | 24 panels, four times | `static/js/app/open-view.js:19` | DERIVE: one document limit | S |
| S15 | `server/levels.py:86-100`; `agents/proposal-auto.js:35` | when a proposal applies unasked; the page repeats a part | `levels.py` | DERIVE: the card carries the server's verdict | M |
| S16 | `annzarro/config/schema.yaml:466-475` | four settings' bounds and words, again | `policy/agents.py:51-52` | DERIVE: one from the other | M |
| S17 | `policy/agents.py:57-70` | lifetimes and multipliers in prose | `server/grants.py:20-21`; `server/renders.py:47-49` | DERIVE: filled from the constants | S |
| S18 | `server/page_routes.py:265-281`; `agents/view-upload.js:25-30`, `:44`; `server/proposal_form.py:38` | a route's body checked on both sides; the page id pattern three times | the route | DESCRIBE: `Shape`; the contract | L |
| S19 | `server/levels.py:25` and `agents/levels-hold.js:6`; `server/renders.py:45` and `agents/draw-run.js:12`; `server/views.py:25` and `agents/view-upload.js:59` | a lease and its renewal, in pairs | the server constant | DERIVE: the contract | S |
| S20 | `server/renders.py:55`; `agents/draw-pick.js:18-22` | the claim kinds | `renders.py` | DERIVE: the contract | S |
| S21 | `annzarro/core/dataset_panel_sets.py:71-74`, `:140` | name and description limits, the view's keys | `schema/document.js:15-16`, `:70-76` | DERIVE: a parity test | S |

### A.4 The page's agent code and the comparison behind the card

The agent code holds no configuration key, source type or slot; its panel knowledge is the rows below.

| # | Where | What it knows | Truth today | Verdict | Effort |
|---|---|---|---|---|---|
| J1 | `agents/draw-plan.js:25` | a plot tile's least height; keyed on `cell-gene-plot` (**defect**: a Cell-Gene tile gets the wrong floor) | measured; nowhere | DESCRIBE: type `tileMinHeight` | S |
| J2 | `agents/draw-guard.js:14`, `:22` | every drawn plot is costed as a Cell Plot; large above 200,000 (**defect**: the page's line is 1,000,000) | `static/js/panels/plot-utilities/large-plot-controls.js:25-28` | DERIVE | S |
| J3 | `agents/panel-kinds.js:5-15`; `schema/opened-form.js:21-29`, `:53-56` | the nine descriptors, imported by hand in two places | `panel-types.json` | DERIVE: one index module, held to `panel-types.json` | S |
| J4 | `schema/opened-form.js:63-66` | each type's default title | each panel's own fallback | DESCRIBE: type `defaultTitle` | S |
| J5 | `schema/opened-form.js:203-210` | six lists of key names that decide a key's class | the descriptors | DESCRIBE: key attributes (section 4) | M |
| J6 | `schema/opened-form.js:256` | fields of a data reference that are memory or words | `schema/vocabulary.js:74-78` | DERIVE: mark them once | S |
| J7 | `u/view-diff.js:101`, `:162` | labels of view keys and panel keys | sentences only, `schema/document.js:73-75` | DESCRIBE: `label` | M |
| J8 | `u/view-diff.js:198` | which types show cells, which genes | nowhere | DESCRIBE: type `entity` | S |
| J9 | `u/view-diff.js:218` | the types a table reference may name | `schema/cell-plot.js:85` | DERIVE: the references' `panelTypes` | S |
| J10 | `u/url-history.js:154-156` | zoom and auto-size keys, by name | `schema/opened-form.js:203-208` | DERIVE: the attributes | S |
| J11 | `static/js/panels/summaries/common.js:49-56` | which keys a summary row shows | beside the summary; held by `T/js/opened-form-wiring.test.mjs:59` | KEEP | - |
| J12 | `agents/connect-prompt.js:307`, `:322`; `agents/unlock-dialog.js:13`, `:23` | "10 minutes", `/mcp`, the `pair` tool, the unlock command, "5 minutes" | `server/pairing.py:25`; `server/owner.py:290` | DERIVE: the contract | S |
| J13 | `agents/connect-prompt.js:21-23`; `annzarro/desktop/electron/agents-logic.js:16-20` | id patterns, the owner header, route prefixes | `server/owner.py:52` | DERIVE: the contract | S |
| J14 | `agents/allow-dialog.js:35-39` | what an allowed agent can do, in sentences | the tool table | DESCRIBE: one sentence per tool group, in the table | M |
| J15 | `agents/proposal-apply.js:20-26` | the ways a proposal ends | `server/proposal_form.py:23-25` | DERIVE: `wordsFor` | S |
| J16 | `agents/panel-activity.js:18` | the server's sentence, parsed by a pattern | the record | DERIVE: the record carries the page as a field | M |
| J17 | `agents/dom.js:29`; `agents/proposal-auto.js:12-14` | a name's length; three Undos in an hour (also `docs/agents.md:614`) | `server/grants.py:24`; nowhere | DERIVE: the contract; the Undo rule DESCRIBE in `levels.py` | S |
| J18 | `u/stage-plan.js:17` | the four plot types | the descriptors | DERIVE: type `plot` | S |
| J19 | `agents/draw-plan.js:32`; `server/render_images.py:15`; `annzarro/headless/panels.py:28` | 8192, three times | the export's limit | DERIVE: one constant | S |

### A.5 Enumerations held twice (page and server)

| # | Where | What it knows | Truth today | Verdict | Effort |
|---|---|---|---|---|---|
| E1 | `u/binning.js:23`, `:54-56`; `annzarro/core/binning.py:38-43` | binning methods, outside, edges from (the order differs), edges within | both; a vector test covers the methods only (`T/core/test_binning_recipe_vectors.py:21`) | DERIVE: check 6 | S |
| E2 | `u/cell-grouping.js:63-64`; `annzarro/core/cell_groups.py:74`, `:335` | small-group modes, rest | both; no test | DERIVE: check 6 | S |
| E3 | `u/cell-grouping.js:56`, `u/cell-gene-model.js:45`; `annzarro/core/group_statistics.py:27-29` | statistics, scalings, row steps | both; held through an oracle (`T/core/test_group_statistics.py:83-84`) | DERIVE: check 6 | S |
| E4 | `u/signature-options.js:39`; `annzarro/core/gene_score.py:99-106` | score methods, down rules | both; a pattern over the Python source (`T/js/signature-options.test.mjs:27-29`) | DERIVE: check 6 | S |
| E5 | `u/subset.js:37`; `annzarro/core/subset.py:74` | the subset operators | both; no test of the lists | DERIVE: check 6 | S |
| E6 | `u/count-plot-model.js:54`; `static/js/panels/cell-count/sets.js:63`; `annzarro/core/cell_groups.py:96` | a set condition's operators, three times | all three | DERIVE: import; check 6 | S |
| E7 | `u/cell-gene-model.js:77` (four); `annzarro/core/group_boxes_groups.py:66` (two) | box arrangements | both | DERIVE: check 6, with the subset stated | S |
| E8 | `static/js/panels/cell-gene/options.js:89-90`; `u/hclust.js:25-26` | linkages and distances, twice | both | DERIVE: import | S |
| E9 | `schema/gene-set.js:11-22` | the Gene Set sections, retyped | `static/js/panels/gene-set-utilities/services/index.js:11-12` | DERIVE: from the adapters | S |
| E10 | `schema/cell-count.js:24` | the binning methods, in a sentence | `u/binning.js:23` | DESCRIBE | -> C7 |
| E11 | `schema/cell-grouping.js:28` | `['clamp']`, a subset kept on purpose | held by `T/js/panel-schema-dedupe.test.mjs:40` | KEEP | - |
| E12 | `scripts/gen-panel-schema.mjs:148` | the built-in slots, retyped | `u/source-registry.js:89-91` | DERIVE: the slot table | S |
| E13 | `u/cell-table-source.js:31`; `u/grouping-entry.js:22`; `u/score-column.js:35` | a source type's name, defined twice | each | DERIVE: one export | S |
| E14 | `annzarro/core/cell_groups.py:86-94`; `u/cell-grouping.js:67` | the fields of a source on the wire | both | DERIVE: the request vectors | -> E15 |
| E15 | `u/count-plot-model.js:512-545`; `u/cell-grouping.js:600-612` | how a stored configuration becomes a server request: only the page knows; the numbers lane needs it in Python | the page | DERIVE: a port bound by vectors (section 7; plot specification test 8) | M, in M3b |
| E16 | `u/definitions.js:30` | the Count Plot's value ids; retypes the share bases | `u/count-plot-model.js:49` | DERIVE | S |

### A.6 The docs

| # | Where | What it knows | Truth today | Verdict | Effort |
|---|---|---|---|---|---|
| O1 | `docs/agents.md:56-66` | nine panel types, each with a second description | the descriptors' `label` and `summary` (`schema/cell-plot.js:33-35`) | DERIVE: a directive | S |
| O2 | `docs/agents.md:163-166` (27 rows from there) | `check`'s finding codes, levels, meanings | written at each finding (`check.py:200`, `:210`, `:1029`) | DESCRIBE: a finding table in `check.py`; the docs from it | M |
| O3 | `docs/agents.md:236-241` | the render findings | `annzarro/agent/render.py:42-56` | DERIVE | S |
| O4 | `docs/agents.md:344-348` | the data slots | the slot table | DERIVE | S |
| O5 | `docs/agents.md:43`, `:68`, `:157-159`, `:533-539`, `:584-589`, `:595` | about 30 numbers | `schema/document.js:15-18`; `check.py:57-58`; `server/grants.py:20-22`; `server/proposal_form.py:26-30`; `annzarro/agent/wait.py:4` | DERIVE: the `{limit}` role | M |
| O6 | `docs/agents.md:127-128`, `:657-659`; `docs/reference/cli.md:163-169` | commands and flags; three live drifts (**defect**): a SET may be an https address, `--app` is missing, `panel-sets schema` and `check` have no section | `annzarro/panel_sets_command.py:38-58`; `annzarro/agent/bridge/command.py:103` | DERIVE: usage from argparse | M |
| O7 | `docs/_tools/mcp_page.py:76-80` (the table from there) | each tool's answer keys and refusals | the handlers; held one way (`T/server/test_docs_mcp.py:32-44` covers arguments) | DESCRIBE: `returns` and `errors` on the entry | -> S8, S12 |
| O8 | `docs/reference/configuration.md:277-281` | the `agent.*` settings, a third time | `policy/agents.py:46-70` | DERIVE: a directive | M |
| O9 | `docs/reference/deep-links.md:240-242` | the panel types and the reserved names | `panel-types.json` | DERIVE | S |
| O10 | (no file) | no CI job builds the docs: no workflow and no gate stage names sphinx | - | DESCRIBE: the checks run in pytest (section 8) | -> H |

### A.7 The designs (planned, not built)

| # | Where | What it plans | Truth today | Verdict | Effort |
|---|---|---|---|---|---|
| P1 | `design-0100-plot-spec.md:102` (section 4) | a closed list of aspects per panel type | the keys' `role`; nothing else | DESCRIBE: the descriptors' `aspects` | in M3b |
| P2 | `design-0100-plot-spec.md:100` | "The registry is a table in `annzarro/agent/plotspec/`" | `u/definitions.js:39-46`; the words at `u/vocabulary.js:1199` | DESCRIBE: `schema/rules.js` (section 5) | M (lane D) |
| P3 | `design-0100-plot-spec.md:212` (test 3) | every key classed "in a table beside the builder" | nowhere | DESCRIBE: the key's `plots` | M (lane D) |
| P4 | `design-0100-plot-spec.md:219` (test 6) | rule registry checks | - | DERIVE: checks 4 and 5 | -> D |
| P5 | `design-0100-plot-spec.md:241` (section 8) | where the math lives, by path and line | the code | DESCRIBE: each rule's `code` | -> D |
| P6 | `design-0100-plot-spec.md:57` | state no document holds, per node | nowhere | DESCRIBE: type `notCaptured` | S |
| P7 | `design-0100-plot-spec.md:329`, section 11.1 | the numbers of each panel type, as a table | - | DERIVE: generated from the rules' outputs | -> D |
| P8 | `design-0100-plot-spec.md:225` (test 8) | the request bodies held equal to the page's | - | DERIVE: the request vectors | -> E15 |
| P9 | `M3-CONTRACT.md:92` (the tool tables), `M2-CONTRACT.md` section 5 | tool tables in the contracts | `server/tools.py:291-308` | DERIVE: the contracts point at the table | S |

**Counts** (114 rows, by the first word of the verdict): DERIVE 75, DESCRIBE 35, KEEP 4. By area: `check.py` 25 (14
derive, 11 describe); other agent modules 14 (10, 2, 2 keep); server 21 (14, 7); page 19 (12, 6, 1 keep);
enumerations 16 (14, 1, 1 keep); docs 10 (7, 3); designs 9 (4, 5). Defects found: C1, S1, J1, J2, O6.
