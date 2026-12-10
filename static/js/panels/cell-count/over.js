/**
 * The level limit on the Count Plot's inputs (design-091-cgene-levels, Amendment 3d), for the panel: what an input's limit makes of it now, with the
 * category names of an over-limit column read alone (utils/over-levels.js), and the tag of an optional input that was left out. The rules are
 * utils/count-levels-limit.js (the plan) and utils/plot-levels.js (`limitOf`, `checkOf`).
 */
import { limitOf, levelState, checkOf } from '../../utils/plot-levels.js';
import { modeLimits } from '../../utils/count-plot-model.js';
import { sourceLevelsOf } from '../../utils/count-levels-limit.js';
import { createOverLevels } from '../../utils/over-levels.js';
import { LEVEL_LIMIT_WORDS as L } from '../../utils/level-limit-words.js';

/** The category names of the over-limit columns, read alone (one light read each, kept per dataset). */
export const createCountOver = (DataManager, onChange) => createOverLevels({ DataManager, onChange });

/** The partitioning behind an input id ('factor' is Color by of a 2D histogram). */
const inputOf = (config, field) => (field === 'factor' ? (config.value && config.value.factor) || null : config[field] || null);

/**
 * What the limit makes of `field` now.
 * @param {Object} config - the config as the mode shows it
 * @param {string} field - 'x', 'y', 'split' or 'factor'
 * @param {?Object} structure
 * @param {{of: Function, peek: Function}} over - createOverLevels' result
 * @param {boolean} [load] - start reading the column's names (the pop-over wants them)
 * @returns {{lim: Object, check: Object, listing: ?Object, p: ?Object}}
 */
export function overOf(config, field, structure, over, load = false) {
    const p = inputOf(config, field);
    const limits = modeLimits(config.mode) || {};
    const cap = limits[field] ? limits[field].levels : null;
    const lim = p ? limitOf(sourceLevelsOf(p.source, structure), cap) : limitOf(null, null);
    const state = levelState(p);
    if (!lim.over) return { lim, check: checkOf(state, lim, []), listing: null, p };
    const listing = load ? over.of(p.source.key) : over.peek(p.source.key);
    return { lim, check: checkOf(state, lim, listing && listing.state === 'ready' ? listing.ids : state.ticked), listing, p };
}

overOf.sourceLevels = (p, structure) => sourceLevelsOf(p.source, structure);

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
