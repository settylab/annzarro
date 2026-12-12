# Re-review of lane M2-core (`nexus/v0100-m2-core` at 1a05a52a)

Fresh independent reviewer (HANDOVER 9a), 2026-12-12. Scope: the lane's own changes since the first review at 1334c7b8
(`git log --first-parent 1334c7b8..1a05a52a`: f53822c8, 9daf7fdf, ab4b1ac8, b8e4333c, a2b4dde5, 846011d2, b8395890, 640be577,
68b5724f, c47bcaf1) and `git diff 1334c7b8 1a05a52a -- annzarro/server annzarro/cli* annzarro/tests/server`, against
amendments 1, 2, 4, 5 and M2-CONTRACT 1 to 5, 3a to 3e. No code changed.

**Verdict: mergeable.** 0 high, 0 medium, 6 low. Every finding of the first review is fixed and reproduced fixed (M1, M2, L1 to
L8). The new security code holds when attacked: the Host rule behind a proxy compares only what `ProxyFix` took, the shared limits
and the wait bounds held under real multi-process races, the opening file is 0600 from its first byte and carries no key into any
argv or log, `view_held` is in the `ETag`, and every tool that names a dataset checks it at every call. The six lows are edge
cases and test gaps; none opens a token, key, grant or dataset to anyone who should not have it. L-A and L-B are the two worth
fixing before 0.10.0.

## Evidence run

| What | Where | Result |
|---|---|---|
| Agent and reach suites (`test_agent_{grants,guards,limits,mcp,owner,prove}`, `test_agents_off_means_absent`, `test_route_reach`, `test_site`) | Slurm 13977996, `gate.sbatch … pytest`, sha 1a05a52a | 735 passed, 1 skipped |
| `npm run lint` + node suites | Slurm 13977997, `gate.sbatch … node` | 178 warnings (cap 178, held), 5730 of 5730 pass |
| Same agent files, single runs | `git archive 1a05a52a` copy, `ulimit -v 8G`, `timeout 300` | owner 63+1s, limits 18, mcp 217, guards 81, grants 177, prove 53: all pass |
| My mutants (table at the end) | a second archive copy, one mutant at a time, named files with `-x` | 24 of 25 killed; `on_exit_pid_dropped` survives (L-F) |
| Wait bounds with real processes | `repro_wait.py` (below): 5 rounds of 8 processes racing for room 2; 6 processes of one user | exactly 2 given every round; one user: exactly 2 |
| L1 with a simulated gunicorn master and forked worker | `repro_l1.py` | `stop_run()` without pid leaves the file (old bug); `stop_run(pid=server.pid)` removes it; no `SERVER_SOFTWARE` → `under_gunicorn()` false |
| L-A, L-C | scratch pytest on the suite's `world` fixture (both worlds) | reproduced, output quoted at each finding |

## First review's findings: all fixed

| Finding | Fix at 1a05a52a | Reproduced |
|---|---|---|
| M1 key in the log | `server.py:open_in_browser` logs the plain address; errors log the type only; 3e's opening file means the key is in no argv either | `test_the_browser_is_given_a_file_and_never_the_key` asserts both; my `open_url_direct` mutant killed |
| M2 `get_view` without the dataset | `tools.py:229-243` answers "not sent" unless the view's `dataset_path` is in the grant; `page_routes.py:195-197` refuses `PUT view` for a dataset no seeing grant holds | tests at `test_agent_mcp.py:748-778`; `get_view_scope_off` killed, `put_view_scope_off` killed |
| L1 master `on_exit` | `stop_run(..., pid=server.pid)` (`gunicorn_config.py:113`) | `repro_l1.py`: fixed. **No test reaches it** (`on_exit_pid_dropped` survives): see L-F |
| L2 refusals free and logged every time | `_dataset` spends before resolving; `_log_refused` once a minute per grant and name | `refused_log_every` killed, `resolve_before_spend` killed; but see L-C (bad arguments) |
| L3 decoy per process | `prove._decoy_key` from `run/prove-decoy.key`, 0600, O_EXCL | `decoy_per_process` killed |
| L4 `local/hello` unlimited | 30 a minute per address, shared | `hello_limit_off` killed |
| L5 admin routes take a bearer | `_no_bearer()` on both views | `admin_bearer_off` killed |
| L6 dead code | removed | read |
| L7 `pair` text | "no token is returned" | read |
| L8 purpose untested | `test_agent_grants.py:619` sends an unlock proof to `local/connect` | `purpose_ignored` survives `test_agent_owner.py` alone (its test only checks the `/unlock` direction) but is killed by `test_agent_grants.py::test_local_connect_…_bound_to_its_purpose`: fixed |

## Low

**L-A. A refused `PUT view` leaves the previous view served as current.** `page_routes.py:195-198` refuses a view of a dataset
no seeing grant holds and keeps whatever was held. Scenario: grant of `a.zarr` with the tick; the page uploads a view of a; the
user opens b (no grant); the upload is `409`; `get_view` keeps answering a's view, and `state.view_held` stays true, so nothing
tells the page or the agent that the user has moved. Reproduced in both worlds:
`STALE get_view after move: {'dataset_path': 'a.zarr', 'focus': 'old-a', 'subset': None}` / `view_held after move: True`.
No scope leak (a is the grant's), but an agent told "this is what the user sees" acts on a view the user left, for up to 30
minutes. Fix: on that refusal `views.drop(config, user)` before the `409` (then `view_held` is false and `get_view` says not
sent). Page lane: treat `409 no_view_grant` as "nothing to send until the view changes", or 3e item 3's resend rule sends once per
poll answer while the user stays on b. Test: the scenario above gives `view: null` and `view_held: false`.

**L-B. `wait_room` overstates the room where the worker or thread count is the program's own default.** `limits.py:113-120` reads
`config["workers"]` and `config["threads"]`; the schema defaults are not put into the config (`ConfigManager().load_config()` gives
`workers: None, threads: None`), so the computed number differs from what serves. Cases: (a) gunicorn with `server.threads: 1`
and `workers` unset: gunicorn runs `min(2·cpu+1, 4)` = 4 workers × 1 thread, `wait_room` sees workers 0 and answers 4: every
thread may wait; (b) `annzarro start` (waitress, one process) with a site file that sets `workers: 4, threads: 4` for `serve`:
waitress runs 4 threads and `wait_room` answers 4 × 4 // 4 = 4: every thread. Two users with two allowed grants each then hold
the whole server for 25 s at a time, which 3d exists to prevent. Needs an unusual setting, hence low. Fix: compute from what
serves: gunicorn's resolved `workers`/`threads` (the master can put them in the run directory, or `gunicorn_config` can write
them back into `_annzarro` before workers load the app), and for waitress `workers = 1`, `threads = threads or WAITRESS_THREADS`.
Test: `wait_room` for waitress with threads 4 is 1; for gunicorn threads 1 and workers unset is 1.

**L-C. A call with a malformed `dataset` (or unknown keys) spends nothing.** `tools.py:92-97`: `bad_arguments` and `_only`'s
refusal are raised before `_spend`; also `get_view` without the tick (`tools.py:232`). 3c item 2: "a refused … call spends
too". Reproduced: 20 `describe_dataset {"dataset": 7}` calls, then a real call is still served. These refusals write nothing and
reveal nothing (the bearer's touch is throttled by `TOUCH_S`), so it is CPU only. Fix: `_spend` first in `_dataset` and in
`get_view` (after `_need_allowed`), or in `call()` for every grant-holding call with each tool's cost.

**L-D. `end_wait` removes whichever mark the grant has, a newer wait's included.** `limits.py:159-167` pops `waiting[grant]`
unconditionally. Reproduced with the clock injected: A takes the mark, overruns 30 s, B (same grant) is `given`, A ends and pops
B's mark, C is `given` while B still waits: two waits of one grant, and the user and server counts are one short. Needs a wait
longer than `WAIT_MARK_S` (25 s of waiting plus slow store reads), hence low. Fix: store a random token in the mark, return it
from `begin_wait`, and pop only when it matches.

**L-E. With login on under gunicorn nothing removes the run directory's per-start files at a clean stop.** Workers register
`stop_views` at exit only when `owner_pid() == os.getpid()` (`owner.py:226`), which is never true in a worker, and the master's
`on_exit` runs `stop_run` only with login off (`gunicorn_config.py:112`). So in the multi-user deployment the kept views,
`limits.json` and `prove-decoy.key` stay on disk after a clean stop (0600 in the 0700 run directory; the next start clears them).
3c: "the file is 0600, absent after a clean stop"; C5: views dropped at stop. The first review's "dropped at stop" missed this
path; the limits file and decoy key are new instances of it. Fix: in `on_exit`, call `owner.stop_views(_annzarro)` whenever agents
are on (and `stop_run` as now only with login off). Test: the `on_exit` hook with a fake arbiter (see L-F) and login on leaves no
`views/`, `limits.json` or `prove-decoy.key`.

**L-F. Test gap: nothing reaches `gunicorn_config.on_exit`.** Mutant `on_exit_pid_dropped` (the L1 fix reverted) survives.
L1 is fixed in the code (my `repro_l1.py`) but would come back silently. Add a test that imports `gunicorn_config` with an agents-on,
login-off config, writes a run file as a worker would (pid = a fake master pid), calls `on_exit(SimpleNamespace(pid=<that pid>))`,
and asserts the run file and token file are gone; extend it for L-E.

## Nits

- `server.py:61-65` `_retract_key` clears every unlock key, also one `annzarro agent unlock` made in the same 1.5 s. Pop only the
  key `unlock_file` made (return it with the path).
- `tools.py:357-358`: a wait mark that cannot be written answers "Too many calls this minute", which is not what happened. Answer
  the unwaited status instead (the `busy` path): the agent gets its status and no wrong reason.
- `limits.clear` unlinks `limits.json.lock` (`limits.py:170-177`); a worker that already holds that lock while a second worker
  of the same start runs the "first start" branch (both read no mark) would then share the lock with a process that opened a
  fresh lock file. Window: the first moments of a start. Do not remove the `.lock` file; it holds nothing.
- `prove._decoy_key`: a worker that reads the decoy file between another's `O_EXCL` create and its write gets `b''` and falls
  back to its own process secret for that one answer. Write to a temporary name and `os.link` it into place, as `instance_id` does.

## Checked and holding (as an attacker)

- **X-Forwarded-Host only under a declared proxy.** With `proxy_count` 0 `ProxyFix` is not installed, so `request.host` is the
  `Host` header and `X-Forwarded-Host` is never read; any `X-Forwarded-*` with no declared proxy also fails
  `_transport_ok` over plain HTTP. With `proxy_count` n, `ProxyFix(x_host=n)` takes the n-th value from the right, so
  `X-Forwarded-Host: evil, public` passes and `public, evil` is refused (tested); fewer values than n leave the `Host` header.
  The old last line (`presence admits`) is killed by `host_old_rule`. `hello` says `unknown_host` after `insecure`; `reach.host_known`
  is the same function. The `state` `ETag` does not include the host, but each host is its own URL in a browser cache: no finding.
- **Shared limits.** One locked step (thread lock + `flock` on `limits.json.lock`, `O_NOFOLLOW`); the in-memory front counts
  every try, so a flood costs at most limit × workers writes; IPv6 by /64; 2,000 keys; future stamps dropped beyond one window
  (`future_stamp_kept` killed); an unwritable file refuses (`unavailable_passes` killed);
  `take_memory_only` killed.
- **Wait bounds under concurrency.** Real processes (`multiprocessing`, one state directory, room 2): 5 rounds of 8 racers, each
  round exactly 2 `given`; 6 racing grants of one user: exactly 2. A finished request is answered before any mark
  (`final_takes_mark` killed); no room answers the status with `next`, not an error (`busy_is_error` killed);
  the unwaited answer spent the tool limit already in `_drawing`. Server and user bounds each killed by a test.
- **The opening file.** `os.open(O_WRONLY|O_CREAT|O_EXCL, 0o600)` in the 0700 run directory, which is ownership- and
  mode-checked before use: no moment exists where another user can open it, and `O_EXCL` refuses a planted file or symlink. The
  name is 64 random bits and is not secret; only `file://<run>/open-<hex>.html` reaches `webbrowser.open` (argv), the log line
  has no fragment, the page is fixed HTML with `no-referrer`, refresh and one link, address escaped, no script. Removed when any
  key is spent (`open_kept_after_exchange` killed), swept after 5 minutes by any key exchange and by a timer
  (`open_kept_after_ttl` killed), at stop and at start; a failed write or a browser that does not open drops file
  and key and says the sentence. Mode mutant `open_mode_0644` killed.
- **`under_gunicorn`.** gunicorn 27.0.1's `Arbiter.__init__` sets `SERVER_SOFTWARE=gunicorn/27.0.1` (arbiter.py:54) before it
  loads or forks, and workers inherit it; a plain start never builds an Arbiter. `no_server_software_marker`
  killed.
- **`view_held`.** `views.held` = the 30-minute `views.get`, in both `state` and its `ETag` (`view_held_not_in_etag`
  killed); it is about the caller's own user only.
- **Dataset in the grant at every call.** `describe_dataset`, `list_panel_sets`, `check_panel_set` through `_dataset`; `render`
  through `_in_scope` before the drawing lane (`render_in_scope_off` killed); `get_view` through the view's dataset.
  `get_render`, `wait_for_render` and `cancel_render` name a request id, and the dataset check of a request is the drawing lane's
  (`render_tools` is not in this tree): the drawing review must confirm it, including "the user can still read it".

## My mutants

Each changed one guard in a scratch copy (`git archive 1a05a52a`), ran the named files with `-x`, and was restored. The
unmodified copy passes every file (table above), so a failure means the mutant was caught.

| Mutant | Change | Result | First failing test |
|---|---|---|---|
| purpose_ignored | client proof MAC always over `unlock` | killed | FAILED test_agent_grants.py::test_local_connect_makes_a_pending_grant_of_the_owner_and_is_bound_to_its_purpose (survives test_agent_owner.py alone) |
| host_old_rule | `host_known`'s old last line (X-Forwarded-Host present admits) | killed | test_agent_guards.py::test_agent_route_knows_the_configured_name_the_machine_the_public_url_and_a_declared_proxys_forwarded_host |
| take_memory_only | tool `take` counts in memory only | killed | test_agent_limits.py::test_six_calls_in_one_worker_and_the_seventh_in_another_is_refused |
| wait_user_bound_off | no bound of 2 waits per user | killed | test_agent_limits.py::test_one_user_with_three_grants_waits_twice_and_another_user_is_still_given_room |
| wait_server_bound_off | no bound of the server's room | killed | test_agent_limits.py::test_with_room_for_two_two_users_wait_and_a_third_users_wait_is_busy_and_leaves_no_mark |
| get_view_scope_off | `get_view` returns a view of any dataset | killed | test_agent_mcp.py::test_a_view_of_a_dataset_the_grant_does_not_hold_is_not_returned[login] |
| put_view_scope_off | `PUT view` keeps a view of any dataset | killed | test_agent_mcp.py::test_a_view_of_a_dataset_the_grant_does_not_hold_is_not_returned[login] |
| view_held_not_in_etag | `view_held` left out of the `ETag` | killed | test_agent_grants.py::test_view_held_follows_the_upload_the_30_minutes_the_tick_pause_all_and_lock_and_changes_the_etag_each_time[login] |
| open_mode_0644 | opening file 0644 | killed | test_agent_owner.py::test_the_browser_is_given_a_file_and_never_the_key |
| open_kept_after_exchange | file kept after the key is spent | killed | test_agent_owner.py::test_the_browser_is_given_a_file_and_never_the_key |
| open_kept_after_ttl | no sweep of files older than 5 minutes | killed | test_agent_owner.py::test_the_file_is_gone_after_its_five_minutes |
| open_url_direct | browser given `url#owner=<key>` directly | killed | test_agent_owner.py::test_the_browser_is_given_a_file_and_never_the_key |
| render_in_scope_off | `render` skips the dataset check before the lane | killed | test_agent_mcp.py::test_render_checks_the_dataset_is_the_grants_at_every_call_before_the_lane_is_asked[login] |
| no_server_software_marker | `under_gunicorn` without `SERVER_SOFTWARE` | killed | test_agent_owner.py::test_a_process_that_merely_imported_gunicorn_is_not_a_gunicorn_server |
| admin_bearer_off | admin routes accept a bearer | killed | test_agent_prove.py::test_the_administrator_routes_refuse_a_bearer_header_even_from_a_signed_in_administrator |
| refused_log_every | every out-of-scope call logged | killed | test_agent_limits.py::test_fifty_out_of_scope_calls_leave_one_record_and_the_seventh_is_rate_limited |
| resolve_before_spend | dataset resolved before the limit is taken | killed | test_agent_limits.py::test_fifty_out_of_scope_calls_leave_one_record_and_the_seventh_is_rate_limited |
| hello_limit_off | `local/hello` unlimited | killed | test_agent_limits.py::test_the_31st_prove_and_the_31st_local_hello_are_refused_whichever_worker_takes_them |
| decoy_per_process | decoy secret per process | killed | test_agent_limits.py::test_the_decoy_is_the_same_in_every_worker_and_changes_at_a_restart |
| future_stamp_kept | stamps from the future kept | killed | test_agent_limits.py::test_a_stamp_from_the_future_does_not_refuse |
| on_exit_pid_dropped | `on_exit` without `pid=server.pid` (L1 reverted) | **SURVIVED** | 86 passed, 1 skipped in 23.86s |
| busy_is_error | no-room wait raises 429 | killed | test_agent_mcp.py::test_a_wait_with_no_room_answers_at_once_with_the_status_and_next_and_takes_no_mark[login] |
| final_takes_mark | finished request takes a mark | killed | test_agent_mcp.py::test_a_finished_request_is_answered_before_any_mark_is_taken[login] |
| unavailable_passes | an unwritable count passes the call | killed | test_agent_limits.py::test_a_count_that_cannot_be_written_refuses_the_request |
| stop_clears_nothing | `stop_views` leaves limits, decoy and opening files | killed | test_agent_limits.py::test_the_decoy_is_the_same_in_every_worker_and_changes_at_a_restart |

Scripts (repro_wait.py, repro_l1.py, mutants.py, run.sh): `reviews/M2-core-2-scripts/`; run with `PYTHONPATH=<archive copy>` from that copy. The L-A/L-C scratch test used the `world` fixture of `test_agent_mcp.py` and is quoted at each finding.
