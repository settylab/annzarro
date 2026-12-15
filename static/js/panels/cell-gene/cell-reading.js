/**
 * What one value of a one-row section is over cells (Box, Violin, Swarm): each cell's score by the section's method.
 */
import { methodShort } from '../../utils/signature-options.js';
import { downDefinition } from '../../utils/gene-signature.js';
import { ONE_ROW_WORDS } from '../../utils/vocabulary-one-row.js';

/**
 * The card's line: "Each cell: mean of 12 genes · logged_counts.", then, with down genes, how they weigh.
 * @param {{method: string, layer: string, recipe: ?Object, total: number}} p - `total` the section's genes in the dataset
 * @returns {string}
 */
export function cellReading({ method, layer, recipe, total }) {
    const down = recipe ? downDefinition(recipe, method) : '';
    return [ONE_ROW_WORDS.line(methodShort(method), total, layer), down].filter(Boolean).join(' ');
}
