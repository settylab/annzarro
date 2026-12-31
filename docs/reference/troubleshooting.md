# Troubleshooting

Problems by the stage at which they show up. "Reproduced" marks entries whose error message was
produced on this branch while writing these docs; the others come from the paper's
Troubleshooting table and validation notes. Step numbers refer to the paper's Procedure.

## Preparing the store

| Symptom | Cause | Fix |
|---|---|---|
| Fold-change or smoothed layers missing (Step 5) | `kompot.cleanup()` was run before saving, as in the Kompot tutorial | Re-run differential expression without the cleanup call ({doc}`../data/kompot`) |
| `TypeError: string indices must be integers` when reading `last_run_info` (Step 5) | Kompot 0.8 stores the run record as a JSON string | `json.loads` it first ({doc}`../data/kompot`) |
| A key from `field_names` is not in the object | `field_names` lists keys that were not stored | Test membership before use |
| `ValueError: Cannot overwrite/edit a store with consolidated metadata` (Step 10). Reproduced | `write_zarr` consolidated the store | Open with `zarr.open_group(path, mode="r+", use_consolidated=False)` |
| `ValueError: cannot reshape array of size … into shape (…)` from `anndata.read_zarr` after rechunking. Reproduced | Metadata not re-consolidated: `.zmetadata` still describes the old array | `zarr.consolidate_metadata(path)` |
| `write_zarr(chunks=…)` had no effect on layers | `chunks` applies to `X` only | Rechunk with `ad.io.write_elem(..., dataset_kwargs={"chunks": …})` ({doc}`../data/chunking`) |
| Out of memory computing a dense obsp or varp | 4n² bytes, plus `rankdata`'s float64 copy for Spearman | Sparse walk, or a gene subset written into a NaN-filled full matrix ({doc}`../data/pairwise-matrices`) |
| anndata warns "Writing zarr v2 data will no longer be the default" | anndata 0.12 writes format 2 unless told otherwise | Harmless; AnnZarro serves format 2 fully. Set `ad.settings.zarr_write_format` explicitly, to 2 (any zarr 2 server, or no need for fewer files) or to 3 (zarr 3 servers; fewer files with sharding), which silences it ({ref}`zarr-format`) |

## Opening the dataset

| Symptom | Cause | Fix |
|---|---|---|
| Dataset missing from the Dataset menu (Step 12) | Store outside the data directory (by default `~/annzarro-data`), deeper than the top level or `datasets/`, or not a `.zarr`/`.h5ad` path | Move or symlink the store into the data directory or its `datasets/` folder and click refresh ({doc}`../data/preparing-a-store`) |
| `annzarro stop` says "No server to stop" or "not an AnnZarro server of yours" | `stop` only stops a server started with `--detach` by the same user (same `ANNZARRO_HOME`); a reused PID is refused and the stale PID file removed | Stop a foreground server with Ctrl+C; otherwise find the process yourself |
| Dataset listed without cell and gene counts, with an error; its data routes answer `400` `unsupported_type`. Reproduced | zarr format 3 store (plain or sharded) on a server running zarr 2 | Run the server with zarr ≥ 3 (Python 3.11+), or rewrite the store as format 2 ({ref}`zarr-format`) |
| `500` "Stored and computed checksum do not match" on a sharded store opened by URL; the message names the `Range` header. Reproduced | The web server ignores HTTP `Range` requests (`python -m http.server`) and sends whole files, which a sharded read cannot use | Serve it with nginx, Apache or an object store, or write the store without shards ({ref}`zarr-format`) |
| One array fails to load with `500` `stale_metadata`: "The store's consolidated metadata (.zmetadata) is out of date" | The store was rewritten in place without re-consolidating, so `.zmetadata` disagrees with the array on disk | Click **Refresh dataset**: the server finds the consolidated metadata out of date, reads the store without it and says so in a notice. Then run `zarr.consolidate_metadata(path)` and refresh again (a store opens faster with it) |
| A column, layer or obsp/varp key written with `anndata.io.write_elem` is missing from the menus, or answers `404` `key_not_found` | The store has consolidated metadata, and it was not updated after the write (`zarr.consolidate_metadata`), so zarr does not list the new element | The same: **Refresh dataset** (notice "Consolidated metadata out of date"; the element appears), then `zarr.consolidate_metadata(path)` and refresh |
| `404` `key_not_found` ("No layers key '…' in this dataset") or `400` `index_out_of_range`. Reproduced | A key, column or index the dataset does not have, often from a panel set or link made for another store | Check the keys with `GET /api/v1/data/dataset_structure` |
| Changes to a store do not show up | A rewrite (anndata `write_elem`, a new `.h5ad`) is seen on the next read; an in-place overwrite of chunk files (`g["obs/x"][:] = v`) is not, because nothing at the store's top level changes | Click **Refresh dataset** in the header: any user may, and the server drops what it remembered of the dataset and reads it again, in every worker. `POST /api/v1/data/refresh?dataset_path=` does the same from a script; `POST /api/v1/cache/reset` (admins only on a shared server) also clears the server's cache ({ref}`revalidation`) |
| Remote dataset refused with `403` `access_denied`: "Remote datasets are disabled on this server (remote_stores: auto (…))" or "Remote dataset URL is not under an allowed prefix" | The server is shared (login on, a network host, gunicorn, or `proxy_count` above 0) and the URL is not in `remote_allowlist`. A laptop server with `proxy_count` above 0 counts as shared too | Add the URL prefix under Admin > Data sources > Remote datasets (a server admin) or to `server.remote_allowlist`; a `deny` or allowlist in the YAML or environment is the upper limit that the admin card cannot widen; on a single-user laptop server check that `proxy_count` is 0 and login is off, then the startup log reads `remote_stores: auto (local single-user server)` ({doc}`../user-guide/remote-datasets`) |
| `501` `missing_dependency`: `Reading https:// datasets needs the optional package(s) fsspec, aiohttp`. Reproduced | Remote extras not installed | `pip install 'annzarro[remote]'` |
| `Configuration error: Missing required configuration: server.host / server.port / server.data_dir` | A configuration file or an `ANNZARRO_SERVER_*` variable sets one of them to an empty value (the built-in defaults set all three) | Remove the empty value or give one; `annzarro config show` names the file or variable each value came from. `--data-dir` and `--port` on the command line override them, from any directory |

## Desktop app

| Symptom | Cause | Fix |
|---|---|---|
| macOS: “AnnZarro” Not Opened, “Apple could not verify “AnnZarro” is free of malware…” | A macOS app of version 0.4.x or earlier, which is not notarized | Install 0.5.0 or later, or click **Done**, then **System Settings > Privacy & Security > Open Anyway** and confirm, once ({doc}`../getting-started/desktop-app`, Older versions) |
| The loading screen stays for more than a few seconds | First start after installing: Windows Defender (or Gatekeeper on a macOS app of 0.4.x or earlier) scans the bundled server | Wait; the screen counts the seconds. After 180 s the app shows an error page instead |
| Error page "AnnZarro could not start: …" | The server did not answer within 180 s, exited, or the interface did not load within 60 s | Read the log named on the page (its `server:` lines are the server's own output), then **Retry** ({doc}`../getting-started/desktop-app`) |
| A panel says "No dataset loaded" after starting the app. Reproduced | The layout was restored from the last session, but its dataset was moved or deleted; a "Dataset not opened" notice names it | Choose a dataset with the dataset button, or close the panel. Builds before PR #54 showed a spinner here that never stopped |
| Starting the app again does nothing visible | AnnZarro is already running; the second start brings its window to the front | Look for the existing window (Dock, taskbar) |
| An AnnZarro desktop app of the 0.1.x series needs a Python on the computer, and when it cannot stop its own server on quitting it stops every Python process whose command line contains `annzarro` | Old build | Delete it and install the current release |

## Agent connections

### I switched agents on and see no Agents button

Look at the header first: without sign-in a page that is not yet unlocked shows only a padlock, and a button named **Agents** with a
warning sign means they are switched on and could not start. Click it (in the desktop app, **File > Agents…**) for the reason and the
command that fixes it, then restart AnnZarro. The same sentence is printed at start and is in the server log, after "Agent features
are off:". Without sign-in the reason is shown only to a page opened on the machine where AnnZarro runs (also through an SSH
tunnel); with sign-in, only to an administrator.

| Symptom | Cause | Fix |
|---|---|---|
| "… can be written by other users of this computer" | The state directory (`~/.annzarro`, or `server.state_dir`) is group- or world-writable | `chmod go-w DIRECTORY`. It may stay readable (0755) |
| "… is open to other accounts of this computer" (Windows) | Accounts other than yours, the system and administrators can open a folder with keys, or change the state directory | Run the `icacls` command of the message in PowerShell or `cmd` |
| "the access list of … cannot be read" (Windows) | Windows does not let this AnnZarro look at it. An administrator's session may have made the folder, and this one be a normal one | Start AnnZarro the way you did before (as administrator, or not) |
| "… belongs to another user", about the state directory | AnnZarro was once started as root, for example with `sudo`, or the directory is somebody else's | Where root made it and only root could write into it, `sudo chown -R USER DIRECTORY`, as the message writes it. Otherwise start with a state directory of your own (`ANNZARRO_SERVER_STATE_DIR`) |
| "… `run` belongs to another user", "… holds something another user made" | Somebody else could once write into the state directory | Remove `run` (`sudo rm -rf DIRECTORY/run`). AnnZarro makes a new one. Do not `chown` it: that would make their files yours |
| "… is a link to a directory …" | `run` is a link | `rm DIRECTORY/run` removes the link alone |
| "… is held by another program" | Another program has the port on a loopback address | Stop it, or start AnnZarro on another port |
| "the agent port … is in use (`agent.port`)" | Another program has the port you set | Stop it, or set `agent.port` to another one; `0` lets AnnZarro choose |
| No button at all, and nothing in the log about agents | Agent connections are not on: `annzarro config show` prints `agent.connections` | Start with `--agents`, or set `agent: {connections: true}` |
| "An administrator has turned agents off here." | **No agents** is on in **Admin ▸ Settings** ({ref}`admin-agent-connections`) | Ask your administrator. When agents are on again, open Agents and press **Resume all agents**; no agent has to connect anew |

### My agent cannot connect

The agent's command prints one sentence and then a line that starts with `Next:`. What the sentence means for you:

| The agent says | Cause | What to do |
|---|---|---|
| "The prompt you used is too old: its invitation has ended." | A prompt works for an hour at most | Copy a new one in **Agents** |
| "Nothing answers at …" | AnnZarro stopped or moved, or the address works only on another computer | Open AnnZarro at the address the agent's computer can reach, and copy the prompt there |
| "Another program answers at port … of …, not AnnZarro's encrypted door." | The number of the agents' port leads to another program, often through a tunnel | Nothing has to be done: the agent goes on over the page's port. Forward the right port if it should be encrypted |
| "The program at … is not the AnnZarro of this prompt: its key is another one." | A tunnel ends at another AnnZarro, or AnnZarro was given a new key | Make the tunnel again, then copy a new prompt |
| "The program at … takes no agents under that name." | AnnZarro does not know the host name in the address | Use an IP address, or have the administrator add the name to `agent.public_url` or `server.allowed_hosts` |
| "This agent uses AnnZarro's encrypted door at port …, and AnnZarro does not answer there now." | The port is blocked, AnnZarro is stopped, or it was given a new key | Start AnnZarro or open the port. Otherwise give the agent a new prompt |
| "This AnnZarro takes agents only at its encrypted door, port …" | `agent.plain_http` is `false` and the agent cannot reach the port | Open that port for the agent's computer |
| "This string was copied wrongly" | A character was lost or changed in the chat | Copy the prompt again, whole |

## Building views

| Symptom | Cause | Fix |
|---|---|---|
| X is not in any source menu | X is listed under the **layer** source, first, not as a source of its own; a layer named `X` takes its place | Choose source **layer**, key **X**; to see the matrix X next to such a layer, rename the layer ({doc}`../data/slot-map`) |
| Gene Plot shows no options (Step 18) | Default source is varm and the dataset has none | Switch the axis source to var |
| Volcano all grey (Step 20) | Focused gene has no row in the varp matrix (outside a gene subset) | Click a gene that is in the matrix, or pick one from the focused gene selector |
| Colour range looks wrong after loading a view (Step 23) | Range restored from another focus | Toggle Lock range or reset min and max |
| Each gene click takes seconds (Step 22) | The layer is CSR (whole-matrix load per gene), or dense and chunked wide in genes | Store it CSC, or rechunk by the aspect rule ({doc}`../data/chunking`) |
| First click on a new cell in a cell-row plot takes over 20 s (Step 25) | Layer chunked as whole gene columns (all cells × a few genes), so one cell row decompresses the entire layer | Rechunk; repeat clicks are faster but still decompress the layer |
| First search for a cell by name takes several seconds on tens of millions of cells (Step 35) | The server builds its index of cell names on the first search (6.3-6.8 s at 50 million cells in the paper's runs; 0.8 s once a local server has built it in the background) | Expected once per dataset and server; later searches are fast |
| The table filter or the Hover list are greyed out in a Cell Plot; the status line says **Large plot** (Step 36) | More than 1 million points are drawn, for example with the subset switched off | Switch the subset back on (Step 32) and step through parts (Step 34) ({doc}`../user-guide/subsets`) |
| Hovering the **3D** button says "3D plots above 100M cells are drawn only on request" | The plot shows more cells than 3D draws without asking (`ui.defaults.three_d_max_points`) | Click it for the estimate and the choice to try it, or make a subset ({doc}`../user-guide/subsets`) |
| A plot says **Drawn on request** | You chose to try a size nobody had tested, or the memory estimate ruled out | Nothing: after a reload it asks again. If the tab ended meanwhile, the panel says "Not drawn: the tab ended last time" and offers a subset or a new try ({doc}`../user-guide/subsets`) |
| A Cell Plot says **Large plot (normal up to 5M)** or **(normal does not fit)** | The panel is set to Normal plot, but the plot has more cells than normal plots are drawn at, or does not fit in memory now | Make a subset, or choose **Try normal anyway** for the second ({doc}`../user-guide/subsets`) |
| A 3D Cell Plot says **Drawn opaque** and its opacity is greyed out | The site's administrator capped translucent points at a number of cells the plot exceeds (none by default) | Show fewer cells to use the opacity ({doc}`../user-guide/subsets`) |
| Cell rows of X are slow (215 ms here, more at scale) | X stored CSC: a cell row scans every chunk of the matrix (in bounded blocks, so memory stays small) | Expected trade-off; use a dense layer for cell-row views |

## Scores, groups and counts (0.8.0)

| Symptom | Cause | Fix |
|---|---|---|
| **Gene Signature**, **Cell Grouping**, **Cell-Gene Plot** or **Cell Count Plot** is missing from "Create new panel" | The server sets `ui.enabled_panel_types` to a list from an older release; a type it leaves out is switched off | Add `gene-signature`, `cell-grouping`, `cell-gene` and `cell-count` to the list ({doc}`configuration`), or switch a type back on with `panel.<type>.enabled` on the Settings page ({doc}`../deployment/admin`), which overrides the list |
| A score or a grouping says **Not computed** with a **Compute** button | Its estimate is over `limits.ask_first_s` (60 s): AnnZarro asks before it spends that | **Compute**, or make it cheaper: fewer genes, a subset, a layer stored by gene (CSC) ({doc}`../user-guide/cell-gene-plot`) |
| A score or a grouping is refused with a **Try anyway** button | Its estimate is over `limits.refuse_s` (600 s). A time refusal is soft | **Try anyway** runs it for at most `limits.try_max_s`; a second tried run while one is going is `429 try_busy` ({doc}`../deployment/resource-limits`) |
| A refusal that names a count and a limit (levels, groups, bins, cells of a grid) and has no **Try anyway** | A size limit protects the server or the tab and cannot be tried | Use the way out the notice offers (split by another column, fewer bins, one row), or an admin raises the limit ({doc}`../deployment/resource-limits`) |
| **Z-score mean** of a cell group is greyed out | The layer is stored by cell (CSR); the statistic reads every gene's mean and SD over all cells | Store the layer CSC ({doc}`../data/preparing-a-store`) |
| A score or a Cell-Gene Plot is slow on your own store | The layer it reads is stored by cell (CSR): a gene is read by scanning the whole matrix. (The demonstration store's `logged_counts` and counts layers are CSR too, but 8,090 cells read fast) | Write the layers you score or group by as CSC ({doc}`../data/preparing-a-store`) |
| A plot filtered by a table shows no points and says the filter is not applied yet | The table is closed (restored from a link or a panel set) and has not built its filter | Reopen the table, or press **Build filter** on the plot's notice |
| A shared link is cut off by a mail or chat program | Links over 8,000 characters (a large gene list); Share link says so | Save a panel set instead ({doc}`../user-guide/panel-sets`) |
| The first reads after **Refresh dataset** are slow | Refresh always makes every worker read the dataset again; a large dataset has cold caches | Expected; a user's refresh of a dataset above `limits.refresh_large_cells` waits for `limits.refresh_min_interval_large_s` ({doc}`../deployment/resource-limits`) |

## Sharing and hosting

| Symptom | Cause | Fix |
|---|---|---|
| Shared link returns "Request Line is too large" (Step 39) | A legacy `?view=` link longer than the request line gunicorn allows when it runs without the bundled configuration (4,094 bytes by default), or with `--limit-request-line` | Use Share link on this release: it puts the view in the `#view=` fragment, compressed, which never reaches the server ({doc}`deep-links`) |
| Remote users see no login (Step 43) | Server bound to localhost, or started with `--auth-disabled` or `ANNZARRO_AUTH_DISABLED=true` | Run `annzarro serve` behind a proxy, or start with `--host 0.0.0.0` and without `--auth-disabled` ({doc}`../deployment/lab-server`) |
| Login works over `http://` but not over `https://`, or the reverse | `auth.cookie_secure: true` sends the cookie only over HTTPS; behind a TLS proxy with `proxy_count: 0` the server does not see that the request was HTTPS | Leave `cookie_secure: auto` and set `proxy_count` to the number of proxies ({doc}`../deployment/authentication`) |
| Everyone is locked out after a few failed logins | Lockout is per username and client address; with `proxy_count` too low all users appear to come from the proxy's address | Set `server.proxy_count: 1` behind nginx |
| `403` with `"reason": "outside_data_dir"`. Reproduced | Hosted server (login on, or network host) and a `dataset_path` outside the data directory | Put the store under the data directory, or add its folder to `server.allowed_dirs` |
| "This server does not know the name ...", or `403` `unknown_host` | The server has no sign-in, and you opened it by a name that is not its own | Add the name to `server.allowed_hosts` ({ref}`host-names`) |
| Cannot delete or overwrite a panel set: `403`, `legacy_admin_only` or `not_owner`. Reproduced | With login on, only the owner or an admin may change a set; sets saved before owners were recorded are admin-only | Save under a new name, or ask an admin |

## Scripting the API

| Symptom | Cause | Fix |
|---|---|---|
| `413` `response_too_large`. Reproduced | The slice exceeds `max_response_elements` (10,000,000 by default) | Request one row or column, or fewer at a time ({doc}`http-api`) |
| `413` `read_too_large` | An `obsp`/`varp` request would hold more than `server.max_read_mb` in memory, e.g. several rows of a dense matrix with wide chunks | Ask for fewer rows ({doc}`http-api`); store large pairwise matrices as CSR ({doc}`../data/pairwise-matrices`); raise `max_read_mb` only if the host has the memory |
| `400` `rows_required` / `too_many_rows` | An `obsp`/`varp` request without `rows=`, or with more than 1,000 | Pairwise matrices are read by rows only: send the row(s) you need; `cols=` only filters them ({doc}`http-api`) |
| `503` `read_busy` | Large `obsp`/`varp` reads already in flight hold the worker's `server.read_budget_mb` | Retry after `Retry-After` seconds (the web client does once); rechunk the matrix by rows so a row is cheap ({doc}`../data/pairwise-matrices`) |
| `504` `remote_deadline` | One request spent all of `server.remote_request_timeout_s` (120 s hosted, 600 s single-user) on a remote store: the host answers, but too slowly, so the per-byte `remote_read_timeout_s` never fired. The connection is closed | Try again later or read from a closer copy of the store; raise `remote_request_timeout_s` only for a slow but healthy link (0 turns it off). `remote_timeout` instead means the host went silent for `remote_read_timeout_s` |
| `504` `remote_timeout` for an `https://` dataset on Windows, while the site opens elsewhere | Windows may ask the network about the site's certificate. Where a firewall lets that request go unanswered it waits about 15 s, longer than `remote_connect_timeout_s` (10 s), and other remote reads wait with it | Open it once more. If that does not help, let the computer reach Windows Update (`ctldl.windowsupdate.com`), or raise `remote_connect_timeout_s`, e.g. to 60 ({doc}`../user-guide/remote-datasets`) |
| Notice "Pairwise matrix chunking" when a dataset opens | A dense `obsp`/`varp` is chunked so that one row decompresses more than `max_read_mb` (e.g. chunks `(1000, n)` at a million cells) | Rewrite it with chunks of one to a few rows by a few thousand columns, e.g. `(1, 8192)`; the dataset structure's `pairwise_chunking` and the server log name the element |
| `400` `cap_exceeded`. Reproduced | More indices than the request's own `max_cells=` / `max_genes=` parameter | Raise or drop that parameter; the server sets no such cap itself |
| `400` `bad_indices`. Reproduced | `rows=` empty, not integers (e.g. a trailing comma from macOS `seq -s,`) or negative | Send `rows=1,2,3` or `rows=[1,2,3]` |
| `403` `admin_only` on `POST /api/v1/cache/reset` | On a shared server only admins may clear the cache | To see a changed store, use `POST /api/v1/data/refresh` (Refresh dataset), open to every user; to clear the cache, sign in as an admin |

## Diagnosing

- `GET /api/v1/data/dataset_structure?dataset_path=…` shows exactly what the server sees: keys,
  shapes and types per slot.
- Every error reply carries `error` (a sentence) and, on newer routes, `reason` (a code):
  {doc}`http-api` lists them.
- The server log is `~/.annzarro/logs/annzarro_server.log` unless `server.log_file` is set;
  every slice read is logged with its shape.
- `annzarro config show` prints the effective configuration and where each value came from.
