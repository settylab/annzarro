/**
 * What the Cell-Gene Plot does when building or painting its figure throws (the throw of Plotly itself it already knew): the same as then,
 * through utils/draw-failure.js, so the plot ends "drawing" and says "Not drawn" with the reason in its strip, and the console has the details.
 */
import { setStatusTag } from '../../utils/panel-surface.js';
import { VOCABULARY } from '../../utils/vocabulary.js';

const STATES = VOCABULARY.cellGene.states;

/**
 * @param {{plot: () => ?HTMLElement, key: () => ?string, mark: (key: ?string) => void}} o - `key`: the values the plot is of;
 *   `mark`: records the failure (the plot's `_drawFailed`, its state `failed`)
 * @returns {(error: Error) => void} what `createDrawFailure` shows
 */
export function showNotDrawn({ plot, key, mark }) {
    return (error) => {
        mark(key());
        const host = plot();
        if (!host) return;
        const why = String((error && error.message) || error).replace(/[.\s]+$/, '');
        setStatusTag(host, 'cgene-notdrawn', { text: STATES.tags.notDrawn, title: STATES.notDrawn(why), severity: 'error' });
    };
}
