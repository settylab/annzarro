/**
 * The levels of a categorical column as the subset dialog uses them: the suggestions of a value field, and the check of what the user's kept
 * filter (the intent) holds that this dataset lacks (`findDormant`, shown by ui/subset-dormant.js).
 */

import { DataManager } from './data-manager.js';
import { TableColumns } from './panels/table-utilities/table-columns.js';
import { savedAsWritten } from './utils/saved-names.js';
import { VALUE_LIST_MAX } from './utils/categories.js';
import { dormantOf } from './utils/subset-carry.js';
import { levelLabel, wordsOf } from './utils/truth-words.js';
import { isNumberType } from './utils/subset.js';
import { emptyEntryCondition, isBooleanColumn, typedDay } from './utils/search-builder.js';

/** A column's levels, or null when they are not listed (more than VALUE_LIST_MAX: a barcode column) or cannot be read. */
export async function levelsOf(columns, col) {
    const column = columns.find(c => c.name === col);
    // not for a column with more than VALUE_LIST_MAX: the list would be the size of the dataset
    if (!column || (column.nCategories !== null && column.nCategories > VALUE_LIST_MAX)) return null;
    try {
        const reply = await DataManager.loadObs({ columns: [col], rows: [0], categories: 'all' });
        const all = reply && reply.categories && reply.categories[col];
        return Array.isArray(all) ? all : null;
    } catch {
        return null;
    }
}

/** Offer a column's levels (`read`, a promise of `levelsOf`) as suggestions (typing values still works without). */
export async function fillCategories(read, datalist) {
    datalist.replaceChildren(...(await read || []).slice(0, 500).map(c => {
        const option = document.createElement('option');
        option.value = String(c);
        if (typeof c === 'boolean') option.label = levelLabel(c);
        return option;
    }));
}

/**
 * What `where` (the kept filter) holds that the open dataset lacks (`dormantOf`): conditions on a column it lacks, and the values of a text
 * condition its column lacks. A column whose levels are not known has its values taken as present.
 * @param {Object[]|undefined} where
 * @param {{name: string, nCategories: number|null}[]} columns - the dataset's obs columns
 */
export async function findDormant(where, columns) {
    const levels = {};
    for (const c of where || []) {
        if (c.any || c.all || (c.op !== 'in' && c.op !== 'not_in') || levels[c.col] !== undefined) continue;
        const all = await levelsOf(columns, c.col);
        levels[c.col] = all ? wordsOf(all) : null;
    }
    return dormantOf(where, { has: (col) => columns.some(x => x.name === col), levels: (col) => levels[col] || null });
}

/**
 * What the loaded values say of the columns a table's filter names and that are not stored as numbers, as the dataset's types do not:
 * which the table shows as Yes/No (by its own test; such a column may be stored as a category, or have no type), and which hold a value
 * that is not a day as YYYY-MM-DD. The values are those the table has loaded, by the same request. And the names of a column, from the reader the
 * table compares with. Where no cell shown has a value and the dataset's type does not tell names from numbers either (a category, or none
 * given), "Equals" and "Not" are not taken over to all cells.
 * @param {Object} config - the table's config (columns, searchBuilderConfig)
 * @param {{name: string, type: string}[]} columns - the dataset's obs columns
 * @param {(column: Object) => string} columnKey - getColumnKey from table-data.js
 * @returns {Promise<{unread: string[], booleans: Set<string>, oddDays: Set<string>, namesOf: Function}>} `unread`: the columns that could not be read
 */
export async function readFiltered(config, columns, columnKey, tableId = '') {
    const named = new Set();
    const walk = (c) => (Array.isArray(c?.criteria) ? c.criteria.forEach(walk) : named.add(c?.origData).add(c?.data));
    walk(config.searchBuilderConfig);
    const names = (config.columns || []).filter(c => c.type === 'obs' && named.has(columnKey(c))
        && columns.some(x => x.name === c.key && !isNumberType(x.type))).map(c => c.key);
    const read = await Promise.all(names.map(name => DataManager.loadObs({ columns: [name] }).then(r => r?.data?.[name], () => null)));
    const namesOf = TableColumns.namesOf(tableId, config.columns);
    const readerOf = (name) => TableColumns.entry(tableId, config.columns.find((c) => c.type === 'obs' && c.key === name))?.reader;
    const held = (name) => !!(readerOf(name)?.codes || readerOf(name)?.vec);
    const untold = (crit) => /^!?=$/.test(crit.condition) && !emptyEntryCondition(crit)
        && names.some((name) => columnKey({ type: 'obs', key: name }) === crit.origData && readerOf(name)?.categories?.length === 0
            && /^(categor|$)/.test(columns.find((c) => c.name === name).type || ''));
    const which = (test) => names.filter((_, i) => Array.isArray(read[i]) && test(read[i]));
    const isDay = (v) => v === null || v === undefined || v === '' || typedDay(v) === v;
    return {
        // or whose values the table does not hold yet: what a condition on it means is not known before
        unread: names.filter((name, i) => !Array.isArray(read[i]) || !held(name)),
        booleans: new Set([...columns.filter(c => /bool/i.test(c.type)).map(c => c.name), ...which(isBooleanColumn)]),
        oddDays: new Set(which(values => !values.every(isDay))),
        namesOf: (name) => (readerOf(name)?.codes ? readerOf(name).categories : readerOf(name)?.vec ? null : undefined),
        filter: savedAsWritten(config.searchBuilderConfig || {}, namesOf, true),      // read now: the table may not have been when it was saved
        refused: (crit) => TableColumns.refusalOf(tableId, config.columns, crit).replace(/\.$/, '')
            || (untold(crit) ? `${crit.data} ${crit.condition} (no cell shown has a value in this column)` : '')
    };
}
