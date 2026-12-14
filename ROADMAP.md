# Roadmap

What we are building next, why, what comes after it, and what we have decided not to build. For what has already
shipped, see the [changelog](CHANGELOG.md). Plans change: this page is updated with every release, and an item is
only promised once it is in a release.

## How we decide

A few rules shape most of the choices below.

- **Every number is computed over all cells, on the server.** AnnZarro is built for datasets of up to about 100
  million cells. A feature that only works on a sample, or only in the browser, has to say so or is not built.
- **No cell is left out without saying so.** When a plot or a table does not count some cells (no value, outside a
  range, a group turned off), it says how many and why.
- **Your view is yours.** Nothing changes what you see without a step you can undo, and anything costly asks first.
- **Links and panel sets describe a view, not its pixels.** A link reopens the same view on the same data, on any
  AnnZarro server or in the desktop app.
- **Small releases, often.** Fixes ship in patch releases as soon as they are ready; larger work collects on a
  branch until it is complete and tested as a whole.

## Released: 0.8.2 to 0.9.3

Between late November and mid December 2026:

| Release | Main changes |
|---|---|
| 0.8.2 | Cell Groupings you can order by hand or by a rule, groups you can add, freeze, reset and turn off, and plots that follow a grouping's order. This covers ordering categories in the Cell Count Plot: turn the column into a grouping and order its groups. |
| 0.8.3 | 3D Cell Plots of millions of cells, with translucent points blended by depth; **Open link…** for links from any AnnZarro server; a look inside a saved panel set before loading it; boxes and violins in the Cell-Gene Plot. |
| 0.8.4 | Panels that can be moved, Undo and Redo for the whole view, filterable menus, and plots that draw once when several settings change. |
| 0.9.0 | Copy a plot as an image, a key list on F1, palettes that describe themselves, and steadier panel layouts. |
| 0.9.1 | Swarms and single genes in the Cell-Gene Plot, panel sets stored inside the dataset, export of a panel set's plots from the command line, and `annzarro store repair`. |
| 0.9.2 and 0.9.3 | A reworked cell filter (levels chosen from a list, operators that fit the column, keyboard use) and fixes. |

## Next: 0.9.4

Being tested now.

- **The pie of the Cell Count Plot shows a grouping as rings**, one ring per factor and the groups outermost. Small
  slices are drawn together only when they are too thin to see, never by a fixed count, and the plot says which.
- **Bin edges of a Cell Grouping come from all cells by default**, so a numeric factor's bins no longer move when you
  change the cell subset. A factor can also take its edges from only the cells the factors above it keep.
- **One editor for bins**, the same in the Cell Grouping and the Cell Count Plot: the distribution with the edges
  drawn on it, thresholds you can drag, the list of bins with their cells, and a bin for values at or below zero
  under log-spaced bins. A binned input of a Count Plot can be turned into a Cell Grouping.
- **The Cell Count Plot names the reason for every cell it does not count**, including cells in no group of a
  grouping, with the grouping's own explanation.
- **Opening a dataset on a slow file system is no longer silent.** A click shows at once that it was received, a
  long wait says so and can be cancelled, and dataset listings fill in their cell counts without holding up the
  list.
- Fixes found while building 0.10.0: files the server writes are readable only by its own account, no library error
  text reaches the browser, and hand-written panel sets and links open as written.

## After that: 0.10.0, AnnZarro for AI agents

AI agents such as coding assistants are good at writing panel sets and exploring a dataset, if they can see what
they are doing. 0.10.0 gives them a way in that keeps you in charge. We are building it in four stages on a
separate branch, and it ships when all four are done. Everything in it is off unless the server's administrator, or
you in the desktop app, turns it on; switched off, it adds no routes and no buttons.

| Stage | What it adds |
|---|---|
| Authoring tools | Command-line commands and a Python API: describe what a dataset holds, list every panel type and setting, check a panel set and see it drawn as your browser would draw it, and hand the result over as a link or a saved set. These work on your own computer with any agent that can run a command, and need no connection to a running server. |
| A channel to the server | An MCP endpoint on the AnnZarro server. You connect an agent from the page with a one-time code and see who asks before you allow it. Agents can read and draw; they cannot act as you. |
| Proposals | An agent proposes a whole view with a reason. Your page shows a preview with the change highlighted, and you accept or decline. Accepting is one step you can undo. An agent can never accept for you. |
| Accessibility and guides | Every control has a name and a role, checked by a test, so agents (and screen readers) can find them. An agent can point you to the controls for a task; you do the clicking. |

**Why this shape.** We considered letting agents drive your open page directly, and decided against it: an agent
that can click for you can also do what you did not want, and you would have to watch it. Instead, agents prepare
and propose, and your page decides. The authoring tools come first because most of the value (a correct panel set
for your question) needs no access to your session at all.

**What we considered and did not choose.**

- **WebMCP**, a proposed browser standard for tools offered by a web page. It is still a browser trial whose
  interface is being replaced, so we wait for it to settle. The accessibility work in the last stage is useful to it
  when it does.
- **Programmatic tool calling**, a feature of some AI model APIs in which the model writes a script that calls an
  application's tools in a loop, and only the script's result comes back to the model. It saves time and context
  when an agent makes many calls. It is not a fit for AnnZarro: it only applies to an application that runs its own
  AI agent, and AnnZarro has no built-in agent and none is planned. Each provider's version is also tied to that
  provider's API, and not every version can call MCP tools. The same benefit is available today with any agent: one script that uses AnnZarro's command line or
  Python API can check many panel sets or survey many datasets and report only the summary, and it runs on your own
  computer, so your data stays there.

## Later

| Item | Status | Notes |
|---|---|---|
| **Gene Count Plot** | Planned | A Count Plot over genes instead of cells. The panel type name is reserved. |
| **WebMCP tools in the page** | Waiting | Describe the app and the dataset, list and open panels, change a panel, undo, all through the same checks as your own clicks, once the standard is stable. |
| **Fixed cell sets** | Deferred | Keeping a cell selection as a set that depends on nothing. Today a link stores how a selection is defined, never its cells. A stored set needs its own design for where the cells live and how they are shared. |
| **Grouping in the browser** | Deferred | Only if measurements show a gain. It would apply when every input is already loaded in the browser, and it would have to give the same result as the server. |

## Not planned

These were considered and left out on purpose:

- Hand-picking cells into a group with a lasso. A cell table's line filter covers this.
- Groups that overlap. A grouping is a partition, and overlaps are what the Venn and UpSet views are for.
- Merging groups by hand, and writing a grouping back into the dataset's store.
- Ranking marker genes.
- Stacked violin and track plots, and box and violin plots in the Count Plot.
- Searching the values inside columns. Search covers field names, titles, descriptions and READMEs.
- A built-in AI assistant. AnnZarro works with the agents you already use instead.
- Drawing plots in a background thread of the browser. It would cost more in complexity and risk than it would gain
  in smoothness.

Ideas and requests are welcome as [GitHub issues](https://github.com/settylab/annzarro/issues).
