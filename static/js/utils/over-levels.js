/**
 * An item over the level limit (design-091-cgene-levels, Amendment 3d), shared by the Cell-Gene Groups row, the Count Plot and the factors: the Cell-Gene Groups row, for one: an obs column with more categories than a grouping holds
 * cannot be read whole, so the plot asks for its ticked levels only (`levels` on the column's grouping) and the Choose levels list is fed by the
 * column's category names alone (one light read of `rows: [0]`, as the subset dialog's suggestions are), never by a reply. Pure parts here, so Node tests cover them.
 */
import { limitOf, levelState, checkOf, effectiveOf } from './plot-levels.js';
import { categoryCount } from './categories.js';
import { limit } from './limits.js';
import { canonLabel } from './level-id.js';

/** At most this many names are listed (the subset dialog's own bound for a list to pick from). */
const LISTED_MAX = 10000;

/**
 * The limit of the Groups row: an obs column over `limit('groups')` categories, known from the dataset structure before any read. A grouping's own
 * count is the grouping's (it refuses itself), so only a column is ever over here.
 * @param {?{type: string, key: string}} axis
 * @param {?Object} structure
 */
function axisLimit(axis, structure, learned = null) {
    if (!axis || axis.type !== 'obs') return limitOf(null, null);
    const known = categoryCount(structure, 'obs', axis.key);
    // a count the structure lacks is learned from the server's refusal (it carries `count` and `limit`)
    return known === null && learned ? limitOf(learned.count, learned.cap) : limitOf(known, limit('groups'));
}

/** The level ids of a list of category names (`c:` and the name), the names as they come. */
function listedLevels(names) {
    const list = (names || []).slice(0, LISTED_MAX);
    return { ids: list.map((v) => canonLabel(v)), names: list.map((v) => String(v)) };
}

/**
 * The category names of the over-limit columns asked for, one light read each, kept per dataset.
 * @param {{loadObs: Function}} DataManager
 * @param {() => void} onChange - called when a read ends
 */
export function createOverLevels({ DataManager, onChange }) {
    const held = new Map();
    const learned = new Map();
    return {
        /** The listing of `key`: `{state: 'loading'|'ready'|'failed', ids, names}`; the read starts at the first ask. */
        of(key) {
            let entry = held.get(key);
            if (!entry) {
                entry = { state: 'loading', ids: [], names: [] };
                held.set(key, entry);
                Promise.resolve(DataManager.loadObs({ columns: [key], rows: [0], categories: 'all' })).then((reply) => {
                    Object.assign(entry, listedLevels((reply && reply.categories && reply.categories[key]) || []), { state: 'ready' });
                }).catch(() => { entry.state = 'failed'; }).then(() => onChange());
            }
            return entry;
        },
        /**
         * The server refused `key` for its number of levels with a count the page did not have (I2): kept, so the row is inactive from now on.
         * @returns {boolean} whether this is news
         */
        learn(key, count, cap) {
            const was = learned.get(key);
            if (was && was.count === count && was.cap === cap) return false;
            learned.set(key, { count, cap });
            return true;
        },
        learned: (key) => learned.get(key) || null,
        /** The listing of `key` if it was asked for, else null; starts nothing. */
        peek(key) { return held.get(key) || null; },
        /** Forget everything read (the dataset changed). */
        clear() { held.clear(); learned.clear(); }
    };
}

/**
 * What the limit makes of the Groups row now: its limit, whether it is inactive (over, with none of its levels ticked, or too many), and the
 * levels the column's grouping is asked for (the present ticked ids) when over.
 * @param {?Object} axis - the cell axis
 * @param {?Object} structure
 * @param {{of: (key: string) => Object}} over - createOverLevels' result
 * @param {boolean} [load] - start reading the column's names (the pop-over wants them; a hot path does not)
 * @returns {{lim: Object, check: Object, listing: ?Object, levels: ?string[]}}
 */
export function overState(axis, structure, over, load = false) {
    const lim = axisLimit(axis, structure, axis && over ? over.learned(axis.key) : null);
    if (!lim.over) return { lim, check: checkOf(levelState(axis), lim, []), listing: null, levels: null };
    const listing = load ? over.of(axis.key) : over.peek(axis.key);
    const present = listing && listing.state === 'ready' ? listing.ids : null;
    return { lim, check: checkOf(levelState(axis), lim, present || levelState(axis).ticked), listing, levels: effectiveOf(axis, lim, present).levels };
}

/**
 * A snapshot of an obs column's group source that is a `too_many_levels` refusal: learn its count and limit (I2) so the row becomes inactive.
 * @param {{learn: Function}} over - createOverLevels' result
 * @param {?Object} axis - the cell axis
 * @param {Object} snap - the source's snapshot
 * @param {{snapshot: (key: string) => {header: ?Object}}} store - the group store, which holds the refusal's figures
 * @returns {boolean} true when this is news
 */
export function learnRefusal(over, axis, snap, store) {
    if (!axis || axis.type !== 'obs' || !snap || snap.state !== 'refused') return false;
    const header = snap.key ? store.snapshot(snap.key).header : null;
    const refused = (header && header.refused) || snap.refused;
    if (!refused || refused.reason !== 'too_many_levels' || !Number.isFinite(refused.count) || !Number.isFinite(refused.limit)) return false;
    return over.learn(axis.key, refused.count, refused.limit);
}
