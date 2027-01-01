(headless-export)=
# Export figures from the command line

`annzarro export` writes the plots of a panel set as image files, with no window and no extra driver to
install. Use it where a figure has to come out of a pipeline: a Makefile, a Snakemake rule, a CI job, a notebook
that rebuilds the figures of a paper when the data change. Each file is made exactly as the plot's **Export**
button would make it ({doc}`export`), because the same client code draws it. Every option is listed in
{doc}`../reference/cli`.

## Quick start

```console
$ annzarro export data.zarr                                    # the dataset's default panel set, as PNG, here
$ annzarro export data.zarr --panel-set "Figure 2" --out figures/
$ annzarro export data.zarr --panel-set 'https://host/?dataset_path=data.zarr#view=z1.…' --format svg
```

The dataset comes first. The command prints the path of each file it wrote on standard output, one per line, and
its progress on standard error:

```text
Panel set "Figure 2" from the dataset
[1/2] cell-plot-1 "UMAP by cell type" ... 1400 x 1400 png
[2/2] cell-plot-2 ... 900 x 600 png
```

## Which browser it uses

Figures are drawn by a real browser, because the plots are built by the AnnZarro client (WebGL points, automatic
point size and opacity, the legend, the embedded fonts, the recipe). There is no second renderer in Python that
could drift away from it. The command uses a browser that is **already on the computer**, in this order:

1. `--browser PATH`, or the `ANNZARRO_BROWSER` environment variable. A path that does not exist is an error, not a
   reason to look further.
2. An installed Chrome, Chromium, Edge or Brave (other Chromium browsers, such as Brave or `chrome-headless-shell`, are found too, but only Chrome and Edge are supported): the app bundles in `/Applications` on macOS, the programs on
   `PATH` on Linux, the registered paths and Program Files on Windows. Edge ships with Windows 10 and 11, so a
   Windows computer always has one.
3. The Chromium that Playwright keeps in its cache, if you have installed one. Playwright itself is not imported.

Chrome and Edge from version 120 are supported; another Chromium browser may be found and may work, but it is not tested. AnnZarro never downloads a browser. Where there is none, the
command stops before it starts anything (exit status 3):

```text
annzarro export: no Chrome, Chromium or Edge was found on this computer.
  Install one of them, or point to one with --browser PATH (or ANNZARRO_BROWSER), or get a private copy with:
      pip install 'annzarro[export]' && python -m playwright install chromium
```

The `export` extra is only that: a way to get a private Chromium on a machine that has none, such as a cluster
node or a container. Nothing in a default installation depends on it. The browser is started headless, with a
fresh profile that is deleted afterwards, no extensions, and the DevTools protocol on a private pipe, not on a
network port. It can reach nothing but the local server of the run.

Where the browser refuses to start as root or in a container without a sandbox, the message says so. If you
trust the dataset and the panel set, add `--no-sandbox`. The command never adds it by itself.

## Choosing the panel set

`--panel-set` says where the set comes from. It is tried in this order, and the log line says which it was:

| You give | Meaning |
|---|---|
| nothing | the dataset's default panel set ({ref}`in-dataset-panel-sets`); an error that lists the sets if there is none |
| a share link with `#view=` | decoded on your computer; the host in the link is never contacted, and its `dataset_path` is ignored in favour of the dataset you gave |
| an `https://` address | fetched once (30 s, at most 1 MiB, JSON only, redirects only to `https`); an address that is a web page gets a message telling you to copy the share link |
| a file | a panel set `.json`, a recipe saved as JSON, or a set saved before v0.4.0 |
| a name | a set stored in the dataset: its key, else its name, else its name ignoring case if that is unique |

`file:PATH` and `dataset:NAME` force a reading when a file and a stored set have the same name; otherwise the
file wins and a note says so. `--from FIGURE` takes the set, and the one panel, from the recipe inside a figure
made by this command, with the size, the scale and the background given on the command line when it was made; an option given
again wins. An SVG that records a scale of 1 may come from an earlier version,
which recorded 1 for every scale: give the scale again with `--scale`.

List what there is without starting a browser:

```console
$ annzarro export data.zarr --list                          # the dataset's panel sets
$ annzarro export data.zarr --panel-set "Figure 2" --list   # its panels: id, type, open or closed, title
```

A panel set from an address or from a dataset is untrusted input, and is cleaned like a pasted link. A file is
your own and is read as it is. Nothing a panel set contains can choose a path that is read or written.

## Choosing the panels

`--panels` takes `open` (the default: every plot that is open in the saved layout), `all` (also the closed plots,
which are opened after the open ones are drawn), or tile ids and titles. A title matches ignoring case, and `*`
and `?` match several panels. Repeat the option or separate by commas.

```console
$ annzarro export data.zarr --panel-set "Figure 2" --panels cell-plot-1,"UMAP*"
```

These panels have an image: Cell Plot, Gene Plot, Cell-Gene Plot and Cell Count Plot. Tables, Gene Set Analysis,
Gene Signature and Cell Grouping have none, and are listed as skipped, not as errors, unless you name one, which
is an input error. A name that matches nothing stops the command before anything starts, with the list `--list`
would print. The app has no "selected panel" for plots, so **selected** means `--panels`.

## Formats, sizes and file names

`--format` takes `png` (the default), `svg`, `jpeg` or `webp`, one or several (`--format png,svg`). Several
formats of a panel come from one drawing. The size and scale are the panel's own **Export** settings, so the file
is the one its button makes; `--width`, `--height`, `--scale` and `--background transparent|opaque` replace them
for every selected panel. A size beyond what the drawing context can hold (8192 pixels a side) is refused with
the numbers. An image that the browser turns out not to draw whole (its points beside their places, or missing) is not
written either: the plot is named, and the exit status is 1. Lower the size or the scale.

`--out` is a directory (default: here) or a file name that ends in an image extension. In a directory, a file is
`<panel id>.<ext>`, or `<panel id>_<title>.<ext>` when the panel has a title of its own, the title reduced to
ASCII letters, digits, `-` and `_`. JPEG is written as `.jpg`. With `--out fig.svg` the extension sets the format,
and several plots become `fig-<panel id>.svg`. Names are the same on every run, which a Makefile needs. Existing
files are replaced; `--no-clobber` refuses before anything is drawn. A file is written under a temporary name and
renamed, so an interrupted run leaves no half file.

## The result as JSON

`--json` prints one document on standard output instead of the paths:

```json
{"annzarro": "0.9.1",
 "browser": {"product": "Chrome/131.0.6778.86", "path": "…", "source": "installed", "name": "Google Chrome", "webgl": "ANGLE (SwiftShader)"},
 "dataset": "data.zarr",
 "panel_set": {"name": "Figure 2", "source": "dataset", "label": "…"},
 "written": [{"panel": "cell-plot-1", "title": "UMAP by cell type", "type": "cell-plot", "format": "png",
              "path": "figures/cell-plot-1_UMAP-by-cell-type.png", "width": 1400, "height": 1400, "scale": null, "coverage": null,
              "uses": ["cell-table-1"], "seconds": 4.2, "drawn": "once", "why": null}],
 "skipped": [{"panel": "cell-table-1", "reason": "a cell-table has no image export"}],
 "failed": []}
```

`uses` names the panels of the set that a plot reads (a table whose filter it follows, a grouping, a gene signature), and
`seconds` is the time the plot took from being opened to its files. `--list` shows the same under each plot. The browser's
name and version are also written into each figure's recipe ({doc}`reproducing`).

## Exit status

| Status | Meaning |
|---|---|
| 0 | every selected panel was written |
| 1 | at least one selected panel failed; the others are written, and the reasons are in `failed` and on standard error |
| 2 | the input cannot be used: no such dataset, set or panel, an ambiguous name, an unreadable file or address, other cells or genes without `--allow-other-store` |
| 3 | no browser, or it did not start |
| 4 | a deadline passed (`--timeout`, default 600 s); the message names the panel that was still being drawn |

**`--allow-other-store`.** A panel set remembers the store it was saved on (its cells and genes). If the dataset you gave has other
cells or genes, the command stops with status 2 and says so, because the plots would show other data than the set was made for.
`--allow-other-store` exports anyway, for a set you mean to apply to a similar dataset.

Statuses 2 and 3 are decided before a server or a browser is started, so they leave nothing running.

## One plot at a time

The plots of a set are drawn one after another, never all at once: each is opened from the closed list, drawn, exported and
closed before the next, so the browser holds one plot (and the data cache) instead of the whole set. Every other panel keeps
the state the set saved. A table, a Gene Signature, a Cell Grouping or a Gene Set Analysis that was open is opened by the load
and stays open for the run; one that was saved closed is registered closed, as a normal load does. The command presses nothing.

A plot that follows a closed table behaves as it does in the app: the table's filter is built in the background, and the plot
draws no cells until it is there. Where the app would ask first ("Build filter"), that plot fails with the app's own sentence
and the others are written. A plot is refused only if it is too much on its own: the data cache is emptied and the plot tried
once more before a refusal is accepted. `--timeout` is the time for each plot, from being opened to its files, so a whole run
may take longer.

## Drawn once, or twice

A plot is **drawn once** when it can be: it is opened at the size of its image (the window is made as large as it needs), drawn
there, and the files are read from that one drawing, in every format. That is what the Export button's full-size image comes to,
without the second, off-screen drawing it makes, so it needs the memory of one plot, not two. Such a file is the same as the
button's: SVG and JPEG byte for byte, PNG and WEBP pixel for pixel, the recipe as data. A test holds this for every kind of plot
that is drawn once, and a kind is switched on only when it passes.

Other plots are **drawn twice**, as the button does: once on the page and once off screen for the image. Today that is the Cell-Gene
Plot, the Cell Count Plot, a plot in large-plot mode and a 3D plot. Nothing is lost by it but time and memory, and the run says so:
a line on standard error for each (`cell-gene-1: drawn twice (Cell-Gene plots are not yet exported from a single drawing)`), a count
at the end (`3 plots written, 1 drawn twice`), and in `--json` each file has `"drawn": "once"` or `"twice"` and, for the second,
`"why"`. `--quiet` leaves the lines out. A plot that is not exactly the size it was asked for when it comes to be read is drawn twice
too, with that as the reason. There is nothing to choose: the figure is the same either way.

## Panels that ask a question

When a panel would load more cells than its guard allows, the app asks "Load all?". The command does not answer
for you: that panel fails with the app's own words and the others are written. Add `--yes` to answer yes, or save
the set with the choice made. A figure that the memory check of the Export button would refuse is refused here
too, with the same text, rather than drawn at another size. A computation that asks first (above `limits.ask_first_s`) is not
started by the command, with or without `--yes`: that panel fails at once with the estimate.

## In Python

```python
from annzarro.export import export_panels, list_panel_sets, list_panels, find_browser

result = export_panels("data.zarr", "Figure 2", formats=("png", "svg"), out="figures")
for item in result.written:
    print(item.path, item.width, item.height)
assert result.ok, result.failed
```

It is synchronous and uses no event loop, so it works inside a notebook. `list_panel_sets` and `list_panels`
read the dataset without a browser, and `find_browser` says which browser would be used without starting it. Input
problems raise `InputError`, a missing browser `NoBrowserError`, a deadline `ExportTimeout`; all are
`ExportError`.

## In CI

GitHub's runners carry Chrome, and Windows runners Edge, so no browser download is needed:

```yaml
- run: pip install annzarro
- run: annzarro export data.zarr --panel-set "Figure 2" --format png,svg --out figures --no-sandbox
```

`--no-sandbox` is needed on Ubuntu 24.04 runners, which restrict the unprivileged user namespaces that Chrome's
sandbox uses. Use it only for data you trust.

## On a cluster node or in a container

A node usually has no browser. Install the extra and fetch a private Chromium once, then point the command at it
(or leave it to find Playwright's cache):

```console
$ pip install 'annzarro[export]' && python -m playwright install chromium
$ annzarro export data.zarr --panel-set "Figure 2"
```

Playwright's Chromium needs a few system libraries (such as nss and atk) that a bare image can lack; the browser's
own message is passed through. Add `--no-sandbox` where the sandbox cannot start, as above.

## Speed, and the GPU

Points are drawn by SwiftShader, the browser's software renderer, so no graphics card is needed and the result
does not depend on one. That is slow for millions of points, and a 3D plot of many points is slower still.
`--timeout` bounds each plot, from being opened to its files. A plot drawn twice costs about twice the drawing of one drawn once.
`--gpu` uses the machine's GPU instead, which is faster and gives up bit-identical figures.

## Reproducibility

The same dataset, the same AnnZarro version and the same browser version give the same figure: an SVG identical
byte for byte, a PNG identical pixel for pixel. Another browser version can draw text or points a little
differently, so the browser that drew a figure is recorded in its recipe and in the `--json` result. For
references that must not move, pin the browser with `--browser` (Playwright's Chromium from the `export` extra is
the one the test suite uses). A view saved with another AnnZarro version is opened and drawn again, and the command
says which version made it.

## The older form

`annzarro export SOURCE --store DATASET --out FILE` keeps working, and reads like `annzarro export DATASET
--panel-set SOURCE --out FILE`. It prints a note that it will be deprecated at 1.0.

## What it does not do

It does not export tables or CSV files, PDF, several panel sets in one run, or a dataset on a remote address
(`s3://`, `gs://`, `https://`). It does not talk to a running AnnZarro server: it starts its own, private to the
run, which answers only requests that carry a secret made for that run, so no other user of the computer can read
the dataset through its port.
