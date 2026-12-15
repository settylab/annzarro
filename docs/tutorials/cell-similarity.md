(tut-cell-similarity)=
# Colour cells by a cell × cell matrix (obsp)

*The question: how similar are these cells really?*

A UMAP invites you to read distance as similarity: cells drawn close together look alike,
cells far apart look different. UMAP keeps local neighbourhoods only approximately and can place
small, isolated populations between clusters arbitrarily {cite:p}`chari2023`. The similarity your analysis
actually uses (a kNN graph, a diffusion kernel, a pseudotime distance) is a cells × cells
matrix, and it can be stored in `obsp` with the data.

This tutorial reads such matrices one row at a time. The focused cell picks its row, and the
row colours, or places, every cell. First you follow diffusion distance, the measure Palantir
and Mellon build on, from a stem cell to a monocyte, and see how it differs from a diffusion
walk; then you plot, for one plasma cell, its UMAP distance to every cell against its
diffusion distance, and find the cells where the two disagree.

Sections 2 and 3 give panels b and c of the AnnZarro paper's cell-by-cell figure
({doc}`../paper/cell-by-cell`); section 1 follows its panel a with the distance in place of the
paper's five-step walk.
If you have not used AnnZarro before, {doc}`tour` introduces the focus and the controls.

```{note}
The screenshots that show the paper's figures show the interface of the version the paper cites; names and positions of
some controls have changed since, and the steps in the text use today's names.
```

<!-- retake: diffusion_distance (remove this note with the retake) -->
```{note}
The screenshots of section 1 are being retaken. Until then they show the paper's five-step walk in
that panel (a blue patch on a light grey UMAP) where the steps, captions and **Start here** links
give the diffusion distance (dark blue near the focused cell, light grey far from it).
```

## What you need

- AnnZarro 0.8.0 or later (the steps use its control names).
- AnnZarro with `bm_aging_annzarro.zarr` in its data directory ({doc}`../data/demo-data`).
  The base store `bm_aging.zarr` has the walk but neither distance matrix nor the path table;
  {ref}`tut-cell-own-data` adds the distances to it in three lines.
- These fields:

| Slot | Key | What it is | Live or precomputed |
|---|---|---|---|
| `obsm` | `X_umap` | cell axes | |
| `obsp` | `diffusion_distance` | dense 8,090 × 8,090 Euclidean distance in Palantir's multiscale diffusion space (`obsm/X_diffusion`, 39 components) {cite:p}`setty2019` | **live**: the focused cell's row |
| `obsp` | `umap_distance` | dense Euclidean distance on `X_umap` | **live** |
| `obsp` | `diffusion_walk_t5` | dense five-step walk, T⁵ with T the row-normalised `DM_Kernel`; step 8 only | **live** |
| `obs` | `trajectory_path_cell`, `trajectory_path_step`, `trajectory_focus_cells` | the 13 cells on the shortest diffusion path from the HSC to the monocyte, their order 0 to 12, and four labelled stops | precomputed by the paper's figure code |
| `obs` | `plasma_groups` | the plasma cell's two discordant groups (below), with colours in `uns/plasma_groups_colors` | precomputed for one plasma cell |
| `obs` | `highres_celltype` | 31 cell types | |

- Cells: HSC `HSPC_Old_1#GAAGCCCGTGGCTCTG-1`, LMPP `HSPC_Old_2#ACTCTCGCAAACCGGA-1`, GMP
  `HSPC_Old_3#ATTTCACTCGTAGTGT-1`, monocyte `Mature_Young_2#TCAATTCAGTGAGGCT-1`, plasma cell
  `Mature_Mid_1#GCCATGGAGTATGATG-1`.

Every row of these matrices is 8,090 float32 values; a focus change reads one row per panel,
never the whole matrix ({doc}`../data/pairwise-matrices`).

(tut-diffusion-distance)=
## Diffusion distance, and how it differs from a diffusion walk

Both come from the same graph: each cell is joined to its nearest neighbours, and a random
walker steps from a cell to a neighbour with a probability given by the diffusion kernel
(`obsp/DM_Kernel`; normalising its rows gives the transition matrix T). The two are easily
confused, and they are different things.

**Diffusion distance** is a distance between two cells in diffusion map space. The diffusion map
gives each cell coordinates from the leading eigenvectors of T. Two cells get similar coordinates
when walkers that start at them reach the same cells with similar probabilities, which happens
when many short paths through the graph connect them; a single stray edge between two
populations hardly moves them together. Palantir scales eigenvector *k* by λ*ₖ* / (1 − λ*ₖ*),
which adds up walks of every length, so no step count has to be chosen. That is its multiscale
space {cite:p}`setty2019`, stored here as `obsm/X_diffusion`, and `obsp/diffusion_distance` is
the Euclidean distance between two cells in it. This is the measure the methods build on:
Palantir computes pseudotime, and from it the fate probabilities, from distances in this space,
and Mellon infers cell-state density from the distances between neighbouring cells in diffusion
map space {cite:p}`otto2024mellon`.

**A diffusion walk** is a transition probability. Row *i* of Tᵗ says where a walker that starts
at cell *i* is after *t* steps; `obsp/diffusion_walk_t5` is T⁵. It shows the reach of a few
steps, and it is not a distance.

| | Diffusion distance | Diffusion walk of *t* steps |
|---|---|---|
| A row holds | how far every cell is from the focused cell | the probability that a walker from the focused cell is at each cell after *t* steps |
| At the focused cell | 0, and small for the cells near it | among the row's largest values |
| Far from it | keeps growing: distant cells are still ranked | exactly 0 beyond the reach of *t* steps |
| Step count | none; every walk length is in the scaling | a choice, and another *t* gives another matrix |
| Symmetric | yes, d(*i*, *j*) = d(*j*, *i*) | no |
| A metric | yes, a Euclidean distance | no, each row is a probability distribution that sums to 1 |
| Between rows | one unit throughout, so one colour range serves every cell | a row's values depend on how many cells share the probability |

In the demonstration data the HSC's five-step walk is exactly 0 for 5,675 of the 8,090 cells.
The GMP and the monocyte of section 1 are both among them, so the walk cannot tell which is
closer; their diffusion distances from the HSC are 4.77 and 7.26. A walker from the LMPP is at
the GMP after five steps with probability 9.3 × 10⁻⁵, and one from the GMP at the LMPP with
1.5 × 10⁻⁴; the distance between the two is 2.71 either way.

The paper's cell-by-cell figure colours its panel a by the five-step walk
({doc}`../paper/cell-by-cell`). This tutorial uses the distance in its place, because the
distance is the quantity the analysis uses, and step 8 puts the walk beside it.

(tut-cell-distance-path)=
(tut-cell-walk)=
## 1. Follow diffusion distance from a stem cell to a monocyte

::::{dropdown} Start here: the distance panel and the path table
```{literalinclude} ../_static/panelsets/tutorials/tut-cell-distance-path.url.txt
:language: text
```
Panel set file: {download}`tut-cell-distance-path.json <../_static/panelsets/tutorials/tut-cell-distance-path.json>`. The link is
ready for a local server; {ref}`what to change for yours <tut-start-links>`.
::::

A row of the distance matrix says how far every cell is from the focused cell in diffusion
space. It is a distance that respects the data's manifold. Moving the focus along a trajectory
shows which cells each state is close to, and how many.

1. Choose `bm_aging_annzarro.zarr` with the dataset button (left of the bar under the header). Set **Focused Cell** to
   `HSPC_Old_1#GAAGCCCGTGGCTCTG-1` (click the box, type, Enter, Esc).
2. In the Welcome tile click **Cell Plot**. **X** `obsm` · `X_umap` · `0`, **Y**
   `obsm` · `X_umap` · `1`, **Color** `obsp` · `diffusion_distance`. The third dropdown reads
   "Focused cell HSPC_Old_1#…". Then set the colours for a distance:
   - **Map** `Blues`, with **Reverse** off. Blues runs from dark to light, so the cells near
     the focused cell are dark blue and the far ones light grey.
   - Type `0` in **Min** and `10` in **Max** and click **Lock Range**. The largest distance in
     the HSC's row is 48.4, to T and NK cells; a colour bar that long would give the
     neighbourhood, distances up to about 5, a tenth of its length. Cells beyond 10 take the
     map's last colour. A distance has the same unit in every row, so this one range serves
     every cell you focus.
   - Click **Strong on top** to turn it off. It draws the top of the colour bar last, and for
     a distance those are the far cells, which would cover near ones.

   Click the title in the tile header and name the panel "Diffusion distance from the focused
   cell".
3. Click **Split side by side** in the tile header and choose **Cell Table**. In its controls,
   under "Available Columns" on the `obs` tab, tick `trajectory_path_step`, `trajectory_focus_cells` and
   `highres_celltype`, and click **Apply Changes**.
4. In "Advanced Search" click **Add Condition** and set `trajectory_focus_cells` · `Not` ·
   `not on path`. The footer reads "Showing 1 to 13 of 13 entries (filtered from 8,090 total
   entries)". Click the `trajectory_path_step` header to sort the path from 0 (the HSC) to 12 (the
   monocyte). Close both panels' controls.

<!-- retake: diffusion_distance -->
```{figure} ../_static/screens/paper/fig3-a-page.png
:class: screenshot
:alt: Left, the UMAP coloured by diffusion distance from the HSC on a colour bar from 0 to 10, darkest in the HSC cluster at the lower right, lighter blue through the progenitors to the monocytes at the top, and light grey over the lymphoid cells. Right, a table of the 13 path cells sorted by trajectory_path_step, with HSC (start), LMPP (1/3 of path) and GMP (2/3 of path) labelled.
:width: 100%

Diffusion distance from the HSC beside the 13 path cells (2 HSC, 4 LMPP, 5 GMP, 2 monocytes). The cell
ID in each row is a link: clicking it focuses that cell.
```

Hover over a cell: the label's `c` is its distance from the focused cell. From the HSC, the
LMPP of the path is at 2.918, the GMP at 4.769 and the monocyte at 7.255.

5. In the table, click the cell ID in the row `LMPP (1/3 of path)`
   (`HSPC_Old_2#ACTCTCGCAAACCGGA-1`), then `GMP (2/3 of path)`, then the monocyte (path step 12).
   In a small tile the last rows sit below the visible part of the table; scroll it, or type
   `Mature_Young_2#TCAATTCAGTGAGGCT-1` into **Focused Cell**.

::::{grid} 2 2 4 4
:gutter: 2

:::{grid-item}
<!-- retake: diffusion_distance -->
```{figure} ../_static/screens/paper/fig3-a-1-HSC.png
:class: screenshot
:alt: Distance from the HSC, darkest in the HSC cluster, growing lighter up the central cluster towards the monocytes.

HSC (start)
```
:::
:::{grid-item}
<!-- retake: diffusion_distance -->
```{figure} ../_static/screens/paper/fig3-a-2-LMPP.png
:class: screenshot
:alt: Distance from the LMPP, dark over the lower half of the central cluster and the HSC cluster beside it, lighter at the top and bottom.

LMPP (1/3 of path)
```
:::
:::{grid-item}
<!-- retake: diffusion_distance -->
```{figure} ../_static/screens/paper/fig3-a-3-GMP.png
:class: screenshot
:alt: Distance from the GMP, dark from the middle of the central cluster up to the monocytes, lighter in the erythroid lobe at the bottom.

GMP (2/3 of path)
```
:::
:::{grid-item}
<!-- retake: diffusion_distance -->
```{figure} ../_static/screens/paper/fig3-a-4-Monocyte.png
:class: screenshot
:alt: Distance from the monocyte, darkest in the monocyte cluster at the top of the central cluster, growing lighter down to the erythroid lobe.

Monocyte (end)
```
:::
::::

6. Step back along the path with the history arrows left of **Focused Cell**: the left arrow
   ("Previous cell") returns to the previous focused cell (the GMP, then the LMPP, then the HSC),
   and the right arrow ("Next cell") goes forward again.
   Each step re-reads one row, so the distance panel follows.

```{figure} ../_static/screens/tutorials/we1-history.png
:class: screenshot
:alt: The Focused Cell box with its back and forward arrows, holding HSPC_Old_1#GAAGCCC… after two steps back.
:width: 45%

Two steps back from the GMP: the HSC is focused again.
```

The dark region widens as the focus leaves the stem cell and narrows again in the monocytes.
Because the four frames share one range, their colours compare directly: 724 cells lie within a
distance of 3 of the HSC, 1,956 of the LMPP, 1,615 of the GMP and 748 of the monocyte. The cells
within 1 of the HSC are 275 HSCs out of 285, and those within 1 of the monocyte 295 monocytes
out of 302, while only 21 of the 68 cells within 1 of the GMP are GMPs: a progenitor is close to
many states at once.

7. To count the cells within a distance yourself, type `3` in **Max** and click **Hide
   Outliers**: the line under the plot reads "724 of 8,090 cells shown" for the HSC. Click
   **Hide Outliers** again and set **Max** back to `10`.

:::{note}
**Paper, cell by cell, panel a.** The paper's panel a shows these four cells coloured by the
five-step walk instead, with a log colour scale and the path as a line
({ref}`differences <cell-by-cell-differences>`). Its view is on {doc}`../paper/cell-by-cell`.
:::

8. (Optional) See the walk beside the distance. Click **Split side by side**
   in the distance panel's header and, in the new pane under **Current panels**, click the **Duplicate** icon (two overlapping squares, with no
   word beside it) on the row "Diffusion distance from the focused cell". A copy opens beside it, with the same
   colour settings. In the copy's controls click **Lock Range** to let the range follow the
   row again, set **Color** to `obsp` · `diffusion_walk_t5`, and click **Reverse** and
   **Strong on top**: a walk is largest near its start, so reversed Blues draws a cell it does
   not reach in light grey, and the largest values belong on top. Name the copy "5-step
   diffusion walk from the focused cell". The row selector reads "Focused cell"; both panels
   follow the focus. Focus the GMP.

<!-- retake: diffusion_distance -->
```{figure} ../_static/screens/tutorials/we1-duplicate.png
:class: screenshot
:alt: Two UMAPs side by side for the GMP HSPC_Old_3#ATTTCACTCGTAGTGT-1. Left, diffusion distance on a colour bar from 0 to 10, every cell of the central cluster in a shade of blue, darkest around the GMP. Right, the five-step walk in reversed Blues, maximum 0.006, a short blue band around the GMP that fades to light grey within the central cluster.
:width: 90%

The GMP's diffusion distance (left) and its five-step walk (right). The walk is exactly 0 for
4,094 of the 8,090 cells and its colour bar ends at the row's own maximum, 0.0063; the distance
ranks every cell on a fixed scale. `DM_Kernel`, the kernel both are built from, and `distances`,
the kNN distance graph, can be chosen the same way; they reach only a cell's nearest neighbours.
```

Along this trajectory the UMAP is a fair guide: the cells nearest each stop in diffusion space
are its UMAP neighbours. The next section finds where that fails.

(tut-cell-distance-axes)=
## 2. Plot UMAP distance against diffusion distance

::::{dropdown} Start here: distances as axes, groups on the UMAP (sections 2 and 3)
```{literalinclude} ../_static/panelsets/paper/cell-by-cell-umap-vs-diffusion.url.txt
:language: text
```
Panel set file: {download}`cell-by-cell-umap-vs-diffusion.json <../_static/panelsets/paper/cell-by-cell-umap-vs-diffusion.json>`. The link is
ready for a local server; {ref}`what to change for yours <tut-start-links>`.
::::

A cell plot can take a row of obsp as an axis, not only as a colour. With the focus on one cell,
each point is another cell, at x = its UMAP distance to the focus and y = its diffusion distance.
Where the two agree the points fall on a rising band; where they disagree they leave it.

9. Set **Focused Cell** to the plasma cell `Mature_Mid_1#GCCATGGAGTATGATG-1`.
10. Add a **Cell Plot** (split a tile). Set **X** `obsp` · `umap_distance` and **Y**
   `obsp` · `diffusion_distance`. The third dropdown of each reads "Focused cell
   Mature_Mid_1#…". Set **Color** `obs` · `plasma_groups` and leave **Palette** at
   "Dataset colors".

```{figure} ../_static/screens/paper/fig3-controls-axes.png
:class: screenshot
:alt: Cell plot controls with X obsp umap_distance "Focused cell Mature_Mi..." and Y obsp diffusion_distance "Focused cell Mature_Mi...", each with an open padlock; Color obs plasma_groups with Palette "Dataset colors".
:width: 70%

Both axes are rows of obsp that follow the focused cell. Each has its own padlock.
```

The colour marks two groups that the paper's figure code computed from the plasma cell's rank
percentiles. Orange, "near in UMAP, far in diffusion": among its 5% nearest cells on the UMAP
but outside its 20% nearest in diffusion space. Blue, "far in UMAP, near in diffusion": the
reverse.

(tut-cell-groups-umap)=
## 3. Find the disagreeing cells on the UMAP

::::{dropdown} Start here: the view of sections 2 and 3
```{literalinclude} ../_static/panelsets/paper/cell-by-cell-umap-vs-diffusion.url.txt
:language: text
```
Panel set file: {download}`cell-by-cell-umap-vs-diffusion.json <../_static/panelsets/paper/cell-by-cell-umap-vs-diffusion.json>`. The link is
ready for a local server; {ref}`what to change for yours <tut-start-links>`.
::::

11. Add a second **Cell Plot** with UMAP axes and **Color** `obs` · `plasma_groups`.

```{figure} ../_static/screens/paper/fig3-bc.png
:class: screenshot
:alt: Left, a scatter of UMAP distance (x) against diffusion distance (y) from the plasma cell, with an orange band at small UMAP distance and diffusion distance about 33, and a blue band at UMAP distance 9 to 13 and diffusion distance about 4. Right, the UMAP with blue naive and memory B cells at the left, orange clusters to the right of and below the focused plasma cell.
:width: 100%

Left: orange, 265 cells, near the plasma cell on the UMAP (x from 3.3 to 6.0) but far in
diffusion space (y from 32.4 to 36.6); blue, 392 cells, far on the UMAP (x from 9.0 to 12.8)
but among its nearest in diffusion space (y from 2.6 to 5.0). Right: the blue cells are naive
and memory B cells at the far left of the UMAP; the orange clusters sit next to the plasma cell
(dark dot).
```

:::{note}
**Paper, cell by cell, panels b and c.** The two panels are panels b and c of the paper figure.
:::

The UMAP places the plasma cell beside pDCs, NK cells, basophils and T cells, but its diffusion
neighbours are B cells, its developmental relatives. The five-step walk agrees: the orange cells
receive 0.09% of the plasma cell's walk probability and the blue cells 59.2% (paper numbers,
computed offline).
The plasma cells are a small population that UMAP placed between clusters; across all 8,090
cells the UMAP keeps the global rank order of diffusion distances well (median per-cell Spearman
ρ 0.85) but not local neighbourhoods (median 14 of 30 nearest neighbours shared).

12. Click any other cell in the right-hand panel. The left panel redraws as that cell's
    distances, because both axes follow the focus; the colours stay the plasma cell's groups,
    since `plasma_groups` is a fixed obs column. Lock both axes (their padlocks) first to
    keep the plasma cell's distances while you explore.

(tut-cell-check)=
## Check the numbers

Table filters count the groups. Add a **Cell Table** with the columns `highres_celltype` and
`plasma_groups` and set "Advanced Search" as below. Each count was read from the app.

| Statement | Advanced Search (AND) | Table footer |
|---|---|---|
| 265 cells near in UMAP, far in diffusion | `plasma_groups` Equals `near in UMAP, far in diffusion` | 265 entries |
| 392 cells far in UMAP, near in diffusion | `plasma_groups` Equals `far in UMAP, near in diffusion` | 392 entries |
| 92 of the orange cells are pDCs, 66 NK cells | add `highres_celltype` Equals `pDC` (or `NK`) | 92 (66) entries |
| 274 of the blue cells are naive B cells, 111 memory B cells | add `highres_celltype` Equals `Mature Naive B cell` (or `Memory B cell`) | 274 (111) entries |
| The path has 13 cells | `trajectory_focus_cells` Not `not on path` | 13 entries |

The cells within a distance of 3 (step 7) are counted by the plot, not by a table: with **Max**
`3` and **Hide Outliers**, the line under the distance panel reads 724 (HSC), 1,956 (LMPP),
1,615 (GMP) and 748 (monocyte) "of 8,090 cells shown".

The Spearman ρ between the plasma cell's two rows (0.62), the walk probabilities and the dataset-wide
medians are not computed by AnnZarro; they come from {repro}`figures/fig2_cell_by_cell.py` in the
{ref}`companion repository <paper-companion>` and were checked when the store was built ({doc}`../data/demo-data`).

(tut-cell-views)=
## Open the views

The views of this tutorial, each also in the **Start here** box of its section. They are ready
for a local server with `bm_aging_annzarro.zarr` in its data directory; {ref}`tut-start-links`
says which part to change for another server address or store location.

::::{dropdown} Section 1: diffusion distance and path table
```{literalinclude} ../_static/panelsets/tutorials/tut-cell-distance-path.url.txt
:language: text
```
::::

::::{dropdown} Sections 2 and 3: distances as axes, groups on the UMAP
```{literalinclude} ../_static/panelsets/paper/cell-by-cell-umap-vs-diffusion.url.txt
:language: text
```
::::

The same panels as panel set files ({ref}`tut-tour-load-file`):
{download}`tut-cell-distance-path.json <../_static/panelsets/tutorials/tut-cell-distance-path.json>`,
{download}`cell-by-cell-umap-vs-diffusion.json <../_static/panelsets/paper/cell-by-cell-umap-vs-diffusion.json>`.
The paper's own panel a, with the walk, is on {doc}`../paper/cell-by-cell`.

(tut-cell-own-data)=
## Your own data

Any cells × cells matrix in `obsp` works the same way: a kNN graph (`connectivities`,
`distances`, sparse), a diffusion kernel, Palantir or Mellon kernels, or a dense distance you
compute. Dense rows are cheapest to read when each chunk holds whole rows; see
{doc}`../data/pairwise-matrices` for sizes and chunking. To store the two distances used here,
after `palantir.utils.run_diffusion_maps` (the base store `bm_aging.zarr` has its
`DM_EigenVectors` and `DM_EigenValues`):

```python
from scipy.spatial.distance import cdist
lam = adata.uns["DM_EigenValues"][1:]                           # drop the trivial first component
ms = adata.obsm["DM_EigenVectors"][:, 1:] * (lam / (1 - lam))   # Palantir's multiscale space
adata.obsp["diffusion_distance"] = cdist(ms, ms).astype("float32")
adata.obsp["umap_distance"] = cdist(adata.obsm["X_umap"], adata.obsm["X_umap"]).astype("float32")
```

The showcase store keeps `ms` as `obsm/X_diffusion`.

A dense 8,090 × 8,090 float32 matrix is 262 MB uncompressed; at a million cells a dense matrix
is not practical, and a sparse kNN or kernel matrix is the better choice.

## What you learned

- A row of an obsp matrix shows what one cell is similar to, by the measure you stored, not by
  the UMAP.
- Diffusion distance, which Palantir and Mellon build on, ranks every cell from near to far on
  one scale; a diffusion walk is a probability that depends on its step count and is zero
  beyond its reach.
- Moving the focus along a trajectory shows how each state's neighbourhood widens and narrows.
- Two obsp rows as axes compare two notions of distance for one cell, and the disagreeing cells
  can be marked and found on the UMAP.

Next: {doc}`gene-similarity` reads a genes × genes matrix the same way.
