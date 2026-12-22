/**
 * What the strip says of a pie of rings: its order (each ring follows its factor's own order, not the grouping's order of its
 * groups) and the rings left out because their factor is no longer in the grouping.
 */
import { ringsOf, ringsApply, pathOf } from '../../utils/factor-hierarchy.js';
import { RING_WORDS as W } from '../../utils/vocabulary-rings.js';
import { pieCollect, percentText, slicesAreBins } from '../../utils/pie-slices.js';
import { VOCABULARY } from '../../utils/vocabulary.js';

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

/**
 * What the strip says of a Venn whose areas do not follow its counts (venn-area-082.md 3.2, 3.3): circles cannot draw the counts
 * well (with the button to equal circles), some regions with cells are not drawn, or the equal circles are shown because no layout
 * exists. Null for a fit the sentence under the plot already says enough of.
 */
export function vennFitTag(fit) {
    const F = VOCABULARY.countSets.fit;
    if (!fit) return null;
    if (fit.outcome === 'none') {
        const text = F.cannot(fit.reason);
        return { text: F.poorTag, title: text, severity: 'warning', pop: { text } };
    }
    if (fit.poor) {
        const text = `${F.poorTitle} ${fit.sentence}`;
        return { text: F.poorTag, title: F.poorTitle, severity: 'warning', pop: { text, actions: [['venn-equal-circles', F.equalButton]] } };
    }
    if (fit.notDrawn && fit.notDrawn.length) return { text: F.notDrawnTag, title: fit.sentence, severity: 'warning', pop: { text: fit.sentence } };
    return null;
}

/**
 * A set on a category the data does not have is drawn with no cell: the strip says which, so that the 0 is not read as a count.
 * The server names them per input (`absent`); null when every set's categories are there.
 */
export function absentSetsTag(config, table) {
    const gone = [];
    for (const axis of table.axes || []) {
        const set = axis.set !== undefined && (config.sets || [])[axis.set];
        const ids = (set && set.member && set.member.levels && axis.info && axis.info.absent) || [];
        if (ids.length) gone.push(`${set.source.key} has no ${ids.map((id) => `"${id.slice(2)}"`).join(', ')}`);
    }
    if (!gone.length) return null;
    const text = `Not in this dataset: ${[...new Set(gone)].join('; ')}.`;
    return { text: 'Category not in dataset', title: text, severity: 'warning', pop: { text } };
}
