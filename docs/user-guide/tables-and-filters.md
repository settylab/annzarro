# Tables and filters

A **cell table** lists cells and a **gene table** lists genes, with any columns you choose. You
can sort them, search them, and filter them with conditions joined by AND and OR in groups nested
as deep as you need. A plot linked to a table greys out (or removes) every point the filter
excludes, so a table works as a selection tool for plots.

This page builds a gene table next to the volcano plot of {doc}`cell-and-gene-plots` on
`bm_aging_annzarro.zarr` and filters it to the genes with Mahalanobis distance above 5 and an absolute mean
log fold change above 0.05.

## Choose the columns

1. Add a **Gene Table** panel (here to the right of the volcano plot, with **Split side by side**).
   A new table has one column, **Gene ID** (a cell table: **Cell ID**).
2. Open the table's controls with the chevron in its tile header.

   ```{figure} ../_static/screens/user-guide/tables-columns.png
   :class: screenshot
   :alt: Table controls of a gene table with the Columns list open. The list holds a search field, the source chips All, var, varm, varp, layers, Cell groupings and Formula (1), the matrix select set to spearman_fold_change (2) above the genes with H2-Q7 ticked and marked focused, and one card for each of the three columns (3). Above the list the Columns 3 button (4); at the top right Export CSV (5); in the middle Undo (6), followed by Gene score, Score methods and Distribution.

   The Columns list of a gene table: the sources (1), the matrix (2), the columns of the table (3), the **Columns** button (4), **Export CSV** (5) and **Undo** (6).
   ```

3. Click **Columns**. The button shows how many columns the table has, and it opens one list: on top what you can add,
   under it one card for each column in the table. A tick is a column at once, and the list stays open. Choose **var**,
   tick `kompot_de_Young_to_Old_mean_lfc` and `kompot_de_Young_to_Old_mahalanobis` (type part of a name in the field to
   find it). Then choose **varp**, the matrix `spearman_fold_change`, and tick `H2-Q7`, listed as `(focused)`: each gene's
   Spearman correlation with H2-Q7. Press **Esc** to close the list.
4. The number of rows per page is set at the foot of the table (25 by default).

The chips under the field choose where the list comes from: **All**, then `var`, `varm`, `varp`, `layers` and **Cell
groupings** in a gene table, `obs`, `obsm`, `obsp`, `layers`, **Gene score** and **Cell groupings** in a cell table, and
**ƒ Formula** in both ({ref}`formula-columns`). The list remembers the one you used last.

- **Annotations and matrices** (`obs`, `obsm`, `var`, `varm`) list every column. In `obsm` and `varm` the row **All n
  dimensions** takes a whole matrix, and typing `name 0-9` takes a range of its dimensions.
- **Single items** (`layers`, `obsp`, `varp`): choose the layer or matrix, then tick cells or genes. The list starts with
  the focused one, then those locked in plots ({doc}`focus-and-lock`) and those already in the table:

  | Item ends in | Meaning |
  |---|---|
  | `(focused)` | the focused cell or gene |
  | `(fixed in *plot title*)` | a cell or gene some plot is locked to |
  | `(in this table)` | a column the table already holds |

  A cell table offers obsp rows and layer columns (genes); a gene table offers varp rows and layer rows (cells).
  A column keeps the cell or gene it was added for: adding `H2-Q7 (focused)` and then focusing Cd74 leaves the column
  `spearman_fold_change: H2-Q7`, and the table is not rebuilt. A link, panel set or session that names a column only as
  "the focused gene" (or cell) instead of by name gets that column pinned when it opens: to the gene or cell the view
  itself focuses, with the filter conditions on it kept. If the view focuses none, the column is removed with its
  conditions and a notice says so. No table column follows the focus.
- **Gene score** and **Cell groupings** list every signature, gene table or grouping, open or closed, by its title. Choose
  one, a layer and an **aggregation**, and press **Add**. The button of the aggregation shows its symbol and opens the list
  of aggregations with their names; one that cannot be computed on the layer is greyed out, and its tooltip says why. A
  column added this way is shown with its symbol before its name. There is one exception: in a **Cell Table**, **Cell
  groupings** is one tick for each grouping, because the column holds each cell's group.

  The symbols differ by what is aggregated. Scores (**Gene score** in **Columns**), in the order of the list:

  | Symbol | Aggregation |
  |---|---|
  | z̄ | z-score mean |
  | x̄ | mean |
  | Σ | sum |
  | Δ | control-adjusted |
  | g⁺ | fraction of genes |
  | % | % of total |

  Statistics of the cells of a group (**Cell groupings** in a Gene Table's **Columns**, and a Gene Plot's colour or axis), in the
  order of the list:

  | Symbol | Statistic |
  |---|---|
  | z̄ | z-score mean |
  | x̄ | mean |
  | c⁺ | fraction of cells |
  | x̄⁺ | mean of expressing cells |
  | Σ | sum |
  | σ | SD |

  A short key to all of them is under {ref}`interface-symbols`.

Each column is read on its own. The table is drawn at once and a column fills in when its values are there; a badge at
the foot of the table counts the ones still being read, and its **Cancel** stops them. A column that could not be read,
or was stopped, offers **Retry** on its card and in its menu. A filter that names such a column holds the rows until the
column is there, so it never filters on values it does not have.

### Change, move and remove columns

Each header has a **⋯** button, and each card in **Columns** has the same menu:

- **Rename** gives the column your own name, used in the header, the filter, the export and links. An empty name gives
  the original back.
- **Move left** and **Move right** (**Move up** and **Move down** on a card). **Alt+←** and **Alt+→** on a header do the
  same, and cards can be dragged.
- **Remove** takes the column out, with any filter condition on it. **Undo** brings both back.

From the keyboard, **Alt+↓** on a header opens its menu.

(formula-columns)=
### Formula columns

**ƒ Formula** in **Columns** computes a new column from others: numbers and column names with `+ - * / ^`, brackets, and
the functions `abs`, `sqrt`, `exp`, `log`, `log2`, `log10`, `log1p`, `min` and `max`. A name with other characters than
letters, digits and `_` goes in square brackets, as in `log10(n_counts) - 2 * [X_umap:0]`; **Insert a column** writes it
for you. A line under the formula says what is wrong, or how many rows get a value and their range. A missing value, a
division by zero or any result that is not a finite number leaves the cell empty. Text and yes/no columns cannot be used.
Press **Enter** or **Add column**. **Edit formula…** in the column's menu changes it later, also for the column a drawn
line made.

### Cell groupings in a gene table

On a gene table, **Cell groupings** adds a column holding one number per gene: a statistic over the cells of one
group of a Cell Grouping ({doc}`cell-grouping`). Choose the grouping and the group, the layer and the aggregation, and press
**Add**. The group list shows the groups by the names you gave them. The statistics are those of a Gene Plot coloured by a cell group,
and each gene gets the same number. A column is named *group*: *statistic* · *layer*, for example
`B cell: mean · logged`, and an export names the grouping too (`Cell types › B cell: mean · logged`).

- The column follows the cells shown, so a change of the cell subset recomputes it, and its header says `(computing)`
  until the numbers arrive. It can be sorted and exported like any other.
- A second statistic of the same group and layer is read from the numbers already held and asks the server for nothing.
  Z-score mean is a request of its own. On a CSR or dense layer the first one reads the whole layer once, and asks first
  when that takes long.
- Renaming the grouping updates the heading and the export name. If the group has changed since you added the column it
  still draws, and a notice offers **Keep**; if the group or the grouping is gone the notice offers **Remove column**.
- A grouping that is built from the table can be shown in it but not filtered on, and its heading says so.

## Undo a change to the table

**Undo** in the table's controls takes back the last change to the table's
settings: the columns, the filter, the search and its options, the rows per page, **Methods ▾** (a Cell Table), and **Score
methods ▾** (a Gene Table). A Cell Table's controls read **Columns**, **Filter**, **Line filter**, **Methods ▾**, **Undo**, **Export CSV**; a Gene Table's read **Columns**, **Filter**, **Line filter**, **Undo**, **Export CSV**, then **Score methods ▾** and **Distribution**. Its title says what it undoes ("Undo: change the filter"), and it is disabled when there is
nothing to undo. Changes of one kind made close together, such as typing in the search box, are one step, and a table keeps
its last 50 steps. The table is built again from the settings it had, as a link would build it.

The sort order is not a step: it is not part of what a table saves (a link does not carry it either), so Undo leaves it as
it is. Nor are the page shown and the scroll position. A change that comes from outside the table (a line drawn
on a plot, a panel set, a link) starts the steps afresh, so Undo never goes back to a state unrelated to what is on screen.
**Back** and **Forward** of the browser are separate and keep working: they rebuild the table from the view they step to,
which also starts its steps afresh, and an undo is recorded in the address like any other change.

## Sort and search

- Click a column header to sort ascending; click again for descending. Here, two clicks on
  `kompot_de_Young_to_Old_mahalanobis` put H2-Q7 (15.2217) first.
  Sorted upwards, the rows without a value come first, also in the CSV file and in ids copied in Gene Set Analysis; filter with
  **Not empty** before you take the first ones.
- **Filter**, in the table's controls, opens the table's filter: a field that filters rows by text in any column, and the
  conditions of **Advanced search** under it. The buttons next to the field
  switch on regular expressions (`.*`), smart search (the wand; on by default) and case
  sensitivity (`Aa`). Smart search finds rows holding every word typed, in any order; it does not
  apply to a regular expression, which is searched as written: `Mid|Old` finds rows with either
  (the wand is greyed out while `.*` is on). A plot filtered by the table and **Export CSV** use
  the same rows.
- Click a **Gene ID** (or **Cell ID**) to make it the focused gene (cell). The focus history and
  every focus-dependent panel follow ({doc}`focus-and-lock`).

## Filter with AND, OR and nested groups

**Advanced search**, in the pop-over that **Filter** opens, builds conditions on any column. Press **F** to open the filter of
the table under the pointer. The pop-over stays open while you click into the table or a plot; **Esc**, **Enter** in the
search field, its **×** or the **Filter** button close it. It grows as wide as its conditions need.

While a filter is in effect, a line under the table's controls says what it is and how many rows pass, with **Clear** to
take it all off (one step of **Undo**). The line stays when the controls are hidden, and clicking its text opens the filter.
The **Filter** button carries the number of conditions, the search text counting as one.

1. Click **Filter**, then **Add condition**. Choose the column `kompot_de_Young_to_Old_mahalanobis`, the condition
   **Greater than** and type `5`. The table shows 369 of 16,285 genes.
2. Click **Add condition** again: `kompot_de_Young_to_Old_mean_lfc`, **Greater than**, `0.05`.
   Both conditions are joined by **AND**: 109 genes.
3. Click the **>** button of the second condition. It moves into a new sub-group, drawn indented
   with its own **Add condition** button.
4. In the sub-group, click **Add condition**: `kompot_de_Young_to_Old_mean_lfc`, **Less than**,
   `-0.05`.
5. Click the sub-group's logic bar (it reads **AND**) to switch it to **OR**.

The filter now reads mahalanobis > 5 AND (mean_lfc > 0.05 OR mean_lfc < −0.05), and the table
shows 159 of 16,285 genes.

```{figure} ../_static/screens/user-guide/tables-searchbuilder.png
:class: screenshot
:alt: The Filter pop-over with the search field and, under Advanced search, a condition mahalanobis greater than 5 (1) and an indented OR group (3) with mean_lfc greater than 0.05 and mean_lfc less than -0.05; the sub-group's outdent button (2); the count 159 of 16,285 genes at the foot (4).

A condition (1), a nested OR group (3) with the button that moves a condition out of it again (2),
and the resulting count (4).
```

To select an area of a plot rather than type numbers, draw lines on the plot: each becomes a
condition, and the AND/OR bar then decides whether the lines keep the area or cut it out
({doc}`../tutorials/line-select`, {ref}`tut-ls-area`).

Groups nest further: the **>** of a condition inside a group makes a group inside that group.
**<** moves a condition one level out, its **×** removes it, the **×** at the lower left of a group
removes that group and **Clear all** removes every condition. Numeric columns offer Equals, Not,
Less than, Less than or equal to, Greater than or equal to, Greater than, Between, Not between, Empty and
Not empty; text columns offer the text conditions (Equals, Contains, Starts with, …).
A column whose values are all numbers offers the number conditions, also when they are stored as text, as the names of clusters often are.
Equals and Not take a text as it is written: 1, 01 and 1.0 are three names, and so are 1.1 and 1.10. In a column stored as numbers, also one whose
categories are stored as numbers, they compare the number. Less than, Greater than and Between go by the number in both.
Not and the other negated text conditions leave out what you name and nothing else, so a cell without a value stays, in every kind of column.
Empty finds these cells; Equals, Less than, Greater than and Between never do. "Not between" finds values outside the range, so it takes no cells without a value.
A `-` among the numbers, or a name in angle brackets such as `<LOD>`, is found by Equals and kept by Not. Any other word, such as `n/a`,
makes the column a text column, where Not keeps it.
**no value** in the value list of Equals and Not stands for these cells: Equals no value is the same as Empty, Not no value the same as Not empty.

Equals and Not on a text column list its distinct values to pick from. A column with more than
10,000 distinct values among the table's rows, such as a barcode, takes a typed value instead:
listing a million barcodes took seconds and made the dropdown unusable.

The 159 can be checked in Python:

```python
import zarr
g = zarr.open_group("bm_aging_annzarro.zarr", mode="r")
m = g["var/kompot_de_Young_to_Old_mahalanobis"][:]
l = g["var/kompot_de_Young_to_Old_mean_lfc"][:]
print(((m > 5) & ((l > 0.05) | (l < -0.05))).sum())   # 159
```

## Filter with a line drawn on a plot

The **Line filter** button next to **Filter** (icon only on a narrow table) lets you draw a line on a
plot of its own rows (a cell table: plots of cells; a gene table: plots of genes). The side to the
**right** of the line, looking from where you press the mouse towards where you release it, is
filtered out of the table. The tutorial {doc}`../tutorials/line-select` shows it on a UMAP.

- While the tool is on, the table has a red frame and a red badge **Line filter on: *table*** shows in the dataset bar; hover over it for the help, click it to stop. Closing the table, Close all, loading a panel set or link and opening another dataset also stop the tool.
- While you drag, the line and the shaded side that will be filtered out are drawn. **Shift** snaps
  the line to multiples of 45°. **Esc** stops: a line being drawn is dropped, and the tool is left.
  The tool stays armed after a line, so several lines make an area. Click the button again to leave it.
- On release the table gets one derived column `y − m·x` named after the plot's axes, such as
  `X_umap:1 − 0.1875·X_umap:0` (the axes themselves are not added as columns), and one
  condition on that column, joined to the filter by an outer AND. The slope and the intercept are rounded
  to six significant digits, before the preview is drawn and the condition made, so the condition is
  the line you saw. A condition keeps the points on the line.
- A horizontal or vertical line needs no derived column: the condition is on the y or the x column, which the table
  adds if it has not got it.
- A plot that is not yet linked to a table is linked to this one.
- The side is the one you see on the screen, also when an axis is reversed.
- The columns and conditions are fixed expressions of the original variables: changing the plot's axes
  afterwards changes nothing in the table, and a new line on the plot adds the column of its own condition.
  A derived column is a column like any other: it can be renamed, moved, removed, and its formula edited. An identical one is
  reused. Delete a line by deleting its condition: a derived column that no condition uses any more is removed from the table with it, unless you renamed it or edited its formula. Other columns stay.
- The tool leaves 3D plots, plots in large-plot mode (a table cannot list so many cells) and plots of
  the other kind alone: they get no layer and the mouse works as usual. A plot with a text, date or
  logarithmic axis, or one whose axis is not something the table has columns of, shows a small tooltip
  near the cursor that says why, and still takes the mouse.

Lines drawn counter-clockwise around an area keep it. Drawn clockwise, and with the outer AND switched
to OR, they filter it out.

## Link a plot to a table

1. Open the volcano plot's controls.
2. In **Table** (1), choose **Gene table**. The list offers every gene table on the
   canvas (for a cell plot, every cell table).

   ```{figure} ../_static/screens/user-guide/tables-filter-select.png
   :class: screenshot
   :width: 60%
   :alt: The Table filter row with the drop-down set to "Gene table" (1) and the eye toggle (2).

   Table filter (1) and the remove toggle (2).
   ```

3. Genes outside the table's filter turn flat grey; the 159 genes in it keep their colour.

   ```{figure} ../_static/screens/user-guide/tables-linked.png
   :class: screenshot
   :alt: Left, the volcano plot with most genes grey and 159 genes coloured by Spearman correlation with H2-Q7. Right, the gene table with its nested filter and 159 entries.

   The volcano plot linked to the filtered gene table.
   ```

4. Click the eye toggle (2) to remove the excluded genes instead of greying them. The plot then
   says how many points it shows (159 of 16,285 genes) and why, and zooms to the remaining genes.

   ```{figure} ../_static/screens/user-guide/tables-linked-removed.png
   :class: screenshot
   :width: 70%
   :alt: The volcano plot showing only the 159 genes of the table, with the status line "159 of 16,285 genes shown · 16,126 table filter".

   With the eye toggle on, only the table's genes are drawn.
   ```

The link is live: change a condition, and the plot follows. The tutorial
{doc}`../tutorials/cells-and-genes` uses an AND/OR table filter in an analysis ({ref}`tut-cg-andor`). Several plots can follow the same table,
and a cell plot can follow a cell table the same way.

The grey points have no legend entry. Their size follows their own count (a few chosen rows are
not drawn as a solid grey backdrop), and **Plot options > Points > Not in table** sets a size
scale, opacity and colour for them ({doc}`plot-options`).

```{note}
The grey of excluded points (`rgb(180, 180, 180)` by default) is close to the middle of RdBu, so with a
diverging map, genes with a value near 0 and genes outside the table look alike. Use the eye
toggle, or a colour map without grey, when that matters ({doc}`colour-scales`).
```

## Statistics over a table's cells

A Cell Table has **Methods ▾** beside **Export CSV**. It sets how statistics over the table's cells (the rows that pass
its filter) are computed, on every layer, as a Cell Grouping's **Methods ▾** does for its groups
({doc}`cell-grouping`): it lists **Z-score mean**, **Mean**, **Fraction of cells**, **Mean of expressing cells**, **Sum** and **SD** with their
definitions, and **Expressed above** (0 by default), the value above which a cell counts as expressing. Plots choose the
statistic and the layer; nothing here limits what they can pick. The setting is kept with the table in panel sets and
share links (only when it is not the default), **Reset to defaults** puts it back, and a dot on the button shows that
it is changed. A Gene Plot reads a table's cells this way: it can colour or place genes by a statistic of the cells a Cell Table passes, with the
table's **Expressed above** as the threshold ({doc}`cell-and-gene-plots`, "Colour or place a gene plot by a Cell Table's cells").
Z-score mean works for a table's cells as it does for a cell group: each gene's mean and SD are taken over all cells of the dataset, also when a cell subset is shown, and on a CSR or dense layer the first one asks before the one pass that makes them.

## Export a table

Click **Export CSV** in the table's controls. The file, named after the table title and the date
(here `Gene_table_2026-10-02.csv`), contains the rows that pass the current filter in the current
sort order, with every displayed column: 160 lines here, a header and 159 genes. Values are
written at full precision (`15.22166232974675`), not as displayed (`15.2217`). With a
{doc}`cell subset <subsets>`, a cell table and its CSV hold the subset's cells only.

The whole filtered view, including the nested conditions, is kept in panel sets and share links;
the view file is
{download}`userguide-gene-table-filtered.json <../_tools/views/userguide-gene-table-filtered.json>`. A gene table filtered
the same way, with columns added and conditions in **Advanced search**, is built step by step in
{ref}`tut-gg-columns` and {ref}`tut-gg-filter`.

```{admonition} What happens on the server
:class: note
A table reads each of its columns once, as one vector each (here two var columns of 16,285
values). Sorting, searching and filtering run in the browser on those vectors and send nothing.
Linking a plot sends nothing either: the plot already holds its vectors and only applies the
table's row set as a mask. A column from `obsp`, `varp` or `layers` is one row or column of that
matrix, read once when it is added. A formula column is computed in the browser.
```

## Score the genes a gene table passes

A gene table can also be the **source of a score** for every cell: the rows that pass its filter are the genes, and
each cell gets one number from them, to colour a plot by or to rank cells in a Cell Table. The table's controls
have **Score methods ▾**, the settings of each score method in a pop-over, and **Distribution**, which opens a Cell Count
Plot of the score. It works exactly as a Gene Signature
does, with the filter in place of ticked genes: see {ref}`gene-table-score`.
