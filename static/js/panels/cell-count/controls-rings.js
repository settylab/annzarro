/**
 * The Count Plot's controls for a pie of rings: the Rings menu's trigger, and what the Values pop-over says of colour in rings. Pure of page state: the panel gives the model it draws.
 */
import { ringsApply } from '../../utils/factor-hierarchy.js';
import { RING_WORDS as W } from '../../utils/vocabulary-rings.js';
import { isGroupingAxis } from './levels.js';
import { createRingList } from './ring-list-ui.js';

/** Whether the plot draws rings now: a pie of a grouping with two factors or more, with rings asked for. */
// export-unused-ok: the Node test reads it
export const ringsDrawn = (m) => m.config.mode === 'pie' && !!m.infos.x && ringsApply(m.config, m.infos.x);

/**
 * The Rings menu's trigger, for a pie whose X is a grouping: made here, placed by the Slices row after Choose levels.
 * @param {{el: Function, commit: (config: Object, label: string) => void, model: () => Object}} deps
 * @returns {{button: HTMLElement, paint: (m: Object, shownRows: Object) => void, destroy: () => void}}
 */
export function createRingMenu({ el, commit, model }) {
    const list = createRingList({ el, commit, model });
    return {
        button: list.button,
        destroy: list.destroy,
        paint: (m, shownRows) => list.paint(m, !!shownRows.slices && isGroupingAxis(m.infos.x))
    };
}

/**
 * Values, Slice colors, in rings: one line saying where the colors come from, and the plot's own Level palette greyed with its reason.
 * @param {Object} v - the Values pop-over's parts (`slices`, `sliceRadios`, `sliceNote`, `palette`, `paletteNote`)
 */
export function paintRingColours(v, m) {
    const on = ringsDrawn(m);
    v.sliceRadios.hidden = on;
    v.palette.disabled = on;
    if (!on) return;
    v.slices.details.hidden = false;
    v.sliceNote.textContent = W.colorsFrom(m.titleOf(m.config.x.source) || m.config.x.source.key);
    v.paletteNote.textContent = W.paletteWhy;
    v.paletteNote.hidden = false;
}
