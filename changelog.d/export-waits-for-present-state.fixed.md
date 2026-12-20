**`annzarro export` no longer saves a figure with the numbers of an earlier state.** A plot that reads another panel is drawn once before that panel is ready and again with its final values. The command could take the image in between, with exit status 0 and no warning: in our example the 3,000 cells a Cell Table keeps were drawn as 0 cells in the table and 3,000 outside it. It now waits until every panel shows the present state, and ends with an error and without a file when that does not happen within `--timeout`. A change that the page would hold back for a press of **Update** is applied by the run itself.

  **Who is affected:** figures made with versions 0.8.0 to 0.9.8, in either of two ways.

  - **Export** and **Copy** in the page and in the desktop app saved what the plot showed at that moment. If it still showed earlier numbers, because an update was under way or waited for **Update**, the saved figure has those numbers, and nothing in it says so.
  - `annzarro export` and the Python function `export_panels` could save a figure too early. In versions 0.9.1 to 0.9.8 this happened often, also on small datasets. In versions 0.8.0 to 0.9.0 it happened when the server took longer than about a second to answer.

  Check above all figures that show a grouping made from a filtered Cell Table: a Count Plot of any kind, **Venn and UpSet included**, a Cell Plot coloured by the grouping, a Cell-Gene Plot. With `annzarro export` also check a 2D density with **Cell points** (the points could be missing) and a Cell Plot that shows only the cells of a table filtered by a gene score (no cell could be shown).

  **What to do:** make the figure again with version 0.9.9 and compare the names of the groups and their numbers. `annzarro export --from old-figure.png` (or `.svg`) does it from the old file. Do not go by the look alone: a wrong figure can have as many bars as the right one.
