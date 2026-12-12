# Review M2-draw-3: delta re-review of the drawing lane, e1cb06d9 → dd3e8674

Reviewer: a fresh, independent agent (HANDOVER 9a). It changed no code.

**Scope.** `git diff e1cb06d9 dd3e8674` (one commit, 9 files, +160 −10). Round 2 is `reviews/M2-draw-2.md`.

**Verdict: merge.** 0 high, 0 medium, 2 low, 4 notes. Both round-2 mediums are fixed, and each fix is killed by a
mutation. The remaining M1 window is real (a probe shows it) but acceptable against amendment 3. It can be closed
cheaply, and L1 says how. Neither low blocks the merge.

## How it was verified

| Check | Where it ran | Result |
|---|---|---|
| `test_agent_renders.py`, `test_agent_render_tools.py`, `test_stage_blocklist.py`, `browser/test_agent_stage.py`, `browser/test_agent_stage_login.py`, `agent/test_filter_intent.py` | Slurm gate 13977886 at dd3e8674 | 215 passed, 1 skipped, rc 0 |
| Lint and the whole Node suite | Slurm gate 13977885 at dd3e8674 | lint rc 0, **178 warnings (cap 178: holds)**; 5673 of 5673 passed |
| The three server files, unmutated copy of `git archive dd3e8674` | host, `ulimit -v 8G`, `timeout 600` | 125 passed, 1 skipped |
| Server mutations, one per archive copy, against the three server files | host, same bounds | 14 run: **13 killed**, 1 survived, and that one is equivalent (`revoked2`, see Notes) |
| Probe `test_zz_probe_window.py`: a Pause posted from inside `renders._write` (after the in-lock read, before the store's rename) | host | `pause: [200] upload: 200 kept: ['cell-plot-a'] status: claimed`, in both worlds (login and owner) |

(Gate 13977884 ran no tests: I passed a wrong path for `test_filter_intent.py`. 13977886 is the corrected rerun.)

Mutations and the test that killed each:

| Mutation | Killed by |
|---|---|
| `putpause`: remove the in-lock pause check in `renders.put_panel` | `test_a_pause_that_comes_while_an_upload_is_being_read_…` |
| `route409`: remove the route's `RenderError("paused", 409)` | same |
| `freshstale`: `_fresh_paused` always returns False | same |
| `donepause`: remove the in-lock pause check in `renders.done` | `test_a_pause_that_comes_just_before_done_…` |
| `flagnone`: store `subset_applied: None` | `test_a_filter_of_sixty_values_…` |
| `flagignored`: `_not_applied` ignores the flag | same |
| `lapsed2`: remove `grants.live` from `_paused_of` | `test_a_grant_that_lapses_during_a_claim_…` |
| `factkeylabel`: dict keys not cleaned in `_walk` | `test_the_keys_of_a_fact_the_page_reports_are_cleaned_too` |
| `svgset`, `svgimageset`, `svgesc`: each new `_SVG_ACTIVE` clause removed | `test_svg_is_accepted_only_with_values_…` |
| `dash`: remove the `./` prefix in `_quote` | `test_the_cli_snippet_quotes_a_name_for_a_shell` |
| `index`: restore `int(current.get("index") or 0)` | `test_a_heartbeat_with_a_number_that_is_not_one_…` |

## Round-2 findings, re-checked

| Finding | State |
|---|---|
| M1 Pause during an upload's body read | **fixed.** The window that remains is judged below. |
| M2 `subset_not_applied` on the cut record | **fixed.** `_subset_applied` judges the uncut body (`renders.py:552`) and `_not_applied` reads the flag (`render_tools.py:88`). Older records, which have no flag, fall back to the old judgment. |
| L1 SVG vectors | fixed for the five probed cases (each is killed). An element allowlist or a parser is still the robust form, but that was not asked for. |
| L2 rAF in the frame | the test now stubs rAF in every frame (`add_init_script`). The throttling half, a lease that outlives intensive timer throttling, stays a laptop-queue item, as round 2 said. |
| L3 four surviving guards | `lapsed2` and `factkeylabel` are now killed. `revoked2` survives because it is equivalent (Notes). |
| L4 a leading `-` in the cli snippet | fixed (`./-name`) and killed |
| Note: `_discard_unuploaded` | the docstring is corrected |
| Note: READS anchor | a test was added. It is vacuous today (Notes). |
| Nit: non-numeric heartbeat index | fixed (`_index`) and killed |

## The M1 window: is it acceptable, and can it be closed?

**What remains.** The check in `put_panel` reads the grants inside the renders lock (`renders.py:516`). Then, still
under that lock, it writes the image files: up to `request_bytes`, which is 32 MiB by default (`_write`, `:537-540`).
Only after that is the store renamed (`atomic_store.update_json`). A Pause whose grants write commits during that
interval is not seen. The probe confirms it: **the Pause route answers 200 before the upload commits, and the plot is
kept.** The request stays `claimed` until the next heartbeat or state poll sweeps it. In `done` the same interval holds
no file I/O, so it is microseconds.

**Judgment: acceptable. It is not a violation of amendment 3, and not a merge blocker.**
1. Amendment 3 says "Never … drawing while the user has paused agents." By the time the in-lock read has run, the plot
   was drawn, fully received, decoded and validated before the Pause reached the server. Keeping it is the same outcome
   as the upload finishing a few milliseconds earlier. M1 was about the seconds-long body read, where the user's Pause
   was genuinely first; that case is fixed and tested.
2. A1's threat table counts Pause among the mitigations for nuisance and denial of service. A3's lists it under
   flooding, with the residual "nuisance until paused". Neither treats Pause as a hard barrier at the instant of a
   commit.
3. Nobody hostile can widen the window. Its length is the local disk write of the user's own page's upload, capped by
   `request_bytes`. The agent controls neither the size nor the timing.
4. The anomaly that is left is one of ordering, not of outcome: the Pause's acknowledgement can arrive before a plot
   commits. An agent could see `paused` in `whoami` and then a new result in `get_render`.

**Closing it cheaply.** Two candidates, neither of which should hold the merge:

- **Not recommended: one lock around both writes.** That means pause, pause-all, revoke and revoke-all taking the
  renders lock around their grants write, in the order renders then grants. No reverse nesting exists today:
  `renders.py:382-387` and `:679-686` call `store.update` after `renders.update` returns. So it would not deadlock.
  But a Pause would then queue behind a write of up to 32 MiB, and after `DEFAULT_LOCK_TIMEOUT` (10 s) it would fail
  with an error. A Pause that can fail is worse than a window of milliseconds.
- **Recommended (L1): record the pause in the render store.** It closes the ordering anomaly and is cheap.
  - After their grants write, the pause, pause-all and revoke routes call
    `renders.stop_paused(cfg, user, _paused_of(cfg, user))`.
  - Catch `LockTimeout` there and still answer 200. The grants write has already committed, so the heartbeat sweep
    finishes the job.
  - The Pause's acknowledgement then follows any commit in flight, which makes the history linearizable.
  - It also ends the claim at the Pause instead of at the next heartbeat, so the page does not start the next plot's
    upload. That is a gain the user can see.
  - About 6 lines, with a test that posts the Pause from inside `_write` on a second thread.
  - A smaller alternative: move the in-lock check to after the `_write` loop and unlink the files on a pause. That
    shrinks the window to the JSON rename but leaves the ordering anomaly.

The docstring at `renders.py:517-518` states the residue correctly.

---

## Low

### L1. Ordering residue of M1: a Pause can be acknowledged before an upload that is already under the lock commits.

- **Where:** `renders.py:516-543` and `page_routes.py:120-148`.
- **Probe:** `test_zz_probe_window.py`, above.
- **Fix:** have the pause, pause-all and revoke routes end the claimed drawings through `renders.stop_paused`, and
  tolerate `LockTimeout`. See the section above for the reasoning and the test.

### L2. A request that a Pause ends at `done` is audited as a completed drawing.

- **Where:** `render_routes.py:157-164`.
- **What happens:** after `renders.done` returns the request cancelled by a pause, the route still records
  `'AnnZarro drew {n} plots of {dataset} for "{agent}" (images sent).'` with action `agent.render_done`.
  - `{n}` is the number of panels requested, not the number drawn.
  - Only `detail.status` says `cancelled`.
- **Impact:** the user's Activity says plots were drawn and sent at the moment they paused. That is wrong wording in an
  audit record. No data moves because of it: only the plots uploaded earlier are kept, and those are kept by design.
- **Fix:** when `req["status"] == "cancelled"`, record "Drawing for "{agent}" stopped: you paused it" with its own
  action. Assert the action in `test_a_pause_that_comes_just_before_done_…`.

## Notes (no finding)

- **`revoked2` is an equivalent mutation.** `grants.live` (`grants.py:62`) already returns False for any status other
  than pending or allowed, so the `status != "allowed"` clause in `_paused_of` is redundant. It is harmless as
  documentation.
- **The READS-anchor test (`test_stage_blocklist.py:48`) is a tripwire that cannot fire today.**
  - No non-GET rule takes a `path:` converter. Every `<path:…>` in `annzarro/server/routes` is on a GET route, so each
    `nested` sample equals its `plain` sample.
  - It would fire only when such a route is added. That is fine, but `stage-mode.js:91` is still unanchored.
- **Out of scope (one line):** `put_panel` reads the grant's scopes before the body (`render_routes.py:143-147`). A
  Values scope turned off during an SVG upload's body read is not seen. This is the same family as M1, but for scope
  rather than pause, and Values is rarely toggled mid-drawing.
- **`_subset_applied` runs `same_subset` on the uncut page body**, which can be up to about 43 MiB. Only the claim
  holder, the user's own page, can send it, so the cost falls on the user's own server.

Probe and mutation logs: `$TMPDIR/mut/` of the reviewer session (`/tmp/claude-71780/tmp/agent-annz-v0100-r-3319355585/mut/`).
