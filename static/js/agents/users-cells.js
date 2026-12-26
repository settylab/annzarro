/**
 * @module agents/users-cells
 * An agent without Values hears a stand-in for each cell the user's view names. A set it sends back holds the stand-in: here each one becomes
 * what the user has at that place now.
 */

/** `CELL_STANDIN` of annzarro/agent/check.py. */
export const CELL_STANDIN = '<cell name>';

const same = (a, b, keys) => !!b && typeof b === 'object' && keys.every((k) => a[k] === b[k]);

/** `value` with the stand-ins filled from `live`, the value at the same place of the view on screen. */
function filled(value, live) {
    if (Array.isArray(value)) return value.map((item, i) => filled(item, Array.isArray(live) ? live[i] : undefined));
    if (!value || typeof value !== 'object') return typeof value === 'string' && value.includes(CELL_STANDIN) && typeof live === 'string' ? live : value;
    const out = {};
    for (const [key, item] of Object.entries(value)) out[key] = filled(item, live && typeof live === 'object' ? live[key] : undefined);
    if (value.column === CELL_STANDIN && !(same(value, live, ['type', 'key', 'locked']) && live.column)) {
        delete out.column;       // the user has no such locked cell: it follows the focus
        delete out.locked;
    }
    if (value.searchText === CELL_STANDIN && out.searchText === CELL_STANDIN) out.searchText = '';
    if (Array.isArray(value.values) && value.values[0] === CELL_STANDIN) out.values = same(value, live, ['col', 'op']) && Array.isArray(live.values) ? live.values : value.values;
    return out;
}

/**
 * @param {object} document - a panel set's document
 * @param {object|null} live - the view on screen
 * @returns {object} `document` itself where it holds no stand-in
 */
export function withUsersCells(document, live) {
    if (!document || !document.view || !JSON.stringify(document.view).includes(CELL_STANDIN)) return document;
    return { ...document, view: filled(document.view, live || {}) };
}
