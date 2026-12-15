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
import { stableStringify } from './url-history.js';

const LETTERS = 'ABCDEFGHIJKLMNOP';
/** The fixed locale of every name order (utils/grouping-order.js): natural order, `T2` before `T10`, no case. */
const COLLATOR = new Intl.Collator('en', { numeric: true, sensitivity: 'base' });

/**
 * The rule stored in a config. A value that is not understood is Manual, never an error.
 * @param {Object} config
 * @returns {{by: (null|'size'|'name'), reverse: boolean}}
 */
export function setOrderOf(config) {
    const o = config && config.setOrder;
    const by = o && typeof o === 'object' && (o.by === 'size' || o.by === 'name') ? o.by : null;
    return { by, reverse: !!by && o.reverse === true };
}

/**
 * The sets in display order, as indexes of `config.sets`. Manual: the array. By cells: most cells first among the cells shown
 * (`sizes`, one number per set; a set with none yet waits after the others, so rows move once, when its drawing arrives). By name: the shown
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
        if (!Array.isArray(sizes)) return all;
        // a set whose size is not known yet (a set just added, its drawing on the way) waits at the end: the rows move once, when it arrives
        const known = live.filter((i) => Number.isFinite(sizes[i])).sort((a, b) => sign * (sizes[b] - sizes[a]) || a - b);
        return [...known, ...live.filter((i) => !Number.isFinite(sizes[i])), ...off];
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
function arrangeSets(config, order) {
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
export function chooseSetRule(config, by, order) {
    if (!by) return arrangeSets(config, order);
    const next = { ...config, sets: pinSetColours(config.sets || []), setOrder: { by } };
    return next;
}

/** Reverse: under a rule it toggles the rule's flag, under Manual it reverses the array (the sets), colours stored. */
export function reverseSets(config, order) {
    const { by, reverse } = setOrderOf(config);
    if (!by) return arrangeSets(config, [...order].reverse());
    const next = { ...config, sets: pinSetColours(config.sets || []), setOrder: reverse ? { by } : { by, reverse: true } };
    return next;
}

/**
 * The axes of a sets grid, in a canonical order: by what each set reads (its source and member on the wire), not by the order the
 * sets are listed. Moving a set, like a rename or a colour, then asks the server nothing and keeps the grid held (3.1). Each axis names
 * its set (`set`, its index in the config), and the SetPlot finds a set's axis by it.
 * @param {Object[]} sets
 * @param {(set: Object) => (Object|undefined)} memberFor - a set's member on the wire
 * @returns {{state: 'ready', inputs: {input: 'sets', set: number}[], partitionings: {source: Object}[], members: (Object|undefined)[]}}
 */
export function setsAxes(sets, memberFor) {
    const members = sets.map((set) => memberFor(set));
    const wire = sets.map((set, i) => stableStringify([set.source, members[i] || null]));
    const canonical = sets.map((_, i) => i).sort((a, b) => (wire[a] < wire[b] ? -1 : wire[a] > wire[b] ? 1 : a - b));
    return {
        state: 'ready', inputs: canonical.map((i) => ({ input: 'sets', set: i })),
        partitionings: canonical.map((i) => ({ source: sets[i].source })), members: canonical.map((i) => members[i])
    };
}
