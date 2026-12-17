# Re-review: M2 page lane (`nexus/v0100-m2-page` at 6353c77c)

Fresh independent reviewer, 2026-12-11 (HANDOVER 9a, second pass). Scope: `git diff caadcf1f 6353c77c` (the lane's work on
top of the integration branch it last merged: `static/js/agents/*`, `static/js/admin/{agents,users,admin-api}.js`,
`templates/{index,admin}.html`, `admin/pages.py`, the off-means-absent and agents-page tests, `agents_mock.py`, the Node
suites), with the fixes since the first review (`git diff 5588ceaa 6353c77c`) read line by line. Read against HANDOVER
4, 5, 9a and 9b; amendments A1 to A5 where they touch the page; M2-CONTRACT with C1 to C10 and **3b**; D4. Cross-lane
facts were taken from `origin/nexus/v0100-m2-core` 1334c7b8 and `nexus/v0100-m2-draw` 0b26c2f7, fetched 2026-12-11
~22:55 PT.

**Counts: 0 high, 1 medium, 7 low (new).** Every first-review finding the lane took on (H1, H2, M1 to M3, L1 to L3,
L5, L7) is fixed, and I reproduced each scenario against the new code (table below). L4 and L6, left for the design
agent, **do not block the merge** (reasons at the end).

## First-review findings: verified

| # | Status | How it was checked |
|---|---|---|
| H1 Resume all | **fixed** | `panel.js:47` sends `pauseAll(!state.paused)` and `api.js:110` posts `{"paused": bool}` (3b). The mock now keeps the user's switch apart from each grant's own pause (`agents_mock.py:51, 135`). `test_pause_all_and_revoke_all_in_the_foot` asserts one `pause-all` with `false`, **no** `grants/g1/resume`, and disabled row controls while all are paused, so a per-grant-resume mutant fails it. |
| H2 Lock | **fixed** | `controller.js:110-115` sends `DELETE owner` with the header (the store is read before `gotLocked` clears it), then locks whatever the answer. `owner.js:51-54` uses memory only when storage is missing or throws. The `storage` listener is at `owner.js:74-78` and `controller.js:118`. The tests assert the header value and `mock.token is None` (the mock refuses a locked token, as 3b asks), the "did not answer" sentence and the second tab. Residual race: new L1. |
| M1 proxy password | **fixed** | `panel-connect.js:16, 19, 40`: only a value that passes `validateProxy` is saved or loaded. The test checks `localStorage` after typing credentials. |
| M2 stage frame | **fixed in the page** | Template `agents_on and not stage` (`index.html:26, 534`); `boot.js:18, 21` returns on `meta[name="annzarro-stage"]`, the name the drawing lane emits (m2-draw `index.html:19`). Browser test injects the meta. The template half is untested at this tip: new L2. |
| M3 key in the address | **fixed (Chromium/WebKit 27)** | `boot.js:26-31` takes the key out synchronously, before `hello`, inside `ownNavigation`. Tests cover a failed `hello` and a key plus `?dataset_path=…#view=…` (one page load). Residual in browsers without the Navigation API: new L3. |
| L1 port 0 | **fixed** (`connect-prompt.js:121-124`); `https` stays a design question, as the first review said |
| L2 cadence | **fixed** (`polling.js:15`: all five busy statuses) |
| L3 scope defaults | **fixed** (`panel-agents.js:13, 15, 18`; mock `ask` at Allow); test `test_a_grant_at_on_under_the_ask_cap…` |
| L5 mock | **fixed** (bearer only; user-level pause; `ask` at Allow; `always_offered` modelled; `before` cursor) |
| L7 focus and nits | **fixed** (radios keep focus, with a test; Activity uses `repaint`; allow-dialog comment; typographic quotes in the unlock dialog; off-test docstring; Node test title; `auth/me` asked once, never guessed) |
| 3b tunnel `<port>` | done (`connect-prompt.js:195-196`); the stale-token sweep `dropOthers` is tested |
| 3b Activity paging | done: `before` is sent back as it came; **Show all** disappears on `null` (test pages 2, 2, 1) |
| C6 consent card | the tick now follows `render.always_offered` (`panel-waiting.js:16`), which m2-draw emits (`render_routes.py:192`, `agent.images == "on"`) |

## Medium

### M1. The page never sends an unchanged view again, but the server forgets it after 30 minutes
- `view-upload.js:59-60`: the uploader sends only when the body differs from the last one it sent (`sig === last`),
  for as long as sharing stays on.
- Server-core keeps the upload for `TTL_S = 1800` **from the upload**, then `get` drops it and answers None
  (`views.py:22, 51-53` on m2-core 1334c7b8).
- Scenario: the user ticks "Can see my current view" and reads one view for 30 minutes (polls keep coming at 20 s,
  304 or not, and each reaches `uploader.onState`). After minute 30 the agent's `get_view` finds no view, although the
  page is open, unlocked and sharing. Nothing in the page changes, so it never sends again. The same holds for 3b's
  Lock clause: "another unlocked page with the tick sends its view again at its next poll". It does not; it waits for
  the view to change.
- Reproduced: a Node test drives `createViewUploader` with the same state 100 times (33 minutes of 20 s polls) and
  gets exactly one `send`.
- Fix: send again when the last successful send is older than a bound well under the TTL (say 10 minutes; label it
  chosen), or keep `last` together with its time. Add a Node test with an injected clock: same body at t = 0 and
  t = 11 min gives two sends. (A server-side "the view is gone" signal in `state` would cover Lock elsewhere at once,
  but that is a contract change for the design agent. The time bound alone is enough for M2.)

## Low

1. **A poll answer that lands after Lock unlocks the button again** (`polling.js:60-63`, `controller.js:80-89`).
   `lockNow` stops the poller and awaits `DELETE owner`, but a `GET state` already in flight (2 s cadence while the
   panel is open, which it is when Lock is pressed) still runs `onState` on its answer. If that answer arrives after
   `gotLocked`, `apply` sets `mode = 'ready'`, `button.show()` clears the lock icon and the stage hook starts with a
   null owner. Because the poller is stopped, nothing corrects it until the user acts and gets `locked`. It fails
   safe (the server refuses everything), but the user who just pressed Lock sees an unlocked button. The same race
   exists on the `storage`-event path. Reproduced in Node: `kick()`, `stop()`, then the answer resolves and
   `onState` runs. Fix: in `tick`, `if (stopped) return;` before `onState`; in `apply`, return when
   `mode === 'locked'`.
2. **The template's stage guard has no test that can fail.** At this tip `stage` is never set, so a mutant that drops
   `and not stage` from `index.html:26, 534` passes everything. The browser test exercises only the `boot.js` guard.
   Fix at the merge with m2-draw: a served-page test that `render_index(stage=True)` (or `GET <root>/agent/stage`)
   holds neither `js/agents/boot.js` nor `css/agents.css`. Flag this to the integrator.
3. **The key is removed with `location.replace`, which still reloads in a browser without the Navigation API**
   (`boot.js:30`). `ownNavigation` marks only the synchronous `navigate` event. The fallback in
   `view-history.js:314-320` listens for `hashchange`, which fires later. The new entry's `history.state` is null, so
   the fallback calls `reloadForLink` on an address with `?dataset_path=…#view=…` and reloads mid-exchange (the M3(b)
   scenario). Chromium and the pinned WebKit 27.2 both have `window.navigation` (checked), so this affects Firefox
   before 147 and Safari before 26.2 only. It stays latent while `start` emits a bare `#owner=`. 3b agreed to
   `location.replace`, which is why this is low. Fix: `ownNavigation(() => history.replaceState(history.state, '', clean))`.
   It replaces the entry just the same, keeps the key out of Back, and fires no `hashchange`.
4. **Activity loses records after Show all** (`panel-activity.js:17-21`). The list is the live
   `state.activity_tail` (newest 20) plus the pages fetched with `before`. When new records arrive, the tail's oldest
   entries fall out of it, and they were never in a fetched page (those start below the tail's last id). The list
   then has a gap. 3b asks the server for "none missing"; the page should keep it too. Fix: once Show all is used,
   keep every tail record seen in an accumulated list (dedupe by id).
5. **Users page, the Revoke panel** (`admin/agents.js`):
   - (a) `:50`: a `pending` row reads "allowed <date>".
   - (b) `:89`: the confirming **Revoke** stays enabled while the POST runs, so a double click posts twice (the second
     returns `409 already_ended` as a red toast). 3b says "posts once".
   - Fix: "asked <date>" for pending rows; disable the confirm button until `onChange` resolves.
6. **The second-tab Lock test can pass without the `storage` listener**
   (`test_a_second_tab_locks_when_the_first_locks`). The first tab polls at 20 s and the wait is 10 s, so it is
   guarded only while the second tab loads in under about 10 s. Under gate load the 20 s poll can land inside the
   window and lock the first tab by `locked` instead. Fix: also assert the first tab locked without sending a new
   `GET state` (record the mock's state-request count at Lock), or stop the first tab's timer.
7. **Nits.**
   - `controller.js:113`: "AnnZarro did not answer" is also shown on a 5xx, which is an answer. Use `error.status ===
     undefined` (network) for the note.
   - `panel.js:5` lists the order with "Drawn for you" after Connect, which is L4's placement, unchanged.

## L4 and L6 (left for the design agent): neither blocks the merge

- **L4, fit with A3.**
  - **Draw now** is missing from "Waiting until you pause" (`panel-waiting.js:48`). m2-draw registers no `drawing`
    hook and has no Draw now either (grep at 0b26c2f7). So M2 as a whole lacks it. It is a convenience: the drawing
    proceeds when the page goes idle, and Cancel exists.
  - "Drawn for you" sits after Connect instead of under Waiting for you (`panel.js:33`). This is a one-line move;
    worth doing before the merge, but cosmetic.
  - Raw panel type ids in the card are cosmetic.
  - None of these touches security or a contract shape. They are a follow-up issue.
- **L6, `--local` without `--instance`.** m2-bridge (`local.py:94`) refuses when the user runs two servers: "More
  than one AnnZarro of yours is running here; name one with --instance." So the failure is closed, and an agent can
  never reach the wrong server. The cost is one round trip to the user. With one server the command is right as
  written. Adding `--instance <full 32-hex id>` to the `--local` line matches D4 ("the commands in it carry the full
  32 characters") and costs nothing; I recommend the design agent rule it so, but the merge does not wait on it.
- **L1's `https` question** is in the same position: A2's table says `http://127.0.0.1`. Not blocking.

## Checked and sound (new code)
- **Owner token.**
  - It goes only in `X-AnnZarro-Owner`: never a cookie, never `Authorization`, never in a URL, a log or the DOM.
    The only `console` call is `boot.js:52`, which logs the error object of a failed start.
  - Lock sends the header before clearing. The `storage` handler fires on removal only.
  - `dropOthers` removes only `annzarro-agent-owner:*` keys of other instances, and the test keeps an unrelated key.
- **Agent and dataset text.** There is still no `innerHTML`, `insertAdjacentHTML`, `outerHTML` or `document.write`
  in `static/js/agents/` or `admin/agents.js` (grep). The admin panel frames and `oneLine`s the agent's name, and its
  Node test feeds markup.
- **The view upload and the tick.** `viewSharing` gates every send. Pause all resets `last`, so the view goes again
  on Resume all. Only `dormant` leaves the page from the filter intent.
- **Off means absent.** The admin page carries `meta[name=annzarro-agents]` only when agents are on, and holds no
  agent word when they are off (new server test). The Users page asks nothing without that meta, and shows nothing on
  a 404.
- **Admin list (C9b).** Revoke is on `pending` and `allowed` rows only. No other control exists (a Node test counts
  the buttons). The ask comes first, then one list re-read.

## Runs
- Local: `node --test annzarro/tests/js/agents-*.test.mjs annzarro/tests/js/admin-agents.test.mjs`: 65/65 pass
  (`ulimit -v 8G`, `timeout 300`).
- Reproductions (scratch Node test, not committed): uploader one send in 100 identical states (M1); poller `onState`
  after `stop()` (L1). Both behaved as described.
- WebKit 27.2 (pinned `pw-browsers/webkit-2370`): `typeof navigation.addEventListener === 'function'` (L3 scope).
- Gate 13975926, `node` mode at 6353c77c: lint 0 errors, 178 warnings (the cap); 5,698 Node tests pass; rc 0.
- Gate 13975925, `pytest test_agents_page.py test_agents_off_means_absent.py` at 6353c77c: 67 passed, rc 0 (green: every finding above is a gap the tests do not reach).
