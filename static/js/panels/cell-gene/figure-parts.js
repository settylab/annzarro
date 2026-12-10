/**
 * Pure parts of the Cell-Gene Plot's figure that need no panel state, moved out of cell-gene.js to make room: the text of the placeholder
 * rows, the rows as the colour bars read them, and a matrix reordered by the order the plot draws.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { matrixWaysOut, boxWaysOut, DEFAULT_BOXES } from '../../utils/cell-gene-model.js';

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

/**
 * The ways out of a matrix over its limit that would draw (cell-gene-model.js matrixWaysOut, boxWaysOut), each with its section's title for the
 * button. Empty unless the plot is refused for the size of its matrix.
 * @param {?Object} t - the gate's `tooLarge`
 * @param {?Object} plan - the panel's plan
 * @param {Object} config
 */
export function matrixWaysOf(t, plan, config) {
    if (!t || (t.reason && t.reason !== 'box_values') || !plan) return [];
    const sections = plan.shape.map((s, i) => ({ ...s, oneRow: plan.entries[i].section.rows === 'set' }));
    const ways = t.reason === 'box_values'
        ? boxWaysOut({ groups: t.groups, sections, arrangement: config.boxes || DEFAULT_BOXES, scaling: config.scale || 'none' })
        : matrixWaysOut({ groups: t.groups, sections, features: plan.featureCount });
    return ways.map((w) => ({ ...w, title: plan.entries[w.section].title }));
}
