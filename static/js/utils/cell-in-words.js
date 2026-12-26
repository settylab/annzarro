/**
 * Whether what is drawn may print the name of a cell. A drawing for an agent that may not read the values of single cells says "the cell in focus" where
 * a title, a label or a notice would name one: a plot that follows the focus takes the first cell shown when its set names none. The page itself, and a
 * figure made from the command line, name every cell.
 */
let isGene = null;      // null: cells are named

/** Names of cells are left out from now on; `gene(name)` tells a gene from a cell in a layer's column. `null`: they are named again. */
export function leaveOutCellNames(gene) { isGene = gene; }

/** A cell's name for a text, or the words for it. */
export const cellInWords = (name) => (isGene === null || !name ? name : 'the cell in focus');

/** "The focused cell c5": the name after words that say which cell it is, or nothing. */
export const cellAfterWords = (name) => (isGene === null ? ` ${name}` : '');

/** How a sentence names a `cell` or a `gene`. */
export const entityInWords = (kind, name) => (kind === 'cell' && isGene !== null ? cellInWords(name) : `the ${kind} "${name}"`);

/** The column of a source for a text: a row of an obsp matrix is a cell, and a layer's column is a gene or, in a Gene Plot, a cell. */
export function columnInWords({ type, column, locked } = {}) {
    if (isGene === null || !column || !(type === 'obsp' || (type === 'layer' && !isGene(column)))) return column;
    return locked ? 'one cell' : cellInWords(column);
}
