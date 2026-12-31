/**
 * The status tags a Box, Violin or Swarm drawing sets on its plot, from the figure's own counts (draw-box.js): the outliers a plot
 * does not draw (A.4) and the swarms Auto drew as jitter (0.9.1 swarm design 1.3).
 */
import { setStatusTag } from '../../utils/panel-surface.js';
import { Coverage, GAP } from '../../utils/coverage.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { SWARM_WORDS } from '../../utils/vocabulary-swarm.js';
import { ALL_VALUES_MAX } from '../../utils/box-summary.js';
import { BEESWARM_MAX_POINTS } from '../../utils/swarm-layout.js';
import { CROWDED_PER_SLOT, NARROW_PER_SLOT } from './cell-boxes.js';
import { levelsNote } from '../../utils/plot-levels.js';
import { LEVELS_WORDS } from './levels-words.js';
import { withSubsetCoverage } from '../plot-utilities/subset-coverage.js';

/**
 * What the plot shows of the cells (utils/coverage.js): all of them, or a sample a swarm draws (the Sampled gap, with the counts).
 * @param {{sampled?: {drawn: number, held: number, most: number}|null}} figure
 * @param {number} shown - the cells shown
 * @param {?Object} [ord] - the plot's order (utils/plot-levels.js plotOrd): the cells of its unticked groups are a gap
 */
// export-unused-ok: the panel (panels/cell-gene.js) is its one caller
export function coverageOf(figure, shown, ord = null) {
    const s = figure.sampled;
    if (s) return withSubsetCoverage(Coverage.partial(s.drawn, s.held, GAP.SAMPLED, SWARM_WORDS.sampled(s), { unit: 'cells' }));
    // the cells of the groups this plot leaves out are a gap of their own, beside the groups the grouping turned off
    const left = levelsNote(ord);
    return withSubsetCoverage(left ? Coverage.partial(Math.max(0, shown - left.cells), shown, GAP.FILTERED, LEVELS_WORDS.coverage(left), { unit: 'cells' }) : Coverage.complete(shown, 'cells'));
}

/**
 * @param {HTMLElement} plot
 * @param {{outliersNotDrawn?: number, valuesNotDrawn?: Object, swarm?: {count: number, fit: number, swarms: number}|null, swarmTotal?: number}} figure
 */
// export-unused-ok: the panel (panels/cell-gene.js) is its one caller
export function setBoxTags(plot, figure) {
    const cap = figure.outliersNotDrawn > 0 ? VOCABULARY.cellGene.box.cappedNote(figure.outliersNotDrawn) : '';
    setStatusTag(plot, 'cgene-capped', cap ? { text: VOCABULARY.cellGene.box.cappedTag, title: cap, severity: 'notice', pop: { text: cap } } : null);
    const all = figure.valuesNotDrawn ? SWARM_WORDS.allValuesOff(figure.valuesNotDrawn, ALL_VALUES_MAX) : '';
    setStatusTag(plot, 'cgene-novalues', all ? { text: SWARM_WORDS.allValuesTag, title: all, severity: 'notice', pop: { text: all } } : null);
    // boxes of single cells side by side in one tick: more than a dozen cannot be told apart, above two dozen they are about 3 px wide
    const crowd = figure.perSlot > CROWDED_PER_SLOT ? SWARM_WORDS.crowded(figure.slotKind, figure.perSlot) : '';
    setStatusTag(plot, 'cgene-crowded', crowd ? { text: SWARM_WORDS.crowdedTag[figure.slotKind], title: crowd, severity: figure.perSlot > NARROW_PER_SLOT ? 'warning' : 'notice', pop: { text: crowd } } : null);
    const j = figure.swarm && figure.swarm.swarms > 0 ? figure.swarm : null;
    const note = j ? SWARM_WORDS.jitteredNote(j, figure.swarmTotal, BEESWARM_MAX_POINTS) : '';
    setStatusTag(plot, 'cgene-notswarm', figure.swarmNoValues ? { text: SWARM_WORDS.noValuesTag, title: SWARM_WORDS.noValues, severity: 'notice', pop: { text: SWARM_WORDS.noValues } } : null);
    setStatusTag(plot, 'cgene-jittered', note ? { text: SWARM_WORDS.jitteredTag, title: note, severity: 'notice', pop: { text: note } } : null);
}
