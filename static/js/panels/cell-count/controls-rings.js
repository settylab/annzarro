/**
 * The Count Plot's controls for a pie of rings: the select that says what the slices are (groups, rings by factor, rings by
 * factor then groups), and what the Values pop-over says of colour in rings. Pure of page state: the panel gives the model it draws.
 */
import { ringsOf, ringsApply } from '../../utils/factor-hierarchy.js';
import { RING_WORDS as W } from '../../utils/vocabulary-rings.js';
import { isGroupingAxis } from './levels.js';
import { createRingList } from './ring-list-ui.js';

/** The stored fields a choice of the select writes: `rings.by` and `rings.groups`, kept only where they differ from the default. */
// export-unused-ok: the Node test reads it; the select and the ring list use it in this module
export function withSlices(config, choice) {
    const next = { ...config };
    const rings = { ...(config.rings && typeof config.rings === 'object' ? config.rings : {}) };
    delete rings.by;
    delete rings.groups;
    if (choice !== 'groups') rings.by = 'factors';
    if (choice === 'factors-groups') rings.groups = true;
    if (Object.keys(rings).length) next.rings = rings; else delete next.rings;
    return next;
}

/** What the select shows now: 'groups', 'factors' or 'factors-groups'. */
// export-unused-ok: the Node test reads it
export function slicesChoice(config) {
    const r = ringsOf(config);
    return r.on ? (r.groups ? 'factors-groups' : 'factors') : 'groups';
}

/** Whether the plot draws rings now: a pie of a grouping with two factors or more, with rings asked for. */
// export-unused-ok: the Node test reads it
export const ringsDrawn = (m) => m.config.mode === 'pie' && !!m.infos.x && ringsApply(m.config, m.infos.x);

/**
 * The Slices select, for a pie whose X is a grouping.
 * @param {{el: Function, commit: (config: Object, label: string) => void, model: () => Object}} deps
 * @returns {{element: HTMLElement, paint: (m: Object, shownRows: Object) => void, destroy: () => void}}
 */
export function createRingSelect({ el, commit, model }) {
    const select = el('select', { class: 'form-select form-select-sm ccnt-rings', aria: { label: W.selectLabel },
        on: { change: () => commit(withSlices(model().config, select.value), `slices ${W.choices[select.value].toLowerCase()}`) } });
    for (const [value, text] of Object.entries(W.choices)) select.appendChild(el('option', { value }, text));
    const list = createRingList({ el, commit, model, withSlices });
    const element = el('span', { class: 'ccnt-rings-wrap' }, select, list.button);
    return {
        element,
        destroy: list.destroy,
        paint(m, shownRows) {
            const grouping = shownRows.slices && isGroupingAxis(m.infos.x);
            element.hidden = !grouping;
            list.paint(m, ringsDrawn(m));
            if (!grouping) return;
            const factors = Array.isArray(m.infos.x.factors) ? m.infos.x.factors.length : 0;
            const title = m.titleOf(m.config.x.source) || m.config.x.source.key;
            select.value = slicesChoice(m.config);
            // a grouping of one factor draws the pie it always drew: its one ring would be its groups twice
            for (const option of select.options) {
                const ring = option.value !== 'groups';
                option.disabled = ring && factors < 2;
                option.title = option.disabled ? W.oneFactor(title) : '';
            }
            select.title = factors < 2 && select.value !== 'groups' ? W.oneFactor(title) : '';
        }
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
