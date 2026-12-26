# Review: M2 page lane (`nexus/v0100-m2-page` at 5588ceaa)

Fresh independent reviewer, 2026-12-11 (HANDOVER 9a). Diff reviewed: `git diff 2641c1a8 5588ceaa` (33 files, +3223/-6):
`static/js/agents/*`, `static/css/agents.css`, `templates/index.html`, `static_routes.py`, the off-means-absent and
agents-page tests, `agents_mock.py`, three Node suites. Read against HANDOVER 4, 5, 9a, 9b; A1 (button/panel, how the
page learns), A2 (all), A3 (status, consent card), A4 (unlock, locked state, owner warning); M2-CONTRACT with C1 to C10;
design-0100-filter-intent M2 table; DECISIONS-review D4. Cross-lane claims were checked against the server-core
(`nexus/v0100-m2-core` e0e5d64e) and drawing (`nexus/v0100-m2-draw`) tips as fetched 2026-12-11 ~21:45 PT.

**Counts: 2 high, 3 medium, 7 low.** Each finding was verified by reading both sides of the code path named; runs are
listed at the end.

## High

### H1. After **Pause all agents**, nothing in the page can resume them
- `static/js/agents/panel.js:21-23, 52`: "Resume all agents" calls `grants/<id>/resume` for each allowed grant.
- Server-core clears the user-level pause only through `POST pause-all {"paused": false}`
  (`annzarro/server/agent/page_routes.py:152-161` on m2-core), and reports every grant as
  `paused = grant.paused or user_paused` (`grants.py:84`).
- Scenario: the user presses Pause all, then Resume all. Each per-grant resume succeeds, but `state.paused` stays true.
  The button stays "Agents: paused", every row still says "Paused" with a dead **Resume**, `PUT view` answers 409, and
  every tool is refused. The only way out is a revoke.
- Why the tests are green: the mock's pause-all sets each grant's own flag (`agents_mock.py:121-129`), and
  `test_pause_all_and_revoke_all_in_the_foot` never resumes.
- The root cause is a contract gap. Section 3 has `POST pause-all` and no resume shape, and the two lanes each made one
  up.
- Fix:
  1. The design agent fixes the shape in the contract (core's `{"paused": false}` body is the smallest change).
  2. The page sends it.
  3. The mock models the user-level flag the way core does.
  4. A browser test runs Pause all, Resume all, and checks the `idle`/`allowed` state.

### H2. **Lock** does not end the owner token
- A4 "Unlocking a page" says: "The token ends when the server stops, or with **Lock** in the panel."
- `controller.js:106-109` (`lockNow`) only stops the poller and clears page storage. Server-core already has
  `DELETE /api/v1/agent/owner` behind `page_guard` ("the token this request carries ends at once",
  `owner_routes.py:45-56` on m2-core), and the page never calls it.
- `owner.js:51-54` adds a second problem: `get()` falls back to the in-memory copy when storage is empty. So a second
  tab that unlocked itself stays unlocked after Lock in the first tab.
- Scenario: the user presses Lock and believes the page can no longer Allow agents. Any copy of the token stays valid
  until the server stops: another tab, the stage hook's `owner` value, an extension or devtools. The owner token is the
  strongest page credential, since it can Allow.
- `test_lock_in_the_panel_returns_to_the_locked_state_and_forgets_the_token` asserts only the localStorage removal, so
  it would pass with no server-side lock at all.
- Fix:
  1. `lockNow` sends `DELETE owner` with the header, then clears.
  2. Use memory only when storage throws, not when it is empty.
  3. Optionally, a `storage` event listener locks the other tabs.
  4. The test asserts the DELETE was sent with the old token.

## Medium

### M1. A proxy password typed into the Connect field is stored in localStorage
- `panel-connect.js:300` saves `answers.proxy` on every keystroke, before `validateProxy` runs. `loadAnswers`
  (`:254-256`) restores the value into the field on the next visit.
- Scenario: typing `socks5://user:secret@127.0.0.1:1080` leaves `secret` under `annzarro-agent-connect-answers`
  indefinitely, readable by any same-origin script. This happens even though the field "refuses credentials" (A2
  security notes).
- `test_connect_on_a_network_address_asks_about_reach_and_the_proxy_field_refuses_credentials` checks only the prompt
  text.
- Fix: persist only a value that passes `validateProxy`, and drop any stored value that fails it on load. Add a test
  assertion on `localStorage` after typing credentials.

### M2. The stage frame will run the Agents interface after the merge with the drawing lane
- The drawing lane renders the stage document from `index.html` (`render_index(stage=True)`, m2-draw
  `static_routes.py:24-40`; `stage.py:19`). This lane guards the script and CSS with `{% if agents_on %}` only
  (`templates/index.html:26, 534`).
- Merged as is, `boot.js` runs inside the hidden stage frame. Same origin means the same owner token. It then:
  1. starts a second poller at 2 s;
  2. starts the stage hook again inside the stage;
  3. runs a second view uploader. While `see_view` is on, it sends `PUT view` with the stage's address, which is the
     agent-requested view, not the user's. That overwrites the upload `get_view` presents as the user's current view.
- Latent at this tip, and certain at the merge unless the integrator notices.
- Fix: in the template, `agents_on and not stage`. Defensively, `boot.js` returns at once in a frame, or when
  `meta[name=annzarro-stage]` is present. Add a served-page test with the stage flag.

### M3. The unlock key can stay in the address, and the way it is removed can reload the page
- `boot.js:21-37` reads and removes `#owner=` only after `await api.hello()`.
  - (a) Any `hello` failure (network, 5xx, a slow start) returns at `:22` with the key still in the address for its 5
    minutes. Meanwhile `syncedLocation` (`utils/deeplink.js:298-311`) keeps every other fragment parameter, so each
    history entry the app writes carries `owner=KEY`.
  - (b) The key is removed with `location.replace`. That is a same-document navigation the app does not own, so
    `view-history.js:_watchNavigation` (`:298-312`) handles it, and `reloadForLink` reloads the page when the address
    holds `?dataset_path=…#view=…`. An address carrying both a view and `owner=` therefore reloads during the exchange,
    and the key is spent or lost.
- Latent today: core's `unlock_fragment` (`owner.py:376-381`) emits only `#owner=`. It becomes live as soon as `start`
  or `panel-sets open` attaches the key to a deep link.
- Fix: take the key out synchronously at module start, before any await. Use
  `ownNavigation(() => history.replaceState(history.state, '', clean))` and keep the key in a local variable for the
  exchange.

## Low

1. **Connect text with no `server_port`.** `connect-prompt.js:185, 191` writes `127.0.0.1:0` into the commands instead
   of refusing, as every other malformed value is refused. The scheme is fixed to `http` even when `reach.https` says
   the server terminates TLS itself. A2's table says `http://127.0.0.1`, so this is a question for the design agent
   rather than a lane defect. Fix: refuse when the port is not an integer; ask the design agent about `https`.
2. **Cadence (C8) misses some drawing statuses.** `polling.js:23` treats only `queued`, `drawing` and
   `waiting_for_user` as busy. `waiting_for_browser` (queued, unclaimed) and `waiting_idle` (claimed) are missing. In
   practice `isActive` usually covers them (a render call updates `last_used`), except under clock skew. Add both.
3. **Scope defaults contradict C6.**
   - `panel-agents.js:107` defaults a missing scope to `images: 'off'`, while C6 makes `ask` the default at Allow.
     `agents_mock.py:108` also sets `off` at Allow.
   - A grant at `on` under an administrator cap of `ask` has no matching option, so the select shows "Off".
4. **Fit with A3.**
   - "Waiting until you pause" lacks **Draw now** (`panel-waiting.js:209`).
   - "Drawn for you" is placed after Agents and Connect (`panel.js:5, 38`); A3 puts it under Waiting for you.
   - Panel kinds show as raw ids (`cell-plot “…”`, `panel-waiting.js:174`) where the A3 card shows "Cell Plot". Panel
     titles are agent text shown quoted but unframed, as A3's own mock-up does.
5. **The mock diverges from the contract it claims to be** (`agents_mock.py:3-7`):
   - it refuses any `Authorization` header (`:75`), while C2 refuses only `Bearer`;
   - the pause semantics differ (H1);
   - the Allow default differs (L3).
6. **The `--local` text carries no instance** (`connect-prompt.js:151`). This matches A4's row verbatim. But
   M2-CONTRACT NOTE 6 (two servers of one user: `--local` asks for `--instance`) and D4 ("the commands in it carry the
   full 32 characters") point the other way. Question for the design agent.
7. **Keyboard focus and nits.**
   - The Connect radios re-render the section on change, which drops focus to `body` (`panel-connect.js:334-336`).
   - The Activity section repaints with `replaceChildren` on every changed state, without the `focusKey` restore that
     `repaint` gives (`panel-activity.js:275`). While an agent is active that happens about every 2 s.
   - `allow-dialog.js:3` says "Nothing is ticked by default", but the datasets are pre-ticked (`:18`).
   - The unlock dialog shows literal backticks (`unlock-dialog.js:12, 18`).
   - `test_agents_off_means_absent.py:4-5` still names the M1 test it replaced.
   - The Node test title says "back off from 40 s", but the first back-off is 20 s.
   - `dormant.js:18` calls `auth/me` on every poll while sharing.

## Checked and sound
- **Owner token.** It is sent only as `X-AnnZarro-Owner`, only on agent routes (`api.me()` sends none), never as a
  cookie and never as `Authorization`. It is stored per instance in localStorage, and a 403 `locked` clears it.
- **Lock icon.** It appears only on loopback addresses.
- **Agent and dataset text.** No `innerHTML`, `insertAdjacentHTML` or `outerHTML` in `static/js/agents/` (grep). All
  agent and dataset text goes through `textContent` and `oneLine`/`cleanBlock`, which strip control and bidi
  characters. The agent's name and reason are framed.
- **View upload.** `PUT view` is gated by `viewSharing` (allowed, unpaused, ticked, not paused globally). Only the
  `dormant` count leaves the page; the browser test searches the body for the dormant column and levels.
- **Contract shapes.** C6 (no "always" tick under the `ask` cap) and C9 (`{see_view}` alone) hold. Polling follows C8
  apart from L2, with ETag and 304.
- **Connect text.** It covers every case of A2's table as A4 revised it. Values are checked by shape and refused, never
  repaired. The proxy has a credentials refusal. The plain-HTTP case makes no code. D4 holds: the full id appears in
  every place and no 8-character prefix stands alone.
- **Off means absent.** With agents off the page has no agent script, stylesheet or word, and makes no agent request
  (server test and browser test).

## Runs
- `node --test annzarro/tests/js/agents-*.test.mjs`: 55/55 pass (local, `ulimit -v 8G`, `timeout 300`).
- Gate job 13972684, `pytest test_agents_page.py test_agents_off_means_absent.py` at 5588ceaa: 56 passed, rc 0 (the suite is green, so every finding above is a gap the tests do not reach).
- Gate job 13972685, `node` mode (lint and Node suites) at 5588ceaa: lint clean, 5688 Node tests pass, rc 0.
