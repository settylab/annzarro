# Export

There are four ways to get a figure or numbers out of AnnZarro: the camera button of a plot
(a quick PNG), the **Export** section of **Plot options** (PNG, JPEG, WEBP or SVG at a size you
choose, or **Copy** to the clipboard), **Export CSV** of a table, and the **Download CSV** or
**Export** buttons of the newer panels ({ref}`export-new-panels`). Because AnnZarro is read-only (except panel sets saved in a dataset, if enabled) and keeps no state of its
own, every exported plot can also be rebuilt later from its panel set or share link, or
recomputed from the store in Python. To make the figures of a whole panel set without opening the app, see
{doc}`headless-export`.

## Quick PNG from the camera button

1. Move the pointer over the plot. Its toolbar appears at the top right of the plotting area.
2. Click the camera, **Download plot as a png** (1).

```{figure} ../_static/screens/user-guide/export-modebar.png
:class: screenshot
:width: 45%
:alt: The plot toolbar: zoom, pan, zoom in, zoom out and reset, then the camera button outlined (1).

The camera button (1) in a plot's toolbar.
```

The browser saves `annzarro_plot.png`, drawn at the **Width** and **Height** of the panel's
**Export** group (1200 × 800 by default) and scaled by 2: the file is 2400 × 1600 pixels by
default, whatever the size of the tile.

## Choose format and size in Plot options

1. Open the panel's controls and click **Plot options**. A pop-over opens over the plot, with its groups
   as sections.
2. The **Export** group is open when the pop-over first opens, with Presets, Text, Legend and the panel's own
   sections (fold it if you do not need it; {doc}`plot-options`).

3. Set **Width** and **Height** in pixels (defaults 1200 and 800), or click **Use the size on screen** to take the
   size the plot has now (once; the numbers then stay as they are). **2x resolution** (on by
   default) doubles both in a PNG, JPEG or WEBP file, so it stays sharp in print.
4. Click **JPEG**, **SVG**, **WEBP** or **PNG** (or **Copy at size on screen**, which puts the image, at the size on screen, on the clipboard instead of in a file;
   **Copy at export size** uses the **Width** and **Height** set above; **Ctrl+C** (**Cmd+C** on a Mac) with the mouse over the plot copies it too, as **Copy at size on screen** does). The file is called `plot_<date and time>`
   with that extension. A PNG, JPEG or WEBP has twice the width and height you set (2000 × 2000
   pixels for 1000 and 1000), or exactly that size with **2x resolution** off; an SVG keeps the
   size you set. Automatic point size and opacity are worked out for the export's own plot
   area, so a larger export is as dense as the plot on screen ({doc}`cell-and-gene-plots`); a
   size or opacity you set is exported as set. A legend longer than the plot makes the image taller,
   so that it is whole; `annzarro export` then says how high the image is and how high it was set.
5. **Transparent background** (under **2x resolution**) is on by default: a PNG, WEBP or SVG leaves the background out, so
   the image has no colour behind the plot and sits on a slide or a web page of any colour. Untick it for an image with the
   plot's own background colour. Only the background goes. Text, axes and grid lines keep the colours you see, so light text
   on a transparent image suits a dark page; for a white page, set **Text color** or press **Publication** first. JPEG has no
   transparency, so its button is off while the box is ticked (untick it to save a JPEG). **Copy** puts the transparent PNG on the
   clipboard (some programs show the clear parts as black when pasting). The coverage notice stays opaque, as it must stay
   legible on any page. The setting is kept with the panel like **2x resolution**, and is stored only when unticked: a link or
   panel set that never set it exports with a transparent background, and one saved with it unticked keeps its opaque background.

The rest of **Plot options** changes how the plot looks on screen and in the export: presets
(**Publication**), background and the plot colours, grid, axis titles, tick labels, marks
and count, axis lines, zero lines, line widths and colours, a scale bar, the font and its size and
colour, the margins, the legend and the colour bar. {doc}`plot-options` describes each group.
An image is exported with the colours you see, so in the dark theme it has a dark background; for a
paper, export in the Light theme or after pressing **Publication**. These
settings are part of the panel and are kept in panel sets and share links.

```{note}
Plots are drawn with WebGL (Plotly's `scattergl` and `scatter3d`) to stay responsive with many
points. In an **SVG** export the axes, labels, legend and colour bar are vector graphics, but the
points are embedded as a bitmap (an `<image>` in the SVG). For vector points, export the data and
draw the figure in Python (below).
```

(export-new-panels)=
## Exports of the newer panels

The Gene Signature, Cell Grouping, Cell-Gene Plot and Cell Count Plot have their own export buttons:

- **Cell-Gene Plot** and **Cell Count Plot**: **Plot options** has the same **Export** section, with **2x resolution** as the
  switch, and **Download CSV** writes the numbers behind the picture:
  one row per gene and group for a Cell-Gene Plot, the counts or shares for a Cell Count Plot ({doc}`cell-gene-plot`,
  {doc}`cell-count-plot`).
- **Cell Grouping**: **Export CSV** saves the groups (name, cells, share) and **Export cells** saves every cell with its group
  ({doc}`cell-grouping`).
- **Gene Signature**: the genes are copied or exported from its list; the score per cell is exported by a **Cell Table**
  with a score column ({doc}`gene-signature`, {doc}`tables-and-filters`).

## When a full-resolution export does not fit

A PNG, JPEG, WEBP or SVG export draws the plot a second time, off screen, at the size you chose.
That second drawing needs about as much of the browser's memory as the plot itself, whatever the
image size: with tens of millions of points it can be more than the tab has left, and a tab that
runs out of memory is closed by the browser ({ref}`browser-memory`). So before it starts,
AnnZarro checks that it fits next to the open panels. When it does not:

- the **JPEG**, **SVG**, **WEBP** and **PNG** buttons are greyed out, and the line under them
  says what the export needs and what is free;
- **As shown (W × H px): PNG, SVG** appears beside them. It exports the plot exactly as it is
  on screen, at twice the size of the tile in pixels, from what is already drawn: it needs
  only the image's own memory, never the points. Its SVG holds the axes, labels and legend as
  vector graphics and the points as one bitmap, as the full export's does;
- the camera button in the plot's toolbar does not export; the plot's status line says why,
  with **Export as shown**.

To get the full resolution back, close another plot or show fewer cells.

## Export a table as CSV

**Export CSV** in a table's controls writes the rows that pass the table's filter, in the current
sort order, with all displayed columns at full precision ({doc}`tables-and-filters`).

## Reproduce a plot later

Every plot is fully described by its panel settings: the source of each axis and of the colour
(type, key, column), the colour map and range, locks, the linked table and its filter. To redraw
an exported figure:

- **In AnnZarro**: every exported PNG and SVG carries its own recipe (the view, the store's
  fingerprint, the AnnZarro version), and `annzarro export <store> --from fig.png --out again.png` makes it
  again, identical with the same store and version ({doc}`reproducing`). You can also keep the
  {doc}`share link <share-links>` or save a {doc}`panel set <panel-sets>` (and **Export** it as
  JSON from the Load panel set dialog to keep a copy outside the server).
- **In Python**: read the same slots from the store. For the fold-change UMAP of H2-Q7 used
  throughout this guide:

  ```python
  import matplotlib.pyplot as plt
  import numpy as np
  import zarr

  g = zarr.open_group("bm_aging_annzarro.zarr", mode="r")
  umap = g["obsm/X_umap"][:]                                   # x = column 0, y = column 1
  genes = g["var/_index"][:]
  j = int(np.flatnonzero(genes == "H2-Q7")[0])
  fc = g["layers/kompot_de_Young_to_Old_fold_change"][:, j]   # colour = the gene's column
  m = np.abs(fc).max()                                         # "Center at 0"
  plt.scatter(umap[:, 0], umap[:, 1], c=fc, cmap="RdBu_r", vmin=-m, vmax=m, s=3)
  plt.colorbar(label="fold change (Young to Old), H2-Q7")
  plt.savefig("h2-q7_fold_change.svg")
  ```

  Plotly's `RdBu` puts blue at the low end, which matches matplotlib's `RdBu_r`. The panel
  settings in the view file ({download}`userguide-focus.json <../_tools/views/userguide-focus.json>`)
  name every slot such a script needs.

```{admonition} What happens on the server
:class: note
Nothing. All exports are drawn in the browser from the vectors it already holds.
```
