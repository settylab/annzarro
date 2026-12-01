/**
 * The `grouping` entry of a plot row's first select (0.8.2, grouping-top-level-082 T1): a Cell Grouping, and in a Count Plot a
 * cell table, picked at the top level, last in the list, like a column of obs.
 *
 * `grouping` is a menu word and is NEVER stored. The stored setting stays the provider's own, `{type: <the grouping source's type>, key}` for a
 * grouping and `{type: 'table', key}` for a table, so a link made before this entry opens the same plot.
 *
 * This module is pure: it is given the lists of groupings and tables (the provider reads them from the page's panels) and
 * returns what the item select lists and what a choice means. The handlers of the Cell Plot (panels/plot-utilities/listeners.js)
 * and the Count Plot (panels/cell-count/controls.js) share it, so the two rows behave alike.
 */
import { VOCABULARY } from './vocabulary.js';
import { clearSetting } from './axis-aggregate.js';
import { cellGroupType } from './cell-group-source.js';

const G = VOCABULARY.aggregation.groupingEntry;
const S = VOCABULARY.aggregation.sections;

/** The stored source types, and the prefixes of the item select's values. */
// the grouping source's type is the provider's to name (cell-group-source.js declares it as a function, so it is readable on the import cycle)
const GROUP_TYPE = cellGroupType();
export const TABLE_TYPE = 'table';
export const GROUP_PREFIX = `${GROUP_TYPE}:`;
const TABLE_PREFIX = `${TABLE_TYPE}:`;

/** The value of the item select that is no grouping: "New grouping…". */
export const NEW_GROUPING = '__new_grouping__';

/** The item select's value for a grouping. */
export const groupValue = (id) => `${GROUP_PREFIX}${id}`;

const titled = (e) => (e.open ? e.title : G.closed(e.title));

/**
 * What the item select of a row on the `grouping` entry lists: the groupings, then (where the row takes them) the cell tables,
 * each by title in the order they were made, then "New grouping…".
 * @param {{type?: string, key?: string, label?: string}|null} setting - what the row holds
 * @param {{groupings: Array<{id: string, title: string, open: boolean}>, tables?: Array<{id: string, title: string, open: boolean}>, tablesOn?: boolean}} lists
 * @returns {{loose: object[], sections: object[], tail: object[], chosen: string}}
 */
export function groupingContent(setting, { groupings, tables = [], tablesOn = false }) {
    const shownTables = tablesOn ? tables : [];
    const held = setting && setting.key ? (setting.type === TABLE_TYPE ? `${TABLE_PREFIX}${setting.key}` : groupValue(setting.key)) : '';
    const sections = [];
    if (groupings.length) sections.push({ heading: S.groupings, entries: groupings.map((g) => ({ value: groupValue(g.id), text: titled(g) })) });
    if (shownTables.length) sections.push({ heading: S.cellTables, entries: shownTables.map((t) => ({ value: `${TABLE_PREFIX}${t.id}`, text: titled(t) })) });
    const loose = [];
    if (!held) loose.push({ value: '', text: G.choose, disabled: true });
    else if (!sections.some((g) => g.entries.some((e) => e.value === held))) {
        // a panel that is gone stays where it was chosen, marked, so the plot keeps its source and says why
        loose.push({ value: held, text: G.deleted((setting && setting.label) || setting.key) });
    }
    return { loose, sections, tail: [{ value: NEW_GROUPING, text: G.newGrouping }], chosen: held };
}

/** What a value of the item select means: `{type, key}`, `{make: true}` for "New grouping…", or null. */
export function parseEntry(value) {
    if (value === NEW_GROUPING) return { make: true };
    if (typeof value !== 'string') return null;
    if (value.startsWith(GROUP_PREFIX)) return { type: GROUP_TYPE, key: value.slice(GROUP_PREFIX.length) };
    if (value.startsWith(TABLE_PREFIX)) return { type: TABLE_TYPE, key: value.slice(TABLE_PREFIX.length) };
    return null;
}

/**
 * The source a row takes on switching to the entry: the one it held last (`history`), else the first grouping, else (where the
 * row takes tables) the first table; with none, a grouping with no key.
 */
export function firstFor(history = {}, { groupings, tables = [], tablesOn = false }) {
    const shownTables = tablesOn ? tables : [];
    const was = history[GROUP_TYPE] && history[GROUP_TYPE].key;
    if (was && groupings.some((g) => g.id === was)) return { type: GROUP_TYPE, key: was };
    const wasTable = history[TABLE_TYPE] && history[TABLE_TYPE].key;
    if (wasTable && shownTables.some((t) => t.id === wasTable)) return { type: TABLE_TYPE, key: wasTable };
    if (groupings.length) return { type: GROUP_TYPE, key: groupings[0].id };
    if (shownTables.length) return { type: TABLE_TYPE, key: shownTables[0].id };
    return { type: GROUP_TYPE, key: '' };
}

/**
 * The setting a picked source is: the provider's own form, never the menu word `grouping`.
 * @param {{type: string, key: string}} picked
 */
// export-unused-ok: Node tests hold it; the handlers take it through `enter` and `pick`
export function settingFromEntry(picked) {
    return { type: picked.type, key: picked.key, column: '' };
}

/** The row remembers the source it leaves, so choosing the entry again (or the type) takes it back. */
function remember(setting, { type, key, column }) {
    if (!type) return;
    if (!setting.history) setting.history = {};
    const h = setting.history;
    h[type] = { ...(h[type] || {}), key, columns: { ...((h[type] && h[type].columns) || {}), [key]: column } };
}

/**
 * The row switches to the `grouping` entry: it takes the grouping it held last, else the first (`firstFor`), and a set it was
 * on is cleared completely, so no method or layer outlives it. The setting keeps its history.
 * @returns {{type: string, key: string}} what the row took; its `key` is '' when there is nothing to take yet
 */
export function enter(setting, lists) {
    const taken = firstFor(setting.history, lists);
    clearSetting(setting);
    Object.assign(setting, settingFromEntry(taken));
    return taken;
}

/**
 * The item select of a row on the entry chose `value`: a grouping, a table, or "New grouping…" (`make()` opens one beside the
 * plot and returns `{type, key}`, or null). The row remembers what it held and takes the choice.
 * @returns {{type: string, key: string, made?: boolean}|null} the source taken, or null when nothing changed
 */
export function pick(setting, value, { make, tablesOn = false } = {}) {
    const picked = parseEntry(value);
    if (!picked) return null;
    let next = picked;
    if (picked.make) {
        next = make ? make() : null;
        if (!next) return null;
        next = { ...next, made: true };
    }
    if (next.type === TABLE_TYPE && !tablesOn) return null;
    remember(setting, { type: setting.type, key: setting.key, column: setting.column });
    clearSetting(setting);
    Object.assign(setting, settingFromEntry(next));
    return next;
}
