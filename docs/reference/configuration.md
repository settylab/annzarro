# Configuration

AnnZarro reads one merged configuration made of layers. Later layers win, key by key, so a file
only needs the keys it changes.

| # | Layer | Where |
|---|---|---|
| 1 | Built-in defaults | `base.yaml`, then `production.yaml` (or `development.yaml` with `--development`), inside the installed package |
| 2 | System file | `/etc/annzarro/config.yaml` |
| 3 | User file | `~/.config/annzarro/config.yaml` (`$XDG_CONFIG_HOME` honoured) |
| 4 | Project file (deprecated) | `./config.yaml` in the directory the command runs from. Still read in 0.9.1, with a warning naming the file (the warning says it stops working in 0.8, a release that has passed; no later removal is scheduled yet). Do not rely on it: name the file with `--config` or `ANNZARRO_CONFIG` instead. |
| 5 | Named file | `--config FILE`, or else the file named by `ANNZARRO_CONFIG` (read by every `annzarro` command and by the gunicorn entry point); must exist |
| 6 | Environment | `ANNZARRO_<SECTION>_<KEY>` |
| 7 | Command line | The override flags: `--host`, `--port`, `--data-dir`, `--state-dir`, `--allow-dataset-writes`, `--no-dataset-refresh`, `--auth-disabled` ({ref}`override flags <cli-override-flags>`) |

Files may be YAML (`.yaml`, `.yml`) or JSON. After merging, a few values are derived (default
paths, login on a network address) and the result is validated: `server.host`, `server.port`
(an integer 1 to 65535) and `server.data_dir` must be set, and a duplicated top-level key in a
YAML file is an error.

See exactly what a server will run with, and where each value came from:

```bash
annzarro config show --config site.yaml            # what `annzarro start --config site.yaml` uses
annzarro config show --host 0.0.0.0 --format json  # same, as JSON, for a network address
```

The output starts with every layer and whether it was loaded, not found or ignored, and ends
with each value that does not come from the built-in defaults:

```text
# Values not taken from the built-in defaults, and where they came from:
#   auth.enabled     <- derived:non-loopback host
#   auth.user_file   <- derived:user state dir
#   server.host      <- cli:--host
#   server.log_file  <- derived:user state dir
```

## `server`

Defaults are those of `annzarro start` and gunicorn (the `production` layer over `base.yaml`).
Keys marked * are not in the built-in files; set them in your own file.

| Key | Default | Meaning |
|---|---|---|
| `host` | `127.0.0.1` | Bind address for `annzarro start`. Any other value than `127.0.0.1`, `localhost`, `::1` makes the server shared and turns login on. Also the bind address of the bundled gunicorn configuration (`-b` on the gunicorn command line overrides it). |
| `port` | `8000` | Port for `annzarro start` and the bundled gunicorn configuration. |
| `url_prefix` | `""` | Path the app is served under behind a reverse proxy, e.g. `/explore`; empty means the root. A value that is not a plain path (`..`, `//`, `?`, `#`, spaces, a URL) stops the server at startup. Env `ANNZARRO_SERVER_URL_PREFIX`. See {doc}`../deployment/lab-server`. |
| `workers` * | 2 x CPUs + 1, at most 4 | gunicorn worker processes, read by `annzarro.server.gunicorn_config`. Each has its own cache. |
| `threads` * | 4 per gunicorn worker; 32 for `annzarro start` | Threads per gunicorn worker. The bundled configuration uses the `gthread` worker class, so a slow request does not hold a whole worker; the server answers `workers x threads` requests at once. `annzarro start` serves with 32 request threads unless this is set (env `ANNZARRO_SERVER_THREADS`). |
| `data_dir` | `~/annzarro-data` | Data directory: the datasets offered in the dataset browser (stores at its top level and in its `datasets/` subdirectory). A configured relative path is taken from the working directory. `~` is expanded in a configuration file and on the command line, but not in an environment variable (`ANNZARRO_SERVER_DATA_DIR`): give an absolute path there. |
| `state_dir` | `~/.annzarro` | Where annzarro writes: the log, PID file, default users file and login key, admin state, `freshness/` and `fingerprints/`. Also `--state-dir` and `ANNZARRO_SERVER_STATE_DIR`; `ANNZARRO_HOME` is the older name for the same thing (both set to different folders stops the server at startup). Keep it outside the data roots (`data_dir`, `allowed_dirs`, `admin_data_roots`); inside one, the server still starts but logs a warning naming the key, shows it on the admin Health page and in `annzarro paths`, and leaves the folder out of dataset listings (`--data-dir ~` with the default state directory is such a case). Give each server on a host its own. `annzarro paths` prints the result. |
| `cache_dir` | `<state_dir>/cache` | Disposable caches. Safe to delete and to leave out of backups. Same data-root warning as `state_dir`; env `ANNZARRO_SERVER_CACHE_DIR`. |
| `panel_sets_dir` | `<state_dir>/panel-sets` | Where panel sets are kept. Same data-root warning; env `ANNZARRO_SERVER_PANEL_SETS_DIR`. While it is unset and panel sets still sit in `<data_dir>/sessions` (an older install) with none in the new folder, that folder keeps being used and is reported as legacy at start-up, on the admin Health page and by `annzarro paths`; `annzarro panel-sets migrate` copies them. Setting the key ends the legacy mode; the server then warns while `<data_dir>/sessions` still holds panel sets. See {ref}`panel-sets-location`. |
| `allowed_dirs` * | none | Extra directory trees a shared server may open, e.g. targets of symlinks in `data_dir`. Every store under them can be opened by path. |
| `allowed_hosts` * | none | Further names a server without sign-in answers to in the `Host` header, when it is shared (`hosted`, a network `host`, gunicorn): a name a proxy gives it, e.g. `["atlas.example.org"]` (a port is ignored). Without sign-in, a request for any other name is refused with `403 unknown_host`, so that a web page which points its own name at this machine reads nothing. Answered without listing: `localhost`, any name ending in `.localhost`, any IP address, and on a shared server the machine's own names, `host` and `agent.public_url`'s host. A server that is not shared answers the first three only and looks at the `Host` header as it arrived, not at `X-Forwarded-Host`; behind a proxy that passes its public name on, set `hosted: true`. With sign-in on, the setting does nothing. Env `ANNZARRO_SERVER_ALLOWED_HOSTS` (comma-separated). |
| `arbitrary_paths` | `admins` | Who may open a dataset path outside `data_dir` and `allowed_dirs` (after symlinks and `..` are resolved). `admins`: admins of a shared server with login, so an admin login can read any file the server process can (each such open is logged with the admin's name), and the one user of a local server (loopback, no login: a laptop, the desktop app); other users never. `local-only`: only that local user; on a shared server nobody, admins included. `none`: nobody, local servers included. Any other value stops the server at startup. Env `ANNZARRO_SERVER_ARBITRARY_PATHS`. |
| `follow_h5ad_external_files` | `false` | Whether an `.h5ad` file that holds external links, virtual datasets (built from other files, or from itself) or external storage is read, its links followed. `false`: such a file is refused before any data is read and none of the files it names is opened, with a message that names this setting and not what the file links to (only a link that leads straight into AnnZarro's own files is told apart, and is refused as such; a file whose link names cannot be read is refused with "cannot tell where this file's links lead", whatever this setting is); a plain `.h5ad` opens as always. `true`: the links are followed and what they lead to is judged as always (AnnZarro's own files stay refused, and with `follow_symlinks_outside` off, so does anything outside the data directories). Independent of `follow_symlinks_outside`. The setting is the server's: the command-line tools (for example `annzarro export`, `annzarro panel-sets check`, `annzarro store describe`) read a file you name as before. Restart to change. |
| `follow_symlinks_outside` | `true` | Whether links (symlinks) in the data directories, inside stores too, are followed wherever they point (the default: datasets are often provided as links). Anyone who can write into a data directory can then make the server read any file its account can read, so run it under an account with the least permissions it needs. AnnZarro's own files (state, cache and configuration) are never read as dataset content, whatever this is set to. `false`: every local read for a dataset (store, metadata, chunks, `.h5ad` file and the files it links to) must resolve inside `data_dir`, `allowed_dirs` or an admin-added directory, else it is refused, and a dataset that is itself a link to a place outside them is refused too. Restart to change. {doc}`../deployment/authentication` |
| `hosted` * | unset | `true` forces shared-server behaviour (path confinement, remote policy, compression, exposure warning) whatever the host; `false` forces local behaviour. Unset: decided by login and host. The gunicorn entry point sets `true` unless you set `false`. |
| `proxy_count` | `0` | Number of reverse proxies whose `X-Forwarded-For/-Proto/-Host` headers are trusted. Set `1` behind nginx or Apache; never more than the proxies you run, or clients can forge their address. Any value above 0 also counts as "shared" for the remote-store policy `auto`. The admin interface needs it behind a proxy that terminates TLS or rewrites `Host`: it accepts a change only from an `Origin` equal to the address the server believes it has ({doc}`../deployment/admin`). |
| `debug` | `false` | Flask debug mode (reloader and interactive debugger); `annzarro start` then serves through Flask's development server instead of waitress. `true` only in the `development` layer; never on a reachable server. |
| `static_dir` | `null` | Directory the web client's static files are served from. `null` serves the files packaged with AnnZarro; leave it unset. |
| `log_file` | `~/.annzarro/logs/annzarro_server.log` | Server log. Relative paths are taken from the working directory. |
| `log_level` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`. |
| `log_format` | `text` | `text`, or `json` for one JSON object per line on standard error (time, level, logger, message, request id, method, route group, status, duration), with one access line per request that carries no client address or path. The log file stays text. Env `ANNZARRO_SERVER_LOG_FORMAT`. See {doc}`../deployment/monitoring`. |
| `metrics_enabled` | `false` | `true` serves Prometheus metrics at `/metrics`: requests and latency by route group, requests in flight, response bytes, the dataset caches, memory. Env `ANNZARRO_SERVER_METRICS_ENABLED`. See {doc}`../deployment/monitoring`. |
| `update_check` | `true` | `true` lets the admin Server health page ask PyPI whether a newer AnnZarro is out: one plain GET to `https://pypi.org/pypi/annzarro/json`, made only when an admin opens the page and then at most once in six hours per server process, with nothing about the server sent. `false` never asks (for offline or locked-down servers); the page then shows only the running version. The desktop app never asks (it has its own updater). Env `ANNZARRO_SERVER_UPDATE_CHECK`. |
| `idle_stop_min` | `0` | Minutes without a request after which `annzarro start` stops the server; `0` never stops it. A request to `/api/v1/health` does not count. Flag `--idle-stop MINUTES`, env `ANNZARRO_SERVER_IDLE_STOP_MIN`. Read at start. `annzarro panel-sets open --start` starts its one-dataset server with 120; leave it at 0 on a server that people expect to be there. |
| `abandon_on_disconnect` | `true` | `true` stops a data read (`/api/v1/data/...`), a dataset listing, lookup, details or panel-set read when the browser that asked has closed its connection, which it does whenever a newer choice of axis, colour or dataset replaces the request: the server then skips the rest of the read, the encoding and the compression, and a request that waited in the queue meanwhile is not started. Detected under waitress (`annzarro start`) and under gunicorn and werkzeug without TLS; behind a reverse proxy only if the proxy closes its upstream connection when the browser leaves (nginx does by default, not with `proxy_ignore_client_abort on`). A client that is still connected is never cut off. `false` reads every request to the end, as before. Env `ANNZARRO_SERVER_ABANDON_ON_DISCONNECT`. |
| `metrics_allow` | loopback | Addresses or networks (`10.0.0.0/8`) that may read `/metrics`; anybody else gets the reply of a URL that does not exist. A request through a reverse proxy is refused unless `proxy_count` trusts it. A list in YAML; in the environment (`ANNZARRO_SERVER_METRICS_ALLOW`) comma separated. |
| `max_response_elements` | `10000000` | Largest reply in array elements; larger slices are refused with `413 {"reason": "response_too_large"}` before anything is read. One full row or column is always allowed. |
| `max_pairwise_response_elements` | `2000000` | Largest multi-row `obsp`/`varp` reply in elements; the lower of this and `max_response_elements` applies, with the same `413`. One row is always allowed. A pairwise row is as wide as the dataset, so on a 1.3M-cell matrix 7 rows fit under 10M elements, and their JSON reply held about 2 GB in the server. |
| `cross_origin_isolation` | `off` | `off`, `on` or `auto`: send `Cross-Origin-Opener-Policy: same-origin` and `Cross-Origin-Embedder-Policy: require-corp`. A page served with them is cross-origin isolated, and Chromium then lets it measure its own memory (`performance.measureUserAgentSpecificMemory`), so the browser memory guard (`ui.memory`) works from measured rather than estimated numbers. AnnZarro serves all its scripts and fonts itself and logs in by redirect, so the headers do not break it as a page of its own; an isolated page cannot be shown in a frame of another site, so `auto` leaves them off for requests the browser makes for a frame (`Sec-Fetch-Dest: iframe`). Off by default until tested behind your proxy and login; quote the value in YAML (`"off"`). |
| `compress_responses` * | `auto` | gzip (level 1) for JSON replies: `auto` on a shared server only, or `true` / `false`. Set `false` if the proxy compresses already. |
| `cache_enabled` | `true` | Server-side cache of dataset metadata and read results. |
| `cache_memory_mb` | `4000` | Memory bound of that cache, per process (per gunicorn worker). `base.yaml` alone: 1000. |
| `cache_dataset_limit` | `20` | Datasets kept open in the cache. |
| `max_read_mb` | auto | The most memory one read of an `obsp` or `varp` matrix may hold, in MB; a bigger request is refused with `413 read_too_large`. Unset: 5% of the machine's RAM, between 256 MB and 4 GB. The estimate is made from the store's metadata before any chunk is read: a dense matrix costs rows x columns x itemsize of what the request returns (`cols` only filters the rows asked for) plus the chunks being decompressed (up to 10 at a time, each whole: one row of an array chunked (1000, n) decompresses 1000 x n values, 4.8 GB at 1.2 million cells, so a refusal names the chunk shape and suggests rewriting with smaller chunks); a sparse one costs its stored `data`, `indices` and `indptr` as loaded (a CSR row selection loads that share) plus the dense block returned. A request over it is refused with `413 {"reason": "read_too_large"}` naming the element, its shape and the estimated size. It applies to every user, admins included, and no request parameter changes it. A dense *n* x *n* `obsp` is 120 GB at 175,000 cells; one row of it stays small. Pairwise matrices are read by rows only (`rows_required`, at most 1000 rows per request). A `uns` member is sized the same way before it is read whole (`/data/uns/<key>`): about 100 bytes per value, 160 per string, since the reply is built as Python lists; a matrix stored in `uns` is refused over the limit, and read by a smaller member (`uns/key/member`) instead. |
| `max_names_json_mb` | `2048` | MB a reply of every cell or gene name may hold when it is built whole, estimated at 170 bytes a name from the axis length before any name is read (2048 is about 12 million names); over it the request is a `413 {"reason": "read_too_large", "limit_name": "max_names_json_mb"}`. A zarr store is not limited: it streams its names a chunk at a time, and so does a cell subset of more than 250,000 cells (a smaller one is read whole). The limit applies to h5ad files and to an index stored as a categorical or nullable group. `0` removes it. |
| `names_stream_max_concurrent` | `2` | Streams of every cell or gene name one worker sends at once. A stream holds a server thread until its client has read the reply, and a client that stops reading holds it until it hangs up, so the number is capped; one more is answered `503 {"reason": "read_busy"}` with `Retry-After` before any byte is sent. `0` removes the cap. A stream does not use the `obsp`/`varp` read budget. |
| `names_stream_slot_above` | `1000000` | Only lists of more names than this count against `names_stream_max_concurrent`; shorter ones (opening a dataset reads one per axis) stream without a slot, so slow readers of a huge list cannot make every dataset open a 503. |
| `read_budget_mb` | auto | How much all the pairwise reads of one worker may hold together; a read that does not fit waits, then gets `503 read_busy`. In detail: it is counted in MB, each read charged its `max_read_mb` estimate. Unset: twice `max_read_mb`. A read that does not fit waits up to `read_wait_s` seconds (default 5) for others to finish, then is answered `503 {"reason": "read_busy"}` with a `Retry-After` header; the web client retries once after it. A single read over `max_read_mb` is already a 413, so the budget cannot deadlock. Each gunicorn worker has its own budget. |
| `read_wait_s` | `5` | Seconds a pairwise read waits for `read_budget_mb` before the 503. |
| `name_index_max_mb` | auto | Memory the name-search indices (the header's Focused Cell and Focused Gene typeahead) may hold together, per worker process, in MB. Unset: 15% of the machine's RAM, between 512 MB and 16 GB. The index of a dataset costs about 30 bytes per cell name (30 GB for a billion cells); one that would not fit is not built. Its names are scanned instead, a zarr chunk at a time with no index in memory, and `GET /api/v1/data/names` says so: `partial: true` and a `note` when the scan stopped before the end (an exact match is found, or `name_search_scan_names` names were read), `GET /data/names/status` answers `streaming`, and the Focused Cell box searches only the cells shown. Least recently used indices are dropped to stay within the budget. |
| `name_search_scan_names` | `100000000` | Names a scanning name search reads at most before it answers with what it has (about 7 s at this size). |
| `name_search_max_regex_chars` | `200` | Longest regular expression a name search (`mode=regex`) runs, in characters; a longer one is refused with `400 {"reason": "regex_too_long"}`. A pattern that repeats a repeat or branches inside one (`(a+)+`) or has more than four open-ended repeats is refused with `400 regex_too_complex` as a cheap first filter. Every match also runs under `name_search_timeout_s` with the `regex` package, which stops inside a match, so a pattern the filter misses cannot hold a worker. See {doc}`../deployment/resource-limits`. |
| `name_search_timeout_s` | `10` | Seconds a regex name search scans before it answers with the matches found so far (`partial: true`, `timed_out: true`, with a `note`). `0` turns the limit off. |
| `read_user_share_percent` | `50` | On a shared server (login on, or a network address) the percentage of `read_budget_mb` one user may hold of the pairwise reads in flight, so one user's reads cannot make everyone else's `503 read_busy`, and of the `subset_budget_mb` while another user waits for it. With login off the unit is the client address (the proxy's address, unless `proxy_count` is set; an IPv6 /64 is one address). Never below one `max_read_mb` read or one subset. `0` = no share (any user may hold the whole budgets). See {doc}`../deployment/resource-limits`. |
| `subset_budget_mb` | auto | How much memory the cell subsets of one worker may compute at once, in MB (unset: 15% of the machine's RAM per worker); a subset that does not fit waits, then gets `503 read_busy`. In detail: each subset (`GET /api/v1/data/subset`, a pass over a column of every cell) is charged 55 bytes per cell of its dataset, a figure measured on the 95.6-million-cell store for the worst way a column is read (a Python list: 5 GB for one subset, 30 GB for six at once). A numeric filter on a numeric column holds about 19 bytes per cell (six at once: 10.8 GB), so the charge is conservative for it. Unset: 15% of the machine's RAM per worker, which is two or three filters of that dataset and about a hundred of a 1-million-cell one. A subset waits `subset_wait_s` for the budget, then `503 read_busy` with `Retry-After`. One larger than the whole budget is not refused: it runs alone, when nothing else is held, and the log says so. Sharing between users follows `read_user_share_percent`. Not applied to a server only one person uses. |
| `subset_wait_s` | `30` | Seconds a subset waits for `subset_budget_mb` before the `503`. Waiting holds one of the worker's threads, so keep it near the time one subset takes (3.6 s for a numeric filter at 95.6 million cells). |
| `compute_budget_mb` | `4608` | Memory the compute jobs of one worker process (gene scores and cell groupings, with the reads behind them) may hold at once, in MB. Each job is charged its estimate; one that does not fit waits for the others, after the group code cache has been emptied. 4.5 GB a worker is 18 GB for the 4 workers a server may run, at 100 million cells; a lower value is valid down to the largest single job, and jobs then wait for each other instead of running side by side. |
| `group_code_cache_mb` | `512` | Memory one worker keeps of group codes (one small integer per cell for each grouping it resolved), so a plot coloured or counted by a grouping does not read its data again while the grouping is unchanged. It is part of `compute_budget_mb` and is the first thing given back when a job needs room. |
| `max_requests` | `20000` | gunicorn only: requests a worker serves before it is replaced. Memory that crept is returned and the worker's caches start empty (a 95-million-cell name index is rebuilt on its first search, about 30 s). `0` = never. |
| `max_requests_jitter` | `2000` | gunicorn only: each worker's limit is `max_requests` plus a random number up to this, so workers do not restart together. |
| `limit_request_line`, `limit_request_fields`, `limit_request_field_size` | `0`, `100`, `8190` | gunicorn only: longest request line (0 = unlimited) and header field in bytes, and most header fields; a longer field is answered `400` by gunicorn. The line is unlimited because the web client sends the cells or genes it asks for in the URL (2,000 genes are about 12 KB, over the 4,094 gunicorn allows by default and the 8,190 it allows at most); the reverse proxy bounds it. |
| `max_request_mb` | `64` | Largest request body, in MB. Panel sets (saved, imported) are the only uploads; the two compute routes take JSON bodies of their own, up to 16 MB, whatever this is. A larger body is refused with `413 {"reason": "request_too_large"}` before it is read. `0` turns the limit off. |
| `max_sessions_per_user` | `500` | Panel sets one user may keep (the owner is whoever first saved it; with login off every set is one user's). Saving, duplicating or importing a new set past it is refused with `409 {"reason": "session_quota_user"}`; overwriting a set you have is not. `0` turns it off. |
| `max_sessions` | `5000` | Panel sets the whole server keeps (files in the panel-sets directory); past it `409 session_quota_total`. `0` turns it off. |
| `max_sessions_mb` | `256` | MB all panel sets may take together, counted with the one being written; past it `409 session_quota_total`. `0` turns it off. |
| `dataset_folder_max_entries` | `500` | Entries (folders and stores) one request of the dataset browser's folder listing (`GET /api/v1/datasets/folder`) returns, and the most matches its subfolder search returns; a larger folder is read in pages ("show more"), and only the page is opened. |
| `listing_probe_threads` | `8` | Datasets a folder listing opens at a time: the stores of a page, and the names of a folder, are read in parallel. `1` reads them one after another, as before. On a slow or network file system raise `threads` along with it. |
| `dataset_search_max_depth` | `6` | Folders deep the dataset browser's search of the data directory (`GET /api/v1/datasets/search`) goes. |
| `dataset_search_max_entries` | `20000` | Entries that search looks at before it stops and answers `"truncated": true`. It also stops after 3 s (not a setting). With `mode=regex` the pattern goes through the same guard as the name search (`name_search_max_regex_chars`, `regex_too_complex`). |
| `dataset_details_check_budget_s` | `1.5` | Seconds the dataset browser's details request (`GET /api/v1/datasets/details`) spends on the store check of one zarr store. When it runs out the request answers with the findings so far and `budget_reached: true`. `0` turns the check off there (the command `annzarro store check` is not affected). |
| `text_index_enabled` | `true` | Whether the description search (`GET /api/v1/datasets/text-search`) is on and the server builds and keeps fresh the index it reads. It is the config layer of the policy key `datasets.text-search.enabled` ({doc}`../deployment/admin`): `false` here turns it off for everyone and stops the crawl. |
| `text_index_workers` | `2` | Threads the index crawl reads stores with. Only one crawl runs at a time on the server (the desktop app is one server for one user, and the defaults suit it). The reads are Python code, so every thread takes CPU from the worker that runs the crawl: measured on 20,000 stores, opening a dataset in that worker took 34 ms without a crawl, 62 ms with 2 threads and 115 ms with 4. Raise it on a slow network file system, where threads mostly wait. |
| `text_index_store_timeout_s` | `15` | Seconds the crawl waits for one store before it goes on to the next with a spare thread; the store's answer is still kept if it comes before the crawl ends, otherwise it is marked timed out and left out of the search until it is read again. |
| `text_index_max_stores` | `20000` | Stores one crawl covers; the rest are not searched (`index.capped`). |
| `text_index_readme_kb` | `64` | Kilobytes of each README the index keeps. |
| `text_index_max_mb` | `64` | Megabytes of text the index may hold; each worker holds it in memory. Past it READMEs are dropped from the largest down (`capped: true`). |
| `text_index_ttl_s` | `1800` | Seconds after which the server reads the datasets again for changes and refreshes the description index; it also continues a crawl that stopped partway. A dataset that has not changed costs a few `stat` calls. An administrator can rebuild at once on the Server health page. |
| `lock_timeout_s` | `10` | Seconds a request waits for the lock on the users file (every login writes it), the admin state or the panel sets before it answers `503 busy` with `Retry-After`. |
| `admin_data_roots` | `[]` | Directories inside which an admin may add data directories in the browser ({doc}`../deployment/admin`). Empty: adding is off and the list is read-only. Keep them writable by trusted accounts only. |
| `admin_reauth_minutes` | `30` | Minutes the admin's password entry lets them change things in the admin interface. `0`: never asked. |
| `admin_rate_per_minute` | `30` | Admin changes per minute per admin and gunicorn worker; reads get eight times as many. Over it `429 admin_rate_limited`. At least 1. |
| `admin_audit_max_mb` | `50` | Size at which the audit log (`annzarro_admin/audit.jsonl` beside the users file) rotates; five rotations are kept. `0`: never. |
| `dataset_scan_max_entries` | `200000` | Directory entries the legacy dataset listing (`GET /api/v1/core/datasets`), a directory listing (`GET /api/v1/directories/list`) and the store count in `GET /api/v1/status` read before they stop. A store's own chunk files are never walked (a 95-million-cell store has hundreds of thousands). A listing then answers `"truncated": true` with a `note`; `/status` says `zarr_file_count_truncated`. `/status` reuses its count for 30 s. |
| `refresh_min_interval_s` | `10` | The shortest time between two walks of a dataset's files by Refresh dataset, in all workers together; a sooner refresh is scheduled for the end of the interval, not refused. In detail: `POST /api/v1/data/refresh` (open to every user unless `dataset_refresh` narrows it) walks a dataset's files at most this often, in all workers together. A refresh sooner does not wait in the server: it schedules one walk for the end of the interval, shared by everyone, and answers at once `status: "scheduled"`; the browser asks again after `retry_after_s` with `after=`, and gets that walk's result. A refresh is never answered by a walk older than itself. Each walk stops after 3 s: a store with more files than that (the 95.6M-cell Tahoe store) answers `status: "partial"`; every walk starts a new generation, so that store's in-place chunk writes are served after a refresh too, at the cost of one cold read of what is asked next. A refresh is therefore also the limit on how often one user can make every user's cached reads of a dataset new. |
| `remote_stores` | `auto` | `auto`, `allow` or `deny` for `s3://`, `gs://`, `gcs://`, `http(s)://` stores (no other scheme is remote); see {doc}`../deployment/authentication`. An admin can narrow this in the browser (Admin > Data sources > Remote datasets); the file is the upper limit ({ref}`admin-remote-datasets`). |
| `remote_allowlist` | `[]` | URL prefixes remote stores must start with, e.g. `["s3://lab-bucket/atlases/"]`. An admin can narrow the list, not add to it. |
| `remote_credentials` | `anonymous` | `anonymous` (unsigned requests) or `environment` (the AWS and Google standard credential chains of the server account). |
| `remote_connect_timeout_s` | `10` | Seconds to establish a connection to a remote store. |
| `remote_read_timeout_s` | `30` | Seconds to wait between bytes before the request fails with 504. |
| `remote_request_timeout_s` | auto | Seconds one request may spend on remote reads in total, however many chunks. The two timeouts above bound a single wait, so a host that sends a byte every 29 s never trips them; this one does. When it runs out the connection is closed and the request is answered `504 {"reason": "remote_deadline"}`, naming the host and the limit. Unset: `120` on a hosted server (the `proxy_read_timeout` the deployment guide recommends), `600` on a single-user one, so a dead host cannot hang the desktop forever. `0` turns it off. Each request has its own deadline; the background fingerprint of a remote store gets ten times it. Env: `ANNZARRO_REMOTE_REQUEST_TIMEOUT`. |
| `remote_chunk_cache_mb` | `256` | Raw-bytes LRU per open remote store (zarr 3 only); `0` turns it off. |
| `https_enabled`, `cert_file`, `key_file` | `false`, `null`, `null` | TLS in `annzarro start` itself, which then serves through Flask's development server instead of waitress, and in the bundled gunicorn configuration. Both `cert_file` and `key_file` are required when `https_enabled` is true. Use a reverse proxy instead ({doc}`../deployment/lab-server`). |
| `cors_enabled`, `cors_origins` | `false`, `*` | Cross-origin access to `/api/*` from the listed origins. Off by default: no `Access-Control-Allow-Origin` header is sent. |
| `unified_server` | `true` | Historical; no effect. |
| `dataset_refresh` | `all` | `all`, `admins` (needs login) or `off`: who has the **Refresh dataset** button and may refresh a dataset from disk ({ref}`admin-dataset-refresh`). `off` hides it for administrators too. A value set here is a ceiling the admin page can narrow. `--no-dataset-refresh` sets `off` for one run; the desktop app reads it from its configuration file. Quote `"off"` in YAML. Starting with `admins` and no login stops the server. |
| `dataset_panel_sets.write` | `off` (`all` in the desktop app) | `off`, `admins` (needs login) or `all`: who may save and delete panel sets stored inside a dataset (`uns/annzarro/panel_sets`, {ref}`in-dataset-panel-sets`). It is the one write AnnZarro makes into a dataset, so the service account needs write permission on the stores when it is on. `--allow-dataset-writes` sets `all` for one run, without login; with login an admin sets it on the admin page ({ref}`dataset.panel_sets.write <policy-dataset-panel-sets-write>`). Quote `"off"` in YAML. Starting with `admins` and no login stops the server. |

Three settings of 0.7.2 are gone: `text_index_background` (the server always keeps the description index fresh; turn the search off with `text_index_enabled`), `text_index_crawl_timeout_s` (a crawl that runs long is continued) and `text_index_min_interval_s` (a search no longer starts a crawl). A configuration file that still sets one is accepted; the server and `annzarro config validate` warn that it is no longer used, and the value is ignored.

## `auth`

| Key | Default | Meaning |
|---|---|---|
| `enabled` | unset | Unset: off for `annzarro start` on a loopback host, on for a network host and for `annzarro serve` and gunicorn. `true` / `false` decides explicitly; `false` on a shared server logs a `SECURITY` warning. |
| `user_file` | `~/.annzarro/auth/users.json` | Users file. A source checkout that still has `config/auth/users.json` keeps using it. Relative paths are taken from the checkout root, or from `~/.annzarro` for an installed package. |
| `secret_key` | unset | Key that signs login cookies. Leave unset: a random key is generated once and kept as `annzarro_secret_key` (mode 0600) beside `user_file`. Placeholder values are ignored. |
| `session_timeout` | `28800` | Seconds without a request after which a login expires; `0` = never. |
| `cookie_secure` | `auto` | `Secure` flag on the login cookie. `auto`: when the request arrived over HTTPS, directly or per `X-Forwarded-Proto` from the `proxy_count` trusted proxies. `true` always (login over plain HTTP then fails, and so do agent connections over it), `false` never. |

## `branding`

Shown on the login page and as the app title.

| Key | Default | Meaning |
|---|---|---|
| `app_name` | `AnnZarro` | Title in the header and on the login page. |
| `project_description` | `Zarr-based AnnData Visualization Tool` | Line under the login form. HTML is allowed. |
| `admin_contact` | `null` | Whom a user who sees only some datasets is told to ask for access: the dataset browser says "Ask *admin_contact* for access." when a link or panel set names a dataset they cannot read. A name or an email address; nothing is said when empty. |
| `contact_info.lab_name`, `.lab_url`, `.email` | `null` | Contact block on the login page, shown only when set. |
| `contact_info.custom_html` | `null` | Extra HTML under the contact block. |

## `ui`

Defaults sent to the browser through `/api/v1/config`.

| Key | Default | Meaning |
|---|---|---|
| `enabled_panel_types` | `cell-plot`, `gene-plot`, `cell-table`, `gene-table`, `gene-set`, `gene-signature`, `cell-grouping`, `cell-gene`, `cell-count` | The panel types this server offers. A list of your own switches off every type it leaves out: it is not offered in "Create New Panel", on the Distribution buttons or in the "Make a ..." actions (**New signature...**, **New grouping...**), and a panel set or link that holds one opens a placeholder, "Disabled by the administrator", that keeps its settings. It is the default of `panel.<type>.enabled`; a value set for that key on the Settings page ({doc}`../deployment/admin`) decides instead. The list shipped with AnnZarro switches nothing off. A custom list must name `gene-signature`, `cell-grouping`, `cell-gene` and `cell-count` to offer the four panels new in 0.8.0. |
| `defaults.point_size`, `defaults.point_opacity` | `5`, `1.0` | Marker size and opacity for a few thousand points; with more points per plot area a panel's automatic values shrink from these (see Cell and gene plots). |
| `defaults.auto_opacity_level`, `defaults.auto_size_scale` | `0.2`, `1` | How opaque the automatic opacity draws crowded plots (0.02 to 2), and a multiplier of the automatic size curve (0.25 to 4, never above `point_size`). Also on the admin Settings page ({ref}`admin-plot-display`). |
| `defaults.color_scale` | `Portland` | Initial continuous colour scale. |
| `defaults.max_cells`, `defaults.max_genes` | `1000000` | Client-side limits on the number of cells and genes. |
| `defaults.taxonomy_id` | `9606` | NCBI taxonomy id for gene annotations (9606 human, 10090 mouse). |
| `defaults.offer_default_panel_set` | `true` | Offer a dataset's default panel set (stored in the dataset) when it opens (policy key `dataset.panel_sets.offer_default`, {ref}`dataset.panel_sets.offer_default <policy-dataset-panel-sets-offer-default>`). |
| `defaults.subset_threshold` | `200000` | A dataset with more cells than this opens on a reproducible cell subset; `0` means always. |
| `defaults.large_plot_points` | `1000000` | A Cell Plot with more points than this is drawn in large-plot mode: table filters and extra hover columns are off (see {doc}`../user-guide/subsets`). |
| `defaults.three_d_max_points` | `100000000` | A 3D Cell Plot above this many cells is drawn only when the user asks for it. `0` means every 3D plot above `large_plot_points` asks. |
| `defaults.normal_plot_max_points` | `5000000` | A Cell Plot set to **Normal plot** is drawn as a normal plot up to this many cells; above it the plot is drawn in large-plot mode. `0` turns the choice off. |
| `defaults.confirm_links` | `ask` | A link opened from the address bar that carries a view (`#view=`) shows what it would load (dataset, panels, cells, and an estimate when it is large) and asks first; the visitor can tick "Don't ask again in this browser", which is kept in that browser and undone from **Open link…**. `"off"` (in quotes in YAML, which reads a bare `off` as false; both switch it off) skips the question for an ordinary link, for a demo or tutorial site whose visitors are all new. A heavy link (more cells than `defaults.subset_threshold` and large-plot mode or a browser-memory warning) asks whatever this says. A reload, Back, a link without a view and **Open link…** are not asked about this way. See {ref}`open-link-in-app`. |
| `defaults.layout_motion` | `auto` | How panels move when one closes or splits. `auto` uses the browser's view transitions where it has them (each panel morphs from its old box to its new one, and the plots are redrawn at their new size before the motion ends) and the basic ease otherwise; `view-transitions` forces them, with the basic ease where the browser lacks them; `basic` is the page's own ease. A reduced-motion setting overrides all three. `?layout_motion=basic` (or `=view-transitions`) on the address chooses for one page load and is not stored. |
| `defaults.names_on_demand_above` | `5000000` | A dataset with more cells than this does not download the names of the cells it shows, whatever the subset: hover, click, the focused cell and a table's page ask the server for the names they show, and sorting or searching a table on the names loads them all once. See {ref}`names-on-demand`. |
| `paste_focus.enabled`, `paste_focus.rules` | `true`, one rule | Paste to focus: Ctrl+V or Cmd+V outside a text box sets the focused cell or gene from the clipboard text, by the rules (`pattern` with the named groups `cell`, `gene`, `dataset`; `dataset_match`; `enabled`). They are the config layer of the policy keys `ui.paste_focus.enabled` and `ui.paste_focus.rules`. See {ref}`admin-paste-focus`. |
| `defaults.prefetch_next_part` | `auto` | After a part is shown, read the next part's cells and embedding coordinates in the background, at low priority, so stepping forward waits for little. `auto`: on a single-user server (the laptop, the desktop app) only; `true` or `false` force it. |
| `defaults.subset_size`, `defaults.subset_seed` | `100000`, `0` | Cells in that default subset, and its seed. See {doc}`../design/subsetting`. |
| `memory.enforce` | `block` | Browser memory guard: what happens when an action would not fit in the browser tab's memory. `block` disables it and says why, `warn` says so and lets it run, `off` never interferes. See [Browser memory](#browser-memory-uimemory). |
| `memory.heap_gb` | `null` | JavaScript memory the tab may use, in GB. `null`: what the browser reports (Chrome: 4.4 GB on a 64-bit computer), 4.4 where it reports nothing. |
| `memory.total_gb` | `null` | Everything the tab may hold, JavaScript and typed arrays, in GB. `null`: for a browser on the server's computer (the desktop app, or a browser on localhost), that computer's memory less a quarter, at least 4 GB, for the system and the browser; for a browser on another computer, 16; at most half the device's memory on devices that report 4 GB or less. |
| `memory.buffers_gb` | `null` | Array buffers one tab may hold, all its plots together, in GB (large-plot mode keeps its points in them). `null`: the browser's own limit, 16.6 in Chrome, Edge and the desktop app; 15 in Safari on a computer with more than 16 GB, 7 below. |
| `memory.margin` | `0.2` | Predictions are multiplied by 1 + margin before they are compared. |
| `cache.max_entries`, `cache.max_size_mb` | `1000`, `1024` | Reserved for a browser-side data cache. They are sent to the browser with the other `ui` keys, but no client code reads them in 0.9.1: changing them has no effect. |
| `autosave.enabled` | `true` | Autosave of the current layout to the browser's local storage (session storage on a site with `site.storage.persistent_convenience: false`). |
| `autosave.interval_ms` | `10000` | How often the layout is autosaved, in ms; leaving the page saves at once. |
| `autosave.storage_key` | `annzarro_autosave` | The browser storage key of the autosave. |
| `autosave.session_name` | `Autosave` | The name of the autosaved session. |
| `autosave.auto_restore` | `reload` | When a page restores the autosave by itself: `reload` (a reload of the tab, Back or Forward; a new visit lists it first and waits for **Restore**), `always` (every visit) or `never`. `true` and `false` mean `always` and `never`. A session that did not finish loading (the tab ended, or a plot ran out of memory) is never restored by itself. See {ref}`last-sessions`. |
| `autosave.show_in_list` | `true` | List the last sessions (up to three) first, on the welcome screen and in Load Panel Set. |

(browser-memory-uimemory)=
### Browser memory (`ui.memory`)

**What it limits.** A browser closes a tab that runs out of memory, with everything on screen.
Before every action whose memory grows with the number of points (drawing a Cell Plot, opening or
duplicating one, applying a larger subset or every cell, a full-resolution image export, a
recolour, reading the hover labels of a column with more than 65,536 categories), the browser estimates what the action needs and compares it with what is left after
the panels already open. An action that does not fit is refused (`enforce: block`) with what it
needs, what is free and what helps; the user guide shows how it looks ({ref}`browser-memory`).

**What binds.** Chrome gives a tab's JavaScript heap 4.4 GB on a 64-bit computer (it reports this
as `performance.memory.jsHeapSizeLimit`), and no flag raises it; a test tab died at 4.03 GB used.
Typed arrays are outside that heap, but a tab cannot hold more of them than the browser allows,
whatever the computer's memory: a Chrome tab about 16.6 GB of array buffers in all (a fresh tab
gives 31 blocks of 512 MiB and refuses the 32nd), and Safari ends a page whose memory passes
15 GB on a computer with more than 16 GB (7 GB below; WebKit's own limit, not measured here).
So `heap_gb` is the setting that matters for regular plots; large-plot mode keeps its points in
typed arrays, and for it `buffers_gb` and `total_gb` are the limits. The buffers of every open plot
count together: six Cell Plots of 95.6 million cells need 8 to 9 GB each, which a 128 GB
computer's budget holds and no tab does.

**How the estimates were made.** On an Apple M3 Max laptop with Chrome, drawing up to 182 million
points (the paper's scale benchmark, {ref}`paper-companion`): a Cell Plot in large-plot mode keeps
its points outside the JavaScript heap (0.1 bytes of heap per point; about 65 bytes per point of
typed arrays, and 200 million points drew with a 13.6 GB tab and 35 MB of heap); a regular plot coloured by a gene 640 bytes per point at its peak (3.36 GB at 5
million); the app itself 0.17 GB; hover labels of a categorical column 34 bytes per point plus 62 bytes
and 2 per character per distinct label (measured at a million points: 999,998 barcodes 114 MB,
65,000 labels 38 MB, plus the reply while it loads). There is no cap on the number of labels: a
hover whose labels do not fit stays off, and the plot stays coloured. A full-resolution image export draws the plot again and needs
about the plot's own share again while it runs. Some costs are still estimated from the code
rather than measured (the export, a recolour, 3D with a colour, a large 3D plot and the depth-blending targets of translucent 3D points, a table row); the guard multiplies every
prediction by 1 + `margin`. In a browser whose tab closed during a marked action it adds 0.25 to
the margin (at most 1), and when that action was a large plot it takes the array buffers it held
as that browser's buffer limit (at least 2 GB), so the same plots at the same size are not offered
again. Both apply only to actions of at least half the points of the one that crashed (a plot of
100,000 cells is not held to what one of 95 million taught), and are forgotten after a week, when
an action that large succeeds, or with **Reset the margin**, which a refusal they cause offers. Firefox and Safari report no memory figures; they are held to Chrome's limit.

**Defaults.** `enforce: block`, `heap_gb: null` (the browser's own limit), `total_gb: null`,
`buffers_gb: null` (the browser's own limit), `margin: 0.2`. With these the heap limits regular plots (a few million points) and the total
limits large-plot mode, whose points are outside the heap (about 73 bytes per point, 8 of them the hover and click index).
Against the array-buffer limit (`buffers_gb`) a drawn large plot counts 88 bytes per point, its
index included, measured on the 95.6-million-cell store. A browser
cannot see the computer's memory, so the server tells a browser on its own computer how much
there is (a loopback request no proxy forwarded); the budget is that memory less a quarter,
at least 4 GB, for the system and the browser. On a 16 GB computer that is 12 GB, and a large
plot of 200 million points (13.6 GB measured) is refused; on 128 GB it is drawn. A browser on
another computer gets 16 GB unless `total_gb` says otherwise (server-wide; there is no
per-browser setting). There is no cap on the number of points: 200 million is only the largest
size tested (128 GB, Chrome). The budget is a guard for the computer, not for the browser, which
can run out of array buffers at a size no table predicts (on that 128 GB computer, at 15 to 17 GB
of tab memory, with 250 million points and up). So a large plot first asks the browser for the
buffers it will need, before it requests any data (Chrome answers; Safari gives any amount
until it ends the page, so there the buffer limit above is what refuses); if the browser refuses, the panel says
"This browser cannot hold N points; use a subset (k parts of m)" and offers the subset. The
same question is asked before applying a larger subset, a full-resolution export, a hover-label
read, a recolour and a new large panel, and a plot whose WebGL context is lost (the graphics
memory ran out) is released with the same message and a Redraw.

**When to change them.**

- Users on thin clients, shared remote desktops or small laptops whose tabs close below these
  sizes: set `total_gb` to what one tab may take (for example `4`), or lower `heap_gb`.
- A site that prefers to let users try and risk the tab: `enforce: warn` (the plot is drawn with
  a warning in its status line).
- Exploring the limits on a benchmark machine: `enforce: off`.
- Raising `heap_gb` above the browser's real limit does not give the tab more memory; it only
  stops the guard from preventing the crash.

```yaml
ui:
  memory:
    enforce: block     # or warn, or "off" (quoted: YAML reads a bare off as false)
    total_gb: 4
```

`server.cross_origin_isolation: auto` lets Chromium measure the page's memory, and the guard
then corrects its estimate with the measured total ("measured" in the subset dialog).

## `agent`

AI agent connections ({ref}`admin-agent-connections`). Read once, when the server starts.

| Key | Default | Meaning |
|---|---|---|
| `connections` | `false` | Whether agents may connect to this server (policy key `agent.connections`, {ref}`agent.connections <policy-agent-connections>`). Off, the server has no agent route at all (none is registered, rather than refused), the page shows no Agents button and no agent script, and nothing is written for agents in the state directory. A change needs a restart: there is no admin control for it. Agents can act only for a signed-in user or, where login is off, from a page its owner unlocked ({ref}`admin-agent-connections`). `annzarro start --agents` turns it on for one run. |
| `images` | `on` | What a user may give an agent in the way of drawings of a dataset (policy key `agent.images`, {ref}`agent.images <policy-agent-images>`). `on`: the user chooses per agent and dataset between never, asking each time and always; `ask`: every drawing asks and "always" is not offered; `off`: no drawing is sent to an agent. Each user still has to allow it, and every dataset starts at ask: each drawing shows the user a card first; a user who sets it to never has such requests declined at once, with no card. |
| `values` | `false` | Whether a user may let an agent receive SVG drawings, which carry exact coordinates (`agent.values`, {ref}`agent.values <policy-agent-values>`). Off, it is not offered. |
| `max_level` | `ask` with sign-in, `change` without | The most a user may let an agent do without asking: `ask` (every proposal waits), `add` (added panels may arrive closed in the open tab) or `change` (the view may also be replaced there, as one step of Undo) (`agent.max_level`, {ref}`agent.max_level <policy-agent-max-level>`). Every agent still starts at ask. |
| `owner_max_age_h` | `168` | Without sign-in: hours after an unlock at which a page is locked again, used or not, 1 to 2160 (`agent.owner_max_age_h`, {ref}`agent.owner_max_age_h <policy-agent-owner-max-age-h>`). A value outside stops the start. |
| `owner_idle_h` | `24` | Without sign-in: hours without a request from the page after which it is locked again, 1 to 720 and not above `owner_max_age_h` (`agent.owner_idle_h`, {ref}`agent.owner_idle_h <policy-agent-owner-idle-h>`). A value outside stops the start. |
| `http_max_age_h` | `24` | With sign-in: hours after its first use over plain HTTP at which an agent has to pair again, 1 to 720 (`agent.http_max_age_h`, {ref}`agent.http_max_age_h <policy-agent-http-max-age-h>`). A value outside stops the start. |
| `http_idle_h` | `2` | With sign-in: hours without a request after which an agent that used plain HTTP has to pair again, 1 to 168 and not above `http_max_age_h` (`agent.http_idle_h`, {ref}`agent.http_idle_h <policy-agent-http-idle-h>`). A value outside stops the start. |
| `renders_per_hour` | `20` | Drawing requests one agent may make in an hour, 1 to 1000; it may ask for three times as many plots (`agent.renders_per_hour`, {ref}`agent.renders_per_hour <policy-agent-renders-per-hour>`). |
| `render_plot_s` | `120` | Seconds one plot of a drawing request may take, 10 to 3600; a whole request may take five times as long (`agent.render_plot_s`, {ref}`agent.render_plot_s <policy-agent-render-plot-s>`). |
| `render_max_mb` | `8` | The largest image a page may upload for one plot, in MB, 1 to 64; a request may carry four times as much (`agent.render_max_mb`, {ref}`agent.render_max_mb <policy-agent-render-max-mb>`). |
| `render_keep_min` | `30` | Minutes the server keeps the drawings it made for an agent, 1 to 1440 (`agent.render_keep_min`, {ref}`agent.render_keep_min <policy-agent-render-keep-min>`). |
| `public_url` | not set | The address to advertise to agents instead of the one in the browser, for example `https://lab.example.org/annzarro`: `http` or `https`, no user name, password, query or fragment (`agent.public_url`, {ref}`agent.public_url <policy-agent-public-url>`). Its host is also a name the server answers to on agent requests. An agent request is also accepted for any IP address, a loopback name, the configured host, the machine's own name; with `server.proxy_count` above 0 the host the proxy forwarded is compared with that same list (the presence of `X-Forwarded-Host` admits nothing). Any other name is refused as `unknown_host`, so when a proxy serves AnnZarro under a name that is not the machine's own, set this before agents can connect by that name. |
| `reach_note` | not set | One plain-text line shown in the text a user hands to an agent, for example "Agents outside the campus network need the VPN" (`agent.reach_note`, {ref}`agent.reach_note <policy-agent-reach-note>`). |


## `integrations`

The external services the Gene Set Analysis panel asks ({doc}`../user-guide/gene-set`). Public:
the browser calls them itself, the server never does.

| Key | Default | Meaning |
|---|---|---|
| `external_requests` | `ask` | Whether the panel may send gene ids to external services. `ask`: the user is asked once per service (Enrichr and Reactome, which keep what they are sent where others can read it, every time). `on`: without asking, for a site whose users agreed beforehand. `off`: never; the panel's Links still work. `none`: never, and the Links are removed too. `ask` leaves it to the browser: the user's answers per service and a share link's consent for its selection (order in the user guide's Consent section). Quote the value in YAML (`"off"`): a bare off is read as false (which also means off). The environment variable `ANNZARRO_EXTERNAL_REQUESTS=off\|ask\|on\|none` overrides it. |
| `gene_set.services` | `null` | The sections offered, by adapter id (`string-network`) or service (`string`, `gprofiler`, `mygene`, `enrichr`, `reactome`, `hpa`). `null`: all of them. |
| `gene_set.timeout_ms` | `20000` | Time one request may take, in ms. A timed-out request is tried once more. |
| `string_db.base_url` | `https://version-12-5.string-db.org/api` | STRING's API. A versioned host, so a result can be reproduced; it says its version in the section. |
| `string_db.version` | `12.5` | The version shown with STRING's results. |

```yaml
integrations:
  external_requests: "off"     # an air-gapped or confidential deployment
```

```yaml
integrations:
  external_requests: "on"      # users agreed out of band; no question asked
  gene_set:
    services: [string, gprofiler, mygene]
```

(config-limits)=
## `limits`

The cost limits of a computation (a gene score, a grouping, a Cell-Gene or Cell Count Plot) and of what the browser
draws or exports: when a request asks before it runs and when it is refused, by its estimated seconds, and how large a
grouping, a matrix or a grid may get. Public: the web client reads them from `GET /api/v1/policy/effective` and keeps
to the same numbers before it asks. Each is also a policy key `limits.<key>` that an admin can change on the
**Settings** page without a restart ({doc}`../deployment/admin`). A value set here is a ceiling there (for `refresh_min_interval_large_s`, where higher is stricter, a floor): the admin may
lower it, not raise it; leave a key out and the admin may set anything within its bounds, or name it in
`policy.locked` to keep it to this file.

The time tiers keep their order, `live_update_s` ≤ `ask_first_s` ≤ `refuse_s`, as must `partitionings` ≤
`request_partitionings`: a file that breaks the order, or sets a value outside its bounds, stops the server at start
and fails `annzarro config validate`. What each limit protects, its refusal and when to raise it are in
{ref}`cost-limits`. The upper bounds are ten times the defaults for now, until each is measured at its maximum.

| Key | Default | Bounds | Meaning |
|---|---|---|---|
| `ask_first_s` | 60 | 0 to 600 | Estimated seconds above which a gene score, a grouping or a Cell-Gene read asks before it runs (it then runs once the user agrees). Never above refuse_s. |
| `refuse_s` | 600 | 0 to 6000 | Estimated seconds above which a gene score, a grouping or a Cell-Gene read is refused, even when the user agrees. Bounds the time one request may hold a compute slot. |
| `try_max_s` | 1800 | 0 to 18000 | Seconds one run that was started with Try anyway, above refuse_s, may hold a compute slot before the server stops it. 0 turns Try anyway off. An estimate above ten times this is not tried. |
| `live_update_s` | 5 | 0 to 50 | Estimated seconds below which a computation updates live while it is edited and runs in the light lane; above it, edits wait for Update. Never above ask_first_s. |
| `progress_bar_s` | 10 | 0 to 100 | Seconds (estimated, or waited so far) after which a computation shows a progress bar. |
| `refresh_min_interval_large_s` | 60 | 0 to 600 | Seconds between two Refreshes of one dataset with more cells than refresh_large_cells, for a user who is not an admin on a shared server (an admin keeps server.refresh_min_interval_s). Every Refresh makes every user read the dataset again, so this bounds how often one user can do that to a large one. A Refresh inside it is scheduled for the end of the interval, not refused. |
| `refresh_large_cells` | 10,000,000 | 1 to 100,000,000 | Cells above which a dataset counts as large for refresh_min_interval_large_s. |
| `matrix_values` | 400,000 | 1 to 4,000,000 | Most values one Cell-Gene matrix or grouping request may hold: groups x genes and measures on the server, groups x drawn rows in the browser. |
| `genes_all_groups_mb` | 64 | 1 to 640 | Most memory one request for the moments of every gene over every group of a grouping may hold (groups x genes x 40 bytes per threshold); a larger one is refused with all_groups_too_large and the group is asked for alone. |
| `box_values` | 16,000,000 | 1 to 64,000,000 | Most statistic values (8 bytes each) one Cell-Gene box request over groups holds at once: groups x rows under Group, over genes, or under the group scaling; a larger one is refused with box_values. |
| `box_count` | 2,000 | 1 to 20,000 | Most boxes (rows x groups that are on) one Cell-Gene box request of single cells per group makes; a larger one is refused with box_count. |
| `box_points` | 200,000 | 1 to 2,000,000 | Most single cells one Cell-Gene box request sends for its swarms: points per box x boxes; a larger one is refused with box_points. |
| `genes_per_section` | 2,000 | 1 to 20,000 | Most genes one section of a Cell-Gene Plot draws. |
| `groups` | 2,000 | 2 to 20,000 | Most levels one partitioning may make and most groups one grouping may have; a larger one is refused with too_many_groups or too_many_levels. |
| `partitionings` | 8 | 1 to 64 | Most partitionings one grouping combines. Never above request_partitionings. |
| `request_partitionings` | 64 | 1 to 640 | Most partitionings one grouping request holds, groupings used as sources included. |
| `measures` | 16 | 1 to 160 | Most measures (numeric summaries) one grouping request computes. |
| `thresholds` | 4 | 1 to 40 | Most detection thresholds one gene or source is compared with in one request. |
| `grid_cells` | 2,097,152 | 1 to 20,971,520 | Most cells of a count plot grid (and values a grid measure accumulates: 40 bytes each). |
| `grid_2d_bins` | 512 | 2 to 5,120 | Most bins on the x and on the y axis of a 2D count plot. |
| `grid_2d_split` | 8 | 1 to 80 | Most levels of the third (split) axis of a 2D count plot. |
| `grid_1d_bins` | 2,000 | 2 to 20,000 | Most bins on the x axis of a 1D count plot. |
| `grid_1d_split` | 200 | 1 to 2,000 | Most levels of the split axis of a 1D count plot. |
| `grid_categorical_levels` | 200 | 1 to 2,000 | Most levels on the x and on the y axis of a categorical count plot. |
| `grid_sets` | 16 | 2 to 16 | Most sets one set count plot compares. 16 is also the most there can be (a cell's sets are a 16-bit mask), so this can only be lowered. |
| `obsp_source_max_cells` | 1,000,000 | 1 to 10,000,000 | Most cells a dataset may have for one of its obsp rows to be used as a per-cell source. |
| `obsp_row_scan_max_entries` | 200,000,000 | 1 to 2,000,000,000 | Most stored entries of a column-compressed (csc) obsp matrix that are looked at to read one cell's row for a large plot's colour; a matrix with more is refused (a row-compressed one reads the row alone and is not limited by this). |
| `moments_cache_mb` | 64 | 1 to 640 | Most disk one layer's kept gene statistics may take (each gene's mean, SD and range over all cells, kept so a z-score mean of a cell group does not read the whole layer again). A layer with more genes is summed in fewer, larger chunk groups, so a changed chunk costs more to read again; a layer whose genes alone need more cannot be kept and is refused. |
| `moments_cache_total_mb` | 1,024 | 1 to 10,240 | Most disk the kept gene statistics of all layers and datasets may take together; the least recently used file is removed first. A file limit above this is lowered to it. |
| `cell_export_max` | 1,000,000 | 1 to 10,000,000 | Most cells a grouping's cell export (CSV) writes; it is built in the browser tab. |
| `bars_3d_max` | 40,000 | 1 to 400,000 | Most bars a 3D bar view draws (provisional: WebGL memory of the tab). |
| `density_points_draw` | 1,000,000 | 1 to 10,000,000 | Most cells the Cell points layer of a Cell Count Plot's 2D density draws; above it a seeded uniform sample of this many is drawn. |
| `density_points_load` | 25,000,000 | 1 to 250,000,000 | Most cells whose positions the Cell points layer of a 2D density loads into the browser tab (about 9 bytes a cell); above it the layer is refused. |
| `dendrogram_rows` | 2,000 | 2 to 20,000 | Most rows (or columns) clustered in the browser for a dendrogram; clustering costs memory and time in proportion to the square of the rows. |

```yaml
limits:
  ask_first_s: 30          # ask before anything estimated over 30 s
  refuse_s: 300            # and refuse over 5 minutes
  groups: 1000             # a lab server with less memory per worker
```

## `policy`

The policy registry holds the settings an administrator can change at run time. This file stays
the operator's.

| Key | Default | Meaning |
|---|---|---|
| `locked` | `[]` | Policy keys only this file decides (for example `[outbound.allow_external]`, or `[site.imprint]` for a key of the `site` section). A locked key ignores the admin settings and the per-user overrides, and the Settings or Public site page shows it as read-only. |

## `site`

Who runs the site and the texts it owes its visitors: `imprint`, `privacy`, `accessibility` and
`terms` (each a `url`, a `markdown` text or a Markdown `file`, and a `label`), `operator`,
`contact`, `contact_label`, `footer_links`, `robots`, `security_contact`, `languages`,
`software_credits`, `fred_hutch_logo` and `storage.persistent_convenience`. Public, except a text's `file`. The keys,
their defaults and what each shows where are in {doc}`../deployment/public-site`.

With login on, an admin can set every one of them on the admin page's Public site section,
without a restart; that value wins over this file until it is reset, unless `policy.locked` names
the key (`site.imprint`, `site.storage.persistent_convenience` ...). A text's `file` is this file's
alone. A server other people reach links About (`/site/about`) and Data & privacy (`/site/data`)
from its footer even when nothing here is set.

## Security tiers

Every key in the configuration schema (`annzarro/config/schema.yaml`) has a tier, set on the key
or inherited from its section; a key without one is `internal`. `server.proxy_count` and `server.debug` are in the built-in files but not in the schema: they are `internal`, and `annzarro config validate` does not type-check them.

| Tier | Keys | Where the value appears |
|---|---|---|
| `public` | `server.host`, `server.port`, `server.https_enabled`, `server.unified_server`, `server.url_prefix`, `auth.enabled`, all of `branding`, `ui`, `integrations` and `limits`, and `site` except each text's `file` | sent to every browser by `GET /api/v1/config`; printed by `config show` |
| `internal` | the default for any key without a tier: every other key, including `server.data_dir`, `allowed_dirs`, `log_file`, the cache, limit and remote-store keys, `auth.user_file`, `session_timeout`, `cookie_secure` | printed by `config show`; never sent to the browser |
| `sensitive` | `auth.secret_key`, `server.cert_file`, `server.key_file` | masked as `********` by `config show` and `config info`; never sent |

`GET /api/v1/config` serves exactly the public keys (plus two flags for the desktop app), so
the browser never learns server paths such as the data directory. If the schema cannot be read,
nothing is published. `config info` also masks environment variables whose name mentions a
secret, password, token or credential, and `--password` arguments.

## A minimal file per mode

Personal server on a shared HPC node (login on although bound to loopback):

```yaml
auth:
  enabled: true
```

Any server behind one reverse proxy:

```yaml
server:
  proxy_count: 1          # trust X-Forwarded-* from the proxy in front
```

Lab server behind nginx: see {doc}`../deployment/lab-server`.

(config-environment)=
## Environment variables

`ANNZARRO_SERVER_PORT=9000` sets `server.port`; underscores inside key names are matched, so
`ANNZARRO_SERVER_CACHE_MEMORY_MB=1000` sets `server.cache_memory_mb`. Values `true/yes/1` and
`false/no/0` become booleans, numbers become numbers, and list keys such as
`server.allowed_dirs` take a comma-separated list. Any key of the configuration schema can be
set this way, including ones with no default such as `auth.enabled`, `auth.secret_key`,
`server.hosted` and `server.allowed_dirs`. The full list of variables, including `ANNZARRO_HOME` and
`ANNZARRO_AUTH_DISABLED`, is in {doc}`cli`.

Four variables are switches and not settings: `ANNZARRO_HEADLESS` (any value: `annzarro start` opens no browser), `ANNZARRO_BROWSER` (the browser of `annzarro export`), and `ANNZARRO_ELECTRON_MODE` and `ANNZARRO_LOCAL_MODE`, which the desktop app and the server set for themselves to tell the page where it runs. Do not set the last two by hand.

**Environment beats the files.** Layer 6 sits above every file (layers 2 to 5), so a variable
overrides the same key in `site.yaml`, and only a command-line option beats it. One setting of
the policy registry also has a variable of its own, which the registry treats as decisive:

| Variable | Setting | Notes |
|---|---|---|
| `ANNZARRO_EXTERNAL_REQUESTS` | `integrations.external_requests` | `on`, `ask`, `off` or `none`. It decides the setting for the policy registry too, and beats the YAML in both directions, so a deployment can force a value either way. The admin Settings page shows its source as `env`. A value the setting does not accept is logged and ignored: the YAML decides. |

Seven variables are aliases of `server` keys whose names do not follow `ANNZARRO_<SECTION>_<KEY>`
(`ENV_ALIASES` in `annzarro/utils/config_manager.py`). They are ordinary environment values, above
the files, and `config show` reports them as set:

| Variable | Key |
|---|---|
| `ANNZARRO_REMOTE_STORES` | `server.remote_stores` |
| `ANNZARRO_REMOTE_ALLOWLIST` | `server.remote_allowlist` (comma-separated) |
| `ANNZARRO_REMOTE_CREDENTIALS` | `server.remote_credentials` |
| `ANNZARRO_REMOTE_CONNECT_TIMEOUT` | `server.remote_connect_timeout_s` |
| `ANNZARRO_REMOTE_READ_TIMEOUT` | `server.remote_read_timeout_s` |
| `ANNZARRO_REMOTE_REQUEST_TIMEOUT` | `server.remote_request_timeout_s` (120 s hosted, 600 s single-user; 0 switches it off) |
| `ANNZARRO_REMOTE_CHUNK_CACHE_MB` | `server.remote_chunk_cache_mb` |

(The registry's list is `ENV_OVERRIDES` in `annzarro/server/policy/resolver.py`.) Any other
variable, such as `ANNZARRO_SERVER_PROXY_COUNT=1`, acts as a YAML value: for the policy
registry it is the operator's "config" layer.
