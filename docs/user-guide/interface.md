# Interface

AnnZarro has one window: a header with the two focus pickers and the panel set buttons, a dataset
bar with the dataset and its size, and below it a canvas of tiles. Each tile holds one panel, of one of nine types: **Cell Plot**, **Gene Plot**, **Cell Table**, **Gene Table**,
**Gene Set Analysis**, **Gene Signature**, **Cell Grouping**, **Cell-Gene Plot** and **Cell Count Plot**. You add tiles, split them side by side or stacked, resize them by dragging, and
close them. This page walks through every control on that screen with `bm_aging_annzarro.zarr`
({doc}`../data/demo-data`).

Where the window is too narrow for the whole header, the **Focused cell** box narrows first (a long name then shows its end, and hovering gives the whole name), then the panel set buttons keep only their icons, then the **Focused gene** box narrows, and last the buttons move to a row of their own.

## The header

```{figure} ../_static/screens/user-guide/ui-header.png
:class: screenshot
:alt: The AnnZarro header and dataset bar with nine numbered controls: dataset button, refresh, gene history arrows, focused gene picker, cell history arrows, focused cell picker, Save panel set, Load panel set, Share link.

The header and the dataset bar under it. Numbers match the list below.
```

1. **The dataset button**, at the left of the dataset bar, names the open dataset (its path relative
   to the data directory, cut in the middle when it is long; the whole path is its tooltip) and opens
   the dataset browser ({ref}`dataset-browser`). The same happens with **Ctrl+O** (**Cmd+O** on a Mac),
   wherever the focus is. With no dataset open it reads "Open a dataset...". While one loads it reads
   "Opening ...". A view whose dataset is not on this server shows "No data: *name*" with **Choose...**,
   and a dataset that turned unreadable (a revoked grant, a removed store) "Not available: *name*",
   both in warning colours; the button then opens the browser to choose a dataset for the view.
   The bar goes on with the open dataset's cells (and the subset badge), genes and format
   (`zarr v2`, `zarr v3`, `zarr v3 sharded` or `h5ad`). The browser tab (and the desktop window) is
   titled with the open dataset's name, `bm_aging_annzarro.zarr · AnnZarro`.
2. **Refresh dataset**, the icon beside the button, reopens the current dataset. The server first
   re-checks the store against the disk and, if any file changed (an in-place write of values
   included), serves the change from then on, to every user; the panels then read the dataset
   again, past this browser's copies, each plot keeping its zoom and 3D camera. On your own machine,
   and for admins of a hosted server, it also clears the server's cache for that dataset. Use it
   after the store on disk changed. A site's administrator may limit the button to administrators
   or turn it off for everyone (`dataset.refresh` set to `admins` or `off`, or the server started with
   `--no-dataset-refresh`; {ref}`admin-dataset-refresh`, {doc}`../reference/configuration`). With `off`
   the button is hidden and a request for a refresh is refused, not only hidden.
   A store with too many files to check within the server's 3 s budget cannot be fully checked: the
   app then says so ("Refresh may not show every change"), because a write that only overwrote
   data chunks may not show for a user other than an admin. An admin's Refresh dataset (or a server
   restart) picks it up, and says so when it did. (In
   the browser, **Ctrl+R** reloads the page as usual; the desktop app binds it to Refresh dataset.)
3. **Previous gene / Next gene** step through the genes you focused in this session.
4. **Focused gene** is the gene every gene-dependent panel follows ({doc}`focus-and-lock`).
5. **Previous cell / Next cell** step through the cells you focused.
6. **Focused cell** is the cell every cell-dependent panel follows.
7. **Save panel set** stores the current panels, on the server, in the dataset or as a file, as you choose under **Save to** ({doc}`panel-sets`).
8. **Load panel set** opens the list of stored panel sets.
9. **Share link** copies a URL that reopens this dataset, layout and focus ({doc}`share-links`).

The **System / Light / Dark** buttons at the right end of the dataset bar set the colour
theme ({ref}`colour-theme`).

The **Dataset information** button (an "i" icon, shown while a dataset is open) sits beside the dataset
button (not numbered in the picture). It opens a dialog with the dataset's attribution (title,
licence, authors, citation with a copy button, DOI, source, contact) under **About**, its README
under **README** and its AnnData structure (cells and genes, the obs and var columns with their types,
the keys of obsm, layers and the rest with their shapes, the `uns` tree) under **Structure**. Each tab
is read when you first open it. A search box at the top of **Structure** filters it as you type, with a
regular-expression switch (`.*`) and a case switch (`Aa`). What the dataset's owner writes there is described in
{doc}`../deployment/dataset-attribution`; a dataset that records nothing says so.

**Undo** and **Redo** buttons (arrows, left of the gene history arrows, not numbered in the picture) step back and forward through the changes to the view; **Ctrl+Z** and **Ctrl+Shift+Z** do the same ({ref}`more <interface-view-undo>`).

A **Close all** button sits between Load panel set and Share link (not numbered in the picture): it closes every open panel and can also clear the browser's stored data ({ref}`close all panels <close-all-panels>`).

**Which version is this?** Hold the pointer over the app name at the top left: the tooltip reads
"AnnZarro x.y.z" (the version the server runs; a custom app name comes first, as "Lab Atlas ·
AnnZarro x.y.z"). On a server with login, the tooltip of your user name under the app name ends with the
same line. Say this version in a bug report. The desktop app shows its own, bundled version the
same way.

**About AnnZarro.** Click the app name at the top left (or focus it and press Enter) to open a
small dialog with the AnnZarro logo, the version, links to the documentation, the repository and the changelog, how
to cite AnnZarro (the paper and the software's DOI), who develops it (the Setty Lab at Fred
Hutch Cancer Center, with the Fred Hutch logo in the desktop app), and the funding statement. Escape or the close button closes it and puts focus back on the name.

(interface-agents)=
## Agents

With agent connections on, the header also has an **Agents** button. It opens the panel where you
connect an AI agent and decide what it may do: {doc}`agents`.

(colour-theme)=
## Light and dark theme

AnnZarro follows your system's light or dark setting. Switch the system setting while the page is
open and the app, plots included, switches with it. The three buttons at the right end of the dataset bar override this for this browser: **System** follows the system, **Light** and
**Dark** stay as chosen. The choice is remembered in the browser (not on the server, and not in
panel sets or share links) and applies to the login page and the admin pages too. The desktop app
follows the operating system the same way.

```{figure} ../_static/screens/user-guide/ui-dark-theme.png
:class: screenshot
:alt: The AnnZarro window in the dark theme: a dark header and panels, a cell plot coloured by cell type and a gene plot, both on a dark plot background with light axis text.

The dark theme. Plot colours (data colours) are the same as in the light theme.
```

Plots follow the theme for every colour you have not set yourself ({ref}`plot colours
<plot-colours-theme>`). Colours that show your data (palettes and colour scales) are never changed
by the theme; a very dark end of a colour scale, such as black in **Greys** or **Hot**, is hard to
see on a dark plot, so pick another map there. A figure for a paper is usually exported in the
Light theme, or with the **Publication** preset, which keeps its white background in either theme
({doc}`export`).

In the dataset bar, after the dataset button and Refresh, come the number of cells (8,090) with a
badge, **All cells**, the number of genes (16,285) and the format. Datasets with more than
200,000 cells open on a reproducible subset of 100,000 cells (the server's `ui.defaults.subset_threshold` and
`subset_size`, which an operator can change); the badge then reads **Subset · seed 0** ({doc}`subsets`).

(dataset-browser)=
## Choose a dataset

The dataset button, **Ctrl+O** (**Cmd+O**), and the **Browse datasets…** button of the welcome
screen all open the same dialog, the dataset browser. It is also what opens to choose a dataset for a
view that has none ({doc}`reproducing`) or for a panel set ({doc}`panel-sets`); its title and a banner
at the top say which.

```{figure} ../_static/screens/user-guide/ui-dataset-browser.png
:class: screenshot
:alt: The dataset browser: a search field (1), the places Recent, Pinned and Data directory (2), the path of the folder shown (3), a table of datasets with sortable column headers (4) and, on the right, the selected dataset's cells, genes, format, obs and obsm keys and the result of the store check (5).

The dataset browser with a dataset selected. Numbers match the list below.
```

1. **Search** finds datasets by name or path as you type (the **.\*** button switches to a regular
   expression, as in the gene picker). It searches the folder shown and everything below it; on
   **Recent** or **Pinned** it searches the data directory as well. Typing a path or a URL offers
   **Open** *path* as the first row. **Enter** opens the first dataset found. The filters beside
   it narrow the rows by format (h5ad, zarr v2, zarr v3, sharded), by number of cells and by
   modification date, hide the datasets that cannot be opened (the button says how many there are),
   and, when a view is open or being given a dataset, keep only the datasets that match it.
2. **Places.** **Recent** lists what you opened, newest first, including datasets in subfolders
   and remote stores; one that has since been removed, or is no longer shared with you, stays in
   the list, greyed. **Pinned** lists the datasets you pinned. **Data directory** is the folder the
   server shares; a hosted server's administrators can add more data directories, each a place of
   its own. **Remote** lists the remote stores you opened, where the server opens them
   ({doc}`remote-datasets`). Recent and pinned datasets are kept in your browser, separately for
   each server and each user.
   Clicking a dataset says at once that the click arrived: its row shows a small spinner and the
   status line reads **Checking** *name*. A dataset the server has not confirmed since the browser
   opened (a listing kept from an earlier visit, a match in the descriptions) is checked first; the
   check gives up after 2 seconds and the dataset opens anyway, and a second click on the same row
   sends nothing more. In a folder, the names appear first and the cells and genes follow as the
   server counts them (an ellipsis meanwhile). A count the server cannot give in time shows a dash
   with the reason; **Refresh** asks again. Once the dataset is opening the dataset bar says
   **Opening** *name* with a bar and **Cancel**, which keeps the dataset that was open and brings the browser back.
3. **The path above the table** is the folder shown, each part a link back. Click the empty part
   of it, or press **/** or **~** (as in the macOS and GTK file dialogs; **Ctrl+L** or **Cmd+L** also works where the web browser passes it on, which Safari does not), to type instead: a path to a dataset opens it, a path to
   a folder shows it, a URL opens a remote store, and what the server refuses is said under the
   field, with your text kept. What it accepts depends on you: a path in the data directory (on
   your own machine, any path), and a store URL only where remote stores are enabled.
4. **The table** lists folders first, then datasets, with their cells, genes, format, the date they
   were modified and, for those you opened, when. Click a column header to sort; click it again
   to reverse. The server sorts by name and by modification date before it pages, so a folder of
   thousands of datasets sorts as a whole; the other columns sort the rows loaded so far, and the
   table says so ("Sorted among 500 loaded"). It shows 200 rows at a time and **Show more** adds more.
   A dataset that cannot be opened is listed last with the reason; it is selected by a click and never opened.
   A **same cells and genes** tag marks the datasets that match the view you are choosing for.
   **Click the name** of a dataset to open it (of a folder, to enter it). A click elsewhere in the
   row selects it and fills the details pane. **Enter** and a double click open it.
5. **The details pane** (in a window wider than 1100 px; below that, the (i) button of a row opens it
   as a sheet) shows the selected dataset's path, cells, genes, format, modification date, file size
   for an `.h5ad`, where a link leads, and its obs and var columns, obsm keys and layers, read from
   the store's metadata alone, never its data. For a local zarr store it then runs the store check
   ({doc}`../data/chunking`) within a time budget (`server.dataset_details_check_budget_s`, 1.5 s by
   default) and says in one line what it found; for a remote store a **Check chunking** button runs
   it. **Open** opens the dataset, **Pin** keeps it under Pinned, **Copy path** copies its path.
   When panels are open, the pane also names the keys they use that the selected dataset lacks
   ("cell_type: missing"), so that the switch holds no surprise. A dataset that records its licence,
   citation or README ({doc}`../deployment/dataset-attribution`) shows them under these facts; the
   README and the structure open when you click their headings.

**Search descriptions** (the button beside **.\***, on by default; **Alt+D** switches it) also looks in
what each dataset says about itself: its title, description, authors, citation, licence, funding and the
first 64 KB of its README ({doc}`../deployment/dataset-attribution`). The datasets whose name matches stay
at the top; below them, under **Found in titles, attribution and READMEs**, each dataset that holds all your
words comes with its title and a few words of context, the matches marked. Words may be quoted to keep
them together ("bone marrow"); case and accents do not matter. A hit opens and selects like any row, and
its README opens on the first match. Regular expressions search names only, so turning **.\*** on switches
descriptions off, and turning descriptions on ends the regular expression. The dataset you have open is listed first among the
descriptions when it matches. A search shows 50 hits and, when more matched, a button, for example **12 more**, that
loads the next ones. The server builds the index of descriptions by itself shortly after it starts and keeps it
fresh, so there is nothing to start. While it has not read every dataset yet, one line under the field says so
("Descriptions of 120 of 3,400 datasets searched so far"; a user limited to some folders is told that some datasets are not
searched yet, without counts), and the next search shows the newer state. When all are read the line is not there.
The same search finds datasets by the names of their fields (columns, layers, embeddings and `uns` paths),
which {doc}`search` describes. The button is not there when an
administrator turned the search off ({doc}`../deployment/admin`). Remote datasets are not
searched.

**Opening it again is quick.** The browser keeps the listings it has read, the data directory and
each folder you opened, in your browser (separately for each server and each user, at most 40 listings,
the first page of each), and shows them the moment it opens while it reads them again. The list is
updated in place when the new one arrives; your search text, the selection and the scroll position stay.
**Refresh**, at the right of the filters, reads the folder shown, the places and Recent again. It turns
into **Refreshing…** with a turning icon and cannot be clicked until the read is done. If the server cannot
be reached, the list from earlier stays and a note says it could not be refreshed. A dataset that has
been removed since disappears at the next read; if you click one before that, the browser asks first
and says it is no longer available. A site set to session-only storage
({doc}`../deployment/public-site`) keeps the listings only until the tab closes.

Switching datasets does not ask: the open panels stay and read from the new dataset, and a back button
beside the dataset name ("Back to *old name*") returns to the dataset you left. It stays until the next
switch, and going back is itself a switch, so the button then offers the dataset you just left.

When you can see only some datasets (an administrator restricted your account), the places are **Your
datasets** and each folder you were given, no path above one is ever shown, and a link or panel
set that names a dataset you cannot read is opened without data with the sentence that is true
whether it is missing or just not yours. If the site names a contact (`branding.admin_contact`,
{doc}`../reference/configuration`), the banner adds "Ask *contact* for access."

### Keyboard

The browser is made for the keyboard. **Ctrl+O** (**Cmd+O**) opens it with the cursor in the search
field, so typing a few letters and pressing **Enter** opens a dataset. **Down** moves into the table, which is one tab stop: **Up**,
**Down**, **Home**, **End**, **Page Up** and **Page Down** move between rows, **Enter** opens, **Right**
enters a folder, **Left** or **Backspace** goes up one, typing letters jumps to the name that starts with
them, **/** or **~** starts a path, and **Escape** closes the dialog and puts the focus back on
the dataset button. Rows and column headers are those of an ordinary table, so a screen reader reads
a row as "short.zarr, 200 cells, 20 genes, zarr v2, modified ..."; counts and the progress of an
opening are announced politely.

All the keys are listed under {ref}`keyboard-shortcuts`.

In the desktop app **Open file or folder...** (also **Ctrl+Shift+O**, **Cmd+Shift+O**) in the browser
and on the welcome screen opens your system's dialog and takes a `.zarr` folder or an `.h5ad` file
from anywhere on disk (on Windows and Linux, whose dialogs take one kind at a time, as two buttons,
**Open .h5ad File...** and **Open .zarr Folder...**) ({doc}`../getting-started/desktop-app`).

## Pick a gene or a cell by name

1. Click the **Focused gene** box and type part of a name, for example `H2-`. A list of matching
   genes opens under the box; the line above it says how many matched (here 22). The server
   searches all gene names as you type and sends back at most 100 matches, exact matches first,
   then names that start with the text, then names that contain it, ignoring case. With more
   matches the list says "First 100 matches, keep typing to narrow".
2. Click a gene, or move to it with the arrow keys and press **Enter**. **Escape** closes the list
   and keeps the current gene.

```{figure} ../_static/screens/user-guide/ui-gene-picker.png
:class: screenshot
:width: 45%
:alt: The focused gene picker with "H2-" typed and a list of 22 matching genes, H2-K1 highlighted, with the regular-expression button (1) and the match count (2) above the list.

The gene picker after typing `H2-`: the regular-expression button (1) and the match count (2).
```

The **.\*** button (1) above the list switches to a case-insensitive regular expression, for
example `^H2-(Aa|Ab1)$`. The **Focused cell** picker works the same way on cell names; with a
{doc}`cell subset <subsets>` it lists the subset's cells first and then the dataset's others,
marked **not shown**. Because the list is fetched from the server, the pickers stay fast with
millions of names; while a search is still running the line under the box says "searching…" (or
"Building the name index…" for the first search of a very large dataset), never "No cell matches".

Every focus change, whether from a picker, a plot click or a table click, is added to the
history behind the arrow buttons. Going back and then choosing a new item discards the forward
part of the history, as in a web browser.

## Add the first panel

When a dataset is open and no panel exists, the canvas shows the Welcome tile.

```{figure} ../_static/screens/user-guide/ui-welcome.png
:class: screenshot
:alt: The Welcome tile with "Create new panel" cards for the nine panel types (Cell Plot, Gene Plot, Cell Table, Gene Table, Gene Set Analysis, Gene Signature, Cell Grouping, Cell-Gene Plot and Cell Count Plot), and a "Load saved panel set" section below.

The Welcome tile.
```

1. Under **Create new panel**, click **Cell Plot**. (The cards are the nine panel types; a server can show fewer of them, see
   {doc}`../deployment/admin`.) The tile becomes a cell plot of
   `obsm/X_umap` columns 0 and 1, coloured by `obs/leiden` (the defaults are explained in
   {doc}`cell-and-gene-plots`).
2. Below the new tile, the same set of cards appears again, so the next panel is always one click
   away. It also lists every open and closed panel under **Current panels**. Once
   tiles fill the window, this area has no room left; new panels then go into a split
   (below).

```{figure} ../_static/screens/user-guide/ui-first-cell-plot.png
:class: screenshot
:alt: A full-width cell plot titled "Cell Plot 1" with its controls open above a UMAP coloured by leiden cluster.

The first cell plot, with its controls open.
```

(interface-toolbar)=
## The toolbar row, Undo and pop-overs

Every plot, table and grouping panel keeps its actions in one **toolbar row**, in the same place: the panel's own buttons at
the left, then a gap, then **Undo** and, in a plot, **Plot options** at the right. The row is not the **modebar** (the zoom,
pan and camera buttons at the top right of a plot, which show when the pointer is over it).

| Panel | The toolbar row, left to right |
|---|---|
| Cell Plot | **3D**, **Equal aspect**, **Highlight focused cell** · **Undo**, **Plot options** |
| Gene Plot | **3D**, **Equal aspect**, **Highlight focused gene** · **Undo**, **Plot options** |
| Cell-Gene Plot | **3D**, **Swap axes**, **Cluster ▾**, **Values ▾** · **Undo**, **Plot options** |
| Cell Count Plot | **Save as grouping**, **3D**, **Values ▾** · **Undo**, **Plot options**. Save is hidden where it cannot save, 3D outside the modes that have bars, and **Values ▾** when nothing applies |
| Cell Grouping | **Add factor ▾**, **Methods ▾**, **Settings**, **Undo** |
| Gene Signature | The status row has **Methods ▾** and **Distribution**; the search row has **Search genes**, **.\*** (regular expression), **Aa** (match case) and **Tick all**; the add row has **Add as** (**Up** or **Down**, with Up/Down on), **+ GENE (focused)**, **Paste or upload**, **Add from ▾** and **Up/Down**; the list bar has **All genes** and **Selected**, **Undo** and **Clear** |
| Cell Table | **Columns**, **Methods ▾**, **Undo**, **Export CSV** |
| Gene Table | **Columns**, **Undo**, **Export CSV**, then **Score methods ▾** and **Distribution** |

None of them has a Refresh button: a panel draws what a panel opened with the same settings draws; to read values written to the
store since, use **Refresh dataset** (above).

**Undo** takes back the last change to the panel's own settings, one step at a time. Its title says what it undoes ("Undo:
change the colour"), and it is disabled, with the title "Nothing to undo", when there is nothing to undo. Changes of one kind
made close together, such as typing in a box, are one step; a panel keeps its last 50 steps; and the zoom and the camera are not
steps. The panel's Undo is its button: **Ctrl+Z** (**Cmd+Z**) is the view's Undo ({ref}`interface-view-undo`), also while the focus is
in a panel. It does not undo another panel's change, and it is not Back and Forward of the browser ({doc}`share-links`).

(interface-view-undo)=
### Undo and Redo of the view

Two buttons in the header, left of **Focused gene** and level with its arrows, take back and bring back the last change to the view: a panel opened
or closed or moved, a setting, the cells shown, the focused gene, a dataset or a link opened. Their titles name the step ("Undo: close
Cell Plot 2", "Redo: move Gene Table"); a button is dimmed when there is nothing to undo or redo. **Ctrl+Z** (**Cmd+Z** on a Mac)
undoes and **Ctrl+Shift+Z** (**Ctrl+Y**; **Shift+Cmd+Z** on a Mac) redoes, wherever the focus is, except in a text field (the field's
own undo) or an open dialog. Pressing the keys quickly takes several steps at once. Both do what the browser's Back and Forward
buttons do, so they work while a dataset or a link is still loading: the load stops and the view you had is back. In the desktop app, **Edit > Undo** and **Edit > Redo** do the same, except in a text field or a dialog, where they undo the text. The panel's own **Undo** button takes back one panel's settings only.

**Pop-overs.** The buttons marked ▾, **Plot options**, **Settings**, **Methods ▾** and a factor's **Edit ▾** open a small window
over the panel, a pop-over. It never changes the size of the panel or moves anything in it. A change in it applies at once and
is one step of Undo. It closes with its button, its **×**, **Escape** (from anywhere on the page) or a click outside it, and
**Escape** and **×** put the focus back on the button. One pop-over is open at a time, and each has the same look: sections with
a heading, a label at the left and the control at the right, and one **Reset** at the foot of a section.

(interface-symbols)=
## Aggregation symbols

A button with a symbol opens a list of aggregations (ways of combining many values into one), each shown as its symbol and its
name. A symbol means the same in every panel that has the button: a Cell-Gene Plot's **Color** and **Size**, a Gene Plot's
statistic of a cell group, a Cell Plot's gene score, a Cell Table's **Gene score** column and a Gene Table's **Cell groupings**
column. There are two lists.

**Scores**, the aggregations of a gene signature or a gene table over its genes, one number per cell:

| Symbol | Name |
|---|---|
| z̄ | **Z-score mean** |
| x̄ | **Mean** |
| Σ | **Sum** |
| Δ | **Control-adjusted** |
| g⁺ | **Fraction of genes** |
| % | **% of total** |

**Statistics of a group of cells**, one number per gene over the cells of a group or a Cell Table's cells (a Cell-Gene Plot, a
Gene Plot, a Cell Count Plot's measure and a Gene Table's **Cell groupings** column):

| Symbol | Name |
|---|---|
| ≡ | **Same as Color** (in **Height** only: the first entry of its list) |
| z̄ | **Z-score mean** (Color and Height; not Size, which cannot show a sign) |
| x̄ | **Mean** |
| c⁺ | **Fraction of cells** (the share of the cells above a threshold, 0 to 1) |
| x̄⁺ | **Mean of expressing cells** |
| Σ | **Sum** |
| σ | **SD** |
| n | **Cell count** (the cells in the group; reads no layer) |

An aggregation that cannot be computed on the layer chosen is greyed out, with the reason under it. The threshold of **Fraction
of cells** and **Mean of expressing cells** is **Expressed above** in a grouping's or table's **Methods ▾**, and in the lists
that carry a box for it **above**; the full definitions are on {doc}`cell-gene-plot`, {doc}`cell-grouping` and {doc}`gene-signature`.

(keyboard-shortcuts)=
## Keyboard shortcuts

**F1** lists them in the app. The single letters are off while you type in a field. Where a
shortcut says **Ctrl**, use **Cmd** on a Mac.

| Keys | Action |
|---|---|
| **Ctrl+S** | Save the panel set |
| **L** | Load a panel set (not over a dialog). **Ctrl+Shift+L** (**Shift+Cmd+L**) does it too where the web browser passes it on; some browsers keep it |
| **Ctrl+O** | Open the dataset browser |
| **Ctrl+Z** | Undo the last change to the view, wherever the focus is, unless you are typing in a field or a dialog is open; **Cmd+Z** on a Mac |
| **Ctrl+Shift+Z** (or **Ctrl+Y**) | Redo the change undone; **Shift+Cmd+Z** on a Mac |
| **Ctrl+R** | Refresh the dataset (the desktop app only; a web browser keeps it for reloading the page) |
| **N** | Go to the empty panel selector, or add one |
| **T** | Show or hide the controls of the panel under the mouse |
| **F** | Open the filter of the table under the mouse (or the one with the focus), showing its controls if they are hidden ({doc}`tables-and-filters`) |
| **H** | Split the panel under the mouse side by side: a new pane to its right |
| **V** | Split the panel under the mouse top and bottom: a new pane below it |
| **M** | Pick up the panel under the mouse to move it ({ref}`more <move-a-panel>`) |
| **W** | Close the panel under the mouse |
| **Shift+W** | Open the close menu of the panel under the mouse: **Close** (kept under Current panels) or **Close and delete** |
| **C** | Copy the hover label and the plot's view over a point, or the view alone elsewhere on a plot ({ref}`more <hover-copy>`); otherwise nothing |
| **Ctrl+C** | Copy the plot under the mouse as a PNG image at its size on screen, with the panel's Export Scale and Transparent background ({ref}`more <plot-options-export>`); the **C** key copies the hover label and the view, **Ctrl+C** copies the picture. Selected text, a text box and dialogs keep the browser's own copy; **Cmd+C** on a Mac |
| **Ctrl+V** | Paste a cell or gene name to focus it, a link to a dataset to open it, or a copied view onto the plot under the mouse ({ref}`more <paste-to-focus>`); not in a text box or a dialog. **F1** shows which names the site's rules accept now, and whether they accept what **C** copies; **Cmd+V** on a Mac |
| **Up** and **Down**, in a number box with arrows beside a slider | One step of the slider (the mouse wheel never changes the box); **Shift+Up**, **Shift+Down**, **Page Up** and **Page Down** ten steps |
| **Enter**, **Space**, **F4** or a letter, on a long drop-down | Open its searchable list |
| **F1** | List the keyboard shortcuts |
| **Escape** | Close the open dialog |
| **Alt+D**, in the dataset browser | Switch the search of descriptions on or off |
| **/** or **~**, in the dataset browser | Type a path or URL (the key is the first character of the path; **Ctrl+L** also works where the web browser passes it on) |
| **Shift** and **Esc**, drawing a line filter in a table | **Shift** snaps the line to multiples of 45°; **Esc** drops the line and leaves the tool |

**T**, **H**, **V**, **M** and **W** act on the panel under the mouse pointer. With the pointer
outside every panel they act on the panel that holds the keyboard focus, and failing that on
the panel nearest the middle of the window; **W** is the exception and does nothing then, so
that it never closes a panel you did not point at.

**Long menus can be filtered.** A drop-down with more than 10 entries (the columns of a dataset, the groups of a grouping) opens
with a **Filter** field. Type part of a name, or several parts in any order; **Up** and **Down** move over the entries that
match, **Enter** chooses, **Escape** closes without a change, and the current entry is checked. On a closed drop-down, **Space**,
**Enter**, **F4**, **Alt+Down** or typing a letter opens it (on a Mac the arrow keys do too). Touch screens keep their own menu.

## Tile controls

```{figure} ../_static/screens/user-guide/ui-tile-header.png
:class: screenshot
:alt: A tile header with five numbered parts: the editable title, the toggle-controls chevron, split horizontally, split vertically and close.

A tile header.
```

The six dots at the left of the header are the **grip** that moves the panel ({ref}`move-a-panel`).

1. **Title.** Click it and type to rename the panel. The title is saved with the panel and
   shown in panel sets.
2. **Toggle controls** (chevron) shows or hides the panel's controls. Hide them to give the plot
   the whole tile; your settings are kept. A Gene Signature or Cell Grouping tile has no such
   chevron: it is an editor, all controls, and is always shown whole.
3. **Split side by side** puts a new, empty pane to the right of this tile, an equal neighbour: a row of
   three panels is three equal panels, however they were split.
4. **Split top and bottom** puts a new, empty pane below this tile. On a panel as wide as the page it
   adds a new row below it (on the last row, the chooser at the bottom of the page is that place and is
   shown and focused).
5. **Close** removes the tile. Its settings are kept under **Current panels**.

In a very narrow tile (a header under about 150 px) the buttons that split the tile and show or
hide its controls give way to one **...** button, which opens a menu with the same three actions;
the grip, the title and **Close** stay.

The keys for these buttons are in {ref}`keyboard-shortcuts`.


(move-a-panel)=
## Move a panel

Drag a panel by the grip at the left of its header, or by the free part of the header, and drop it
where you want it. While you drag, the panel fades and one blue rectangle shows where it would
land; nothing in the layout changes until you let go. The rectangle follows the pointer from
place to place.

| Over | The panel lands |
|---|---|
| The left or right of a panel in a row | next to it, an equal neighbour: a row of three panels becomes four equal panels (the preview shows the slot it gets) |
| The top or bottom of a panel in a stack, or across a split (the top of a panel in a row of panels) | in the same way along the stack, or splitting that panel's place in two |
| The top or bottom of a panel as wide as the page | in a new row above or below it (the same as the edge of the row below) |
| An empty pane (**Add new panel**) | in the pane, in place of the selector |
| The top or bottom edge of a row of panels (the band is 24 px), or the bar between two rows | in a new full-width row there |
| The selector at the bottom of the page | in a new row at the end |
| Two panels that already share a split, on the far side of the other | in the other's place: the two trade places and keep their sizes |

A drop that would change nothing (on the panel itself, or on the side of its neighbour it is
already on) shows no rectangle and does nothing. A side is not offered when the new half would be
narrower than 240 px. The page scrolls while the pointer is near the top or bottom edge of the
panels, so a place off screen can be reached.

Without a mouse drag:

- **Click the grip**, move the pointer, and **click** a place. Click the grip again to give up.
- **Press M** over a panel (or **Enter** or **Space** on its grip). The arrow keys move the rectangle to
  the nearest place in that direction, **Enter** or **Space** drops, and **Escape** cancels. A screen
  reader is told each place, for example "Left of Cell Plot 2".

**Escape**, a release outside the panels or on the panel itself, switching to another window or
Back all end the move without a change.

A move is one step of Back and Forward, like closing or splitting a panel: **Back** puts the panel where it was and **Forward** moves it again. Back rebuilds the arrangement, so a plot that changes size is fitted again once. A move
keeps everything the panel has: its settings, its drawn plot, a table's scroll position, the
tables and plots that refer to it. A panel that is still loading carries on loading while you move
it. Moving a large plot makes it fit its new size once, which takes a moment on millions of
points; moving it between two places of the same size costs nothing.

## How panels share space

The page is a list of **rows**. A row has its own height, and the page scrolls: a row is not squeezed
by the window. The panels of one row share its width. The line under a row resizes that row; the line
between two panels moves just those two, and no other panel of the row changes. A stack of panels with
nothing beside it is rows, so the line under the bottom panel always resizes the bottom panel. Beside
another panel, a stack keeps its proportions when the row grows.

When the last panel beside a stack closes, the stacked panels become rows of their own in one step.
Links, panel sets and autosaves made by earlier versions open in this form with the same arrangement; a
stacked pair that used to share one row now has a row each, at least 360 px tall, so the page may be a
little longer.

## Split and resize

1. In the tile header, click **Split side by side**. The tile shrinks to the left half and the
   right half shows **Add new panel** with the same cards.

   ```{figure} ../_static/screens/user-guide/ui-split-selector.png
   :class: screenshot
   :alt: The cell plot on the left half; the right half shows "Add new panel" with the cards of the nine panel types, and a Current panels section.

   After Split side by side: the new pane waits for a panel type.
   ```

2. In the right pane, click **Gene Plot**. A gene plot opens there: genes at `varm/PCs`
   columns 0 and 1 in 2D (press **3D** to add column 2), coloured by `var/highly_variable`.

   ```{figure} ../_static/screens/user-guide/ui-two-panels.png
   :class: screenshot
   :alt: Two tiles side by side, a cell UMAP coloured by leiden on the left and a gene plot of varm PCs coloured by highly_variable on the right.

   A cell plot and a gene plot side by side, controls hidden.
   ```

3. Drag the thin bar between the two tiles (the split handle) left or right to change their
   widths. A vertical split has a horizontal bar that you drag up or down. Splits nest: split
   either tile again to build a grid.

   ```{figure} ../_static/screens/user-guide/ui-split-handle.png
   :class: screenshot
   :width: 45%
   :alt: Close-up of the boundary between two tiles with the split handle outlined.

   The split handle (1) between two tiles.
   ```

Plots fill their tile and resize with it (a plot is at least 260 px tall; a smaller tile
scrolls). The pane sizes are stored as percentages in panel layouts and share
links, so a shared layout opens with the same proportions on any screen.

## Loading, and stopping a load

A share link or a loaded panel set shows what it is opening from the start: each panel appears as a
named tile ("Cell plot · UMAP · colored by cell_type") with a status line, and the dataset bar
carries one line ("Opening link: pbmc.zarr, 4 panels (2 ready)") until everything is drawn. Nothing is
covered: the header, the dataset browser and the other panels stay usable while it loads, and
choosing another dataset ends the load you no longer want. Only the controls that depend on data
still being read (a panel's axis and colour pickers) are off until it arrives.

While a panel reads its data or builds its plot, one line along the top of the plot says what
it is doing, with the amount ("Reading 95.6M cells…", "Drawing 95.6M cells…", "Recoloring 95.6M cells…"), a bar and a **Cancel**
button. Large plots are drawn one at a time; one that has to wait says "Waiting for another drawing to finish…". A table says the same ("Reading 8,090 rows…"). The line comes a quarter of a second after the load starts, so a quick load shows
nothing. An old plot or table stays as it is, with a badge **Updating…** in its bottom bar (click it for the sentence and **Cancel**).

**Cancel** stops that panel's requests and the work on them, and leaves only that panel changed:
other panels go on loading.

- A panel that already showed a plot keeps it, with a tag **Loading canceled** at the right of
  its status line. The plot may not match the controls (you had changed the colour, say). Click
  the tag and press **Load** to read the data again.
- A panel with nothing shown yet, and a table whose rows were not read, shows
  "Loading canceled" with a **Load** button.
- A gene set analysis section has its own **Cancel**; it returns to what it showed before.

Changing what a panel shows stops the load it is running without a click: another x, y, z or
colour, a new subset or part, another dataset, the cell or gene it follows, or closing the panel.
The old requests are cancelled, and a late reply never replaces the newer view. A request that
another panel also needs keeps running for that panel.

Two limits. The server finishes a read it has started (a request already being served is not
interrupted; it stops sending when the browser has gone), so Cancel frees the browser and the
connection at once and the server shortly after. And once a plot is handed to the drawing
library (the last step, after the data is downloaded and arranged), the draw runs to its end:
**Cancel** acts on the downloads and decoding before it, which are the long part of a very large
plot.

## Close, reopen and duplicate panels

1. Click **Close** on a tile. The neighbouring tile takes over its space.
2. To bring it back, split any tile (**Split side by side** or **Split top and bottom**). The new
   pane lists the closed panel under **Current panels**, in the **Closed** group; open
   panels are listed there too, in the **Open** group. (When the last tile is closed, the Welcome tile
   shows the same list.)

   ```{figure} ../_static/screens/user-guide/ui-reopen.png
   :class: screenshot
   :alt: The "Current panels" section of a new pane, listing "Cell Plot 1" under Open and "Gene Plot 1" under Closed, with a "Clear closed panels" button.

   Gene Plot 1 was closed; Cell Plot 1 is open. Each row says what the panel shows.
   ```

3. A click on a row takes you to that panel. On a closed panel (a dashed row, with a **Reopen**
   button) it brings the panel back with all its settings, in that pane. On an open panel
   (**Go to**) it scrolls to the panel's tile, outlines it for a moment and puts the keyboard
   focus in its title; nothing is created, and the list stays open.
4. **Duplicate** (the two squares) opens a **copy** of that panel with a new title, for an open
   and for a closed panel. Clicking a row never makes a copy. Long names wrap to two lines and
   are cut after that; hover the name to read all of it. Above twelve panels a group shows its
   first twelve (**Show all**), and a filter field finds a panel by its name or type.
   The second line of a row says what the panel is ("X_umap · color cell_type", "42 genes").
   The **i** button (**Details**) lists a panel's inputs and the settings that differ from the
   defaults, which panels it uses and which use it, and where it came from. It is read from the
   saved settings, so it works for a closed panel too and loads no data and makes no panel.
5. The trash button on a closed row forgets that panel. A closed panel that other panels use (a signature a plot colours
   by, a grouping a plot or table reads) asks first: the button turns into **Delete?** with the question under the row
   ("Delete 'T cell score'? 2 plots and 1 table use it."), and a second press deletes it. Escape, moving the focus or a few
   seconds put it back. A closed panel nothing uses is deleted at once. **Clear closed panels** forgets all
   closed panels: the first press turns the button into "Delete all N closed panels?", the second
   (within a few seconds) deletes them. Either way a notice, "Panel deleted", offers **Undo** for 10 seconds: it brings the
   panel (or every panel of the clear) back under its own name and settings, so what used it finds it again.

### Close and delete

A click on a panel's **X** closes it and keeps it under Current panels, as before. To remove it for good, hold the X for
about half a second (a ring fills around it), or right-click it, or press **Shift+W** over the panel: a menu offers **Close**
and **Close and delete**. A hold alone never deletes. A panel that other panels use asks first ("Delete 'Cell types'? 2 plots
and 1 table use it."). After a delete a notice offers **Undo** for 10 seconds.

## The browser remembers your last layout

AnnZarro autosaves the view (dataset, focus, layout and every panel's settings) to the browser's
local storage every 10 seconds and when the page is closed. A reload of the tab reopens that view
as it was. A new visit (the server's address typed or bookmarked, a new tab, the desktop app's
start) draws nothing by itself: the welcome screen lists the last session first, with
**Restore** ({ref}`last-sessions`).

The address bar names the open dataset (`?dataset_path=bm_aging.zarr`, its path in the data
directory), with or without panels, however it was opened: the dataset browser, the back button
beside its name, a panel set, **Restore**, the desktop app. A reload therefore opens the same
dataset. The bare address (no `dataset_path`) opens no dataset, unless the data directory holds
only one, and the welcome screen offers the last sessions, the recent datasets and **Browse
datasets…**. The desktop app reopens the dataset opened last when it starts. This copy lives only in your browser. To keep a layout or give
it to someone else, use {doc}`panel-sets` or {doc}`share-links`. Opening a share link always wins
over the autosaved layout. The interval and the restore behaviour are set under `ui.autosave` in
the configuration ({doc}`../reference/configuration`).

```{admonition} What happens on the server
:class: note
Opening a dataset costs a handful of small requests: the dataset structure (which keys exist in
obs, obsm, obsp, layers, var, varm, varp and uns) and the cell and gene names. No matrix values are read until a panel asks for a vector. Splitting, resizing, closing
and reopening tiles are handled in the browser and send nothing to the server; a reopened panel
reads its data again, usually from the browser's cache.
```
