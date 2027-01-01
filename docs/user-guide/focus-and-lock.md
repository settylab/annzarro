# Focus and lock

AnnZarro keeps one **focused cell** and one **focused gene** for the whole window. A panel can
draw a slice that depends on them: the focused cell's row of a cells × cells matrix (obsp), the
focused gene's column of a cells × genes layer, the focused gene's row of a genes × genes matrix
(varp), or the focused cell's row of a layer in a gene plot. Clicking a point moves the focus,
and every panel that depends on it redraws from one vector. **Locking** a panel freezes its slice,
so you can move the focus on and compare. The tutorial {doc}`../tutorials/tour` uses the same
model in a first analysis.

This page uses two cell plots on `bm_aging_annzarro.zarr`: on the left, colour = the focused cell's row of
`obsp/diffusion_distance` (how far every cell is from that cell in diffusion space, dark blue for
near; {ref}`tut-diffusion-distance` says what that is); on the right,
colour = the focused gene's column of `layers/kompot_de_Young_to_Old_fold_change`.
The view is {download}`userguide-focus.json <../_tools/views/userguide-focus.json>`; the tour builds both panels step by step ({ref}`tut-tour-cell-row`, {ref}`tut-tour-four-arrows`).

```{figure} ../_static/screens/user-guide/focus-start.png
:class: screenshot
:alt: Two UMAPs. Left, diffusion distance from an HSC on a colour bar from 0 to 10, dark blue around the cell and light grey over the far cells. Right, H2-Q7 fold change in red and blue over all cells. An open black circle marks the focused cell in both.

Start: focused cell = the HSC `HSPC_Old_1#GAAGCCCGTGGCTCTG-1`, focused gene = H2-Q7.
```

The focused cell is marked by an open circle around its point, black (white in the dark theme), in every
cell plot where **Highlight focused cell** is on (the default); gene plots mark the focused gene the
same way. {doc}`plot-options` changes its size, edge and fill.

## Hover, then click to focus

1. Move the pointer over a point in the left plot. A label shows the cell name, its x and y
   values, its colour value `c`, and the columns listed in the panel's hover settings (here
   `highres_celltype` and `Age`). Numbers are shown to 4 significant digits.

   ```{figure} ../_static/screens/user-guide/focus-hover.png
   :class: screenshot
   :width: 70%
   :alt: The diffusion distance UMAP with a hover label over a cell showing its name, x 12.23, y 3.241, c 4.374, highres_celltype GMP and Age Old.

   Hover label in a cell plot.
   ```

2. Click the point. That cell becomes the focused cell: the **Focused cell** picker in the header
   shows its name, and the left plot redraws with the distances from the new cell. Its colour
   range is locked at 0 to 10, so a shade means the same distance for both cells
   ({doc}`colour-scales`); a range that is not locked rescales to each new row.

   ```{figure} ../_static/screens/user-guide/focus-after-click.png
   :class: screenshot
   :alt: After the click, the left UMAP is darkest around a GMP higher up in the embedding; the right UMAP is unchanged except that the open circle moved to the clicked cell.

   After clicking a GMP (`HSPC_Old_3#GGGTATTAGGCCGCTT-1`).
   ```

3. The right plot keeps its colours, because the fold change depends on the focused gene, not the
   focused cell; only its focus marker moves.

A click picks the point nearest to the pointer. Where points overlap, clicking the same spot again
steps to the next point under the pointer, so every cell in a dense patch can be reached (here, a
second and third click at the same place focused two other cells). Clicking a point in a **gene
plot** focuses that gene in the same way, and clicking a gene or cell name in a table does too
({doc}`tables-and-filters`). So does a click on a gene's name in a Gene Signature panel
({doc}`gene-signature`), and on a single-gene chip or a gene's dot, heatmap cell or label in a Cell-Gene Plot
({doc}`cell-gene-plot`).

```{admonition} What happens on the server
:class: note
The click sent exactly one data request: `GET /api/v1/data/obsp/diffusion_distance?rows=2991`
(row 2991 is the clicked cell), answered with 8,090 float32 values. The server read only the
chunks that hold that row. The right plot sent nothing. A row or column that the browser has
already fetched is served from its cache, so stepping back through the history is free.
Measurements of bytes and time per click are in {doc}`../reference/performance`.
```

## Step back with the history arrows

```{figure} ../_static/screens/user-guide/focus-cell-history.png
:class: screenshot
:width: 50%
:alt: The focused cell part of the header, with the Previous cell arrow (1) and the picker (2) outlined.

Previous cell (1) and the focused cell picker (2).
```

1. Click **Previous cell** (1). The focus returns to the HSC and the distance panel shows its row again.
2. **Next cell** moves forward again. The gene history arrows work the same way for genes.

(paste-to-focus)=
## Paste a cell or gene name

Copy a cell or gene name anywhere (a spreadsheet, another tool, a message), click on the page
outside a text box and press **Ctrl+V** (**Cmd+V** on a Mac). If AnnZarro recognises the text, the
cell or gene becomes the focused cell or gene, as if you had picked it in the header, and a short
notice says so: "Focused cell hdfihbcc-1 (from clipboard)".

* The plain case: the text is one name, or its first line is one name with more lines after it
  (the hover label that **C** copies). AnnZarro tries it as a cell name, then as a gene
  name, in the open dataset.
* If the name is not in the open dataset, the notice says so ("hdfihbcc-1 is not in this dataset").
* Text that is not a name AnnZarro knows how to read is ignored without a notice, because people paste
  for other reasons. Text longer than 4,096 characters is ignored.
* Pasting into a text box (a picker, a filter, a search field) or while a dialog is open pastes
  the text as usual.
* A site can teach AnnZarro to read more, for example a whole table row copied from another
  platform, which also names the dataset. When the row names another dataset on the server,
  AnnZarro asks "hdfihbcc-1 is in BL_1697_spatial_annzarro.zarr. Open it?" and opens it only when
  you press **Open**. It never switches dataset by itself. See {ref}`admin-paste-focus`.
* Text copied with **C** over a plot also carries the hovered cell or gene, its dataset and that
  plot's view. Pasted into AnnZarro, the carried cell or gene is focused, whatever the site's rules
  say, and another dataset is offered with the same "Open it?" question. With the pointer over a
  panel, the panel takes the view as well ({ref}`more <copy-view>`); the view is applied even where an
  administrator has switched paste-to-focus off, while the focus is not.

## Lock a panel

Every axis or colour that follows the focus (types `obsp`, `layer` and `varp`) has two extra
buttons to the right of its third drop-down: a **lock** and, while locked, a **refocus**
crosshair.

1. Open the left panel's controls with its **Toggle controls** chevron.
2. In the **Color** row, the third drop-down reads "Focused cell HSPC_Old_1#…". Click the open
   padlock (2) to the right of it. It turns blue and closed: the panel is now locked to that cell's
   row. The drop-down then names the locked cell, "Locked cell HSPC_Old_1#…", at once.

   ```{figure} ../_static/screens/user-guide/focus-lock-button.png
   :class: screenshot
   :alt: The Color row: obsp, diffusion_distance, the focused-cell drop-down (1) and the closed blue lock button (2).

   Locked: the row is pinned to the HSC.
   ```

3. Click **Next cell** in the header (or click any other cell). The focused cell changes and the
   focus marker moves to the GMP in both panels, but the locked panel keeps the HSC's distances.

   ```{figure} ../_static/screens/user-guide/focus-locked.png
   :class: screenshot
   :alt: Left, the plot stays darkest around the HSC while the focus marker sits on the GMP above it; right, the fold change UMAP with the focus marker on the GMP.

   The left panel stays on the HSC while the focus is on the GMP.
   ```

4. Because the locked cell and the focused cell now differ, a crosshair button (1) appears next to
   the lock (2).

   ```{figure} ../_static/screens/user-guide/focus-locked-refocus.png
   :class: screenshot
   :alt: The Color row with the crosshair button (1) and the lock (2).

   The crosshair appears while the locked cell differs from the focused cell.
   ```

   Clicking the crosshair makes the **locked** cell the focused cell again (here: back to the HSC);
   the panel stays locked. To make the panel follow the focus again, click the lock to open it;
   the panel then redraws for the current focused cell.

The lock belongs to **Focused gene** only. A gene (or, in a Gene Plot, a cell) that you pick by name is simply that gene: in a Count Plot input or a Venn or UpSet condition, type part of its name into
the **Search genes and sets** field joined to the drop-down and pick it, and the row keeps it, with the drop-down reading "Locked gene …". (The Cell Plot and the Gene Plot have no such field: the focus is how they pick.) Its lock
button is greyed out, with the reason "A named gene does not follow the focus", and cannot turn it into a follower; the first entry, "Focused gene …",
still follows the focus, and choosing it is the way back. The same holds for a gene you locked once the focus has moved on: it is now just that gene,
so choose **Focused gene** to follow again. A Count Plot input and a Venn or UpSet condition work the same way.

The open circle always marks the focused cell, in locked and unlocked panels alike; the
locked cell is named in the drop-down and in the colour bar title.

```{admonition} What happens on the server
:class: note
A locked panel sends nothing when the focus moves. Locking is stored in the panel's settings
(`"locked": true` together with the locked cell or gene), so panel sets and share links reopen it
locked to the same slice.
```

(focus-outside-subset)=
## A focused cell outside the shown cells

On a cell subset ({doc}`subsets`) the focused or a locked cell can be one the subset does not
show: a cell of another part after a step with **›**, one a filter leaves out, or one picked by
name. It stays focused (or locked), and every panel that depends on it still draws its slice
over the cells shown. A focus is replaced only when the dataset does not have the cell at all.

Here `bm_aging_annzarro.zarr` is shown in parts of 3,000 cells ({download}`userguide-focus-outside.json
<../_tools/views/userguide-focus-outside.json>`). The HSC is in part 2; one click on **›** shows
part 3, which does not hold it (the same focus on a cell outside the shown part is built step by step, on a dataset of
95 million cells, in {ref}`tut-millions-outside`):

```{figure} ../_static/screens/user-guide/focus-outside.png
:class: screenshot
:alt: Part 3 of 3. Left, the diffusion distance from the HSC coloured over part 3's cells, with a small hollow red ring where the HSC lies; right, the same cells by cell type with the ring among the HSCs. Both panels say "Focused cell HSPC_Old_1#GAAGCCCGTGGCTCTG-1 is not among the shown cells".

The distance from the HSC over the cells of part 3, which does not contain the HSC.
```

- **Its slices are read as before.** The left panel is the HSC's row of
  `obsp/diffusion_distance`, restricted to part 3's cells: how far each of them is from the
  HSC. A layer row in a gene plot, and table columns that follow the cell, work the same way.
- **A hollow red ring** marks where the cell lies, instead of the open circle of a shown cell. It
  is drawn when **Highlight focused cell** is on and every axis is the cell's own value (an obs
  column, an embedding or a gene); it is not drawn when an axis is an obsp row, nor in
  large-plot mode. It is not one of the plotted cells: it has no colour value and is not counted.
- **In large-plot mode**, which draws no ring (a cell the plot shows is marked by an open
  circle, as in a regular plot), the plot's status line carries a tag "… not shown"; its **Go to its part**
  shows the part that holds the cell.
- **The header marks it** next to the focused cell picker (1): "not in part 3 of 3", or "not
  shown" without parts. Axis menus and table column titles that name the cell add "(not shown)".

```{figure} ../_static/screens/user-guide/focus-outside-header.png
:class: screenshot
:alt: The header: the focused cell picker showing HSPC_Old_1… and next to it the badge "not in part 3 of 3" (1); below, the dataset bar at Part 3 of 3.

The header after the step.
```

**Picking a cell by name** searches the whole dataset. The shown cells' matches come first;
cells of other parts follow, tagged **not shown**, and can be picked like any other:

```{figure} ../_static/screens/user-guide/focus-outside-picker.png
:class: screenshot
:width: 50%
:alt: The focused cell picker with the text "ung_1#AAAGG" typed and two matches: HSPC_Young_1#AAAGGGCGTGTATTG… and, tagged not shown, HSPC_Young_1#AAAGGATT….

Two matches: the first is in part 3, the second in another part.
```

Locks work the same way: a panel locked to a cell keeps that cell's slice through every step,
including the parts that do not hold it. Share links and panel sets reopen with the same focus
and locks, also when their subset does not show those cells.

```{admonition} What happens on the server
:class: note
A shown cell is read by its position among the cells shown (`rows=780`); a cell the subset does
not show is read by its row in the dataset (`dataset_rows=2089`), and an obsp row is then
restricted to the cells shown on the server, so the reply is the same size either way. Before a
step the app notes the dataset rows of the focused and locked cells (one small request), so it
finds them in the next part without searching by name. Share links carry those rows as a hint
(`cellRows`, {doc}`../reference/deep-links`). The requests are in
{ref}`http-outside-cells`.
```

## Compare two genes on one scale

Lock and a fixed colour range together give a side-by-side comparison. The view
{download}`userguide-compare-genes.json <../_tools/views/userguide-compare-genes.json>` has two
copies of the fold-change plot. The left one is locked to H2-Q7; the right one follows the focused
gene, here S100a9. Both use the colour range −1 to 1 with **Lock range** on, so equal colours mean
equal fold changes ({doc}`colour-scales`). The same lock (there on a cell, here on a gene) is built step by step in
the tour ({ref}`tut-tour-lock`).

```{figure} ../_static/screens/user-guide/focus-compare-genes.png
:class: screenshot
:alt: Two fold-change UMAPs on the same RdBu scale from -1 to 1: left H2-Q7, rising with age in most cells; right S100a9, with a blue cluster around the focus marker.

Left: locked to H2-Q7. Right: follows the focused gene (S100a9). Same scale.
```

To build it yourself:

1. Make a cell plot coloured by `layer` → `kompot_de_Young_to_Old_fold_change` → "Focused gene".
2. Click **Split side by side** in its tile header, then click **Duplicate** on the panel's row under
   **Current panels** in the new pane to make a copy.
3. In the first panel, click the lock in the Color row.
4. In both panels, type `-1` in **Min** and `1` in **Max** and click **Lock range**.
5. Pick another gene in the header: only the unlocked panel changes.

The same pattern works with a gene plot locked to one cell's row of a layer while the other follows
the focused cell, or with two obsp rows. The tutorial {doc}`../tutorials/cells-and-genes` compares a
locked HSC with a focused monocyte this way ({ref}`tut-cg-rows`).
