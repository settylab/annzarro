/**
 * What Choose levels says of the levels a pie collects into other (design-pie-rings 12d.3): a line above the list ("The pie shows
 * the 12 largest levels; 9 more go into other." with Most slices a link to Plot Options), and each collected row muted with the tag
 * "in other". It reads `collectedLevels`, the function the figure reads, so it cannot say what the figure does not do.
 */
import { RING_WORDS } from '../../utils/vocabulary-rings.js';
import { slicesMaxOf, collectedLevels, slicesAreBins } from '../../utils/pie-slices.js';

/**
 * @param {Function} el
 * @param {HTMLElement[]} list - the level chooser's elements
 * @param {{config: Object, field: string, info: ?Object}} o
 * @param {() => void} openOptions - open Plot Options
 * @returns {HTMLElement[]} the same elements, with the line above and the rows tagged, or unchanged when nothing is collected
 */
export function withSlicesNotice(el, list, { config, field, info }, openOptions) {
    if (config.mode !== 'pie' || field !== 'x' || !info || !Array.isArray(info.levels) || !Array.isArray(info.counts)) return list;
    if (slicesAreBins(config.x, info.levels) || (config.rings && config.rings.by === 'factors')) return list;
    const max = slicesMaxOf(config);
    const real = info.levels.filter((id) => !id.startsWith('@'));
    const gone = collectedLevels(real.map((id) => info.counts[info.levels.indexOf(id)] || 0), max);
    if (!gone.size) return list;
    const ids = new Set([...gone].map((k) => real[k]));
    const words = RING_WORDS.slices;
    for (const row of list.flatMap((node) => (node.querySelectorAll ? [...node.querySelectorAll('li[data-id]')] : []))) {
        if (!ids.has(row.dataset.id)) continue;
        row.classList.add('is-collected');
        row.append(el('span', { class: 'ccnt-level__other', text: words.inOther }));
    }
    const link = el('button', { type: 'button', class: 'btn btn-sm btn-link ccnt-slices-link', on: { click: openOptions } }, RING_WORDS.options.slices);
    return [el('p', { class: 'ccnt-levels__slices az-pop-help', role: 'status' }, `${words.levelsLine(max, gone.size)} `, link), ...list];
}
