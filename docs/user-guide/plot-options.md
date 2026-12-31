# Plot options

**Plot options** (the last button of a plot panel's toolbar row, under its controls) sets how the plot
looks on screen and in an export. It never changes what the plot shows. Its settings belong to the
panel: they are kept in panel sets and share links, and a link that lacks an option draws that
option's default.

It opens over the plot and leaves the panel's layout as it is. It closes with its button, its
**×**, Escape (from anywhere on the page) or a click outside it; Escape and **×** put the focus
back on the button. Every plot panel has the same pop-over and the same toolbar row: the panel's own
buttons first (for a Cell Plot or a Gene Plot **3D**, **Equal aspect** and **Highlight focused cell** or **Highlight focused gene**), then **Undo**
and **Plot options** at the right end ({ref}`interface-toolbar`). **Undo** takes back the plot's last change (Ctrl+Z, Cmd+Z on a Mac, is the Undo of the whole view, {ref}`interface-view-undo`); the zoom is not a change.

The menu has ten groups, described below in the order the menu shows them, the same order as in
the Cell-Gene and Cell Count Plots. A group opens and folds with a click, and the menu opens again
as you left it. Only **Export** is open the first time. Each group with options has a **Reset**
that puts that group's options back to the built-in look and leaves the others.

```{figure} ../_static/screens/user-guide/plot-options-menu.png
:class: screenshot
:width: 35%
:alt: The Plot options menu with ten groups: Presets, Text, Background, Axes, Points, Focused cell, Legend, Margins, Export (open, with the format buttons and size), Apply.

Plot options with its ten groups. Every group starts folded except Export.
```

**Dragging a slider.** Press a slider in Plot options and drag: the pop-over hides except that row, so you can see the plot change underneath; release and it comes back. The plot follows the thumb, one drag is one undo step, and **Escape** during a drag puts the value back. Keys and a click on the track hide nothing.

## Recipes

**A figure for a paper**

1. Click **Publication** in **Presets**.
2. In **Axes**, set **Ticks per axis** if five is not what you want. For spatial or
   embedding coordinates, switch on **Equal aspect** (the panel's button) and then **Scale bar**.
3. In **Margins**, adjust the margin if the labels are cut off or there is too much white.
4. In **Export**, set **Width** and **Height** and click **SVG** or **PNG** ({doc}`export`).

**All panels look the same**

Set one plot up, then open **Apply**, click **Apply to other Cell plots** (**Gene plots** in a Gene Plot), then **Apply**. Every other
plot of the same kind takes the look. Do this after the look is final: it replaces theirs.

**Every plot looks the same, and stays so**

(session-default-style)=
Set one plot up, open **Apply** and click **Make this the session default** (the
group shows **On Default** or **Own style**). That look is now what **Default** means for this
session, for plots of the same kind (cell plots and gene plots each have one).

- **A plot is on Default** when it was made from the chooser (a new plot, a split, the bottom of the
  page, a duplicate of a plot on Default) or when you pressed the **Default** preset on it. A plot on
  Default follows the session default: those open now take it when you set it, and take the new look
  whenever you change it. A plot whose look you changed in Plot options, copied with **Apply to other
  plots**, or set with another preset has a look of its own and does not move. Pressing **Default**
  on it puts it back on Default. The group says which one a plot is, in those two words.
- **Default** is the built-in look when there is no session default, and the session default when
  there is one; the tooltip of the preset says which.
- **Back to built-in**, under the button, ends the session default: plots on Default go back to the
  built-in look. So does **Close all** with **Also clear everything this site stored in this browser**
  ticked; without the tick the default stays.
- The default is the same look **Apply to other plots** copies (colours, axes, ticks, text, margins,
  legend, colour bar, scale bar, Not in table, the focused marker and the export size), never what
  the plot shows. A colour you left on the app theme stays on it. The scale bar still needs Equal
  aspect, so it shows only on a plot that has it. A look that is the built-in one is no default. A default set while no panel is open is not kept over a reload in a fresh tab.
- A plot saved on Default (in a panel set, the autosave or a share link) opens on Default, and
  follows the default of the session it opens in. The session carries the default with it: a reload of
  the tab keeps it (the tab's session storage; a new tab starts without one), and the autosave, a
  share link and a saved panel set hold it ({ref}`panelsets-session-style`,
  {doc}`share-links`). A plot saved before this existed has a look of its own.

**A dark plot**

The plot follows the app's light or dark theme by itself. To keep one look in either theme, press
**Publication** (a white figure), or choose the colours you want: a colour you choose stays as it
is in either theme, and its **Auto** button hands it back to the theme.

## Presets

**Publication**, **Bare** and **Minimal** set every option of the look, so the result is the same whatever you changed before:
the values below, and for every other option its default (the scale bar, **Not in table**, **Focused cell**, the legend and
the colour bar settings, the hover spikes and so on). They leave the export size and scale, the point size and opacity,
the axis direction and what the plot shows alone.

- **Publication** sets a white background and black text and axes (kept in either app theme), no grid and no zero lines, tick marks with about five
  ticks per axis, Arial at 16 px, axis lines of 1.5 px, margins of 70 px left and right, 40 px
  top and 60 px bottom, and a colour bar 40 % long with three ticks. It also resets the
  legend position and the other look settings to those of a new plot, the scale bar off included.
- **Bare** draws only the points, for figures and overlays: no margins (the plot fills the whole panel),
  legend, colour bar or scale bar, and no axis lines, tick marks, tick labels, axis titles, grid or zero lines. It is only
  a set of Plot options: each of those is a control you can tick again, and ticking one draws it. Everything else is the
  default (background colour, font, line widths and so on), which puts the hover spikes of a 3D plot off. The point colours, size
  and opacity, and what the plot shows stay. **Default** undoes it.
- **Minimal** is Bare with its legend: the same, with no axes, grid, zero lines or scale bar and no margins, but the legend
  stays, and so does the colour bar of a numeric colour (it is the legend of numbers). The legend makes the room it needs
  at the edge of the panel by itself. On a 3D plot it is the same as Bare, with the legend. Like Bare it is only a set of
  Plot options, so ticking Grid or Axis lines again draws them. It is on the Cell Plot, Gene Plot, Cell-Gene Plot and Count Plot.
- **Default** puts the plot on Default ({ref}`the session default <session-default-style>`): the built-in look, or the
  session default when one is set, with every colour following the app theme again. It resets the whole look
  that **Apply to other plots** copies: grid, axes, tick count, font and text size, line widths, margins,
  legend, colour bar, the scale bar, **Not in table**, **Focused cell** and the export size. What the plot
  shows, and the **Points** size and opacity, stay.

A preset is a starting point: change anything afterwards.

## Text

**Font** (Open Sans, the default, which ships with the app and is in exported images too; Arial, Times New Roman, Courier, Georgia, Trebuchet MS or Verdana; the same list on every plot), **Font size (px)** (8 to
24; 12 by default; 6 to 36 in the Cell-Gene and Cell Count Plots) and **Text color**, with **Auto**.

(plot-colours-theme)=
## Plot colours and the app theme

The plot's background, grid, axis lines, zero lines, text, 3D backdrop, the grey of the Not in
table points and the fill and edge of the focused marker follow the app's light or dark theme ({ref}`colour-theme`), **for every colour you
have not set**. This is the rule:

- A colour you choose (a colour box in Plot options), or the **Publication** preset, is
  **kept** when the app theme changes. The plot's other colours keep following.
- Each colour's **Auto** button hands that one colour back to the theme (it shows as pressed while the
  colour already follows). The colour box always shows the colour on screen.
- The scale bar takes the text colour, so it follows the theme until you set the text colour.
- Only the colours you set are stored in panel sets and share links, so a link opens in the
  theme of whoever opens it, with your colours where you set them. A link saved by an earlier
  version stored every colour; a colour in it that equals the old light default counts as not set
  (it looks the same in the Light theme and follows the theme in the Dark one), any other colour
  stays as saved, including a whole dark palette an earlier version pinned.
- Colours of the data (palettes, colour scales) do not change with the theme.

An export uses the colours on screen. For a figure in a paper, switch to Light (or press
**Publication**) before exporting.

## Background

What is drawn behind the data.

- **Background**, the colour of the plot background, with **Auto**.
- **3D backdrop** (3D plots only): the switch, and **3D backdrop color**, with **Auto**.

Both follow the app theme until you set them ({ref}`how plots follow the app theme <plot-colours-theme>`).

## Axes

```{figure} ../_static/screens/user-guide/plot-options-axes.png
:class: screenshot
:width: 35%
:alt: The Axes group open, from Grid lines down to the Scale bar switch, its Scale bar size slider at 100 % and the Scale bar unit box.

Axes, with the scale bar on.
```

In the order of the pop-over:

- **Grid lines** and **Grid color**, and **Grid line width (px)** (0.1 to 10).
- **Axis lines**, **Axis color** and **Axis line width (px)**.
- **Zero lines**, **Zero line color** and **Zero line width (px)**.
- **Axis titles**, **Tick labels** and **Tick marks**. **Tick marks** is independent of **Tick labels**: until you set it, the marks follow
  the labels. Each colour has **Auto**.
- **Ticks per axis** asks for about that many ticks on each axis (2 to 30). Empty is automatic.
- **Hover spikes** (3D plots only) draws the lines to the three axes from the point under the pointer. Off by default; tick it to draw them. The presets put it back off.
  Plotly treats it as a hint and picks round values near it.
- **Flip y** (y grows downwards) and **Flip x** (x grows to the left) run an axis the other way; in a 3D plot they turn the scene's x and y axes, and **Flip z** (3D plots only) turns the z axis, all without redrawing the points or moving the camera.
  Spatial coordinates are often read with y growing downwards, as in the image the cells were
  taken from: switch **Flip y** on and the plot matches it. The flip belongs to this plot. It
  stays through zoom, pan, **Reset axes** and a double click, works with Equal aspect and the
  scale bar and in large-plot mode, is part of an export, and is kept in sessions, share links
  and panel sets. A link made before this option opens unflipped. It is a view setting, not a
  look: **Apply to other plots**, the presets and the session default do not copy or reset it.
  A line drawn with the table's Line filter
  ({doc}`tables-and-filters`) filters the side you see, so it works on a flipped plot.
- **Scale bar** (off by default) draws a bar with a label such as `200` in a corner of the plot.
  The length is the round number (1, 2 or 5 times a power of ten) of coordinate units nearest a
  fifth of the width in view, so it gets shorter as you zoom in and is redrawn when the panel is
  resized. The bar and its label take the text colour. **Scale bar size (%)** (25 to 400, 100 by default)
  scales the bar's length together with its line and label. **Scale bar unit** is an optional text after
  the number (up to 20 characters, for example `µm`) for when the coordinates are in known
  units. **Scale bar corner** offers bottom right (the default), bottom left, top right and top left.
  A scale bar is only true when a unit is as long on y as on x, so it needs **Equal aspect** (the
  panel's button) and a 2D plot; otherwise its controls are greyed out and say why. Turning Equal
  aspect off switches the scale bar off, and turning it back on does not bring the bar back. The
  bar is part of an export. See {doc}`spatial-coordinates`.

## Points

The **Points** group holds **Drawing mode** (Cell Plots of more than a million cells only) and how the grey points of a table filter (**Not in table**) look. They get no legend entry.
See {doc}`tables-and-filters`. The group's **Reset** puts the grey points back. The point size and the opacity are in the
panel's own controls, side by side ({doc}`cell-and-gene-plots`).

- **Drawing mode**: **Auto (large-plot mode for many cells)** or **Normal plot**, which draws up to 5 million cells as a normal plot and brings back extra hover columns,
  categorical axes and stepping through overlapping points, at the cost of memory and time ({ref}`drawing-mode`). It is a view of the plot, like the flips, so
  **Apply to other plots** does not copy it. The control is shown only in a Cell Plot, and not when the server turns the choice off.
- **Not in table: size (x auto)** is a multiple of the size they get automatically from their own count (0.1 to 20; 1 by default).
- **Not in table: opacity** (0.05 to 1). Empty is automatic.
- **Not in table: color**, grey by default, with **Auto**.

**What automatic means.** With **auto** in the panel's **Size** and **Opacity** controls, the opacity follows how crowded the
points are: it is chosen so that the densest parts of the plot show about 86% of full colour, from the number of points in view, the
size they are drawn at and the area they cover. A plot of a few thousand points stays close to opaque, a crowded one is fainter,
and the lowest value is 0.02. A 3D plot is translucent by default for the same reason. With **Equal aspect** the cells fill only
part of the plot, so the automatic size and opacity use that part of the area. A size or opacity you set is kept. The server's
administrator sets the automatic look for the whole site with `ui.defaults.auto_opacity_level` (how opaque crowded plots are drawn)
and `ui.defaults.auto_size_scale` (a multiplier of the automatic size): {ref}`admin-plot-display`.

## Focused cell

The **Focused cell** group (**Focused gene** in a gene plot) sets how the marker on the focused
cell looks while **Highlight focused cell** is on ({doc}`focus-and-lock`). Without changes it is an
open circle five times the point size, drawn by a 2 px edge that is black in the light app theme
and white in the dark one.

- **Size (x points)** is a multiple of the point size (0.1 to 50; 5 by default), so the marker
  keeps its proportion when the point size changes, by hand or automatically. It is a slider with
  a box beside it for a typed value, like **Edge width**; dragging either slider hides the
  pop-over, so you see the marker change.
- **Opacity** (0.05 to 1). Empty is opaque.
- **Edge width (px)** (0 to 20; 2 by default). 0 draws no edge.
- **Fill color**, red by default (shown once **No fill** is off), and **Edge color**, black (light theme) or white (dark theme)
  by default, each with **Auto**. A colour you choose stays as chosen in either theme; one you
  leave alone follows the theme.
- **No fill** is on by default: the marker is an open circle, its edge alone, in the edge colour
  and width, with the plot showing through the middle. Switch it off to fill the marker. Switching it on raises an edge width under 1 px to
  1 px, and the width cannot go below 1 px while it is on, so the circle always shows. The fill colour is kept for when No fill is
  switched off, and **Auto** still only returns the colour to the theme.

The hollow ring of a focused cell the subset does not show ({ref}`focus-outside-subset`) takes the
size, the opacity and the fill colour as its line colour, with the edge width as its line width
(at least 1 px), with or without **No fill**, the same in 2D and 3D plots. The marker is part of an export, PNG and SVG,
and **Apply to other plots** copies it.

## Legend

- **Show legend** and **Position** (right, left, top or bottom; **Legend position** in a Cell Plot). A legend on top or at the
  bottom lies outside the axes, below the x-axis title at the bottom, and the margin grows to make room.
- For the legend of a categorical colour: **Title** (on by default; **Legend title** in a Cell Plot), **Dot size (px)** (2 to 16;
  empty draws the 12 px dots of the default legend, whatever the points' size) and **Columns** (1 or empty is one column). The group's **Reset** puts them back. The entries read down the columns in order
  (the first column takes the first ceil(n / columns) of them), with the title above the first one.
  The columns sit side by side, never wrapping or stacking, each as wide as its longest label, with
  a **Column gap (px)** between them (0 to 80; empty is 24). They take at most 60 % of the width of the
  graph (of the plot's width for a legend on top or at the bottom); labels that would need more are
  cut short with an ellipsis, so the plot keeps its room. A click on an entry hides that category
  alone, and a double click shows only that category, from any column. They work on 2D, 3D and large
  plots, and with the legend at any position. **Title size (px)** (6 to 48;
  empty is 2 px above the text size) and **Title gap (px)** (0 to 80, added to the 2 px Plotly leaves; empty is
  one blank line) set the title's size and its distance to the first entry in true pixels. **Title align** puts the title's left edge at the legend's markers (**Markers**) or at its labels (**Labels**), or centres it (**Center**) or ends it at the right (**Right**) across all the columns; **Auto**, the default, is Center for a legend above or below the plot and Markers beside it, and a choice you make stays whatever the position. In an empty
  number box the arrows step from the default the box shows.

- **Entries, at most** (under **Columns** and **Column gap**) sets how many entries the legend lists, with an **All** tick beside the number. Tick **All** to list every entry; the box is then switched off, with the reason "All entries are listed." Untick it to type a number from 1 to 500. The defaults are what each plot has always listed: 25 in a Cell Count Plot, 20 in the strip legends of a Cell-Gene Plot, and every entry in a Cell Plot and a Gene Plot. Past the number, the legend lists the first entries in its own order and ends in a line **+ 12 more** (the number of entries it does not list). Hover that line to see the names it hides (the first 30, then "and 14 more"); a click on it does nothing. A shorter legend is a view only: the plot still draws every cell, bar, slice and point, with the same colours, hover and CSV. An entry that is not listed keeps its state: a level hidden with the legend (or in the **Color by** row's list) stays hidden, the status strip still counts the cells it leaves out, and a double click on a listed entry hides every other level, listed or not. In a pie of rings the number applies to each ring's section on its own, and the headings are not counted. In a Cell-Gene Plot set to **All**, a tile too small for every line ends in "+ N more" and its hover says there is no room: enlarge the plot, or give the legend more **Space**. An exported image holds the legend as **Plot options** show it, "+ N more" line included; tick **All** to export every entry. **Columns** deals the listed entries and the last line into the columns; with **All** the Cell-Gene Plot's legend may wrap into as many columns as **Columns** allows (8).
- A legend longer than the plot scrolls on screen; an exported image (SVG or PNG, as shown or full)
  always holds the whole legend, and is made taller when the legend needs it.
- **Color bar**, for a numerical colour, has its own **Color bar position** (right, left, top, bottom, or
  **With the legend**, the default, which follows the legend's position), a **Color bar length (%)** from 10 to
  100 of the plot's height (or width when horizontal; 100 by default) and **Color bar ticks**, the
  tick count (2 to 30; empty is automatic). A colour bar on top or at the bottom lies outside the
  axes (below the x-axis title at the bottom), and the margin grows to make room for it.
- The plot's modebar sits in the top right corner of the plotting area, so a legend or colour bar
  placed beside the plot does not cover it.

## Margins

One slider and number box set all four sides in pixels (0 to 200). A new plot has 80 px left and
right, 30 px at the top and 60 px at the bottom; the slider shows the top value, and moving it sets all
four sides to it. **Set each side separately** shows a box for **Top**, **Bottom**, **Left** and
**Right**; switching it off again sets all four to the top value. The group's **Reset** restores the
defaults.

(plot-options-export)=
## Export

**Copy Python** and **Save Python** give a Python file that draws this plot again:

```python
# AnnZarro 0.10.0. Needs: pip install "annzarro==0.10.0", and Chrome, Chromium or Edge.
import json

from annzarro import export_panels

DATASET = '/data/pbmc3k.zarr'  # where the dataset is on the computer this runs on
if not DATASET:
    raise SystemExit('Put the path of the dataset on the computer this runs on.')
VIEW = json.loads('…')  # this plot's view
result = export_panels(DATASET, VIEW, panels=['cell-plot-1'], formats=('png',), width=1200, height=800, scale=2, background='transparent', out="figures", yes=True)
```

The file holds this plot's view and the panels it reads (a filtering table, a grouping, a gene signature), with the size set
under Export, and the PNG it writes is the one the **PNG** button gives. The path of the dataset is written only where
AnnZarro is yours alone: the desktop app, or a server you started for yourself on this computer, also with sign-in when it
has one account and no proxy was ever seen. On a shared server, with more accounts or behind a proxy the file asks for it. Where visitors may connect agents, only the unlocked page of the
owner gets it. A dataset at a web address cannot be read by the export yet; the file
says so. The file holds the names your view holds (cells, genes, categories, titles), so share it as you would a share link.
On a plain-http page (a server reached without https) a browser takes no copy once it had to wait for the file: **Copy
Python** then says that the code is ready, and a second press copies it.

### A short script with matplotlib

A **Cell Plot**, a **Gene Plot**, the dots and heatmap of a **Cell-Gene Plot** and the bars, histogram and heatmap of a
**Cell Count Plot** have a second pair, **Copy plain
Python** and **Save plain Python**. The script draws
the plot with matplotlib and needs no AnnZarro and no browser: `anndata`, `zarr` (`h5py` for an `.h5ad` file), `matplotlib`,
`numpy` and `pandas`. It is short and meant to be edited: its colours, titles, size and point size are written at the top.
It reads only what the plot uses.

Fonts, frame and the place of the legend are matplotlib's; everything else is as in the plot, or the page says why it cannot
write it. Long group names make the figure wider rather than the plot smaller. Groups you have hidden are left out, their
number is noted. Where the figure shows a sample of the cells, the script takes the same ones and says of how many. When the
data has changed a little, it draws what it can and warns: another number of cells or genes, a group or the focused cell or
gene that is gone, other groups than before.

The script holds the path of your dataset (its name alone where the path is not shown) in its first setting, `DATASET`, and
the number of cells or genes. It names the columns it reads and the genes and groups of the plot, also where a
legend, the labels or the titles are switched off, and the line beside the buttons says so; hidden groups are only
counted. It names the cell whose values it reads and, where it draws the ring, the focused cell or gene. Somebody who came by a share link does not get
it.

It is not written, and the page says why, for a 3D plot, a plot a table filters, a sample that is filtered or balanced,
values from a gene signature, a grouping, a table, group statistics or a cell-by-cell matrix, an axis that holds groups, more
than 64 groups, a scale bar, cells outside the colour range left out, a shortened legend, a zoomed Cell-Gene or Cell Count Plot, a dataset read from a web address,
and plots with very many points. Other plot types do not have it yet.

For a **Cell-Gene Plot** the script computes each group's statistic from your data, with the genes and groups in the
order shown (a clustered order too, without its trees). It is written for single genes as rows and one cell column as the
groups. A group of few cells is marked “small” as in the plot. It is not written for boxes, violins or swarms, gene sets or gene panels as rows, a Cell Grouping panel's groups,
z-score means, totals, dendrograms, extra colour strips, a row with a colour bar of its own, or a
column of true/false or decimal numbers.

For a **Cell Count Plot** the script counts the cells and computes the shares and the bins from your data. It is written
for counts and shares of cell columns. It is not written for pies, densities, 2D histograms, Venn or UpSet plots, 3D,
statistics of a column, log-spaced bins, or while a group is switched off in the legend. Where levels you have not
ticked are gathered into “other”, the script counts there every value but the ones it names, and prints how many; it
holds none of the hidden names. A value new to the data is counted there too.

In a Cell-Gene Plot two things look different from the plot. The columns and rows fill the width and height set, so a few genes stand far
apart, and long names make the picture larger than that size. The legend of the dot sizes names other values than the
plot's, each drawn at its own size (reduced by one stated factor where the dots are large).

The **JPEG**, **SVG**, **WEBP** and **PNG** buttons, and **Width (px)** and **Height (px)** (100
to 5000, or to 8000 in the Cell-Gene and Cell Count Plots; 1200 by 800 by default), as in {doc}`export`. **2x resolution** is on by default: PNG, JPEG
and WEBP files are drawn at twice the width and height set, 2400 by 1600 pixels by default, so a
figure stays sharp in print. Switch it off for files of exactly the pixels set. An SVG is vector
and keeps the size set either way.
**Use the size on screen** (under **Height**) sets **Width** and **Height** to the size the whole plot has on screen now, in CSS pixels, once: it is one step to undo, the
numbers stay when the plot is resized later, and a resize still in progress is waited for. It works in 3D too.
**Copy at size on screen** puts the plot on the clipboard as a PNG image at its size on screen, with the **2x resolution** and **Transparent background** of Export, so the paste looks like the
screen. **Copy at export size** does the same at **Width** and **Height**, as the PNG button would give. **2x resolution** only adds pixels: the figure is laid out at the
size, and its text, points, lines and legend keep their size relative to the image at 1x, 2x and 3x. The points of a large plot or a 3D plot are drawn at the Scale too, so 2x makes them sharper, and the image is the same on any screen. **Copy at size on screen** draws them at the Scale times the screen's pixel density. If the browser cannot draw a canvas that big, it says so (or, for **Copy at size on screen**, copies the plot as it is shown, at the screen's resolution; a 3D plot is drawn again at Scale 1).
The key **Ctrl+C** (**Cmd+C** on a Mac) is **Copy at size on screen** for the plot under the mouse pointer, or failing that the plot that holds the keyboard focus; text you have
selected, a text box, an open dialog or a menu keep the key, so Copy works as usual there.

## Apply to other plots

**Apply to other plots** (in the **Apply** group; the button reads **Apply to other Cell plots** or **Gene plots**) copies this plot's look to every other plot of the same kind: cell
plots to cell plots, gene plots to gene plots. The look is the colours, axes, ticks, text, line
widths, margins, legend, colour bar, scale bar, **Points** and **Focused cell** groups and
export size. The menu asks
first (**Apply** or **Cancel**) and then says how many plots it changed; with no other plot of
the kind it says so instead.

Axes, their direction (Flip x, Flip y), colour columns, table filters, subsets, point size and
opacity, Equal aspect and the title are not copied. A plot without Equal aspect does not take the scale bar: it stays off there.

## Cell-Gene and Cell Count plots

The {doc}`cell-gene-plot` and the {doc}`cell-count-plot` have their own **Plot options**, a pop-over with the groups
Text, Background, Axes, Legend, Margins, Export and Apply, each with that plot's defaults (the Cell-Gene Plot draws
no grid, the Cell Count Plot does), and the plot's own groups between them. Its legend groups also set the legend's
**Space**, its **Columns** and **Entries, at most** (with an **All** tick), past which the legend ends in "+ 3 more"; the Cell-Gene Plot's Legend
also sets its size legend's dots (how many, their spacing, a column or a row: {ref}`the size legend's dots <cell-gene-size-legend-dots>`). **Apply to other
Cell-Gene plots** (or Cell Count plots) and the session default work as described above, within each kind. The Cell Plot and
the Gene Plot use the same pop-over, with their own groups (**Points** and **Focused cell**).

## Large plots

A plot with more than about a million cells is drawn in large-plot mode ({ref}`large-plot-mode`).
Presets, **Apply to other plots**, tick marks and count, margins, the scale bar, the colour
bar options (position, length, ticks) and the **Focused cell** group work there as usual (the
focused marker is a circle of the same size, opacity, colours and edge). In the **Points** group, the **Not in table** settings have nothing to
style there (a large plot cannot be filtered by a table); **Drawing mode** is the way to a normal plot ({ref}`drawing-mode`).
