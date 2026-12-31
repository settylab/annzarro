# Third review (delta): M2 page lane (`nexus/v0100-m2-page` at eacd2af1)

Fresh independent reviewer, 2026-12-11 (HANDOVER 9a, third pass). Scope: `git diff 6353c77c eacd2af1` limited to the
lane's own commits (`git log --first-parent 6353c77c..eacd2af1`: 472d2ae0, 695f5b1d, eacd2af1; the merge 29f537c9
brought in only design docs from f6761ba9). Files: `static/js/agents/*`, `static/js/admin/agents.js` and the four
test files. Read against M2-CONTRACT **3c** and the M2-page-2 findings. Cross-lane facts come from
`origin/nexus/v0100-m2-draw` 65777e40 and `origin/nexus/v0100-m2-core` 1334c7b8, fetched 2026-12-11 ~23:45 PT.

**Counts: 0 high, 0 medium, 4 low, plus nits.** All six re-review findings in scope (M1, L1, L4, L5, L6, L7) are
addressed in the code, and all but one are proven by a test that fails with the fix removed. The exception is **L6**:
its new test rests on a premise that is false (low 2 below). The five 3c page items are built. Security holds. The
ratchet holds: 178 warnings against a cap of 178.

## M2-page-2 findings: verified

| # | Status | How it was checked |
|---|---|---|
| M1 view forgotten after 30 min | **fixed** | `view-upload.js:48, 65`: an unchanged body is sent again once `now() - lastAt >= 10 min` (labelled chosen). `controller.js:45` offers the view on every 304 poll, so the clock is reached. A Node mutant (back to `sig === last`) fails the new test. |
| L1 late answer after Lock | **fixed** | `polling.js:63` returns when stopped while the request was out. `controller.js:81` also ignores `apply` while locked. A Node mutant (line 63 deleted) fails the new poller test. The `storage` path calls `poller.stop()` first, so the same guard covers it. The `apply` guard has no test of its own, which is acceptable as defence in depth. |
| L4 Activity gap | **fixed for the scenario reproduced** | `panel-activity.js:17-24` keeps every tail record seen. Browser mutant (the 6353c77c file) fails `test_records_that_fall_out_of_the_tail_…` (job 13976200). Residual: low 3. |
| L5 admin Revoke | **fixed** | `admin/agents.js:50` shows "asked" for pending rows; `:69-83` lets one revoke run at a time. A Node mutant (no `revoking` guard) fails the new test, which clicks twice. |
| L6 second-tab test | **not fixed** | See low 2: `clock.install()` does not stop timers. |
| L7 nit: 5xx note | **fixed** | `controller.js:114`: the note shows only when `status === undefined` (network). No test for the 5xx case (nit). |
| L7 nit: order comment | **fixed** with 3c item 4 |

## 3c page items: verified

- **Item 1, unknown host.**
  - `facts.js:37` sets `hostUnknown` only when all of these hold: not desktop, not loopback, no `public_url`, and
    `host_known === false`. `caseOf` says `plain_http` first, as 3c asks.
  - `panel-connect.js:49` returns before any question, button or prompt, so no `POST pairing` can be sent. The only
    caller of `makePairing` is that button (grep).
  - Tested in Node and in the browser. A Node mutant that treats an absent field as unknown fails the "absent means
    known" case.
  - Note: m2-core 1334c7b8 does not emit `host_known` yet, so until it does the page fails open (it makes a code
    that `pair` will refuse). This is acceptable because the server's guard is the real layer.
- **Item 5, `--local --instance`.** `connect-prompt.js:162` places the id through `checked(…, /^[0-9a-f]{32}$/)`.
  A shell-shaped id throws, and `panel-connect.js:89-92` turns the throw into "no text". The Node test asserts the
  full id appears once, with no code and no address, and refuses `"…; rm -rf ~"`.
- **Item 4, order.** `panel.js:34` is in the order 3c gives. `drawnSection` returns nothing for an empty list. The
  browser test asserts the exact heading list, so the 6353c77c order fails it.
- **Item 4, kinds and frame.**
  - `panel-kinds.js` maps all nine panel types to their schema `label`. It uses a `Map`, so `"constructor"` and
    `"__proto__"` read "Panel".
  - `frame.js:28-34` `agentRequest` puts the reason and the `<label> “<title>”` list inside one `figure`, as text
    nodes only.
  - The browser test feeds `EVIL` as a title: there is no `img`, `__pwned` is unset, and no raw id appears.
  - Residual: low 1 (the status line).

## Low

1. **The drawing status line reads "Panel" for every plot** (`panel-waiting.js:47`).
   - The page passes `r.current.type`, but the drawing lane's `current` is `{panel, title, index}` with no `type`
     (m2-draw 65777e40 `renders.py:459`). So `kindLabel(undefined)` gives "Panel".
   - m2-draw registers no `drawing` hook (only `stage` and `drawn`, `draw-boot.js:12-14`), so this fallback is the
     status line users see.
   - Reproduced (job 13976199, a probe using the server's shape): `'Drawing for Claude Code… Panel “Cells per
     sample” (2 of 2)'`. Amendment 3 shows `Cell Plot "UMAP by cell type" (2 of 3)`; before this commit the line
     read `“Cells per sample”`.
   - The existing test passes because its fixture `current={"title", "index"}` is not the server's shape and the
     assertion ignores the kind.
   - Fix: `const p = (r.panels || []).find((x) => x.id === r.current.panel); panelWords({ type: p && p.type, title:
     r.current.title })`. Use the server's `current` shape in `_render` and assert `Cell Count Plot “Cells per sample”`.
2. **The second-tab Lock test is still guarded only by timing** (`test_agents_page.py:510-514`).
   - The comment says "the first tab's poll timer never fires". It does fire: in Playwright, `clock.install()` alone
     lets fake time follow real time. My probe set a 1 s `setTimeout` after `install()`, slept 3 s and found it had
     fired (job 13976199, `PROBE clock fired = 1`).
   - `page.clock` is also the context's clock, so the second tab is affected too.
   - The test therefore guards exactly as before: only while the second tab loads in under about 10 s. My mutant
     without `ownerStore.watch` failed (job 13976200) only because the run was fast.
   - Fix: pause the first tab's time after `_ready(first)` (`clock.pause_at`). Before relying on that, check that
     the waits still work with a paused context clock. Alternatively, assert that the mock saw no `GET state`
     between the Lock and the first tab's lock. Confirm that the no-watch mutant then fails under a slow load (for
     example with a 15 s sleep before `second.goto`).
3. **Activity can still have a gap, and the default list now grows** (`panel-activity.js:17-24`).
   - `known` is only contiguous if the page sees every tail state. A hidden tab's timers are throttled to about one
     per minute. With 5 agents at 6 calls a minute, 30 records can arrive between two answers, so the 20-record tail
     skips some. Show all then pages from the oldest known id, and the middle stays missing.
   - Separately, without Show all the list is no longer "the newest 20": it keeps every record seen since load, up
     to 500. That 500 is not labelled as chosen.
   - Fix: when a new tail shares no id with `known` (and `known` is not empty), fetch once with `before` set to the
     new tail's oldest id and merge, or mark the break. Label `KNOWN_MAX` as chosen. Decide whether the closed list
     shows at most 20.
4. **The kind table is hand-listed and pulls five schema modules into the agents boot** (`panel-kinds.js:5-15`).
   - `schema/cell-count.js`, `cell-gene.js`, `cell-grouping.js`, `gene-set.js` and `gene-signature.js` are imported
     nowhere else on the page (grep). Through this file, `boot.js` now loads them and their imports.
   - A panel type added later silently reads "Panel".
   - Fix: a Node test that every `static/js/panels/schema/*.js` whose `descriptor` has a `type` is in the map (the
     mutant is one import dropped). Optionally, a lazy import on first use.

## Nits
- `view-upload.js:47-50`: the `RESEND_MS` doc comment sits between `createViewUploader`'s JSDoc and the function, so
  that JSDoc now documents the constant.
- `admin/agents.js:81-82`: if `ctx.onChange()` throws, `revoking` stays true. Harmless today because `users.js`
  remounts the panel, but a `try/finally` costs nothing. A confirm on another row during a revoke is dropped
  without a word.
- `panel-waiting.js:24`: the caption "Why, and the plots, as … wrote them" shows even when `why` is empty.

## Security (delta)
- **Owner token.** Unchanged paths. Lock still sends the header before clearing. The new `apply` guard cannot drop
  a token.
- **Agent text.** There is still no `innerHTML`, `insertAdjacentHTML`, `outerHTML` or `document.write` in
  `static/js/agents/` or `admin/agents.js` (grep). New agent text (titles, reason) reaches the DOM only through
  `h(…, {text})`, cleaned (`oneLine` to 100 for titles, 160 per line; `cleanBlock` to 300 for the reason).
- **Nothing on the address.** No change touches the URL. The `--local` line carries the instance id, which is
  public (`hello`).

## Runs
- Local Node (`ulimit -v 8G`, `timeout 300`): `agents-*.test.mjs` and `admin-agents.test.mjs`, 70/70 pass.
- Node mutants on a scratch copy, each failing exactly one test: poller line 63, uploader resend, `revoking`
  guard, `host_known !== true`.
- Gate 13976198, `node` at eacd2af1: lint 0 errors and 178 warnings (cap 178); 5,703 Node tests pass; rc 0.
- Gate 13976199, `pytest test_agents_page.py` at probe commit 95c41e9b (eacd2af1 plus two appended probes): 53 lane
  tests pass. Both probes fail as described in low 1 and low 2.
- Gate 13976200, mutant 1ea97798 (probe, minus `ownerStore.watch`, with panel-activity from 6353c77c): both target
  tests fail.
- The probe and mutant commits exist only as unreferenced objects (made with `commit-tree`). No branch or working
  tree changed.
