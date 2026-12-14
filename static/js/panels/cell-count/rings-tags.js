/**
 * What the strip says of a pie of rings: its order (each ring follows its factor's own order, not the grouping's order of its
 * groups) and the rings left out because their factor is no longer in the grouping.
 */
import { ringsOf, ringsApply, pathOf } from '../../utils/factor-hierarchy.js';
import { RING_WORDS as W } from '../../utils/vocabulary-rings.js';

/**
 * @param {Object} config
 * @param {Object} table - from countTable
 * @param {(source: Object) => (string|undefined)} titleOf
 * @returns {{order: ?{text: string, title: string}, left: ?{text: string, title: string}}} both null when the plot draws no rings
 */
export function ringTags(config, table, titleOf) {
    const axis = table.axes.find((a) => a.input === 'x');
    const none = { order: null, left: null };
    if (config.mode !== 'pie' || !axis || !ringsApply(config, axis.info)) return none;
    const title = titleOf(config.x.source) || config.x.source.key;
    const { missing } = pathOf(ringsOf(config).factors, axis.info.factors);
    return { order: { text: W.orderTag, title: W.orderTitle(title) }, left: missing ? { text: W.leftOutTag, title: W.leftOutTitle(missing, title) } : null };
}

/** Whether the plot is a pie asked to draw rings: its names are fitted to the plot's size. */
export const ringsOn = (config) => config.mode === 'pie' && ringsOf(config).on;
