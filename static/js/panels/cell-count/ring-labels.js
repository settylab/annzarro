/**
 * The labels of one ring of a pie of rings (draw-rings.js): what each node prints, the one radius across the ring's band that fits the
 * most of them, and the annotations. Pure: the ring's nodes and geometry in, the notes out.
 */
import { esc, textOf } from './draw-shared.js';
import { fitLines } from './label-fit.js';
import { textOn, sliceName, pieNote } from './draw-pie.js';

/** A node prints its numbers and names when its arc, at the radius they sit on, is this long (the single pie's 3% at 0.75 of the radius). */
const PIE_LABEL_MIN_ARC = 0.03 * 0.75;
/** A band thinner than this (a fraction of the radius) takes one line of text, not two. */
const RING_TWO_LINES_MIN_BAND = 0.16;
/** The label radii tried across a ring's band. */
const LABEL_RADII = 12;

/**
 * @param {Object} c - `m` the rings model, `k` the ring, `spec` its label spec, `names` whether names print, `rpx` the pie's radius in px,
 *   `fontPx`, `colourOf`, `labelOf`, and `skipNumber(i)`: the node whose number another ring prints
 * @returns {{notes: Object[], numbered: Set<number>}} the annotations, and the nodes (by index in the ring) whose number was placed
 */
export function ringLabels({ m, k, spec, names, rpx, fontPx, skipNumber }) {
    const { h, radii, depth } = m;
    const ring = h.rings[k];
    const [inner, outer] = radii[k];
    const thin = outer - inner < RING_TWO_LINES_MIN_BAND;
    // what each node prints: a ring that runs through (a sector) names itself once, on the outermost
    const wanted = [];
    ring.nodes.forEach((node, i) => {
        if ((node.kind === 'whole' || node.kind === 'collected') && k !== depth - 1) return;
        const number = skipNumber(i) ? '' : textOf(spec, i);
        const name = names ? sliceName(m.labelOf(k, node)) : '';
        if (name || number) wanted.push({ node, i, name, number });
    });
    // one radius for the ring: of those across its band (the core without a hole, 0.35 to 0.8 of its radius), the one that fits the most
    // labels at their fullest, the middle of the band (three quarters of the core's radius) among equals
    const band = outer - inner;
    const middle = inner === 0 ? outer * 0.75 : (inner + outer) / 2;
    const [lo, hi] = inner === 0 ? [0.35 * outer, 0.8 * outer] : [inner + 0.15 * band, inner + 0.85 * band];
    const tries = [middle, ...Array.from({ length: LABEL_RADII + 1 }, (_, j) => lo + ((hi - lo) * j) / LABEL_RADII)];
    let best = null;
    for (const at of tries) {
        const fits = wanted.map(({ node, name, number }) => {
            if (!(h.total > 0) || (node.n / h.total) * at < PIE_LABEL_MIN_ARC) return { lines: null, cost: 0 };
            const turn = (((node.from + node.to) / 2) * 2 * Math.PI);
            return fitLines({ name, number, thin }, { x: at * Math.sin(turn), y: at * Math.cos(turn) },
                { inner, outer, a0: node.from * 2 * Math.PI, a1: node.to * 2 * Math.PI }, rpx, fontPx);
        });
        const cost = fits.reduce((c, f) => c + f.cost, 0);
        if (!best || cost < best.cost - 1e-9 || (Math.abs(cost - best.cost) < 1e-9 && Math.abs(at - middle) < Math.abs(best.at - middle) - 1e-12)) best = { at, cost, fits };
    }
    const notes = [];
    const numbered = new Set();
    wanted.forEach(({ node, i, number }, j) => {
        const lines = best.fits[j].lines;
        if (!lines) return;
        if (number && lines.at(-1) === number) numbered.add(i);
        notes.push(pieNote(best.at, ((node.from + node.to) / 2) * 360, lines.map(esc).join('<br>'), textOn(m.colourOf(k, node))));
    });
    return { notes, numbered };
}
