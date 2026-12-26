# Reproducing a view and its figures

A {doc}`share link <share-links>` or a {doc}`panel set <panel-sets>` file is a recipe for a view,
and every exported plot carries the same recipe inside it. The rule is simple:

**The same store and the same AnnZarro version give the same view and the same figure**, on any
server, in the desktop app, today or in five years. Another version of AnnZarro opens the view
too, but may draw it differently, and says so.

This page says what carries over between deployments, what does not, and how to make a figure
again from the command line.

## What a saved view records

A link and a panel set record, next to the layout and every panel's settings:

- **The store by its name in the data directory**, for example `bm_aging_annzarro.zarr` or
  `datasets/bm_aging_annzarro.zarr`, whenever the store is inside the server's data directory. Any server
  whose data directory holds the store under that name opens the view, wherever that directory
  is. A panel set kept on the server also keeps the absolute path the store had, as a last hint. A store
  outside the data directory (the desktop app, an administrator's arbitrary path) is recorded by
  its absolute path. A copied link, a downloaded panel set and a figure hold less (below).
- **The store's fingerprint**, in two parts. The first says which cells and genes the store has:
  their counts and a digest of every cell name and every gene name. The second says which fields
  it has: a digest of its metadata, per group (obs, var, obsm, layers and so on), and the names
  of the fields. The data matrices are never read for it.
- **The AnnZarro version** that saved it.

## Opening a view on another deployment

When a link or panel set is opened, AnnZarro opens the store at the path the view names (a name relative to the
data directory first) and no other. If there is none, the layout opens without data and a notice says so. The
notice names, each with its whole path, the stores that may be meant: in the data directory, in your recent
datasets, or at the absolute path the view was saved with. They are

- a store with the same cells and genes (the fingerprint compares their names, so the numbers can differ), or
- a store with the same file name, unless the fingerprint says that it holds other cells or genes.

**Open that dataset** opens the view on the one that is named; if there are several, **Change dataset** lets you
choose. For a dataset named by an address (`https://`, `s3://`) the notice says why the address could not be
opened and offers **Retry**. Until you choose, the link in the address bar stays as it was.

AnnZarro then compares the fingerprints:

| The store here | What happens |
|---|---|
| the same store | the view opens; nothing is said |
| the same cells and genes, other fields (a column added or removed, say) | the view opens, with a notice naming the fields, e.g. "fields differ: obs/leiden is not in this store" |
| other cells or genes | a warning, "This store differs from the one the view was saved on", with the cell and gene counts of both. The layout is shown without data until you choose **Open anyway**, **Change dataset** or **Keep without data** |
| not found at all | the layout opens **without data**: every panel shows "no data" and keeps all its settings. A notice names the missing path and offers **Change dataset**, and the dataset button reads "No data: *path*" |
| saved with another AnnZarro version | the view opens, with a notice: "Saved with AnnZarro x.y.z; this is a.b.c. The view may look different." |

Opening a store does not hash its cell and gene names. They are hashed in the background the
first time a view is saved or shared, or a saved view is checked against the store (about
9 s for the 95.6 million cell names of Tahoe-100M on a laptop, with or without the files in the page cache; then remembered across restarts),
so nothing waits for it and the first plots of an opened store are not slowed. Until then a view is checked by its counts and fields, and the cell and
gene names are checked when they are ready.

### Change dataset

**Change dataset** (in the notice, on every "no data" panel, and the dataset button while a view has
no data) opens the dataset browser ({ref}`dataset-browser`) titled "Choose a dataset for this view", with
what the view was saved on at the top. The datasets with the same cells and genes carry a **same cells and
genes** tag (or **same size**, **same name**) and the **Like this view's dataset** button, on at first, narrows the
table to them (it does not narrow the **Found in titles, attribution and READMEs** section of a description search,
whose datasets carry the same tags). You can also type a path in the path field; a shared server opens it only inside its data
directory ({doc}`../deployment/hosting-checklist`). The view then opens on the chosen store. On a store
with other cells or genes the warning above comes first.

### Fields the store does not have

A panel whose settings name something the store lacks (an obs or var column, a layer, an obsm
key, a gene or a cell) keeps that setting and says "not in this dataset": in the menu that picks it, and in a notice
when the panel is drawn. Nothing else fails. Switch back to a store
that has it and the panel shows it again, as saved.

## What does not carry over

- **Another store.** A view is a recipe, not data. On a store with other cells, other genes or
  other values, the same settings draw other plots; the fingerprint is there so that you are told.
  A store edited in place without any file moving its timestamp keeps its old fingerprint until it
  is refreshed (**Refresh dataset**).
- **Another AnnZarro version.** Defaults, automatic point sizes, colour handling and the drawing
  library change between versions. A view saved with one version opens in later ones (a corpus of
  v0.4.0 links and panel sets is opened by every test run), but only the same version promises the
  same picture.
- **Another browser or screen, for what is on screen.** The plots on screen and the "As shown"
  export depend on the tile size, the screen's pixel ratio, the graphics card and the fonts of
  the browser. The full-size export (the **Export** buttons and `annzarro export`) depends on the
  panel's export width, height and scale, not on the window; across computers it can still differ
  in how the graphics card draws the points. The default font, Open Sans, ships with the app and is
  embedded in exports, so text no longer depends on the fonts of the computer unless you chose another one.

## Figures that carry their own recipe

Every PNG and SVG exported from a plot ({doc}`export`) carries what draws it: that plot's settings and those of the
panels it reads (a table that filters it, a grouping that colors it), each as a whole, also a setting that the picture
does not show; the cells shown, the focused cell or gene where the
picture draws or follows it, the dataset's **file name** and digests that recognize it, the export size and the AnnZarro
version. So a filter the picture hangs on, a list of genes or cells it is drawn from and names given to groups are in the
file; a notice says so at the export. It holds no folder or path, no names of the dataset's other fields and no other
panels. A downloaded panel set and a copied link hold no absolute path and no list of field names either; a link and a
set keep the folder below the server's data directory, by which the dataset is found. **To send a view, use Share link,
not the address line**: the address line keeps the whole view, the absolute path included, so that a reload works.

JPEG, WebP and copied images carry nothing. In a PNG the recipe is a `tEXt` chunk with the keyword `annzarro-recipe`; in
an SVG it is the first `<metadata>` element. A figure made by an earlier version holds more (every panel, every field
name, the folder below the data directory). To read it:

```console
$ python -c "from annzarro.export import read_recipe; import json, sys; \
    print(json.dumps(read_recipe(sys.argv[1]), indent=1)[:300])" fig.png
```

## `annzarro export`

`annzarro export` draws a panel set's plots without a browser window, exactly as each plot's **Export** button
would, using the Chrome, Chromium or Edge that is already on the computer. Choosing the set, the panels and the
formats is in {doc}`headless-export`. What matters for reproducing a figure:

```console
$ annzarro export data.zarr --panel-set "Figure 2" --format svg --out fig/
$ annzarro export data.zarr --from fig/cell-plot-1.svg --out again.svg
```

`--from` makes a figure again from the recipe inside an exported PNG or SVG. If the dataset has other cells or genes than the
view was saved on, or the view was saved with another AnnZarro version, the command says so and what to do; the options
(`--allow-other-store` among them) and the exit statuses are in {doc}`headless-export` and {doc}`../reference/cli`.

WebGL is drawn in software (SwiftShader), so the graphics card does not enter the result. Exported twice from the
same panel set and dataset with the same AnnZarro and browser versions, each time in a fresh server and browser,
the SVGs are identical byte for byte and the PNGs pixel for pixel; the test suite checks this on every run
(`annzarro/tests/integration/test_export_reproducible.py`). A different browser version can draw a little
differently.

```{note}
The points of a plot are drawn with WebGL, so in an SVG they are one embedded bitmap, as in any
SVG export ({doc}`export`); axes, labels and legend are vector graphics. Prefer SVG for
publication: its text stays text, and the bitmap of the points is the same pixels as the PNG's.
```

```{admonition} What happens on the server
:class: note
Opening a saved view asks `/api/v1/data/fingerprint` once ({doc}`../reference/http-api`). The
fingerprint reads the store's metadata files and its cell and gene names, never a data matrix,
and is stored in `~/.annzarro/fingerprints/`. The server is read-only (except panel sets saved in a dataset, if enabled); panel sets stored in a dataset do not change its fingerprint ({ref}`in-dataset-panel-sets`).
```
