/**
 * @module agents/users-cells
 * An agent without Values hears a stand-in for each cell the user's view names. A set it sends back holds the stand-in: here each one becomes
 * what the user has at that place now.
 */

/** `CELL_STANDIN` of annzarro/agent/check.py. */
const CELL_STANDIN = '<cell name>';

const same = (a, b, keys) => !!b && typeof b === 'object' && keys.every((k) => a[k] === b[k]);

/** Every condition of a filter, those in its groups included. */
const conditionsOf = (list) => (Array.isArray(list) ? list : []).flatMap((c) => (c && (Array.isArray(c.any) || Array.isArray(c.all)) ? conditionsOf(c.any || c.all) : [c]));

/** A filter's conditions with the user's cells: those of the one condition the user has on this column with this operator. None or several: the stand-in stays. */
function filledWhere(list, own) {
    return list.map((c) => {
        if (!c || typeof c !== 'object') return c;
        for (const logic of ['any', 'all']) if (Array.isArray(c[logic])) return { ...c, [logic]: filledWhere(c[logic], own) };
        const key = Array.isArray(c.values) && c.values[0] === CELL_STANDIN ? 'values' : c.value === CELL_STANDIN ? 'value' : null;
        const found = key ? own.filter((mine) => same(c, mine, ['col', 'op']) && mine[key]) : [];
        return found.length === 1 ? { ...c, [key]: found[0][key] } : c;
    });
}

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
    return out;
}

/**
 * @param {object} document - a panel set's document
 * @param {object|null} live - the view on screen
 * @returns {object} `document` itself where it holds no stand-in
 */
export function withUsersCells(document, live) {
    if (!document || !document.view || !JSON.stringify(document.view).includes(CELL_STANDIN)) return document;
    const { subset, ...rest } = document.view;
    const view = filled(rest, live || {});
    if (view.constants && view.constants.focusedCell === CELL_STANDIN) delete view.constants.focusedCell;       // the user has none focused
    if (subset !== undefined) view.subset = subset && Array.isArray(subset.where) ? { ...subset, where: filledWhere(subset.where, conditionsOf(live && live.subset && live.subset.where)) } : subset;
    return { ...document, view };
}

/** What a set filled by `withUsersCells` still cannot say, in words for its card; '' where nothing is left. */
export const cellsUnknown = (document) => (JSON.stringify((document.view && document.view.subset) || '').includes(CELL_STANDIN)
    ? 'A condition on cell names could not be matched to your view. Check which cells are shown after you accept.' : '');
