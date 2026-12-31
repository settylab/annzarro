# Review M2-draw-2: re-review of the drawing lane at e1cb06d9

Reviewer: a fresh, independent agent (HANDOVER 9a). It changed no code.

**Scope.** `git diff 65777e40 e1cb06d9`. The lane's own commits are `git log --first-parent --no-merges 65777e40..e1cb06d9`
(30 files). The merges `3d332b9e`, `dab1dc67` (f6761ba9) and `22f285c1` (11a1cd17) were read only at their seams
(`filter_intent.same_subset`, `subset-record.js`, the contract text).

**Inputs.**
- amendment 3;
- M2-CONTRACT 3, 3a, 3b, 3c (item 4, Draw now) and 3d (unwaited answers);
- design-0100-filter-intent (the stage frame, render);
- `reviews/M2-draw.md`;
- the lane's report table (`annz-v0100-m2draw_2026-12-11_221048_annzarro-m2-drawing.md`).

**Verdict: merge after M1 and M2 are fixed.** Both are small: about 10 lines and one test each. Every finding of round 1
is fixed. H1 and M1 of round 1 each leave a residue, and those residues are this round's two mediums. The lows can follow.

## How it was verified

| Check | Where it ran | Result |
|---|---|---|
| Browser and server: `test_agent_stage.py`, `test_agent_stage_login.py`, `test_stage_blocklist.py`, `test_agent_renders.py`, `test_agent_render_tools.py`, `test_filter_intent.py`, `annzarro/tests/static` | Slurm gate 13976230 at e1cb06d9 | 341 passed, 1 skipped, 1 failed. The failure is `test_bundle_within_budget` (741,687 gzip against a budget of 740,000), the known plotly baseline. |
| Lint and the whole Node suite | Slurm gate 13976231 at e1cb06d9 | 0 errors and 178 warnings (cap 178: holds); 5673 of 5673 passed |
| Server mutations, one per copy of `git archive e1cb06d9`, against the three server test files | host, `ulimit -v 8G`, `timeout 600` | 21 run: 17 killed, 4 survived (L3 below). One more (`stopcancelkept`) survived and is equivalent (see Notes). |
| JS mutations in `agents-draw-lane.test.mjs` | host, `node --test` | 11 run: 10 killed. The survivor, the stage host's timer fallback, is a browser-test property; the lane showed it killed there (job 13975920). |
| Reviewer probes (`$TMPDIR/probe/`: `test_zz_review_probe.py`, `p1.py`, `svg.py`, `quote.py`, `rules.py`) | host | confirm M1, M2, L1 and L4 |

## Round-1 findings, re-checked

| Finding | State | How it was checked |
|---|---|---|
| H1 pause does not stop a claimed drawing | **fixed, with a residue (M1)** | `stop_paused` runs at heartbeat, upload, done and the state poll; the lane's tests pass; the pause-all mutation is killed. A pause during an upload's body read still stores that plot: see M1. |
| H2 rAF in a hidden tab | fixed for the host; **residue PLAUSIBLE (L2)** | `tick()` races rAF against a 100 ms timer. The test stubs only the parent's rAF. |
| M1 raw subset compare | fixed; **residue (M2)** | `same_subset` is used, and the `notapplied` mutation is killed. The stored record is cut before it is judged: see M2. |
| M2 page facts uncleaned | fixed | Key lists, cleaning, cut, depth and size are in place, and five mutations are killed. Key cleaning is untested (L3). |
| M3 idle gate before boot; `check` sizes from the layout tree | fixed | `draw-run.js:44` gates before `host.open`; `draw-plan.js`; the mutation is killed |
| M4 memory guard and a turn per plot | fixed | `draw-guard.js` and `draw-run.js:96-109`. The guard and the release mutations are killed. |
| L1 stage blocklist | fixed (inverted to READS) | The URL-map walk test passes. No non-GET rule ends in a `path:` converter (`rules.py`), so the unanchored READS regex cannot let a write through today (see Notes). |
| L2 SVG | **partly fixed (L1 below)** | The new clauses are each killed by a mutation. Other vectors remain. |
| L3 shell quoting | fixed for `$(…)` and backticks; **a leading `-` remains (L4)** | `quote.py` |
| L4 size times scale | fixed, width and height | the `l4height` mutation is killed |
| L5a document before the request | fixed | the `rmtree` mutation is killed |
| L5b Retry-After, paused grant | fixed | the `js_hold`, `js_pausedgrant` and `js_pauseall` mutations are killed |
| L6 test gaps | closed, except as L2 and L3 say | |
| Note: `render_max_mb` against `max_request_mb` | done | `hosting-checklist.md` |

New code:
- **Draw now** (3c item 4) matches the contract. The release waives only the quiet seconds, and loads in flight still
  block. The `js_releaseloads` mutation is killed. Only the holder shows the button (the `js_holder` mutation is
  killed). `forget` resets the next request (killed). No route was added.
- **`current.type`** is the server's own reading of the document, never the page's (the `hbtype` mutation is killed).
- **`unwaited_render` and `NEXT_UNWAITED`** carry the contract's exact text, and `first` is used without a second read.
  The `unwaited` mutation is killed.
- **`stop_paused` writes only when a drawing is due to stop.** The `etag` mutation is killed.

---

## Medium

### M1. A pause that lands while an upload is being received still stores that plot and hands it to the agent.

- **Where:**
  - `annzarro/server/agent/render_routes.py:137`. `_stop_paused()` runs once at the start of `put_panel`.
  - `:144` then reads the body (up to about 43 MiB), and `renders.put_panel` decodes it.
  - `renders.py:511-537`: the locked `run` checks the claim and the formats, but not the pause.
  - The grants store is not consulted again.
- **Probe:** `test_zz_review_probe.py`. Its `_body` presses the grant's Pause after the bytes are read. The result is
  `upload after pause: 200 kept: ['cell-plot-a']`, both in the login world and in the owner world. The next heartbeat
  cancels the request, but the plot stays in `results`. `get_render` returns results of a cancelled request
  (`render_tools.py:103`).
- **Scenario:** a user watches "Drawing 3 of 12" and presses Pause because the plot now on screen shows something they
  will not send. That plot is the one being uploaded. An 8 MB PNG on a slow or remote link takes seconds, and the
  plot is kept for the agent. This is exactly the plot H1's promise ("nothing more is drawn, uploaded or kept") was
  for.
- **Fix:**
  1. Pass `_paused_of` into `renders.put_panel`, and call it on a fresh `store.read` inside the locked `run`,
     after the decode. Raise `RenderError("paused", 409)` there.
  2. Do the same in `done`.
  3. Test: the probe above, which must give 409 and leave `results` empty.
  4. The two stores are separate files, so this narrows the window to milliseconds rather than closing it. Say so in
     the docstring.

### M2. `subset_not_applied` judges the stored record, which is cut to 50 list items. A filter of more than 50 values gives a false warning, or misses a real one.

- **Where:**
  - `renders.py:508`. The fact `subset` goes through `_walk`, which keeps `value[:FACT_LIST]` (50) of every list.
  - `render_tools.py:112` runs `subset_not_applied(got.get("subset"))` on that cut record.
  - `requested` is the set's raw order. `applied` is canonical and sorted. So the two sides are cut at different
    elements.
- **Probe:** `p1.py`. A filter of 60 values in reverse order is judged `False` on the raw record and `True` once stored:
  a false warning. 60 values requested against 55 applied, differing past the 50th, is judged `True` raw and `False`
  once stored: a missed warning.
- **Scenario:** an agent filters to 60 of 80 Leiden clusters.
  - Either it is told "the filter was not applied … Do not describe the image as filtered" for a picture that is
    filtered (round 1's M1, back again).
  - Or F3 dropped values the dataset lacks, and no warning comes. The agent describes the drawing as the filter it
    asked for. That is a wrong answer at status ok.
- **Fix:**
  1. Judge on the uncut body in `put_panel`.
  2. Store `"subset_applied": same_subset(raw.requested, raw.applied)` beside the cut record.
  3. Have `get_render` read that boolean.
  4. Test: 60 values out of order (no finding), and 60 requested against 55 applied with the difference past the 50th
     (a finding).

---

## Low

### L1. The SVG check still accepts external references (round-1 L2, partly fixed).

- **Where:** `render_images.py:21-22`.
- **Probe:** `svg.py`. All of these are accepted:
  - `<set attributeName="href" to="https://…">` inside `<image>`;
  - `<animate attributeName="href" values="https://…">` inside `<use>`;
  - `fill:u\72l(https://…)` (a CSS escape);
  - `image-set("https://…" 1x)`;
  - `@\69mport`.
- **Impact:** as in round 1, limited. Images are shown through `<img>` from a Blob, with CSP `sandbox`. The risk is an
  agent-side renderer, or a downloaded file opened directly.
- **Fix:** an element allowlist of what Plotly emits. Refuse `<set`, `<animate` and `<style` content that holds `\`
  or `image-set`, or parse with `defusedxml` and walk the tree. Add the five cases above to the test.

### L2. H2 is fixed for the host but verified only for the parent page (PLAUSIBLE).

- **Frame:**
  - `test_a_tab_that_runs_no_animation_frames_still_draws` (`test_agent_stage.py:302`) stubs `window.requestAnimationFrame`
    of the parent only.
  - The frame's own app still has rAF-only waits, for example `utils/render-queue.js:24` (`coalesce`'s `afterRun`) and
    `utils/plot-titles.js:129`.
  - In a hidden tab those are paused too. Whether the headless open and run path reaches one of them is not shown either
    way.
- **Heartbeat:** round 1's second half is unaddressed. Chrome's intensive throttling (a tab hidden for more than
  5 minutes) wakes chained timers about once a minute. That outlives `LEASE_S` = 35 s, so the claim lapses mid-draw.
- **Fix:**
  1. Stub rAF in every frame with `page.add_init_script`, which also applies to the iframe.
  2. Keep a laptop-queue item: a real background tab, for more than 5 minutes, in Chrome and Firefox.
  3. Let `put_panel` and `progress` renew the lease (`put_panel` already sets `lease_ts`), or raise `LEASE_S` for a
     hidden claimant.

### L3. Four guards survive their mutation: tests that pass with the guard removed.

- **`revoked2`:** `render_routes.py:51`, `grant["status"] != "allowed"` removed from `_paused_of`.
- **`lapsed2`:** `render_routes.py:51`, `not grants.live(…)` removed.
  - `put_panel` checks only `status` (`:142`), so for a lapsed grant this clause is the only thing that stops uploads.
- **`factkeylabel`:** `renders.py:569`, the cleaning of dict keys removed. `notices` takes any keys, so an uncleaned
  key reaches the agent.
- **Fix:**
  - Two tests: revoke the grant mid-claim, and let the grant lapse mid-claim (move `grants.clock`). After each,
    heartbeat says stop and the upload is refused.
  - Add a key with a bidi override and 900 characters to the cleaning test.

### L4. The `cli` snippet passes a dataset name that starts with `-` as a plain word.

- **Where:** `render_linkage.py:35`. The regex `[A-Za-z0-9._/-]+` admits a leading `-`.
- **Probe:** `quote.py` gives `annzarro export -o.zarr --from cell-plot-a.png` and `annzarro export --help …`.
  The first is parsed as an option.
- **Fix:** require a first character of `[A-Za-z0-9._/]` for a plain word (`./-o.zarr` otherwise), or put `--` before the
  argument.

---

## Notes (no finding)

- **`_discard_unuploaded` discards nothing.** It sets `cancelled_mid_run`, which nothing reads. That is why the
  `stopcancelkept` mutation is equivalent. The behaviour is right: nothing unuploaded exists on the server. The name and
  the comment in `stop_paused` overstate it.
- **READS (`stage-mode.js:91`) is not anchored at the start.** It is safe today, because no write route takes a
  `path:` argument. Anchor it as `^(?:/[^/]+)*?/api/v1/…$`, or have the walk test substitute a value that contains `/`.
- **Before this lane (nit):** `renders.heartbeat` turns `int(current.get("index"))` into a 500 for a non-numeric index.
  Only the claim holder can send one.
- **`fillDrawing`** adds a listener on every paint of the hook, and removes one only on the next change after its mount
  has left the DOM. It is a small leak in a long session.
- **Not reviewed:** the merged integration content beyond its seams. `test_agent_stage_login.py` was read for what it
  asserts (a navigated `src`, the stage path, untouched stores) and passes on Slurm.
