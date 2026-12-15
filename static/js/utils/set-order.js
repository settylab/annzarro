/**
 * The order of the sets of a Venn or UpSet (design-sets-order-ux.md 3.1): one display order for the set list, the letters, the
 * UpSet matrix rows and the Venn places.
 *
 * The manual order is the order of `config.sets`. A rule is a display field over it, `config.setOrder = {by: 'size'|'name',
 * reverse: true}` (each part written only when not the default; absent is Manual). A rule never changes the request, so choosing
 * one asks the server nothing. A hand move under a rule writes the order shown into `config.sets` and removes the rule, in one
 * step. Every function here is pure and returns a config (or an order); the panel commits it.
 *
 * Pure, so Node tests cover it.
 */
import { pinSetColours } from './set-colours.js';

const LETTERS = 'ABCDEFGHIJKLMNOP';
/** The fixed locale of every name order (utils/grouping-order.js): natural order, `T2` before `T10`, no case. */
const COLLATOR = new Intl.Collator('en', { numeric: true, sensitivity: 'base' });

/**
 * The rule stored in a config. A value that is not understood is Manual, never an error.
 * @param {Object} config
 * @returns {{by: (null|'size'|'name'), reverse: boolean}}
 */
// export-unused-ok: the set list (panels/cell-count/sets.js) calls it in the next step
export function setOrderOf(config) {
    const o = config && config.setOrder;
    const by = o && typeof o === 'object' && (o.by === 'size' || o.by === 'name') ? o.by : null;
    return { by, reverse: !!by && o.reverse === true };
}

/**
 * The sets in display order, as indexes of `config.sets`. Manual: the array. By cells: most cells first among the cells shown
 * (`sizes`, one number per set; while one is missing the array order stands, so rows do not jump twice). By name: the shown
 * name, natural order. Reverse turns the rule round; ties keep the array order. A set that is off sorts last, array order.
 * @param {Object} config
 * @param {{names?: string[], states?: string[], sizes?: ?number[]}} [ctx]
 * @returns {number[]}
 */
export function displayOrder(config, ctx = {}) {
    const n = Array.isArray(config.sets) ? config.sets.length : 0;
    const all = Array.from({ length: n }, (_, i) => i);
    const { by, reverse } = setOrderOf(config);
    if (!by) return all;
    const states = ctx.states || [];
    const live = all.filter((i) => states[i] !== 'off');
    const off = all.filter((i) => states[i] === 'off');
    const sign = reverse ? -1 : 1;
    if (by === 'size') {
        const sizes = ctx.sizes;
        if (!Array.isArray(sizes) || !live.every((i) => Number.isFinite(sizes[i]))) return all;
        live.sort((a, b) => sign * (sizes[b] - sizes[a]) || a - b);
    } else {
        const names = ctx.names || [];
        live.sort((a, b) => sign * COLLATOR.compare(String(names[a] || ''), String(names[b] || '')) || a - b);
    }
    return [...live, ...off];
}

/**
 * The letter of each set, by index of `config.sets`: A is the first set shown; a set that is off has none ('').
 * @param {number[]} order - `displayOrder`
 * @param {string[]} [states]
 * @returns {string[]}
 */
export function lettersOf(order, states = []) {
    const letters = new Array(order.length).fill('');
    let j = 0;
    for (const i of order) if (states[i] !== 'off') letters[i] = LETTERS[j++] || '';
    return letters;
}

/** The config with its sets written in `order` (indexes of `config.sets`), the rule removed and every colour stored. */
// export-unused-ok: the set list (panels/cell-count/sets.js) calls it in the next step
export function arrangeSets(config, order) {
    const sets = pinSetColours(config.sets || []);
    const next = { ...config, sets: order.map((i) => sets[i]) };
    delete next.setOrder;
    return next;
}

/**
 * A hand move: the set shown at place `from` goes to place `to` of the order shown. Under a rule the order shown is written
 * into the sets and the rule goes ("Order is now manual"). Null when nothing moves.
 * @param {Object} config
 * @param {number[]} order - `displayOrder`, the order shown now
 * @param {number} from
 * @param {number} to
 */
// export-unused-ok: the set list (panels/cell-count/sets.js) calls it in the next step
export function moveSet(config, order, from, to) {
    if (from === to || from < 0 || to < 0 || from >= order.length || to >= order.length) return null;
    const next = [...order];
    const [moved] = next.splice(from, 1);
    next.splice(to, 0, moved);
    return arrangeSets(config, next);
}

/**
 * Choose a rule: `by` 'size' or 'name', or null for Manual. A rule starts unreversed; Manual writes the order shown into the sets, so the list does not jump. Colours are stored.
 */
// export-unused-ok: the set list (panels/cell-count/sets.js) calls it in the next step
export function chooseSetRule(config, by, order) {
    if (!by) return arrangeSets(config, order);
    const next = { ...config, sets: pinSetColours(config.sets || []), setOrder: { by } };
    return next;
}

/** Reverse: under a rule it toggles the rule's flag, under Manual it reverses the array (the sets), colours stored. */
// export-unused-ok: the set list (panels/cell-count/sets.js) calls it in the next step
export function reverseSets(config, order) {
    const { by, reverse } = setOrderOf(config);
    if (!by) return arrangeSets(config, [...order].reverse());
    const next = { ...config, sets: pinSetColours(config.sets || []), setOrder: reverse ? { by } : { by, reverse: true } };
    return next;
}
