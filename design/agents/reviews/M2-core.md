# Review of lane M2-core (`nexus/v0100-m2-core` at 1334c7b8)

Fresh independent reviewer (HANDOVER 9a), 2026-12-11. Read: `git diff caadcf1f..1334c7b8` (annzarro/server/agent/*, create_app
wiring, policy registry, `start --agents`, gunicorn `on_exit`, tests, docs rows) against M2-CONTRACT 0 to 5 (3a, 3b, 4, 4a),
M2-CONTRACT-review C1 to C10, amendments 1, 2, 4 and 5 (Part A). No code changed.

**Verdict: mergeable after M1 and M2 are fixed (both small).** 0 high, 2 medium, 8 low. The core of the channel holds: a token reaches
`/mcp` only, the page never accepts a bearer, `/mcp` drops cookies and refuses any `Origin`/`Sec-Fetch-Site`, the C3 host rule and
the C4 transport rule are as written, the 4a handshake is domain-separated and constant-time, and only hashes of tokens and keys are
stored. The two medium findings are a direct contract violation (the unlock key in the log) and a scope leak in `get_view`.

## Evidence run

| What | Where | Result |
|---|---|---|
| The lane's seven agent test files (`test_agent_{grants,guards,mcp,owner,prove}`, `test_agents_off_means_absent`, `test_route_reach`) | Slurm 13974810, `gate.sbatch … pytest`, sha 1334c7b8 | 590 passed, 1 skipped |
| `npm run lint` + `npm test` | Slurm 13974811, `gate.sbatch … node` | 178 warnings (cap 178, ratchet held), 5633 of 5633 pass |
| My own 18 mutants (table at the end) | local copy (`git archive 1334c7b8`), `ulimit -v 8G`, single files | 17 of 18 killed; `purpose_ignored` survives (L8). Unmutated baseline of the same files: 571 passed, 1 skipped |
| gunicorn master `stop_run` (M3) | script in `$TMPDIR` simulating master and worker pids | run file left behind (output quoted at M3) |

## Medium

**M1. The one-time unlock key is written to the log.** `annzarro/server/server.py:270-273`: `url += unlock_fragment(app.config)`
then `logger.info(f"Opening browser to {url}")`. The code comment on the line above says "no log sees it", amendment 4 says "the
key is in the fragment, so it reaches no log", and the lane's own docs row (`docs/deployment/admin.md`) repeats it.
Scenario: `annzarro start --agents` with login off on a node where the browser does not open (the usual HPC case: the warning
"Failed to open browser automatically" follows) leaves a live 5-minute key in the console and in any log file a detached start
writes; whoever reads that log within 5 minutes exchanges it at `POST owner` and holds an owner token (Allow, view, activity).
Fix: log the URL without the fragment (`logger.info("Opening browser to %s", base_url)`); add a test that captures the log of
`open_browser` and asserts `#owner=` is absent.
*Related, for the design agent (not this lane's defect):* `webbrowser.open(url)` runs `xdg-open <url>` / the browser with the key
in argv, which every local user can read in `/proc/<pid>/cmdline` while the browser starts: exactly amendment 4's adversary
(another user of a shared node) and a race the attacker wins by polling `ps`. The legitimate page then gets `invalid_key`, which
does tell the user. Jupyter met the same problem and opens a 0600 redirect file instead of the tokened URL; that is the obvious
remedy (open `file://<run dir>/open-<random>.html`, 0600, which redirects to `…/#owner=<key>`). Suggest a NOTE in the contract
review and a VALIDATION.md row until it is done.

**M2. `get_view` returns the user's view whatever dataset it shows.** `annzarro/server/agent/tools.py:199-208` checks only the
grant and `see_view`; `views.put/get` keep one view per user (`views.py:26`). Contract 5: "Every tool checks, at every call: …
dataset in the grant"; 3b: a grant covers one dataset for its life. Scenario: the user allows agent A on dataset X with the view
tick, then opens dataset Y (never given to any agent, or given only to agent B). The page uploads the view of Y while A's grant is
active (page condition is "a grant with `see_view` is active", `page_routes.py:185`), and A's `get_view` returns Y's path in
`view`, its subset and the panel states and messages of Y. Two grants with the tick on different datasets likewise see each
other's datasets. Fix: on `get_view`, resolve the view's dataset (`view.dataset_path`, the field the page writes into its address)
with `datasets.in_grant(config, user_name, grant, …)` and answer the "not sent" shape (or `not_in_scope`) when it is not in the
grant; better also refuse `PUT view` for a dataset no seeing grant holds. Tests: a view of Y is not returned to a grant of X;
two grants on two datasets each see only their own.

## Low

**L1. gunicorn: the master's `on_exit` never removes the run file or the owner-token file.** `owner.py:151-154, 234-243`,
`gunicorn_config.py:108-116`. Workers write `pid = os.getppid()` (the master). In the master `under_gunicorn()` is also true
(arbiter loaded, argv[0] is `…/gunicorn/__main__.py` from `serve.gunicorn_argv`), so `owner_pid()` there is the master's *parent*,
`stop_run` sees `current.get("pid") != owner_pid()` and returns. Reproduced: `master owner_pid(): 1830 record pid: 1835 / run file
still there after master stop_run: True`. Effect: after a clean `annzarro serve` stop the run file (secret of a dead server) and
the token-hash file stay, contrary to A4 "removed at stop"; `agent unlock`/`--local` then see a stale run file (NOTE 6 lists them).
The next start overwrites both, so nothing is reachable; hence low. Fix: in `owner_pid()` return `os.getpid()` when this process
*is* the arbiter (e.g. pass the pid from `on_exit(server)`: `server.pid`), or have `stop_run` take the pid to match. Test: call the
`on_exit` hook with a fake arbiter and assert the files are gone (no test reaches `on_exit` today).

**L2. Out-of-scope tool calls bypass the rate limit and each write an activity and an audit record.** `tools.py:49-61` logs and
raises before `limits.take` (`tools.py:142, 171, 187`). Scenario: an allowed agent loops `describe_dataset` with names it was not
given: unlimited calls, each a locked rewrite of `agent-activity.json` plus an audit append. Within minutes it pushes the user's
1,000 activity records out, and rotates the audit log through `.5` (`audit.py:154`), which drops the oldest records of *every*
user: a repudiation tool for amendment 1's "Repudiation, forensics" row. Fix: take the rate limit before resolving the dataset
(count refusals too), and log out-of-scope refusals at most once per grant and dataset per minute.

**L3. `prove`'s decoy key is per process.** `prove.py:25` `_DECOY = secrets.token_bytes(32)` at import. With several workers the
same `(grant, nonce)` for an unknown grant yields different proofs from different workers, while a real grant's is the same
everywhere: two requests with one nonce tell whether a grant id exists, which amendment 5 says the route must not. Grant ids are
64 random bits and say little, hence low. Fix: derive the decoy from a per-start secret every worker shares (e.g. HMAC of the
run-directory secret or a 0600 file made once per start, keyed by `gid`).

**L4. `local/hello` has no rate limit and grows `handshake.json`.** `owner.py:319-328`: each call stores two nonces for 30 s and
rewrites the whole file under its lock. It is reachable from loopback, and over HTTPS from anywhere when login is off (A4's "public
site, login off" column). A flood makes every handshake, unlock and key exchange slow. Fix: `limits.take_address("local:"+addr, 30)`
as `prove` does.

**L5. Admin agent routes do not refuse a bearer header.** `admin_routes.py:20-54`. 3b: they "refuse a bearer token as every page
route does". An admin session request carrying `Authorization: Bearer azagt_…` is served (the session authenticates, the bearer is
ignored, so nothing is reached that the session could not). Test `test_agent_prove.py:187` covers only the signed-out case. Fix:
the same `_bearer_sent()` refusal at the top of both views; extend the test to a signed-in admin.

**L6. Dead code in `start_views`.** `owner.py:217`: `atomic_store.write_json(...) if False else mark.write_text(...)`. The mark is
then written with the umask's mode and chmodded (inside the 0700 run dir, so harmless). Replace with `atomic_store.write_json` or a
plain write.

**L7. The `pair` tool's description says it "Returns a token for later requests"** (`tools.py:223-224`); since C1 it returns none
(and must not). An agent reading the listing will look for one. Reword: "Binds this MCP session (its Mcp-Session-Id) to a pending
grant; the user still has to allow this agent."

**L8. Test gap: nothing checks that a proof is bound to its purpose.** Mutant `purpose_ignored` (in `owner.client_proof_ok`,
`owner.py:339`, the MAC is always computed over `"unlock"`): all 56 tests of `test_agent_owner.py` pass. The code itself is right
(4a puts `unlock`/`connect` in the message). Without the binding, a proof made for `local/unlock` would also open `local/connect`,
which makes a grant. Add a test: a correct `unlock` proof sent to `local/connect` with that server nonce gets `403 bad_proof`, and
the reverse.

## Checked and holding (security, as an attacker)

- **Token reach both ways.** `agent_guard` only on `/mcp` and `pair`; page and open routes refuse `Bearer` (other schemes pass:
  C2); the URL-map walk (`test_route_reach.py:73-117`) asserts every agent rule has exactly one guard and each world refuses the
  other. Cookies are cleared before the view runs (`guard.py:128-134`) and my `cookies_kept` mutant is killed.
- **Browser and rebinding (C3).** Any `Origin` or `Sec-Fetch-Site` → 403 on agent routes; Host allowlist exactly C3; no CORS
  header on any `agent.*` answer (after-request hook first in the list). Proof routes use `csrf.origin_ok`.
- **Transport (C4).** `_transport_ok`: secure, else loopback, and proxy headers with `proxy_count` 0 are not loopback; applied to
  agent routes, proof routes and owner-header page routes. (With a declared proxy the server must not be reachable around it, as
  for every ProxyFix site: a spoofed `X-Forwarded-For` there only hurts the spoofer.)
- **Owner proof (4a).** Secret 64 hex, 0600 in 0700, ownership and mode checked before registration (never repaired); messages are
  `\0`-joined with distinct first fields (`server`/`client`) and a purpose, so neither proof can stand in for the other; server
  nonce spent before the compare (no retry on one nonce, no replay); `hmac.compare_digest`; unlock key 128 bits, hash stored, single
  use (`pop`), 5 minutes, 5 wrong a minute per address; owner tokens hashed, end at Lock, at start, and are capped at 20.
- **Pairing.** 40 bits via `secrets.choice`, 10 minutes, one use, constant-time compare, 10 wrong a minute per address, every live
  code void after 5 wrong (lane decision 7: a nuisance anyone can cause, bounded; accepted).
- **Tokens.** `azagt_` + 32 bytes, SHA-256 only, 30 days / 7 days idle / 12 h for session grants; revoke removes the index entry;
  `files.cached` re-reads a file younger than 2 s, so a revocation is seen by every worker at once.
- **C1 session binding.** Session id unstored, bound by hash at `pair`; never in a tool result; `DELETE /mcp` ends it and drops the
  view; a session grant cannot be used as a bearer and vice versa (formats disjoint).
- **C5 view.** 0600 in the run dir, 1 MiB, 30 min, dropped at untick, revoke, revoke-all, Pause all, Lock, session end, start and
  stop; never logged; `dormant` an int 0..10000. (Scope: M2.)
- **prove (A5).** `K = HMAC(token, "annzarro server proof v1")`, kept instead of the token; same shape for unknown/ended grants
  (but L3); 30 a minute per address (per process, as disclosed).
- **No token material** in `state`, the admin list (`grants.public` omits hash and K), activity texts or audit details.
- **Off means absent.** `register` runs only when on; a failed permission check registers nothing; `on_exit` and admin routes are
  behind the switch.

## The lane's two equivalent mutants

Both are **equivalent, agreed.** `bearer_as_session_grant` (drop `or g.agent_grant.get("session")` on the bearer path): a session
grant's index key is SHA-256 of an `azmcp_` string and a bearer must match `azagt_…`, so no bearer can find one; the only way to
make a session-flagged grant with an `azagt_` token is `grants.create(session=True, secret=None)`, which no caller does.
`session_flag_ignored` (drop the flag check on the session path) is the mirror image. Keep both checks: they are the second layer
if someone later adds a caller of `create(session=True)` without a secret. A one-line unit test on `grants.create` asserting that
combination is refused (or not made) would make the layer testable.

## My mutants

Each one changed one guard in a scratch copy, ran the named test files with `-x`, and was restored. The unmutated copy passes
(571 passed, 1 skipped), so a failure means the mutant was caught.

| Mutant | Change | Result |
|---|---|---|
| expiry_off | handshake `_prune` keeps expired nonces and keys | killed |
| view_ttl_off | `views.get` ignores 30 min | killed |
| idle_off | `grants.live` ignores 7 days idle | killed |
| code_reuse | redeemed code not deleted | killed |
| **purpose_ignored** | client proof MAC always over `"unlock"` | **survived** (L8) |
| host_any | C3 host check off | killed |
| page_transport_off | owner-header page routes skip the transport rule | killed |
| wrong5_off | 5 wrong tries do not void codes | killed |
| key_rate_off | no limit on wrong unlock keys | killed |
| see_view_off | `get_view` without the tick | killed |
| cookies_kept | `agent_guard` keeps cookies | killed |
| put_view_any | `PUT view` without a seeing grant | killed |
| admin_hash | admin row carries `token_hash` | killed |
| lock_noop | Lock does not revoke | killed |
| prove_dead_grant | `prove` answers with K for an ended grant | killed |
| server_nonce_reuse | server nonce not spent | killed |
| session_ttl_30d | session grants live 30 days | killed |
| delete_mcp_noop | `DELETE /mcp` does not end the grant | killed |

## Correctness and multi-worker notes (no finding)

- Run file and views are kept across a gunicorn worker recycle by the master-pid mark; workers starting together agree.
- Tool rate limits and the one-wait rule are per worker (disclosed in `limits.py`); the conservative direction for the agent.
- Design fit: route names `DELETE owner`, `pause-all {"paused"}`, activity `before` are 3b's; settings rows match contract 1.
