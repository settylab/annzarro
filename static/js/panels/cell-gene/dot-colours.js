/**
 * The colors of the dots of a Swarm over groups or over genes (0.9.4 swarm colours design): a dot of Gene, over groups is a group and takes the
 * group's color; a dot of Group, over genes is a gene and takes the gene's. Over cells a dot is a cell and takes its box's color (cell-boxes.js).
 */
import { GAP_COLOUR } from '../../utils/plot-theme.js';
import { geneColours } from './cell-boxes.js';

/**
 * The color of each dot of every item, in the order of the item's values, or nothing where the dots keep the box's color.
 * @param {Object[]} items - boxesOf items (`names` the genes of a Group, over genes item)
 * @param {{kind: 'groups'|'genes'|null, arrangement: string, groupColours: string[], rows: Object[], palette?: string}} what -
 *   `groupColours` the color of each group in the order drawn
 * @returns {Map<string, string>|null} the gene colors by name when the dots are genes' (for the legend), else null
 */
export function setDotColours(items, { kind, arrangement, groupColours, rows, palette }) {
    if (kind === 'groups' && arrangement === 'gene_groups') {
        const dots = groupColours.map((c) => c || GAP_COLOUR);
        for (const item of items) item.pointColours = dots;
        return null;
    }
    if (kind === 'genes' && arrangement === 'group_genes') {
        const colours = geneColours(rows, palette);
        for (const item of items) item.pointColours = item.names.map((n) => colours.get(n));
        return colours;
    }
    return null;
}
