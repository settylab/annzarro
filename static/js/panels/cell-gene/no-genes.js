/** The card in the plot's place when no gene section has a gene to draw: why, and the way to choose genes. */
import { drawPlaceholder } from '../../utils/panel-surface.js';
import { Coverage, GAP } from '../../utils/coverage.js';

/**
 * Why each section has nothing to draw, or null when some section has genes, is over its limit, or waits for its table.
 * @param {Array<{source?: string}>} sections
 * @param {(id: string) => Object} resolveSource - resolveSourceOf, for this plot
 * @returns {?string[]}
 */
export function noGenes(sections, resolveSource) {
    if (!sections.length || !sections.every((s) => s.source)) return null;
    const read = sections.map((s) => resolveSource(s.source));
    if (read.some((r) => r.genes.length || r.over || r.key.startsWith('gate|'))) return null;
    return [...new Set(read.map((r) => r.empty).filter(Boolean))];
}

export function drawNoGenes(host, lines) {
    drawPlaceholder(host, Coverage.missing(GAP.EMPTY, 'no genes', { unit: 'genes', total: null }), 'genes', {
        actions: [['cgene-choose-genes', 'Choose genes']], say: { severity: 'notice', headline: 'No genes to show', lines } });
}
