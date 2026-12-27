(tut-group-statistics)=
# Gene statistics over groups of cells

*The question: do cell types respond to age in the same way?*

The store holds Kompot's estimate {cite:p}`otto2025kompot`, for every cell and gene, of how expression changes from
young to old mice. This tutorial summarises it over whole cell types: each gene's mean fold change over the cells of a
group, as the axis of a gene plot, a column of a gene table and the colour of a heatmap, computed on request.

The tutorial {doc}`cells-and-genes` compares the same fold changes for **two single cells**, a monocyte and an LMPP.
Here the comparison is between groups of cells, and any group can take part: a cell type, a finer cell state, or the
cells that pass a cell table's filter.

## What you need

- AnnZarro 0.8.0 or later, running locally ({doc}`../getting-started/quickstart`), with `bm_aging_annzarro.zarr` in its
  data directory ({doc}`../data/demo-data`).
- About 25 minutes.
- These fields:

| Slot | Key | Used for |
|---|---|---|
| `obs` | `midres_celltype`, `highres_celltype` | the groups: 19 cell types, then the finer states of the monocyte lineage |
| `obs` | `Age` | the cell tables of section 6 |
| `layers` | `kompot_de_Young_to_Old_fold_change` | the statistic: Old minus Young smoothed expression, per cell and gene |
| `layers` | `logged_counts` | the measured expression, in sections 6 and 7 |
| `var` | `kompot_de_Young_to_Old_is_de`, `kompot_de_Young_to_Old_mahalanobis` | the genes the stored run calls (190), and its significance |
| `var` | `monocyte_fold_change`, `kompot_de_Young_to_Old_mean_lfc` | one monocyte's row of the fold-change layer (section 2); the stored mean over all cells (section 3) |
| `varm` | `mean_by_celltype` | per-cell-type means of `logged_counts`, computed in Python when the store was built |

The store holds no per-cell-type statistic of the fold-change layer. Every statistic below is computed by AnnZarro when
a panel asks for it: one request returns the mean, the fraction of cells and the other statistics of every gene over
the group's cells. At 8,090 cells each takes a moment.

The counts of called genes below are those of the run stored in `bm_aging_annzarro.zarr`, whose
`kompot_de_Young_to_Old_is_de` marks 190 genes.

(tut-gstat-axes)=
## 1. Two cell types as the axes of a gene plot

::::{dropdown} Start here: mean fold change in monocytes against neutrophils
```{literalinclude} ../_static/panelsets/tutorials/tut-gstat-two-types.url.txt
:language: text
```
Panel set file: {download}`tut-gstat-two-types.json <../_static/panelsets/tutorials/tut-gstat-two-types.json>`.
The link is ready for a local server; {ref}`what to change for yours <tut-start-links>`.
::::

The fold change is a difference of log10 expression: 0.3 is a factor of two, 1 a factor of ten.

1. Add a **Cell Grouping**. **Add factor ▾**, **Column…**, then `obs` and `midres_celltype`, and **Add**. The group
   list shows 19 groups, from Neutrophil (2,221 cells) to ILC (13). Rename the panel "Cell types" (click its title).
2. Add a **Gene Plot**. Each point is a gene.
3. Set **X** to `layer`, then the layer `kompot_de_Young_to_Old_fold_change`. In the next list, under **Cell
   groupings**, choose "Cell types"; a list of its groups follows; choose `Monocyte`. The button at the end of the row
   shows **x̄**: the statistic is the mean. Each gene's x is now its mean fold change over the 388 monocytes.
4. Set **Y** the same way, with the group `Neutrophil`.
5. Set **Color by** to `var`, `kompot_de_Young_to_Old_is_de`: the 190 called genes of the stored run are one colour.
6. Focus the gene Chil3.

```{figure} ../_static/screens/tutorials/gstat-axis-row.png
:class: screenshot
:alt: The controls of a gene plot. X reads layer, kompot..., Cell types, Monocyte and a button with x-bar; Y reads the same with Neutrophil; Color reads var, kompot_de_Young_to_Old_is_de.

The X and Y rows: the layer, the grouping, the group, and the statistic's button (x̄, the mean).
```

```{figure} ../_static/screens/tutorials/gstat-two-types-plot.png
:class: screenshot
:alt: A scatter of 16,285 genes, the mean fold change in monocytes on x from about -0.35 to 0.4, in neutrophils on y from about -0.2 to 0.3. Called genes are orange, the rest blue. Chil3, circled, sits at the left, below the x axis.

Mean fold change in monocytes (x) against neutrophils (y). Chil3, the focused gene, is circled at the left, near the x axis.
```

Hover a point for its gene and both values.

- **Upper right, a shared response.** H2-Q7 is +0.30 in monocytes and +0.24 in neutrophils.
- **Along x, monocytes only.** Chil3 is −0.31 in monocytes and −0.05 in neutrophils; Prtn3 is +0.31 and −0.01.
- **Along y, neutrophils only.** Lilr4b is 0.00 in monocytes and +0.31 in neutrophils.

Of the 190 called genes, 23 are beyond 0.1 in both cell types, and all 23 change in the same direction.

Which called genes move most in monocytes? A cut-off on a gene table answers it, and the table can mark its genes in
the plot.

::::{dropdown} Start here: the genes that move in monocytes, highlighted
```{literalinclude} ../_static/panelsets/tutorials/tut-gstat-monocytes.url.txt
:language: text
```
Panel set file: {download}`tut-gstat-monocytes.json <../_static/panelsets/tutorials/tut-gstat-monocytes.json>`.
::::

7. Add a **Gene Table** with `kompot_de_Young_to_Old_is_de` from **var** and, from **Cell groupings** in **Columns**, the
   columns `Monocyte` and `Neutrophil` on `kompot_de_Young_to_Old_fold_change` with **x̄** (section 3 shows it).
   Rename the table "Moves in monocytes".
8. **Advanced search** (in the table's **Filter**): `kompot_de_Young_to_Old_is_de` **Equals** **Yes**, and a group of two conditions joined by
   **OR**: `Monocyte: mean · kompot_de_Young_to_Old_fold_change` **Greater than** `0.25`, or the same **Less than**
   `-0.25`. The table keeps 9 genes.
9. In the plot, set **Table** to "Moves in monocytes": the 9 genes keep their colour and the others turn grey.

```{figure} ../_static/screens/tutorials/gstat-monocytes-plot.png
:class: screenshot
:alt: The monocyte against neutrophil plot with all genes grey but nine orange ones: six at the right, with a monocyte mean between 0.25 and 0.37; three at the left, near -0.32. AW112010 is circled at the right.

The 9 called genes whose mean fold change in monocytes is beyond ±0.25, highlighted by the table.
```

Six rise in monocytes: Fosb (+0.37), AW112010 (+0.35), Prtn3 (+0.31), H2-Q7 (+0.30), Pim1 (+0.26) and Pbx1 (+0.25).
Three fall: Fkbp5 (−0.33), Apoe (−0.32) and Chil3 (−0.31). In neutrophils only H2-Q7 moves as far (+0.24). The cut-off
is yours to move. To find the genes that change together with one of these, gene by gene, see
{doc}`compare-cell-states`, where focusing Cd74 lights up the MHC class II genes by their correlation.

(tut-gstat-diagonal)=
## 2. One cell or the whole cell type?

::::{dropdown} Start here: one monocyte against the mean of all monocytes
```{literalinclude} ../_static/panelsets/tutorials/tut-gstat-diagonal.url.txt
:language: text
```
Panel set file: {download}`tut-gstat-diagonal.json <../_static/panelsets/tutorials/tut-gstat-diagonal.json>`.
::::

`var/monocyte_fold_change` is the row of the fold-change layer for one monocyte, the cell {doc}`cells-and-genes` locks.
Set **X** to `var`, `monocyte_fold_change`, and keep **Y** on the Monocyte mean.

```{figure} ../_static/screens/tutorials/gstat-diagonal-plot.png
:class: screenshot
:alt: A narrow band of genes along the diagonal from the lower left to the upper right: one monocyte's fold change on x, the mean over all monocytes on y.

One monocyte (x) against the mean of all 388 monocytes (y): the points lie along the diagonal.
```

The two agree (over the 16,285 genes, r = 0.93; over the called genes 0.98), because the fold change is smooth across
similar cells. The single cell is a little more extreme: Chil3 −0.37 for the cell against −0.31 for the cell type,
Prtn3 +0.39 against +0.31. To compare any two single cells by clicking, one of them locked, see
{doc}`compare-cell-states`.

(tut-gstat-columns)=
## 3. Group statistics as columns of a gene table

::::{dropdown} Start here: genes that move in monocytes and not in neutrophils
```{literalinclude} ../_static/panelsets/tutorials/tut-gstat-columns.url.txt
:language: text
```
Panel set file: {download}`tut-gstat-columns.json <../_static/panelsets/tutorials/tut-gstat-columns.json>`.
::::

*The question: which of the nine move in monocytes and not in neutrophils?*

1. Add a **Gene Table**. In its **Columns**, choose **var** and tick `kompot_de_Young_to_Old_is_de` and
   `kompot_de_Young_to_Old_mean_lfc`. Rename the table "In monocytes, not in neutrophils".
2. In **Columns**, choose **Cell groupings**: a grouping, one of its groups, a layer, the aggregation button and **Add**.
   With the grouping `Cell types`, choose the group `Monocyte`, the layer
   `kompot_de_Young_to_Old_fold_change`, keep **x̄**, and press **Add**. Do the same for `Mono P` (monocyte progenitors)
   and `Neutrophil`. Each new column is in the table at once and fills in once its statistic has come.

```{figure} ../_static/screens/tutorials/gstat-table-tab.png
:class: screenshot
:alt: The Columns list of a gene table with Cell groupings chosen: the grouping and group selects, the layer select, the x-bar button and Add; under the heading Cell types three ticked columns, each starting with x-bar, for Monocyte, Mono P and Neutrophil; at the foot the five columns of the table.

**Cell groupings**: one column per group, layer and statistic, with the controls for the next above them.
```

3. Open **Advanced search** and **Add condition**: `kompot_de_Young_to_Old_is_de` **Equals** **Yes**; `Monocyte: mean ·
   kompot_de_Young_to_Old_fold_change` **Not between** `-0.25` and `0.25` (9 genes); `Neutrophil: mean ·
   kompot_de_Young_to_Old_fold_change` **Between** `-0.1` and `0.1`. The table keeps 6 genes.

```{figure} ../_static/screens/tutorials/gstat-columns-table.png
:class: screenshot
:alt: A gene table with its three conditions stated in the line above the rows, and 6 rows: Apoe, AW112010, Chil3, Pbx1, Pim1 and Prtn3, each with its mean_lfc and the Monocyte, Mono P and Neutrophil means.

The 6 called genes that move by more than 0.25 in monocytes and stay within 0.1 of zero in neutrophils.
```

The six are AW112010, Prtn3, Pim1, Pbx1, Apoe and Chil3. The Mono P column tells them apart: AW112010 (+0.31) and
Chil3 (−0.19) already change in the progenitors, where Prtn3 (+0.06), Pbx1 (+0.09) and Apoe (−0.07) change only in the
monocyte. A change in one cell type is small over all cells, of which 388 of 8,090 are monocytes: the `mean_lfc` column
reads −0.061 for Chil3 and +0.054 for Prtn3. The cut-offs are yours to move; {doc}`signature-score` builds gene lists
from cut-offs the same way and scores them as signatures.

(tut-gstat-stages)=
## 4. The same statistic on a finer annotation

::::{dropdown} Start here: the stage before the monocyte against the monocyte
```{literalinclude} ../_static/panelsets/tutorials/tut-gstat-stages.url.txt
:language: text
```
Panel set file: {download}`tut-gstat-stages.json <../_static/panelsets/tutorials/tut-gstat-stages.json>`.
::::

`highres_celltype` divides the monocyte lineage into five stages. A second Cell Grouping can hold just those.

1. Add a **Cell Grouping** with one factor, `highres_celltype`, and rename it **Stage**. Press its **Edit ▾**, set **New levels** to
   **Start unticked**, press **Tick none**, then tick `LMPP`, `GMP`, `Mono P`, `cMoP` and `Monocyte`, in that order, and
   choose **Leave out of all groups** under **Unticked levels**. **Start unticked** makes a fixed list, which keeps the
   order of ticking as the order of the groups; in the default **Start ticked** they follow the column's own order.
   The panel says "5 groups · 1,792 of 8,090 cells in a group".
2. In the gene plot of section 1, set **X** to the group `cMoP` of **Stage** and **Y** to its `Monocyte`.
3. A grouping can change under a plot. Untick `cMoP` in **Edit ▾**: the plot says "'cMoP' is no longer a group of
   'Stage'." with **Choose another**. **Undo** in the grouping's toolbar brings the group and the axis back. The grouping
   remembers a level you untick (it is not lost: tick it again, or see **Not in this dataset** for levels the data lacks),
   and a Cell-Gene Plot has the same choice for its own groups, **Choose levels ▾** on its **Groups** row
   ({doc}`../user-guide/cell-grouping`).

```{figure} ../_static/screens/tutorials/gstat-group-changed.png
:class: screenshot
:alt: A gene plot whose X row lists "cMoP (no longer a group)"; over the plot a notice reads 'cMoP' is no longer a group of 'Stage'. with the link Choose another.

An axis on `cMoP` after the group was unticked in **Stage**.
```

```{figure} ../_static/screens/tutorials/gstat-stages-plot.png
:class: screenshot
:alt: Mean fold change in cMoP on x against monocytes on y. Most genes lie along a rising diagonal; Chil3 is circled, orange, at the lower left.

The stage before (x) against the monocyte (y). Chil3 is circled on the diagonal at the lower left.
```

Among the called genes the two stages agree (r = 0.81; 154 of the 190 change in the same direction). Chil3 (−0.39 in
cMoP, −0.31 in monocytes) and H2-Q7 (+0.31, +0.31) have changed one stage earlier. Apoe (−0.07, −0.31) and Prtn3
(+0.11, +0.33) sit off the diagonal: they change in the monocyte.

(tut-gstat-heatmap)=
## 5. A gene list across the stages

::::{dropdown} Start here: the nine genes by the five stages as a heatmap
```{literalinclude} ../_static/panelsets/tutorials/tut-gstat-stage-heatmap.url.txt
:language: text
```
Panel set file: {download}`tut-gstat-stage-heatmap.json <../_static/panelsets/tutorials/tut-gstat-stage-heatmap.json>`.
::::

A filtered gene table is a gene list that the other panels can use.

1. Add a **Cell-Gene Plot**. **Groups**: **Cell Grouping**, **Stage**. **Add genes ▾**: "Moves in monocytes".
2. Set **Mode** to **Heatmap** and the **Color** layer to `kompot_de_Young_to_Old_fold_change`; its button shows
   **x̄**. In **Values ▾**, choose the colour scale `RdBu` and set **Center** to 0.

```{figure} ../_static/screens/tutorials/gstat-stage-heatmap.png
:class: screenshot
:alt: A heatmap of 9 genes (columns) by 5 stages (rows: LMPP, GMP, Mono P, cMoP, Monocyte), coloured by mean fold change on a blue-white-red scale centred on 0. AW112010 and H2-Q7 are red in every row; Chil3 turns deep blue at cMoP; the Monocyte row is red for Fosb and Prtn3 and blue for Apoe, Chil3 and Fkbp5.

The nine genes by the five stages.
```

H2-Q7 and AW112010 are red at every stage. Fosb, Prtn3, Pim1 and Pbx1 redden towards the monocyte. Fkbp5 deepens stage
by stage, Chil3 turns blue at the cMoP, Apoe only in the monocyte. The heatmap's **Download CSV** (in **Plot
options**) gives the stage by gene table of mean fold changes, 45 rows, which the store does not hold.

(tut-gstat-tables)=
## 6. A cell table's cells as a group

::::{dropdown} Start here: young against old monocytes on logged counts
```{literalinclude} ../_static/panelsets/tutorials/tut-gstat-cell-tables.url.txt
:language: text
```
Panel set file: {download}`tut-gstat-cell-tables.json <../_static/panelsets/tutorials/tut-gstat-cell-tables.json>`.
::::

A cell table's filtered rows are a group as well. Here the two groups are the young and the old monocytes, on the
measured expression.

1. Add a **Cell Table** with the `obs` columns `midres_celltype` and `Age`. **Advanced search**: `midres_celltype`
   **Equals** `Monocyte`, `Age` **Equals** `Young`. It keeps 180 cells. Rename it "Young monocytes".
2. A second **Cell Table**, the same with `Age` **Equals** `Old`: 123 cells. Rename it "Old monocytes".
3. In a **Gene Plot**, set **X** to `layer`, `logged_counts`, and under **Cell tables** choose "Young monocytes". **Y**:
   the same with "Old monocytes". Set **Table** to "Moves in monocytes", so that the nine genes of section 1 keep their
   colour.

```{figure} ../_static/screens/tutorials/gstat-cell-tables.png
:class: screenshot
:alt: A gene plot of the mean of logged_counts in young monocytes on x against old monocytes on y, a narrow band along the diagonal from 0 to about 3.4, with nine orange genes among the grey ones; Chil3 is circled slightly below the diagonal near x = 2. Below it two cell tables, Young monocytes and Old monocytes, the gene table Moves in monocytes and the Cell types grouping.

Mean `logged_counts` in young (x) against old monocytes (y). Each axis follows its table: change a condition and the
axis is asked again.
```

Most genes lie on the diagonal. The nine genes of section 1 lie off it, each on the side its fold change says: Chil3
1.97 in young and 1.60 in old monocytes, Apoe 1.83 and 1.44, Prtn3 0.28 and 0.76, Fosb 0.77 and 1.25. These are raw
means of 180 and 123 cells, with no model of their noise; Kompot's fold change is the modelled version of the same
question.

Edit a condition, for example `Age` **Equals** `Mid`: the axis follows the table and asks again.

(tut-gstat-layout)=
## 7. Where the store's layout costs time

Open the statistic's button (**x̄**) on an axis that reads `logged_counts`:

```{figure} ../_static/screens/tutorials/gstat-agg-greyed.png
:class: screenshot
:alt: The open list of a gene plot axis's statistic button over logged_counts: Z-score mean, Mean (ticked), Mean difference vs. rest, Fraction of cells, Mean of expressing cells, Sum and SD.

The statistics of a group on `logged_counts`. All of them are offered.
```

**Z-score mean** scales each gene over all cells before averaging over the group, so it needs a read of the whole
layer. `logged_counts` is stored by cell (CSR) in the demonstration store, so the first such plot reads the whole layer
once, asks first when that takes long, and keeps each gene's mean and SD for later plots. On a layer stored by gene (CSC),
such as `X` in this store, they come with the read of the group. {doc}`../data/preparing-a-store` explains the two layouts.

## Check the numbers

| Statement | How to check it in AnnZarro | Result |
|---|---|---|
| H2-Q7 +0.30 in monocytes, +0.24 in neutrophils | hover H2-Q7 in the plot of section 1 | +0.30, +0.24 |
| 23 called genes beyond 0.1 in both cell types | a gene table with the two group columns, two **Not between** conditions | 23 entries |
| 9 called genes move by more than 0.25 in monocytes | the table "Moves in monocytes" of section 1 | 9 entries |
| one monocyte against all monocytes | section 2: the points lie along the diagonal; hover Chil3 | −0.37, −0.31 |
| 6 of the 9 stay within 0.1 of zero in neutrophils | the filtered table of section 3 | 6 entries |
| 5 groups and 1,792 cells in Stage | the grouping panel of section 4 | 5 groups, 1,792 cells |
| 180 young and 123 old monocytes | the two cell tables of section 6 | 180, 123 entries |
| the live mean equals the stored one | X `varm` `mean_by_celltype` `Monocyte`, Y the `Monocyte` group of **Stage**, mean of `logged_counts`; hover Chil3 | 1.85 on both axes |

The last row checks the computation itself: `varm/mean_by_celltype` was computed in Python when the store was built, per level of `highres_celltype`, which is
why the live mean is taken over the `Monocyte` group of **Stage**. The group mean AnnZarro computes lies on the
diagonal with it, for every gene.

::::{dropdown} Start here: the stored per-cell-type mean against the live one
```{literalinclude} ../_static/panelsets/tutorials/tut-gstat-stored-check.url.txt
:language: text
```
Panel set file: {download}`tut-gstat-stored-check.json <../_static/panelsets/tutorials/tut-gstat-stored-check.json>`.
::::

(tut-gstat-views)=
## Open the views

Each view is also in the **Start here** box of its section. They are ready for a local server with
`bm_aging_annzarro.zarr` in its data directory; {ref}`tut-start-links` says which part to change for another server or
store location. As panel set files: {download}`two-types <../_static/panelsets/tutorials/tut-gstat-two-types.json>`,
{download}`monocytes <../_static/panelsets/tutorials/tut-gstat-monocytes.json>`,
{download}`diagonal <../_static/panelsets/tutorials/tut-gstat-diagonal.json>`,
{download}`columns <../_static/panelsets/tutorials/tut-gstat-columns.json>`,
{download}`stages <../_static/panelsets/tutorials/tut-gstat-stages.json>`,
{download}`stage-heatmap <../_static/panelsets/tutorials/tut-gstat-stage-heatmap.json>`,
{download}`cell-tables <../_static/panelsets/tutorials/tut-gstat-cell-tables.json>`,
{download}`stored-check <../_static/panelsets/tutorials/tut-gstat-stored-check.json>`. **Load panel set** > **Upload file**
(**Open file…** in the desktop app), choose the file, then **Load** on its card opens one ({doc}`../user-guide/panel-sets`).

## What you learned

- Any group of cells gives a statistic for every gene on request: as a gene plot's axis or colour, or as a gene table's
  column, from any layer, including a stored model output such as Kompot's fold change.
- A comparison of two cells generalises to two cell types, and a finer annotation gives the same statistic for each stage
  of a lineage.
- A filtered gene table is a gene list: a Cell-Gene Plot draws it by stage.
- A cell table's filtered cells are a group too, and the axis follows the filter.
- The layer's storage layout decides whether Z-score mean of a group can be computed.

The statistics are defined in {doc}`../user-guide/cell-and-gene-plots` (a gene plot by a group of cells) and
{doc}`../user-guide/cell-gene-plot`. Previous: {doc}`cells-and-genes`.
