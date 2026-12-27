(tut-signature)=
# Gene signatures from cut-offs, scored on every cell

*The question: which genes change with age in monocytes, and is the change already there in their progenitors?*

The store holds a fold change for every cell and gene, from Kompot {cite:p}`otto2025kompot`. This page turns cut-offs on
that result into two gene lists for monocytes, scores each list on every cell as a **Gene Signature**, and then asks three
things in turn: where the genes are expressed, whether the measured expression changes with age, and where along the lineage
the change begins. The cut-offs are yours to move; every count below is what the app shows for the cut-off written next to it.

## What you need

- AnnZarro 0.8.0 or later running locally ({doc}`../getting-started/quickstart`) with `bm_aging_annzarro.zarr` in its
  data directory.
- These fields:

| Slot | Key | Used for |
|---|---|---|
| `obs` | `midres_celltype`, `highres_celltype`, `Age` | the groups: 19 and 31 cell types, and Young, Mid and Old |
| `layers` | `logged_counts` | the scores of a signature on every cell, and the fraction of cells that express a gene |
| `layers` | `kompot_de_Young_to_Old_fold_change` | the fold change (Old minus Young) per cell and gene |
| `var` | `kompot_de_Young_to_Old_is_de`, `kompot_de_Young_to_Old_mean_lfc`, `kompot_de_Young_to_Old_mahalanobis` | the 190 genes the store marks as called, and the volcano |

Every number below was read from the application on the store as deposited, by `docs/_tools/shoot_tut_signature.py`, which
performs the steps in a headless browser.

::::{dropdown} Start here: the fold change along the monocyte lineage (step 4), with the signatures closed
```{literalinclude} ../_static/panelsets/tutorials/tut-signature-lineage.url.txt
:language: text
```
Panel set file: {download}`tut-signature-lineage.json <../_static/panelsets/tutorials/tut-signature-lineage.json>`.
The link is ready for a local server; {ref}`what to change for yours <tut-start-links>`.
::::

(tut-sig-list)=
## 1. A gene list from a cut-off

A gene table can show a statistic of a layer over one group of cells as a column, computed live. Two such columns make the
cut-off: how much the gene changes in monocytes, and how many monocytes express it.

1. Add a **Cell Grouping** with one factor, `midres_celltype` (**Add factor ▾** ▸ **Column…**), and rename it **Cell type**.
2. Add a **Gene Table**. In its **Columns**, choose **var** and tick `kompot_de_Young_to_Old_is_de`.
3. Choose **Cell groupings**. For the grouping **Cell type** choose the group `Monocyte` and the layer
   `kompot_de_Young_to_Old_fold_change`; the button holds `x̄`. Press **Add**. Then choose the group `Monocyte` and the
   layer `logged_counts`, open the button and choose **Fraction of cells**, and press **Add** again. The columns are named "Monocyte: mean · kompot_de_Young_to_Old_fold_change" and "Monocyte: fraction of cells ·
   logged_counts".
4. In **Advanced search** (in the table's **Filter**) add three conditions: `kompot_de_Young_to_Old_is_de` **Equals** `Yes`; the mean fold change column
   **Greater than** `0.15`; the fraction column **Greater than** `0.1`. The first leaves the 190 called genes, the second 18
   of them, the third 17. The strip reads "Showing 1 to 17 of 17 entries (filtered from 16,285 total entries)". A fold change in a gene that few cells
   of the group express rests on few counts; the third condition keeps the list to genes the monocytes express (it drops
   Ifitm1, which 9.5% of monocytes express). Rename the table **Up in monocytes table**.
5. Make a second table, **Down in monocytes table**, with the same columns and conditions, the mean fold change column **Less
   than** `-0.15`: 9 genes, with or without the third condition.

```{figure} ../_static/screens/tutorials/sig-table-lo.png
:class: screenshot
:alt: A gene table with the called flag, the mean fold change in monocytes and the fraction of monocytes with a count as columns, the three conditions stated in the line above the rows, and 9 genes.

The 9 called genes whose mean fold change in monocytes is below -0.15 and that more than a tenth of monocytes express. Both
columns are computed from the layers, live.
```

6. Add a **Gene Signature**, rename it **Up with age in monocytes**, and choose **Add from ▾** ▸ **Up in monocytes table · 17
   genes**. The panel says "Added 17 genes from Up in monocytes table." The genes are copied: later changes to the table do not
   change the signature, and **Add from** always says how many of the genes were new. Make **Down with age in monocytes** from
   the second table in the same way (9 genes).

```{figure} ../_static/screens/tutorials/sig-add-from.png
:class: screenshot
:alt: The Up with age in monocytes signature panel after Add from, with 17 genes selected and the message that 17 genes were added.

Add from copies the table's genes into the signature.
```

The Up list holds 17 genes: Fosb, AW112010, Prtn3, H2-Q7, Pim1, Pbx1, Jund, Dusp1, Ifi27, Txn1, Tap1, Psmb9, H2-Ab1,
Gm47283, C130026I21Rik, Cd24a and Cirbp, with a mean fold change in monocytes of +0.156 to +0.365; the fraction of monocytes
that express them runs from 12% (C130026I21Rik) to 95% (Txn1). The Down list holds Fkbp5, Apoe, Chil3, Fam111a, Lyz2,
F630028O10Rik, 9930111J21Rik2, Macf1 and Ms4a6b, from -0.151 to -0.334, expressed by 34% (Fkbp5) to 100% (Lyz2) of monocytes.
Move the cut-off and the lists move: the Gene Table and **Add from** are all it takes.

In the signature's gene list each gene's name is a button: click one (or press Enter or Space on it) to make it the
focused gene, and every plot and table that follows the focused gene follows it, as when you click a gene in the Gene
Table. The focused gene is in bold. A gene the dataset does not have cannot be focused.

(tut-sig-where)=
## 2. Where the genes are expressed

A score on `logged_counts` says where a list is expressed. It does not say how the list changes with age; that is sections 3
and 4.

7. Add a **Cell Plot**. In its **Color by** row choose **layer**, then the layer `logged_counts`, then **Down with age in
   monocytes** in the item list (under **Gene signatures**). The button after the list shows `z̄`: the score is the z-score
   mean, the default.
8. Press that button. It lists the six ways to score a signature, each with its symbol: **Z-score mean** (`z̄`), **Mean**
   (`x̄`), **Sum** (`Σ`), **Control-adjusted** (`Δ`), **Fraction of genes** (`g⁺`) and **% of total** (`%`). Two carry a
   note: Control-adjusted "Reads the whole matrix once.", and % of total on `logged_counts` is "compressed by the log: it
   is usually read from counts."

```{figure} ../_static/screens/tutorials/sig-agg-button.png
:class: screenshot
:alt: A Cell Plot coloured by the Down with age in monocytes score with the aggregation list open over it, showing six methods and their symbols.

The aggregation button lists every way to score a signature.
```

Choose **Up with age in monocytes** as the item and compare the two plots:

```{figure} ../_static/screens/tutorials/sig-umap.png
:class: screenshot
:alt: Two UMAPs side by side coloured by the Down with age in monocytes score (left) and the Up with age in monocytes score (right).

Down with age in monocytes (left, -0.94 to 1.66) and Up with age in monocytes (right, -0.98 to 1.09) on every cell.
```

9. Add a **Cell-Gene Plot** with **Groups** **Cell Grouping** ▸ **Cell type**. Add both signatures with **Add genes ▾**, set
   both sections to **One row**, and the **Color** button to **Z-score mean**. One row stands for the whole list.

```{figure} ../_static/screens/tutorials/sig-three-rows.png
:class: screenshot
:alt: A Cell-Gene Plot with one row for each of the Down with age in monocytes and Up with age in monocytes signatures over 19 cell types.

One dot per cell type for each signature.
```

The two sections sit side by side; to leave empty space between sections, set **Gap between sections (cells)** in **Plot
options** ▸ **Sections**.

The score per cell type:

| Cell type | Down with age in monocytes | Up with age in monocytes |
|---|---|---|
| Monocyte | 0.95 | -0.25 |
| Mono P | 0.24 | 0.07 |
| Neutrophil | 0.20 | -0.29 |
| LMPP | -0.08 | 0.42 |
| HSC | -0.23 | 0.54 |
| Pre-B cell | -0.56 | -0.11 |

**Down with age in monocytes** is highest in Monocyte (0.95), then cDC (0.38) and Mono P (0.24): these are genes of the
monocyte itself (Lyz2, Chil3, Apoe, Ms4a6b). **Up with age in monocytes** is highest in HSC (0.54), LMPP (0.42) and CLP
(0.38) and lowest in neutrophils (-0.29) and monocytes (-0.25): the genes that rise in ageing monocytes are expressed more in
progenitors than in monocytes at any age. Neither row says anything about age yet.

(tut-sig-signed)=
## 3. A signature with two sides, read across ages

To see a change with age in the measured data, score the same lists in groups split by age.

1. Add a **Gene Signature**, rename it **Monocyte aging response**, and press **Up/Down**. With **Add as** **Up**, choose
   **Add from ▾** ▸ **Up in monocytes table**. With **Add as** **Down**, choose **Down in monocytes table**. The panel reads
   "Selected 26: 17 up, 9 down".

```{figure} ../_static/screens/tutorials/sig-panel.png
:class: screenshot
:alt: The Monocyte aging response signature panel with the Up and Down choice and the count of 17 up and 9 down genes.

A signature with two sides: its score is the up genes minus the down genes.
```

2. With down genes three of the six scores are greyed in the aggregation button, each with its reason: **Sum** ("Sum cannot
   be computed with down genes: a signed sum depends on how many genes each side has."), **Fraction of genes** and **% of
   total** (the difference of two fractions, or of two shares, is not a fraction or a share of anything). **Methods ▾** shows
   each method's settings, among them **Down genes**: each gene weighs equally, or each side does.

```{figure} ../_static/screens/tutorials/sig-methods.png
:class: screenshot
:alt: The Methods pop-over of the signature with two sides, listing the settings of each scoring method.

The settings of each method, for every layer.
```

3. Add a **Cell Grouping** with two factors, `midres_celltype` and `Age`, and rename it **Cell type by age**. It has 57
   groups. The panel lists each group with its number of cells: "Monocyte | Young" 180, "Monocyte | Mid" 85, "Monocyte | Old"
   123. A comparison between ages needs cells on both sides, and a group under 10 cells carries the **small** mark.

```{figure} ../_static/screens/tutorials/sig-grouping.png
:class: screenshot
:alt: A Cell Grouping with the factors cell type and age, 57 groups, and the group list with cells per group.

Two factors make 57 groups, listed with their cells. The Monocyte groups have 85, 123 and 180 cells (Mid, Old, Young).
```

4. In a **Cell-Gene Plot** grouped by **Cell type by age** add **Down with age in monocytes**, **Up with age in monocytes**
   and **Monocyte aging response**, set each section to **One row**, **Color** to **Z-score mean**, **Mode** to **Heatmap**,
   and press **Swap axes** so that the 57 groups run along the x axis. (**Add genes ▾** also starts with the focused gene
   as a single gene, and **Split** next to **Genes / One row** shows a section as its genes and as one row at once;
   {doc}`../user-guide/cell-gene-plot`.)

```{figure} ../_static/screens/tutorials/sig-age-rows.png
:class: screenshot
:alt: A Cell-Gene Plot with one row for each of the Down with age in monocytes, Up with age in monocytes and Monocyte aging response signatures over cell type by age groups.

One row per signature over the 57 groups.
```

| Group | Up | Down | Monocyte aging response |
|---|---|---|---|
| Monocyte, Young / Mid / Old | -0.42 / -0.19 / -0.05 | 1.11 / 0.83 / 0.80 | -0.66 / -0.41 / -0.31 |
| Mono P, Young / Mid / Old | -0.02 / 0.11 / 0.17 | 0.32 / 0.19 / 0.17 | -0.13 / 0.00 / 0.05 |
| LMPP, Young / Mid / Old | 0.31 / 0.42 / 0.52 | -0.07 / -0.06 / -0.09 | 0.22 / 0.29 / 0.37 |
| Neutrophil, Young / Mid / Old | -0.35 / -0.33 / -0.22 | 0.26 / 0.18 / 0.17 | -0.32 / -0.28 / -0.20 |
| T cell, Young / Mid / Old | -0.28 / -0.07 / 0.01 | 0.02 / 0.05 / -0.04 | -0.19 / -0.06 / 0.02 |

In monocytes the measured scores move as the lists were cut: Up rises from -0.42 to -0.05, Down falls from 1.11 to 0.80, and
the response rises from Young to Mid to Old. The response is still negative in old monocytes, because its level is set by
where the genes are expressed (section 2); the change with age is the difference between the columns of one cell type, not
the level. The response rises from Young to Old in all 19 cell types, in monocytes by 0.35, in Mono P by 0.18 and in
neutrophils by 0.11. The Up row rises in monocytes by 0.37, in Mono P by 0.20 and in neutrophils by 0.13, and the Down row
falls by 0.31, 0.15 and 0.08.

(tut-sig-lineage)=
## 4. Along the lineage

The monocyte lineage runs LMPP, GMP, Mono P, cMoP and Monocyte. A Cell Grouping can hold just those.

1. Add a **Cell Grouping** with one factor, `highres_celltype`, and rename it **Stage**. Press its **Edit ▾**, set **New levels** to
   **Start unticked**, press **Tick none**, and tick `LMPP`, `GMP`, `Mono P`, `cMoP` and `Monocyte` in that order. A fixed
   list (the card says "fixed list") keeps the order of ticking as the order of the groups; in the default **Start ticked**
   the groups would follow the column's own order and the rows below would come out in another order. For the unticked
   levels choose **Leave out of all groups** under **Unticked levels**. The panel reads "5 groups · 1,792 of 8,090 cells in a group"
   and "6,298 in no group".
2. Add a **Cell-Gene Plot**: **Groups** **Cell Grouping**, **Stage**; **Color** the layer
   `kompot_de_Young_to_Old_fold_change`, **Mean**. **Add genes ▾**: **Up with age in monocytes** and **Down with age in
   monocytes**. In **Values ▾** choose **RdBu** and type `0` into **Center**.

```{figure} ../_static/screens/tutorials/sig-lineage-dots.png
:class: screenshot
:alt: A dot plot of the Up with age in monocytes and Down with age in monocytes genes over LMPP, GMP, Mono P, cMoP and Monocyte, coloured by the mean fold change on a diverging scale. The Up genes are red at every stage; the Down genes are pale until cMoP and blue in monocytes.

The mean fold change of each gene at each stage. Dot size is the fraction of cells with a count above zero.
```

The mean fold change over the genes of each list, read from the plot's **Download CSV**:

| List | LMPP | GMP | Mono P | cMoP | Monocyte |
|---|---|---|---|---|---|
| Up with age in monocytes | +0.169 | +0.130 | +0.145 | +0.168 | +0.234 |
| Down with age in monocytes | -0.037 | -0.050 | -0.092 | -0.161 | -0.223 |

The Up genes are red at every stage: their rise with age is there from the LMPP on and grows only a little in monocytes. The
Down genes are pale until the cells commit to the monocyte fate and reach -0.22 in monocytes. Read the dot size with the
colour: averaged over the Down genes, 0.53 of LMPP and 0.64 of GMP have a count above zero, against 0.81 of monocytes, so a
fold change near zero in the progenitors partly means there is less expression to lose. The Up genes run the other way: 0.82
of LMPP and 0.47 of monocytes.

The rise is shared with the progenitors; the fall appears with the monocyte programme.

(tut-sig-volcano)=
## 5. The lists on the volcano

Add a **Gene Plot** (it opens in 2D; set **Color by** to **None (constant)**). **X** `var` `kompot_de_Young_to_Old_mean_lfc`,
**Y** `var` `kompot_de_Young_to_Old_mahalanobis`, and in **Table** choose **Down with age in monocytes**: its genes are drawn
in colour. Choose **Up with age in monocytes** to see the other list.

```{figure} ../_static/screens/tutorials/sig-volcano.png
:class: screenshot
:alt: The Young-to-Old volcano with the Down with age in monocytes genes in colour, close to a fold change of zero.

The Down with age in monocytes genes on the volcano of the stored call.
```

The Up genes lie to the right over all cells as well (mean fold change +0.045 to +0.372): what rises in monocytes rises in
most cell types. The Down genes sit near zero (-0.127 to -0.003): `Chil3` is -0.061 over all cells and -0.314 in monocytes.

## Check the numbers

- The tables hold 17 (Up in monocytes) and 9 (Down in monocytes) genes; without the fraction condition 18 and 9; "Added 17
  genes from Up in monocytes table."; **Monocyte aging response** reads "Selected 26: 17 up, 9 down".
- **Cell type by age** has 57 groups; "Monocyte | Young" has 180 cells. **Stage** has 5 groups and 1,792 cells.
- The mean fold change of Up with age in monocytes: +0.169 in LMPP and +0.234 in Monocyte; of Down with age in monocytes:
  -0.037 and -0.223.

## What you learned

- A gene list can come from a cut-off: a table filter, then **Add from**, with a count of what was new.
- A gene table can compute columns from a group of cells and a layer, a mean and a fraction of cells among them, and both
  can be conditions of the same cut-off.
- The six scores, which of them a signature with two sides allows, and the symbols that name them.
- A score on `logged_counts` shows where a list is expressed; the same score split by age shows whether it changes; the
  fold-change layer shows Kompot's estimate. They are three different readings.
- A comparison between ages is only as good as the cells on both sides: the group list shows the counts.
- A statistic over all cells (the volcano) and a statistic by cell type can tell different stories about the same gene.

Next: {doc}`group-statistics` takes the per-group statistics further, as plot axes and table columns.
