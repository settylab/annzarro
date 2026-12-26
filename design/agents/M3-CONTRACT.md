# M3 contract: propose

Items of M2-CONTRACT section 3h (the rules added after the security review of M2) are cited here by number; that
section is in `M2-CONTRACT.md` since the eleventh pass, with 3i (call budgets), 3j (the pairing budget) and 3k
(Connect) after it.

Design agent, 2026-12-12, ninth pass. Written before the M3 lanes start, so that four implementers build in parallel
against one set of names and shapes. The design agent changes this file; lanes build to it, and a lane that finds its
code disagreeing with it stops and reports (HANDOVER 9a). Read at `dominik/v0100-agents` `9e6bc093` (local; M2 with
the red-team fixes). Nothing was run. Statements about code are from reading the named function; where a lane must
confirm one before it builds on it, the line says "to verify".

**What M3 is** (HANDOVER section 3): proposals, preview with the change highlighted, accept as one undo step,
permission levels, the desktop hidden window. Done when the full suite is green on Slurm, the docs build, and the
end-to-end runs of section 12 pass: an agent proposes, a test page previews, accepts and undoes.

**Sources**, in precedence: HANDOVER section 4; amendment 5; amendment 4 with its Correction 1; amendment 3 (the
desktop app, the 0.9.4 "propose" row); amendment 1 (Proposals, How the page learns of it, Preview with highlights,
Permission levels, the desktop's four differences); `design-0100-view-diff.md` (the card); `design-0100-filter-intent.md`
section 3 "M3" and section 4; `M2-CONTRACT.md` with 3a to 3h. Where they leave a shape open, the choice here is a
design decision and is marked **decided**. A number this file picks is marked **chosen**.

**Not M3:** guides, `propose_guide`, `list_controls`, `controls.json` (M4); OAuth; value tools; a save tool (there
is none, ever: the user saves an accepted view with Save Panel Set); "do it for me".

## 0. Invariants

Invariants 1 to 7 of `M2-CONTRACT.md` section 0 and invariant 8 of 3h bind every M3 lane, with these readings:

- **1 (off means absent)** gains: no proposal rule, no `agent/lane` rule, nothing under
  `<state_dir>/agent-proposals/`, no `run/levels.json`, no `~/.annzarro/agent-endpoint.json`, no **File ▸ Agents…**
  item and no hidden window.
- **4 (agents propose; the user decides)** loses its last sentence. M3 has proposal tools. No tool accepts,
  declines, previews, sets a level, adds a dataset or reads a decision that is not its own proposal's.
- **8 (a decision is checked where it is used)** is the rule behind sections 4.4, 8.3 and 11.

M3 adds four:

9. **Only a page decides, and it decides about one document.** Accept, decline, the level and the result are page
   routes under `page_guard`. A decision carries the SHA-256 of the document the page compared and applied, and the
   server takes it only for that document. The first decision wins (compare-and-swap under the store's lock); every
   later one is told the state it lost to.
10. **One document, one comparison, one open path.** What the server checked is what it stores, what the page
    fetches, what the card compares and what Preview opens: the same bytes, held together by the hash. The card is
    `changesFor` of `ui/change-card.js` with `origin: 'proposal'`. Preview and Accept open the document through the
    path a pasted link takes. Nothing of either is written a second time.
11. **A proposal never changes the dataset, never answers a question of the page, and never speaks for the user.**
    Its dataset is the tool's argument, inside the grant. Keys the schema marks `owner: "user"` are dropped when the
    document is cleaned (3h item 5). "Load all?" and every other question are raised to the user as for a link.
12. **Unasked is never unseen.** A level above Ask applies a change only in the one visible page that holds the
    level, says so at once with **Undo**, and never for anything on the list of section 8.4. The check is the
    server's, at the accept (invariant 8), not the page's alone.

## 1. The pieces

| # | Piece | Lane | M2 code it reuses |
|---|---|---|---|
| P1 | Proposal store, the four tools, the page routes of a proposal | propose-core | `agent_guard`, `page_guard`, `limits.take` and `begin_wait` (3c item 2, 3d), `store` and `atomic_store`, `state.PROVIDERS` and `STAMPS`, `activity`, `datasets.in_grant`, `clean_set` and check tiers 0 to 2, the `owner: "user"` cleaning and the id rule (3h item 5), `describe.label` (3h item 6), `views.normal`'s panel-record rule (3h item 2), `renders.may_draw` (3h item 5) |
| P2 | The card and the notice | propose-page | `panel-waiting.js` and `hooks.js`, `dom.js` (`framed`, `quoted`), `ui/change-card.js` `changesFor`, `app/kept-filter.js` `changesOnScreen`, `ui/set-panels.js`, `panel-kinds.js`, `button-state.js`, `polling.js` |
| P3 | Preview, Keep, Accept, Discard, Decline, Undo, the result | propose-page | `main.js` `_openLink` and `_applyView`, `app/view-history.js` `begin`, `app/history-apply.js`, `app/headless-inspect.js`, `agents/api.js` |
| P4 | The filter of a proposal (HANDOVER 9b) | propose-page | `DataManager.previewSubset(…, {carry: true})`, `lossSentences`, `mergeDormant`, `dormantOf`, `findDormant`, the shared vectors |
| P5 | Levels above Ask, the administrator's cap | levels-owner | `grants.public`, the run directory, `draw-gate.js` `whenIdle`, `panelset-load.js`'s add mode, the row menu of `panel-agents.js`, the three-Cancels pause |
| P6 | Adding a dataset to a grant | levels-owner | `POST grants/<id>/scope`, `datasets.resolve` |
| P7 | The desktop app: owner header, hidden window, endpoint file, `--app`, the menu | desktop | amendment 4's handshake (`local/hello`, `local/unlock`, `POST owner`), `owner.py`, the whole drawing lane unchanged, `connect-prompt.js`, the bridge's `--local` path, `host_words.py`, `state-logic.js` |
| P8 | Owner tokens end (the M2 gap) | levels-owner | `owner.py` (`issue_token`, `token_valid`), the locked state of `owner.js` and `unlock-dialog.js` |
| P9 | Security re-test | integrator and a red-team agent | `test_agents_route_reach.py`, the off-means-absent test, the security tests of M2-CONTRACT 3h |

## 2. Server modules and settings

| Module (`annzarro/server/agent/`) | Holds | Lane |
|---|---|---|
| `proposal_form.py` | pure: the shapes of section 3a as validators (`propose_args`, `accept_body`, `result_body`, `public`), no Flask, no store. The browser tests' mock imports it (3h item 2: "the mock cannot drift again") | propose-core, first commit |
| `proposals.py` | the store: `<state_dir>/agent-proposals/index.json` and one `<id>.json` per document, 0700 and 0600, through `atomic_store`; states and their compare-and-swap; `stamp`; `end_for_grant` | propose-core |
| `proposal_tools.py` | `propose_view`, `get_proposal`, `wait_for_decision`, `withdraw_proposal`, registered in `tools.py`'s table | propose-core |
| `proposal_routes.py` | the page routes of section 3; registers `PROVIDERS["proposals"]` and its stamp as `render_routes.py` does | propose-core |
| `levels.py` | `<state_dir>/run/levels.json`: the level a page holds for a grant, its lease; `of(config, grant)`, `set`, `may_apply`; `agent.max_level` | levels-owner |
| `owner.py` | lifetimes of an owner token (section 11) | levels-owner |
| `desktop.py` | registered only when agents are on **and** the server is the app's (`host_words.is_desktop()`, section 10.0): the lane-host document, the endpoint file | desktop |

One setting is declared in M3, in the policy registry with its configuration-reference and hosting-checklist rows:
`agent.max_level` (amendment 1), values `ask`, `add`, `change`. Its default is `ask` with sign-in and `change`
without (amendment 1's deployment table: "the user's choice" for the desktop app and a self-started server, "admin's
cap, default Ask" for a server with login; under amendment 4 "self-started" reads "the owner, proven"). The owner of
a server without sign-in is the person who writes its configuration, so the cap narrows nothing there; the level of
every grant still starts at Ask.

State that several workers must agree on stays out of a worker's memory (M2 section 1): proposals in
`agent-proposals/`, levels in the run directory.

## 3. Routes and tools

### Tools on `/mcp` (`agent_guard`; each call spends the budget of its kind before anything is resolved, M2-CONTRACT 3i)

| Tool | In | Out | Needs |
|---|---|---|---|
| `propose_view` | `{dataset, set, mode: "replace"\|"add", description, reason, render?}` | `{"proposal": <id>, "status": "pending", "sha256", "expires", "findings": [...], "waiting": [<id>, ...], "next"}` or a tool error with `findings` | allowed, not paused, dataset in the grant and readable |
| `get_proposal` | `{proposal}` | the agent form of section 3a | its own proposal; allowed, not paused |
| `wait_for_decision` | `{proposal}` | as `get_proposal`, after at most 25 s | as above; one wait mark (3d) |
| `withdraw_proposal` | `{proposal}` | `{"proposal", "status"}` | its own proposal; allowed (a paused agent may withdraw) |

`set` is a document or the name of a stored set, never a path or an address (M2 section 5). `whoami` gains the
grant's `level` (`levels.of`) and `max_level`.

### Page routes (blueprint `agent`, under `<root>/api/v1/agent/`, all `page_guard`)

| Route | In / out |
|---|---|
| `GET state` | gains `"proposals": [<card form>, ...]` (pending ones of this user, oldest first) and, in each grant, `level`, `level_page`, `max_level`, `version`, and the user's own `version` at the top (8.6); with login off also `"owner": {"expires", "idle_s"}` (section 11). The proposal store's stamp joins the `ETag` |
| `GET proposals/<id>` | the page form: the card form plus `"document": <text>`, `"findings"`. `Cache-Control: no-store` |
| `GET proposals/<id>/image` | the `layout.png` of the attached drawing, `404` when there is none or it is gone |
| `POST proposals/<id>/accept` | in `{"sha256", "page", "auto"?: bool, "filters"?: {...}}` (at most 256 KiB); out `{"status": "accepted"}`, with `auto` `{"status": "pending", "filters": [...]}` (17.5); `409 {"error": "not_pending", "status"}`, `409 {"error": "hash_mismatch"}`, `409 {"error": "not_in_scope"}`, `403 {"error": "level", "why"}` for a refused `auto` |
| `POST proposals/<id>/decline` | in `{}`; out `{"status": "declined"}`; `409 not_pending` |
| `POST proposals/<id>/result` | in `{"sha256", "page", "phase": "preview"\|"accepted"\|"discarded", "panels": {...}\|null, "subset": {...}\|null}`; out `{"kept": bool}` |
| `allow`, `resume`, `scope`, `level`, `pause-all`, `renders/<id>/consent` | gain `"version"` in the body; `409 {"error": "state_moved", ...}` with the state as it is now (`consent`: the error alone; 8.6). `pause-all` answers `{"paused", "version", "grants"}` |
| `POST grants/<id>/deny` | on an agent that is allowed by now: revokes it (8.6) |
| `POST grants/<id>/level` | in `{"level": "ask"\|"add"\|"change", "page", "version", "renew"?: true}`; out the grant object; `403 {"error": "above_cap"}`. With `renew` the request only extends a live lease and never makes one (8.1) |
| `POST grants/<id>/scope` | gains the body `{"dataset", "add": true}` (section 9) |
| `GET <root>/agent/lane` | desktop only: the lane-host document (section 10) |

No route is added for the agent side. `POST owner` answers `{"token", "instance", "expires", "idle_s"}`.

### 3a. Shapes

- **Ids and hashes.** A proposal id is 32 lowercase hex characters (128 random bits), made by the server.
  `sha256` is the SHA-256, lowercase hex, of `document`: the cleaned set as the canonical JSON text the server wrote
  (UTF-8, sorted keys, no insignificant space). The page hashes the text it received and parses that same text; it
  never serialises the document again.
- **Card form** (`state.proposals[]`): `{"id", "grant", "agent", "dataset", "mode", "status": "pending", "created",
  "expires", "description", "reason", "sha256", "panels": [{"id", "type", "title"}], "warnings": <int>, "render":
  <id>|null, "reviewing": bool}`. `agent` is the grant's name; `dataset` is the grant's own matched name (3h item 6
  C3). `description`, `reason` and every `title` are agent text: returned as data, shown framed.
- **Page form** (`GET proposals/<id>`): the card form with any `status`, plus `"document"` (text), `"findings"`
  (the check's findings of level warning and note, as `check_panel_set` returns them) and `"why"` (AnnZarro's fixed
  sentence for an ended proposal, else null).
- **Agent form** (`get_proposal`, `wait_for_decision`): `{"proposal", "dataset", "mode", "status", "created",
  "expires", "sha256", "reviewing": bool, "decided": <time>|null, "applied": "by_user"|"unasked"|null, "why",
  "result": {"phase", "at", "panels": {"<panel id>": {"state", ...}}, "subset": {...}|null}|null, "next"}`. It never
  holds the document (the agent has it), the user's view, the page id or anything of another proposal.
- **States** (amendment 1): `pending` → `accepted` | `declined` | `expired` | `superseded` | `withdrawn`; 0.10.0 adds `closed` (17.6) and
  makes no row `superseded` any more (17.5). `reviewing` is a mark on a pending proposal, not a state.
- **`result.panels`**: the per-panel records `inspect()` builds (`app/headless-inspect.js`), in the normal form of 3h
  item 2: keys `state`, `message`, `coverage`, `notices`, every string a label, `message` and notice texts cut to
  300. **`result.subset`**: `{"requested", "applied", "n", "n_total"}` (filter-intent section 3), holding conditions
  of the agent's own document only.
- **Level names:** `ask`, `add`, `change`, ordered; `change` includes `add`. A grant object's `level` is the level
  in force now, `level_page` the 16 hex of the page that holds it (null at `ask`), `max_level` the cap.
- **`page`** is the 16 hex a page makes once per load (3h item 2, `PUT view`). It is no secret and proves nothing;
  it tells pages of one user apart.

## 4. P1: proposals, the store and the tools (propose-core)

### 4.1 `propose_view`, step by step

1. `agent_guard`; the shape of the call; then the `propose` budget: 6 a minute for the grant, amendment 1's "6
   proposals a minute", counted before anything is resolved and apart from the budgets of reads, checks, waits
   and drawings (M2-CONTRACT 3i). `get_proposal` and `withdraw_proposal` spend `read`, `wait_for_decision` `wait`.
2. The grant is allowed and not paused ("paused by the user"); `dataset` is in the grant and readable by the user
   (`datasets.in_grant`; else `not_in_scope`, 3h item 6 C2).
3. `mode` is `replace` or `add`. `description` and `reason` are required strings, at most 2,000 and 500 characters
   **after** cleaning; cleaning is the character rule of `describe.label` (category C, `Zl`, `Zp` to spaces) with
   line feeds kept in `description`, at most 20 lines (chosen), and no cut to 100: these two are the free-text
   fields of a proposal, named exceptions in the sense of 3h item 6 C5. Empty after cleaning: tool error
   `text_required`. Too long: `text_too_long`, never a silent cut (the user must read what the agent wrote, whole).
4. The set is resolved (a document, or a stored set by name: `set_not_found` with labels, 3h C2) and cleaned as a
   pasted link is (`clean_set`: 1 MiB, depth 64), then: `owner: "user"` keys dropped, the id rule applied (3h item
   5), any dataset or store path the document carries dropped (invariant 11), its `description` **replaced** by the
   argument (one text, in one place).
   **Only panels the layout lists (decided, eleventh pass; found by the core lane, integrator's rulings; built at
   `cdc122ee`).** The
   card, the limit of 24 panels and the levels count a proposal's panels from `view.layout`. The page also opens
   panels that older forms name elsewhere: a flat `view.panels` list, or a top-level `panelConfigs` or `panels`.
   A proposal in such a form would show no tiles on its card and open panels on Accept. So: a document with a
   flat `view.panels`, or with a top-level `panelConfigs` or `panels` and **no** `view`, is refused with the tool
   error `legacy_panels_refused` ("Use view.layout.panelConfigs; …"), nothing stored. A document with a `view`
   **and** a top-level `panelConfigs` (the form the app itself saves) has the top-level key dropped here, as
   `check`'s normal form drops it, and is counted from its layout. Tests: each of the three refused forms; an
   app-saved set is accepted and its card counts its tiles; mutant: the top-level key kept.
5. Check tiers 0 to 2 against `dataset`. An error refuses the proposal: tool error `check_failed` with the
   findings, nothing stored, one activity record. Warnings and notes are kept and travel. `mode: "add"` with a
   `subset` key adds the note `subset_ignored_in_add` (filter-intent section 5).
6. `render`, when given: accepted only when that drawing request is this grant's, for this dataset, ended `done` or
   `partial`, its document hash equals this proposal's, and `renders.may_draw` does not answer `no` now. Else tool
   error `render_mismatch` (with which of the four failed, as a fixed word). An agent draws first, then proposes the
   same document (amendment 3 "Proposals").
   **"Its document hash equals" (decided, tenth pass; found by the core lane, confirmed at `b2a06fd2`).** The two
   stored hashes are never compared: a drawing's `sha256` (`renders.document_hash`, `renders.py` 337) is of its own
   document with the agent's description and `ensure_ascii`, a proposal's is of the canonical text of step 4's
   document with the description replaced, so they differ for every pair. The test is: step 4, whole, applied to
   the drawing's stored document (`document.json` of the request) with **this proposal's** description, gives the
   proposal's canonical hash (`proposal_form.digest(canonical(prepare(…)))`). "The same document" therefore means
   equal after the proposal's cleaning and up to the description, which no plot draws. A drawing whose document is
   gone or is no longer a set fails as a mismatch, with the word of the document. The drawing lane, its hash and
   its records are unchanged; the two `sha256` fields name different texts and no text of ours invites an agent to
   compare them (`render` takes the request's id). Tests: a drawing and a proposal of one document with different
   descriptions and a name outside ASCII are linked; one changed panel setting is `render_mismatch`; mutant: the
   stored hashes compared (nothing is ever linked).
7. Stored under the lock: id, hash, `pending`, `expires` = now + 30 minutes. It replaces none: up to 3 of one agent wait beside
   each other, and with 3 waiting nothing is stored (`proposals_waiting`; changed for 0.10.0, 17.5).
8. One activity record and one audit record (`agent.proposal`, `via: "agent:<grant id>"`): id, hash, mode, the
   dataset's matched name, the description as a label in `detail`, the count of panels. Never the document.

`next` on success: "The user has been told. Call wait_for_decision. Nothing changes on the user's screen until they
accept."

### 4.2 The store

- At most 50 proposals for each user, pending and ended together; beyond that the oldest ended one goes, and when
  all 50 are pending the tool error is `too_many_pending`. Documents are dropped 24 hours after `created`; the index
  row stays 7 days (chosen) so that `get_proposal` can still say what happened; the audit record stays.
- What the store holds for one user is at most 16 MiB together (chosen: 50 times 1 MiB would be the bound
  otherwise). The sum is of the documents, the index rows and the kept results (eleventh pass: built at `cdc122ee`; first written as "documents"). Beyond it, ended proposals give up their document and their results first, oldest
  first; then a new proposal is `store_full`, and a `result` that does not fit is not kept and answers `{"kept":
  false}` without an error (4.3).
- Every change of state is one locked step that reads the row again. `expired` is written by whoever reads a
  pending row past its time (lazily, as the render store does), so no timer is needed.
- `end_for_grant(grant, why)`: pending proposals of a grant become `withdrawn` with `why` "The agent's access
  ended." It is called where 3h item 5 ends a grant's drawings: Revoke, Deny, expiry, `DELETE /mcp`, the
  administrator's revoke. When the dataset leaves the agent's reach, `why` says which way (`datasets.refusal`) and
  Activity gets a record. **Pause does not end them** (decided): a
  pending card is a document already checked, waiting for the user's own decision; pausing stops the agent from
  acting and from hearing, not the user from deciding. While paused: no new proposal, no tool answer but
  `whoami` and `withdraw_proposal`, and nothing applies unasked (section 8.3).

### 4.3 Reviewing, deciding, the result

- `POST result` with `phase: "preview"` marks the proposal `reviewing` for 30 minutes from that request and moves
  `expires` to at least the same time (chosen: a proposal does not expire under the user's eyes). `phase: "discarded"` clears the mark. The agent may still withdraw.
- `POST accept`, one locked step: the row is `pending`; `sha256` equals the stored hash; the grant is still
  allowed (a revoked grant's proposal is already `withdrawn`); the dataset is still in the grant and readable
  (`not_in_scope`, and the proposal ends `withdrawn`); with `auto: true`, `levels.may_apply` (section 8.3). Then
  `accepted`, `decided`, `applied` = `"by_user"`; with `auto` the row stays `pending` until the page says that it is on the screen, and is
  `"unasked"` then (17.5). One audit record (`agent.proposal_accept`, the
  page's name as 3h item 3 (e) gives it) and one activity record.
- `POST decline`: `pending` → `declined` (`closed` with another dataset open, 17.6), records likewise. No text travels from the user to the agent.
- A proposal accepted twice (two tabs): the second gets `409 not_pending` with `"status": "accepted"`.
- `POST result`: accepted for a proposal that is `pending` (phase `preview`, `discarded`) or `accepted` (phase
  `accepted`), with the right `sha256`; one result is kept for each phase, the newer replacing the older. The body
  passes `proposal_form.result_body` (the normal form of 3a) before anything is written. Out `{"kept": true}`, or
  `false` with no error when the proposal has ended or the user's store has no room for it (4.2): the page has
  nothing to repair.
- **What the agent receives of a result is decided at the hand-out** (invariant 8; decided by precedence).
  Amendment 1 sends the page's `inspect()` result to the agent. Amendment 3, which ranks above it, puts a drawing's
  "state and coverage" under the Images scope. So `get_proposal` gives, for each panel, `state` always (ready,
  question, error and so on: whether the proposed panel works), and `message`, `coverage` and `notices` only where
  `renders.may_draw(grant, dataset)` answers `on` at that call, or the grant has `see_view`. `result.subset` is
  given with its numbers only with Values; without them it says whether it was applied (17.4).

### 4.4 `wait_for_decision`, `get_proposal`, `withdraw_proposal`

- Every call checks the grant and the dataset again (M2 section 5). A proposal of another grant is `not_found`,
  the same answer as an id that never existed.
- `wait_for_decision` is 3d item 1 unchanged: one mark for both waiting tools, the server's and the user's bounds,
  a wait without room answers at once with `next` "AnnZarro is busy, so this answer did not wait. Call get_proposal
  in 10 seconds.", and an ended proposal is answered before any mark is taken. It returns when `status`,
  `reviewing` or `result` changes.
- `withdraw_proposal`: `pending` → `withdrawn` (why: "The agent withdrew it."); any other state is returned as it
  is, without an error.

### 4.5 Tests (propose-core)

Each is new; "fails before" is the lane's base, where the tool or route does not exist, and each rule has a mutant
that must fail a named test.

- **Tool:** a valid `replace` and a valid `add` are stored `pending` with a hash that equals the SHA-256 of the
  returned document text; a tier 1 error refuses and stores nothing; warnings are returned and kept; missing
  `description` or `reason`, 2,001 characters, a text of control characters only; `set` as a path or an address is
  refused; a dataset outside the grant; a paused grant; a pending grant (only `whoami` works); the seventh call of
  a minute. A document with a gene-set `consent` and a dataset path stores neither (search the stored file). A
  250-character panel id is a check error.
- **Several, and review:** a second proposal stands beside the first and names it in `waiting`; the fourth is `proposals_waiting` (17.5); a reviewed proposal is
  still `pending` 40 minutes after `created` (injected clock) and `expired` 31 minutes after the mark.
- **`render`:** another grant's request, another dataset's, a request still drawing, another hash, and Images
  turned off since: each `render_mismatch`; the matching one is attached and `GET …/image` serves it to the user.
- **State machine**, two "workers" on one state directory as 3c item 2's tests: 12 racing accepts give one `200`
  and eleven `409`; accept after decline, decline after accept, accept after withdraw, after expiry and after
  supersede are `409` with the true state; accept with another hash is `hash_mismatch` and changes nothing; a
  replayed accept is `409`.
- **Invariant 8:** revoke, deny, expiry, `DELETE /mcp` and the administrator's revoke each leave the grant's
  pending proposals `withdrawn` with the sentence; a dataset taken from the user makes accept `not_in_scope`; Pause
  leaves the card, refuses `propose_view` and `get_proposal`, allows `withdraw_proposal`, and a manual accept still
  works.
- **The result:** unknown keys at every depth are dropped, strings are labels (3h item 2's probes on this route);
  with Images `ask` and no `see_view` the agent's answer holds `state` only; after the scope goes `on` the same
  stored result gives the rest; after it goes `off` again it does not (mutant: the filter applied when storing).
- **Waits:** 3d's tests run for `wait_for_decision`; one grant waiting on a drawing cannot also wait on a decision
  (`429`); a wait in one worker returns within one second of an accept made in the other (the change travels
  through the store; mutant: an event kept in one worker's memory).
- **Bounds:** the 51st proposal; 16 MiB; the document gone after 24 hours with the row readable; the row gone
  after 7 days.
- **Two worlds:** the route-reach test lists every new rule: a bearer token on each page route is
  `bearer_not_accepted`; a cookie or an owner header changes nothing at `/mcp`; with login off each page route is
  `locked` without the header. **Off means absent:** no proposal rule, no `agent-proposals/`.
- **No secret, no foreign text:** the poisoned-dataset walk of 3h item 6 runs over the four tools; the audit and
  activity records hold no document and no filter column or value.
- **Mutants:** the hash taken from the request instead of the store; the compare-and-swap done outside the lock;
  `end_for_grant` not called on `DELETE /mcp`; the argument `description` not replacing the document's; the tool
  limit taken after the check.

## 5. P2: the card and the notice (propose-page)

### 5.1 Where a proposal appears

- `state.proposals` reaches every signed-in or unlocked page of the user (amendment 4). The **card** is in
  **Waiting for you** of every such page. The button's Waiting count adds pending proposals, and its label becomes
  "1 proposal is waiting" when only proposals wait, "2 requests are waiting" when the kinds are mixed (M2 kept
  "request" for M2's kinds).
- The **notice** (`Proposal from “<name>”: “<description, first 80>”` with **Review** and **Dismiss**) is raised
  once per proposal, only in pages whose open dataset is the proposal's, never opens the panel and never takes the
  focus (amendment 1). Both pieces of agent text go through `quoted`.
- **A page on another dataset** shows the card with the line "For <dataset>, which is not open in this tab." and
  three buttons (changed for 0.10.0; it was **Decline** only): **Open <dataset> and accept**, which is the user's own switch of the
  dataset and then the accept, one history step; **Accept on this dataset**, which opens the proposal over the open one; and **Decline**. The
  second and Decline end the proposal as `closed`, without a result: the agent is told the same for both. Both ways are the
  user's press: an unasked apply takes neither, and a proposal never switches the dataset by itself (invariant 11).
- Polling stays M2's, plus 2 seconds while this page previews a proposal (a withdrawal must be seen promptly).

### 5.2 What the card holds, top to bottom

1. The agent's name (`framed`), the time (`clock`), the mode as AnnZarro's words: "Replaces this view" or "Adds
   panels, closed".
2. The description and "Why: <reason>" in **one framed, attributed block**: a new helper `framedBlock(text,
   attribution)` in `agents/dom.js`, the multi-line sibling of `framed` (3h item 6 C4). It sets text with
   `textContent`, keeps line breaks, makes no link and no markup, scrolls above 12 lines (chosen), and uses the
   style no AnnZarro message uses. AnnZarro's own words never stand inside it.
3. Outside the frame, in AnnZarro's own style: **What will change**, which is the fragment `changesOnScreen`
   returns. That function gains one parameter, `origin` (default `'view'`), passed through to `changesFor`'s
   `after.origin`; the proposal card passes `'proposal'`. Nothing else of the card's content is built in
   `static/js/agents/`: the statuses, the rows, the second drawing with `fill`, "Kept for other datasets: kept"
   (filter-intent R3, built in M1) are the link card's code. For `mode: "add"` there is no comparison: the block is
   the set's panel list (`ui/set-panels.js`, as the set cards show it) under "Adds <n> panels to Current panels,
   closed. Nothing on screen changes."
4. The strip of panel icons with the marks New, Changed, Closed by this (from the same `diffViews` result; kind
   names from `panel-kinds.js`, 3c item 4).
5. The check's warnings and notes, each as AnnZarro's sentence with its `value` beside it as a label.
6. The picture, when `render` is not null: `GET proposals/<id>/image`, under the caption "Drawn by “<name>” before
   proposing. It shows the proposal, not your screen." No picture: nothing, no placeholder.
7. **Preview**, **Accept**, **Decline**. For `add`: **Add**, **Decline** (there is nothing to preview).
8. A proposal with more than 24 tiles says what a link says ("It has <n> panels, so they are listed closed; reopen
   the ones you want.") and opens so (`OPEN_LINK_MAX_PANELS`, the link's own rule).

The card is drawn from `state` first and completes when `GET proposals/<id>` has answered and the hash checks. Until
then Preview and Accept are disabled. **A page that cannot compute SHA-256** (no `crypto.subtle`: a page over plain
HTTP beyond `localhost`) disables both for good and says: "This page cannot check proposals over an unprotected
connection. Open AnnZarro over HTTPS." (decided: one path, no unchecked apply). A hash that differs: the card says
"This proposal did not arrive intact and cannot be opened.", offers Decline, and nothing is applied.

### 5.3 Tests (propose-page, card)

- **Node:** `framedBlock` with the strings of M2-CONTRACT 3h item 6's test, a 2,000-character text,
  markup, a link, bidi and tag characters: text only, the frame's class, the attribution outside the agent's text.
  The card module's imports hold `changesOnScreen` and `framedBlock`, and no import of `view-diff.js` or
  `opened-form.js` (mutant: a second comparison written in the card must fail this). `changesOnScreen` with
  `origin: 'proposal'` and a dormant condition gives the row "kept", with `'view'` "replaced by this view's filter".
- **Browser, mocked routes through `proposal_form`:** a pending proposal shows the card in an unlocked page and
  nothing at all in a locked one; the notice appears in the tab on that dataset only, takes no focus and opens no
  panel; a tab on another dataset has the line and Decline only; the What-will-change block of the card equals,
  node for node, the block the link card shows for the same document (the two are rendered and compared);
  description of markup is text inside the frame, warnings are outside it; a hash that differs disables the
  buttons with the sentence; `crypto.subtle` removed from the page disables them with the other sentence; an `add`
  card has no Preview; the count and label of the button for one proposal, and for a proposal with a drawing
  request.
- **Mutants:** the notice raised in every tab; the document parsed before the hash is checked; warnings rendered
  inside the frame; the `origin` argument dropped (the "kept" row reads "replaced").

## 6. P3: Preview, Keep, Accept, Discard, Decline, Undo (propose-page)

### 6.1 One open path

`main.js` gains `_openProposal(proposal, {preview})`, which is `_openLink`'s body with three differences and no
others (the lane makes the shared part one function; it does not copy it):

| | A link | A proposal |
|---|---|---|
| history label | `open link` | `agent proposal` |
| the subset | applied as saved, all or nothing; then `_keepViewFilter` | section 7: carried, and the intent is not written by the open |
| the notice | "Link opened …" | none at Preview (the bar says it); at Accept: "Proposal from “<name>” accepted. Undo returns to the view you had." |

Everything else is the link's: the store is located, `_history.begin` writes **one** entry, every open panel is
closed and every incoming id removed (view-diff 12.1), `_applyView` runs, questions are raised as usual, more than
24 tiles arrive closed. So a proposal opens exactly as the same document pasted as a link would, and the card's
comparison, which models that path, is right for it.

### 6.2 The four buttons

- **Preview.** Checks the hash, opens the document in place (`_openProposal`, `preview: true`), shows the bar
  "Previewing a proposal from “<name>”" with **Keep** and **Discard**, outlines the tiles the comparison called New
  or Changed (a class on the tile wrapper, from the `diffViews` result computed **before** the open), closes the
  panel, and sends `result` with `phase: "preview"` once the page has settled (`inspect()`, as `PUT view` gathers
  it). The bar is AnnZarro's text with the name through `quoted`. The user can use the page while it is previewed.
- **Keep.** Sends `accept` with the hash. On `200`, or `409` with `"status": "accepted"` (another tab was first:
  it is the same document): the outlines and the bar go, the intent is written (section 7), `result` with phase
  `accepted` is sent. On any other answer the preview is closed as Discard closes it and the page says why:
  "The agent withdrew this proposal, so the preview was closed." (likewise expired, declined in another tab,
  replaced). Decided: a view is kept only as an accepted proposal, so the agent, the log and the screen agree.
- **Discard.** Returns to the history entry before the preview, however many steps the user has made since (the
  bar remembers the position `_history.begin` returned), removes the bar and the outlines, sends `result` with
  phase `discarded`. The proposal stays pending and its card stays. Discard is not Decline. The panels the
  proposal added are removed once the view before is back, also from Current panels; a panel the user had, or made
  during the preview, stays. Back past the preview's entry (6.3) does the same. Undo of a kept or accepted proposal
  leaves them **closed in Current panels**, as after undoing Open link (`main`'s undo model). For the operator to
  confirm (VALIDATION).
- **Accept** (on the card, without Preview). Checks the hash, sends `accept` **first**, and only on `200` opens the
  document (`_openProposal`), then writes the intent and sends the result. On `409` nothing is opened and the card
  updates. Accept for `add` (**Add**): `accept`, then the set's panels arrive closed in Current panels through the
  function Load's "Add panels closed" and Drawn for you's "Add to view" use; no history entry is claimed for it
  beyond what that function already does, no subset, no focus, no intent.
- **Decline.** `decline`; the card goes. In a previewing page Decline is offered beside Discard only on the card,
  and declining a previewed proposal discards the preview first.

**One undo step.** A previewed and kept proposal, and a proposal accepted from the card, each leave exactly one
history entry of their own, the one `_history.begin` wrote. Undo, or Back, returns to the view before it: panels,
layout, focus, the cells shown (`history-apply.js`), and the filter intent (section 7.3).

### 6.3 What ends a preview without a button

- The proposal ends on the server (seen at the next poll): closed as Discard, with the sentence.
- The user goes Back past the preview's entry, or switches dataset: **a Discard** (integrator's ruling for the
  dataset switch): the bar and the outlines go; nothing is sent but `discarded`; the proposal stays pending.
- The page is reloaded: **a Discard** (rewritten on the eleventh pass; integrator's ruling; to build: propose-page
  lane, not in the integration branch at `cdc122ee`). The first text said
  that the address keeps the previewed view and "no intent was written". That premise was false for a proposal
  with a `subset`: a reload opens the address as a link, and opening a link makes its filter the user's intent,
  so an agent's conditions would have become the user's filter without Accept. The rule: the page marks the
  history entries of a preview (in `history.state`); a page that loads on a marked entry steps back to the entry
  before the preview **before** it reads the address, and that step writes no intent. The user sees the view
  from before the preview; the proposal is still pending and its card offers Preview and Accept. A kept preview
  is an ordinary entry and survives a reload. The docs say "a reload during a preview is a Discard". Tests: a
  reload during a preview of a proposal with a `subset` leaves the intent as it was, dormant parts included, and
  shows the view from before; the same after Back and Forward onto the preview; a kept preview survives a
  reload. Mutant: the mark not read at load.
- Lock, sign-out, the owner token's end (section 11): the preview is closed as Discard before the agent state is
  dropped, since the page can no longer accept.

One preview at a time in a page: Preview and Accept on other cards are disabled while the bar shows.

### 6.4 Tests (propose-page, apply)

- **Browser, mocked routes:** Preview opens the document and writes one history entry; the tiles called New and
  Changed carry the outline and Unchanged ones do not; Keep sends one `accept` with the fetched hash and removes
  bar and outlines; Undo then shows the view before, panel for panel (`sameOpened` over `captureView()` before and
  after). Discard after three changes of the user's own returns to the view before the preview and leaves the
  card. Accept from the card sends `accept` before any panel is touched (the mock holds the answer back: no change
  on screen until it comes) and a `409` leaves the screen untouched. A withdrawal during a preview closes it with
  the sentence. Back past the entry removes the bar. Reload during a preview: no bar, the card is there, Accept
  opens to an equal view. A second card's buttons are disabled during a preview. A proposal of 30 tiles arrives
  with its panels closed and the link's sentence. A proposal whose plot asks "Load all?" shows the question and
  the `result` says `question` for that panel.
- **The prediction test** (view-diff section 9, round trip 2, run for proposals): for the sixteen pairs, the
  incoming side delivered as a proposal; a panel the card called Unchanged is equal after Keep, one called Changed
  differs. This is the proof that the card is right for the proposal path, not only for links.
- **Node:** the outline list is exactly the ids with status New or Changed; the result body the page builds passes
  `proposal_form.result_body`.
- **Mutants:** Keep that writes a second history entry; Accept that opens before the answer; the outline list
  computed after the open (every tile reads Unchanged); Discard as one `history.back()` (the three-changes case
  fails); `_openProposal` calling `_keepViewFilter`.

## 7. P4: the filter of a proposal (propose-page; HANDOVER 9b)

`design-0100-filter-intent.md` section 3 "M3" and section 4 are the rule. Restated only where a lane needs the
seam:

1. **Silence changes nothing** (R2). A proposal without a `subset` key leaves the cells shown and the intent alone.
2. **Applied as a carried spec** (R4). `_openProposal` sends the document's `subset` through
   `DataManager.previewSubset(dataset, subset, {carry: true})` and opens with the pruned spec in its place. What
   the prune dropped is said with `lossSentences`, in the bar at Preview and in the notice at Accept. `subset:
   null` shows every cell here.
3. **Preview writes no intent.** `_keepViewFilter` is not called on this path.
4. **Keep and Accept merge** (R3). The intent becomes `intentAfterProposal(intent, pruned, dataset)`
   (`utils/subset-carry.js`, the function of filter-intent section 4, with its shared vectors `{intent, pruned,
   after}`); `null` leaves the intent as it was. `dataset` is `{has, levels}` built as `kept-filter.js` builds it
   for `findDormant`. An agent cannot Forget and cannot clear.
5. **`add` never applies a subset** and never touches the intent.
6. **The result** carries `{requested, applied, n, n_total}`.

### 7.3 History steps and the intent (decided; Q19; rewritten in the tenth pass)

**Correction.** The ninth pass said that a history step never writes the intent. It does (read at `b4228358`, and
the same on `main` `42508628`): a step of kind `reload` (other cells, or another dataset) runs `host.applyLink`
(`history-apply.js` 59), then `_applyDeepLink`, `_applyView`, `_applyViewNow`, which calls `_keepViewFilter(subset)`
when the landed view has a filter or a balance (`main.js` 1106; `main` 1100). So `main`'s rule is: **the intent's
filter follows the view a step lands on** (`intentAfterView`: `where` and `balance` are replaced, the parts this
dataset lacks are dropped, which is Q-FI-1; `size` stays); a step that lands on a view without a filter writes
nothing. That rule stays for every entry that is the user's own.

At a proposal's entry it does two things the design forbids. Landing on the entry writes the pruned spec as the
whole filter: `intentAfterView` where item 4 demands `intentAfterProposal` (HANDOVER 9b: "never shrink the intent
to what one dataset applies"), and during a preview it is a write at all (item 3). And a step from the entry down
to a view without a filter leaves the agent's conditions in the intent, to be applied to the next dataset: the
hole R4 closes, through the back door. So:

- **What is remembered.** At Preview, for the preview's entry: `{before, after}` with `after` equal to `before`.
  At Keep, `after` becomes `intentAfterProposal(before, pruned, dataset)`, or stays `before` when that is `null`.
  At Accept from the card the entry gets both at once. Page memory, the last 10 entries (chosen). `before` and
  `after` are the intent's `where` and `balance` only: this rule never compares and never writes `size`. (What
  Keep writes to the store is item 4, the merge into the intent as it is then; it equals `after` unless the user
  changed the filter while previewing.)
- **The snapshot.** When a history step begins, before anything is applied, the page reads the stored intent.
- **After the step has landed**, in this order:
  1. *Crossed downward* (from at or above a remembered entry to below it; several entries: the highest first).
     If the filter, the snapshot's for the first entry and the one just written for the next, equals that entry's
     `after`, the filter becomes its `before`, whatever `main`'s step wrote. The first entry where it does not
     equal ends the chain, and `main`'s write stands: the user has changed the filter since.
  2. *Landed on a remembered entry*, from either side: where `main`'s step wrote the landed view's filter, the
     page writes the entry's `after` in its place. Where `main` wrote nothing (the proposal showed every cell),
     nothing is written. No condition on the snapshot: this is `main`'s rule with the parts the merge kept, and at
     a preview's entry it writes `before`, so a preview still leaves no intent of its own.
  3. *Every other step*, among them a step upward from a remembered entry to one of the user's own: `main`'s
     behaviour, unchanged.
- **Discard** is a step of case 1 for the preview's entry: the intent is byte-identical to the one before the
  preview unless the user changed the filter while previewing, and then `main`'s rule decides.
- The rule is one pure function, `intentAfterStep({from, to, entries, snapshot, mainWrote})`, returning the filter
  to write or `null`. The lane hooks it where `main.js` applies a history entry (the host of `history-apply.js`);
  `view-history.js`'s contract and `_applyViewNow` are unchanged for every other caller. If that cannot be done,
  it stops and reports.

**Not taken** (each asked by the page lane): writing the snapshot back after any step that touches a proposal's
entry without crossing it (after Undo of the user's own later filter the screen would show the proposal's cells
and the next dataset would get the undone filter; `main`'s rule exists to prevent that); `after` only when the
snapshot equals `before` (the other branch is `main`'s write of the pruned spec, the mutant of 7.4); history steps
that pass `keepFilter: false` (changes `main` for every filter of every user; that is Q-FI-1's ground and the
laptop's).

### 7.4 Tests

- **Node:** `intentAfterProposal` over the shared vectors (JavaScript only: Python holds no intent); the
  `intentAfterStep` as a pure function: down over an entry with the filter equal to `after` gives `before`; down
  with another filter gives `null`; landing on an entry gives `after` when `mainWrote` and `null` when not; up from
  an entry to a later one gives `null`; two entries crossed in one step chain, and stop at the first that does not
  match; a different `size` in the snapshot changes no answer.
- **Browser, end to end** (filter-intent's case, unchanged): intent `[A in {x, y(gone)}, B(missing) > 1]`;
  proposal `where: [A in {x}, C == 1, D(missing) == 2]`. At Preview: the cells are those of `[A in {x}, C == 1]`,
  the bar names `D` as not applied, the stored intent is byte-identical to before. Discard: cells and intent as
  before. Keep: the intent is `[A in {x, y}, C == 1, B > 1]`, `D` is nowhere, the dialog shows `y` and `B` under
  "Not in this dataset". Undo: the cells before, and the intent byte-identical to the one before the proposal.
  Redo: the merged one. **History around the entry** (7.3; each step here is of kind `reload`): at Preview the
  user sets another filter in the dialog, then Undo back to the preview: the intent is byte-identical to the one
  before the preview; Discard from there: the same. After Keep the user sets another filter, then Undo to the
  proposal's entry: the intent is the merged one, with `y` and `B`; Redo to the user's own entry: that entry's
  filter, as `main` writes it. A proposal with `subset: null`: every cell, intent untouched. A proposal without the key:
  neither changes. An `add` with a subset: neither changes and the card shows the note.
- **Mutants:** the subset applied all or nothing (the `D` case shows the default); `intentAfterView` in place of
  `intentAfterProposal` (`B` and `y` are gone); case 2 of 7.3 removed, so that `main`'s write stands at the
  proposal's entry (`B` and `y` are gone after the Undo back to it, and a preview has written an intent); the
  pruned part entering the intent (`D` is found); Undo leaving
  the merged intent.

## 8. P5: levels above Ask (levels-owner)

### 8.1 The rule

Amendment 1's three levels, per agent, set by the user in the agent's row (a menu), capped by `agent.max_level`.

- A level above Ask is held by **one page**: the page whose menu set it. It ends when that page is gone
  ("ends when the tab closes", amendment 1 Q8), at a restart, at Lock, at Pause of that agent or of all, at Revoke,
  and when the cap falls below it. It is never written to `agents.json`: a grant's stored level is always Ask.
- `run/levels.json` (0600, through `atomic_store`) holds `{<grant id>: {"level", "page", "until"}}`. The page that
  holds a level sends `POST grants/<id>/level` with the same level every 30 seconds (chosen) and the lease is 150
  seconds (chosen: a hidden tab's timers run once a minute, so two renewals may be late before the level falls).
  On `pagehide` the page sends `{"level": "ask"}` with `keepalive`; the lease is what holds when that is lost.
- **A renewal is not a choice (decided, eleventh pass; found by the levels lane, integrator's ruling; to build:
  levels lane, not in the integration branch at `cdc122ee`).** The route
  serves two callers: the user's press in the menu, and the page's timer. They must not be one request, or a
  timer that fires after the level ended would set it again: after **Stop** in another tab, after Pause and
  Resume, after a restart with sign-in on, after another page took the level. So the timer sends `"renew":
  true`, and such a request **only extends a lease that is live, of this `page`, at this level**; it never makes
  one. Where no such lease exists it changes nothing and answers `200` with the grant at `ask`, which is how the
  page learns that its level ended (it shows Ask and stops its timer). A request without `renew` is the user's
  choice and is the only one that makes a lease, asks the question below and writes the records. One function
  holds the difference (`levels.set`). Tests: Stop in tab B, then tab A's renewal: the level stays Ask and A's
  row shows Ask within one renewal; the same after Pause and Resume, after a restart, and after B took the
  level; a renewal for a page that never held the level makes none. Mutant: `renew` ignored by the server.
- Setting a level asks once, in AnnZarro's words: "Let “<name>” change this view without asking? It applies only in
  this tab, only while the tab is visible, and you can undo each change. It ends when you close the tab." (for
  `add`: "… add panels to Current panels without asking? …"). One audit and one activity record at every change,
  the fall back to Ask included (`agent.level`, with the page's name).
- Another page of the user shows the level in the row as text ("changes the view without asking, in another tab")
  with **Stop**, which sets Ask.

### 8.2 What applies unasked

- Level `add`: an `add` proposal arrives closed in Current panels. Level `change`: that, and a `replace` proposal
  opens at once as one undo step.
- Only in the holding page, only while `document.visibilityState` is `visible`, only when the proposal's dataset is
  the open one, not while a preview bar, a dialog or a card that asks the user something is showing, and only when
  the page is idle: `whenIdle` of `draw-gate.js` (2 seconds without input, no load in flight). One at a time.
  Otherwise the proposal waits as a card, as at Ask.
- The page sends `accept` with `auto: true` and applies only on `200` (`acceptProposal(proposal, {auto: true})`,
  the same function the Accept button calls: the seam of section 13).
- It says so at once: the button's Acting state for 3 seconds ("Agents: “<name>” changed this view"), and a notice
  "“<name>” changed this view: “<description, first 80>”" (or "added <n> panels, closed") with **Undo** and
  **Review** (opens the card of the accepted proposal, read-only, with its description and reason). Undo is the
  history step back, with section 7.3's rule; for an `add` it removes exactly the panels that arrived, by id.
- Undo in the notice takes back that change and nothing else: it is offered only while the change is the last step of
  the history. After any other step the notice says "The view was changed since. Undo at the top goes back step by step."
- One notice for each agent, in the place of the proposals' notices: the newest change, and below it what the earlier
  ones that are neither undone nor pressed away did to filters and searches; what is left out is counted. A change that
  is undone, by whatever way, leaves the notice. A dialog that opens is no answer: the notice returns when it is gone.
- **Three Undos within an hour** of changes one agent applied unasked set that agent's level to Ask, with the
  notice "“<name>” asks again: you undid its last 3 changes." (decided: the levels' counterpart of amendment 3's
  three Cancels; the count is the page's and only ever lowers a level).

### 8.3 The server decides (invariant 8, invariant 12)

`levels.may_apply(config, grant, proposal, page)` runs inside the locked step of `accept` when `auto` is true and
answers `(True, None)` only when all hold, read at that moment: the lease is live and names `page`; the level
covers the proposal's mode; `agent.max_level` covers the level; the grant is allowed and neither it nor the user is
paused; and the proposal is not on the list of 8.4. Otherwise `403 {"error": "level", "why": <fixed word>}`, the
proposal stays pending and the page shows the card. Without `auto` the function is not asked: a user's own Accept
needs no level.

### 8.4 Never without the user, at any level

Amendment 1's list, and how each line is held:

| Never unasked | Held by |
|---|---|
| switching dataset | a proposal has no way to (invariant 11) |
| answering "Load all?" or any question of the page | the open path raises it; nothing answers it |
| consent to external services | `owner: "user"` keys are dropped at cleaning (3h item 5) |
| saving, deleting, renaming | no tool; the page calls none of these from the agent modules (a Node test reads their imports) |
| allowing, widening, revoking an agent; Settings and admin | page routes with a user's press; no agent module calls them unprompted |
| more than 24 panels | `may_apply` refuses a `replace` whose layout names more than 24 tiles, and an `add` that brings more than 24 panels (`why: "too_many_panels"`) |
| changing or taking away a filter or search of a table, or what follows it, that this agent was not handed as it is now | the page sends the filters it has in `accept` (`filters`); the server compares (17.5) and refuses (`why: "filter_unseen"`) |
| **changing the cells shown** (filter-intent section 3) | `may_apply` refuses a `replace` whose view has a `subset` key, whatever its value (`why: "subset"`) |

One line more, behind the table (decided, eleventh pass; to build: levels lane): `may_apply` refuses, with `why: "not_counted"`, any
document whose panels were not counted from `view.layout` (4.1 step 4). No stored proposal is in such a form any
more; the rule is the second guard, so that nothing a count did not see is ever applied unasked.

The last line of the table is stricter than filter-intent's "whose `subset` differs from the applied one" (decided): the server
does not know the applied subset, and a rule only the page checks is not invariant 12. An agent that leaves
`subset` out, as every tool text tells it to, is not affected.

### 8.5 Tests (levels-owner)

- **Server:** a level above the cap is `above_cap`; the cap lowered after the level was set makes the next `auto`
  accept `403` (invariant 8; mutant: the cap read when the level is set); a lease 151 seconds old gives Ask in
  `state` and refuses `auto`; `auto` from another page id is refused; `add` level refuses a `replace`; a paused
  grant, Pause all, a `subset` key (also `null`), 25 tiles: each refused with its word and the proposal still
  pending; Lock, restart and Revoke leave no level; `agents.json` never holds a level other than `ask` (search the
  file after every step); two workers agree on the lease; the records exist for set, renew-less fall and Stop.
  `whoami` shows the level in force. With login on and no setting the cap is `ask`; with login off `change`.
- **Browser:** the menu shows only levels under the cap; setting one asks first; a `replace` proposal then opens
  without a card, with the notice and the Acting state, as one history entry, and Undo restores the view; a hidden
  page (visibility overridden) leaves it as a card; a page mid-input waits until idle; a proposal with a `subset`
  shows a card at level `change`; a second tab shows the text and Stop and applies nothing; closing the holding tab
  ends the level within the lease (injected clock on the server) and at once when `pagehide` arrives; three Undos
  set Ask with the notice.
- **Mutants:** `may_apply` skipped when the page says `auto`; the level kept in `agents.json`; the visibility
  condition dropped; the page applying before the `200`.

### 8.6 The order of the user's decisions

A request may be late, lost or overtaken, and the user may have two tabs. The page cannot restore the order, so the server keeps it:

1. **Every decision moves a version.** `agents.json` holds a count on each grant (`decided`) and one for each user (`decided.<user>`, moved
   by Pause all, Resume all, Revoke all and Lock). `GET state` and every reply that returns a grant give both as one opaque string,
   `version`, on the grant, and the user's alone at the top. A grant stored without a count reads as 0. What the agent does, a level that
   lapses and a renewal move nothing.
2. **What raises carries the version the user saw.** If it is not the one now, or there is none, the answer is `409 {"error":
   "state_moved"}`, nothing is raised, and the body holds the state as it is now (`grant`, or `paused`, `version` and `grants`; a drawing's
   `consent` answers the error alone, and the page asks for the state). The refused choice moves the version too (save Resume all, which has
   no narrower form): it is the user's last word, so an older and wider one still on its way is refused as well.
3. **What lowers, or changes nothing, always applies**, whatever the version, and moves the version: after Ask at Ask, a raise still on its
   way is refused.
4. **The page never repeats a choice.** It shows the new state and says: "Something changed before this choice arrived, so nothing more was
   allowed. This is how it stands now: choose again if you still want it."

Raise or lower is judged by the server against what is in force at that moment:

| Raises | Lowers, or changes nothing |
|---|---|
| Allow | Deny (of an allowed agent: Revoke), Revoke, Revoke all |
| Resume and Resume all, where paused | Pause, Pause all, the third Cancel of a drawing in a row |
| a level above the one in force; any level another page holds | Ask, a lower level or the same one, of the same page |
| Images above what applies (the cap counted); "Always" on a drawing | Images lower or the same |
| Values on; the view tick on; Add this dataset | Values off; the view tick off; a dataset the agent has |
| an unlock key | Lock |

- A choice with a lowering and a raising part (Images and Values in one body; a lower level than another page holds): on an old version, or
  where the raise is not offered, the lowering part applies, the raising part does not, and the answer says why (`state_moved`,
  `images_not_offered`, `values_not_offered`).
- An Allow on an older state that leaves out the view takes back the view an earlier Allow gave, and answers `state_moved`.
- Images below the stored choice lower, also where the administrator's cap holds back more for now.
- Draw without "Always" needs no version: Decline, Pause, Revoke and Images off end the request itself, also while it is being drawn.
  A Decline takes what was uploaded back, so the agent reads nothing more of it; a Cancel leaves it. "Always" is a choice about the agent: a later Decline leaves it, Images takes it back.
- **Lock** ends the owner tokens, the unlock keys made before it and the levels, and moves the user's version. An unlock still on its way
  finds its key gone (`invalid_key`), and the dialog says that a key does not work after a Lock.
- **One step.** The version is compared, the count moved and the change made under the grant store's lock. A level is judged and written
  under that lock and, inside it, the lock of `run/levels.json`. The order of locks is `proposals.json` or `renders.json`, `agents.json`,
  `run/levels.json`; separately `run/handshake.json`, `run/owner-tokens.json` (`store.py`).

Tests: `test_agent_decision_order.py` and `test_agents_decision_order.py` press in random orders on two pages, with requests and replies
late, overtaken or lost, and hold that nothing is in force above the last answer. Mutants: a raise that ignores the version; an Ask at Ask
that does not move it; a Lock that leaves the keys.

## 9. P6: a grant gains a dataset (levels-owner)

M2 left it to M3 (3b: "Allow offers only the open dataset … a decision for M3 with the level menu"). Decided:

- The row of an allowed agent shows, when the open dataset is not among the grant's: **Add this dataset**. It asks
  once: "Let “<name>” work with <dataset> too? It will see the structure of this dataset. Images ask each time."
  and sends `POST grants/<id>/scope {"dataset": <the address's dataset_path>, "add": true}`. The server resolves it
  with `datasets.resolve` under the user's own access, adds it with Images `ask` and Values off, and writes one
  audit and one activity record.
- A grant never gains a dataset any other way: not at another agent's Allow, not by a tool, not by a proposal.
  Since 0.10.0 the user can also choose several, take one away, or let the agent read every dataset they can open (17.1).
- Tests: the route adds only a dataset the user can open (a restricted user's ungranted dataset is `404`); without
  `add` an unknown dataset is still refused as today; the agent's `describe_dataset` works for it afterwards and
  not before; the row offers the button only for a dataset outside the grant; the question is asked first
  (mutant: a `scope` call that adds a dataset without `add: true`).

## 10. P7: the desktop app (desktop)

Amendment 1 names four differences of the app; amendment 4 replaced the third. Amendment 3 adds the hidden window.

### 10.0 Which server is the app's (decided, tenth pass; Q20)

**Found by the desktop lane, confirmed.** Every "the app's server" in this section, `reach.desktop`, and four
things `main` already ships are keyed on `ANNZARRO_ELECTRON_MODE=1`: the desktop words on the server side
(`host_words.is_desktop`), the default `all` of `dataset.panel_sets.write` with its silent start
(`dataset_sets_policy.py`), the write-flag routes (`routes/dataset_panel_sets.py` 148), `holders`
(`core/h5ad_write_flag.py` 138) and `electron_mode` in the page's configuration (`routes/core.py` 157). The
Electron shell never sets it: `serverEnv` (`state-logic.js` 43) and `smoke_server.py` set `ANNZARRO_ELECTRON_APP`
only, which two other readers use (no browser, the update check). Read at `b4228358` and at `main` `42508628`, the
same. `host_words.py` says "the Electron shell, which sets `ANNZARRO_ELECTRON_MODE=1`": the intent is written
down, the line that does it is missing, and every test of those four sets the variable itself. In the released
app the page takes its desktop words from the preload (`<html data-desktop>`) while its server answers as a web
server does.

- **One notion of "the app's server".** `host_words.is_desktop()` is its one reader. `reach.desktop()` returns
  it; `desktop.py`, the lane route, the endpoint file and the default of 10.1 ask it. No M3 code reads either
  variable itself (a source test: the two names occur in `host_words.py`, `config_manager.py`'s list of switches
  and the two older `ELECTRON_APP` readers, nowhere under `server/agent/`).
- **The shell sets it.** `serverEnv` gains `ANNZARRO_ELECTRON_MODE: '1'` and keeps `ANNZARRO_ELECTRON_APP`;
  `smoke_server.py` does the same; `desktop-state.test.mjs` asserts both. This is the lane's **first commit, alone**
  (those lines and nothing else), so that `main` can take it as a 0.9.x fix or the integrator can revert it.
- **What that commit turns on in the app besides agents**, all of it `main`'s design and none of it run in a real
  app so far: saving panel sets into a dataset is on by default; the write-flag routes exist; `holders` runs `lsof`
  (1 s) or reads `/proc`; server sentences use the desktop words; the page gets `electron_mode: true`. Whether
  the released app should gain these is `main`'s and the laptop's decision: Q20, with the check LQ8 (section 15).
  **Meanwhile:** the commit is in, on the integration branch only; 0.10.0 is not released before Q20 is answered.
- **Not taken:** a second variable for agents (b), or reading `ANNZARRO_ELECTRON_APP` in agent code (c). Either
  leaves an app whose agent texts say "AnnZarro on this computer" from a server that says "server" in every other
  sentence and refuses the save its page offers, and gives the next reader two predicates to choose between. (c)
  is the fallback of Q20, at one function.

### 10.1 On or off

The app's server reads `agent.connections` as every server does; for the desktop app the key's default is **on**
(amendment 1 and 4, deployment tables: "available"), and an explicit `false` in the app's configuration is off and
absent: no route, no menu item, no hidden window, no endpoint file. Before the user's first use the running app
then has: the agent routes, the run file, `hello`. None opens anything without the owner header, a pairing code or
the run secret. This is Q18.

**How the default is on (decided, tenth pass; found by the desktop lane, confirmed).** Not by `--agents`: a flag
is applied last (`_apply_cli_args`, `config_manager.py` 445) and beats every file, so the `false` above would be
ignored; and `base.yaml` 536 sets `connections: false` itself, so "unset" cannot be told from "off" afterwards.
Instead `ConfigManager.load_config` gains one layer, **`defaults:desktop`**, merged directly after the two
built-in files and before the system file, only when `host_words.is_desktop()`: `{agent: {connections: true}}`
and nothing else in M3. The system, user and project files, `--config`, `ANNZARRO_AGENT_CONNECTIONS` and the flags
all come later and win; "the app's configuration" is those. `annzarro config show` names the layer as the source of
the value. `serverArgs` is unchanged (no `--agents`); the flag stays what M2 made it for every other server. Other
desktop defaults (`dataset.panel_sets.write` has its own, in the policy registry) do not move here in M3.

### 10.2 The app's windows are the owner

- **The rule** (amendment 4: "the app adds the owner header itself; other programs cannot"). After the server
  answers, the Electron main process reads the run file of its own state directory and runs amendment 4's
  handshake exactly as `annzarro agent unlock` does (`local/hello`, the server's proof verified, `local/unlock`),
  then `POST owner`, and keeps the owner token in the main process's memory. No server route is added and the
  token is never given to a page: nothing is written to page storage in the app.
- The main process adds `X-AnnZarro-Owner` in `session.webRequest.onBeforeSendHeaders`, **only** when all hold:
  the request's address has the server's own origin (`http://127.0.0.1:<port>`, the literal of the run file); the
  path is under `<root>/api/v1/agent/` or is `<root>/agent/stage` or `<root>/agent/lane`; and the frame that makes
  the request has that same origin, or it is the app's own navigation of the hidden window. A header of that name
  set by anything else is removed first. `loading.html`, `error.html` and any document of another origin get none.
- The token ends like any owner token (section 11). The app does not wait for that: it runs the handshake again
  when a quarter of the token's time is left and when an agent route answers `locked`. After a server restart
  (`app:restartServer`) it runs it for the new run file.
- The page in the app (`reach.desktop` true): no lock icon, no unlock dialog, no Lock, no owner warning (M2), and
  it sends no owner header of its own.
- The handshake's arithmetic lives in one pure module `annzarro/desktop/electron/agents-logic.js` (as
  `state-logic.js` is), held to the Python client by shared vectors: the encodings of M2 section 4a computed by
  both for the same inputs.

### 10.3 The hidden window

- **The rule.** In the app the drawing lane runs in a window nobody sees, in a process of its own; the main window
  shows the status, the consent card and Cancel, as a second tab of a user does in M2.
- **What it loads** (decided): `GET <root>/agent/lane`, the **lane-host document**: a fixed page with no interface
  that loads M2's lane (polling, `draw-pick.js`, `draw-lane.js`, `stage-host.js`, `frame.js`) and nothing else. It
  frames the stage document as a browser page does. So every line of the drawing lane, the stage's rules and
  their tests hold unchanged, and amendment 3's "a hidden window of the app loads the stage address" is true one
  frame down. The stage cannot be the window's top document: it refuses to run without a parent that holds a
  claim, and the code that drives it lives in the parent; putting that parent in the main window would need script
  access across windows, which keeps both in one process and gives the stutter back.
- The route exists only when agents are on and the server is the app's (10.0), under
  `page_guard`, with `frame-ancestors 'none'` and the stage's `connect-src 'self'`. On every other server it is
  `404`: servers gain no surface.
- **Who draws.** With `reach.desktop` true the main window's page never claims (`draw-pick.js`: one condition). The
  lane host claims at once: it has no idle gate ("Waiting until you pause" and **Draw now** do not occur in the
  app) and asks its own memory guard only. Limits, consent, Cancel, Pause and the three Cancels are the server's
  and unchanged. The status reads "AnnZarro draws in the background" in place of the tab wording.
- **When it exists.** The main window's page tells the app, through one preload call
  (`api.agentLane(wanted)` in `preload.js`, a boolean), whether the user has an allowed agent that is not paused. The
  app creates the window (`show: false`, the main window's session, `backgroundThrottling: false`, no preload) on
  `true`, destroys it on `false`, when the last main window closes ("never unseen": no status could be shown), and
  when its server stops; it makes it again, at most once in 10 seconds (chosen), when its renderer is gone.
- **To verify, on a real display (LAPTOP-QUEUE):** that a window with `show: false` and `backgroundThrottling:
  false` draws WebGL plots and settles (the settle logic has a guard for frames never painted; the offscreen mode
  is the alternative if it does not); that the window is a renderer process of its own (the test reads the two
  process ids); that drawing a large plot leaves the main window's input latency where it was.

### 10.4 The endpoint file, `--app`, the menu, the words

- **The endpoint file** (amendment 1: "its address changes with each start, so it writes
  `~/.annzarro/agent-endpoint.json`"). Written by the app's server when agents are on:
  `{"instance", "state_dir", "pid", "started"}`, created exclusively, mode 0600, in `~/.annzarro/` (made 0700 when
  absent; when it exists and is open to group or others, nothing is written, the reason is logged, and
  permissions are never repaired). Removed at a clean stop when it still names this instance. **It holds no
  address and no secret** (decided): it points at the state directory, and the run file there is the only source
  of an address (amendment 4 Correction 1).
- **`annzarro agent connect --app [--instance ID] [--name N]`** and **`annzarro mcp --connect --app`**: read the
  endpoint file (owner and mode checked as a run file's), then do exactly what `--local` does against that state
  directory: the run file's checks, the address dialled as written, the two-way proof, a pending grant, Allow in
  the app. No code. Amendment 1's `--app --code CODE` predates amendment 4: a same-user program needs no code, and
  while Q8 is (b) a code on plain loopback is refused. A dead `pid`, a missing run file or an instance that differs
  from `--instance`: "The AnnZarro app is not running, or it was started by another user." and nothing is sent.
- **The Connect text in the app** is amendment 4's `--local` row with the app's words: "Run `<cli> agent connect
  --app --instance {instance} --name <you>` on this computer. It needs no code: it proves that you run under my
  account. I will then allow you in AnnZarro." `<cli>` is the path of the program the app ships, when the preload
  gives one (a field the lane adds to `getAppInfo`'s answer), quoted by `connect-prompt.js`'s shell rule, else
  `annzarro`. The other cases of the table are not offered in the app (its server listens on loopback and has no
  sign-in).
- **File ▸ Agents…** opens the Agents panel in the main window (a menu item that sends one event to the page, as
  the menu's Open Dataset does). Present only when agents are on.
- **Words.** No agent text in the app says "server": the texts take their words from `host_words.py` and its page
  counterpart ("AnnZarro on this computer").

### 10.5 Tests (desktop)

- **Node (`annzarro/desktop/electron/test`):** `agents-logic.js` against the shared vectors; a server proof that
  does not verify sends nothing further; the header rule as a pure function over `{url, frameOrigin, isAppNav}`:
  the server's origin and an agent path with the page's frame gets it, a `file:` frame does not, another origin's
  frame does not, another port on `127.0.0.1` does not, a data route does not, a header the page set is removed;
  the lane-window policy as a pure function of `{wanted, mainWindows, serverUp, lastCrash}`; renewal at a quarter
  of the lifetime and on `locked`.
- **Configuration (10.0, 10.1):** with `ANNZARRO_ELECTRON_MODE=1` and no file, `agent.connections` is true and its
  source is `defaults:desktop`; a user file with `connections: false` gives false, and so does
  `ANNZARRO_AGENT_CONNECTIONS=false`; without the variable the value is false and the layer is not among the
  sources; `ANNZARRO_ELECTRON_APP=true` alone changes nothing; `serverArgs` holds no `--agents` and `serverEnv`
  holds both variables (Node); the off-means-absent test runs once as the app with the user file saying `false`.
- **Server:** `agent/lane` is `404` on a server that is not the app's (10.0), `404` with agents off, `locked` without the
  header, and carries the two policy headers; the endpoint file is 0600, names the state directory, holds no key
  named `url`, `secret`, `token` or `key`, is not written into a `~/.annzarro` of mode 0755, is absent with agents
  off and on a server that is not the app's, and is gone after a clean stop; the route-reach test lists the rule.
- **Bridge:** `--app` with a good endpoint file connects through the run file (the stub sees the handshake, then
  `local/connect`); an endpoint file naming a state directory whose run file names a non-loopback address sends
  nothing (3h item 3 (c) holds through `--app`); a file owned by another user, of mode 0644, with a dead `pid`,
  with another instance: the sentence, nothing sent. `connect.would_send` covers the app's command (3h item 8's
  prompt-and-bridge test gains the case).
- **Page:** with `reach.desktop` true: the main page never sends `claim` (mutant: the condition removed); no lock
  icon, no Lock, no header set by the page; the Connect text holds `--app`, the instance once, no address, no code,
  and passes the shell-safety test with a program path that has a space; no agent string contains "server" (a
  Node test over the agent modules' texts with the desktop words).
- **Browser:** the lane-host document, loaded as a top document with the owner header (the test adds it), claims a
  queued request, draws it and uploads; the M2 drawing tests that concern the stage run once more with the lane
  host as the parent.
- **The app itself** (a smoke mode beside `ANNZARRO_DESKTOP_SMOKE`, run where Electron runs; else LAPTOP-QUEUE,
  with the three "to verify" lines of 10.3): the main window has the Agents button with no unlock step; a `curl`
  to `state` from outside the app is `locked`; `--app` pairs; a drawing request is drawn while the main window is
  minimised; **File ▸ Agents…** opens the panel.

## 11. P8: an owner token ends (levels-owner; an M2 gap)

**The finding.** An owner token (`azown_`, 256 bits) ends at a restart and at Lock, and never otherwise: a token
whose `created` is 400 days old is accepted. Servers on shared machines run for weeks.

**Decided: both lifetimes, because they stop different tokens.**

| | Value | What it ends |
|---|---|---|
| Absolute | **7 days** from the unlock (chosen) | a token in use: one that was copied (a relay in front of the page, a shared origin, 3h items 3 and L18) keeps polling and is never idle, so only an end that use cannot move bounds it |
| Idle | **24 hours** without an accepted request (chosen) | a token nobody holds any more: a closed browser, a discarded profile, a tunnel that was taken down |

An agent's token lives 30 days and 7 unused (amendment 1). An owner token allows agents, reads the activity and the
drawings, so it is the stronger secret and gets the shorter life. **Both values are settings with these defaults
(operator, Q17, 2026-12-13; first written as fixed):** `agent.owner_max_age_h` (168; 1 to 2160) and
`agent.owner_idle_h` (24; 1 to 720, and not above the absolute one). "7 days" and "24 hours" below mean the two
settings. A value out of its bounds **stops the start** with a sentence naming the key and the bounds (decided,
as the levels lane built it): these two bound a secret's life, and a server that started with a default the
administrator did not choose would run with a longer life than they meant. Every other `agent.*` key keeps the
existing rule, a warning and the default; and an `agent.*` key the server does not know is a warning at start
that names it (the laptop's evaluation of M2), never silence.

**What a lifetime does not do**, stated so that nobody leans on it: within a minute of holding an owner token a
thief can allow an agent of their own, whose token lives 30 days. The remedies for that stay Lock (which ends every
owner token), the agents list and the page's name on every activity line (3h item 3 (e)). The lifetimes shorten
the time a stray token is worth anything; they do not undo what was done with it.

**The rule.**

- A token row is `{"hash", "created", "used"}`. `token_valid` answers true only while `now - created` is under 7
  days and `now - used` under 24 hours; it is the one place every page route asks (`page_guard`), so the check is
  made where the token is used (invariant 8).
- Any request the guard accepts counts as use, the page's poll included (one rule; an open page stays unlocked for
  its 7 days). `used` is written at most once in 5 minutes for a token (chosen), so a poll is not a write (3h item
  7).
- Nothing renews a token. A page past its time is `locked` and unlocks again with a new key from `annzarro agent
  unlock`, as amendment 4 describes; the app does it by itself (10.2).
- A token found past either end is removed from the file in that step (one write for each token's end), so a
  clock set back cannot revive it. Other expired rows are pruned whenever the file is written, before the cap of
  20 is applied.
- `POST owner` answers `expires` (the absolute end) and `idle_s`; `state.owner` carries the same. The panel's foot
  shows beside **Lock**: "This page stays unlocked until <date and time>." A page that gets `locked` after the
  time it knew says in the locked dialog: "This page was unlocked <n> days ago, so it is locked again." (the
  number from `agent.owner_max_age_h`: "7 days" at the default, hours below two days) and otherwise today's text.
- What a token's end takes with it is what Lock on that page takes (3b), without Lock's reach to other tokens: a
  drawing the page had claimed is released by its missing heartbeat, a level it held falls with its lease, a
  preview is closed (6.3).
- **The desktop app is the exception to the last point, and it is intended (decided, eleventh pass).** The app's
  window obtains a new token by the handshake within 30 seconds of the old one's end (10.2), and the same page
  goes on renewing its level with the new token, so the level is kept. A level belongs to a page (8.1), not to a
  token; in a browser it falls because a locked page cannot renew, in the app the window never stopped being the
  owner. The token's end still does its work: the old token is dead for anyone who copied it.
- Docs: one sentence each on the agents page and the personal-server page; the two settings have their rows in
  the configuration reference and the hosting checklist.

**Tests.** Server, with an injected clock, two "workers": a token 7 days and 1 second old is `locked` on every page
route (the URL-map walk) though it polled a minute ago (fails before); a token 6 days
old and used 25 hours ago is `locked`; used 23 hours ago it works; 1,000 polls in 5 minutes write the token file at
most twice (count the writes); a token seen past its end is gone from the file, and setting the clock back
does not bring it back; `POST owner` answers the two fields; with 20 live tokens and
5 expired a 21st unlock drops an expired row, not a live one; the app's renewal obtains a new token by the
handshake and the old one still ends at its time. Page: the foot's sentence; the dialog's sentence at a known
expiry; a preview open at the expiry is discarded. Mutants: `used` moved by a refused request; the absolute end
computed from `used`; the write on every poll.

## 12. End-to-end runs (the "done when")

Browser tests on the **real routes** (`test_agents_real_routes.py`'s server and its MCP client), login on and login
off with an unlocked page, each 10 of 10:

1. **Propose, preview, keep, undo.** The agent pairs and is allowed, calls `get_view`, `check_panel_set`, then
   `propose_view` (`replace`, two plots changed, one new, one closed). The page shows the notice and the card with
   the three statuses. Preview: the bar, the outlines on the two changed and the one new tile. The agent's
   `wait_for_decision` returns with `reviewing: true` and the preview result. Keep: the agent's next wait returns
   `accepted`, `applied: "by_user"`. Undo in the page: the view equals the one before, panel for panel. The audit
   log holds proposal, accept and no document.
2. **Accept from the card, then undo**; **Preview, then Discard** (the agent sees `pending` again, not reviewing);
   **Decline** (the agent sees `declined`).
3. **Two tabs:** both show the card; Accept in one; the other's card goes within one poll and its Accept, sent
   late, is `409`.
4. **The filter:** section 7.4's case through the real server.
5. **A drawing on the card:** the agent draws with `render`, proposes with `render: <id>`; the card shows the
   picture; with another document the tool refuses.
6. **A level:** the user sets `change`; a proposal opens unasked with the notice; Undo restores; the audit log says
   `unasked`; a proposal with a `subset` asks.
7. **The agent cannot decide:** with its token the agent sends `accept`, `decline`, `level`, `result` to the page
   routes: each `bearer_not_accepted`; over `/mcp` no tool of those names exists.

## 13. Lanes, seams, order

Four implementers (HANDOVER section 10), then the security pass. Branches from `dominik/v0100-agents`.

| Lane | Branch | Holds | Starts |
|---|---|---|---|
| propose-core | `nexus/v0100-m3-core` | sections 2 (its modules), 3, 3a, 4 | first; its **first commit is `proposal_form.py` and the mock's rows**, reported at once |
| propose-page | `nexus/v0100-m3-page` | sections 5, 6, 7 | with propose-core, against the mock built on `proposal_form.py`; then the real routes; section 12 runs 1 to 5 and 7 |
| levels-owner | `nexus/v0100-m3-levels` | sections 8, 9, 11 | with propose-core for the server parts (`levels.py`, the lifetime, the scope route); its page part for 8.2 after propose-page's `acceptProposal` lands; run 6 |
| desktop | `nexus/v0100-m3-desktop` | section 10 | at once; it depends on no other M3 lane |
| security | integrator and a red-team agent | section 14 | after the four |

**Seams, each a name both sides build to:**

| Between | The seam | Until the other side lands |
|---|---|---|
| propose-core → propose-page | `proposal_form.py`: the validators of 3a, imported by `agents_mock.py`; the route table of section 3 | the page builds on the mock; no hand-written `200` |
| propose-core → levels-owner | `levels.may_apply(config, grant, proposal, page) -> (bool, why)` and `levels.of(config, grant) -> {"level", "level_page", "max_level"}`, called by `proposals` at `accept` and by `grants.public` | propose-core ships `levels.py` as a stub that answers `(False, "level_ask")` and Ask: `auto` is refused, so core is complete and safe alone. levels-owner replaces the file and owns it from then |
| propose-page → levels-owner | `static/js/agents/proposal-apply.js` exports `acceptProposal(proposal, {auto})`, the function behind the Accept button; the hook `agentHook('proposalArrived')` | levels-owner adds `proposal-auto.js` and the row menu; it does not edit `proposal-apply.js` |
| propose-page ↔ view-diff | `changesOnScreen(…, origin)`: one added parameter, owned by propose-page | none: the card code is merged |
| levels-owner ↔ desktop | `owner.py`: levels-owner owns the lifetimes and `POST owner`'s answer; desktop only calls the routes. `owner.js` and `unlock-dialog.js`: levels-owner owns the sentences; desktop owns the `reach.desktop` branch that hides them | desktop renews on `locked` alone until `expires` exists |
| desktop ↔ drawing code (M2, merged) | one condition in `draw-pick.js`; the lane-host document loads the lane's modules unchanged | none |
| every lane → `state.py` | `PROVIDERS` and `STAMPS`, as the drawing lane used them; no lane edits `build` except levels-owner for `state.owner` | |

File ownership follows the table of section 2 and the module names above; `panel-agents.js` (the row) is
levels-owner's, `panel-waiting.js` propose-page's, `main.js`'s `_openProposal` propose-page's. A frontend file at
its length ceiling is split, never raised.

**Order of merges:** propose-core, then propose-page, then levels-owner; desktop at any time. Each after a fresh
review against this file (HANDOVER 9a).

**Size.** Amendment 3 estimated 10 agent-days for "propose". This contract comes to about 13: propose-core 3,
propose-page 3.5, levels-owner 3, desktop 2.5, security 1. The growth is the filter rule of 9b, the review mark,
the owner-token lifetime and the dataset of a grant. It is under the 1.5 times of HANDOVER section 5.

## 14. Security additions and the re-test (P9)

| Threat | Mitigation in M3 | Residual risk |
|---|---|---|
| Proposal text deceives the user | plain text, capped, in the one framed block; AnnZarro's findings, the comparison and the buttons outside it; the comparison is computed by the page from the document, never described by the agent | a plausible description; the comparison and the preview are the stop |
| The document changes between the card and the accept | the hash: fetched text is hashed by the page, the accept names it, the server compares under the lock | none known |
| Forged or replayed decision | page routes only, `page_guard`, compare-and-swap, single use | none known beyond a stolen session or owner token |
| An agent accepts its own proposal | two worlds (run 7); no tool; `auto` is honoured only for a live lease of a page | an agent running as the user (amendment 4's residual risk, unchanged) |
| A level left on | one page, visible only, ends with the tab, 150 s lease, never stored, three Undos, shown in every tab with Stop, the cap | a user who watches nothing while a level is on in a visible tab; each change is one Undo |
| An agent's filter travels to other datasets | carried, pruned, merged, undone with the proposal; unasked never with a `subset` | none known |
| A flood of proposals | the `propose` budget (6 a minute, M2-CONTRACT 3i); one pending per grant and dataset; 50 per user; Pause; no notice outside the dataset's tabs | a nuisance of cards until Pause |
| Supersede as a way to move the target under the user's cursor | no proposal is superseded (17.5); Accept names a hash | an unreviewed card can be replaced by a newer one; the newer card is a new id and is read again |
| A result tells the agent about the user's page | normal form; `state` only unless Images is on or the view is shared; nothing of other panels | the agent learns whether its own panels drew |
| The app's owner token | main process memory only; header added for the server's origin, agent paths and same-origin frames; lifetimes | a program running as the user (unchanged) |
| The endpoint file points an agent at a false server | no address and no secret in it; the run file's checks and the proof decide | whoever can write in the user's home is the user |
| A stray owner token | section 11 | what was done with it before it ended |

**The re-test**, after the four lanes: the route-reach and off-means-absent tests over every M3 rule; the tests of
3h item 2 (the view rule) run against `result`; the tests of items 5 and 6 against the four tools and the card;
section 11's test of a token past its end; a red-team pass over proposals, levels and the app's header rule with this file and the
code (the model as Q13 stands); `/security-review`. M3 ends with no open high finding.

## 15. Questions, and names for Q3

Q14 to Q16 are in the private section and join QUESTIONS.md at release. These four are new; the integrator copies
them to QUESTIONS.md. Tenth pass (2026-12-12, three gaps reported by the desktop and page lanes, each confirmed in
the code at `b4228358` and `main` `42508628`): Q19 reworded, Q20 and LQ8 added, sections 7.3, 10.0 and 10.1.

**Q17 (operator; section 11). How long does an unlocked page stay unlocked?** A server without sign-in trusts a
page that holds an owner token; until now the token ended only at a restart or at Lock. Choices: (a) 7 days from
the unlock and 24 hours unused, fixed (recommended; **meanwhile**); (b) the same as settings an administrator can
shorten; (c) shorter, for example 24 hours and 2 hours, at the cost of running `annzarro agent unlock` daily on a
cluster. **If answered otherwise:** two numbers, or two settings with their rows.
**Answered 2026-12-13 (operator): (b) with the same defaults,** `agent.owner_max_age_h` and `agent.owner_idle_h`
(section 11).

**Q18 (operator; section 10.1). In the desktop app, are agents available from the first start?** Amendments 1 and
4 say "available". Since amendment 4 that means the app's server has the agent routes, a run file and `hello` from
its first start, before the user has opened the Agents panel once; none of them opens anything without the app's
own header, the run secret or a code. Choices: (a) as designed, on unless the app's configuration says off
(recommended; **meanwhile**, because the design states it); (b) off until the user turns agents on in the app,
which needs a switch in the app and a restart of its server. **If answered otherwise:** one preference in the app
and its menu item; nothing on the server changes.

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

**For LAPTOP-QUEUE** (the integrator copies it; the design agent commits this file only):

> **LQ8 (open) The desktop app with `ANNZARRO_ELECTRON_MODE=1`** (M3-CONTRACT 10.0, Q20)
> - Commit: the desktop lane's first commit (`serverEnv` sets the variable), on the integration branch.
> - Check, in the built app on macOS and on Windows: (1) Save Panel Set offers "in the dataset" without any
>   setting, a save lands in the file and a second save asks as designed; (2) a dataset open in another program:
>   the write-flag notice names it on macOS (`lsof`), names nothing on Windows, and no step waits visibly;
>   (3) no sentence from the server says "server", "host", "upload" or "remote" (a refused save, a failed open);
>   (4) the server's log holds no warning about saving without login; (5) the same four in the 0.9.x app with the
>   one line cherry-picked, if `main` wants the fix there.
> - Expected: as `design-091-desktop-words.md` and the dataset panel sets design describe for the desktop app.
> - Why not here: no display and no packaged app on the nexus; the server-side tests set the variable themselves,
>   which is how the missing line went unseen.
> - Depends on it: Q20, and with it the release of 0.10.0's desktop agents. Not M3's gate on the nexus.

**Decided here, open to a veto** (each is inside the design; listed so that the operator sees it at validation):
Pause keeps pending cards (4.2); a reviewed proposal does not expire (4.3); a result's detail
follows the Images scope (4.3); a card for another dataset offers Decline only (5.1); no apply without a hash the
page computed (5.2); a preview that loses its proposal is closed (6.2); a `replace` with any `subset` key always
asks (8.4); three Undos return an agent to Ask (8.2); the cap's default without sign-in is `change` (section 2);
**Add this dataset** on a row (section 9); the endpoint file holds no address, and `--app` needs no code (10.4);
no hidden window without a main window (10.3).

**For Q3** (names the design does not give). Routes: `GET <root>/agent/lane` (the app's server only); the body
`{"dataset", "add": true}` of `grants/<id>/scope`. Amendment 1 gives `proposals/<id>`, `…/image`, `accept`,
`decline`, `result` and `grants/<id>/level`. Settings: none (`agent.max_level` is amendment 1's; its values `ask`,
`add`, `change` are named here). Tool errors: `text_required`, `text_too_long`, `check_failed`, `render_mismatch`,
`too_many_pending`, `store_full`. Route errors: `not_pending`, `hash_mismatch`, `level`,
`above_cap`, `state_moved`. Fields: `state.proposals`, `state.owner`, a grant's `level_page`, `max_level` and `version`, a proposal's
`reviewing`, `applied`, `why`; `auto`, `page`, `phase` in request bodies; `expires` and `idle_s` in
`POST owner`'s answer. Files: `<state_dir>/agent-proposals/`, `run/levels.json`, `~/.annzarro/agent-endpoint.json`
(amendment 1's name; its content is this file's). The CLI flag `--app` is amendment 1's; `mcp --connect --app` is
new. Preload: `api.agentLane`. Internal: `proposal_form.py`, `levels.may_apply`, `acceptProposal`,
`framedBlock`, `_openProposal`, `agents-logic.js`. Words a user reads are quoted in their sections.

## 16. What the docs gain

The agents page: proposing (the four tools, "leave `subset` out", "draw first, then propose the same document",
what a result holds and when), the levels and the list of 8.4, the app (`--app`, "AnnZarro draws in the
background"), the lifetimes of section 11, and the reload case of 6.3. The configuration reference and the hosting
checklist: `agent.max_level`, `agent.owner_max_age_h`, `agent.owner_idle_h`. VALIDATION.md: every "decided" line above, Q17 to Q19, and the three display checks of
10.3. CHANGELOG, under Unreleased, user impact first. `sphinx-build -W` passes.

## 17. Added for 0.10.0: every dataset, the switch, the last look, what is told without Values, several proposals

Written 2026-12-26 from the code at `410f571ab`. Where this section and one above it differ, this section holds; the places above that changed name it.

### 17.1 "Every dataset I can open here, now and later"

- A rule on a grant (`grant["every"]`), chosen by the user at Allow (`"every": true`) or later in the agent's row (`POST grants/<id>/every {"every", "version"}`).
  It ends after 7 days; the page can renew it. Only where the administrator offers it (`agent.every_dataset`, else `403 every_not_offered`), never
  for a visitor's agent, and only for an agent with a key of its own. The rule is never a list: what it reaches is asked at each call.
- **What it reaches** is what the dataset browser of this user would find, at most 60 seconds old, under the user's right of that moment, less what the
  user keeps out. An agent's text is looked up among the names found before any file is touched: a name of that list or nothing. A search that has not ended
  within 20 seconds answers `datasets_not_ready`; half a list is never given. `whoami` gives 100 names at a time, in alphabetical order; `after` asks for
  the next ones; `complete: false` says that the search stopped at a limit.
- **Keep datasets out:** by the user, before or under the rule (`scope {"datasets", "keep_out": true}`), all of those named or none, at most 500 (one more by `Take away` ends the rule). Such a dataset
  stays out, by path and by file, until the user lets it back in (`{"let_back": [marks], "version"}`) or gives it by name. The list outlives the rule:
  switching the rule off keeps it. A `Take away` under the rule puts the dataset on it.
- **Names.** A name told of one dataset stays that dataset's and is given to no other. A dataset whose name another one bears is given as "(2)", or left out
  of the rule's list.
- **Marks.** Each row, and `GET grants/<id>/every`, has `marks`: {what the row calls a dataset: 16 hex}. `Take away` and the way back name a dataset by
  its mark, never by its name. A mark holds for one grant; an unknown one, or another agent's, is `404 dataset_not_in_grant`. No agent is told one.
- **In the row:** `every` is null or `{"until", "begun", "out", "used", "read", "images"}`: its end (null: the rule does not hold), how many are kept out,
  how many were used, the last 5 of them, and the choice for images. `agent_calls` holds the agent's own names where they differ from the page's;
  `dataset_names` in the state and in every answer with a row gives one name for one dataset; `is_open` says whether the dataset open in the asking
  page is one of the row's, judged by the server by the real file. The page compares no names.
- **The level** (section 8) counts for the dataset open in the page that holds it, whether the agent has it by name or by the rule. A switch of the dataset asks.
- **Images:** one choice for all datasets under the rule (`scope {"every_images": "off"|"ask"|"on"}`), `ask` when the rule is set, kept by a renewal while it holds,
  capped by `agent.images`. A dataset given by name keeps its own choice; where one file is given by two paths, the stricter counts. On the card of a drawing
  "Always" is offered only for a dataset given by name.
- **Values** are never part of the rule.
- Activity names the first use of the first 50 datasets, and each drawing with its dataset.

### 17.2 The administrator's switch

- `agent.connections` in the admin page takes effect without a restart, in every worker: each request asks the stored settings as they are now, before it goes in and
  before its answer goes out. Off, every address of the agents and of the panel, `/mcp` too, answers as an address that is not there.
  Settings that cannot be read count as off. The entrance's port stays taken; its connections are closed unanswered.
- Off keeps the grants. Before agents go on again every agent is paused, and what waited or ran has ended (proposals, drawings, guides, levels); where that
  fails, the setting is not written. Users resume their agents themselves.
- An open page says once that an administrator turned agents off, only where the user had an agent or the panel open; when agents are on again it says that
  theirs are paused and how to go on.
- An installation that started with agents off has none of their addresses until a restart (section 0, invariant 1).

### 17.3 The last look before an answer leaves

- When the answer of a tool, or a figure, is ready and nothing of it is sent, the server asks once more, from the files as they are now: is the agent still
  allowed and not paused; are the datasets this answer is about still its own; are the view, Values and Images at least what the answer was made with. This holds
  for refusals and for answers that waited, too.
- Anything less: nothing of the answer is sent. The agent gets the refusal its next call would get or, where that would be none, `rights_changed`. What the
  call had made (a proposal, a drawing, a guide) is taken back.
- An answer is about the dataset the tool named, or that of the proposal, drawing or guide it named; a list of datasets is about all of them. What happens to
  another dataset holds no answer back.

### 17.4 Without Values

- **No single cell is named.** `describe_dataset` counts the groups of one cell (`single_cell_levels`) without their names, and tells no lowest and highest value where
  only one cell has a value. A group the user picked or hid in a view the agent may see is told by its name, also where it holds one cell.
  `get_view` writes `<cell name>` for a focused or locked cell. A document sent back with it keeps the user's own cells
  there. An agent's own document that names a cell, has a condition on the cell names, colors or places a plot by them (or by a column with a group for each cell) or searches in a Cell Table is refused: `cell_named`, the same
  whether the cell exists or not. `render` refuses `<cell name>` (`cell_withheld`), but for the focus, which it leaves out. It
  refuses a set the dataset stores in the same way where a plot of it is colored or placed by the cell names; such a set can be proposed.
  The same is asked again when a page takes the drawing (`claim`, 409 `cell_named`): one asked for with Values and taken after they went off ends as `failed`.
- **No number of a set with a condition.** A condition is anything that chooses cells or genes: the cells shown, the filter or search of a table, chosen levels, bins, a set
  by a threshold, hidden outliers, the smallest group. `get_render`, `get_proposal` and `get_view` then leave out the counts and every sentence that
  holds one; coverage and notices say what is missing and why, not how many; `subset` says only whether it was applied. An automatic point size or
  opacity is left out of the view.
- **The second net:** a panel that shows fewer than there are, for any reason but a sample, or does not say how many, is told without numbers, also where the document has no
  condition the server knows.
- **Without a press** (a proposal applied unasked), and in `get_view` where the view has a condition, a panel is only `shown` or `failed`. After a proposal
  applied unasked the page reports the panels once, when all have settled.
- Whether Values are on is asked once for each answer (`told.choose`) and handed on.
- **A source's name is the page's to say.** `label` and `labelFull` of a data source, at any depth, are left out of an agent's document
  (`schema.drop_user_keys`); the page writes them, or shows the key.
- **An image an agent gets holds the picture alone**, with Values too: the parts a decoder needs, or what a browser draws of an SVG. The user's own copy keeps
  its recipe. `get_render` says `recipe` `none`, and its command makes the plot from the panel set.
- **Without Values a drawing prints no cell's name**: the claim's `name_cells` tells the page, and an axis, a color's title, a set's label or a notice says
  "the cell in focus" ("one cell" where the set locks it). The plot is the same. The page itself and the command line name the cell.

### 17.5 Several proposals

- Up to 3 proposals of one agent wait at the same time, over all its datasets. A new one replaces none; the fourth is refused with `proposals_waiting`, and `waiting` lists
  the ids, oldest first. The answer to one that is kept has `waiting` too: those that waited before it. `replaces` is gone, and no row becomes `superseded` any more. `wait_for_decision` waits for one, by its id.
- **Unasked, a proposal is `accepted` only when it is on the screen.** `accept` with `auto: true` leaves the row `pending` and gives the page 60 seconds. Meanwhile it can be
  neither accepted elsewhere nor withdrawn; the user's Decline counts at once. The page's `result` with phase `accepted` makes the row `accepted`, with
  `applied: "unasked"`, also after a Decline: it says what is on the screen. Phase `discarded`, or no report in that time, and it waits for the user.
- The page applies a `replace` unasked only onto the view the proposal came to, apart from what the same agent changed unasked since. A change by the user (an Undo too)
  or by another agent in between, and it waits as a card. Proposals go in one after the other, in the order they came; each is one step of Undo.
- **A table's filter and search are part of a `replace` that goes in unasked.** With `auto: true` the page sends `filters`: for each table with a filter or a
  search, closed ones too, its settings and which panels follow it. The server compares them with the set. What the set changes or takes away (the filter, the
  search, a panel that no longer follows) must be as this agent last had it from `get_view` for this page, or as a set of its own that the page opened
  made it. Else, and where `filters` is missing: `403 level`, `why: "filter_unseen"`, and the proposal waits as a card that names the tables
  (`unseen_filters`). A first filter on a table without one needs no look. Two forms that may differ count as different.
- The server keeps digests of the filters with the user's views, never the conditions. The answer to an unasked `accept` lists what changes (`filters`, in the words
  of the conditions, before and after) for the page's notice; the agent is told none of it. The notice names the filters first, then the panels they reach.
- A page that cannot compare the set with its view does not ask: the proposal waits as a card.
- `accept` and `result` name the dataset open in the page. If it is not the proposal's by the real file, the answer to `accept` is `409 other_dataset` (for
  **Accept on this dataset** the other way round: if it is the proposal's), and nothing the
  page shows of another dataset is kept or told.

### 17.6 New codes

| Code | Where | Meaning |
|---|---|---|
| `rights_changed` | every tool but `pair` | 17.3; the next call is answered by what holds then |
| `datasets_not_ready` | tools, 503 | the search for the user's datasets has not ended |
| `proposals_waiting` | `propose_view` | 3 of this agent's proposals wait; `waiting` lists them |
| `cell_named`, `cell_withheld` | findings of the check | 17.4 |
| `state_unreadable` | page and tools, 503 | a file of the agents' state cannot be read or does not hold what it should: AnnZarro runs, no agent works, the file stays as it is. Its name is told only in the page's state, to whoever may read paths of the computer |
| `closed` | status of a proposal | ended by the user while another dataset was open, by **Accept on this dataset** or by **Decline**; the agent is not told which |
| `other_dataset` | `accept`, 409 | 17.5 |
| `filter_unseen` | `why` of `accept`, 403 `level` | 17.5; the agent reads in the proposal's `why` that a filter could be one it has not seen, and to call `get_view` |
| `every_not_offered` | page routes, 403 | 17.1 |

### 17.7 What stays

- A right taken away and given again while a tool works is not noticed. Between the last look and the last byte there is a moment that no look can close.
- The picture of a drawing shows the names of groups and numbers and can show the values of single cells, with Values off as well: that is what Images gives. A
  group of one cell is named like any other.
- A picture drawn while Values were on stays as it was drawn. A page loaded before an update draws as before until it is loaded anew.
- A group without a cell is still named, with 0 cells.
- A dataset given by name that is a link: `Take away` keeps out the file it leads to at that moment.
- A proposal that waits for a filter its agent has not seen can tell it that a table has one, not which condition it holds.
- A name in an old line of Activity and a new row can read alike until the next state; two rows never do.
