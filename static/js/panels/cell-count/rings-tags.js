/**
 * What the strip says of a pie of rings: its order (each ring follows its factor's own order, not the grouping's order of its
 * groups) and the rings left out because their factor is no longer in the grouping.
 */
import { ringsOf, ringsApply, pathOf } from '../../utils/factor-hierarchy.js';
import { RING_WORDS as W } from '../../utils/vocabulary-rings.js';
import { pieCollect, percentText, slicesAreBins } from '../../utils/pie-slices.js';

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

/**
 * The strip's tag for the levels a pie collects into other (design-pie-rings 12d), so it is said without opening anything: how many levels
 * of a single pie, or "collected per slice" for rings. Null when nothing is collected (and always for bins, which never are).
 * @param {Object} config
 * @param {Object} table - from countTable
 * @param {?{collectedPerSlice?: boolean}} fig - the figure drawn
 * @returns {?{text: string, title: string}}
 */
export function slicesTag(config, table, fig) {
    if (config.mode !== 'pie') return null;
    const collect = pieCollect(config);
    const pct = percentText(collect.minShare);
    if (fig && fig.collectedPerSlice) return { text: W.slices.tagRings, title: W.slices.tagRingsTitle(pct, collect.max) };
    const axis = table.axes.find((a) => a.input === 'x');
    if (!axis || !Array.isArray(axis.info.levels) || slicesAreBins(config.x, axis.info.levels)) return null;
    // the reply's levels less those the table kept: what the pie drew together (the table is made by the same `collectedLevels`)
    const real = (ids) => ids.filter((id) => !id.startsWith('@')).length;
    const more = real(axis.info.levels) - real(axis.levels);
    return more > 0 ? { text: W.slices.tag(more), title: W.slices.tagTitle(pct, collect.max) } : null;
}

/** Whether the plot is a pie asked to draw rings: its names are fitted to the plot's size. */
export const ringsOn = (config) => config.mode === 'pie' && ringsOf(config).on;
