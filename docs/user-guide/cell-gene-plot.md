(cell-gene-plot)=
# Cell-Gene Plot

The **Cell-Gene Plot** shows many genes across groups of cells: the dot plot and the group heatmap of scanpy. Groups
of cells are on one axis, from a {doc}`cell-grouping` or straight from an obs column; genes are on the other, in
**sections**, one per gene signature or gene table, each under its own title. A section shows its genes one row each,
or one row that stands for the whole list.

The numbers are computed on the server over every cell of each group, at any dataset size. The browser receives a few
sums per group and gene, and works out every statistic and scaling from them, so changing what the colour shows, the
scaling, the order or the style asks the server for nothing.

```{figure} ../_static/screens/user-guide/cellgene-overview.png
:class: screenshot
:alt: A Cell-Gene Plot of two gene signatures over 19 cell types, with numbered parts: Groups (1), Mode (2), Color (3), Size (4), Scale (5), Add genes (6), the section list (7), and the toolbar row with 3D (8), Swap axes (9), Cluster (10), Values (11), Undo (12) and Plot options (13). The dots are coloured by the mean and sized by the fraction of cells.

A Cell-Gene Plot. The control row: **Groups** (1), **Mode** (2), **Color** (3), **Size** (4), **Scale** (5) and **Add genes ▾** (6), then the sections (7). The toolbar row: **3D** (8), **Swap axes** (9), **Cluster ▾** (10), **Values ▾** (11), **Undo** (12) and **Plot options** (13).
```

## Draw a dot plot

1. Add a **Cell-Gene Plot** panel. It shows what it still needs as a checklist, **Choose groups** and **Add genes**,
   each ticked when done.
2. **Groups**: choose **obs** and a categorical column, such as `cell_type`, or **grouping** and one of your groupings. The list is the same as a Cell Plot's, a closed grouping marked "(closed)", and ends with
   **New grouping…**, which opens an empty Cell Grouping beside the plot and says so once, with **Undo**.
3. **Add genes ▾**: choose a gene signature or a gene table (they are listed under their own headings, then **New
   signature…**). It becomes a section showing its genes. The menu starts with the gene in **Focused gene** as a single
   gene ({ref}`cell-gene-single-genes`).
4. Add more sections the same way. The plot draws once the groups and the genes are known.

The plot asks the server once for the groups and every gene together. Adding a gene to a signature asks for that gene
alone, and a gene shown in two sections, or by colour and size on one layer, is read once.

## The controls

The controls are one row above the plot, in this order: **Groups** (with **Choose levels ▾** beside it) · **Mode** · **Color** · **Size** (dots only) · **Scale** ·
**Height** (3D only) · **Add genes ▾**. Under them is the list of sections ({ref}`cell-gene-sections`). The toolbar row
below the plot holds **3D**, **Swap axes**, **Cluster ▾** and **Values ▾**, then at its right end **Undo** and **Plot
options**, in the same places as in every plot panel ({ref}`interface-toolbar`).

- **Groups** is a source: **obs** with a categorical column, or **grouping** with one of your groupings. A group of the grouping that is turned off has no column ({ref}`grouping-off`), and the order of the columns is the grouping's ({ref}`grouping-order`) unless **Cluster** or **Order groups by cells** orders them.
- **Choose levels ▾**, after the two Groups selects, picks which groups this plot draws ({ref}`cell-gene-levels`).
- **Mode** is a drop-down with **Dots**, **Heatmap**, **Box**, **Violin** and **Swarm**. A heatmap has no **Size**; Box, Violin and Swarm have none either, and call **Color** **Value** ({ref}`cell-gene-box`).
- **Color** and **Size** each read their own statistic from their own layer, and each is a layer select followed by one
  button that carries the statistic's symbol: `Color [logged ▾] [x̄]` and `Size [counts ▾] [c⁺]`. A common dot plot is
  exactly this: the colour from the mean of the log-normalised layer, the size from the share of cells expressing in the
  raw counts.

The **symbol button** opens the list of statistics, each as its symbol and its name: **Z-score mean** (z̄), **Mean** (x̄),
**Mean difference vs. rest** (Δx̄), **Fraction of cells** (c⁺), **Mean of expressing cells** (x̄⁺), **Sum** (Σ) and **SD** (σ), then **Cell count** (n), which
reads no layer, so the layer select hides. In **Height** the list starts with **Same as Color** (≡). The symbols are
explained under {ref}`interface-symbols`.

- **The layer select** lists every layer of the dataset. A statistic a layer cannot give is greyed out in the button's list,
  with the reason printed under it, and a layer a statistic cannot be had on is greyed out in the layer select, with the
  reason as its tooltip; one that can be computed but misleads (a mean of raw counts follows sequencing depth) carries the
  warning as its tooltip. Choosing a statistic the current layer cannot give moves the layer to the first one that can,
  and the status line says so once ("Layer changed to logged: fraction of cells cannot be computed on 'X'.").
- **The threshold** is in the button's list too, for a statistic that counts expressing cells (fraction of cells, mean of
  expressing cells). A cell counts as expressing above it. When the groups are a grouping, the menu has no box: it says
  "Expressed above 0, set in Grouping 1's Methods." and the name opens the grouping's **Methods ▾** ({doc}`cell-grouping`),
  where the level is set and changes with it. **Use a different level here…** makes a level for that measure only (Color,
  Size and Height each have their own); the menu then says "Expressed above 1 here (Grouping 1 uses 0).", with **Change**
  and **Remove**, and **Remove** follows the grouping again. An own threshold shows on the button as a suffix, for example
  `>1`. When the groups are an obs column, the box holds the measure's own threshold, 0 by default. The
  legends and the hover name the threshold in force either way.

The lists are the same whether the groups are a grouping or an obs column: nothing has to be set up first. A choice
stored in a link that the layer cannot give (fraction of cells on a scaled X) stays selected, marked "(not available)", and
draws nothing until you choose another layer.

**A new plot** starts with Color as the mean of the log-normalised layer and Size as fraction of cells in the raw counts,
above 0, when the dataset has both kinds of layer (judged from the stored values, never from layer names); otherwise
both read X. This holds with a grouping as the groups too, so such a plot may read two layers. The statistics, over the cells of a
group that have a value (the symbol is on the button):

| Statistic | Is |
|---|---|
| **Z-score mean** | Each gene is scaled to mean 0 and SD 1 over all cells of the dataset (clipped at ±10), then averaged over the group's cells, so a gene row is the same number as a one-gene signature on z-score mean. Colour and Height only: it is signed, so **Size** cannot show it ("Z-score mean is signed; dot size cannot show a sign. Use it for Color."). A gene with no spread over the dataset has no value, and its hover says "constant over all cells: no z-score". On a layer stored by cell (CSR) or a dense layer the server sums the layer once for each gene's mean and SD, asks first when that is long, and keeps them ({ref}`long-computations-reference`) |
| **Mean** | The average, zeros included |
| **Mean difference vs. rest** | The group's mean minus the mean of all other grouped cells (the rest), zeros included, in the layer's own units. The rest is every other cell the plot's groups hold: cells in no group (a level left out of the grouping, a small group hidden, a cell with no value) are not in it. Colour and Height only: it is signed, so **Size** cannot show it. On a log-transformed layer it is a log fold change in that layer's own log base (log10 in the demo dataset). It answers "what marks this group", not a contrast between two named groups; with a grouping of several factors the rest is all other groups, not only the other levels of one factor. A group or a rest with fewer cells than the grouping's small-group threshold (10 by default) gets the **Few cells** tag in the strip, since a difference against so few cells mostly shows those cells; a grouping with one group that holds every grouped cell has no rest (**No rest**). Without a colour map of your own the bar is RdBu, centred on 0. In the Gene Plot and the Gene Table the same statistic is offered for a cell group and for a Cell Table's cells: the group's numbers and the universe of every grouped cell shown are read together, and a group that is turned off is taken out of the rest from its own numbers (one extra request the first time) |
| **Fraction of cells** | The share of the group's cells above the threshold (0 by default), from 0 to 1 |
| **Mean of expressing cells** | The average over the cells above the threshold. A group with no expressing cell gets 0, as scanpy writes it; the hover then says "no expressing cells" |
| **Sum** | The total over the group's cells |
| **SD** | The spread (population SD) |
| **Cell count** | The cells in the group |

A gene with no value in a group (all of its values missing) has no statistic there: no dot, or the gap colour in a
heatmap, never a 0. The strip below the plot counts them ("12 cells of the matrix have no value").

**Size on a signed layer.** On a layer with negative values, such as a scaled X, fraction of cells cannot be computed. The
dots are then drawn at one size, the size legend says "Fraction of cells cannot be computed on 'X': it has negative values.
Choose a layer.", the strip says **No size**, and the Size layer select marks X "(not available)" and lists the
layers that work.

### What a method means

Hover over a method in any aggregation menu (Color, Size and Height here, the same menu on an axis of a Cell Plot or a
Gene Plot, in a Cell Count Plot's measure, and in the add-column rows of the tables), or move to it with the arrow
keys, and a card opens beside it: what it is, its formula, and what it does with zeros, missing values and units.
On a touch screen, press and hold. Escape closes the card first and then the menu. The same text is in the Methods
pop-overs of a Gene Signature, a Cell Grouping and a Cell Table.

Where a grouping, a table or a signature sets **Expressed above**, the menu has no number box: it says "Expressed above 0.5,
set in Grouping 1's Methods." and the name of the grouping opens its Methods. In the Cell-Gene Plot and the Cell Count
Plot, **Use a different level here…** makes a level of the plot's own; the menu then says "Expressed above 1 here
(Grouping 1 uses 0.5).", with **Change** and **Remove**. Over a plain column the box stays.

### Scale

| Scale | Each colour value becomes |
|---|---|
| **None** | The statistic as computed |
| **0 to 1 per gene** | Stretched from the gene's lowest to its highest group (scanpy's `standard_scale='var'`) |
| **0 to 1 per group** | Stretched across the group's genes (`standard_scale='group'`) |
| **z-score per gene, across groups** | Centred on the gene's mean over the groups shown, in units of their SD |
| **z-score per gene, against all grouped cells** | The group's mean against the mean and SD of every cell in a group |

Groups with no value are skipped in every minimum, maximum, mean and SD, and a constant gene gives 0, as in scanpy.
"All grouped cells" means the cells that are in a group: cells left out of every group do not count. A one-row section
has no cells of its own to pool, so under the last scaling it is z-scored across its own groups; **Values ▾** says so.

```{figure} ../_static/screens/user-guide/cellgene-color-list.png
:class: screenshot
:width: 60%
:alt: The list of the Size symbol button: Z-score mean, Mean, Fraction of cells (checked), Mean of expressing cells, Sum, SD and Cell count, each with its symbol.

The list of a symbol button: each statistic as its symbol and its name. The check mark is the one in use.
```

Under a **Z-score mean** Color the two z-score scalings are greyed out ("Color is already a z-score."), and a link or a change of
Color that holds both moves **Scale** to **None** and says so once ("Scale changed to None: Color is already a z-score, so … would
draw the same picture again.").

The colour bar names the statistic, the layer and the scaling ("Mean · X", "scaled 0 to 1 per gene"); the size legend
names its statistic, threshold and layer ("Fraction of cells (> 0) · logged_counts").

**Cluster ▾**, **Values ▾** and **Plot options** each open a pop-over over the plot. Opening one leaves the panel's
layout as it is. A change applies at once and is one step of **Undo**. A pop-over closes with its button, its **×**,
Escape (from anywhere on the page) or a click outside it; Escape and **×** return the focus to the button. One
pop-over is open at a time.

(cell-gene-levels)=
### Choose levels

**Choose levels ▾** opens a list of the groups of the Groups row, each with its cells, ticked. Untick a group and **this plot** leaves it
out: its column (or row) is gone, and its cells are in nothing the plot computes across groups, so **Mean difference vs. rest**, the
z-scores and 0 to 1 per gene across groups, the clustering and the swarm's budget of points are those of the groups that are ticked. A
Swarm of three groups is readable where one of forty is not, and with fewer groups each swarm draws more of its cells. **Tick all**, **Tick
none** and **Untick empty groups** change many at once; a long list (over 200 groups) has a search. Each tick is one step of **Undo**, and
the status line says "T cells left out of this plot." or "T cells drawn."

- This is the plot's own choice. The eye of a grouping ({ref}`grouping-off`) turns a group off in every plot that uses the grouping; such a
  group is listed apart, under "Turned off in …", with **Open grouping**, and cannot be ticked here.
- **New levels** at the end of the list says what a group the grouping gains later does. **Start ticked** (the default): it is drawn, and
  only the groups you unticked are left out. **Start unticked**: it stays out until you tick it, so the plot is a fixed list (the link
  reads **Choose levels (fixed list) ▾**, and the list pins "Fixed list: new levels start unticked", or how many groups of this
  grouping are not ticked). The plot remembers every tick and untick you made, in both modes, and the mode only decides the groups you
  never touched. Changing the mode does not change what is drawn: the groups you never touched keep the state they have at that moment.
  Say you untick A and B, change to **Start unticked**, tick B, and change back: A stays unticked, B and the rest are drawn, and a group
  added afterwards is drawn.
- A plot with unticked groups says so in a tag: "5 of 12 groups drawn. 7 are unticked in this plot (38,112 cells)." The cells of those
  groups are a gap in the plot's coverage, apart from the groups the grouping turned off. With every group unticked the plot says "No group
  is ticked in this plot." and **Choose levels** is the way out.
- **A column with too many levels** (more than the grouping limit, 2,000 by default) cannot be drawn whole. The plot stays inactive, with
  **⚠ Choose levels ▾** and "sample has 5,212 levels. More than 2,000 can't be drawn; choose a subset.", until you tick some. The list then
  shows the levels by name (the first 200 rows, with a search that takes the focus), says "Fixed list (required)" with how many are ticked
  of the most allowed, has **Tick all** off and stops ticking at that number. Only the ticked levels are drawn, whatever **New levels** was;
  the unticked ones stay remembered, and when the column is under the limit again (another dataset) the remembered mode applies again.
- **Names and order** in the same pop-over holds **Edit names and order…**, which opens the grouping (for a column, it makes a grouping of
  the column and keeps the choice); it is in **Cluster ▾** as well.
- Groups that a change of the grouping left behind (merged away, gone) stay in the remembered choice, with their tick, and apply again
  if they return; the pop-over lists them ("ticked, not in this grouping" or "unticked, not in this grouping") and **Forget them**
  removes them, after which they are groups the plot has never seen. Changing **Groups** to another column or grouping drops the choice.
- Stored as `cellAxis.unticked` and `cellAxis.ticked` (the groups you unticked and ticked) and `fixed: true` for **Start unticked**; a
  plot nobody touched stores none of them, so a link from before draws every group. A link with a `levels` list on its cell axis
  (from the Count Plot's way of keeping levels) reads as a fixed list of those groups and is not rewritten until you change it. A 0.9.0
  build draws every group of a link that has any of these.

(cell-gene-sections)=
## Sections

Each section is a card of one line, the same card as a factor of the Cell Grouping: its position, its title, a summary
(the source's kind and its gene count, "signature · 9 genes"; the source's name too when the title is your own), the
first few genes, a two-button toggle **Genes** | **One row**, **Split** and **⋯**. In a narrow plot the genes give way first,
then the summary; the title is the last to be cut, and the toggle keeps both words. Click the card to open its source.
**⋯** offers **Rename**, **Open source**, **Move up**, **Move down** and **Remove**, and opens over the plot like the other
menus. Drag a section by its card, or move the focused card with **Alt+Up** and **Alt+Down**. Every change is one step of
the panel's undo. The toggle is one tab stop: the arrow keys move to the other button and select it.

**Split** shows a section both ways at once, its genes and one row for the whole list, as one linked entry: one card with a
**Genes** half and a **One row** half, one title, one position, drawn as a Genes section followed by a One-row section of the
same source. The halves have no toggle. **×** on a half removes it, and the section is a normal one again, in the form of the
half that is left, with its toggle and **Split** back (one **Undo** restores the split). There is no separate join button.

- The **title** is renamed from **⋯ ▸ Rename**, in place: **Enter** or **✓** saves, **Escape** or **✕** cancels, and an
  empty name goes back to the source's title (the default). In the plot the title is a bracket over the section's rows.
- The genes of a signature or a table are in the order of their names, the up genes of a signature before its down genes, whatever the table is
  sorted by, unless clustering reorders them.
  The same source can appear in any number of sections, and a gene in two sections is drawn in both.
- Genes the dataset does not have are left out and counted on the row: "48 genes · 3 not in this dataset". A section
  with no gene the dataset has says so in the plot.
- A section shows up to 2,000 genes: "DE genes has 5,120 genes; a section shows up to 2,000. Filter the table."

(cell-gene-single-genes)=
### Single genes

**Add genes ▾** starts with the gene that is in **Focused gene** ("CD3E (focused gene)"). A click adds it as the last entry: a
row of its own under its gene name, with no section title and no bracket. Change the focus (the header's focused gene box, a
click on a gene in any plot or table, or the header's back and forward arrows) and add again for more. In the list a single
gene is a small chip, `CD3E ×`, several to a line; click its name to focus the gene, **×** removes it, and **⋯** moves it. Chips have
no toggle, **Split** or **Rename**.

- Adjacent single genes form one block of the plot, with no gap inside it and one against a neighbouring section. **Cluster
  genes ▸ Within sections** clusters a block's genes together.
- The same gene cannot be a single gene twice (the menu item says "Already a row of its own (position 4)."), but a gene that
  is also inside a section is drawn in both places and read once. A plot takes up to 100 single genes by adding; put a longer
  list in a signature.
- A gene the dataset does not have keeps its chip, marked, and has no row.
- **Make a signature from these N genes**, under the list, turns the single genes into one signature (a Gene Signature panel
  beside the plot, which lists its genes by name) and one section at the first chip's place: type its name (the default is
  "Genes of" and the plot's title), and **Undo** brings the chips back.
- A link that holds single genes opens in 0.9.0 and earlier without them, and a split section opens there as its genes only.

**One row** stands for the whole list, treated as one gene. A one-row section has no setting of its own: each of
**Color** and **Size** shows it by a fixed rule for the statistic it uses, on the plot's layer and threshold, so its row
compares with its genes' rows. Hover over the section to read the rule in force. The exception is a Box, Violin or Swarm over
cells (**Gene, over cells**, **Group, over cells**): there **Value** chooses the score method for all One-row sections of the
plot, Mean unless you change it, and the method's own settings stay under the source's **Methods ▾**.

In **Box**, **Violin** and **Swarm** the line says what is drawn. Over groups (**Gene, over groups**, **Group, over genes**) it reads
the rule of the statistic under **Value**, in the same words as Dots. Over cells (**Gene, over cells**, **Group, over cells**) the
statistic does not apply, so the line reads "Each cell: mean of 12 genes · logged_counts.": each cell's score by the method chosen
under **Value** (Mean at first), on the plot's layer, with a sentence on how down genes weigh when the signature has any. The hover of such a box names the method and
the layer under its title.

| Statistic | A one-row section shows | Scale |
|---|---|---|
| Mean | The mean over the genes of each gene's mean. A signature with down genes cannot be combined from its rows (its down genes would count as up genes): it shows the signature's mean score, up minus down. | The gene rows' |
| Z-score mean | The group mean of the set's z-score mean score ({ref}`gene-signature-scoring`). | The gene rows' |
| Fraction of cells | The fraction of the group's cells that express at least one gene of the set, above the plot's threshold. With down genes, the up genes only. | The gene rows' |
| Mean of expressing cells | The mean over the genes of each gene's mean over its expressing cells. | The gene rows' |
| Sum | The sum over the genes of each gene's sum (the set's pseudobulk). | Its own |
| SD | The mean over the genes of each gene's SD. | The gene rows' |
| Cell count | The group's size. | The gene rows' |

A row on the gene rows' scale is drawn under their colour bar or size legend. The **Sum** row has its own, titled with
the section and both steps ("cells: Sum; genes: sum"). The plot's **Scale** menu z-scores every row, one-row sections
included. The other score methods of a signature (control-adjusted, fraction of genes, % of total) are not drawn as
Cell-Gene rows; they stay available on a Cell Plot's axes, in a Cell Count Plot, in a Cell Table's columns and as a Cell Grouping's
score factor.

The rows ask for nothing beyond the genes' own values, except a score (z-score mean, or the mean for a signature with
down genes, or the cells expressing any gene), which is one request per layer.

A link saved with a separate setting for a one-row section's Color or Size opens with the section on these rules, without
a notice.

```{figure} ../_static/screens/user-guide/cellgene-onerow.png
:class: screenshot
:alt: The same plot with both sections shown as one row each: one column of dots per signature, the colour the mean over its genes and the size the fraction of cells expressing any of them.

Both sections shown as **One row**: each signature is one column, combined by the rule for the statistic.
```

## Clustering and order

**Cluster ▾** orders genes, groups or both by hierarchical clustering:

- **Cluster genes**: **Off** or **Within sections**. Sections never mix or change order; one-row sections are not
  clustered.
- **Cluster groups**: **Off**, **All**, or, for a grouping of two or more factors, **Within cell_type** (the first
  factor), which keeps that factor's blocks together.
- **Order groups by cells**, shown while **Cluster groups** is **Off**: the groups in order of their number of cells.
- **Linkage** and **Distance**: **complete** linkage and **Pearson correlation** by default, as scanpy's
  `sc.tl.dendrogram`; **average** and **Ward (Euclidean distance only)** are offered, and Euclidean distance.
  Choosing Ward while correlation is set switches Distance to Euclidean and says so, with **Undo**.
- **Dendrograms**: **Genes** and **Groups**, each shown or hidden on its own; both are on by default.

Clustering runs in the browser, off the page's main thread, **on the colour values as displayed**, after scaling.
Two rows are compared over the columns where both have a value. A row with too few values in common with the others,
or a constant row under correlation, is not clustered and goes last. A **Partly clustered** tag on the status line says
so ("3 rows not clustered: too few values in common, or constant. They are at the end."). A block of more than 2,000
rows is not clustered, and the same tag gives the reason. The order is
worked out again from the settings each time and is never stored. A dendrogram is drawn for each clustered block,
unless its **Dendrograms** box is cleared.

**Swap axes** puts the genes on the other axis; brackets, strips and dendrograms follow.

```{figure} ../_static/screens/user-guide/cellgene-cluster.png
:class: screenshot
:width: 40%
:alt: The Cluster pop-over: Cluster genes Off or Within sections, Cluster groups Off or All, Order groups by cells, Linkage complete, Distance Pearson correlation, and the Dendrograms Genes and Groups check boxes.

The **Cluster ▾** pop-over.
```

```{figure} ../_static/screens/user-guide/cellgene-dendrogram.png
:class: screenshot
:alt: The plot with genes clustered within sections and groups clustered: a dendrogram beside the groups and above each section.

With **Cluster genes** on **Within sections** and **Cluster groups** on **All**, a dendrogram is drawn for each clustered block.
```

(cell-gene-box)=
## Box, Violin and Swarm

**Box** and **Violin** show how the values of the matrix spread, rather than the matrix itself. A box is Q1 to Q3 with a line at
the median and whiskers; a violin is the density of the values from their minimum to their maximum, with a thin inner box and a dot at
the median. They are drawn from the matrix the plot already holds, so switching between Dots, Heatmap, Box, Violin and Swarm asks the
server for nothing. Box, Violin and Swarm are drawn in 2D (the **3D** button is off in them, and a stored 3D is kept for when you go back).

**One box per** (**One violin per** in Violin) says what a box holds:

- **Gene, over groups** (the default): one box per gene, holding the gene's value in every group. All boxes and violins share one **Box color**. In a Swarm each point is a group, in the group's colour with the **Group legend**; untick **Values ▾ ▸ Group colors** for one colour.
- **Group, over genes**: one box per group, holding the group's value for every gene of a section; each box is in its group's colour (in a Swarm each point is a gene, in a colour of its own with the **Gene legend**; **Values ▾ ▸ Gene colors** picks the palette, and **Group color** gives the points their group's colour back), and a signature shown as one row has one value per group, so its boxes are single lines. With several sections the groups are repeated in a run for each.
- **Gene, over cells**: one box per gene in each group, holding the gene's value in the single cells of that group. The groups are the ticks and the genes of a section sit side by side in each, every gene in a colour of its own (the colour follows the gene's name, in the order of the genes in the plot, so adding a gene before it shifts later colours; **Values ▾ ▸ Gene colors** picks the palette) with a **Gene legend**. Choose **All cells (no groups)** under **Groups** for the earlier single box per gene over every cell shown, which a link from 0.9.0 still draws. A section shown as one row is its score per cell, by the method chosen under **Value** (Mean at first), whatever the genes' number, so a section over the genes a section draws can always be shown as one row here.
- **Group, over cells**: the genes are the ticks and the groups sit side by side in each, in the grouping's own colours, with the **Group legend** on by default. It needs **Groups** ("Choose Groups first." until then). A section shown as one row is its score per cell, by the method chosen under **Value** (Mean at first).

In both single-cell entries the server computes every box from all the cells of the group, exactly and with no sampling, and one reply serves both orientations and Box, Violin and Swarm, so switching between them asks nothing. No statistic applies: each cell's own value is drawn, so no statistic applies: the statistic control of **Value** is not drawn, its layer stays selectable, and with a section shown as one row the score method of those sections is chosen there (a button beside the layer: Mean, z-score mean, sum, control-adjusted, fraction of genes or % of total, each graded for every one-row section and the layer, with the reason beside one that cannot be computed, for example a sum with down genes; the button is not drawn while no section is shown as one row). The choice is stored with the plot and a change of it is one undo step. Genes shown one by one draw their own value. **Scale**'s 0 to 1 per group and **Cluster** are greyed, and so are **Scale**'s 0 to 1 per group and **Cluster**. **Scale** (None, 0 to 1 per gene, z-score per gene) costs no request: a gene's mean, spread and range over all its cells are pooled exactly from its groups. **Points: All values** is greyed; the outliers the server keeps are drawn, and a Swarm draws the cells themselves. The request asks first, or is refused with **Try anyway**, by its estimated seconds as every other plot does; more than 2,000 boxes (genes × groups that are on, `box_count`) is refused with ways out: show a section as one row, remove a section, or turn groups off. A swarm of single cells has its own limit, `box_points` (200,000 points sent in all). The browser asks for at most 100,000 points in all, shared by the boxes, so you meet the `box_points` refusal ("The swarms would hold up to N points … the limit is L. Ask for fewer points per box.") only if an administrator has set it below 100,000 or a script asks for more points per box; the way out is fewer points per box. More than a dozen boxes in one tick say so (**Many genes per group**, **Many groups per gene**) and name the other entry as the usual fix. A link made in 0.9.1 that uses these entries opens in an older version as Gene, over groups. An older version also draws a reference line that a 0.9.1 link has switched off, because it does not know the tick box.

**Swarm** draws every value as a point (the 100,000 points of a plot are shared by the groups that are ticked: {ref}`cell-gene-levels`), with a line at each swarm's median, for a few to a few thousand values you want to see one by one. In Gene, over groups a point is a group (in the group's colour) and in Group, over genes a gene (in the gene's colour: the colour follows the gene's name, as in Gene, over cells); in the two single-cell entries a point is a cell. **Plot options ▸ Swarms** has **Layout**, **Point size**, **Point opacity** and **Median line**. **Auto** draws a beeswarm, the points kept clear of each other, wherever the swarm holds at most 8,000 points and fits its slot at the point size, and otherwise draws jitter shaped by the density, so it reads as a point violin; the same values always give the same picture. A swarm drawn as jitter says why on its median's hover, and the **Jittered** tag counts them ("Too many cells for a swarm" or "Too crowded for a swarm": make the plot wider or the points smaller). **Jitter** draws every swarm as jitter and says nothing. A swarm of single cells draws a seeded random sample, at most 100,000 points in all shared by the swarms (smaller groups whole; drawing that many took 312 ms in software rendering, the pessimistic case, so a computer with a graphics card is quicker), and the **Sampled** notice says how many; the median lines, boxes and violins always use every cell. Hovering a point names the cell. Above the matrix limit the values are not loaded, so Swarm is not drawn there ("Swarm not drawn") and Box and Violin are. The CSV of a plot of single cells gains a `group` column and, for a swarm, `points drawn`.

**Past the matrix limit** (`matrix_values`, 400,000 values of groups × rows by default) Dots and Heatmap refuse the plot as too large, but Box and Violin draw it: the server computes each box from the groups' moments, one gene at a time, and sends only the boxes. The numbers are the ones the browser makes below the limit (the tier never changes them). In that tier a change of the statistic, the layer or **Scale** reads again (one request), **Cluster** is greyed ("Clustering needs the values per group."), and **Points: All values** is greyed ("The values are not loaded; outliers are drawn."). A box per gene is still bounded by the groups and by `genes_per_section`; a box per group holds as many genes as its section has, and is bounded by `box_values` (16,000,000 values of groups × rows) instead, as is the **0 to 1 per group** scale: over it the plot says "Each group's box would hold N values in all; the limit is L." with the ways out to show a section as one row or to remove one.

**Color** becomes **Value**: the statistic, layer and **Scale** are the ones Dots uses, and **Size** is hidden. **Swap axes** only turns the
boxes on their side. **Cluster** orders the genes and groups as in Dots.

Whiskers follow Tukey's rule by default: the lowest value at or above Q1 − 1.5 × IQR and the highest at or below Q3 + 1.5 × IQR, never inside
the box (the rule of matplotlib, seaborn and scanpy); values beyond are drawn as points. Quartiles are the usual linear quantiles, so they equal
numpy's and pandas'. Not every outlier is always drawn. A box of single cells, and a box the server computes past the matrix limit, draws at most its 20
lowest and its 20 highest values as outliers, and a plot draws at most 20,000 in all, the most extreme of each box first. The box, the
median and the whiskers still count every value, and the hover says how many outliers there are and how many are drawn. The status
strip then says **Outliers capped**, and an image of the plot has a line with the number that is not drawn. Groups or genes with no value are left out of a box and counted in its hover (`48 of 50 groups`).

**Values ▾** is the **Value axis** only: its **Min** and **Max** (a value outside is clipped by the axis, not removed from its box) and, for a Box, a **Log scale**. A log axis needs every value drawn to be above 0; when it is not (a z-score, or a gene that is 0 in a group) the box is greyed with the lowest value, the plot stays linear and your choice is kept for when the data allows. A Violin has none: its shape is a density in linear values. **Reference line**, in Box, Violin and Swarm, draws a dashed line at a value you type or set with its own slider over the axis as drawn; the tick box beside its title turns the line on and off. Unticking hides the line and keeps its value (the thumb is hollow and says "Off, at 0"), ticking draws it again there; dragging the thumb or typing a number ticks the box. To forget the value, empty the box, press ↺ or double-click the thumb: the next tick starts at 0 (or mid-axis when the axis has no 0). The slider's mark nearest 0 reads exactly 0. With no line the thumb is hollow and says "No line". The slider is vertical with **Swap axes**, and is not drawn at or below 0 on a log axis. **Print medians** writes each box's median beside the box. **Mean marker**, in **Plot options ▸ Boxes**, puts a diamond at each box's mean. The quartiles, whiskers and outliers of a Box are order statistics, so on a log axis they are exactly where they are on a linear one, and a Min at or below 0 is the data's on a log axis. In **Plot options**, **Boxes**
(**Violins**) holds **Whiskers** (**1.5 × IQR** or **Min to max**), **Points** (**Outliers**, **All values**, **None**), **Box width**, **Fill opacity**, **Box color**
(greyed under Group, over genes, where each box has its group's colour, and in a Swarm of Gene, over groups, where each point has its group's) and, in Violin, **Inner box**. **Value axis title** is in Axes, and **Group legend**
in Legend draws the groups' colours for Group, over genes and for the Swarm of Gene, over groups (in a Swarm of Group, over genes the **Gene legend** takes its place). Fields that do not apply are greyed with their reason: the colour bar, strips and totals are not drawn,
and **Gene labels** and **Group labels** act only on the axis the boxes stand on.

A click on a box, or on its label, does what the same click does in Dots: it focuses the gene, or offers **Open grouping** for a group. **Download CSV**
(Plot options ▸ Export) has one line per box: section, box, values, no value, min, lower whisker, q1, median, q3, upper whisker, max, mean, sd, outliers. Over cells, the box cell of a one-row section reads "Title · mean", so the file says what the numbers are.

## 3D

**3D** draws the matrix as bars standing on a floor of genes by groups, so a value can be read from its height as well
as its colour. It is a view, not a mode: the groups, sections, statistics, scaling, order and clustering stay as they
are, and pressing **3D** again returns to the 2D plot. Turning it on or off is one step of **Undo**.

- **Height** appears under **Size** while 3D is on. **Same as Color**, the default, draws the colour's numbers: its
  statistic, layer, threshold and scaling, so a z-score hangs bars below 0. Any other choice is a statistic of its own,
  picked as **Color** and **Size** are (a layer and the symbol button, with its threshold) and drawn unscaled. A height on a layer or
  threshold that Color and Size do not read reads each gene once more, and counts towards the limit of values. The
  choice is kept when 3D is off.
- **In dots**, the footprint of each bar is its Size: the bar's area grows with the value, as a dot's does. A heatmap's
  bars all have one footprint.
- **The hover** names the gene, the group and its cells, then Color, Size and Height.
- **Left out.** 3D does not draw dendrograms, colour strips, section brackets, totals or printed values; the status
  strip says so (**3D**). A missing value or a value of 0 has no bar. Above 60 genes or groups their labels are hidden
  and the hover names each bar.
- **Labels.** Gene and group names run outward from their tick: on the right of the scene a name starts at its tick,
  on the left it ends there, never centred over the bars. As the scene is turned they move to the edges nearer you,
  while it turns, with each axis's title beyond them. The height's values stand on the left-most vertical edge; the
  floor's value is left out there, since the gene and group names start at that corner. **Plot options ▸ Axes**
  applies in 3D too: unticking **Gene labels** or **Group labels** hides that axis's names and its title.
  **Plot options ▸ Axes** acts in 3D as in 2D: **Grid lines**, **Axis lines**, **Tick marks**, **Tick labels** (the gene, group and height values), **Axis titles**, **Zero lines** and **Ticks per axis** reach the three axes of the scene. A control the 3D bars cannot act on (strips, totals, section titles, the legend's layout, the dots' look) is greyed out with "Not drawn in 3D.". **Plot options ▸ 3D** has the rest, nine controls, each change one step of **Undo**. **Bar footprint** (0.5 to 1 of its cell) acts on the heatmap and is greyed out in dots, where the footprint shows Size; **Lighting** off draws flat bars; **Axis box** off leaves no grid, line or pane; **Height title** sets the height's title. The label controls:
  - **Label side**: **Auto** follows the camera; **Fixed** keeps the names on the edges they are on now.
  - **Label justification**: **Auto** runs each name outward; **Left**, **Right** or **Center** sets every name's alignment.
  - **Label rotation**: **Horizontal** (level on screen); **Along the axis** tilts the names with their edge as the scene
    turns (names lie end to end, so it suits a few short ones); **Across the axis** stands each name square to its
    edge, running out of the box, which keeps many names apart; **X vertical, Y horizontal** stands the names along the
    x axis upright (turned 90 degrees) and keeps those along the y axis level, whichever edges they are on and
    whatever the camera does (**Swap axes** swaps the data, not the axes, so the groups are then the upright names); **Angle** (**Label angle**) tilts them by a fixed angle, from -90 to 90
    degrees, clockwise.
  - **Label padding**: the gap in px between a name and its tick (4 by default).
- **The camera.** Turn, zoom and pan with the mouse. The view is kept with the plot (in links and panel sets) without a
  step of **Undo**; **Reset camera** in the plot's modebar (the strip of buttons at the top right of the plot) goes back to the default view.
- **Limit.** 3D draws at most 40,000 bars (genes × groups). Above that **3D** is greyed out and says why ("Use fewer
  genes or groups."); a plot saved in 3D that has grown past it is drawn in 2D, and the strip says **2D** with the
  reason.
- **Export.** PNG, JPEG and WEBP work as in 2D. SVG is greyed out in 3D: a 3D scene can only be saved as an image.
  **Download CSV** gains a Height column when Height is not **Same as Color**.

```{figure} ../_static/screens/user-guide/cellgene-3d.png
:class: screenshot
:alt: The plot in 3D: bars standing on a floor of genes by groups, coloured by the mean, with the gene and group names along the edges and a colour bar.

**3D**: the same matrix as bars, so a value can be read from its height as well as its colour.
```

## Color and Plot options

**Values ▾** holds what sets how the values read:

| Section | Controls |
|---|---|
| Color map | **Map**, a menu with a strip of every map (the same menu as the Cell and Gene Plot's; its button shows the map as drawn, low values left), **Reverse** with the direction it gives |
| Color range | A slider over **Min**, **Max** and **Center** (see below) (for a diverging scale; the slider moves more slowly towards its ends); the scaling's help line. Drag a thumb and the pop-over hides but the slider, so you can see the plot change; release restores it, one undo step, **Escape** cancels |
| Print values | **Print values in cells** (heatmap) |
| Dots size range | **Size min** and **Size max** (scanpy's `dot_min`, `dot_max`; see below). Size's threshold is in the list of Size's symbol button |
| Height (3D) | **Min** and **Max** of the bars' height |

By default the largest dot fills its cell: the spacing of the genes or of the groups, whichever is smaller, less a
2 px gap. The dots therefore grow and shrink with the panel and with the number of genes and groups. **Largest dot
(% of cell)** in Plot options draws it at a share of that, and **Smallest dot (px)** sets the smallest; Apply to other
plots and the session default carry both. When the size legend has too little room for dots that large, it draws its reference dots
smaller and says so under its title, for example "(legend scaled 1:3)". The smallest dot is 3 px. Dots are opaque unless
you lower **Dot opacity** in Plot options, and neither the dots nor the heatmap draw grid lines.

(cell-gene-size-legend-dots)=
**The size legend's dots.** Three fields of Plot options ▸ Legend, in Dots, set how the size legend shows its reference
dots; they act on every size legend of the plot (a one-row section with its own size has its own legend) and change no
dot of the plot.

- **Size legend dots**: how many, 2 to 10. Empty (the default) draws up to 5, as many as fit, and the empty box shows
  how many are drawn now. A number asks the legend column for room, taken from the other legends down to what they need
  (a colour bar stays readable); dots too large for that many lines are drawn smaller ("legend scaled 1:N"), and if the
  column is still too short, fewer are drawn, the smallest and largest kept.
- **Size legend spacing**: **Even in value** (the default: equal steps of the value), **Even in area** (equal steps of
  the dots' area, which the eye compares, so the dots look evenly spaced in size) or **Round values** (multiples of a
  round step such as 0.2, 0.4, 0.6; the number of dots is then near the one asked for, and the range's ends appear only
  when they are round themselves).
- **Size legend orientation**: **Vertical** (the default: a column, labels to the right) or **Horizontal** (a row, the
  smallest on the left, each label centred under its dot). A row takes less height, leaving more for a colour bar or a
  strip legend; dots too wide for the column are drawn smaller, then fewer, and **Space (% of width)** widens it.

The three are greyed with "Not drawn in 3D." in 3D and with "The size legend is off." when the size legend is off.

**Ranges.** Colour, size and, in 3D, height each have **Min** and **Max** boxes in one style (colour also has **Center**, with a slider of its own over the range of the values: hollow while it is automatic, greyed with a map that is not diverging).
A box that is not set says "auto" with the value the plot draws, such as "auto (0.12)", so it never looks empty; type a
number to fix it, or clear the box. The **↺** button beside each scale returns its boxes to auto in one undo step, and
**Reset** at the foot puts the whole pop-over back. Colour limits clip the colours. **Size min** and **Size max** are the
values of the size statistic at the smallest and largest dot, named by the statistic ("Size min (fraction of cells)"), since it
is not always a fraction. The height limits clip the bars: one taller than **Max** is drawn at **Max**, one shorter than
**Min** at **Min**, and a bar of 0 stays undrawn.

**Reset** puts all of these back to their defaults in one step.

**Plot options** holds the rest of the figure. It is the same pop-over as the Cell Count Plot's, with this plot's own
defaults and sections:

| Section | Controls |
|---|---|
| Presets | **Default** (the session default, or the built-in look), **Publication** (white, black text and lines, Arial 16), **Bare** (no grid, axis lines or legends), **Minimal** (Bare with the legends) |
| Text | **Font**, **Font size**, **Text color** (**Auto** follows the app theme), **Plot title**, **Title size** |
| Background | **Background** (**Auto** follows the app theme) |
| Axes | **Grid lines** (off by default in 2D, on in 3D; on the matrix only), **Grid color**, **Grid line width**, **Axis lines**, **Axis color**, **Axis line width**, **Tick marks**, **Tick labels**; in 3D also **Axis titles**, **Zero lines** and **Ticks per axis** (the height axis); **Gene labels**, **Group labels** |
| 3D (in 3D only) | **Label side**, **Label justification**, **Label rotation** (with **Label angle**) and **Label padding** of the gene and group names; **Bar footprint** (heatmap), **Lighting**, **Axis box**, **Height title** |
| Dots | **Dot outline color** and **Dot outline width** (a black 0.5 px ring by default; 0 draws none; heatmap cells have none); **Dot opacity**, a slider and a box from 0.1 to 1 (opaque by default), for the dots and the size legend's dots; **Largest dot (% of cell)**, a slider from 10 to 200 and a box that takes up to 1000 (a larger number is set to 1000; unset, the slider stands at 100 and the empty box says what is drawn: the dot fills its cell). Over 100, dots are larger than their cell and overlap their neighbours, and the matrix gets room at its edges so the outer dots are not cut; **Smallest dot (px)**, a slider and a box from 1 to 40 |
| Sections | **Gap between sections** (0 to 3 cells in steps of 0.25, any fraction is accepted; 0 by default, so sections sit side by side in dots and in a heatmap; in columns, or rows when the axes are swapped); **Show section titles** |
| Legend | **Space** (the legend column's share of the width; empty lets the figure decide), **Columns** and **Entries, at most** (20, or **All**) of the strip legends; **Color bar**, **Size legend**, **Strip legend**; **Smallest legend dot (px)** (4 by default: the size legend starts at the value whose dot first reaches this width, so its first entry is clearly visible; the dots in the plot keep their sizes); **Size legend dots**, **Size legend spacing** and **Size legend orientation** ({ref}`the size legend's dots <cell-gene-size-legend-dots>`); **Color bar title**, **Size legend title** |
| Totals | **Cells per group** (a bar along the group axis); **Color strips**: **Factors** (the default), **Group** or **None** |
| Margins | Room added on each side, in px, to the room the labels take |
| Export | **PNG**, **SVG** (not in 3D), **JPEG**, **WEBP**, **Copy** (the image to the clipboard, at its size on screen), **Copy at export size**; **Width** and **Height** (empty: the size on screen), **Use the size on screen**, **2x resolution**; **Download CSV** |
| Apply | **Apply to other Cell-Gene plots**; **Make this the session default**, **Back to built-in** |

Presets, Text, Legend, Export and the plot's own sections start open; the others unfold with a click, and each keeps its state
while the page is open. **Reset** under a section puts its fields back to their defaults. A strip legend with more
levels than **Entries, at most** lists the first ones and a last line "+ 12 more" (hover it to see the names it hides); one that does not fit its slot is
cut the same way, and two columns hold twice as many. With **All** the legend wraps into as many columns as **Columns** allows, and a tile that still cannot hold every line ends in "+ N more" whose hover says there is no room. In a short tile the colour bar keeps a readable minimum height (64 px), and a group legend that does not fit lists the entries that do, then "+ N more". **Apply to other Cell-Gene plots** gives every other Cell-Gene
Plot this plot's look (not its titles), after a question. A plot made from the panel chooser starts on the session
default and follows it until you change its look; see {doc}`plot-options`.

The colour scale is **Reds** by default. Under a z-score scaling the default is **RdBu**, centred at 0, so that
values above and below the mean read as opposite colours. A scale you pick yourself is kept, whatever the scaling.

The group axis carries a colour strip in the grouping's colours, one per factor (the colours of its **Colors** settings, {doc}`cell-grouping`; a colour changed there redraws the strips and their legend at once), in the order the strips' legend lists
them (left to right beside the groups, top to bottom below them when the axes are swapped); small groups get "small"
after their label. **Color strips** in Plot options chooses what the strips show: **Factors**, one strip per factor (the
default); **Group**, one band with each group in its own colour, the colour of its swatch in the group grid (a colour set
there shows here at once); or **None**, no colour strip (Cells per group and the other annotations stay). The strips'
legend follows what is drawn.
Where there is no room for every name, some gene or group names are left out, in the plot and in its image, while every row and
column is still drawn; an image with a larger **Width** or **Height** has room for more names. The hover always names the group,
the gene (or the section and its entry), each value with its statistic and layer, and the group's cells.

**Download CSV** (Plot options ▸ Export) gives the plotted values in long form, one row per group and row, with
one column per statistic and headers that name the statistic, its threshold where it has one, the layer and the
scaling ("Fraction of cells (> 1) · counts · not scaled"), so two thresholds stay two columns apart. With a one-row section,
**Color: genes combined by** and **Size: genes combined by** say how its genes were combined; the column header is the
statistic over the cells. The image buttons
beside it, **Copy** (the image to the clipboard) and the camera button in the plot's modebar save the figure as an image, with its brackets, strips, legends
and dendrograms. Where the plot does not show every cell, the image says so above the figure, in the plot's own words: "50 of 200 cells shown" and why.

## Waiting, asking first, refusals

The panel follows the cost tiers of every computation: up to a minute it computes a moment after you stop editing, up to
10 minutes it asks first, and beyond it refuses with the reason, with **Try anyway** where the server allows it. While it
computes, the plot shows that it is loading. What each notice says, **Try anyway**, **Don't ask again for this
panel** and the buttons that fix a refusal are explained in {doc}`long-computations`. The sentences particular to this plot:

```{figure} ../_static/screens/user-guide/cellgene-refused.png
:class: screenshot
:alt: The notice of a Cell-Gene Plot whose matrix is over its limit: "19 groups × 22,000 genes = 418,000 cells of the matrix; the limit is 400,000. Remove a section or use fewer groups." with the buttons Show First 2,000 genes as one row and Remove First 2,000 genes.

A matrix over its limit: the notice names the cells of the matrix and the limit, and offers the ways out that would draw the plot.
```

| State | What the plot says |
|---|---|
| Asks first | "Reading 200 genes over 95.6M cells: up to about 6 minutes (10.5 billion stored values)." |
| Refused, layout | "logged_counts is stored by cell (CSR), so 200 genes mean reading the whole matrix: …" A copy of the layer stored by gene (CSC) makes this fast: see {doc}`../data/preparing-a-store` |
| Too large | "28 groups × 15,000 genes = 420,000 cells of the matrix; the limit is 400,000. Remove a section or use fewer groups." The ways out: **Show <section> as one row**, **Remove <section>**, **Open grouping** |
| Too many values | "12 groups × 40,000 values per group = 480,000 values; the limit is 400,000. Color and Size read different layers, so each gene is read twice." |
| One cell per group | "One cell per group: fraction of cells is 0 or 1.", with **Show as Heatmap** |

When Color and Size read different layers, or one layer at two thresholds, each gene is read twice: the request
still goes out once, the notices say so ("Reading 40 genes on 2 layers"), the estimate and the progress count both
reads, and reading takes about twice as long. Switching back and forth costs nothing once both are held.

The estimate counts the stored values to read, which the store's index gives before anything is read; time left is
taken from the values read, not from the genes done, because one well-expressed gene can hold a hundred times the
values of a sparse one. The estimate is an upper bound: measured on a 95.6-million-cell dataset stored by gene, 200
well-expressed genes read 10.5 billion stored values in about 3 minutes, against an estimate of about 6.

| Limit | Value |
|---|---|
| Cells of the matrix (groups × rows) | 400,000 |
| Values the server gathers (groups × each gene once per layer and threshold) | 400,000 |
| Genes per section | 2,000 |
| Groups | 2,000 (the grouping's limit) |
| Boxes of single cells (genes × groups that are on), `box_count` | 2,000 |
| Single cells sent for swarms, `box_points` | 200,000 (the plot asks for at most 100,000) |
| Values of a box over groups (groups × rows), `box_values` | 16,000,000 |
| Rows clustered per block | 2,000 |

(per-cell-views)=
## One row per cell

There is no separate mode for one row per cell. Two recipes give it:

1. **One group per cell.** In a Cell Grouping, **Add factor ▾** → **Column…** → obs → the cell-name column (the last one in the list). Each cell shown is a group, as long
   as at most 2,000 cells are shown: choose a subset of up to 2,000 cells first (the badge in the dataset bar,
   {doc}`subsets`). Use the grouping as **Groups**. With one cell per group, fraction of cells is 0 or 1, so the panel
   offers **Show as Heatmap**: a heatmap of single cells. The matrix limit then allows 200 genes at 2,000 cells.
2. **An ordered strip at any size.** Bin a numeric value finely: in a Cell Grouping, **Add factor ▾** → **Column…**
   → `pseudotime`, then **Method** Equal count and **Bins** 200. Each group is a slice of 1/200 of the cells, in
   pseudotime order, at any dataset size; leave **Cluster groups** off to keep that order. Up to 2,000 genes fit beside
   200 groups. Many tied values merge edges ("200 bins asked, 180 made"), which the card states.

(scanpy-differences)=
## Differences from scanpy

**What is equal.** For the same matrix and the same groups, the numbers of the plot are scanpy's: the CSV of a
Cell-Gene Plot equals `sc.pl.DotPlot`'s `dot_color_df` and `dot_size_df`, and `sc.pl.MatrixPlot`'s `values_df`, within
one part in a billion. This is tested against scanpy 1.12 through the plot's own **Download CSV**, on X, on a log layer
and on a counts layer, with groups from obs columns and from equal-width bins, with an expression cutoff of 0 and 0.5,
with `mean_only_expressed` off and on, and with `standard_scale` none, `var` and `group`, as dots and as a heatmap.

How scanpy's options map onto the plot:

| scanpy | Here |
|---|---|
| `dot_color_df` (`mean_only_expressed=False`) | **Color**: Mean. The cutoff does not enter, in either |
| `dot_color_df` with `mean_only_expressed=True`, `expression_cutoff=t` | **Color**: Mean of expressing cells, threshold `t` |
| `dot_size_df` with `expression_cutoff=t` | **Size**: fraction of cells, threshold `t` (a value counts when it is above `t`, as in scanpy) |
| `layer` | The layer of **Color**; **Size** can read another |
| `standard_scale='var'` | **Scale**: 0 to 1 per gene |
| `standard_scale='group'` (`'obs'` in a heatmap) | **Scale**: 0 to 1 per group |
| `var_names` as a list, or as a mapping of titles to lists (`var_group_positions`, `var_group_labels`) | One section per list, its title drawn as a bracket |
| `groupby`, one key or several | **Groups**: an obs column, or a grouping whose factors are the keys |
| `categories_order` | The level order in the grouping (tick and drag levels) |
| `num_categories` | Equal-width bins of a grouping's factor (see below) |
| `cmap`, `vmin`, `vmax`, `vcenter` | **Map**, **Min**, **Max**, **Center** |
| `dot_min`, `dot_max`, `smallest_dot`, `largest_dot` | **Size min**, **Size max**, **Smallest dot**; the largest dot is a share of its cell (**Largest dot**) rather than a size in px |
| `swap_axes` | **Swap axes** |
| `add_totals` | **Cells per group** and **Order groups by cells** |
| `dendrogram`, `add_dendrogram` (`sc.tl.dendrogram`'s defaults) | **Cluster ▾** and **Dendrograms**: complete linkage and Pearson correlation by default (see below for the input) |
| `title`, `colorbar_title`, `size_title`; `legend(show_size_legend, show_colorbar)` | **Plot title**, **Color bar title**, **Size legend title**; **Size legend**, **Color bar** |
| `show_gene_labels` (heatmap) | **Gene labels**; labels also thin out when they would overlap |
| Values printed in the cells (`matrixplot`) | **Print values in cells** |
| A heatmap with one row per cell | No mode: see {ref}`per-cell-views` |
| `dot_color_df`, `dot_size_df` as your own matrices | Not available: Color and Size each pick a statistic and a layer |
| `var_group_rotation`, `log`, `norm`, `size_exponent`, `color_on`, `dot_edge_color`, `grid`, `gene_symbols` | Not available |

Two differences of notation, not of value: **Color** and **Size** each have their own threshold where scanpy has one
`expression_cutoff` for both, and the CSV gives the colour statistic as computed and, when a scaling is on, also as
displayed.

**The intended differences.** Each is deliberate, and each is tested.

1. **Fraction of cells is the same number as scanpy's.** scanpy's `dot_size_df` is a fraction from 0 to 1, and so is Fraction of cells here (`c⁺`), so a CSV value is scanpy's. A link made when it ran from 0 to 100 opens on the new scale with its size and colour ranges reset to auto.
2. **Bins of a numeric column (`num_categories`).** Equal-width bins here include their lower edge, `[a, b)`, the last
   bin both edges. scanpy bins with `pandas.cut`, whose bins include their upper edge, `(a, b]`. A cell exactly on an
   inner edge is therefore in the upper bin here and in the lower one in scanpy. On a column whose values sit on round
   numbers, such as a pseudotime in steps, that can move a tenth of the cells or more; on continuous values it moves
   almost none. pandas also widens its lowest edge by 0.1% of the range, which moves no cell.
3. **`use_raw`.** scanpy reads `.raw` by default when the AnnData has one. AnnZarro never offers `raw` as a layer (the
   Structure tab marks it "not shown in plots", and a grouping that lists `raw` among its layers still does not get
   it). The same figure needs the same matrix: call scanpy with `use_raw=False` and the layer chosen here, or store the
   matrix you want as a layer.
4. **A group with no expressing cell.** Mean of expressing cells is then 0, the number scanpy writes. The hover says
   "no expressing cells", and so does the CSV's **Note** column, so that 0 is not read as a measured mean. A measured 0,
   such as a mean of 0, carries no note.
5. **A layer with negative values.** fraction of cells and mean of expressing cells are not computed on a layer with
   negative values, such as a scaled X: the dots are drawn at one size, the plot says "Fraction of cells is not available
   on X: X has negative values. Choose a layer.", and the CSV has no size column. scanpy computes the share above the
   cutoff on any matrix. The mean on such a layer still equals scanpy's.
6. **A constant gene under scaling.** 0 to 1 per gene gives 0 for a constant gene, as scanpy does, never NaN. The two
   z-score scalings, which scanpy does not have, also give 0. SDs are population SDs (ddof 0), groups with no value are
   skipped, and nothing is clipped.
7. **The dendrogram's input.** The method is `sc.tl.dendrogram`'s by default, complete linkage on Pearson correlation,
   and on the same matrix the order is scipy's leaf order, for groups and for genes alike. The input differs:
   `sc.tl.dendrogram` clusters the groups on their mean of a representation, `X_pca` by default, which involves every
   gene; here groups and genes are clustered on the colour values as displayed, after scaling. So the order depends on
   the genes shown and on the scaling: 0 to 1 per gene can reorder the groups, while 0 to 1 per group cannot (a linear
   change of one group's values leaves its correlations as they were). A constant gene, or one with fewer than two
   values in common with another, cannot be correlated: it is not clustered, is drawn last in its block, and the panel
   counts it. **Cluster ▾** says "on the values as displayed".

Values that are not finite (NaN, infinity) are left out per gene and cell, so a group's mean is over its cells with a
value, and a group with no value for a gene has no statistic, not 0.
