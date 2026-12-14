/**
 * The Cell Grouping panel's link to its ring pie: a Cell Count Plot in pie mode with the grouping on Slices and Rings by factor, then
 * groups. Pure of the page: the config it opens, whether the button is offered, which open Count Plot is already this grouping's ring pie,
 * and what a click does (the panel's side comes in as `deps`).
 */
import { startSet, encodeSet } from '../../utils/axis-aggregate.js';
import { cellGroupType } from '../../utils/cell-group-source.js';
import { sourceFromSetting } from './controls-model.js';
import { RING_WORDS, RING_PIE_WORDS } from '../../utils/vocabulary-rings.js';

/** The config of the plot the link opens: the grouping as the Slices row stores it, every other field at its default. */
// export-unused-ok: the Node test reads it; ringPieAction opens with it
export function ringPieConfig(groupingId) {
    const source = sourceFromSetting(startSet({}, encodeSet(cellGroupType(), groupingId), 'X'));
    return { mode: 'pie', x: { source }, rings: { by: 'factors', groups: true } };
}

/**
 * Whether the button is offered, and when it is not, why (the title it carries).
 * @param {{factors: number, title: string, shown: number, off: number}} p - the grouping's factors, its title, the groups shown and the groups turned off
 * @returns {{enabled: boolean, reason: string}}
 */
export function ringPieState({ factors, title, shown, off }) {
    if (factors < 2) return { enabled: false, reason: RING_WORDS.oneFactor(title) };
    if (shown === 0 && off > 0) return { enabled: false, reason: RING_PIE_WORDS.allOff };
    return { enabled: true, reason: '' };
}

/** Whether a Count Plot's config is still a ring pie of this grouping: a pie of it with rings by factor. Looks are not read. */
// export-unused-ok: the Node test reads it; ringPieAction finds with it
export function isRingPieOf(config, groupingId) {
    const source = config && config.x && config.x.source;
    return !!config && config.mode === 'pie' && !!source && source.type === cellGroupType() && source.key === groupingId
        && !!config.rings && typeof config.rings === 'object' && config.rings.by === 'factors';
}

/**
 * A click: show the Count Plot that is already this grouping's ring pie, else open a new one beside the grouping.
 * @param {string} groupingId
 * @param {{panels: () => {id: string, type: string, config: Object}[], reveal: (id: string) => boolean, open: (config: Object) => *}} deps
 */
export function ringPieAction(groupingId, deps) {
    const found = deps.panels().find((p) => p.type === 'cell-count' && isRingPieOf(p.config, groupingId));
    if (found && deps.reveal(found.id)) return;
    deps.open(ringPieConfig(groupingId));
}
