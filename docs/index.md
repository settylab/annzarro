# AnnZarro

AnnZarro is a read-only, browser-based viewer for AnnData stored as zarr or h5ad (except, if enabled,
for storing panel sets in a dataset: {ref}`in-dataset-panel-sets`). It is built around
the matrices that other viewers leave out: cell-by-cell kernels and distances (`obsp`) and
gene-by-gene similarities (`varp`), explored one focused cell or gene at a time and linked to
the cell-by-gene layers. Panels also compute gene scores, cell groups, dot plots and counts on
request, and `annzarro export` draws a panel set's plots without a browser.

```bash
pip install annzarro
```

This installs AnnZarro on your own computer or on a server. Or download the desktop app, or set
up a shared server:

```{include} _snippets/modes.md
```

The desktop app is for one person with data on their own computer; a server shares datasets,
panel sets and access.

```{figure} _static/screens/index/overview.png
:class: screenshot
:alt: Four linked AnnZarro panels on the demonstration data

Four linked panels on the demonstration data: diffusion distance from the focused cell, a
differential expression volcano coloured by correlation with the focused gene, the gene's
fold change on the UMAP, and a filtered cell table. The tour builds this layout step by step
({ref}`tut-tour-overview`).
```

::::{grid} 2
:gutter: 2

:::{grid-item-card} Getting started
:link: getting-started/index
:link-type: doc
Install from PyPI or the desktop app and open your first dataset.
:::

:::{grid-item-card} User guide
:link: user-guide/index
:link-type: doc
Focus and lock, plots and tables, gene signatures and scores, cell groupings, dot plots and counts, panel sets, share links, export and {doc}`working with an AI agent <user-guide/agents>`.
:::

:::{grid-item-card} For agents
:link: agents
:link-type: doc
Write, check, render and hand over a panel set from a script or an AI agent; the rules for working with dataset text.
:::

:::{grid-item-card} Preparing data
:link: data/index
:link-type: doc
Which slot drives which view, chunking, Kompot outputs and the demonstration data.
:::

:::{grid-item-card} Tutorials
:link: tutorials/index
:link-type: doc
From a first tour to cell similarity beyond the UMAP, gene programmes beyond clusters, where a gene changes, and 95 million cells.
:::

:::{grid-item-card} Deployment
:link: deployment/index
:link-type: doc
Desktop, personal server over SSH, and lab servers (read-only (except panel sets saved in a dataset, if enabled)).
:::

:::{grid-item-card} Reference
:link: reference/index
:link-type: doc
CLI, configuration, HTTP API, deep links, wire format and architecture.
:::
::::

```{toctree}
:hidden:
:maxdepth: 2

getting-started/index
tutorials/index
user-guide/index
agents
data/index
deployment/index
reference/index
```

```{toctree}
:hidden:
:caption: Appendix
:maxdepth: 1

paper/index
references
```

```{toctree}
:hidden:
:caption: Links

GitHub repository <https://github.com/settylab/annzarro>
Setty Lab <https://settylab.org>
```
