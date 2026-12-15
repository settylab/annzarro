# Parked questions (conservative option taken meanwhile)

Each: the question, why it is parked, the option taken meanwhile, what changes if answered otherwise.

## Q1 (2026-12-11, M1) Python names of the authoring functions

The original design says each command is "a Python function of the same name in `annzarro.agent` (re-exported from
`annzarro`)" but gives no names; amendment 1 names the later MCP tools `describe_dataset`, `panel_schema`,
`check_panel_set`, `share_link`, `open_for_user`, `save_in_dataset`. A public API name the design does not give is
parked (HANDOVER section 5).
**Meanwhile:** `annzarro.agent.describe_dataset`, `annzarro.agent.panel_schema`, `annzarro.agent.check_panel_set`
(MCP tool names, where they exist) and `annzarro.agent.handoff.link / save / open`; nothing is added to the top-level
`annzarro` namespace or `annzarro.__all__` (fewer public names until confirmed).
**If answered otherwise:** renames inside `annzarro.agent` plus the docs page; no data format changes.

## Q2 (2026-12-11, M1) Story figures in the docs build

Part 3 says each story "is checked and rendered in the docs build, and its `layout.png` is the figure on the page, so a
story that stops drawing breaks the build". The docs build (Read the Docs) has no browser, the repository forbids
tracked figures (`test_repo_hygiene`), and screenshots live in `settylab/annzarro-docs-assets`, which the nexus may
not push to. Parked: it touches where docs figures live and the docs-assets workflow.
**Meanwhile:** the docs build runs `check` tiers 0 to 2 on every story (a broken story fails the build); a browser test
on the nexus gate renders every story with `check --render` and fails on any panel not `ready`; a docs tool writes
the five `layout.png` files, which the laptop publishes to the docs-assets repo and pins in `docs/assets.lock`
(LAPTOP-QUEUE). The page shows the figure once it is published.
**If answered otherwise** (e.g. a browser in the docs build): move the render step into the build; the tool stays.

## Q3 (2026-12-11, M2) Page-route names the design does not give

Amendment 1 names `grants/<id>/allow | deny | revoke | level | pause`; amendment 4 names `local/hello` and `owner`.
The design's UI and flows also need: `grants/<id>/resume`, `grants/<id>/scope` (the per-dataset Images and Values
scopes of amendment 3), `pause-all` and `revoke-all` (the panel foot of amendment 1), and the two A4 requests that
carry the client's proof, named `local/unlock` (make an unlock key) and `local/connect` (start a pending grant without
a code), `DELETE owner` (the panel's Lock ends the owner token on the server; M2-CONTRACT 3b), `renders/<id>/consent` (records the user's Draw on amendment 3's consent card; a claim is never consent), and the
`POST /api/v1/agent/prove` of amendment 5, the
administrator's `GET /api/v1/admin/agents` and `POST /api/v1/admin/agents/<id>/revoke` (M2-CONTRACT C9, amendment 1's
"grants of all users on the Users page (revoke only)"). These are page-only or proof-only routes behind the same guards; none widens what an agent can reach.
M2-CONTRACT 3c (third design pass) adds no route; it adds one value the bridge reads, `"unknown_host"` in `hello`'s
`pairing` (the name of the request is not one this server answers agents under), and internal names only: the state
field `reach.host_known`, the render field `always_offered`, the page marks `<meta name="annzarro-agents">` and
`<meta name="annzarro-stage">`, and the run directory's `limits.json` with the decoy secret beside it.
M2-CONTRACT 3d (fourth design pass) adds no route and no field: a wait that gets no room answers at once through
the existing `next` field. `design-0100-view-diff.md` adds fixed words to the "What will change" card: "chosen when
it opens", "Zoom: reset", "Zoom: changed", "Follows <title>, which changes" and the view row "Default plot look".
The fifth design pass (view-diff section 11) adds no word to the card and no route: internal names only, the
functions `fillFromDataset` (`panel-ui-update.js`), `effectiveStyleOf` and `followLookOf` (`session-style.js`), the
optional `keys` of a summary row, and the card inputs `before.structure`, `before.sessionStyles` and `styleOnly`.
M2-CONTRACT 3e (fifth design pass) adds no route. It adds one field of `state` the page reads, `view_held` (the
server holds an uploaded view of this user now); one finding code of `check`, the note `equal_aspect_unset`; and a
file in the run directory, `open-<16 hex>.html` (mode 0600), which `annzarro start` opens instead of an address
that carries the unlock key.
M2-CONTRACT 3f (sixth design pass) adds no route and no field: internal names only, the constant `CHECK_ROOM`
(`draw-plan.js`: the tile area of a 1440 by 900 window, measured and held by a browser test) and, if the drawing lane
needs it, one exported pure function in `utils/layout-tree.js` for a row's default height.
The seventh design pass (M2-CONTRACT 3g, view-diff section 12) adds no route, no field and no word to the card:
internal names only, the constant `PLOT_TILE_MIN` (`draw-plan.js`: the least height of a plot tile, measured and
held by a browser test), the functions `completeAxis` (`dataset-fill.js`) and `settleSource` (the Gene Set's and
the plots' choice of a table, made pure), and the card input `before.sourceOrder`. One sentence a user reads
changes: what `check` says of its image sizes now ends "a row too short for its open controls grows".
**Meanwhile:** built with these names (M2-CONTRACT.md section 3), listed in VALIDATION.md for confirmation.
**If answered otherwise:** renames of internal routes; the page and the bridge are the only callers.

## Q4 (2026-12-11, M2) `ANNZARRO_AGENT_HOME`

The bridge reads `ANNZARRO_AGENT_HOME` to move its token directory away from `~/.annzarro/agents/` (tests, and users
with a non-standard home). The design names no such variable. It does not widen what an agent reaches: the token
files keep mode 0600 and the same checks.
**Meanwhile:** kept, undocumented in user docs, listed in VALIDATION.md. **If answered otherwise:** removed; the
tests then use a temporary `HOME`.

## Q5 (2026-12-12, from design-0100-filter-intent.md section 6) Links and sets keep the user's dormant parts?

Should opening any link or set keep the user's dormant filter parts, as proposals will (rule R3)? Today
`intentAfterView` replaces them (F3). Changing it changes 0.9.2 behaviour on `main`, which is the laptop's to decide.
**Meanwhile:** unchanged; the card says "replaced by this view's filter". **Recommended (design agent):** yes, by having
`intentAfterView` take the dataset and merge as `intentAfterProposal` does.

## Q6 (2026-12-12, same source) Apply a view's subset as a carried spec?

Should a view's subset be applied as a carried spec (pruned, with the loss sentences) rather than all or nothing (F3)?
**Meanwhile:** unchanged for links and sets; `check` warns; proposals use the carry path (R4). **Recommended:** yes.

## Q7 (2026-12-12, same source) A dormant balance column

Not designed in 0.10.0 (F4). If `main` adds one, `intentAfterProposal` follows through the shared helpers.
**Meanwhile:** nothing to do.

## Q8 (2026-12-12, amendment 5 Part A; text by the design agent) Saved tokens on plain loopback

A token is now sent only after the server proves itself: by the run file where the agent runs as the user on
AnnZarro's machine, else by a key both sides derive from the token (`prove`). The second leaves one hole: someone with
an account on both ends of an SSH tunnel that is down can relay the proof and read the token. Choices: (a) accept it,
stated in the docs (recommended: it keeps the tunnel recipe, and HTTPS or `--local` close it); (b) refuse tokens on
plain loopback without a run file, so an agent on the browser's computer cannot use a tunnel and must run on
AnnZarro's machine. **Meanwhile: (b).** (`prove` is built so that allowing (a) is one condition.)

## Q9 (2026-12-12, amendment 5 Part B; text by the design agent) `panel-sets open --start` without sign-in

A server started by `panel-sets open --start` has no sign-in, so other users of a shared machine can open that one
dataset for up to two hours. Choices: (a) accept with the note and the single-dataset limit (recommended;
**meanwhile**); (b) never start on a machine with other users (not reliably detectable); (c) a later "private server"
mode with every route behind the owner key, a design of its own.

## Q10 (2026-12-12, DECISIONS-review D2(b), design agent) `description` in the share-link format

A share link's view may now carry the set's top-level `description` (one optional plain-text field; `link` and
`open` copy it there; it is the only place a link carries the text). The link format is main's contract, so the
laptop should see this before more is built on it. **Meanwhile:** kept, since an older page ignores an unknown key
(to verify: 0.9.2's `normalizeView` drops it without refusing the link). **If answered otherwise:** the field is
removed and the link card shows no description.

## Q11 (2026-12-12, M2-CONTRACT 3e item 4; text by the design agent) Equal aspect for written embedding axes

A Cell Plot whose link or set writes both axes from one embedding and no `equalAspect` opens with Equal aspect
off; the same plot made in the chooser opens with it on. Should written axes open on as well? It changes how
every link and set from before the switch opens, which `main` ruled out on purpose (`panel-ui-make.js`).
**Meanwhile:** unchanged; `check` gives an agent the note `equal_aspect_unset`, and the schema says "Absent: off,
or on when the panel fills both axes itself from one embedding." **Recommended (design agent):** keep.
**If answered otherwise:** `fillFromDataset` (view-diff 11.1) sets it for written axes too; the note goes; the
card's K4 rule follows without a change, since it calls the same function.

## Q12 (2026-12-12, M2-CONTRACT 3e item 1; text by the design agent) A certificate pin as the trust decision

`https://127.0.0.1` on a server that terminates TLS itself can only be trusted by its fingerprint: no certificate
names that address. The bridge as built requires a pinned certificate to verify by chain and host name as well, so
the pin never helps where it is needed. Choices: (a) with `--cert-sha256` the leaf's SHA-256 alone decides,
compared before anything is sent (recommended; it is what amendments 2 and 5 say); (b) keep the built rule: an
agent on AnnZarro's machine under another account cannot connect to a TLS server there and must use `--local`
or the public address. **Meanwhile: (b)**, the built behaviour, and the page writes the `https` address with the
fingerprint either way (the address is right; under (b) the bridge's TLS message tells the agent what fails).


## Q13 (2026-12-12) The red-team model: Opus 5.5 in place of Fable
HANDOVER 9a asks for "a Fable red-team pass" on M2's security. Fable 5.2's safeguards stopped that pass mid-run: they block
security testing. The pass was finished by Opus 5.5 with the same brief, the code, the design and Fable's leads.
- (a) Accept Opus 5.5 for red-team passes (meanwhile).
- (b) Run the pass on Fable in a setting where its safeguards allow security testing, and compare.
- (c) Something else.
Meanwhile (a). Nothing in the code depends on the answer.

## Q17 (2026-12-12) How long an unlocked page stays unlocked (M3-CONTRACT section 11)
Until now an owner token ended only at a restart or at Lock.
- (a) 7 days from the unlock, 24 hours unused, fixed (meanwhile).
- (b) The same, as settings an administrator can shorten.
- (c) Shorter, for example 24 hours and 2 hours, at the cost of a daily `annzarro agent unlock` on a cluster.
Meanwhile (a).
**Answered 2026-12-13 (operator):** 7 days absolute and 24 hours idle stay the defaults, configurable: `agent.owner_max_age_h` (168; 1 to 2160) and `agent.owner_idle_h` (24; 1 to 720, not above the absolute).

## Q18 (2026-12-12) Desktop app: agents available from the first start? (M3-CONTRACT 10.1)
- (a) On unless the app's configuration says off, as amendments 1 and 4 state (meanwhile). Nothing opens without the
  app's header, the run secret or a code.
- (b) Off until the user turns agents on in the app (a switch and a server restart).
Meanwhile (a).
**Answered 2026-12-13 (operator):** on from the first start, on condition that the Host-header rule ships in the same release; no commit on a release path has desktop agents on without it (checked: every desktop-lane commit descends from the Host rule `aaf334a9`). A test pins that the app's server refuses a foreign Host with agents on.

## Q19 (2026-12-12, reworded in the tenth design pass) History steps at a proposal's entry keep the filter intent whole
**Q19 (laptop; section 7.3; reworded in the tenth pass, the ninth described `main` wrongly). History steps at a
proposal's entry keep the filter intent whole.** On `main` a history step that changes the cells shown makes the
intent's filter the one of the view it lands on, without the parts that dataset lacks, and a step to a view
without a filter leaves the intent alone. At a proposal's entry the page instead writes the intent the entry had
(the merged one, with those parts), and Undo of a proposal puts back the intent from before it, so that an
agent's conditions neither replace what the user kept nor outlive the user's Undo. Every other step is `main`'s.
Choices: (a) as written (recommended; **meanwhile**); (b) `main`'s rule alone: stepping back onto an accepted
proposal reduces the intent to what this dataset applied, and Undo to an unfiltered view leaves the agent's
conditions for the next dataset; (c) `main` remembers the intent of every history entry and restores it, for the
dialog's filters too, which is `main`'s to change and settles Q-FI-1 for history steps. **If answered otherwise:**
(b) removes `intentAfterStep` and its page memory; (c) moves it into `history-apply.js` for all entries.
**Answered 2026-12-13 (operator):** (a), the history entry keeps the filter as stated, whole.

## Q20 (2026-12-12, laptop) Should the desktop app's server know that it is the desktop app's?
**Q20 (laptop; section 10.0). Should the desktop app's server know that it is the desktop app's?** The app has
never set `ANNZARRO_ELECTRON_MODE=1`, the switch its server reads; so in 0.9.x the app's server does not save
panel sets into a dataset by default, has no write-flag routes, names no program that holds a file open, and words
its sentences as a web server does, while the page in the app already uses the desktop words. 0.10.0's agents in
the app need the same switch. Choices: (a) the app sets it: one line in `serverEnv`; the four 0.9.x behaviours
start in the app with it, after LQ8 has passed, and `main` may take the line as a 0.9.x fix (recommended;
**meanwhile**, on the integration branch only, as a commit of its own); (b) the app sets it, and saving into a
dataset stays off in the app until it has been tried there (the default of `dataset.panel_sets.write` reads a
setting of its own); (c) the app does not set it, and agents in the app key on `ANNZARRO_ELECTRON_APP`: nothing
of 0.9.x changes, the app's server keeps the web words outside agent texts, and `main`'s four stay dead. **If
answered otherwise:** (b) one policy default; (c) the first commit is reverted, `host_words` gains `is_app()`
reading the other variable, `reach.desktop()` and the `defaults:desktop` layer ask it, and agent texts pass
`desktop=True` to `words`.
**Answered 2026-12-13 (operator, via the laptop):** the app sets `ANNZARRO_ELECTRON_MODE=1` on `main` (branch
`dominik/s37-electron-mode`); 0.10 takes main's line when it merges, in place of its own commit. The desktop default of
`dataset.panel_sets.write` stays `all` (corrected 2026-12-13: an earlier relay said OFF). Q17 to Q19: interim answers kept while the operator reviews them.

## Q25 to Q31 (2026-12-15, design-0100-plot-spec.md section 10; text by the design agent) The plot specification (M3b)

Numbers 21 to 24 are taken on the integration branch (Q24: "private to this user" on Windows). Each question below
has the design's recommended answer; where no meanwhile is given, the recommendation is the meanwhile.

**Q25. Names the design gives.** The `/mcp` tool `plot_spec`, the command `annzarro panel-sets spec`, the function
`annzarro.agent.plot_spec`, the format name `annzarro.plot-spec` (version `1.0`), the rule ids (`bin.equal_width@1`).
**Recommended:** these. **If answered otherwise:** renames; the format's `spec` field changes before any agent depends on it.

**Q26. Should `check` allow a chain that passes through one panel twice by different parts?** Today `check`'s loop test
works on whole panels (`annzarro/agent/check.py:998-1036`): it refuses a Cell Table that shows a grouping made from its
own rows, which the page opens and computes, and so refuses an agent's proposal of a view the user can build by hand.
It also misses a true loop through a `group-stat` column a table filters on, which the page reports. Both are pinned by
`annzarro/tests/agent/test_check_reference_chains.py` and `annzarro/tests/js/reference-chains.test.mjs`.
Choices: (a) `check` takes its loop finding from the element graph of the plot specification, in 0.10.0 (recommended);
(b) unchanged: stricter than the page in one case, blind in another; (c) the page is made as strict as `check`, which
takes a working view away from users. **Meanwhile: (b)**, the built behaviour; the two tests change with (a).

**Q27. Numbers the data decides in the specification?** Bin edges, colour domains and counts could be returned under
the Values scope. **Recommended:** not in 0.10.0: every such value is given as a rule, and the exported script
computes it where the data is. **If answered otherwise:** a `resolved` block per node, behind `agent.values` and the
grant's Values scope, on the `work` budget; a design pass of its own (who computes page-side values).

**Q28. May the exported script import `annzarro`?** **Recommended:** no: it carries its own reference functions
(`numpy` only), so it runs where AnnZarro is not installed and reads as the definition. **If answered otherwise:**
shorter scripts that break when AnnZarro's internals move.

**Q29. What "the same numbers" means in the tests.** **Recommended:** integers, row lists, level orders and bin
indices identical; floats identical after rounding to float32 where the page holds float32, else within 1e-9
relative; 1e-6 for density (chosen numbers). **If answered otherwise:** bit-equality would need the page's summation
order rebuilt in Python.

**Q30. Pseudocode where the math is not AnnZarro's or not a number.** Gene Set Analysis (external services), Venn
area fitting, clustering order, swarm offsets, automatic point size and opacity, a table's free-text search.
**Recommended:** accept; each is named in the answer with its reason.

**Q31. Python as the one generated language.** **Recommended:** yes; R and others are written by the agent from the
rules, which are the contract.
