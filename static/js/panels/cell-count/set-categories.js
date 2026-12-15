/**
 * The categories of an obs column a "Levels of a column" set picks from (moved out of sets.js to make room).
 */
import { DataManager } from '../../data-manager.js';
import { categoryChoices, isBooleanColumn } from '../../utils/set-plot-model.js';
import { sourceFromSetting, isNumericSource } from './controls-model.js';
import { GROUPING_LIMITS } from '../../utils/cell-grouping.js';

/** dataset + column -> {ids, labels} | {tooMany} | Promise: the categories a "Levels of a column" set picks from. */
const categoryCache = new Map();

/**
 * The categories of an obs column as level ids, most frequent first (the obs route's whole-column ranking), or null
 * while they load (`onLoaded` is called once they are in). A column of more categories than a grouping's level limit
 * is not listed: a condition or a grouping is the way there.
 */
export function categoriesOf(structure, column, onLoaded) {
    const dataset = DataManager.getCurrentDataset();
    const key = `${dataset}\u0001${column}`;
    const got = categoryCache.get(key);
    if (got && !(got instanceof Promise)) return got;
    if (got) return null;
    const info = structure.obs.columns_info[column] || {};
    const n = Number.isInteger(info.n_categories) ? info.n_categories : 0;
    if (n > GROUPING_LIMITS.levels) {
        const out = { tooMany: n };
        categoryCache.set(key, out);
        return out;
    }
    const ranks = Array.from({ length: n }, (_, i) => i);
    const loading = DataManager.loadCategoryLevels(dataset, column, ranks).then(({ labels, ids }) => {
        // the server's ids, not ones made from the labels (JSON numbers: a float32 or a 2**53+1 is not what is stored)
        categoryCache.set(key, categoryChoices(ranks.map((r) => labels.get(r)), ranks.map((r) => ids.get(r))));
        onLoaded();
    }, (error) => {
        categoryCache.delete(key);
        console.error('Count plot sets:', error);
    });
    categoryCache.set(key, loading);
    return null;
}

/** The obs columns a kind lists: booleans for a boolean column, the other non-numeric ones for levels. */
export function obsColumns(structure, kind) {
    const obs = structure && structure.obs;
    if (!obs) return [];
    const index = obs.index;
    return (obs.columns || []).filter((c) => c !== '_index' && c !== index).filter((c) => (kind === 'boolean'
        ? isBooleanColumn(structure, c) : !isBooleanColumn(structure, c) && !isNumericSource({ type: 'obs', key: c }, structure)));
}

/**
 * A condition's source was changed: store it, with the number and operator the set has, when it names a number and the
 * number is there. Until then only the number committed, and a new column was lost unless it was touched.
 * @param {Object} s - the row's axis setting
 * @param {HTMLInputElement} value - the number box
 * @param {Object} structure
 * @param {() => void} take - the editor's commit
 */
export function settleCondition(s, value, structure, take) {
    const source = sourceFromSetting(s);
    if (!source || value.value.trim() === '' || (source.type !== 'obs' && !source.column)) return;
    if (isNumericSource(source, structure)) take();
}
