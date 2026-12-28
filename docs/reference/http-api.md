# HTTP API

The web client talks to the server only through the JSON/binary API under `/api/v1`. The same
API is open to scripts: anything the browser can show, `curl` or Python can fetch. It is
read-only for data (except, if enabled, storing panel sets in a dataset: the
`/dataset/panel-sets` endpoints); the other writes are panel sets in the state directory.

The examples below were called against a server started with

```bash
annzarro start --host 127.0.0.1 --port 8812 --no-browser --auth-disabled \
    --data-dir ~/annzarro-data
```

on the demonstration store `bm_aging_annzarro.zarr` (8,090 cells × 16,285 genes). Outputs are copied
from those calls; long paths are shortened to `$DS`. The route tables follow the code of 0.9.1.

## Conventions

Paths
: Every route below is under `/api/v1`. On a server mounted under a path
  (`server.url_prefix`, {doc}`../deployment/lab-server`) they are under `<prefix>/api/v1`.

Changing requests
: With login on, every `POST`, `PUT` and `DELETE` of a signed-in session (panel-set saves, renames,
  imports and deletes, `/data/refresh`, `/cache/reset`, `/logout`, and every admin route) must send
  the session's token in `X-AnnZarro-CSRF`. The web client reads it from `<meta name="annzarro-csrf">`
  of the page. A browser's `Origin` must equal the server's own address (behind a proxy that
  terminates TLS or rewrites `Host`, set `server.proxy_count`), and `Sec-Fetch-Site`, when sent, must be
  `same-origin`; otherwise `403` `csrf_failed`. An anonymous request passes this check and is
  answered `401`. Scripts that sign in with a session cookie must send the header; `GET`
  routes and token-less clients of a server with login off (`curl`, `annzarro export`) are not
  affected, though a browser-sent `Origin` is still checked. `POST /login` instead carries the
  form's `login_csrf` field with the matching `annzarro_login_csrf` cookie (both come from `GET /login`),
  and `/logout` is `POST` only: `GET /logout` answers `405` with a one-button form.

`dataset_path`
: Every data route takes the dataset as a query parameter: an absolute local path to a
  `.zarr` directory or `.h5ad` file, or a remote zarr URL (`s3://`, `gs://`, `https://`; see
  {doc}`../user-guide/remote-datasets`). On a hosted server (login on, or listening beyond
  localhost) local paths must resolve inside the data directory, otherwise `403`
  `outside_data_dir`. A restricted user ({ref}`http-restricted`) sends and receives the display name
  (`pub/p1.zarr`) in place of the absolute path.

`rows`, `cols`
: Positional indices, comma-separated (`rows=2089` or `cols=1,5,9`) or a JSON list
  (`cols=[1,5,9]`). Rows index cells (for `obsp`, `X`, layers, `obsm`, `obs`) or genes (for
  `varp`, `varm`, `var`); columns index genes for `X` and layers. Omitted means all. A parameter
  that is present but not a list of non-negative integers (`rows=`, `cols=abc`, `cols=-1`) is
  refused with `400` `bad_indices`; it is never widened to "everything". An index at or beyond
  the length of its axis is refused with `400` `index_out_of_range`.

`dataset_rows`
: Rows of the dataset, in the same forms as `rows`, on `/data/X`, `/data/layer/<k>`,
  `/data/obs`, `/data/obsm/<k>` and `/data/obsp/<k>`. It differs from `rows` only under a cell
  subset, where `rows` are positions among the cells shown and `dataset_rows` can name a cell
  the subset does not show ({ref}`http-outside-cells`). It is checked against the dataset's
  cell count. Sending it with `rows` is `400 rows_conflict`; any other data route refuses it
  with `400 dataset_rows_unsupported` instead of ignoring it.

`format=f32`
: Ask for the binary encoding of a numeric slice ({doc}`wire-format`). Accepted on `/data/X`,
  `/data/layer/<k>`, `/data/obsm/<k>`, `/data/varm/<k>`, `/data/obsp/<k>`, `/data/varp/<k>`, and on
  `/data/obs` and `/data/var` when exactly one column is requested. Non-numeric slices answer JSON
  regardless; check `Content-Type`.

`categorical=codes`
: With `format=f32` on `/data/obs` or `/data/var` and one column that is categorical: the column
  as integer codes plus its category list, one byte per cell up to 128 categories
  ({ref}`categorical-codes`). Without it a categorical column answers JSON, as it always has.

`categories=used` or `categories=ranked`
: On `/data/obs` and `/data/var` with one categorical column and `categorical=codes`. `used`: only
  the categories the returned rows use, the codes renumbered into them; the reply says the
  column's count (`X-Annzarro-Categories-Total`, or `n_categories` in JSON). A column with more
  than 65,536 categories is always answered the `used` way. `ranked`: no labels; each row's
  category is sent as its rank in the whole column, most cells first, ties in stored order
  (`X-Annzarro-Categories-Order: ranked`, `X-Annzarro-Categories-Used` categories used in the
  whole column). The ranking is computed once per store and column and cached (512 MB at most);
  the web client colours a column of more than 64 categories in at most 64 entries chosen from these
  ranks (and the counts and stored colours it reads), by default not by rank mod 64
  ({ref}`categorical-codes`, {ref}`many-categories`).

`category_ranks=r1,r2,...`
: On `/data/obs` and `/data/var` with one categorical column: JSON
  `{"column", "ranks", "labels"}`, the labels of those ranks of the column's ranking, at most
  5,000 per request. The web client asks for the legend's names this way.

Errors
: JSON `{"error": "<sentence>", "reason": "<code>", ...}`. `reason` is machine-readable (table
  below); older routes send only `error`.

Authentication
: With login enabled, every route needs the session cookie set by `POST /login` (form fields
  `username`, `password`) except `/login`, `/logout`, `GET /api/v1/health`, the public site pages
  ({ref}`http-site`, which include `/robots.txt` and `/.well-known/security.txt`) and the static
  files of the page. `GET /metrics` asks no login either: it answers by the client's address
  (`server.metrics_allow`, {doc}`../deployment/monitoring`). Without a session an API route answers `401`
  `{"error": "Authentication required", "reason": "login_required"}` before anything else is checked; the
  client uses `login_required` to tell an expired login from other `401`s. Scripts log in through
  the form and reuse the cookie: `curl -c jar -d "username=...&password=..." https://host/login`,
  then `curl -b jar ...`. There is no token endpoint.

Cross-origin requests
: No `Access-Control-Allow-Origin` header is sent unless `server.cors_enabled` is set; then it
  applies to `/api/*` for the origins in `server.cors_origins` ({doc}`configuration`).
  Without it, a data request that names a web address (`https://`, `s3://`, `gs://`) and comes from a page of another site is answered
  `403` with `"reason": "other_site"`. AnnZarro's own page, a link to it and programs are not concerned.

## Data slices

These are the routes one click uses. All are `GET`, all accept `If-None-Match` and answer
`304` when the store has not changed ({doc}`wire-format`).

| Route | Slice | Typical request (one click) | Path value |
|---|---|---|---|
| `/data/layer/<key>` | `layers[key]` | `cols=<gene>` (Cell Plot colour) or `rows=<cell>` (Gene Plot colour) | layer name |
| `/data/X` | `X` | `cols=<gene>` or `rows=<cell>` | none |
| `/data/obsp/<key>` | `obsp[key]` | `rows=<cell>` (required; up to 1,000 rows, and `cols=` only filters them) | obsp key |
| `/data/varp/<key>` | `varp[key]` | `rows=<gene>` (required, as obsp) | varp key |
| `/data/obsm/<key>` | `obsm[key]` | `column_name=0` (one axis; the web client names the column, which also works for dataframe-valued keys) or `cols=0`. Sparse obsm matrices are read with positional columns `0..n-1` | obsm key |
| `/data/varm/<key>` | `varm[key]` | `cols=<i>`; `column_name=` | varm key |
| `/data/obs` | `obs` columns | `columns=<name>[,<name>...]`, optional `rows=`, `include_categories=false`; one column: `format=f32`, `categorical=codes` | none |
| `/data/var` | `var` columns | `columns=<name>[,...]`, optional `cols=` (gene indices); one column: `format=f32`, `categorical=codes` | none |
| `/data/uns/<key>` | one `uns` entry, decoded: string, number, list or (for a group) a dict | `/data/uns/leiden_colors`, `/data/uns/neighbors/params/n_neighbors` | uns key, `/` for nesting |

A row of an obsp matrix over millions of cells is asked for with `format=sparse`: `GET /data/obsp/<key>?dataset_path=...&rows=<cell>` (or `dataset_rows=<row>`) returns `{"format": "sparse", "n": <cells shown>, "columns": [...], "data": [...]}`, the cells that have a stored value and those values; every other cell has none. One row only, and no `cols=`. A row-compressed (csr) matrix reads the row alone. A column-compressed (csc) one is found by looking at all its stored entries, and is refused with `422 obsp_row_too_costly` above `limits.obsp_row_scan_max_entries`; a dense matrix is refused with `413 read_too_large` when one row is over `server.max_read_mb`. The large Cell Plot uses it to color by an obsp row.

An obsp source of a grouping (`{"type": "obsp", "key": ..., "column": <cell name or row>}`) may name its cell by `row` (a dataset row) instead of `column`; that needs neither the cell names nor the `limits.obsp_source_max_cells` cap.

JSON replies are `{"data": ..., <identifying fields>}`. A 2-D slice keeps its shape (a gene
column is a list of one-element lists); `obs`/`var` reply `{"data": {"<column>": [...]}}` plus
`"categories": {"<column>": [...]}` for categoricals.

```console
$ curl -s "http://127.0.0.1:8812/api/v1/data/obsm/X_umap?dataset_path=$DS&rows=2089"
{"data":[[15.542579,-0.469834]],"obsm_key": "X_umap", "dataset_path": "$DS"}

$ curl -s "http://127.0.0.1:8812/api/v1/data/obs?dataset_path=$DS&columns=kompot_da_Young_to_Old_lfc_zscore&rows=2089,4236"
{"data":{"kompot_da_Young_to_Old_lfc_zscore":[10.990220651790553,-3.3363849826473744]},"dataset_path":"$DS"}

$ curl -s -D - -o fc.bin "http://127.0.0.1:8812/api/v1/data/layer/kompot_de_Young_to_Old_fold_change?dataset_path=$DS&cols=2551&format=f32"
HTTP/1.1 200 OK
X-Annzarro-Shape: 8090,1
X-Annzarro-Dtype: float32
Access-Control-Expose-Headers: X-Annzarro-Shape, X-Annzarro-Dtype, X-Annzarro-Encoding, X-Annzarro-Nnz, X-Annzarro-Categories-Bytes, ETag
X-Annzarro-Encoding: dense
Content-Type: application/octet-stream
Content-Length: 32360
ETag: W/"bacbfc34ca6b53360c0b06d1992739a6767bfba0"
Cache-Control: private, no-cache
```

(Server and Date headers omitted.) 32,360 bytes = 8,090 float32 values.

### From Python

A complete client for numeric slices, run against the demonstration store:

```python
import numpy as np
import requests

BASE = "http://127.0.0.1:8812/api/v1"
STORE = "/path/to/bm_aging_annzarro.zarr"


def get_slice(route, **params):
    """One slice of a matrix as a dense numpy array, via the binary encoding."""
    r = requests.get(f"{BASE}/data/{route}",
                     params={"dataset_path": STORE, "format": "f32", **params})
    r.raise_for_status()
    if not r.headers["Content-Type"].startswith("application/octet-stream"):
        return r.json()["data"]                      # not numeric: JSON fallback
    shape = tuple(int(d) for d in r.headers["X-Annzarro-Shape"].split(","))
    dtype = "<f4" if r.headers["X-Annzarro-Dtype"] == "float32" else "<f8"
    if r.headers["X-Annzarro-Encoding"] == "dense":
        return np.frombuffer(r.content, dtype=dtype).reshape(shape)
    nnz = int(r.headers["X-Annzarro-Nnz"])
    width = np.dtype(dtype).itemsize
    values = np.frombuffer(r.content, dtype=dtype, count=nnz)
    positions = np.frombuffer(r.content, dtype="<u4", count=nnz, offset=nnz * width)
    out = np.zeros(int(np.prod(shape)), dtype=dtype)
    out[positions] = values
    return out.reshape(shape)


genes = requests.get(f"{BASE}/data/genes", params={"dataset_path": STORE}).json()["genes"]
g = genes.index("S100a9")
fc = get_slice("layer/kompot_de_Young_to_Old_fold_change", cols=g)
print("S100a9 fold change:", fc.shape, fc.dtype, round(float(fc.min()), 3), round(float(fc.max()), 3))

kernel_row = get_slice("obsp/DM_Kernel", rows=2089)
print("DM_Kernel row of cell 2089:", kernel_row.shape, kernel_row.dtype, "non-zero:", np.count_nonzero(kernel_row))

age = get_slice("obs", columns="Age")
print("Age (categorical, JSON fallback):", type(age).__name__, age["Age"][:3])
```

```text
S100a9 fold change: (8090, 1) float32 -1.458 0.314
DM_Kernel row of cell 2089: (1, 8090) float64 non-zero: 31
Age (categorical, JSON fallback): dict ['Young', 'Young', 'Young']
```

A categorical column comes binary too when the client also asks for codes:

```python
import json


def get_categorical(route, column, **params):
    """A categorical obs/var column as (codes, categories); code -1 is missing."""
    r = requests.get(f"{BASE}/data/{route}", params={"dataset_path": STORE, "columns": column,
                     "format": "f32", "categorical": "codes", **params})
    r.raise_for_status()
    if r.headers.get("X-Annzarro-Encoding") != "categorical":
        raise ValueError(f"{column} is not categorical")
    lead = int(r.headers["X-Annzarro-Categories-Bytes"])
    codes = np.frombuffer(r.content, dtype=np.dtype(r.headers["X-Annzarro-Dtype"]).newbyteorder("<"),
                          offset=lead)
    return codes, json.loads(r.content[:lead])


codes, categories = get_categorical("obs", "Age")
print("Age codes:", codes.dtype, codes[:3], categories)
```

```text
Age codes: int8 [2 2 2] ['Mid', 'Old', 'Young']
```

`DM_Kernel` is stored as float64 and its values do not survive a round trip through float32,
so it travels as float64; the 31 non-zeros arrive as 372 bytes.

### When a column cannot be read

- `/data/obs` and `/data/var` with named `columns`: a column the dataset does not have is `404
  key_not_found`; a listed column that cannot be read is `400 unsupported_type` (the error names
  the column and its encoding) or `500 read_failed` / `stale_metadata`. A failed read is never
  answered `200` with an empty list.
- `/data/obs` and `/data/var` **without** `columns` (every column): one unreadable column does
  not fail the request. The reply then carries `"errors": {"<column>": {"reason": ..., "error":
  ...}}` next to `data`.
- `/data/obsm/<key>` and `/data/varm/<key>`: an unknown `column_name` is `404 key_not_found`
  (`obsm 'X_umap' has no column 'nope'`); an encoding the server cannot read is `400
  unsupported_type`.
- A request for a layer, obsp or varp key on a dataset that has no `layers`, `obsp` or `varp`
  group at all is `404 key_not_found`, like any other missing key.

## Cell subsets

Datasets with more cells than `ui.defaults.subset_threshold` (200,000) open on a reproducible
subset of `subset_size` cells (100,000, seed 0); the user can change it in the app. The design,
including the selection function, is in {doc}`../design/subsetting`.

A subset is described by a spec, sent as the `subset=` query parameter (compact JSON, at most
2,000 characters), or the words `all` and `auto`:

```json
{"n": 1000, "seed": 0}
{"n": 300, "seed": 0, "balance": "Age"}
{"n": null, "seed": 0, "where": [{"col": "Age", "op": "in", "values": ["Old"]}]}
```

`n: null` means every cell that passes `where`, an AND of conditions on obs columns: `in`,
`not_in` (`values`), `>`, `>=`, `<`, `<=`, `==`, `!=`, `between` (numbers; with `"as": "number"` in the
condition a text that is a number, `"01"`, counts as it, without it text passes none), the case-insensitive
text conditions `contains`, `not_contains`, `starts_with`, `not_starts_with`, `ends_with`,
`not_ends_with` (one non-empty text `value`) and `empty`, `not_empty` (no value; a missing value
is empty text). An item of `where` may also be a group, `{"any": [...]}` (OR) or `{"all": [...]}`
(AND), whose members are conditions or groups, nested at most 2 deep (16 conditions in all). The same spec selects the same cells on
every machine and release.

`"part": j` (0-based, default 0) selects part j of the partition of the eligible cells into
`ceil(eligible / n)` disjoint parts, which together hold every eligible cell once. Part 0 is the
spec without `part`, and its `key` is written without it. Every route that takes `subset=` takes
the part; a part past the last is `400 part_out_of_range`.

`GET /data/subset?dataset_path=&subset=` resolves a spec and describes it. The reply has `n`
(cells in this part), `n_total`, `n_eligible`, `part`, `parts` (the number of parts) and, for a
balanced spec, per group `total`, `shown` (in this part) and `before` (in parts 0..part-1):

```console
$ curl -s "http://127.0.0.1:8812/api/v1/data/subset?dataset_path=$DS&subset=%7B%22n%22%3A300%2C%22seed%22%3A0%2C%22balance%22%3A%22Age%22%7D"
{"defaults":{"seed":0,"size":100000,"threshold":200000},"groups":{"Mid":{"before":0,"shown":100,"total":2057},"Old":{"before":0,"shown":100,"total":3116},"Young":{"before":0,"shown":100,"total":2917}},"key":"{\"n\":300,\"seed\":0,\"balance\":\"Age\"}","n":300,"n_eligible":8090,"n_total":8090,"part":0,"parts":27,"subset":{"balance":"Age","n":300,"seed":0}}
```

The last of the 27 parts (`"part": 26`) holds the 290 cells left; the 2,057 Mid cells were all
shown by earlier parts, so it is Old and Young only:

```text
"groups":{"Mid":{"before":2057,"shown":0,"total":2057},"Old":{"before":2872,"shown":244,"total":3116},"Young":{"before":2871,"shown":46,"total":2917}},"n":290,"part":26,"parts":27
```

With `subset=` the cell-axis routes (`/data/cells`, `/data/obs`, `/data/obsm`, `/data/obsp`,
`/data/X`, `/data/layer`, `/data/names`, `/data/dataset_structure`) answer for the subset only:
cell positions in requests and replies are positions within the subset, and whole-axis reads are
cut to it. Gene-axis routes are unchanged. JSON and `format=f32` both work; a fold-change gene
column for `{"n":1000,"seed":0}` came back as `X-Annzarro-Shape: 1000,1`, 4,000 bytes, with its
own `ETag`. `/data/cells` with a subset reads only the subset's names: the index is read one
chunk at a time and only the wanted names are decoded, so naming the 100,000 cells of a
10-million-cell store takes about 0.3 s instead of 2.9 s for reading every name
({doc}`performance`). `/data/paginated`, `/data/statistics` and `/data/by_path` cannot apply a subset and
refuse one with `400 subset_unsupported`. A malformed spec is `400 bad_subset` (it never falls
back to every cell); a `where` or `balance` column the dataset does not have is `404
key_not_found`.

`/data/subset` also lists what this server's cell-axis routes understand beyond `rows=`:
`"features": ["dataset_rows", "locate", "names_scope", "locate_parts", "carry"]`. A client sends the
parameters below only to a server that lists them (an older server would ignore `dataset_rows` and
answer for every row). `locate_parts` is `parts=1` on `/data/subset/locate` (with `dataset_rows`, the
parts that hold each cell); `carry` is `carry=1` on `/data/subset`, which applies a spec made on another
dataset as far as this one can ({doc}`../design/subsetting`).

(http-outside-cells)=
### A cell the subset does not show

A focused or locked cell from another part, or one a `where` filter leaves out, is still a
cell of the dataset, and its rows mean something over the cells shown: its kNN or diffusion row
coloured over them, its own expression row. `rows=` cannot name it, so the cell-axis routes take
its dataset row as `dataset_rows=`. An obsp row comes back over the subset's cells, exactly as
a shown cell's row does; a layer or `X` row is the cell's own; `cols` of obsp stay positions
among the cells shown. Here part 2 of `{"n":3000,"seed":0}` on `bm_aging_annzarro.zarr`, and dataset
row 1, a cell of part 1:

```console
$ curl -s "http://127.0.0.1:8812/api/v1/data/names?dataset_path=$DS&subset=$S&entity=cells&q=HSPC_Young_1%23AAAGGATTCAAACCCA-1&mode=exact"
{"matches":[],"total":3000,"truncated":false}

$ curl -s "http://127.0.0.1:8812/api/v1/data/names?dataset_path=$DS&subset=$S&entity=cells&q=HSPC_Young_1%23AAAGGATTCAAACCCA-1&mode=exact&scope=dataset"
{"matches":[{"index":null,"name":"HSPC_Young_1#AAAGGATTCAAACCCA-1","row":1}],"total":8090,"truncated":false}

$ curl -s -D - -o row.bin "http://127.0.0.1:8812/api/v1/data/obsp/diffusion_walk_t5?dataset_path=$DS&subset=$S&dataset_rows=1&format=f32"
X-Annzarro-Shape: 1,3000
X-Annzarro-Encoding: sparse
X-Annzarro-Nnz: 1097
Content-Length: 8776
```

(`$S` is the URL-encoded spec `{"n":3000,"seed":0,"part":1}`; other headers omitted.) The
walk from that cell reaches 1,097 of the 3,000 cells of part 2. Without a subset `dataset_rows`
is the same as `rows`. A shown cell reads byte for byte the same either way, but the two URLs
have their own `ETag`s.

`/data/names` (the typeahead behind the header pickers) answers `{"matches": [{"name",
"index", "row"}], "truncated", "total"}`: `index` is the position among the cells shown, `row`
the dataset row (the same without a subset). Under a subset it searches the shown cells only;
`scope=dataset` searches every cell of the dataset, and a cell not shown has `"index": null`.
The dataset-wide search uses the same name index as a request without a subset, which the
server builds on first use (6.2 s at 50 million cells) and then keeps, within
`server.name_index_max_mb`. A dataset whose index would not fit (about 30 bytes per name:
30 GB at a billion cells) gets none: its names are scanned a chunk at a time, and the reply
also has `"scanned"` (names read) and `"partial"`: true when the scan stopped before the end
(`server.name_search_scan_names`, 100 million by default; or a full page of names starting
with the query, or the exact match, was found), so the matches may differ from a full
search, with a `"note"` in words. `GET /data/names/status` answers `streaming` for such a
dataset and builds nothing.

`/data/subset` also takes `client=` (an id the page makes for itself) and `priority=low`. A request
for another subset of the same dataset from the same `client` stops the computation of an older one
at its next block of a million rows (`409 {"reason": "subset_superseded"}` for the older); a
`priority=low` request, a read ahead of the next part, is stopped by any request of the page for a
subset and stops none. Requests without a `client` are never stopped. The cells of a part are read
for their names only when something asks: `/data/obs?columns=_index&rows=` reads the chunks of
those rows, and a dataset above `ui.defaults.names_on_demand_above` cells does not read all of
them for a part ({ref}`names-on-demand`).

`GET /data/subset/locate?dataset_path=&subset=` translates cells between the two index spaces
without names, up to 1,000 per call: `rows=` (positions) answers `{"dataset_rows": [...]}`,
`dataset_rows=` answers `{"rows": [...]}` with `-1` for a row the subset does not show. The
client uses it to carry the focused and locked cells across a part step:

```console
$ curl -s "http://127.0.0.1:8812/api/v1/data/subset/locate?dataset_path=$DS&subset=$S&rows=0,1,2"
{"dataset_rows":[0,6,7]}
$ curl -s "http://127.0.0.1:8812/api/v1/data/subset/locate?dataset_path=$DS&subset=$S&dataset_rows=0,1,2,2991"
{"rows":[0,-1,-1,-1]}
```

(http-gene-score)=
## Gene signature scores

`POST /data/gene_score?dataset_path=` gives one number per cell for a list of genes, a *signature*.
The dataset is named in the query, as on every data route (the access gate and the path checks read it);
the recipe and the cells to show go in a JSON body, because a long list of gene names does not fit a request line.

```json
{"recipe": {"genes": ["CD3E", "CD8A"], "input": "X", "method": "zscore_mean", "clip": 10},
 "subset": {"n": 100000, "seed": 0},
 "estimate_only": false,
 "confirm": false}
```

The **recipe** is the whole definition of a score. Only `genes` is required.

| Field | Default | Meaning |
|---|---|---|
| `genes` | (required) | gene names, matched exactly; a repeated name counts once. There is no limit on their number: the body may be up to 16 MB (`413 request_too_large` above it), and the cost estimate refuses a score that would take too long |
| `input` | `"X"` | `"X"`, or the name of a layer |
| `method` | `"zscore_mean"` | `zscore_mean`: the mean over genes of the z-score `(x - mean) / sd`, clipped at plus and minus `clip`. `mean`: the mean over genes of `x`. `sum`: the sum over genes of `x` (a gene with no value in a cell adds nothing; a cell with no value for any gene is NaN). `fraction_of_genes` (named `detected` before 0.8.0, still accepted and answered as `fraction_of_genes`): the share of the genes whose value is above `detect_above` in the cell, 0 to 1 (a share, so it is unchanged by a gene missing from the dataset). `fraction_of_total`: the sum over genes of `x` over the sum of the cell's finite values over **all** genes, times 100, so in percent (see below). `control_adjusted`: the mean over genes of `x`, less the mean of `x` over control genes (Tirosh et al. 2016, as scanpy's `score_genes`; see below). Mean and SD are taken over **all cells of the dataset**, zeros included, so a score does not change with the cells shown |
| `clip` | `10` | a number above 0, or `null` for no clipping; anything else is `400 bad_clip`. Only the z-score mean clips: the recipe keeps the value, but it changes nothing under `mean` or `control_adjusted` |
| `seed` | `null` | a whole number from 0 up (`400 bad_seed` otherwise), or `null`. Only the control-adjusted score draws anything: it picks the control genes, and `null` means 0. The reply's `recipe.seed` is the seed used (`null` for the other methods) |
| `detect_above` | `0` | `fraction_of_genes` only: a number from 0 up (`400 bad_detect_above`); a gene counts in a cell when its value is above it (**Expressed above** in the interface). The reply's `recipe.detect_above` is `null` for the other methods |
| `bins`, `controls` | `25`, `50` | control-adjusted only: gene bins (a whole number from 2 to 200, `400 bad_bins`) and control genes drawn per bin (1 to 1,000, `400 bad_controls`). The reply's `recipe` holds them, and `null` for the other methods |
| `down` | `[]` | down genes: the score is the up genes (`genes`) minus the down genes. Only `zscore_mean`, `mean` and `control_adjusted` have a signed version; any other method with down genes is `400 method_no_down`. A gene named on both sides counts as up (the reply's `overlap` lists them) |
| `down_weight` | `"gene"` | how down genes weigh in `zscore_mean` and `mean`. `gene`: the signs of the down genes are flipped and every usable gene is averaged, (sum of up - sum of down) / (number of up + number of down). `side`: the mean of the up genes minus the mean of the down genes. `control_adjusted` ignores it: each side always subtracts its own controls. Anything else is `400 bad_down_weight` |
| `version` | `1` | the algorithm version; a recipe for another version is `400 unsupported_version` |

**The fraction of total.** The total of every cell over all genes is one pass over the matrix (every stored entry of a store held by gene or by cell, every element of a dense one), so the estimate counts it: `stat_entries` joins `entries`, and `seconds` follows at the layout's rate. For a matrix held by gene with 1,500 stored genes per cell, 10 million cells is 15 billion entries, which the estimate puts in the `confirm` tier (not `auto`) and double that is `refused`, with the usual message. The share is only meaningful for counts and linear normalised values; when the input looks log-transformed or scaled the reply's `warnings` hold `fraction_not_meaningful`. The denominator is every gene of the matrix, the signature's own included: that is what the share of a cell's counts means. A cell whose total is 0 has no value (NaN).

**The control-adjusted score.** Genes are cut into 25 bins by how often they are expressed (the share of cells with a stored non-zero value), as scanpy cuts them by mean expression: ranked, then `rank // round(genes / 24)`, so equal figures share a bin. For every bin that holds a signature gene, 50 genes of that bin outside the signature are drawn as controls, or all of them when the bin holds fewer. The score of a cell is its mean over the signature genes less its mean over all the controls. The draw ranks a bin's genes by a fixed hash of the gene's position and the `seed` and takes the lowest 50, so a stored seed gives the same controls on every machine, and adding a gene to the signature moves the controls of its own bin only. Detection reads every stored value once (on a dense matrix, every element), so the estimate adds one pass over the matrix and its `controls` is `null` until the pass has run. On a store held by gene (CSC) the rates are normally kept after that pass, and while the store does not change later scores of the matrix leave it out. With no control to draw (a signature that fills every bin it falls in) there is no score, with `reason: "no_control_genes"`. The reply carries `n_controls` and `n_controls_used` (controls that held a value) and `binning` (`detection`). Binning by detection instead of by mean was checked against binning by the mean on two real datasets, a murine bone marrow study and a human PBMC set: the gene rankings agree (Spearman 0.997 and 0.9998), and scores made from either binning with different seeds agree as well as two seeds of one binning do.

A gene that is not in the dataset is listed and left out. A gene with the same value in every cell is left
out of the z-score mean and listed. If a name occurs more than once in the dataset the first is used, and
the reply says so. Values that are not finite (NaN, infinity) are missing: ignored for that gene, so a cell
scores from the genes it has, and is NaN when it has none. With no usable gene there is no score (never a
column of zeros), and the reply says why.

**The estimate.** `estimate_only: true` reads no gene and answers `200` with the cost, known from the
store's index before any data is read:

```json
{"estimate": {"entries": 1810234, "seconds": 0.24, "tier": "auto", "auto_max_s": 60.0, "max_s": 600.0,
              "layout": "csc", "n_cells": 100000, "genes": 50, "genes_requested": 50, "genes_missing": 0},
 "missing": [], "duplicated": [], "recipe": {"method": "zscore_mean", "input": "X", "clip": 10.0,
                                                "version": 1, "genes": 50}}
```

The estimate is cheap (it reads the store's index, never a gene), so a client may ask on each edit. The `tier` follows `seconds`. `auto` (up to 60 s): compute without asking. `confirm` (60 s to 10 minutes):
the request must carry `confirm: true`, else it is `409 confirmation_required`. `refused` (over 10 minutes):
`413 score_too_expensive`, whatever `confirm` says, unless the request carries `force: true` (see below); the message says what would help (fewer genes, or for a
matrix stored by cell, a copy stored by gene). The estimate is a bound from the entries to read and a
conservative rate per layout; a matrix stored by cell (CSR) must be scanned whole to read a gene, so it
costs far more than one stored by gene (CSC), and a remote store is estimated at a tenth of a local rate.

**Try anyway (`force`).** A time refusal is soft. A request with `force: true` (it implies `confirm`) runs an estimate in the
`refused` tier when the estimate's `try` says it may: `{"allowed", "max_s", "why"}`, where `max_s` is `limits.try_max_s` and `why`
is `off` (it is 0) or `too_long` (the estimate is over ten times it). Every size check has run before this and `force` never passes one.
A tried run has a wall-clock deadline of `try_max_s` from the start of its work (queue time is not counted): the stream ends with
`{"type": "error", "reason": "try_time_exceeded", "limit_s": ...}` and nothing partial is sent. A user has one tried run at a time, and a
second is `429 try_busy`. The first frame of a tried run carries `forced: true` and `deadline_s`. Nothing of it is kept after it ends, as for any score.
`POST /data/cell_groups` takes `force` in every shape, with the same rules.

**The stream.** Otherwise the reply is `application/x-annzarro-score-stream`: JSON frames, one per line, then
raw bytes.

1. `{"type":"progress","done":k,"total":n,"entries_done":e,"entries_total":E,"running_s":s,"queue":{"ahead":a,"sharing":m}}`
   as genes are read: genes, stored entries, the seconds the score has held its lane (waits left out) and its
   place. A score that has to wait is sent one at once, with `done` and `entries_done` 0, and another whenever
   its place changes.
2. `{"type":"result", ...}`, then `byte_length` bytes: little-endian float32, one value per cell shown, in the
   order the cells are shown (the `subset`'s order; all cells without one). The frame has `scored`, `reason`
   and `message` (why there is no score, and `byte_length: 0`), `n_cells` (the dataset), `n_shown`,
   `n_used` (with `n_used_up` and `n_used_down`), `recipe` (what was computed: `clip` is `null` for `mean`), `genes`
   (per gene: `name`, `column`, `direction` `up` or `down`, `status` `used`, `constant` or `no_values`, `mean`, `sd`,
   `detected`, the fraction of cells with a non-zero value, and `clipped`, the fraction beyond the clip), `missing`,
   `missing_down`, `overlap`, `duplicated`, `warnings`, `entries_read` and `seconds`; for a control-adjusted score also `n_controls`, `n_controls_used` and `binning`.
3. `{"type":"error","reason":...,"message":...}` if the work fails after the stream began. The status is
   already `200`, so a stream that ends without a `result` frame has failed.

Nothing is cached or kept: the server holds a score only while it computes it.

(http-cell-groups)=

## Cell groups

`POST /data/cell_groups?dataset_path=` puts the cells shown into groups and, per group, counts and summarises genes,
scores and per-cell columns. One route serves four shapes: `grouping` (the groups of a list of partitionings, one
code per cell, moments per group), `grid` (the dense counts of a count plot), `genes` (the moments of every gene
over one group of cells, {ref}`http-cell-groups-genes`) and `boxes` (a box summary of each gene or score over the
cells shown, {ref}`http-cell-groups-boxes`). The dataset is in the query, as on
every data route; the JSON body is `{shape, partitionings, sets, subset, small, features, measures, want, mode,
density, estimate_only, confirm}` (and, for `genes`, `group`, `member`, `layer` and `thresholds`; for `boxes`, `over`,
`bins`, `extremes` and `whisker`). A field the shape does not take is `400 unknown_field`, a field no shape takes
`400 bad_request`.

Like the score route it has the access gate, the CSRF check, the 16 MB body limit (`413 request_too_large`),
`estimate_only` (answers `{"estimate": {...}, "missing": {...}}` and reads nothing), the cost tiers (`409
confirmation_required`, `413 groups_too_expensive`) and cancellation by closing the connection. It adds `422` for
limits met before any read (`grid_too_large`, `too_many_sets`, `too_many_partitionings`, `obsp_too_large`) and
`400 set_length_mismatch` for a table's bitset that does not cover the cells shown.

The reply is `application/x-annzarro-groups-stream`: JSON lines (`start`, `progress` frames with `stage`, `done`,
`total`, `entries_done`, `entries_total`, `running_s` and `queue`, then `result`, or `error`), then the binary blocks
the `result` frame lists. A request that has to wait for its lane or for memory is sent a `progress` frame at once
with its `queue`; a wait longer than 30 seconds ends in an `error` frame with reason `read_busy`.

Requests whose estimate is under 5 seconds and that read no whole matrix run in the light lane (two at a time per
worker); every other request takes the heavy slot, which one job at a time holds and gives back between read batches
when another waits. The estimate names the lane.

The web client's Cell Grouping, Cell-Gene Plot and Cell Count Plot ({doc}`../user-guide/cell-grouping`,
{doc}`../user-guide/cell-gene-plot`, {doc}`../user-guide/cell-count-plot`) are built on this route alone: the browser
never holds the per-cell data of these views, only the counts, the moments and, for a grouping that colours a plot, one
code per cell.

### The request

```json
{"shape": "grouping",
 "partitionings": [
   {"source": {"type": "obs", "key": "cell_type"}},
   {"source": {"type": "obs", "key": "depth"},
    "binning": {"method": "equal_count", "bins": 2, "zero_bin": true}}],
 "features": [{"id": "f0", "kind": "gene", "name": "Cd3e", "layer": "logged"}],
 "want": {"codes": true}}
```

| Field | Shape | Meaning |
|---|---|---|
| `shape` | both | `grouping` (the default) or `grid` |
| `partitionings` | both | the list of partitionings (below). A grouping takes up to 8, counted again across nesting up to 64 (`422 too_many_partitionings`); a grid takes the axes of its `mode` |
| `sets` | both | the bitsets of cell tables, by the `ref` a `table` source names: `{"s0": {"encoding": "bitset-base64", "length": 8090, "data": "..."}}`. Cell `i` of the cells shown is bit `i & 7`, least significant first, of byte `i >> 3` (numpy's `packbits(..., bitorder="little")`); bits past `length` are 0. A `length` other than the number of cells shown is `400 set_length_mismatch` |
| `subset` | both | the cells shown, a subset spec as the score route takes it (the `?subset=` of the other routes, as a string or as its JSON); absent, every cell |
| `small` | grouping | `{"threshold": 10, "mode": "keep"}`: groups with fewer cells than `threshold` are kept (`keep`), collected into one group with the key `["@small"]` (`collect`), or put in no group (`hide`) |
| `features` | grouping | rows of a Cell-Gene Plot: `{"id", "kind": "gene", "name", "layer": "X", "detect_above": 0}` (optionally `"transform": "zscore"` with `"clip": 10`, a number above 0 or `null`: the moments are those of the gene's z-score over all cells of the dataset, clipped, as a one-gene z-score mean signature would score it; the threshold is then on the z-score; a gene with no spread has the status `constant`; `clip` needs `transform`), or `{"id", "kind": "score", "recipe", "column", "layer", "above": 0}`, where `recipe` is the score route's ({ref}`http-gene-score`) and `column` (the method) and `layer` (its input) override it |
| `measures` | both | one numeric per-cell source per measure: `{"id", "source", "above": 0}`, the source an `obs`, `obsm`, `layer`, `obsp` or `gene-score` source as below. A grouping takes up to 16, a grid 1 (`too_many_measures`) |
| `want` | both | `{"codes": false, "histograms": []}`: whether to send one code per cell, and the indices of the binned partitionings whose distribution (a 100-bin count with its share of zeros) to send. A grid takes only `histograms` (it never sends codes, `unknown_field` otherwise), asks for the distribution of the axes it names over the cells its edges come from, and ignores a position that is not a binned axis; a position that is not a number from 0 to the last axis is `400` |
| `groups_off` | grid | optional: one list of level ids for each partitioning, the ones the browser has turned off (a Cell Grouping's groups, `g:` and the group's key as JSON). They do not count for the axis's level limit, before or after the read, so hiding groups lifts a `too_many_levels` refusal; the grid still counts every cell, and a list that is not one list of strings per partitioning is `400`. An id the axis does not have is ignored |
| `mode` | grid | `1d` (x, then an optional split), `2d` (x, y, an optional split), `categorical` (x, y, and an optional factor whose most frequent level is wanted) or `sets` (2 to 16 binary partitionings) |
| `density` | grid | `true` for the two passes of a density (`1d` and `2d` only): the first takes each density axis's `n`, SD and its 0.1st and 99.9th percentiles, the second bins the range those give, padded by 3 bandwidths. The smoothing is the browser's |
| `estimate_only`, `confirm`, `force` | both | as on the score route |

A **partitioning** is `{source, binning?, levels?, unticked?, rest?, member?}`:

- `source` is the setting a cell plot stores. `obs` (`key`; the name of the obs index gives one level per cell),
  `obsm`, `layer` and `obsp` (`key` and `column`: the embedding's column, the gene, the cell whose row is read),
  `table` (`ref` into `sets`), `gene-score` (`recipe`, the score route's, with `column` the method and `layer` the
  input) and `cell-group` (`recipe`: `{partitionings, small?}`, another grouping written out inline, up to 4 deep,
  `nested_too_deep` beyond). The server never sees a panel, so a `key` on the last three is accepted and not used.
- `levels` is the list of levels kept, in the order given. `unticked` is its complement: every level of the source not named is kept, in the source's order, so a level new to the source is kept. Sending both is `400 bad_levels`, as is an id that is not a category of the source.
- `binning` makes a numeric source into bins: `{method, bins, thresholds, zero_bin, range, edges_from, edges_within, outside}`.
  `method` is `equal_count` (the default), `equal_width`, `log`, `manual` (with `thresholds`) or `categories` (one level
  per value). `bins` is 2 to 1,000 in a grouping; on a grid an axis takes up to its mode's level limit (below:
  2,000 for the x of a 1D grid, 512 per axis in 2D). Other counts are `400 bad_bins`. Bins are closed below and open above, the last one closed.
  `zero_bin: true` gives exact zeros a level of their own; under `log` it gives every value at or below 0 that level (`@zero`), so a source
  with negative values is accepted there (`422 zero_bin_negative` stays for the other methods). `range` is `[lo, hi]` with `null` for a side taken from the
  data. `edges_from` is `all` (the default in a grouping: edges from every cell of the dataset, the same for every
  subset) or `shown` (from the cells of the request's `subset`; the default on a grid's own axis and for `categories`).
  `edges_within` is `population` (the default) or `kept`: with `kept` the edges come from the cells of that population that
  the partitionings before this one leave in a group (a cell is left out only by a partitioning with `rest: "exclude"`
  that is not a `member`; small groups never count). With `all` the edges are those the grouping has with no `subset`,
  except that a `table` or the cell index before it counts the cells outside the `subset` as left out. Another value is
  `400 bad_edges_within`; on a grid's axis `kept` is `400 edges_within_axis`. `outside` is `clamp` (values outside a stored range fall into the end bins) or
  `exclude` (they are left out and counted); a grouping takes `clamp` only, since every cell shown must be in a level.
- `levels` keeps some categories, by their level ids, in that order, and `rest` says where the others go: `other`
  (one level `@other`, the default) or `exclude` (no group). On a table, `rest: "exclude"` drops the `@out` level.
- `member` makes the partitioning strictly in or out, for the sets of a Venn or UpSet: `{"levels": [ids]}`,
  `{"op": ">" | ">=" | "<" | "<=", "value": x}` or `{"group": [ids]}` (one group of a `cell-group` source). A cell
  without a value is out.

**Level ids** are typed, so a category can never be taken for a reserved level: `c:<text>` for a category (`c:B cell`,
and `c:other` for a category called "other"), `bin:<i>` from 0 upward, and the reserved `@zero`, `@in`, `@out`,
`@other` and `@na` (no value). A category's text is the value as written, a boolean is `c:true` or `c:false`, an
integer its digits, and a float is written as JavaScript writes a number (`3.0` is `c:3`); a column in which two
values give the same text is refused (`ambiguous_categories`). A level of a `cell-group` source is `g:` followed by the
JSON of the group's key. A group's **key** is the list of its level ids, one per partitioning. Names, colours and the
separator never reach the server: the browser makes them from the keys.

Unknown fields are refused everywhere, so fields can be added later: on the body `400 bad_request` for a field no
shape takes and `400 unknown_field` for one this shape does not take, and the same for a field of a partitioning,
a source, a binning, a member or `small`.

### The estimate

`estimate_only: true` reads no data and answers `200`:

```json
{"estimate": {"auto_max_s": 60.0, "entries": 675, "lane": "light", "layout": "csc", "max_s": 600.0,
              "n_cells": 1200, "seconds": 0.2, "tier": "auto",
              "parts": [{"entries": 0, "layout": "column", "seconds": 0.0, "type": "obs"},
                        {"entries": 0, "layout": "column", "seconds": 0.0, "type": "obs"}]},
 "missing": {}}
```

`entries` are the stored values the genes, scores and measures will read, known from the store's index; `parts` is
the cost of each partitioning; `lane` is where the request will run; `missing` lists genes the dataset does not have
(`{"genes": [...]}`). The tiers are the score route's: up to 60 s runs, up to 10 minutes needs `confirm: true` (`409
confirmation_required` otherwise), and beyond is `413 groups_too_expensive`, whose message says what would help. An
`obsm` column is charged its whole matrix, because the store's chunks hold every column of a row range together.

### The stream

Otherwise the reply is `application/x-annzarro-groups-stream`, JSON frames one per line, then after the `result` frame
the binary blocks it lists, little-endian, in the order listed:

```
{"type": "start", "codes": "miss", "lane": "light", "entries_total": 675, "queue": {"ahead": 0, "sharing": 0}}
{"type": "progress", "stage": "groups", "done": 1, "total": 2, "entries_done": 0, "entries_total": 675, "running_s": 0.015, "queue": {"ahead": 0, "sharing": 0}}
{"type": "progress", "stage": "features", "done": 1, "total": 1, "entries_done": 675, "entries_total": 675, "running_s": 0.03, "queue": {"ahead": 0, "sharing": 0}}
{"type": "result", "version": 1, "shape": "grouping", "n_shown": 1200, "n_grouped": 1200,
 "partitionings": [
   {"kind": "categorical", "levels": [{"id": "c:B cell", "n": 500}, {"id": "c:T cell", "n": 300}, ...],
    "categories": ["c:B cell", "c:T cell", ...], "n_no_value": 0},
   {"kind": "binned", "levels": [{"id": "@zero", "n": 732}, {"id": "bin:0", "n": 234, "lo": 0.0917, "hi": 2.6165},
                                 {"id": "bin:1", "n": 234, "lo": 2.6165, "hi": 15.6397}],
    "edges": [0.0917, 2.6165, 15.6397], "edges_from": "all", "edges_n": 1200, "bins_asked": 2, "bins_made": 2,
    "degenerate": false, "outside": "clamp", "n_no_value": 0, "n_outside": [0, 0]}],
 "groups": [{"key": ["c:B cell", "@zero"], "n": 313}, {"key": ["c:B cell", "bin:0"], "n": 91}, ...],
 "small": {"threshold": 10, "mode": "keep", "n_small": 4, "n_cells": 52},
 "features": [{"id": "f0", "status": "ok"}], "measures": [],
 "moments": ["n", "sum", "sumsq", "n_above", "sum_above"],
 "blocks": [{"name": "codes", "dtype": "uint8", "length": 1200},
            {"name": "feature_moments", "dtype": "float64", "shape": [1, 17, 5]}]}
<1,200 bytes of codes><680 bytes of moments>
```

- `start` says whether the grouping came from the worker's **code cache** (`codes: "hit"`, nothing of the grouping is
  read again) or not (`miss`), the lane, the stored entries to read and the place in the queue. A grid has no `codes`.
- `progress` frames carry the `stage` (`groups`, `features` or `grid`), what is done of it, the stored entries read of
  all to read, the seconds the job has held its lane (waits and give-way pauses left out, so `entries_done /
  running_s` is a rate) and `queue`: `ahead`, the jobs before this one in its lane, and `sharing`, those it takes turns
  with. The server never says whose a job is.
- `result` of a grouping: the cells shown and those in a group; per partitioning its levels in order with their cells,
  and for a binned one the edges, the population they came from (`edges_from`, `edges_n`, and `edges_within: "kept"` when the edges were taken within the kept cells), the bins asked and made
  (equal edges merge, so fewer may be made), whether every value was equal (`degenerate`), the cells without a value
  and those clamped below and above (`n_outside`), and, when asked, its `histogram`; and, for the methods that read the data
  (`equal_count`, `equal_width`, `log`), what the zero bin is decided from, taken in the scan that made the edges and so at no
  read of its own: `n_zero` (finite values exactly 0), `has_negative` and `zero_bin_default` (at least a quarter of the
  values are 0 and none is negative), over the cells the edges came from; and `n_not_positive`, the cells that have a value
  and no bin because they are at or below 0 under `log` with no zero bin (part of `n_no_value`). `categories` lists every category
  of a categorical column, and kept levels that hold no cell are listed with `n` 0 under `absent`. `groups` is in the
  order the groups are drawn, and a group's index there is its code. Each `features` and `measures` entry has a
  `status`: `ok`, `missing` (a gene the dataset lacks) or `no_score` with its `reason`.
- `small` of a result says the groups under the threshold (`n_small`) and the cells in them (`n_cells`), whatever the mode does with them.
- The blocks of a grouping: `codes` (`uint8` up to 255 groups, the value 255 meaning no group; else `uint16` and
  65535), one per cell shown, when `want.codes` asked; `feature_moments` and `measure_moments`, `float64` of shape
  `[features, groups, 5]`.
- `result` of a grid: `axes`, each with its levels (ids only), the same binning fields and `n_outside` (each cell left
  out counted once, on the first axis whose range it fails; `[0, 0]` under `clamp`, which leaves nothing out and says the
  cells it put in the end bins in `n_clamped`, `[below, above]`), `n_no_level` (cells shown that the axis's source gives no level:
  in no group of a grouping used as the axis, or without a value under `rest: exclude`) and `n_left_out` (cells in a level the
  input leaves out), the `histogram` of an axis `want` named, and for a density `density: {n, sigma, bandwidth,
  quantiles, range}`; `n_counted`, the cells counted. Its blocks: `counts` (`uint32`, one per combination of levels,
  empty ones included, the first axis slowest) and `measure_moments` (`[1, combinations, 5]`). A grid never sends
  codes. Every cell shown that is not counted has one cause, owned by the first axis that lost it:
  `n_shown = n_counted + Σ (n_no_level + n_left_out + sum(n_outside))`. An axis lists every declared level (all categories, kept or not, all bins) and of `@other`, `@na` and `@zero`
  only those that hold a cell; `@in` and `@out` are always listed.
- `error`: `{"reason", "message"}` when the work fails after the stream began. The status is already `200`, so a
  stream that ends without a `result` frame has failed.

**The moments.** For each group and each feature or measure, five numbers over the group's cells with a finite value
`x`: `n`, the sum of `x`, the sum of `x²`, the number of cells with `x` above the threshold (`detect_above` of a
gene, `above` of a score or measure), and the sum of `x` over those. Every statistic the plots offer (mean, %
expressing, mean of expressing cells, sum, SD, the z-scores) and every scaling is derived from them in the browser, so
a change of statistic or scaling sends no request. A value that is not finite is left out of all five; a cell in no
group is in no group's moments.

**A limit met once the levels are known** is a `result` with `refused` and no blocks, for example
`{"refused": {"reason": "grid_too_large", "count": 7864320, "limit": 2097152, "mode": "2d", "levels": [512, 512]}}`.
The reasons: `too_many_levels` (a partitioning over 2,000 levels holding a cell), `too_many_groups` (over 2,000
groups), `too_many_categories`, `ambiguous_categories`, `too_many_bins` and `grid_too_large` (a grid over its mode's
limits, below). `too_many_values` refuses a grouping whose groups times features and measures pass 400,000.

| Grid `mode` | Axes | Levels per axis | Refused |
|---|---|---|---|
| `1d` | x, split | 2,000 × 200 | `422` (`grid_too_large`, `too_many_bins`, `too_many_levels`) when the sizes are known from the request, else in the `result` once the levels are read |
| `2d` | x, y, split | 512 × 512 × 8 | the same |
| `categorical` | x, y, factor | 200 × 200 | the same |
| `sets` | 2 to 16 sets | in or out | `422 too_many_sets`, `too_few_sets` |

Measures are counted over at most 2,097,152 combinations (512 × 512 × 8, 84 MB of moments).

**Memory and turns.** A request holds its estimate on the worker's compute ledger while it runs
(`server.compute_budget_mb`, {doc}`../deployment/resource-limits`) and waits when it does not fit, after the code cache
has been emptied. A worker keeps the codes of the groupings it resolved, up to `server.group_code_cache_mb`, so a plot
coloured by a grouping and a Cell-Gene Plot over it read the grouping once; a cached grouping is dropped when its
store's freshness check sees it change (Refresh dataset forces the check). A request kept waiting only by its own
user's running computations waits without the 30-second limit and is told its place every 5 seconds; behind another
user's work the wait ends after 30 seconds in the `read_busy` error frame.

(http-cell-groups-genes)=

### The genes shape

`shape: "genes"` answers the question a Gene Plot colours by: what is each gene's statistic over the cells of one
group? The moments above (`n`, `sum`, `sumsq`, `n_above`, `sum_above`) are sent for every gene of a matrix over one
group, so the browser derives mean, fraction of cells (`n_above / n`, from 0 to 1), mean of expressing cells, sum and SD from them without another
request.

```json
{"shape": "genes",
 "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}], "group": ["c:B cell"],
 "layer": "logged", "thresholds": [0]}
```

| Field | Meaning |
|---|---|
| `partitionings`, `small`, `group` | the grouping and the key of the group, as its `groups` list gives it: a list of level ids, or the JSON of that list. A grouping the worker holds (the code cache) is not resolved again. A key the grouping lacks is `422 group_missing` |
| `sets`, `member` | instead of a group: the cells of a table's bitset, `member` naming the set. Exactly one of `group` and `member` |
| `layer` | `X` (the default) or a layer; `404 key_not_found` when the dataset has none |
| `thresholds` | the "expressed above" values, one to 4 distinct finite numbers (default `[0]`); `n_above` and `sum_above` are taken at each |
| `transform`, `clip` | `"transform": "zscore"` (with `clip`, default 10, a number above 0 or `null`) returns the moments of each gene's z-score over the group: its mean and SD are taken over **all cells** of the matrix, so the statistic `sum / n` is the same number as a z-scored gene feature of a grouping request and as a one-gene signature's z-score mean. `n_above` and `sum_above` are 0. A compressed-sparse-column layer reads every stored entry for any group, which gives the reference in the same pass. A CSR or dense layer has it in the **moments file** (`core/moments_cache.py`): each gene's mean, SD and range over all cells, summed once per layer in blocks of whole chunks and kept under `server.cache_dir`, never in the dataset; the estimate then carries `reference: {state: "valid" \| "update" \| "build", blocks, stale, entries, seconds, signature, waiting}` and its `seconds` and `entries` include the pass that makes it. A layer with more genes than `limits.moments_cache_mb` holds is `422 zscore_not_cacheable`, a matrix that is not canonical `422 not_canonical_sparse`. `clip` without `transform` is `400 bad_feature` |
| `universe` | `true` (anything else is `400 bad_feature`, and so is `universe` with `transform`) adds the **universe** of the group: every cell shown that the grouping puts in a group (cells left out by `rest: exclude`, without a value of a factor, or in a hidden small group are not in it; a group the browser has turned off is taken out there, from that group's own moments, and this route never sees off), or, for a table's cells, every cell shown. The rest of a group is the universe without it. The reply gains the block `universe` and the field `universe`, below, so a client makes "mean difference vs. rest" from the group's own moments without another request. The group's `moments` block and every other field are as without it |
| `subset`, `estimate_only`, `confirm` | as above; the group is of the cells shown |

The result frame has `n_shown`, `n_group`, `n_var`, `moments` (the five names), `thresholds` and `group`, and one
float64 block `moments` of shape `[n_var, 5 * len(thresholds)]`: column `5 * t + m` is moment `m` at
`thresholds[t]`. Progress frames have `stage` `groups` while an unresolved grouping is read, `reference` while the moments
file is made or brought up to date (`waiting: true` while another request is making it) and `genes` after; `done` and
`total` are stored entries, as `entries_done` and `entries_total` are, counted over the reference pass and the group's read together.
A z-score reply through the moments file carries `reference: {signature, n_obs, state: "kept" \| "built" \| "updated", blocks, built, changed}`:
the layer's signature is that of the chunk files the reference and the group's cells were both read from (the layer is listed
before the group is read and again after; a chunk that moved between them throws the read away, and once more is `status: "store_changing"`);
`changed` is the number of parts of a complete file that were found changed and summed again. A chunk written in the last two seconds, or one that
does not read, answers `reference: {status: "store_changing", retry_after_s: 5, message}` with zero moments: no z-score is made then.

**Every group in one pass.** `"groups": "all"` in place of `group` (not with `member`, `transform`, `clip` or
`universe`) asks for the moments of every gene over every group of the grouping. The pass is the one a group's
request makes over all the grouped cells (a CSC layer every stored entry, a CSR or dense layer the chunks the
grouped cells touch), and the estimate is that pass's. The result frame has `groups` (every group's key, in the
grouping's order) and `group: null`, and the block `moments` is float64 `[groups, n_var, 5 * len(thresholds)]`;
group `g`'s slice is exactly the reply of a request for `g` alone. A cell in no group (not shown, a level left out
with `rest: "exclude"`, a hidden small group) is in no slice. The moments of every group must fit
`limits.genes_all_groups_mb` (groups x genes x 40 bytes per threshold): a request over it is refused before any gene
is read, `422 all_groups_too_large` with `count` and `limit` (bytes) when the grouping is known when it arrives,
else a `result` frame with `refused: {reason: "all_groups_too_large", count, limit, groups, n_var, message}`.

**The universe block.** With `universe: true` the result frame also has `universe: {cells, kind, source, signature?, n_obs}` and a second float64 block `universe` of shape `[n_var, 3]`: per gene `n` (the universe's cells with a finite value, an unstored entry counting as a finite zero), `mean` over those cells and `M2`, the sum of squared deviations from that mean over them (centred, so a gene far from zero keeps its precision). `cells` is the size of the universe. `kind` is `dataset` when the universe is every cell of the dataset, `shown` for a table's cells under a subset and `grouped` otherwise. `source` is `file` when the blocks come from the moments file and `pass` when the pass that reads the group made them; `signature` (only for `file`) is the layer's signature, and `n_obs` the dataset's cells. With `moments` and `universe` the value is `sum / n - (N * mean - sum) / (N - n)` for the group's `n` and `sum`, which is the group's mean less the rest's. Three paths serve it. A CSC layer reads every stored entry for any group, so the same pass keeps a second, centred accumulator for the universe. A CSR or dense layer whose universe is every cell takes the universe from the moments file (as a z-score's reference, with its guard) and reads only the group's chunks. A CSR or dense layer with a smaller universe (a subset, an excluded level, hidden small groups) makes one pass over the universe's rows that fills the group and the universe together, so the estimate's `coverage` is that of the universe and the file is not used. The estimate carries `reference` as for a z-score only when the universe is every cell, and `coverage.universe: {cells, whole}`; before the grouping is resolved the estimate is the whole layer, as above. When a chunk moves under the read twice, or is still being written, `universe` is `{status: "store_changing", retry_after_s: 5, message}` with no `universe` block, and `moments` is the group's, unchanged: the other statistics are valid and "vs. rest" is not.

A CSR matrix reads only the stored ranges of the group's rows, a CSC matrix every gene, a dense array the row chunks
that hold a cell of the group. The estimate therefore counts the stored entries of the **data chunks** the rows touch,
from the row pointers and the chunk size: a group scattered over the dataset touches every chunk, so costs the whole
layer, while a group stored together costs its chunks only. The estimate carries `coverage`: `{entries,
layer_entries, fraction, known, n_group}`. It is exact (`known: true`) for a table's cells and for a grouping in the
code cache; for a grouping not yet resolved it is the whole layer (`known: false`), and the tier of the exact figure
is applied once the grouping has been resolved and kept: a request that needs asking or is refused then ends with a
`result` frame holding `refused: {reason: "confirmation_required" | "groups_too_expensive", message, seconds, tier,
limit, estimate}` and no block. The tiers are the others': above 60 s `409 confirmation_required`, above 10 minutes
`413 groups_too_expensive`, whose message suggests a subset (at 100 million cells only a group stored together in a
CSR matrix is cheap).

(http-cell-groups-boxes)=
### The boxes shape

`shape: "boxes"` gives the Cell-Gene Plot's "Gene, over cells" box of each gene or score: one record over every cell
shown with a finite value, nothing sampled.

```json
{"shape": "boxes", "over": "cells",
 "features": [{"id": "f0", "kind": "gene", "name": "CD3E", "layer": "X"},
              {"id": "f1", "kind": "gene", "name": "CD4", "layer": "X", "transform": "zscore", "clip": 10},
              {"id": "f2", "kind": "score", "recipe": {"genes": ["CD3E", "CD3D"]}, "column": "mean", "layer": "X"}],
 "subset": "<spec>", "bins": 256, "extremes": 20, "whisker": 1.5}
```

`features` are the grouping shape's (a threshold, if given, is not used). `over` is `cells` (the default; `groups`
below), `bins` 16 to
1,024 (256), `extremes` 0 to 100 (20) and `whisker` a positive number (1.5); anything else is `400 bad_request`. The
stream is a grouping's without `codes`: `start`, `progress` (stage `features`), then

```json
{"type": "result", "version": 1, "shape": "boxes", "n_shown": 1200,
 "features": [{"id": "f0", "status": "ok"}, {"id": "f9", "status": "missing"}],
 "stats": ["n", "n_no_value", "n_zero", "min", "lower", "q1", "median", "q3", "upper", "max", "mean", "sd", "n_below", "n_above"],
 "bins": 256, "extremes": 20,
 "blocks": [{"name": "box_stats", "dtype": "float64", "shape": [2, 14]},
            {"name": "box_hist", "dtype": "float64", "shape": [2, 256]},
            {"name": "box_extremes", "dtype": "float64", "shape": [2, 2, 20]}]}
```

and the three blocks. Over the cells shown whose value is finite (a z-scored gene's value is its z-score): `n`,
`n_no_value` (the cells without one), `n_zero` (exactly 0); the quartiles are `numpy.quantile`'s linear method, bit for
bit, a sparse gene's unstored cells counted as zeros; `lower` and `upper` are the whisker ends as
`matplotlib.cbook.boxplot_stats` makes them (the most extreme value within `whisker` times the IQR of the box, never
inside it) and `n_below`, `n_above` count the values beyond them; `mean` and `sd` (population SD). `box_hist` holds
`numpy.histogram(values, bins, range=(min, max))`'s counts, `box_extremes[f, 0]` the lowest values ascending and
`[f, 1]` the highest descending, NaN where a box has fewer. A feature that is `missing` (no such gene), `constant` (a
z-scored gene with no spread) or `no_score`, like a box with no finite value, has `n` 0 (and its other counts 0), every cell shown in `n_no_value`, and NaN elsewhere. The
estimate is the moments' reads plus the box passes (`box_values` values, `box_seconds`), with the same tiers and
Try anyway as a grouping.

**Single cells beside the boxes.** `"points": {"max": 500, "seed": 0}` (optional, `over: "cells"`) adds a sample of
single cells for the Cell-Gene Swarm: `min(max, cells shown)` cells drawn once for every feature (so every gene shows
the same cells), in a fixed random order that the `seed` determines, never sorted. The result holds `points: {drawn,
n_shown}` and three more blocks: `point_offsets` (uint32, `[groups + 1]`, here `[0, drawn]`), `point_rows` (uint32, the
dataset row of each sampled cell) and `point_values` (float32, `[features, drawn]`: each feature's value in those cells,
a z-scored gene's z-score, a sparse gene's unstored cell 0, NaN where a cell or a whole feature has no value). The
records are over every cell, never the sample. An optional `budget` is the most points the whole request may hold: each box then gets at most `budget` divided by the boxes. `max` (after the budget) times the boxes above `limits.box_points`
({ref}`resource limits <cost-box-points>`, 200,000) is refused with `400 box_points`; a request with no `points`
gets the reply above, unchanged.

**Boxes over groups.** With `over: "groups"` the shape gives the Cell-Gene Plot's "Gene, over groups" and "Group, over
genes" boxes when the plot's matrix is too large for the browser: the same records the browser makes from the matrix
Dots holds, made from each group's moments on the server.

```json
{"shape": "boxes", "over": "groups", "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}],
 "sets": {}, "subset": "<spec>", "groups_off": [["c:Platelet"]],
 "features": [{"id": "f0", "kind": "gene", "name": "CD3E", "layer": "X"}, {"id": "f1", "kind": "gene", "name": "CD4", "layer": "X"},
              {"id": "f2", "kind": "score", "recipe": {"genes": ["CD3E", "CD3D"]}, "column": "mean", "layer": "X"}],
 "rows": [{"section": 0, "kind": "gene", "feature": "f0"},
          {"section": 1, "kind": "set", "step": "rows_mean", "features": ["f0", "f1"]},
          {"section": 2, "kind": "set", "feature": "f2"}, {"section": 2, "kind": "set", "count": true},
          {"section": 3, "kind": "empty"}],
 "boxes": "gene_groups", "statistic": {"stat": "mean", "layer": "X"}, "scaling": "z_pooled",
 "bins": 256, "extremes": 20, "whisker": 1.5}
```

`partitionings`, `sets`, `small` and `subset` are the grouping shape's, and `features` its features as the plot plans
them, with their thresholds and z-score clips (`statistic`'s `layer`, `detect_above` and `clip` describe them and change
nothing). `groups_off` lists the groups turned off, by their keys as the grouping's reply gives them: they are left
out of every value, the rest of `mean_vs_rest`, the pooled reference and the scaling, as the plot leaves them out. `rows`
are the plot's rows, each in a `section`: a gene row names its feature (none under the `count` statistic);
a set row combines its features' values per group by `step` (`rows_mean`, `rows_sum` or `rows_z`), or is a score or
any-gene rule (`feature`), or the groups' sizes (`count`); an empty row has no value. `statistic.stat` is one of
`zscore_mean`, `mean`, `mean_vs_rest`, `fraction_of_cells`, `mean_expressing`, `sum`, `sd` and `count`, and `scaling` one
of `none`, `var`, `group`, `z_groups` and `z_pooled`, computed as the browser computes them (the server's
`core/group_statistics.py` and the browser's `cell-gene-model.js` are held to one oracle within 1e-12 relative).
`boxes: "gene_groups"` makes one box per row over its value in every group; `group_genes` makes, for each section in the
order the rows first name it, one box per group over that group's value for every row of the section. The result adds
the grouping's `n_grouped`, `partitionings`, `groups` (every group, off ones too) and `small`, `groups_off` (the
indexes of the groups left out), `boxes` (`{section, row, count}` or `{section, group, count}` per box, in block order:
`group` is an index into `groups`, `count` the values the box could hold, the groups on or the section's rows) and
`route`. With no group on, Group over genes has no box and its blocks have length 0:

```json
{"type": "result", "version": 1, "shape": "boxes", "over": "groups", "n_shown": 1200, "n_grouped": 1200,
 "groups": [{"key": ["c:B cell"], "n": 300}, "..."], "features": [{"id": "f0", "status": "ok"}, "..."],
 "groups_off": [5], "boxes": [{"section": 0, "row": 0, "count": 5}, "..."], "route": "genes", "stats": ["n", "..."], "bins": 256, "extremes": 20,
 "blocks": [{"name": "box_stats", "dtype": "float64", "shape": [5, 14]}, "..."]}
```

A box's value is one group's (or one row's) statistic, so `n` counts groups (or rows) with a value and `n_no_value` those
without. Each row's moments are dropped once its values are taken, and under `gene_groups` with a scaling of the row
alone each row is boxed and dropped. `group_genes` and the `group` scaling hold the rows x groups matrix:
`limits.box_values` ({ref}`resource limits <cost-box-values>`) bounds it, and a larger request is answered
`refused: {reason: "box_values", count, limit, groups, rows, message}` once the grouping is known, before any gene is
read. The genes are read one at a time by the moments' own reads (`route: "genes"`), or, for plain genes of one matrix
when its estimate is lower and its block fits `limits.genes_all_groups_mb`, in one pass over the matrix
(`route: "one_pass"`); the two give the same records within 1e-12. The estimate is the grouping's plus the route's
reads, with `route`.

**Boxes of the cells of each group.** With `over: "group_cells"` the shape gives the Cell-Gene Plot's "Group, over
cells" boxes and the split "Gene, over cells": one record per feature in each group that is on, over the group's
own cells shown (the records above, group by group), and optionally the sample of `points` of each group.

```json
{"shape": "boxes", "over": "group_cells", "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}],
 "sets": {}, "subset": "<spec>", "groups_off": [["c:Platelet"]],
 "features": [{"id": "f0", "kind": "gene", "name": "CD3E", "layer": "X"}],
 "bins": 256, "extremes": 20, "whisker": 1.5, "points": {"max": 500, "seed": 0}}
```

The grouping's fields are those of `over: "groups"`. The result is the grouping's (`groups`, `small`, `groups_off`:
reply indexes of the groups turned off), `features` with their status, `boxes`: `[{row, group}]` naming each record
(`row` the feature's index, `group` the reply index; feature by feature, the groups that are on), the blocks
`box_stats` `[boxes, 14]`, `box_hist` and `box_extremes` and, with `points`, `point_offsets` (uint32, `[groups + 1]`;
a group that is off holds none), `point_rows` and `point_values` (`[features, total]`), the sample of each group drawn
once for every feature, whole when the group holds at most `max` cells. One reply serves both orientations of the
plot. A request over `limits.box_count` boxes (features x groups on, {ref}`resource limits <cost-box-count>`) or
`limits.box_points` points is answered with `refused: {reason: "box_count" | "box_points", count, limit, message}` and
no block, once the grouping is known and before any gene is read.

(http-matrix-kind)=
### What an input looks like

`GET /data/matrix_kind?dataset_path=&input=X&suggest=1` says what the numbers of `X`, or of the layer named by `input`,
look like, so a client can warn before a score is read from raw counts. `layout` is how the matrix is stored (`csc`, `csr` or `dense`):

```json
{"input": "X", "kind": "counts", "layout": "csc", "stats": {"kind": "counts", "n": 65536, "whole": 1.0, "min": 1.0, "max": 267.0, "negative": 0.0, "density": 0.0412, "quantiles": [1.0, 1.0, "...", 267.0]},
 "suggest": "logged_counts", "checked": {"logged_counts": "log", "MAGIC_imputed_data": "log"}}
```

It reads a sample of a few thousand stored values spread over the whole matrix, never the matrix. `stats.density` is the share of all elements that are non-zero and `stats.quantiles` the 51 values of the non-zero sample at 0, 2, ... 100 percent, which is enough to say what share of a layer lies above any threshold of 0 or more: density times the share of the quantiles above it (`null` when the sample says nothing). `kind` is
`counts` (at least 99% whole numbers, none negative, reaching 10 or more), `normalised` (not whole, none negative,
reaching 50 or more: normalised but not log-transformed), `log` (not whole, none negative, below 50),
`signed` (1% or more negative values: scaled, centred, fold changes), `other` (whole numbers that stay small)
or `unknown` (under 100 non-zero values). Only for `counts`, `normalised` and `signed` are the other matrices
(up to 12) looked at, to fill `checked` and to set `suggest` to a layer that looks log-transformed and whose
name says `log` (first) or `norm`; imputed and smoothed layers look log-transformed too and are never
suggested on their looks alone. With `suggest=0` the other matrices are not looked at (`suggest` stays `null`, `checked` empty), which is what a client listing every layer's kind uses. `404 key_not_found` for a layer the dataset does not have; the access and path
checks of every data route apply.

A closed connection stops the work: the next progress write fails and the work ends after the read in
progress. Scores take a worker's heavy lane one at a time; a running score gives way between read batches
while another waits, so a long score delays a later one by one batch at most. A score that waits more than
30 s for the lane or its memory ends with the error frame `read_busy` (the stream has already begun, so it is
not a 503). The memory a score holds (the running sum for the cells shown, and the entries read ahead, at most
about 48 million entries) is held on the worker's compute ledger (4.5 GB by default) and counts against
`server.read_budget_mb` while it runs.
The request body is at most 16 MB (`413 request_too_large`). It only reads, but it is a POST, so the forgery
check of every other POST applies.

## Dataset discovery and structure

| Route | Returns |
|---|---|
| `GET /datasets` | list of `{name, path, rel_path, cells, genes, is_link}` for the stores at the top of the data directory and in its `datasets/` subdirectory (`rel_path` says which); a store the server's zarr cannot read is listed with `cells: null` and an `error` sentence |
| `GET /datasets/folder?folder=&offset=&limit=&sort=&order=&counts=` | one folder of the data directory, a page at a time: `{folder, rel_path, parent, entries, total, offset, limit, more}`. An entry is `{name, path, rel_path, is_link, kind}` with `kind` `folder` (plus `modified`) or `store` (plus `cells`, `genes`, `format`, `modified`, or `cells: null` and an `error`). Folders come first. `sort` is `name` (default) or `modified` and `order` `asc` (default) or `desc`; the sort covers the whole folder before it is cut into pages, uses file times only (no store is opened to order it) and breaks ties by name, so pages never overlap. `limit` is capped at `server.dataset_folder_max_entries`. `counts` is `full` (the default: every store of the page is read for its counts) or `cached`: a store whose counts the server already knows is filled, and any other comes back with `cells: null`, `genes: null` and `pending: true` without being opened, so the names of a folder arrive at once even when the file system is slow (the page's stat calls are given 1.5 s; a store they have not answered for also has `format` and `modified` null). Ask `POST /datasets/lookup` for the counts of the pending paths. `pending` is present only with `counts=cached` and only when true. `404` `not_found` for a folder that is missing or that the user may not read, `400` `bad_sort` or `bad_counts` |
| `GET /datasets/search?q=&mode=&folder=&limit=` | stores below the data directory (or below `folder`) whose name or path matches `q` (a substring, or a regular expression with `mode=regex`): `{results, truncated, visited}`, each result shaped like a store entry above. `folder` limits the walk to that folder (a path, or one relative to the data directory); the path part of a match is read relative to it, depth counts from it, and the data directories an admin added are searched only when no `folder` is given. Same caps as an unscoped search. `404` `not_found` for a `folder` that is missing or not readable, `400` for a refused pattern |
| `GET /datasets/text-search?q=&folder=&limit=&offset=&current=` | stores whose attribution (title, description, authors, contacts, DOI, citation, attribution, licence, funding, provenance, source URL) or README (first 64 KB) holds every term of `q`: `{results, more, partial, index}`. `q` is words and `"quoted phrases"` (at most 8 terms and 200 characters), matched case- and accent-insensitively; a regular expression is `400 regex_not_supported`, a longer query `400 query_too_long`, more terms `400 too_many_terms`. A result is `{name, path, rel_path, title, score, matched, snippet, cells, genes, format, modified}` (counts as in a folder entry), best first (the title weighs most, then name and path, authors and contacts, the descriptive fields, the README); `current` (the path of the dataset the user has open) puts that dataset first when it matches. `snippet` is `{field, text, highlights}`, about 160 characters of the best matching field with `highlights` as `[start, end]` offsets into `text`, counted in UTF-16 code units as JavaScript counts. The text is plain: the client marks it with `textContent`, never as HTML. `folder` limits the search to the stores below it (as in `GET /datasets/search`; `404 not_found` for a folder that is missing or unreadable). `limit` defaults to 50 and is capped at 200; `offset` (default 0) skips that many hits, and `more` is how many matches the requester may open come after the page, so a client asks again with `offset` set to what it has. `partial: true` says the 1 s limit stopped the search (`more` is then a lower bound). `index` says how far the description index is, for the line under the search: `{complete: true}` when every store has its text searched, else `{complete: false, capped}` and, for an unrestricted user, `searched` (stores whose text is searched) and `total` (stores found, `null` before the first crawl ends). `capped` is `true` when part of the datasets are left out for good: more stores than `server.text_index_max_stores` or more text than `server.text_index_max_mb`. A restricted user is never told a count. A search never starts a crawl: the server builds the index by itself after it starts and keeps it fresh, so until the first crawl ends the results are empty. Local stores only; remote stores are not indexed. `403 disabled_by_policy` when `datasets.text-search.enabled` is off for the requester |
| `GET /datasets/details?path=&check=` | what one store holds, from its metadata only (no matrix is read): `name`, `path` (an absolute path; `null` for a restricted user), `rel_path`, `cells`, `genes`, `format` (`h5ad`, `zarr format 2`, `zarr format 3`, `zarr format 3, sharded`), `zarr_format`, `sharded`, `modified`, `is_link`, `link_target` (`null` unless a link and the user may see paths), `size_bytes` (an `.h5ad` file), `remote`, `readable`, `error`, `obs_columns` and `var_columns` (`[{name, kind}]`, `kind` is `categorical`, `integer`, `float`, `bool`, `string`, `datetime` or `other`; at most 500, the count in `obs_columns_total` and `var_columns_total`), `obsm_keys`, `layers_keys` (with `obsm_total`, `layers_total`), `uns_count` and `store_check`. A store that cannot be read as AnnData answers `200` with `readable: false` and the reason in `error`. A file that is being written answers `503 busy`. `store_check` is `{ran, reason, complete, budget_reached, budget_s, worst, counts, findings, docs}` with the findings of `annzarro store check` (codes: {ref}`cli-store-check`; layout advice: {doc}`../data/chunking`), stopped after `server.dataset_details_check_budget_s` (1.5 s) with `complete: false` and `budget_reached: true`. When `ran` is `false`, `reason` is `not_requested` (`check=0`, or a remote store without `check=1`), `h5ad`, `disabled` (budget `0`), `unreadable` or `unavailable`. `check=1` runs the check on a remote store, `check=0` skips it on a local one. The answer is cached by the store's file times, so asking again costs a few `stat` calls. A missing store, and one the user may not read, answer alike: `404` `not_found`, as `/data/info` does; `403` for a path outside the server's data directories or a remote URL the server refuses |
| `GET /datasets/info?path=&parts=` | what a dataset says about itself, one part at a time; `parts` is a comma-separated choice of `about`, `readme` and `structure` (all three by default; anything else is `400 bad_parts`). The reply is `{name, about?, readme?, structure?}` and never carries the path. `about`: `{present, source, fallbacks, ignored, unknown, schema, has_readme, title?, description?, license?, license_url?, citation?, doi?, doi_url?, authors?, source_url?, contact?, contact_url?, attribution?}` from `uns["annzarro"]`, read by the reader of its schema version (`schema` is `{name, version, declared, newer, reader, note}`; `unknown` lists the keys this version does not know; {ref}`dataset-info-schema`); `contacts`, `funding`, `provenance`, `author_details` and `license_id` appear for the richer forms (`source` is `annzarro`, `uns` for the keys other tools write, or `null`); links are only `http`, `https` or `mailto`, a text over 16 KB is cut, and a value that is not text is listed in `ignored`. `readme`: `{present, text, truncated, bytes, limit_bytes, problem}` from `uns["README"]`, cut at 256 KB; `problem` is `null`, `not_text` or `too_large` (stored over 8 MB, not read). `structure`: `{n_obs, n_vars, X, obs, var, obsm, varm, obsp, varp, layers, raw, uns, other, capped, caps}`, one typed entry per element named after the AnnData on-disk spec: `encoding` (`encoding-type`, or `array`), `shape`, `dtype`, and what the encoding adds (`nnz` and `density` for `csr_matrix`/`csc_matrix`; `columns` and `column_names` for `dataframe`; `categories` and `ordered` for `categorical`; `length` and `form` for `awkward-array`). A column is `{name, kind, dtype, encoding, nullable, categories?, ordered?, codes_dtype?, colors?, colors_mismatch?, labels?, label_colors?}` (at most 500; `total` says how many; `labels` are the first 10 category labels, read for the first 100 categorical columns of a local store only); `obs.index` and `index_dtype` name the index. An encoded `uns` member (dataframe, categorical, sparse matrix) is one entry with `type: encoded`, never a group of its parts; short scalars and `*_colors` lists carry a `value` or `colors` preview (100 per reply). `raw` (`null` without one) is `{X, var_columns, varm_keys, shown_in_plots: false}`; `other` lists top-level groups the spec does not have. The `uns` tree is cut at depth 4 and 400 nodes, labels at 100 characters. On a remote store the read stops after 10 s with `capped: "deadline"`. `caps` states every limit applied. It reads metadata and the text values only, never `X` or a matrix, from `.h5ad`, zarr format 2 and 3 and remote stores ({doc}`../deployment/dataset-attribution`). A store that cannot be read as AnnData is `422 unreadable`; a missing store, and one the user may not read, answer `404 not_found`; `403` as for `/datasets/details`. Cached by the store's file times, and for `uns`, so annotating a store shows at the next request. A local store's reply carries a weak `ETag` (from the parts and the same file times) and `Cache-Control: private, no-cache`; a request with a matching `If-None-Match` is answered `304` without reading; a remote store's has neither |
| `GET /data/dataset_structure?dataset_path=` | everything the menus need: `shape`, `n_obs`, `n_vars`, and per slot `available`, `keys` / `columns`, `info` (shape and type per key), `columns_info` (dtype per obs/var column), dataframe columns of `obsm`/`varm`. A store without `X` has `"X": {"available": false, "shape": null}` |
| `GET /data/fingerprint?dataset_path=&wait=` | the store's fingerprint for saved views: `{status, fingerprint, path, rel_path, annzarro_version}`. `status` is `ready`, or `pending` while a large store's cell and gene names are hashed in the background (then `fingerprint` holds `n_obs`, `n_var`, `meta`, `groups` and `fields` only); `wait` (seconds, at most 10) waits for it, and is what starts the hashing: a call with `wait=0` (opening a dataset) answers from what is known and never starts it. The metadata tier (`meta`, `groups`, `fields`) is read from the store's consolidated metadata, one file plus a directory listing each of the root and the field groups, whatever the number of nodes; a store without consolidated metadata, or whose consolidated metadata is out of date (a refresh found it stale, or its members are not those on disk), is walked instead, which on a network file system takes seconds when cached and minutes when cold. `rel_path` is the path relative to the data directory, `null` outside it. Missing store: 404 `not_found` ({doc}`../user-guide/reproducing`) |
| `GET /data/info?dataset_path=` | a shorter summary: `shape`, `has_*` flags, `obs_columns`, `var_columns`, `layers`, `embeddings` |
| `GET /data/genes?dataset_path=` | `{"genes": [...], "dataset_path": ...}`, all `var_names` (146 kB here). The key order is the JSON provider's: `dataset_path` comes first. A zarr store streams the names, with `X-Annzarro-Names` and no `Content-Length` (as for `/data/cells`) |
| `GET /data/cells?dataset_path=` | `{"cells": [...], ...}`, all `obs_names` (275 kB here). A zarr store streams them a chunk at a time (chunked transfer, no `Content-Length`; `X-Annzarro-Names` is their number and `X-Annzarro-Names-Bytes-Estimate` about their JSON size; gzip is applied as the stream goes). With `subset=`, the subset's names only, in dataset order; the server reads just those (below) |
| `GET /data/obsm_dataframe_columns?dataset_path=&key=` | `{"columns": [...]}` of a dataframe-valued obsm entry |
| `GET /data/varm_dataframe_columns?dataset_path=&key=` | the same for varm |

```console
$ curl -s "http://127.0.0.1:8812/api/v1/datasets" | python -m json.tool | head -9
[
    {
        "cells": 8090,
        "genes": 16285,
        "is_link": false,
        "name": "bm_aging_annzarro.zarr",
        "path": "/Users/me/annzarro-data/bm_aging_annzarro.zarr",
        "rel_path": "bm_aging_annzarro.zarr"
    },
```

```console
$ curl -s "http://127.0.0.1:8812/api/v1/datasets/details?path=liver.zarr" | python -m json.tool
{
    "cells": 8090,
    "format": "zarr format 2",
    "genes": 16285,
    "name": "liver.zarr",
    "obs_columns": [{"kind": "categorical", "name": "cell_type"}, ...],
    "obsm_keys": ["X_umap"],
    "store_check": {"ran": true, "complete": true, "budget_reached": false, "worst": "ok", "findings": [], ...},
    ...
}
```

`GET /data/names/duplicates?dataset_path=` says whether the dataset's cell names repeat (a name looked up finds the first cell of that name, and the web client warns when they do): `{"known", "repeats", "n", "limit"}`. It is counted once for the whole dataset, not per subset; `known` is `false` above `limit` cells, and `repeats` and `n` are then `null`.

`GET /datasets/<path>/uns/structure` answers `{dataset_path, uns_structure}`, the keys of the dataset's `uns` with their encoding types; `404` when the dataset has no `uns`.

`GET /metrics` is outside `/api/v1`: Prometheus text, for the addresses in `server.metrics_allow`. It answers like a URL that does not exist unless `server.metrics_enabled` is on and the client may read it ({doc}`../deployment/monitoring`).

`GET /data/matrix_kind?dataset_path=&input=&suggest=1` is described under {ref}`http-matrix-kind`.

### Looking up datasets by path

`POST /datasets/lookup` with `{"paths": [...]}` (a JSON body, at most 200 paths) answers
`{"results": [...]}`, one result per path, in the order sent. This is how the list of recently opened
datasets is shown: it can name a store in a subfolder or a remote URL, which the top-level listing does
not carry.

- A store the requester may read comes back as the entry `GET /datasets/folder` lists for it: `name`,
  `path`, `kind`, `rel_path` (inside the data directory only), `cells`, `genes`, `format`, `modified` and
  `is_link`; a store that cannot be read as AnnData has `cells: null` and an `error` sentence. A remote
  store has `remote: true`.
- Anything else is `{"path": "<as sent>", "status": "unavailable"}`. A store that does not exist, one
  outside the data directories, one a restricted user ({ref}`http-restricted`) is not granted, a folder that
  is not a store, a remote URL this server or this user may not open and a remote store that does not
  answer all get this one answer, so it never tells a missing store from one the requester may not read.
- Counts of a local store come from the listing's probe, cached by the store's stat signature. A remote
  store is opened only where remote stores are enabled and the requester may read the URL, and its counts
  are kept for five minutes. At most 20 remote stores are opened per request; the others are answered
  `{"path": ..., "status": "unchecked"}` and a repeat of the request gets them.
- It only reads, but it is a POST, so the forgery check of every other POST applies: the page's
  `X-AnnZarro-CSRF` header with login on, the `Origin` check without.
- More than 200 paths, or a body that is not `{"paths": [strings]}`: `400` (`cap_exceeded`, `bad_request`).

## Panel sets

Panel sets are JSON files in `<state_dir>/panel-sets/` ({ref}`panel-sets-location`), shared by all users of a server
({doc}`../user-guide/panel-sets`). With login on, deleting, renaming or overwriting is limited
to the owner and admins; a refusal is `403` with `reason` `not_owner` or `legacy_admin_only`.

| Route | Parameters | Returns |
|---|---|---|
| `GET /sessions/list` | | list of `{name, file, dataset, datasetName, timestamp, owner, can_modify, ...}` |
| `GET /sessions/load` | `name` or `file` | the stored panel set; `404` if absent |
| `GET /sessions/exists` | `name` | `{exists, file, sanitized_name, owner, can_modify}` |
| `GET /sessions/export` | `name` or `file` | the panel set as an indented JSON download |
| `POST /sessions/save` | JSON body with `name` (and the panel set) | `{status, message, file, sanitized_name}` |
| `POST /sessions/rename` | JSON `{old_name, new_name}` | |
| `POST /sessions/duplicate` | JSON `{source_name, new_name}` | |
| `POST /sessions/import` | multipart `file` (.json), optional `name`, `overwrite` | |
| `POST /sessions/owner` | JSON `{name, owner}`; admin only | |
| `DELETE /sessions/delete` | `name` or `file` | `{status, message}` |

Names are sanitised to letters, digits, space, `_` and `-`. Save, exists, delete and load
were exercised in that order: `200`, `200`, `200`, then `404` for the deleted set.

### Panel sets stored in a dataset

The sets saved inside a dataset ({ref}`in-dataset-panel-sets`). The dataset is named by `dataset_path` in the
query, as for the data routes, and the dataset access rules apply. Writes need `dataset.panel_sets.write`
({ref}`admin page <policy-dataset-panel-sets-write>`); a refusal is `403` with `reason`
`policy_off` or `admins_only`, and a dataset a user may not reach answers like one that does not exist.
Replies are `Cache-Control: no-store`; an error is `{error, reason}`.

| Route | Parameters | Returns |
|---|---|---|
| `GET /dataset/panel-sets` | `dataset_path`; `with_default=1` adds the default set | `{name, format, present, version, default, sets: [{key, name, timestamp, open, total, bytes, annzarro, styleOnly, problem?, message?}], limits, truncated, can_write, refusal}`; with `with_default` also `default_set`, the default set's document |
| `GET /dataset/panel-sets/load` | `dataset_path`, `key` | one stored set (the JSON document); `404 not_found`, `422 unreadable` or `too_large` |
| `GET /dataset/panel-sets/write-check` | `dataset_path` | `{can_write, refusal, format, lock, holders, stale_write_flag, confirm}`: whether a save would go ahead now. For an .h5ad file `lock` is `free`, `in_use` (`holders` names the programs where the system shows them), `undetectable` (storage without file locks; `confirm` carries the sentence to confirm) or `unknown` |
| `POST /dataset/panel-sets/save` | JSON `{name, set, overwrite?, default?, confirm_unlocked?}` | `{status: "saved", key, created, default, ...}`; `409 exists` without `overwrite`, `409 in_use`, `409 stale_write_flag`, `409 confirm_needed` / `cannot_lock` on storage without locks, `413 set_too_large`, `422 too_many`, `total_too_large`, `bad_name`, `not_a_set`, `newer_format`, `507 no_space` |
| `POST /dataset/panel-sets/delete` | JSON `{key}` | `{status: "deleted", key, ...}`; `404 not_found` |
| `POST /dataset/panel-sets/default` | JSON `{key}` (`null` clears) | `{status: "default", default}` |

The writes are POSTs, so the forgery check of every other POST applies. A save, a delete and a default change are
written to the audit log with the user, the dataset and the key. An .h5ad file marked "open for
writing" is refused with `reason: "stale_write_flag"`: `422` for the reads (`GET /dataset/panel-sets` and
`/load`), `409` for a save.

Only on the desktop app's own server (`ANNZARRO_ELECTRON_MODE=1`; `404` on every other server, whatever the
configuration), three routes clear a stale "open for writing" mark of an .h5ad file: `GET /dataset/write-flag`
(`dataset_path`: `{flagged, checksum_ok, lock, holders}`), `POST /dataset/write-flag/clear` and
`POST /dataset/write-flag/restore` (`dataset_path` in the query, body `{"confirm": true}`; `{status: "cleared",
reads, error?}` or `{status: "restored"}`). Refusals are `409` with `reason` `in_use`, `undetectable`,
`not_flagged`, `bad_checksum` or `changed_since`, `404 no_record`, `422 unsupported_store`, `503 gate_busy`.
They store nothing, so `dataset.panel_sets.write` does not govern them.

## Server

| Route | Returns |
|---|---|
| `GET /auth/me` | `{csrf, auth_enabled, username, is_admin, exposed, may_open_any_path, remote_stores, restricted, can_refresh, may_share, has_shared}` and, under the conditions below, `remote_allowlist` and `admin_contact`. `csrf` is the session's token for `X-AnnZarro-CSRF` when login is on and the requester is signed in, otherwise `""`; the reply is `no-store`. `remote_allowlist` (a list of URL prefixes) is present when remote stores are on and `server.remote_allowlist` is not empty; `admin_contact` (`branding.admin_contact`) only for a restricted user and only when the site sets one. `can_refresh` is false when `dataset.refresh` leaves this requester without the Refresh dataset button; `may_share` says whether this requester may make links that need no account, `has_shared` whether they have such links that are not over; `restricted` is true for a user who sees only the datasets they are granted ({ref}`http-restricted`); `exposed` is true when the server listens beyond localhost with login off; `may_open_any_path` says whether this requester may open paths outside the data directories (`server.arbitrary_paths`) |
| `GET /config` | the `public` tier of the configuration ({doc}`configuration`): `server` (`host`, `port`, `https_enabled`, `url_prefix`), `auth.enabled` (when set), `branding`, `ui` and `integrations`, plus the flat keys the web client reads (`host`, `port`, `app_name`, `project_description`, `contact_info`, `enabled_panel_types`, `integrations`, `ui_*`) and the flags `electron_mode` and `local_mode`. Never `data_dir`, log or users-file paths, limits, cache or remote-store settings |
| `GET /health` | `{"status": "ok"}` with `Cache-Control: no-store`, for a service manager's, container runtime's or load balancer's probe ({ref}`lab-server-health`). Open without login, reads no dataset and names nothing of the server; `HEAD` works too |
| `GET /desktop/about` (no `/api/v1` before it) | the page of the desktop app's About window (HTML): what the page's About dialog shows, without any dataset. It exists only on the desktop app's own server (`ANNZARRO_ELECTRON_MODE=1` with `ANNZARRO_REQUIRE_TOKEN`) and needs the run's token, `403` without it, but not owner mode ({ref}`below <http-admin-owner>`). Any other server answers this address as it does any unknown one, with AnnZarro's page |
| `GET /status` | version, uptime, memory, data directory checks. On a shared server only an admin gets this (it names the data directory, the host and the process); everybody else gets `{"server": {"status": "running", "version"}}`. It needs a login when login is on; a probe uses `/health` |
| `GET /cache/info` | the server's result cache of the process that answers: datasets, items, `memory_usage_mb` (exactly what the cache holds), `max_memory_mb`. On a shared server admins only (`403 admin_only` otherwise: the datasets named are what other users opened) |
| `POST /cache/reset` | clear it, for all datasets or `?dataset_path=`, and start a new generation of them (new ETags, {ref}`revalidation`). On a shared server admins only (`403 admin_only` otherwise), and the audit log records it. Each gunicorn worker has its own cache: the one that answers clears it now, the others drop the dataset's entries on their next request, when they see the new generation |
| `POST /data/refresh?dataset_path=` | walk the dataset's files (modification time and size) and start a new generation, always, so every worker reads the dataset again and the browser's revalidations get new tags; the walk's finding is reported (`changed`), not required. Open to every user who may read the dataset unless `dataset.refresh` says otherwise ({ref}`admin-dataset-refresh`): `off` answers `403` with reason `refresh_off` to everyone, `admins` answers `403` `refresh_admins_only` to everyone else, and a refused request walks nothing; a user's refresh is what makes every user's cached reads of that dataset new, so it is limited to one walk per dataset per `server.refresh_min_interval_s`. Bounded: concurrent refreshes in a worker share one walk; a dataset is walked at most once per `server.refresh_min_interval_s` (10 s) across workers, and a refresh sooner never waits in the server: it schedules one walk for the interval's end, shared by every refresh meanwhile, and answers at once `{"status": "scheduled", "after", "retry_after_s"}`; `POST /data/refresh?dataset_path=&after=<after>` then returns the result of the first walk that started at or after `after` (or `scheduled` again until there is one), so the answer always comes from a walk that started after the first request (the browser does this); a walk stops after 3 s, and a store too large to fingerprint fully answers `status: "partial"` (with a `message`; `changed` is then unknown) and is bumped all the same, so its in-place chunk writes are served (the app shows the `partial` answer to the user as a notice, once per Refresh press). Answers `{"status": "full" or "partial" or "remote" or "scheduled", "changed": bool, "checked": bool, "refreshed": true, "waited_s", "consolidated_metadata": null or {"stale": true, "detail", "message", "fix"}}`; when the store's consolidated metadata no longer describes it (an element added or rewritten without `zarr.consolidate_metadata`), the store is read without it until it is consolidated again, and `dataset_structure` carries the same `consolidated_metadata` notice. The header's Refresh dataset and each panel's Refresh call it |
| `GET /policy/effective?keys=a,b` | the policy as this requester gets it (the client never resolves anything itself): `{version, values}` for the settings the page reads, or only the named ones. The reply is `no-store`, and every API reply carries `X-AnnZarro-Policy` with the same `version`, so an open page notices a change on its next request ({doc}`../design/policy-registry`). Open to every signed-in user |
| `GET /admin/...` | the admin interface, {ref}`below <http-admin>` |
| `GET /directories/home`, `GET /directories/list?path=` | the data directory and its entries (dataset browser). `404` `not_found` for a folder that is missing. For a restricted user `directory` is `null` and the listing starts at their grants |
| `GET /zarr/url?url=` | whether a URL is an acceptable remote store |

Also registered but not used by the web client: `/data/paginated`, `/data/statistics`,
`/data/by_path`, `/core/datasets`, `/zarr/to_anndata` (a metadata summary: shape, the first ten obs and var names, key lists, column types; it opens no matrix, so a store with a dense 175,000 x 175,000 `obsp` answers it at once), and the path-segment forms
`/datasets/<path>`, `/datasets/<path>/info`, `/datasets/<path>/uns/...`, and
`/datasets/uns/<key>?dataset_path=`. In the path-segment
forms `<path>` is relative to the data directory (`/datasets/bm_aging_annzarro.zarr`,
`/datasets/bm_aging_annzarro.zarr/uns/neighbors/params`); a path that does not exist is `404 not_found`,
one that is not a dataset `400 unsupported_type`.

(http-agents)=
## Agent routes

These exist only where agent connections are on ({doc}`../agents`); off, every one is `404` but `GET /agent`, which says that
agents are off. An agent uses `/mcp`, `collect`, `guide` and
the local routes; the page routes are the Agents panel's, and they refuse a bearer token.

### For an agent

A request with a browser's `Origin` or `Sec-Fetch-Site` is refused (`403` `browser_request`). An agent proves itself by its key: with its
certificate at the address for agents, or by {ref}`signing <http-agents-signed>` at the page's port. A program without the `annzarro` program
has a one-time code, then a token or an `Mcp-Session-Id` ({ref}`how <agents-one-time-code>`), on a hosted site over HTTPS only. Any other
request is refused (`403` `insecure_transport`); where a proxy that `server.proxy_count` does not declare says HTTPS, the refusal also has
`reason: "undeclared_proxy"`.

| Route | What it does |
|---|---|
| `GET /agent` | plain text for an agent that was given a prompt: what to run, what to ask the user for, where the guide is; or that agents are off here. The same for everybody, without sign-in |
| `POST /mcp` | JSON-RPC 2.0: `initialize`, `ping`, `tools/list`, `tools/call`, `resources/read` ({doc}`mcp-tools`). An allowed agent for everything but the first three and `pair` |
| `DELETE /mcp` | ends the grant of the `Mcp-Session-Id` sent (`204`); not for an agent with a key |
| `GET /api/v1/agent/hello` | `{annzarro, instance, mcp, protocol}`: which server this is; with `unlock: false` where `annzarro agent unlock` gives no key. Open. At the address for agents, and signed at the page's port, also AnnZarro's protection versions and a nonce |
| `POST /api/v1/agent/pair` | `{"code", "name"}`, on a hosted site over HTTPS: spends a pairing code for a token of a grant that still needs **Allow** |
| `POST /api/v1/agent/collect` | an agent with a key of its own, at the address for agents or signed at the page's port: a signed question whether the user has pasted its request code; the answer is `waiting`, `allowed` with its certificate, or `ended` with the reason |
| `GET /api/v1/agent/guide` | at the address for agents or signed at the page's port, for an allowed agent: how to use the tools, and what to do next |
| `POST /api/v1/agent/local/hello` | without sign-in, at the address for agents: the handshake of a program that can read the run file |
| `POST /api/v1/agent/local/connect` | without sign-in, at the address for agents: `agent connect --local`, a request with the agent's key |
| `POST /api/v1/agent/local/unlock` | without sign-in, at the address for agents: `agent unlock`, a one-time key for a page |

(http-agents-signed)=
#### Signed requests at the page's port

An agent that cannot reach the address for agents may use the page's port, where each request carries its signature in
`X-AnnZarro-Signature` and each answer AnnZarro's (the setting [`agent.plain_http`](../deployment/admin.md#policy-agent-plain-http) closes this over
plain HTTP). It covers `GET hello`, `GET guide`, `POST /mcp` and `POST collect`. `GET hello?challenge=<32 hex>` has
AnnZarro sign its answer for anybody who asks.

A request signs the method, the path, the body, its `Content-Type`, `X-AnnZarro-Grant`, `X-AnnZarro-Nonce` and
`X-AnnZarro-Versions`. Every other header is ignored, except that a `Host` with a name AnnZarro does not know is refused first
(`403` `unknown_host`, not signed), with sign-in too. The names are those of the other agent routes: an IP address always works, and
[`agent.public_url`](../deployment/admin.md#policy-agent-public-url) or `server.allowed_hosts` adds a name. Behind a
declared proxy the name in `X-Forwarded-Host` is the one looked at, and the `Host` as it arrived has to be known too, except on a shared
server with sign-in. If only the second is not, it is the proxy's own name, which belongs in `server.allowed_hosts`; with sign-in the answer
then has `reason: "proxy_host"` and a `message`. A nonce is good for one request and for 60 seconds, so a request sent
again is refused (`401` `nonce_refused`). A signed header that occurs twice is refused. One exception: gunicorn
(`annzarro serve`) passes on only the last of two `Content-Type` headers, so AnnZarro cannot see that there were two; it still
accepts only the value the agent signed.

An agent with a key of its own says with each request which protection versions it has, in `X-AnnZarro-Versions` (`1`, or `1,2`:
ascending, without spaces). Where both sides have a better version than the one in use, or the one in use is no longer taken, the
answer is `426` `{"error": "use_version", "version", "versions", "min_version"}`; `version` is the one to use, or `null` where the two
have none in common that is better. Anything that is no such list is `400` `bad_request`. Without the header the agent has the version it uses.

### For the user's page

Each needs the signed-in session (and its CSRF token on a change) or, without sign-in, the token of an unlocked page.

| Route | What it does |
|---|---|
| `POST /api/v1/agent/owner` | without sign-in only: trades an unlock key for the page's token |
| `DELETE /api/v1/agent/owner` | without sign-in only: **Lock**, every page's token ends |
| `POST /api/v1/agent/visitor` | without sign-in and with `agent.visitors` on: **Go on as a visitor**, a new visitor's secret for this browser, `{visitor}`. Needs no unlocked page |
| `GET /api/v1/agent/state` | the agents, pending proposals and drawings the page shows (with an `ETag`) |
| `POST /api/v1/agent/pairing` | makes a pairing code; `404` but on a hosted site over HTTPS |
| `DELETE /api/v1/agent/pairing` | withdraws it |
| `POST /api/v1/agent/prompt` | the connect string of a prompt for an agent, with the user's invitation |
| `POST /api/v1/agent/requests` | the user pastes an agent's request code, with the datasets: allows the agent that comes with its key |
| `POST /api/v1/agent/grants/{gid}/page` | **Use here** and **Move here**: the agent belongs to this page |
| `POST /api/v1/agent/pages/{page}/bye` | the page says that it is closed |
| `POST /api/v1/agent/new-key` | **New key**, without sign-in: AnnZarro has a new key at once, every agent ends and every page locks; the answer is `{server_key, ended, locked}`. With sign-in `403` `admin_only`. `503` `new_key_unfinished` where a file could not be written: asked again, it is completed |
| `POST /api/v1/agent/grants/{gid}/allow` | **Allow**, with the datasets |
| `POST /api/v1/agent/grants/{gid}/deny` | **Deny** |
| `POST /api/v1/agent/grants/{gid}/revoke` | **Revoke** |
| `POST /api/v1/agent/grants/{gid}/pause` | **Pause** |
| `POST /api/v1/agent/grants/{gid}/resume` | **Resume** |
| `POST /api/v1/agent/grants/{gid}/scope` | what an allowed agent may receive; with `{"dataset", "add": true}`, **Add this dataset**; with `{"mark", "remove": true}`, **Take away this dataset**, `mark` being the one the agent's row has for the dataset under `marks`; with `{"datasets", "keep_out": true}`, **Keep datasets out**; with `{"let_back": [marks]}`, the way back for datasets kept out; with `{"every_images": "off"\|"ask"\|"on"}`, Images of all that the agent has under every dataset the user can open |
| `POST /api/v1/agent/grants/{gid}/every` | `{"every": true}`: the agent may read every dataset the user can open, for 7 days from now; `false` ends it. `403` `every_not_offered` where it is not offered |
| `GET /api/v1/agent/grants/{gid}/every` | the datasets the agent used under it and those the user keeps out: `{used, out, dataset_names, marks}` |
| `GET /api/v1/agent/every` | what it would reach now: `{count, complete, left_out}`; `complete` is false where the search stopped at its limit |
| `POST /api/v1/agent/grants/{gid}/level` | the level the user gives an agent in this page (`ask`, `add`, `change`), and the page keeping it |
| `POST /api/v1/agent/pause-all` | pauses every agent of this user |
| `POST /api/v1/agent/revoke-all` | revokes every agent of this user |
| `POST /api/v1/agent/revoke-visitors` | **Revoke visitors' agents**, for the owner of a server without sign-in: revokes every agent of every visitor. For anybody else `403` `owner_only` |
| `POST /api/v1/agent/later` | **Later** on the notice of what waits: `agents`, `came` (ids of the user's agents) and `new`, of which the page says nothing for 30 minutes. It decides nothing |
| `DELETE /api/v1/agent/later` | the user opened the Agents panel: the notice may speak of them again |
| `PUT /api/v1/agent/view` | the page's current view, kept for agents the user let see it |
| `GET /api/v1/agent/activity` | the user's own records of what agents did |
| `GET /api/v1/agent/proposals/{pid}` | one proposal |
| `GET /api/v1/agent/proposals/{pid}/image` | the drawing that came with it |
| `POST /api/v1/agent/proposals/{pid}/accept` | accepts it |
| `POST /api/v1/agent/proposals/{pid}/decline` | declines it |
| `POST /api/v1/agent/proposals/{pid}/result` | what the page shows after applying it |
| `POST /api/v1/agent/guides/{gid}/start` | starts an agent's guide in this page |
| `POST /api/v1/agent/guides/{gid}/decline` | declines it |
| `POST /api/v1/agent/guides/{gid}/end` | the page closed it, at its last step or before |
| `GET /api/v1/agent/renders/{rid}` | one drawing request |
| `POST /api/v1/agent/renders/{rid}/consent` | the user's **Draw** |
| `POST /api/v1/agent/renders/{rid}/decline` | the user's refusal |
| `POST /api/v1/agent/renders/{rid}/claim` | a page takes the request |
| `POST /api/v1/agent/renders/{rid}/heartbeat` | the page still draws it |
| `PUT /api/v1/agent/renders/{rid}/panels/{panel}` | the page uploads one plot |
| `POST /api/v1/agent/renders/{rid}/done` | the page finished |
| `POST /api/v1/agent/renders/{rid}/cancel` | the user cancels it |
| `GET /api/v1/agent/renders/{rid}/panels/{panel}/{fmt}` | one image |
| `GET /api/v1/agent/cannot-start` | only where agents are switched on and could not start: `{cannot_start}`, with `reason`, `fix` and `advice` for an administrator or, without sign-in, for a request from the server's own machine. Of the agent routes only `GET /agent` exists beside it |
| `GET /agent/stage` | the page an agent's drawing is made in |
| `GET /agent/lane` | the desktop app only: the hidden page that draws while you work |

### For an administrator

| Route | What it does |
|---|---|
| `GET /api/v1/admin/agents` | every user's agents |
| `POST /api/v1/admin/agents/new-key` | a new key for AnnZarro at once: every agent of every user ends and has to be connected again. The answer is `{server_key, ended, locked}` |
| `POST /api/v1/admin/agents/{gid}/revoke` | ends one. An administrator cannot allow an agent or read what it saw |

(http-site)=
## Public site pages

Outside `/api/v1`, under `server.url_prefix`, and open without sign-in, so they can be linked from
outside. They are configured under `site` ({doc}`../deployment/public-site`).

| Route | Returns |
|---|---|
| `GET /site/imprint`, `/site/privacy`, `/site/accessibility`, `/site/terms` | the text as a plain HTML page (no JavaScript); a text configured with a `url` redirects there (`302`); a text that is not configured is a plain-text `404` |
| `GET /site/about` | the About dialog as a page: the site's block and AnnZarro's credit |
| `GET /site/data` | Data & privacy, generated from the running configuration: what the browser keeps, the cookies, what the Gene Set panel may send to which services, and the privacy notice if one is configured |
| `GET /robots.txt` | `User-agent: *` and `Disallow: /` when `site.robots` asks search engines to stay away (`noindex`, or `auto` with login on; every reply then also carries `X-Robots-Tag: noindex, nofollow`); otherwise `404` |
| `GET /.well-known/security.txt` | `Contact`, `Expires` (a year ahead) and `Preferred-Languages` (RFC 9116) when `site.security_contact` is set; otherwise `404` |

(http-share)=
## Share links without sign-in

A share link opens one dataset to a browser without an account ({ref}`admin-share-links`). Making, listing and ending links needs a sign-in; opening one does not.

| Route | Returns |
|---|---|
| `GET /share` | the page a link leads to. The link's secret stands behind the `#` and is not in the request |
| `POST /api/v1/share/open` `{"token", "instead"}` | `{dataset, ends}` and the cookie of the link; `404 not_open` for a secret that is wrong, used or ended; `403 csrf_failed` from another origin or without an `Origin` (a browser sends it), no CSRF token is asked for; `403 unprotected` over plain HTTP; `409 signed_in`; `409 another_open` where the browser has another link that is not over (with `"instead": true` it is given up); the link it has already answers `200` again and uses nothing up, or `409 share_waits`; `429 too_many_tries` |
| `GET /api/v1/share/view` | `{view}` that came with the link, or `null`; `404` for everybody but the link's guest |
| `POST /api/v1/share/links?dataset_path=` `{"for", "days", "first_only", "view"}`, all optional | `{id, token, ends, only_here}`. The secret is told here only. `403 may_not_share`, `403 unprotected`; `409 leads_out`, `too_large`, `unreadable`, `too_many_links`; `400 not_shareable`, `bad_days`, `bad_view`, `view_has_path`; `503 busy` |
| `GET /api/v1/share/links` | `{may_share, links}`: the requester's links, for an administrator everybody's, each with `owner`, `mine` (whether it is the requester's), `state` (`open`, `waits`, `ended`), `why` it waits (`replaced`, `leads_out`, `turned_off`, `right_lost`) or ended (`new_password`, `account_gone`, else null), `opened` (in how many browsers), `last` (the day of the last use, `YYYY-MM-DD`) and `usage`: `{pages, bytes, days}`, how often the page was opened and how many bytes were sent, in whole megabytes, `days` with `[day, pages, bytes]` for each day; `null` when it is not known |
| `POST /api/v1/share/links/<id>/end`, `/go-on` | ends a link; lets a waiting one go on. `404` for a link of somebody else |
| `POST /api/v1/share/end-all` | administrators: `{ended, owners}`, how many in all and of each owner (`{"alice": 2}`) |

With the link's cookie the routes that read a dataset answer for that dataset alone, as they do for a restricted user; every other route is `404 not_found`. When the link no longer opens, they
answer `401` with `share_ended` or `share_waits`; `429 too_many_requests` and `503 busy` carry `Retry-After`. An answer that is sent in blocks stops when the link ends.

(http-admin)=
## Admin API

The admin page ({doc}`../deployment/admin`) uses these routes, and a script can use them with
a session cookie. Every route is under `/api/v1/admin/`. With login off each answers `404`
`admin_requires_login`, apart from the five of the desktop app's owner mode ({ref}`below <http-admin-owner>`). `GET /admin` is the
page itself. Request and reply bodies are JSON.
Replies are `Cache-Control: no-store`.

Every admin route checks, in this order, and answers at the first failure:

| Check | Refusal |
|---|---|
| Signed in | `401` (a redirect to the login page for `/admin`) |
| The user is an admin, read from the users file on every request | `403` `admin_only` (audited for an unsafe method) |
| For `POST`, `PUT`, `DELETE`: the CSRF token of the session in the header `X-AnnZarro-CSRF` (the page carries it in `<meta name="annzarro-csrf">`; a script reads it as `csrf` from `GET /auth/me` once signed in), an `Origin` equal to the server's own address (see `server.proxy_count`), and `Sec-Fetch-Site` `same-origin` if sent | `403` `csrf_failed` |
| For the same methods: `Content-Type: application/json` | `415` `json_required` |
| For the same methods except `reauth`: the password was entered within `server.admin_reauth_minutes` (30) | `403` `reauth_required`, with `reauth_url` |
| At most `server.admin_rate_per_minute` (30) changes a minute per admin and worker, eight times as many reads | `429` `admin_rate_limited`, with `Retry-After` and `retry_after` |

Errors are `{"error": <sentence>, "reason": <code>}`, plus fields named below. A stored file
that does not parse (`overlay.json`, `access.json`) is `503` `overlay_unreadable` or
`store_unreadable`: nothing is written until it is repaired. A lock held longer than
`server.lock_timeout_s` is `503` `busy`.

(http-admin-owner)=
### Owner mode (the desktop app)

The desktop app's own server (`ANNZARRO_ELECTRON_MODE=1` with `ANNZARRO_REQUIRE_TOKEN`) runs for one person with login off,
so it has no administrators. Its Settings window ({doc}`../getting-started/desktop-app`) needs five admin routes, and for those
the holder of the run's token is the owner. **Owner mode** is decided once, when the server starts, and is on only if login
is off, the server is not shared (a loopback bind host, no `server.hosted`, no `server.proxy_count`; `server.hosted: false` does not make another bind host count) and the users file has an absolute
location (the app passes `--state-dir`). If the two variables are set and the server is shared, or login is on, the server
logs one `SECURITY` line and owner mode stays off; with a relative users file it logs a warning and stays off.

| Route | Owner mode |
|---|---|
| `GET /desktop/settings` | the Settings page (this route exists only in owner mode) |
| `GET`, `PUT /api/v1/admin/policy` | the 72 settings the desktop shows (areas `display`, `outbound`, `features`, `data` and `limits` without the hidden keys) |
| `GET /api/v1/admin/health` | the health report, with the one process |
| `POST /api/v1/admin/cache/clear` | clears the cache |
| `POST /api/v1/admin/text-index/rebuild` | rebuilds the description index |

Every other admin route (`/admin`, `reauth`, `audit`, users, access, data roots, panel sets, user policy, site texts, the version
check) answers `404` `admin_requires_login` as before. The rules for the five:

- **The header only.** The request must carry `X-AnnZarro-Token` equal to the run's token, compared in constant time. The
  cookie that **Open in Browser** sets opens the app's view and none of these routes: the page answers `404` with "Settings are
  in the AnnZarro app", the API routes `404` `admin_requires_login`. A request with neither gets the `403` of the token gate.
- **A second secret for changes.** Every app window holds the run token, so an unsafe method (`PUT`, `POST`, `DELETE`) also
  needs `X-AnnZarro-Settings`, equal to the per-run `ANNZARRO_SETTINGS_TOKEN` that the app sets for its server and adds only to
  requests of the Settings window itself. Without it, with a wrong value, or when the server was started without the variable,
  the answer is `403` `settings_window_only` and nothing is written. A `GET` needs the run token alone.
- An unsafe method needs an `Origin` equal to the server's own address, no `Sec-Fetch-Site: cross-site`, and a JSON body. There
  is no CSRF token and no re-authentication: there is no session to hold one and no password to ask for.
- The rate limit is the admin one, keyed on the owner.
- A change is audited with the actor `owner (desktop)`.
- A `PUT` that names a setting the desktop does not show (a panel switch, a public-site text, `feature.remote_stores`, an
  agent setting, a worker limit) is refused whole with `400` `not_on_desktop`, and nothing is written. `dataset.refresh` and
  `dataset.panel_sets.write` offer `all` (shown as On) and `off`; a `PUT` of `admins` is `not_on_desktop`. The `GET` reply holds
  only the shown keys, with `label` and `description` in desktop wording for the Plots, Privacy and Features keys, and
  `source` `overlay` for a value the owner changed.

The overlay and the audit file are in the state folder, under `auth/annzarro_admin/`.

### Re-authentication and the audit log

| Route | Body or query | Returns |
|---|---|---|
| `POST /admin/reauth` | `{"password"}` | `200 {"reauth_until": <ISO time>}`: the password is confirmed and changes are allowed for `server.admin_reauth_minutes`. `401` `bad_password` (counts toward the login lockout), `423` `locked`, `400` `bad_request`, `500` `password_unsupported` |
| `GET /admin/audit` | `before_seq` (records older than this), `limit` (1 to 500, default 100) | `{"records": [...]}` newest first. Without `before_seq` also `"chain"`: `{ok, first_bad_seq, problem, first_seq, last_seq, records, torn}`. `problem` is `tampered`, `truncated` or `head_unreadable` when `ok` is false. `400` `bad_request` for a value that is not an integer |

A record is `{seq, ts, actor, addr, via, action, target, detail, outcome, prev, hash}`; `via` is
`web` or `cli:<user>`, `outcome` is `ok` or `refused:<reason>`.

### Users

Changes go through the same code as `annzarro user`, under the lock of the users file. A username
is letters, digits and `. _ @ -`, up to 64 characters. A password has at least 10 characters and
differs from the username. Where a password is asked for, `"generate": true` asks the server to
make one instead: it is in the reply to that request and nowhere else (not in the logs, not in the
audit log).

| Route | Body | Returns |
|---|---|---|
| `GET /admin/users` | | A list of `{username, is_admin, last_login, password_changed_at, locked: [{address, until, failures}], panel_sets, last_seen}`. `last_seen` is the user's latest request on any worker within the session timeout, else `null` |
| `POST /admin/users` | `{"username", "password"` or `"generate": true, "is_admin"?}` | `201 {"username", "password"?}`. `400` `invalid_username`, `weak_password`, `bad_request`; `409` `user_exists`. Audited as `user.add` |
| `DELETE /admin/users/<username>` | `{"reassign_to"?}` | `{"removed", "panel_sets_reassigned"}`. With `reassign_to` the removed user's panel sets pass to that user (audited as `panel_sets.reassign`); without it they keep the removed name as owner, so only an admin can change them. `404` `unknown_user`; `400` `bad_request`; `409` `self`, `last_admin`. Audited as `user.remove`. The user's logins end |
| `POST /admin/users/<username>/password` | `{"password"` or `"generate": true}` | `{}` or `{"password"}`. The user's other logins and their agents end; an admin who resets their own password stays signed in. `400` `weak_password`; `404`. Audited as `user.password` |
| `POST /admin/users/<username>/admin` | `{"is_admin"}` | `{"is_admin"}`. `409` `self` (you cannot revoke your own right here), `409` `last_admin`. Audited as `user.set_admin` |
| `POST /admin/users/<username>/unlock` | `{"address"?}` | `{"cleared"}`: how many failed-login records were cleared, for one address or all. Audited as `user.unlock` |

A refused change (`self`, `last_admin`, `user_exists`) is audited with the outcome `refused:<reason>`. If only
the audit write fails, the change stands and the reply has `audit_failed: true`. A user the
command line removes, or whose password it changes, is handled the same way.

The signed-in user changes their own password with a page and one route, open to every user (not
admin routes; they need the CSRF token and a JSON body like the admin routes):

| Route | Returns |
|---|---|
| `GET /account/password` | the change-password page |
| `POST /api/v1/account/password` `{"current", "new"}` | `{"changed": true}`. `403` `bad_password` (counts toward the same lockout as sign-in), `423` `locked`, `400` `weak_password`, `same_password`, `bad_request`; `403` `csrf_failed`; `415` `json_required`. The user's other logins end, this one stays. Audited as `account.password` |

### Data directories

Adding needs `server.admin_data_roots` ({ref}`admin data directories <admin-data-roots>`).

| Route | Body or query | Returns |
|---|---|---|
| `GET /admin/data-roots` | | `{"parents": [{path, ok}], "roots": [...], "overlay": {ok, error}}`. A root is `{path, real, source, active, stores, stores_capped}`; `source` is `data_dir`, `config` or `admin`; an admin root also has `added_by`, `added_at`, and an inactive one `inactive_reason` |
| `GET /admin/data-roots/browse` | `path` (absolute; none lists the parents) | `{"path", "dirs": [{name, path, is_root}], "capped"}`: the sub-directories that lie inside a parent. `403` `admin_roots_disabled`, `400` `not_absolute`, `403` `outside_admin_parents`, `404` `not_found` |
| `GET /admin/data-roots/datasets` | `root`, `folder`, `offset`, `limit` | one page of the stores in a folder of an active root, as the dataset browser lists them. `403` `not_a_root`, `400` `bad_request`, `404` `not_found` |
| `POST /admin/data-roots` | `{"path"}` | `201` with the root. `400` `bad_request`, `not_absolute`, `not_a_directory`; `403` `admin_roots_disabled`, `outside_admin_parents`, `is_a_parent`, `contains_server_state`; `409` `already_allowed`, `too_many` (100). Audited as `data_roots.add` |
| `DELETE /admin/data-roots` | `{"path"}` | `{"removed", "panel_sets_affected"}`. `409` `from_config` (a directory of the YAML), `404` `unknown_root`. Audited as `data_roots.remove` |

### Health and cache

| Route | Body | Returns |
|---|---|---|
| `GET /admin/version-check` | | `{enabled, current, latest, update_available, upgrade_command, url}` for an admin. `current` is the running version. When `server.update_check` is on (and the server is not the desktop app) the server asks PyPI, at most once in six hours per process, and `update_available` is true only for a newer final release: then `latest`, `upgrade_command` and `url` (the release notes) are set. A failed request answers `update_available: false`. Off, or in the desktop app: `{enabled: false, reason: "disabled" or "desktop", current}` |
| `GET /admin/health` | | `{workers, totals, active, window_s, panel_sets, warnings, description_search}`. `description_search` is `{enabled, state, built_at, complete, capped, stores, searchable, not_yet, unreadable}`: `state` is `idle`, `running`, `done`, `partial` or `failed`, `built_at` seconds since the epoch. A worker is `{pid, host, started, age_s, stale, requests, refusals, read_guard, cache, rss_mb}`: `refusals` counts replies by their `reason`, `read_guard` is `{budget_mb, share_mb, in_flight_mb, by_requester}`, `cache` is `{datasets, memory_mb, max_mb, name_index_mb}`. `rss_mb` is the worker's resident memory. A worker is `stale` when its snapshot is over a minute old; `totals` (`refusals`, `cache_mb`, `read_in_flight_mb`, `rss_mb`) sums the workers that are not. `active` lists the users seen within `window_s` (the session timeout). Each worker's snapshot is at most 2 s old |
| `POST /admin/cache/clear` | `{"dataset_path"?}` | the result of the clear, as `POST /cache/reset`, in every worker. `400` `bad_request`. Audited as `cache.clear` |
| `POST /admin/text-index/rebuild` | `{}` | crawl the datasets now so the description index is read again for what changed: the Health block's description search, plus `started` (`false` while a crawl runs). `409 disabled` while the search is off. Audited as `text_index.rebuild`; no rate limit beyond the one crawl at a time |

### Panel sets

The panel sets in `server.panel_sets_dir` ({ref}`panel-sets-location`), by owner. A reassign or delete holds the same lock as every
save, so a save running at the same time loses neither.

| Route | Body or query | Returns |
|---|---|---|
| `GET /admin/panel-sets` | `owner` (only this owner's), `offset`, `limit` (1 to 1000, default 100) | `{"items": [{name, owner, dataset, bytes, modified_at, modified_by}], "total", "usage": [{owner, count, bytes, limit}], "server": {count, max, mb, max_mb}}`. Newest first. `usage` and `server` cover the whole server, against `server.max_sessions_per_user` and the server limits; `owner` is `null` for sets saved before owners were recorded, `limit` and `max` are `null` when off. `400` `bad_request` for a value that is not an integer |
| `POST /admin/panel-sets/reassign` | `{"to_owner", "names": [...]}` or `{"to_owner", "from_owner"}` (not both; 1 to 1000 names) | `{"moved", "unchanged", "over_quota"}`. All or nothing: `404` `not_found` with `names` for a set that does not exist, `409` `unreadable` with `names` for a file that cannot be read, `404` `unknown_user` for `to_owner`, `400` `bad_request`. An admin may take a user past their quota; `over_quota` says so. Audited as `panel_sets.reassign` (target: the new owner; the count, up to 50 names and the previous owners) |
| `DELETE /admin/panel-sets` | `{"names": [...]}` (1 to 1000) | `{"deleted", "missing"}`; names that are not sets are listed in `missing`. Audited as `panel_sets.delete` (the count and up to 50 names with their owners) |

### Access

Who may read which datasets ({ref}`admin-access`). All of these are admin routes with the checks above
and are audited (`access.restrict`, `access.unrestrict`, `access.grant`, `access.revoke`; a refusal
as `refused:<reason>`). Changes run under the lock of `access.json`, next to the per-user settings
that live in the same entry, which they keep. A file that exists but does not parse is never
replaced: the routes answer `503 store_unreadable` and the data routes refuse every non-admin
until it is repaired.

| Route | Body or query | Returns |
|---|---|---|
| `GET /admin/access` | | `{"store": {ok, error}, "users": {<name>: {restricted, is_admin, grants, active, policy_overrides}}, "roots": {<real path of a data directory>: [users]}}`. The line per user of the Users table, and, for each data directory, the restricted users with an active local grant in it or below it. `restricted` is `false` for an admin whatever is stored. While `access.json` is unreadable (`store.ok` false), `restricted`, `grants`, `active` and `policy_overrides` are `null` ("unknown", not a guess) and `roots` is empty |
| `GET /admin/users/<u>/access` | `offset`, `limit` (1 to 500, default 100) | `{restricted, stored_restricted, is_admin, all, grants: [{kind, path, real, active, inactive_reason, added_by, added_at}], stores: {items: [{name, path}], total, offset, capped}, remote_prefixes, policy_overrides}`. `all` is true when the user reads everything (not restricted, or an admin). `stores` lists what the active local grants add up to (at most 5,000; `capped` says when it stopped there, and the walk shares the `dataset_scan_max_entries` budget; a link leading out of a granted folder is not counted). `stored_restricted` is the stored flag, which stays true for an admin who was restricted before being made one. `404` `unknown_user`, `400` `bad_request`, `503` `store_unreadable` |
| `PUT /admin/users/<u>/access` | `{"restricted": true or false}` | the same document after the change. `409` `admin_unrestricted` for an administrator. Un-restricting keeps the grants |
| `POST /admin/users/<u>/grants` | `{"kind": "dir" or "store" or "remote" or "stores_in", "path"}` | `201 {"added": [{kind, path, added_by}], "skipped": [...]}`. `stores_in` adds one `store` grant for every store directly in the folder. `400` `bad_path`, `bad_kind`, `not_a_directory`, `too_many`, `bad_request`; `403` `outside_data_roots` (the path is not inside a data directory), `remote_not_allowed` (remote stores are off or the URL is outside `server.remote_allowlist`); `404` `not_found`; `409` `already_granted` |
| `DELETE /admin/users/<u>/grants` | `{"path"}` | `{"removed": [{kind, path}]}`. `404` `not_found` |
| `GET /admin/access/check` | `user`, `path` (an absolute path or a remote URL) | `{"allowed", "via": {kind, path} or null, "reason"}`: a sentence for the admin, including that a grant is inactive and why, or that the path is outside every data directory. `404` `unknown_user`, `400` `bad_request` |

### Settings

The settings are the keys of the policy registry ({doc}`../design/policy-registry`).

| Route | Body | Returns |
|---|---|---|
| `GET /admin/policy` | | `{version, store_problems, keys, unknown, issues}`. A key is its declaration (`name`, `type`, `scope`, `area`, `description`, `combine`, `restart`, `routes`, `config_path`, `section`, `guide`, `label`, `config_file`, `config_file_setting`) with `default`, `value`, `source` (`user`, `admin`, `env`, `config`, `default` or `forced`), `locked`, `layers` (the value of each layer that set it), `inherited` (what applies if the admin value is removed) and `outbound_hosts_now`. `unknown` lists stored names no version declares; `issues` the stored values that are ignored |
| `PUT /admin/policy` | `{"<key>": value, ...}`; `null` removes a value. `feature.remote_stores` (Remote datasets, with a `section` of `data`) takes `{"mode": "off" or "allowlist" or "any", "allowlist": [URL prefix]}`; its key also carries `config_value` and `config_origin` (`config` or `env`) when the operator set it; a refused value is `400` with `messages` naming the problem per key | the same document after the change, and `capped` (for values wider than the layer below) |
| `GET /admin/site/texts` | | `{"texts": {"imprint": ..., "privacy": ..., "accessibility": ..., "terms": ...}}`: each text as the pages show it now, `{label, url, markdown}` or `null` when not shown. A text the config file reads from a `file` carries the file's content as read at start; the Public site section previews it from here |
| `GET /admin/users/<username>/policy` | | the keys a user may override, with `override` and `has_override`, `values` (what is stored), and `effective`. `404` `unknown_user` |
| `PUT /admin/users/<username>/policy` | as above | the same document after the change |

A `PUT` is all or nothing. It is refused with `400` `invalid_settings` for an unknown key, a
value of the wrong type, out of range or not among the choices (`errors` maps each key to its
code: `unknown_key`, `bad_type`, `out_of_range`, `bad_choice`), and with `409` for a key
the operator decided (`reason` `locked_by_config`), one the YAML alone sets
(`config_scope`, the `limits.*` keys), a per-user value on a server-wide key
(`server_scope`), a restrict key set wider than the YAML allows (`config_ceiling`), and any key
for an administrator's per-user policy (`admin_user`). Audited as `policy.update`; if only the
audit write fails the change stands and the reply has `audit_failed: true`.

(http-restricted)=
## Restricted users

An administrator can restrict a user to chosen datasets ({ref}`admin-access`). The routes are the
same; what differs for a restricted user:

- A dataset, folder or search outside their grants answers exactly as one that does not exist
  (`404 not_found`, or an empty list on the legacy `core/datasets?dir=`), whatever the cause:
  allowed directory or not, present or missing. `If-None-Match` of an earlier read does not get a `304`.
- `GET /datasets/details` leaves `path` and `link_target` out (`null`) and gives `rel_path` from the name of
  the granted folder or store; a `folder=` of `GET /datasets/search` or `GET /datasets/text-search` must lie inside a grant.
  `GET /datasets/text-search` returns only stores inside their grants, with the `path` of the store (as their listings give it) and `rel_path` from the granted folder or store's name; its `index` never tells them how many stores the server holds.
- No reply names a path above a grant. Every `path`, `dataset_path`, `parent` and `folder` in a reply, and
  the dataset in a panel set, is the display name: the granted folder or store's own name and what lies below
  it (`pub/p1.zarr`). When two grants share a name, each display name keeps as many parent folder names as it
  takes to tell them apart (`root-a/pub`, `root-b/pub`). The same name is accepted back as `dataset_path`,
  `path`, `folder` or `dir`, so a client can send what it was shown. A panel set a restricted user saves, loads
  or exports carries no `datasetAbs` and no `view.store.abs`.
- The server's folders are cut from every text of a reply, except a text the user wrote: what the request sent (a panel set's
  name, a path that was not found, a gene name, a filter value) and the texts of a panel set they saved or imported while
  restricted. In a set of somebody else, also one they own, copied or renamed, the folders are cut.
- In an error, each text that may hold a full path (`/srv/data/x.zarr`) is one fixed sentence; `reason` and the other fields
  stay. The path of a dataset they may read is shown as its display name instead.
- `GET /directories/home` answers `{"directory": null}`. Their listings start at their grants
  and name no folder above one: `parent` is `null` at a grant, and `rel_path` is relative to the
  granted folder (`null` on `/datasets/<path>`).
- `GET /sessions/list`, `load`, `export` and the other panel-set routes show their own sets and
  those whose datasets they can all read; the others answer as missing. A save over the name of a
  hidden one is `409 name_taken` (the owner is not named). Fields that hold the sessions
  directory's path (`file`, `old_file`, `new_file`, `source_file`) are `null`, and a set is asked for by `name`: any `file`
  answers as missing.
- `GET /status` and `GET /cache/info` answer `403 admin_only`.
- If `access.json` cannot be read, every non-admin data route answers
  `503 {"reason": "access_unavailable", "code": "store_unreadable"}` until it is repaired; admins
  keep working, and the policy for non-admins falls back to the most restrictive values.

## Status codes

| Status | `reason` | When |
|---|---|---|
| 200 | | the slice, as JSON or binary |
| 304 | | `If-None-Match` matched: same URL, store unchanged |
| 400 | `bad_indices` | `rows`/`cols` present but not a list of non-negative integers, in JSON and `format=f32` alike; the message quotes the value: `Indices must be comma-separated non-negative integers, got 'abc'` (`got ''` for an empty parameter); also `GET /data/subset/locate` with neither `rows` nor `dataset_rows` |
| 400 | `index_out_of_range` | an index at or beyond the length of its axis (for `dataset_rows`, the dataset's cell count) |
| 400 | `cap_exceeded` | more indices than the client's own `max_cells=` / `max_genes=` parameter (below), or more than 1,000 cells in one `/data/subset/locate` call |
| 400 | `unsupported_type` | not a `.zarr`/`.h5ad`, a zarr format the server's zarr cannot read, an h5ad written by anndata older than 0.7, or a named obs/var column or obsm/varm key whose encoding cannot be read |
| 400 | `bad_subset`, `subset_unsupported`, `part_out_of_range` | a malformed `subset=` spec; a route that cannot apply a subset; a `part` past the last part |
| 400 | `rows_conflict`, `dataset_rows_unsupported` | `rows` and `dataset_rows` in one request; `dataset_rows` on a route that does not read cells by dataset row |
| 400 | `regex_too_long`, `regex_too_complex`, `bad_regex`, `invalid_regex` | a `mode=regex` pattern over `server.name_search_max_regex_chars`, one that repeats a repeat or branches inside a repeat (`(a+)+`), or that does not compile. The two names for "does not compile" are two routes: `bad_regex` from `GET /data/names`, `invalid_regex` from `GET /datasets/search` |
| 400 | `cols_not_allowed`, `one_row_required` | `format=sparse` on `/data/obsp/<key>`: with `cols`, or with other than one row |
| 400 | `dataset_path_conflict` | `POST /data/gene_score`: the `dataset_path` in the body names another dataset than the one in the query |
| 400 | `bad_levels` | `POST /data/cell_groups`: a partitioning with both `levels` and `unticked`, or an id that is not a level of its source |
| 400 | (none) | a required parameter is missing, e.g. `{"error":"dataset_path parameter is required"}` |
| 401 | `login_required` | login on, no session; checked first. The body is `{"error": "Authentication required", "reason": "login_required"}` |
| 403 | `outside_data_dir` | local path outside the data directory and `allowed_dirs`, on a shared server (or anywhere with `server.arbitrary_paths: none`), for a requester `server.arbitrary_paths` does not let through (the message names no server directories) |
| 403 | `access_denied` | remote store refused by the remote-store policy |
| 403 | `unknown_host` | a server without sign-in, asked under a name that is not its own ({ref}`host-names`) |
| 403 | `csrf_failed` | a changing request without the session's `X-AnnZarro-CSRF` token, or from another origin |
| 403 | `not_owner`, `legacy_admin_only`, `admin_only` | panel-set permissions; `admin_only` also for `POST /cache/reset` on a shared server |
| 403 | `outside_roots`, `read_only`, `remote` | `/dataset/panel-sets` writes: the dataset is outside the data directories, the server may not write to it, or it is a remote store |
| 404 | `not_found` | dataset path does not exist; panel set not found (no `reason`) |
| 422 | `symlinked`, `listing_unreadable`, `unreadable`, `stale_write_flag` | `/dataset/panel-sets` reads and writes: the target is a link (AnnZarro does not write through links), the stored sets cannot be listed or read, or the .h5ad file is marked "open for writing" (`409` on a save) |
| 500 | `write_failed` | `POST /dataset/panel-sets/save`: the dataset could not be written; the message carries the cause |
| 404 | `key_not_found` | a layer, obsm, varm, obsp, varp or uns key, an obs/var column or an obsm/varm `column_name` that the dataset does not have (also when the whole `layers`/`obsp`/`varp` group is missing); `X` in a store without `X`; a subset column that does not exist |
| 409 | `session_quota_user`, `session_quota_total` | saving, duplicating or importing a panel set would pass `server.max_sessions_per_user`, `server.max_sessions` or `server.max_sessions_mb`; the body has `limit` and `used`. Delete sets you no longer need |
| 400 | `bad_recipe`, `bad_clip`, `bad_method`, `bad_seed`, `bad_bins`, `bad_controls`, `bad_detect_above`, `bad_down_weight`, `method_no_down`, `unsupported_version` | `POST /data/gene_score`: a recipe the server cannot use ({ref}`http-gene-score`) |
| 409 | `confirmation_required` | a gene score whose estimate is over 60 s and not over 10 minutes, sent without `confirm: true` |
| 413 | `score_too_expensive` | a gene score estimated over 10 minutes |
| 413 | `groups_too_expensive` | a `POST /data/cell_groups` request estimated over 10 minutes ({ref}`http-cell-groups`) |
| 400 | `bad_request`, `unknown_field`, `bad_bins`, `bad_thresholds`, `set_length_mismatch`, `nested_too_deep` | `POST /data/cell_groups`: a request the server cannot use ({ref}`http-cell-groups`) |
| 422 | `grid_too_large`, `too_many_bins`, `too_many_levels`, `too_many_sets`, `too_few_sets`, `too_many_partitionings`, `too_many_thresholds`, `obsp_too_large`, `all_groups_too_large` | `POST /data/cell_groups`: a limit met before any read, with `count` and `limit` |
| 413 | `request_too_large` | the request body is over `server.max_request_mb` (64 MB; panel-set saves and imports), or, for `POST /data/gene_score` and `POST /data/cell_groups`, over their own 16 MB |
| 429 | `try_busy` | a `force: true` request while the same user already has a tried run going ({ref}`http-cell-groups`) |
| 200 | `try_time_exceeded` | not a status: the error frame that ends the stream of a tried run at `limits.try_max_s` (the status was already `200`) |
| 413 | `response_too_large` | the slice exceeds `max_response_elements` (below) |
| 431 | (none) | `annzarro start` only: the request line and headers together are over 262,144 bytes (waitress answers, not the app; under gunicorn a header field over `server.limit_request_field_size` is a `400`) |
| 503 | `hold_owed` | a change of rights that would open a share link again, while its hold cannot be written; nothing was changed |
| 503 | `read_busy` | the `obsp`/`varp` reads in flight hold `server.read_budget_mb`, or this user already holds `server.read_user_share_percent` of it, or the cell subsets being computed hold `server.subset_budget_mb` for longer than `server.subset_wait_s`; `Retry-After` seconds and `retry_after_s` say when to ask again (the web client does once) |
| 400 | `rows_required`, `too_many_rows` | an `obsp`/`varp` request (`/data/obsp/<key>`, `/data/varp/<key>`, and those paths in `/data/by_path`, `/data/paginated`, `/data/statistics`) that names no rows, or more than 1,000. Pairwise matrices are read by rows only: send `rows=` (or `dataset_rows=`); `cols=` only filters the rows asked for. Nothing is read |
| 413 | `read_too_large` | an `obsp`/`varp` read, or a `uns` member read whole (`/data/uns/<key>`, about 100 bytes per value as a JSON reply), would hold more than `server.max_read_mb` in memory (estimated from metadata, before reading); the body has `limit_mb`, `requested_mb` and `elements` (the element, its stored shape, rows, columns and estimated MB) |
| 400 | `too_many_categories` | `/data/subset` balancing across a column of more than 10,000 categories. No reply is refused for its number of labels: a categorical codes reply (`format=f32&categorical=codes`, one column) is streamed in bounded memory. A JSON reply, and any request for several columns, is not: it builds every label of the rows asked at once, so for a column with millions of categories (a barcode on every cell) ask for that column alone through the codes route |
| 500 | `stale_metadata` | the store's consolidated metadata (`.zmetadata`) no longer matches an array on disk, usually after an in-place rewrite. `POST /data/refresh` (Refresh dataset) reads the store without the stale metadata from then on; re-consolidate (`zarr.consolidate_metadata(path)`) and refresh again |
| 500 | `read_failed` | any other failure to read an array the store lists, with the exception text |
| 501 | `missing_dependency` | a remote store without the `annzarro[remote]` extras |
| 504 | `remote_timeout` | a remote store did not answer in time |
| 504 | `remote_deadline` | one request used up `server.remote_request_timeout_s` on a remote store; the body has `host`, `limit_name` and `limit_s` |

```console
$ curl -s -w "\nHTTP %{http_code}\n" "http://127.0.0.1:8812/api/v1/data/layer/kompot_de_Young_to_Old_fold_change?dataset_path=$DS"
{"error":"Response too large: 8090 x 16285 = 131745650 elements requested from layer/kompot_de_Young_to_Old_fold_change; the limit is 10000000 (max_response_elements). Request one row or column, or fewer of them.","limit":10000000,"reason":"response_too_large","requested":131745650,"shape":[8090,16285]}
HTTP 413

$ curl -s -w "\nHTTP %{http_code}\n" "http://127.0.0.1:8812/api/v1/data/X?dataset_path=$DS&rows=&cols=1"
{"error":"Indices must be comma-separated non-negative integers, got ''","reason":"bad_indices"}
HTTP 400

$ curl -s -w "\nHTTP %{http_code}\n" "http://127.0.0.1:8812/api/v1/data/obs?dataset_path=/nope/nothing.zarr"
{"error":"Dataset not found: /nope/nothing.zarr","exception":"FileNotFoundError","reason":"not_found"}
HTTP 404

$ curl -s -w "\nHTTP %{http_code}\n" "http://127.0.0.1:8812/api/v1/data/layer/nope?dataset_path=$DS&cols=1"
{"error":"No layers key 'nope' in this dataset.","reason":"key_not_found"}
HTTP 404

$ curl -s -w "\nHTTP %{http_code}\n" "http://127.0.0.1:8812/api/v1/data/obsp/DM_Kernel?dataset_path=$DS&rows=8090"
{"error":"rows index 8090 is out of range: this axis has 8090 entries (0-8089).","reason":"index_out_of_range"}
HTTP 400
```

## Limits

| Setting or parameter | Default | Checked against | Error |
|---|---|---|---|
| `server.max_response_elements` | 10,000,000 | rows × cols of the slice, from metadata, before reading | `413 response_too_large` |
| `server.max_pairwise_response_elements` | 2,000,000 | rows × cols of a multi-row `obsp`/`varp` slice (one row always allowed), from metadata, before reading | `413 response_too_large` |
| `server.max_read_mb` | 5% of RAM (256 MB to 4 GB) | memory an `obsp`/`varp` read, or a `uns` member read whole, would hold, from shape, dtype and stored sizes, before reading (`/data/obsp`, `/data/varp`, `/data/by_path`, `/data/paginated`, `/data/statistics`) | `413 read_too_large` |
| `server.read_budget_mb` | 2 × `max_read_mb` | pairwise reads in flight in one worker, each by its estimate; waits `server.read_wait_s` (5 s) | `503 read_busy` |
| `server.name_search_max_regex_chars`, `server.name_search_timeout_s` | 200 characters, 10 s | a regex name search (`/data/names?mode=regex`): the pattern, then the scan | `400 regex_too_long`, `400 regex_too_complex`; after the time limit a `200` with `partial: true` and `timed_out: true` |
| `server.dataset_scan_max_entries` | 200,000 | directory entries read by `GET /core/datasets` and the store count in `GET /status` | `200` with `truncated: true` |
| `server.max_request_mb` | 64 | the request body (`POST /sessions/save`, `/sessions/import`, `/login`), from `Content-Length` and while reading; the two compute routes (`POST /data/gene_score`, `/data/cell_groups`) also keep their own bound of 16 MB | `413 request_too_large` |
| `server.max_sessions_per_user`, `server.max_sessions`, `server.max_sessions_mb` | 500, 5,000, 256 MB | panel sets of the user, of the server, and their total size, when one is saved, duplicated or imported | `409 session_quota_user`, `409 session_quota_total` |
| `server.dataset_folder_max_entries`, `dataset_search_max_depth`, `dataset_search_max_entries` | 500, 6, 20,000 (and 3 s) | the dataset browser's folder listing (`GET /datasets/folder`) and search (`GET /datasets/search`) | `200` with `more` / `truncated: true`; `400` `bad_counts`, `regex_too_long`, `regex_too_complex`, `invalid_regex`, `query_too_long` |
| `server.dataset_details_check_budget_s` | 1.5 s | the store check inside `GET /datasets/details` | `200` with `store_check.budget_reached: true` |
| `server.text_index_workers`, `text_index_store_timeout_s`, `text_index_max_stores`, `text_index_readme_kb`, `text_index_max_mb` | 2, 15 s, 20,000, 64 KB, 64 MB | the crawl behind `GET /datasets/text-search`: one at a time on the server, bounded in threads, time per store, stores, and index size | `index.complete: false` (and `capped: true`); a store that timed out is left out of the search until it is read again |
| `server.text_index_ttl_s` | 1800 s | how often the server reads the datasets again for changes | the index is up to that old |
| `POST /datasets/lookup` paths | 200 | the paths in the body | `400 cap_exceeded` |
| `max_cells=` / `max_genes=` query parameters | none | number of requested cell / gene indices | `400 cap_exceeded` |
| groups for subset balancing | 10,000 | a column's categories (metadata) | `400 too_many_categories` |

A request whose browser has closed its connection is not answered (the server stops at its next checkpoint, with an
empty `499` nobody reads) for `GET /data/...`, a dataset's `info` and `uns`, and the dataset browser's reads: `GET /datasets`,
`/datasets/folder`, `/datasets/details`, `/datasets/search`, `GET /dataset/panel-sets`, `/load` and `/write-check`, and
`POST /datasets/lookup`. A store already being read when the browser leaves is read to the end and kept for the next request.
`server.abandon_on_disconnect: false` turns this off.

One full row or one full column always passes the size guard, at any dataset size: that is the
unit every view asks for. `max_cells=` and `max_genes=` are the client's own guard against
asking for more than it can draw (the web client sends its `ui.defaults.max_cells` /
`max_genes`); they are not a server limit, and a request without them is not capped.
