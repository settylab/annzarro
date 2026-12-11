/**
 * The level limit on the Count Plot's inputs (design-091-cgene-levels, Amendment 3d), for the panel: what an input's limit makes of it now, with the
 * category names of an over-limit column read alone (utils/over-levels.js), and the tag of an optional input that was left out. The rules are
 * utils/count-levels-limit.js (the plan) and utils/plot-levels.js (`limitOf`, `checkOf`).
 */
import { limitOf, levelState, checkOf } from '../../utils/plot-levels.js';
import { modeLimits } from '../../utils/count-plot-model.js';
import { categoryCount } from '../../utils/categories.js';
import { createOverLevels } from '../../utils/over-levels.js';
import { LEVEL_LIMIT_WORDS as L } from '../../utils/level-limit-words.js';

/**
 * The columns over a level limit and their category names (utils/over-levels.js), with a token for the plans: what the page has learned from the
 * server's `too_many_levels` refusals is part of what a plan reads, so a plan is made again when it changes.
 */
export function createCountOver(DataManager, onChange) {
    const base = createOverLevels({ DataManager, onChange });
    let version = 0;
    let token = null;
    return {
        ...base,
        learn(key, count, cap) { const news = base.learn(key, count, cap); if (news) version++; return news; },
        clear() { base.clear(); version++; },
        /** The same object while neither the structure nor what was learned changes. */
        token(structure) { if (!token || token.structure !== structure || token.version !== version) token = { structure, version }; return token; },
        /** How many levels with cells an obs input's column has, when the server said so; null before. */
        levelsOf(p) { const told = p && p.source && p.source.type === 'obs' ? base.learned(p.source.key) : null; return told ? told.count : null; }
    };
}

/**
 * A refusal of the grid for the level limit (`too_many_levels`, with the count and the limit) is learned for the input's column: the input is over from
 * then on (inactive until a subset is ticked).
 * @param {Object} over - createCountOver's
 * @param {?Object} snap - the grid's snapshot
 * @param {() => ?Object} planOf - the plan of the config now (made only for a refusal)
 * @param {Object} config - the config as the mode shows it
 * @param {{snapshot: Function}} store - the group store, which holds the refusal's figures
 * @param {(key: string) => boolean} [isCategory] - whether the obs column is a category column (a number read by its values, a text column and the cell names have no list of categories)
 * @returns {boolean} whether this is news
 */
export function learnFromRefusal(over, snap, planOf, config, store, isCategory = () => true) {
    if (!snap || snap.state !== 'refused' || !snap.key) return false;
    const fig = (store.snapshot(snap.key).header || {}).refused || snap.refused;
    if (!fig || fig.reason !== 'too_many_levels' || !Number.isInteger(fig.axis) || !Number.isFinite(fig.count) || !Number.isFinite(fig.limit)) return false;
    const plan = planOf();
    const input = plan && plan.state === 'ready' ? plan.inputs[fig.axis] : null;
    const p = input ? inputOf(config, input.input) : null;
    return !!p && p.source.type === 'obs' && isCategory(p.source.key) && over.learn(p.source.key, fig.count, fig.limit);
}

/** Whether an obs column is a category column (the structure lists its categories); a number read by its values, text and the cell names are not. */
export const isCategoryColumn = (structure, key) => categoryCount(structure, 'obs', key) !== null;

/** The partitioning behind an input id ('factor' is Color by of a 2D histogram). */
const inputOf = (config, field) => (field === 'factor' ? (config.value && config.value.factor) || null : config[field] || null);

/**
 * What the limit makes of `field` now.
 * @param {Object} config - the config as the mode shows it
 * @param {string} field - 'x', 'y', 'split' or 'factor'
 * @param {{of: Function, peek: Function}} over - createOverLevels' result
 * @param {boolean} [load] - start reading the column's names (the pop-over wants them)
 * @returns {{lim: Object, check: Object, listing: ?Object, p: ?Object}}
 */
export function overOf(config, field, over, load = false) {
    const p = inputOf(config, field);
    const limits = modeLimits(config.mode) || {};
    const cap = limits[field] ? limits[field].levels : null;
    const lim = limitOf(over.levelsOf(p), cap);
    const state = levelState(p);
    if (!lim.over) return { lim, check: checkOf(state, lim, []), listing: null, p };
    const listing = load ? over.of(p.source.key) : over.peek(p.source.key);
    return { lim, check: checkOf(state, lim, listing && listing.state === 'ready' ? listing.ids : state.ticked), listing, p };
}

/**
 * The strip tag of the optional inputs a plan left out for their level limit: "Split not used: sample has 46 levels. More than 8 can't be drawn; choose a subset."
 * @param {?{skipped?: Array<{input: string, count: number, cap: number, ticked: number, tooMany: boolean}>}} plan
 * @param {Object} config - the config as the mode shows it
 * @param {Object} rows - the row names (VOCABULARY.countPlot.rows)
 * @param {(source: Object) => string} titleOf
 */
export function skippedTag(plan, config, rows, titleOf) {
    const list = plan && plan.skipped;
    if (!list || !list.length) return null;
    const name = (f) => rows[f] || f;
    const column = (f) => { const p = inputOf(config, f); return (p && (titleOf(p.source) || p.source.key)) || name(f); };
    const text = list.map((s) => `${name(s.input)} not used: ${s.tooMany ? L.tooManyTicked(column(s.input), s.ticked, s.cap) : L.tooMany(column(s.input), s.count, s.cap)}`).join(' ');
    return { text: `${list.map((s) => name(s.input)).join(', ')} not used`, title: text, severity: 'warning' };
}
