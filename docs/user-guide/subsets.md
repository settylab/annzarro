# Cell subsets

A browser can draw a few hundred thousand points; a dataset with millions of cells would make
every plot slow and every focus change a large download. AnnZarro therefore shows large datasets
through a **cell subset**: a reproducible sample of the cells that every panel, table, share link
and panel set uses. The subset is decided on the server from a short description (number of cells,
seed, optional balancing and filter), so the same description names the same cells on every
machine and in every release.

## The default

A dataset with more than **200,000** cells opens on a subset of **100,000** cells with seed **0**.
At or below 200,000 cells every cell is shown and nothing changes. The three numbers are server
settings: `ui.defaults.subset_threshold`, `subset_size` and `subset_seed`
({doc}`../reference/configuration`).

The dataset bar under the header says which cells are shown:

```{figure} ../_static/screens/user-guide/subsets-badge-all.png
:class: screenshot
:width: 25%
:alt: The dataset bar reading Cells 8,090 with the badge All cells (1).

Every cell is shown: the badge reads **All cells**.
```

```{figure} ../_static/screens/user-guide/subsets-badge.png
:class: screenshot
:width: 35%
:alt: The dataset bar reading Cells 3,000 of 8,090 with the yellow badge Subset · seed 0 (1).

A subset is active: **Cells: 3,000 of 8,090** and the badge **Subset · seed 0**. A balanced
subset says so in the badge too, for example **Subset · seed 0 · balanced by cell_line_id**, and a
filtered one adds **filtered**; in a narrow window the badge drops the word "Subset" first, and its
tooltip has the full description.
```

Hover over the badge for the details, for example "Showing 3,000 of 8,090 cells (seed 0, balanced by
Age, n_genes_by_counts ≥ 1000). 8,063 cells pass the filter. Every panel shows these same cells.
Click to change the subset."

## Choose a subset

`bm_aging_annzarro.zarr` has 8,090 cells, so it opens on all of them; the subset below is chosen by hand to
show the dialog. On a large dataset the steps are the same.

1. Click the badge (**All cells** or **Subset · seed …**). The **Cell subset** dialog opens.

   ```{figure} ../_static/screens/user-guide/subsets-dialog.png
   :class: screenshot
   :width: 80%
   :alt: The Cell subset dialog: "Show a subset of the cells" switched on, the size presets 1k, 2k and 5k with their parts and load estimates and All, Cells 3000, Seed 0 with a New seed button, Sampling "Balanced across Age", one filter condition "n_genes_by_counts ≥ 1000", the cell table filter import, and the preview "3,000 of 8,090 cells will be shown. 8,063 pass the filter. Per group: Mid 1,000/2,052, Old 1,000/3,106, Young 1,000/2,905".

   A balanced, filtered subset of 3,000 cells.
   ```

2. Switch on **Show a subset of the cells** (switch it off to show every cell).
3. **Cells to show**: a row of round sizes (1k, 5k, 10k, 50k, then 100k, 200k, 500k, 1M, 2M, 5M,
   ... up to the number of cells passing the filter), ordered from fast to complete, and **All**. Click one to choose it;
   the current size is highlighted. Each size shows:
   - the number of **parts** it splits the cells into (k = ⌈cells passing the filter / size⌉; see
     [Stepping through every cell](#stepping-through-every-cell)). The parts follow the filter
     as you edit it;
   - an **estimated load time**, rounded (`<1 s`, `~6 s`, `~2 min`). Until this session has drawn
     a Cell Plot the estimates are defaults from a laptop benchmark; after that they are rescaled
     to the plots this browser has drawn and recoloured. A grey, italic estimate is a guess:
     the size is past the largest plot of that kind the benchmark timed cleanly (1 million points
     for the regular plot), or more than 4 times the largest this session has drawn. The line under the sizes says
     which kind of estimate you are reading.

   Sizes above the large-plot limit (1,000,000 points by default, set by the server) come after a
   dashed line that says so: large-plot mode draws them faster, with hover and click but without
   table filters or extra hover columns ([Very large datasets](#very-large-datasets)). A size above 200 million points says
   **may exceed browser memory** and is never chosen for you (the sizes measured are in
   {ref}`browser-memory-uimemory`). There is no fixed ceiling: a large plot asks the browser for its buffers
   first, and when it cannot hold them the panel offers a subset instead of drawing. For any other size, type it in **Cells**, here `3000`; the
   parts and estimate follow it. **All** keeps every cell that passes the conditions below
   instead of a fixed number.

   **Sizes that do not fit in the browser are greyed out.** A subset applies to every Cell Plot
   and cell table at once, and each plot keeps its old points until the new ones are drawn, so
   the browser needs room for all of them together. A size (or **All**) that would not fit next
   to what the open panels already hold is disabled and says **needs ~X GB**; hover it for
   "needs ~X GB of browser JS memory; Y GB free with N plots open". Close a plot, or pick a
   smaller size, and it comes back. The line at the bottom of the dialog gives the browser
   memory still free; with a size typed in **Cells** that does not fit, it says so and **Apply**
   stays off ([Browser memory](#browser-memory)).
4. **Seed**: any whole number from 0 to 4,294,967,295. **New seed** draws another one. The same
   seed always selects the same cells, and more cells with the same seed keep every cell of fewer:
   going from 50,000 to 100,000 cells adds cells and does not swap the ones on screen.
5. **Sampling**: **Uniform**, or **Balanced across** an obs column. Balanced sampling gives each
   group of that column an equal share where the group sizes allow; a group smaller than its share
   is taken whole and the rest is spread over the others. Here, **Balanced across Age** takes
   1,000 cells from each of Mid, Old and Young. With **All** chosen the select is switched off and reads
   "Uniform (every cell is shown)", since every cell passing the filter is shown and there is nothing to balance; the column you
   had chosen comes back when you pick a number of cells again.
6. **Filter**: click **Add condition** and choose an obs column, an
   operator and a value; the keyboard focus moves to the new row's column. The operators fit the column: a text
   or category column offers "is one of" and "is not one of", and "contains", "does not contain", "starts with", "does not start with", "ends with",
   "does not end with" (one piece of text, upper and lower case
   alike, as in a cell table), but for a Yes/No column, which takes no pieces of text; a numeric column offers >, ≥, <, ≤, =, ≠ and "between", and so does a category column whose categories are stored as numbers (clusters 0 to 12; categories stored as text, such as the "0" to "12" of many clusterings, get the text operators only); "is empty" and "is not empty" fit both. A
   condition that arrives with another operator (from a link, a cell table or a dataset switch) keeps it. Changing the column
   empties the values of the old one; changing the operator keeps them when both take the same kind of value.
   For "is one of" and "is not one of" on a category column (up to 10,000 levels), the value is a tick list under the row: the button
   on the row ("3 of 120 levels: B, NK, T") opens or closes it, and a new row starts with it open. Tick the levels you want; a list of more
   than twelve levels has a search field above it ("showing n of m" when more rows match than fit), and **Tick all** and **Tick none**
   act on every level, also those the search hides. A level whose name holds a comma ("CD4+ T cell, naive") is one level, not two. A
   value is a level or it is not in the list, so a typo cannot be applied. Values that the filter keeps for other datasets but this
   dataset lacks stay in a grey **Not in this dataset** block under the list ({ref}`subset-filter-carried`). Text columns and categories
   with more than 10,000 levels (a barcode column) keep a box for the values, comma separated. In a Yes/No column, type Yes or No (true and false work too).
   A condition that is not finished (no value yet, or one bound of "between") is said in grey under the form ("Choose at least one value for
   cell_type") and keeps **Apply** off; it is not an error. In a value box, Enter applies the dialog
   when **Apply** is ready. **Clear filter** (from two conditions on) removes every condition, and **Reset** brings back the filter the dialog opened
   with. Conditions
   are joined by AND. "is not one of", ≠ and every "does not ..." condition leave out what you name and
   nothing else, so a cell without a value stays, in every kind of column; "is empty" finds these cells
   alone; "is one of", "contains" and the like, and comparisons of numbers leave them out. Here, `n_genes_by_counts ≥ 1000`.
   **Use** next to a cell table copies that table's filter of an open cell table instead: conditions on obs
   columns joined by AND or OR, in groups nested up to two deep, with =, ≠, the text conditions above, "empty"
   and "not empty" on text, and the number conditions on numbers. As in the table, = and ≠ take a text as it is
   written, also where it looks like a number (01 is not 1, and 1.10 is not 1.1), and compare numbers in a column stored as numbers; <, ≥, "between" and
   the like go by the number in both. "Not" keeps the cells without a
   value in both. A group copied this way is shown
   in words with a remove button. Anything the subset cannot apply to all cells is reported as not
   copied (a column that is not an obs column, numbers written with a sign such as 5%, a text condition on a
   Yes/No column, deeper groups, "=" and "≠" on a column of dates that are not all written as YYYY-MM-DD, such as 2024-01-02T08:00 or 2024/1/2:
   the table compares days there, the subset the text); an OR that has such a condition inside it is not copied at all, since
   leaving that side out would keep fewer cells than the table does. Unlike the table, which only holds
   the cells already loaded, the subset applies the conditions to every cell of the dataset. On a
   categorical column the server tests each category once and then makes one pass over the codes, so
   a text filter on 95 million cells costs about as much as "is one of".
7. The preview line under the form says how many cells will be shown, how many pass the filter
   and, for balanced sampling, how many are taken per group (the first four groups, then "and n more"; hover the line for all of them). It warns when the subset is so large
   that drawing it can make the browser slow.
8. Click **Apply**. Every panel reloads with the subset's cells.

```{figure} ../_static/screens/user-guide/subsets-applied.png
:class: screenshot
:alt: The app with the subset applied: "Cells: 3,000 of 8,090" and the badge "Subset · seed 0" in the dataset bar, a UMAP with fewer points coloured by cell type and a status line under it "3,000 of 8,090 cells shown · 5,090 not in part 1 of 3", and a cell table "Showing 1 to 25 of 3,000 entries".

After **Apply**: the UMAP and the cell table show the same 3,000 cells. View before the subset:
{download}`userguide-subset-start.json <../_tools/views/userguide-subset-start.json>`. The same **Cell subset** dialog
is built step by step, on a dataset of 95 million cells, in {ref}`tut-millions-dialog`.
```

(subset-size-carried)=
### The size follows you to other datasets

The number of cells you apply is remembered in this tab (or window of the desktop app), per user,
and every dataset you switch to opens on it: from the dataset browser, the back button, a typed
path or the desktop app's File menu. A reload of the tab keeps it, and so does an address with a
dataset and no view (`?dataset_path=...`, the address of a tab with no panel open), unless a link
or the restored session asks for its own subset. A fresh visit to the bare address (a new tab, the
address typed, a bookmark) starts on the server's default again. A dataset with
more cells than that size opens on a subset of that many cells, with the server's default seed; one with as many or fewer opens with every cell, and its
badge reads, for example, **All cells (≤ 10,000)**: the size is kept, and the next larger dataset
is subsampled to it again. Choosing **every cell** on a dataset above the server's threshold
([The default](#the-default)) makes every cell the size you carry. Choosing it on a dataset the
server shows in full anyway (up to the threshold) says nothing about large datasets: the carried
size is forgotten and the next large dataset opens on the server's default subset again. The
filter and the balance column you applied travel with the size, as far as they make sense on the
new dataset; the seed and the part belong to the dataset they were chosen on, and stepping
through parts does not change the size. A size the
[browser memory](#browser-memory) guard would refuse on the new dataset opens on the server's
default instead.

(subset-filter-carried)=
### The filter follows you too

A filter such as `cell_type in {T, NK}` is checked against the dataset you switch to before
anything is loaded. Every condition that fits is kept, and the dataset opens on the cells that
pass it. What does not fit is left out, and a notice says what and why: **Filter partly kept**
names the conditions that were dropped (no such column, a number column where a category column
was expected, a category value the dataset does not have, a condition no cell passes) and the
values that are missing, and **Filter not kept** says that no cell passes what remains, so the
dataset opens without the filter. A balance column that the dataset lacks, or that has too many
categories, is left out the same way and sampling is uniform. Nothing is lost on the way: what
you chose stays in this tab, so going back to the first dataset brings the whole filter back.
Changing the filter on a dataset that lacks some of it keeps the rest too: the subset dialog lists the values and
conditions this dataset lacks, ticked and greyed, under **Not in this dataset**, and they stay in your filter for the datasets that
have them. Only **Forget** (the × beside one), or switching the subset off (every cell), removes them.
Browser Back, share links and panel sets apply the subset they recorded when opened, and never carry a filter or ask a question
themselves. What a share link or panel set applies (a filter, a balance) then carries on to the next switch you make, as if you had
applied it by hand; one that shows every cell leaves what you had kept alone. If the check
cannot be made (the server is busy reading other datasets, say), the dataset opens on the size
alone and a **Filter not checked** notice says so.

```{figure} ../_static/screens/user-guide/subsets-filter-notice.png
:class: screenshot
:width: 55%
:alt: A yellow notice titled "Filter partly kept": "Kept: highres_celltype in {GMP, HSC, LMPP, Monocyte}. No column 'Age' here."

A filter on **highres_celltype** and **Age**, after a switch to a dataset that has no **Age** column.
```

(subset-growth-question)=
### A question before many more cells load

When a switch, or a change in the **Cell subset** dialog, would show a lot more cells than you
see now (twice as many or more, a move into large-plot mode, or a size the browser may not
hold), and the cells are more than the server shows without asking (200,000 unless its threshold is set otherwise; [The default](#the-default)), AnnZarro asks first and loads nothing
until you answer. The question gives both counts, what the filter lost on that dataset, the
estimated time to draw, whether the plot would be a large plot (no table filters or extra hover
columns), and a memory warning where there is one. The choices are:

- **Load all N cells**, the cells as planned (when the cells to load are a sample of a larger dataset, the button reads **Load N cells**, without "all"). A size the memory guard would refuse leaves this
  button disabled, with the reason.
- **Load M cells**, a reproducible random subset, one click, that keeps your filter. M is the
  size you carry, if you chose one by number; else the round size (1, 2 or 5 times a power of ten,
  at least 1,000) just above the cells you see now, so it is never fewer than you see; else the
  server's default size. It never exceeds the cells the filter passes, the large-plot limit or what
  the browser's memory allows, and it is offered only when smaller than the load itself. It becomes
  the size you carry, so the next dataset opens on it and asks nothing.
- **Stay on** the dataset you are on (on a switch) or **Cancel** (in the dialog): nothing
  changes, and nothing of the other dataset is read.

On a switch the question is a notice in the corner. In the dialog it is in the footer: **Apply**
becomes **Load all N cells** and **Load M instead**, and the line under the preview says what
you see now. A size you pick as a number (a size button or the **Cells** box) is your choice and
never asks. Tick **Don't ask again in this session** on a switch's question to stop the question
about growth alone, until the page is reloaded; a move into large-plot mode, and a size the
memory guard warns about, still ask. The factor of two is fixed, not a setting.

```{figure} ../_static/screens/user-guide/subsets-growth-question.png
:class: screenshot
:width: 55%
:alt: A yellow notice titled "Load 8,090 cells?": the other dataset would show 8,090 cells, you see 3,116 now, no column Age here, the estimated time and the large-plot note. A box "Don't ask again in this session" and three buttons: Load all 8,090 cells, Load 4,000 cells (highlighted) and Stay on bm_aging_annzarro.zarr.

The question on a switch. The server here asks above 2,000 cells (`ui.defaults.subset_threshold`), so that a dataset of 8,090 cells shows it; the filter on **Age** could not follow, so every cell would load. **Load 4,000 cells** is the round size above the 3,116 cells you see, held to the server's large-plot limit of 4,000 points.
```

```{figure} ../_static/screens/user-guide/subsets-growth-dialog.png
:class: screenshot
:width: 70%
:alt: The Cell subset dialog with every cell of a filter that passes 3,116 cells chosen: under the preview "You see 1,000 cells now. Estimated time to draw: under 1 s.", and in the footer the buttons Load all 3,116 cells and Load 1,000 instead next to Cancel.

The same question in the **Cell subset** dialog (on the same server).
```

Until you choose a size, the server's default applies ([The default](#the-default)). A share
link, a panel set and the restored session open on the subset they saved, and do not change the
size you carry. **Close all** with the box ticked to clear everything the site stored in this
browser forgets the size as well, so the next start is on the server's default.

## Stepping through every cell

A subset is the first of several **parts** that split the cells into disjoint groups of the
chosen size; together the parts hold every cell (every cell passing the filter) once. With more
than one part, the dataset bar shows the part next to the badge:

```{figure} ../_static/screens/user-guide/subsets-parts.png
:class: screenshot
:width: 35%
:alt: The dataset bar reading Cells 3,000 of 8,090, the badge Subset · seed 0, and below it a previous-part button (1), the part number 1 in a box (2), "of 3" and a next-part button (3).

The 8,063 cells passing the filter above, in parts of 3,000: **Part 1 of 3**.
```

- **›** (3) shows the next part and **‹** (1) the previous one. The view stays as it is (layout,
  panel settings, focused cell and gene, locks); only the cells change, and every panel and
  table follows. A focused or locked cell that is not in the new part stays focused or locked:
  its rows are still read, over the new part's cells, and the header marks it **not in part 2
  of 3** ({ref}`focus-outside-subset`).
- Type a part number into the box (2) and press Enter to jump to it.
- **The box and the arrows answer at once.** The box shows the part you asked for as soon as you
  click, every panel says **Loading part 3…** (the badge **Updating…** in its bottom bar, with **Cancel** in its pop-over, or a line where nothing is drawn yet),
  while the plot stays as it is until the new points are drawn (a click or hover on it acts on the cells it shows, never on the new part's), and the arrows stay clickable: another click goes on
  from the part asked for, and stops the part still loading, so clicking through parts 2, 3, 4 loads
  only part 4. A part step made while a dataset is still loading waits for it; it never closes the
  panels.
- On your own computer the next part is read in the background after a part is shown (its
  coordinates; `ui.defaults.prefetch_next_part`), so stepping forward is quick. A shared server does
  not do this unless it is set.
- The parts never share a cell: stepping from part 1 to part 3 shows each cell exactly once.
- Share links and panel sets record the part, so they reopen on the same part. A link without
  a part, such as one made before parts existed, opens on part 1.

The same view on part 1 and, after one click on **›**, on part 2:

```{figure} ../_static/screens/user-guide/subsets-parts-view-1.png
:class: screenshot
:alt: Part 1 of 3: a UMAP of 3,000 cells coloured by cell type and a cell table of 3,000 rows whose first row is HSPC_Mid_1#AAACCCATCGCTGCGA-1; the dataset bar reads Cells 3,000 of 8,090, Part 1 of 3.

Part 1 of 3.
```

```{figure} ../_static/screens/user-guide/subsets-parts-view-2.png
:class: screenshot
:alt: Part 2 of 3: the same UMAP and cell table with another 3,000 cells; the first table row is now HSPC_Mid_1#AAAGGATAGGCCGCTT-1.

Part 2 of 3: other cells in the same layout. The table starts with different cells, the UMAP's
points are a different 3,000, and the plot's status line counts the rest as "not in part 2 of
3". View: {download}`userguide-subset-start.json <../_tools/views/userguide-subset-start.json>`
with the subset applied as above.
```

### Balanced parts

With **Balanced across** a column, every part is as balanced as the cells not yet shown allow.
A column with more than 10,000 categories is listed but cannot be chosen: one group per cell is
no balance.
Small groups are used up in the first parts, so later parts hold the larger groups only. Here
`bm_aging_annzarro.zarr` is split into nine parts of 1,000 cells balanced across `highres_celltype` (31
cell types). By part 7, 28 of them have been shown in full, and the part holds the three largest
types that still have cells left: LMPP, Neutrophil and Ery P. The badge's tooltip says so:

```{figure} ../_static/screens/user-guide/subsets-balanced-late-part.png
:class: screenshot
:alt: Part 7 of 9 of a subset balanced across highres_celltype: the UMAP shows only LMPP, Neutrophil and Ery P cells; the badge tooltip reads "Showing 1,000 of 8,090 cells (seed 0, balanced by highres_celltype). Part 7 of 9: the parts hold every cell once; step through them with ‹ ›. Groups already shown in full by earlier parts: Basophil, Basophil Progenitor, CD4 T cell, CD8 TEM, CLP and 23 more. Every panel shows these same cells. Click to change the subset."

Part 7 of 9, balanced across cell type. The tooltip (drawn into the screenshot, because a
headless browser does not capture native tooltips; the text is the badge's own) lists the cell
types earlier parts already showed in full. View:
{download}`userguide-subset-balanced-part.json <../_tools/views/userguide-subset-balanced-part.json>`. The same balanced
sampling (there across cell lines) is built step by step in {ref}`tut-millions-dialog`.
```

## What a subset changes

- **Cell plots** draw only the subset's cells. The status line under each plot
  ({ref}`plot-status-line`) counts the other cells as not in this part of the cell subset
  ("3,000 of 8,090 cells shown · 5,090 not in part 2 of 3"), so its total always accounts for
  every cell of the dataset; its **Next part** steps the part. Gene plots draw every gene.
- **Cell tables** hold the subset's cells (here 3,000 rows), and **Export CSV** writes those
  rows.
- **The focused cell picker** finds every cell of the dataset. The subset's cells are listed
  first; the others follow, tagged **not shown**, and can be focused too
  ({ref}`focus-outside-subset`).
- **The newer panels** work on the cells shown: a Cell Grouping's groups, a Cell-Gene Plot's rows and a Cell Count Plot's bars are
  made from them. A grouping's bin edges do not follow the subset by default: they come from all cells, unless you choose
  **Cell subset** for them ({ref}`grouping-subset-changes`). A gene score is one value per cell shown, with each gene scaled over all cells of the
  dataset, so a subset changes which cells are listed and not what the score means.
- **Share links, panel sets and the autosaved view** store the subset's description, so they
  reopen on the same cells (a link to the subset above is 1,351 characters). A view saved with
  every cell of a large dataset records that and reopens with every cell; a view without a subset
  entry, such as an older link, opens with the server's default.

The exact rule (a fixed hash of seed and row, so a notebook can reproduce the selection), the
balancing algorithm and the request format are in {doc}`../design/subsetting`.

(large-plot-mode)=
## Very large datasets

A Cell Plot is drawn in one of two ways.

- **Regular plot**, up to 1 million points: everything on this page and in
  {doc}`cell-and-gene-plots` works, including hover, click to focus a cell, the focused-cell
  marker, table filters and extra hover columns.
- **Large-plot mode**, above 1 million points: that only happens with the subset removed (or
  larger than that) on a large dataset. The limit is the server setting
  `ui.defaults.large_plot_points` ({doc}`../reference/configuration`).

The regular plot needs 400 to 900 bytes of the browser tab's memory per point, and a tab gets about
4.4 GB whatever the browser settings. One regular plot of 5 million points fits, but then nothing
else does; at 1 million points several regular plots fit side by side, each with hover, click and
table filters.
Large-plot mode keeps the points out of that memory and can draw the 95.6 million cells of
Tahoe-100M on a laptop ({doc}`../reference/performance`). In exchange it leaves out what needs
per-point bookkeeping, and the plot's status line says so with a tag, **Large plot**. Click the
tag for why and for **Subset to ≤1M for table filters**, which opens the subset dialog with the
largest size that is drawn the regular way already chosen. A plot that has a table selected in its **Table** control is drawn whole and carries the tag **Table filter not applied: large plot**; it is exported only after **Stop filtering**, or with fewer cells. The selection is kept, so the filter applies again as soon as a subset takes the plot out of large-plot mode:

```{figure} ../_static/screens/user-guide/large-plot-all.png
:class: screenshot
:alt: A Cell Plot with every cell, in large-plot mode. The status line under the plot carries the tag Large plot. The Hover list and the table filter are greyed out.

Every cell: large-plot mode. (Regenerated on the 8,090-cell demonstration store with the limit
lowered to 5,000; `docs/_tools/shoot_large_plot.py`.)
```

```{figure} ../_static/screens/user-guide/large-plot-subset.png
:class: screenshot
:alt: The same Cell Plot on a 4,000-cell subset: the regular plot, with the focused cell marked, a status line counting the cells not in the subset, and every control enabled.

The same panel on a 4,000-cell subset: the regular plot.
```

In large-plot mode:

- **Hover and click work on points.** Hovering near a point (within about 10 pixels) shows a
  small label with the cell's name, its position and its colour value; clicking focuses the cell,
  and every other panel follows. The name and colour value are read from the server for that one
  cell, so the label shows the position first and fills in a moment later. A click on a point the
  pointer has not rested on yet waits for the same request (about 100 ms), where a click after the
  label has appeared is immediate. Hover and click start working a moment after the plot appears
  (under a second for every cell of Tahoe-100M), while AnnZarro indexes the points in the
  background; pan and zoom stay responsive meanwhile. If points overlap, the
  nearest to the pointer is taken (the regular plot steps through overlapping points on repeated
  clicks; this mode does not). The focused cell is marked by an open circle when **Highlight
  focused cell** is on, and a cell the plot does not show is not marked.
- **Controls that would need the regular plot are off**, with the tooltip "Not available for more
  than 1M cells. Make a subset of up to 1M cells to use it.": the Hover list (extra hover columns)
  and the table filter. A table filter has
  nothing to filter by here: the cell table cannot list this many cells either.
- **Still available:** pan and zoom; colour by a category (cell type, cluster, cell line), by a
  numeric obs column, by a gene, by a gene score, by a Cell Grouping or by an obsp row (the cells connected to the cell you click), or place the cells by one on x or y, with the colour palette, scale and range; point size and
  opacity. A gene's colour is drawn in 64 steps of the scale, the strongest values on top. Every
  change redraws the panel.
- **An obsp row on x or y draws only the cells it has a value for.** Choose `obsp` for an axis and click a cell: the cells in that
  cell's row are placed, the rest are not drawn. The status bar counts the cells drawn ("30 of 1M cells shown"), and its details say the others have
  no value in that obsp row for the cell you clicked.
  With obsp on both axes, or on one axis and a normal column on the other, only the cells with both values are drawn. Each
  click reads one row per obsp axis (one reply when two axes share a matrix and a cell). A locked axis keeps its cell.
- **An obsp row colors the cells it has a value for.** Choose `obsp` for the color and click a cell: the plot is
  drawn again with that cell's row of the matrix (a neighbor graph's connections, say), and the strip says how many cells have a
  value, such as "12,345 of 95.6M cells have a value". The other cells are drawn grey; **Hide NaN** hides them. Until a cell is
  clicked the item list says "Click a cell first". A matrix stored by column (csc) is read by looking at all its stored entries and
  is refused when that is too many (`limits.obsp_row_scan_max_entries`); a dense matrix is refused when one row is more than the
  server reads (`server.max_read_mb`). Rewrite either as a row-compressed (csr) matrix.
- **A preview first, then every point.** From about four million points (`LOD_MIN_POINTS`) the plot
  opens, pans, zooms and resizes with a thinned preview, every 2nd to 64th cell (to about 2.5 million
  points), says "Preview: every Nth cell" over the plot and "Drawing all points…" in its status strip,
  and then draws every point in parts the graphics card can keep up with, so the page stays responsive.
  A change to a plot that is fully drawn (a colour, a name, the order of the groups, a group hidden)
  keeps the last full picture on screen, with "Updating…" in the strip, until the new one is drawn: it
  never shows a thinner picture. While you drag the point size or opacity slider the plot previews
  at once and draws every point when you let go. Hidden groups count for nothing: the preview thins
  only the points shown. An export, a copy or a camera click always draws the plot in full first.
- **Categories are drawn as in the regular plot.** Each category is drawn whole, in the order of the
  legend, its top entry last, so where categories overlap the category listed first lies on top,
  in both modes.
- **Cell names stay on the server.** The dataset opens without downloading the names of its cells.
  Focusing a cell by name asks the server for it; on a dataset with tens of millions of cells the
  first such search waits while the server builds its name index (about 7 s for 50 million cells;
  a server running on your own computer builds it in the background as soon as the plot is drawn).
  Meanwhile the picker says "Building the name index (first search of this dataset)…", and it
  answers once the index is ready; it says "No cell matches" only when the search is done.
- **Settings it cannot draw are refused, not attempted.** A view that asks for one, such as a
  share link with a categorical column as an axis, shows a message instead of the plot.
  A plot already on screen stays, with the message above it.
Turning a subset on (or one small enough) brings the regular plot back with every control.
Removing it again returns to large-plot mode.

(large-3d)=
### Large 3D plots

A 3D Cell Plot of more than 1 million cells is drawn in large-plot mode too, with the same tag in its
status line ({ref}`figure below <fig-large-3d>`). It keeps what the 2D mode keeps: hover shows the cell's name,
position and colour value, a click focuses the cell, and the legend, the flips and the focused-cell marker work as in a smaller
plot. It drops the same two things: table filters and extra hover columns.

- **While you turn or zoom it, a thinned preview is drawn**: every 2nd to 64th cell, with "Preview: every Nth cell" over the plot. All
  cells, and hover, return when you stop. Plots with translucent points start thinning from 1.5 million cells, opaque ones from 4 million.
- **A colour change does not redraw the points**: the colours of groups, the colour scale and its direction, the categorical palette,
  hidden legend entries, point size and the flips are applied to the plot as it is. A new colour source, a colour range, **Hide NaN** or
  **Hide outliers** draws it again.
- **Translucent points are drawn at every size.** A site can cap them (none does by default); a plot above the cap then
  says **Drawn opaque**, and the opacity control says why it is greyed out.

```{figure} ../_static/screens/user-guide/large-3d-plot.png
:class: screenshot
:name: fig-large-3d
:alt: A 3D Cell Plot of 8,090 cells coloured by cell type, in large-plot mode. The status line under the plot carries the tag Large plot.

A 3D Cell Plot in large-plot mode. (Regenerated on the 8,090-cell demonstration store with the limit lowered to 4,000;
`docs/_tools/shoot_userguide_083.py`.)
```

(try-anyway)=
### Plots drawn only on request

Above 100 million cells (`ui.defaults.three_d_max_points`; `0` makes every 3D plot above the large-plot limit ask) a 3D plot is not drawn by itself. A
size the memory estimate rules out is not drawn either. The panel says so and offers **Show N cells** (the
largest size that fits), **Subset…**, **Turn 3D off** (for a 3D plot) and **Try anyway**. The **3D** button of a 2D plot of such a size is the same gate:
hover over it, or move to it with the keyboard, to read why ("3D plots above 100M cells are drawn only on request: little or
nothing is tested beyond that size ..."); clicking it turns 3D on and the plot stays 2D with a notice ("Not drawn: see why") that says the same as the panel's refusal and offers **Try anyway**.

```{figure} ../_static/screens/user-guide/try-anyway-prompt.png
:class: screenshot
:alt: The panel of a 3D Cell Plot that is not drawn, with the reason, the estimated time, the risk of the tab stopping, and the buttons Show 5,000 cells, Subset, Turn 3D off and Try anyway.

The panel's refusal, which is the one place to decide. (Regenerated on the demonstration store with the limit lowered to 5,000; the line about what was tested appears only above the 95.6 million cells of the largest real store.)
```

The panel says, in this order, everything a try would risk. **Try anyway** there is the answer: it asks nothing more, grants this panel and this size for every check
(the memory estimate, the 3D line and the browser's own allocation test), and the draw starts at once or fails with what the browser said. The same holds for the notice of a plot held in large-plot mode because it does not fit as a normal plot (**Try normal anyway**).

- **What was tested**, for a plot of more than 95.6 million cells: the largest real data and the largest synthetic plots drawn, and on which machine (below).
- **What this browser has done**: the largest plot of that kind it drew, and, if there is one, the day its tab ended on a plot this size or smaller. This is kept in the browser
  (`annzarro_memory_tried`, {doc}`../deployment/public-site`) and forgotten after 30 days.
- **The reason**: the memory estimate against what the browser gives a page, or the 3D line, or the size the browser refused to allocate (with the parts a subset would be cut in).
- **The time estimate**. A time for a 3D plot is taken from 2D plots and says so.
- **The risk**: the tab may stop responding, or the browser may close it with every panel.

A plot of a table does not get **Try anyway**. A size the browser refuses to allocate says so and can be tried too: the draw then asks the browser only
for the buffers it really fills, and if it refuses those, the panel says what the browser answered. Under a memory block, the question before a load
(**Load all**, **Open**, **Apply**) is a try: the button stays enabled, is never the main button and never has the focus.

A plot you tried carries the tag **Drawn on request**, and after a reload it asks again. **If the tab ends during a try**, the browser closes it with
every panel. Nothing is lost that autosave had kept: the next visit restores the panels, shows the session as **did not finish loading**
({ref}`last-sessions`), and does not draw that plot again by itself: the panel says "Not drawn: the tab ended last time" and offers a subset or a new try.
The browser keeps an extra memory margin for plots of about that size ({ref}`browser-memory`).

**What was tested.** The limits in the app were measured in Chrome on an Apple M3 Max laptop with 128 GB of memory: every cell of a real store of 95.6 million cells (Tahoe-100M), in 2D and in 3D,
and synthetic data up to 350 million points in 3D and 700 million in 2D. Other browsers and other computers differ: a computer with less memory, a
browser that gives a tab less, or a graphics card with less memory ends sooner, and Safari and Firefox were not measured.

(drawing-mode)=
### Drawing mode: a normal plot above 1 million cells

A Cell Plot of more than 1 million cells can be switched to a normal plot, up to 5 million cells. In **Plot options ▸ Points**,
**Drawing mode** reads **Auto (large-plot mode for many cells)** or **Normal plot**; the help under it says which way this plot is drawn now.

```{figure} ../_static/screens/user-guide/drawing-mode.png
:class: screenshot
:alt: The Plot options pop-over open at its Points group: the Drawing mode choice, set to Auto, with its help text, above the Not in table size, opacity and colour.

**Drawing mode** in Plot options. (Regenerated with the large-plot limit lowered to 4,000.)
```

- **What a normal plot brings back**: extra hover columns, categorical axes, a grouping or a cell table as an axis, the ring of a focused cell outside the subset,
  stepping through overlapping points, and incremental updates. In 3D the opacity is honoured at every size.
- **What it costs**: more memory and time. A normal plot of 5 million cells opens in about 6 s and holds about 2 GB without a colour and 0.8 GB with a categorical colour;
  coloured by a gene it fits to about 4 million cells.
- **What it does not bring back**: table filters. The cell table cannot list this many cells, so they stay off above 1 million cells.
- **Fallbacks**: above the ceiling (5 million cells, `ui.defaults.normal_plot_max_points`) the plot is drawn in large-plot mode, and its status line says so ("Large plot (normal up to 5M)"). So it is
  when a normal plot does not fit in memory now ("Large plot (normal does not fit)"), where the notice says what a try risks and **Try normal anyway** draws the normal plot at once. With the ceiling set to `0`, the control is not shown.
- The choice is stored with the panel: in sessions, links and panel sets. It is a view of the plot, like the flips: **Apply to other plots** does not copy it.


(names-on-demand)=
## Cell names of a huge dataset

The names of the cells of a part are not downloaded when the dataset has more than 5 million cells
(`ui.defaults.names_on_demand_above`), whatever the size of the part. The cells of a part are spread
over the whole dataset, so reading their names touches nearly every chunk of the name column: for
100,000 cells of a store of a billion cells that is 477 chunks, 20 to 35 seconds at every step to
another part, before the plot could change. A part step waits for the cell coordinates only, and
what needs a name asks for that name:

- **Hover** asks for the name of the point under the pointer (a moment after the label appears,
  the label shows it); neighbouring points are not asked for.
- **Click** on a point focuses that cell, and the **focused cell** box lists the first names of
  the cells shown. Typing in it searches the cells shown.
- **A cell table** names the rows of the page it shows, one request for them. Its rows start in
  dataset order instead of sorted by Cell ID. Sorting on the Cell ID column, searching the table's
  text or a filter on Cell ID loads every name of the part once ("Loading all cell names to search
  and sort on them…"), and **CSV export** does the same, since the file names every row.
- **Table filters** of a plot, and a table closed over a filter kept by name, use the rows'
  positions, not names; only a table closed over a filter kept by name loads the names.

A part past the large-plot limit (more than 1 million cells) never loads its names; a table of it
is not possible. The setting `ui.defaults.names_on_demand_above` can be lowered to try this on a
small store.

(browser-memory)=
## Browser memory

A browser tab that runs out of memory does not slow down: the browser closes it, and every panel,
filter and focus on screen is lost. Before anything that needs memory in proportion to the
number of points, AnnZarro estimates what it will need and compares it with what is left after
the panels already open:

- **opening, duplicating or reopening a Cell Plot** (its tile in **Create new panel** or
  **Duplicate** or **Reopen** under **Current panels** is greyed out, with the reason when you hover it);
- **a larger subset, All, or every cell** (the dialog's sizes, above);
- **a full-resolution image export** ({doc}`export`);
- **a recolour or a redraw** of a plot.

What does not fit is not started, and the panel or the control says what it needs, what is free
and what helps: close a plot, or show fewer cells. Two limits matter, whatever the computer's RAM: the browser's
JavaScript memory, about 4.4 GB in Chrome on a 64-bit computer, of which a regular plot holds
400 to 900 bytes per point; and the array buffers one tab may hold, about 16.6 GB in Chrome and
15 GB in Safari, of which a plot in large-plot mode holds about 88 bytes per point. The buffers
of every open plot count together: with six Cell Plots open, every cell of a 95.6-million-cell
dataset is refused (six plots of 8 to 9 GB), and the dialog says up to which size they fit.
The headline of a refusal names the limit: **JS memory**, **browser buffers**, **browser
memory** (the share of the computer's memory a tab is given) or **WebGL canvases** (a page keeps
at most 16).
The numbers are estimates from measurements on a laptop ("estimated" in the dialog's memory
line); the server's administrator can loosen or tighten them (`ui.memory`,
{doc}`../reference/configuration`).

Several plots drawn at once (a restored session, a switch to another dataset or a larger subset
with plots open) are drawn one after the other, each checked against what the plots before it
hold. The first ones that fit are drawn; each later one shows **Not drawn: not enough JS
memory** (or the limit that binds), what it needs and what is free, and the ways out: **Half the cells** (or **Show N cells** where half do not fit), **Subset…**,
**Close other plots** (they go to the closed list, and this plot is drawn) and **Draw anyway**.
Draw anyway draws it past the estimate, at your risk: if the tab runs out of memory, the browser
closes it with every panel. A table counts too: a Cell Table of millions of rows holds a few
hundred bytes a row, and one that does not fit says **Not loaded** with the same choices.

Some things do not fit however many plots are closed: 95.6 million table rows need about 34 GB,
and a browser gives a page at most about 4 GB of JavaScript memory. Such a panel says **Too many
rows for this browser** (**Too many points** for a plot) with one line of numbers, and offers only
what helps: **Show N cells**, the largest subset that fits beside what is open (a table offers at most the large-plot size, 1,000,000 cells by default, since a table of millions of rows holds the page for a long time), and **Subset…**.
**Close other plots** and **Half the cells** are not offered there, and neither are **Draw
anyway** and **Load anyway** once the estimate itself is above the browser's ceiling. A Gene
Table or Gene Plot has no subset and says so.

If the tab does close while drawing, nothing is drawn again by itself: the next visit (and a
reload of that tab) shows the session on the welcome screen as **did not finish loading**, with
**Restore with the default subset** beside **Load** ({ref}`last-sessions`). A plot whose draw
the guard had marked as risky also waits for **Draw anyway** when that session is restored. The
browser then keeps an extra margin for plots of about that size (not for smaller ones), and a
size whose plots ended the tab is not offered again with as many plots open. A refusal that only
this margin causes says so ("After this browser's tab ended on 2026-10-17, AnnZarro keeps an extra
margin for this size") and offers **Reset the margin**, in the panel and in the subset dialog.
The margin is forgotten after a week, once a plot that large is drawn, and with **Close all**
when its box to clear everything is ticked.

When a read runs out of memory anyway (the estimate was short, or another tab took the memory),
the panel says so in place of the engine's error: "the browser ran out of memory: Close a plot,
or show fewer cells (a smaller subset), and try again", with **Half the cells**, **Subset…** and
**Close other plots**. A reload then does not draw the same panels again by itself.
**Half the cells** keeps the subset's seed, balance and filter with half its cells, and that size
is then the one that [follows you to other datasets](#subset-size-carried).

## Measured on a large store

On a synthetic store of 1,160,000 cells (Apple M3 Max, Chromium, two UMAP panels, one coloured by
a gene), measured when the subset was introduced:

| | Every cell | Default subset (100,000 cells) |
|---|---|---|
| Open the view | 17 s | 2 s |
| JavaScript heap | 874 MB | 94 MB |
| Recolour by another gene | 21 s | 1.3 s |

Most of the remaining 1.3 s is Plotly redrawing 100,000 coloured points.

```{admonition} What happens on the server
:class: note
Every request on the cell axis (cell names, obs columns, obsm columns, obsp rows, a gene's column of
a layer)
carries the subset's description, a few dozen characters of JSON. The server turns it into the
list of rows once (about 30 ms at 1.16 million cells for a uniform subset), keeps the result in a
small cache, and reads only those rows. Here 8 of the 10 data requests after **Apply** carried the
subset. Gene-axis requests (var columns, varp rows) are unchanged.
```
