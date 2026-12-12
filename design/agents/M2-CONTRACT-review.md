# Review of M2-CONTRACT.md (design agent takes ownership)

Fable design agent, 2026-12-11. Read against amendments 1 to 4, HANDOVER 9a and 9b, `design-0100-filter-intent.md`,
and the lanes' trees as they stood that evening (named files only; nothing was run). **CHANGE**: lanes must adapt.
**NOTE**: the contract now says what the design means or what a lane already built; no lane has to move.

From this commit on the contract is a design document: the design agent changes it, lanes build to it, and a lane
that finds the code disagreeing with it stops and reports (9a).

## CHANGE

| # | Section | Was | Now | Why |
|---|---|---|---|---|
| C1 | 4, 5 | the bare `pair` tool returns `{"token", …}` in the tool result, with a note telling the agent to send it as a header | the tool result never holds a token. At `initialize` the server answers with a header `Mcp-Session-Id: azmcp_` + 32 random bytes (base64url), not stored. `pair` binds the pending grant to the SHA-256 of the session id the request carries. `agent_guard` accepts `Authorization: Bearer azagt_…`, or, without one, an `Mcp-Session-Id` bound to a live grant. `DELETE /mcp` with the header ends the grant; 12 hours at most. If the lane cannot fit this, the `pair` tool leaves M2 (amendment 1 allows it) and the Connect prompt drops its "Without the annzarro package" line | amendment 1: all three ways "keep the token out of the conversation", and the grant "is bound to that MCP session". A tool result is the conversation, and a model cannot set its client's headers, so the path as built both leaks the token and does not work |
| C2 | 2 | any `Authorization` header on a page or open route: `403 bearer_not_accepted` | refused only when the scheme is `Bearer` | a proxy in front that uses HTTP Basic sends `Authorization: Basic …` on every request; the Agents panel would be dead on such sites |
| C3 | 2 | `Host` must be the configured host, `agent.public_url`'s host, or a loopback name when bound to loopback; refusal reads `browser_request` | accepted hosts, the port never compared: a loopback name; **any IP literal**; the configured host when it is a name; the machine's own name and fully qualified name; `agent.public_url`'s host; with a declared proxy (`server.proxy_count` above 0) the forwarded host. Refusal is `403 {"error": "unknown_host"}`, and `agent check` says "This AnnZarro does not know the name `<host>`. Ask the administrator to set `agent.public_url`." | the check exists against DNS rebinding, which needs a name the attacker controls; an IP literal cannot be one. As written, a server on every address reached by its lab name or address (amendment 2's "private network" row) is refused, with a message that names the wrong cause |
| C4 | 2, 3 | the transport rule reads `is_secure or remote is loopback`, on `pair` and tokens only | (a) a request that carries `Forwarded` or any `X-Forwarded-*` header while `server.proxy_count` is 0 is **not** loopback for this rule; (b) the rule also covers `POST owner`, `local/*` and every page route that proves itself with the owner header | (a) an undeclared proxy on the server's machine makes every remote client look like loopback, plain HTTP included; (b) the owner token is stronger than an agent token (it can Allow), and amendment 4 keeps "no token over plain HTTP from another machine" |
| C5 | 3a | the uploaded view is "kept in memory" | kept in `<state_dir>/run/view-<first 16 hex of SHA-256(user)>.json`, 0600, through `atomic_store`; at most 1 MiB; dropped after 30 minutes, when the tick is cleared, at revoke, at Pause all and with the run directory at start and stop; never logged. The run directory (0700, checked as amendment 4 says) exists whenever agents are on, login on included | the server runs up to 4 worker processes by default. In memory, `get_view` answers from whichever worker it reaches: nothing, or an older view than the user's. An agent that proposes against a stale view is worse than one that proposes blind. Amendment 1's residual risk is restated: "the server operator can see that view; it is on disk for at most 30 minutes" (VALIDATION.md) |
| C6 | 3, 3a | a grant's `images` starts `"off"` at Allow; the three values are not defined | `"ask"` (the default at Allow: each drawing shows the consent card), `"on"` (drawings run unasked, never unseen), `"off"` (the user's choice: requests for this dataset are declined at once, no card). `agent.images` caps it: `off` < `ask` < `on`. Under the cap `ask`, `consent {"always": true}` records the consent and ignores `always`, and the page does not offer the tick | amendment 3: "off; each drawing asks" is one state, the default. With `"off"` as built default, either the card never appears or `"off"` and `"ask"` mean the same |
| C7 | 0, 3a, 5, 7 | no word on the filter | invariant 6 (below), `PUT view` and `get_view` carry `"dormant": <int>`, the stage never reads or writes the intent key, subset findings are warnings and notes. All of `design-0100-filter-intent.md` section 3, M2 table | HANDOVER 9b. The stage point is a bug without it: a same-origin frame shares the tab's `sessionStorage` |
| C8 | 7 | polling: 2 s while a grant was used in the last 5 minutes, 20 s while grants exist, never otherwise | 2 s also while a pairing code is live, while the panel is open and while a drawing of this user is queued or claimed; 20 s also on an unlocked page with login off | with no grant yet the page never asked, so the pending agent that used the code, or `--local`, never appeared |
| C9 | 1, 3, 6 | not in the contract | (a) `POST grants/<id>/scope` also takes `{"see_view": bool}` alone (the row's tick after Allow); (b) administrators: `GET /api/v1/admin/agents` (every user's grants, no token material) and `POST /api/v1/admin/agents/<id>/revoke`, behind the existing admin guard, registered only when agents are on, shown on the Users page; (c) `annzarro start --agents` turns `agent.connections` on for that run | amendment 1: the tick is a control of the row; "the grants of all users on the Users page (revoke only)"; `--agents` in its deployment table. The route names join Q3 |
| C10 | 8 | security lane: "integrator + a separate red-team agent" | each lane merges only after a fresh agent has reviewed its diff against this contract and the amendments; the red-team pass over the whole channel is a separate Fable agent | HANDOVER 9a |

Sections 3a and 4a keep every name and shape they had. C5, C6 and C7 change a default, a storage place and add one
optional integer; nothing is renamed.

## NOTE

1. **Built, now written down** (core and drawing lanes): the run-directory permission check precedes registration, so a
   failed check leaves no agent route (off means absent); codes, wrong-try counts, nonces, unlock keys and owner-token
   hashes live in files under `atomic_store`, never in one worker's memory; a tool's `set` is a document or the name
   of a stored set, never a path, an address or a figure file; `dataset` is a listing name resolved against the grant
   and the user's access **at every call**; a claim is proved by the token `claim` returned (`X-AnnZarro-Claim`);
   render files are served with `nosniff`, a `sandbox` policy and `no-store`.
2. **The stage document with login off.** A frame's own navigation cannot carry `X-AnnZarro-Owner`, so the page fetches
   the document with the header and frames what it got (drawing lane). Kept. To verify there: the framed document's
   base address, its content security policy and its origin are the page's own, and the no-persist test runs in that
   form, not only with a plain `src`.
3. **Off means absent** also covers `<state_dir>/instance-id` and `<state_dir>/agent-renders/`.
4. **`whoami`** answers for any live token, pending and paused included; it is how an agent learns either.
5. **Waiting tools** hold a worker thread for up to 25 s: one wait at a time per grant, a second is `429`.
6. **Several live run files** (two servers of one user): `--local` and `unlock` list them and ask for `--instance` or
   the address; they never pick one.
7. **The Connect prompt's cases** are amendment 2's table as revised by amendment 4 (the `--local` row, "under my
   account / under another account"); no code is made on plain HTTP beyond loopback.
8. **The desktop app** has agents off in M2 (M3 wires its owner header and hidden window). Until then it must not show
   the lock icon.
9. **`--code` on a command line** is visible to other users of a shared machine while the command runs. Accepted: a
   code is one use, 10 minutes, and useless without Allow. The agents page says so.
10. **The two-identity test** of amendment 4 needs `sudo`; where it cannot run it is skipped with its reason and joins
    LAPTOP-QUEUE.md.
11. **Three Cancels pause the agent** is counted by the server (several tabs), not by a page.
12. **A user who is removed or disabled**: their grants are dead at the next call (NOTE 1's per-call check); a grant
    made with login off (the owner) does not survive turning login on.
