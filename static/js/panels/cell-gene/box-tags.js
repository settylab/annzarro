/**
 * The status tags a Box, Violin or Swarm drawing sets on its plot, from the figure's own counts (draw-box.js): the outliers a plot
 * does not draw (A.4) and the swarms Auto drew as jitter (0.9.1 swarm design 1.3).
 */
import { setStatusTag } from '../../utils/panel-surface.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { SWARM_WORDS } from '../../utils/vocabulary-swarm.js';
import { BEESWARM_MAX_POINTS } from '../../utils/swarm-layout.js';

/**
 * @param {HTMLElement} plot
 * @param {{outliersNotDrawn?: number, swarm?: {count: number, fit: number, swarms: number}|null, swarmTotal?: number}} figure
 */
// export-unused-ok: the panel (panels/cell-gene.js) is its one caller
export function setBoxTags(plot, figure) {
    const cap = figure.outliersNotDrawn > 0 ? VOCABULARY.cellGene.box.cappedNote(figure.outliersNotDrawn) : '';
    setStatusTag(plot, 'cgene-capped', cap ? { text: VOCABULARY.cellGene.box.cappedTag, title: cap, severity: 'notice', pop: { text: cap } } : null);
    const j = figure.swarm && figure.swarm.swarms > 0 ? figure.swarm : null;
    const note = j ? SWARM_WORDS.jitteredNote(j, figure.swarmTotal, BEESWARM_MAX_POINTS) : '';
    setStatusTag(plot, 'cgene-notswarm', figure.swarmNoValues ? { text: SWARM_WORDS.noValuesTag, title: SWARM_WORDS.noValues, severity: 'notice', pop: { text: SWARM_WORDS.noValues } } : null);
    setStatusTag(plot, 'cgene-jittered', note ? { text: SWARM_WORDS.jitteredTag, title: note, severity: 'notice', pop: { text: note } } : null);
}
