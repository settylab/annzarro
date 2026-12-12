/**
 * The name of a panel kind in the Agents panel: the `label` of its type in static/js/panels/schema/ ("Cell Plot"), AnnZarro's own text,
 * never the raw id and never text from a request. A type with no label here reads "Panel" (M2-CONTRACT 3c, 4).
 */
import { descriptor as cellCount } from '../panels/schema/cell-count.js';
import { descriptor as cellGene } from '../panels/schema/cell-gene.js';
import { descriptor as cellGrouping } from '../panels/schema/cell-grouping.js';
import { descriptor as cellPlot } from '../panels/schema/cell-plot.js';
import { descriptor as cellTable } from '../panels/schema/cell-table.js';
import { descriptor as genePlot } from '../panels/schema/gene-plot.js';
import { descriptor as geneSet } from '../panels/schema/gene-set.js';
import { descriptor as geneSignature } from '../panels/schema/gene-signature.js';
import { descriptor as geneTable } from '../panels/schema/gene-table.js';

const LABELS = new Map([cellCount, cellGene, cellGrouping, cellPlot, cellTable, genePlot, geneSet, geneSignature, geneTable].map((d) => [d.type, d.label]));

/** @param {*} type - a panel type id as a request names it (never shown itself) */
export function kindLabel(type) {
    return (typeof type === 'string' && LABELS.get(type)) || 'Panel';
}
