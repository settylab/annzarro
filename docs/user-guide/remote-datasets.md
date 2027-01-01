# Remote datasets

AnnZarro can open a Zarr store that is not on the server's disk: in an S3 bucket (`s3://`), in
Google Cloud Storage (`gs://`) or on any web server (`http://`, `https://`). The **server** reads the
remote store, chunk by chunk, exactly as it reads a local one; the browser talks only to the
AnnZarro server. Because a remote path makes the server fetch a URL that a user typed, remote
stores are switched on and limited in the server's configuration.

## Open a remote store

1. Click the dataset button at the left of the dataset bar (or press **Ctrl+O**, **Cmd+O** on a Mac).
2. Type the store's URL into the search field of the dataset browser, for example
   `https://data.example.org/zarr/atlas.zarr` or `s3://my-lab-bucket/atlases/atlas.zarr`. The table
   offers **Open** *URL* as its first row. (The path field, opened with **/**, takes a URL too.)

   ```{figure} ../_static/screens/user-guide/remote-typed.png
   :class: screenshot
   :width: 60%
   :alt: The dataset browser open, with a URL typed into its search field and offered as the first row, Open http://127.0.0.1:8837/bm_aging_annzarro.zarr.

   A URL typed into the dataset browser.
   ```

3. Press **Enter**. The dataset bar shows the store's cells and genes, and new panels read from
   it. The store is then listed under **Recent** and **Remote** in the browser; select it there and
   **Check chunking** in the details pane runs the store check on it (a remote store is never
   checked on its own: that reads over the network).

   ```{figure} ../_static/screens/user-guide/remote-plot.png
   :class: screenshot
   :alt: A fold-change UMAP of H2-Q7, read from bm_aging_annzarro.zarr served over HTTP.

   `bm_aging_annzarro.zarr` read over HTTP: the fold-change UMAP of H2-Q7.
   ```

Remote paths work everywhere a local path does: in panel sets (the dataset is stored as the URL)
and in {doc}`share links <share-links>` (`?dataset_path=https%3A%2F%2F…`).


## What the server must allow

Remote stores need the optional readers: `pip install 'annzarro[remote]'` (fsspec with s3fs,
gcsfs and aiohttp). Without them, opening a remote URL fails with a message that names this
command.

The `server` section of the configuration decides which URLs may be opened
({doc}`../reference/configuration`):

| Key | Default | Meaning |
|---|---|---|
| `remote_stores` | `auto` | `auto`: allowed on a local single-user server (loopback host, login off, `proxy_count` 0); on any other server only URLs under `remote_allowlist`. `allow`: always allowed (limited to the allowlist if one is set). `deny`: never. |
| `remote_allowlist` | `[]` | URL prefixes a remote store must start with, e.g. `["s3://my-lab-bucket/atlases/", "https://data.example.org/zarr/"]`. With an allowlist, HTTP redirects are refused, so an allowed host cannot send the server elsewhere. |
| `remote_credentials` | `anonymous` | `anonymous`: unsigned requests (public buckets, plain HTTP). `environment`: the standard credential chain of the backend (`AWS_*` variables, `AWS_PROFILE` or `~/.aws`, instance roles; Google application default credentials). |
| `remote_connect_timeout_s` | `10` | seconds to establish a connection |
| `remote_read_timeout_s` | `30` | seconds to wait between bytes; a store that stops answering fails the request with HTTP 504 instead of holding it |
| `remote_request_timeout_s` | `120` hosted, `600` single-user | seconds one request may spend on remote reads in total; a host that trickles data slowly enough to avoid the read timeout still fails the request with HTTP 504 `remote_deadline` when this runs out (0 switches it off) |
| `remote_chunk_cache_mb` | `256` | in-memory cache of raw chunk bytes per open remote store (Zarr v3 stores; 0 switches it off) |

On a server with the admin interface, an administrator can also set this under **Admin > Data
sources > Remote datasets**: off, only a list of locations, or any location. The two keys above and
their environment variables are the upper limit; the admin can narrow it and not widen it
({ref}`admin-remote-datasets`).

The environment variables `ANNZARRO_REMOTE_STORES`, `ANNZARRO_REMOTE_ALLOWLIST`,
`ANNZARRO_REMOTE_CREDENTIALS`, `ANNZARRO_REMOTE_CONNECT_TIMEOUT`, `ANNZARRO_REMOTE_READ_TIMEOUT`,
`ANNZARRO_REMOTE_REQUEST_TIMEOUT` and `ANNZARRO_REMOTE_CHUNK_CACHE_MB` override these keys.

The server logs its decision at startup. For the test on this page (a local server with
`ANNZARRO_REMOTE_ALLOWLIST=http://127.0.0.1:8837/`):

```text
Remote store policy: remote stores allowed for http://127.0.0.1:8837; credentials=anonymous;
timeouts connect=10s read=30s; chunk cache 256 MB/store [remote_stores: auto (local single-user server)]
```

A URL outside the allowlist is refused with "Remote dataset URL is not under an allowed prefix
(remote_allowlist: …)".

```{note}
`annzarro start` on a laptop or HPC node (loopback, login off, `proxy_count: 0`, the default) is a
local single-user server, so `auto` opens any remote URL unless an allowlist is set. A server
behind a reverse proxy sets `proxy_count: 1` and then needs `remote_allowlist`.
```

```{warning}
On a server other people can reach, `remote_stores: allow` without an allowlist lets every user make
the server fetch any URL, including addresses on your internal network. Always set
`remote_allowlist` on a shared server; the server logs a warning when login is on and remote
stores are open to any URL.
```

## Limits

- **Zarr only.** An `.h5ad` file is read from local disk only; a remote `.h5ad` URL is refused.
  Convert it once with `adata.write_zarr(...)` ({doc}`../data/preparing-a-store`).
- **No credentials or query strings in the URL.** `https://user:pass@…` and pre-signed URLs
  (anything with a query string `?…` or a fragment `#…`) are refused; private buckets use `remote_credentials: environment`.
- **HTTP needs consolidated metadata.** A web server cannot list a directory, so obs columns and
  the keys of obsm, layers and the other groups are found only through `.zmetadata`. `anndata`'s
  `write_zarr` writes it by default; add it to an existing store with
  `zarr.consolidate_metadata(path)`. S3 and GCS list natively.
- **Not every change of a store is noticed** while the server runs. AnnZarro asks for the tags, or else the times and sizes, of the
  store's listing and of a few files of its cell and gene names; when these are others, an open page says that the dataset has
  changed. A change in other files alone is not seen, nor is any change while the store does not answer.
  While a dataset is being written anew, a plot can show old and new values together: wait until the
  writing is done, then press **Refresh dataset** ({ref}`lab-server-updating`). After rewriting a remote
  store, press **Refresh dataset** (it starts a new generation, so every worker opens the store again), or
  restart the server or send `POST /api/v1/cache/reset`. The z-score mean of a cell group on a CSR or dense layer
  keeps each gene's mean and SD in a file of kept gene statistics on the server; for a remote store its chunk listing is repeated at most
  once a minute, so a rewrite is seen within a minute, or at once by **Refresh dataset** ({ref}`long-computations-reference`).
- **Not in the desktop app.** The desktop app ships without the remote readers; use
  `pip install 'annzarro[remote]'` and `annzarro start` instead.

## Latency

The store root, its metadata and (with Zarr 3) recently read raw chunks are kept in memory per
URL; everything else is fetched on demand. Measured on public Vitessce AnnData stores:

- First open, with the full structure: 4 to 7 s. After that, 0.1 to 0.7 s per gene, obs column or
  embedding (13k cells, `gs://`).
- A store whose X is CSR-encoded must read the whole matrix to return one gene: 4 s per gene
  uncached, 1 to 1.5 s once its chunks are in the chunk cache (4k spots, HTTPS). Dense chunked
  layers avoid this ({doc}`../data/chunking`).
- A **sharded** Zarr v3 store ({ref}`zarr-format`) is read by HTTP range requests: the shard's
  index, then the chunks a request needs, not the shard file. The web server must honour the
  `Range` header (nginx, Apache, S3 and GCS do; `python -m http.server` does not, and a read then
  fails with an error that says so). The chunk cache keeps those index and chunk ranges too: in a
  local test, two rows of one chunk cost two requests with the cache and four without. Measured with
  a small test store and a range-capable local server, not on a public store.

## What was tested for this page

There was no public HTTPS AnnData Zarr store at hand, so this page was checked with a local web
server: `python -m http.server 8837` serving the folder that holds `bm_aging_annzarro.zarr` (Zarr v2,
consolidated metadata), and AnnZarro started with
`ANNZARRO_REMOTE_ALLOWLIST=http://127.0.0.1:8837/`. Typing
`http://127.0.0.1:8837/bm_aging_annzarro.zarr` into the dataset browser opened the store (8,090 cells,
16,285 genes) and the plots on this page were drawn from it. A URL outside the allowlist
(`https://example.org/x.zarr`) was refused with the message above. S3 and GCS stores go through
the same code path with a different fsspec backend but were not tested here.

```{admonition} What happens on the server
:class: note
Opening the store read its consolidated metadata (`.zgroup`, `.zattrs`, `.zmetadata`). Colouring the
UMAP by one gene's column of `layers/kompot_de_Young_to_Old_fold_change` (8,090 × 16,285, chunks of
1,024 × 1,024) made 8 HTTP requests to the web server: one per chunk of 1,024 cells that holds the
gene's column. The plot appeared 1.3 s after the page started loading, with the UMAP coordinates
already in the server's cache. The server's result cache answers a repeated request for the same
vector without going back to the store. For Zarr v3 stores, the chunk cache
(`remote_chunk_cache_mb`) also keeps the raw chunks, so another gene from chunks already fetched
is read locally; `bm_aging_annzarro.zarr` is Zarr v2, so this was not exercised here.
```
