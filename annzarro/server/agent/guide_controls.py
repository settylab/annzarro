"""The controls a guide may point at (design 0.10.0, F5): the one list. The tool's schema, the page (through ``contract.json``) and the table
of ``docs/agents.md`` are held to it by ``annzarro/tests/static/test_guide_controls.py``.

A control is here only if pressing it neither decides, grants, saves, sends, deletes nor closes anything. Nothing about agents, sign-in or
settings, no dialog and no confirmation is here, nor what means another thing in another state (Undo, Redo), nor what writes a file."""
from __future__ import annotations

from typing import NamedTuple

HEADER, CHOOSER, PANEL = "header", "chooser", "panel"
POINTS = ("cell-plot", "gene-plot")
PLOTS = (*POINTS, "cell-gene", "cell-count")
TABLES = ("cell-table", "gene-table")


class Control(NamedTuple):
    place: str          # where the page looks for it, and nowhere else
    types: tuple        # the panel types that have it; () for every type, and for a control that is in no panel
    words: str          # what AnnZarro calls it


CONTROLS = {
    "header.focused-gene": Control(HEADER, (), "Focused gene"),
    "header.focused-cell": Control(HEADER, (), "Focused cell"),
    "header.cells-shown": Control(HEADER, (), "Cells shown"),
    "header.dataset-info": Control(HEADER, (), "Dataset information"),
    "panel.controls": Control(PANEL, (), "Hide or show controls"),
    "panel.split-side": Control(PANEL, (), "Split side by side"),
    "panel.split-below": Control(PANEL, (), "Split top and bottom"),
    "add.cell-plot": Control(CHOOSER, (), "Cell Plot"),
    "add.gene-plot": Control(CHOOSER, (), "Gene Plot"),
    "add.cell-table": Control(CHOOSER, (), "Cell Table"),
    "add.gene-table": Control(CHOOSER, (), "Gene Table"),
    "add.gene-signature": Control(CHOOSER, (), "Gene Signature"),
    "add.cell-grouping": Control(CHOOSER, (), "Cell Grouping"),
    "add.cell-gene": Control(CHOOSER, (), "Cell-Gene Plot"),
    "add.cell-count": Control(CHOOSER, (), "Cell Count Plot"),
    "plot.options": Control(PANEL, PLOTS, "Plot options"),
    "plot.3d": Control(PANEL, PLOTS, "3D"),
    "points.x": Control(PANEL, POINTS, "X"),
    "points.y": Control(PANEL, POINTS, "Y"),
    "points.color": Control(PANEL, POINTS, "Color"),
    "points.color-map": Control(PANEL, POINTS, "Map"),
    "points.size": Control(PANEL, POINTS, "Size"),
    "points.opacity": Control(PANEL, POINTS, "Opacity"),
    "points.table-filter": Control(PANEL, POINTS, "Table"),
    "cellgene.groups": Control(PANEL, ("cell-gene",), "Groups"),
    "cellgene.mode": Control(PANEL, ("cell-gene",), "Mode"),
    "cellgene.color": Control(PANEL, ("cell-gene",), "Color"),
    "cellgene.size": Control(PANEL, ("cell-gene",), "Size"),
    "cellgene.scale": Control(PANEL, ("cell-gene",), "Scale"),
    "cellgene.cluster": Control(PANEL, ("cell-gene",), "Cluster"),
    "cellgene.add-genes": Control(PANEL, ("cell-gene",), "Add genes"),
    "count.mode": Control(PANEL, ("cell-count",), "Mode"),
    "count.x": Control(PANEL, ("cell-count",), "X"),
    "count.color": Control(PANEL, ("cell-count",), "Color"),
    "table.columns": Control(PANEL, TABLES, "Columns"),
    "table.filter": Control(PANEL, TABLES, "Filter"),
    "signature.search": Control(PANEL, ("gene-signature",), "Search genes"),
    "signature.add-from": Control(PANEL, ("gene-signature",), "Add from"),
    "signature.up-down": Control(PANEL, ("gene-signature",), "Up/Down"),
    "grouping.add-factor": Control(PANEL, ("cell-grouping",), "Add factor"),
}


def published() -> dict:
    """The list as the page has it (``contract.json``)."""
    return {name: {"place": c.place, "types": list(c.types), "words": c.words} for name, c in CONTROLS.items()}
