/** Registers the saved form of every released panel type (utils/saved-form.js), from its descriptor. Imported once, beside the summaries. */
import { registerSavedForm } from '../utils/saved-form.js';
import { savedFormOfDescriptor } from './schema/saved-form.js';
import { descriptor as cellPlot } from './schema/cell-plot.js';
import { descriptor as genePlot } from './schema/gene-plot.js';
import { descriptor as cellTable } from './schema/cell-table.js';
import { descriptor as geneTable } from './schema/gene-table.js';
import { descriptor as geneSignature } from './schema/gene-signature.js';
import { descriptor as geneSet } from './schema/gene-set.js';
import { descriptor as cellGrouping } from './schema/cell-grouping.js';
import { descriptor as cellGene } from './schema/cell-gene.js';
import { descriptor as cellCount } from './schema/cell-count.js';

// the saved form of each type, from its descriptor (utils/view-diff.js: "Other settings")
for (const d of [cellPlot, genePlot, cellTable, geneTable, geneSignature, geneSet, cellGrouping, cellGene, cellCount]) registerSavedForm(d.type, savedFormOfDescriptor(d));
