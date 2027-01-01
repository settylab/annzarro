# Panel sets

A **panel set** is a named, stored view: the dataset, the focused cell and gene, the cell subset,
the split layout with its sizes, and every panel with its settings, the same things a
{doc}`share link <share-links>` carries. Save panel set stores one **on the server** (in the desktop app: on
this computer), in its panel-sets folder ({ref}`panel-sets-location`), so every user of the same server sees the same
list; it can also store one in the dataset (where an administrator has allowed it) or write a file ({ref}`panel-sets-places`).
They are the way to keep views for later and to hand them to colleagues on a shared server; a
share link sends one view as a URL instead. **Load** opens a panel set exactly as its share link
would: its dataset, subset and focus, and the panels that were open when it was saved, in their
saved layout (panels that were closed when it was saved come back closed, with their settings, in the list of closed panels). Two small icon buttons beside it do less of that: load on the dataset that is open, or
only add the panels to the closed list. The three are described with the dialog's buttons under
**Load a panel set** below and in {ref}`panelsets-add`.

(panel-sets-places)=
## Where panel sets are kept

Four places can hold a panel set. The Load and Save dialogs name the place and who sees what is there, so you can tell
a set that only you have from one that every user of the server has.

| Place | What is there | Where it is stored | Who sees it | Who can change it |
|---|---|---|---|---|
| **In this dataset** | Sets saved with **Save in dataset** (where an administrator has allowed it; on in the desktop app, off on a server until configured) | Inside the dataset file (`uns/annzarro/panel_sets`) | Everyone who opens the dataset, on any AnnZarro, wherever the file goes | Whoever the server lets write into datasets ({ref}`in-dataset-panel-sets`) |
| **On this server** (the desktop app: **On this computer**) | Sets saved with **Save on this server**, uploaded files you saved, copies | The server's panel-sets folder | With login: every signed-in user of the site (a restricted user: the sets on datasets they may open). Without login: anyone who can open the site. Desktop app: you | With login: the owner or an admin. Without login: anyone |
| **In this browser only** (or **In this tab only**) | The last session and up to two earlier ones, kept automatically | This browser's storage on this computer; a site can keep it for the tab only | Only this browser; never sent to the server | This browser |
| **A file** | **Download**, and files you upload or links you paste | Your Downloads folder; nothing until you save an uploaded file | Whoever you give the file to | You |

There is no private place on a server: **Save on this server** publishes the set to every user of that site. A
download is the personal copy.

## Save a panel set

1. Arrange the panels you want to keep.
2. Click **Save panel set** in the header.
3. Type a name, for example `HSC distance and H2-Q7 fold change`. If panel sets exist already, their
   names are listed under the field as you type.

   ```{figure} ../_static/screens/user-guide/panelsets-save.png
   :class: screenshot
   :width: 70%
   :alt: The Save panel set dialog with the name "HSC distance and H2-Q7 fold change" typed in.

   Saving the two panels of {doc}`focus-and-lock`.
   ```

4. Under **Save to**, choose where it goes: **On this server** (the default), **In this dataset** or **A file on this
   computer**. Each choice says who will be able to load the set, and the button at the bottom names it:
   **Save on this server**, **Save in dataset** or **Download file**. Press it, or press Enter in the name box.
   A notice then says where the set went and who sees it.

The name is stored with spaces replaced by underscores (`HSC_distance_and_H2-Q7_fold_change`); the
server keeps only letters, digits, spaces, `_` and `-`. Saving under a name that exists already
turns **Save on this server** into **Overwrite** and says so under the name box; press it to replace the set, or
type another name. On a server with login, if the existing panel set belongs to someone else, the
dialog says so and stays open. A save, load, import or delete that the server refuses
is reported in the dialog, on the card it concerns.

### Download instead of saving

**A file on this computer**, under **Save to**, writes the panel set to a file in your browser's downloads folder
(`<name>.json`) without storing anything on the server. Use it to keep a set of your own, to send it
to a colleague, or to move it to another server. It asks for a name like Save does, but never meets
a name that is taken or a set that belongs to someone else. **Upload file** in the Load dialog
brings the file back, and it opens the same view. In the AnnZarro desktop app the download opens the
system's save dialog.

## Load a panel set

Click **Load panel set**. The dialog lists the panel sets by place, one section each, with a heading that says
who sees what is there: **In this dataset**, **On this server** (the saved sets, newest first), **In this browser only** (the last
sessions) and **From a file or a link** ({ref}`panel-sets-places`). Each heading counts its sets; the search box above the lists
filters all of them at once, and a heading then reads "1 of 4". On a server with login your own sets say **Yours**.
**Upload file** (**Open file…** in the desktop app) and **Paste link** are the buttons of the last section; the drop area opens under them, and a file
you chose says it is **not stored yet** and has **Save on this server** where a stored set has Download. **Load** on that
card opens the set without storing it; it is stored only when you press **Save on this server** (see below).

Pressing **Load** closes the dialog at once and the set opens in the page: its panels show as named
tiles with a status line, and the dataset bar says what is loading, so nothing stays covered. A
refusal (for example, no dataset to load onto) appears as a notice.

```{figure} ../_static/screens/user-guide/panelsets-load.png
:class: screenshot
:alt: The Load panel set dialog with numbered marks: the search field (1), a card (2), its badge "available here" (3), the blue Load button (4), the small icon buttons (5), the question mark in the header (6) and Upload file (7).

The Load panel set dialog.
```

- The search field (1) filters the list by name or dataset.
- Each card (2) shows the name, the dataset, one icon per panel and the date; on a server with
  login it also shows the owner. The download button exports the panel set as a JSON file; the
  bin asks "Delete panel set …?" on the card, with **Delete** and **Cancel**.
- The badge (3) says whether the set's dataset is on this server: **available here**, or **not
  found here** ({ref}`below <panelsets-missing>`). It is found by the store's path only. If it is not
  there, the badge's tooltip names the stores that may be meant, as for a {doc}`share link <share-links>`.
- **Load** (4), the one blue button, does the whole job: it switches to the set's dataset and
  opens the panels that were open when the set was saved, in their saved layout, exactly as the
  set's share link would. The panels that were open before are closed, but stay in the list under
  **Current panels**, so nothing is lost and nothing asks first.
- The small icon buttons (5) after it are, in order, two that do less than Load, then Download and the bin. Hover one for its tooltip:
  - **Load on the current dataset** (pin) keeps the dataset that is open and opens the set's panels
    in their layout there. It is disabled, with the reason in its tooltip, when no dataset is open.
  - **Add panels closed** (folder with a plus) keeps the dataset and the open panels and only adds
    the set's panels to the closed list ({ref}`below <panelsets-add>`).
- The **?** in the header (6) lists what the buttons do, with their icons, on hover or click.
- The **Download** button on each card saves that stored panel set as a `.json` file, exactly as the
  server holds it. You can download every set you can see, including those that belong to someone
  else and are locked against changes.
- **Upload file** (7; **Open file…** in the desktop app) adds a panel set from a JSON file (**Paste link** beside it takes the file's text instead: paste it and it shows the same card, see {ref}`open-link-in-app`) (also the panel-set files offered for
  download in these docs). The chosen file gets a card with the same Load button, icons and badge;
  using one of them opens the set and stores nothing. **Save on this server** on the card is the only way to keep
  it on the server, where its other users can see it.

```{figure} ../_static/screens/user-guide/panelsets-help.png
:class: screenshot
:width: 80%
:alt: The Load panel set dialog with the help popover open: a list of what the buttons do (Load, the pin, the folder-plus icon and Download), a note on Style and Style only, and a line about "not found here".

The help popover.
```

Which panels count as "open": the panels that were open when the set was saved. A set saved with
none open shows **Load (no panels were open)**: it loads the dataset and lists the panels closed,
and the notice says so. A set saved by an older version of AnnZarro holds the panels, the dataset
and the focus but no layout; Load opens the panels that were open when it was saved, laid out in
rows of two, from left to right and top to bottom.

The row of icons on a card in the opener's list of saved panel sets, in the Load panel set dialog, and on a last-session card is a button. A click on an
icon opens a list of every panel of the set with that panel's details open: its type, its inputs, the settings that differ from the
default, and whether it was open or closed in the set. It is read from the saved settings alone, so nothing is loaded and nothing is
restored by looking. **Enter** or **Space** on the strip opens the same list; **Escape** closes it (in the dialog, the first Escape closes only the list).

The welcome list, **Load saved panel set**, offers the same Load button, icons and badge on each
item, in a compact form.

```{figure} ../_static/screens/user-guide/panelsets-opened.png
:class: screenshot
:alt: After Load: the two panels side by side as saved, the diffusion distance from the HSC on the left and the H2-Q7 fold change on the right, with H2-Q7 and the HSC in the header.

After **Load**: layout, panels and focus as saved.
```

A panel set names its dataset relative to the server's data directory (`bm_aging_annzarro.zarr`), with the
store's fingerprint, so its file opens on any other server or desktop app that has the store, even
under another name: {doc}`reproducing` says how the store is found, and what happens when it is
missing or differs. A set that names the open store by another path (`bm_aging_annzarro.zarr` for
`/data/bm_aging_annzarro.zarr`) counts as the same dataset. Fields the chosen dataset lacks are marked on
each panel, and a notice names them.

(panelsets-missing)=
### When the set's dataset is not on this server

```{figure} ../_static/screens/user-guide/panelsets-load-missing.png
:class: screenshot
:width: 50%
:alt: A card with the badge "not found here" (1), the blue button "Load on the current dataset" (2), and a database icon (3) with a folder-plus, a download and a bin icon after it.

A card whose dataset is not here.
```

The badge reads **not found here** (1; its tooltip says why: not on this server, outside the data
directory this server shares, or unreadable). Switching to that dataset is impossible, so the card
changes:

- the blue button becomes **Load on the current dataset** (2): the set's panels open in their
  layout on the dataset that is open. Panels whose fields it lacks say so. With no dataset open,
  the blue button reads **Choose dataset...** and opens the dataset browser;
- the database icon, **Choose dataset...** (3), opens the dataset browser of {doc}`reproducing` (the
  stores of this server, those with the same cells and genes tagged, and a field for a path) and
  loads the set onto the store you pick, opening its panels. Close the browser without choosing and
  nothing is loaded.

A store you chose yourself (the open one, or one from the browser) is used as asked: if its cells or
genes differ from the saved ones, a notice says so instead of asking first.

(panelsets-session-style)=
## The session's default plot style

If you made a look the session default ({ref}`the session default <session-default-style>`), the panel
set saves it, with only the options that differ from the built-in look, and its card says so with a
**Style** badge (hover for which plot kinds). The panels of the set keep the look they were
saved with, and a plot saved on Default stays on Default.

- **Load**, **Load on the current dataset** and **Choose dataset** open the set's panels, and with
  them the set's default replaces the one you have. The plots on Default, the set's and yours, take
  it. **Add panels closed** leaves your default alone: nothing is opened, so nothing follows it.
- A set with plots on Default and no default of its own ends yours when it opens, so they look as
  they did when it was saved. A set with no plot on Default, including every set saved before this
  existed, loads as before and does not change your default.
- A set with **no panels at all** can still be saved, when there is a session default: it is **only a
  style**. It names no dataset and opens no panel; its card says **Style only**, shows no dataset
  badge, and has one button, **Apply style**, which makes it your session default. It is a way to
  share a house style: save it once, and everyone who loads it makes the same plots. Without a
  default, saving a set with no panels is refused.
- A share link carries the default too ({doc}`share-links`).

(panelsets-add)=
## Add a panel set to the closed panels

**Add panels closed** (folder with a plus; on every card, in the dialog and the welcome list) keeps
everything as it is (the open panels, the dataset, the cell subset, the focused cell and gene) and
only adds the set's panels to **Current panels**, each with its settings and a small
"from *set name*" tag; a notice says how many were added. A panel whose title is in use already
gets the set's name after it, for example "Cell Plot 1 (distance_three_panels)". A panel whose id is in
use already gets a new one, and a plot filtered by a table of the same set stays filtered by that
table. A panel set saved on another dataset is added without switching datasets; its panels are
tagged "other dataset" and may need other columns than the open dataset has. Nothing is replaced,
so no saved layout is offered.

## Who can change a panel set

On a local server (`annzarro start` on your own machine, login off) there is one anonymous user
and every panel set can be loaded, overwritten and deleted.

On a server with login ({doc}`../deployment/authentication`):

- Every logged-in user can list, load and export every panel set.
- Saving over, deleting or renaming a panel set is allowed to its **owner** (the user who first
  saved it) and to **admins** (users created with `annzarro user add --admin`). Anyone else gets
  "Panel set '…' belongs to *owner*; only *owner* or an admin can … it. Save your changes under a
  new name instead."
- Panel sets saved before owners were recorded have no owner and can only be changed by an admin.
  An admin can assign them to a user.
- Ownership is written by the server; an uploaded file cannot claim it.

These rules are checked by the server's test suite (`annzarro/tests/server/test_session_permissions.py`). Renaming, duplicating and assigning an owner are server endpoints
(`/api/v1/sessions/rename`, `/duplicate`, `/owner`, {doc}`../reference/http-api`) without a button in
the interface yet.

```{warning}
On a server that other people can reach with login switched off, everyone is the same anonymous
user: anyone can overwrite (after the same question) or delete every panel set, whoever saved it. The server logs a warning at startup in that
case ({doc}`../deployment/hosting-checklist`).
```

## Panel set, share link or autosave?

| | Panel set | Share link | Autosave |
|---|---|---|---|
| Stored | depends on the place ({ref}`panel-sets-places`): on a server by default `<state_dir>/panel-sets/*.json`, or in the dataset, or in a file | in the URL fragment, nowhere on the server | in your browser's local storage |
| Visible to | depends on the place: every user of the site, everyone who opens the dataset, or only whoever has the file | whoever has the URL | you, in this browser |
| Panels and settings | yes | yes | yes |
| Split layout and sizes | yes, opened by **Load** | yes | yes |
| Focused cell and gene, cell subset | yes | yes | yes |
| Reopens as | the full layout, panels open (**Load**) | the full layout, panels open | the full layout, panels open, by a reload of the tab or **Load** |

The autosave opens the dataset it was saved on when a reload restores it. When a dataset is open
already it never switches it: its panels open on the dataset that is open.

(last-sessions)=

## Last sessions

A new visit does not redraw the last session by itself: a panel set kept on "All cells" and moved
to a very large dataset could run the browser out of memory, and a page that redrew it at every
start could never be opened again. The welcome screen's **Load saved panel set** and the **Load
panel set** dialog list the last sessions: first on the welcome screen, and in their own section, **In this browser only**,
below the saved panel sets in the dialog:

- **Last session (autosaved 14:32)**, then up to two **Earlier session** entries: the sessions of
  earlier visits and other tabs, newest first, each view once. The date is added when it was not
  today.
- Under the label: the dataset and the number of panels, and the panels' icons.
- The buttons are those of a saved set: **Load** opens it as it was saved, on its own dataset; the pin loads it on the
  dataset that is open; the folder adds its panels closed; the download icon writes it as a panel set file without
  opening it or reading any data, to load later as any other. The trash icon forgets it.
- A session that **did not finish loading** says so: the tab ended while it was drawn (most likely
  out of memory), or a plot ran out of browser memory. It offers **Restore with the default
  subset**, which opens it on the dataset's default subset instead of the cells it was saved with
  ("All cells", say), so fewer cells are drawn.

Nothing is drawn until you press one of them. Once restored, the session continues as the open
view and is no longer listed apart.

When a page restores the autosave by itself is set by `ui.autosave.auto_restore`
({doc}`../reference/configuration`):

| `auto_restore` | A reload of the tab, Back or Forward | A new visit (address typed, bookmark, new tab, the desktop app's start) |
|---|---|---|
| `reload` (the default) | restores the autosave | lists it first, waits for **Load** |
| `always` | restores it | restores it |
| `never` | lists it | lists it |

Whatever the setting, a session that did not finish loading is never restored by itself, and a
reload of the tab that ended does not redraw the view in its address either. Once a session is
restored, the address names its dataset and view, so the next reload opens them from the address.
Reloading within about half a second of a change can bring the page back without it: **Load panel
set** > **Last session** has it.
A new visit to the bare address opens no dataset and starts on the server's default subset
({ref}`subset-size-carried`). A link with a view
(`?dataset_path=...#view=...`) opens what it names; the in-app refresh button (next to the
dataset) reads the dataset again and keeps the panels open. AnnZarro tells a reload
from a new visit by the tab's own history entry, which holds a random id of the page.

```{admonition} What happens on the server
:class: note
Saving writes one JSON file to the panel-sets folder; the file holds the panel settings, not
data. Loading reads it back. Each panel then requests its vectors like any new panel. The
server never writes to the dataset itself, except, if enabled, when you choose **Save in
dataset** ({ref}`in-dataset-panel-sets`).
```

(close-all-panels)=

## Close all panels and start over

Because the browser autosaves the layout, a reload brings it back and the next visit offers it.
**Close all** in the
header (next to Share link; icon only on narrower windows, tooltip "Close all panels") starts over.
It asks "Close all panels?" and offers **Close all** or **Cancel**. Close all closes every open
panel; each goes to the closed list under **Current panels**, exactly as with the panel's
own X, so nothing is lost until you clear that list.

The dialog has one tick box, off by default: **Also clear everything this site stored in this
browser and reload as a first visit**. Ticked, Close all also clears this site's local storage
(which holds the autosave), session storage, IndexedDB databases, Cache Storage and service-worker
registrations, then reloads the bare address, without `#view` or `?dataset_path`. The app starts
as on a first visit: nothing is restored from the autosave, no last session is listed, the
closed list is gone too, and so is the session's default plot style ({ref}`the session default <session-default-style>`).
Without the tick, the default stays.

The tick box is a safe way to get a full refresh. Under it the dialog says so: it is a fresh start
for this browser only, it forgets the remembered layout and settings, and nothing is deleted. Saved
panel sets (yours and other users'), datasets and files on the server are not touched. The only
panel-set-like thing it resets is the autosaved current layout, which lives in this browser.

Not affected, whichever way you answer: panel sets saved on the server, and your login. The login
is a server cookie; cookies are left alone, and AnnZarro keeps no sign-in or CSRF state in the
browser's storage. Other sites' data is never touched; the clear covers this address only.

(in-dataset-panel-sets)=
## Panel sets stored in the dataset

A panel set can live inside the dataset itself, under `uns/annzarro/panel_sets`, so it travels with the
data: whoever opens the dataset gets the sets you saved with it, and the one you mark as the dataset's
**default** is offered when the dataset opens. It is the one thing AnnZarro writes into a dataset
(AnnZarro is read-only otherwise), so it is **on in the desktop app and off on every server until it is
configured** ({ref}`dataset.panel_sets.write <policy-dataset-panel-sets-write>`). Where it is off, the **In this dataset** choice in Save is greyed out with the
reason and everything else works as before.

- **Save.** In the Save panel set dialog, choose **In this dataset** under **Save to**; the button reads **Save in
  dataset**. The row **In this dataset:** lists the sets already stored; a click fills the name. Pressing the button
  asks once what it will do (a new set, replacing a set of that name, making it the default) and writes nothing
  before you confirm. Where saving into datasets is off, or the file cannot be written, the row is still there,
  greyed out, with the reason. With no panel open there is nothing to store in the dataset.
- **Load.** The Load panel set dialog and the welcome list have an **In this dataset** section above your
  other sets. A card there has **Copy to this server** (the pin's place in the row), which keeps a
  copy on the server that stays when the dataset changes, **Download**, and **Delete**. A set that cannot be read says why on
  its card; the rest still list.
- **Default.** Tick **Use as the dataset's default** when saving. When the dataset opens, a question asks
  whether to open its default panel set (**Open** or **Not now**). Tick **Don't offer this again for this
  dataset** to stop it for that dataset, in this browser; an administrator can turn the offer off for a
  server (`ui.defaults.offer_default_panel_set`). Back returns to the view you had before.
- **What is stored.** The layout, the panels' settings and the colour and style choices, as one JSON text
  per set, at most 1 MiB each and 50 sets, 8 MiB in all. The data path and the name of the store are left
  out, so the set works wherever the dataset is. Nothing else in the file is touched, and the set does not
  change the dataset's fingerprint, so views saved earlier still find it.

**zarr stores.** The write goes to a staging folder beside the data and is swapped in by renaming a
directory, so a reader sees the old sets or the new ones, never half of either.

**.h5ad files.** HDF5 allows one writer, so AnnZarro checks first that no other program has the file open
(a program that has it open for reading or writing makes the save wait or refuses it, with the program's
name where the system shows it). A file on storage that cannot report this (some network drives) is saved
only after one extra confirmation, in the dialog, that says so; where saving is off nobody can confirm it.
While AnnZarro writes, its own reads wait a few milliseconds. The write replaces one link and flushes
before it ends. An interrupted save leaves the previous sets, and the next save or **annzarro store
repair** says what was left. Saving a set in an .h5ad file never rewrites the data: the file is changed by
adding or replacing the group of sets only, or, where the system can copy files cheaply, by saving into a
copy and swapping it in.

**A file marked "open for writing".** A program that was writing an .h5ad file and crashed can leave a
mark in its header that makes HDF5 refuse to open it. AnnZarro then says so, and in the **desktop app** the
notice has **Clear stale flag…** when no program has the file open: one confirmation (it names the two risks:
a writer you cannot see, for example on another computer using the same network drive, and content the
crashed program did not finish), then the mark is cleared, the dataset opens again, and **Undo** in the
notice puts it back. The Save dialog shows the same action beside **Check again**. Anywhere else, the
command is `annzarro store repair --clear-write-flag FILE` ({ref}`cli-store-repair`).

(panel-sets-location)=
## Where the server keeps panel sets

Panel sets are JSON files in `<state_dir>/panel-sets/` (`~/.annzarro/panel-sets/` unless the
server sets `server.state_dir`), created on the first save and readable only by the server
account. `server.panel_sets_dir` names another folder. Nothing is written into the data
directory, so it can be read-only (in-dataset saves are then refused, with the reason).

Panel sets saved by an older release sit in `<data_dir>/sessions/`. A server that finds panel sets
there, with no `server.panel_sets_dir` set and nothing yet in the new folder, keeps using that
folder: it says so in its log, on the admin **Health** page and in `annzarro paths`. Nothing moves
by itself. To move them, copy them with `annzarro panel-sets migrate` ({doc}`../reference/cli`),
which verifies every copy, overwrites nothing and deletes nothing; afterwards the server uses the
new folder, and you can delete the old `sessions` folder yourself.

If your panel sets are still in `sessions` in the data directory, run `annzarro panel-sets migrate` once: from then on a
data directory that is not mounted for a moment cannot hide them.

A set stored in the dataset can also be exported as image files from the command line, by name or as the default
set, with `annzarro export DATASET --panel-set NAME` ({doc}`headless-export`).
