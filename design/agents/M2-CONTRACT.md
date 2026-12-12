# M2 contract: read and draw

Written by the nexus integrator, 2026-12-11, before the M2 lanes started, so that four implementers can build in
parallel against one set of names and shapes. **Owned by the design agent since the review of the same day**
(`M2-CONTRACT-review.md`, changes C1 to C10; HANDOVER 9a): the design agent changes this file, lanes build to it, and
a lane that finds its code disagreeing with it stops and reports. Every route, setting, tool and rule below is from
amendments 1 to 4 (precedence: amendment 4 > 3 > 2 > 1) and `design-0100-filter-intent.md`; where they leave a shape
open, the choice here is a design decision. Anything not here and not in the design is parked, not invented. Proposals, levels above Ask, guides, `controls.json` and the desktop hidden window are **not** M2.

## 0. Invariants every lane tests for

1. **Off means absent** (A4): with `agent.connections` off, `create_app` registers no agent rule (including `hello`,
   `/mcp`, `/agent/stage`), the served page carries no agent script, button or lock icon, and nothing is written under
   `<state_dir>/run/`, `<state_dir>/agents.json`, `<state_dir>/instance-id` or `<state_dir>/agent-renders/`. The
   run-directory permission check of A4 comes before registration: a failed check registers nothing.
2. **Two worlds** (A1 "What a token reaches"): a bearer token opens `/mcp` and nothing else; every other route ignores
   or refuses it. Page routes never accept a bearer token; `/mcp` never reads a cookie. The route-reach test of M1
   (`test_agents_route_reach.py`) is extended to assert both directions for every rule.
3. **The address grants nothing** (A4): no decision anywhere depends on the request coming from loopback, except
   (a) the plain-HTTP transport rule (pairing and tokens refused over plain HTTP from beyond loopback, A1), and (b)
   showing the lock icon only on a loopback page (A4). Loopback is never proof of the user.
4. **Agents propose; the user decides** (A1 core): no tool accepts, saves, widens scope, reads data values, answers a
   page question or allows an agent. M2 has no proposal tools at all.
5. **Dataset text is data**: names, labels, titles from a dataset or a set reach an agent only in value positions,
   cut to 100 characters and cleaned (as `annzarro.agent.describe` and `check` do); agent-written text reaches the
   user only as text in a framed, attributed block (A1 "The button and the panel").
6. **The filter intent is the user's** (HANDOVER 9b, `design-0100-filter-intent.md`): an agent sees the subset this
   dataset applies and a count of what the user keeps for other datasets, never its content; no drawing reads or
   writes the intent; a part of a set's subset that this dataset lacks is a warning or a note, never an error.
7. **No secret in a tool result**: tokens, codes, keys and session ids travel in headers and in the bridge's files,
   never in text a model reads.

## 1. Server modules (`annzarro/server/agent/`)

| Module | Holds |
|---|---|
| `__init__.py` | `register(app, config)`: called by `create_app` only when `policy.agents.enabled(config)`; registers blueprint `agent` (page routes, `/mcp`, `hello`, stage) and starts the run file (owner proof) when login is off |
| `instance.py` | instance id: 128 random bits as 32 hex, `<state_dir>/instance-id`, created once 0600, same in every worker (A2) |
| `grants.py` | grant store `<state_dir>/agents.json` through `atomic_store` (one `stat` per request to see changes); tokens |
| `pairing.py` | one-time codes and their limits |
| `owner.py` | run file, two-way HMAC handshake, unlock keys, owner tokens (A4) |
| `guard.py` | the two request guards (below); every agent rule uses exactly one of them |
| `page_routes.py` | the page routes of section 3 |
| `mcp.py`, `tools.py` | `POST /mcp` (JSON-RPC 2.0, MCP Streamable HTTP answering in JSON, no streams; the only session state is section 4's bound session id) and the tool functions |
| `renders.py` | the drawing queue and store (A3), its page routes and tools |
| `activity.py` | the user's activity records, written beside the hash-chained audit log (`admin/audit.py`, `via: "agent:<grant id>"`) |

Settings declared in M2, in the policy registry with configuration-reference and hosting-checklist rows (names from
the design only): `agent.images` (A3; on/off/ask, default as A3's table), `agent.values` (default off),
`agent.renders_per_hour`, `agent.render_plot_s`, `agent.render_max_mb`, `agent.render_keep_min` (A3 limits table),
`agent.public_url`, `agent.reach_note` (A2). `agent.max_level` is M3. The `agent.connections` description loses
"Nothing sits behind it in this release". `annzarro start --agents` turns `agent.connections` on for that run (A1).

**State several workers must agree on** (the server runs several worker processes) is never kept in one worker's
memory: grants, codes and wrong-try counts in `agents.json`; nonces, unlock keys, owner-token hashes and uploaded views
in the run directory (0700, files 0600, emptied at start and at a clean stop), which exists whenever agents are on;
all through `atomic_store`.

## 2. Guards

**`page_guard`** (page routes, section 3; the stage document):
- login on: the session cookie and the existing CSRF check (`csrf.py`) on every non-GET; the user is the session's.
- login off: header `X-AnnZarro-Owner: <owner token>` required on every route (GET included), else `403
  {"error": "locked"}`; the user is the owner. A cookie never substitutes. (A4)
- the desktop app: the app sets `X-AnnZarro-Owner` itself (M3 wires the app; M2 keeps the header path generic).
- an `Authorization` header whose scheme is `Bearer` on a page or open route: `403 {"error": "bearer_not_accepted"}`.
  Other schemes are ignored (a proxy in front may use HTTP Basic).
- the transport rule below also holds for `POST owner`, `local/*` and every request that proves itself with the owner
  header: refused over plain HTTP from beyond loopback (`403 {"error": "insecure_transport"}`).

**`agent_guard`** (`/mcp` and `POST /api/v1/agent/pair`):
- `Authorization: Bearer azagt_…`, or without one an `Mcp-Session-Id: azmcp_…` bound to a live grant (section 4);
  `pair` and the `pair` tool take a code; cookies ignored (the request is evaluated as if it had none).
- a request with `Origin` or `Sec-Fetch-Site` is refused `403 {"error": "browser_request"}`; no CORS headers on any
  agent answer.
- `Host`, the port never compared, must be one of: a loopback name; any IP literal; the configured host when it is a
  name; the machine's own name and fully qualified name; `agent.public_url`'s host; with a declared proxy
  (`server.proxy_count` above 0) the forwarded host. Else `403 {"error": "unknown_host"}`.
- the transport rule: over plain HTTP from beyond loopback, `pair` is refused (`403 {"error": "insecure_transport"}`)
  and tokens and session ids the same. A request that carries `Forwarded` or any `X-Forwarded-*` header while
  `server.proxy_count` is 0 is not loopback for this rule (an undeclared proxy), and `hello` says `insecure` for it.
- every answer carries `X-AnnZarro-Instance: <instance id>`.

## 3. Page routes (blueprint `agent`, all under `<root>/api/v1/agent/`)

| Route | Guard | In / out |
|---|---|---|
| `GET hello` | none (cookies ignored) | `{"annzarro": true, "instance", "mcp": "<root>/mcp", "pairing": "open"|"insecure", "protocol": 1}` (A2; exists only when on, A4) |
| `POST local/hello` | none, proof in body | A4 handshake step 1 to 2: in `{"nonce"}`; out `{"instance", "nonce", "proof"}` |
| `POST owner` | proof in body | A4: in `{"key"}` (unlock key); out `{"token", "instance"}`; 5 wrong keys a minute per address → 429 |
| `DELETE owner` | page (login off only) | Lock: ends the owner token the request carries; out `{"locked": true}` (3b) |
| `POST local/unlock`, `POST local/connect` | client HMAC proof (A4 step 3) | make an unlock key / start a pending grant without a code (`--local`) |
| `GET state` | page | `{"policy", "login", "owner_warning", "grants": [...], "pairing": {...}|null, "renders": [...], "drawn": [...], "activity_tail": [...], "paused"}` with `ETag`; `304` from the store stamps |
| `POST pairing`, `DELETE pairing` | page | make or void the one code: out `{"code": "K7QF-2MXD", "expires"}` |
| `POST grants/<id>/allow \| deny \| revoke \| pause \| resume \| scope` | page | the user's decisions; `allow` takes `{"datasets": [...], "see_view": bool}`; `scope` takes `{"dataset", "images": "off"|"ask"|"on", "values": bool}` (values only where `agent.values` is on) or `{"see_view": bool}` alone |
| `POST pause-all`, `POST revoke-all` | page | panel foot (A1); `pause-all` takes `{"paused": bool}`, `false` is Resume all (3b) |
| `PUT view` | page | the current view, panel states and the `dormant` count, only while a grant with `see_view` is active; kept as section 3a says |
| `GET activity?agent=&before=` | page | the user's own records, newest first, paged: `{"records", "before"}` (3b) |
| `POST renders/<id>/consent \| claim \| heartbeat \| decline \| done \| cancel`, `PUT renders/<id>/panels/<panel>`, `GET renders/<id>/…` | page | A3 lane; uploads only from the claim holder, once per panel |
| `GET <root>/agent/stage?dataset_path=…` | page | the stage document (A3); `frame-ancestors 'self'` for this route only. With login off a frame's own navigation cannot carry the owner header, so the page fetches the document with it and frames what it got |
| `GET /api/v1/admin/agents`, `POST /api/v1/admin/agents/<id>/revoke` | the existing admin guard | every user's grants without token material; revoke only (A1). Registered only when agents are on; shown on the Users page; shapes in 3b |

### 3a. Shapes fixed 2026-12-11 (page lane questions, integrator decisions)

- Times are ISO 8601 UTC strings (`created`, `last_used`, `expires`, activity `at`). The instance id comes from the
  `X-AnnZarro-Instance` header of every agent answer and from `hello`.
- `state.login`, `state.owner_warning` (login off and not the desktop app), `state.paused`: booleans.
- `state.policy` = `{"images": "on"|"ask"|"off", "values": bool, "public_url": str|null, "reach_note": str|null,
  "reach": {...}}`; `reach` carries amendment 2's server facts, present before any code exists:
  `{"server_port": int, "prefix": str, "https": bool, "listen_loopback": bool, "proxy": "declared"|"undeclared"|null,
  "cert_sha256": str|null, "machine": str|null, "hints": ["job"|"container"|"ssh", ...], "desktop": bool,
  "local_connect": bool}`. `machine` is null wherever `/status` would not show it to this user; `cert_sha256` only when
  the server terminates TLS itself; `local_connect` is true when `agent connect --local` can work (login off, run file
  written).
- `state.pairing` = `{"code", "expires"}` or null; `POST pairing` returns the same object. (`prompt_facts` is dropped:
  the prompt is composed from `policy.reach`, the instance and the page's own facts.)
- Activity record = `{"id", "at", "agent", "grant", "text"}`; `text` is AnnZarro's fixed phrase with cleaned data
  inserted, shown as plain text.
- `state.renders[]` = `{"id", "grant", "agent", "dataset", "status", "why", "panels": [{"id", "type", "title"}],
  "done", "total", "current": {"title", "index"}|null}`, with `status` in amendment 3's vocabulary: `queued`,
  `waiting_for_browser`, `waiting_for_user` (consent: counts as Waiting), `waiting_idle`, `drawing` (the ring), `done`,
  `partial`, `declined`, `cancelled`, `expired`, `failed`. `state.drawn[]` = `{"id", "agent", "at", "description",
  "dataset", "thumb_url"}`. The drawing lane owns these; it may add fields, never rename.
- Drawing consent (A3 consent card): `POST renders/<id>/consent` `{"always": bool}` records the user's **Draw**
  (audit and activity record; with `always`, the grant's Images scope for that dataset becomes `on`); **Decline** is
  `POST renders/<id>/decline`. The server refuses `claim` on a request that needs consent (`status:
  waiting_for_user`) until consent is recorded: a claim is never consent. (Route name parked with Q3.)
- `PUT view` body: `{"view": <the view object the page writes into its address>, "panels": {"<panel id>": {"state",
  "message", "coverage", "notices"}}|null, "dormant": <int>}`; the per-panel records are those `inspect()` builds
  (reuse `app/headless-inspect.js`), `null` only where a panel has none yet. `view.subset` is the subset this dataset
  applies; `dormant` (0 when absent) counts the conditions and value lists the user's filter keeps for other
  datasets, and nothing else of the intent is sent. Sent only while a grant with `see_view` is active; never logged;
  kept in `<state_dir>/run/view-<first 16 hex of SHA-256(user)>.json` (1 MiB at most), dropped after 30 minutes, when
  the tick is cleared, at revoke, at Pause all, and with the run directory.
- A grant's `images` for a dataset: `"ask"` (the default at Allow: each drawing shows the consent card), `"on"`
  (drawings run unasked, never unseen), `"off"` (requests for this dataset are declined at once, no card).
  `agent.images` caps it (`off` < `ask` < `on`); under the cap `ask` the `always` of `consent` is ignored and the page
  does not offer the tick.
- `403 {"error": "locked"}`: no or a dead owner token; a page holding a token that gets it clears the token and shows
  the locked state.

A grant object (in `state`): `{"id", "name", "status": "pending"|"allowed"|"denied"|"revoked", "created",
"last_used", "last_address", "datasets", "level": "ask", "see_view", "scopes": {"<dataset>": {"images", "values"}},
"paused", "expires"}`. Text an agent chose (`name`) is returned as data and shown as text.

`POST /api/v1/agent/pair` (agent side): in `{"code", "name"}`, out `{"token", "grant", "instance", "status":
"pending"}`; a token opens nothing but `whoami` until allowed.

### 3b. Gaps the page lane hit (design agent, 2026-12-11, second pass; additive)

Read against the page lane at `5588ceaa` and server-core at `e0e5d64e`. Nothing of 3a or 4a is renamed. Where
server-core had already built a shape, it is taken as built unless marked **CHANGE**. Route names the design does not
give are listed at the end, for Q3.

**Lock (A4: "The token ends when the server stops, or with Lock in the panel").**

- `DELETE /api/v1/agent/owner`, `page_guard`, registered only with login off (with login on there is no owner token
  and the rule does not exist: 404). No body. Out `{"locked": true}`.
- It ends **the token the request carries**, in the run directory's token file (every worker sees it at its next
  request), and nothing else: other owner tokens, grants, agent tokens, the pairing code and queued drawings stay. A
  drawing this page had claimed is released by its missing heartbeat (A3). The user's uploaded view is dropped, as at
  Pause all: a page that is locked uploads no more, and another unlocked page with the tick sends its view again at
  its next poll.
- A request without a live token gets the guard's `403 {"error": "locked"}`: to the page that is the same outcome.
- **CHANGE (server-core):** a successful `POST owner` and a `DELETE owner` each write one activity record and one
  audit record (`agent.owner_unlock`, `agent.owner_lock`; texts "You unlocked a page." and "You locked a page."; the
  address; never the key or the token). An unlocked page is where every owner decision comes from, so the log must
  say when one came to be. Refused keys are counted by the limit, not logged one by one.
- Page: **Lock** sends the request with the header, then clears its storage and shows the locked state whatever the
  answer was. If no answer came, the locked state adds: "AnnZarro did not answer. The key this page held is no longer
  kept in this browser; it ends when AnnZarro stops." Tabs of the same browser share the token (one storage per
  origin), so Lock locks them all: a tab listens for the `storage` event on its key and goes to the locked state at
  once, and would in any case at its next poll (`locked`, 3a). A page unlocked with another key (another browser or
  profile) stays unlocked. There is no "lock every page" in M2: stopping AnnZarro ends every token. Lock is not shown
  with login on or in the desktop app.
- Tests. Server: after `DELETE owner` the same token gets `locked` on every page route (the URL-map walk), in a
  second worker too; a second token still works; without the header, with a wrong one and with a cookie in its
  place: 403; with a bearer token: `bearer_not_accepted`; over plain HTTP from beyond loopback:
  `insecure_transport`; with login on and with agents off the rule is absent; the view file is gone; the two records
  exist and hold no token. The route-reach test lists the rule. Page: Lock sends `DELETE owner` with the header
  before the storage is cleared (mutant: a Lock that only clears storage must fail, so the mock keeps tokens and
  refuses a locked one); a failed request still locks the page and shows the sentence; a second tab locks on the
  `storage` event.

**The administrator's list (C9b).**

- `GET /api/v1/admin/agents` → `{"agents": [<row>, ...]}`, ordered by `created`, oldest first. A row is the grant
  object of 3a, unchanged, plus `"user"`: the account name, or `null` for the owner of a server without sign-in. It
  holds every user's grants that are live, and ended ones for a day (the same rule as `state.grants`). `paused` is
  true when the grant or its user's Pause all is on. No token, hash, session id, code, view or activity text is in
  the answer.
- `POST /api/v1/admin/agents/<id>/revoke` → the row, now `"status": "revoked"`. Unknown id: `404 {"error":
  "not_found"}`; a grant already denied or revoked: `409 {"error": "already_ended"}`. The token stops at once, the
  user's uploaded view is dropped, the user's activity says `An administrator revoked "<name>".` and the audit record
  names the administrator. An administrator cannot allow, deny, pause, resume or change a scope.
- Both sit behind the existing admin guard with its CSRF check and re-authentication window, and refuse a bearer
  token as every page route does.
- Users page (page lane, `static/js/admin/`): the page asks `GET /api/v1/admin/agents` once when it loads; a 404
  (agents off) shows nothing at all, no column and no empty state. Otherwise the Users table gains a column
  **Agents** with the count of the user's `pending` and `allowed` rows ("none" for zero), which opens a panel above
  the table as Access does: one line per grant with the name (agent-chosen: set as text in the framed block of A1),
  status, "allowed <date> · last active <time> from <address>", the datasets, "paused" where true, and **Revoke** on
  `pending` and `allowed` rows only. Revoke asks once: `Revoke access for "<name>" of <user>? Its token stops
  working now.` After it the list is read again. Rows with `user: null` are listed under "The owner (no sign-in)"
  where the guard admits the request at all.
- Tests. Server: a non-administrator and a signed-out request are refused; with agents off both rules are absent;
  the answer for two users with grants holds both, and its text contains no stored token hash and no key named
  `token`, `token_hash`, `hash`, `secret` or `session`; after revoke the token is refused at `/mcp` at once and the
  user's `state` shows `revoked`; 404 and 409 as above; an ended grant leaves the list after a day. Page: 404 adds no
  column; a name of markup is shown as text; Revoke asks first and posts once; no control other than Revoke exists
  in the panel (mutant: an Allow button on a pending row must fail a test).

**Activity paging.**

- `GET activity?agent=<grant id>&before=<id>` → `{"records": [<record>, ...], "before": "<id>"|null}`: at most 50
  records, newest first; `before` in the answer is the value to send for the next page and `null` when nothing older
  exists. The page sends it back as it came (ids are text to the page); the page lane's "id of the last record
  shown" is the same value, so its request stands and it must stop offering **Show all** on `null`. `agent` is a
  grant id; one that is not this user's gives an empty list. A `before` that is not an id: `400 {"error":
  "bad_before"}`. Records of ended grants stay readable. `state.activity_tail` is the newest 20, and a new record
  changes the `ETag` of `state`.
- **CHANGE (server-core):** the newest 1,000 records are kept **for each user**, not 1,000 in all: one busy user must
  not push another's records out. (The audit log is the full record and is not cut by this.)
- Tests: 120 records page as 50, 50, 20 with `before` `null` only on the last; no record twice, none missing, when a
  record is written between two pages; the `agent` filter; another user's grant id gives nothing; `bad_before`; user
  A writing 1,100 records leaves user B's intact.

**Pause all and Resume all.** No new route. `POST pause-all` takes `{"paused": bool}` (absent: true) and answers
`{"paused": bool}`; `false` is Resume all. `state.paused` is the user's switch; an agent's own pause (the row's
**Pause**, or three Cancels, A3) is separate and Resume all does not clear it. While `state.paused` is true every
row reads paused and its **Pause** and **Resume** are disabled ("Resume all agents first").
**CHANGE (page lane, its decision 7):** Resume all sends `pause-all` with `{"paused": false}`; resuming each grant
leaves `state.paused` true, so today nothing resumes. Tests: server: pause-all, then one grant's `resume`, and tools
still answer "paused by the user"; then `{"paused": false}` and they work, while a grant paused by itself stays
paused. Page: Resume all posts once to `pause-all` with `false` (mutant: per-grant resume must fail it); row
controls are disabled while all are paused.

**The page lane's decisions against amendments 1, 2 and 4.**

| Decision | Verdict | Why, and what goes with it |
|---|---|---|
| Owner token in `localStorage` under `annzarro-agent-owner:<instance>` | **agree** | A4 asks for the page's own storage, separate per port and kept under the instance id; `localStorage` is that, and one unlock serves every tab. It outlives the tab, which is why Lock must end the token on the server (above). Added: at unlock the page removes entries with this prefix for other instances (tokens of servers that are gone); the `storage` listener above; nothing is stored with login on. |
| Key removed with `location.replace(path + search + rest of fragment)` | **agree** | It replaces the history entry, so the key is not behind the Back button, and a change of fragment alone loads nothing. A bare `#` may stay. Required: the key leaves the address before the exchange is sent and also when the exchange fails; the query string is kept. Test for the failed exchange if there is none. |
| A pending agent counts as Waiting | **agree** | A1 step 4 puts the pending agent before the user for a decision; the badge is where A1 shows waiting decisions. The count is pending grants plus drawings in `waiting_for_user`, and the label stays "1 request is waiting" (never "proposal" in M2). A pending agent raises no notice and never opens the panel. |
| Allow offers only the open dataset | **agree for M2** | A1 says "the datasets to tick"; one dataset is the narrow reading, never a wider one. The cost is real and goes into VALIDATION.md: a grant covers one dataset for its life, a second dataset needs a second agent (5 at most). Ticking from the user's listing, or adding a dataset on a row, is a decision for M3 with the level menu; no route is invented for it now. To verify when the tests move to the real server: Allow succeeds for a dataset in a subdirectory and for one opened by a full path inside the data directories (the page sends the address's `dataset_path`; the server resolves it with `datasets.resolve`). |
| Tunnel example with local port 8765 | **CHANGE** | 8765 is the port the docs' recipes give AnnZarro itself, so on the agent's machine it is the port most likely taken, by another AnnZarro; the instance check then stops the agent, safely but for a reason it cannot repair from the text. A2 leaves `<user>` open in the template; the port is left open the same way: "… for example `ssh -N -L <port>:127.0.0.1:{server_port} <user>@{machine}` with a free port of yours as `<port>`, then use `http://127.0.0.1:<port>{prefix}`." One Node test changes; the shell-safety test covers `<port>` as it covers `<user>`. |

**For Q3** (names the design does not give; internal, the page is the only caller): `DELETE /api/v1/agent/owner`.
The administrator's two routes are already there. The `paused` field of `pause-all`, the `before` cursor and the
`agents` key are shapes, not routes.

## 4. Pairing, tokens, owner proof (numbers from the design)

- Code: 8 characters from an unambiguous 32-letter alphabet (40 bits), shown `XXXX-XXXX`, 10 minutes, one use, void
  after 5 wrong tries, attempts limited per address; one live code per user (A1).
- Token: `azagt_` + 32 random bytes (base64url); only SHA-256 stored; header only; 30 days absolute, 7 days unused
  (A1 Q12, provisional); last use time and address recorded. Per user at most 5 agents (A1 limits).
- Run file, handshake, unlock key (128 bits, 5 minutes, one use, `#owner=` fragment from `annzarro start`), owner
  token in page storage keyed by instance id, `Lock` in the panel: exactly A4. Agents off and login on: no run file.
- MCP-session grants from the bare `pair` tool (A1): `initialize` answers with the header `Mcp-Session-Id: azmcp_` +
  32 random bytes (base64url), which the server does not store. The `pair` tool binds the pending grant to the SHA-256
  of the session id its request carries and returns `{"grant", "status": "pending"}`: **no token, ever, in a tool
  result**. The grant ends with `DELETE /mcp` carrying the header, or after 12 hours. A session id reaches what a
  token reaches: `/mcp` and nothing else (the route-reach test covers the header). If this does not fit M2, the `pair`
  tool is left out of M2 and the Connect prompt drops its "Without the annzarro package" line.

### 4a. Wire encoding of the A4 handshake (fixed 2026-12-11, bridge lane proposal, integrator-approved)

- Run file `<state_dir>/run/agent-<instance>.json`: `secret` is 64 lowercase hex characters (32 bytes; key =
  `bytes.fromhex(secret)`).
- Nonces: 16 random bytes as 32 lowercase hex characters; single use; 30 seconds.
- HMAC-SHA256, output lowercase hex, compared in constant time. Message = UTF-8 fields joined by one `0x00` byte
  (the design's "‖"); nonces enter as their hex text.
- `POST local/hello` `{"nonce": cn}` → `{"instance", "nonce": sn, "proof": HMAC(key, "server\0" + instance + "\0" + cn)}`.
- `POST local/unlock` `{"nonce": sn, "proof": HMAC(key, "client\0" + instance + "\0" + sn + "\0unlock")}` →
  `{"key": <unlock key>, "expires": <ISO time>}`.
- `POST local/connect` `{"nonce": sn, "proof": HMAC(key, "client\0" + instance + "\0" + sn + "\0connect"), "name"}` →
  the shape of `pair`: `{"token", "grant", "instance", "status": "pending"}`.
- The client refuses a run file not owned by its user, a file mode beyond 0600 or a directory mode beyond 0700, and
  a server whose proof does not verify, before it sends anything else.
- Token file `~/.annzarro/agents/<instance>.json` 0600: `{"url", "instance", "pin", "ca", "token", "grant", "name"}`.

## 5. `/mcp` tools in M2

`pair`, `whoami`, `describe_dataset` (Structure scope; `stats` under its budget), `panel_schema`,
`list_panel_sets`, `check_panel_set` (tiers 0 to 2 only, A3), `get_view` (only with `see_view`), `render`,
`get_render`, `wait_for_render` (≤ 25 s), `cancel_render` (A3). Not in M2: `list_controls` (M4), `propose_*`,
`get_proposal`, `wait_for_decision`, `withdraw_proposal` (M3). `https://` set sources are refused in tools (original
design, MCP specifics): a tool's `set` is a document or the name of a stored set, never a path, an address or a
figure file, and `dataset` is a name of the user's listing. Every tool checks, at every call: grant allowed, not
paused, dataset in the grant and still readable by the user, rate limits. `whoami` answers for any live token.
`get_view` returns `{view, panels, dormant}`. Subset findings of `check_panel_set` and `render` are warnings and notes
(`design-0100-filter-intent.md` section 5) and never end a request. One waiting tool call at a time per grant.

## 6. Client side (`annzarro/agent/bridge/`, commands under `annzarro agent …` and `annzarro mcp`)

`annzarro agent check URL --instance ID [--proxy P] [--ca FILE | --cert-sha256 H]` (A2 steps and sentences),
`agent connect URL --instance ID --code CODE …` and `agent connect --local [--name N]` (A4), `agent unlock` (A4),
`annzarro mcp --connect URL` (stdio MCP server forwarding to `/mcp` with the saved token; fetches figures into a
local folder, A3). Token file `~/.annzarro/agents/<instance>.json`, 0600, records URL, instance, pin. No
`--insecure`, ever. SOCKS through the extra `annzarro[socks]`. `--app` (desktop endpoint file) is M3.

## 7. Page (`static/js/agents/`, loaded only when the server says agents are on)

Button and panel per A1 (states table, minus proposal cards: M2 shows Waiting for you for drawing consent only),
A3 status ring and Drawn for you, A2 composed Connect prompt (a pure module `connect-prompt.js` with one Node test
per case of A2's table), A4 locked state and unlock, the owner warning line, polling (2 s while a grant was used in
the last 5 minutes, 20 s while grants exist, never otherwise), the stage lane (claim, idle gate, progress, Cancel,
upload, three Cancels pause the agent, counted by the server).

Polling also runs at 2 s while a pairing code is live, while the panel is open and while a drawing of this user is
queued or claimed, and at 20 s on an unlocked page with login off: a pending agent must appear before any grant
exists. The Connect prompt's cases are A2's table as revised by A4. In stage mode `_keptIntent()` is `{}` and nothing
writes the intent key (invariant 6); the page lane sends `dormant` with `PUT view`.

## 8. Lanes and order

| Lane | Branch | Holds | Starts |
|---|---|---|---|
| server-core | `nexus/v0100-m2-core` | sections 1 to 4: instance, hello, guards, grants, pairing, owner proof, page routes except renders, activity and audit, settings; extended route-reach and off-means-absent tests; then section 5's `/mcp` and read tools | first |
| bridge | `nexus/v0100-m2-bridge` | section 6, against a stub server in its tests; then against server-core | with server-core |
| page | `nexus/v0100-m2-page` | section 7 minus the stage lane, against routes mocked in browser tests; then real | with server-core |
| drawing | `nexus/v0100-m2-draw` | A3: stage mode (no-persist switch and its test) and `annzarroHeadless.run()` inside a frame first; then the queue, store, limits, render tools and page lane once server-core's guards land | with server-core |
| security | (integrator + a separate Fable red-team agent) | threat-table tests of A1, A3, A4 consolidated; red-team pass over the whole channel; `/security-review`; no open high finding | after the four |

A lane merges into the integration branch only after a fresh agent has reviewed its diff against this contract and
the amendments (HANDOVER 9a).
