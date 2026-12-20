(long-computations)=
# Long computations, refusals and ways out

AnnZarro shows what a store holds and computes a fixed set of summaries on request: a gene score for every cell, the
groups of a {doc}`cell-grouping`, statistics per group and counts. It never runs code of yours, and each of these is
bounded by the server's limits. This page is the one place that explains what a panel does when such a computation is
slow, too large, or not allowed, and what you can press next. {doc}`cell-gene-plot`, {doc}`cell-count-plot`,
{doc}`gene-signature` and {doc}`cell-grouping` link here.

Everything below applies in the same way to a **Gene Signature** or **Gene Table** score, a **Cell Grouping**, a
**Cell-Gene Plot**, a **Cell Count Plot**, and a Cell Plot, Gene Plot or Cell Table that takes a score or a group as a
source. The sentences differ a little in each panel, because each names its own things; the states are the same.

## The cost tiers

Before it reads anything, the server estimates how long a request will take from the stored values it must read (the
store's index gives them), and the panel follows the estimate:

| Estimated time | What happens |
|---|---|
| Up to **1 minute** | The panel computes without asking: an edit is applied a moment after you stop editing, and an edit made meanwhile replaces the one being computed |
| **1 to 10 minutes** | The panel asks first, with **Compute** |
| Above **10 minutes** | The panel refuses, and says why. Where the server allows it, the notice has **Try anyway** |

The limits are the server's (`ask_first_s`, `refuse_s` and `try_max_s`, see
{doc}`../deployment/resource-limits`); an administrator can set them lower. While a new computation waits or runs, the
previous drawing stays as it is, readable and usable, with a badge in the panel's bottom bar (**Updating…** while work is on its way, **Out of date** while a question waits for you), and nothing is exported, copied or saved as a CSV file from it
until the new numbers are drawn.

The estimate counts the stored values to read, so it is an upper bound: measured on a 95.6-million-cell dataset stored by
gene, 200 well-expressed genes read 10.5 billion stored values in about 3 minutes, against an estimate of about 6. Time
left is taken from the values read, not from the genes done, because one well-expressed gene can hold a hundred times the
values of a sparse one.

## What the panel says

Where nothing is drawn yet, work on its way and a question are one line along the top of the empty area, with a bar under it. It says what is read or counted, how far it has got and what is left, with **Cancel** where the work can be stopped. The bar is filled where the page has a count and is a moving band where it has none. Where something is drawn already (a plot, a table with rows, a result) it stays exactly as it is, and a badge in the panel's bottom bar says that it is not the present state: **Updating…** with the count where there is one ("Updating… 61 of 200 genes"), or **Out of date** for a question you have not answered. Click the badge for the whole sentence, **Cancel**, or **Compute** and the tick "Don't ask again for this panel". A table's badge is at the end of its info line, and a result with no bar has it in its bottom right corner; it covers nothing and moves nothing. A quick computation shows nothing: line and badge come a quarter of a second after the work starts. Everything else (refused, stopped, cancelled, failed) is a notice over the plot, in warning colours. On
an axis, where nothing can be drawn without the value, the plot area shows the same line.

| State | What it says | Buttons |
|---|---|---|
| Computing | "Reading 200 genes…" with "120 of 200 genes" beside it (a grouping: "Grouping 95.6M cells…"; a count: "Counting 8,090 cells…"). After 10% of the work and 5 seconds, the time left ("about 3 minutes left") | **Cancel** (for every plot that shares it: "Cancel for 3 plots") |
| Queued | "Waiting for Cell-Gene Plot 2 to finish…" when the job ahead is one of this page's, else "Waiting for the server…" with "1 computation ahead" beside it, or "Sharing the server with 1 other computation." while two long jobs take turns. The bar is a moving band | **Cancel** |
| Asks first | "Reading 200 genes over 95.6M cells: up to about 6 minutes (10.5 billion stored values)." | **Compute**, **Fewer genes** (the box **Don't ask again for this panel** is in the pop-over of the strip's tag) |
| Refused for time | "Not run: it is estimated at about 25 minutes (runs over 10 minutes are not started by themselves)." and the way out | **Try anyway** where the server allows it |
| Stopped | "'T cell score' was stopped after 30 minutes, the server's limit for a tried run." | **Try again** |
| Cancelled | "'T cell score' was cancelled." | **Compute** |
| Failed | "Could not be computed: the server stopped responding." | **Retry** |
| Refused for size | The limit, the count and the cap (next section) | Ways out (below) |

The pictures on this page were taken with the limits lowered on a scratch server (`ask_first_s` 0.4 s, `refuse_s` 0.9 s, `try_max_s` 120 s), so that the notices appear on a store of 8,090 cells. A real store reaches them at the sizes in the table above.

```{figure} ../_static/screens/user-guide/longcomp-asks.png
:class: screenshot
:width: 60%
:alt: The notice of a Cell-Gene Plot that asks first: "Reading 16 genes over 8,090 cells: up to about 1 second (25.8 million stored values)." with the buttons Compute and Fewer genes and the box Don't ask again for this panel.

A panel that asks first, with **Compute**, **Fewer genes** and **Don't ask again for this panel**.
```

```{figure} ../_static/screens/user-guide/longcomp-refused.png
:class: screenshot
:width: 60%
:alt: The notice of a Cell-Gene Plot refused for time: "logged_counts is stored by cell (CSR), so 16 genes on 2 layers mean reading the whole matrix: about 1 second." with the way out, the button Try anyway and the box Don't ask again for this panel.

Refused for time, with **Try anyway**.
```

## A refusal for time and a refusal for size

A refusal always names the limit that refused it. There are two kinds, and they are different in what you can do:

- **A refusal for time** is a guess. The estimate is above 10 minutes, so the panel does not start the run by itself,
  but nothing says it cannot finish. It has a way out for time (below) and, where the server allows it, **Try anyway**.
- **A refusal for size** is a limit the server or the browser cannot lift for you: too many groups or levels, too many
  values, too many cells of a grid, a table over a million cells. The panel says what is too large, how large it is and the
  limit. **Try anyway** never appears on one.

A size refusal never quotes a time. For example, a grouping over the groups limit says "'Grouping 1' has 19,000 groups: a
grouping holds up to 2,000", not how long it would have taken, and a Cell Count Plot that colours a 2D histogram by a
grouping of 30 groups says "Color by Grouping 1 has 30 levels; 2D histogram colors up to 8." The sentences you may meet:

| Where | Says |
|---|---|
| Cell-Gene Plot, too many cells of the matrix | "28 groups × 15,000 rows = 420,000 cells of the matrix; the limit is 400,000. Remove a section or use fewer groups." |
| Cell-Gene Plot, Box or Violin over `box_values` | "Each group's box would hold 30,000,000 values in all; the limit is 16,000,000. Remove a section or use fewer groups.", with the buttons that show a section as one row or remove one |
| Cell-Gene Plot, too many values | "12 groups × 40,000 values per group = 480,000 values; the limit is 400,000." When Color and Size read different layers it adds that each gene is read twice |
| Cell Grouping, too many groups | "6,840 groups: a grouping holds up to 2,000. Nothing was computed." |
| Cell Grouping, too many levels | "cell_type has 8,090 levels. More than 2,000 can't be drawn; choose a subset." (the grouping waits for levels; **Choose levels of cell_type** opens its list) |
| A grouping that uses groupings too deep | "'Grouping 1' nests groupings 5 deep; a grouping can use groupings at most 4 deep, so it was not computed." |
| A grouping from a table of too many cells | "'Grouping 1' reads a cell table of 12,000,000 cells; a cell table lists up to 1,000,000, so it was not computed." |
| Cell Count Plot, an input over the mode's cap | "Color by Grouping 1 has 30 levels; 2D histogram colors up to 8." |
| A matrix stored by cell | "logged_counts is stored by cell (CSR), so 200 genes mean reading the whole matrix: about 40 minutes." with the way out "A copy of the layer stored by gene (CSC) makes this fast" |

## Try anyway

An estimate above 10 minutes is a guess, so you may still start the run. When the server allows it, the notice has **Try
anyway**. The run goes through the same heavy lane as any other, shows its progress bar and **Cancel** at once, and says
"Stops by itself after 30 minutes": the server ends a tried run at that limit (`try_max_s`, set by an administrator; 30
minutes by default), and then the plot says it was stopped, with **Try again**. Nothing partial is drawn.

- Only one tried run per user goes at a time.
- A run estimated at more than ten times the limit, or on a server where tried runs are off (`try_max_s` of 0), keeps the
  refusal with the reason and no button.
- Refusals for size never have the button.

## Don't ask again for this panel

**Don't ask again for this panel**, in the pop-over of the strip's tag (and in a notice that has the box), starts what the panel asks for
without the question. Ticked on the question of a slow computation, it skips that question. Ticked on a **Try anyway**
notice, it also starts refused runs that the server allows. A panel with the box ticked shows the tag **Runs without
asking** at the left of its status strip; its pop-over has **Ask again**, which clears the box.

The setting belongs to the panel, for this page only: it is cleared by a reload, by opening another dataset, and by closing
the panel, and it is never saved in a link, a session or a panel set. A shared link therefore cannot start long runs on your
server unasked.

```{figure} ../_static/screens/user-guide/longcomp-runs-without-asking.png
:class: screenshot
:alt: The status strip of a Cell-Gene Plot with the tag Runs without asking and its pop-over: "Long computations in this panel start without asking. Each can be cancelled and stops by itself after 2 minutes." with the link Ask again.

A panel with the box ticked: the tag **Runs without asking**, and its pop-over with **Ask again**.
```

## Ways out, panel by panel

A way out is a button that does the change for you. Each is one step of **Undo**.

| Panel | The state | The buttons |
|---|---|---|
| Cell-Gene Plot | Too many cells or values | **Show <section> as one row**, **Remove <section>**, **Open grouping** |
| Cell-Gene Plot | One cell per group | **Show as Heatmap** |
| Cell-Gene Plot | Refused or asks first for time | **Fewer genes**, **Try anyway**, **Compute** |
| Cell Count Plot | An input with too many levels or bins | **Bin it** (a number), **Choose levels** (a category), **Remove Color by**, **Split by another column ▾**, **Switch to <mode>**, **Fewer bins** |
| Cell Grouping | Too many groups | A button to choose the levels of the largest factor |
| A source that is gone or refused | | **Open <source>**, **Choose another** |

## What makes a computation cheap

Most waits and refusals come from one of two things.

1. **The layout of the matrix.** A matrix stored by gene (CSC) is read by gene: 200 genes cost 200 columns. A matrix stored
   by cell (CSR) has to be read in whole to find a gene, so the same request costs the whole matrix, and a score, a
   Cell-Gene Plot or a Gene Plot's cell-group statistic that is quick on CSC may be asked first or refused on CSR. Z-score
   mean of a cell group needs every gene's mean and SD over all cells: on CSC the pass that reads the group provides them,
   on CSR and dense layers the server keeps them in a file after one pass over the layer
   ({ref}`long-computations-reference`). How to store a layer by gene: {doc}`../data/preparing-a-store`.
2. **The number of cells.** Counts, scores and group statistics read the cells shown. A **subset** ({doc}`subsets`) reads
   fewer, so it is cheaper. One exception: a binned factor of a Cell Grouping whose **Edges from** is **All cells**, the default, reads
   every cell of the dataset to find its edges, and a gene signature is scored for every cell; choose **Cell subset** to read
   only the cells shown ({ref}`grouping-subset-changes`).

A computation that has already been done is not done again: a signature's score, a grouping's groups and a group's
statistics are held for the page while they are used, so changing the statistic, the scaling, the colour, the order or the
style asks the server for nothing.

(long-computations-reference)=
## Gene statistics the server keeps

A **z-score mean** of a cell group in a Gene Plot scales each gene against all cells of the dataset: its mean and SD over
every cell, which the group's own cells cannot give. On a layer stored by gene (CSC) the pass that reads the group gives
them. On a layer stored by cell (CSR) or a dense layer a group is read cheaply, so the server instead sums the whole layer
**once**, keeps each gene's mean, SD and range in a small file (the kept gene statistics), and reads each group against it.

- **The first time** you ask for z-score mean on a layer, the panel says what it will do and asks first when it is long:
  "Z-score mean scales each gene by its mean and SD over all cells. Computing them for 'X' takes about 6 minutes, once; they are kept for later plots."
  While it runs the panel says how far it has got ("Computing each gene's mean and SD over all cells of 'X': 42%."). If
  another plot's request (yours or another user's) is already computing them, this one waits for it, shows its progress,
  and is drawn when that finishes ("Each gene's mean and SD over all cells of 'X' are already being computed for another
  plot (42%). This plot is drawn when that finishes."): the layer is summed once, whoever asks.
- **After that** every group and every statistic reads against the file. Nothing is summed again while the layer is
  unchanged, also after the server restarts.
- **When you write to the store while viewing it**, the next request sees it. The server lists the layer's chunk files and
  compares them with what the kept statistics were made from; only the chunks that changed are read again. If one did,
  the panel's strip says so with a **Data changed** tag ("'X' has changed on disk. Each gene's mean and SD over all cells
  were updated."; the tag's tooltip says how many chunk groups were read again), and a long update is asked first as the
  first computation is ("'X' has changed on disk. Each gene's mean and SD over all cells are updated first (about 2
  minutes)."). **Refresh dataset** names a layer that changed in the same way ("'X' has changed on disk."). A chunk that was
  written in the last two seconds, or that does not read, is not trusted: the panel says "'X' is being written to.
  Z-score mean is drawn when writing has stopped." with the tag **Dataset changing**, asks again by itself every 5
  seconds for about a minute, and draws the plot as soon as writing has stopped, with no click. If the layer is still being
  written to after that, the panel says "'X' is still being written to." and offers **Retry**. The other statistics draw
  meanwhile. A z-score is never made against statistics that disagree with the cells they were read from.
- **Where it lives.** In the server's cache folder (`<state dir>/cache/moments/`, or `server.cache_dir`), never inside a
  dataset: AnnZarro does not write to a dataset (except a panel set you save in it, {ref}`in-dataset-panel-sets`). A file is at most `limits.moments_cache_mb` (64 MB; 52 bytes a gene for
  each chunk group, so a layer of 30,000 genes is summed in at most 40 chunk groups), all files together at most
  `limits.moments_cache_total_mb` (1 GB, least recently used first). A layer with more genes than one file can hold is
  refused with the reason.
- **To clear it.** An admin's **Clear cache** (or `POST /api/v1/cache/reset`) removes the files of one dataset or of all;
  the next z-score mean computes the layer's statistics again. Deleting the `moments` folder does the same.
- **What it cannot see.** The listing compares each chunk file's name, size, modification time, change time and inode, so a
  rewrite that restores the modification time (`cp -p`, `rsync -t`, `touch -r`) or swaps a file in is still seen: the change time
  and the inode move. (A `chmod` also moves the change time, and costs one chunk group being summed again, never a wrong value.) What
  is left is a store whose listing carries no stamp of its own: a plain HTTP store that sends neither a size nor a time, which is
  summed afresh in every request and kept nowhere. If you suspect a stale statistics anyway, an admin's **Clear cache**
  (Settings ▸ Server health ▸ Clear cache, or `POST /api/v1/cache/reset`) removes it; a Cell-Gene Plot that reads a z-scored
  gene also compares what it reads with the kept statistics and drops the file when they disagree.
- **What a clock can hide.** A chunk written in the last two seconds is never trusted, whatever its stamp says (a remote stamp
  that is a time, a `Last-Modified` date or an nginx-style `"<mtime>-<size>"` ETag, counts the same, compared with this
  server's clock). Three things weaken that: a writer whose clock is more than 5 seconds ahead of the server's (what it writes now
  is stamped in the future and so is taken as settled), a file system whose modification time ticks only every second or two (a same-size rewrite
  inside the tick), and a remote stamp of one second's resolution. The change time and the inode of a local file narrow the
  first two; **Refresh dataset** or **Clear cache** closes the rest.
- **A remote store** ({doc}`remote-datasets`) is compared with its listing at most once a minute (a listing is several requests). It has no modification times of its own: the listing's size and ETag take their place, a rewrite changes the ETag, and where the store's stamp is a time (`Last-Modified`, or an nginx-style ETag) the two-second rule for a chunk being written applies to it as it does locally.
  A rewrite inside that minute is seen by the next request after it, or at once by **Refresh dataset**.

## Limits in one table

| Limit | Value | Where it is set |
|---|---|---|
| Asks first above | 60 s | `ask_first_s` |
| Refused above | 600 s | `refuse_s` |
| A tried run stops at | 1,800 s | `try_max_s` |
| Cells of a Cell-Gene matrix (groups × rows), values the server gathers | 400,000 | `matrix_values` |
| Groups per grouping, levels per factor | 2,000 | `groups` |

The full list, with what each does and how an administrator changes it, is in {doc}`../deployment/resource-limits`.
