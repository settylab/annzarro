(tut-tour)=
# A first tour: one focused cell, one focused gene

AnnZarro shows big matrices one slice at a time. There is always one **focused cell** and one
**focused gene**. The focused cell picks its row of every cells × cells matrix (obsp) and of
every cells × genes layer; the focused gene picks its column of every layer and its row of every
genes × genes matrix (varp). Each plot is coloured, or placed, by whichever slice its controls
name. Clicking a point moves the focus, and every panel that depends on it fetches its one new
slice.

This tour builds that model in the app, then uses it: it follows diffusion distance along
haematopoiesis, filters cells with a two-condition table, and saves and shares the result.
Along the way you rebuild the focus model of the paper's overview figure as a live layout, and
the layouts of its interface figure ({doc}`../paper/overview`, {doc}`../paper/interface`), with
one change: where the paper colours cells by a five-step diffusion walk, the tour uses diffusion
distance ({ref}`why <tut-tour-distance-not-walk>`).

```{note}
The screenshots that show the paper's figures show the interface of the version the paper cites; names and positions of
some controls have changed since, and the steps in the text use today's names.
```

<!-- retake: diffusion_distance (remove this note with the retake) -->
```{note}
The screenshots of sections 2 to 6 and of the loaded panel set in section 8 are being retaken.
Until then they show the paper's five-step walk in the top-left panel (a blue patch on a light
grey UMAP) where the steps, captions and **Start here** links give the diffusion distance (dark
blue near the focused cell, light grey far from it).
```

## What you need

- AnnZarro 0.9.1 or later (the steps use its control names, and the Save and Load Panel Set dialogs of section 8 are those of 0.9.1).
- AnnZarro with `bm_aging_annzarro.zarr` in its data directory ({doc}`../getting-started/quickstart`,
  {doc}`../data/demo-data`). The base store `bm_aging.zarr` has every field below except
  `obsp/diffusion_distance`; {ref}`three lines <tut-cell-own-data>` add it.
- These fields:

| Slot | Key | What it is | Selected by |
|---|---|---|---|
| `obsm` | `X_umap` | cell axes | |
| `obs` | `highres_celltype`, `Age`, `kompot_da_Young_to_Old_lfc_zscore` | cell type (31 levels), age group, Kompot differential abundance z-score (Young to Old) | |
| `obsp` | `diffusion_distance` | distance in Palantir's multiscale diffusion space, dense 8,090 × 8,090 | the focused cell's row |
| `layers` | `kompot_de_Young_to_Old_fold_change` | Kompot fold change, Old minus Young smoothed log expression | the focused gene's column, or the focused cell's row |
| `varp` | `spearman_fold_change` | Spearman ρ of two genes' fold changes across cells | the focused gene's row |
| `var` | `kompot_de_Young_to_Old_mean_lfc`, `kompot_de_Young_to_Old_mahalanobis` | volcano axes | |

- Cells and genes used: the old haematopoietic stem cell (HSC) `HSPC_Old_1#GAAGCCCGTGGCTCTG-1`
  and the gene `H2-Q7`, the paper's examples.

(tut-tour-focus)=
## 1. Open the data and set the focus

1. Click the dataset button at the left of the bar under the header and choose `bm_aging_annzarro.zarr`.
2. Click the **Focused Gene** box, type `H2-Q7`, press Enter. Click the **Focused Cell** box,
   type or paste `HSPC_Old_1#GAAGCCCGTGGCTCTG-1`, press Enter. Both lists stay open after
   Enter; press Esc to close them.

The arrows left of each box ("Previous cell", "Next cell") step through the history of the
focus.

(tut-tour-cell-row)=
## 2. One cell, one row

::::{dropdown} Start here: this section's distance panel
```{literalinclude} ../_static/panelsets/tutorials/tut-tour-distance.url.txt
:language: text
```
Panel set file: {download}`tut-tour-distance.json <../_static/panelsets/tutorials/tut-tour-distance.json>`. The link is
ready for a local server; {ref}`what to change for yours <tut-start-links>`.
::::

3. In the Welcome tile, under "Create New Panel", click **Cell Plot** (the tile lists nine panel types; this
   tour uses the first three). A new panel opens with its controls showing, and **Equal aspect** on. Set:
   - **X** `obsm` · `X_umap` · `0`; **Y** `obsm` · `X_umap` · `1`.
   - **Color** `obsp` · `diffusion_distance`. The third dropdown now reads "Focused cell
     HSPC_Old_1#…": the colour is that cell's row.
   - **Map** `Blues`, and leave **Reverse** off. Blues runs from dark to light, so the cells
     near the focused cell are dark blue, and the far ones are light grey and keep the
     outline of the UMAP visible
     ({doc}`../user-guide/colour-scales` explains the palettes and maps, and the diverging maps' **Center**).
   - Type `0` in **Min** and `10` in **Max**, then click **Lock Range**. The row's largest
     distance is 48.4; on a colour bar that long the neighbourhood would be one shade. Cells
     beyond 10 take the map's last colour, and the range stays when the focus moves.
   - Click **Strong on top** to turn it off. It draws the top of the colour bar last, here
     the far cells, which would cover near ones.

   <!-- retake: diffusion_distance -->
   ```{figure} ../_static/screens/paper/fig1-controls-walk.png
   :class: screenshot
   :alt: Cell plot controls. X obsm X_umap 0, Y obsm X_umap 1, Color obsp diffusion_distance "Focused cell HSPC_Old_1#", Map Blues with Reverse and Strong on top off, Min 0, Max 10 and Lock Range active.
   :width: 70%

   The open padlock beside the third Color dropdown means the panel follows the focused cell.
   ```

4. Click the title in the tile header and rename the panel "Diffusion distance from the
   focused cell". Close the controls with the chevron ("Toggle Controls") in the header.

Each cell's colour is its diffusion distance from the focused HSC: 0 at the HSC itself, and
larger the farther the cell is. Of the 285 cells within a distance of 1, 275 are HSCs. The
progenitors beside them follow (the LMPPs at a median of 3.2, the GMPs at 4.1), the monocytes
are at about 7, and the neutrophils and the B, T and NK cells, at 18 to 48, are beyond the range
and light grey.
Hover over a cell: the label's `c` is its distance.

(tut-tour-distance-not-walk)=
:::{admonition} Diffusion distance, not a diffusion walk
:class: note
The two are easily confused, and they work differently.

**Diffusion distance** is the distance between two cells in diffusion map space, here Palantir's
multiscale space {cite:p}`setty2019`. Two cells are close when many short paths through the
cell-cell neighbour graph connect them. It is 0 at the focused cell, grows the farther a cell
is, has no step count, and is the same from A to B as from B to A. Palantir computes pseudotime
and fate probabilities from distances in this space, and Mellon infers cell-state density from
distances in diffusion map space {cite:p}`otto2024mellon`.

**A diffusion walk** is a transition probability: where a random walker that starts at the
focused cell is after *t* steps on that graph. It is highest near the start, depends on *t*,
is exactly 0 beyond the walker's reach (for 5,675 of the 8,090 cells after five steps from this
HSC), and is neither symmetric nor a distance. The paper's figures colour this panel by the
five-step walk `obsp/diffusion_walk_t5`, which both stores also hold.

{ref}`tut-diffusion-distance` in the next tutorial compares the two side by side.
:::

(tut-tour-clicks)=
## 3. Click to move the focus

::::{dropdown} Start here: the distance panel and the cell types as this section sets them up
```{literalinclude} ../_static/panelsets/tutorials/tut-tour-distance-cell-types.url.txt
:language: text
```
Panel set file: {download}`tut-tour-distance-cell-types.json <../_static/panelsets/tutorials/tut-tour-distance-cell-types.json>`. The link is
ready for a local server; {ref}`what to change for yours <tut-start-links>`.
::::

To see where each click lands, put a cell-type map beside the distance panel.

5. Click **Split side by side** (the first of the two split icons in the tile header). In the
   new "Add New Panel" tile choose **Cell Plot**: UMAP axes as before, **Color** `obs` ·
   `highres_celltype`, **Palette** "Dataset colors" (or "Default colors" when the dataset stores none). Close its
   controls.
6. Hover over cells in the distance panel: the label shows the cell ID and `highres_celltype`.
   Click a GMP in the middle of the central cluster, near UMAP (12, 3). The paper clicked
   `HSPC_Old_3#GGGTATTAGGCCGCTT-1`. The header's **Focused Cell** changes, and the distance panel
   fetches that cell's row (8,090 numbers) and recolours.
7. Click a cMoP near (12.5, 8), for example `Mature_Young_1#CAAGGGATCCCGTAAA-1`.
8. Click a monocyte near (10, 7.5), for example `Mature_Young_1#CAACCAAGTATACCCA-1`.

::::{grid} 2 2 4 4
:gutter: 2

:::{grid-item}
<!-- retake: diffusion_distance -->
```{figure} ../_static/screens/paper/fig2-b-1-HSC.png
:class: screenshot
:alt: Distance from the HSC, darkest in the HSC cluster at the lower right of the UMAP and lighter up the central cluster.

1 · HSC
```
:::
:::{grid-item}
<!-- retake: diffusion_distance -->
```{figure} ../_static/screens/paper/fig2-b-2-GMP.png
:class: screenshot
:alt: Distance from a GMP, dark over most of the central progenitor cluster, lighter in the erythroid lobe at the bottom.

2 · GMP
```
:::
:::{grid-item}
<!-- retake: diffusion_distance -->
```{figure} ../_static/screens/paper/fig2-b-3-cMoP.png
:class: screenshot
:alt: Distance from a cMoP, darkest at the top of the central cluster and lighter below it.

3 · cMoP
```
:::
:::{grid-item}
<!-- retake: diffusion_distance -->
```{figure} ../_static/screens/paper/fig2-b-4-Monocyte.png
:class: screenshot
:alt: Distance from a monocyte, darkest in the monocyte cluster at the top of the central cluster, mid blue over the progenitors below, light grey over the lymphoid cells.

4 · monocyte
```
:::
::::

The four frames share the locked range, so a shade means the same distance in each. 724 cells
lie within a distance of 3 of the HSC and 1,676 of the GMP, because a progenitor is close to
more cell states; for the cMoP it is 777 and for the monocyte 748. The colour-bar title ends
with the ID of the cell whose row is shown. The arrows beside **Focused Cell** replay the
sequence.

:::{note}
**Paper, interface, panel b.** The paper's panel b shows these four clicks with the panel
coloured by the five-step walk ({doc}`../paper/interface` has that view).
:::

{doc}`cell-similarity` uses this panel to ask what a distance row says that the UMAP does not.

(tut-tour-four-arrows)=
## 4. The four slices of the focus model

::::{dropdown} Start here: the four slices this section builds
```{literalinclude} ../_static/panelsets/tutorials/tut-tour-four-slices.url.txt
:language: text
```
Panel set file: {download}`tut-tour-four-slices.json <../_static/panelsets/tutorials/tut-tour-four-slices.json>`. The link is
ready for a local server; {ref}`what to change for yours <tut-start-links>`.
::::

The distance panel uses one of four kinds of slice. This section puts all four on screen: a 2 × 2
grid whose left column holds cell scatters and right column gene scatters, with the top row
driven by the focused cell and the bottom row by the focused gene.

9. Close the cell-type panel (× in its header), then focus the HSC again (step 2).
10. **Top right: the focused cell's row of a layer.** Click **Split side by side** on the distance
    tile and choose **Gene Plot**. Set **X** `var` · `kompot_de_Young_to_Old_mean_lfc`
    and **Y** `var` · `kompot_de_Young_to_Old_mahalanobis` (a volcano), **Color**
    `layer` · `kompot_de_Young_to_Old_fold_change`. The third dropdown reads "Focused cell …".
    Choose **Map** `RdBu` and click **Center at 0**.
11. **Bottom left: the focused gene's column of the same layer.** Click **Split top and bottom**
    (the second split icon) on the distance tile, choose **Cell Plot**, UMAP axes, **Color**
    `layer` · `kompot_de_Young_to_Old_fold_change` (third dropdown "Focused gene H2-Q7"),
    **Map** `RdBu`, **Center at 0**.
12. **Bottom right: the focused gene's row of varp.** Click **Split top and bottom** on the gene
    plot, choose **Gene Plot**, volcano axes, **Color** `varp` · `spearman_fold_change` (third
    dropdown "Focused gene H2-Q7"). Choose **Map** `RdBu`, type `-1` in **Min** and `1`
    in **Max**, and click **Lock Range**, so that a colour means the same ρ for every gene you
    focus.

    ```{figure} ../_static/screens/paper/fig1-controls-varp.png
    :class: screenshot
    :alt: Gene plot controls. X var kompot_de_Young_to_Old_mean_lfc, Y var kompot_de_Young_to_Old_mahalanobis, Color varp spearman_fold_change "Focused gene H2-Q7", RdBu from -1 to 1 with Lock Range active.
    :width: 70%

    Controls of the bottom-right panel.
    ```

13. Close all controls.

<!-- retake: diffusion_distance -->
```{figure} ../_static/screens/paper/fig1-1-start.png
:class: screenshot
:alt: Four panels. Top left, UMAP coloured by diffusion distance from the focused HSC, dark blue around it and light grey over the lymphoid cells. Top right, volcano coloured red and blue by the HSC's fold change per gene. Bottom left, UMAP coloured by H2-Q7's fold change, red in most cells. Bottom right, volcano coloured by Spearman rho with H2-Q7.
:width: 100%

Focused cell HSC, focused gene H2-Q7. Top left: the HSC's row of the distance matrix. Top right: the
HSC's fold change for each gene. Bottom left: H2-Q7's fold change in each cell. Bottom right:
each gene's ρ with H2-Q7; H2-Q7 itself is the large dot at the top right (mean log fold
change 0.37, Mahalanobis distance 15.2).
```

14. Click a monocyte in the top-left panel, near (10, 7.5). The screenshot below clicked
    `Mature_Young_1#AGAGAATCACTTCATT-1`.

<!-- retake: diffusion_distance -->
```{figure} ../_static/screens/paper/fig1-2-cell-click.png
:class: screenshot
:alt: After clicking a monocyte. Top left is darkest in the monocyte cluster and lighter towards the HSCs; top right shows a weaker fold-change pattern. The bottom row is unchanged.
:width: 100%

One click on a cell recolours the top row only: the distances are now the monocyte's, smallest
in the monocyte cluster, and
the gene scatter shows this monocyte's fold changes. The bottom row depends only on the
focused gene and did not change.
```

15. Click `H2-Aa` in the bottom-right volcano: mean log fold change 0.14, Mahalanobis
    distance 12.6, below and left of H2-Q7. Hover to confirm the name.

<!-- retake: diffusion_distance -->
```{figure} ../_static/screens/paper/fig1-3-gene-click.png
:class: screenshot
:alt: After clicking H2-Aa. Bottom left shows H2-Aa's fold change, with a blue and a red region at the left; bottom right shows H2-Aa's correlation row. The top row is unchanged.
:width: 100%

One click on a gene recolours the bottom row only: H2-Aa's fold change in every cell and its ρ with
every gene, where the MHC class II genes near it turn red ({doc}`gene-similarity` follows this
module). In both gene scatters the large dot moved to H2-Aa.
```

:::{note}
**Paper, overview, panel a.** The four panels are the four arrows of the focus-model diagram, each ending
in a scatter.
:::

(tut-tour-lock)=
## 5. Lock a panel and move the focus past it

::::{dropdown} Start here: the four slices of section 4
```{literalinclude} ../_static/panelsets/tutorials/tut-tour-four-slices.url.txt
:language: text
```
Panel set file: {download}`tut-tour-four-slices.json <../_static/panelsets/tutorials/tut-tour-four-slices.json>`. The link is
ready for a local server; {ref}`what to change for yours <tut-start-links>`.
::::

A lock pins one panel's slice to the cell or gene it shows now, while the other panels keep
following the focus. This is how you compare two cells or two genes side by side
({doc}`cells-and-genes` compares two cells gene by gene this way).

16. Open the top-left panel's controls and click the padlock right of the third **Color**
    dropdown. It turns blue and its tooltip reads "Unlock (follow focused element)".

    <!-- retake: diffusion_distance -->
    ```{figure} ../_static/screens/paper/fig1-4-lock-button.png
    :class: screenshot
    :alt: The Color selector of the distance panel with the padlock closed and blue.
    :width: 70%
    ```

17. Close the controls and focus the HSC again from the header.

<!-- retake: diffusion_distance -->
```{figure} ../_static/screens/paper/fig1-4-locked.png
:class: screenshot
:alt: Focus is the HSC again. Top left still shows the distances from the monocyte, darkest in the monocyte cluster; top right shows the HSC's fold-change row; bottom left marks the HSC in the bottom right of the UMAP.
:width: 100%

The header names the HSC and the top-right panel shows its fold changes again. The locked distance
panel still shows the monocyte's row; its colour-bar title names the cell it is locked to.
```

The dark dot in every cell panel, the locked one included, marks the focused cell (the HSC).
While a panel is locked and the focus differs, a crosshair button ("Refocus to current
selection") appears beside the padlock. It makes the locked cell the focused cell again, so the
other panels catch up with the locked one; the panel stays locked. Click the padlock again to
make the panel follow the focus.

(tut-tour-overview)=
## 6. Four linked panels with a table

::::{dropdown} Start here: the four linked panels this section builds
```{literalinclude} ../_static/panelsets/tutorials/tut-tour-linked-panels.url.txt
:language: text
```
Panel set file: {download}`tut-tour-linked-panels.json <../_static/panelsets/tutorials/tut-tour-linked-panels.json>`. The link is
ready for a local server; {ref}`what to change for yours <tut-start-links>`.
::::

The paper's overview screenshot combines a cells × cells row (there the walk, here the
distance), a volcano, a fold-change map and a cell table. From the grid of section 4:

18. Unlock the distance panel, and focus `H2-Q7` and the HSC again.
19. In the top-right gene plot (the cell's row of the layer), change **Color** to `varp` ·
    `spearman_fold_change` with **Map** `RdBu`, **Min** `-1`, **Max** `1` and **Lock
    Range**, as in step 12. Close the bottom-right volcano with × in its header; the top-right
    one now holds the same view.
20. Click **Split top and bottom** on the top-right volcano and choose **Cell Table**. In its
    controls, under "Available Columns" on the `obs` tab, tick `Age`, `highres_celltype` and
    `kompot_da_Young_to_Old_lfc_zscore` (type in "Search obs..." to find them) and click
    **Apply Changes**. In "Advanced Search" click **Add Condition** and set
    `highres_celltype` · `Equals` · `HSC`.
21. Close all controls.

<!-- retake: diffusion_distance -->
```{figure} ../_static/screens/paper/fig2-a-overview.png
:class: screenshot
:alt: The AnnZarro window with four panels and the header showing Focused Gene H2-Q7 and Focused Cell HSPC_Old_1#GAAG.
:width: 100%

The table reads "Showing 1 to 25 of 319 entries (filtered from 8,090 total entries)": all 319
HSCs. Click a cell ID in the table and it becomes the focused cell.
```

:::{note}
**Paper, interface, panel a.** This layout is panel a of the paper figure, whose top-left
panel shows the five-step walk.
:::

(tut-tour-filter)=
## 7. Filter cells with two conditions and mask a plot

::::{dropdown} Start here: the filtered table and the masked UMAP (protocol view E)
```{literalinclude} ../_static/panelsets/paper/interface-table-filter.url.txt
:language: text
```
Panel set file: {download}`interface-table-filter.json <../_static/panelsets/paper/interface-table-filter.json>`. The link is
ready for a local server; {ref}`what to change for yours <tut-start-links>`.
::::

A cell table's "Advanced Search" holds any number of conditions combined with AND or OR,
nested if needed. A plot can take the rows that pass as a mask ("Table filter"). The mask
needs no new data from the server, because the plot already holds every cell.

22. Start a new layout (or split any tile) with a **Cell Table**: tick `Age`,
    `highres_celltype` and `kompot_da_Young_to_Old_lfc_zscore`, **Apply Changes**.
23. **Add Condition**: `highres_celltype` · `Equals` · `HSC`.
24. **Add Condition** again: `kompot_da_Young_to_Old_lfc_zscore` · `Greater Than` · type `2`.
    The vertical **AND** button left of the conditions combines them; click it to switch to OR.
    The footer reads "Showing 1 to 25 of 290 entries (filtered from 8,090 total entries)".

    ```{figure} ../_static/screens/paper/fig2-table-controls.png
    :class: screenshot
    :alt: Cell table with its controls open. Available Columns tabs obs, obsm, obsp, layers, Gene score, Cell groupings; Selected Columns Age, highres_celltype, kompot_da_Young_to_Old_lfc_zscore; Advanced Search (2) with highres_celltype Equals HSC AND kompot_da_Young_to_Old_lfc_zscore Greater Than 2; 290 of 8,090 entries.
    :width: 80%

    The table with its controls open (column chooser at the top) and the two conditions.
    ```

25. Click **Split side by side** on the table and add a **Cell Plot**: UMAP axes, **Color**
    `obs` · `kompot_da_Young_to_Old_lfc_zscore`, **Map** `RdBu`, **Center at 0**.
26. In the plot's controls set **Table** to the table (it is listed by its title).
    Cells the filter removes turn grey; the eye button beside it ("Toggle between colouring
    non-table entries in grey or completely removing them") hides them instead.

```{figure} ../_static/screens/paper/fig2-c-filter.png
:class: screenshot
:alt: Left, the filtered cell table with two conditions. Right, the UMAP with only the HSC cluster coloured red and all other cells grey.
:width: 100%

290 cells "In table" and 7,800 "Not in table" (grey): the 290 of 319 HSCs whose abundance
z-score is above 2, all in the HSC cluster. Edit a condition and the mask follows at once.
```

:::{note}
**Paper, interface, panel c.** This view is panel c of the paper figure.
:::

The search box above the table (top right) narrows the rows further, on top of the conditions.

27. Click **.\*** ("Regular Expression Mode") under the search box, so the search is a regular
    expression, and type `(Mid|Old)`. The footer reads "Showing 1 to 25 of 286 entries": the
    HSCs above z = 2 from Mid and Old mice. The plot follows: 286 cells "In table", 7,804
    grey.

    ```{figure} ../_static/screens/tutorials/we5-regex.png
    :class: screenshot
    :alt: The table's search box holding (Mid|Old) with the regular-expression and smart-search options switched on; rows of Mid HSCs with z-scores near 10; the footer "Showing 1 to 25 of 286 entries (filtered from 8,090 total entries)".
    :width: 70%

    A regular expression in the search box, combined with the two conditions.
    ```

    Keep the parentheses. With smart search on (the wand, the default), `Mid|Old` without them
    matches only 56 rows, the Mid ones, because the search wraps the whole term in a pattern
    that ties `Old` to the start of the row. A plain word works in either mode: `Old` alone finds
    the 230 Old HSCs.
28. Open the table's controls and click **Export CSV**. The file, named after the table title and
    the date, holds the 286 rows that pass, with the columns of the table: `Cell ID`, `Age`,
    `highres_celltype`, `kompot_da_Young_to_Old_lfc_zscore`. Close the controls and click a
    cell ID in the table: that cell becomes the focused cell everywhere.

(tut-tour-save)=
## 8. Save and share the view

**Save Panel Set** stores the panel settings under a name. Under **Save to** you choose where it goes:
**On this server** (the default; **On this computer** in the desktop app), **In this dataset**
(only where an administrator has allowed it; always on in the desktop app) or **A file on this
computer**. Each choice says who will be able to load the set. On a server, a set saved there is listed
for its other users: with login every signed-in user can load it and only you or an admin can change it;
without login anyone who can open the site can change or delete it. A lab can keep a shared library of
views that way ({doc}`../user-guide/panel-sets`).

29. Click **Save Panel Set** in the header, type a name, leave **Save to** on **On this server**
    and click **Save on this server** (**Save on this computer** in the desktop app). A notice says
    where the set went and who sees it.

    ```{figure} ../_static/screens/paper/fig2-save-panel-set.png
    :class: screenshot
    :alt: Save Panel Set dialog with the name interface-table-filter typed in.
    :width: 60%
    ```

30. To reopen it, click **Load Panel Set**. The dialog lists the sets by place (**In this dataset**,
    **On this server**, **In this browser only**, **From a file or a link**), each heading saying who
    sees what is there. Click **Load** on a card. Each card shows the
    dataset (with "available here" or "not found here") and one icon per panel, and has one row of
    buttons: **Load**, two small icon buttons, **Download** (the set as a JSON file) and delete. **Load** switches to the set's dataset and opens the panels
    that were open when it was saved, in their layout, as a share link would; the small icon
    buttons beside it load on the current dataset, or only add the panels to the closed list ({doc}`../user-guide/panel-sets`). Panels it replaces stay in the
    closed list under "Current panels".

    ```{figure} ../_static/screens/paper/fig2-load-panel-set.png
    :class: screenshot
    :alt: Load Panel Set dialog with five saved panel sets of bm_aging, each with buttons to load, download and delete, and an Upload file button.
    :width: 60%

    The panel sets on the server used for these screenshots (the paper's five protocol views).
    ```

A dataset can also carry panel sets of its own. A set saved with **In this dataset** is listed
under **In this dataset** in the Load dialog for everyone who opens the dataset, on any AnnZarro, and
the one marked as the dataset's default is offered when the dataset opens ({ref}`in-dataset-panel-sets`).

(tut-tour-load-file)=
(fig2-load-panel-set)=
### Load a panel set file

The tutorials and paper-figure pages offer their views as panel set files. To load one:

1. Click **Load Panel Set**, then **Upload file** (bottom left; **Open file...** in the desktop
   app) and pick the file in the system's file chooser. (**Paste link** next to it takes a share link
   or the text of a panel set instead.) A place **From a file or a link** appears with a card for
   the file, with the same buttons as a saved set, and the note "Not stored yet".

   <!-- retake: diffusion_distance -->
   ```{figure} ../_static/screens/paper/fig2-upload-panel-set.png
   :class: screenshot
   :alt: Load Panel Set dialog with the card of tut-tour-four-slices.json under From a file or a link.
   :width: 60%
   ```

2. The panel set names its dataset by file name (`bm_aging_annzarro.zarr`), and the server finds it in
   its data directory ("available here"). That is the dataset already open. Click **Load**. The
   dialog closes at once, the panel set replaces the open
   panels (no notice is shown when it works), and the panels that were open before are in the closed list under "Current panels". Same dataset, same focused cell and gene, and the panels of the set open in
   their saved layout, with their settings, exactly as the share link of this view opens them
   ({ref}`tut-tour-share`). Panels that were closed when the set was saved are listed closed.

   <!-- retake: diffusion_distance -->
   ```{figure} ../_static/screens/paper/fig2-panel-set-opened.png
   :class: screenshot
   :alt: The four panels of section 4 restored in their 2 x 2 layout, with Focused Gene H2-Q7 and Focused Cell HSPC_Old_1#GAAG.
   :width: 100%

   After **Load**: its four panels in their layout, with its focus.
   ```

```{important}
A panel set stores what a share link holds (dataset, focus, layout and panel settings), and a saved one
sits on the server under a name. **Load** opens its panels as a share link would. A file you chose is
stored nowhere until you keep it: pressing **Load** on its card opens it and stores nothing; only
**Save on this server** keeps it, on the server's list as a saved panel set. A set kept on a
server is listed for the server's other users: with login every signed-in user can load it and only
you or an admin can change or delete it; without login anyone who can open the site can change or
delete it. For a copy only you have, use **Save to** > **A file on this computer** and keep the file.
```

(tut-tour-share)=
### Share link

31. Click **Share Link**. The link is copied to the clipboard. Where the browser refuses
    copying, the link appears in a field
    under the button, already selected; copy it with Ctrl+C or Cmd+C.

    ```{figure} ../_static/screens/paper/fig2-share-link.png
    :class: screenshot
    :alt: Header with the Share Link field open below the buttons, holding a link that starts with the server address and dataset_path.
    :width: 100%
    ```

The link holds the dataset path, the whole layout, every panel's settings and the focus, in the
URL fragment after `#view=` (1,448 characters for the view of section 7, server address and
dataset path included). Anyone who can
reach the same server and dataset path opens exactly this view ({doc}`../user-guide/share-links`,
{doc}`../reference/deep-links`).

(tut-start-links)=
(tut-tour-views)=
## Open the views

Every section with a **Start here** box, here and in the other tutorials, has a share link to its
view, so you can start at any section. The links are written for the server of
{doc}`../getting-started/quickstart`:

```text
http://127.0.0.1:8000/?dataset_path=bm_aging_annzarro.zarr#view=z1...
└─────────┬─────────┘               └─────┬─────┘      └─┬─┘
1. your server                      2. the store       3. the view
```

- **1. Your server address.** Replace `http://127.0.0.1:8000` with the address you open AnnZarro
  at (another port, a remote host, an SSH tunnel's local port).
- **2. The store.** `dataset_path=bm_aging_annzarro.zarr` (or `bm_aging.zarr`) is a file name: the
  server looks for it in its data directory (`--data-dir`, default `~/annzarro-data`). If the
  store is there, leave it. If it is elsewhere, replace the name with the store's absolute path;
  only a local server, or an administrator of a shared one under the default `arbitrary_paths: admins`, opens paths
  outside the data directory ({doc}`../deployment/authentication`).
- **3. The view**: everything after `#view=` (layout, panels, focus). Copy it unchanged.

To open a link, paste it into the browser's address bar. The page does not load it at once: a card shows what the link
would open (the dataset, the panels and the number of cells) and asks. Press **Open**, or **Cancel** to leave it; the
box **Don't ask again in this browser** stops the question for ordinary links. In the app, **Open link…** beside
**Share Link** takes the link pasted into its field and shows the same card, and the desktop app's
**File ▸ Open Link…** does the same ({doc}`../user-guide/share-links`).

The same panels as a file: download the box's panel set file and load it with **Load Panel Set** >
**Upload file** (**Open file...** in the desktop app, {ref}`tut-tour-load-file`), then **Load**;
the link opens the layout directly. The file names its store by
file name too, and does not depend on the server address.

The views of this tour:

::::{dropdown} Sections 4 and 5: the four slices of the focus model
```{literalinclude} ../_static/panelsets/tutorials/tut-tour-four-slices.url.txt
:language: text
```
::::

::::{dropdown} Section 2: the distance panel
```{literalinclude} ../_static/panelsets/tutorials/tut-tour-distance.url.txt
:language: text
```
::::

::::{dropdown} Section 3: diffusion distance and cell types (four clicks)
```{literalinclude} ../_static/panelsets/tutorials/tut-tour-distance-cell-types.url.txt
:language: text
```
::::

::::{dropdown} Section 6: four linked panels
```{literalinclude} ../_static/panelsets/tutorials/tut-tour-linked-panels.url.txt
:language: text
```
::::

::::{dropdown} Section 7: two-condition filter masking a UMAP
```{literalinclude} ../_static/panelsets/paper/interface-table-filter.url.txt
:language: text
```
::::

The same panels as panel set files ({ref}`tut-tour-load-file`):
{download}`tut-tour-four-slices.json <../_static/panelsets/tutorials/tut-tour-four-slices.json>`,
{download}`tut-tour-distance.json <../_static/panelsets/tutorials/tut-tour-distance.json>`,
{download}`tut-tour-distance-cell-types.json <../_static/panelsets/tutorials/tut-tour-distance-cell-types.json>`,
{download}`tut-tour-linked-panels.json <../_static/panelsets/tutorials/tut-tour-linked-panels.json>`,
{download}`interface-table-filter.json <../_static/panelsets/paper/interface-table-filter.json>`.
The paper's own views, with the five-step walk in place of the distance, are on
{doc}`../paper/overview` and {doc}`../paper/interface`.

## What you learned

- The focused cell picks rows (obsp, a layer's cell row); the focused gene picks columns and rows
  (a layer's gene column, varp). Any panel can be coloured by any of them.
- A click on a point moves the focus; every panel that follows it reads one new slice.
- A lock pins a panel to its current cell or gene, so two states can be compared.
- A table filter combines conditions with AND or OR and masks linked plots without new reads.
- A share link opens the dataset, focus, layout and panels; a panel set, stored on the server
  under a name, opens the dataset, focus and panels in their layout with **Load**.

Next: {doc}`cell-similarity` asks how similar cells really are, reading a distance row
instead of trusting the UMAP.

Screenshots and views are made by `docs/_tools/shoot_figs13.py`, which follows the paper's
`figures/screenshots.py`.
