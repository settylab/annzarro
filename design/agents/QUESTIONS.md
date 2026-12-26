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

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** confirmed on the meanwhile: the authoring functions stay under `annzarro.agent`; nothing new at top level.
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

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** confirmed on the meanwhile: `check` tiers 0 to 2 in the docs build, rendering on the nexus gate, figures published by the laptop.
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

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** confirmed on the meanwhile: current behaviour kept (`intentAfterView` replaces the dormant parts).
## Q6 (2026-12-12, same source) Apply a view's subset as a carried spec?

Should a view's subset be applied as a carried spec (pruned, with the loss sentences) rather than all or nothing (F3)?
**Meanwhile:** unchanged for links and sets; `check` warns; proposals use the carry path (R4). **Recommended:** yes.

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** confirmed on the meanwhile.
## Q7 (2026-12-12, same source) A dormant balance column

Not designed in 0.10.0 (F4). If `main` adds one, `intentAfterProposal` follows through the shared helpers.
**Meanwhile:** nothing to do.

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** confirmed on the meanwhile.
## Q8 (2026-12-12, amendment 5 Part A; text by the design agent) Saved tokens on plain loopback

A token is now sent only after the server proves itself: by the run file where the agent runs as the user on
AnnZarro's machine, else by a key both sides derive from the token (`prove`). The second leaves one hole: someone with
an account on both ends of an SSH tunnel that is down can relay the proof and read the token. Choices: (a) accept it,
stated in the docs (recommended: it keeps the tunnel recipe, and HTTPS or `--local` close it); (b) refuse tokens on
plain loopback without a run file, so an agent on the browser's computer cannot use a tunnel and must run on
AnnZarro's machine. **Meanwhile: (b).** (`prove` is built so that allowing (a) is one condition.)

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** confirmed on the meanwhile, (b).
## Q9 (2026-12-12, amendment 5 Part B; text by the design agent) `panel-sets open --start` without sign-in

A server started by `panel-sets open --start` has no sign-in, so other users of a shared machine can open that one
dataset for up to two hours. Choices: (a) accept with the note and the single-dataset limit (recommended;
**meanwhile**); (b) never start on a machine with other users (not reliably detectable); (c) a later "private server"
mode with every route behind the owner key, a design of its own.

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** confirmed on the meanwhile.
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
**Taken 2026-12-12 (integrator, DECISIONS "Bridge certificate pin"): (a) is built**, because amendments 2 and 5 already
say it; the line "Meanwhile: (b)" above is superseded. The question stays open for the operator to confirm.

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** confirmed on the meanwhile, (b).
## Q13 (2026-12-12) The red-team model: Opus 5.5 in place of Fable
HANDOVER 9a asks for "a Fable red-team pass" on M2's security. Fable 5.2's safeguards stopped that pass mid-run: they block
security testing. The pass was finished by Opus 5.5 with the same brief, the code, the design and Fable's leads.
- (a) Accept Opus 5.5 for red-team passes (meanwhile).
- (b) Run the pass on Fable in a setting where its safeguards allow security testing, and compare.
- (c) Something else.
Meanwhile (a). Nothing in the code depends on the answer.

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** confirmed, (a): red-team passes on Opus 5.5.
## Q14, Q16 (2026-12-12) Withdrawn

Both were written with M2-CONTRACT 3h and were settled by the operator on 2026-12-13 before they were asked here:
which links inside a dataset are followed is `main`'s setting `server.follow_symlinks_outside`, and the Host rule
for a server without sign-in ships with 0.10.0 (DECISIONS 2026-12-13).

## Q15 (2026-12-12, M2-CONTRACT 3h item 9, L24; text by the design agent) May an agent learn whether a cell name exists?

With data values off, `check` could still look a focused cell up by its name, and cell names are often sample or
patient identifiers.
- (a) No: with `agent.values` off, `check` gives the note `focus_not_checked` and neither confirms nor denies
  (recommended; **meanwhile**, built).
- (b) Yes: the cell index counts as structure, as gene names do.
Gene names stay structure either way. Also decided in 3h item 8 and open to a veto: an agent's name is printable
ASCII, any other character shown as `?`.

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** confirmed on the meanwhile, as built.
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

## Q21 (2026-12-13, laptop's evaluation of M2, item 4; text by the design agent) The limits that M2-CONTRACT 3h dropped

Four limits of the design were removed after the security review of M2, and one count was moved from the server
to each worker. DECISIONS (2026-12-13) has each with its reason. The reason they share: each could be tripped by a
caller that has proved nothing, and a tripped limit then worked against the owner. On loopback an "address" is
every user of the machine, so a limit by address there is a switch in everyone's hand.

| | The design said | Now |
|---|---|---|
| 1 | a pairing code is void after 5 wrong tries (amendment 1) | a wrong try voids nothing; guessing is bounded by the code's size, ten minutes, a slow hash and 10 slow tries a minute for a code (3j) |
| 2 | 5 wrong unlock keys a minute for an address (amendment 4) | no count; the key has 128 bits, 5 minutes, one use |
| 3 | `prove`: 30 a minute for an address (amendment 5) | no count; one HMAC, nothing written |
| 4 | `local/hello`: 30 a minute for an address (M2-CONTRACT 3c) | no count; one HMAC, nothing written |
| 5 | pairing tries counted once for the server (M2-CONTRACT 3c) | counted in each worker; argued for 64 workers |

- **(a) Keep them dropped,** with the reasons recorded (recommended; **meanwhile**). What is given up: defence in
  depth by numbers. Nothing known is opened: the secrets of rows 2 to 4 cannot be guessed at any rate a server
  answers, and row 1 keeps a bound that delays.
- **(b) Restore them as designed, and accept the lockout.** Anyone who can reach the route can then void the
  owner's pairing code with five requests (today's code; once 3j is built, only a holder of the code's first half
  could), and keep the owner from unlocking a page, from `connect --local` and
  from any agent's reconnect over a tunnel, for as long as they keep sending. On a shared machine that is every
  other user. Row 1 is the exception since 3j: a "wrong try" is now only a try that named the code, so voiding
  after 5 could be restored there at no cost to the owner from strangers.
- **(c) Restore them for each caller only,** so that one caller cannot spend another's budget. Beyond loopback a
  caller is an address (an IPv6 /64), and this works as designed. On loopback and through a tunnel callers cannot
  be told apart by anything they have not proved, so (c) there is either (a) or (b). For the pairing code, 3j is
  (c): the budget is the code's and only its holder reaches it. For rows 2 to 4 (c) would mean: the limits apply
  to requests from beyond loopback only, which is where those routes are least used.

**Meanwhile: (a).** No code changes until the answer, and the tests assert the current rule. **If answered
otherwise:** (b) brings the four numbers and the server-wide count back, the four tests named in DECISIONS return
to the designed assertions, and the hosting checklist and the agents page say that other users of the machine can
lock the owner out; (c) adds the limits for callers beyond loopback and, if wanted, the void after 5 tries that
named the code.

## Q22 (2026-12-13, laptop's evaluation of M2, item 13; text by the design agent) Agents on a server with sign-in over plain HTTP

A server with sign-in that is reached over plain HTTP (the usual case: a lab server behind an SSH tunnel) can
connect no agent today. A pairing code and a token are not sent over plain HTTP: beyond loopback by amendment 1's
transport rule, and on loopback because nothing there proves which program answers (Q8, meanwhile (b)). `--local`
does not exist there either: with sign-in the server writes no run file.

- **(a) Agents need HTTPS there** (recommended; **meanwhile**). The page says so once, in a notice outside the
  copy box, with no question and no Copy: that no agent can connect here yet, because this AnnZarro has sign-in
  and is reached without HTTPS, and that its administrator can change that (the sentence is the page lane's). The bridge never prints `--local` for such a server, and its own refusal says why. A server that
  terminates TLS itself is enough, also on loopback (M2-CONTRACT 3k item 2).
- **(b) Let `--local` work with sign-in on.** This is a new trust path, not a switch, and it needs a design pass
  (an amendment) before any code. What it would have to settle:
  1. *A run file with sign-in on.* Today there is none (M2-CONTRACT section 4), and with it the rules of 3h item 3
     apply: the server holds both loopback addresses of its port and the run file names one of them.
  2. *What the proof means.* The run file proves "this program runs as the operating-system user that started
     AnnZarro". Without sign-in that user is the owner. With sign-in the users are accounts, and the
     operating-system user is whoever runs the service: on a lab server an administrator or a service account, not
     the scientist at the browser. So the proof identifies the wrong party for the common case.
  3. *Whose agent it is.* A grant belongs to an account. The command would have to name one (`--user`), the
     server would start a pending grant for it, and only that account's signed-in page could allow it. That lets
     the service's operating-system user put an Allow dialog before any account. Allow, with "from this computer,
     without a pairing code" in the dialog, is then the only gate, and the dialog must say that the request came
     from the server's own account.
  4. *Whom it helps.* Only an agent that runs on AnnZarro's machine as the service's own user: a person who runs
     a one-user AnnZarro with sign-in on their own computer. It does not help the case the evaluation met: the
     agent runs on the scientist's laptop at the near end of the tunnel, cannot read a run file on the server,
     and would need a code or a token to cross plain loopback, which is Q8 (a) with its relay risk, a separate
     decision.
  5. *Tests:* the route-reach walk and the two-identity test with sign-in on; that an account cannot be given a
     grant it did not allow; that the run file is absent again when agents are off.

**Meanwhile: (a).** **If answered (b):** the design pass above, then a lane; nothing of (a)'s notice changes for
servers where no agent runs as the service's user. The cure for the common case stays HTTPS, or answering Q8 (a).
**Answered 2026-12-13 (operator, via the laptop):** agents follow the login's transport rule. With sign-in on, pairing and tokens work over plain HTTP, with shorter lifetimes there and the transport told to the agent and shown to the user; login off, loopback and `--local` are unchanged. Built in lane ev-http; DECISIONS.md records it as superseding amendment 1's transport rule.

## Q23 (2026-12-13, integrator's recommendation; text by the design agent) Are the server's own files ever dataset content?

Links in datasets stay followed by default (operator, 2026-12-13). The server's own folders (state, cache,
configuration) hold what it computes with and what it must not serve, and file modes do not decide what the
server itself reads for a request. M2-CONTRACT 3l has the design.
- **(a) Never** (recommended): a read for a dataset whose final real path lies in the state, cache or
  configuration folder is refused, links followed or not. Every other link is followed as today; no existing
  dataset opens differently.
- **(b) Confine when agents are on and login is off:** reads stay inside the data folders in that state. It
  changes which datasets open there, and does nothing while agents are off.
- **(c) Accept and document:** the hosting docs state the condition, and amendment 4's sentence about other
  local users gains it.

**Meanwhile:** nothing is built; M2-CONTRACT 3h item 1 names the rule as pending. **If answered (a):** one lane
on `core/store_confine.py`, with 3l's tests.
**Answered 2026-12-14 (operator): (a).** In the operator's words: "The server never reads its own state, cache and config files (run directory and run file included, owner tokens, the users table, panel-set state, logs) as dataset content, whatever links point there and whatever server.follow_symlinks_outside says. Links stay followed by default otherwise." DECISIONS.md records it.
**Built 2026-12-15** (`core/store_confine.py`, M2-CONTRACT 3l, pushed `5546e353a`): links in a data folder to the run file, the state, cache and configuration folders, the users file, the log and the TLS files are refused with our own sentence; `.h5ad` links, external storage and object references are judged before they are read. Fresh reviews: eight rounds, the last two APPROVE. Open follow-up on the q23-decision request: should an `.h5ad` holding external links, virtual datasets or external storage be refused by default (with a setting to follow them)? Meanwhile: followed and judged, as built.
**Follow-up answered 2026-12-15 (operator):** "an .h5ad that holds external links, virtual datasets or external storage is refused by default, with a setting to follow them". Built in a small lane on top of 3l.

## Q24 (2026-12-13, integrator; the desktop lane's M2 gap) What is "private to this user" on Windows?

`--local`, `--app` and `--code-file` rely on a file only the user who started AnnZarro can read (the run file, the code file). The test for that uses POSIX owners and modes, so on Windows `--local` and `--app` fail and `--code-file` is refused; the desktop app ships for Windows, so agents there cannot connect by `--app`.

- (a) Windows: an ACL check (owner is the user, no other principal may read), with a test on a Windows runner.
- (b) Windows: pairing codes only (`--code-stdin` or the prompt), and the docs say so. **Meanwhile: (b), which is what the code does now.**

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** confirmed on the meanwhile, (b): Windows uses pairing codes only.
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

**Answered 2026-12-15 (operator, via the laptop; request 20261215T180411Z):** Q25 to Q31 as recommended (Q25 names as designed;
Q26 (a), `check` takes its loop finding from the plot specification's element graph in 0.10.0; Q28 the script does not import
annzarro; Q29 tolerances as designed; Q30 pseudocode accepted; Q31 Python only), **except Q27**: "the numbers the data decides (bin
edges, colour domains, counts and the like) must be in the specification. Run the design pass your 'if answered otherwise' names (who
computes page-side values, scope and budget), and put its open questions to the operator." M3b implementation is held until that pass
and the one-source-of-truth pass (below) are settled.

## Q32 onward

Numbers Q32 to Q39 are reserved for the Q27 design pass (page-side values); Q40 to Q59 for the one-source-of-truth design pass.


### Q32 to Q39 (2026-12-15, design-0100-plot-spec.md section 11; text by the design agent) The numbers of a plot in its specification (Q27)

The operator answered Q27: the numbers the data decides must be in the specification. Section 11 of the design says who
computes them (the server, from the document, for everything with a reference function; the page that drew them for
what depends on pixels or page-only code), under which permission and within which bounds. Each question has the
design's recommended answer, which is the meanwhile unless one is given.

**Q32. Which permission lets an agent receive these numbers?** They are counts, ranges and means under a filter the
agent itself writes, so a filter that leaves one cell turns a mean into that cell's value. Choices: (a) the Values
scope that exists: `agent.values` on and the user's per-dataset tick, reworded "Values (exact coordinates and the
numbers of plots)" (recommended); (b) a new scope "Plot numbers" beside Values, with its own setting and tick; (c) no
permission, as for `describe_dataset`'s whole-column statistics. **Meanwhile: (a).** With (a) and today's defaults a
server gives no number until its administrator turns `agent.values` on: see Q33.

**Q33. Should `agent.values` default to on where sign-in is off?** Today it is off everywhere, so on a laptop and in
the desktop app the specification has no numbers until the user finds the setting. Choices: (a) on without sign-in, off
with it, as `agent.max_level` already differs; every grant still starts with the tick off for each dataset
(recommended); (b) off everywhere. **Meanwhile: (b)**, the built default; (a) is one line and a docs sentence.

**Q34. Numbers that only a page can know come only from a page that drew them.** Automatic point size and opacity,
axis extents, dot sizes in pixels, Venn areas, a table's live search and sort: the server cannot compute them without
a window. The design takes them from the user's open view (with "see my current view") or from a `render`, and says
`needs_page` otherwise. **Recommended:** accept. **If answered otherwise:** a stated standard window (for example 660
by 332) on the server for the pixel formulae, which gives numbers no user sees.

**Q35. The clustering order of a Cell-Gene plot.** It is deterministic but computed only in the browser
(`static/js/utils/hclust.js`); the design reports it from the page in 0.10.0. Choices: (a) from the page now, a Python
reference function in a later release, about 2 agent-days with its equality test (recommended); (b) the reference
function in 0.10.0, so the order is a server number and the export runs it. **Meanwhile: (a).**

**Q36. A value per cell is never listed.** The rows of a subset or a filter, a grouping's code per cell, a score per
cell, the cells of a swarm sample and a draw order are given as their length and a SHA-256, so a script can prove it
computed the same without the tool handing out the dataset. **Recommended:** accept. **If answered otherwise:** a
separate value tool with its own design (paging, size, audit); not part of `plot_spec`.

**Q37. Small counts are given as they are.** A group of one cell is reported as 1. **Recommended:** yes: Values is the
permission, and rounding or hiding small counts would break the test that the specification's numbers equal the
product's. **If answered otherwise:** a site setting for a smallest count, below which a count is "fewer than n" and
the equality tests compare the rounded form.

**Q38. Facts a drawing already reports without Values.** `get_view` and `get_render` return `drawn.points`,
`drawn.color_range` and the axis ranges today for any grant that may see the view or receive the drawing
(`annzarro/server/agent/renders.py:698`). Under Q32 (a) the same numbers in `plot_spec` need Values. Choices: (a) keep
them in 0.10.0: they describe one drawing the user allowed, rounded (recommended); (b) give them only with Values.
**Meanwhile: (a)**, the built behaviour.

**Q39. Numbers on by default, and their cost.** `plot_spec` computes the numbers unless called with `numbers: false`,
on the `work` budget (12 a minute), within 10 seconds a call, one computation at a time for a grant; what is not
reached is marked and asked again per panel; lists are cut at 256 entries with a marker. **Recommended:** these.
**If answered otherwise:** a budget of its own, or numbers only on request.

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** Q32 (a), the Values scope, reworded "Values (exact coordinates and the numbers of plots)"; Q33 (a), `agent.values` on without sign-in and off with it, every grant's per-dataset tick still starting off; Q34 accepted; Q35 (a); Q36 accepted; Q37 yes, small counts given exactly; Q38 (a) kept; Q39 yes, as recommended.
### Q40 to Q47 (2026-12-15, design-0100-one-source.md section 12; text by the design agent) One source of truth for the agent interface

The operator's requirement of 2026-12-15: the agent interface comes from the definitions of the structures themselves,
a check fails when a structure changes and its description does not, and a new option works automatically or fails
such a check. The design extends the pipeline that exists (the panel descriptors and the generated
`panel-schema.json`), adds two generated files and twelve checks, and has an audit of 114 hand-coded places as its
appendix. Each question has the design's recommended answer, which is the meanwhile unless one is given.

**Q40. Declared shapes without pydantic?** The requirement's example names "pydantic Field descriptions on option and
request models". AnnZarro does not depend on pydantic, and the tool table already publishes a JSON-Schema subset that
its own check reads. Choices: (a) keep that form: each tool and each page route declares its arguments once, with
bounds and descriptions, and one function enforces them (recommended); (b) add pydantic as a dependency and write
models. **If answered (b):** a new runtime dependency for every install, and the same lanes at about the same size.

**Q41. One text for the user's hover and the agent's rule?** The page already holds, for every method a menu offers, a
short line, a formula and notes, and a test keeps that complete. The design makes those words the rule's words in the
plot specification; a rule adds a `math` line only where an agent needs more than the user's formula (which bin edge
is closed, which divisor). **Recommended:** yes. **If answered otherwise:** a second set of texts for agents, with a
check that each exists but none that the two agree.

**Q42. A deliberate "the sentence is still true".** The check for "a schema change must come with a description
change" keeps a committed snapshot: per key, a hash of its shape and of its words. A change of shape with unchanged
words fails. Some changes leave the sentence true (a higher maximum, a new allowed value the sentence does not list),
so the generator has a `--confirm <key>` that records the new shape. **Recommended:** accept the confirm; it is one
command, visible in the diff as a change of the snapshot. **If answered otherwise:** every change of shape must edit
the sentence, also when nothing in it is wrong.

**Q43. The page's request mapping stays a port in 0.10.0?** How a stored configuration becomes the request for a grid,
a grouping or boxes is known only to the page (`planGrid`, `serverRequest`). The numbers of the plot specification need
the same mapping in Python. Choices: (a) a Python builder held to the page by generated request vectors that must
cover every mode and method, so a new option fails a test until the builder follows (recommended for 0.10.0); (b) the
server maps a stored configuration to its own request, and the page and the evaluator share that one mapper: a change
to the page's data path, with its own design, after 0.10.0. **Meanwhile: (a).** It is the one place where a feature
costs a second edit.

**Q44. Where a derived `check` is stricter than today's.** Reading the schema instead of hand lists makes `check`
notice things it passes today: a null on a key that is not nullable, a pane share over 100, a margin's `pad`, eight
more fields of a data reference, a layer named by a Cell-Gene `height`. Choices: (a) each such new finding is a warning
in 0.10.0 unless the page itself refuses the value, and an error from the next release (recommended); (b) errors at
once. **If answered (b):** a set that passes today can be refused as a proposal after the upgrade.

**Q45. The contract between the page and the server in 0.10.0?** Some 15 of the audit's rows are numbers, names and
body shapes that the page's agent code repeats from the server (leases, id patterns, levels, the upload's keys). They
are not what an agent sees, but they are where the two built defects of the drawing lane came from. Choices: (a) in
0.10.0, as a lane beside M3b (3 agent-days; recommended); (b) after 0.10.0. **Meanwhile:** not started.

**Q46. Fix the defects the audit found now?** By reading, not yet by a test: `render` does not count a Cell-Gene Plot
as a plot, because a hand list names `cell-gene-plot` and the type is `cell-gene` (`annzarro/server/agent/renders.py:311`);
the drawing lane's tile floor has the same stale name (`static/js/agents/draw-plan.js:25`); its memory guard costs every
plot as a Cell Plot and takes large mode from 200,000 cells where the page's line is 1,000,000
(`static/js/agents/draw-guard.js:14, 22`). **Recommended:** a small lane now, each fix with a test that fails first, with
the check that forbids a panel type as a literal in the agent layer. **Meanwhile: yes**; it changes no design.

**Q47. Order: three lanes before M3b.** The fixes (0.5 agent-days), the descriptors' attributes (3) and the rule
registry with the form of a rule's output (2) land before M3b starts, because the plot specification reads them; the
other five lanes (9 days) run beside it. M3b saves about 2 of its 19.5 days. **Recommended:** this order. **If answered
otherwise:** M3b starts now with its own tables, and converting them later costs about the 2 days twice.

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** Q40 to Q42, Q44, Q46 and Q47 confirmed as built; Q43 (a), the Python builder held to the page by generated request vectors; Q45 (a), the page-server contract lane in 0.10.0.
### Q48 to Q61 (2026-12-15, design-0100-m5-inventory.md section A.7; text by the design agent) M5: what to simplify, where it lands, and what may leave

The operator's decision of 2026-12-15 asks for a measured inventory before any M5 code change. It is
`design-0100-m5-inventory.md`, measured at `5c1c5bc92`. In short: there is no large removable mass. Copied code is
3.6 % of JavaScript and 4.3 % of Python lines, dead code is under 0.3 %, the tests assert almost nothing twice.
Everything found adds up to about 4,300 product lines (1.9 %), up to 5,700 with the decisions below, and about 2,600 to
2,900 test lines of support code. Nearly all of it is in modules main owns. Each question has a recommended answer,
which is the meanwhile for planning; no code is touched on any of them before the laptop has agreed its slices.

**Q48. Where does M5 land?** 716 of 869 product modules exist on main and hold 90 % of the decision points; every
target of any size is among them. Choices: (a) a slice on main-owned modules is built from main and lands on main, in
an order the laptop agrees, and the agents branch takes it by its regular merge of main; branch-only slices land on
the branch (recommended); (b) all of M5 lands on the agents branch. **If answered (b):** each slice becomes a conflict
between the branch and main's 0.9.x work in main's busiest files, until the branch merges.

**Q49. How much of M5?** The plan has 31 slices in four waves, about 45 agent-days for about 2 % of the product.
Waves 1 and 2 (deletions, guard fixes, pure twins, test support code) give a third of the product cut and two thirds
of the test cut in about 13 days at low risk. Wave 3 (nine shared modules, 17.5 days) is medium risk. Wave 4 (14 days)
is the hottest plot and route code. **Recommended:** waves 1 and 2 now; wave 3 slice by slice as the laptop has room;
wave 4 only on the laptop's word, each slice after a characterisation test. **If answered "all":** 45 days, most of
them in files main changes weekly.

**Q50. May a test leave together with the code it alone keeps alive?** 1,212 product lines (102 JavaScript bindings,
30 Python definitions, among them five `ZarrReader` methods of 257 lines) are reached by tests and by nothing in the
product. Removing them removes their tests. The M5 rule says a test may change only where it encodes an interface M5
improves. Choices: (a) yes, item by item, each test named in the commit with the test ratchet's `--lower` output, and
the 7 true duplicates of section 6.4 the same way (recommended); (b) no test leaves. **If answered (b):** those 1,212
lines stay, and M5's deletions are the 661 lines nothing reaches.

**Q51. A characterisation test before a simplification?** Several of the best targets are named by no test
(`buildPlotLayout`, `createPlot`, the two halves of `panel-tracker.js`, `metadata_extraction`). **Recommended:** such a
slice starts by adding a test that pins today's output, committed green before the change. It adds test lines, which
M5 otherwise removes. **If answered otherwise:** those slices rest on tests that only reach the code indirectly.

**Q52. Stored forms that no release wrote** (133 lines: `order.keys`, `offered` and `layers`, the statistic ids
`pct_expressing`, `pct_above` and `detected`, `dotSizes`, a density `style`). Their readers shipped in the same
release as their panels, so only development builds between releases wrote them. Only the operator knows whether a
test site served such builds to users between 2026-10-28 and 2026-12-01. **Recommended:** remove them, after
compatibility corpus entries made from the v0.8.0 and v0.9.0 tags show that no release wrote these forms. **If test
builds were served to users:** keep them all.

**Q53. The `config.yaml` of the start directory.** Its warning says "stops working in 0.8"; the product is at 0.9.4
and the configuration reference admits the date has passed. Choices: (a) remove the layer in 0.10.0 with a changelog
line (11 lines and one test; recommended); (b) keep it and correct the sentence in three places.

**Q54. The zarr 2 library.** At least 72 lines and a required CI lane; the 0.9.1 changelog promises it works.
**Recommended:** keep through 0.10.0 and decide at 1.0. **If answered "drop":** the lane, `zarr_compat.py` and about 44
single conditionals go; a server installed with `zarr<3` must upgrade.

**Q55. API that no page uses.** `GET /api/v1/core/datasets` (documented, 9 test files), `dataset_id` as a second name
of `dataset_path`, `run_export` (no caller, test or documentation line), and the public method
`ZarrReader.load_progressively` (called by tests only). **Recommended:** keep the documented route and the public
method; remove `run_export` and the alias (16 lines). **If external tools use them:** keep all four.

**Q56. A stated minimum browser?** 23 lines of fallbacks exist for browsers no document names. **Recommended:** not in
M5; it is a support statement, not a simplification.

**Q57. One rule for mirrored code.** What repeats in AnnZarro is mostly one thing written for cells and again for
genes (and obs/var, obsm/varm, obsp/varp), or written out for x, y, z and colour. **Recommended:** a rule for new
code now (the entity or the axis is a parameter, never a second copy), and the existing pairs converted in the plan's
order: the small ones first, the two plot panels (`cell-plot.js`, `gene-plot.js`; −500 lines, high risk) last and
only with the laptop. **If answered otherwise:** pairs are merged case by case with no rule to hold new code to.

**Q58. How a move is counted by the ratchets.** Every front-end ceiling has slack 0, and the idiom ceilings are per
file: moving a counted idiom from a listed file into a new shared module fails for the new module although the total
is unchanged. The length ceiling counts comments and blank lines. **Recommended:** a per-file rise is allowed when the
total does not rise and the commit states both numbers; slices are judged on code lines and decision points, never on
physical lines. **If answered otherwise:** extractions out of the listed files are blocked, or done by suppressing
the idiom.

**Q59. Tighten the guards M5 found gaps in?** Tests taken over by `import *` (10 tests) and 9 Node subtests are
invisible to the test ratchet; an unused function that is not exported is only a lint warning; about 228 waiver
comments sit on exports that have an importer; 225 names are exported and used only in their own module.
**Recommended:** yes, as two small slices (1f, 1g); they remove no feature and stop the same growth again.

**Q60. Order against the one-source work and M3b.** M5's first two waves touch other files than the one-source lanes.
**Recommended:** run them beside the one-source lanes now; a slice that touches a file a one-source lane edits
(`opened-form.js`, `view-diff.js`, the schema descriptors, `check.py`, the tool modules) waits for that lane; M3b is
not delayed by M5. **If answered "M5 after everything":** nothing is lost but time; the measurements are rerun then.

**Q61. The wide test-support change.** One import block is repeated in 372 browser test files, one port helper in
98, one fixture in 40: about 1,700 lines, no assertion touched, but about 400 main-owned test files change by a few
lines each. **Recommended:** one scripted change on main at a moment the laptop names, rebased by rerunning the
script. **If answered otherwise:** it is done folder by folder over several slices, each a small conflict risk.

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** on their recommendations (main-owned slices on main in the laptop's order; waves 1 and 2 now, wave 3 slice by slice, wave 4 only on the laptop's word; Q53 remove; Q54 keep zarr 2 through 0.10.0), except **Q52, not answered**: it needs a fact from the operator (whether a test site served development builds to users between 2026-10-28 and 2026-12-01); its meanwhile stays.

**Q52 answered 2026-12-18 (operator, via the laptop; request 20261219T020539Z):** no test site served development builds to users between 2026-10-28 and 2026-12-01. The readers of stored forms no release wrote (133 lines) may be removed, on the condition of the recommendation: compatibility corpus entries made from the v0.8.0 and v0.9.0 tags must first show that no release wrote these forms; a form a release did write keeps its reader and is reported. The laptop sets the order of the parts on main.
### Q62 and Q63 (2026-12-15, integrator; from the reviews of the M3b preparation lanes)

**Q62. Control genes on a store with stored zeros: what counts as "detected"?** The product chooses the control genes of a
control-adjusted signature score by detection rate. Its sparse paths count stored entries
(`annzarro/core/gene_score.py:958` CSC, `:883` CSR), but its dense path counts non-zero values (`:1550`). On a sparse
store that keeps explicit zeros, which is common after thresholding without `eliminate_zeros`, the same data gets other
controls and other scores than it would as dense. In one reproduction every one of 200 cells differed, by up to 14.4
relative. The plot specification's Python reference reads dense values and so cannot follow the stored-entries rule.
Choices: (a) the product counts non-zero values on every layout, which costs one read of `data` on CSC (recommended);
(b) stored entries stay the rule, and the export of a control-adjusted score is marked as not reproducible from a
dense read. **Meanwhile:** the reference keeps (a), and a strict xfail test records the difference. The fix is in
main-owned code, so it goes through the laptop (the backports reply of 2026-12-16 names it, with a second, rarer
defect: CSR row totals lose cells to cancellation at extreme dynamic range).

**Q63. matplotlib for the exported script's figures?** The plot specification's export (M3b lane 7) draws a figure
only when asked. Its numbers and `--check` paths run without matplotlib and are tested in every gate. The figure code
is untested, because matplotlib is in no test environment and in no extra of `pyproject.toml`. Choices: (a) add
matplotlib, pinned, to the `test` extra and `constraints/test-toolchain.txt`, so one test draws a real figure in CI
(recommended; a test dependency only, never imported by the package); (b) leave the figure code untested, with a
visible skip. **Meanwhile:** (b).

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** Q62 closed (main changed the detection rule in 0.9.6; the reference follows in d7c530f5e); Q63 (a), matplotlib pinned in the `test` extra.
### Q64 (2026-12-16, integrator; from M3b lane 9, found by running the real page)

**Q64. A table filter on a date column passes every row.** A Cell Table or Gene Table filter whose condition needs a
date input (for example "before" or "between" on a date column) throws inside SearchBuilder, because its date picker
(dtDateTime) is not loaded. The page then falls back to the unfiltered table, so the filter shows but keeps every row.
Found by the reference lane's browser test, which runs the page's own `initializeDataTable` (11 vectors flagged
`builder_error`). Choices: (a) fix the page: load the date picker, or offer only conditions that need no date input on
a date column (recommended; a product fix, its own small lane with a browser test); (b) keep the behaviour and say so
in the docs. **Meanwhile:** the reference records the page as it is (every row passes), so the plot specification
matches the page either way.

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** closed: main fixed the page's date filters in 0.9.6 (the reference compares by day, 57e2ef28b).
### Q65 (2026-12-16, integrator; from the review of M3b lane 11)

**Q65. Is a cell name stored in a panel set a value?** A stored set's locked cell reference names a cell (text the
dataset's maker wrote; cell names are often sample or patient ids). `check_panel_set` withholds it from an agent without
Values (Q15 (a), L24), but the plot specification lists it among a node's sources. Choices: (a) it is a value: the plot
specification drops it without Values, as check does (recommended; lane 11 round 2 builds this); (b) the document's own
content needs no scope (design-0100-plot-spec.md section 2 as worded). **Meanwhile:** (a); lane 11's merge is held.

**Answered 2026-12-18 (operator, in session, ~10:33; work/orch-rulings/RULING_annz_Q65_values_read_time_operator_r1.txt):** "that's fine. E.g., gene and even cell names can be stored and shared." Values is checked at read time (a stored set's withholding follows the grant's Values when a result is read, not when it was made); the rulings J4b, J4b-r2, J4b-r3 and J4b-r4 stand. How "can be stored and shared" applies to agents is Q74.
### Q66 to Q71 (2026-12-16, integrator; the main-first plan, design-0100-main-first.md section 11, drafts M1 to M6)

**Q66 (M1). Does the one-source foundation go to main now, as 0.9.6 work?** Slices 1 to 3 (branch alignment;
descriptors, rules and checks with the settings-literal guard; the test ratchet) as pull requests into the laptop's
release branch. Measured: +0.05 % boot bytes, no new request, under 10 s of CI, one descriptor line per new key.
**Recommended:** yes. If after 0.10.0: each main release is replayed by hand until then (0.9.4's cost: about 320 lines
by hand, none forced by a check). **Meanwhile:** nothing goes to main; slice 1 may start on the branch.

**Q67 (M2). Where does the prose live once the page reads descriptors?** In place costs +1.96 % of boot JavaScript
(misses +<1 %). (a) a words file beside each descriptor, joined by the generator, held by a two-way check (+0.97 %;
recommended); (b) a generated, stripped copy the page imports; (c) accept about +2 %. **Meanwhile:** not started.

**Q68 (M3). The settings-literal guard in slice 2?** Without it a key added to the Cell Plot, the Gene Plot or a table
and not to the descriptor fails no check on main. **Recommended:** yes (about 60 lines of test, removed by slice 5).

**Q69 (M4). Must a new key need the confirm command?** **Recommended:** no; check 9's shape leaves out key names, and
`--confirm` stays for a real change of a key's own shape (Q42).

**Q70 (M5). A sentence for every Plot Options field?** 39 of the Cell Plot's 55 fields have a label and no sentence.
(a) a check that a new field has one, today's fields on a list that may only shrink (recommended); (b) write all now
(main-owned, the laptop's); (c) labels stay the description.

**Q71 (M6). Who measures first-plot time?** The cluster cannot resolve below about 300 ms (two jobs on one commit
differ by up to 590 ms). **Recommended:** the laptop, on the slice-2 pull request and on the branch before 0.10.0
merges, before and after slice 4; the probe test (`local/v0100-main-first-probe-boot`) is the common instrument.

Also from the 0.9.5 replay (main095 report, drift D1 to D14): five cheap meaning checks catch 10 of the 14 open drift
items (a normaliser fed every key it reads; rule parameters against the reference signatures; descriptor defaults
against the page's profiles; reference vectors through the real paths; builder cases for over-cells and set lock).
They are proposed for slice 2; the M3b-owned items (D1, D3, D5, D6, D7, D11) go to their lanes.

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** on their recommendations.
### Q72 (2026-12-17, integrator; from the review of M3b lane 12, round 6)

**Q72. Is the Python export delivered inline or as a file?** The design limits the exported script's text to 128 KiB
(design-0100-plot-spec.md section 2, "Size", chosen so the script fits one tool result). The limit bounds the agent's
context, not the file, and it already bites: the ten-panel Cell Counts case (`bar_split`) is 165,549 bytes and cannot be
exported; the largest single-panel case was 1.5 KB under the limit after its comments were trimmed by hand. Choices,
with their cost:
(a) inline, 128 KiB, unchanged; the export emits only the code a given specification reaches (lane 12 round 7, measured:
about -14.6 KB on the largest case, `bar_split` down to 128,080 bytes, exportable). Cost: none beyond that change, but
a large set still splits into per-panel exports.
(b) deliver the script as a file or link with a larger file limit (for example 1 MiB), the inline answer staying at
128 KiB with the file's name, size and hash. Cost: one file per export to store and serve (the scope rules of the
answer apply to it), and a reader must open the file.
(c) raise the inline limit (for example to 256 KiB, the size of the plot-specification answer). Cost: up to twice the
agent context per call.
(d) import shared helpers from the installed AnnZarro instead of embedding them (saves about 95 KB). Cost: the script
is no longer an independent recomputation from the specification alone, needs the exact version installed, and hides
the arithmetic from its reader. Not recommended.
**Recommended:** (a) now, and (b) when sets larger than about ten panels are exported whole. **Meanwhile:** (a); lane 12
round 7 builds it.

Under Q65, ruling J4b (2026-12-17, integrator, from lane 11 round 6): without Values, the plot specification may read
the cell names (and gene names) through the check's existing name read (at most 3,000,000) only to remove them from its
answer; no count, lookup or number comes from that read, and the numbers stay shut. Above that size, or if the names
cannot be read, the answer without Values repeats no text the user wrote, except ids the builder makes, the panel
schema's own words and the dataset's column, layer and slot names. The operator may override this with Q65.

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z, every recommendation of the integrator's list accepted):** (a), inline, 128 KiB, only the code a specification reaches (built, merged cdec15751).

### Q73 (2026-12-17, integrator; from the v0.9.6 merge)

**Q73. Local agents and the desktop app's request token.** v0.9.6 (`request_token.py`) makes the desktop app's server
refuse a request without `X-AnnZarro-Token` or the cookie. Local agents (`agent connect --app`, `mcp --connect --app`)
send neither. Choices: (a) exempt `/api/v1/agent/*` and `/mcp` from the token check (loosens the new rule); (b) the app
writes its token into the owner-only run file and the agent client sends it (recommended); (c) no desktop agents in
0.10.0. **Meanwhile:** nothing built; desktop agents cannot connect.

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z):** (b).

### Q74 (2026-12-18, integrator; from the operator's answer to Q65)

**Q74. What "cell names can be stored and shared" means for agents.** (a) Narrow: the read-time Values check is
confirmed and a stored set's cell names stay withheld from an agent without Values, as built (recommended); (b) broad:
a set's text is the user's own content and needs no scope, so only the numbers stay behind Values (removes most of
lane 11's withholding code).

**Answered 2026-12-18 (operator, via the laptop; request 20261218T192102Z):** (a), the narrow reading.

Under J4b, stored drawings and proposals (2026-12-19, integrator, round 14). A drawing or proposal of a set the dataset
stores keeps two forms of every text. How an agent is told is in one module, `annzarro/server/agent/told.py`:
- **Made once.** When it is stored, with Values on or off, the server writes the withheld form beside it: every string of
  the document that the redaction rewrites, with what it makes of it, from the dataset's names of that moment.
- **Applied once.** When the page's words arrive they are told with those pairs, then cleaned and cut, and kept in both
  forms. Only sentences are rewritten (`message`, `reason`, `why`, the text of a notice, the headline and lines of the
  coverage). Keys, states, kinds and numbers stay; another word is dropped if it is none of the page's own. A number, or a
  word the page's sentences are made of, is replaced only where the page quotes it or names the focused cell. A text over
  4,000 characters (chosen), or past 256 KiB in one record (chosen), is told as "A long text was left out."
- **Chosen at each answer**, once, from the grant and `agent.values` as they are then: raw or withheld. No answer reads the
  dataset or makes a redaction. Values switched on after the request show the set's own text; switched off, they hide it
  at the next answer. The titles in a picture are chosen when the page takes the request.
- **A record without a withheld form** (made by an earlier version, or whose form could not be made) is told, without Values,
  by its status, the states of its plots under the handles `p0`, `p1`, and a sentence that says why; its PNG comes without
  the recipe and its SVG not at all.

### The old way of connecting ends (2026-12-21, contract 0.10.0 of the connection, section 9)

Every agent of the `annzarro` program connects by a key of its own: at the encrypted address for agents, or signed at the page's port. The
one-time code, the `pair` tool, its session and its token stay for a program without the `annzarro` program, on a hosted site over HTTPS
only. This replaces the answers to five questions above:

| Question | Its answer was | Now |
|---|---|---|
| Q8 | no token on plain loopback without a run file | the program has no token; it connects through a tunnel with its key |
| Q12 | with `--cert-sha256` the certificate's fingerprint alone decides | there is no `--cert-sha256`: AnnZarro's own key decides, from the prompt |
| Q22 | with sign-in, codes and tokens work over plain HTTP, for a shorter time | they do not. An agent with a key signs there, and `agent.plain_http: false` closes it |
| Q24 | Windows uses pairing codes only | open again: there are no codes for the program, and what it does on Windows is decided separately |
| Q73 | (b), the desktop app's request token in the run file | the token stays in the app. `--app` uses the encrypted address, which needs none |
