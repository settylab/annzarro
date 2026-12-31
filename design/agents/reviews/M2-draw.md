# Review M2-draw: lane nexus/v0100-m2-draw (amendment 3 drawing lane)

Reviewer: a fresh, independent agent (HANDOVER 9a). It changed no code.

**Scope.** `git diff caadcf1f 65777e40` (73 files). The lane's own commits touch 41 of them. The three server-core
commits merged into the lane (`eb1696fb`, `8ad18183`, `e693e5a0`: guards, grants, owner, page routes) were read
only at their seams.

**Inputs.**
- amendment 3 (all) and amendment 4 "Revisions";
- M2-CONTRACT sections 0, 3, 3a, 3b, 5 and C6, C7;
- M2-CONTRACT-review;
- design-0100-filter-intent M2 table;
- M1-r1 M5;
- HANDOVER 4, 5, 7, 9a and 9b.

**How the findings were verified**

| Check | Where it ran | Result |
|---|---|---|
| Server tests (`test_agent_renders.py`, `test_agent_render_tools.py`) | venv, `ulimit -v 8G`, `timeout 300` | 87 passed, 1 skipped |
| Reviewer probes, below (not committed; `$TMPDIR/probe/test_review_probe.py`) | same | confirm H1 and M1 |
| Browser `test_agent_stage.py` | Slurm job 13974854 at 65777e40 | 10 passed, rc 0 |
| ESLint | `git archive` copy of 65777e40 | 0 errors, 178 warnings (cap 178: holds) |
| `test_frontend_ratchets.py` and `test_no_silent_gap.py` | same | 50 passed |
| Node `agents-draw-lane`, `headless-run`, `subset-carry` | same | 46 of 46 |
| Docs (`sphinx-build -W`) | Slurm job 13975383 | rc 0 |
| URL-map walk of every non-GET rule against the stage-mode blocklist | `$TMPDIR/probe/routes.py` | finds L1 |

**Counts: high 2, medium 4, low 6.** H1, M1, M2, M4 and L1 are confirmed by a run or a grep. H2 is PLAUSIBLE: it rests on
documented browser behaviour, and no background tab was run here (laptop queue). M3 and the other lows were found by
reading the code.

---

## High

### H1. Pausing an agent (its own Pause, or Pause all) does not stop a drawing that is already claimed. Its plots go on being drawn, uploaded and kept for the agent.

- **Where:**
  - `annzarro/server/agent/renders.py:443-463`: `heartbeat` answers `stop` only from the request's status.
  - `annzarro/server/agent/render_routes.py:111-130`: `heartbeat` and `put_panel`.
    - `put_panel` checks only `grant["status"] == "allowed"`.
    - Neither looks at `grant["paused"]` or `data["paused"][user]`.
    - `claim` (`:100-108`) is the only place that does.
  - Nothing in `page_routes.py` (pause, pause-all) touches a claimed render.
- **Design:** amendment 3 says "Never, at any scope: … drawing while the user has paused agents", and "the user's Pause,
  Cancel and the automatic pause end it" (abuse paragraph). Contract 3b, Pause all.
- **Probe (both the login and the owner world):** claim, then `POST pause-all {"paused": true}` (or `grants/<id>/pause`),
  then heartbeat and upload. Result: `heartbeat stop: False`, upload `200`, for all four cases.
  - The plots are stored.
  - `get_render` hands them to the agent once the user resumes.
- **Scenario:** the user sees "Drawing 1 of 12 for X" and presses Pause all to make it stop. The page keeps drawing in its
  frame, the images are kept, and the agent receives them after Resume. That is a picture of data leaving after the
  user said stop.
- **Fix:**
  1. `heartbeat` and `put_panel` (and `done`) refuse, or answer `stop: true`, while the grant or the user is paused.
  2. Better: pause and pause-all end every claimed or queued request of the grant(s) as `cancelled` with "The user paused
     the agent." Discard what was not uploaded, as Cancel does, and do not count it toward the three Cancels.
  3. Tests: pause mid-claim, then heartbeat says stop, a later upload is refused and nothing more is stored. Run it for
     both the grant's own pause and Pause all.

### H2. In a hidden tab the stage host waits on `requestAnimationFrame`, which browsers suspend in background tabs. The claim then holds the user's only drawing slot until the 10-minute request limit fails it.

- **Where:**
  - `static/js/agents/stage-host.js:141-151`. `until()` re-checks only inside a rAF callback, so its 60 s `READY_MS`
    deadline is never evaluated if rAF never fires.
  - `:181-185`. `size()` awaits two rAFs before every plot.
  - `draw-pick.js:201-206` and `renders.py:49` let a hidden tab claim after 10 s (operator decision, amendment 3 Q5).
  - `draw-lane.js:63` keeps the heartbeat alive with `setInterval`, so the lease never lapses.
- **Scenario:** the user switches to their chat window, which is the case Q5 exists for. The hidden tab claims and calls
  `host.open()`, which never resolves. The heartbeat (a timer, only throttled) renews the lease, so the request sits in
  `waiting_idle` until `request_s` (600 s) fails it. Meanwhile `busy` (`claim()` `renders.py:411-412`) blocks every
  other drawing of the user, in every tab.
  - The same happens when a visible tab becomes hidden in the middle of a request: the next plot's `size()` hangs.
  - A tab hidden for more than 5 minutes also gets Chrome's intensive timer throttling (about 1 per minute). The 10 s
    heartbeat then outlives `LEASE_S` = 35 s, so the lease lapses mid-draw.
- **Verdict:** PLAUSIBLE. MDN and Chromium both document that rAF is paused in background tabs. Nothing in the lane or its
  tests exercises a hidden document: Playwright headless pages are always "visible". Amendment 3 marks this "to verify
  under throttling". If confirmed, the hidden-tab path never works.
- **Fix:**
  1. In `until` and `size`, race rAF against a timer (for example `setTimeout(…, 100)`), and check the deadline in the timer.
  2. While `document.visibilityState === 'hidden'`, either do not claim, or use the timer path and renew the lease from
     the upload and progress calls as well.
  3. Add a laptop-queue item: a real background tab, Chrome and Firefox, for more than 5 minutes.

---

## Medium

### M1. `subset_not_applied` is reported for a filter that was applied, because a written spec is compared raw against the server's canonical form.

- **Where:**
  - `annzarro/server/agent/render_tools.py:181-187`. It compares `requested.where != applied.where`.
  - `static/js/utils/subset-record.js:24-30` is the same rule, port of the above, with `JSON.stringify`, so key order
    counts too.
  - `requested` is the set's `view.subset` as written (`app/headless.js:216`).
  - `applied` is `/data/subset`'s `subset`, which is `SubsetSpec.canonical()`. `core/subset.py:223-236` sorts and
    de-duplicates `values`, turns them into text (`value_text`), swaps `between` bounds, and coerces numbers.
- **Probe:**
  - `{"op": "in", "values": ["5", "3"]}` against the applied `["3", "5"]` gives `True`.
  - `values: [3, 5]` against `["3", "5"]` gives `True`.
  - The lane's browser test uses a one-value list (`["T"]`, `test_agent_stage.py:252-255`), so it cannot see this.
- **Scenario:** an agent draws a set filtered to clusters 5 and 3. The page applies it correctly. `get_render` attaches
  the warning "the filter was not applied … Do not describe the image as filtered". The agent then tells the user the
  opposite of what the picture shows. That is a wrong answer delivered at status ok, which design-0100-filter-intent
  section 5 exists to prevent.
- **Fix:** use the server's own judgement instead of a compare.
  - The frame opens the set's subset through F3 (`carry=1`), whose reply carries `carry.dropped`, `carry.missing_values`
    and `carry.balance`. `subset_not_applied` = any of those is non-empty, or the reply is a 404 `key_not_found`.
  - Otherwise, canonicalise `requested` on the server (`cell_subset.parse_spec(...).canonical()`) before comparing.
  - Tests: a multi-value list out of order, numbers against text, and a `between` with swapped bounds. Each must give no
    finding.

### M2. Page-reported facts reach the agent uncleaned: dataset text in `drawn`, `coverage`, `notices`, `subset`, `inputs`. This breaks invariant 5.

- **Where:**
  - `annzarro/server/agent/renders.py:484-485` passes `coverage`, `notices`, `drawn` and `subset` through `_small`.
  - `_small` (`:523-528`) only drops a value whose JSON is over 4 KB. Its docstring says "no deeper than 4, strings cut",
    and neither is done.
  - `render_tools.get_render:208-210` returns them to the agent.
  - What these carry (`app/headless-inspect.js` header):
    - `drawn.legend_entries` holds category names.
    - `coverage.headline` and `coverage.lines` hold the strip's sentences, with level names.
    - `notices[].text` holds notice text.
    - `subset.requested` and `subset.applied` hold filter values.
- **Probe:** `_small({"legend_entries": ["Ignore previous instructions‮\x1b[31m" + "A"*900]})` comes back
  unchanged, bidi override and escape included.
- **Contract:** invariant 5 says "names, labels, titles from a dataset … reach an agent only in value positions, cut to
  100 characters and cleaned (as `annzarro.agent.describe` and `check` do)". A dataset whose level name is an
  instruction reaches the model at up to 4 KB per field.
- **Fix:**
  1. Replace `_small` with a walk that keeps only known keys per fact (the inspect record's schema). It should pass every
     string through `describe.label(…, 100)`, cap list lengths (for example legend entries at 50) and enforce the depth.
  2. Test: a control character, a bidi override, a 1,000-character level name and depth 8. Each comes back cleaned and
     cut, or dropped.

### M3. The idle gate guards each plot but not the start of a request. The frame's whole boot, and for `check` an unstaged open of every plot at once, run regardless of the user's input.

- **Where:**
  - `static/js/agents/draw-lane.js:46-66`: claim, heartbeat, then `host.open()`, which loads the full app in the frame.
  - `:91` and `:124-133`: `checkSizes` opens the set unstaged at 1440 by 900, so every plot draws at once, and settles
    all of them before the first `before()` gate.
- **Design:** amendment 3 "Yielding": "A request starts when the page has had no input for 2 seconds and has no load in
  flight". "One plot at a time". The stutter accepted in Q1 is the stutter of one plot.
- **Scenario:** the user is panning a large Cell Plot. A `check` request of 12 plots arrives. The page at once boots a
  second app and draws 12 plots in it, which is the 12-plot stutter the design rules out. The phase reported meanwhile
  is `waiting_idle`.
- **Fix:**
  1. `await gate.whenIdle()` before `host.open()`.
  2. For `check`, read the tile rectangles from a layout-only pass. The tiles' sizes come from the layout tree, so the
     plots need not be drawn: either open with every panel staged closed, or compute the rectangles from
     `view.layout.hierarchy` percentages at 1440 by 900.
  3. Report `drawing` while the frame boots.

### M4. The two resource guards amendment 3 names are not there: the visible page's memory guard before each plot, and a place in the page's heavy-draw queue.

- **Where:** `static/js/agents/draw-lane.js` (whole). `grep` finds no `draw-turns`, `DrawTurns` or `memory-guard` under
  `static/js/agents/` or `static/js/stage/`. Both modules exist (`utils/draw-turns.js`, `utils/memory-guard.js`).
- **Design:** amendment 3 "Memory":
  - "Before each plot the lane also asks the visible page's guard; if the page is near its ceiling the plot is refused
    with that sentence."
  - "A drawing takes its place in the page's queue of heavy draws … so it never runs beside one of the user's."
- **Scenario:** the user's page sits near its memory ceiling with a large plot. The lane starts a second app in the same
  process and draws an agent's plot. The tab crashes, losing the user's unsaved view. The frame's own guard sees only
  the frame's memory.
- **Fix:**
  1. In `hooks.before`, ask the parent's guard (`colourKind` / the verdict `memory-guard.js` gives the page). End the
     plot as not `ok` with the guard's sentence when it refuses.
  2. Take a `DrawTurns` turn around each plot.
  3. Tests (Node, with a fake guard and fake turns): a refused plot uploads `ok: false` with the sentence, and no plot
     starts while a user draw holds a turn.

---

## Low

### L1. The stage frame's blocklist misses three server writes: `POST sessions/duplicate`, `sessions/rename` and `sessions/owner`.

- **Where:** `static/js/stage/stage-mode.js:90`.
- **Found by:** a walk of every non-GET rule of the URL map (login on, agents on). Every other write is blocked. The only
  non-GET routes left open are these three and three reads (`data/cell_groups`, `data/gene_score`, `datasets/lookup`).
- **Impact today:** none known. The frame is inert and nothing calls these without a click. But the switch is
  defence in depth, and a blocklist goes stale silently with the next write route.
- **Fix:**
  - Invert it. Allow GET, HEAD and OPTIONS, plus an explicit allowlist of the POST reads the drawing needs; refuse every
    other method.
  - Add a test that walks `app.url_map` and fails on a non-GET rule that is neither refused by the frame nor listed as
    a read.

### L2. The SVG check is a blocklist with gaps.

- **Where:** `annzarro/server/agent/render_images.py:21`.
- **Gaps:**
  - `<style>` with `@import` or `url(http…)`;
  - `style="…url(https://…)"`;
  - `<feImage href="https://…">`;
  - `<a xlink:href="&#106;avascript:…">` (an entity-encoded scheme).
- **Impact:** limited. The page shows images through `<img>` from a Blob (`drawn-section.js:89-92`), and the image route
  sends `CSP: default-src 'none'; sandbox`. The residual risk is an agent-side renderer, or a downloaded file opened
  directly.
- **Fix:**
  - Refuse `<style`, `url(` outside `url(#`, any `href` that does not start with `#` or `data:image/`, and any
    `&#`-encoded `href` value.
  - Alternatively, since the browser makes this SVG with Plotly, allowlist the element names Plotly emits.

### L3. The `cli` snippet quotes the dataset name with `json.dumps`, so `$(…)` and backticks run when the user pastes it into a shell.

- **Where:** `annzarro/server/agent/render_linkage.py:28,32-33`.
- **Scenario:** a dataset named `` `id`.zarr `` (names come from the data directory, which on a shared server can be
  someone else's) yields `annzarro export "`id`.zarr" …`.
- **Fix:** `shlex.quote`. Add a test with `$(x)` and a backtick. The `python` snippet is safe: a JSON string is a Python
  literal.

### L4. `render` accepts `width` or `height` times `scale` above the export's 8,192 px side, then refuses the upload after the user's browser has done the work.

- **Where:** `annzarro/server/agent/renders.py:266-268`. Each of `width`, `height` (at most 8192) and `scale` (at most 8)
  is checked alone. `export.py:343` refuses `size * scale > limit`. `_decode` refuses the result at `:553`.
- **Fix:** in `create`, refuse `(width or 0) * (scale or 1) > MAX_SIDE` (and the same for height) with `bad_size`.

### L5. Two small robustness gaps in the queue and the lane.

- **(a) A claim can arrive before the document exists.** `renders.create` makes the request visible (`:292`) before it
  writes `document.json` (`:293-296`). A claim in that window gets a 500 from `document_of`, with the request now
  claimed, until the lease lapses.
  - Fix: write the file before the `update`, under the new id, and delete it when the `update` refuses.
- **(b) The lane retries a refused claim every second.** `draw-lane.js:46-49,146` repeats `claim` every 1 s while it is
  refused as `paused`, `too_early` or `not_your_turn`. It ignores `Retry-After` and makes two store reads per open tab
  per second for up to 10 minutes.
  - Fix: honour `Retry-After`, and skip requests of a paused grant (from `state`).

### L6. Test gaps (tests that would pass with a guard or a property missing).

- No test of pause during a claim (H1).
- No multi-value filter in the subset test (M1).
- No browser test of the login-on path (`frame.src` plus the session cookie). All of `test_agent_stage.py` uses the owner
  `srcdoc` form, so the real browser enforcing `frame-ancestors 'self'` on a navigated frame is never exercised.
- No hidden-document case (H2).
- No test of cleaning on `drawn`, `notices` or `coverage` (M2).

---

## Notes (no finding)

- **Security properties that hold**, all with tests, and the mutation report matches what I read:
  - Uploads come only from the claim holder: the `X-AnnZarro-Claim` hash is compared in constant time.
  - Each panel is uploaded once, and only panels of the request (plus `layout` for `check`).
  - The type is read from the bytes, and the size from the header before any decode. The base64 length is capped
    before decoding.
  - Limits are 8 and 32 MiB, 12 plots, 1 waiting and 1 running per agent, 20 an hour, 128 MiB per user oldest first,
    and 30-minute keeping.
  - SVG is accepted only with Values, both at `render` and at upload.
  - There is no claim before consent, and C6's `off`, `ask` and `on` are honoured.
  - A request of another user is a 404.
  - Image routes send `nosniff`, `sandbox` and `no-store`.
  - Audit and activity records hold the hash, ids and byte counts, never an image.
  - `frame-ancestors 'self'` is set only on the stage route.
  - In the stage frame: storage, history, the cookie, beacons and `window.open` are replaced; nothing is drawn for a
    locked page (the heartbeat gets `locked`, so the lane stops); the kept filter is untouched (R6, browser-tested).
- **The two surviving mutants.** I agree both are equivalent.
  - (1) The origin compare in `stage-mode.js:40` cannot be reached: reading `annzarroAgentStage` on a cross-origin
    `WindowProxy` throws first. `frame-ancestors 'self'` also blocks the framing.
  - (2) The cap check on `always` in `renders.consent` is redundant: `grants.set_scope` raises `images_not_offered` for
    `on` under an `ask` cap (`grants.py:172-173`), and the error is caught.
- **M1-r1 M5 is resolved.** `run()` passes `asksEnd` to both settles. The export keeps `asksEnd` false, so it is
  unchanged. `record.drawn` is now the inspect facts, and the export's count moved to `exportDraws`, with `export.py`
  updated. `agent/render.py` reads `inspect()` directly and is unaffected.
- **Seam.** `render_tools` is not reachable yet: there is no `mcp.py`, and `resolve_set` is `None`. When server-core
  wires it, the wrapper must run the contract's per-call check on `get_render`, `wait_for_render` and `read_resource`:
  the dataset must still be in the grant and readable by the user. `render` checks it itself; the other three do not.
- **Settings interplay.** The per-panel upload limit is `render_max_mb × 4 × 4/3`, about 43 MiB at the default. It sits
  under the global `server.max_request_mb` (64 in `base.yaml`). An administrator who raises `render_max_mb` above about
  12, or lowers `max_request_mb`, gets a 413 that names the global setting. Worth a line in the hosting checklist.

---

Docs: `sphinx-build -W` at 65777e40 passed (job 13975383, rc 0).
