/**
 * The thin bins of a pie, drawn together (design-pie-rings.md 12d-A.2): runs of two or more adjacent bins, each under the smallest share of
 * the pie, are one slice where the run is, named by the run's whole range and coloured at its centre. The table keeps every bin (the
 * CSV, Save as grouping and the colour range see the bins as binned); this is the figure's. It is not grey and it is not called other.
 */
import { thinRuns, sliceMinOf, slicesAreBins } from '../../utils/pie-slices.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { RING_WORDS } from '../../utils/vocabulary-rings.js';
import { binPositions } from './draw-shared.js';

const P = VOCABULARY.phrase;
const figure = (x) => String(Number(Number(x).toPrecision(3)));

/**
 * The slices of a pie of bins as items in value order: `{ls: [level indexes], n}`, a run's levels together. Null when nothing is merged
 * (not a pie of bins, or no run of thin bins).
 * @param {Object} config
 * @param {Object} table
 * @param {number} a - the pie's axis
 * @returns {?{items: {ls: number[], n: number}[], merged: number}}
 */
export function mergedSlices(config, table, a) {
    const { levels } = table.axes[a];
    if (!slicesAreBins(config.x, levels)) return null;
    const total = levels.reduce((s, _, l) => s + (Number.isFinite(table.count[l]) ? table.count[l] : 0), 0);
    const sizes = levels.map((id, l) => (id.startsWith('bin:') ? table.count[l] : null));
    const runs = thinRuns(sizes, total, sliceMinOf(config));
    if (!runs.length) return null;
    const items = [];
    let l = 0;
    for (const [from, to] of runs) {
        for (; l < from; l++) items.push({ ls: [l], n: table.count[l] });
        const ls = Array.from({ length: to - from + 1 }, (_, i) => from + i);
        items.push({ ls, n: ls.reduce((s, i) => s + table.count[i], 0) });
        l = to + 1;
    }
    for (; l < levels.length; l++) items.push({ ls: [l], n: table.count[l] });
    return { items, merged: runs.reduce((s, [f, t]) => s + t - f + 1, 0) };
}

/** The name of a run: its whole range, from the first bin's lower edge to the last one's upper; the first and last bin's names with no edges to read. */
export function runLabel(table, a, ls, name, labelAt) {
    const places = binPositions(table, a, { lenient: true });
    const first = ls[0];
    const last = ls[ls.length - 1];
    if (!places || places.centers[first] === null || places.widths[first] === null) return `${labelAt(table.axes[a].levels[first], a)} … ${labelAt(table.axes[a].levels[last], a)}`;
    return P.between(name, figure(places.centers[first] - places.widths[first] / 2), figure(places.centers[last] + places.widths[last] / 2));
}

export const runHover = (label, n, cells, share, words) => [label, RING_WORDS.slices.bins(n.bins), `${words.hoverCount}: ${cells}`, `${words.hoverShare}: ${share}`].join('<br>');
