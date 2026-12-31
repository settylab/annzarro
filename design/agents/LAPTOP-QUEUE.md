# Laptop and operator queue

One entry per item: commit; what to check and how; expected; why not on the nexus; what depends on it.
Status: open | done | failed (notes) | changed | waived | decided.

LQ1 and LQ3 are **host-only baselines on the nexus**: they pass elsewhere, and the nexus keeps treating them as known there.
LQ2 was listed with them until the macOS runner failed it too; it was not host-only (see its entry).
What a GitHub runner can check is now a job of the full suite (`full-suite.yml`, `design/agents/CI.md`), which gates the tag.

## LQ1 (done, host-only on the nexus) Bundle gzip budget: host-sensitive on the nexus
- Commit: 687ad2ce (baseline) and every later commit.
- Check: `python -m pytest annzarro/tests/static/test_bundle_size.py` with a Python whose zlib is stock zlib (CI's,
  macOS python.org or Homebrew); expect pass.
- Nexus result: `test_bundle_within_budget` / `test_bundle_stays_within_its_size_budget` fail with
  "plotly-2.35.3-annzarro.min.js: 741,687 gzip, budget 740,000". The nexus Python (Homebrew 3.13) links zlib-ng
  (`zlib.ZLIB_VERSION` = `1.3.1.zlib-ng`), which compresses differently; the same file under stock zlib 1.2.11 gives
  738,721 bytes (passes). No code change made; the test is untouched.
- Why not here: no stock-zlib Python 3.11+ on the nexus host.
- Depends on it: nothing; the nexus treats this one failure as known at every gate.
- **Laptop result (8cdfa3e4):** stock zlib 1.2.12, `test_bundle_size.py` 2 passed. The failure comes from zlib-ng on the
  nexus only.
- **CI:** job `stock-zlib` ("bundle gzip budget under stock zlib"), which fails if its Python links zlib-ng.

## LQ2 (done, fixed; was not host-only) `test_rapid_settle` [large-three_plots_in_turn] fails 5/5 on the nexus at baseline
- Commit: 687ad2ce (baseline, = v0.9.1 + design files); not touched by the agent work.
- Check: `ANNZARRO_REQUIRE_BROWSER=1 python -m pytest annzarro/tests/browser/test_rapid_settle.py -k large-three_plots_in_turn`
  on macOS (and, if possible, the CI runner); expect 2 passed.
- Nexus result: `test_settle` and `test_plot_draws_once` [large-three_plots_in_turn] fail with
  "P1: 4 requests in flight, 3 of them needed by the final view", in both baseline full suites and in 5 of 5 repeats
  (Slurm 13969248). Chromium 156 headless shell, SwiftShader WebGL, Linux, glibc-2.39 userland via patchelf.
- Why not here: the test reads no clock, so a host-only failure points at the browser build or environment, which
  only a second machine can separate. If it also fails on macOS it is a 0.9.1 defect (P1: a request not needed by the
  final view is left in flight) and becomes a work item.
- Depends on it: nothing in M1; the nexus treated these two ids as known failures at every gate until the fix below.
- **Laptop result (8cdfa3e4):** 2 passed in each of 3 runs on macOS. Not a 0.9.1 defect.
- **CI:** job `macos-queued` runs the two ids on macOS; the browser shards already run them on Ubuntu.
- **Cause (PR 227 CI):** timing, so it showed on slow machines. (a) The test counted the name-index prewarm, which the
  page sends 5 s after a large draw, as a panel's request (the trace already left it out). (b) The test read the page's
  count and its trace in two steps. (c) Page defect: an earlier leave's grace timer cancelled a shared read early and it
  was fetched again. All three fixed; the two ids are no longer known failures.

## LQ3 (done, host-only on the nexus) Listing-signature tests: coarse file timestamps on the nexus kernel
- Commit: 687ad2ce (baseline); not touched by the agent work.
- Check: `python -m pytest annzarro/tests/server/test_dataset_listing_consolidated.py::test_an_in_place_rewrite_of_zmetadata_changes_the_listing_signature annzarro/tests/server/test_admin_audit.py::test_verify_cached_follows_changes`
  five times on macOS; expect 5 of 5 passes.
- Nexus result: fail intermittently at baseline (repeat 5, Slurm 13969281: `test_verify_cached_follows_changes` failed
  in 4 runs, the `.zmetadata` test in 3 runs). The failing signature shows the rewritten file with the same size and the
  same nanosecond mtime as before: Linux 5.4 stamps files with a coarse (per-tick) clock, so a same-size rewrite within
  one tick is invisible to an mtime-based signature. Newer kernels (multigrain timestamps) and APFS do not do this.
- Also (2026-12-13): `annzarro/tests/core/test_store_confine.py::test_a_file_rewritten_in_place_with_its_times_put_back_is_scanned_again`,
  from main `5a620ea1` (the ctime rescan). It fails in full parallel runs here: main alone (Slurm 14013589), and the 0.10
  merges `8fd3909a` (14013045) and `f70c0d17` (14013047). It passes alone: 10 of 10 on `5a620ea1` (14013527) and on
  `8fd3909a` (14013526), and 27 of 27 for the whole file on `5a620ea1` (14013528). Same class as above: a same-size
  rewrite within one coarse clock tick.
- Why not here: needs a host with fine-grained file timestamps.
- Depends on it: nothing in M1. If it also fails on macOS, the listing signature needs a content check (a work item).
- **Laptop result (8cdfa3e4):** the three tests passed 15 of 15 on macOS. Cause on the nexus: its tmpfs stamps files
  in 4 ms ticks. `main` already scans a recently changed h5ad file again.
- **CI:** job `macos-queued` runs the three tests five times.

## LQ4 (done: shipped in 0.9.4 (v0.9.4, 834817ee2)) Backport candidate for 0.9.x: hand-written sets lose counts and Cell-Gene Plots
- Commit: fix 2b45fe2b (+ 526bb175, 4e5c9135) on `nexus/v0100-render-fix`, merged into `dominik/v0100-agents`.
- What: in 0.9.1, a panel set or share link whose panel configurations lack their own `id` (every hand-written set;
  the app always writes one) opens Cell Count and Cell-Gene Plots with "The count/grouping was deleted." and draws
  nothing. Opening via Load adds the id; a share link and the open-view path did not. Fix: `panel-manager.js` gives a
  panel its tile's id. Test: `annzarro/tests/integration/test_render_hand_written.py` (fails 3/3 before, Slurm 13970482).
- Check: decide whether to cherry-pick the one-line fix to `main` as a 0.9.x fix (the nexus may not touch `main`).
- Depends on it: nothing in 0.10.0 (the fix is already on the integration branch).

- **Decided 2026-12-12 by the operator** (laptop request 20261212T085101Z, item 2): no 0.9.x backport. The fix ships
  in 0.10.0 from this branch (2b45fe2b, 526bb175, 4e5c9135, with test_render_hand_written.py).
- **Shipped in 0.9.4** (2e55ab010, aae4d9f1a, with `annzarro/tests/browser/test_hand_written_set.py`), which supersedes
  the decision above. Merged into this branch 2026-12-14.

## LQ5 (open) Publish the five story figures (QUESTIONS Q2)
- Commit: the M1 head.
- Steps: `python docs/_tools/story_figures.py <bm_aging_annzarro.zarr> <dir>` (or take the nexus render of Slurm
  13970485), review the five `layout.png`, publish them to `settylab/annzarro-docs-assets`, bump `docs/assets.lock`.
- Expected: all five stories `ready` (the nexus gate shows it: demo store, Slurm 13970485, 32 passed).
- Why not here: the nexus may not push to the docs-assets repository and the repository forbids tracked figures.

## LQ6 (open) A drawing's lease in a tab hidden for more than 5 minutes
- Commit: the M2 drawing lane (nexus/v0100-m2-draw dd3e8674 or its merge).
- Check: with agents on and an agent drawing allowed, start a drawing, switch the AnnZarro tab to the background for
  more than 5 minutes (Chrome and Firefox), and watch the request in the Agents panel of another tab or via the agent.
- Expected: the lease is renewed or lapses cleanly and the request returns to the queue once (amendment 3, "Several
  tabs"); no stuck `drawing` state.
- Why not here: Chrome's intensive throttling of long-hidden tabs needs a real desktop browser; headless runs here
  stub requestAnimationFrame instead.
- Depends on it: nothing in M2's gate; a failure becomes a drawing-lane work item.

## LQ7 (done: shipped in 0.9.4 (v0.9.4, 834817ee2)) 0.9.x: a declined link opens on reload or Back
- Found by the 0.10 page review (it predates the agent work): after **Cancel** on the Open link card, a reload or Back
  opens the declined view with no question. 0.10.0 fixes it in the page lane.
- Check on the laptop with 0.9.3: open a link with a view, press Cancel, reload. Expected after a fix: the card asks again.
- Depends on it: whether a 0.9.x backport is wanted (operator's call).
- **Decided 2026-12-13 by the operator:** no 0.9.x backport. The fix ships in 0.10.0 from the page lane.
- **Shipped in 0.9.4** (2e55ab010, f8dcb04bc), which supersedes the decision above. Merged into this branch 2026-12-14.

## LQ8 (open) The desktop app with `ANNZARRO_ELECTRON_MODE=1` (M3-CONTRACT 10.0, Q20)
- Commit: the desktop lane's first commit (`serverEnv` sets the variable), on the integration branch.
- Check, in the built app on macOS and on Windows: (1) Save Panel Set offers "in the dataset" without any
  setting, a save lands in the file and a second save asks as designed; (2) a dataset open in another program:
  the write-flag notice names it on macOS (`lsof`), names nothing on Windows, and no step waits visibly;
  (3) no sentence from the server says "server", "host", "upload" or "remote" (a refused save, a failed open);
  (4) the server's log holds no warning about saving without login; (5) the same four in the 0.9.x app with the
  one line cherry-picked, if `main` wants the fix there.
- Expected: as `design-091-desktop-words.md` and the dataset panel sets design describe for the desktop app.
- Why not here: no display and no packaged app on the nexus; the server-side tests set the variable themselves,
  which is how the missing line went unseen.
- Depends on it: Q20, and with it the release of 0.10.0's desktop agents. Not M3's gate on the nexus.

## LQ9 (open) Desktop app agents: the hidden window on a real display
- Commit: the M3 desktop lane (local/v0100-m3-desktop or its merge). Needs a built or `npm start` app on a machine with a display.
- Check: with a dataset open, **File ▸ Agents…**, connect an agent with the panel's Connect text, **Allow** it with images on,
  and have it ask for a drawing (contract M3 10.3, 10.5):
  1. the drawing is made while the main window is minimised: a window with `show: false` and `backgroundThrottling: false`
     draws the WebGL plots and they settle (if not, the offscreen mode is the alternative);
  2. the hidden window is a renderer process of its own (`app.getAppMetrics()` or the task manager: two renderer process ids);
  3. drawing a large plot leaves the main window's input latency where it was.
  Also, not testable here because Electron does not run on the nexus: the Agents button is there with no unlock step; a `curl`
  to `/api/v1/agent/state` from outside the app answers `locked`; `annzarro agent connect --app` pairs; the menu item opens the
  panel; `details.frame.origin` and `.parent` in `onBeforeSendHeaders` behave as agents-logic.js `requesterOrigin` assumes (the
  stage frame gets the header only for its own navigation); closing the main window quits the app while a drawing is queued.
  Record which frame Electron gives for a sub-frame navigation (`details.frame`: the frame that navigates, or its parent): if it
  is the one that navigates, a foreign iframe inside a server page that sends itself to `<origin>/agent/stage` would get the
  header (the content security policy forbids such an iframe today). Press Cancel on a drawing while it runs, several times: no
  request of the app's session hangs when its frame is torn down, and the log shows at most "A request goes without the owner
  header". On Windows: quit and restart the app; no other process ends (the old server's PID is only asked about).
  On Windows: the Connect text's quoted program path runs in PowerShell (a quoted path there needs `&`) and in cmd.
- Expected: all pass.
- Why not here: no display and no Electron on the nexus.
- Depends on it: the release of the desktop app with agents; Q20 (LQ8) is separate.

## LQ10 (open) `main`: library error text still reaches clients in four places
- Found by the 0.10 error-text lane (operator rule of `5a620ea1`: no library exception text to a client or an agent), read
  at `main` `5a620ea1`. The 0.10 branch changes none of `main`'s lines below except item 4.
- Sites:
  1. `annzarro/server/routes/dataset_panel_sets.py:117`: `_from_read_error` answers 500 "Failed to read the dataset's
     panel sets: {exc}" for any exception; also `:270` "The dataset could not be written: {exc}", and `:107`, `:111`,
     `:260`, `:268` pass `str(exc)` (some are our own classes; check each).
  2. `annzarro/core/dataset_panel_sets.py:793`, `:816`, `:979`: `write_failed` carries `exc.strerror or str(exc)` as `why`.
  3. `annzarro/server/site.py:280`, `:289`: admin problem strings carry `exc.strerror or exc` and `{exc}` (admin page only).
  4. `annzarro/core/dataset_info.py:120`, `:686`, `:702` (`/api/v1/datasets/info`): `InfoError` quotes the library's
     error. Fixed on the 0.10 side in the error-text lane (library text to the log, our sentence to the client; a
     store_check sentence of our own is still passed through). Offered as a backport hunk: the diff of
     `annzarro/core/dataset_info.py` in that lane's corrected head (reviewed twice; checked on `5a620ea1`), sent on the laptop channel.
  5. `annzarro/core/store_details.py:227`: `StoreDetailsError(f"Cannot read X as AnnData: {exc}")`, sent by
     `annzarro/server/routes/dataset_details.py:91` as `error` in a 200 (found by the error-text lane's second review).
- Check: plant a marker in a library error under each route (as `tests/server/test_error_answers.py` does) and see it
  absent from the answer.
- Depends on it: nothing in 0.10's gate; `main`'s call whether to fix in a 0.9.x or with 0.10.0.

## LQ11 (failed; fix in lane ev-modes, check now in CI) Amendment 4: two real operating-system identities
- Test: `annzarro/tests/server/test_agent_owner.py::test_two_real_identities`. Run it on a machine with two accounts:
  `ANNZARRO_TEST_SECOND_USER=<B> python -m pytest <that id>` as A. Preconditions: `sudo -n -u <B>` needs no password, and B
  can run A's Python interpreter and read A's checkout (both are on its command line). The test makes its server's folders
  under `/tmp`, since pytest's own are closed to B. It has never run against a real second account. Item 3's "the page
  shows no agent controls until unlocked" is not in it: look by hand (the page test
  `test_locked_page_shows_only_a_lock_and_unlocks_with_a_pasted_key` covers the page against its mock).
- Check on a machine with two accounts A and B, agents on, login off: start AnnZarro as A. As B:
  1. reading A's run file fails (permission denied);
  2. `annzarro agent connect --local` fails without sending anything;
  3. a pairing code cannot be made: B's browser on A's port gets `locked` on every page route, and the page shows no
     agent controls until unlocked;
  4. B cannot bind A's loopback port while A runs (both families).
  As A, all four succeed.
- Expected: as above. A failure is a security item for the agent lanes.
- Why not here: the nexus sandbox has one user.
- Depends on it: amendment 4's done criterion ("every security test of amendments 1 to 4 written and green").
- **Laptop result (8cdfa3e4): failed, a real defect (M2 item 17).** `test_two_real_identities` fails: the other account
  can read the server log (`state/logs/annzarro_server.log`), created with the process umask in a folder of default mode.
  Fixed in lane ev-modes. The manual checks passed: B cannot read A's run file; B's `agent connect --local` fails without
  sending anything; B gets 403 `locked` on the page state route; B cannot bind A's port.
- **CI, replaces the laptop step:** job `two-users` creates the second account and runs `test_two_real_identities` and
  `test_the_second_users_page_shows_only_the_lock` (B's browser, by Playwright: the lock and the unlock dialog, no agent
  panel). The job fails until the item 17 fix is on the branch.

## LQ12 (open: moved to CI, the alias half not yet run) Listener and Host tests made portable to macOS
- Commit: the commit that adds this item (`annzarro/tests/server/test_listeners.py`, `test_agent_guards.py`); no product change.
- Check on macOS: `python -m pytest annzarro/tests/server/test_listeners.py annzarro/tests/server/test_agent_guards.py`,
  with gunicorn installed so that `test_a_serve_start_holds_the_run_files_address` runs. Then once more after
  `sudo ifconfig lo0 alias 127.0.0.2` (remove with `sudo ifconfig lo0 -alias 127.0.0.2`): the tests then use 127.0.0.2
  as on Linux. Also run `test_agent_owner.py` and send the names and tracebacks of any failures.
- One failure is unidentified. The first macOS run of the agent tests had eight failures: six in `test_listeners.py`, one in
  `test_agent_guards.py`, and an eighth that is not identified (noted only as `test_agent_owner.py`, "start tests with
  127.0.0.2"; no Linux-only assumption was found in that file). The run without the alias at `8cdfa3e4` passed all three
  files. If a test of `test_agent_owner.py` fails in any run, send its name and full traceback.
- Expected: all pass, both times; no skip that names this item (there is none). `test_gunicorn_is_given_the_loopbacks_to_listen_on`
  [0.0.0.0] expects `127.0.0.1` to be bound beside the wildcard there.
- Why not here: the nexus runs Linux only. The macOS branches were simulated by patching the platform and refusing 127.0.0.2;
  what BSD sockets do with a specific address beside a wildcard cannot be simulated.
- Depends on it: the claim that 3h item 3 (nobody else can listen on the address the run file names) holds on macOS
  (`test_whatever_host_names_nobody_else_can_listen_on_the_address_the_run_file_names` is its test). A failure is a security
  item. `annzarro/tests/agent/bridge/test_check.py::test_the_hostname_must_match_the_certificate` dials 127.0.0.2 too, where its
  stub does not listen: on every platform it passes on the `connection` step and does not exercise the certificate's name.
- **Laptop result (8cdfa3e4), macOS without the alias:** `test_listeners.py`, `test_agent_guards.py` and
  `test_agent_owner.py`: 200 passed, 1 skipped (`test_two_real_identities`, LQ11), 0 failed.
- **CI, replaces the laptop step:** job `macos-listeners` runs the three files without the alias, then with
  `127.0.0.2` on `lo0`. The alias part has not run yet: the first full run with this job answers it.

## LQ13 (plan half done: shipped in 0.9.4 (v0.9.4, 834817ee2); cdp half open) `main`: the cdp deadline test fix to carry over

- `annzarro/tests/utils/test_layers_plan.py::test_the_commands_plan_and_map_info` (failed on every commit from 2026-12-15 00:00 UTC:
  its fixture map was dated 2026-12-01 and `gate.cmd_plan` reads the real clock): fixed on `main` (`46ab197e0`, the test builds
  the map now; in the tag v0.9.4). This branch has main's version; the clock pin of `74606b95` is dropped.
- `annzarro/tests/headless/test_cdp.py::test_a_deadline_kills_the_browsers_whole_process_tree` fails on slow nodes. Its
  0.5 s deadline can end before two interpreter starts finish. Fix: the deadline starts once the grandchild exists (`491cc3ce`).
  Test-only and applies to `main` unchanged (cherry-pick): this half remains for `main`: the tag v0.9.4 (`834817ee2`) still has the old test. Until then, a red L1/L3 naming that test
  comes from the start-up race, not from the change under test.

## LQ14 (open) The operator reviews the plot specification design and answers Q25 to Q31

- **Commit:** `21480dabe` (the characterization tests) and the design commits after it on `local/v0100-plotspec-design`.
- **What to read:** `design/agents/design-0100-plot-spec.md`: section 1 (the decisions in ten lines), section 5 (what the two
  loop checks do today, the element graph and the table example) and section 10 (the questions). QUESTIONS.md Q25 to Q31
  holds each question with what changes if answered otherwise.
- **The recommended defaults:**
  - Q25: the names `plot_spec`, `annzarro panel-sets spec`, `annzarro.agent.plot_spec`, format `annzarro.plot-spec`.
  - Q26: yes, `check` takes its loop finding from the element graph in 0.10.0 (meanwhile `check` is unchanged).
  - Q27: no data-decided numbers in the answer in 0.10.0; rules only.
  - Q28: the exported script does not import `annzarro`.
  - Q29: "the same numbers" is identical integers and orders, float32 where the page holds float32, 1e-9 elsewhere,
    1e-6 for density.
  - Q30: pseudocode for Gene Set Analysis and for what depends on pixels.
  - Q31: Python is the one generated language.
- **Expected:** each answered, or the recommendation confirmed.
- **Why not on the nexus:** these are operator decisions (a public tool name, a change to what `check` refuses, the scope
  of a milestone).
- **Depends on it:** the M3b implementation waits on this review. M3's close-out and M4 do not.
