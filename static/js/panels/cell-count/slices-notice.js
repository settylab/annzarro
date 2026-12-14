/**
 * What Choose levels says of a pie's slices (design-pie-rings 12d-A.4): a swatch on each row of the colour the plot draws that level in,
 * and the levels drawn together in other muted with the tag "in other" and the grey of the other slice, under a line that says why
 * ("Levels under 0.5% of the pie go into other: 9 levels."), with Smallest slice a click away. Rows and line read `pieMarks`, which the
 * figure's rule is, so they cannot say what the figure does not do; the colours are the figure's own (`drawn`), empty before it is drawn.
 */
import { RING_WORDS } from '../../utils/vocabulary-rings.js';
import { pieCollect, pieMarks, percentText, slicesAreBins } from '../../utils/pie-slices.js';
import { swatch } from './binning-host.js';

/**
 * Focus a field of the Plot Options pop-over once it is drawn (a bounded number of frames, no fixed wait): its section opened, the field in view.
 * @param {string} id - the field's `data-option`
 */
export function focusPlotOption(id, frames = 30) {
    const field = document.querySelector(`[data-popover='plot-options'] [data-option='${id}']`);
    if (!field) { if (frames > 0) requestAnimationFrame(() => focusPlotOption(id, frames - 1)); return; }
    const section = field.closest('details');
    if (section && !section.open) section.open = true;
    field.scrollIntoView({ block: 'nearest' });
    field.focus();
}

/**
 * @param {Function} el
 * @param {HTMLElement[]} list - the level chooser's elements
 * @param {{config: Object, field: string, info: ?Object, drawn: ?{colours: Object}}} o
 * @param {() => void} openOptions - open Plot Options
 * @returns {HTMLElement[]} the same elements with swatches, tags and the line, or unchanged when the plot is not a pie of this input
 */
export function withSlicesNotice(el, list, { config, field, info, drawn }, openOptions) {
    if (config.mode !== 'pie' || field !== 'x' || !info || !Array.isArray(info.levels) || !Array.isArray(info.counts)) return list;
    if (slicesAreBins(config.x, info.levels) || (config.rings && config.rings.by === 'factors')) return list;
    const collect = pieCollect(config);
    const marks = pieMarks(info.levels, info.counts, collect, false);
    const ids = new Set([...marks.other].map((i) => info.levels[i]));
    const colours = drawn && drawn.colours && drawn.colours.x ? drawn.colours.x : new Map();
    for (const row of list.flatMap((node) => (node.querySelectorAll ? [...node.querySelectorAll('li[data-id]')] : []))) {
        const id = row.dataset.id;
        const gone = ids.has(id);
        row.insertBefore(swatch(el, gone ? colours.get('@other') : colours.get(id)), row.firstChild);
        if (!gone) continue;
        row.classList.add('is-collected');
        row.append(el('span', { class: 'ccnt-level__other', text: RING_WORDS.slices.inOther }));
    }
    if (!ids.size) return list;
    const link = el('button', { type: 'button', class: 'btn btn-sm btn-link ccnt-slices-link', on: { click: openOptions } }, RING_WORDS.options.sliceMin);
    return [el('p', { class: 'ccnt-levels__slices az-pop-help', role: 'status' }, `${RING_WORDS.slices.levelsLine(percentText(collect.minShare), ids.size, collect.max)} `, link), ...list];
}
