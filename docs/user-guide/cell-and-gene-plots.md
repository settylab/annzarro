# Cell plots and gene plots

A **cell plot** draws one point per cell; a **gene plot** draws one point per gene. Each has an
x axis, a y axis, an optional z axis and a colour, and each of them can come from any slot of the
AnnData store that holds one number (or one category) per point. This page lists every source,
shows how to set it, and covers the display controls. The slot map in
{doc}`../data/slot-map` shows the same sources as a diagram.

## The controls

Open a panel's controls with the chevron in its tile header.

```{figure} ../_static/screens/user-guide/plots-cell-controls.png
:class: screenshot
:alt: Cell plot controls with numbered parts: the X, Y and Color rows with their type, key and column drop-downs; Palette; Hide NaN; Opacity; Table; Hover; and, in the toolbar row under them, 3D, Equal aspect, Highlight focused cell, Undo and Plot options.

Cell plot controls, coloured by a categorical obs column.
```

1. **Type**: the AnnData slot the axis reads from.
2. **Key**: the column or matrix in that slot.
3. **Column**: which column of the matrix, or which focused row or column (see the tables below).
   obs and var columns have none, and the drop-down is not shown.
4. **Color**: the same three drop-downs for the colour, plus **None (constant)**.
5. **Palette** (categorical colour) or **Map** and range controls (numerical colour, {doc}`colour-scales`).
6. **Hide NaN** removes the points whose colour value is missing (for a categorical colour, the
   points of the **NA** legend entry). Numerical colours have more buttons next to it
   ({doc}`colour-scales`).
7. **Opacity** (0 to 1) of the points: a slider, a number box and an **auto** button.
8. **Table** links the plot to a table ({doc}`tables-and-filters`); the button beside it removes the points that are not in
   the table (**Remove non-table entries**).
9. **Hover** chooses the columns the tooltip shows, in a list: **No hover**, or any number of obs columns (var columns in a gene plot) and groupings. A gene score is not a hover column.

A drop-down with more than 10 entries, such as the Key of a dataset with 90 columns, opens with a **Filter** field. Type part of a
name (`landmark` finds `is_landmarks_v2`); **Enter** chooses the first match, **Up** and **Down** move over the others, and the
current entry is checked. Short drop-downs stay as they are.

The **toolbar row** under the controls holds the plot's actions at the left, and **Undo** and **Plot options** at the right
({ref}`interface-toolbar`):

10. **3D** adds a **Z** row and draws the plot in 3D. Click it again for 2D.
11. **Equal aspect** draws one unit on x as long as one unit on y, for spatial coordinates
   ({doc}`spatial-coordinates`). A new Cell Plot starts with it on when both axes are the
   default, taken from one embedding (UMAP, PCA, spatial); it stays as you set it, and changing
   the axes does not switch it.
12. **Highlight focused cell** (in gene plots, **Highlight focused gene**) draws an open
   circle around the focused point, black (white in the dark theme). On by default.
13. **Undo** takes back the last change to the plot's settings (colour, axes, options), one step at a time. Its title says
   what it undoes ("Undo: change the colour"), and it is disabled when there is nothing to undo.
14. **Plot options** opens appearance and export settings ({doc}`plot-options`, {doc}`export`). A plot has no
   Refresh of its own: whatever you change, it draws what a plot opened with the same settings
   draws. To read values written to the store since, use **Refresh dataset** ({doc}`interface`),
   which keeps each plot's zoom and 3D camera. On a server the administrator may have limited the button to
   admins or turned it off (`dataset.refresh`, {ref}`admin-dataset-refresh`).

A toggle that is on is filled blue and starts with a check mark. The controls rearrange with the
panel's width: side by side in a wide panel, stacked in a narrow one.

Every change redraws the panel straight away.

(point-size-opacity)=

### Point size and opacity

**The controls.** The point size (in px) is **Size** in the controls, next to **Opacity**. Each has a slider, a number box and **auto**.
Moving a slider or typing a value sets it; it then stays as set, in saved panel sets and links too. The **auto** button beside each box
is highlighted while its value is automatic; click it to make that value automatic again. The boxes take any value, also outside
the sliders' range. The sliders move on a log scale, so their left half is the small sizes and faint opacities a
plot of millions of cells needs: size 0.39 to 2.8 and opacity 0.002 to 0.045. WebGL draws 2D
markers in steps of 100/255 = 0.39 px, so sizes snap to those steps (5 is shown as 5.1, the
size it is drawn at); the size slider starts at one step and opacity at 0.002, below which a
point is not drawn at all (8-bit alpha).

**What auto does.** Until you set them, both are **automatic**: they follow how densely the points fill the
plot, the number of points drawn per plot area (the area inside the axes). The number is
the cells of the subset less the points the plot hides itself:
those a table link removes (**Remove non-table entries**), **Hide NaN** and **Hide outliers**,
and less the points a table link greys out: only the points shown in full count, so a table
search that picks a few rows gives them the larger size of a small plot. The grey points,
drawn behind, keep the automatic style of all the points drawn (or the size and opacity you
set), so they stay a quiet backdrop. An automatic value is shown in grey italics. It changes when the number of
points does, for example when you turn the subset off, and when the plot area does: resizing the window,
dragging a split, showing or hiding the controls, maximising the panel. An image export at
its own **Width** and **Height** ({doc}`export`) gets the automatic values for its own plot
area, so it looks as dense as the screen. In a 2D plot it also follows the zoom: once a zoom or
pan has settled, the count is the points inside the view, so a close view of a dense
region gets larger, more opaque points; Reset axes (or a double click) goes back to the
value for every point drawn.

The automatic **size** shrinks as the points get more
crowded: in a plot area of 660 × 332 px (one panel in a 900 × 700 browser window, with a
legend), from the default 5.1 px at a few thousand points it falls by about half with every
tenfold in points, to 3.5 px at 10,000, 1.96 px at 100,000, 1.18 px at a million, and 0.39 px
(one step, the smallest WebGL draws) from about 10 million. A larger plot draws what fewer
points would get in that area, a smaller one what more points would: twice the area draws as
half the points do, up to 8 times larger and 8 times smaller. The size never exceeds the
default.

The automatic **opacity** follows the overdraw: how many points land on the same pixel. It is
chosen so that where about ten times the average number of points overlap, the plot shows
about 86% of full colour: the dense parts of a cloud read as dense, and the sparse parts stay
visible as faint points. So it depends on the size the points are drawn at (the automatic one,
or one you set: set a larger size and the opacity falls with it, live, while you drag the size
slider), on the number of points in view and on the area they cover, and it never exceeds the
default (1). A plot of 100,000 cells in a panel of 800 × 700 px draws at about 0.14, a million
at about 0.044, and the lowest automatic value is 0.02, which the biggest plots reach. Plots
of a few thousand points stay close to opaque. An administrator can make the automatic
opacity higher or lower for the whole site, and scale the automatic size
({ref}`admin-plot-display`).

The area is the part of the plot the points cover, not the whole rectangle. With **Equal
aspect** on, the plot keeps its shape and the cells fill only part of it (square data in a
panel twice as wide as high cover half of it), so the points are drawn smaller and fainter
than the whole rectangle would give, as the same points are denser there; a view panned
beyond the data's edge counts only the part that shows data. A plot fitted without Equal
aspect, and a zoom that stays inside the data, are not affected.

**In 3D.** The automatic size follows the area as in 2D, and the automatic opacity follows the overdraw as in 2D, with the smaller 3D size and the
part of the plot the data box covers. A value of 0.9 or more is drawn as 1, so a small 3D plot stays opaque, and it is not recomputed while you turn the plot.
Below 1, overlapping 3D points blend by depth: whichever point is nearer shows on top, however the points are ordered and from
whichever side you look. Only when the browser lacks float render targets (or the memory for them) does the plot fall
back to blending in drawing order, so that a far group can show over a near one after you rotate the plot; the status strip
under the plot then says "Transparency in draw order" and why; the automatic opacity is 1 there. An opacity you choose is kept in 3D as well; its tooltip says the same.

A 3D plot of more than 1 million cells is drawn in large-plot mode ({doc}`subsets`). While you turn or zoom it, a thinned preview keeps it
smooth (plots with translucent points do this from 1.5 million cells, opaque ones from 4 million; the plot says "Preview: every 4th cell"), and all cells
and hover return when you stop. Colours of groups, the colour scale and its direction, the categorical palette, hidden legend entries, point size and the flips
change such a plot without drawing it again; a new colour source, a colour range, Hide NaN or Hide outliers draws it again. Translucent points are drawn at every size.

**How far the numbers were checked.** The size curve was set on screenshots of Tahoe-100M UMAPs and checked on 1, 2 and 5 million cells
at cell-line colours; sizes above 5 million points were not looked at again, and the opacity was judged on
comparison sheets of 10,000 to 95.6 million cells.

## Sources for a cell plot

| Type | Key | Column | One value per cell is |
|---|---|---|---|
| `obs` | any obs column | — | that column |
| `obsm` | any obsm matrix (embedding, PCA, spatial positions, protein counts…) | a column name or index | that column |
| `obsp` | any obsp matrix | "Focused cell *name*" | the focused cell's row: its value to every cell |
| `layer` | `X` or any layer | "Focused gene *name*" | the focused gene's column of `X` or the layer |

Under **layer** the item list starts with **Genes**: the focused gene, the gene the axis keeps (**Locked gene**); then come the **Gene signatures** and **Gene tables**. The list has no name search of its own: pick the gene as the **focused gene** (from a table, a plot or the search in the header) and the axis follows it, or lock it with the padlock to keep it. A gene kept by name in an earlier version still opens and draws the same, and the list reads **Locked gene** for it; choose **Focused gene** to follow the focus again. In a Gene Plot the list holds the focused cell in the same way. A gene set is picked in the same list. A signature or a gene table is read on the layer and shows an aggregation button. A **Cell Grouping** is the group each
cell is in, so a Cell Plot picks it at the top level, as **grouping**, last in the first select after obs, obsm, obsp and layer, with
the groupings in the order they were made, each by its name, open or closed ("(closed)"); the row has no layer box and no button.
**New signature…** ends the signatures' section and **New grouping…** ends the groupings' list: each opens the panel beside the plot, and a new
grouping takes the focus on its **Add factor**. The plot says once that it made an empty Cell Grouping, with **Undo**; Undo, the strip's or the
plot's own, puts the row back and closes that grouping if nothing was changed in it (an edited grouping stays open, and the plot says so).
Above the large-plot threshold **grouping** is greyed on x, y and z ("A grouping can color a large plot, not be one of its axes."); the colour
works. An older link that stores a grouping under layer reads the same: the row shows **grouping** and the grouping.

## Sources for a gene plot

| Type | Key | Column | One value per gene is |
|---|---|---|---|
| `var` | any var column | — | that column |
| `varm` | any varm matrix (PC loadings, per-group means…) | a column name or index | that column |
| `varp` | any varp matrix | "Focused gene *name*" | the focused gene's row: its value to every gene |
| `layer` | `X` or any layer | "Focused cell *name*" | the focused cell's row of `X` or the layer |

All four types are available for x, y, z and colour alike. An axis that reads `obsp`, `varp` or a
`layer` follows the focus and gets the lock and refocus buttons ({doc}`focus-and-lock`); for
example, x = the focused cell's row of a UMAP distance matrix and y = its row of a diffusion
distance matrix plots every cell's distance to the focused cell in both spaces, as in
{ref}`tut-cell-distance-axes` of the tutorial {doc}`../tutorials/cell-similarity`.

`X` is listed first under the `layer` type. Columns of obsm and varm with more than ten entries are
listed alphabetically. A sparse obsm matrix (for example a copy-number matrix `X_cnv` stored as
CSR) can be an axis or a colour too; its columns are offered by position (0, 1, 2, …).

### Colour or place a gene plot by a group of cells

Choose **layer** as the type of the colour, x, y or z axis (each has its own), then the layer, and pick a grouping in the item
list that follows. The list has the focused cell first and then **Cell groupings**, one entry per grouping by its name, open or
closed, then **New grouping…**, which opens an empty Cell Grouping beside the plot. A select of that grouping's groups follows it, by their names (a label you gave a group shows), in the grouping's order, all
of them; the first group is chosen. Changing the grouping keeps the group if the new one has a group of the same name, else takes
its first. Each gene's value is then one statistic of that gene over the cells of that group of a Cell Grouping
({doc}`cell-grouping`). After the selects a button holds the **aggregation**: its symbol (z̄ Z-score mean, x̄ mean, c⁺ fraction of cells, x̄⁺ mean of
expressing cells, Σ sum, σ SD), opening the statistics, each as a symbol and a name, with one the layer cannot give disabled and
its reason as the hint ("Fraction of cells cannot be computed on 'X': it has negative values"). The symbols are explained under
{ref}`interface-symbols`. **Z-score mean** needs each gene's mean and SD over all cells: on a layer stored by gene (CSC) they come from the pass
that reads the group; on a CSR or dense layer the server sums the layer once and keeps them
({ref}`long-computations-reference`), so the first request on such a layer can be long and is asked first. For a Cell Table's cells it is the same: each gene's mean and SD are still taken over all cells of the dataset, also when a cell subset is shown, and the value is the mean of the clipped z-score over the cells the table passes. The row is one line: source, layer, grouping, group,
aggregation; the grouping and the group share the width the item has on every other row. Nothing is asked of the server until a
group is chosen; then one request returns the five moments of every gene over the group, and the plot is coloured from them.
Choosing another layer asks again. Switching   to another statistic of the same layer, or back, asks for nothing. Another group or layer asks once, and
so does an edit of the grouping's **Expressed above** in its **Methods ▾**, which fraction of cells and mean of expressing
cells read. The statistics have the Cell-Gene Plot's names and units (fraction of cells is 0 to 1). The colour bar is titled by the
grouping and the group, then the statistic and the layer ("Fraction of cells (> 0) · logged").

```{important}
A group's mean, fraction or difference is made over the **cells shown**, for a Cell Grouping's group and for a Cell Table's cells
({ref}`below <gene-plot-by-cell-table>`) alike. With a {doc}`cell subset <subsets>`, by its filter, its size or its part, it is the statistic of the
group's cells in that subset, and another subset or part changes it. Neither the plot nor its exported image says so.
Read **Cells** in the dataset bar first ("Cells: 3,000 of 8,090").
A difference ("vs. rest") is also taken against the cells shown: every other cell for a table; for a grouping only the
cells in its other groups that are on, so not those it leaves out of all groups.
```

(gene-plot-by-cell-table)=
### Colour or place a gene plot by a Cell Table's cells

The item list of a layer also has **Cell tables**: every Cell Table, open or closed, by its name; a line says so when there is none.
Pick one and each gene's value is one statistic of that gene over the cells that pass the table's filter, on the layer of the row,
with the table's own **Expressed above** (its **Methods ▾**) as the threshold of fraction of cells and mean of expressing cells.
No group select follows: the table is the group of cells. The aggregation button is the same as a grouping's.

The axis follows the table. A change of its filter, or a row added or removed, asks once for the new cells (cells that are the
same as before are asked for no more), and the plot keeps what it shows, marked as updating, until they come. A table with no rows says so over the plot, and a table that was deleted says so and the
plot keeps its setting, with **Choose another**.

The group is kept by its key, so renaming a level or changing the separator changes only what is displayed. When the
grouping's levels change what the group is made of, the plot keeps colouring by the same key and says "Group changed"
with **Keep** (follow the new labels) and **Choose another**; when the key is no longer a group the plot says "No longer
a group", asks for nothing, and offers **Choose another**. A group of a large dataset that is stored in scattered
places can cost a read of the whole matrix: the plot then asks first, or says it was refused with the reason (the server's
limits, {ref}`http-cell-groups-genes`). Two axes on the same group, layer and threshold share one request. A Cell Plot does not offer Cell groupings as a layer's items: it takes a grouping as a colour, axis or hover source, chosen as **grouping** at the top level of the source menu, last, beside obs ({doc}`cell-grouping`).

If a panel names a source the open dataset does not have (a view made for another dataset, or a
column that was removed), the drop-down keeps the name and marks it "(not in this dataset)", and
the plot's status line ({ref}`plot-status-line`) says which source is missing, for example
"obs.not_a_column: not in this dataset (8,090 cells)". A source that exists but cannot be read is
listed as "failed to read", with the reason.

(plot-status-line)=
## What a plot does not show: the status line

Under every plot is one line that says how many points it shows and why the others are missing,
for example

> **28 of 200 cells shown** · 150 not in part 2 of 4 · 21 table filter · 1 NaN hidden · details

Click it for every reason with its exact count and the action that undoes it:

| Reason | Undo |
|---|---|
| not in the cell subset, or not in its current part ({doc}`subsets`) | **Next part**, **Subset…** |
| no x, y or z value | (none; the point has no position) |
| a source that failed to read, is not in this dataset or needs a focused cell | (see the reason) |
| not in the linked table (the eye toggle, {doc}`tables-and-filters`) | **Stop filtering** |
| no colour value, with **Hide NaN** on | **Show NaN** |
| outside the colour range, with **Hide outliers** on | **Show outliers** |

Each cell is counted once, under the first reason in this order that applies, so the counts add up
to the number not shown. The total is the dataset's, as in the header's "Cells: 50 of 200". Counts
of a million or more are rounded on the line (95.6M) and exact in the list. **Next part** shows
other cells rather than giving these back, as stepping the part in the header does. A colour that
failed to read hides no points; it is listed without a count.

The line keeps its height whatever it says, so the plot does not move when it changes. In a
narrow panel it shortens to "28 of 200 shown · details". Tags at its right state a mode: in
large-plot mode, **Large plot** ({ref}`large-plot-mode`). An exported PNG or SVG
carries the same statement above the plot.

## Defaults of a new panel

- A new **cell plot** uses `obsm/X_umap` (else a key starting with `X_umap`, else `X_pca`, else the
  first obsm matrix) columns 0 and 1. If that matrix has a third column the cell plot opens in 3D. The
  colour is `obs/leiden`, `obs/louvain` or the first obs column with "cluster" in its name, if one
  exists. A plot you set to **None (constant)** stays without a colour when it is opened again.
- A new **gene plot** uses the first varm matrix in the same way, columns 0 and 1, and opens in 2D
  whatever the matrix holds: **3D** adds the third column (on `bm_aging_annzarro.zarr`, `varm/PCs` column 2). It
  colours by `var/highly_variable` if present.
- Without obsm or varm, both fall back to two numeric annotation columns (for example
  `total_counts` and `n_genes_by_counts`).

## Examples on `bm_aging_annzarro.zarr`

The four cell plots below come from the view
{download}`userguide-cell-sources.json <../_tools/views/userguide-cell-sources.json>`.

```{figure} ../_static/screens/user-guide/plots-cell-sources.png
:class: screenshot
:alt: Four cell plots. Top left, PCA 0 versus 1 coloured by total_counts. Top right, CD150 versus CD48 antibody counts coloured by MAGIC-imputed H2-Q7. Bottom left, n_genes_by_counts versus pct_counts_mt coloured by Age. Bottom right, a 3D PCA coloured by cell type.

Cell plots from four kinds of source.
```

- **Top left**: x and y = `obsm` → `X_pca` → `0` and `1`; colour = `obs` → `total_counts`
  (numerical, Viridis).
- **Top right**: x and y = `obsm` → `AbCapture` → `CD150_TotalSeqB` and `CD48_TotalSeqB` (the
  antibody counts stored as a named obsm data frame); colour = `layer` → `MAGIC_imputed_data` →
  focused gene (H2-Q7).
- **Bottom left**: both axes from `obs` (`n_genes_by_counts`, `pct_counts_mt`); colour = `obs` →
  `Age` (categorical, colours from `uns/Age_colors`).
- **Bottom right**: x, y and z = `obsm` → `X_pca` → `0`, `1`, `2`. Drag to rotate, scroll to zoom. A drag that starts in the scene carries on wherever the pointer goes, also outside the panel and the browser window, until you release the button.

Gene plots work the same way. The view
{download}`userguide-gene-sources.json <../_tools/views/userguide-gene-sources.json>` has two:

```{figure} ../_static/screens/user-guide/plots-gene-sources.png
:class: screenshot
:alt: Left, a volcano plot of Kompot mean log fold change versus Mahalanobis distance coloured by Spearman correlation with H2-Q7, H2-Q7 marked at the top right. Right, genes on varm PCs 0 versus 1 coloured by the HSC's row of the fold-change layer.

Left: var × var, colour = varp row of the focused gene. Right: varm × varm, colour = layer row of
the focused cell.
```

- **Left**: x = `var` → `kompot_de_Young_to_Old_mean_lfc`, y = `var` →
  `kompot_de_Young_to_Old_mahalanobis` (a volcano plot); colour = `varp` → `spearman_fold_change`
  → focused gene (H2-Q7, in the open circle at the top right).
- **Right**: x and y = `varm` → `PCs` → `0` and `1`; colour = `layer` →
  `kompot_de_Young_to_Old_fold_change` → focused cell (the HSC): each gene's fold change in that one
  cell.

## Categorical and numerical colour

AnnZarro decides per colour source whether it is categorical or numerical from up to 1,000 of its
values that are not missing, spread over the whole column: if at least 80 % of them are numbers it
is numerical, otherwise (strings, booleans) it is categorical. A numeric column that is mostly
missing is therefore still numerical.

- **Categorical**: one trace per category with a legend, and every point drawn. Points with a
  missing value are drawn in grey under an **NA** legend entry, and values that are not among the
  column's categories appear as categories of their own. **Palette** offers **Dataset
  colors** (uses `uns/<key>_colors`, as scanpy writes them, when the dataset stores enough of them), otherwise
  **Default colors** (the colour-blind-safe Okabe-Ito colours first, the same in every plot), a **Colorblind-safe**
  group (Tol bright, vibrant and muted), and under **More palettes** **Classic** (the default colours before
  0.8.3) and the discrete palettes (Accent, Dark2, Paired, Pastel1, Pastel2, Set1,
  Set2, Set3, tab10, tab20, tab20b, tab20c, RetroMetro, DutchField, RiverNights, SpringPastels,
  Tableau10, Plotly). The last group, **From a color map**, is closed until you open it (Enter, Space or a click on its
  heading, which shows how many there are): **Evenly spaced hues** and the continuous colour maps sampled into discrete colours (among them
  RdBu and viridis; the 72 Chroma.js copies of ColorBrewer's names are not listed a second time), each drawn as a gradient of the colours the plot would use; it opens by itself when your current palette is one of them,
  and a link that stores one still draws it. Every row is the same as in the colour map menu: a 12 pixel strip in a 100 pixel
  column, then the name, then one fact on the right (the number of colours of a palette, which is the strip's length at 5 pixels a colour, or
  `any` for one sampled from a map). The colour-blind-checked colours are underlined (every colour of the Colorblind-safe palettes,
  and the checked colours of **Default colors** among those the strip shows), and the menu says so at its foot only when a row has the underline. Dataset colors and Grouping colors show
  the colours the plot uses. The keys are the colour map menu's: arrows, Home, End, type-ahead over the open rows, Enter to choose and Escape to close. Click a legend entry to hide that
  category; double-click it to show only that category.
- **Numerical**: a colour bar and the colour-map and range controls of {doc}`colour-scales`.

```{figure} ../_static/screens/user-guide/plots-categorical.png
:class: screenshot
:alt: A UMAP coloured by obs highres_celltype with a scrollable legend listing HSC, LMPP, GMP, Myelo P, Neutrophil and further cell types in their stored colours.

Categorical colour: `obs/highres_celltype` with the colours stored in `uns/highres_celltype_colors`.
The legend scrolls when it has more entries than fit. **Entries, at most** in **Plot options** under **Legend** lists only the first ones, ending in "+ 54 more"; it is off (**All**) by default, and the plot still draws every cell.
```

```{figure} ../_static/screens/user-guide/plots-categorical-na.png
:class: screenshot
:alt: A volcano plot coloured by var gene_module_k3: the 190 DE genes in purple, green and yellow for modules 1 to 3, the 16,095 other genes in grey under an NA legend entry.

`var/gene_module_k3` of `bm_aging_annzarro.zarr`: three modules (87, 68 and 35 genes) and 16,095
genes without a module, drawn in grey as **NA**. View:
{download}`userguide-categorical-na.json <../_tools/views/userguide-categorical-na.json>`.
```

(choosing-colours)=
### Choosing colours

Every palette and colour map says what it is when you rest the pointer on its row, move to it with
the arrow keys, or press and hold it on a touch screen: a note beside the menu tells you where the
colours come from, what they suit and what to watch for. The tips carry the short version of what
this section explains. The note of the button shows the current choice; a screen reader reads it.

**Categories.** Ask three questions.

- *How many categories?* The number at the right of a palette's row is how many colours it has of
  its own. Past that number AnnZarro does not repeat colours before 64: it continues with generated
  ones (hues a golden angle apart, at three lightness levels). The **Default colors** palette has 64
  of its own; with more than 64 groups they repeat. Generated colours are not checked
  for colour blindness.
- *Who will read the figure?* About one man in twelve has red-green colour blindness. The underlined
  colours keep a tested distance from each other under simulated red-green colour blindness (Machado
  2009, protan and deutan): the first 24 of **Default colors**, and all of **Tol bright**, **Tol
  vibrant**, **Tol muted** and **DutchField**. With more categories than that, do not rely on colour alone: label the
  groups, split the plot, or turn categories off in the legend. Cells without a value are drawn in
  grey, and a few palettes contain a grey close to it (Set1's ninth colour, tab20c's grey, and the
  greys of tab10, tab20 and Plotly), so a category in that colour looks like missing data.
- *Do the categories have an order?* Unordered categories (cell types, samples) want colours as
  different as possible: a palette. Ordered ones (stages, doses, bins) read better on a ramp: open
  **From a color map** and take a sequential map such as viridis. A palette taken from a colour map
  gives each category an evenly spaced colour along the map, so the colours shift when the column
  gains a category, and neighbours look alike when there are many. Pale palettes (Pastel1, Pastel2,
  Set3) suit filled areas such as bars and are faint as small points on a white background.

**Numbers.** For values that run from nothing to a lot, take a sequential map whose lightness changes
steadily: Viridis, Cividis, Plasma, Inferno, Magma, or a one-hue ramp (Blues, Reds, Greens, Greys).
The first five are perceptually uniform, read correctly with colour blindness and survive greyscale
print. Plotly draws several ramps dark at the low end: the menu says which way each runs, and
**Reverse** flips it. For signed values (fold changes, z-scores) take a diverging map, RdBu or
Picnic, and turn on **Center** (**Center at 0** in a Cell or Gene Plot), so that the neutral middle
colour sits on zero. In AnnZarro's RdBu blue is low and red is high, the opposite of matplotlib's.
Portland, the map a Cell or Gene Plot starts with, has strong contrast and suits exploring; its
brightest colour, yellow, is in the middle, so it loses its order in greyscale and under colour
blindness, and Viridis or Cividis serve a figure better. Rainbow and Jet are kept for matching older
figures: their bright bands suggest boundaries that are not in the data.

(many-categories)=
### Columns with many categories

A categorical column can have as many categories as cells: a barcode or a sample-cell id stored as
a categorical. How it is coloured depends on its number of categories (shown in the dataset
structure):

- **Up to 64**: one colour and one legend entry per category, as above.
- **More than 64**: the plot draws at most 64 colours, and the legend has at most 64 entries. More
  than about 80 colours cannot be told apart on a screen, so the limit is not raised; a column that
  needs more than that is better split by a {doc}`cell-grouping` with the names and the order you
  choose. Which categories share a colour is your choice, in **Plot options** under **Legend**
  (**More than 64 categories**, shown only for such a column) or in the pop-over of the tag in the
  plot's status strip (below):

  - **Similar colors** (the default when the palette is **Dataset colors**, the dataset stores a
    colour for each category, and at most 2,048 categories have cells). A category keeps its stored
    colour exactly. Categories whose stored colours are identical share one entry at no cost. If
    that is still more than 64 entries, the two entries whose joining changes the cells' colours least are
    combined, again and again until 64 remain: near-identical colours go first, and between equally
    alike pairs the one with a small member goes first, so two large categories are not fused while a
    small one keeps its colour. A combined entry is drawn in the blend of its members' colours,
    each weighted by its cells, mixed in a way that follows how colours look (OKLab, not
    the screen's red, green and blue). Stored colours that are not plain hex or `rgb()` colours
    cannot be blended: the plot then draws **Other** and the pop-over says why.
  - **Other** (the default for a column without stored colours, with another palette, or with
    more than 2,048 categories). The 63 categories with the most cells each take one of the first
    63 colours of the palette, which are the most distinct, and all the rest are drawn together in
    grey, as one entry named "other (N categories)". A column without stored colours is not
    combined by similarity: colours handed out by rank say nothing about how alike two categories
    are.
  - **Repeat colors**: the categories are ranked by their number of cells over the whole column,
    most frequent first (ties in stored order), and rank *r* is drawn in colour *r* mod 64.
    The legend has one entry per colour. Each names the three most frequent categories of its
    colour among the points shown and counts the rest, for example "S1, S65, S129 +18 more".
    This is the picture AnnZarro drew for such a column before 0.9.5, where the largest category
    shares its colour with the 65th.

  Whatever the choice, clicking a legend entry hides and shows it, and double-clicking shows that
  entry alone. Where several entries overlap, the colours drawn last cover the earlier ones.
  Dataset colours are used up to 64 categories and, from 0.9.5, past them under **Similar colors**.

- **The tag.** A plot that draws such a column shows a tag in its status strip: "Colors combined:
  79 categories in 64", "Other: 7 categories" or "Colors repeat: 79 categories in 64 colors". Its
  pop-over says how many categories keep their own colour, share an identical colour, are drawn in
  a blend and are drawn together as other. It lists each combined entry with its members' own
  colours as chips, and their cells, and it offers the three choices. A choice
  you cannot have (no stored colours, another palette, too many categories) is drawn as **Other**
  and the pop-over says which reason applied. The palette menu carries the same fact in one line
  at its foot.
- **The hover** names the point's own category first, then how it is drawn: "(drawn with 3 others)"
  for a combined entry, "(in other)" for the grey one. A category that has an entry of its own
  says nothing more, and nothing is added under **Repeat colors**.
- **The same in every panel.** A category's entry is fixed over the whole column, so it keeps its
  colour across the parts of a subset ({doc}`subsets`), under a table filter and in every panel
  coloured by the same column, and the same holds for a Gene Plot coloured by a column of genes
  and for a large plot. Only the points shown change; the colours do not move. A cell of the
  column is drawn in the same entry whichever cells are shown.
- **A grouping used as colour** goes through the same table. Its groups' colours count as its
  own only when you chose them: Dataset colors of the source column, a colour you set on a group,
  or a named palette. A grouping left on the default palette draws as **Other**, and that Other
  keeps the first 63 groups in the grouping's own order, so reordering the grouping chooses which
  groups keep their own colour ({doc}`cell-grouping`).
- **Old links.** A link or session made before 0.9.5 has no choice stored and draws a column of
  more than 64 categories with the new default; **Repeat colors** brings the old picture back.
  A choice a link holds that this version does not know is read as the default. Up to 64
  categories nothing changed.

The ranking behind all three choices is computed once per column on the server, over all cells, and kept
(with each category's cells, which the combining reads). Ranking
a column of 95.6 million cells takes under half a second the first time (M3 Max), a few
milliseconds after that.

With more than 500,000 distinct categories among the points of a regular (not large-plot)
panel, for example a barcode column on a million cells, the hover would need one label per
point. Such a plot is coloured at once and starts with its hover off: **No hover** is selected
in its **Hover** list, and no label is read; the legend's names are read on their own (three
per colour). Pick hover columns to turn the hover on: the labels are then read, at any count, if
they fit the browser's memory ({ref}`browser-memory`); if they do not, the hover stays off and
the status line says what they need and what is free. Under a subset of 100,000 cells the hover
is on as usual.

Such a column also works in the hover (the panel's **Hover** list, {ref}`hover-columns`) and as a
table column at any size: AnnZarro reads its labels only for the cells shown, never its whole
category list. In a table, a column with more than 10,000 distinct values is filtered with a typed
value: **Equals** and **Not** take a text box instead of a list of every value
({doc}`tables-and-filters`). Balancing a subset across a column with more than 10,000 categories is not
offered ({doc}`subsets`).

(hover-columns)=
## Hover

Hovering a point shows its name, its x and y (and z) values and its colour value `c` (for a
categorical colour, the category), with numbers to 4 significant digits. Below them it lists the
panel's hover columns. Pick them in the panel's **Hover** list, which offers **No hover**, then the
obs columns (Cell Plot) or var columns (Gene Plot); Ctrl-click or Cmd-click selects several.
**No hover** shows no hover label at all (a click still focuses the point); it is the `hoverOff`
setting, and a plot coloured by a column of very many categories starts with it
({ref}`many-categories`). A change loads
only those columns and relabels the points without redrawing the plot. The choice is the panel's
`hoverInfo` setting, kept in panel sets and share links ({doc}`../reference/deep-links`). In a
view's JSON it can also name other sources, such as a layer column:
`[{"type": "obs", "key": "highres_celltype"}, {"type": "layer", "key": "kompot_de_Young_to_Old_fold_change", "column": "S100a9"}]`;
the **Hover** list keeps such entries when you change its selection. A gene score is not a hover column, to keep the
list short: colour the plot by the score instead, and the hover shows its value as `c`. A link that lists a score among
the hover columns opens without it. {doc}`focus-and-lock` shows a hover label with two obs columns.

(hover-copy)=

While a hover label shows, press **C** to copy it as plain text: the name, then one `label: value`
line for x, y, z, the colour and each hover column, with the same numbers as the label. A brief
"Copied hover info" confirms it. It works in 2D and 3D plots and in large-plot mode (where the
label holds the name, x, y and colour). With no label showing, **C** does nothing; it is
also off while you type in a field, and **Ctrl+C** (**Cmd+C** on a Mac) is a different key: it copies the plot as an image ({ref}`more <plot-options-export>`). The
copy works on plain `http://` servers too. If the browser refuses, a short message says so.

(copy-view)=

**C** also copies the panel's view, next to the text and without changing it: pasting into another
application still gives only the hover label. With no point under the pointer, **C** over the plot
(its area, axes, modebar or legend) copies the view alone: "View copied", and the text is a line such
as `AnnZarro view of store.zarr: x obsm:X_umap[0] 1.23 to 4.56; y obsm:X_umap[1] -2 to 3`. The view is the range of each axis and, in a 3D plot,
the camera. Press **Ctrl+V** (**Cmd+V** on a Mac) with the pointer over another panel of the same
dataset, in this tab or another tab of AnnZarro in the same browser, and that panel is brought to
the same view where it can be. A panel's axes are matched by what they show, not by position: a
copied x axis showing UMAP 1 sets the axis of the other panel that shows UMAP 1, even if that is
its y axis. Axes that show something else keep their range. A 3D plot takes the camera only when
all three axes show the same coordinates as the copied plot, in the same places; between a 2D and
a 3D plot only the matching ranges are set. A short notice says "View applied (x, y)" or "No
matching coordinates". A view copied from another dataset is not applied, and the notice says so.
Pasting over the panel you copied from restores its view, which works as a bookmark of a
zoom. Pasting anywhere else (the header, the panel chooser, a split boundary, empty space) applies
no view, and the focus still follows the paste as described in {ref}`paste-to-focus`; a view copied
with no point has no cell, and the notice says "Nothing to focus: the copied view has no cell". The view is
not part of the page address, so it is not a step of Back and Forward.

## Zoom, pan and click

The modebar in the top right corner of a plot's axes (the strip of buttons that appears when the pointer is over the plot; the
**toolbar row** is the one under the controls)
has, from left to right: zoom, pan, zoom in, zoom out, reset axes and download as PNG
({doc}`export`). 3D plots have orbit and turntable rotation instead of pan. It sits inside the
plotting area, so a legend placed beside the plot never covers it. Drag in a 2D plot to zoom into a
rectangle;
double-click to zoom out to all points. The current zoom range (or 3D camera) is stored in
the panel's settings.

A click focuses the point nearest to the pointer; clicking the same spot again steps through
points that overlap there ({doc}`focus-and-lock`).

```{admonition} What happens on the server
:class: note
Each axis and the colour is one request for one vector: an obs or var column, one column of an
obsm or varm matrix, one row of an obsp or varp matrix, or one row or column of a layer. A cell
plot of 8,090 cells therefore needs at most four vectors of 8,090 values, however large the
store is. Changing point size, opacity, palette or colour map sends nothing; changing a type, key
or column sends one request for the new vector.
```
