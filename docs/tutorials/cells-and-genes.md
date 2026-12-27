(tut-cells-and-genes)=
# Read a cells × genes layer one gene or one cell at a time

*The question: where does a gene change, and how do two cells differ?*

Kompot {cite:p}`otto2025kompot` estimates a fold change for every cell and every gene: a cells x
genes layer. Summarised per gene, it gives a volcano. But a gene with a mean change near zero can
still change strongly in one cell state, and two cells can carry different sets of changes. To see
either, read the layer itself: a gene's **column** over the cells, and a cell's **row** over the
genes.

This tutorial follows Chil3. Its mean log fold change over all cells is −0.061, so a volcano puts it
near zero, yet it falls by about 0.3 in monocytes, a factor of two. You then lock one monocyte and
compare its fold changes, gene by gene, with those of a progenitor cell, and you check which
differences clear Kompot's own uncertainty.

## What you need

- AnnZarro 0.8.0 or later (the steps use its control names).
- AnnZarro running locally ({doc}`../getting-started/quickstart`) with
  `bm_aging_annzarro.zarr` in its data directory ({doc}`../data/demo-data`). Steps 1 and 2 and
  the axes of step 3 also work on the base store `bm_aging.zarr`, except where a step names a field below.
- These fields:

| Slot | Key | Used for |
|---|---|---|
| `layers` | `kompot_de_Young_to_Old_fold_change` | colour in step 1 (a gene's column); both axes in step 3 (a cell's row) |
| `layers` | `kompot_de_Young_smoothed`, `kompot_de_Old_smoothed` | colour in step 2 |
| `obs` | `kompot_da_Young_to_Old_lfc_direction` | the cells where both ages are sampled, step 1 |
| `obs` | `midres_celltype` | the cell types in the cell table |
| `obsm` | `X_umap` | UMAP axes |
| `var` | `kompot_de_Young_to_Old_is_de` | colour in step 3, and the called genes of the tables |
| `layers` | `kompot_de_Young_to_Old_fold_change_zscores` | the noise level in step 3 |

The fold change is Old minus Young smoothed expression, per cell and gene, on the log10 scale of
`logged_counts`: 0.3 is a factor of two, 1 a factor of ten. The layers are dense 8,090 x 16,285 float32
arrays. A gene's column and a cell's row are each one request.

The colours and axes below are **live**: they read a column or row of a layer when the focus changes.

(tut-cg-column)=
## 1. Where does a gene change? Read its column

::::{dropdown} Start here: cells with a Chil3 fold change below −0.25, and the masked UMAP
```{literalinclude} ../_static/panelsets/tutorials/tut-cg-column.url.txt
:language: text
```
Panel set file: {download}`tut-cg-column.json <../_static/panelsets/tutorials/tut-cg-column.json>`. The link is
ready for a local server; {ref}`what to change for yours <tut-start-links>`.
::::

1. Open `bm_aging_annzarro.zarr` with the dataset button (left of the bar under the header) and set **Focused gene** to `Chil3`.
2. Set **Focused cell** to `Mature_Young_2#TCAATTCAGTGAGGCT-1` (type `TCAATTCAGTGAGGCT` and pick it).
   This is the monocyte you will lock in step 3.
3. Add a cell plot. Open its controls. Set **X** and **Y** to `obsm`, `X_umap`, columns
   `0` and `1`.
4. Set **Color by** to `layer`, `kompot_de_Young_to_Old_fold_change`, "Focused gene …".
5. Choose **Map** `RdBu` and press **Center at 0**, so blue is a loss and red a gain.
6. Make sure **Highlight focused cell** is on. The focused monocyte gets a dark marker.
7. Add a cell table with the columns `midres_celltype` and `kompot_da_Young_to_Old_lfc_direction` (from **obs**).
   **Add condition**: the direction column **Equals** `neutral`. The table keeps 7,018 of 8,090 cells. Rename the table
   `Both ages sampled`, and in the cell plot set **Table** to it. Cells outside the table turn grey.

A fold change between two ages is an estimate only where both ages have cells. The stored abundance result calls a cell
`neutral` where neither age is rare, so this page reads the fold change in those cells.

```{figure} ../_static/screens/tutorials/cg-column-umap.png
:class: screenshot
:alt: UMAP coloured by Chil3's fold change in the cells where both ages are sampled; the monocyte region is dark blue and carries the marked cell, the neutrophil arch at the top is light blue, the other cells are grey.

Chil3's fold change in the cells where both ages are sampled. The darkest blue lies in the monocyte region; the marked
cell is the focused monocyte (−0.37).
```

The mean log fold change of Chil3 is −0.061, but per cell it runs from −0.66 to +0.26 in these cells. A cell table shows
where the loss is:

8. In the table, add the focused gene's column of the fold-change layer (**Columns**, **layers**: choose the layer and tick `Chil3`,
   listed as `(focused)`). **Add condition**: that column **Less than** `-0.25`. The table keeps 531 cells.

```{figure} ../_static/screens/tutorials/cg-column-cells.png
:class: screenshot
:alt: A cell table named Both ages sampled with two conditions, the direction equals neutral and the Chil3 fold change less than -0.25, reading 531 entries, beside a UMAP where only those cells are coloured, in the monocyte region.

The 531 cells with a Chil3 fold change below −0.25 lie in the monocyte region.
```

9. **Add condition**: `midres_celltype` **Equals** `Monocyte`. The table reads 293 entries: 293 of the 531 cells are
   monocytes; 154 are monocyte progenitors and 64 neutrophils. The data contain 388 monocytes.

(tut-cg-shared-scale)=
## 2. Compare Young and Old on one colour scale

::::{dropdown} Start here: the fold change, Young and Old on a shared scale
```{literalinclude} ../_static/panelsets/tutorials/tut-cg-shared-scale.url.txt
:language: text
```
Panel set file: {download}`tut-cg-shared-scale.json <../_static/panelsets/tutorials/tut-cg-shared-scale.json>`. The link is
ready for a local server; {ref}`what to change for yours <tut-start-links>`.
::::

Each plot scales its colours to its own data by default. To compare two plots, give them the
same range and lock it ({doc}`../user-guide/colour-scales`).

1. Add two more cell plots with the UMAP axes. Colour the first by `layer`,
   `kompot_de_Young_smoothed`, "Focused gene …", the second by `kompot_de_Old_smoothed`. In both, set **Table** to
   `Both ages sampled`.
2. In each, choose **Map** `Viridis`, type `0` in **Min** and `2.58` in **Max**, and press
   **Lock range**. 2.58 is the larger of the two maxima (Young 2.58, Old 2.43).

```{figure} ../_static/screens/tutorials/cg-range-controls.png
:class: screenshot
:alt: Colour controls with Map Viridis, Min 0, Max 2.58 and Lock range pressed.

The colour controls of the Young plot. With **Lock range** on, a new focused gene keeps the range.
```

```{figure} ../_static/screens/tutorials/cg-shared-scale.png
:class: screenshot
:alt: Three UMAPs side by side: Chil3 fold change, Young smoothed and Old smoothed on one 0 to 2.58 scale.

On the shared scale the monocyte region (marked cell) is lighter in Young than in Old: hover the focused monocyte, 1.82 in
Young and 1.45 in Old.
```

Without the lock, a focus change rescales each plot to the new gene's range, and the two plots
drift apart again.

(tut-cg-rows)=
## 3. How do two cells differ? Read their rows

::::{dropdown} Start here: the locked monocyte against the focused LMPP, with the AND/OR table
```{literalinclude} ../_static/panelsets/tutorials/tut-cg-rows.url.txt
:language: text
```
Panel set file: {download}`tut-cg-rows.json <../_static/panelsets/tutorials/tut-cg-rows.json>`. The link is
ready for a local server; {ref}`what to change for yours <tut-start-links>`.
::::

A gene plot can use a cell's row of a layer as an axis. One axis stays on a locked cell; the other
follows the focus.

1. Keep the monocyte focused. Add a gene plot and open its controls.
2. Set **X** to `layer`, `kompot_de_Young_to_Old_fold_change`, "Focused cell …". Press the
   lock button to the right of the axis (title "Lock (keep current selection)"). It turns blue: the
   x axis now stays on this monocyte.
3. Set **Y** to the same layer, "Focused cell …", and leave its lock open.
4. Set **Color by** to `var`, `kompot_de_Young_to_Old_is_de`: the genes Kompot calls are orange, the others blue.
5. Set **Focused cell** to the LMPP `HSPC_Old_2#ACTCTCGCAAACCGGA-1` (type `ACTCTCGCAAACCGGA`, or click it in a UMAP).
   The y axis reloads with the LMPP's row; the x axis stays on the monocyte.

```{figure} ../_static/screens/tutorials/cg-rows-controls.png
:class: screenshot
:alt: Gene plot controls: x axis on the locked monocyte with a blue lock, y axis following the focused LMPP, colour kompot_de_Young_to_Old_is_de.

The controls after step 5: x locked (blue) to the monocyte, y following the focused LMPP.
```

Once the focus has moved, the locked x axis reads "Locked cell Mature_Young_2#…" in its third box
and the crosshair button appears beside its lock; the y axis reads "Focused cell
HSPC_Old_2#…".

```{figure} ../_static/screens/tutorials/cg-rows-plot.png
:class: screenshot
:alt: Scatter of every gene's fold change in the locked monocyte (x) against the focused LMPP (y), called genes orange and the rest blue; the ring marks Chil3 at the far left.

The marked gene is Chil3: −0.37 in the monocyte, +0.01 in the LMPP.
```

Genes that change in the same direction in both cells fall in the lower left and upper right. Along the x axis lie the genes
that change in the monocyte only, Chil3 among them and Prtn3 at (+0.39, +0.07). The two rows have similar sizes: −0.37 to
+0.39 in the monocyte, −0.32 to +0.47 in the LMPP. Hover over the point at (0.30, 0.39): it is H2-Q7.

```{figure} ../_static/screens/tutorials/cg-rows-hover.png
:class: screenshot
:alt: Hover label on H2-Q7 at x 0.3032 and y 0.3861, a called gene.

H2-Q7 rises in both cells.
```

Now each gene's colour could say more than whether it is called. Coloured by the focused gene's row of a gene by gene
correlation, the same plot becomes a search for genes that respond together: {doc}`compare-cell-states`.

(tut-cg-andor)=
### Count the directions with AND/OR

A gene table counts the directions from the two rows themselves, for any pair of cells:

1. Add a gene table with the column `kompot_de_Young_to_Old_is_de` (**var**) and, from
   **layers** in **Columns**, the fold-change columns for the locked monocyte and for the focused cell (one tick each).
2. Build this filter in **Advanced search** (in the table's **Filter**): `kompot_de_Young_to_Old_is_de` **Equals** `Yes` AND a group joined by OR, which
   holds two AND groups: (monocyte column **Greater than** `0` AND focused-cell column **Less than** `0`) and
   (monocyte column **Less than** `0` AND focused-cell column **Greater than** `0`). To nest a group, use
   the arrow button next to a condition.
3. The table reads "Showing 1 to 25 of 75 entries".

```{figure} ../_static/screens/tutorials/cg-rows-table.png
:class: screenshot
:alt: The Filter pop-over of a gene table with is_de Equals Yes AND two AND groups joined by OR, over the table's rows; 75 of 16,285 genes.

Called AND ((monocyte up AND LMPP down) OR (monocyte down AND LMPP up)): 75 genes.
```

Of the 190 called genes, 115 change in the same direction in the two cells and 75 in opposite directions.

(tut-cg-noise)=
### Which changes clear Kompot's uncertainty?

::::{dropdown} Start here: coloured by z-score, with the noise filter
```{literalinclude} ../_static/panelsets/tutorials/tut-cg-noise.url.txt
:language: text
```
Panel set file: {download}`tut-cg-noise.json <../_static/panelsets/tutorials/tut-cg-noise.json>`. The link is
ready for a local server; {ref}`what to change for yours <tut-start-links>`.
::::

The store holds Kompot's fold-change z-score layer, the fold change divided by its
posterior standard deviation. Kompot's variance here is shared by all genes of a cell
(0.121 for the monocyte, 0.072 for the LMPP), so |z| > 1.96 is a band of ±0.24 on the x axis and
±0.14 on the y axis.

1. Colour the scatter by `layer`, `kompot_de_Young_to_Old_fold_change_zscores`, "Focused
   cell …", with **Map** `RdBu`, Min `-4`, Max `4` and **Lock range**. Because the variance
   is per cell, this colour repeats the y position scaled by 1/0.072; it marks which genes clear
   the noise in the LMPP.
2. In the gene table, use the z-score layer's columns for the two cells and the filter
   `kompot_de_Young_to_Old_is_de` **Equals** `Yes` AND monocyte z **Not between** `-1.96` and `1.96` AND focused-cell
   z **Not between** `-1.96` and `1.96`.
3. The table keeps 3 genes: AW112010, H2-Q7 and Psmb9, all changing in the same direction in both cells.

```{figure} ../_static/screens/tutorials/cg-noise-page.png
:class: screenshot
:alt: The scatter coloured by the LMPP's fold-change z-score next to a table of the 3 called genes beyond 1.96 standard deviations in both cells.

Three called genes change beyond the noise level in both cells, all in the same direction.
```

None of the 75 genes with opposite signs clears the noise level in both cells. Most opposite signs are small values on either
side of zero.

(tut-cg-check)=
## Check the numbers

| Statement | How to check it in AnnZarro | Result |
|---|---|---|
| Chil3 mean log fold change −0.06 | gene table, `kompot_de_Young_to_Old_mean_lfc`; or hover Chil3 in a volcano | −0.0606 |
| cells where both ages are sampled | cell table, direction equals `neutral` | 7,018 of 8,090 cells |
| it falls in monocytes | cell table, Chil3 fold change < −0.25, then cell type = Monocyte | 531 cells, 293 of them monocytes |
| 115 same, 75 opposite | the nested AND/OR filter | 75 entries |
| noise level, both cells | the z-score filter | 3 entries |

(tut-cg-views)=
## Open the views

The views of this tutorial, each also in the **Start here** box of its section. They are ready
for a local server with `bm_aging_annzarro.zarr` in its data directory; {ref}`tut-start-links`
says which part to change for another server address or store location.

::::{dropdown} Step 1: cells with a Chil3 fold change below −0.25, and the masked UMAP
```{literalinclude} ../_static/panelsets/tutorials/tut-cg-column.url.txt
:language: text
```
::::

::::{dropdown} Step 2: Chil3 fold change, Young and Old on a shared scale
```{literalinclude} ../_static/panelsets/tutorials/tut-cg-shared-scale.url.txt
:language: text
```
::::

::::{dropdown} Step 3: locked monocyte against the focused LMPP, with the AND/OR table
```{literalinclude} ../_static/panelsets/tutorials/tut-cg-rows.url.txt
:language: text
```
::::

::::{dropdown} Step 3: coloured by z-score, with the noise filter
```{literalinclude} ../_static/panelsets/tutorials/tut-cg-noise.url.txt
:language: text
```
::::

The same panels as panel-set files:
{download}`tut-cg-column.json <../_static/panelsets/tutorials/tut-cg-column.json>`,
{download}`tut-cg-shared-scale.json <../_static/panelsets/tutorials/tut-cg-shared-scale.json>`,
{download}`tut-cg-rows.json <../_static/panelsets/tutorials/tut-cg-rows.json>`,
{download}`tut-cg-noise.json <../_static/panelsets/tutorials/tut-cg-noise.json>`. **Load panel set** >
**Upload file** (**Open file…** in the desktop app), choose the file, then **Load** on its card, opens the panels in their layout with the dataset and focus (or use the links above)
({ref}`tut-tour-load-file`, {doc}`../user-guide/panel-sets`).

The paper's cells-and-genes figure is made of these three kinds of view: {doc}`../paper/cells-and-genes`.

## What you learned

- A layer is read by columns (one gene over all cells, as a colour) and by rows (one cell over all
  genes, as an axis of a gene plot).
- A cell table on a stored call masks a plot to the cells you want to read.
- **Lock range** with a typed Min and Max puts two plots on one colour scale.
- A locked axis stays on one cell while the other axis follows the focus.
- Nested AND/OR filters in a table count genes from live rows, for any pair of cells.

Previous: {doc}`gene-similarity` reads a gene x gene matrix one row at a time.
