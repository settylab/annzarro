(cell-count-plot)=
# Cell Count Plot

The **Cell Count Plot** counts cells: how many fall in each category, bin, rectangle or overlap of sets, or what a
value averages to in each. One panel has nine modes: bar, histogram, pie, 2D histogram, heatmap, density, 2D density,
Venn and UpSet.

Every count is made on the server over every cell shown, and the browser receives only the counts, so the same plot
works at 100 thousand and at 100 million cells, with no large-plot mode of its own.

## Make a plot

1. Add a **Cell Count Plot** panel. It says "Choose X to count cells."
2. **Mode**: what to draw. The list groups the modes: *Counts* (**Bar**, **Histogram**, **Pie**), *Two inputs* (**2D
   histogram**, **Heatmap**), *Smoothed* (**Density**, **2D density**) and *Sets* (**Venn**, **UpSet**).
3. **X** (and **Y** in the two-input modes): any per-cell source a Cell Plot takes, with the same selects. The first
   select lists **obs**, **obsm**, **obsp** and **layer**. Under **layer** the item list has the focused gene (following
   the focus, with the lock), the gene the input keeps and the last five you picked, then **Gene signatures**, **Gene tables** and **Cell groupings**, each ending with its
   **New …** entry. A signature or gene table shows one aggregation button after it, its score method (the z-score
   mean unless you change it); a gene and a grouping have none, and the layer select of a grouping is disabled. The **Search genes
   and sets** field beside the list finds any gene by part of its name; the gene you pick is kept as a named gene (its lock is greyed out: only **Focused gene** locks) until you choose
   **Focused gene** again.
4. Optionally **Color by**, a further input that divides each bar, curve or slice.

| Control | What it does |
|---|---|
| **Mode** | The kind of plot (below) |
| **X**, **Y** (**Slices** in a pie) | The inputs. A numeric input shows its bins on one line, "Bins: equal width · 50 · auto range", which opens the binning control in a pop-over; a categorical one offers **Choose levels**, also in a pop-over. A pie whose slices are a grouping adds **Rings ▾** after **Choose levels ▾**, to draw its factors as rings and to choose and order them ({ref}`Pie <count-pie>`) |
| **Color by** | Divides each bar, curve or slice by a further input: **Stacked**, **Side by side** or **Filled** (each bar filled to 1, so the bars show fractions within each X); a histogram has **Overlaid** (each level's bars translucent, over the others) instead of **Side by side**, which is greyed out there because bins of a number cannot sit side by side (pointing at it says so) |
| **Height** (bar, histogram), **Color** (2D histogram, heatmap, UpSet) | What the bars or rectangles show (below) |
| **Labels** | Printed on bars, cells, slices and regions: **None**, **Count**, **Fraction** or **Statistic** |
| **Sort by height**, **Reverse**, **Horizontal**, **Log count axis**, **Hole** | Order and orientation of bars, a logarithmic count axis (bar, histogram), and a pie drawn with a hole in the middle. Each is shown only in the modes that have it |
| **Smoothing**, **Scale curves by level size**, and for a 2D density **Density as opacity**, **Isolines**, **Filled isolines** | The density modes' own row, with the bandwidth and range notes under it |
| **Fade by its fraction** | Under the most frequent level's factor, in a 2D histogram or heatmap |
| **Save as grouping** | On the toolbar: turns the plot's bars into a {doc}`cell-grouping` |
| **3D** | On the toolbar, after **Save as grouping**: draws the plot as bars on a grid (below); shown only where the mode has bars to draw (hidden elsewhere), and greyed out with its reason above the bar limit |
| **Values ▾** | On the toolbar, where the plot has a colour scale, colours levels, or is a 2D density (below) |
| **Undo** | Undoes the last change |
| **Plot Options** | On the toolbar, last: the look of the figure, its export and **Download CSV** (below) |

**Plot Options** opens a pop-over over the plot, the same as the Cell-Gene Plot's, with this plot's own defaults. It
leaves the panel's layout as it is and closes with its button, its **×**, Escape or a click outside it.

| Section | Controls |
|---|---|
| Presets | **Default** (the session default, or the built-in look), **Publication** (white, black text and lines, Arial 16, no grid), **Bare** (no grid, axis lines or legend), **Minimal** (Bare with the legend) |
| Text | **Font**, **Font size**, **Text color**, **Plot title**, **Title size** |
| Background | **Background** |
| Axes | **Grid lines** (on by default), **Grid color**, **Grid line width**, **Axis lines**, **Axis color**, **Axis line width**, **Tick marks**, **Axis titles**, **Tick labels**, **Zero lines**, **Ticks per axis** (the count axis; a category axis keeps one tick per level). They act in 3D too, on the scene's three axes (the height axis for **Zero lines** and **Ticks per axis**). A control the plot cannot act on is greyed out with its reason: "This plot has no axes." (a pie, a Venn), "This plot has no legend.", "Not drawn in 3D." |
| Pie | A pie only: **Hole size** (the share of the radius the hole takes, 50 % by default, greyed out with "Turn on Hole." until **Hole** is on), **Ring widths** (each ring this many times as wide as the ring inside it, 1 by default; greyed out with "This pie has one ring." outside rings), **Gap before the groups ring** (3 % of the radius by default, 0 for none; greyed out with "This pie has no groups ring." without one) |
| Legend | **Show legend**, **Title**, **Position** (right, bottom, top or left), **Space** (at most this share of the width for a legend beside the plot; longer labels are cut short, with the full name in hover), **Column gap**, **Columns**, **Entries, at most** (25, or **All**); for a pie of rings, **Ring legends** |
| Margins | Room added on each side, in px |
| Export | **PNG**, **SVG**, **JPEG**, **WEBP**, **Copy** (the image to the clipboard, at its size on screen), **Copy at export size**; **Width** and **Height** (empty: the size on screen), **Use the size on screen**, **2x resolution**; **Download CSV**, the plotted table |
| Apply | **Apply to other Cell Count plots**; **Make this the session default**, **Back to built-in** |

```{figure} ../_static/screens/user-guide/count-pie-options.png
:class: screenshot
:width: 30%
:alt: Plot Options of a pie of cell types with the Text, Background and Axes sections folded and the Pie section open: Hole size and Ring widths and Gap before the groups ring greyed out, Smallest slice 0.5, and Most slices empty.

The Pie section of Plot Options: **Smallest slice** and **Most slices** set which thin slices are drawn together.
```

A legend with more levels than **Entries, at most** lists the first ones and a last line "+ 3 more"; hover that line to see the names it hides, and a click on it does nothing. Every level is still
drawn, and a click on an entry still hides its bars. A pie's slices listed this way are not hidden by a click, and nor are the entries of a pie of rings. With **All** ticked the legend is the figure's own and lists every level; a pie's slices are then hidden by a click. In a pie of rings the number applies to each ring's section on its own, and the headings are not counted.

**Pop-overs.** **Choose levels**, the binning line and **Values ▾** open small windows over the plot. They never change the
size of the panel or move the plot, and a change in one applies at once, as one undo step. **Escape**, a click outside or
the **×** closes them, and **Escape** puts the focus back on the button that opened it. Only one is open at a time.

**Values.** **Values ▾** is named and laid out as the Cell-Gene Plot's. It holds the colour scale and palette and the density range; the Cell points'
size and opacity are in Plot Options, under **Points**. It shows when a colour scale or a palette applies: a 2D histogram, a 2D density, a heatmap's number, an UpSet
coloured by Count, a fraction or a statistic, and any plot with a Color by. It has up to three sections:

- **Color map**: **Map** (Viridis by default), the same menu as the Cell and Gene Plot's, with a strip for every map; its button shows the map as drawn, low values on the left.
  **Reverse** says which way it runs. A z-score shows RdBu, reversed, as the plot draws it, until you choose a map. See {doc}`colour-scales`.
- **Color range**: **Min**, **Max** and **Center** of the scale (Center has no effect while both Min and Max are set). Each range has a slider over its **Min** and **Max** boxes; it moves
  more slowly towards its ends, and while you drag it the pop-over steps aside so you can see the plot (**Escape** puts it back). A box that is not set says "auto" with the value the plot
  draws, such as "auto (412)"; type a number to fix it, or clear the box. The **↺** button beside the boxes returns **Min**, **Max** and **Center** to auto in one undo step.
  A 2D histogram with a Color by has no scale, only the palette, and **Max** is then the cell count that gets the full colour of every level. For a 2D density the boxes are the **Density range** (below).
- **Level palette**, for a Color by's levels: the palettes are listed as strips of colours, with the number of colours at the right and the colour-blind-checked colours underlined, and chips
  beside it show the colours the levels are drawn in.

**Reset** returns them all to the defaults. In a heatmap or a 2D histogram, a help line at the foot of **Values ▾** points to **Labels** (the numbers printed in the cells); its link closes the pop-over and
moves focus to **Labels** in the plot's controls. The choice of a map is explained in {ref}`choosing-colours`.

```{figure} ../_static/screens/user-guide/count-display.png
:class: screenshot
:width: 35%
:alt: The Values pop-over of a 2D histogram: a Color map section with Map Viridis and Reverse, and a Color range section with Min, Max and Center boxes that read the values drawn, and Reset.

**Values ▾** of a 2D histogram: the colour map and its range. An unset box says what the plot draws.
```

**Colours.** The bars, slices and curves of a **Color by** input are in the colours of its levels: a column's stored
colours when it has them, else the app's group colours; for a {doc}`cell-grouping`, the grouping's own colours of its
groups, so a bar is the colour of the group's swatch (see Colours in {doc}`cell-grouping`).

Switching mode keeps every input: those the new mode uses stay in place, and the others are kept for when you switch
back, listed in one muted line, "Kept for other modes: Y obsm X_umap 1 · Sets: in Table 1, in Table 2".

## Modes

```{figure} ../_static/screens/user-guide/count-modes.png
:class: screenshot
:alt: The nine modes of the Cell Count Plot as a three by three grid, each on the bone marrow store: a stacked bar of cell types by age, a histogram of total counts by age, a pie of age, a 2D histogram of total counts against genes, a heatmap of cell type by age, a density of total counts by age, a 2D density, a Venn of three sets and an UpSet of four sets.

The nine modes, left to right and top to bottom: **Bar**, **Histogram**, **Pie**, **2D histogram**, **Heatmap**, **Density**, **2D density**, **Venn** and **UpSet**.
```

| Mode | Inputs | Counts | Drawn as |
|---|---|---|---|
| **Bar** | X (categorical or binned), Color by | Cells per level, and per level of Color by | Bars, vertical or horizontal |
| **Histogram** | X numeric, Color by | As bar, 50 equal-width bins by default | Bars at their bins' values (or evenly, for log and other bins), without gaps, in the number's order; stacked, overlaid or filled |
| **Pie** | Slices (categorical or binned) | Cells per level; a slice under 0.5% of the pie (**Smallest slice** in Plot Options) is drawn together with the other thin ones, and **Most slices** can cap the count; a number is 10 equal-width bins by default | A pie, a pie with a hole, or a pie of several rings (details under {ref}`Pie <count-pie>`) |
| **2D histogram** | X and Y numeric, Color by up to 8 levels | Cells per pair of bins, 100 × 100 by default, per level of Color by | Rectangles; with Color by, one layer per level |
| **Heatmap** | X and Y (categorical or binned) | Cells per pair of levels | Rectangles, with values printed if asked |
| **Density** | X numeric, Color by | 512 bins per level of Color by, smoothed in the browser | Curves |
| **2D density** | X and Y numeric, Color by up to 8 levels | 256 × 256 bins per level, smoothed | Filled isolines (the default), isolines, a density as opacity, or any mix |
| **Venn** | 2 or 3 sets | Cells in every region | Circles with counts and fractions, optionally with areas to scale |
| **UpSet** | 2 to 16 sets | Cells in every exclusive intersection, and each set's size | Intersection bars over a matrix of dots, with set-size bars |

(count-pie)=
**Pie.** Printed numbers sit at one distance from the centre, the middle of the pie's band (three quarters of the radius in a full pie, the middle of the ring with a hole), so turning **Hole** on moves none of them at its default size; a slice under 3% of the cells shows its number in its hover only.
**Names** prints each slice's category or bin name on it, above the number when both are shown (with **Labels** set to None, the names alone); a name longer than 18 characters is cut on the slice and whole in the hover.
Slices that are categories take their level colours and are listed in the legend, which follows **Plot Options** (**Show legend**, position, columns and the entry cap).
Slices that are bins of a number are coloured by the bin's value on the colour map of **Values ▾** (the bin's centre, or its order when the bins are drawn evenly: log, equal-count and manual bins), with a colour bar in place of the legend and **Min**, **Max** and **Center** boxes;
**Slice colors** in **Values ▾** changes this to the level palette, which brings the legend back.

**A pie of rings.** When the slices are a {doc}`cell-grouping` of two factors or more, **Rings ▾**, after **Choose levels ▾**, opens the one menu of rings. Its three presets are **Groups only** (the pie it always was), **All factors** (one ring for each factor, the first factor in the middle, each next ring cutting every slice of the ring inside it by its own levels) and **All factors, then groups** (the grouping's groups as a last ring outside the factor rings, in the groups' own colours and names, set off by a thin empty band, **Gap before the groups ring**). The preset that matches the list is pressed. Below them each factor is a row: untick it to leave it out (the groups it joins are summed), move it inward or outward with its arrows (or **Alt+Up** and **Alt+Down** on the row) to change which is the core, and tick **Groups, outermost** for the groups ring. Ticking a factor from **Groups only** gives that ring with the groups outside it; unticking the last factor gives **Groups only** again, and the last ring of all cannot be unticked. Every ring adds up to the same cells, so a slice's arc lies inside its parent's.
A grouping of one factor draws the pie it always did, and **Rings ▾** is greyed out with that reason. The **Ring pie** button in the grouping's own panel opens this plot for it ({doc}`cell-grouping`).

- **Order.** Each ring follows its factor's own order in the grouping ("Order: by factor" in the strip), because rings nested in each other cannot follow the grouping's order of its groups. The groups ring is the exception: inside each parent its groups keep the grouping's order. **Sort by height** and **Reverse** act inside every parent, in every ring.
- **The largest, for each parent.** A slice draws together the children under **Smallest slice** (a share of the whole pie, in every ring, since the angle on screen is what matters) into one grey "other (3 levels)", which is not cut further and runs through the rings outside it; **Most slices**, when set, caps the children of each slice. A ring whose factor is binned merges runs of thin bins where they are and collects none. The small group of a grouping, the plot's own other and the cells with no value are grey slices of the same width in every ring, named once, on the outermost.
- **Labels.** **Labels** and **Names** print on every ring, in the middle of its band, and a slice prints them only when its arc is long enough, the inner rings needing a larger share than the outer ones; the rest is in the hover. A thin band prints the name, or the number, on one line. The groups ring prints names only where it repeats the ring inside it, since the number would be the same twice. The hover names each ring's level, then the cells, the fraction, and from the second ring the fraction of the slice it cuts.
- **Colours.** Each ring takes its factor's colours from the grouping, so "treated" is one colour under every cell type, and the legend lists each factor's levels under its name. A later factor of a grouping continues the default colours of the earlier ones (chosen when it was added, see {doc}`cell-grouping`), so neighbouring rings do not share them; a grouping made before keeps its colours, and two such rings can show the same default colours until a palette is set on one factor. **Slice colors** in **Values ▾** says where the colours come from, and **Level palette** is greyed out with the reason.
- **Legend.** One section for each ring, headed by the factor, then the groups, headed by the grouping. **Ring legends** in **Plot Options** off keeps only the outermost ring's entries, without a heading. The entries are not hidden by a click: **Choose levels** hides groups.
- **Widths.** **Ring widths** and **Hole size** in **Plot Options** set the radii; **Hole** turns the hole on for every ring, and for a single pie too.
- **Reading it.** More than three rings read well only for factors with few levels, and the angles of the outer rings are harder to compare than bars. The same two-factor composition reads more exactly as a stacked or filled bar with **Color by**, or as a heatmap of fractions.
- **Download CSV** has one row for each slice of the outermost ring and a column for each ring, headed by its factor (the groups ring's by the grouping), then the cells, the fraction and the statistic; a collected slice or a whole-width slice has its name in the first column it exists in.
- **Apply to other Cell Count plots** carries the look (hole size, ring widths, the gap, ring legends) and not the choice of rings, which is the plot's data.

**Bar or Histogram follows X.** Choosing a number as **X** makes a Bar a **Histogram**; **Bar** stays in the list and
draws the number's bins as categories (chosen for a number, it is kept). With a categorical X, **Histogram** is greyed out
in the **Mode** list, and pointing at it says "Histogram needs a numeric axis." Categories chosen while a Histogram is shown
make it a Bar. Each switch is said once beside **Mode**, and **Undo** takes it back with the change of X. A link saved as a
Histogram of categories opens as a Bar, with "Histogram needs a numeric axis, so this plot is drawn as Bar."

An input the mode cannot use stays selected and the plot says what is missing, with a way out: "Density needs a
numeric X. cell_type is categorical." with **Show as Bar**; "Venn shows 2 or 3 sets." with **Show as UpSet**.

## Bins and ranges

A numeric input is binned by the same editor as a grouping's factor ({ref}`grouping-bins`), in a compact line that
opens in a pop-over: the same rows, words and keys. Like a factor's, it draws the distribution of the values with the bin
edges on it, lets you drag the lines of manual thresholds (or move one with the arrow keys, 10 times as far with
**Shift**; each move is one undo step), and lists each bin with its cells below the chart. The list is for reading: a
plot's bins have no names or colours of their own, so to name or colour bins, make a grouping of them
({ref}`Save as grouping <count-save-as-grouping>`). The distribution is fetched when you open the pop-over, from the cells
of the plot's own input alone, so opening it does not count the plot again.

What differs is what suits a plot. The defaults are 50 equal-width bins in a histogram and 100 × 100 in a 2D histogram,
the limits are 2,000 bins in one dimension and 512 per axis in two, checked where you type ("Enter a whole number
from 2 to 2,000."), and the edges come from the cells of the cell subset (a grouping's come from all cells).

```{figure} ../_static/screens/user-guide/count-bins.png
:class: screenshot
:width: 80%
:alt: The bins line of a histogram, "Bins: equal width · 12 · auto range" (1), and the binning pop-over it opens (2): the method, the number of bins, Zero as its own bin, Edges from, the Range, Bins drawn Evenly or At their values, and Freeze thresholds.

The bins line (1), set here to 12 bins, and the pop-over it opens (2): the binning control, as a grouping's factor has it, with the cell count's own **Bins drawn** switch.
```

**Zero as its own bin.** When you choose a column or a gene for an input of a histogram, 2D histogram, pie or heat map
and at least a quarter of its values are exactly 0 (and none is below 0), the plot turns **Zero as its own bin** on for
you, as a new grouping factor does, as one undo step called "zero as its own bin of depth". Untick it and it stays off:
a plot opened from a link, a session or a panel set, a reload and an undo never decide it again. The check is offered
for every input without a negative value, and not at all for one with a negative value.

**Values outside a range.** Once an input has a **Range** (one side or both), **Values outside** says what happens to
the cells outside it, with how many they are:

- **In the end bins** counts the cells below the range in the first bin and those above it in the last, labelled "<" and
  "≥" the edge. Setting a range on an input that had none chooses this, so that typing a range never quietly removes
  cells.
- **Left out** does not count them, so the tails of a histogram are cut: the strip below the plot says how many cells
  were left out and names the input, "outside the range of depth".

A plot saved before this choice existed, with a range and no choice, keeps leaving the cells out: the pop-over opens with
**Left out** selected and says how many, and a plot is never redrawn by opening it. (A grouping always puts such cells
into its end bins, because every cell must be in a group that its other panels can use. An older version opening a plot
saved with **In the end bins** leaves the cells out and says so in its strip.)

**Why a cell is not counted.** The line under the plot says how many cells are counted of those shown, and its **details** list every cell
that is not, one cause for each cell and each input, largest first, so the rows add up to the cells not counted:

- **in no group of 'Grouping 1'** for an input that is a grouping: the cells the grouping itself leaves out. Under that row the
  details give the grouping's own reasons, as its panel says them ("1,100 are in no ticked level of cell_type", "3 small groups
  (under 10 cells) are hidden: 104 cells"). Those lines are about the cells shown in that grouping, so they may add up to more
  than the row. **Open grouping** on that row opens the grouping, where the way out is;
- **without a value for depth** (no bin for a number, or a missing value under **Leave out**);
- **at or below 0, with no log-spaced bin of depth**, **outside the range of depth** and **in levels of cell_type left out**;
- **groups of a grouping turned off**.

A cell lost on two inputs is counted under the first (X, then Y, then Color by). A count nothing explains is shown as "no reason
given", never as a choice you made.

**At or below 0 on log-spaced bins.** A log scale has no place for 0 or a negative value, so under **Log-spaced** the zero bin
is **At or below 0 as its own bin**: one bin for everything at or below 0, labelled "depth ≤ 0", offered for a column with negative
values too. Choosing log-spaced bins turns it on by itself, in the same undo step ("log-spaced bins of depth, with a bin for values
at or below 0"), when the column has such cells; untick it and the cells have no bin again, which the pop-over and the line under
the plot say.

**Make a grouping of these bins.** Under the bins, **Names and order** has **Make a grouping of these bins…**: a Cell Grouping
of this one input, with the bins the plot shows, opens beside the plot with its group list ready, to rename, recolour or reorder
the bins or to use them in other panels. The plot stays as it is, because an axis that became a grouping would no longer be a
histogram; the message offers **Use it for X** when you want the switch (one undo step, and the plot becomes a bar chart or a
heat map). It differs from **Save as grouping**, which takes every input the plot draws, makes one group for each bar, slice or
rectangle and asks first; this takes one input and asks nothing. An input with more than 1,000 bins says why it cannot, and
when the range leaves cells out, the section says they are in the grouping's end bins.

**Cells with no value.** A cell without a value for an input has no bin, so it is not counted: the pop-over says how
many ("312 cells have no value for depth and are not counted.") and the strip below the plot says it too. On
log-spaced bins, cells at or below 0 are not cells without a value: the strip counts them apart, "at or below 0, with
no log-spaced bin of depth", and the pop-over says to turn on **Zero as its own bin** to keep them.

**Bins drawn.** In a histogram and a 2D histogram the binning control has a **Bins drawn** switch for each axis:
**Evenly** draws every bin at the same width, whatever its range, with the ticks at the borders between bins labelled
with the edge values (about twelve labels at most, thinned when there are more bins); **At their values** places each
bin where its values lie, so a wide bin is a wide rectangle. Log, equal-count and manual bins start on Evenly, since
at their values they crowd at one end; equal-width bins start on At their values, where both look the same. Hovering a
bin names its real range ("depth 1.2 to 3.9"), and the zero bin is a slot of its own labelled 0. The switch changes
only how the plot is drawn: the counts, the colour bar, the CSV and **Save as grouping** are
the same either way. Pressing **Escape** in the binning control closes it. A density is always drawn at its values.

**Choose levels** on a categorical input keeps the levels you tick and either counts the others as one level (**Count as 'Other'**) or leaves them
out (**Leave out**). The input remembers every tick and untick you make, and **New levels** at the end of the list says what a level the data gains
later does (a column that has a new category, a grouping that gains a group, another dataset). **Start ticked** (the default): it is drawn, and
only the levels you unticked are counted as one or left out. **Start unticked**: it stays out until you tick it, so the input is a fixed list; the
link reads **Choose levels (fixed list) ▾**, and the list pins "Fixed list: new levels start unticked", or how many levels of this input are not
ticked. Changing the mode does not change what is drawn: the levels you never touched keep the state they have at that moment. Say you untick A and
B, change to **Start unticked**, tick B, and change back: A stays unticked, B and the rest are drawn, and a level added afterwards is drawn.

Levels you ticked or unticked that the data does not have now (another dataset, a category that is gone) stay in the remembered choice and apply
again if they return. The pop-over lists them under their state ("ticked, not in this dataset" or "unticked, not in this dataset"), and **Forget
them** removes them, after which they are levels the input has never seen. They draw no bar, slice or row.

**Too many levels.** A column with more levels than the input takes in the mode (X of a bar at most 200, Color by of a 2D histogram at most 8) cannot be
drawn whole, so it is **inactive** until you tick a subset: the link reads **⚠ Choose levels ▾**, and the pop-over lists the column's names (the first 200, with
a search), shows "Fixed list (required)" with how many are ticked of the most the input takes, and turns **Tick all** and **New levels** off. The count is the server's: a column is over only when it refuses it, with the number of levels that hold a cell (a column that declares
many categories but uses few is not over). Ticking a subset
makes it a fixed list: only the ticked levels are asked for, and the plot draws them. The limit counts the ticked levels only, so **Count as 'Other'** is
still your choice and its bar is one beyond the cap. Every input waits the same way, Color by included: the plot is never drawn without an input you chose, because it would be read wrongly. The plot area
says "sample has 5,212 levels. More than 200 can't be drawn; choose a subset." with **Choose levels**, **Remove Color by** (one undo step) and the
other ways out. What you ticked and unticked before stays stored, and applies again when the column is under the limit.

The input stores `unticked` and `ticked` (the levels you unticked and ticked) and `fixed: true` for **Start unticked**, and tells the server only
the list that applies (`unticked` by default, the ticked levels in a fixed list), so a remembered level that does not apply asks for nothing. A
plot you never changed stores none of them. A link saved before 0.9.1 that keeps a list of levels is a fixed list: it draws what it drew, the
link says "(fixed list)", and it is not rewritten until you change the choice. A 0.9.0 build draws every level of a link that has the new
keys.

When the input is a {doc}`cell-grouping`, a group that is turned off is not a level here: it has no bar, slice or row, every share is over the cells left, and **Choose levels** lists it apart, under "Turned off in 'Grouping 1'", with **Open grouping** ({ref}`grouping-off`). The input's **Names and order** section holds **Edit names and order…** and **Use this order in the grouping** ({ref}`grouping-order-plots`).

## Height and colour

| Entry | Shows |
|---|---|
| **Count** | Cells in the bar or rectangle |
| **Fraction of all cells shown**, **Fraction within each X**, **Fraction within each color** | As a fraction, from 0 to 1 (axis ticks `0.25`, labels and hover `0.25`, never a percentage). In a heatmap: **Fraction of the row**, **Fraction of the column**, **Fraction of the total** |
| **Statistic of…** | A statistic of a per-cell source over the cells of the bar. The source is chosen with the selects under **layer** (a gene of a layer follows the focus and has the lock; a signature or gene table, but never a cell grouping, which is not a number); the statistic with the button at the start of the line, titled "Statistic over each bar's cells", and, when the source is a signature or gene table, the score method with its own button after the source, titled "Aggregation over the signature's genes". The statistic's menu lists what the Cell-Gene Plot and the Gene Plot list, in the same order and with the same symbols ({ref}`interface-symbols`): **x̄** Mean, **c⁺** Fraction of cells (those above the threshold, from 0 to 1, read as `% above` in earlier links), **x̄⁺** Mean of expressing cells, **Σ** Sum, **σ** SD and **%** % of total (the bar's share of the source's total over all counted cells, in percent). Z-score mean is greyed out: a Count Plot has no scale against the dataset yet. **Mean, as z-score against all counted cells** is the bar's mean against the mean and SD of all counted cells (it was *z-score of…*) |
| **Most frequent level of…** (2D histogram, heatmap) | Colours each rectangle by its commonest level of a further input, exactly, from the same count; **Fade by its fraction** fades rectangles where that level is a small majority |

Axis titles name the source and layer ("Mean of Mrpl15 · logged_counts", "Fraction of cells shown").

**Expressed above.** **Fraction of cells** and **Mean of expressing cells** count a cell when its value is above a threshold. When the bars are the groups of a Cell Grouping and the source is a gene of a layer, the threshold is the grouping's **Expressed above** (its **Methods ▾**): the statistic's menu has no box and says "Expressed above 1, set in Grouping 1's Methods." (the name opens the grouping's Methods), an edit of the grouping reaches the plot, and **Use a different level here…** makes a value of the plot's own, shown as "Expressed above 2 here (Grouping 1 uses 1)." with **Change** and **Remove**. For any other source (a column of numbers, a gene score) or any other axis, no grouping owns a threshold, so the box is the plot's own and empty means 0.

## 3D

**3D** draws a 2D histogram, a heatmap, or a bar plot with a **Color by** as bars standing on a grid: X by Y, or X by
the levels of the Color by. It is a view, not a mode, so the inputs, bins, levels, order and statistics stay as they are,
and pressing **3D** again returns to the 2D plot. Turning it on or off is one step of **Undo**.

- **Colour.** A bar has the colour its rectangle has in 2D: the same colour map, **Reverse** and range from **Values ▾**,
  and the same colour bar. A bar plot's bars are coloured by the value they show, on the scale, as a 2D histogram's are.
  Colouring by the **Most frequent level** draws each bar in that level's colour and lists the levels in the legend.
- **3D height** appears under **Color** while 3D is on. **Same as Color**, the default, draws the colour's numbers as
  heights; with the most frequent level, whose colour has no number, the height is the count. Any other choice is a count,
  a fraction, or a statistic: the list has one entry for each statistic (**Mean**, **Fraction of cells**, **Mean of expressing cells**, **Sum**, **SD**,
  **% of total**), not the symbol button; a statistic reads the same source as the Color's and its threshold. The
  choice is kept when 3D is off. The hover adds the height when it is not the colour.
- **Bins** are always drawn at the same width in 3D, each at its place in the order, with the grid lines at the bin borders
  labelled by the edge values, as **Evenly** does in 2D.
- **Left out.** 3D does not draw printed values, a log count axis, horizontal bars, arrangements or the fade by fraction, and
  the status strip says so (**3D**). A rectangle with no cells, a bar of 0 and a missing value have no bar. Above 60
  categories on an axis their labels are hidden and the hover names each bar.
- **Offered for** the 2D histogram without a **Color by** (with one it is drawn in layers), the heatmap, and a bar plot with
  a **Color by**. In other modes **3D** is not shown, as the other mode-specific controls are not.
- **The camera.** Turn, zoom and pan with the mouse. The view is kept with the plot (in links and panel sets) without a
  step of **Undo**; **Reset camera** in the plot's modebar (the strip of buttons at the top right of the plot) goes back to the default view.
- **Plot Options** has a **3D** section while 3D is on, the same nine controls as the Cell-Gene Plot's: the labels' **Label side**, **Label justification**, **Label rotation** (with **Label angle**) and
  **Label padding** (the names run outward from the plot and follow the camera while you turn it), then **Bar footprint** (0.5 to 1 of its cell), **Lighting**, **Axis box** and **Height title**. The height's values and title stand on the left edge as the Cell-Gene Plot's do. **Export** greys out SVG in 3D ("3D exports as an image only."); PNG, JPEG and WEBP work.
- **Limit.** 3D draws at most 40,000 bars, by default (the cost limit `limits.bars_3d_max`, shared with the Cell-Gene Plot). Above that **3D** is greyed out and says why ("Use fewer bins."); a plot saved
  in 3D that has grown past it is drawn in 2D, and the strip says **2D** with the reason.

```{figure} ../_static/screens/user-guide/count-3d.png
:class: screenshot
:width: 70%
:alt: A heatmap of phase by age drawn in 3D as bars on a grid, coloured by the cell count, with the phase and age names along the floor and a colour bar.

**3D**: the same counts as bars on a grid, so a count can be read from its height as well as its colour.
```

## Densities

A density is a Gaussian kernel smoothing of the binned counts, with Scott's rule per axis (`h = σ·n^(−1/(d+4))`) times
**Smoothing** (the bandwidth adjust: 1 by default, 0.1 to 10). The range runs from the 0.1st to the 99.9th percentile of the values,
padded by three bandwidths, so a few extreme cells do not stretch the curve; cells outside are not counted. The plot
states all of it: "Bandwidth 0.21 (Scott's rule × 1.0), per axis; it ignores correlation between X and Y.", "Range from
the 0.1st to the 99.9th percentile: 82 cells outside are not counted." When very many cells make the bandwidth
narrower than the grid can show, it is raised: "Bandwidth raised to the grid's resolution."

Curves are each scaled to an area of 1 by default; **Scale curves by level size** scales them by their cells instead.
In 2D the bandwidth is per axis and ignores the correlation between X and Y, unlike `scipy.stats.gaussian_kde`.

A 2D density has four layers in its row of controls, which you can combine freely. At least one stays on: with **Cell points**
on, the three density layers can all be switched off, leaving the points alone; unticking the last layer is refused and the
status line says why.

- **Filled isolines**: bands of the density, each band one opacity of the color, stepping up with the density.
- **Isolines**: lines at the same density levels.
- **Density as opacity** (with a Color by) or **Density as color scale** (one group): a smooth image of the density, as the
  opacity of each group's color, or on the color map.
- **Cell points**: each cell as a point at its place, drawn over the other layers.

With a **Color by** the default is *Filled isolines* with *Isolines*: each group in its own color, its bands stepping up
from transparent, on **one set of density levels shared by all groups**, so a band means the same density in every
group, and a group with little density stays faint beside a dense one. The layers blend where groups overlap. With one
group the default is *Filled isolines* in a color map: **Values ▾** sets the map, **Reverse** and the **Min** and **Max**
of the scale, and a color bar always shows the full scale, even when only isolines are drawn. Over *Density as opacity*, one group's filled isolines are drawn at
reduced opacity so the image shows through. With **Scale curves by level size** off, each group's density has an area
of 1; with it on, a group is weighted by its share of the cells. A link made with the earlier *As an image* or *contours*
setting opens with the matching layers.

**Cell points** colors each cell by the density of its group where it lies: with a Color by, in the group's color; with one group, on the color map. The
density at a cell is read from the same smoothed grid the isolines come from, so the points and the contours agree. The
positions of the cells are loaded as a Cell Plot loads them, so **X** and **Y** must be an obs column, an embedding, a
gene or a gene score. The Color by can be an obs column of categories, a {doc}`cell-grouping` (each cell in its
group's color), or a number, which each cell is binned into by the plot's own bin edges; for anything else the strip says
what to change. The **Points** section of Plot Options (after **Axes**) holds the points' **Point size (px)** (1 to
12 pixels, 3 by default) and **Point opacity** (0.05 to 1, 1 by default, with or without a Color by); with a Color by, **Density as
opacity** lets the points take the density as their opacity, up to that opacity. The **Density range** (**Min** and **Max**
of the density) maps the opacity, spaces the isoline levels and steps the points alike, in every layer and every group. The plot draws at most 1,000,000 points: above that it draws a seeded
random sample (the same cells each time) and the strip says "Cells drawn as points: 998,812 of a random sample of 1,000,000 of the 12,345,678 cells." The first number is the points on the plot: cells outside the density's range are not drawn.
The density itself always counts every cell. With more than 25,000,000 cells shown the layer is not drawn, because every
cell's position would have to be loaded: turn on a subset. Hovering shows the density grid's x, y, group and density at
that place, not a single cell, and the CSV stays the table of counts.

### 2D histogram with Color by

A 2D histogram with a **Color by** draws the same kind of layers: one per level, from transparent to the level's color,
with the count in each rectangle as the opacity on one scale (0 to the highest count of any level in any rectangle).
This reads the Color by only while **Color** is *Count*; a fraction, a statistic or the most frequent level says something
else with the rectangle's color, so the Color by row goes away and is kept for when you return to *Count*. Up to 8
levels: with more, the plot is refused with **Remove Color by**.

## Sets: Venn and UpSet

In the *Sets* modes, **Sets** replaces X and Y. **Add set ▾** is a button with a menu, as a Cell Grouping's **Add factor ▾** is, and each entry says after its name what it reads from:

| Kind | A cell is in the set when |
|---|---|
| **Cell table…** | It passes the table's filter |
| **Boolean column…** | The column is true |
| **Levels of a column…** | Its category is one of those chosen |
| **Condition on a number…** | Its value of a source is `>`, `≥`, `<` or `≤` a number |
| **Group of a grouping…** | It is in that group of a {doc}`cell-grouping` |
| **Neighbors of a cell…** | Its value in a cell's row of an obsp matrix is above zero: it is one of that cell's neighbors |

**Condition on a number…** reads a source: obs, obsm, obsp or layer. Under **layer**, the list beside the layer holds the focused gene first, then your gene signatures and gene tables; a gene that is not focused is found with the **Search genes and sets** field under the selects, the same search as the **Focused gene** box in the header (it matches part of a name, and `.*` switches it to a regular expression). Choose **Focused gene** and the set follows the focus, as a plot's axis does: when you focus another gene the set reads that gene and the plot redraws (this is not an undo step), and its row says **Focused gene (GENE003)**. The lock button beside the list pins the focused gene; a gene picked by name (from the search or the last picks) is just that gene and its lock is greyed out, and choosing **Focused gene** makes the set follow again. A set saved in a link before this existed keeps its gene, and so does a set while no gene is focused.

**Neighbors of a cell…** takes what a Cell Grouping's factor of the same name takes: an obsp matrix and a cell name, with **Use focused cell**
to fill the box. The set is the cells that have a value in that cell's row, which for a neighbor graph's connectivities or distances is the
cell's neighbors; it is named "Neighbors of CELL0005 (connectivities)" until you rename it. It is refused on a dataset over
`limits.obsp_source_max_cells` cells, in the same words as a Cell Grouping's Neighbors factor.

Each set is one compact line, laid out like a level of a Cell Grouping: a **color swatch**, its **letter**, its name,
its cells, its share of the cells shown (the splitting ratio, written as in the group list: "7.6%") and one **Remove**
button, with a grip, a **⋯** menu and a letter that follow the order of the sets ({ref}`below <count-set-order>`). A set whose name does not say what it reads from has a muted line under it that does, by source type and name ("obs cell_type", "table Cell Table 1", "grouping Grouping 1"): a set you gave a name, and a set made from another panel. For the others the name is the description, and the source is in its tooltip. Click the muted line to open the set's definition. A list of many sets scrolls inside its own box, so 16 sets do not push the plot off the panel. Click the swatch to pick a colour for the set; the Venn, the UpSet's set-size bars and the list all use it, and a
pick is one undo step that asks nothing of the server. A set gets its colour when you add it: the first colour of the default palette
(Okabe and Ito first, which tell apart under the common colour-vision differences, then the same colours as every other
plot) that no other set shows. It keeps that colour when sets are moved or removed, in the list, the Venn and the UpSet. A plot made before this takes the colours by place until you
first move a set, choose an order or remove one, which stores the colours shown. Click
the **letter** to open the set's definition (the column, the levels, the number or the group it is made from) in a
pop-over; it stays open while you tick levels, and **Escape** closes it. **Double-click the name**, or click **✎**, to
rename the set in place: **Enter** or **✓** saves, **Escape** or **✕** cancels, and a click elsewhere saves; an empty name restores the generated one; the row
never changes its height. A long name is cut with an ellipsis and in full in its tooltip. A set is strictly in or out: a
cell without a value (a NaN under a condition, a missing category) is out, and the row says how many in a muted second
line ("312 without a value, counted as out"), which also carries a set's state ("Group changed", "deleted"). Under the
list: "Universe: the 8,090 cells shown. 3,402 are in no set."

(count-set-order)=
### The order of the sets

The order of the sets is one thing for the list and the plot: it decides the rows of the list, the letters (A is the set shown first), the rows of the UpSet matrix from top to bottom and the places of a Venn (first on the left, second on the right, third below). A set that is turned off in its grouping has no letter, and the letters of the others count only the sets drawn (under By cells or By name it comes last).

A set moves in three ways, each one undo step that undoes exactly:

- **Drag the grip** (≡) at the left of the row. A line shows where it will land, and releasing outside the list does nothing.
- Press **Alt+Up**, **Alt+Down**, **Alt+Home** or **Alt+End** on the row, anywhere but in its name field. The focus stays on the same control of the moved row, and the move is announced ("Cd3e moved to position 2 of 5.").
- Open the row's **⋯** menu (**More for** the set): **Rename**, **Edit definition…**, **Duplicate**, **Reset color**, **Move up**, **Move down**, **Move to top**, **Move to bottom** and **Remove**, with the keys written beside the moves. **Duplicate** adds a copy of the set below it with its definition open, so "Cd3e > 0.5" and "Cd3e > 1" are one edit apart; **Reset color** gives the set the first default colour no other set shows, and is greyed out when it already has it.

**Order ▾**, beside **Add set ▾** and there from two sets on, says the order in its own label ("Order", "Order: by cells", "Order: by cells, fewest first", "Order: by name", "Order: by name, Z to A"). Its menu, **Order of the sets**, offers **Manual** (as listed), **By cells** (most cells first among the cells shown), **By name** (A to Z, `T2` before `T10`) and **Reverse**. By cells follows the cells shown, so the letters can change when the subset changes; names and colours do not. Under **Manual**, **Reverse** turns the list round; under a rule it turns the rule round (fewest first, Z to A). A move by hand while a rule is on writes the order shown into the list and makes it **Manual**, in the same undo step, and says "Order is now manual." Choosing **Manual** from a rule keeps the rows where they are. Choosing a rule, **Reverse** or a move asks the server for nothing: the counts are asked for in a fixed order of the sets, so the order is a matter of display, as a colour or a name is.

```{figure} ../_static/screens/user-guide/count-venn.png
:class: screenshot
:alt: A Cell Count Plot in Venn mode with three sets (Compartment is HSPC, Age is Old, n_genes_by_counts above 2500): the set list with each set's cells and share, the Labels control set to Count and fraction, and three overlapping circles with the count and the fraction in every region.

A Venn of three sets, with the set list above it and each region's count and fraction.
```

**Venn** draws 2 or 3 sets as circles in the sets' colours, each labelled with its letter, its name (cut short, in full when
you point at it) and its size ("A · in Old (6,671)"), with each region's count and fraction of the cells shown. Three controls sit in the row under the set list, where a
pie's **Labels** and **Names** are:

- **Labels** chooses what each region prints: **Count and fraction** (the default), **Count and %**, **Count**, **Fraction**, **%** or **None**. A percent has one decimal ("22.8%"), as in the group list.
- **Names** (on by default) prints each set's letter, name and size beside its circle; with it off, and **Labels** on None, the plot
  shows the circles alone, and every region still names its sets, count and fraction when you point at it.
- **Area reflects counts** (off by default) draws the plot to scale, an Euler diagram: the areas follow the counts of the
  regions. One or two sets are exact. Three sets are fitted by moving and resizing the circles until the drawn regions are as close
  to the counted ones as circles can be; where circles are off by more than 1% of the cells in the sets, the plot tries ellipses (no
  more than 2.5 times as long as wide) and keeps them when they at least halve the largest error, saying "drawn with ellipses" in the sentence under the plot; the fit is the same for the same counts, and the picture is always laid out the same way,
  A on the left, B on the right and C below, so switching the option off and on leaves each set on its side. A region with no cells is never drawn
  with any area. A sentence under the plot always says how well the areas follow the counts: "Areas match the counts within 1% of the
  cells in the sets.", or, when some regions are off, "Areas are approximate, within 4% of the cells in the sets. Drawn too large:
  A only. Drawn too small: A and B only." A region drawn too large or too small carries a **†**, and the sentence begins "† marks a region drawn off scale." (only
  when a † is shown); its hover gives the share of the area it is drawn with. A region that is too small to hold its count inside it shows the count on a line beside the diagram, so no
  count is dropped. When circles and ellipses can be laid out but cannot follow the counts well (more than 5% of the cells in the sets), the
  strip says **Poor fit**, and **Show equal circles** turns the option off in one step you can undo. When some regions with cells
  cannot be drawn at all, the strip says **Regions not drawn** and the sentence lists them with their cells. When no layout of circles
  can draw the counts (for example a set that lies across two sets that do not overlap), the plot shows equal circles with the reason, and the
  option stays on, so the picture to scale returns when the data allows. The labels follow the size of the plot when you resize it.

Each change is one **Undo** step, a setting is kept in the link only when it is not the default, and SVG and PNG export draw
the labels as shown. A link made before these controls draws as it did, with equal circles. **UpSet**
draws 2 to 16 sets: each bar is an exclusive intersection, so every cell is counted in exactly one bar. The bars are one
neutral colour; **Color** offers **None** (the default, one colour for every bar) and **Count**, which colours each bar by
its count on the colour scale and shows a colour bar, besides a fraction or a statistic. **Values ▾** sets the map and range. **Intersections**, **Show top** (40 by default) and **Minimum size** choose
the bars, and the plot states the fraction of cells in the bars not shown. At 16 sets **Add set** is disabled: "UpSet
shows up to 16 sets."

An UpSet has **Labels** (**Count**, the default, **Percent** or **None**, for the numbers above the bars) and **Log count axis**, which makes both the bars and the set-size bars logarithmic, so that one large intersection does not flatten the rest. Each set-size bar carries its number of cells at its end, and pointing at it also gives its share of the cells shown and the cells it counts as out for want of a value.

**Intersections** is the order of the bars, and by default it does not follow the order of the sets, because the usual reading of an UpSet is "largest first":

| Intersections | Order of the bars | Ties |
|---|---|---|
| **By cells** (default) | Most cells first | Lower degree, then the order of the sets |
| **By degree** | Fewest sets first | Most cells, then the order of the sets |
| **By sets** | By membership read down the matrix: the bars that hold the first set, then those that hold the second without the first, and so on, each group ordered the same way by the next row | None are possible |

**By sets** answers "show me everything about A, then B", and is the reason the order of the sets matters for the bars. **Reverse** beside it turns the order round: fewest cells first, highest degree first (the cells in all the sets), or last set first. **Show top** and **Minimum size** cut after the order. The order of the bars and **Reverse** are kept in the link, and a link that uses **By sets** or **Reverse** shows the bars by cells in a version before 0.9.4.

(count-group-sets)=
### A set that names one group

A set "Group of a grouping" stores the group's key and its name when you chose it. When the grouping changes so that
the same key has another name (most often a bin whose edges moved because the subset changed, see
{ref}`grouping-subset-changes`), the set keeps counting that bin and its row says **Group changed**, with "This group has
changed: was 'Cd3e 0.5 to 1.75', now 'Cd3e 0.62 to 1.9'." and two buttons:

- **Keep** stores the new name and makes the set follow its bin from then on: later moves change the name silently,
  and the row reads "Cd3e 0.62 to 1.9 (follows the bin)".
- **Choose another** opens the set's group menu. Choosing a group again ends following.

The sentence is said once per change. Toggling the subset back to the name you chose clears it silently, and a name
already reported in this session shows only the **Group changed** tag. When several sets change at once, one line says
"3 groups have changed after the subset changed.", with **Keep all** and **Review**. A level you renamed in the grouping
is never a change. A key that is no longer a group says "'Cd3e ≥ 1.75' is no longer a group of 'Grouping 1'.", with
**Choose another**. A grouping's edges come from all cells by default, so its names move only when you chose **Cell subset**
for them; to stop names moving at all, freeze the grouping's thresholds or take its edges from all cells. The plot's own bins
are a different matter: they describe the cells it draws, and **Edges from** there is **Cell subset** unless you choose **All cells**.

## Limits

Every mode is one request, checked against its limits before anything is read. A plot over a limit says so with the
count and the limit, and offers the fix:

| Mode | Limit | What the notice says |
|---|---|---|
| Bar, Pie | 200 levels on X | "sample has 380 levels; Bar shows up to 200." |
| Heatmap | 200 × 200 levels | The two counts and the limit |
| Histogram, Density | 2,000 bins; Color by up to 200 levels | "Color by sample has 380 levels; a histogram colors up to 200." |
| 2D histogram, 2D density | 512 × 512 bins; Color by up to 8 levels | "Color by Grouping 1 has 30 levels; 2D histogram colors up to 8." |
| UpSet | 16 sets | "UpSet shows up to 16 sets." |

A refusal for size names the input, its count and the cap, and never a duration ({ref}`long-computations`). Beside the sentence,
the notice offers the ways out that would draw the plot, each one ordinary, undoable edit and never an automatic change:

- **Bin it** (a number) or **Choose levels** (a category), for an axis with too many bins or levels;
- **Remove Color by**, for a Color by over the cap;
- **Split by another column ▾**, which opens the Color by's own picker, with the sources over the cap greyed out and
  saying their count ("Cell types × sample: 46 levels, at most 8"), the route to a coarser grouping;
- **Switch to <mode>**, for a view the same inputs do pass: a 2D histogram or 2D density split by too many levels can
  become a **Heatmap** (categories on an axis, up to 200) or a **Bar** (a split of up to 200), whichever applies;
- **Fewer bins**, which sets the bins to the cap.

Only the ways that would draw are offered, at most three, the least destructive first.

A set that is a cell table needs at most 1,000,000 cells shown, as a table does. Long counts follow the cost tiers
of scores (Update, asking first, refusing past 10 minutes, with **Try anyway** where the server allows a longer run; see
{doc}`long-computations`), with a progress bar after 10 seconds; the previous drawing stays while a new count runs.

**The strip** below the plot says what was counted: "8,090 cells counted · 78 without a value for total_counts · 41
outside the range".

(count-pie-slices)=

## How many slices a pie shows

**A slice thinner than a share of the pie is drawn together with the others.** **Plot Options ▸ Pie ▸ Smallest slice (%)** is 0.5 unless
you change it (0 to 5; 0 draws every slice). Categories under it go into one grey slice, "other" (and a single thin slice is kept as it is:
"other" for one level says less than the level). **Most slices**, empty by default, caps the count of a pie of categories: past it the
smallest are drawn together too. Neither is carried by **Apply to other Cell Count plots**, because they decide what is shown.

**Bins keep their order.** A number on **Slices** is cut into 10 equal-width bins by default and the bins field takes 2 to 200. Bins are
never collected by count and never put in a grey slice at the end: a run of two or more adjacent thin bins is drawn as one slice where
the run is, named by its whole range ("12 to 18") and coloured at its centre on the colour map; a thin bin with no thin neighbor stays a
slice. The table, the CSV and **Save as grouping** keep every bin. **Most slices** is greyed out for a pie of bins, saying why.

**It says what it draws together, with a swatch of each level's colour.** In the bins pop-over: "Bins under 0.5% of the pie are drawn
together with their thin neighbors: 38 bins as 2 slices." (or, for a number read by its values, "Values under 0.5% of the pie go into
other: 18 values."); every row of the bin list has a swatch of the colour the plot draws it in, the rows of a run are tagged "merged" and
bracketed by a line that names the drawn range, and the values in other have the grey of that slice and "in other". In **Choose levels**
of a column or a grouping: "Levels under 0.5% of the pie go into other: 9 levels.", a swatch on each row, the collected rows tagged.
In the line under the plot: **Other: 9 levels**, or **Other: collected per slice** for rings.

(count-save-as-grouping)=

## Save as grouping and CSV

**Save as grouping** (on the toolbar, or in 2D a click on a bar, slice or rectangle; in 3D the toolbar button only, so turning the view never opens it) makes a {doc}`cell-grouping` of the plot's
inputs, X, Y and Color by, so its bars become groups for other plots, tables and the {doc}`cell-gene-plot`. The
dialog states what it makes ("Factors: total_counts (50 bins), age. 214 groups.") and, when the plot left cells out of
a range, that the grouping keeps them: "41 cells outside the range will go into the end bins (a grouping keeps every
cell)." A plot that would make more than 2,000 groups keeps the dialog with **Save** disabled and the reason ("Would
make 6,840 groups; a grouping holds up to 2,000. Use fewer bins first."). Densities and the sets modes have no Save as
grouping.

**Download CSV**, in Plot Options ▸ Export, saves the plotted numbers (levels, cells, fraction and the statistic; for a pie of rings, a column for each ring). There is no
table of them in the panel; the CSV is the table.

**The CSV of a Venn or UpSet** has one row for each region, not each cell of the grid: a column for each set, named by the set (1 when the region is in it, 0 when not; a set's letter is added when two sets have the same name), then **Degree** (how many sets), **Cells**, **Fraction** (of the cells shown) and, when the bars are coloured by a statistic, that statistic. **Drawn** says whether the region is a bar or a part of the plot: an UpSet lists the bars drawn first, in the order shown, then the regions that **Show top** and **Minimum size** left out, so the numbers behind a hidden bar are there. After an empty line a second block lists each set with its **Cells** and the cells **Without a value** (counted as out), then **In no set** and **Cells shown**.
