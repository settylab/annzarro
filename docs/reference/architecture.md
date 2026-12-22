# Architecture

AnnZarro is a Flask server that reads AnnData stores slice by slice and a browser client that
asks for exactly the slices on screen. Nothing else is in between: no database, no
precomputation step, no copy of the data. Four panels added in 0.8.0 (Gene Signature, Cell Grouping,
Cell-Gene Plot, Cell Count Plot) ask for more than a slice: scores, groups and counts over many cells. The server
computes those on request, from the same arrays, within `limits` ({ref}`computed-on-request`), and keeps nothing
of them in the store.

```{figure} ../_static/figures/architecture.svg
:alt: Three columns. Browser: panels, layout and panel-set managers, data-manager with in-flight coalescing, cache-manager, wire decoder, browser HTTP cache. Server: login and path confinement, revalidation (ETag, 304), size guard (413), result cache, readers, encoding (binary or JSON), panel sets. Storage: zarr stores, h5ad files, remote zarr, and the sessions directory. Arrows: GET one slice from browser to server; one vector or a 304 back; compressed chunks from storage into the readers; panel sets read and written in the sessions directory.
:width: 100%

**One request, top to bottom.** A click sends one `GET` per affected panel. The server checks
access, answers an unchanged repeat with `304` before reading, refuses slices above the size
limit, serves from its result cache or reads only the overlapping chunks, and encodes one
vector.
```

## What happens on a click

Clicking a gene in a Gene Plot that is linked to a Cell Plot coloured by a layer:

1. The focused gene changes (header selector, history). Every panel whose configuration depends
   on the focused gene asks `DataManager` for its slice, here
   `GET /api/v1/data/layer/<key>?dataset_path=…&cols=<gene>&format=f32`.
2. `DataManager` returns a cached decoded slice if it has one (60 s), or joins a request already
   in flight for the same URL, or starts one.
3. The browser sends `If-None-Match` if it holds an earlier reply.
4. Server: login check (when enabled) and path confinement (hosted servers only), then
   `http_cache.conditional` computes the ETag from the URL and a `stat()` of the store and
   answers `304` on a match, without reading.
5. The route parses indices, applies the per-request caps (`400`) and the size guard (`413`),
   both from metadata only.
6. `get_reader` picks the zarr or h5ad reader. The reader's result cache (`core/caching.py`)
   answers a repeat of the same slice; otherwise zarr decompresses the chunks overlapping the
   requested column, or for a CSC matrix only `data[indptr[j]:indptr[j+1]]`.
7. `array_response` encodes the vector: binary float32 (float64 when not exact), dense or
   sparse, or JSON.
8. `wire.js` decodes it into a typed array; the panel restyles the existing plot.

Only step 6 touches the data, and only one chunk column of it.

## Server

| Module | Role |
|---|---|
| `annzarro/cli.py` | `annzarro start/stop/user/config/desktop`; merges the configuration: built-in `base.yaml` and `<env>.yaml` (`production` unless `--development`), `/etc/annzarro/config.yaml`, `~/.config/annzarro/config.yaml`, `./config.yaml`, `--config`, `ANNZARRO_<SECTION>_<KEY>` variables, flags ({doc}`configuration`) |
| `server/core.py`, `server/server.py`, `server/wsgi.py` | Flask app factory and route registration; `annzarro start` served through waitress (Flask's development server for debug mode and TLS); a WSGI factory for gunicorn |
| `server/serve.py`, `server/gunicorn_config.py` | `annzarro serve`: gunicorn with the bundled configuration, read from the same AnnZarro configuration as the app |
| `server/routes/data_routes.py` | slice routes, dataset listing, size guard, error mapping, panel-set routes |
| `server/routes/core.py`, `zarr_routes.py`, `static_routes.py` | config, status, auth/me, cache info/reset, remote-URL check, the single-page app |
| `server/http_cache.py` | ETag/304 and gzip |
| `server/auth.py`, `permissions.py`, `confinement.py` | users and login, panel-set ownership, keeping a hosted server inside its data directory |
| `core/__init__.py` | `get_reader`: `.zarr` and remote URLs to the zarr reader, `.h5ad` to the h5ad reader |
| `core/zarr_reader.py` | opens stores (consolidated metadata, zarr format 2, and 3 under zarr 3), slices dense arrays, CSR/CSC/COO groups, dataframes, categoricals and nullable encodings |
| `core/h5ad_reader.py` | the same interface over h5py for local h5ad files; sparse rows and columns are read lazily, each request opens and closes the file |
| `core/remote.py` | remote-store policy (allowlist, timeouts, credentials) and fsspec access |
| `core/caching.py` | per-dataset result cache with LRU eviction under `cache_memory_mb` |
| `core/array_response.py` | the wire format ({doc}`wire-format`) |
| `server/routes/gene_score.py`, `cell_groups.py`, `compute_stream.py` | `POST /data/gene_score` and `POST /data/cell_groups`: the two compute routes and their streamed replies ({ref}`computed-on-request`) |
| `core/gene_score.py`, `cell_groups.py`, `cell_grid.py`, `group_features.py` | the engines: gene scores, groupings, count grids, per-group statistics |
| `core/cost_limits.py` | the `limits:` table: when a computation asks first, when it is refused, how large a group, matrix or grid may get |
| `core/freshness.py`, `group_cache.py` | the dataset's generation (what Refresh starts), and the cache of group codes |

The server is stateless per request apart from caches: any process can answer any request,
which is what makes several gunicorn workers behind one proxy work
({doc}`../deployment/lab-server`).
What agents leave behind (grants, unlocks, proposals, images and the activity record) persists in the
state directory and survives a restart; every worker reads and writes the same files under a file lock,
so the workers share it rather than each keeping its own. They must therefore run on one machine, or on
machines that see the same state directory with working file locks.

### Caches, from browser to disk

| Cache | Where | Keyed by | Bound | Invalidated by |
|---|---|---|---|---|
| decoded-slice cache | browser, `cache-manager.js` | request URL | 1,000 entries, 1 GB, 60 s each | expiry; dataset change |
| in-flight table | browser, `data-manager.js` | request URL | requests currently running | completion |
| HTTP cache | browser | URL + ETag | browser policy | ETag changes when the store is rewritten |
| result cache | server, `core/caching.py` | dataset, method and arguments | `cache_memory_mb` (4,000 MB in the default production environment), `cache_dataset_limit` (20) datasets, LRU | a new generation of the dataset (**Refresh dataset**, `POST /api/v1/data/refresh`, `POST /api/v1/cache/reset`), restart |
| open stores and metadata | server, reader | dataset path | | the same |
| group codes | server, `core/group_cache.py` | dataset, generation and the grouping | `group_code_cache_mb` (512), emptied first when a computation needs room | the same |
| remote chunk cache | server, per remote store (zarr 3) | chunk key | `remote_chunk_cache_mb` (256) | restart |
| page cache | operating system | file | free RAM | the OS |

The result cache is safe under concurrent threads (`annzarro start`, threaded under waitress, serves
every request thread from one cache; each gunicorn worker process has its own); each entry's size is recorded when it is
added and exactly that is freed on eviction, so `memory_usage_mb` in `GET /api/v1/cache/info` is
what the cache holds. `cache_memory_mb`, `cache_enabled` and `cache_dataset_limit` take effect
when the app is configured, also for modules that imported the reader earlier.

A dataset has a **generation**: a small file under the state directory that every server process
(each gunicorn worker) looks at on each request. Every cache above is keyed on it. **Refresh dataset**
(`POST /api/v1/data/refresh`, open to every user) and `POST /api/v1/cache/reset` (admins only on a shared
server) start a new generation, so all workers read the dataset again, whether or not its files look
changed; a chunk overwritten in place changes nothing a check can see, which is why Refresh does not wait for
a sign of change. A restart does the same.

(computed-on-request)=
### Computed on request

A gene score, a grouping, a table of group statistics and a count are each one `POST` that streams
progress frames and then a result. The server estimates the cost from the matrix layout before it starts
(`limits.ask_first_s`, `refuse_s`), takes a place in the worker's compute lane, holds its memory on the worker's
ledger (`compute_budget_mb`), stops when the connection closes, and keeps nothing afterwards but the
group codes. A size limit (`matrix_values`, `groups`, the grid caps) always refuses; a time refusal may be run
with **Try anyway** within `try_max_s` ({doc}`../deployment/resource-limits`, {doc}`http-api`).

### Memory

Server memory follows the chunks being read, not the store. In the paper's v0.4.0 laptop
benchmark the server idled at 78 MiB and peaked at 81-102 MiB while serving a gene column or a
cell row of layers of 0.2 to 20 GB ({doc}`performance`). A selection on a sparse matrix's other axis (a gene column of CSR, a cell row of CSC),
in zarr and in h5ad, is a bounded scan that holds at most one block of stored indices, not the
whole matrix; it still decompresses every chunk, so it stays slow. The one pattern that still
needs memory on the order of the matrix is a cell row of a dense layer stored in whole-gene
chunks (12 GB at 1M × 5,000 in the paper's laptop sweep). See {doc}`performance`.

## Browser

The client is plain JavaScript modules served by the same Flask app (`static/js`), with
plotly.js for plots, DataTables (with SearchBuilder) for tables and chroma.js.

| Module | Role |
|---|---|
| `main.js` | boot, header (dataset menu, focused gene / focused cell with history), deep-link handling, Share link |
| `panel-manager.js`, `layout-manager.js` | tiled panels, splits; `saveLayout` / `restoreLayout` |
| `utils/layout-tree.js`, `ui/layout-dom.js` | the layout: the pure tree and its normal form (rows, splits of any number of panes); the one place that builds or edits the layout DOM (reconcile, handles) |
| `session-manager.js` | panel sets: save, load, import, export; autosave |
| `selection-tile.js` | the Welcome tile and "Create new panel" |
| `panels/cell-plot.js`, `gene-plot.js` | the two scatter plots (2D or 3D); sources obs, obsm, obsp, layer and var, varm, varp, layer, a gene score, a cell group's statistic |
| `panels/gene-signature.js`, `cell-grouping.js`, `cell-gene.js`, `cell-count.js` | the four panels of 0.8.0: a gene list with a score, factors and groups, the dot plot and heatmap of groups, and the count plot |
| `panels/cell-table.js`, `gene-table.js` | DataTables with filters; a plot can mask to a table's rows |
| `panels/plot-utilities/*`, `table-utilities/*` | controls, colour scales, aesthetics, listeners |
| `data-manager.js` | every request, coalescing, focus state and history |
| `cache-manager.js` | the decoded-slice cache |
| `utils/wire.js` | binary decoding |
| `utils/deeplink.js` | the `#view=` grammar ({doc}`deep-links`) |
| `utils/coverage.js`, `utils/panel-surface.js` | every panel says what is missing and why instead of drawing an empty plot |
| `config.js` | API endpoints, defaults, limits |

The browser holds only the vectors on screen: one float per cell per displayed vector, plus
the names of the cells shown. The focused cell and focused gene pickers search names on the
server, so a dataset of millions of cells never sends its full name list ({doc}`troubleshooting`).

## What AnnZarro does not do

AnnZarro is read-only: it never writes to your data (except, if enabled, storing panel sets in a
dataset; this is on in the desktop app and off on every server until it is configured,
{ref}`in-dataset-panel-sets`) and never runs user code. With that key off, the default on a server, the only files it writes are panel sets
in `<state_dir>/panel-sets/`, server logs, and (with login) the user file. That is what lets a lab
host datasets for many users without granting write access or letting anyone run code of their own
({doc}`../deployment/index`).
