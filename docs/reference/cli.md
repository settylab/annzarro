# Command-line interface

The package installs one command, `annzarro`. All output below is from `annzarro <command> --help`.

```text
annzarro [-h] [--config CONFIG] [--debug] [--version] {start,stop,user,admin,install,config,desktop,export,store,paths,panel-sets,serve} ...
```

| Global option | Meaning |
|---|---|
| `--config FILE` | Configuration file, layered over the built-in defaults and the system, user and project files ({doc}`configuration`). Must exist. `start`, `serve`, `user`, `admin`, `paths`, `panel-sets migrate` and the `config` subcommands also accept it after the subcommand (`annzarro user --config FILE add ...`). |
| `--debug` | Debug logging; a failing command also prints its traceback. |
| `--version` | Print `annzarro <version>` (the installed version) and exit. |

## `annzarro start`

Start the server in the foreground, served by waitress with HTTP keep-alive (a plot's many requests share a few connections). Debug mode (`server.debug`) and HTTPS use Flask's development server (Werkzeug).

```{cli-usage} start
```

| Option | Meaning |
|---|---|
| `--host HOST` | Address to bind (`server.host`, default `127.0.0.1`). Any address other than `127.0.0.1`, `localhost` or `::1` turns login on and confines paths to the data directory. |
| `--port PORT` | Port (`server.port`, default 8000). |
| `--data-dir DIR` | Data directory (`server.data_dir`, default `~/annzarro-data`, created if missing). `~` is expanded; a relative path is taken from the current directory. |
| `--state-dir DIR` | State directory (`server.state_dir`, default `~/.annzarro`): where the log, PID file, users file and caches go. Better kept outside the data directories: inside one, the server logs a warning at start-up and leaves the folder out of dataset listings. |
| `--allow-dataset-writes` | Turn on `dataset.panel_sets.write` (`server.dataset_panel_sets.write: all`) for this run: users may save panel sets inside the datasets ({ref}`in-dataset-panel-sets`). A warning is printed at start. Without login only. `annzarro serve` has it too. |
| `--no-dataset-refresh` | Turn the **Refresh dataset** button off for this run (`server.dataset_refresh: off`): it is not shown to anyone and the request is refused ({ref}`admin-dataset-refresh`). `annzarro serve` has it too. |
| `--idle-stop MINUTES` | Stop the server after this many minutes without a request (`server.idle_stop_min`, default 0: never). A request to `/api/v1/health` does not count. `annzarro panel-sets open --start` starts its one-dataset server with 120. |
| `--auth-disabled` | Login off, even on a network address. There a `SECURITY` warning is logged and the header shows "No login". |
| `--no-browser` | Do not open a browser. Also implied by the environment variable `ANNZARRO_HEADLESS`. |
| `--detach` | Start the server in the background and write its PID to `<state dir>/server.pid` (`~/.annzarro/server.pid` by default), mode 0600. |
| `--development` | Use the `development` defaults (Flask debug mode with the reloader and interactive debugger, CORS on, login off, DEBUG logging). Never on a reachable host. |
| `--config FILE` | As the global option. |
| `--venv-path PATH` | Accepted for the desktop app's launcher; has no effect. |

(cli-override-flags)=
The **override flags** are `--config`, `--host`, `--port`, `--data-dir`, `--state-dir`, `--allow-dataset-writes`, `--no-dataset-refresh`, `--idle-stop` and `--auth-disabled`: the options above that change the configuration for one run. `annzarro paths`, `annzarro panel-sets migrate` and the `annzarro config` subcommands take the same set, so they show what `annzarro start` with those flags would use.

Without `--development` the server uses the `production` defaults. Examples:

```bash
annzarro start --data-dir ~/annzarro-data                      # laptop
annzarro start --no-browser --port 8765 --data-dir /data/stores  # behind an SSH tunnel
annzarro start --config site.yaml --detach
```

For a lab server use `annzarro serve` instead.

## `annzarro serve`

Start the production server: gunicorn with the bundled configuration
(`annzarro.server.gunicorn_config`) on the hosted WSGI factory, for a {doc}`lab server
<../deployment/lab-server>`. It needs the `server` extra (`pip install 'annzarro[server]'`) and
does not run on Windows; use `annzarro start` there.

```text
annzarro serve [--config CONFIG] [--host HOST] [--port PORT] [--workers N] [--threads N]
               [-- GUNICORN_ARGS]
```

| Option | Meaning |
|---|---|
| `--config FILE` | Site configuration file; default `$ANNZARRO_CONFIG`. Must exist. |
| `--host HOST`, `--port PORT` | Address to bind (`server.host`, default `127.0.0.1`; `server.port`, default 8000). |
| `--workers N` | Worker processes (`server.workers`; default twice the CPUs plus one, at most 4). |
| `--threads N` | Threads per worker (`server.threads`, default 4). |
| `-- ARGS` | Everything after `--` is passed to gunicorn, e.g. `-- --timeout 120`. |

The flags override the configuration files and `ANNZARRO_*` variables. Unlike `annzarro start`,
the server is hosted whatever the host: login is on unless the configuration says
`auth.enabled: false` (or `ANNZARRO_AUTH_DISABLED` is true), and dataset paths are confined to
the data directory. Before it starts, the command prints the URL, workers and threads, whether
login is on and the configuration file in use, then replaces itself with gunicorn, so the process
you started is gunicorn's master: SIGTERM stops it, SIGHUP reloads it, and systemd or a pid file
see the right process. It is shorthand for

```bash
gunicorn -c python:annzarro.server.gunicorn_config "annzarro.server.wsgi:create_wsgi_app()"
```

which keeps working.

## `annzarro stop`

```{cli-usage} stop
```

Stop a server started with `--detach`. It reads `server.pid` in the state directory
(`~/.annzarro` by default) and
signals that process only if the file is yours and the process is your own `annzarro start`;
otherwise it refuses and removes the stale file. It sends SIGTERM, waits 15 s, then SIGKILL. A
server started in the foreground has no PID file; stop it with Ctrl+C. Exit status 1 when there
is nothing to stop. Name the server's state directory with `--state-dir`, `ANNZARRO_SERVER_STATE_DIR`
(`ANNZARRO_HOME`) or the `--config` file that sets `server.state_dir`.

## `annzarro paths`

```{cli-usage} paths
```

Print where annzarro reads and writes, and why each location is what it is: the configuration
files considered (found or not), then the data directory and any extra data directories, the
state directory, users file, admin state, log file, PID file, panel sets directory and cache. Each
location is followed by its origin: a flag (`flag --state-dir`), an environment variable
(`environment variable ANNZARRO_HOME`), a configuration key with its file, or the default. It takes
the {ref}`override flags <cli-override-flags>` of `annzarro start`, plus `--env` and `--format`, so `annzarro paths --config site.yaml` shows what that server
would use. A state, panel-sets or cache directory inside a data directory is listed under "Warnings"; the
exit status stays 0.

## `annzarro panel-sets migrate`

```{cli-usage} panel-sets migrate
```

Copy the panel sets of an older install from `<data_dir>/sessions/` to `server.panel_sets_dir`
(by default `<state_dir>/panel-sets/`). Each copy is compared byte for byte with its original. The
command writes nothing into the data directory, never overwrites a different file already in the
new folder (it reports a conflict and exits 1), never deletes anything and can be run again: files
already copied are reported as identical. `--dry-run` lists what would be copied and writes
nothing. Once the new folder holds panel sets the server uses it; the command then prints that you
can delete the old `sessions` folder. Run it with the same `--config` and {ref}`override flags <cli-override-flags>` the server uses. See
{ref}`panel-sets-location`.

## `annzarro panel-sets schema` and `check`

```{cli-usage} panel-sets schema
```

Print what a panel set may contain: every panel type, key, allowed value, default and limit, as JSON (the default) or compact
Markdown (`--markdown`). `TYPE` limits it to one panel type. It reads the schema file that ships with AnnZarro and needs no
dataset, server or browser. Exit status 0, or 2 for a name that is no panel type.

```{cli-usage} panel-sets check
```

Check a panel set before anything is drawn: the document, each panel's configuration against the schema, and the dataset's own
columns, matrices and names. `SET` is a file, the name of a set stored in the dataset, an `https://` address, a share link or a
figure's recipe. `--strict` counts warnings as errors, `--write FILE` writes the set in normal form when there is no error, and
`--render DIR` then opens it once in a headless browser and writes the images (`--window`, `--yes` and `--timeout` belong to
`--render`). Exit status 0 for no error, 1 for errors, 2 when the input cannot be used, 3 for no browser and 4 for a deadline. The
findings and what to do about each are in {ref}`the agents page <agents-check-findings>`.

## `annzarro panel-sets spec`

```{cli-usage} panel-sets spec
```

Print, as JSON, what the plots of a set show: for each element of each plot its source, its steps with their parameters and the rule
of each step with its math, after the findings of `panel-sets check`. It needs no browser and draws nothing. `--panel ID` narrows it to
one panel and what it is computed from, and `--no-numbers` leaves out the numbers the data decides and reads no data. The numbers are
not computed in this version. Exit status 0 for printed, 1 when the set has errors (the specification is printed too) and 2 when the
dataset, the set or the panel cannot be used. How to read the answer is on {ref}`the agents page <agents-plot-spec>`; an agent calls
the tool `plot_spec`.

(cli-panel-sets-handoff)=
## `annzarro panel-sets link`, `save` and `open`

```{cli-usage} panel-sets link
```

```{cli-usage} panel-sets save
```

```{cli-usage} panel-sets open
```

Three ways to hand a panel set to a person, for a program or an agent that wrote it. `SET` is anything `--panel-set`
of `annzarro export` takes: a file, a name stored in the dataset (`dataset:NAME`), a share link or
an `https://` address. What goes into a link or a dataset is cleaned as a pasted link is: the places the set names
(the store's path and name) are dropped.

| Command | What it does | What the person decides |
|---|---|---|
| `link` | Prints `?dataset_path=…#view=…`; with `--base`, the whole address. `dataset_path` is the dataset's path inside the data directory of the configuration, else its absolute path. With `--base` the dataset must be inside that data directory (a path of your computer is never put into an address for another server); otherwise the command is refused. A link longer than the page takes (1,000,000 characters) is refused: use `save` or hand over the file. | Opening it shows the link card: **Open** or **Cancel**. |
| `save` | Stores the set in the dataset (`uns/annzarro/panel_sets`) as **Save in dataset** does: same cleaning, limits and atomic write. A name that exists is refused unless `--overwrite`; `--default` makes it the default set. It acts as the owner of the file, so `dataset.panel_sets.write` (what a site lets its visitors do) does not apply. | Running the command on one's own file. The default set is offered when the dataset opens. |
| `open` | Opens the link in the default browser on your running local AnnZarro: a server whose record (`server.json`) is in your own state directory, whose process is alive and yours, and whose data directory holds the dataset. A program that only answers on the port does not count. With none, nothing is started or opened: it prints the address it would use and the command, and reports `not_running` (exit status 0). `--start` starts one for this one dataset: `127.0.0.1` on a free port the system chooses, **no sign-in** (other users of the computer can open the dataset while it runs), a private folder `<state>/hand-off/<id>/data` holding one link to the dataset as its data directory, stopping after 2 hours without a request (`--idle-stop 120`); a second `--start` for the dataset uses it, and the output says how to stop it (`annzarro stop --state-dir <dir>`). The started server uses none of your configuration or `ANNZARRO_*` variables (the setting that lets visitors write panel sets into a dataset is pinned off); agents are off on it. The browser is given a small private file (mode 0600) that sends it on to the link, so the link is in no program's arguments. `--print` prints the address (the configured port, nothing is probed; a started server takes another, free one) and starts and opens nothing; it cannot be combined with `--start`. | The link card. |

With `--json` each prints one object instead: `link` `{"link"}`, `save` `{"name", "key", "created", "default", "bytes"}`, `open`
`{"url", "server", "browser_opened", "note"}`; a failure prints none and explains itself on standard error.

Exit status 0, or 2 when the set or dataset cannot be used or the write is refused. From Python:
`annzarro.agent.handoff.link`, `save` and `open`.

## `annzarro agent` and `annzarro mcp`

```{cli-usage} agent check
```

```{cli-usage} agent connect
```

```{cli-usage} agent unlock
```

```{cli-usage} agent fingerprint
```

```{cli-usage} agent new-key
```

```{cli-usage} mcp
```

The agent's side of a connection, for a program that talks to AnnZarro on a person's behalf.

With the address and the `AZC1-...` string of a prompt, `connect` makes a key for this agent and prints a request code. The
person pastes the code into AnnZarro, and the same command, run again, connects. Neither text is secret. The agent uses AnnZarro's
encrypted port where it can reach it, else the page's port with every message signed; `check` with the same two arguments says
which. An agent on the encrypted port does not go back to the page's port until it is given a new prompt. Its key stays in
`~/.annzarro-agent/agents/` (mode 0600; `ANNZARRO_AGENT_HOME` names another folder). Two agents on one computer need two
names (`--name`), and `mcp --connect URL --name NAME` is the MCP server of one of them. With `--local` or `--app` no code is
needed: the person presses **Allow**. Another AnnZarro with the same instance id but a key of its own gets files beside these. It
takes their place only at the same address, and `connect` says so.

`fingerprint` prints how agents recognise the AnnZarro you run (`AZS1-...`, not secret).

With `--instance` instead of the string a connection is made {ref}`the old way <agents-old-way>` and has a token. `check` then
says which hop to a server fails and sends no code and no secret. `connect` pairs and saves a token (mode 0600) in
`~/.annzarro/agents/`; the person then presses **Allow** in AnnZarro. `--local` pairs with an AnnZarro you started on
this computer without a code, after the server and you have proved to each other that you share the run file.
`--app` does the same with the desktop app running on this computer. `unlock` prints the one-time key for the Agents panel. `new-key` gives the AnnZarro you run a new key
({ref}`what each form does <agents-new-key>`). `mcp --connect` is a stdio MCP server that forwards to
`URL/mcp` with the saved token.

- `--instance` is the instance id from the Connect text: give all 32 hexadecimal characters. 8 or more are accepted
  (for `--local` and `unlock` as a prefix of a running server's id), with a warning that a short id is a weak check.
- `--cert-sha256` is the fingerprint of the server's certificate. It alone decides: the chain and the host name are
  not checked, and the fingerprint is compared before anything is sent. There is no option that turns certificate
  checking off.
- A token is sent only on a connection whose far end proved, on that connection, that it is the AnnZarro the token
  belongs to: by its certificate (HTTPS), or by the run file where you can read it (plain loopback). Plain loopback
  without a readable run file sends no token. Plain HTTP beyond this computer sends one only to a server that says it takes
  agents over it (sign-in on) and proves, on that connection, that it holds it; this does not protect against someone who can
  read or relay the network traffic. A connection that ended is never
  reopened silently; the next one proves itself again.
- Over plain HTTP beyond this computer, `connect` sends a code only where `hello` says the request came over plain HTTP and
  pairing is open, which is a server with sign-in; it then prints the one-sentence note on the shorter lifetime.
- `connect` with a code is refused, before anything is sent, on a loopback address through a proxy, and on plain loopback: where the run file is readable use `--local`; where it is not, the saved token could not be used (no token goes over plain loopback without a run file), so no code is spent and the command says "The code was not sent" and why: run it on the machine where AnnZarro runs, or use the https address. A pin (`--cert-sha256`) or `--ca` with an `http://` address is refused.
- The default name shown to the person is `AnnZarro bridge`; `--name` changes it.

## `annzarro user`

Manage the users file named by `auth.user_file` ({doc}`../deployment/authentication`). The
`user` commands read the same configuration as `annzarro start` (the `production` defaults plus
your files, including `ANNZARRO_CONFIG`). With `ANNZARRO_CONFIG` set as for the server they edit
its users file directly; otherwise pass the file: `annzarro user --config site.yaml add ...` or
`annzarro --config site.yaml user add ...`.

| Command | Meaning |
|---|---|
| `user add [--username NAME] [--password PW] [--admin]` | Add a user. Prompts for missing values; the password twice. `--admin` lets the user change any shared panel set, reassign its owner, clear the server's dataset cache and, with the default `server.arbitrary_paths: admins`, open any dataset path the server account can read. No dataset writes. Admins can also manage users in the admin interface ({doc}`/deployment/admin`). To confine admins, set `server.arbitrary_paths: local-only`. Exit 1 if the user exists. |
| `user list` | Print each username and whether it is an admin. |
| `user passwd [--username NAME] [--password PW]` | Change a password (prompted for if omitted). Ends the user's existing logins and their agents. |
| `user set-admin [--username NAME] [--no-admin] [--force]` | Grant admin, or revoke it with `--no-admin`. Revoking the last admin is refused unless `--force`. |
| `user remove [--username NAME] [--force]` | Remove a user. Exit 1 if there is no such user, or if it is the last admin (`--force` allows it; the server is then left without an admin). |
| `user unlock [--username NAME] [--address ADDR]` | Clear a user's failed-login lockouts, for one client address or all of them. |
| `user access NAME [--restrict\|--unrestrict] [--grant PATH] [--grant-stores-in DIR] [--revoke PATH] [--show]` | Restrict a user to the folders, stores and remote prefixes granted to them, or show what they see ({doc}`/deployment/authentication`). A running server applies it at once; each change is audited. Admins are never restricted. Exit 1 for an unknown user, a path outside every data directory, or a grant that is not there to revoke. |

A running server sees every change without a restart. The rule that at least one admin remains is
checked on the stored users file under its lock, the same one the admin page uses, so it holds
even when the command line and the web run at the same time; `--force` skips only that rule.
Every change is also recorded in the admin audit log with `via: cli:<account>`. Run the commands as
the account that owns the users file's directory (`sudo -u <server account> annzarro user ...`); as
another account they refuse (except `list`), because the files they would create could not be
written by the server.

## `annzarro admin audit verify`

Check the hash chain of the admin audit log ({doc}`../deployment/admin`). Prints the range of
sequence numbers and the number of records and exits 0 when the chain holds; otherwise names the
first record that no longer fits and the problem (`tampered`, `truncated` or `head_unreadable`) and
exits 1. It reads the same configuration as `annzarro user`.

## `annzarro config`

| Command | Meaning |
|---|---|
| `config show [--format yaml\|json] [--env production\|development] [override flags]` | Print the merged configuration, every source considered (loaded, not found, ignored) and, at the end, each value not taken from the built-in defaults with its origin. Keys the schema marks sensitive (`auth.secret_key`, `server.cert_file`, `server.key_file`) are masked ({doc}`configuration`). Exit 1 if the result is invalid, but it is printed anyway. The YAML output can be saved and used with `--config`. |
| `config validate [--file FILE] [--env ...] [override flags]` | Validate the merged configuration, or with `--file` one file layered over the built-in defaults. Exit 1 on errors. |
| `config info [--env ...] [override flags]` | Print the loaded sources, the `ANNZARRO_*` environment variables and the command line. Secret values (variables setting a sensitive key or naming a secret, password, token or credential; `--password` arguments) are masked. |
| `config init [--output FILE] [--force]` | Write a copy of the built-in `base.yaml` (default `./config.yaml`; refuses to overwrite without `--force`). Comments are not kept. |

The override flags are those of `start` ({ref}`override flags <cli-override-flags>`): `--config`, `--host`, `--port`,
`--data-dir`, `--state-dir`, `--allow-dataset-writes`, `--no-dataset-refresh` and `--auth-disabled`, so `annzarro config show --host 0.0.0.0` shows what `annzarro start --host
0.0.0.0` would run with (including `auth.enabled: true  <- derived:non-loopback host`).
`--env` defaults to `production`, like `start`.

## `annzarro install`

Create a virtual environment and install AnnZarro's server requirements and an editable
install of the source checkout into it. Meant for a source checkout (`./annzarro-cli install`
uses it); with pip or uv you do not need it.

| Option | Meaning |
|---|---|
| `--venv` / `--no-venv` | Create and use a virtual environment (default) or install into the current interpreter. |
| `--venv-path PATH` | Where to create it (default `venv`). |
| `--no-uv` | Use pip even if `uv` is found. |
| `--upgrade` | Upgrade packages that are already installed. |

## `annzarro desktop`

Build and run the Electron desktop app. Works only from a source checkout with Node.js and npm
(from a pip installation the command stops with an error saying so)
({doc}`../getting-started/desktop-app`).

| Command | Meaning |
|---|---|
| `desktop run [--icon PNG]` | Run the app in development mode. |
| `desktop build [--platform windows\|win\|mac\|macos\|linux\|all] [--rebuild] [--no-build-server] [--icon PNG]` | Freeze the server with PyInstaller, then build installers into `annzarro/desktop/electron/dist/` (default: current platform). `--no-build-server` reuses the frozen server in `annzarro/desktop/electron/server/`. |
| `desktop icons --icon PNG [--desktop-icons] [--web-icons] [--all]` | Generate app icons and web favicons from one high-resolution PNG, using the `icon-<size>.png` files beside it for the exact sizes (needs Pillow). |

## `annzarro export`

Write the plots of a panel set as PNG, SVG, JPEG or WEBP files, as each plot's **Export** button would, using the
Chrome, Chromium or Edge already on the computer ({doc}`../user-guide/headless-export`). No driver is installed;
the `export` extra only fetches a private Chromium for a machine that has none.

```text
annzarro export DATASET [--panel-set SET] [--panels SEL] [--format FMT[,FMT]] [--out DIR|FILE] [options]
annzarro export DATASET --from FIGURE [--out FILE]
annzarro export DATASET [--panel-set SET] --list
```

| Option | Meaning |
|---|---|
| `DATASET` | The dataset: a `.zarr` directory or an `.h5ad` file. |
| `--panel-set SET` | Where the set comes from: a name in the dataset, a `.json` file, an `https://` address, or a share link with `#view=` (decoded locally). `file:PATH` and `dataset:NAME` force one reading. Default: the dataset's default set; an error that lists the sets if it has none. |
| `--from FIGURE` | Take the set, and its one panel, from the recipe in an exported PNG or SVG. |
| `--panels SEL` | `open` (default), `all` (also closed plots), or tile ids and titles; `*` and `?` match several. Repeat or separate by commas. |
| `--format FMT[,FMT]` | `png` (default), `svg`, `jpeg`, `webp`. Several give one file each from one drawing. |
| `--out DIR\|FILE` | A directory (default `.`): `<panel id>.<ext>`, or `<panel id>_<title>.<ext>`. Or a file name ending in `.png`, `.svg`, `.jpg` or `.webp`; several plots give `<stem>-<panel id>.<ext>`. |
| `--width PX`, `--height PX`, `--scale N`, `--background transparent\|opaque` | Replace the panels' own Export settings for every selected panel. |
| `--no-clobber` | Refuse, before drawing, to replace a file. |
| `--list` | Print the dataset's panel sets, or with `--panel-set` the set's panels (id, type, open or closed, title), and exit. No browser is started. |
| `--json` | Print one JSON document (browser, panel set, written, skipped, failed) instead of the paths. |
| `--quiet`, `--verbose` | Only errors on standard error; or also the browser, the server's log and page errors. |
| `--allow-other-store` | Export even from a dataset with other cells or genes than the set was saved on. |
| `--yes` | Answer yes when a panel asks whether to load more cells than its guard allows. |
| `--timeout S` | Seconds each plot may take, from being opened to its files (default 600). The whole run is bounded too, by `S x (panels + 2) + 120` seconds. |
| `--browser PATH` | The Chrome, Chromium or Edge to use. Default: `ANNZARRO_BROWSER`, then what is installed, then Playwright's cache ({doc}`../user-guide/headless-export`). |
| `--no-sandbox` | Start the browser without its sandbox (containers, root). Only for data you trust. |
| `--gpu` | Draw on the GPU instead of SwiftShader: faster, not bit-identical. |
| `--config FILE` | A site configuration for the run's own server, so a figure matches the deployment it was made for. |
| `--store DATASET` | The older form, `annzarro export SOURCE --store DATASET --out FILE`: still works, and will be deprecated at 1.0. `--panel ID` is its spelling of `--panels ID`. |

Exit status: 0 every selected panel written; 1 at least one failed (the others are written); 2 the input cannot be
used; 3 no browser, or it did not start; 4 a deadline passed.

(cli-store-check)=
## `annzarro store check`

Report what in a store's layout makes AnnZarro slow, before you serve it. It reads metadata only
(shapes, dtypes, chunks, attributes, the consolidated metadata) and no chunk, so it takes about a
second even on a store of 95.6 million cells. It works on local directories and on `s3://`,
`gs://` and `http(s)://` URLs (read-only; `pip install 'annzarro[remote]'`), and on zarr format 2
and 3, sharded or not.

```text
annzarro store check STORE [--json] [--fail-on {info,warning,slow,never}] [--config FILE] [--max-read-mb MB]
```

| Option | Meaning |
|---|---|
| `STORE` | A zarr store: a directory or a URL. An `.h5ad` file is refused. |
| `--json` | Print the report as JSON (schema `annzarro-store-check/1`, below) instead of text. |
| `--fail-on SEVERITY` | Exit 1 when a finding is at or above this severity: `info`, `warning`, `slow` (default) or `never`. |
| `--config FILE` | Configuration file (or `ANNZARRO_CONFIG`): its `server.max_read_mb` is the read limit to judge `obsp`/`varp` rows against. |
| `--max-read-mb MB` | The same limit, given directly; overrides the configuration. Default: the server's own default for this machine (5% of memory, 256 MB to 4 GB). |

The text report lists every 2-D array (encoding, shape, dtype, chunks and shards, the bytes one
gene column and one cell row read), then each finding with its severity, **what it costs in
AnnZarro terms** and **how to fix it** with anndata or zarr. For example:

```text
[SLOW] sparse_wrong_direction: X
  X is CSR (1,000,000 x 5,000, 101,000,000 non-zeros) and is read by gene column.
  Cost: Each gene click reads every non-zero value of X: ~771 MB (about 101 ms warm and local,
        longer over a network), against ~16 MB from CSC.
  Fix: sp.csc_matrix(adata.X) ... adata.write_zarr(path + ".new")
```

Severities: `slow` is a layout that makes a click take seconds, or that the server refuses (a
CSR `X` at atlas size, whole-gene chunks of a dense layer, `obsp` rows over `max_read_mb`,
metadata that is out of date or missing on a remote store); `warning` costs noticeably;
`info` is worth knowing. The numbers that decide them are in one module
(`annzarro/core/layout_thresholds.py`), and the `obsp`/`varp` test is the server's own function,
so the command and the server's open-time notice do not disagree. Findings (`code`):

| Code | What it finds |
|---|---|
| `sparse_wrong_direction` | A gene column read from CSR (`X`, layers) or a row read from CSC (`obsp`, `varp`): every stored index is scanned, about 1 ns per non-zero. |
| `sparse_cell_direction` | `X` or a layer in CSC: gene columns are cheap, but a Gene Plot coloured by it and a table column of a named cell's expression read a cell row, which scans every non-zero (`info`; `warning` from 1 GB). |
| `dense_chunk_shape` | A dense `X` or layer whose chunks make a gene column or cell row decompress 8 times (`warning`) or 16 times (`slow`) what chunks following the matrix's aspect ratio would ({doc}`../data/chunking`). |
| `pairwise_row_read` | A dense `obsp`/`varp` whose row read holds more than the read limit: focusing a cell is refused. The same test as the server's `pairwise_chunking` notice. |
| `float64` | A float64 array of 16 MB or more (`warning` from 256 MB). |
| `chunk_too_large`, `chunk_too_small` | Chunks over 32 MB uncompressed, or under 64 KB in an array of 1,000 chunks or more (guidance: about 2 MB). |
| `obs_string_column`, `categorical_wide_codes`, `categorical_unique` | `obs`/`var` columns that are plain strings (100,000 rows or more), categoricals with 32- or 64-bit codes where 8 or 16 bits do, or with nearly as many categories as rows: each use reads and decodes all of it. |
| `index_full_read` | A name index of 10 million names or more, or one chunk of over 5 million: the first name search decodes all of it. |
| `unconsolidated`, `stale_consolidated` | No `.zmetadata` (every node is a separate read: slow on NFS, `slow` on a remote store), or one that no longer matches the store. |
| `unsharded_many_chunks`, `many_files` | A zarr format 3 store without shards and with 50,000 chunks or more, or any store with 100,000 chunk files or more. |
| `not_anndata` | No `X`, `obs` or `var` (an interrupted write). |

`--json` prints one object:

| Key | Content |
|---|---|
| `schema`, `annzarro_version` | `"annzarro-store-check/1"` and the version that ran. |
| `store`, `remote`, `zarr_format`, `consolidated`, `nodes`, `files`, `max_read_mb` | The store as opened, its format, whether it has consolidated metadata, how many groups and arrays and chunk files (shards when sharded) it has, and the limit used. |
| `arrays` | One object per 2-D array: `element`, `encoding` (`dense`, `csr`, `csc`), `shape`, `dtype`, `chunks`, `shards`, `gene_column_bytes`, `cell_row_bytes`, `gene_column_seconds`, `cell_row_seconds` (sparse only), `severity` (`ok` or the worst finding). |
| `findings` | Most severe first; each has `code`, `severity`, `element`, `summary`, `cost`, `fix` and a `details` object with the numbers. |
| `counts`, `worst` | Findings per severity, and the worst severity (`ok` when none). |
| `fail_on`, `failed` | The `--fail-on` given and whether it was met. |

Exit status 0 when no finding is at or above `--fail-on`, 1 when one is (so
`annzarro store check atlas.zarr && deploy` is a gate), 2 when the store cannot be opened.
`store rewrite` does not exist yet: the fixes are snippets to run yourself.

(cli-store-describe)=
## `annzarro store describe`

```text
annzarro store describe DATASET [--json] [--stats [--stats-budget SECONDS]] [--gene NAME [--layer L]] [--about] [--config FILE]
```

One document that says what is in a dataset, for a person writing a panel set or for an agent: the numbers of cells
and genes; X and each layer with shape, dtype, sparsity and what they probably hold (`matrix_kind`: `counts` from an
integer dtype or a layer called `counts`, `log` from `uns["log1p"]`; the values are not read, so it is a hint and says
on what it rests); the obs and var columns with kind, number of categories, the first labels and whether `uns` has a
colour for each; obsm, varm, obsp and varp; the tree of `uns` by name; the panel sets stored in the dataset and the
default one; and the numbers that decide how it opens here (the subset threshold and size, the large-plot threshold, the
level limits, the memory guard). It reads metadata only, never a matrix.

| Option | Adds |
|---|---|
| `--stats` | Cells per level of each categorical column (the 50 largest, with the total and the missing count) and min, max and missing count of each numeric column of obs and var. It reads columns, never a matrix, and stops starting columns after `--stats-budget` seconds (default 10): the reply then says `"capped": true` and how many columns it did not start. A string column, or one with more than 10,000 categories, is not read and says why. |
| `--gene NAME` | Whether the gene is in the var index (an exact match, else one that differs in case only) and min, max and the fraction above zero of its one column of X, or of `--layer L`. |
| `--about` | The dataset's own text: attribution fields and README. Without it none is returned. |

Text that comes from the dataset (column names, labels, set names) is cut at 100 characters and has control characters
removed. In `--json` it appears only as a value, never as a key, and the sentences the tool writes (`note`) never quote
it. A dataset's text is still written by whoever made the file: an agent should treat it as data. Exit status 0, or 2
when the dataset cannot be read as AnnData. The same document comes from Python:
`annzarro.agent.describe_dataset(dataset, stats=False, gene=None, layer=None, about=False)`.

(cli-store-repair)=
## `annzarro store repair`

```text
annzarro store repair [--yes] [--state-dir DIR] [--clear-write-flag | --restore-write-flag]
                      [--copy-to NEW.h5ad] [--no-lock-check] FILE.h5ad
```

Mends an .h5ad file after a save of panel sets into it went wrong ({ref}`in-dataset-panel-sets`). The data
(`X`, `obs`, `var`, ...) is never touched.

- Without a flag it finds the lowest group under `uns/annzarro/panel_sets/sets` that cannot be read, unlinks it
  and links an empty group in its place, and says what was lost: the panel sets, the sets and the
  attribution, or all of `uns`. It asks first (`--yes` does not). It is refused while another program has
  the file open (`--no-lock-check` repairs anyway on storage that cannot tell; dangerous). When HDF5 cannot
  remove the damaged group in place, nothing is changed and `--copy-to NEW.h5ad` writes a repaired copy.
- `--clear-write-flag` clears a stale "open for writing" mark in the file's header (a program that wrote the
  file crashed; HDF5 then refuses to open it). It changes the five bytes of the flag and the header checksum,
  only when no program has the file open and the header checksum is valid, and keeps the old bytes in the state
  directory; `--restore-write-flag` puts them back (refused if the file changed since). Check that no program
  on another computer is writing the file first: where the storage cannot show locks, the command refuses.
- `--state-dir DIR` is the server's state directory, so the command takes the same lock as a running server.

## `annzarro store annotate`

Record a dataset's attribution and README in a local zarr store, without loading its matrices.
AnnZarro shows them behind the dataset's information button and in the dataset browser
({doc}`../deployment/dataset-attribution`).

```text
annzarro store annotate STORE [--title T] [--description D] [--license L] [--license-url U]
                        [--citation C] [--doi DOI] [--author NAME]... [--source-url U]
                        [--contact C] [--attribution A] [--from-json FILE] [--readme FILE]
```

| Option | Meaning |
|---|---|
| `STORE` | A local zarr store (format 2 or 3). A remote store is refused; an `.h5ad` file is annotated with anndata (`adata.uns["annzarro"] = {...}`). |
| `--title`, `--description`, `--license`, `--license-url`, `--citation`, `--doi`, `--source-url`, `--contact`, `--attribution` | The fields of `uns["annzarro"]`. `--license` takes an SPDX identifier (`CC-BY-4.0`) or text. |
| `--author NAME` | An author; repeat for several. |
| `--from-json FILE` | A JSON object of fields with the richer forms (`funding`, `contacts`, an object for `license` ...); the options above override it. The command writes the schema marker (`schema_version` 1.1) and refuses a value the reader would not use ({ref}`dataset-info-schema`). |
| `--readme FILE` | A Markdown file (UTF-8, at most 256 KB), stored as `uns["README"]`. |

Only the fields you give are written, and the other `uns` entries stay; run it again to change
one. A consolidated store is consolidated again afterwards. It prints what it wrote; exit status 0
on success, 2 when the store or the README file cannot be used (the message says why).

## Environment variables

| Variable | Effect |
|---|---|
| `ANNZARRO_<SECTION>_<KEY>` | Sets any configuration key, e.g. `ANNZARRO_SERVER_PORT=9000`, `ANNZARRO_SERVER_CACHE_MEMORY_MB=1000`, `ANNZARRO_AUTH_ENABLED=true`, `ANNZARRO_AUTH_SECRET_KEY=...`, `ANNZARRO_SERVER_HOSTED=true`, `ANNZARRO_SERVER_WORKERS=2`, `ANNZARRO_SERVER_ALLOWED_DIRS=/a,/b` (comma-separated list). Variables that name no key are listed as "ignored" by `config show`. |
| `ANNZARRO_REMOTE_STORES`, `_ALLOWLIST`, `_CREDENTIALS`, `_CONNECT_TIMEOUT`, `_READ_TIMEOUT`, `_REQUEST_TIMEOUT`, `_CHUNK_CACHE_MB` | Override the `server.remote_*` keys ({ref}`config-environment`). |
| `ANNZARRO_AUTH_DISABLED` | `true`, `yes`, `1` or `on`: login off, as `--auth-disabled`, for `annzarro start` and gunicorn alike. Any other value leaves login as configured. |
| `ANNZARRO_SERVER_STATE_DIR`, `ANNZARRO_HOME` | State directory instead of `~/.annzarro` (`server.state_dir`; `--state-dir` wins over both, and the two must not name different folders) (log, PID file, default users file and login key, and `freshness/`, the datasets' generations behind every ETag). Give each server on a host its own: one server's start invalidates the ETags of every server sharing the directory, so their browsers fetch everything again ({ref}`several services on one host <lab-server-several>`). |
| `ANNZARRO_HEADLESS` | Any value: never open a browser. |
| `ANNZARRO_BROWSER` | The browser `annzarro export` draws with, when `--browser` is not given (a path that does not exist is an error). |
| `ANNZARRO_EXTERNAL_REQUESTS` | `off`, `ask`, `on` or `none`: overrides `integrations.external_requests`, whether the Gene Set Analysis panel may contact external services. Any other value is ignored. |
| `ANNZARRO_CONFIG` | Configuration file used when `--config` is not given, by every `annzarro` command and by the WSGI entry point (gunicorn). `--config` wins if both are set. |
| `ANNZARRO_ENV` | `production` (default) or `development`, for the WSGI entry point. |
| `XDG_CONFIG_HOME` | Moves the user configuration file `~/.config/annzarro/config.yaml`. |
