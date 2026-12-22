# Amendment 3 to design-092-agents.md: drawings for agents are made in the user's browser

2026-12-11, after the operator: "plots should always be drawn by the browser; could the client browser be doing
this in the background, maybe with an indication in the agent button and window, and send it back to the server
that forwards it to the agent?" Agents should make visuals without changing the user's interface, to check a
proposal before suggesting it and to make plots the user asked for; and what an agent makes should relate to code.

Amendments 1 and 2 stay as written. This one **replaces** amendment 1's server-side rendering (step 3 of its
proposal handling, the setting `agent.render`, the "Rendering" row of its deployment table, question 7) **and
removes the 0.9.4 server render lane**. It adds one permission scope, one page route, a queue and three tools.
Read against `0e2bbcfb`; nothing was run. Three points I could only read, not try, are marked "to verify".

## Summary

1. The server never draws. It queues a drawing request for the user; one of the user's open pages draws it in a
   **stage frame**, a hidden second copy of the app inside the page, and uploads the images and the state JSON; the
   server hands them to the agent.
2. The stage frame runs the code `annzarro export` already drives (`window.annzarroHeadless`: open a set staged,
   one plot at a time, settle, export, close). No new renderer, and the visible view, its history, its address and
   its autosave are not touched.
3. The sequencing that Python does today moves into the page as one function, so the command line and the lane
   cannot drift.
4. A new scope, **Images**, per agent and dataset. Without it each drawing asks the user. With it drawings run
   unasked but never unseen: the Agents button shows "Drawing for <agent>…" with Cancel.
5. One drawing at a time per user. It starts when the page is idle and waits between plots while the user works.
6. No page open: the request waits and the agent is told `waiting_for_browser`. The desktop app uses a hidden window.
7. SVG carries exact coordinates, so it counts as values, not as an image.
8. Every result carries its panel set, an `export_panels` snippet and the recipe embedded in the image.
9. Honest limit: a stage frame shares the page's thread. A single large plot can make the page stutter while it
   is drawn. The lane yields between plots, not inside one.
10. Phasing: I recommend 0.9.3 as "agents that read and draw" and proposals in 0.9.4 (below).

## "Always drawn by the browser", in three places

| Where | Who draws | Stays? |
|---|---|---|
| The agent channel of a server | the user's own browser, in the stage frame | new |
| The desktop app | the app, in a hidden window | new |
| `annzarro export`, `panel-sets check --render` on a command line | a headless Chrome or Edge on the machine that runs the command | yes, unchanged |

All three are the AnnZarro client in a real browser. There is no drawing in Python and, with this amendment, no
browser on a server. The command-line path remains the one for pipelines and for agents that have the files; the
lane is for agents that only have the channel.

## The stage frame

**Why a frame and not a hidden container in the page.** A panel set brings its own focused cell and gene, subset
and possibly dataset, and panels refer to each other by id. In the page these are singletons. Drawing a second set
inside the same document would either disturb the view or need every panel to be made independent of them. A
same-origin frame that loads the app again has its own of everything, and is exactly what the headless export
drives.

- **Address.** `GET <root>/agent/stage?dataset_path=…`: the app's page with a stage flag. It is the only document
  that may be framed, and only by this origin (`frame-ancestors 'self'` for this route; `'none'` stays everywhere
  else, `policy/csp.py`). It refuses to start unless `window.parent` is the app on the same origin with an agent
  drawing claimed.
- **Stage mode writes nothing that persists.** No autosave, no last sessions, no recent datasets, no remembered
  ticks, no address history. Browser storage is written from many modules today, so this is one switch at the
  storage helpers plus a test that fails on any write from stage mode (to verify: that every write goes through
  them).
- **One driver.** The loop inside `export_panels` (size, stage, settle, retry once after clearing the cache, export,
  unstage) becomes `annzarroHeadless.run(doc, options, {resize, progress})` in `app/headless.js`. Python calls it
  with a `resize` that sets the browser window; the page calls it with a `resize` that sets the frame's size. The
  per-panel result is the `inspect()` record of the original design (state, coverage, notices, drawn facts) plus
  the images.
- **The user's session.** The frame's requests carry the user's cookie, so they have the user's access, pass the
  user's cost tiers and count against the user's lanes and read guard. A computation the server would ask about
  first, and a "Load all?" question, end that panel as `question` with the app's words. Nothing is answered.
- **Memory.** The frame's own guard and export check apply as in any page. Before each plot the lane also asks the
  visible page's guard; if the page is near its ceiling the plot is refused with that sentence. The frame's data
  cache is capped low and emptied after each request, and the frame is removed after a minute without work. A
  drawing takes its place in the page's queue of heavy draws (`utils/draw-turns.js`), so it never runs beside one
  of the user's.
- **Yielding.** A request starts when the page has had no input for 2 seconds and has no load in flight. The check
  is repeated before every plot. Input during a plot does not interrupt it (a draw is one task); the lane then
  waits. This is the stutter of point 9, and the reason for the per-plot time limit below.
- **Sizes.** `purpose: "check"` draws each open plot at the size its tile would have in a 1440 by 900 window, scale
  1, PNG, and composes `layout.png` from them at their places (a canvas, no screenshot: a page cannot take one).
  `purpose: "figure"` draws at the panel's Export settings or the request's width, height and scale, as the Export
  button would.

## The flow

```text
agent: render(dataset, set, purpose, panels?, formats?, reason)
  server: authenticate, scope, limits; clean; check tiers 0-2 (an error ends here, with findings)
          queue {id, user, dataset, document hash, state: queued}
  page:   sees it in GET /agent/state; asks the user unless the agent has Images for this dataset
          claims it (compare-and-swap, a lease renewed every 10 s)
          stage frame: run(doc) → per panel: images, state, coverage, notices
          uploads each panel as it finishes; marks done
agent: get_render(id) / wait_for_render(id): status, per-panel JSON, images
```

States: `queued` → `waiting_for_browser` | `waiting_for_user` (consent) | `waiting_idle` → `drawing (k of n)` →
`done` | `partial` (some panels failed or were refused) | `declined` | `cancelled` | `expired` | `failed`. The agent
sees the state and, where the page said one, the reason in the app's words.

**No page open.** The request waits up to 10 minutes as `waiting_for_browser`, then expires with "No AnnZarro page
that could draw it was open." The agent can tell the user to open one. An agent with the files can use `check --render`
instead.

**Several tabs.** Any page of the user can draw any dataset the user may open, because the frame opens it itself.
Order of preference: a visible tab on the same dataset (its HTTP cache is warm), then any visible tab, then, after
10 seconds unclaimed, a hidden tab (browsers slow hidden tabs; the settle logic already has a guard for frames that
are never painted, to verify under throttling). The claim is single; a lease that lapses (the tab closed) returns
the request to the queue once.

**Proposals.** A proposal is no longer drawn by the server. An agent that wants the user to see a picture on the
card draws first and passes `render: <id>` with the proposal; the server accepts it when the document hashes are
equal. Without it the card shows the difference only, and Preview draws in the view as before.

## Permissions

Amendment 1 gave an agent structure and statistics. The scopes become three, per agent **and dataset**, shown in the
agent's row:

| Scope | The agent receives | Default | On shared servers |
|---|---|---|---|
| **Structure** | names, kinds, level counts, ranges (`describe_dataset`) | with Allow | as set by the user |
| **Images** | PNG, JPEG or WEBP drawings of this dataset, with their state and coverage | off; each drawing asks | allowed unless the admin sets `agent.images: off`; the admin can make it ask always |
| **Values** | SVG drawings (exact coordinates), and later any tool that returns numbers | off | off, and not offered, unless the admin sets `agent.values: on` |

A drawing is a picture of the user's data that leaves the server to wherever the agent runs. The consent text says
so. Without the Images scope a request shows a card:

> **Claude Code wants to draw 3 plots of bm_aging_annzarro.zarr and receive the images.**
> Why: "To check the composition view before I propose it."
> Cell Count Plot "Cells per sample", Cell Plot "UMAP by cell type", Cell-Gene Plot "Markers"
> [ ] Always allow images of this dataset for this agent
> **Draw** · **Decline**

Never, at any scope: answering a question of the page, drawing a dataset outside the grant, drawing while the user
has paused agents.

## Status in the interface

- **Button.** A new state between Connected and Waiting: a progress ring, "Agents: drawing 2 of 3 plots for Claude
  Code". A request that needs consent is the Waiting state ("Agents: 1 request is waiting").
- **Panel**, at the top, while a drawing runs: `Drawing for Claude Code… Cell Plot "UMAP by cell type" (2 of 3)`
  with **Cancel**. Cancel stops before the next plot and discards what was not yet uploaded. Waiting for the page
  to be idle reads "Waiting until you pause" with **Draw now**.
- **Drawn for you**, a new section under Waiting for you: the last results as thumbnails with the agent, the time
  and the description; each has **Download**, **Copy Python**, and **Add to view** (the panels arrive closed in
  Current panels, as an `add`). This is how a plot the user asked for reaches them without opening in the view.
- **Activity** gains "drew 3 plots of <dataset> (images sent)" and "drawing declined" records; the audit log gets
  the same with the document hash, the panel ids, the sizes and the byte count, never the images.
- Three Cancels in a row for one agent pause it, with a notice: "Claude Code is paused: you cancelled its last 3
  drawings. Resume in Agents."

## Limits

| Limit | Value | Setting |
|---|---|---|
| Drawings at once per user | 1, first come first served across agents | fixed |
| Queued per agent | 1 running and 1 waiting; more is `429` with the seconds to wait | fixed |
| Per agent per hour | 20 requests, 60 plots | `agent.renders_per_hour` |
| Plots per request | 12 | fixed |
| Time per plot, per request | 120 s, 10 min | `agent.render_plot_s` |
| Image side | 8,192 px (the export's limit) | existing |
| Upload | 8 MiB per image, 32 MiB per request; type checked by content, size read from the image header | `agent.render_max_mb` |
| Formats | `png` (default), `jpeg`, `webp`; `svg` only with Values | |
| Kept | 30 minutes in `<state_dir>/agent-renders/`, readable only by that grant and that user; 128 MiB per user, oldest first | `agent.render_keep_min` |
| Waiting for a browser, for consent | 10 minutes | fixed |

The MCP tool returns check images inline (they are at most tile size). Figures are returned as references; the
stdio bridge (`annzarro mcp --connect`) fetches them into a local folder and returns the paths.

Abuse: every limit above is per grant; a flood costs the server a queue entry and the user nothing until a page
claims, and the user's Pause, Cancel and the automatic pause end it. Uploads are accepted only from the page that
holds the claim, for the panels of that request, once each.

## Code linkage

Each panel of a result carries:

```json
{"panel": "cell-count-b", "image": "…", "state": "ready", "coverage": {…},
 "panel_set": {"sha256": "9c1f…", "document": {…}},
 "recipe": "embedded",
 "python": "from annzarro import export_panels\nexport_panels(\"bm_aging_annzarro.zarr\", \"composition.json\", panels=[\"cell-count-b\"], formats=(\"png\",), width=1200, height=800, scale=2, out=\"figures\")",
 "cli": "annzarro export bm_aging_annzarro.zarr --from cell-count-b.png",
 "drawn_by": {"browser": "Chrome/131.0.6778.86", "annzarro": "0.9.3", "for": "Claude Code"}}
```

- The **panel set** is the recipe: the cleaned document the server validated, with its hash.
- The **image** has the recipe embedded exactly as an exported figure has (`embedRecipe`: a PNG text chunk, an SVG
  metadata element), so `annzarro export DATASET --from FIGURE` redraws it and `read_recipe` reads it. The recipe
  records the browser that drew it, as now.
- The **Python snippet** names the dataset by its name in the data directory; the user puts their path. **Copy
  Python** in the panel gives the same text.
- A drawing made in the user's browser uses their graphics card, so it is not bit-identical to one from the command
  line (software rendering). The result says which browser drew it; the snippet is how to get the reference figure.

## The desktop app

A hidden window of the app loads the stage address. It is its own process, so drawing never stutters the main
window, and it works while the main window is minimised. The app must be running. Status, consent, Cancel and
limits are the same. The wording is "AnnZarro draws in the background".

## Security additions

| Threat | Mitigation | Residual risk |
|---|---|---|
| Pictures of data leave to the agent | the Images scope per dataset, off by default; consent text names the agent, the dataset and the count; admin switch; audit record per drawing | a user who allows it has shared pictures of that dataset with the agent's operator |
| Exact values through SVG | SVG needs the Values scope | values can be estimated from a picture's axes; inherent in Images |
| A crafted set attacks the page that draws it | cleaned and checked on the server first; drawn by the same code that opens any link; the frame is same-origin and gets no powers the page lacks | a client bug reachable by a set is reachable by a pasted link today |
| The stage frame used for clickjacking | only `/agent/stage` may be framed, only by this origin, and it refuses to run without a claimed drawing | none known |
| A forged upload plants a false image | uploads need the user's session and CSRF token, the claim's lease and a panel of that request; one upload per panel | a user's own page could lie to their own agent |
| Flooding | the limits table; Pause; automatic pause | nuisance until paused |
| The lane makes the user's browser work for someone else | visible status always; Cancel; idle start; per-plot time limit; the same guards as the user's own plots | stutter during one large plot |
| The stage writes into the user's stored sessions | stage mode never persists; a test asserts no storage write, no history entry and an unchanged address and autosave after a drawing | to verify in implementation |

## Surface added

- MCP: `render(dataset, set, purpose, panels?, formats?, width?, height?, scale?, reason)`, `get_render(id)`,
  `wait_for_render(id)` (at most 25 s), `cancel_render(id)`. `propose_view` takes an optional `render`.
  `check_panel_set` is tiers 0 to 2 only.
- Page routes (cookie and CSRF): `POST /api/v1/agent/renders/<id>/claim | heartbeat | decline | done`,
  `PUT /api/v1/agent/renders/<id>/panels/<panel>` (the JSON and the images), `GET /api/v1/agent/renders/<id>/…` for
  the Drawn for you section. `GET /agent/stage` is the frame's document.
- Settings: `agent.images`, `agent.values`, and the limits above. `agent.render` is gone.

## Phasing

The lane adds about 10 agent-days and removes the 3 of the server render lane. Putting it into 0.9.3 beside
everything in amendments 1 and 2 would make that release about 32 days with two new kinds of risk at once. I
recommend ordering by risk instead: first agents that can **read and draw**, then agents that can **propose**.

| Release | Holds | Agent-days |
|---|---|---|
| **0.9.2** | as amendment 1 (17), plus moving the export loop into the page as `run()`, used by `export` and `check --render` | 18 |
| **0.9.3** "read and draw" | grants, tokens, pairing, `/mcp` with the read tools (4); Agents button and panel without proposal cards (4); bridge and `agent connect` (2); audit and activity (1.5); reachability, amendment 2 (3); **the lane**: stage route, stage mode and its no-persist test (1.5); page lane: claim, idle gate, progress, Cancel, upload (2.5); queue, store, limits, tools (2); status, consent card, Drawn for you (1.5); scopes Images and Values (0.5); tests, including "the view is untouched" and a stutter measurement (1.5); security tests and red-team pass (3) | 27 |
| **0.9.4** "propose" | proposal store and tools, card with the difference, Preview with Keep and Discard (5); levels above Ask (2); desktop hidden window and endpoint file (2); security re-test (1) | 10 |
| **0.9.5** | accessibility layer with `controls.json` (4); guides (5) | 9 |
| Later | OAuth; value tools; "do it for me"; WebMCP | |

If the operator wants proposals in 0.9.3 as first directed, the alternative is 0.9.3 = channel and proposals (22)
with drawings made only at Preview, and the lane in 0.9.4 (10). I advise against it: an agent would then propose
views it has never seen.

## Open questions for the operator

1. **A hidden frame of the app as the stage**, accepting that one large plot can stutter the page while it draws?
   Recommended: yes. It is the only way to reuse the export path without disturbing the view; measure the stutter
   in 0.9.3 and cap it with the per-plot time limit.
2. **Images as a scope per agent and dataset, off by default, each drawing asking until it is ticked?**
   Recommended: yes.
3. **SVG counts as values.** Recommended: yes.
4. **Check drawings at tile size with a composed layout image**, since a page cannot take a screenshot of itself?
   Recommended: yes; the true screenshot stays in `check --render` on the command line.
5. **Hidden tabs may draw after 10 seconds unclaimed.** Recommended: yes; otherwise a user who switched to their
   chat window gets nothing.
6. **Drop server-side rendering entirely**, including the setting? Recommended: yes. One way to draw per place.
7. **Order: read and draw in 0.9.3, propose in 0.9.4.** Recommended: yes.
8. **Results kept 30 minutes, 128 MiB per user.** Recommended as stated.
9. **A "Drawn for you" section with Download, Copy Python and Add to view.** Recommended: yes; it is the user's
   half of "make me a plot".
