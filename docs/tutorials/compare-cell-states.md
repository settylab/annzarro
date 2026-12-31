(tut-compare-cell-states)=
# Lock a cell and compare it with another in a Gene Plot

*The question: how does the age response of one cell state compare with another's?*

Every cell has its own row of the stored fold-change layer: how each gene's expression changes from young to old mice
in that cell's state, from Kompot {cite:p}`otto2025kompot`. A Gene Plot can put one cell's row on x and another's on y.
Lock one, click the other, and colour the genes by how closely they follow the gene you click: the same plot becomes a
search for genes that respond to age together.

Nothing on this page is aggregated. Over whole cell types, the same questions are answered by
{doc}`group-statistics`.

## What you need

- AnnZarro 0.8.0 or later, running locally ({doc}`../getting-started/quickstart`), with `bm_aging_annzarro.zarr` in its
  data directory ({doc}`../data/demo-data`).
- About 15 minutes.
- These fields:

| Slot | Key | Used for |
|---|---|---|
| `layers` | `kompot_de_Young_to_Old_fold_change` | the two axes: one cell's row each |
| `varp` | `spearman_fold_change` | the colour: how closely two genes' fold changes follow each other across cells |
| `varp` | `spearman_smoothed` | the same for their expression, in section 6 |
| `obs` | `midres_celltype` | the UMAP you click cells in |
| `obs` | `kompot_da_Young_to_Old_lfc_direction` | the cells where both ages are sampled, section 4 |

::::{dropdown} Start here: the locked monocyte against an LMPP, coloured by H2-Q7's partners
```{literalinclude} ../_static/panelsets/tutorials/tut-compare-start.url.txt
:language: text
```
Panel set file: {download}`tut-compare-start.json <../_static/panelsets/tutorials/tut-compare-start.json>`.
The link is ready for a local server; {ref}`what to change for yours <tut-start-links>`.
::::

(tut-compare-lock)=
## 1. Lock one cell, follow the other

1. Add a **Cell Plot** on the UMAP (**X** `obsm` `X_umap` 0, **Y** `X_umap` 1), coloured by `obs` `midres_celltype`.
   This is where you click cells.
2. Set **Focused cell** to the monocyte `Mature_Young_2#TCAATTCAGTGAGGCT-1` (type it, or click it in the UMAP).
3. Add a **Gene Plot**. Set **X** to `layer`, `kompot_de_Young_to_Old_fold_change`, "Focused cell …", and press the
   lock to the right of the row (title "Lock (keep current selection)"). It turns blue: x stays on this monocyte.
4. Set **Y** the same way, and leave its lock open. With the same cell on both axes, every gene lies on the
   diagonal.
5. Click another monocyte in the UMAP, for example `Mature_Young_1#AGAGAATCACTTCATT-1`. **Y** reloads with that cell's row;
   **X** stays.

```{figure} ../_static/screens/tutorials/compare-diagonal.png
:class: screenshot
:alt: Four panels. Left top, a UMAP coloured by cell type with the focused cell circled; left bottom, a UMAP coloured by Chil3's fold change; right top, a Cell Table named Both ages sampled; right bottom, a Gene Plot whose genes lie on a thin diagonal from about -0.4 to 0.4.

A second monocyte (y) against the locked one (x): the points lie on the diagonal.
```

The two monocytes agree closely (over the 16,285 genes, r = 0.996; Chil3 is −0.37 in the locked cell and −0.39 in the other).
The fold change is smooth across similar cells, so a click on a neighbour gives nearly the same picture.

Once the focus has moved, the third box of **X** reads "Locked cell Mature_Young_2#…", and a crosshair button appears
beside the lock (its title is "Refocus to current selection"): it focuses the locked cell again.

(tut-compare-lineage)=
## 2. Step away from the monocyte

Click cells further back along the lineage: a monocyte progenitor (`HSPC_Old_2#ATTCATCGTCTTCATT-1`), a GMP
(`HSPC_Old_3#ATTTCACTCGTAGTGT-1`) and an LMPP (`HSPC_Old_2#ACTCTCGCAAACCGGA-1`).

```{figure} ../_static/screens/tutorials/compare-lineage.png
:class: screenshot
:alt: Four Gene Plots on equal axes, each with the locked monocyte on x: against a second monocyte a thin diagonal line; against a monocyte progenitor, a GMP and an LMPP a widening cloud, called genes in orange and the rest in blue.

The locked monocyte (x) against a second monocyte, a monocyte progenitor, a GMP and an LMPP (y), with **Equal aspect** on.
Colour: the 190 genes the store calls (orange) against the rest (blue).
```

The diagonal opens into a cloud. Over the 16,285 genes, r falls from 0.996 for the second monocyte to 0.56 for the progenitor
and 0.28 for the GMP and the LMPP. Of the 190 called genes, 187 change in the same direction as in the locked monocyte, then
153, 128 and 115. The sizes stay alike: the largest change is 0.39 in the monocyte, 0.34, 0.40 and 0.47 in the three others.

Click across lineages too. For a neutrophil (`Mature_Old_2#TGCTTCGTCGTTCTAT-1`), 129 of the 190 change in the same
direction, and its largest change is 0.33. To compare from another cell, open the lock of **X**, focus that cell and lock it
again.

(tut-compare-colour)=
## 3. Colour by the genes that follow the focused gene

Now each gene's colour says how closely its fold change follows that of the focused gene, across all cells.

1. Set **Color by** to `varp`, `spearman_fold_change`, "Focused gene …", and leave its lock open.
2. **Map**: `Blues (dark → light)`, then **Reverse**: pale for low, dark blue for high.
3. **Min** `0.5`, **Max** `1`, then **Lock range**. Every focused gene is now drawn on the same scale, and every gene
   at or below 0.5 is the palest colour.

**Strong on top** is on by default, so the few dark genes are drawn last and are never buried in the pale cloud.

```{figure} ../_static/screens/tutorials/compare-controls.png
:class: screenshot
:alt: The Gene Plot's controls. X reads layer, kompot..., Locked cell Mature_Young_2#TCAATTCAGTGA... with a crosshair and a blue lock; Y reads Focused cell HSPC_Old_2#ACTCTCGCAAACCGGA-1 with an open lock; Color reads varp, spearman_fold_change, Focused gene H2-Q7 with an open lock. Map Blues (dark → light); Min 0.5; Max 1; Reverse, Lock range and Strong on top are on.

The controls: x locked to the monocyte, y following the focused cell, the colour following the focused gene on a fixed
range from 0.5 to 1.
```

4. Focus the LMPP again and set **Focused gene** to `H2-Q7` (or click its point, at the upper right).

```{figure} ../_static/screens/tutorials/compare-h2q7.png
:class: screenshot
:alt: The Gene Plot of the locked monocyte (x) against the LMPP (y), almost all genes pale grey; H2-Q7 is circled at the upper right, at x 0.30 and y 0.39, with a few blue genes lower down toward the centre; the colour bar runs from 0.5 to 1.

H2-Q7 focused: the genes whose fold change follows H2-Q7's turn blue.
```

H2-Q7 sits at +0.30 in the monocyte and +0.39 in the LMPP. Its darkest partner is H2-Q6 at 0.82 (+0.17, +0.23); then Tapbpl
(0.73), H2-D1 (0.66), Fxyd5 (0.65) and Sec62 (0.63). Five genes are above 0.6. They sit toward the upper right with H2-Q7:
MHC class I genes that rise in both cells.

(tut-compare-click)=
## 4. Click around

::::{dropdown} Start here: the same plot with Cd74 focused
```{literalinclude} ../_static/panelsets/tutorials/tut-compare-partners.url.txt
:language: text
```
Panel set file: {download}`tut-compare-partners.json <../_static/panelsets/tutorials/tut-compare-partners.json>`.
::::

Each click on a gene recolours the plot with that gene's partners. The axes do not move.

- **Cd74.** H2-Aa (0.81), H2-Eb1 (0.81), H2-Ab1 (0.78), Ly6e (0.70) and Ciita (0.69) turn dark; 16 genes are above 0.6. The
  MHC class II genes find each other without a list. Cd74 sits at (+0.12, +0.36).
- **Fkbp5.** Nothing turns dark: no gene is above 0.6. Fkbp5 falls in the monocyte (−0.34) on its own. An empty result is
  a result.

```{figure} ../_static/screens/tutorials/compare-cd74.png
:class: screenshot
:alt: The panels with Cd74 focused. Right bottom, the Gene Plot with Cd74 circled at x 0.12, y 0.36 and a few blue genes around it on a grey cloud. Left bottom, the UMAP coloured by Cd74's fold change: orange over the progenitor body, grey over the neutrophils.

Cd74 focused. Right: its partners turn blue. Lower left: where Cd74 itself changes.
```

```{figure} ../_static/screens/tutorials/compare-fkbp5.png
:class: screenshot
:alt: The panels with Fkbp5 focused: in the Gene Plot Fkbp5 is circled at x -0.34, y -0.09 and every other gene is pale.

Fkbp5 focused: no gene follows it closely.
```

The lower UMAP is a **Cell Plot** coloured by `layer` `kompot_de_Young_to_Old_fold_change`, "Focused gene …", on `RdBu` with
**Center at 0**. Its **Table** is a cell table, `Both ages sampled`: the direction column `kompot_da_Young_to_Old_lfc_direction`
**Equals** `neutral`, 7,018 of 8,090 cells, which are the cells where both ages are sampled ({ref}`tut-cg-column` builds it).
Each gene you click also recolours the plot, so you see where that gene changes. With Cd74 the lymphoid progenitors are the
reddest: its mean fold change is +0.40 in CLP, +0.28 in immature B cells and +0.25 in LMPP, against +0.09 in monocytes and +0.01
in neutrophils.

(tut-compare-list)=
## 5. Keep the partners as a list

::::{dropdown} Start here: Cd74's partners as a filtered Gene Table
```{literalinclude} ../_static/panelsets/tutorials/tut-compare-table.url.txt
:language: text
```
Panel set file: {download}`tut-compare-table.json <../_static/panelsets/tutorials/tut-compare-table.json>`.
::::

The dark genes are the ones above a cut-off on the colour. A Gene Table makes that cut-off a list.

1. Add a **Gene Table**. In its **Columns**, choose **varp**, the matrix
   `spearman_fold_change`, and tick `Cd74`.
2. **Advanced search** (in the table's **Filter**), **Add condition**: `spearman_fold_change: Cd74` **Greater than** `0.6`.

```{figure} ../_static/screens/tutorials/compare-table.png
:class: screenshot
:alt: A Gene Table with the columns kompot_de_Young_to_Old_is_de and spearman_fold_change: Cd74, the line above the rows reading spearman_fold_change · Cd74 > 0.6, and 17 of 16,285 genes.

Cd74's partners above 0.6: 17 rows, Cd74 itself (1) and 16 others.
```

The table keeps 17 genes: Cd74 itself and its 16 partners. The column belongs to Cd74 and stays when the focus moves;
the cut-off is yours to move. To use the list elsewhere, **Add from** in a Gene Signature takes it
({doc}`signature-score`), and the plot's **Table** setting highlights it.

(tut-compare-smoothed)=
## 6. Respond together, or expressed together?

Set the **Color by** key to `spearman_smoothed`. With Cd74 focused the dark set changes: H2-Aa (0.82) and H2-Eb1 (0.81)
stay, Ciita rises to 0.76, and Lgmn, Gbp9 and Gbp4 join (0.70 to 0.71); 37 genes are above 0.6. This matrix compares
the genes' expression across cells, not their change with age: it finds genes expressed in the same cell states,
whether or not they respond to age. {doc}`gene-similarity` section 4 sets the two side by side.

## A limit

This needs a click on a cell. In large-plot mode a Gene Plot is unaffected (it draws genes), but the cell must be drawn
in a Cell Plot to be clicked; {doc}`../user-guide/subsets` explains which cells a large plot draws. **Focused cell**
takes a typed name in either mode.

## Check the numbers

| Statement | How to check it in AnnZarro | Result |
|---|---|---|
| H2-Q7 in the monocyte and the LMPP | hover H2-Q7 in the plot of section 3 | +0.30, +0.39 |
| Chil3 in the monocyte and the LMPP | hover Chil3 | −0.37, +0.01 |
| H2-Q6 follows H2-Q7 | H2-Q7 focused, hover H2-Q6 | 0.82 |
| H2-Aa follows Cd74 | Cd74 focused, hover H2-Aa | 0.81 |
| Cd74's partners above 0.6 | the table of section 5 | 17 entries, Cd74 included |

## What you learned

- One axis locked and one following the focus compares any two cells; a click moves the second.
- A colour that follows the focused gene, on a fixed narrow range, turns the same plot into a search for genes that
  respond together.
- A cut-off on that colour is a gene list.

Previous: {doc}`cells-and-genes`, which locks the same monocyte against the LMPP and counts the directions.
