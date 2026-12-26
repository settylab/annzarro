# Decisions (nexus integrator, AnnZarro 0.10.0 agent work)

One entry per decision: what, why, alternative. "Provisional" entries are the design's recommended answer to an open
operator question (HANDOVER section 4); the operator confirms them at release validation.

## Provisional answers to open operator questions

| Q | Taken | Source / why |
|---|---|---|
| A1 Q1 hold the channel for later | settled by the milestone order (M1 tools, M2 read and draw, M3 propose) | HANDOVER section 4 |
| A1 Q2 polling as the push | provisional, yes: 2 s while an agent is active; long poll only if measured too slow | recommended |
| A1 Q3 two confirmations for pairing | provisional, yes | recommended |
| A1 Q4 structure and statistics, no values | provisional, yes; scopes refined by amendment 3 (Structure, Images, Values) | recommended + A3 |
| A1 Q5 view upload for get_view behind a tick, off by default | provisional, yes | recommended |
| A1 Q6 no save tool | provisional, yes | recommended |
| A1 Q7 server rendering | replaced by amendment 3: no server rendering, no setting | operator decision |
| A1 Q8 levels above Ask end with the tab; servers cap at Ask | provisional, yes | recommended |
| A1 Q9 no connections without login beyond loopback | replaced by amendment 4: a signed-in user or owner proof; loopback never counts | operator decision |
| A1 Q10 guides wait for the accessibility layer and never click | provisional, yes (M4) | recommended |
| A1 Q11 button name | provisional, **Agents**, icon alone on narrow windows | recommended |
| A1 Q12 token lifetime | provisional, 30 days, 7 days unused; admin may shorten | recommended |
| A2 Q1 ask at most two questions rather than guess | provisional, yes | recommended |
| A2 Q2 machine name only where /status shows it | provisional, yes | recommended |
| A2 Q3 SOCKS through an optional extra | provisional, yes | recommended |
| A2 Q4 no --insecure ever; pin or CA file only | provisional, yes | recommended + HANDOVER section 5 |
| A2 Q5 hello answers everywhere | replaced by amendment 4 "off means absent": no hello when agents are off | operator decision |
| Original Q2 command names | provisional, `store describe`, `panel-sets schema / check / link / save / open` | recommended |
| Original Q3 `panel-sets save` ignores `dataset.panel_sets.write` | provisional, yes (owner of the file, as `store annotate`) | recommended |
| Original Q4 `description` on the panel set (2,000 chars) | provisional, yes | recommended; A1 makes it part of proposals |
| Original Q5 plot/table defaults from descriptors | provisional, yes | recommended |
| Original Q6 tile screenshots for check | provisional, yes | recommended |
| Original Q9 docs publish llms.txt and Markdown copies | provisional, yes | recommended |

## Implementation decisions

- 2026-12-11 **M1 lane split.** What: four implementer lanes (schema, describe+hand-off, render+run(), diff+cards+policy),
  then check (needs the schema file) and docs (needs all). Why: the design's own dependency note (C and A at once, B
  needs A, D independent, E needs nothing, F needs all) and file ownership that keeps merge conflicts small.
  Alternative: one lane per design letter A to F plus G/H (eight lanes), rejected for the 3 to 4 implementer budget.
- 2026-12-11 **M1 policy keys.** What: M1 declares only `agent.connections` (default off, nothing behind it) and
  the route-reach test skeleton; the other `agent.*` keys are declared with the milestone that gives them behaviour.
  Why: off means absent, and a Settings row with no effect is a user-visible setting the design does not ask for in
  M1. Alternative: declare every key named in amendments 1 to 4 now (rejected: shows dead settings for months).
- 2026-12-11 **`description` and the cards go with view-diff.** What: the `description` field on the set and its
  three cards are built in the same lane as `view-diff.js` and "what will change". Why: both edit the Open link… and
  Load cards. Alternative: with link/save/open (rejected: two lanes in the same card files).
- 2026-12-11 **Test gate on the nexus.** What: `scripts/gate.py` is not run as-is; the Slurm job runs the same
  commands from a `git archive` of a commit: full suite = python lane (`pytest -n 5 annzarro/tests --ignore browser`,
  lint under `ANNZARRO_REQUIRE_LINT=1`, `npm test`) plus eight browser shards (`--shard i/8`); per change = the
  touched tests at `-n 2 --dist loadfile`. Why: CI's full-suite job split, but sharded wider for Slurm. Alternative:
  `gate.py L3` on one node (rejected: hours on one node).
- 2026-12-11 **describe: `matrix_kind` from metadata only** (integer dtype, layer name, `uns/log1p`), saying what it
  rests on. Why: the sampled-value classifier reads the matrix, which describe must not. Alternative: sample values
  (rejected: breaks "metadata only").
- 2026-12-11 **describe: "Load all?" threshold reported as decided in the browser** (`limits.load_all_prompt` says so;
  `limits.memory_guard` gives `ui.memory.enforce`). Why: the threshold is computed from free memory in the page, there
  is no server number to report. Alternative: invent a nominal number (rejected: misleading).
- 2026-12-11 **open: a running server is used only when `/api/v1/health` answers on the configured loopback port and
  the configured `server.data_dir` holds the dataset**; otherwise a server is started on 127.0.0.1 with the dataset's
  folder as data directory and its own state directory `<state>/hand-off`. Why: the design's rule, made checkable.
  Alternative: scan ports for any AnnZarro (rejected: could hand the link to another user's server on a shared host).
- 2026-12-11 **link and save pass the set through `clean_set`**, so a store path in a set never reaches a link.
- 2026-12-11 **`annzarro.agent` loads lazily** (`_LAZY` map). The public Python names are parked (QUESTIONS.md Q1);
  meanwhile they live in `annzarro.agent` only and are not re-exported from `annzarro`.
- 2026-12-11 **render: `export` runs on `annzarroHeadless.run()`**; `tests/headless/test_export_flow.py`'s FakeDriver
  double gained a `run()` that replays the old loop through the double's own calls. No assertion changed. Why: the
  loop moved into the page, so a double of the driver must provide it. Alternative: delete the test (rejected).
- 2026-12-11 **docs: own Sphinx extension for the Markdown copies and `llms.txt`** (`docs/_tools/md_build.py`). Why:
  no Markdown builder is in the pinned toolchain, and a new unpinned docs dependency is avoidable. Alternative:
  `sphinx-markdown-builder` (rejected: new dependency).
- 2026-12-11 **docs: command outputs on the agents page are produced at build time against the repo's fixture store**
  (`agent-command` directive). Why: the 5 GB demonstration store is not available to a docs build. Stories are still
  written for the demonstration store and were exported on it (Slurm). Alternative: download the demo store in the
  build (rejected: size, build time).
- 2026-12-11 **docs: `:stub:` blocks** for `schema`, `check` and `check --render` on the agents page until those lanes
  land; all stubs are removed before M1 is called done.
- 2026-12-11 **view-diff: panels matched by id only**; an unrelated view shows all New and the open ones Closed by
  this. Alternative: pair by type and title (rejected: guesses).
- 2026-12-11 **view-diff: a panel's changes come from its summary (`summarizeConfig`) only.** Why: a raw-config
  compare called identical live views Changed (runtime state in configs). Alternative: raw compare (rejected: false
  alarms teach users to ignore the card). Limit: a setting the summary does not list is not shown as changed.
- 2026-12-11 **view-diff: a view silent about focus or subset claims nothing**; the same store by relative and
  absolute path is not a dataset change.
- 2026-12-11 **A share link's view may carry `description`** (optional, plain text, cleaned to 2,000 characters in
  `normalizeView` / `_view_of`). Why: the design shows the description on the link card, and a link carries only a
  view. Alternative: description only in set files (rejected: the link card could never show it). To confirm at
  validation (VALIDATION.md): it adds one optional text field to the link format.
- 2026-12-11 **Description notices are cut at 300 characters** (cards show all of it).
- 2026-12-11 **`agent.connections`: configuration scope, needs a restart, not shown in the admin UI**, because routes
  are registered at start and a live switch could not mean "absent". `--agents` comes with M2.
- 2026-12-11 **Saved-set "what will change" lives in the existing strip pop-over**; the "sets in this dataset"
  section cards are not wired in M1 (follow-up, STATUS).
- 2026-12-11 **Off-means-absent test**: no `agent`/`mcp` word in the served page, no agent/mcp/run path in the state
  tree, no agent route in the URL map. Note for M2: unknown paths answer with the SPA fallback (200 page), so the M2
  agent routes must outrank it, and `hello` must be a real 404 when off (amendment 4).
- 2026-12-11 **Route-reach classification**: `/mcp` and below, or an endpoint in blueprint `agent`, is the agent set;
  all else is rest. M1 asserts the agent set empty and that a bearer header changes no answer of any rest GET route.
- 2026-12-11 **check tier decisions** (schema lane): messages carry no document or dataset text (ids, keys, names only
  in `panel`, `path`, `value`, cleaned to 100 characters); nearest-key hint by `difflib` over schema keys; `null` is
  accepted everywhere ("not set"); `hierarchy_not_normal` and `panes_sum` are warnings (the page rescales); obsm
  columns are checked by position only; at most 25 findings per code, then `findings_truncated`; `--write` writes the
  `clean_set` normal form with Plot Options at default dropped, and nothing when there are errors; names are read
  only for axes up to 3,000,000 entries (`names_not_checked` beyond, and for names that `core/names_gateway.py` does not read).
- 2026-12-11 **Docs set `paper/scale-every-cell-zoom.json`: stray unread key `zoom_range_xy` removed** (`viewport2D`
  already holds it). Why: the schema corpus test flags it as unknown, correctly. Alternative: declare a key the app
  never reads (rejected).
- 2026-12-11 **M1 finishing lanes**: check-render (wire `check --render`, walker-vs-page parity test), dedupe + set
  cards (no constant typed twice; description and "What will change" on the "sets in this dataset" cards), docs second
  pass (generated format reference, stubs, stories checked and rendered). Why: the three gaps left by wave 1 against
  the design's M1 contents.
- 2026-12-11 **dedupe: constants exported from their modules and imported by the descriptors**; `panel-schema.json`
  regenerated byte-identical. New exports `CELL_BUILT_IN_TYPES` / `GENE_BUILT_IN_TYPES` in `source-registry`. Three copies
  kept, each with an equality test: grouping `binning.outside` (`['clamp']`, a deliberate subset of the Count Plot's),
  the Cell Plot's narrower slot list, gene-set `SECTION_IDS` (no module owns it). Import order matters: `cell-group-source`
  before `grouping-entry` in the descriptors.
- 2026-12-11 **Schema corpus test counts the five stories** (68 sets, 180 documents). Why: the docs lane added the
  stories after the schema lane fixed the count; walking them is stricter, not looser.
- 2026-12-11 **check --render**: derived findings `not_in_view` is a note, the others warnings; a panel not ended
  `ready` is the error `panel_not_ready` (exit 1); `--yes` answers only "Load all?" (ask-first computations stay a
  `question`); `--timeout` added, the same option and meaning as `annzarro export --timeout`.
- 2026-12-11 **Walker-vs-page parity classes** (test_schema_parity): U unknown key (schema flags, page keeps: by
  design), K a key the page leaves unread (schema flags), R the page repairs silently (schema flags), S the page is
  stricter (Cell Count `height` format; `value.kind: top_level` needs a factor). S is being closed: the schema and
  walker become at least as strict as the page, so `check` never passes a set the page refuses.
- 2026-12-11 **Parity class S closed**: Cell Count `height` carries a `pattern` (the page's `HEIGHT_CHOICE`, exported
  from its module), and `value` `requires` a factor when `kind` is `top_level`; generic walker codes `bad_format` and
  `key_required`. The parity test now asserts the same verdict for these. Limit (open, M1 report): the page also
  rejects a `top_level` factor whose source is unusable; the walker checks only that a factor is present (tier 2 checks
  that a data reference exists, not whether the page can use it as this factor).
- 2026-12-11 **M2 contract** (`design/agents/M2-CONTRACT.md`): module layout, guard rules, JSON shapes, the M2 tool
  list and lane split, fixed before the M2 lanes start so they build against one set of names. Adds no behaviour to
  amendments 1 to 4; route names the design does not give are parked (Q3).
- 2026-12-11 **bridge**: environment proxies (`HTTPS_PROXY`, `ALL_PROXY`) are never used for a loopback address;
  `--proxy` always is; `--local` connects to `127.0.0.1:<port>` and never through a proxy. `--instance` takes 8 to 32
  hex characters. The default grant name is "agent of <user>". PySocks and `cryptography` join the `test` extra (the
  SOCKS and test-CA tests); PySocks alone is the `socks` extra.
- 2026-12-12 **Filter intent across agent surfaces**: design-0100-filter-intent.md (Fable design agent) is the design;
  its M1 work package changes merged behaviour on purpose: a subset column missing from the dataset goes from the
  error `field_missing` to the warning `subset_not_in_dataset` (the page opens such a set on the default and does not
  refuse it), and the test assertion changes with it. Agents receive the applied subset and a `dormant` count, never
  the intent's content (it can name columns and levels of datasets outside the grant).
- 2026-12-12 **M1 review r1 routing**: check and render-output findings (H1, M1-M4, M6, M7, L1-L4) go to the
  filter-intent M1 lane as its second package (same files); M5 (`run()` vs amendment 3 "One driver") goes to the
  drawing lane: `asksEnd` on for the frame and `check --render`, off for `export` (its behaviour unchanged), and the
  export's draw count renamed so it no longer collides with inspect's `drawn` facts.
- 2026-12-12 **M1 review r2 routing**: H1 (a saved token is sent on loopback after only the public instance check) and
  M5 (`panel-sets open` starts a detached login-off server on the dataset's parent folder) are design gaps on the trust
  model: sent to the Fable design agent. Meanwhile the conservative rule: no token is sent on loopback without the A4
  handshake proof on that connection. The remaining r2 findings (M1-M4, L1-L9) are implementation fixes for a fix
  lane once an implementer slot is free.
- 2026-12-12 **Amendment 5** (Fable design agent) answers review r2's H1 and M5: a token goes only on a connection
  whose far end proved itself on that same connection (HTTPS certificate and host name; the A4 handshake with the
  address from the run file; or `POST /api/v1/agent/prove` keyed by a value derived from the token), and
  `panel-sets open` starts nothing without `--start`, serves one dataset, and stops after 120 minutes idle. Its
  operator questions are Q8 and Q9; the route name `prove` joins Q3.
- 2026-12-12 **DECISIONS-review.md (Fable design agent) supersedes eight earlier entries**, each named there:
  D1 view-diff compares saved-form configs and shows "Other settings: <keys>" and "Layout: arrangement changed" (no
  false Unchanged); D2 `link` / `open` copy the set's description into the link's view, and the field goes to Q10;
  D3 `agent.connections` is a read-only Settings row; D4 the Connect text and the token file carry the full
  32-character instance id (an 8-character prefix can be forged); D5 the default grant name is "AnnZarro bridge"
  (no account name); D6 is amendment 5; D7 is design-0100-filter-intent; D8 a note `column_name_not_checked` where
  obsm columns are checked by position only. Routing: D1, D2(a), D8 to the filter-intent M1 lane; D3 to server-core;
  D4 to the page lane (Connect text) and the bridge; D5 to the bridge.
- 2026-12-12 **M2-CONTRACT 3c** (Fable design pass 3): behind a declared proxy the forwarded host is checked against
  the same list (a proxied site under another name sets `agent.public_url`); agent limits count once per server in
  `<state_dir>/run/limits.json`; "Draw now" is a page-side release of the idle gate, no route; the panel order and
  kind names; `_index` is present, never dormant, on both sides; `always_offered` and the two page meta marks ratified.
- 2026-12-12 **Deliberate test changes in the filter-intent M1 lane** (review M1-fim1 M3; none skipped, xfailed or
  loosened):
  - `tests/agent/test_check.py` NEGATIVE "subset column missing": `error field_missing` → `warning
    subset_not_in_dataset` (design-0100-filter-intent section 3: the page opens such a set on the default).
  - `test_check.py::test_subset_findings_never_error_and_carry_the_column_and_a_hint`: path at the condition
    (`/view/subset/where/0`), not its `col` (review r1 L5).
  - `test_check.py` NEGATIVE "reference loop": now two groupings with the exact code `reference_loop` (tightened,
    review r1 M7); `test_negative_corpus_size` `>= 25` → `>= 30` (more rows, r1 H1).
  - `tests/agent/test_schema.py`: `panelType` → `panelTypes` (one encoding, r1 M3).
  - `tests/integration/test_render_check.py` (Color by): exactly one record with value `cell_type` (the old assertion
    could not fail, r1 L4).
  - `tests/integration/test_check_render.py`: `one_set` includes only the configs a test opens, and `failed_run`
    hides layers from tier 2 so the render still runs and its error tile is tested; a new test asserts that a bad
    layer stops before the browser (r1 M4: tier 2 now checks closed Cell-Gene configs).
  - `tests/js/view-diff.test.mjs`: `equalAspect: true` removed from the live fixture of "a sparse incoming panel" plus
    an assertion added (with the summary default fixed, `true` against absent is a real difference); "(a different
    filter)" → "(different cells)" (r1 L2).
  - `tests/js/panel-summary.test.mjs` first Cell Plot test: `equalAspect` default `false` (the schema's).
- 2026-12-12 **D1 compare rule (filter-intent M1 lane, after re-review M1-fim1-2 H1)**: the saved-form compare covers
  every key of the incoming form filled with its schema default, since opening a view rebuilds a panel from the
  defaults; keys with no default stay out. A descriptor attribute `summarised: true` (provisional, sent to the design
  agent to ratify) marks table filters that the summary already shows, so they are not a second "Other settings" row.
- 2026-12-12 **`summarised` dropped** (re-review M1-fim1-3 H1: it hid table-filter changes that keep the condition
  count). Only the empty-filter spellings are normalised. The view-diff compare goes to the design agent as a refactor
  (four successive reviews found false results in it), to be built before M3's proposal preview.
- 2026-12-12 **M2-CONTRACT 3d and the view-diff design** (Fable design pass 4): waits are bounded for the server (a
  quarter of the request threads, chosen) and for each user (2, chosen), and a wait without room answers at once; the
  "What will change" card is rebuilt on `openedForm`, the function the panels build themselves with
  (design-0100-view-diff.md, replaces D1's saved-form compare), before M3's preview; the summary hides Equal aspect when
  it is the value the page gives those axes.
- 2026-12-12 **Filter-intent M1 lane merged** (15efcee7) after four fresh reviews (M1-fim1, -2, -3, -4). Carried
  forward: (a) to the view-diff refactor (design-0100-view-diff.md, class K5): a data reference's omitted `layer` /
  `stat` reads as unset, while the page pins a gene-score layer and defaults group-stat to mean / X, so re-showing the
  same link reads a false Changed (review M1-fim1-4 M1); (b) a test-only follow-up: a browser test for the welcome
  tile's kept-filter row (review M1-fim1-3 L2).
- 2026-12-12 **M2-CONTRACT 3e and view-diff section 11** (Fable design pass 5): `annzarro start` never hands the
  unlock key to another program (a 0600 run-dir page that refreshes to the key, removed when spent or after 5
  minutes); `state.view_held` lets the page re-send a view the server no longer holds; the loopback Connect address
  takes its scheme from `reach.https`; Equal aspect for written embedding axes stays off (Q11) with a `check` note
  `equal_aspect_unset`; the render check's layout-tree tile sizes are accepted with a docs sentence and a browser test
  that holds them to the real tiles.
- 2026-12-12 **Bridge certificate pin (Q12): option (a) taken by the integrator.** With `--cert-sha256` the leaf
  certificate's SHA-256 alone decides, compared before any request byte, as amendment 2 ("use the fingerprint",
  no `--insecure`) and amendment 5's table say; the bridge lane's "chain, host name AND pin" made a pinned
  `https://127.0.0.1` unusable. Why the integrator and not parked: the design text already says it, it adds no trust
  beyond the pin the user copied from their own page. Q12 stays open for the operator to confirm.
- 2026-12-12 **Merge order for M2**: the drawing branch carries an earlier snapshot of server-core's code (its step 2
  and 3 commits), so server-core merges first after its fix round, then the drawing lane on top; the page and bridge
  lanes are already in. The drawing lane's remaining Pause window (a Pause committed during the in-lock image write) is
  accepted per review M2-draw-3: the plot was fully received before the Pause; L1 makes pause, pause-all and revoke call
  `renders.stop_paused`. One shared lock was rejected: a Pause would then wait behind a 32 MiB write.
- 2026-12-12 **The render check's sizes follow the page's rows (M2-CONTRACT 3f)**, replacing 3e item 5's
  share-of-the-window reading, which the drawing lane's browser measurement disproved (heights off by 14 to 54%).
  Rows stack at their saved height, else the page's initial panel height for the measured room, never under 360; the
  browser test holds plot tiles to a measured bound of at most 0.10, and a set above it returns to design. If
  `initialPanelHeight` cannot be imported in Node, it moves to `utils/layout-tree.js` as an exported pure function that
  `layout-dom.js` calls, with no change of behaviour (integrator's call: allowed, as one function moved, not copied).
- 2026-12-12 **View-diff section 12 and M2-CONTRACT 3g** (Fable design pass 7, every answer probed in a browser,
  job 13977920): (12.1) a tile without a config entry is built from `{}` (main's behaviour, kept); (12.2) the axis rows'
  last resort moves into a pure `completeAxis` the fill ends with, so an opened form never leaves an axis unset;
  (12.3) a table reference is settled against the panels after the open, survivors included (`settleSource`);
  (3g item 1) `check --render` promises each tile as the layout gives it, with its controls hidden (a saved height is
  the page's minimum, and the controls' wrapped height is not modelled); (3g item 2) the plan adds the plot tile's
  measured minimum `PLOT_TILE_MIN` (337), held by a browser assertion. Outside the promise, order only: tiles with their
  controls shown, and a vertical split holding a non-plot tile.
- 2026-12-12 **While Q8 is (b), `connect --code` refuses on plain loopback without a readable run file** before
  anything is sent, with the `NO_PROOF_ON_LOOPBACK` sentence, gated by the same `PROVE_ON_LOOPBACK` switch (review
  M2-bridgefix M3). Why the integrator and not the design agent: it is the conservative reading of Q8's own meanwhile
  (b), adds no route or field, and answering Q8 (a) re-enables both together. The bridge client also refuses a code
  over plain HTTP beyond loopback or through a proxy itself, without waiting for the server to say so (M2; amendment 1's
  transport rule and amendment 5's table).
- 2026-12-12 **The M2 red-team pass (HANDOVER 9a: "a Fable red-team pass") runs on Opus 5.5, not Fable.** Fable 5.2 started
  it on 59475a62 and was stopped mid-run by its own safety filter, which blocks security testing. It offered to switch the
  session's model, which would have changed the operator's configuration, and that was declined. Its probes are kept under
  `work/annzarro-v0100/redteam/` and its unproven leads went to a fresh Opus 5.5 red-team agent as leads, not conclusions.
  Q13 asks the operator whether that substitution stands.
- 2026-12-12 **Figure reads are metered on their own** (integrator, a gap in the red-team fix design L11: "metered as a
  tool call" and "the 41st read in a minute is refused" disagree). `resources/read` has a per-grant counter of 40 reads a
  minute (chosen) that does not spend the 6 tool calls, plus a byte cap of 20 x `agent.render_max_mb` per grant and hour
  (chosen) over reads and inline check images together. Sharing the tool counter would make the bridge unable to fetch
  one 12-plot result.
- 2026-12-12 **Integrator rulings on the server lane's red-team-fix gaps:** (Q1) the serving code declares its listeners;
  with none declared the run file is written as before only for a loopback or wildcard host, else agents are off with
  login off; (Q2) under a declared proxy a request with no X-Forwarded-For is refused but spends and revokes nothing
  (revoking a local user's grant would turn the rule against the owner); (Q3) the `owner: "user"` schema mark is the
  drawing lane's, read by the server's view normaliser; (Q4) app-written row-name lists never reach `get_view`, and a cut
  list carries `<key>_total`; (Q6) `GET hello` stays public, only the proof routes apply `host_known`; (Q7) one Host-rule
  module, `annzarro/server/host_rule.py`, whose not-hosted part the 0.9.x patch carries under the same names.
- 2026-12-12 (M3) M3-CONTRACT.md (Fable design, ninth pass) adopted for the M3 lanes. Its "decided, open to a veto" list (section 15) stands meanwhile: Pause keeps pending cards; a reviewed proposal is not superseded and does not expire; a result's detail follows the Images scope; a card for another dataset offers Decline only; no apply without a page-computed hash; a preview that loses its proposal closes; a `replace` with any `subset` key always asks; three Undos return an agent to Ask; the cap's default without sign-in is `change`; **Add this dataset** on a row; the endpoint file holds no address and `--app` needs no code; no hidden window without a main window. Owner tokens end 7 days after the unlock or 24 hours unused (Q17). Lane branches are `local/v0100-m3-*` while the integration branch is held local.
- 2026-12-12 (0.10) m2tail accepted after a fresh review (MERGE, no blockers). Review N1 accepted as intended: with login on, `host_known` also admits `server.allowed_hosts` on a not-hosted server; the names are operator-declared and the machine names, configured host and `public_url` were already admitted there. Follow-up for a later cleanup: `host_known` and the Host rule parse a `Host` value with two parsers (lenient `_host_of`, strict regex); one parser.
- 2026-12-13 (operator, via the laptop) Links in datasets stay followed by default; main 5a620ea1's `server.follow_symlinks_outside` (default true) keeps reads inside the data folders when false. The agent branch adds no link rule of its own (checked: no agent code refuses a dataset link). Routes and agent tools never return a library's exception text; our own messages are `UserFacingError` (lane errtext applies it to agent-branch code).
- 2026-12-13 (M3) Owner-token end (contract 11) versus "a refusal writes nothing" (3h): an expired owner token is refused **and** its row is removed in that step, one write per token end (contract 11); this is the one exception to 3h's rule. A wrong or unknown token never writes. (review-m3levels2 N3)
- 2026-12-13 (operator, via the laptop) The public branch was rebuilt without the red-team write-up and force-pushed (`ae22f010`, from `e1ac64a1` with the main merge redone; tree equal to `8fd3909a` minus that file). Write-ups stay off GitHub. There is no 0.9.4: the not-hosted Host rule ships with 0.10.0 only, from this branch. Q20 answered: main's `ANNZARRO_ELECTRON_MODE` line replaces the desktop lane's own commit when `dominik/s37-electron-mode` merges; desktop `dataset.panel_sets.write` default stays `all` (corrected the same day; an earlier relay said OFF).
- 2026-12-13 (operator, via the laptop) Q17 to Q19 answered: lifetimes configurable with the same defaults (keys `agent.owner_max_age_h`, `agent.owner_idle_h`; levels lane); desktop agents on from the first start only with the Host rule in the same release, pinned by a foreign-Host test; history keeps the whole filter.
- 2026-12-13 **Four designed limits were dropped by M2-CONTRACT 3h item 7 and are recorded here, each with its reason; the operator is asked in QUESTIONS Q21.** They were removed on the eighth design pass (2026-12-12) without an entry in this file, which was wrong: dropping a limit the design states is a change of the security model (HANDOVER section 5) and belongs before the operator. Until Q21 is answered they stay dropped (its option (a)) and no code changes. The common reason is one principle, now in M2-CONTRACT section 2: nothing a caller does without proving who it is may change what another party holds, or refuse another party's right secret. A limit may delay; it never voids, and it never counts a right secret as a wrong one. The alternative in every case is to restore the limit as designed and accept that whoever can reach the route can use it against the owner.
  - **(1) A pairing code is void after 5 wrong tries** (amendment 1, pairing step 1 and the threat table; M2-CONTRACT section 4). *Dropped.* A wrong try needs no proof of anything, so the limit let anyone who can reach `pair` void the owner's code, again for every new code and for as long as they liked: the owner could never pair by code. The lane had first judged this a bounded nuisance; it is not bounded in time. What keeps guessing hopeless instead: the code's size, its ten minutes, one use, the slow hash, and a count of tries that delays and never voids (now 3j item 1: 10 slow tries a minute for a code, reachable only by a try that names the code). Test that holds the current rule: `test_agent_grants.py::test_no_number_of_wrong_tries_voids_the_code` (the right code pairs after any number of wrong ones).
  - **(2) An unlock key: 5 wrong keys a minute for an address, then 429** (amendment 4, "The locked state" and its tests; M2-CONTRACT section 3, `POST owner`). *Dropped.* The key has 128 bits, lives 5 minutes and works once; a guess limit adds nothing that can be measured against 2^128. The count was by address, and on loopback one address is every user of the machine and every tunnel: five wrong keys a minute from anyone kept the owner from unlocking their own page, for as long as the sender went on. A right key is now accepted whatever came before, and a wrong one writes nothing. Test: `test_agent_owner.py::test_a_hundred_wrong_keys_cost_the_right_one_nothing_and_write_nothing`.
  - **(3) `prove`: 30 requests a minute for an address** (amendment 5 Part A; M2-CONTRACT 3c item 2). *Dropped.* The route costs one HMAC, writes nothing and gives nothing to guess (its key is derived from a 256-bit token; an unknown grant gets an answer of the same shape). A bridge calls it before every connection that carries a token, so a count by address on loopback or behind a tunnel let one caller keep every agent there from proving its server, which stops every agent. Test: `test_agent_prove.py::test_prove_has_no_limit_and_writes_nothing`.
  - **(4) `local/hello`: 30 requests a minute for an address** (M2-CONTRACT 3c item 2, a number that pass chose; no amendment states it). *Dropped,* for the reason of (3): it is the first step of `agent unlock` and `connect --local`, and a count by address let any local user keep the owner from both. What made the count unnecessary: the handshake nonce is stateless and only a nonce whose proof verified is recorded, so a caller without the run secret can fill no table. Test: `test_agent_owner.py::test_ten_thousand_hellos_take_nothing_from_the_next_unlock`.
  - **(5) Pairing tries counted once for the whole server** (M2-CONTRACT 3c item 2: "a limit the design gives as a number is counted once for the server"). *Changed to a count in each worker.* A count for the server is a file every worker writes under a lock; for a caller that has proved nothing that turns a flood of refused requests into file writes and lock waits on the store all workers share, which is a second way to slow everyone. So nothing a refused, unproven request does is written. The cost is that the number holds for a worker, not for the server; the guessing arithmetic is made for 64 workers (3j item 2), and the hosting checklist says it. Limits on a party that has proved itself, a grant, are still counted once for the server.
  - What follows for the tests: the four named tests assert the property the current rule gives (a right secret is accepted after any number of wrong ones, and refusals write nothing), not the designed numbers. `test_agent_limits.py::test_a_thousand_proves_of_one_address_in_one_worker_write_the_file_at_most_31_times` asserts a bound that can no longer be reached, since `prove` writes nothing; the tests lane replaces it with the assertion that the file is written 0 times, and names the change. Under Q21 (b) or (c) the assertions return to the designed numbers.
- 2026-12-13 **M2-CONTRACT 3h is in the repository** (design pass 11): the rules written after the security review of M2, each with its reason, as section 3h; the text they overrode in sections 0 to 4 and in amendments 1, 4 and 5 is edited in place and dated, so each thing has one current rule; M3-CONTRACT no longer cites a section outside the repository. The review's own write-up stays off the repository.
- 2026-12-13 **M2-CONTRACT 3i, 3j, 3k** (design pass 11, from the laptop's evaluation of M2). (3i) The one limit of 6 tool calls a minute, which amendment 1 gave for proposals, becomes budgets by kind: read 60, work 12, wait 20, draw 6, propose 6, figures 40 a minute for a grant (all but propose and figures chosen); a malformed call costs one read; a call the budget refuses costs nothing; `whoami`, `tools/list` and the docs tell the agent. Alternative: raise the one number (rejected: a number right for reads is wrong for proposals). (3j) The pairing budget belongs to the code: the code is 16 characters, the first 8 find it, and only a try that names a code can spend its 10 slow tries a minute, so no count by address is left for anyone to exhaust. Alternative: a hint in the 429, or charging only well-formed misses (rejected: neither stops a flood of well-formed codes); a 128-bit code without any limit (not taken: it would settle Q21 for the code before the operator answers). And the rule for where a limit is counted: a proven party once for the server, an unproven caller in a worker, with the checklist sentence. (3k) The pairing code is never on a command line: the bridge makes a private folder, the agent writes the code into a file there with its file tool, and `--code CODE` is removed; a shell-only agent keeps a stated exposure. Alternative: the pipe from `printf` alone (rejected: an agent's shell tool holds the whole line as one argument). A server that terminates TLS is a code case on loopback too, and the page is held to the bridge's rule by a test in both directions.
- 2026-12-13 **M2-CONTRACT 3l, pending the operator (QUESTIONS Q23):** the server's own files are never dataset content. What: a read for a dataset whose final real path lies in the state, cache or configuration folder is refused, links followed or not, in `core/store_confine.py`; every other link is followed as the operator decided. Why: file modes decide which accounts open those files, not what the server reads for a request. Alternatives: confine reads when agents are on and login is off; accept and document. Nothing is built until the answer.
- 2026-12-13 (laptop's evaluation of M2, item 5, L4) **The unlock key in the browser's history.** The `?key=` link of `annzarro agent unlock` can stay in the browser's history. Accepted: the key is used once, lives 5 minutes and is spent the moment the page takes it, so what history keeps is a spent key. No change.
- 2026-12-15 (integrator, lane C review 2) A closed panel read through a source: the page reads it through all five
  providers (cell-group, table, gene-score, group-stat, table-stat; shown in Node), so the old `reference_closed`
  warning, "the filter is not applied until it is reopened", is false and goes. In its place, one warning where the page
  really differs: a reference that reads a closed table is built in the background, and a large one asks first or is
  refused (closed-table.js, table-resolver.js). Groupings and signatures give no finding. This changes existing
  findings, listed in lane C's report.
- 2026-12-15 (integrator) The plot specification's suites and L1: the pick budget stays (python 1553 worker seconds, the
  2026-12-13 rule). test_graph.py and test_reference_stats.py are in L1 (1551.2 planned); the other plotspec suites
  (test_cases.py, test_reference_bins.py and the later M3b suites) run at L3 and in the full gate. The laptop may raise
  the budget to take them into L1.
- 2026-12-13 (ev-tests) L1 and the agent suites: the pick budgets stay (python 1553, browser 945 worker seconds), so the
  agent suites do not all fit. L1 lists them security first (annzarro/tests/utils/test_layers_l1.py, AGENT_SUITES and
  AGENT_PAGE_TESTS; hand-listed, since the coverage map predates them): route reach, off means absent, host rule, guards,
  owner, account and unknown-key tokens, pairing code, prove, limits, budgets, error text, check, and the token and pairing
  tests of test_agent_grants.py. Python L3 only: the rest of test_agent_grants.py, may_draw, listeners, owner_settings,
  exposed, stop_process, state_dir, render_tools, view_form, desktop, desktop_start, names, values_off, poisoned, svg, mcp,
  proposals, renders, handoff, handoff_start, agent/describe, check_render_cli, handoff_3h, stories, help_pointer,
  utils/loopback and the whole of agent/bridge. Browser L3 only: most of test_agents_page.py, svg_export, stage, lane,
  stage_login, stage_calls_nobody, owner_lifetime, cannot_start. The laptop may raise the budget to take them all.
- 2026-12-13 (ev-l1; operator on eval item 15) L1 holds two tests that use the agent interface end to end:
  `server/test_agent_flow.py` (pair, Allow, the read tools on the real store, the guards, revoke; with and without sign-in) and
  `browser/test_agent_flow_page.py` (unlock with the CLI's key, Allow, read, draw, Lock). They replace in L1, not in L3, the
  five grant happy-path tests and the five page tests of unlock, Allow without a dataset and Lock that they cover (one of
  those, the two-browser Lock, also showed that opening the panel asks at once: `js/agents-desktop-page.test.mjs` does now). The page
  tests of agent text as markup, of the header over HTTPS, of off and of a hidden `hello` stay. The browser lane's planned
  budget in the manifest goes from 753.3 to 760 worker seconds (the pick budgets 1553 and 945 stay).
- 2026-12-13 (operator's decision on review M2 item 21) L1 on Python 3.13 runs as two parallel CI jobs, A (browser lane)
  and B (everything else), and a job named `L1 (Python 3.13)` that fails unless both passed, so the required check keeps
  its name. The 600 s limit is `gate.py`'s own time and holds per job; local `gate L1` runs both lanes. The canary set
  runs in job B, which is the shorter job without it. Gate times measured on ubuntu-24.04: job A 342 to 392 s
  (four runs), job B 250 to 377 s (three), one job for both 500 to 799 s (four). `check-l3-green.sh` reads only the full
  suite and is unchanged. Rule for a new test: `design/agents/CI.md`.
- 2026-12-13 (ev-l1time, review M2 item 21) L1 time is cut where no coverage is lost. Test stores are built once per run
  and copied (`annzarro/tests/store_cache.py`), the test apps hash their two passwords once a process, one test parses the
  config schema once, and the gate's two manifest collections run side by side. Left out of L1: only
  10 entries of four hygiene files that the static stage already runs. Not taken, after the review of this lane: 29 ids
  whose behaviour L1 asserts only in part elsewhere (5 layout variants, 23 owner-mode variants of three agent refusal
  lists, one browser clipboard test) stay listed; and a cut of tests by line coverage (a reading of the assertions found
  that most of those tests assert something no other L1 test does). The guards of the two jobs and of the store cache
  run in the static stage (`STATIC_PINS`).
- 2026-12-13 (M2 eval items 10, 12; review of lane ev-wait) Agents receive dataset names, never server paths: every string of a tool's answer is rewritten at the MCP boundary, in one pass, dataset labels, panel-set names and text the agent itself sent included, so one that quotes a server path reaches the agent altered. Why: the rewrite runs on the whole answer at its one exit, so that a path cannot slip out through a field nobody listed, and a path quoted in free text cannot be told from the server's own (accepted for the goal). The one shared loopback predicate (`utils/loopback.is_loopback`) also accepts a zone suffix (`127.0.0.1%x`, `::1%`) for every caller and answers False for no address where two callers raised; neither changes a reachable case. Guard and routes core read an IPv4-mapped loopback as not loopback (fail closed), as before.
- 2026-12-13 (operator, item 4) Three limits that contract 3h dropped stay dropped: the pairing code voided after 5 wrong tries, the unlock key at 5 a minute, and `prove` and `local/hello` at 30 a minute. Why: any unauthenticated caller could trip them to void the owner's code or lock the owner out. Brute force is already hopeless against 128-bit secrets and against a 40-bit code that works once and expires within 10 minutes. The budgets on mass guessing stay; no single local user may be able to exhaust a pairing budget (item 5-L1).
- 2026-12-13 (operator, item 4) Restored: the tries of a pairing code are counted once for the whole server, so N gunicorn workers give one budget of 10 a minute, not N (supersedes the per-worker count of M2-CONTRACT 3j item 2). How: `limits.code_try` keeps the stamps in `<state_dir>/run/limits.json` under `codes`, keyed by the code's finder, under the file's lock, beside the call budgets. Only a try that finds a live code counts; a try that finds none hashes nothing slowly and writes nothing; a refused try is not counted; a count goes when it is stale or its code is gone; the slow hash runs outside the lock; a try that cannot be counted is refused.
- 2026-12-13 (operator, item 13) **Agents follow the login's transport rule.** This supersedes amendment 1's transport
  rule (no pairing and no token over plain HTTP from beyond loopback) for servers with sign-in on, and the interim that
  refused agents there. Why, in the operator's words relayed: campus networks often cannot get trusted certificates, and
  admins keep traffic inside the campus readable to themselves only; the login protects against peers; an agent token is
  no more exposed than the session cookie, which reaches further than the token does. Login off, loopback and `--local`
  are unchanged. Readings taken by the implementing lane: (a) "where a server accepts sign-in over plain HTTP" means
  `auth.enabled` and `auth.cookie_secure` not forced on; (b) "plain HTTP" is not HTTPS (as below, behind the declared
  `server.proxy_count`) and not loopback by the L1 rule, so an undeclared proxy is plain HTTP; a secret sent so is no
  longer spent on a sign-in server. (c) Lifetimes, chosen: `agent.http_max_age_h` 24 (1 to 720),
  `agent.http_idle_h` 2 (1 to 168, not above the other), a value outside stops the start (as Q17); otherwise 30 days
  and 7 days. A grant takes them at its making over plain HTTP, or at its first use over it: from then on, sticky, the
  absolute time counted from that moment (never later than its old end), the idle time from each use. Counting from the
  first plain-HTTP use, not from the grant's making, is so that an older grant is not ended by the request that marks
  it. The setting is re-applied to marked grants at each start. (d) The bridge: beyond loopback over plain HTTP it sends a
  code or a token only where `hello` says `transport: "http"` and pairing is open (so a server that thinks it sees
  loopback or HTTPS, behind a port forwarder, is refused), and before the token it asks `prove` on the same connection.
  (e) Open: Q8 stands, so `agent connect` still sends no code to plain loopback without a run file and the SSH tunnel
  works for an MCP client's `pair` tool only; a page reached through a tunnel offers no code. The sentence agents relay
  says so (integrator, after the operator's rule that agents are never told something that does not work).
  The transport rule (item 13) is in L1 as a covering test, not the two whole plain-HTTP files (about 63 s measured against 7.9 s
  of room): the server's side is the end of `server/test_agent_flow.py`, the bridge's is four ids of
  `agent/bridge/test_plain_http.py` (python planned 1548.5 of 1553).

  For agents, "HTTPS" is stricter than the session cookie's `Secure` flag (integrator, after review): a request counts
  as HTTPS only where the server terminates TLS itself or `server.proxy_count` declares the proxy. gunicorn believes
  `X-Forwarded-Proto: https` from any peer on the same machine, which would give an agent behind an undeclared forwarder
  the 30-day lifetimes. The cookie and CSRF keep following `request.is_secure`: distrusting the header there would break
  a working 0.9 deployment behind an undeclared TLS proxy (every change refused), which item 13 does not ask for.
- 2026-12-13 (M2 item 17, laptop LQ11) **What AnnZarro writes in the state and cache directories is 0600 (folders 0700), whatever the umask** (`annzarro/utils/private_files.py`; before, the server log was 0664 or 0644, and at umask 002 the log made a fresh state directory group-writable, which turned agents off). Missing parents are made 0700 too. What an earlier version left open in AnnZarro's own folders, the log and its rotated copies is closed at the next start. Never changed: the mode of the state directory (operator's rule), a folder named by `server.log_file`, `server.cache_dir` or `server.panel_sets_dir` itself, a link's target, another user's file, a device. Shared on purpose, keeping the umask: datasets and what is written into them (`uns/annzarro/panel_sets`, `annotate`), panel sets in `<data_dir>/sessions` or a folder a group can enter, the default data folder; output the user names on the command line is as before. A new panel set in a folder closed to others is 0600 (an existing one keeps its mode). Accepted: a log reader under another account loses the file (stderr carries the same lines).
- 2026-12-14 (operator, Q23 = (a); built in lane q23) **The server's own files are never dataset content** (M2-CONTRACT 3l): the state folder (run directory and run file, owner tokens, grants, panel sets, logs), the cache folder, the configuration folders, the users table and the log are never read for a dataset, whatever links point there and whatever `server.follow_symlinks_outside` says; links are otherwise followed by default. Readings taken by the lane: (a) also own, wherever they lie: the key file beside the users file, the admin state, a configured `panel_sets_dir`, a `log_file` with its rotations, every configuration file that was loaded, the TLS certificate and key; `<data_dir>/sessions` while it is the panel-sets folder. (b) A data folder strictly inside an own folder is data; of one that IS an own folder (and of datasets under a legacy `sessions/` panel-sets folder) only the datasets are data, zarr stores and `.h5ad` files. (f) `~/.annzarro` is own wherever the state folder is. (g) With own folders to keep, the walk looks at every component every time (no directory cache), so a swapped directory is seen at once. (c) "Answered as the confined read is today" is taken per route: the refusal has the status and words a confined read gets on that route, which on many is a generic sentence (500, 400 or 422) and names "AnnZarro's own files" only where a confined read names the data folders; a listing or folder browse of an own folder is 403 `access_denied`. (d) The dataset details answer no longer names the target of a link that leads into an own folder. (e) An `.h5ad` file's links to other files are followed to each place HDF5 may look; a file that leads to more than 64 others is refused (chosen).
- 2026-12-14 (lane q23; readings of 3l, not operator decisions) (h) An `.h5ad` file is never refused for the number of files its links lead to, and no linked file is left unjudged: the walk goes through every file the links lead to (hops included). The links of each file are read once and remembered by its identity (device, inode, mtime, ctime, size; a file changed within five seconds is not remembered); where they lead is resolved again at every judgment. A file with N linked files costs N reads of object trees the first time and about one stat each after. (i) A link root also compares what it leads to (a followed stat) at every check. (j) A listing leaves out every folder the server owns (not only state, panel sets and cache) by name; the details of a named path are judged as a whole. (k) An admin cannot add a data directory inside a folder the server owns. (l) Under zarr 2 the store checks `listdir`, `in` and `getsize` as zarr 3 checks `list_dir`, `exists` and `getsize`. (m) Hard links: the files named individually are caught by identity; another hard link into an own folder is stopped only by the operating system (`protected_hardlinks` on Linux).
- 2026-12-15 (lane q23; readings of 3l, not operator decisions) (n) The names in an `.h5ad` are resolved as HDF5 resolves them: a file reached by a link is walked with its relative names looked for beside the name HDF5 opened it with (the link, not its target), and one file reached from two directories is walked twice. (o) A link whose name cannot be read (a virtual source that is not UTF-8, a member that cannot be listed) refuses the file, links followed or not; only a member object HDF5 cannot open is passed over. (p) The remembered links of a file are keyed by the identity of the file as it was opened (not of what the path named before), are not kept for a driver without a descriptor, and a list above 4096 links, or beyond 65536 links in all, is not kept. (q) A linked file is opened only if it is a regular file, with either locking setting; a file with HDF5's signature that cannot be opened refuses the file. (r) A printf source (`%b`) is a pattern in the stored name only; `%%` in a directory is literal. Where HDF5 looks for a name is in M2-CONTRACT 3l ("Names in an .h5ad"). (s) The readers name the plain file driver (`driver="sec2"`); the start log says when `HDF5_DRIVER`, `HDF5_DRIVER_CONFIG`, `HDF5_VOL_CONNECTOR` or `HDF5_PLUGIN_PATH` is set. (t) An external-storage name of 255 bytes or more is unjudgeable (h5py returns at most 256 bytes of it, HDF5 uses all); a file that cannot be judged is refused with its own sentence, not the own-files one. (u) Prefix variables are read as a superset: whole and split on the path separator, each as it stands and with `${ORIGIN}` substituted. (v) A pipe swapped in between the walk's type check and its open blocks one thread; no content is read (a limit, like the one-open race).
- 2026-12-15 (lane q23; readings of 3l, not operator decisions) (w) Objects are also reached by object reference (an attribute that refers to a dataset: a legacy categorical's categories), and the walk follows them; a reference that cannot be followed makes the file unjudgeable. (x) One guard judges what is READ, whatever path led to it: every `group[name]` or `file[reference]` that returns an h5py dataset (installed once by `configure`) reads that dataset's external-storage and virtual-source names and judges where they lead now, hops included; this closes the class of path the walk of the links did not predict. A static test fails if a reader acquires a dataset by a lower-level call. (y) A prefix value is substituted for its first `${ORIGIN}`, at its start, as well as in the other forms already tried. (z) A handle that is not the file judged, links followed, is refused with the unjudgeable sentence.
- 2026-12-15 (lane q23; readings of 3l, not operator decisions) (aa) The guard on what is read sits on `h5py.Dataset.__init__`, the one place every dataset object is made (`Group[name]`, `get`, `values`, `items`, a dimension scale, a reference); it judges only datasets of files the readers opened (`check_h5_path`) or reached by a link (the walk), so other h5py use in the process is untouched; it judges a dataset's own names, not its file (the walk stops a dataset in an own HDF5 file). It is installed once, and again if something removed it. (ab) The walk follows references of the `categories` attribute only (the one server code dereferences); the guard backstops any other, and a scan of a link-free file costs about what it did before references were followed.
- 2026-12-14 (operator) **`main` 0.9.4 (2e55ab010) is merged into the 0.10 branch.** One implementation per shared fix.
  Resolutions that are not obvious:
  - `localhost` without `::1`: `listeners.servable` is kept (it also serves the listeners held for agents); `main`'s
    `server/servable_host.py` is removed and its test now holds `listeners.servable`.
  - Error text, private files, account dates, the timers of shared and large draws, a panel's tile id, the cancelled
    link and the cell-names filter: both sides had the same code, one copy stays; where only comments or tests differed,
    this branch's is kept (it also covers the agent files and `_index` with `not_in`).
  - `client_gone.py`: the probed requests are `main`'s list (the dataset browser's reads) plus this branch's waits of
    `POST /mcp`. No agent route uses the listing prober.
  - `binning.js`: `main`'s profiles, with this branch's exports for the panel schema.
  - Panel schema: `rings.by/groups/factors`, a factor's `colors.start` and `binning.edges_within` are declared, and
    `edges_from` defaults to `all` in a grouping. `rings` holds panel keys and Plot Options, so the check and the
    agent's view form read both.
  - Line ceilings: `main`'s, plus this branch's own lines (`main.js` 5086, `count-plot-model.js` 1228,
    `cell-count.js` 1274, `cell-grouping.js` 644, the last one line above both sides).
  - `test_names.json`: four tests that `main` renamed with their behaviour are lowered (`test_binning_control.py`,
    `test_cell_grid.py`, `cell-count-controls.test.mjs`, `count-plot-model.test.mjs`).
  - CHANGELOG: 0.9.4 as released; the 0.10.0 entries it already shipped are removed from Unreleased.

- 2026-12-15 operator, second main merge (`a358b3f47`, then int `38dc72ad`): the settle release is main's (`f1802f692`); this branch's own
  `newController` change and its node test were dropped as duplicates (`test_names.json` lowered for that one test and for the two swarm
  tests main replaced). `test_the_commands_plan_and_map_info` is main's version (`46ab197e0`), int's clock pin dropped; the cdp deadline fix
  (`491cc3ce`) stays. The deep-links data-reference table stays the pointer to the generated panel schema reference.
- 2026-12-15 operator, third main merge (the tag v0.9.4, `834817ee2`, onto int `292988d82`): the released 0.9.4 CHANGELOG section is main's, byte for
  byte; the diffusion-distance line moved into it, so Unreleased no longer holds it. The cell-count schema declares the new saved keys
  (`sortReverse`, `setOrder`, a set's `follows`, `locked` and `name`, `sort: "sets"`, UpSet `labels` and `log`); the Cell Plot, Gene Plot and
  tables store nothing new. `test_layers_plan.py` is main's; the cdp deadline fix (`491cc3ce`) stays because the tag still has the old test.
- 2026-12-15 operator (via the laptop, request 20261215T180411Z; verbatim in the nexus ruling file RULING_annz_0100_maintainability_operator_via_laptop_r1):
  (1) an `.h5ad` holding external links, virtual datasets or external storage is refused by default, with a setting to follow them;
  (2) Q25 to Q31 as recommended except Q27: the numbers the data decides are in the specification, after a design pass of its own;
  (3) new 0.10.0 requirement, one source of truth: the agent interface (tool schemas, panel and option descriptions, the plot
  specification and its rules) comes from the definitions of the structures themselves, descriptions are written where the structure is
  defined, and CI fails on drift. Applies to M2 to M4 as built and planned. M3b implementation is held until (3) and Q27 are designed and
  settled; an M3 lane in review may finish but records what it hand-codes.

- 2026-12-18 **The operator's answers to the open questions** (QUESTIONS.md, every "Answered 2026-12-18"). What: every
  recommendation of the integrator's list accepted (Q1, Q2, Q5 to Q9, Q12, Q13, Q15, Q24 on their meanwhile; Q32 to
  Q47; Q48 to Q61 except Q52; Q63; Q66 to Q72; Q73 (b); Q74 (a)); Q62 and Q64 closed; Q65 answered in session (Values
  at read time; J4b, J4b-r2, J4b-r3, J4b-r4 stand). Still open: Q52 (a fact from the operator). Consequence: the lanes
  held for these (6, 10, 11, G) are released. Merge order: lane 10 (carries lane 6; approved in round 4) after a merge
  round onto the integration head with Q32's wording and Q33's default; lane 11 after its round-12 review and a join
  round onto lane 10; lane G after a review of its round 3 and a merge round; then lanes 13 and 14. Q73 (b) and Q63 (a)
  are small lanes of their own. Why: the answers remove every hold; the order follows the dependencies (lane 11 reads
  lane 10's numbers; G is independent). Alternative: merge the held lanes as they stand, rejected because each was
  built on an integration head before v0.9.6 and lane 12.
- 2026-12-18 **Q52: stored forms no release wrote.** What: the operator states that no test site served development
  builds between 2026-10-28 and 2026-12-01, so the 133 lines of readers (design/agents/m5-tools/legacy_register.tsv,
  rows dev-*) may go, after compatibility corpus entries made from the v0.8.0 and v0.9.0 tags, with Cell-Gene, Cell
  Count and Cell Grouping panels, show that no release wrote those forms. Every file holding the readers is main-owned
  (order-schema.js, grouping-order.js, options-model.js, cell-grouping.js, cell-gene/sections.js, count-plot-model.js,
  signature-options.js, core/gene_score.py): the laptop removes them in its order. The branch's mirrors of the same
  forms (plotspec evaluators/_normalize.py STATISTIC_ALIASES, adapters/stats.py OldStatisticId, page_recipe.py's
  "detected", the schema descriptors' legacy words for dotSizes and "detected", and the agents' pattern that still
  accepts stat:pct_above, tests/agent/parity_configs.py:26) follow main's removal in the merge that brings it, never
  before, so the plot specification keeps reading what the page reads. Why: the readers stay correct until the page
  drops them. Alternative: remove the branch mirrors first, rejected because the specification would then differ from
  the page for a stored set that still holds such a form.
- 2026-12-19 (implementer, round 14 of the plot specification, the names of cells and genes) (a) `core/names_gateway.py` makes every byte of the names an
  agent's request reads, for zarr and `.h5ad`: it fetches the stored chunk, decodes it into the room that is left of 500 MB (chosen: 600 MB less a margin)
  and hands nothing to zarr or HDF5 to decode. (b) What it has no bounded decoder for is not read, and the answer is the free-text mode: sharded arrays,
  remote stores, bz2, lzma, a filter such as delta, zstd that does not state its size, and in `.h5ad` scaleoffset, nbit, szip, virtual and external data.
  (c) One read at a time in the process; a request that waits 10 s (chosen) goes on without the names, and that answer is not kept. (d) Names that are not
  read are remembered under the store's signature, so a poll does not read again; a store with no signature is tried each time. (e) The page's own
  requests read names as before.
- 2026-12-19 **The server keeps the order of the user's decisions** (M3 contract 8.6). What: a choice that raises what an agent may do
  carries the version of the state the user saw and is refused (`state_moved`) when that has moved; a choice that lowers, or changes
  nothing, always applies and moves the version; the page never repeats a choice; Lock also ends the unlock keys made before it. Why:
  requests and replies may be late, lost or overtaken and there may be two tabs, so a page cannot know which answer was the last; three
  rounds of rules in the page (send the last choice again, count what is on its way) each let an older answer win in another order.
  Price: of two raises sent at once, the second is refused and asked again. Alternative: a number or a time on each choice, the highest
  wins; rejected, because two tabs share no counter, a clock is not an order, and a lost lowering would still leave nothing to compare.
- 2026-12-19 (implementer, round 15 of the plot specification, the names of cells and genes) (a) One read of names ends after 8 s (chosen; under the 10 s
  another request waits, so that one still gets its turn). It is then not tried again for 5 minutes (chosen), because the slowness may pass; a refusal for
  what the store is stays until the store changes. (b) Every refusal has one cause (`names_gateway.Cause`), and the check's two notes and the gene of a
  describe give that one; only those that pass (slow, busy, changed during the read) say to ask again. (c) `told.py` holds the page's sentences that write a name without quotes; each is
  tested against the code that makes it. (d) No module of the agents' packages opens a store or an array; `test_names_one_reader.py` lists the four that
  may reach one, with what for. (e) The stored texts stay plain dicts behind `told.choose`. Alternative: an object that gives its texts only for a choice;
  rejected for now, because the same rows are read by the page's own routes, the claims, the limits and the state's merge, about 80 places in a dozen files.
  (f) An h5py without `chunk_iter` (the wheels of 3.8 and 3.9) reads no chunked `.h5ad` index for an agent, and says so. The pin was not changed.
- 2026-12-19 (implementer, the names of sharded stores) `core/names_gateway.py` reads sharded arrays (`sharding_indexed`, what anndata writes by default in
  zarr format 3) of a local store: (a) the index of a shard is sized by the metadata, checked against its checksum and checked as a whole (every chunk inside
  its shard, outside the index, sharing no byte with another), then each chunk goes through the decoders of any other chunk, under the same limits. (b) The
  room counts five times the index while it is checked, once afterwards; one index is held at a time. (c) Not read: shards within shards, another codec around
  a shard, an index with another codec than bytes and crc32c, chunks that do not divide their shard. Why: a store written with the defaults gave an agent no
  numbers of genes. Alternative: let zarr decode the shard, rejected because zarr decodes a chunk to whatever it decodes to. This replaces "sharded arrays"
  in (b) of the entry of round 14 above.
