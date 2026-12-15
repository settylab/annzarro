/**
 * The categories of an obs column a "Levels of a column" set picks from (moved out of sets.js to make room).
 */
import { DataManager } from '../../data-manager.js';
import { categoryChoices } from '../../utils/set-plot-model.js';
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
