# Share links

**Share link** turns what you see into a URL: the dataset, every panel with its settings, the split
layout with its sizes, and the focused cell and gene. Anyone who opens the URL on the same server
gets the same view. Nothing is stored on the server; the view travels inside the link.

## Copy a link

1. Arrange the view you want to share.
2. Click **Share link** in the header. The label changes to **Copied!** for two seconds and the
   link is on your clipboard. The button is off, with the tooltip "Open a dataset first", until a
   dataset is open.
3. Paste it into a message or a document.

Pages served over plain `http://` (a cluster node, for example) copy the link too. Only when the
browser refuses copying altogether, AnnZarro shows the link in a field under the button instead, already
selected. Press Ctrl+C (Cmd+C on a Mac) to copy it, and close the field with **×**.

```{figure} ../_static/screens/user-guide/share-fallback.png
:class: screenshot
:width: 70%
:alt: The header's Share link button (1) and, below it, a selected text field (2) holding the start of a long link.

Share link (1) and the copy field (2) shown when the clipboard is not available.
```

(share-without-account)=
### For somebody without an account

Where people sign in, an administrator, or an account an administrator allows it, gets a dialog from **Share link**. **Signed-in users
only** with **Copy link** is the link above; Enter copies it. **Anyone with this link** makes a link that opens this one dataset without an
account:

1. Type whom it is for (your list shows it) and for how many days: 7, at most 30.
2. **Only the first browser that opens it** is ticked: the link is of no use to anybody else afterwards. Whoever changes the computer, or
   signs in to an account in that browser, needs a new one. A browser has one shared dataset open at a time: the page of a second link asks
   before it closes the first.
3. Press **Make link** and copy it. It is shown once.

To come back later, the guest opens the share link again in the same browser, not the address of the dataset.

Anybody who has the link can see and copy the **whole dataset**: all cells, all columns and everything stored with them, not only your
view. They see your view first and may change it and save pictures; they get no list, no other dataset, no panel sets and no agents.

**Your links**, in the same dialog, has them in three parts: on hold, open, and ended, which opens at a press. Each says until when it works, on
which day it was last used, in how many browsers, how often its page was opened and about how much was sent; **By day** has the last two for each day.
AnnZarro does not know who that was, keeps nothing about the guest's computer here and does not count what they looked at. The page of
the link tells the guest so. From the amount sent, somebody who knows the dataset may in rare cases guess at what was loaded.
The numbers can be a minute late, and go when the link leaves the list.

If you may no longer make such links, the dialog still has your own, to end them. An administrator finds everybody's in {ref}`Admin <admin-shared-links>`.

- **End now** ends a link at once. What somebody saw or saved before stays with them.
- A link is **on hold** when the cells, genes or columns of the dataset changed, when another dataset took its place (one that differs in its values alone counts as changed values), when something in
  it is a link to a file outside of it, or when you could not share for a while. Open the dataset and look; **Resume** lets the link go on to the dataset as it is now. Changed values
  alone do not hold it as long as every array keeps its size: the guest sees them some seconds after the last one was written, in an `.h5ad` file that is saved again within a
  minute up to a minute later. More values in a sparse matrix or another number of groups hold it when that part is written anew, not always when a program makes it longer in place. Not noticed are a change deep inside `uns`, other gene names in `raw`, new entries in the `varm` of `raw`, and a change by a program that sets the files' old times again.
- Such a link opens in a browser where nobody is signed in: to try your own, take a private window. It stops working there once
  somebody signs in. Pasted into **Open link…**, it offers **Open in browser**.

The administrator's settings are in {ref}`admin-share-links`.

## What a link contains

A link has two parts:

```text
http://<server>/?dataset_path=<path on the server>#view=z1.<compressed view>
```

- `dataset_path` (query) is the dataset: its name in the server's data directory, such as
  `bm_aging_annzarro.zarr`, when it is inside it (links made before v0.4.1 hold the absolute path), the
  store's file name for a store outside it (the link you copy holds no directory of your computer; the address bar
  keeps the whole path; such a link says that its
  store lay outside, and always asks before it opens one of that name), or a remote URL ({doc}`remote-datasets`). A name relative
  to the data directory works on any server that has that store there (the tutorials' links are
  written this way, {ref}`tut-start-links`).
- `#view=` (fragment) holds the view: the focused cell, focused gene and taxonomy, the cell subset
  ({doc}`subsets`), and the layout tree (splits, pane sizes in percent, which panels have their
  controls open, and each panel's full settings, including locks, colour ranges and table
  filters). Panels created from the Welcome tile are included like any other. It also records
  the store's fingerprint and the AnnZarro version, so a link opened on another store or version
  says so ({doc}`reproducing`). If a session default plot style is set
  ({ref}`the session default <session-default-style>`), it holds that too, with only the options that
  differ from the built-in look, and the plots that are on Default stay on Default. The `z1.` prefix marks
  it as deflate-compressed JSON in base64url.

The fragment is never sent to the server, so a link does not appear in server logs and has no
server-side length limit. The grammar, and how to build a link by hand from a JSON `view`, are in
{doc}`../reference/deep-links`; every view file offered for download in this guide (for example
{download}`userguide-focus.json <../_tools/views/userguide-focus.json>`) is such a `view`.

Opening a link makes its session default style the opener's, so a plot on Default looks as it did for
the sender. A link made with no session default, whose plots are on Default, ends the opener's default
for the same reason; a link with no plot on Default leaves it alone.

A link does **not** contain data. It opens on any server whose data directory holds the same
store; if the store is not there, the link opens its layout without data and lets you choose a
store ({doc}`reproducing`).

## How long is a link?

Measured on this build with `bm_aging_annzarro.zarr`. Each count includes the server address and the
URL-encoded dataset path, 169 characters here; a shorter data directory path gives shorter links.

| View | Link length |
|---|---|
| Two cell plots ({doc}`focus-and-lock`) | 1,472 characters |
| Two cell plots, a gene plot and a cell table filtered to 319 HSCs (the landing-page view) | 1,826 characters |
| Same, table filtered to the 3,116 cells of Age = Old | 1,825 characters |
| Same, table without a filter (8,090 rows) | 1,741 characters |

A link stores each table's filter conditions, not the rows that pass them, so its length does
not depend on how many rows a table shows. Plots add a few hundred characters each. A Gene Signature
adds its gene names: about 3,400 characters at 500 gene symbols and 12,000 at 2,000.

Above 8,000 characters **Share link** adds a note under the link: "This link is long (N characters) and
chat or email programs may cut it. Save a panel set to share a large gene list reliably." The link is still
copied, and still opens when it arrives whole; a panel set ({doc}`panel-sets`) holds any number of genes.

## Open a link

There are two ways: the address bar, and **Open link…** in the app ({ref}`open-link-in-app`). Paste the link into the address bar of a browser that can reach the server (and log in if the server
asks). Links work the same when the server runs under a path prefix behind a proxy (for example
`https://lab.example.org/annzarro/?dataset_path=…`). AnnZarro opens the dataset, applies the focus and rebuilds the layout. A link takes
precedence over the panels autosaved in that browser. Opening a second link in the same tab
reloads the page and applies the new view. While it opens, each tile is a named placeholder (the panel's
title and what it will show) under the line "Opening link: <dataset>, N panels (k ready)", so you can see which
panels are still being built.

Closed panels of every type come back too, closed and ready to reopen with their settings. A plot filtered by a
table that is still closed says its filter is not applied yet until the table is reopened and built.

Once the view is open, the address bar follows it, as in a map: about half a second after you
change something (open or close a panel, change a setting, change the focus) the `#view=` part
of the address is replaced with the current view. A refresh brings back what you see now, not
the view you were sent, and the address you copy from the bar is a link to it. The address is
not touched while a dataset is loading.

**Undo and Redo step through the view**, as in a map. The two buttons left of **Focused gene** (also **Ctrl+Z** and **Ctrl+Shift+Z**,
**Cmd+Z** and **Shift+Cmd+Z** on a Mac) do what the browser's Back and Forward buttons do, and say what they undo ("Undo: close Cell Plot 2").
Each change you make adds one entry to the browser's history, and Undo (or the browser's Back button) steps to the view before it: the panel you
closed is back, the setting returns to its old value, the focused cell or gene is the previous
one. Forward goes the other way. The browser's Back button, pressed within about half a second of a change, takes that change back for good: Redo does not bring it.
**Undo** at that moment keeps the change for Redo. Changes made in one go share an entry: dragging a slider, clicking
a number box's arrows several times, typing, or an action that sets several things one after the
other. Only the panels a step changes are rebuilt or redrawn; the others, large plots included, stay as they are, also when the step opens or closes a panel or moves a split. Switching to
another dataset is an entry too, and Back returns to that dataset with the view it had. The zoom and pan of a
2D plot and the camera of a 3D plot are part of the view (`viewport2D`, `viewport3D`), so they are steps too: Back
returns the plot to its earlier zoom. Back from the first view leaves
AnnZarro for the page before it, and a reload keeps the entries. The browser keeps only the most
recent entries of a tab (about fifty in Chrome).

A link without `#view=` (`http://<server>/?dataset_path=<path>`) opens the blank dashboard of
that dataset: no panels, every panel type offered on the welcome screen. It ignores the panels
autosaved in the browser. Closing every panel also removes `#view=` from the address, so the
address is that clean link again. With no panel open the address still follows the dataset: a
switch to another one replaces `dataset_path` at once. Only an address with no `dataset_path` at all restores the
panels autosaved in this browser.

If the view cannot be decoded (for example because a mail client cut the link), AnnZarro says
"Shared view not readable" and opens just the dataset.

```{admonition} What happens on the server
:class: note
Copying a link sends nothing. Opening one costs the same requests as building the view by hand:
the dataset structure, the cell and gene names, then one vector per axis and colour of every
panel.
```

(link-asks-first)=
### A link in the address bar asks first

A link that carries a view (`#view=`), opened by typing or pasting it into the address bar, or by following it, does not load at once. It
shows the card of what it would open, the same card as **Open link…**, and asks: **Open** (focused, so one Enter), **Cancel**, and a box,
**Don't ask again in this browser**. The page behind it is the welcome screen: no dataset has been opened and no data read, so you
see what a link holds, and how many cells it would draw, before it can overload your computer.

- The card says the dataset, the panels and `8,090 of 8,090 cells × 17,226 genes`, taken from the link, with no data read.
- **Cancel** leads to the welcome screen with the link offered among your last sessions, as **Link not opened**; the address keeps the link, so a
  reload asks again.
- The tick is kept in this browser only (in its local storage), and it is undone by **Ask before opening a link from the address bar**
  at the foot of **Open link…**. It is not kept on the server and no link can set it.
- A **heavy link** asks even with the box ticked. Heavy is the rule of the question before a large load ({ref}`subset-growth-question`):
  more cells than the server shows without asking (200,000 unless its threshold is set otherwise) **and** either large-plot mode or a
  browser-memory warning. The card then says why ("Asked because this link shows 1,200,000 cells"), gives the estimated time and
  the memory, and offers **Open N cells** (a subsample, as in that question) beside **Open**; when the browser cannot hold the cells, Open is
  disabled. Once you have answered there, nothing asks again.
- It never asks on a reload, on Back or Forward, for a link without `#view=` (it opens the dataset at the server's default), or in
  the desktop app, which has no address bar (links arrive through **Open link…**, which always shows its card).
- A server can switch the question off for an ordinary link, for a demo or tutorial site whose visitors are all new:
  `ui.defaults.confirm_links: "off"` ({doc}`../reference/configuration`). A heavy link still asks.

(open-link-in-app)=
### Open a link in the app

**Open link…**, beside Share link, takes a link from any AnnZarro server or app and opens it here. In the desktop app
it is also **File ▸ Open Link…** (Cmd+L on a Mac, Ctrl+L elsewhere); **Paste link** in the Load panel set dialog opens the same
box. Paste the link into the field. As soon as AnnZarro can read it, the card a panel set has in the Load panel set dialog is drawn under
the field, from the link's view:

- the dataset, and whether it is here (**available here**, or not found, with a line saying you will choose a dataset);
- the panels as a strip of icons (a click on one lists the panels, closed ones included);
- one line with the open and closed panels, the AnnZarro version that saved the link and the server it came from, for example
  `4 open, 0 closed · saved with AnnZarro 0.8.2 · from lab.example.org`.

```{figure} ../_static/screens/user-guide/open-link-dialog.png
:class: screenshot
:alt: The Open link dialog with a link pasted in its field. Under it the card of the dataset and the panels the link would open, with the dataset marked available here, and the buttons Cancel and Open.

The Open link… dialog with a link pasted: the card under the field, with its line of open and closed panels.
```

That card is the confirmation: **Open** replaces the view you have, in the page, without asking again, and **Back** returns to
the view you had (panels, settings and dataset). A notice says where the link came from.

- Only the dataset and the view of the link are used. Its server address (scheme, host, port, and a proxy's path such as
  `/annzarro/`) belongs to the sender and is ignored; the link opens on the server or app you are in. A link made in the
  desktop app has the address `http://127.0.0.1:<port>/…`: it opens in any other app or server through Open link…, but it does not
  load in a browser on another computer, because that address is local. Pasted into a browser on the same computer it
  shows a page that says to use **File > Open in Browser** in the app, which gives that browser access to the view.
- The field also takes the end of a link (`?dataset_path=…#view=…`, or just `#view=…`) and a panel set's text, which
  shows the same Load card as an uploaded file. Quotes, angle brackets and the line breaks a mail program adds are removed.
- The store is found as it is for any link: at the path the link names. If it is not here, the layout opens without data,
  and stores of that name or with the same cells and genes, in the data directory or among your Recent datasets, are
  offered ({doc}`reproducing`).
- A link of a newer view format says "This link needs a newer AnnZarro"; a link saved by a newer version of the same format opens, and the
  notice says that settings this version does not know are ignored. A link that opens more than 24 panels lists them closed,
  as a panel set does.
- The card is the confirmation here; a link in the address bar shows the same card and asks ({ref}`link-asks-first`).
- **Paste outside a field**: a link pasted anywhere but a text box or a dialog shows a notice, "Link on the clipboard", with
  **Open** and **Dismiss**; it never opens by itself.

```{figure} ../_static/screens/user-guide/open-link-clipboard.png
:class: screenshot
:alt: A notice titled Link on the clipboard, saying what the link would open and where it is from, with the buttons Open and Dismiss.

The notice after a link is pasted outside a field.
```

The server address is read as text; nothing is requested from it.
