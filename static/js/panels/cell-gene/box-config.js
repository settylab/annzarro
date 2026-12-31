/**
 * The look of a box, violin or swarm in a stored Cell-Gene configuration (`box`; design A.6 and 0.9.1 swarm section 1.6),
 * only what is off its default. Moved out of sections.js, which has no lines to spare.
 */
import { isColourString } from '../../utils/uns-palette.js';
import { BOX_ARRANGEMENTS, DEFAULT_BOXES, isDistributionMode } from '../../utils/cell-gene-model.js';
import { cellScoreOf } from '../../utils/box-cells.js';

/** Whether the dots of Gene, over groups are in their groups' colors when the link says nothing (Values ▾ ▸ Group colors); one place, as it may be reversed. */
// export-unused-ok: options-swarm.js and the Node test read it
export const GROUP_COLOURS_DEFAULT = true;
/** Whether the dots of a Swarm of Gene, over groups are in their groups' colors under this `box`. */
// export-unused-ok: options-swarm.js reads it
export const groupColoursOn = (box) => (box && typeof box.groupColors === 'boolean' ? box.groupColors : GROUP_COLOURS_DEFAULT);
const isObject = (v) => !!v && typeof v === 'object' && !Array.isArray(v);
const isText = (v) => typeof v === 'string' && v !== '';

/**
 * `whiskers` 'range', `points` 'all' or 'none' (a Box), `violinPoints` 'all' (a Violin; absent is none, whatever `points` says), `width` 0.1 to 1, `opacity` 0 to 1, `color` a color, `inner` false, `mean` true (a
 * marker at each mean); of a Swarm: `swarm` 'jitter' (absent is Auto: a beeswarm where it fits), `pointSize` 2 to 10 (4),
 * `pointOpacity` 0.1 to 1 (0.8), `median` false (the median line is on), `palette` the id of the Gene colors palette, `groupColors` (Gene, over groups: the dots in their groups' colors) and `geneColors` false (Group, over genes: the dots in their groups' color).
 * Anything else is dropped, with a problem line for a value that is not allowed.
 * @param {*} raw
 * @param {string[]} problems
 * @returns {Object|null}
 */
export function cleanBox(raw, problems) {
    if (!isObject(raw)) {
        if (raw !== undefined) problems.push('box: not a list of settings, left out');
        return null;
    }
    const out = {};
    const drop = (key, why) => problems.push(`box.${key}: ${why}, the default used`);
    if ('whiskers' in raw) { if (raw.whiskers === 'range') out.whiskers = 'range'; else if (raw.whiskers !== 'tukey') drop('whiskers', 'not tukey or range'); }
    if ('points' in raw) { if (raw.points === 'all' || raw.points === 'none') out.points = raw.points; else if (raw.points !== 'outliers') drop('points', 'not outliers, all or none'); }
    if ('violinPoints' in raw) { if (raw.violinPoints === 'all') out.violinPoints = 'all'; else if (raw.violinPoints !== 'none') drop('violinPoints', 'not all or none'); }
    if ('swarm' in raw) { if (raw.swarm === 'jitter') out.swarm = 'jitter'; else if (raw.swarm !== 'auto') drop('swarm', 'not auto or jitter'); }
    const unit = (key, lo, hi, dflt) => {
        if (!(key in raw)) return;
        const v = raw[key];
        if (typeof v === 'number' && Number.isFinite(v) && v >= lo && v <= hi) { if (v !== dflt) out[key] = v; } else drop(key, `not a number from ${lo} to ${hi}`);
    };
    unit('width', 0.1, 1, 0.7);
    unit('opacity', 0, 1, 0.5);
    unit('pointSize', 2, 10, 4);
    unit('pointOpacity', 0.1, 1, 0.8);
    if ('color' in raw) { if (isText(raw.color) && isColourString(raw.color)) out.color = raw.color.trim(); else if (raw.color !== undefined) drop('color', 'not a color'); }
    if ('palette' in raw) { if (isText(raw.palette)) out.palette = raw.palette; else if (raw.palette !== undefined) drop('palette', 'not a palette id'); }
    const flag = (key, off) => {
        if (key in raw) { if (raw[key] === off) out[key] = off; else if (raw[key] !== !off) drop(key, 'not true or false'); }
    };
    flag('inner', false);
    flag('mean', true);
    flag('median', false);
    // Group colors is kept when it is not the default; Group color of Group, over genes (`geneColors`) only as false
    flag('groupColors', !GROUP_COLOURS_DEFAULT);
    flag('geneColors', false);
    return Object.keys(out).length ? out : null;
}

/**
 * `boxes` (what a box holds: absent is the default) and `cells` (`'groups'`: Gene, over cells split by the Groups; absent is every cell in one box
 * per gene, as a 0.9.0 link draws it), cleaned in `config` in place; both are kept while the mode is Dots or Heatmap.
 */
export function cleanArrangement(src, config, problems) {
    // the reference line's off flag is written only as `true` and only beside a value (design 0.9.1 amendment 2026-12-10); anything else is dropped, silently
    if (config.valueRefOff !== true || !Number.isFinite(config.valueRef)) delete config.valueRefOff;
    if (!BOX_ARRANGEMENTS.some((a) => a.value === src.boxes) || src.boxes === DEFAULT_BOXES) {
        if ('boxes' in src && src.boxes !== undefined && src.boxes !== DEFAULT_BOXES) problems.push(`boxes ${JSON.stringify(src.boxes)} is not known, ${DEFAULT_BOXES} used`);
        delete config.boxes;
    }
    if (src.cells !== 'groups') {
        if ('cells' in src && src.cells !== undefined && src.cells !== 'all') problems.push(`cells ${JSON.stringify(src.cells)} is not groups, all cells used`);
        delete config.cells;
    }
    // the score method of the one-row sections over cells: written only when it is not Mean, read through its alias, junk dropped
    if ('cellScore' in src) {
        const method = cellScoreOf(src);
        if (method === 'mean') delete config.cellScore; else config.cellScore = method;
    }
}

/**
 * What a Box, Violin or Swarm of single cells is: `'all'` (Gene, over cells, one box per gene over every cell shown, no groups), `'groups'`
 * (Gene, over cells split by the Groups, or Group, over cells: one box per gene in each group), or null (the boxes are over groups or genes).
 * @param {Object} config
 * @returns {'all'|'groups'|null}
 */
export function cellsKind(config) {
    if (!config || !isDistributionMode(config.mode)) return null;
    if (config.boxes === 'group_cells') return 'groups';
    return config.boxes === 'gene_cells' ? (config.cells === 'groups' ? 'groups' : 'all') : null;
}

/**
 * `config` with Gene, over cells split by the Groups (`cells: 'groups'`) or not: `split` undefined is "split when Groups is chosen", the default of a
 * plot made now; a split needs Groups, and only Gene, over cells has one.
 */
export function splitBy(config, split) {
    const out = { ...config };
    if (config.boxes === 'gene_cells' && config.cellAxis && (split === undefined || split)) out.cells = 'groups';
    else delete out.cells;
    return out;
}

/**
 * The reference line the figure draws: the stored value unless it is switched off (`valueRefOff: true`), else undefined.
 * @param {Object} config
 * @returns {number|undefined}
 */
export const refLineOf = (config) => (Number.isFinite(config.valueRef) && config.valueRefOff !== true ? config.valueRef : undefined);

/**
 * What the reference line's tick box patches (design 0.9.1 amendment 2026-12-10): unticking keeps the value and writes the flag; ticking removes
 * the flag, or sets the resting value when no value is kept. Null when there is nothing to do (ticking with no value and no resting place).
 * @param {boolean} on - the box as the user left it
 * @param {?number} held - the stored value
 * @param {?number} resting - where a new line starts: 0 when the axis contains 0, else mid-axis
 * @returns {{patch: Object, label: 'on'|'off'}|null}
 */
export function refTickPatch(on, held, resting) {
    if (!on) return Number.isFinite(held) ? { patch: { valueRefOff: true }, label: 'off' } : null;
    if (Number.isFinite(held)) return { patch: { valueRefOff: undefined }, label: 'on' };
    return Number.isFinite(resting) ? { patch: { valueRef: resting, valueRefOff: undefined }, label: 'on' } : null;
}
