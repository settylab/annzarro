# Installation

AnnZarro is a Python package with a browser interface. The package contains the server, the
command-line tool `annzarro` and the complete web interface (all JavaScript, CSS and fonts are
bundled, so the browser fetches nothing from other hosts). If you only want to look at data on
your own computer and do not want to install Python, use the {doc}`desktop-app` instead.

The ways to install: [pip](#with-pip), [uv](#with-uv), the [desktop app](#desktop-app-no-python)
(a download, or Homebrew on macOS) and [from source](#from-source).

**Requirements** (Python package; the desktop app needs none of these)

- Python 3.11 or later. The package has been installed and its server started on Python 3.11,
  3.12, 3.13 and 3.14 (macOS, arm64). Python 3.10 and older cannot install it: Python 3.10
  reached its end of life in October 2026, and AnnZarro 0.9.1 dropped it.
- zarr 2.13 or later, or zarr 3.0.9 or later. `pip install annzarro` brings zarr 3; a store written
  in zarr format 2 still opens. A server that must stay on zarr 2 needs `pip install "zarr<3"`
  ({ref}`zarr-format`).
- Login passwords: on a Python whose `hashlib` has no scrypt (one built against LibreSSL), they
  are stored as `pbkdf2:sha256`; a users file made with another Python may need
  `annzarro user passwd` ({doc}`../deployment/authentication`).
- A current browser (Chrome, Firefox, Safari or Edge).
- For the server: read access to the zarr stores you want to view. Memory depends on the chunks
  being read, not on dataset size; see {doc}`../reference/performance`.

Install AnnZarro on the machine that holds the data. For a cluster, that is the cluster, not
your laptop ({doc}`../deployment/personal-server`).

## With pip

```bash
python -m venv annzarro-env
source annzarro-env/bin/activate        # Windows: annzarro-env\Scripts\activate
pip install annzarro
```

To open zarr stores directly from S3, Google Cloud Storage or HTTP(S), install the `remote`
extra, which adds `fsspec`, `s3fs`, `gcsfs` and `aiohttp`:

```bash
pip install 'annzarro[remote]'
```

Without it, opening an `s3://`, `gs://` or `https://` dataset fails with a message naming this
extra. See {doc}`../user-guide/remote-datasets`.

To export figures from the command line, nothing extra is needed: `annzarro export` uses the Chrome, Chromium
or Edge already on the computer ({doc}`../user-guide/headless-export`). On a machine with none, such as a cluster
node or a container, the `export` extra and `python -m playwright install chromium` give it a private Chromium:

```bash
pip install 'annzarro[export]' && python -m playwright install chromium
```

To run a shared server for many users with `annzarro serve`, install the `server` extra, which
adds gunicorn (not available on Windows). The extras combine: `pip install 'annzarro[server,remote]'`.

```bash
pip install 'annzarro[server]'
```

See {doc}`../deployment/lab-server`.

```{note}
h5py 3.16 ships Linux wheels only for glibc 2.28 and newer. On an older system (Ubuntu 18.04 has
glibc 2.27, for example) pip would try to build h5py from source; install an older h5py first:
`pip install "h5py<3.16" annzarro`.
```

## With uv

[uv](https://docs.astral.sh/uv/) installs the same package faster. Either into a virtual
environment:

```bash
uv venv annzarro-env
source annzarro-env/bin/activate
uv pip install annzarro            # or 'annzarro[remote]'
```

or as a stand-alone command-line tool in its own isolated environment, which puts `annzarro`
on your `PATH`:

```bash
uv tool install annzarro
```

## Desktop app (no Python)

The packaged desktop app needs no Python and no other installation: the server, Python and the
web interface are inside the download.

### macOS with Homebrew

```bash
brew install --cask settylab/annzarro/annzarro
```

This installs the same notarized app as the download below, for your chip, on macOS 13 or later, and
skips the manual steps. The app then updates itself (`brew upgrade --cask --greedy annzarro` also does). `brew uninstall --cask annzarro`
removes the app; add `--zap` to also delete its settings, logs and caches, which include the panel sets you saved since 0.7.2 (they are kept in the app's
own state folder). Your datasets in `~/annzarro-data` are kept.

### Download

Download the file for your system from the
[latest release](https://github.com/settylab/annzarro/releases/latest) of `settylab/annzarro`
(`<version>` is the release number). Each release also has copies without the version in the
name, so these links always give the latest app:
[macOS Apple silicon](https://github.com/settylab/annzarro/releases/latest/download/AnnZarro-macos-arm64.dmg),
[macOS Intel](https://github.com/settylab/annzarro/releases/latest/download/AnnZarro-macos-x64.dmg),
[Windows](https://github.com/settylab/annzarro/releases/latest/download/AnnZarro-windows-x64-setup.exe),
[Linux AppImage](https://github.com/settylab/annzarro/releases/latest/download/AnnZarro-linux-x86_64.AppImage) and
[Linux .deb](https://github.com/settylab/annzarro/releases/latest/download/AnnZarro-linux-amd64.deb). The versioned files on the release page:

| System | File |
|---|---|
| macOS, Apple silicon | `AnnZarro-<version>-macos-arm64.dmg` (or `.zip`) |
| macOS, Intel | `AnnZarro-<version>-macos-x64.dmg` (or `.zip`) |
| Windows 10/11, 64-bit | `AnnZarro-<version>-windows-x64-setup.exe` (installer, no admin rights needed), or `AnnZarro-<version>-windows-x64.zip` (portable) |
| Linux x86-64 | `AnnZarro-<version>-linux-x86_64.AppImage`, or `AnnZarro-<version>-linux-amd64.deb` for Debian and Ubuntu |

`SHA256SUMS.txt` on the same page lists the checksums. First launch:

- **macOS**: open the `.dmg`, drag AnnZarro to Applications and open it.
- **Windows**: run the installer, or unzip and run `AnnZarro.exe`. SmartScreen may show "Windows
  protected your PC"; click **More info**, then **Run anyway**.
- **Linux**: `chmod +x` the AppImage and run it, or `sudo apt install ./AnnZarro-<version>-linux-amd64.deb`.

The app works offline and reads datasets from `~/annzarro-data` or from any `.zarr` folder you
choose. The app does not include the readers for remote stores (the `remote` extra), so `s3://`,
`gs://` and `https://` datasets do not open in it; use pip with the `remote` extra for those. Details, file locations and troubleshooting: {doc}`desktop-app`.

## From source

```bash
git clone https://github.com/settylab/annzarro.git
cd annzarro
pip install .                     # or: pip install -e .  for development
```

A build from a git checkout first downloads the pinned third-party browser libraries listed in
`scripts/vendor-assets.json` and checks each file's SHA-256, so it needs network access once. An
editable install (`-e`) that cannot download them still installs, with a warning, and the
interface is incomplete until `python scripts/vendor_assets.py` succeeds. A wheel or sdist
already contains these files.

The repository also has a wrapper script, `./annzarro-cli`, that creates a virtual environment
in `./venv` and runs `annzarro` inside it (`./annzarro-cli install`, then
`./annzarro-cli start`). It is a convenience for working in the checkout; the `pip` route above
gives you the same command. Its installer, `annzarro-install.py` (also runnable directly with
`python annzarro-install.py`), takes options the `annzarro` command of a pip install does not. These
are the common ones; `python annzarro-install.py --help` lists all of them (they also cover the
`uv` and Python to use, the virtual environment's path, `--all` and `--download-only`):

| Option | Meaning |
|---|---|
| `--no-venv` | Install into the current interpreter instead of `./venv`. |
| `--clean` | Remove an existing `./venv` first (the wrapper adds this unless `--no-venv` is given). |
| `--no-extras` | Skip the optional dependencies, including the remote-store readers. |
| `--upgrade` | Upgrade packages that are already installed. |

### Running the tests

The test suite covers Python, every JavaScript suite (`annzarro/tests/js/*.test.mjs`) and ESLint,
so it needs Node.js 22 or later in addition to Python:

```bash
pip install -e .
npm ci              # once: installs the pinned ESLint from package-lock.json
python -m pytest    # Python, JS and lint; CI runs exactly this
npm run lint        # or the JS side alone
npm test
```

Without `node` or `npm ci`, the JS and lint tests fail rather than being skipped.
`annzarro start --development` runs the server in development mode
({doc}`../reference/configuration`).

#### Running the tests on zarr format 3

The test stores are zarr format 2 by default. Under zarr 3 the same suites can run on format 3, plain or
sharded, to check that nothing depends on the format:

```bash
ANNZARRO_TEST_ZARR_FORMAT=3 python -m pytest annzarro/tests/server
ANNZARRO_TEST_ZARR_FORMAT=3-sharded python -m pytest annzarro/tests/server   # every array sharded
```

For the length of the run, `annzarro/tests/data/fixture_small.zarr` is replaced by a format 3 copy
and the stores the helpers in `annzarro/tests/zarr_compat.py` build are format 3. The original is put
back when the run ends, and also by the next run if this one was killed. Only one such run at a time can use a
checkout; a second one stops with a message naming the first. A few tests pin the format 2
fixture on purpose (its fingerprint, the format 2 raw string reader) and skip or build their own
store. Tests that change a store's metadata do it with `set_attrs`, `require_group`,
`drop_consolidated` and `consolidate` from `zarr_compat`, so they work in either format.

#### Running by layer, and finishing a stopped run

`scripts/gate.py` runs the same tests in layers: `L1` a picked subset, `L2` the tests a change
touches, `L3` everything. It runs the Python tests and the browser tests side by side, so it needs
what both need (`npm ci`, the browser libraries in `static/vendor`, Playwright with Chromium). Each run
writes its logs and the time of every test to `.gate/runs/<time>-<level>/`.

```bash
python scripts/gate.py L3                       # everything
python scripts/gate.py L3 --browser-workers 4   # browser tests in 4 processes (default: 2)
python scripts/gate.py status                   # results for this tree, and runs that did not finish
python scripts/gate.py L3 --resume              # finish the latest unfinished L3 run
```

The number of browser workers is recorded with the result. More workers need more processor time and
memory, and a loaded machine can make tests time out.

A run that was killed or timed out can be finished with `--resume`, or with `--resume <run folder>`
for a particular one. It must be the same commit, with no uncommitted or untracked files both when
the run started and when it is resumed. Stages that had ended are not run again. Of the browser
tests, only those without a result run; a test that had failed stays failed, and one that was running
when the run stopped runs again (`status` names it). The browser stage passes only if every collected
test has a result and none failed. The verdict says how many parts it was put together from.
`--resume` does not apply to `--repeat` runs, and an `L2` run resumes only with its original list of tests.

GitHub splits the browser tests into parallel jobs by the time each file takes
(`annzarro/tests/browser/durations.json`). Refresh those times from a full run after adding or
growing browser tests:

```bash
python -m annzarro.tests.shards .gate/runs/<time>-L3/durations.jsonl
```

A recording that lacks more than a fifth of the browser files is refused, and a test fails once that
many files have no time recorded.

## Check the installation

```bash
annzarro --help
```

lists the subcommands `start`, `serve`, `stop`, `user`, `admin`, `install`, `config`, `desktop`, `export`, `store`, `paths` and `panel-sets` ({doc}`../reference/cli` describes each). Then show the
configuration the server would start with:

```bash
annzarro config show
```

The first lines name the files that were read (the built-in `base.yaml` and `production.yaml`
inside the package, then `/etc/annzarro/config.yaml`, `~/.config/annzarro/config.yaml` and
`./config.yaml` if they exist). Every option is described in {doc}`../reference/configuration`.

(where-annzarro-keeps-things)=
## Where AnnZarro keeps things

Three kinds of place, kept apart. The **data directory** (`--data-dir`, by default
`~/annzarro-data`) holds your datasets, and AnnZarro is read-only there (except, if enabled, storing panel sets in a dataset; this is on in the desktop app and off on every server until it is configured, `annzarro start --allow-dataset-writes` turns it on): it can be mounted read-only,
and nothing else it writes lands under it. The **configuration** is read from the files in
{doc}`../reference/configuration`. Everything AnnZarro **writes** goes to the state directory
(`--state-dir`, `server.state_dir`; `~/.annzarro` by default):

| What | Where |
|---|---|
| Saved panel sets | `<state_dir>/panel-sets/` (`server.panel_sets_dir`; {ref}`panel-sets-location`) |
| Server log | `<state_dir>/logs/annzarro_server.log` (`server.log_file`) |
| PID file of `annzarro start --detach` | `<state_dir>/server.pid` |
| Users file and login key (only when login is enabled) | `<state_dir>/auth/users.json`, `<state_dir>/auth/annzarro_secret_key` (`auth.user_file`) |
| Admin settings, audit log and health snapshots | `annzarro_admin/` beside the users file |
| AnnZarro's key for agents (only with agent connections on; back it up, and make a new backup after `annzarro agent new-key`) | `<state_dir>/agent-identity/` |
| Caches (safe to delete, leave out of backups) | `<state_dir>/cache/` (`server.cache_dir`), plus `fingerprints/` and `freshness/` in the state directory |

What AnnZarro writes there is its owner's alone, whatever the umask: folders are made 0700 and files 0600, and folders an
earlier version left open are closed at the next start. The state directory's own mode is yours to set and is never changed.
On Windows a file takes the access list of its folder: where other accounts may read the state directory, they can read the files
directly in it too, so keep it inside your user profile, as the default is.
Panel sets in a folder a group shares (`server.panel_sets_dir`) and those written into a dataset keep what the umask gives.

`annzarro paths` prints every one of these for the configuration you give it, and says where each
value came from (a flag, an environment variable, a configuration file or the default). The
state directory can also be set with `ANNZARRO_SERVER_STATE_DIR` or its older name
`ANNZARRO_HOME`, for example to a project directory on a cluster where the home directory is
small. Under systemd, `StateDirectory=` and `CacheDirectory=` set `$STATE_DIRECTORY` and
`$CACHE_DIRECTORY`, which are used when nothing else names the directory ({doc}`../deployment/lab-server`).
When one of these directories lies inside a data directory, for example with `--data-dir ~`, the server still starts, logs a warning, shows it on the admin Health page and in `annzarro paths`, and leaves that folder out of dataset listings. Move it with `--state-dir` to silence the warning.

Panel sets saved by a version before 0.7.2 are in `<data_dir>/sessions`, and are used from there
until you copy them with `annzarro panel-sets migrate`, which never deletes anything.

Next: {doc}`quickstart`.
