# Amendment 1 to design-092-agents.md: agents propose through the server, the user accepts in the page

2026-12-11, after the operator's direction of the same day. The original stays as written. This amendment
**replaces its Part 2, its phasing and its questions 1, 7 and 10**; Part 1 (schema, check, describe, render), Part 3
(docs) and Part 4 (testing) stand and become the foundation of what follows. Read against `0e2bbcfb`; nothing was
run.

Candid note first. The original advised against any live channel. The operator's model (propose, validate, push,
accept) is a sound one and I now design for it, but it is a new authenticated surface on servers that other people
reach, so it does not fit into 0.9.2 beside the authoring tools without cutting its security work. The phasing below
puts the foundations in 0.9.2 and the channel in 0.9.3, and I recommend holding that line.

## Summary in 10 lines

1. The AnnZarro server gets an MCP endpoint (`/mcp`). An agent **proposes** a whole panel set with a description and
   a reason; the server validates it and stores it; the user's page fetches it and shows a preview; the user accepts.
2. An agent can never accept. Agent credentials work only on the agent routes; decisions are taken only by the
   user's signed-in page, with the forgery check every other POST has. This separation is the core of the design.
3. Pairing starts in the UI: **Connect an agent** makes a one-time code (10 minutes, one use). A program exchanges
   it for a token; the user then sees who asks and presses **Allow**. No long-lived secret is ever shown or pasted.
4. A proposal is always a complete panel set (`replace` or `add`). There is no patch language and no remote verb for
   a single control. The page computes the difference from its current view and highlights it.
5. A new header button, **Agents**, shows the status and opens the agent panel: proposals waiting, the agents with
   their permissions, Connect, and the activity log.
6. The default is to ask for everything. A user may let one agent apply view changes without asking, for the
   session; a fixed list of actions can never be done without the user.
7. Guides: an agent can propose a sequence of steps that point at real controls by their accessible names. The user
   does the clicking. Clicking for the user is a later, separate permission.
8. Off by default on every server; impossible without login unless the server is on loopback; on in the desktop app
   once the user creates the first code.
9. "Push" is the page asking every two seconds while an agent is connected. Nothing is held open.
10. 0.9.2: authoring tools plus foundations, 17 agent-days. 0.9.3: the channel, 19. 0.9.4: guides, autonomy, server
    rendering, 14.

## Architecture

```text
agent ──MCP over HTTPS, bearer token──▶  /mcp            ┐
                                          validate (tiers 0-2), render if enabled
                                          proposal store  ├─ AnnZarro server
user's page ──cookie + CSRF, polling──▶  /api/v1/agent/* ┘
        preview with highlights ─▶ Accept / Decline ─▶ applied by the page, one undo step
```

### Who is who

- A **grant** ties one agent to one user: id, the agent's stated name, a token hash, the datasets it covers, its
  permission level, created, last used (time and address), expiry. Grants live in `<state_dir>/agents.json`, written
  through `atomic_store` (every worker sees a change by one `stat`, as for the users file).
- The **token** is 32 random bytes with the prefix `azagt_` (so secret scanners recognise it). Only its SHA-256 is
  stored. It expires after 30 days, or 7 days unused. It is accepted in the `Authorization` header only, never in an
  address.
- The agent acts with **the user's access and less**: the datasets the user may open (restricted users: their
  grants), narrowed to those the user ticked when allowing.

### Pairing and approval

1. The user opens the agent panel and presses **Connect an agent**. The page asks the server for a code: 16
   characters, 10 minutes, one use. *(Amended 2026-12-13. This read: "8 characters, 10 minutes, one use. Five wrong
   tries void it." The code is 16 characters whose first half finds it, and a wrong try voids nothing: M2-CONTRACT 3h item 7 and 3j;
   the dropped limit is DECISIONS 2026-12-13 and QUESTIONS Q21.)*
2. The panel shows a text to hand to the agent (below). It holds the endpoint and the code, nothing else.
3. A program on the agent's side exchanges the code (`POST /api/v1/agent/pair`, with a name for itself) and keeps
   the token. Three ways, all of which keep the token out of the conversation:
   - `annzarro agent connect URL --code CODE` writes it to `~/.annzarro/agents/<host>.json` (mode 0600); `annzarro
     mcp --connect URL` is then a stdio MCP server that forwards to `/mcp` with the token. This is the main path.
   - An MCP client configured with the bare `/mcp` address finds one tool, `pair(code, name)`. The grant is bound to
     that MCP session and ends with it (at most 12 hours).
   - OAuth 2.1 with PKCE, the flow hosted MCP clients expect: later (see phasing). It is the same approval screen.
4. The grant is **pending**. The user's page shows: `"<name>" wants to connect from <address>.` with the datasets
   to tick, the level (default **Ask every time**) and **Allow** / **Deny**. Until Allow, the token opens nothing
   but `whoami`.

So yes: the user is prompted in AnnZarro, twice by design (creating the code, and allowing the agent that used it),
which defeats a code that leaked.

### Proposals

`propose_view` takes `{dataset, set, mode: "replace" | "add", description, reason}`. `description` says what the
view shows (it is the set's `description` of the original design); `reason` says why the agent proposes it now. Both
are required, plain text, at most 2,000 and 500 characters.

The server, before the page sees anything:

1. authenticates the grant, checks its dataset scope and its rate limits;
2. cleans the document as a pasted link (`clean_set` limits: 1 MiB, depth 64) and runs check tiers 0 to 2 of the
   original design. An error refuses the proposal with the findings; warnings are kept and shown to the user;
3. where rendering is on (`agent.render`), draws it with the `check --render` machinery in a lane of one, and keeps
   `layout.png` and the per-panel states with the proposal. Where it is off, the proposal is stored unrendered and
   the user's page is the renderer: after the user previews, the page reports the `inspect()` result back, and the
   agent reads it with `get_proposal`;
4. stores it under a random id with the SHA-256 of the cleaned document, state `pending`, expiry 30 minutes. A new
   proposal from the same agent for the same dataset supersedes its pending one.

States: `pending` → `accepted` | `declined` | `expired` | `superseded` | `withdrawn`. Every change is a
compare-and-swap under the store's lock, so two tabs cannot both accept. The store keeps 50 proposals per user and
drops documents after 24 hours; the audit record stays.

Rendering on a shared server costs a browser start and a drawing per proposal, and many servers have no browser.
Hence `agent.render` is `off` by default on servers and `on` for loopback and the desktop app; an agent with the
files can also run `check --render` itself before proposing.

### How the page learns of it

The page asks `GET /api/v1/agent/state` (an ETag, answered `304` from a file stamp when nothing changed): every 2
seconds while one of the user's grants was used in the last 5 minutes, every 20 seconds while the user has grants,
never otherwise. The server's workers are threads (gunicorn `gthread`); a held connection per open tab would take a
thread each, so nothing is held. If two seconds proves too slow, a 25-second long poll on the same route is the next
step, measured first.

A proposal is delivered to every open tab of that user on that dataset; the first decision wins and the others
update.

### What the agent may know about the open view

With the user's tick **Let this agent see my current view** (off by default), the page uploads its view, the one it
already writes into the address every half second, and its panels' states to the server while that grant is active.
`get_view` returns it. This is a real change: today the server never sees a view. The Allow dialog says so.

### Preview with highlights

The preview reuses the card of **Open link…** and its panel list (`ui/set-panels.js`, `summarizeConfig`), with one
new pure module, `utils/view-diff.js`, that compares two views:

- each panel is marked **New**, **Changed** (the settings that differ, old and new value), **Unchanged** or
  **Closed by this** (it goes to the closed list, as Load does);
- changes of focus, subset and dataset are listed first; a change of dataset is stated in a line of its own;
- the server's `layout.png`, when there is one, and the check's warnings.

Buttons: **Preview**, **Accept**, **Decline**. Preview applies the proposal in place under a bar ("Previewing a
proposal from <name>": **Keep** / **Discard**) with the new and changed tiles outlined. Discard is Back. Accept, or
Keep, is one history step, so Undo returns to the view before. The page applies only the document it fetched from
the server by id, after checking its hash. Opening it costs what opening a link costs, and the questions a link
would raise ("Load all?") are raised as usual.

`view-diff.js` also improves **Open link…** and Load for everyone ("what will change"), which is why it belongs in
0.9.2.

### Permission levels

Per agent, set by the user, shown in the panel:

| Level | Meaning |
|---|---|
| **Ask every time** (default) | every proposal waits for Accept |
| **Add panels without asking** | `add` proposals arrive closed in **Current panels**; a notice says so with **Undo** |
| **Change this view without asking** | `replace` on the same dataset applies at once, as one undo step, with a notice and **Undo**; ends when the tab closes |

An administrator caps the highest level (`agent.max_level`, default **Ask every time** on servers).

Never without the user, at any level: switching dataset; answering "Load all?" or any other question of the page;
consent to external services (Gene Set Analysis); saving a set on the server or in a dataset; deleting or renaming
anything; allowing, widening or revoking an agent; opening more than 24 panels; anything on the Settings and admin
pages. There is no tool for saving: the user saves an accepted view with Save Panel Set.

### Guides

`propose_guide` takes `{dataset, title, reason, steps: [{target: {panel?, role, name}, text}]}`, at most 20 steps,
`text` at most 300 characters.

- A target is a control's **role and accessible name**, optionally inside a panel (the panel landmark). These are
  what decision 20's accessibility layer makes stable. Its static test, which already has to find every control and
  its name, writes the list out as `controls.json`; the server validates a guide's targets against it, and
  `list_controls` gives it to the agent.
- The page shows one step at a time: the real control outlined, a callout beside it (built on `ui/popover.js`) with
  the text, the agent's name, "Step 2 of 5", **Back**, **Next**, **End guide**. The user clicks the control; the
  step advances when it is activated or on Next. A target that is not on the page says so and offers Next.
- A guide never clicks. It is announced like a proposal (**Start guide** / **Decline**), and is not affected by the
  levels above.
- A guide cannot point at: the agent panel, the Allow dialog, sign-in, Settings and admin, any confirmation dialog,
  Save in dataset, consent prompts. These carry `data-agent-inert`, and the server's list leaves them out. An agent
  must not be able to walk a user into granting it more.
- "Do it for me" (the page activates the control) is decision 20's action layer run from this channel. It needs its
  own permission and a consent per guide, and is not in the phases below.

## The button and the panel

**Button.** In the header after **Open link…**: an icon and **Agents**. Hidden where `agent.connections` is off.
Its accessible name carries the state, and a change of state is announced politely (`aria-live`).

| State | Look | Tooltip and accessible name |
|---|---|---|
| Idle, no agents | plain | "Agents: none connected" |
| Agents allowed, none active | plain, small grey dot | "Agents: 2 allowed, none active" |
| Connected (used in the last 5 minutes) | green dot | "Agents: Claude Code is connected" |
| Waiting for you | accent colour, count badge | "Agents: 1 proposal is waiting" |
| Acting (a level above Ask applied something) | pulse for 3 seconds, then Connected | "Agents: Claude Code changed this view" |
| Paused | dot with a bar | "Agents: paused" |

A new proposal also raises one notice: `Proposal from Claude Code: "<description, first 80 characters>"` with
**Review** and **Dismiss**. It never opens the panel by itself and never takes the focus.

**Panel.** A side panel, top to bottom:

1. **Waiting for you.** One card per proposal or guide: the agent, the time, the description, "Why: <reason>", the
   strip of panel icons with the diff marks, the warnings, and **Preview**, **Accept**, **Decline** (a guide: **Start
   guide**, **Decline**). Empty: "Nothing is waiting."
2. **Agents.** One row each: name; "allowed <date> · last active <time> from <address>"; the datasets; the level as
   a menu; the tick **Can see my current view**; **Pause**; **Revoke**. A pending agent has **Allow** and **Deny**
   instead. Revoke asks once: "Revoke access for <name>? Its token stops working now."
3. **Connect an agent.** The button makes the code and shows, with a countdown and **Copy**:

   ```text
   Connect to my AnnZarro to help me with <dataset name>.
   Endpoint: https://lab.example.org/annzarro/mcp
   One-time pairing code: K7QF-2MXD (valid 10 minutes, works once)
   With the annzarro package: annzarro agent connect https://lab.example.org/annzarro --code K7QF-2MXD
   Otherwise add the endpoint as an MCP server and call its tool pair with the code.
   I will be asked in AnnZarro to allow you. Read https://annzarro.readthedocs.io/agents first.
   ```

   Under it: "This code is not a password. It works once, and you still have to allow the agent here."
4. **Activity.** Newest first, filtered by agent: "14:02 Claude Code proposed 'Composition by sample' · you
   accepted", "14:05 … asked for the dataset's structure", "14:09 … proposal refused: unknown key". **Show all**
   pages back through the log.
5. Foot: **Pause all agents** (proposals are refused with "paused by the user" until resumed) and **Revoke all**.

Text that an agent wrote (name, description, reason, guide steps) is always set as text, in a framed block labelled
with the agent's name, in a style no AnnZarro message uses, with no links and no markup.

## Surface

### MCP tools (`POST /mcp`, JSON-RPC, bearer token)

Implemented as plain request and response in Flask (the stateless JSON mode of MCP's Streamable HTTP), so no new
dependency and no second server process.

| Tool | Does | Needs |
|---|---|---|
| `pair` | exchange a code (only tool without a grant) | a code |
| `whoami` | the grant: user, datasets, level, limits, paused | any grant |
| `describe_dataset` | `store describe`, `--stats` under its budget | allowed, dataset in scope |
| `panel_schema`, `list_controls` | the two generated files | allowed |
| `list_panel_sets` | the sets the user can see for the dataset (names, panels) | allowed |
| `check_panel_set` | tiers 0 to 2, and the rendering where it is on | allowed |
| `get_view` | the user's current view and panel states | the user's tick |
| `propose_view`, `propose_guide` | store a proposal | allowed, not paused |
| `get_proposal`, `wait_for_decision` (at most 25 s), `withdraw_proposal` | its state, the user's decision, the page's inspect result | own proposals only |

### HTTP routes for the agent side

`POST /api/v1/agent/pair` (code and name in, token out, once). Nothing else: the CLI speaks to `/mcp` too.

### HTTP routes for the page (session cookie and `X-AnnZarro-CSRF`; a bearer token is refused)

| Route | Does |
|---|---|
| `GET /api/v1/agent/state` | agents, pending proposals, last activity, policy; ETag |
| `POST /api/v1/agent/pairing`, `DELETE …` | make or void a code |
| `POST /api/v1/agent/grants/<id>/allow \| deny \| revoke \| level \| pause` | the user's decisions on an agent |
| `GET /api/v1/agent/proposals/<id>`, `GET …/image` | the document, findings, hash; the rendering |
| `POST /api/v1/agent/proposals/<id>/accept \| decline \| result` | the decision; the page's inspect result |
| `PUT /api/v1/agent/view` | the page's current view, only while a grant has the tick |
| `GET /api/v1/agent/activity` | the user's own records |

Admin: the grants of all users on the Users page (revoke only), and the settings `agent.connections`,
`agent.render`, `agent.max_level`, declared in the policy registry so that Settings and its tests pick them up.

### What a token reaches

Only `/mcp`. Every other route refuses it: the data routes (`/data/*`: no values, no cell or gene names beyond what
`describe_dataset` gives), `/sessions/*`, `/dataset/panel-sets/*`, `/admin/*`, `/cache/*`, `/status`, the page
routes above. The agent blueprint ignores cookies; the rest of the app ignores bearer tokens. A test walks the URL
map and asserts both directions for every route.

## Security model

| Threat | Mitigation | Residual risk |
|---|---|---|
| Dataset text (column names, labels, README, stored set titles) instructs the agent | only in value positions, cut to 100 characters, control characters removed; free text only on request; tool results state which fields are dataset data; an instructed agent can still only propose | an agent may be talked into a misleading proposal; the user's review is the stop |
| Proposal text deceives the user (fake warnings, "click Allow", look-alike UI) | plain text, capped, framed and attributed, no links or markup; server findings are shown outside the frame in AnnZarro's own style; the diff is computed by the page, not described by the agent | social engineering by a plausible description; mitigated by the diff and the image, not removed |
| A guide walks the user into a harmful action | inert targets (agent panel, dialogs, consent, save, sign-in, admin); the user clicks; AnnZarro is read-only apart from panel sets | a guide can still lead to harmless but unwanted changes; one Undo each |
| Forged proposal | proposals are created only with a valid token; ids are random and server-made; the page fetches by id from its own origin and checks the hash | none known beyond token theft |
| Replayed proposal or decision | single-use state machine with compare-and-swap; 30-minute expiry; decisions need the session's CSRF token | none known |
| CSRF on the page routes | the existing check (`csrf.py`): token header, `Origin`, `Sec-Fetch-Site` | as for every other POST |
| A web page calls `/mcp` from the user's browser (including DNS rebinding on loopback) | bearer only, cookies ignored; a request carrying `Origin` or `Sec-Fetch-Site` is refused; `Host` must be the server's own; no CORS headers | none known |
| Token theft (disk, logs, proxy) | hashed at rest; never in an address or a log line; header only; refused over plain HTTP except on loopback; idle and absolute expiry; last use and address shown; one-click revoke; narrow reach (cannot read values, cannot decide) | a thief can read structure and renderings of the scoped datasets and send proposals until revoked |
| Pairing code leak or guessing | 80 bits, of which 40 behind a slow hash at 10 tries a minute for the code; 10 minutes, one use (amended 2026-12-13, M2-CONTRACT 3j; before: 40 bits, voided after 5 failures, attempts limited per address, see Q21); the grant is useless until the user allows it and sees the name and address | a user who allows an agent they did not start |
| Scope creep | scope and level are changed only by page routes; no tool grants, widens or saves; the admin's cap; levels above Ask end with the tab | a user who sets a high level and forgets; shown on the button |
| Denial of service | per agent: 6 proposals a minute, one pending per dataset, 1 MiB documents, describe statistics under a time budget, one render lane with an hourly quota; per user: 5 agents; the store is bounded; the poll is a `stat` | a paired agent can still be a nuisance; Pause and Revoke |
| Rendering runs a browser on the server | off by default on servers; the run's private profile, sandbox on, no network but the run's own server (as `export`); documents are cleaned first | a browser vulnerability reachable through a crafted set; why it stays opt-in |
| A view uploaded to the server | only with the user's tick, only while the grant is active, kept in memory with the proposal store's limits, never logged | the server operator can see that view |
| Repudiation, forensics | every pairing, decision, level change, proposal (id, hash, description, outcome) and automatic application is a record in the hash-chained audit log (`admin/audit.py`), `via: "agent:<grant id>"`; the user reads their own records in the panel, an admin all | as the audit log's own limits |

## Deployments

| | Desktop app | Local server (`annzarro start`, loopback) | Shared server with login | Public site, or any server without login beyond loopback |
|---|---|---|---|---|
| Agent connections | available; nothing answers until the first code is made | off until `agent.connections: on` or `--agents` | off until an admin turns it on | cannot be turned on |
| Who is the user | the person at the computer | the same | the signed-in user | nobody: every visitor is the same anonymous user, so a proposal would reach strangers |
| Rendering | on | on | off unless the admin sets it | not applicable |
| Highest level | the user's choice | the user's choice | admin's cap, default Ask | not applicable |

**The desktop app differs in four ways.** It never says "server": the texts read "AnnZarro on this computer". Its
address changes with each start, so it writes `~/.annzarro/agent-endpoint.json` (readable by the user only) and
`annzarro agent connect --app --code CODE` finds it; the Connect text gives that command instead of an address. It
has no sign-in, so the page routes rest on the `Origin` check alone, as its other POSTs do. It is also reachable
from the menu: **File ▸ Agents…**.

## Phasing

| Release | Piece | Agent-days |
|---|---|---|
| **0.9.2** | A to F of the original design (schema, check, describe, render and inspect, link/save/open, docs) | 14 |
| | `annzarro.agent` functions shaped as the future tools; `description` and `reason` in the document format | (in A to F) |
| | `utils/view-diff.js` and "what will change" on the **Open link…** and Load cards | 2 |
| | Policy keys declared, off, with nothing behind them; the route-reach test skeleton | 1 |
| | **Total** | **17** |
| **0.9.3** | Grants, tokens, pairing, `/mcp` with the read and propose tools, proposal store, limits | 5 |
| | Page: polling, the Agents button and panel, Allow dialog, Connect text | 5 |
| | Preview: card with diff, Preview bar with Keep and Discard, one undo step | 2.5 |
| | `annzarro agent connect`, `annzarro mcp --connect` (the stdio bridge), desktop endpoint file and menu | 2 |
| | Audit records and the activity view; admin's list and settings | 1.5 |
| | Security tests (route reach both ways, replay, CSRF, rebinding, limits), a red-team pass by a separate agent, `/security-review` | 3 |
| | **Total** | **19** |
| **0.9.4** | Levels above Ask, with the admin cap | 2 |
| | Server-side rendering lane and quota | 3 |
| | Accessibility layer of decision 20 with `controls.json` | 4 |
| | Guides | 5 |
| | **Total** | **14** |
| Later | OAuth 2.1 for hosted MCP clients (4); "do it for me" in guides, as decision 20's actions (5); WebMCP when its API is stable (4) | |

0.9.3 should not ship before the red-team pass is clean. If 0.9.3 must be smaller, move the desktop pieces and the
`pair` tool to 0.9.4; do not move the security tests.

## Open questions for the operator

1. **Hold the channel for 0.9.3 and ship 0.9.2 with the tools and foundations?** Recommended: yes.
2. **Is polling acceptable as the "push"** (2 seconds while an agent is active)? Recommended: yes; long poll only
   if measured too slow.
3. **Two confirmations for pairing** (make a code, then allow the agent that used it)? Recommended: yes. One click
   more, and a leaked code is harmless.
4. **Agents get structure and statistics but no data values, and renderings only where rendering is on.**
   Recommended: yes for 0.9.3. A "read values" scope can be added when someone needs it.
5. **Uploading the current view for `get_view`, behind a tick that is off by default?** Recommended: yes. Without it
   an agent proposes blind; with it on by default the server would see every view.
6. **No save tool: the user saves an accepted view themselves.** Recommended: yes.
7. **Server-side rendering off by default on shared servers**, with the user's page as the renderer? Recommended:
   yes.
8. **Levels above Ask end with the tab, and servers default to a cap of Ask.** Recommended: yes.
9. **No agent connections without login beyond loopback, with no setting to override.** Recommended: yes.
10. **Guides wait for the accessibility layer (0.9.4) and never click in their first version.** Recommended: yes.
11. **The button's name**: **Agents**. Alternative: **Assistants**. Recommended: Agents, with the icon alone on
    narrow windows.
12. **Token lifetime**: 30 days, 7 unused. Recommended as stated; an admin setting can shorten it.
