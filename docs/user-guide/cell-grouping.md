(cell-grouping)=
# Cell groupings

A **Cell Grouping** divides the cells shown into groups by rule, once, so that every other panel can use the same
groups: to colour a plot, as a column of a cell table, as the groups of a {doc}`cell-gene-plot`, and as an input of a
{doc}`cell-count-plot`. It is the cell-side twin of a {doc}`gene-signature`: a named recipe that is kept in links and
panel sets, never a stored list of cells.

The words the panel uses:

| Word | Means | Example |
|---|---|---|
| **factor** | One rule that gives every cell shown one level | `cell_type`, `Cd3e` in 4 bins, `in Table 1` |
| **level** | One value of a factor | `B cell`, `Cd3e 0.41 to 0.93`, `not in Table 1` |
| **group** | A combination of one level of each factor that holds at least one cell | `B cell \| Old` |
| **grouping** | The panel and its recipe: its factors, in order | `Grouping 1` |

With one factor the groups are its levels. With two, they are the combinations that hold cells: `cell_type` by `age`
gives `B cell | Old`, `B cell | Young` and so on, and a combination with no cell is not a group. Every cell shown is in
exactly one group, or in none when a rule leaves it out (see *Cells in no group*).

Everything is computed on the server, over every cell shown, at any size: grouping a 95-million-cell dataset by three
factors takes a few seconds. The browser holds the group of each cell only while a plot or a table shows it cell by
cell.

```{figure} ../_static/screens/user-guide/grouping-overview.png
:class: screenshot
:alt: A Cell Grouping panel with the toolbar Add factor, Methods, Settings (1 to 3) and Undo, two factor cards midres_celltype and Age (4, with Edit 5), and the list of 57 groups with their colours, cells and shares and the word small on the groups under 10 cells (6).

A Cell Grouping of cell type by age. The toolbar (1 to 3), a card for each factor (4) with its **Edit ▾** (5), and the group list (6) with colour, cells and share; a group under the small-group threshold is marked **small**.
```

## Make a grouping

1. Add a **Cell Grouping** panel (**Create new panel** → **Cell Grouping**, or **New grouping…** at the end of any
   list of groupings). It opens as `Grouping 1`, with no factor: "Add a factor to divide the cells into groups."
2. Click **Add factor ▾** and choose what to divide by. Each entry names where it reads from (obs, obsm, layer, table, obsp) after its label. A row of the usual selects opens in place:

   | Entry | What you choose | The factor it makes |
   |---|---|---|
   | **Column…** | an obs column or an obsm column, as in a Cell Plot; the last obs column, the cell names, gives one group per cell (see {ref}`per-cell-views`) | A categorical column gives one level per category at once; a numeric column gives 4 equal-count bins |
   | **Gene…** | a layer and a gene name; **Use focused gene** fills the box | 4 equal-count bins of the gene's values |
   | **Score…** | a signature or gene table, a method and a layer (every method and every layer, as in a Cell Plot; a combination that cannot be computed is greyed out) | 4 equal-count bins of the score |
   | **Cell table…** | an open or closed Cell Table | `in Table 1` and `not in Table 1` |
   | **Neighbors of a cell…** | an obsp matrix and a cell name; **Use focused cell** fills the box | 4 equal-count bins of that cell's row |

   The obs column list ends with the other groupings, under **Groupings**: a grouping can be a factor of another
   (up to 4 deep), and its groups are then the levels.
3. Add more factors the same way, up to 8. The groups are counted and listed as soon as the server has them. While a change is being applied the status line is replaced by one line that says "Grouping … cells…", with **Cancel** and a bar. If the wait passes a quarter of a second, the line comes; the list of groups stays as it is, readable, until the result arrives, and the line goes when the result arrives or when the update fails or is cancelled.

A gene or a cell is stored by name. It never follows the focus: "Use focused gene" fills the box once, and the factor
then keeps that gene when the focus moves on.

The panel title is the grouping's name, as with any panel: rename it in the tile's header, and every plot, legend,
table header and export that uses the grouping says the new name.

## Factors

Each factor is a card of one line: its position, its name, its kind and level count, and the first levels with their
cells. **Edit ▾** (or a click on the card) opens the factor's levels or bins in a pop-over beside the panel, so nothing in
the panel grows, moves or scrolls while you edit. The pop-over stays open while you work: every change applies at once
and is one undo step. **Escape**, the **×** in its header, **Edit ▾** again, or a click outside closes it; Escape and
the button put the focus back on **Edit ▾**. Only one pop-over is open at a time. **⋯** offers **Move up**, **Move
down**, **Duplicate**, **Rename levels…** and **Remove**. Drag a card, or move the focused card with **Alt+Up**
and **Alt+Down**. The sections of a Cell-Gene Plot are the same card, so the two lists look and behave alike. The order of the factors is the order of the names and of the groups: the first factor varies slowest.

The toolbar above the cards holds **Add factor ▾**, **Methods ▾**, **Settings** and **Undo**. The list of groups takes
the rest of the panel and is the only part that grows with it.

**A categorical factor** lists its levels with their cells and a box for each:

- Untick a level to stop it being a group of its own. **Unticked levels** go into one level, **Group as 'cell_type
  other'**, or are left out: **Leave out of all groups** puts their cells in no group.
- The factor remembers every tick and untick you made. **New levels** at the end of the list says what a level the column gains later
  does (another dataset, or a column that changed): **Start ticked** (the default) draws it as a group, and only the levels you unticked
  stay out; **Start unticked** keeps a fixed list, so it stays out until you tick it, and the card says "fixed list". Changing the mode
  changes nothing on screen: the levels you never touched keep the state they have at that moment. Say you untick A and B, change to
  **Start unticked**, tick B, and change back: A stays unticked, B and the rest are drawn, and a level added afterwards is drawn.
  In a fixed list the ticked levels keep their own order and a level you tick again goes last; in the default mode a level you tick again
  returns to its place in the column's order. Going back to **Start ticked** from a fixed list whose order differs from the column's
  writes the groups' present order as the grouping's manual order, in the same step, so no group moves.
- **Not in this dataset (n)** at the foot of the list holds the levels the factor remembers that the data lacks (another dataset, or a
  category that is gone). They are greyed, with the name you gave them and "ticked" or "unticked", have no cells, make no group (not even
  an empty one), take no color and are not sent to the server, and a level that returns has its tick, name and color back. **×** (Forget)
  removes one from the factor, with its name and color, and **Forget all** removes every one; each is one step of **Undo**. The card says
  "2 unticked not in this dataset".
- Drag ticked levels to change their order. **Tick all**, **Tick none** and **Sort by cells** help with long lists.
- **✎** renames a level. The new name is used everywhere the grouping is shown; hovering the level shows what it was.
  While you type, **Enter** saves, **Escape** cancels (a second Escape closes the pop-over), **Tab** saves and moves to the
  next level's name, and a click anywhere else saves. The focus then stays on the level, not in a new edit.
  A rename never changes which cells are in the group, and never makes the server compute anything.
- A boolean column's levels are the column's name and `not` the name, for example `is_doublet` and `not is_doublet`.
- A column with more than 2,000 levels cannot be drawn whole: the card says "cell_id has 8,090 levels. More than 2,000 can't be drawn;
  choose a subset.", the grouping waits ("needs levels", nothing is asked of the server, and it is no error), and **Choose levels of
  cell_id** opens the factor's list. The list shows the column's names (read alone, the first 200 rows and a search that has the focus),
  a counter ("3 of at most 2,000 ticked") and a pinned line "Fixed list (required)". **Tick all** is off, a box cannot be ticked past the
  cap, and **New levels** is Start unticked and cannot be changed while the column is over the limit. Tick the levels you want: the
  grouping is made of those, as a fixed list. Your ticks are remembered in `ticked`; the limit never writes `fixed` or fills `unticked`.
  When the column is under the limit again, the stored mode applies again, with a status line saying so. Use a subset of cells, or bin a
  numeric value, as before.

**A table factor** has the levels `in Table 1` and `not in Table 1`. Untick **Keep cells not in Table 1 as a level**
to keep only the cells that pass the table's filter, and put the rest in no group. The factor follows the table: when
its filter changes, the grouping is computed again. **Open table** opens it. A closed table is built in the
background, as a Cell Table would build it; a table cannot list more than 1,000,000 cells, so a table factor needs a
subset of up to 1M cells shown.

(grouping-bins)=
## Bins

A numeric factor (a numeric column, a gene, a score, a cell's row of an obsp matrix) is divided into bins. Its **Edit ▾**
pop-over shows the distribution of the values with the edges drawn on it, and one chip per bin with its name and its
cells. A factor you have just added opens it for you:

| Control | What it does |
|---|---|
| **Method** | **Equal count**: about the same cells per bin. **Equal width**: bins of equal range. **Log-spaced**: equal ratios, for values spanning orders of magnitude. **Manual thresholds**: your thresholds |
| **Bins** | A whole number from 2 to 1,000 in a grouping (a {doc}`Cell Count Plot <cell-count-plot>` allows 2,000 in one dimension) |
| **Zero as its own bin** | Cells at exactly 0 form one bin; the method divides the rest. Offered only when no value is negative, and on from the start when at least 25% of the values are 0 (most genes, every row of a neighbour graph). Under **Log-spaced** it is **At or below 0 as its own bin**: it holds every value at or below 0, so it is offered for a column with negative values too, is labelled "Cd3e ≤ 0" there, and comes on by itself when you choose log-spaced bins for a column that has such values |
| **Edges from** | **All cells** (the default): the edges come from every cell of the dataset, so they are the same for every subset. **Cell subset**: from the cells of the {doc}`cell subset <subsets>`, the sample and its filter, so a new subset moves them (hidden for manual thresholds) |
| **Only the cells that the factors above keep** | Under **Edges from**, from the second factor on: the edges ignore the cells that an earlier factor leaves out of every group ({ref}`grouping-edges-within`) |
| **Thresholds** | Numbers separated by commas, sorted for you. Drag a line on the chart to move one, or focus it and use the arrow keys |
| **Range** | For equal width and log-spaced bins: a side left on **auto** is taken from the data. Values outside go into the first or last bin, labelled ≤ and ≥ |
| **Freeze thresholds** | Turns today's edges into manual thresholds, so the bins no longer move |

Bins include their lower edge and not their upper one, except the last, which includes both. Edges are computed
exactly over every value, never estimated from a sample. Bin names give the source's short name and the range to three
significant digits: `Cd3e < 0.41`, `Cd3e 0.41 to 0.93`, `Cd3e ≥ 1.6`, and with the zero bin `Cd3e = 0` and
`0 < Cd3e < 0.41` (log-spaced bins of a column with negative values: `Cd3e ≤ 0`).

The line under the chips names the population the edges came from, "Edges from all 8,090 cells of the dataset.", "Edges
from the 3,000 cells of the cell subset." or "Edges from 1,204 cells: the cells of the dataset that the factors above
keep.", and says what happened to the data:

- "4 bins asked, 3 made: many cells share the same value, so edges merged." Equal-count edges that coincide merge.
- "312 cells at or below 0 have no bin. Turn on Zero as its own bin to keep them." (log-spaced bins)
- "All cells share one value." The factor then has one level, named for that value, and no edge is invented.
- "41 cells outside the range are in the end bins."

```{figure} ../_static/screens/user-guide/grouping-bins.png
:class: screenshot
:width: 50%
:alt: The Edit pop-over of a binned factor, titled Bins of total_counts: the method Equal count, six bins, the distribution with its thresholds, the six bins with their cell counts and colours, Freeze thresholds, and the Colors section with a palette.

The **Edit ▾** pop-over of a numeric factor: the binning control with the distribution and its thresholds, the bins as levels, and the **Colors** section.
```

(grouping-subset-changes)=
### When the subset changes

With **Edges from: All cells**, the default, the edges are computed from every cell of the dataset, so a new subset
moves neither the edges nor the bins' names. With **Edges from: Cell subset** the edges come from the cells of the
subset (the sample, and its filter if it has one), so a new subset moves them and renames the bins. The pop-over says so
once, "Edges now come from the 2,431 cells of the cell subset.", with **Freeze thresholds** beside it. Two ways keep the
bins where they are, whatever the subset:

- **Freeze thresholds** keeps the current edges as manual thresholds, in one step you can undo. The method then reads
  **Manual thresholds**, and the pop-over says what they were frozen from ("Frozen from equal count on all 8,090 cells of
  the dataset.").
- **Edges from: All cells** takes the edges from every cell of the dataset, which no subset changes.

A grouping saved before **All cells** became the default, with no choice made, now takes its edges from all cells. With a
subset on, its bins move once, and their generated names with them; the renames, the colours and the order you gave stay on
the same bins. A name you gave a group before 0.8.2 is matched by its generated name, which has changed: that entry goes
inactive and stays stored, as it does whenever edges move. Choose **Cell subset** to have the old bins back.

A plot that names **one group** of the grouping by its bin (a set "Group of a grouping" in a Venn or UpSet) notices
when that group's name changes. It keeps drawing the same bin and says "This group has changed: was 'Cd3e 0.5 to
1.75', now 'Cd3e 0.62 to 1.9'.", with **Keep** and **Choose another** (see {ref}`count-group-sets`). With edges from
the cell subset, switching a subset on and off moves such a group between the two names each time, so "Group changed"
can come and go as you toggle. It says the sentence only the first time a name is seen and clears silently when the
name returns; **Keep** makes the set follow its bin from then on. Freeze thresholds, or edges from all cells, ends it
for good: the names stop moving.

**All cells costs more on a large dataset shown through a subset.** The factor's values are read for every cell of the
dataset, not for the cells shown: a column is cheap, a gene reads its whole column, and a gene signature is scored for
every cell, which on a dataset of millions of cells is many times the work of scoring the subset. The memory held while it
runs counts every cell, and the time estimate counts the whole dataset either way ({doc}`long-computations`). Choose
**Cell subset** for a score you only need on the cells shown.

(grouping-edges-within)=
### Edges within the cells the factors above keep

Tick **Only the cells that the factors above keep** on a numeric factor, from the second factor on, and its edges ignore
the cells that an earlier factor leaves out of every group. To cut a score into quartiles among the T cells only, put the
cell type factor first, tick only T cells, choose **Leave out of all groups** for the rest, and tick the check on the score
factor: the quartiles are the T cells'. Without the check they are the quartiles of every cell, and only the T cells'
share of each bin is counted.

A cell is *kept* when the factors above leave it in a group. Only a factor set to **Leave out of all groups** can leave a
cell out:

| In a factor above, a cell that ... | **Leave out of all groups** | **Group as Other** |
|---|---|---|
| is in an unticked level | is not kept | is kept (it is in Other) |
| has no value | is not kept | is kept (it is in the no-value group) |
| is not in the factor's table | is not kept | is kept |
| is in no group of a grouping used as a factor (that grouping's own left-out cells and hidden small groups) | is not kept | is kept |
| is out of an in/out comparison | is kept | is kept |

Small groups of this grouping never count, hidden or collected: smallness is decided on the final groups, which depend on
the factor's own bins. The small groups hidden inside a grouping used as a factor above do count, since that grouping is
finished first.

- **The order matters.** Move the factor above the one that leaves cells out and it has every cell again. The line
  under the chips says how many cells the edges came from and whose, and the pop-over says once when a change above (a
  move, a tick, a rule) changes that count. The first factor has nothing above it: the check is not shown, a stored choice
  stays in the recipe and has no effect, and moving the factor down brings it back. When no factor above leaves cells out
  the pop-over says "No factor above leaves cells out, so this changes nothing yet."
- **With each Edges from choice.** With **Cell subset** the edges come from the cells of the subset that are kept. With
  **All cells** they come from the cells of the whole dataset that are kept: the edges are those the grouping has with no
  subset on, whatever the subset. A **table** or the **cell index** above is known only for the cells shown, so with a
  subset on a cell outside it counts as left out by such a factor, and the edges are then those of the subset's kept cells.
- **The chips and counts describe the kept cells.** The cells that no earlier factor keeps get no bin here (they are in no
  group already), and "no value" counts the kept cells with no value. Equal-count bins are equal to within one.
- **Cost.** With **Cell subset**, or with no subset on, the check costs nothing but a mask of one byte per cell. With
  **All cells**, a subset on, and a factor above that can leave cells out, each such factor is read once more over every cell
  of the dataset (its estimate counts it) and the mask holds one byte per cell of the dataset.
- **Not here.** A Cell Count Plot's own axes have no factors above them and refuse the check; a grouping a Cell Count Plot
  uses honours it. Edges within each parent group separately is not offered.

## Groups

The status line at the top counts what came out: "28 groups · 8,012 of 8,090 cells in a group", with the cells in no
group and, when the grouping is used, which panels use it. **78 in no group** is a button that lists the reasons
("78 have no value for Cd3e").

The **Groups** list shows each group's colour, name, cells and share of the cells shown. A group under the
small-group threshold carries **small** ("Under 10 cells: statistics are unreliable"). **Search groups** filters the
list. With exactly two factors, **Cross-table** shows the first factor's levels down and the second's across, with
the cells of each combination; an empty combination is a muted 0, because it is not a group.

**Naming a group.** In the list view (not the cross-table), double-click a group's name, press the **✎** that appears when you point at it, or press **F2** on a
focused row. The field has the group's colour beside it (**Alt+C** opens the picker from the keyboard), **✓** and
**✕**. **Enter**, **✓** or a click elsewhere saves; **Escape** or **✕** cancels; **Tab** saves and edits the next group.
A name is only a label, so nothing is computed again, and renaming a group never changes what another grouping built on this one has set (those are kept under the group's generated name, not its label), and every panel that shows the grouping (the list, a Cell Plot's
legend, a Cell-Gene Plot's axis, a Cell Count Plot, a Cell Table column, the exports) uses it. If the name is another group's,
it is qualified as `name (2)`. **Reset** (shown on a group you have named or coloured) puts back the generated name and
the default colour. The name and colour of a group are kept under the group's generated name; when no group has that
name any more (another factor, another dataset, moved bins), they are listed under **Not in these groups** below the
list, muted, with **Drop** (and **Drop all**), and they apply again if a group of that name returns. The list holds
everything saved for such a group, its name, colour and place, each group once; **Drop**, **Drop all** and **Reset all**
remove the whole of it, and nothing is removed behind your back. A level's
colour is set beside its name in the same way, in the factor's **Edit ▾** pop-over.

(grouping-states)=
## Automatic and custom groups

A group is **automatic** when nothing is saved for it: its name, colour and place come from the data. It is **custom**
when something is saved for it: a name, a colour, a place of its own in the order, or the group itself, made by **Add group**
or **Freeze**. Being turned off (the switch below) never makes a group custom. A **●** after a group's name marks a custom group, and the foot of the list counts them.

A custom group stays in the list when the data changes. With no cell in the cells shown (another subset, another dataset) it
is listed with **0** cells, muted, and comes back to life when a cell of that group returns. An automatic group simply
disappears when its cells do. Saved settings follow the group's key (the levels or bin it is made of), not its position in the
list, so a bin that moves keeps its name and colour.

| Action | Where | What it does |
|---|---|---|
| **Freeze** | A group's **⋯** menu, on any group that has a part still automatic | Saves what the group shows now: its name, colour and place in the order (a group that is off stays off). What is saved already is kept, so a group custom only by its place, or only by a rename, becomes fully custom. It then stays as it is when the data changes |
| **Freeze all (n)** | **All groups ▾** | Does the same for every group of the list, groups with no cells included, and stores the whole order as one chain of pinned places. A group that appears later is placed below the frozen ones. Above 300 groups it asks first, because the settings travel in a share link |
| **Reset** | A group with cells | Removes everything saved for the group: its name, colour and place. It is automatic and returns to its natural place in the order. It leaves the group on or off, as it was |
| **Drop** | A group with 0 cells | Removes everything saved for it, and the group leaves the list |
| **Reset all** | **All groups ▾** | Resets every saved group and the order, and turns every group on, after asking |
| **Drop all empty groups (n)** | **All groups ▾** | Drops every custom group with 0 cells |

Nothing else turns a custom group back into an automatic one: renaming it to its generated name or clearing its colour
leaves it custom. Use **Reset**. Add or Freeze never changes which cells are in a group, and none of
these asks the server for anything.

(grouping-off)=
## Turn a group off

Each group row has an **eye** button after its name (shown when you point at the row, and always when the group is off), the **⋯** menu has **Turn off** and **Turn on**, and **E** on a focused row does the same. A group that is off in another grouping shows a slashed eye that is greyed out: turn it on there. A group that is off **does not exist for a plot that uses the grouping**:
its cells are not drawn, not counted, in no denominator and in no rest. The cells themselves stay in the grouping, and the
group stays in the list, muted, with an eye mark, its cells and an empty **Share**. Turning a group off does not make it
custom (only a name, a colour, a place or Freeze does), asks the server for nothing, and is one step that **Undo** takes back.

**Show only this group** turns every other group off at once: **Alt+click** on the group's eye (**Option+click** on a Mac), **Shift+E**
on its row, or **Show only this group** in the row's **⋯** menu. On the one group that is on, the same actions read **Show all groups**
and turn every group on. The collected small group stays on (Settings, Small groups controls it). The panel stores whichever is
shorter, the groups that are off or the groups that are on, so a grouping of thousands of groups with one shown stays small in a share
link. A group that appears later (another subset, another dataset) starts off while the stored list names the groups that are on, and on
while it names the groups that are off; the click that changes the list says so, and the status line adds "new groups start off". A
group that is off in another grouping stays off there. Changing the factors of the grouping (adding, removing, replacing or reordering one) turns every group on again after Show only, since none of the stored groups is a group of the new list; the message says so, and **Undo** brings the factors and the selection back.

What each place does with a group that is off:

| Where | What happens |
|---|---|
| **Cell Plot** | A plot coloured by the grouping, or with it on an axis, draws no point for the group's cells and says how many it left out ("212 cells of 2 groups turned off in 'Grouping 1' are not drawn"). The same holds in large-plot mode and in 3D. Cells that are in no group at all keep their grey "Not in any group" colour |
| **Cell Count Plot** | No bar, slice, heatmap row or legend entry for the group, and every share is over the cells left. The strip says "1 group of 'Grouping 1' is turned off: 200 cells not counted". **Choose levels** lists the group apart, under "Turned off in 'Grouping 1'", with **Open grouping** |
| **Venn and UpSet** | A set that is a group that is off is left out, says **Group off**, and the other sets are drawn with their regions summed over the cells left |
| **Cell-Gene Plot** | No column for the group. The scale, the clustering and the order are worked out over the groups that are on, so the numbers equal those of a grouping that never had the group. With every group off the plot says so and offers **Open grouping** |
| **Gene Plot and Gene Table** | The group is not listed. A plot that already holds it says **Group off** and draws again when the group is turned on |
| **Hover** | A grouping used only as a hover line keeps the cells and writes "(turned off)" after the group |
| **Tables and exports** | Every row stays. The cells of a group that is off are in no group. The group list's **Export CSV** has a row for every group and a final **Shown** column |

The list's shares are over the cells of the groups that are on, so they add up to 100%. The status line says "· 2 groups off
(212 cells)", the foot of the list counts them, and **All groups ▾** has **Turn all groups on**. A group is also off when a
level of a grouping it is built on is off; its row says "Off in 'Cell types'", and it is turned on there.

**Mean difference vs. rest** is over the groups that are on. With groups off, the rest of a group leaves their cells out, and
the Cell-Gene Plot says so beside the statistic: "The rest leaves out the 2 groups that are turned off (212 cells)." For a
grouping of several factors it says "The rest is all 59 other groups of 'Grouping 1' that are on, not only the other levels of
one factor." A group with fewer than the small-group threshold of cells in the group or in its rest still gets **Few cells**, counted without
the cells that are off. With one group left on there is no rest, and the plot says **No rest**.

Turning a group off differs from unticking a level in a factor's **Edit ▾**:

| | Untick a level (the factor's **Edit ▾**) | Turn a group off (the group list) |
|---|---|---|
| Acts on | One level of one factor, so every group that has it | One group: a combination of levels, "Other", a bin (not the collected small group) |
| Its cells | Move into Other, or leave the grouping | Stay in the grouping, and are left out of every plot that uses it |
| The rest of another group | Changes | Changes: the group's cells are not in it |
| Cell counts, shares in plots | Change | Change |
| Groups worked out again | Yes | No |
| Tables and exports | Follow the regrouped cells | Keep the rows, with the cells in no group |

(grouping-order)=
## The order of the groups

The **Order ▾** button above the list orders the groups, for the list and for every plot that follows the grouping's order. It
has two kinds of order, and exactly one is in force:

- A **rule**: **Default** (by the factors, the first varying slowest), **By cells** (most first; it follows the cells shown), or
  **By name** (A to Z, with T2 before T10). **Reverse** turns the rule round.
- **Manual**: the rule, plus the places of the groups you moved.

Only a group you move (or freeze) is stored, as a place next to a neighbour: "right after *T cell*", "first" or "last". Every
other group follows the rule and stays automatic, so moving one group makes one group custom, and a subset with other cell
counts still re-sorts the groups you did not move.

| You do | The order becomes |
|---|---|
| Drag a group by its grip (it takes the place of the row you drop it on, wherever in that row; a line marks the edge it ends against, and no line means a release does nothing), press **Alt+Up**, **Alt+Down**, **Alt+Home** or **Alt+End** on a focused row, or use **Move to top**, **Move to bottom** or **Move to position…** | Manual: the group takes its new place and the rule orders the others. Moving a group back to its natural place removes its place, and it is automatic again |
| Choose **Default**, **By cells** or **By name** | That rule alone. The places you moved are kept, not used, and mark no group as custom |
| Choose **Manual** | The places you moved apply again, over the rule that is active now |
| Move or **Freeze** a group while a rule is active | A new manual order. The places kept from before are dropped, and the message says how many; **Undo** brings them back |
| **Reverse** | The list on screen turned round, moved groups included. In a rule it reverses the rule; in Manual it mirrors the whole shown order and stays Manual |
| **Put moved groups back (n)** | The rule alone, with every saved place removed |
| **Reset order** (**All groups ▾**) | The default rule, with every saved place and the factors' own rules removed |

**Freeze** on a group saves its place as it is shown, in every rule, so it stays between the same neighbours when the data
changes. A place whose neighbour is missing from the data passes to that neighbour's own place, and when there is none the group
goes to its natural place and the saved place applies again when the neighbour is back. **Reset** or **Drop** removes the
group's place, and the other groups do not move.

The order is a display fact: it is no part of what is computed, and changing it asks the server for nothing.

(grouping-order-plots)=
### Order and names from a plot

A plot that lists the groups of a grouping shows them in the grouping's order unless the plot sorts or clusters them
itself (the strip then says so: "This plot's sort wins here"). Its input has a **Names and order** section (**Order of the
groups** in a Cell-Gene Plot) with two buttons.

**Edit names and order…** is for an input that is a column of categories rather than a grouping. It makes a grouping of that
one column beside the plot, uses it for the input and opens its list, so the plot looks the same, and the names, colours and
order you set there reach every panel. From a factor of a grouping of two or more factors, the same button turns that factor
into a grouping of its own. Groupings nest up to 4 deep; at the limit the button says so. The choice of
levels moves along: levels the input leaves out (**Leave out**) are left out of all groups in the new factor too, so the plot
stays the same and the grouping counts their cells as "in no group". Levels counted as "other" stay one group.

**Use this order in the grouping** is for an input that is a grouping, when the plot shows a different order from the
grouping's (a Count Plot's **Sort by height**, a Cell-Gene Plot's clustering). It writes the order the plot draws into the
grouping as one step that its **Undo** takes back, and the plot says "Order of 'Count Plot 1' used: 3 groups moved." Only the
groups that were out of place are saved, and the others stay automatic. Groups the plot does not draw (0 cells, or off) keep their
places.

**Export CSV** downloads the list (key, name, cells and share), or the cross-table.
**Export cells** downloads every cell shown with its group, up to 1,000,000 cells.
**Ring pie** opens a {doc}`cell-count-plot` beside the panel: a pie with one ring for each factor, then the groups ({ref}`Pie <count-pie>`). If that plot is already open, the button shows it (its tile is marked for a moment) instead of opening another; a plot switched to another mode or grouping no longer counts. With one factor the button is greyed out, and so it is when every group is turned off, and each says why when you point at it.

**Settings** (a button in the toolbar; its pop-over holds):

- **Separator** between the level names of a group, `|` by default (`B cell | Old`).
- **Small groups under** 10 cells: **Keep** them (the default; they are marked), **Collect** them into one group
  "Small groups (under 10 cells)", or **Hide** them (their cells go in no group; the status line says how many cells that
  is, "hidden: their 104 cells are in no group").

**Methods ▾** (a button in the toolbar) sets how the statistics over a group's cells are computed, for every plot
that reads the grouping and on every layer. Plots still choose the statistic and the layer themselves; nothing here
limits what they can pick. The pop-over lists each statistic with its definition: **Z-score mean**, **Mean**, **Fraction of
cells**, **Mean of expressing cells**, **Sum** and **SD**. Two statistics have parameters of their own, listed under them:

- **Clip at ±** (under **Z-score mean**; 10 by default, any number above 0, or off): each gene's z-score is cut at plus and
  minus this value before the average, so one rare gene cannot dominate it. It is the Gene Signature's control, with
  the same words ({doc}`gene-signature`). Untick the box to leave the z-scores unclipped; the number is kept for when you
  tick it again. Only the z-score mean reads it: the Cell-Gene Plot's z-score rows and a Gene Plot coloured by a group's
  z-score mean are asked again at the new clip. A Cell Table's **Methods ▾** has the same row for the z-score mean of
  its cells.
- **Expressed above** (0 by default, any number from 0 up): a cell counts as expressing when its value is above it.
  Type a number and press **Enter**, or leave the box; a value that is not a number from 0 up is refused with the
  reason and the box goes back to the value in force.

Each change is one step that **Undo** takes back. The groups stay as they are (the threshold is not part of what makes
them), and every Cell-Gene Plot on the grouping reads its genes again at the new threshold, unless a measure of that
plot sets its own ({doc}`cell-gene-plot`). The foot of the pop-over says which plots read the grouping and with what
("Used by: Cell-Gene Plot 1 (mean · logged, fraction of cells · counts)"), and **Reset to defaults** puts every parameter
back. While a parameter is not at its default the button carries a dot and its tooltip names the setting
("expressed above 2", "clipped at ±5", "not clipped"). **Escape**, the **×** or a click outside closes the pop-over; opening it moves nothing in the
panel.

Names are made in the browser from the levels and their renames; two groups that end up with the same name get
`(2)`, `(3)`.

```{figure} ../_static/screens/user-guide/grouping-crosstable.png
:class: screenshot
:alt: The group list switched to Cross-table: cell types in rows, Mid, Old and Young in columns, with the cell count in each cell.

**Cross-table** shows two factors as a table of cell counts.
```

### Colours

One grouping has the same colours in every panel: the group list, a Cell Plot coloured by it (large plots too), the
Cell-Gene Plot's strips and their legend, the rings of a Cell Count Plot's pie, and a Cell Count Plot split by it. Nothing is asked of the server when you
change a colour, and the change is one undo step.

**Factor colours.** A categorical column takes the colours the dataset stores for it (`uns["<column>_colors"]`, used
when it holds at least as many colours as the column has categories, as scanpy does; each category keeps its colour
whichever cells are shown). Otherwise it takes the app's group colours in level order. A factor added after others continues the default colours: it starts where the earlier factors' colours end (a column with 6 categories is followed by a factor starting at colour 7), so two factors of a grouping do not share default colours in the group list, the strips, the Count Plot's rings or any other plot. A later binned factor takes the next sequential map (magma, then cividis, then plasma) where viridis is taken. This is chosen once, when the factor is added, and stored with it (**Default colors, from color 7** in its palette menu): reordering, adding or removing other factors, filtering and unticking levels never move it, and **Palette** ▸ **Default** takes it away. Groupings made before keep the colours they had, and a grouping opened from a saved link, session or panel set is never recoloured; a factor you add to one gets its start by the same rule. The first factor of a grouping, and the groups' own default colours, start at the first colour as ever. A binned factor takes a
sequential map (viridis) over its bins, in order. In a factor's **Edit ▾** pop-over, **Colors** has a **Palette**
(**Dataset colors** when the column has them, **Default**, or a named palette; a binned factor offers sequential maps), a
colour swatch on each level that opens the browser's colour picker, and **Reset colors**. A factor's palette does not
change a Cell Plot coloured by the bare column: that plot has its own palette menu. Every palette menu (this one, the
grouping's, the Count Plot's and the Cell Plot's) lists its palettes as strips of colours, as long as the palette, with the number
of colours at the right and the colour-blind-checked colours underlined.

**Group colours.** A grouping of one factor shows that factor's colours. A grouping of several factors has its own
palette in group order. A grouping of more than 64 groups used as the colour of a plot is drawn in at most 64 colours: its own colours count only when chosen (Dataset colors, a colour set on a group, or a named palette), and the first 63 groups in the grouping's order keep them while the rest are drawn together as other ({ref}`many-categories`); a grouping left on the default palette draws all but its first 63 groups as other. Under **Settings** ▸ **Colors**, **Color groups by** chooses
**Own palette** (the default) or one of the factors, so that every group takes the colour of its level of that factor;
**Palette** is shown for every grouping and is never disabled: it changes the palette that colours the groups now (the factor's, for a
grouping of one factor or one coloured by a factor, labelled **Palette of** that factor; the own palette otherwise), and walking its list
with the arrow keys previews each palette until you press **Enter** (**Escape** puts the colours back). Colours you set by hand keep winning over a palette; a note under the
menu counts them, with a **Reset group colors (n)** link; **Reset group colors (n)** removes the n colours you set by hand; and **Reset group names (n)** removes the n names you gave to groups, keeping their colours (one undo step, no recompute). A factor's own **Reset names**, beside its **Reset colors**, does the same for the names of its levels. Click a
group's swatch in the group list, or press **Enter** or **Space** on a focused row, to give that group a colour of its
own; it wins over everything else. That colour is kept under the group's generated name (its level labels joined by
the separator), not its place in the list: when another dataset, another factor or moved bins leave no group of that
name, the colour applies to no group and is kept, and it applies again as soon as a group of that name is back. A Cell Count
Plot's level palette (under its **Values ▾** button) and a Cell Plot's own palette select still recolour that plot alone.

**Shades of the first factor.** With two or more categorical factors, **Color groups by** also offers **Shades of** the first
of them, by its name: every group takes a shade of the colour of its level of that factor, so that the groups of one level
look related. The first group of a level has the level's colour itself, and the others follow in the stored order of the
levels; sorting or moving groups changes the legend's order and no colour. A binned factor is never the one the shades are
of, wherever it stands, but its bins count as groups. Turn the factors round and the choice stays, now with the new first factor. Remove one so
that fewer than two categorical factors are left and the groups have their own colours again; one **Undo** brings back the
factor and the choice.

Notes under **Colors** say where shades cannot tell groups apart: a level whose colour has no hue has gray shades, two
levels of similar colours have shades that look alike (looked for up to 64 levels), and a level with more than 15 groups repeats its
shades. A group's place is counted among all groups of its level, so it keeps its shade with a cell subset on and whatever is done
with small groups. The page asks once for all groups where some are left out, and says **Shades may still change** at the plot
until they are there; downloads and copies wait for it. Where they cannot be had (a table as a factor, or a grouping that takes long
to compute), the shades go by the groups shown, the plot says so, and they can change when other cells or groups are shown.
AnnZarro before 0.9.13 draws such a grouping in its own colours.

The settings are stored in the recipe (`colors` for palettes, `groupOverrides` for single groups, only what is not at
its default), so a link or a panel set carries them and a link made before colours existed opens unchanged. They are no
part of what is computed.

```{figure} ../_static/screens/user-guide/grouping-settings.png
:class: screenshot
:width: 40%
:alt: The Settings pop-over of a Cell Grouping, with a Groups section (separator, small groups under, keep, collect or hide) and a Colors section (color groups by, palette and two Reset links).

**Settings**: the separator and the small-group rule, and the group colours.
```

### Cells in no group

A cell is in no group when a rule leaves it out: a level unticked with **Leave out of all groups**, a table factor
without its `not in` level, a hidden small group, or no value under a rule that leaves those out. A cell without a
value otherwise gets the level `<name> no value` (a missing category, a NaN, a value at or below 0 under log-spaced
bins without the zero bin). Cells in no group are drawn as missing ("Not in any group") wherever the grouping colours
a plot, and enter no statistic.

## Use a grouping

| Where | How |
|---|---|
| **Cell Plot** colour, x, y, z and hover | Choose **grouping**, last in the first select after obs, obsm, obsp and layer, then the grouping in the list that follows; **New grouping…** ends it. There is no layer box. (Hover has its own **Groupings** list.) Colour draws one legend entry per group, in group order, with the grouping's colours, and every categorical legend option applies. The hover reads `Grouping 1: B cell \| Old` |
| **Cell Plot** colour, x, y and z, by a cell table | In the same **grouping** list, after the groupings, **Cell tables** lists every cell table, open or closed. The plot then has two levels, **in Table 1** and **not in Table 1**, read from the rows the table passes now; nothing is asked of the server. A table that has to be built first leaves the points uncoloured and says so, with **Build filter** where it asks. This is a different thing from the Table filter row, which greys or removes cells whatever the colour is; both can name the same table. Hiding an entry in the legend is kept by its id (**in** or **not in**), so a renamed table keeps it. A cell table lists its cells only in a regular plot: above the large-plot threshold the plot says so and asks for a subset |
| **Cell Table** | **Columns** lists **Cell groupings**. The column shows each cell's group, sorts in group order and filters with **Equals** like a categorical column |
| **Cell-Gene Plot** | As **Groups** ({doc}`cell-gene-plot`) |
| **Cell Count Plot** | As X, Y or **Color by**: choose **grouping**, then the grouping or a cell table; there is no aggregation button and no layer box. One group of it is also a set ({doc}`cell-count-plot`). On a pie, **Rings ▾** can draw its factors as rings, one ring for each factor, and its groups as a last ring ({ref}`Pie <count-pie>`) |
| **Another grouping** | As a factor: its groups become the levels |

A grouping chooses no statistics for the plots built on it: each plot lists every statistic and every layer itself
({doc}`cell-gene-plot`). The grouping sets how they are computed, in **Methods ▾**: a Cell-Gene Plot built on it reads
its **Expressed above** unless a measure sets its own.

From any of them, **Open grouping** opens the grouping's panel beside it.

**Large plots.** In large-plot mode (more than 1 million cells drawn) a grouping can colour the plot, as a categorical
column can, but not be an axis. The browser holds one byte per cell for up to 255 groups (two above), counted by the
memory guard like a categorical column; a plot whose groups would not fit is refused before anything is asked.

**Loops.** A grouping built from a table that filters on that same grouping would depend on itself. Menus mark such a
choice and say why; a loop that arrives in a link computes nothing and names the panels involved, and one made by your
last edit offers **Undo** in the grouping. A table may still *show* a grouping column built from it, with a note, but
cannot filter on it.

## Computing, waiting and limits

Edits follow the cost tiers of scores. Each edit is applied a moment after you stop editing, and plots using the
grouping show that they are updating until the new groups are there; an edit made meanwhile replaces the one being
computed. Past a minute the panel asks first ("Grouping 95.6M cells will take about 2 minutes."), and past 10
minutes it refuses, saying why, with **Try anyway** where the server allows a longer run (a tried run stops by itself
at the server's limit, 30 minutes by default). What each notice says, and every way out, is on
{doc}`long-computations`. While the grouping computes, its factors stay editable and the plots that use it say that they wait, with a badge in the bar under the old drawing, which stays as it is. Grouping by obs columns is fast at any size; a gene of a layer stored by cell (CSR), a wide obsm
column and a score cost more, and the estimate counts them.

The numbers are the default limits. An administrator can change `limits.groups` and `limits.obsp_source_max_cells`; `limits.partitionings` (the factors) is
set the same way ({doc}`../deployment/resource-limits`, {doc}`../reference/configuration`). A server with other limits shows other numbers in its messages.

| Default limit | Value | What happens |
|---|---|---|
| Factors (`limits.partitionings`) | 8 | **Add factor** is disabled: "A grouping holds up to 8 factors. Remove one first." |
| Levels of a factor (`limits.groups`) | 2,000 holding a cell | Refused with the count; tick levels, bin, or use a subset |
| Groups (`limits.groups`) | 2,000 | Nothing is computed: "6,840 groups: a grouping holds up to 2,000. Nothing was computed.", with a button to choose the levels of the largest factor |
| One group per cell | 2,000 cells shown | "One group per cell needs at most 2,000 cells shown; 8,090 are shown. Use a subset, or bin a numeric value instead." |
| Table factor | 1,000,000 cells shown | The table cannot be built |
| Neighbors of a cell (`limits.obsp_source_max_cells`) | 1,000,000 cells in the dataset | Refused, as an obsp row is in a Cell Plot |
| Bins | 1,000 per factor | Checked where you type |
| Groupings inside groupings | 4 deep | "Groupings can use groupings at most 4 deep. Use a column of a deeper grouping instead." |

A source the dataset does not have (after switching datasets, or in a link from another dataset) is kept and marked
"(not in this dataset)", and nothing is computed until you replace or remove it.

## Close, reopen, share

A grouping outlives its panel exactly as a signature does: close the panel and the grouping is still listed, closed,
and still used. **Open grouping** or the panel chooser reopens it. Deleting a grouping that plots or tables use says
how many, and asks a second press. **Duplicate** in the panel chooser makes an independent copy.

Links, panel sets and history hold the recipe only: the factors, their bins and the levels they remember (`unticked`, `ticked`,
`fixed`; a link from before 0.9.1 with `levels` reads as a fixed list and is not rewritten until you change it), renames, the
separator, and the small-group rule. A build before 0.9.1 knows none of the three keys, so it keeps every level of such a factor, and the
grouping has more groups than its author saw: the first difference to expect when an older version opens a newer link. No group, edge computed from data or count is ever stored, so a link
recomputes the same groups from the same data. Edges taken from the cell subset follow the subset of whoever opens
the link; freeze them to send fixed bins. A grouping saved before **All cells** became the default, with no choice made,
now takes its edges from all cells. A build that does not know the check **Only the cells that the factors above keep**
ignores it and takes the edges from its whole population.
