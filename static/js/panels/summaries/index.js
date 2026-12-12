/** Registers the summarizer of every released panel type (utils/panel-summary.js). Imported once, by the opener. */
import { registerPanelSummary } from '../../utils/panel-summary.js';
import { summarizePlot } from './plot.js';
import { summarizeTable } from './table.js';
import { summarizeSignature } from './gene-signature.js';
import { summarizeGeneSet } from './gene-set.js';
import { summarizeGrouping } from './cell-grouping.js';
import { summarizeCellGene } from './cell-gene.js';
import { summarizeCount } from './cell-count.js';

registerPanelSummary('cell-plot', summarizePlot);
registerPanelSummary('gene-plot', summarizePlot);
registerPanelSummary('cell-table', summarizeTable);
registerPanelSummary('gene-table', summarizeTable);
registerPanelSummary('gene-signature', summarizeSignature);
registerPanelSummary('gene-set', summarizeGeneSet);
registerPanelSummary('cell-grouping', summarizeGrouping);
registerPanelSummary('cell-gene', summarizeCellGene);
registerPanelSummary('cell-count', summarizeCount);

