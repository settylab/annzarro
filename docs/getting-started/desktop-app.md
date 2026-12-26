# Desktop app

Nothing is uploaded: the desktop app opens your data on your own computer and never sends it anywhere (apart from the update check, {ref}`desktop-updates`). The rest of this page is the
technical account of how that works.

The desktop app is AnnZarro packaged with Electron: one or several windows on one server inside the app, no
separate Python installation and no login. It is the "Desktop app" arrangement of
{doc}`../deployment/modes`: one user, data on the same computer, nothing leaves it.

## Download

Standalone apps for macOS, Windows and Linux are published with each release on the
[GitHub releases page](https://github.com/settylab/annzarro/releases) of `settylab/annzarro`.
`<version>` below is the release number, for example `x.y.z`.

| System | File | What it is |
|---|---|---|
| macOS, Apple silicon (M1 and later) | `AnnZarro-<version>-macos-arm64.dmg` | disk image: drag AnnZarro to Applications |
| | `AnnZarro-<version>-macos-arm64.zip` | the same app, zipped |
| macOS, Intel | `AnnZarro-<version>-macos-x64.dmg` / `.zip` | as above |
| Windows 10/11, 64-bit | `AnnZarro-<version>-windows-x64-setup.exe` | installer, per user, no admin rights needed |
| | `AnnZarro-<version>-windows-x64.zip` | portable: unzip and run `AnnZarro.exe` |
| Linux x86-64 | `AnnZarro-<version>-linux-x86_64.AppImage` | single file: `chmod +x` it and run |
| Debian/Ubuntu | `AnnZarro-<version>-linux-amd64.deb` | `sudo apt install ./AnnZarro-<version>-linux-amd64.deb` |
| | `latest.yml`, `latest-mac.yml`, `latest-linux.yml`, `*.blockmap` | update information the app reads ({ref}`desktop-updates`); you do not need them |
| | `SHA256SUMS.txt` | checksums: `shasum -a 256 -c SHA256SUMS.txt --ignore-missing` |

```{important}
Use the latest release on that page. Older releases may lack features described in this
documentation (login, panel-set ownership, share links, the binary transfer format) and some
ship only some of the files above. The Python package ({doc}`installation`) is the alternative.
```

The app contains its own AnnZarro server, frozen with PyInstaller together with Python, numpy,
zarr, h5py, Flask, waitress and the web interface. A download is about 125 MB; the size of each
file is in the size report of that release's build. You do not need Python on the computer.

On macOS and Windows the window has no title bar of its own: the AnnZarro header is the title bar. Drag its empty part to
move the window, double-click it to zoom, and use the window buttons at the top left (macOS) or top right (Windows).
Linux keeps the normal window frame.

The app works fully offline. Python, the server and every script, style and font of the
interface are in the download; nothing is fetched at install, at first launch or later, and no
page loads anything from the internet. Remote stores (S3, GCS, HTTP) are not supported in the
app; use the Python package with the `remote` extra for those ({doc}`installation`).

## First launch

- **macOS**: open the `.dmg`, drag **AnnZarro** to **Applications**, and open it. The `.zip` holds
  the same app. (Version 0.4.x and earlier: see Older versions below.)
- **macOS with Homebrew**: `brew install --cask settylab/annzarro/annzarro` installs the app for your
  chip; the app then updates itself (`brew upgrade --cask --greedy annzarro` also does) and `brew uninstall --cask --zap annzarro` removes it with
  its settings and logs (not `~/annzarro-data`).
- **Windows**: the build is not code-signed. SmartScreen says "Windows protected your PC". Click
  **More info**, then **Run anyway**.
- **Linux**: no extra step beyond `chmod +x` for the AppImage. On Ubuntu 24.04 and later an
  AppImage that fails to start may need `--no-sandbox`.

The very first start can take longer than later ones, up to about a minute, while the system's
malware scanner (Windows Defender, or Gatekeeper on macOS apps of 0.4.x and earlier) checks the bundled
server; the loading screen counts the seconds and says so. Later starts take a few seconds. The wait is bounded: if the server has not answered after 180 s, or
the interface has not loaded 60 s after that, the window shows an error page with the reason,
the path of the log file and a **Retry** button. Starting the app again while it runs brings
the open window to the front (or opens one) instead of starting a second server. Quitting the app stops the
server; what closing a window does is under {ref}`desktop-windows`.

The app then behaves like `annzarro start` on your own computer:

- The server listens on `127.0.0.1` only, starting at port 39487 and taking the next free port
  if that one is busy, also when another program takes it while the server starts. Login is off.
- Only the app's own window can use that port. Each run makes a secret that the window sends with
  every request, and the server answers 403 to anything without it (another program on the
  computer, another user's program, a web page that points a name at `127.0.0.1`). One address
  needs no secret: `/agent`, a fixed text for agents that says nothing about your data. The address must
  also be exactly `127.0.0.1` and the port, so a request under another name is refused. A browser
  address copied from the app, or a share link pasted into a browser, therefore shows a page that
  says to use **Open in Browser** in the app, which gives that one browser access for the run
  ({ref}`desktop-open-in-browser`).
- The data folder is `~/annzarro-data` (in your home folder), created if it is missing. Put or link
  datasets directly into it; the app only reads there (except for panel sets you choose to save in a dataset, {ref}`in-dataset-panel-sets`) and creates nothing else inside it. A
  `datasets` folder from an earlier version stays as it is and is listed as before. Saved panel
  sets and everything else the app writes go to its own state folder ({ref}`desktop-files`), not
  into your data. The data folder is also the default of `annzarro start`, so the app and a
  command-line server on the same computer see the same datasets.
- **Open file or folder...** in the dataset browser and on the Welcome screen opens your system's
  dialog; choosing a `.zarr` folder or an `.h5ad` file anywhere on disk opens it directly.
- Remote stores (`s3://`, `gs://`, `http(s)://`) are not supported in the desktop app; use
  `pip install 'annzarro[remote]'` and `annzarro start` for those
  ({doc}`../user-guide/remote-datasets`).

Everything else (panels, focus, panel sets, share links, export) works as described in the
{doc}`../user-guide/index`. Share links from the desktop app contain a `127.0.0.1` address and a
path on your disk, so they only reopen in the app on the same computer.

### Older versions

macOS apps up to 0.4.x are not notarized, so macOS blocks the first launch. On macOS 15 and later,
click **Done** on the "Not Opened" message, open **System Settings > Privacy & Security**, scroll
to **Security**, click **Open Anyway** next to AnnZarro and confirm (once; right-click > Open no
longer works there). On macOS 14 and earlier, right-click (Control-click) the app and choose
**Open**.

(desktop-windows)=
## Windows, menus and closing

**Several windows.** **File > New Window** (`Cmd+N` on macOS, `Ctrl+N` elsewhere) opens another window on the
Welcome screen. All windows use the one server inside the app, and each keeps its own dataset, panels and view.
A dataset that comes from outside (a double-click, **Open Recent**, starting AnnZarro again with a path) goes to
the window that already shows it; if there is none, to the window you are in when that one shows the Welcome
screen; otherwise to a new window. **Open Dataset...** and a drop replace the dataset of the window they are used in.
Each window loads its own copy of the data, so many large datasets in many windows use that much memory. Closing a
window saves its state first.

**What closing does.**

| | Closing the last window | Quitting |
|---|---|---|
| macOS | AnnZarro stays in the Dock and its server keeps running. Click the Dock icon, or choose **File > New Window**, to get a window again. | `Cmd+Q`, or **Quit** in the Dock menu, stops the server. |
| Windows and Linux | AnnZarro quits, unless **File > Keep Running When the Window Is Closed** is ticked (off by default). | **File > Quit**, or closing the last window with the setting off. |

With **Keep Running When the Window Is Closed** ticked, a tray icon stays for the whole run. Its menu has **Open
Window**, **Open in Browser**, **Settings...**, the same checkbox and **Quit AnnZarro**; a click on the icon opens a window. The
first time you close the last window this way, AnnZarro says where it went (with **Don't show again**). Some Linux
desktops (GNOME without an extension) show no tray icon: starting AnnZarro again always opens a window. Unticking the
box removes the icon, and closing the last window quits again. macOS has no such setting: staying in the Dock is
what it does. An update found while no window is open is offered when you open one.

**Menus.** The menu bar (macOS) or the menu (Windows and Linux, below) has these menus, and every item works on the
window you are in; items that need a window or a dataset are greyed out until there is one.

- **File**: **New Window**, the open items ({ref}`below <desktop-open-dataset>`), **Agents...** (the panel of the AI agents you
  let in; left out when the configuration switches agent connections off, {doc}`../user-guide/agents`), **Refresh Dataset**, **Save Panel Set...**, **Load Panel Set...**,
  **Copy Share Link**, **Open in Browser**, **Settings...** (`Ctrl+,`; on macOS it is in the **AnnZarro** menu as `Cmd+,`), and on
  Windows and Linux **Keep Running When the Window Is Closed** and **Quit**. **Settings...** always works, with or without a
  window ({ref}`below <desktop-settings>`).
- **Edit** and **View**: the usual items, plus **Reload** and the zoom items, and in **View** **Back** and **Forward** (`Cmd+[` and
  `Cmd+]` on macOS, `Alt+Left` and `Alt+Right` elsewhere), which step through the views of the window you are in and never leave the app.
- **Panel**: **Add** and the name of each panel type your server offers (**Add Cell Plot**, **Add Gene Signature** and
  so on), and **Close All Panels**.
- **Help**: **Keyboard Shortcuts** (`Cmd+/` on macOS, `F1` elsewhere), **AnnZarro User Guide** with a link for each
  topic, **Release Notes** and **Report an Issue**; on Windows and Linux also **About AnnZarro** and the update items. On
  macOS, **About AnnZarro** and the update items are in the **AnnZarro** menu, and the Help search finds menu items
  by name. **About AnnZarro** opens a small window of its own (about 480 pixels wide) with the version, the links, the
  citation and the privacy statement: the same text as the About dialog of the web page, which it shows from the same
  source. It needs no dataset window (on macOS it opens after the last window was closed), a second **About AnnZarro**
  brings it to the front, and closing it never quits the app. While the server is not running it shows the version in a
  system message instead.

The Help links open this documentation in your browser (the pages of the version you run, or the latest release's for
a development build), so they need the internet; the app itself does not.

On Windows and Linux the window has no menu bar you can see. The **☰** button in the header (or `F10`) opens the same
menu under it. On macOS, the Dock menu has **New Window** (or **Show AnnZarro**), **Open Dataset...**, **Open in Browser** and
**Settings...**.

(desktop-settings)=
## Settings

**Settings...** opens one window of its own, titled **AnnZarro Settings**, with six panes. A second **Settings...** raises the
window that is open. It is a page of the app's own server, so it needs the server: while the server is down, **Settings...**
brings up a window with the error page instead (see {ref}`below <desktop-files>`), and an open Settings window closes with
the server. Every change takes effect at once and is kept; nothing here restarts the server except the data folder.

| Pane | What it holds |
|---|---|
| **General** | **Keep running when the window is closed** (Windows and Linux; the same setting as the **File** menu and the tray, and on macOS a line saying the app stays in the Dock). The **data folder**, with **Change...** and **Show in Finder** (Explorer, Files). **Check for updates automatically** and **Check now**. **Offer to copy panel sets saved by older versions** (takes effect at the next start). **Show all messages again**, which brings back the notices you chose to hide and the update you skipped. The log file and **Show log file**. |
| **Plots** | The starting style of new plots: point size, opacity and the two automatic settings for crowded plots. Plots you create from now on use them, in open windows too; plots already open keep their style. |
| **Privacy** | **Keep everything on this computer**, one switch that overrides the four choices below it (what gene set analysis may send, the links, the services, the species lookup). Turn it on and nothing leaves the computer for gene set analysis; the four choices then read **fixed**. |
| **Features** | Searching dataset descriptions, **Paste to focus** and its rules, whether **Refresh Dataset** is offered, whether panel sets are saved in the dataset itself (**On** or **Off**; **Off** makes datasets read-only), and the default panel set offer. |
| **Advanced** | The limits that keep AnnZarro responsive on this computer, in technical wording. You can lower a limit or raise it above its default; raising one can make AnnZarro slow or use all the memory. **Reset all** returns every limit you changed to its default. The memory budgets are shown and fixed for this version. |
| **Diagnostics** | The app and server versions, **Show log file**, memory, caches with **Clear cache**, the description search with **Rebuild Now**, and warnings about where the server keeps its state. |

A value shows **default**, **changed** (you changed it) or **fixed** (an environment variable or the configuration decides).

**The data folder.** **Change...** opens the folder dialog, then asks you to confirm. AnnZarro saves the work of every window,
restarts its server on the new folder, and every window loads again, Settings included. Cancelling, answering **Cancel**,
or choosing a folder that does not exist or cannot be read changes nothing. The choice is kept in `shell-settings.json` in the
app's profile and used at every start. If a kept folder is gone at the next start (an unplugged drive), AnnZarro says so once, uses
`~/annzarro-data` for that run and keeps your choice. The environment variable `ANNZARRO_DESKTOP_DATA_DIR`, when set, decides
the folder: the row then reads "The data folder is set by ANNZARRO_DESKTOP_DATA_DIR" and cannot be changed.

**Where the files are.** The settings of the **General** pane are the app's own and live in its profile
(`shell-settings.json`, and the files of the update and panel-set choices); the values of **Plots**, **Privacy**, **Features** and
**Advanced** are stored by the server in the app's state folder, in `auth/annzarro_admin/overlay.json`, with a record of each change in
`audit.jsonl` beside it (a support trail; no pane shows it).

**What is not here.** The desktop app does not share its server with other computers and has no administrator page: users,
access, data sources, panel switches and the public-site texts are settings of a shared server ({doc}`../deployment/admin`,
{doc}`../deployment/lab-server`). The Settings page opens only in the app's own window: **Open in Browser** gives the browser
the view, never the Settings. A browser that asks for it is told to choose **Settings...** in the app.
Who may connect as an agent is decided in **File > Agents...**; the limits of agents are in the configuration file
({doc}`../reference/configuration`).

(desktop-open-in-browser)=
## Open in Browser

**File > Open in Browser** (also in the Dock menu and the tray) shows the view you are looking at in your own web
browser, with the data, panels and filters it has.

- The browser is a **separate session**. It starts from a copy of the view; what you do there does not change the app's
  window and the other way round. Saved panel sets are shared, because the server stores them. The browser's
  own autosave and last sessions are its own.
- Access is a one-time ticket in the address (good for one use and one minute), which the server trades for a cookie that
  lasts until you quit AnnZarro. Nothing else can use the address, so pasting the address of the app, or a share
  link made in it, into a browser shows a page that says to use **Open in Browser**. A share link still opens in the app
  through **Open Link...**.
- Quitting AnnZarro (or closing its last window, when that would quit) while a browser has been given access asks once
  whether to go on, because the view open there will stop working.
- With no window open (macOS), the browser gets the bare address of the app.
- The cookie opens the view and nothing that changes the app: not the {ref}`Settings <desktop-settings>` page, and none of the
  administration routes behind it ({ref}`http-admin-owner`).

(desktop-open-dataset)=
## Open a dataset

The **File** menu opens datasets from anywhere on your computer:

- **Open Dataset...** (`Cmd+O` on macOS, `Ctrl+O` elsewhere) opens the dataset browser.
- **Open File or Folder...** (`Cmd+Shift+O`, macOS) shows one system dialog in which you pick an
  `.h5ad` file or a `.zarr` folder. Windows and Linux cannot show such a dialog, so there are two
  items: **Open .h5ad File...** (`Ctrl+Shift+O`) and **Open .zarr Folder...**.
- **Open Recent** lists the last ten datasets you opened from this computer; **Clear Menu** empties
  it. A dataset that has been moved or deleted is dropped from the list when you choose it.
- **Open Link...** (`Cmd+L` on macOS, `Ctrl+L` elsewhere) opens a share link, or the text of a panel set,
  from any AnnZarro server ({doc}`../user-guide/share-links`).
- **Refresh Dataset** reads the open dataset again, as the refresh button beside the dataset box does.
  The item is left out when the configuration sets `server.dataset_refresh: off`
  ({doc}`../reference/configuration`).

You can also:

- **Drag** a `.zarr` folder or an `.h5ad` file onto the window. A target covers the window while you
  drag; drop to open. If you drop several items, the first is opened and a message says the rest were not.
  Anything else is refused with "AnnZarro opens .zarr folders and .h5ad files".
- **Double-click** an `.h5ad` file, or choose **Open With > AnnZarro** (for an `.h5ad` file or a
  `.zarr` folder), or drop it on the app's icon in the Dock or taskbar. On macOS a `.zarr` folder stays
  a plain folder in Finder, so you can still look inside it. Linux associates `.h5ad` files only,
  because a file manager has no type for a folder.
- Start the app from a terminal with a path: `AnnZarro /data/sample.zarr`. If AnnZarro is already
  running, that window opens the dataset.

(desktop-stale-flag)=
### A file marked "open for writing"

A program that was writing an `.h5ad` file and crashed can leave a mark in the file's header that makes HDF5
refuse to open it. The app then says so in a notice, and when no program has the file open the notice has a
**Clear stale flag…** button. It asks once ("Clear the "open for writing" mark?"): it names the two risks (a
program may still be writing the file where this computer cannot see it, for example on a network drive another
computer uses, and content the crashed program did not finish is still missing) and offers **Clear the mark** or
**Cancel**. After **Clear the mark** the dataset opens again, and the notice that follows has **Undo**, which puts
the old mark back. If a program has the file open, or the storage cannot show whether one does, the notice says so
and has no button. Outside the app, `annzarro store repair --clear-write-flag FILE` does the same
({ref}`cli-store-repair`, {ref}`in-dataset-panel-sets`).

On macOS, the window's title bar shows the open dataset's file as a proxy icon (drag it into
another app, or Cmd-click the title for its folders). Datasets opened from the File menu, by drop or
through the system also appear in the Dock icon's recent items and the Windows jump list.

### An .h5ad file marked "open for writing"

A program that was writing an `.h5ad` file and crashed can leave a mark in its header that makes
HDF5 refuse to open it. The app then says so instead of showing a generic HDF5 error. When no program
has the file open, the message offers **Clear stale flag...**: it asks once, clears the mark and opens
the dataset, and **Undo** in the message puts the mark back. The Save panel set dialog has the same
action. After an interrupted panel-set save, `annzarro store repair FILE` mends the file
({ref}`cli-store-repair`; details in {ref}`in-dataset-panel-sets`).

(desktop-updates)=
## Updates

The app looks for a newer release on launch and then at most once a day while it runs. It
never downloads anything without asking: a window says "AnnZarro X.Y.Z is available" with
**Download**, **Later**, **Skip this version** and **Release notes** (the GitHub release page).
After **Download** the app fetches the update, checks it against the checksum published with
the release, and asks **Restart to update**; it then saves your open panels, closes, installs
and starts again. If you choose **Later**, the next launch offers the update again.

| Installation | What happens |
|---|---|
| macOS (dmg or zip) | updates itself |
| Windows installer (`-setup.exe`) | updates itself, per user, no admin rights |
| Linux AppImage | replaces the AppImage file in place |
| Linux `.deb` (or any non-AppImage Linux install), Windows portable zip | cannot update itself: the window says a new version is available and opens the release page, where you download the new file |

- **Check now:** **AnnZarro > Check for Updates...** on macOS, **Help > Check for Updates...**
  on Windows and Linux. This also shows an update you skipped.
- **Turn automatic checks off:** untick **Check for Updates Automatically** in the same menu.
  The choice, the version you skipped and the time of the last check are kept in
  `update-settings.json` in the app's settings folder: macOS
  `~/Library/Application Support/AnnZarro`, Windows `%APPDATA%\AnnZarro`, Linux `~/.config/AnnZarro`.
- **Turn updates off completely** (managed installs): start the app with the environment variable
  `ANNZARRO_DISABLE_UPDATES=1`. The app then never contacts GitHub; the menu item says so.
- **Privacy:** a check requests the release list and update information from `github.com`, and a
  download comes from `github.com`, which redirects to `objects.githubusercontent.com`. Nothing
  else is contacted, and the request carries no dataset, user or usage information beyond what
  any HTTPS request to GitHub reveals (your IP address and the app's user agent). The datasets and
  the server stay local either way.

```{note}
Updating starts with 0.5.3. If you run 0.5.2 or older, download
the newest release by hand once (the files above); from then on the app updates itself. macOS
updates need the notarized builds, so a build you made yourself ({ref}`building <building-the-app>`)
does not update.
```

(desktop-files)=
## Where the app keeps its files

| What | Where |
|---|---|
| Datasets (read-only, except panel sets saved in a dataset, if enabled) | `~/annzarro-data` (copy or symlink stores here), or the folder you chose in **Settings**; `ANNZARRO_DESKTOP_DATA_DIR` decides over both |
| App settings (keep running, the data folder, the notices) | `shell-settings.json` in the app's profile: macOS `~/Library/Application Support/AnnZarro`, Windows `%APPDATA%\AnnZarro`, Linux `~/.config/AnnZarro` |
| Plots, Privacy, Features and Advanced settings, and the record of their changes | `auth/annzarro_admin/overlay.json` and `audit.jsonl` in the `state` folder below |
| App log, including the server's output (`server:` lines) | macOS `~/Library/Logs/AnnZarro/main.log`, Windows `%APPDATA%\AnnZarro\logs\main.log`, Linux `~/.config/AnnZarro/logs/main.log` |
| State: saved panel sets (`panel-sets/`), server log, PID file, caches | the `state` folder of the app's profile: macOS `~/Library/Application Support/AnnZarro/state`, Windows `%APPDATA%\AnnZarro\state`, Linux `~/.config/AnnZarro/state` |
| Optional settings | `~/.config/annzarro/config.yaml`, read as by `annzarro start` ({doc}`../reference/configuration`); host, port, data directory and login are fixed by the app. `server.dataset_refresh: off` hides **Refresh Dataset** |

**Panel sets from an earlier version.** Versions before 0.7.2 saved panel sets in
`~/annzarro-data/sessions`. If that folder holds panel sets, the app keeps using it, and once per
launch asks whether to copy them to the state folder: **Copy now** copies them and reports the
result, **Not now** asks again at the next launch, **Don't ask again** stops the question (the
choice is kept in the app's settings). The copy never deletes anything; once you have checked
the new location you can delete `~/annzarro-data/sessions` yourself. The same copy runs
from a terminal as `annzarro panel-sets migrate` ({ref}`panel-sets-location`).

If the server does not start, the app shows an error page that names the log file and the data folder, and offers
**Retry** and **Choose data folder...** (the same dialog as in **Settings**). The data folder is the one setting that
can keep the server from starting, so it stays reachable when the server is down.

(building-the-app)=
## Building the app yourself

The `annzarro desktop` commands build and run the app from a **source checkout**; a pip
installation does not contain the Electron sources. You need Python (releases are built with
3.11; later versions work), Node.js LTS and npm. Each platform must be built on that platform,
because the frozen server contains native libraries of the system it was built on.

```bash
git clone https://github.com/settylab/annzarro.git && cd annzarro
pip install -e .
annzarro desktop run                    # start the app from the checkout
annzarro desktop build                  # freeze the server, then package for this platform
annzarro desktop build --platform linux # or windows, mac
```

`annzarro desktop run` uses the frozen server in `annzarro/desktop/electron/server/` if one
exists, and otherwise runs `python3 -m annzarro.cli start` (set `ANNZARRO_PYTHON` to choose the
interpreter). `annzarro desktop build --no-build-server` reuses an existing frozen server.
Packages land in `annzarro/desktop/electron/dist/`. The individual steps, a smoke test of a
built app and code-signing secrets are described in `annzarro/desktop/README.md`; every option
is in {doc}`../reference/cli`.

## Making a release

The app version is the Python package version in `pyproject.toml`. `bump_version.py` writes it
to `annzarro/__init__.py`, `annzarro/desktop/electron/package.json` and its `package-lock.json`.
CI refuses a build whose `package.json` differs, and `annzarro/tests/utils/test_bump_version.py`
checks that all of them agree.

1. `python bump_version.py <new-version>`, commit, merge.
2. Tag and push: `git tag v<new-version> && git push origin v<new-version>`.
3. The workflow `.github/workflows/build.yml` builds and smoke-tests macOS (arm64, x64), Windows
   and Linux, then creates a **draft** release with all files and `SHA256SUMS.txt`. Review it
   and publish.

A tag does more than build the apps. Both `build.yml` and `.github/workflows/release.yml` first
refuse a tag whose commit has no green full suite (L3), so a tag build can fail at its first job.
`release.yml` also publishes the Python package to PyPI on the same tag (trusted publishing, no step
of yours). Publishing the draft release runs the Homebrew cask job, which updates the cask to that
release.

To build without releasing, run the workflow by hand (Actions > Desktop apps > Run workflow, or
`gh workflow run build.yml --ref <branch>`); the files are then kept as workflow artifacts.
