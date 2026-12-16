/**
 * What a many-category colour column needs besides its cells (utils/colour-entries.js): the stored code and the cells of
 * each rank (the server's `category_ranks` reply), read once per column and dataset generation.
 *
 * Up to SIMILAR_MAX_USED used categories every rank is read (3 requests of 1,000 at 2,048); past it only the largest 63,
 * which is all `other` and `repeat` name, and the table is built over a clipped list (utils/colour-entries-table.js).
 */
import { DataManager } from '../../data-manager.js';
import { isAbort } from '../../utils/load-scope.js';
import { GROUP_COLOURS, LEGEND_NAMES, categoryCount, groupLegendLabel } from '../../utils/categories.js';
import { MAX_ENTRIES, SIMILAR_MAX_USED } from '../../utils/colour-entries.js';
import { indexColumnRanks } from '../../utils/index-rank-info.js';

const infos = new Map();
const KEPT = 16;

/**
 * @param {string} datasetPath
 * @param {string} key  the column
 * @param {'obs'|'var'} slot
 * @param {number} used  the column's used categories (the codes route's `used`)
 * @returns {Promise<{used: number, nCategories: number, labels: string[], codes: Int32Array|null, counts: Float64Array|null}|null>}
 *   null when it could not be read: the colours then repeat, as before. `codes` is null on a server that does not send them,
 *   `counts` when a rank has no count. Both are clipped to SIMILAR_MAX_USED + 1 ranks.
 */
export function loadRankInfo(datasetPath, key, slot, used) {
    const id = `${DataManager.getDatasetGeneration()}|${datasetPath}|${slot}|${key}|${used}`;
    if (!infos.has(id)) {
        const made = readRankInfo(datasetPath, key, slot, used).catch((error) => { infos.delete(id); if (isAbort(error)) throw error; return null; });
        infos.set(id, made);
        if (infos.size > KEPT) infos.delete(infos.keys().next().value);
    }
    return infos.get(id);
}

async function readRankInfo(datasetPath, key, slot, used) {
    const structure = await DataManager.getDatasetStructure(datasetPath).catch(() => null);
    const nCategories = categoryCount(structure, slot, key) ?? used;
    const wanted = used <= SIMILAR_MAX_USED ? used : MAX_ENTRIES - 1;
    const length = Math.min(used, SIMILAR_MAX_USED + 1);
    const got = await DataManager.loadCategoryLevels(datasetPath, key, Array.from({ length: wanted }, (_, r) => r), slot);
    const codes = new Int32Array(length), counts = new Float64Array(length), labels = [];
    let haveCodes = wanted > 0, haveCounts = wanted === length;
    for (let r = 0; r < wanted; r++) {
        const [code, cells] = got.stats.get(r) || [null, null];
        labels.push(String(got.labels.get(r) ?? r));
        if (code === null || code === undefined) haveCodes = false; else codes[r] = code;
        if (cells === null || cells === undefined) haveCounts = false; else counts[r] = cells;
    }
    return { used, nCategories, labels, codes: haveCodes ? codes : null, counts: haveCounts ? counts : null };
}

/**
 * The ranks of a colour column the server did not rank. The index (`_index`) is no categorical column, so it has none: its names are
 * one category each, ranked here (utils/index-rank-info.js). Any other series keeps what it has.
 * @param {{role: string, type: string, key: string, dataType: string, values: Array, rankOf: Map|null, rankInfo: Object|null}} q
 * @returns {{rankOf: Map|null, rankInfo: Object|null}}
 */
export function withIndexRanks({ role, type, key, dataType, values, rankOf, rankInfo }) {
    if (role !== 'colour' || (type !== 'obs' && type !== 'var') || key !== '_index' || dataType !== 'categorical' || rankInfo) return { rankOf, rankInfo };
    const index = indexColumnRanks(values);
    return index.info.used > GROUP_COLOURS ? { rankOf: index.rankOf, rankInfo: index.info } : { rankOf, rankInfo };
}

/**
 * Each colour group's legend name from ranked codes alone: the group's
 * lowest ranks among the points (its largest categories) by name, and how
 * many more it has. Reads LEGEND_NAMES labels per colour, at most 192.
 * @returns {Promise<string[]>} GROUP_COLOURS names ('' for an empty colour)
 */
export async function rankedGroupNames(datasetPath, key, slot, codes, missing, signal = null) {
  let top = 0;
  for (let i = 0; i < codes.length; i++) if (codes[i] !== missing && codes[i] > top) top = codes[i];
  const present = new Uint8Array(top + 1);
  for (let i = 0; i < codes.length; i++) if (codes[i] !== missing) present[codes[i]] = 1;
  const lowest = Array.from({ length: GROUP_COLOURS }, () => []);
  const total = new Float64Array(GROUP_COLOURS);
  for (let r = 0; r <= top; r++) {
    if (!present[r]) continue;
    const g = r % GROUP_COLOURS;
    total[g]++;
    if (lowest[g].length < LEGEND_NAMES) lowest[g].push(r);
  }
  const labels = await DataManager.loadCategoryLabels(datasetPath, key, lowest.flat(), slot, signal);
  return lowest.map((ranks, g) => (total[g] ? groupLegendLabel(ranks.map(r => labels.get(r) ?? String(r)), total[g]) : ''));
}

/**
 * The colour column's series, as a plot's data holds it (`data.colorColours` and the rest): one list of fields for the full load
 * and the recolour, so a new one cannot reach only one of them.
 * @param {Object} loaded  loadAxisData's answer
 */
export function colourSeriesFields(loaded) {
    return {
        // a provider's own colours, one per category (a grouping's); the dataset's are read from uns at the draw
        colorColours: loaded.colours || null,
        colorRankOf: loaded.rankOf || null,
        // the stored code and the cells of each rank, for the colour entries (utils/colour-entries-table.js)
        colorRankInfo: loaded.rankInfo || null,   // a grouping's: its own colours and cells (utils/grouping-rank-info.js)
        // each category's place in the legend, a grouping's display order (null: the order the categories came in)
        colorLegendRank: loaded.legendRank || null,
        colorIds: loaded.ids || null,
        colorRanked: !!loaded.ranked,
        colorGroupNames: loaded.groupNames || null,
        // what the legend calls the points without a category: a provider's own words ('Not in any group'), else 'NA'
        colorMissingLabel: loaded.missingLabel || null,
        // the cells of a group that is turned off in the grouping are not drawn: 1 = leave out (createFilterMask)
        colorHide: loaded.hide || null,
        colorHideInfo: loaded.hideInfo || null
    };
}
