/**
 * The status tags a Box, Violin or Swarm drawing sets on its plot, from the figure's own counts (draw-box.js): the outliers a plot
 * does not draw (A.4) and the swarms Auto drew as jitter (0.9.1 swarm design 1.3).
 */
import { setStatusTag } from '../../utils/panel-surface.js';
import { Coverage, GAP } from '../../utils/coverage.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { EDITOR_WORDS } from '../../utils/vocabulary-binning.js';
import { SWARM_WORDS } from '../../utils/vocabulary-swarm.js';
import { BEESWARM_MAX_POINTS } from '../../utils/swarm-layout.js';
import { CROWDED_PER_SLOT, NARROW_PER_SLOT } from './cell-boxes.js';
import { levelsNote } from '../../utils/plot-levels.js';
import { LEVELS_WORDS } from './levels-words.js';
import { withSubsetCoverage } from '../plot-utilities/subset-coverage.js';

/**
 * What the plot shows of the cells (utils/coverage.js): those of the groups it draws, or a sample of them a swarm draws. Each cause has its own gap.
 * The outliers a box plot does not draw are a line beside them, and so is each of `notes` (what the clustering left out).
 * @param {{sampled?: {drawn: number, held: number, most: number}|null, outliersNotDrawn?: number, boxes?: number}} figure
 * @param {number} shown - the cells shown
 * @param {?Object} [ord] - the plot's order (utils/plot-levels.js plotOrd): its unticked groups, and those the grouping turned off
 * @param {{groups?: ?Array<{n: number}>, title?: string, notes?: string[]}} [axis] - the reply's groups (null: single cells), and the name of what makes them
 */
// export-unused-ok: the panel (panels/cell-gene.js) is its one caller
export function coverageOf(figure, shown, ord = null, { groups = null, title = '', notes = [] } = {}) {
    const s = figure.sampled, left = levelsNote(ord), off = (ord && ord.status) || {}, gaps = [];
    const add = (reason, kind, count, detail) => { if (count > 0) gaps.push({ reason, kind, count, detail: detail(), source: '' }); };
    add(GAP.FILTERED, '', left ? left.cells : 0, () => LEVELS_WORDS.coverage(left));
    add(GAP.FILTERED, 'groups-off', off.offCells, () => VOCABULARY.countPlot.strip.offGap(off.offGroups, title));
    add(GAP.FILTERED, 'no-group', groups ? shown - groups.reduce((sum, g) => sum + g.n, 0) : 0, () => EDITOR_WORDS.strip.noGroup(title));
    add(GAP.SAMPLED, '', s ? s.held - s.drawn : 0, () => SWARM_WORDS.sampled(s));
    const missing = gaps.reduce((sum, gap) => sum + gap.count, 0), points = figure.outliersNotDrawn;
    if (points > 0) gaps.push({ reason: GAP.SAMPLED, kind: 'points', detail: SWARM_WORDS.outliersLeft(points, figure.boxes), hides: false });      // points, not cells: in no sum
    for (const detail of notes) gaps.push({ reason: GAP.SAMPLED, kind: 'points', detail, hides: false });
    return withSubsetCoverage(new Coverage({ shown: shown - missing, total: shown, unit: 'cells', gaps }));
}

/**
 * @param {HTMLElement} plot
 * @param {{outliersNotDrawn?: number, swarm?: {count: number, fit: number, swarms: number}|null, swarmTotal?: number}} figure
 */
// export-unused-ok: the panel (panels/cell-gene.js) is its one caller
export function setBoxTags(plot, figure) {
    const cap = figure.outliersNotDrawn > 0 ? VOCABULARY.cellGene.box.cappedNote(figure.outliersNotDrawn) : '';
    setStatusTag(plot, 'cgene-capped', cap ? { text: VOCABULARY.cellGene.box.cappedTag, title: cap, severity: 'notice', pop: { text: cap } } : null);
    // boxes of single cells side by side in one tick: more than a dozen cannot be told apart, above two dozen they are about 3 px wide
    const crowd = figure.perSlot > CROWDED_PER_SLOT ? SWARM_WORDS.crowded(figure.slotKind, figure.perSlot) : '';
    setStatusTag(plot, 'cgene-crowded', crowd ? { text: SWARM_WORDS.crowdedTag[figure.slotKind], title: crowd, severity: figure.perSlot > NARROW_PER_SLOT ? 'warning' : 'notice', pop: { text: crowd } } : null);
    const j = figure.swarm && figure.swarm.swarms > 0 ? figure.swarm : null;
    const note = j ? SWARM_WORDS.jitteredNote(j, figure.swarmTotal, BEESWARM_MAX_POINTS) : '';
    setStatusTag(plot, 'cgene-notswarm', figure.swarmNoValues ? { text: SWARM_WORDS.noValuesTag, title: SWARM_WORDS.noValues, severity: 'notice', pop: { text: SWARM_WORDS.noValues } } : null);
    setStatusTag(plot, 'cgene-jittered', note ? { text: SWARM_WORDS.jitteredTag, title: note, severity: 'notice', pop: { text: note } } : null);
}
