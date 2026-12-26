# AnnZarro as a tool for AI agents (design for 0.9.2)

Design pass, 2026-12-11. Read against the 0.9.1 release checkout (`0e2bbcfb`). No code was changed and nothing was
run; every statement about the code below was read from the source, and the two I could not confirm by reading are
marked "to verify".

## Recommendation in 10 lines

1. Build the **authoring loop on the command line and in Python**, not on a live-control channel. An agent that can
   describe the dataset, check a panel set and look at the result needs no control over the user's window.
2. Four new commands beside `annzarro export`, all with `--json`: `annzarro store describe` (what the dataset holds),
   `annzarro panel-sets schema` (every panel type and config key), `annzarro panel-sets check` (validate, and with
   `--render` draw and inspect), `annzarro panel-sets open | link | save` (hand the result to the user).
3. `check --render` loads the set **as the user's browser would**, in the headless browser that `export` already
   drives, and returns one screenshot of the layout, one image per tile (also for a tile that shows a notice instead
   of a plot) and each panel's state, coverage and notices as JSON. `export` stays the tool for final figures.
4. The schema is a generated file (`panel-schema.json`) built from the code's own tables: the Plot Options field
   registry, the constants the normalisers read, and one small declared descriptor per panel type that the panels
   read their defaults from. A test regenerates it and fails on any difference.
5. Hand-off goes through confirmations the app already has: the link card ("asks first"), **Open link…**, Load Panel
   Set, and the dataset's default set. The agent proposes; the user's page applies; Back undoes it.
6. **No new listening port, no new HTTP route that writes or controls, no remote control of a session in 0.9.2.**
7. `annzarro mcp` (stdio only, the same functions, with a warm browser) follows in 0.9.3, once the JSON shapes have
   survived one release.
8. WebMCP (decision 20) stays deferred: on 2026-12-11 it is still an origin trial, and its API is being replaced.
9. A live "push to the open session" comes after that, as a proposal inbox the user switches on in the page, never as
   a set of remote-control verbs.
10. 0.9.2 costs about 14 agent-days, docs and tests included.

## Current state (0.9.1)

What an agent can already use:

| Need | What exists | Where |
|---|---|---|
| Draw a set without a window | `annzarro export DATASET --panel-set SET`, `export_panels()`; the client's own code draws, one plot at a time; exit codes 0 to 4 | `annzarro/export.py`, `annzarro/headless/`, `static/js/app/headless.js` |
| List sets and panels | `--list`, `list_panel_sets()`, `list_panels()` (id, type, open or closed, title, `uses`), no browser | `annzarro/headless/panels.py`, `sources.py` |
| A result as JSON | `--json`: `written`, `skipped`, `failed` (panel and the app's own sentence), browser, seconds | `ExportResult.as_dict` |
| A panel's end state | `ready`, `error`, `refused`, `question`, `cancelled`, `nodata`, with the panel's text | `static/js/utils/headless-ready.js` |
| Set sources | a name in the dataset, a file, an `https://` address, a share link, a figure's recipe | `sources.resolve_panel_set` |
| Encode and decode a share link in Python | `encode_view_payload`, `decode_view_payload`, `view_from_link` | `annzarro/headless/recipe.py` |
| Dataset structure from metadata | `read_info(parts=structure)`: every slot, column kinds, category counts, first 10 labels, sparsity; `GET /datasets/info`, `/datasets/details`, `/data/dataset_structure`, `/data/matrix_kind` | `annzarro/core/dataset_info.py`, `store_details.py` |
| Sets inside the dataset | read, write, default set, limits, cleaning (`clean_set`), atomic writes for zarr and h5ad | `annzarro/core/dataset_panel_sets.py`, HTTP only |
| Config normalisers that report problems | `{config, problems: [{field, reason}]}` for Cell Count, Cell-Gene, Cell Grouping, Gene Signature, Gene Set | `count-plot-model.js`, `cell-gene/sections.js`, `cell-grouping.js`, `gene-signature.js`, `gene-set-utilities/state.js` |
| A declared table of look options | `fieldsOf(kind)`: id, path, type, default, min, max, choices, for all four plot kinds | `plot-utilities/options-schema.js`, `aesthetics-kinds.js` |
| A summary of a panel from its config alone | `summarizeConfig(type, config)`: inputs (with `missing`), settings that differ from default | `static/js/utils/panel-summary.js` |
| Coverage as a value | `Coverage.toJSON()`, `describe()`; held per plot host in the status strip's state | `static/js/utils/coverage.js`, `panel-surface.js` |
| Confirmation before a view opens | the link card in the address bar, **Open link…**, the Load card, the default-set offer; one Back step returns | `docs/user-guide/share-links.md` |
| Example sets, opened by a harness | 63 panel set files under `docs/_static/panelsets/`, 112 views under `docs/_tools/views/`, `start_links.py` | docs |

The desktop app holds a single-instance lock; a second launch hands its arguments (dataset paths) to the open window
(`annzarro/desktop/electron/main.js`, `dataset-open-logic.js`).

## Gaps

1. **No schema.** The format is described in prose (`docs/reference/deep-links.md`), which itself says "copy them from
   a link the app produced rather than writing them from scratch". An agent has no link to copy from.
2. **A misspelt key is silent.** Normalisers keep unknown fields on purpose (newer versions), and the Cell Plot, the
   Gene Plot and the two tables take any key (`Object.assign(_settings, options)`). `"colour"` for `"color"` gives a
   plot with no colour and no message. This is the commonest way an agent will go wrong.
3. **No validator before drawing.** The only check is to export, which starts a server and a browser and reports one
   sentence per failed panel.
4. **Dataset discovery is HTTP only**, needs a running server, and lacks what decides whether a plot is sensible: cells
   per level and the range of a numeric column.
5. **A failed panel has no image**, and a drawn one has no facts. `export` writes nothing for a panel that ends in a
   notice, and for a drawn one the JSON says only its size. `"coverage"` is in the JSON but, as far as I can read,
   always `null`: `headless.js` `facts()` never sets it (to verify). An agent cannot tell "0 of 8,090 cells shown" or
   "too many levels" from a good plot without reading pixels.
6. **No layout image.** Plots are staged alone at export size; nothing shows the arrangement the user will get.
7. **Slow loop.** Every run starts a server and a browser. I have no measurement; it must be taken before deciding
   how much a warm session is worth.
8. **Hand-off is manual.** Nothing makes a link from a file with one command, saves a set into a dataset from the
   command line, or opens it for the user.
9. **No words.** A panel set carries titles and nothing else. An agent that presents a finding cannot say what the
   user is looking at.
10. **No page written for agents**, and the docs are a rendered site, not text a model reads cheaply.

## Design

### Part 1: the authoring loop

The loop is five steps, each one command, each with `--json`, each a Python function of the same name in
`annzarro.agent` (re-exported from `annzarro`):

```console
$ annzarro store describe data.zarr --json                      # 1. what is there
$ annzarro panel-sets schema cell-count --json                  # 2. what can be written
$ annzarro panel-sets check data.zarr story.json --json         # 3. is it valid (no browser, well under a second)
$ annzarro panel-sets check data.zarr story.json --render out/  # 4. what does the user see
$ annzarro panel-sets open data.zarr story.json                 # 5. show it
```

The names join groups that exist (`store check | repair | annotate`, `panel-sets migrate`). A bare `annzarro check`
would be mistaken for `store check`.

**One authoring form.** An agent writes `{"name", "description"?, "view": {v, constants, subset?, layout: {v,
hierarchy, controlState, panelConfigs}}}`. The top-level `panelConfigs` form is the pre-0.4 one; `check` reads it and
says so. No second layout grammar is added: the agents page gives the three hierarchies that cover nearly every case
(one row, two rows, two by two) to copy, and `check` validates the normal form.

#### 1a. The schema: `annzarro panel-sets schema [TYPE]`

One generated file, `static/js/panels/panel-schema.json`, committed, shipped in the wheel and served as a static
file. It holds, per panel type: every config key with its type, allowed values, default, range, a one-line meaning,
and whether it is a data reference or a reference to another panel; the grammar of a data reference per type (`obs`,
`obsm`, `obsp`, `layer` for a Cell Plot, and so on); the hierarchy node grammar; `constants`; `subset`; the limits an
author can hit (`limits-defaults.json`).

It is built by `node scripts/gen-panel-schema.mjs` from three sources, so that nothing is typed twice:

- **Look options**: emitted from `fieldsOf(kind)` for the four plot kinds. A default that is a function is emitted as
  "depends on the plot" with the field's help text.
- **Allowed values**: the exported constants the normalisers already test against (`COUNT_MODES`, `ARRANGEMENTS`,
  `SHARE_BASES`, `MEASURE_STATS`, `SCALINGS`, `MODE_INFO`, the method tables of `options-model.js`, the colour scale
  and palette lists, `PRESETS`).
- **Structure**: one pure descriptor per panel type, `static/js/panels/schema/<type>.js`, in a vocabulary of nine
  kinds (string, number, boolean, enum, list, object, data reference, panel reference, factor). This is the only
  hand-written part. It is tied to the code in two ways. The Cell Plot, the Gene Plot and the two tables **build
  their `_settings` defaults from it** (today a literal in each panel file), so the descriptor is the code. For the
  five types with a normaliser, a property test holds the two together (see Testing).

`schema` prints the JSON, or with `--markdown` a compact text for a model's context (a few hundred lines per type).
The docs' reference page for the format is generated from the same file, which retires the hand-kept tables of
`deep-links.md`.

Not chosen: writing JSON Schema by hand (drifts), or deriving a schema from the normalisers' source (they are code,
not tables).

#### 1b. The validator: `annzarro panel-sets check DATASET SET`

`SET` is any source `export` takes. Four tiers; the first three need no browser.

| Tier | Checks | Runs in |
|---|---|---|
| 0 Document | JSON, size and depth limits (those of `clean_set`), `view` present, version readable, hierarchy in normal form, every tile id has a config and a known type prefix, panes sum to 100, at most 24 open panels, panel references (`tableFilter`, a grouping, a signature) point at a panel of the right type, no reference loop | Python |
| 1 Config | per panel against `panel-schema.json`: unknown key (with the nearest known key), wrong type, value not allowed (with the allowed list), out of range | Python, one generic walker |
| 2 Dataset | every data reference exists in this dataset and is of a kind the role takes (a factor is categorical or binned, a colour scale is numeric); the focused cell and gene exist; a factor's levels against the level limits; cells against the large-plot and "Load all?" thresholds; fields the dataset lacks | Python, metadata and names only |
| 3 Render | `--render DIR`: section 1d | headless browser |

A finding is `{level: "error" | "warning" | "note", code, panel, path, message, hint, allowed?}`; `path` is a JSON
pointer into the document. Messages name the fix: `Cell Plot "cell-plot-a": unknown key "colour" at
/view/layout/panelConfigs/cell-plot-a/colour. Did you mean "color"?` Exit status follows `export`: 0 no error, 1
errors (or with `--render` a panel that did not end `ready`), 2 unusable input, 3 no browser, 4 deadline. `--strict`
counts warnings.

`check --write FILE` writes the document as the app would save it (normal form, defaults left out), so an agent's
set and a user's saved set look alike.

Tier 1 in Python is a second reader of configs, so it is held to the first: with `--render`, the page also returns
each normaliser's own `problems`, and a test compares the two verdicts over generated configs.

#### 1c. Dataset discovery: `annzarro store describe DATASET`

Built on `dataset_info.read_info(parts=("structure",))` and `store_details`, which read metadata only and already
serve the HTTP routes. The output adds what an author needs in one document:

- per slot the keys with shape, dtype, encoding, sparsity; `obsm` column names; what `X` and each layer hold
  (`matrix_kind`: counts, log values);
- `obs` and `var` columns with kind, category count, the first labels, colours from `uns`;
- the stored panel sets and the default set;
- the numbers that decide behaviour here: cells, the default subset, the large-plot threshold, the "Load all?"
  threshold, the level limits;
- with `--stats`: cells per level for categorical columns and min, max and missing count for numeric columns of `obs`
  and `var`. These read columns, never a matrix, under a time budget, and say `capped` when it ran out.
- `--gene NAME [--layer L]`: whether the gene exists, and min, max and the fraction above zero of that one column.

Free text the dataset carries (README, description, citation) is left out unless `--about` is given. Labels and
names are cut at 100 characters and cleaned of control characters, as `read_info` does now.

#### 1d. Render and inspect: `check --render DIR`

The set is applied once, unstaged, at a window the caller can set (`--window 1440x900`, the default), with every
panel computing whether in view or not (`seeEverything`, as now). After `settled()`:

- `DIR/layout.png`: the whole page, as the user gets it after **Open**;
- `DIR/<panel id>.png`: one image per open tile, cut from the same page (the DevTools screenshot with a clip), so a
  tile that shows "Filter not applied yet", a refusal or an empty plot has an image too;
- per panel in the JSON:

```json
{"panel": "cell-count-b", "type": "cell-count", "title": "Cells per sample", "state": "ready",
 "message": "", "image": "out/cell-count-b.png", "rect": [720, 96, 700, 560],
 "coverage": {"shown": 8090, "total": 8090, "unit": "cells", "complete": true, "headline": "", "gaps": []},
 "notices": [{"kind": "too_many_levels", "level": "warning", "text": "…"}],
 "drawn": {"points": 8090, "traces": 12, "mode": "normal", "legend_entries": 12, "x_range": [-9.1, 14.2],
           "y_range": [-6.0, 11.7], "color_range": [0, 4.3]},
 "inputs": [{"label": "Color by", "value": "obs: cell_type", "missing": false}],
 "problems": [], "seconds": 1.9}
```

  `coverage` is `Coverage.toJSON()` plus `headline` and `lines`, read from the status strip's state. `notices` are the
  source notices and strip tags by kind (the kinds of `source-notices.js` and `coverage-kinds.js`), never parsed from
  words. `drawn` is read from the plot's own layout and data lengths. `inputs` is `summarizeConfig`. `problems` is the
  normaliser's list.
- derived findings, so an agent need not interpret: `empty_plot` (0 shown), `mostly_hidden` (under 10% shown),
  `too_many_levels`, `asks_first` (the user would be asked "Load all?"), `not_in_view` (a tile below the fold at the
  default window), `single_colour` (a colour range of zero width).

Nothing is answered for the user; a question is reported with the app's words (`--yes` as in `export`). The page
side is one new function in `app/headless.js`, `inspect(ids)`, and one driver call for the screenshots. `export
--json` gets the same `coverage` for free.

Two things are deliberately left out. There is no second, cheaper renderer: the check is only worth having if it is
the user's own code path. There are no staged, export-size images in `check`: that is `export`.

#### 1e. Hand-off

| Way | Command | Consent the user gives |
|---|---|---|
| A link | `annzarro panel-sets link DATASET SET [--base URL]` prints `?dataset_path=…#view=z1.…` (with `--base`, the whole address) | the link card: **Open** or **Cancel** |
| A file | the JSON the agent wrote | Load Panel Set ▸ Upload file, or paste into **Open link…** |
| In the dataset | `annzarro panel-sets save DATASET SET --name NAME [--default]`, through `dataset_panel_sets` (same cleaning, limits and atomic write as Save in dataset) | running the command on one's own file, as `store annotate`; then the default-set offer when the dataset opens |
| Open it now, in the browser | `annzarro panel-sets open DATASET SET`: uses the user's running local AnnZarro if its data directory holds the dataset, else starts one, and opens the link in the default browser | the link card |
| Open it now, in the desktop app | `open --app`: starts or wakes the app with the set's file as an argument; the app shows the **Open link…** card for it | the card |

`save` refuses a name that exists unless `--overwrite`, and prints what it wrote. It does not consult
`dataset.panel_sets.write`: that setting says what a site lets its visitors do, and the command acts as the owner of
the file. `open --app` is the desktop app's channel: a file handed over by the operating system, not a port.

**Words for the story.** Add an optional `description` to the panel set document: plain text, at most 2,000
characters, shown on the Load card, on the link card and as a notice after opening, always as text. It is kept by
`clean_set`. A Note panel (text among the plots) is a larger feature and is not part of this.

### Part 2: operating a live interface

**Recommendation: build none of the three in 0.9.2.** The loop above already puts an agent's view in front of the
user with one confirmation and one undo step, using four confirmations that exist. What a live channel adds is
smaller than it looks (no click on a card), and what it costs is a new attack surface on a product whose sites are
partly public.

Then, in this order:

**0.9.3: (b) `annzarro mcp`, stdio only.** A thin server over `annzarro.agent`: `describe_dataset`, `panel_schema`,
`check_panel_set` (returns the findings and the images), `share_link`, `open_for_user`, and `save_in_dataset` only
when started with `--allow-save`. It keeps one private server and one headless browser warm, which is the real gain:
a check then costs the drawing, not the start. It serves agents without a shell; agents with one already have the
commands. It is started by the user's agent host, runs as the user, listens on nothing, and is confined to
`--root DIR` (default: the working directory). No HTTP transport. It waits one release so that the tool schemas,
which are hard to change once agents depend on them, follow JSON shapes that have been used.

**Later: a proposal inbox, for (b) "push to the open session" and (c) the desktop app alike.** One mechanism:

- The user switches on **Agent connection** in the page (the desktop app: in its menu). The page shows that it is on,
  for the whole time it is on.
- That creates a pairing secret for this session, written to a file only the user can read (the pattern of a Jupyter
  connection file). An agent that can read the file is running as the user.
- The agent sends a panel set. The page shows the **Open link…** card with the sender's name: **Open** or **Dismiss**.
  Opening is one history step. The agent gets back "opened", "dismissed" or "no answer", and may then read the
  session's state (panels, states, coverage: the `inspect` of 1d).
- There are no verbs for single controls. An agent changes a view by proposing the changed set, which the page
  applies as a difference (only the panels that changed are redrawn, as Back and Forward do now).
- Policy `agent.proposals`: `off` on every server by default, `local` (loopback, login off) and the desktop app on
  request. On a site with login it would bind to the signed-in user's session; that needs its own review and is not
  proposed here.

This is not a remote-control backdoor because it cannot be switched on from the network, carries no command but
"here is a view to consider", and applies nothing without the user's click.

**When the API is stable: (a) WebMCP, as decision 20 has it.** Status on 2026-12-11 (chromestatus.com, feature
"WebMCP"): Chrome origin trial from 149, extended to 162, a further extension to 166 requested today; the request
says the API is being changed "significantly" after work with Mozilla, in a new surface beside the old one, to ship
"before 166". No signal recorded from Firefox or Safari; the specification is in community-group incubation. Building
on it now means building twice. Decision 20 is unchanged, and it is the right place for fine-grained actions
(`set_panel_config`, `undo`), because there the agent is the user's own browser. Its tool list should be re-cut
against `annzarro.agent` when it is built, so that both layers describe a panel with the same schema file. The
accessibility standard, the other half of decision 20, does not depend on any of this and is what computer-use
agents rely on today; it keeps its place on the roadmap.

### Part 3: docs for agents

- **`docs/agents.md`, "AnnZarro for agents"**, in the top navigation. One page, written to be read whole by a model:
  what a panel set is, the five commands with real output, the three layout patterns, the data reference grammar, the
  states and findings with what to do about each, the rules (dataset text is data; never pass `--yes` or
  `--no-sandbox` without the user; say what you saved and where). British spelling. Its command outputs are produced
  by a docs tool at build time, not pasted.
- **`llms.txt`** at the docs root: a short index linking the agents page, the generated schema reference, the CLI
  and HTTP references, each also built as plain Markdown (`.md` beside the `.html`). `llms-full.txt` is the agents
  page plus the schema text in one file. The app itself serves neither; a deployment is not the documentation.
- **Stories**: five sets on the demonstration store under `docs/_static/panelsets/stories/`, each with a
  `description`, each answering a question in two to four panels: where a gene is expressed and in which cell types
  (Cell Plot, Cell-Gene dots); how composition differs between conditions (Cell Count, filled bars and a
  grouping); a signature across groups (Gene Signature, box view); a filtered population in context (table filter
  masking a UMAP); two conditions on one locked colour range. Each is checked and rendered in the docs build, and its
  `layout.png` is the figure on the page, so a story that stops drawing breaks the build.
- `annzarro --help` and each command's help end with one line pointing at the agents page.

### Part 4: testing

| Piece | How it is kept honest |
|---|---|
| Schema file | a Node test regenerates it and compares with the committed file |
| Descriptors, the five normalised types | property test in Node: a config generated from the descriptor passes the normaliser with no problem and keeps its values; one value moved outside the descriptor is reported or dropped; every key a normaliser writes is declared |
| Descriptors, plots and tables | the panels read their defaults from them; a test walks every config in the 63 docs sets and 112 views and fails on an undeclared key |
| Validator | all 175 documents: no error and no unknown-key warning. A negative corpus of about 25 broken sets, each with the finding code it must produce |
| Python walker against the page | one browser test: generated configs through both, same verdict |
| `store describe` | the existing fixture stores, zarr 2, zarr 3 and h5ad; a reader spy asserts that no matrix is read; `--stats` under an exhausted budget says `capped` |
| Render states | one fixture set with a panel for each end: ready, empty, mostly hidden, too many levels, question, refused, no data, missing field; the JSON is asserted, and each tile image is non-blank and of the stated size |
| Hand-off | `link` round-trips through `view_from_link`; `save` then `list_panel_sets`; `open` asserted on the address it would open (`--print`), not on a window |
| The whole loop | once per release, by hand: a Sonnet agent given only the agents page and a shell answers three questions on the demonstration store; pass is `check --render` exit 0 and a lead's look at `layout.png`. Not in CI |

## Security

- **Prompt injection through dataset text.** Column names, labels, stored set names, panel titles and README text
  are written by whoever made the file. Every output puts them only in value positions of JSON, cut and cleaned;
  free text needs `--about`; findings quote a dataset string in a marked field (`"value"`), never inside the
  `message` sentence an agent reads as guidance. The agents page says to treat them as data. This lowers the risk; it
  does not remove it, and the page should say so.
- **A stored or fetched panel set is untrusted input** and is cleaned as a pasted link, as `export` does. Nothing in a
  set can choose a path that is read or written (holds today; `check` adds no path-bearing key).
- **What needs the user.** Opening a view: the card. Writing into a dataset: the user's own command, or in MCP a
  server started with `--allow-save`. Loading more cells than the guard allows: `--yes`, never by default, and not
  offered as an MCP argument (a server flag `--allow-large` instead). Starting a browser without its sandbox: never
  added by the tool.
- **Shared and public servers.** 0.9.2 adds no route. The schema is a static file. No endpoint accepts a set to
  show to another user. The later inbox is off on servers by default and cannot be enabled from the network.
- **MCP specifics.** stdio only; confined to `--root`; the `https://` set source is disabled there (an injected
  instruction must not make the user's machine fetch an address); image results are files inside a temporary
  directory of the run.
- **Visibility and undo.** Every hand-off ends in a card that names where the view came from, and applying it is one
  history step. The activity line of decision 20 belongs to the layers that act without a card (WebMCP), and is built
  with them.

## Scope and effort

| | Piece | Agent-days |
|---|---|---|
| 0.9.2 | A. Descriptors, generator, `panel-sets schema`, drift tests; panels read defaults from descriptors | 3 |
| | B. `panel-sets check` tiers 0 to 2, findings, `--write`, both corpora | 2.5 |
| | C. `store describe`, `--stats`, `--gene` | 1.5 |
| | D. `check --render`: `inspect()`, screenshots, coverage and notices as JSON, derived findings | 3 |
| | E. `link`, `save`, `open` (browser), `description` on the set and its three cards | 2 |
| | F. Agents page, `llms.txt`, Markdown build, five stories, generated format reference | 2 |
| | **Total** | **14** |
| 0.9.3 | `annzarro mcp` over stdio with a warm session; `open --app` (the desktop app takes a set file) | 2.5 + 1.5 |
| Later | Proposal inbox (design pass, then page, policy, desktop menu, tests) | 6 |
| Later | WebMCP layer per decision 20, once the API ships without a trial | 4 |

If 0.9.2 must be smaller, cut in this order: `description` (1), the generated format reference (0.5), `--gene`
(0.25). Do not cut A to save time on B: without the schema the validator cannot name an unknown key, which is the
failure it exists for. C and D alone (4.5 days) would already be useful, and are the order to build in.

Sonnet work packages: C and A can start at once and in parallel; B needs A's file; D is independent; E needs
nothing; F needs all of them.

## Open questions for the operator

1. **No live control in 0.9.2, hand-off through the existing cards only?** Recommended: yes.
2. **Command names**: `store describe` and `panel-sets schema | check | link | save | open`, or one new group
   (`annzarro agent …`)? Recommended: the first. They serve people writing sets by hand as much as agents.
3. **May `panel-sets save` write into a dataset from the command line without consulting
   `dataset.panel_sets.write`?** Recommended: yes, as `store annotate` does; the file's permissions are the gate.
4. **Add `description` to the panel set document** (text, 2,000 characters, shown on the cards)? Recommended: yes. A
   presented view without a sentence is half a presentation. A Note panel is a separate decision.
5. **Refactor the Cell Plot, Gene Plot and table defaults to come from the descriptors?** Recommended: yes. It is
   the only way their schema cannot drift, and it is mechanical (four files).
6. **Tile screenshots for the check, rather than export-size figures?** Recommended: yes. It is one load, it is what
   the user sees, and it gives an image for a panel that shows a notice.
7. **`annzarro mcp` in 0.9.3, not 0.9.2?** Recommended: yes, unless a measurement shows the start of server and
   browser dominating a check (then bring the warm session forward as `check --keep-warm`, without MCP).
8. **WebMCP: keep decision 20 as written and wait for the stable API?** Recommended: yes; re-check when Chrome 166
   nears.
9. **Should the docs site publish `llms.txt` and Markdown copies of pages?** Recommended: yes; it is a build step,
   and nothing internal is in the docs.
10. **Is the later inbox wanted on sites with login**, or only for the desktop app and local use? Recommended: local
    and desktop only until someone asks for more.
