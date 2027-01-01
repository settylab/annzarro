# Working on the data while collaborators view it

On a {doc}`lab server <lab-server>`, the people who explore a dataset in AnnZarro and the person
who computes on it can share one store. A computational researcher opens a Jupyter or VS Code
session on the server, adds a field to the store, and clicks **Refresh dataset**; from then on
everyone who views the dataset sees the new field, without a copy, an upload or a restart.

This page walks through one round. It needs:

- **Write access to the store, through your own account.** AnnZarro is read-only (except, if enabled, storing panel sets in a dataset; off on a server until
  you configure it, {ref}`dataset.panel_sets.write <policy-dataset-panel-sets-write>`), and
  its service account should only read the store ({ref}`lab-server-data-dir`). You write
  with your login on the server, in the store the data directory links to.
- **An AnnZarro admin account** (`annzarro user add --username alice --admin`,
  {doc}`authentication`), for the cache clear in step 3. With the default setting everyone else can still refresh
  (`dataset.refresh`, below); see {ref}`analyst-limits`.

## 1. Compute a field

Open the store with anndata and zarr, compute, and write only the new element with
`ad.io.write_elem`. The example adds a per-cell MHC class I score, the mean log expression of
six genes, to `bm_aging_annzarro.zarr` ({doc}`../data/demo-data`):

```python
import anndata as ad
import numpy as np
import zarr

path = "/lab/atlases/bm_aging_annzarro.zarr"            # the store the data directory links to
g = zarr.open_group(path, mode="r+", use_consolidated=False)
obs = ad.io.read_elem(g["obs"])
var = ad.io.read_elem(g["var"])
counts = ad.io.read_elem(g["layers/logged_counts"])

genes = ["H2-K1", "H2-D1", "H2-Q4", "H2-Q6", "H2-Q7", "B2m"]
cols = [var.index.get_loc(x) for x in genes]
obs["mhc1_score"] = np.asarray(counts[:, cols].mean(axis=1)).ravel().astype(np.float32)
ad.io.write_elem(g, "obs", obs)                # rewrites obs with the new column

zarr.consolidate_metadata(path)                # list the new element in .zmetadata
```

On a copy of the demonstration store this took 0.9 s; the score ranges from 0 to 2.43 (median
1.33). The same pattern writes a layer (`ad.io.write_elem(g["layers"], "name", array)`), an obsm
matrix or an obsp or varp matrix; give large dense arrays chunks as in {doc}`../data/chunking`.

`use_consolidated=False` matters: zarr refuses to edit a store opened through its consolidated
metadata. Prefer `write_elem` for the one element you changed over `adata.write_zarr(path)`,
which rewrites every element of a store others are viewing.

### If you skip `consolidate_metadata`

AnnZarro opens a store through its consolidated metadata (`.zmetadata`). An element written
afterwards is not listed there. **Refresh dataset** notices this, reads the store without the
stale listing from then on, so the new element still shows, and says so in a notice:

> Consolidated metadata out of date. This store's consolidated metadata is out of date:
> obs/mhc1_score is on disk but not in it. AnnZarro now reads the store without it, which is
> slower to open. Run zarr.consolidate_metadata(path) on the store, then Refresh dataset.

AnnZarro only reads your store here (even with in-dataset panel sets enabled, it writes nothing but those sets): it never rewrites `.zmetadata` or any other file, and the server
log says when it read around a stale listing. Gene and cell names, and every other element, are served as
before. Reading without the listing is slower to open, so run `zarr.consolidate_metadata(path)` and
refresh again to clear the notice. A request for an array that
was rewritten with another shape or dtype while `.zmetadata` still describes the old one answers
`500 stale_metadata` until then ({doc}`../reference/http-api`).

## 2. Refresh in AnnZarro

In the AnnZarro tab, click **Refresh dataset**, the icon right of the dataset button
({doc}`../user-guide/interface`; it is absent when the operator has set `dataset.refresh` to `off`, or to
`admins` and you are not one, {ref}`admin-dataset-refresh`). (In the desktop app **Ctrl+R**, **Cmd+R** on a Mac, does the same;
in a browser it reloads the page.) It:

1. asks the server to check the store against the disk (`POST /api/v1/data/refresh`). Whatever the
   check finds, the server starts a new generation of the dataset: every server process (each
   gunicorn worker) reads it afresh, and every browser's cached replies stop matching;
2. for an admin, also clears the server's cache for the dataset (`POST /api/v1/cache/reset`);
3. reloads the dataset list and reopens the dataset in your tab. `mhc1_score` now appears in
   every obs picker, for example as the colour of a Cell Plot.

Collaborators who already have the dataset open get the new values once their panels read the
dataset again; a **Refresh dataset** in their own tab does that at once and adds the new column
to their pickers.

If you wrote the file anew with other cells or genes, or in another order, their page says **The
dataset has changed. Refresh it.** as soon as it reads from it, and what they had on screen stays until they change it.
The names of the cells and genes tell, not their values: values written under the same names are
read as above. Of a store on the network the times or tags of a few files tell, so its page is
asked to refresh for the same cells too, and a change in other files alone is not seen.
Where several web servers give out one remote dataset and take up a new file one after another,
AnnZarro may tell of one change and of no later one until it is started again. After a change there,
press **Refresh dataset** once all of them have the new file.
A page that was opened only
seconds before may be asked to refresh for the same cells too, for their names were not read yet. `server.watch_names: false` in
the server's configuration turns this off.

## 3. Share the view

Build the view that shows the result (say, a UMAP coloured by `mhc1_score` next to a cell table
sorted by it) and give it to collaborators who only read:

- **Save panel set** stores it on the server, where every user of this server can load it
  ({doc}`../user-guide/panel-sets`);
- **Share link** copies a link to it ({doc}`../user-guide/share-links`).

Both name the dataset by its path and the new column by its name, so they keep working as long as
the store keeps the column.

(analyst-limits)=
## Limits

- **A plain browser reload is not enough.** The browser's reload button (or F5) reopens the page,
  but the server answers each read from its tags for the dataset's current generation
  ({ref}`revalidation`). Writing an element with `write_elem` changes the store's directory
  times, which changes those tags; overwriting chunk files in place
  (`g["obs/x"][:] = values`) does not, and both the browser and the server keep serving the old
  values until a **Refresh dataset**. Use **Refresh dataset** after every write. One thing does not wait for it: the
  z-score mean of a cell group on a CSR or dense layer is made against the kept gene statistics the server holds, and every request for it
  compares the layer's chunk files (name, size, modification time) with what the file was made from, so a chunk you rewrote is
  read again at once and the panel says so ({ref}`long-computations-reference`).
- **Every refresh reads the dataset again, for every user.** **Refresh dataset** starts a new
  generation whatever its walk of the files finds: nothing a file walk can see tells an in-place
  chunk write on a large store or on a network file system, so the server does not wait for a
  sign of change. It drops what it remembered of the dataset (values, scores, group results, name
  search) in every worker. Clearing the server's whole cache stays for admins
  (`POST /api/v1/cache/reset` answers `403 admin_only` otherwise). A store too large to walk
  within 3 s (the 95.6-million-cell Tahoe-100M store) answers `status: "partial"`; the app then
  says "Large dataset refreshed: AnnZarro cannot tell whether it changed, so it read it again".
  The first request after a refresh of a store that large is a cold read: expect the time of a
  first open, not of a cached read.
- **Who may refresh is a setting.** `dataset.refresh` (`server.dataset_refresh`) is `all` by default:
  every user who may read the dataset has the button. `admins` leaves it to administrators (needs login) and
  `off` turns it off for everyone, administrators included: the button is hidden and the request is
  refused. `--no-dataset-refresh` sets `off` for one run ({ref}`admin-dataset-refresh`). If the button is
  missing in your tab, the operator has limited it: ask them to refresh, or to restart the service.
  With login off and the default `all`, any visitor can ask for the re-check (and, on your own machine, the
  cache clear). That does no harm to the data: a refresh only reads the store, and it is rate-limited as
  below. On a lab server, turn login on ({doc}`authentication`).
- **One check every 10 seconds per dataset.** The server walks a dataset's files at most once per
  `server.refresh_min_interval_s` (default 10 s), across all workers (60 s for a user who is not an admin, on a
  dataset of more than 10,000,000 cells, `limits.refresh_min_interval_large_s`). A refresh sooner waits for
  the next walk, at most that long, and shares it with everyone waiting; it is never answered by a
  walk that started before it ({doc}`../reference/configuration`). On a copy of the
  demonstration store, a refresh 9.5 s after the previous one waited 9.5 s and then found the
  change.

Replacing a whole store (a new directory under the same link) is a different operation; see
{ref}`lab-server-updating`.
