(tut-gene-set-analysis)=
# Analyse a gene set

You have a group of genes and want to know what they have in common: shared pathways, known
interactions, what each gene is. This tutorial defines a set in a gene table, hands it to a
**Gene Set Analysis** panel, and reads what comes back. Then it changes one threshold and asks
again.

The panel does not compute the enrichment or the network itself. It sends the set's gene ids to
external services (STRING, g:Profiler, MyGene.info) and shows what they return. Nothing is sent
until you press **Run** and agree to the services the panel names. The reference for every
option is {doc}`../user-guide/gene-set`.

```{note}
The services' answers can change as they update their databases. The screenshots and numbers on
this page were taken on **2026-11-28**, with STRING 12.5 and the g:Profiler version current that
day.
```

## What you need

- AnnZarro 0.8.0 or later (the steps use its control names).
- AnnZarro running locally ({doc}`../getting-started/quickstart`) with `bm_aging_annzarro.zarr` in its
  data directory.
- Network access from your browser to `mygene.info`, `version-12-5.string-db.org` and
  `biit.cs.ut.ee` (g:Profiler).
- These fields:

| Slot | Key | Used for |
|---|---|---|
| `var` | `kompot_de_Young_to_Old_mahalanobis`, `kompot_de_Young_to_Old_mean_lfc` | the volcano, and two thresholds on it |
| `var` | `kompot_de_Young_to_Old_is_de` | Kompot's call: differentially expressed at 5% FDR (Yes or No) |
| `layers` | `kompot_de_Young_to_Old_fold_change` | each gene's fold change in one chosen monocyte |
| `var` | `gene_ids` | the Ensembl ids the panel sends |

::::{dropdown} Start here: a gene table of two var columns beside a volcano linked to it
```{literalinclude} ../_static/panelsets/tutorials/gene-set-analysis-start.url.txt
:language: text
```
Panel set file: {download}`gene-set-analysis-start.json <../_static/panelsets/tutorials/gene-set-analysis-start.json>`.
The link is ready for a local server; {ref}`what to change for yours <tut-start-links>`.
::::

(tut-gsa-define)=
## 1. Define the set in a gene table

The set: genes that go up with age in the volcano's upper right corner, that Kompot calls
differentially expressed, and that also rise in one chosen monocyte.

1. Open `bm_aging_annzarro.zarr`. Set **Focused Gene** to `H2-Q7` and **Focused Cell** to
   `Mature_Young_2#TCAATTCAGTGAGGCT-1` (type `TCAATTCAGTGAGGCT` and pick it).
2. Add a **Gene Table** with the `var` columns `kompot_de_Young_to_Old_mahalanobis` and
   `kompot_de_Young_to_Old_mean_lfc`, and a **Gene Plot** volcano (**X** the mean log fold
   change, **Y** the Mahalanobis distance) whose **Table** is the gene table
   ({doc}`../user-guide/tables-and-filters`). The start link has both.
3. Open the table's controls. On the `var` tab tick `kompot_de_Young_to_Old_is_de`. On the
   `layers` tab use the add row: choose `Mature_Young_2#TCAATTCAGTGAGGCT-1 (focused)` and
   `kompot_de_Young_to_Old_fold_change`, then **Add column**. Press **Apply Changes**. The new column is named after the cell and keeps it when you focus
   another one ({doc}`gene-groups`).
4. In **Advanced Search**, add four conditions, one with each **Add Condition**:

| Column | Condition | Value | Genes left |
|---|---|---|---|
| `kompot_de_Young_to_Old_mahalanobis` | Greater Than | `5` | 369 |
| `kompot_de_Young_to_Old_mean_lfc` | Greater Than | `0.05` | 109 |
| `kompot_de_Young_to_Old_is_de` | Equals | `Yes` | 62 |
| `kompot_de_Young_to_Old_fold_change: Mature_Young_2#…` | Greater Than | `0` | 56 |

The first two are the volcano corner of {doc}`../user-guide/tables-and-filters` (109 genes); the
label and the cell's column narrow it to 56.

```{figure} ../_static/screens/tutorials/gene-set-analysis-set.png
:class: screenshot
:alt: The gene table with five columns and four conditions, 56 entries, beside the volcano with the 56 genes coloured by their fold change in the monocyte and the rest grey.

The set: 56 genes, in the table and on the volcano.
```

(tut-gsa-panel)=
## 2. Add the Gene Set Analysis panel, and check IDs and Species

1. In the bottom selector, click **Gene Set Analysis**. The new panel follows the gene table by
   itself: **Source** names the table, and the button reads **Run · 56 genes**.
2. Check **IDs**. **Auto** found the `var` column `gene_ids` and reads its values as Ensembl
   ids. The panel sends these rather than the gene symbols of the index, because ids are
   unambiguous across services.
3. Check **Species**. It reads "Auto: Mus musculus (from Ensembl IDs)": the `ENSMUSG` prefix of
   the ids says mouse. For a dataset whose ids do not say, type the species or its taxonomy id
   here.

```{figure} ../_static/screens/tutorials/gene-set-analysis-controls.png
:class: screenshot
:alt: The panel's controls: Source "Up in old, DE, rising in the monocyte", IDs "Auto: gene_ids" read as "Auto: Ensembl ids", Species "Auto: Mus musculus (from Ensembl IDs)", and Run · 56 genes.

What the panel will send, before anything is sent.
```

(tut-gsa-consent)=
## 3. Agree to what is sent

1. Press **Run · 56 genes**. Before the first request, the panel lists every service and exactly
   what it would receive:
   - `mygene.info` (MyGene.info): the focused gene, `ENSMUSG00000060550`, and taxon 10090;
   - `version-12-5.string-db.org` (STRING): 56 gene ids and taxon 10090, plus the dataset's
     16,285 genes as the background;
   - `biit.cs.ut.ee` (g:Profiler): 56 gene ids and the species, plus the dataset's 16,285 genes
     as the background.

   Nothing else leaves the browser: no dataset name, no cell data, no address of the page.

```{figure} ../_static/screens/tutorials/gene-set-analysis-consent.png
:class: screenshot
:alt: The consent bar with the three services and what each receives, and the buttons Send, Always send to these services, Never and Cancel.

The consent bar.
```

2. Press **Send**. It agrees for this page; **Always send to these services** would also remember
   the answer in this browser, **Never** remembers a no, and **Cancel** sends nothing.

(tut-gsa-results)=
## 4. Read the results

Each section loads on its own and shows its time; the bar then reads "Results for 56 genes from
"Up in old, DE, rising in the monocyte" · Mus musculus".

**Enrichment, STRING.** STRING tests the 56 genes against the dataset's 16,285 genes (the
background the consent bar named) and returns 370 enriched terms in 16 categories. Pick
**GO Process** in the category list. Its top terms are presentation of peptide antigen (10
of the 56 genes in the term, FDR 1.2e-10) and antigen processing and presentation (11 of 90, FDR 2.1e-10), followed by
presentation of endogenous peptide antigen via MHC class I (6 of 19, FDR 2.0e-7).

```{figure} ../_static/screens/tutorials/gene-set-analysis-string.png
:class: screenshot
:alt: STRING's enrichment section filtered to GO Process (94 terms), led by antigen processing and presentation, with Genes and FDR (within category) columns.

STRING's GO Process terms for the 56 genes.
```

The FDR column is labelled "FDR (within category)" for a reason: STRING corrects its p-values
within each category, not across them. With **All categories** the table pools 16 corrected
lists, and the panel warns that the pooled list has more false positives than the column
suggests. Pick one category to read a corrected list.

**Enrichment, g:Profiler.** g:Profiler's g:GOSt finds 74 terms below its g:SCS threshold of
0.05, also corrected within each source. Its top terms are KEGG's graft-versus-host disease (9 of 36), type I diabetes
mellitus (9 of 39) and antigen processing and presentation (10 of 64), with the MHC protein complex in GO:CC close behind.

```{figure} ../_static/screens/tutorials/gene-set-analysis-gprofiler.png
:class: screenshot
:alt: g:Profiler's enrichment section: 81 significant terms, led by KEGG antigen processing and presentation.

g:Profiler's answer for the same 56 genes.
```

**Network, STRING.** STRING draws the 54 genes it knows (2 are not in STRING; **details** lists
them) with their known and predicted interactions at a score of at least 0.40. It finds 129
interactions where 20 would be expected among 54 random genes, a PPI enrichment p of 3e-60:
the set is far more connected than chance. The MHC genes (H2-Q7, H2-Q6, H2-Q4, H2-T22, H2-K1,
H2-Aa, H2-Ab1, H2-Eb1) form the dense cluster with Cd74, Tap1 and Psmb9; Fos, Fosb, Junb and Jund form a
second one. **Open the interactive network on STRING** opens the same network on STRING's site.

```{figure} ../_static/screens/tutorials/gene-set-analysis-network.png
:class: screenshot
:alt: STRING's network of 54 genes, with 129 interactions, 20 expected at random and PPI enrichment p of 3e-60.

The set's protein network and its PPI enrichment.
```

**Focused gene, MyGene.info.** The card describes the focused gene, not the set: H2-Q7,
histocompatibility 2, Q region locus 7, protein-coding on chromosome 17, with its Entrez,
Ensembl, UniProt and MGI ids. Focus another gene and the card follows it.

```{figure} ../_static/screens/tutorials/gene-set-analysis-card.png
:class: screenshot
:alt: The focused gene card for H2-Q7 from MyGene.info.

The focused gene's card.
```

**Export and links.** Each section's header has a **Download as CSV** button (a down arrow), which saves its result as CSV. STRING's
`string-enrichment.csv` holds all 370 terms with the columns `category`, `term`, `description`,
`genes_in_input`, `genes_in_background`, `p_value`, `fdr_within_category` and `genes` (the
set's genes in the term), whichever category the table shows. The **Open in STRING** button (an arrow out of a box; it is named after the section's service) opens the service's own
page for the same genes. The **Links** section is made in the browser and sends nothing: links
for the focused gene, and **Show list** for one row of links per gene of the set.

```{figure} ../_static/screens/tutorials/gene-set-analysis-links.png
:class: screenshot
:alt: The Links section with the focused gene's links, the whole set's links, and the per-gene table shown.

Links for the focused gene, the whole set, and each gene.
```

(tut-gsa-rerun)=
## 5. Change a threshold and run again

1. In the fourth condition (the monocyte's fold change), change `0` to `0.1` and press Tab. The table
   keeps 36 genes.
2. The panel does not send anything on its own. Its bar turns amber: the selection changed, the
   table now has 36 genes, and the results shown are for 56. The run button now reads
   **Refresh · 36 genes**.

```{figure} ../_static/screens/tutorials/gene-set-analysis-stale.png
:class: screenshot
:alt: The amber bar: Selection changed, the table now has 36 genes; results are for 56; a Refresh 36 genes button.

Stale results say so.
```

3. Press **Refresh · 36 genes**. The services agreed to in step 3 are asked again without a new
   question, for this page. The bar reads "Results for 36 genes".

```{figure} ../_static/screens/tutorials/gene-set-analysis-rerun-bar.png
:class: screenshot
:alt: The bar after the rerun: Results for 36 genes.

The results for the new set.
```

The category stays on **GO Process** after the rerun.
Antigen processing and presentation stays at the top (10 of 90, FDR 5.5e-11, tied with presentation of peptide antigen), and the network has
86 interactions among the 34 genes STRING knows, against 9 expected (p of 5e-53).

```{figure} ../_static/screens/tutorials/gene-set-analysis-string-rerun.png
:class: screenshot
:alt: STRING's GO Process terms for the 36 genes.

GO Process for the 36 genes.
```

To have the panel follow the table without pressing Refresh, turn on **Auto-update**
({doc}`gene-groups` uses it).

(tut-gsa-views)=
## Open the views

::::{dropdown} The set with its Gene Set Analysis panel (steps 1 to 4)
```{literalinclude} ../_static/panelsets/tutorials/gene-set-analysis-results.url.txt
:language: text
```
Panel set file: {download}`gene-set-analysis-results.json <../_static/panelsets/tutorials/gene-set-analysis-results.json>`.
::::

Opening the link restores the table, its conditions and the panel, and sends nothing: press
**Run** and agree to the services again.

The screenshots are made by `docs/_tools/shoot_gene_set_tutorial.py`, which performs each step in
a headless browser against the live services and checks the counts on the way.

## What you learned

- A gene set is whatever passes a gene table's filter: `var` thresholds, a stored label, and a
  column taken from a chosen cell.
- The Gene Set Analysis panel sends the set's ids, the species and the background to external
  services only after you agree, and lists exactly what goes where.
- STRING's and g:Profiler's FDRs are corrected within each category or source; read one at a
  time.
- A changed set makes the results stale, visibly; Refresh (or Auto-update) asks again.
