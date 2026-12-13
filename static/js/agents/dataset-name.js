/**
 * How the Agents interface names a dataset: the name the dataset button shows for one that is open, else the file's name; the last two
 * parts of the path where two datasets would share that name. A long name is cut in the middle, never at its end, where the file's own
 * name is. The full path is the element's `title`.
 */
import { h } from './dom.js';
import { oneLine } from './connect-prompt.js';

const MAX = 48;      // chosen: one line of the 26 rem panel

const parts = (path) => String(path || '').replace(/[\\/]+$/, '').split(/[\\/]/).filter(Boolean);
const last = (path, n) => parts(path).slice(-n).join('/');

/** `text` within `max` characters: the start and the longer end, around one ellipsis. */
export function middleCut(text, max = MAX) {
    const s = [...String(text)];
    if (s.length <= max) return s.join('');
    const tail = Math.ceil((max - 1) * 0.65);
    return `${s.slice(0, max - 1 - tail).join('')}…${s.slice(-tail).join('')}`;
}

/**
 * @param {string} path - the dataset as a grant, a drawing or a record names it
 * @param {{open?: {path: string, label: string}[], known?: string[]}} [context] - the datasets open in this page, and every path the
 *   panel may show (two of them with one file name are told apart by their folder)
 */
export function datasetWords(path, { open = [], known = [] } = {}) {
    const shown = open.find((d) => d.path === path);
    const name = last(shown ? shown.label || path : path, 1) || String(path || '');
    const twins = [...known, ...open.map((d) => d.path)].some((other) => other !== path && last(other, 1) === name);
    return middleCut(oneLine(twins ? last(path, 2) : name, 400));
}

/** The name as an element, the full path in `title`. */
export function datasetElement(path, context) {
    return h('span', { class: 'agents-dataset', text: datasetWords(path, context), attrs: { title: oneLine(path, 400) } });
}

/** Every dataset path the state answer names. */
export function knownPaths(state) {
    const s = state || {};
    return [...(s.grants || []).flatMap((g) => g.datasets || []), ...(s.renders || []).map((r) => r.dataset), ...(s.drawn || []).map((d) => d.dataset),
        ...(s.activity_tail || []).map((r) => r.dataset)].filter(Boolean);
}
