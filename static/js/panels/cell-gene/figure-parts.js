/**
 * Pure parts of the Cell-Gene Plot's figure that need no panel state, moved out of cell-gene.js to make room: the text of the placeholder
 * rows, the rows as the colour bars read them, and a matrix reordered by the order the plot draws.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';

const STATES = VOCABULARY.cellGene.states;

/** "Reading 12 genes": what the placeholder rows of a plan say (CXG-18), from the genes of their sections. */
export function pendingText(plan, pending) {
    const genes = new Set();
    plan.rows.forEach((row, r) => { if (pending[r]) for (const g of plan.entries[row.entry ?? row.section].genes) genes.add(g); });
    return STATES.reading(STATES.genes(genes.size), 0, 0);
}

/** The rows as colourBars reads them: a one-row section with a quantity of its own apart, every other row together. */
export function barSections(rows) {
    const out = [];
    let genes = null;
    rows.forEach((row, r) => {
        if (row.own && row.own.color) {
            out.push({ title: row.section.title, rows: [r], own: row.own.color });
        } else {
            if (!genes) { genes = { title: '', rows: [] }; out.push(genes); }
            genes.rows.push(r);
        }
    });
    return out;
}

export function reorder(arr, rows, groups, G) {
    const out = new arr.constructor(arr.length);
    for (let k = 0; k < rows.length; k++) {
        const from = rows[k] * G;
        for (let j = 0; j < G; j++) out[k * G + j] = arr[from + groups[j]];
    }
    return out;
}
