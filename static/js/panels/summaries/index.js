/** Registers the summarizer of every released panel type (utils/panel-summary.js). Imported once, by the opener. */
import { registerPanelSummary } from '../../utils/panel-summary.js';
import { summarizePlot } from './plot.js';
import { summarizeTable } from './table.js';
import { summarizeSignature } from './gene-signature.js';
import { summarizeGeneSet } from './gene-set.js';
import { summarizeGrouping } from './cell-grouping.js';
import { summarizeCellGene } from './cell-gene.js';
import { summarizeCount } from './cell-count.js';
import { registerSavedForm } from '../../utils/saved-form.js';
import { savedFormOfDescriptor } from '../schema/saved-form.js';
import { descriptor as cellPlot } from '../schema/cell-plot.js';
import { descriptor as genePlot } from '../schema/gene-plot.js';
import { descriptor as cellTable } from '../schema/cell-table.js';
import { descriptor as geneTable } from '../schema/gene-table.js';
import { descriptor as geneSignature } from '../schema/gene-signature.js';
import { descriptor as geneSet } from '../schema/gene-set.js';
import { descriptor as cellGrouping } from '../schema/cell-grouping.js';
import { descriptor as cellGene } from '../schema/cell-gene.js';
import { descriptor as cellCount } from '../schema/cell-count.js';

registerPanelSummary('cell-plot', summarizePlot);
registerPanelSummary('gene-plot', summarizePlot);
registerPanelSummary('cell-table', summarizeTable);
registerPanelSummary('gene-table', summarizeTable);
registerPanelSummary('gene-signature', summarizeSignature);
registerPanelSummary('gene-set', summarizeGeneSet);
registerPanelSummary('cell-grouping', summarizeGrouping);
registerPanelSummary('cell-gene', summarizeCellGene);
registerPanelSummary('cell-count', summarizeCount);

// the saved form of each type, from its descriptor (utils/view-diff.js: "Other settings")
for (const d of [cellPlot, genePlot, cellTable, geneTable, geneSignature, geneSet, cellGrouping, cellGene, cellCount]) registerSavedForm(d.type, savedFormOfDescriptor(d));
