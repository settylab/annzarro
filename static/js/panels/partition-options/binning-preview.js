/**
 * The distribution of a binned source with the bin edges on it (SHR-18), and the draggable thresholds of a manual binning
 * (GRP-5): the bars of the reply's histogram, a line per inner edge (a slider you drag or move by the keyboard when the
 * binning is manual, else fixed), the zero bin's own bar, and the tick labels. It never computes an edge: the values come
 * from the reply (`info`) and the stored binning, and a move is the host's one undoable step (`apply`).
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { EDITOR_WORDS as W } from '../../utils/vocabulary-binning.js';
import { keepTicksFit } from './binning-ticks.js';
import { fractionOf, valueAt, keyStep, barHeights, lineValues, moveThreshold } from './binning-model.js';

const P = VOCABULARY.phrase;
const fmt = (n) => Number(n).toLocaleString('en-US');
/** A number to three significant digits, written plainly. */
const figure = (x) => String(Number(Number(x).toPrecision(3)));

/**
 * @param {Object} o
 * @param {Function} o.h - the DOM builder
 * @param {Object} o.binning - the stored binning, normalised
 * @param {?Object} o.info - this partitioning of the reply
 * @param {?{lo: number, hi: number, counts: number[], n_zero?: number}} o.hist - `info.histogram` when it can be drawn
 * @param {Object} o.profile
 * @param {string} o.name - the source's short name
 * @param {(next: Object, text: string) => void} o.apply - commits one undoable step
 * @returns {{preview: HTMLElement, ticks: HTMLElement, lines: HTMLElement}}
 */
export function drawPreview({ h, binning, info, hist, profile, name, apply }) {
    const method = binning.method;
    const values = lineValues(binning, info, profile);
    const preview = h('div', { class: `pbc-hist${hist ? '' : ' is-empty'}`, role: 'group', aria: { label: W.aria.distribution(name) } });
    const bars = h('div', { class: 'pbc-bars', aria: { hidden: 'true' } });
    if (hist) for (const f of barHeights(hist, { zeroBin: !!binning.zero_bin })) bars.append(h('span', { class: 'pbc-bar', style: `height:${(f * 100).toFixed(1)}%` }));
    const lines = h('div', { class: 'pbc-lines' });
    preview.append(bars, lines);
    if (hist && binning.zero_bin && hist.lo === 0 && hist.n_zero > 0) {
        preview.classList.add('has-zero');
        preview.append(h('span', { class: 'pbc-zero-bar', title: `${P.zero(name)}: ${fmt(hist.n_zero)} cells`, aria: { hidden: 'true' } }));
    }
    const slidable = method === 'manual' && !!hist;
    const drag = { i: -1 };
    const readout = h('div', { class: 'pbc-readout', aria: { hidden: 'true' }, hidden: true });
    const neighbours = (i) => {
        const lo = i > 0 ? values[i - 1] : hist.lo;
        const hi = i < values.length - 1 ? values[i + 1] : hist.hi;
        return [lo, hi];
    };
    const place = (line, v) => {
        line.style.left = `${(fractionOf(v, hist) * 100).toFixed(3)}%`;
        line.setAttribute('aria-valuenow', String(v));
        line.setAttribute('aria-valuetext', figure(v));
    };
    const commitMove = (i, v) => {
        const next = moveThreshold(binning, i, v, profile);
        if (next) apply(next, W.undo.move(i + 1, name));
    };
    if (hist) {
        values.forEach((v, i) => {
            if (!slidable) { lines.append(h('div', { class: 'pbc-line pbc-line--fixed', style: `left:${(fractionOf(v, hist) * 100).toFixed(3)}%`, aria: { hidden: 'true' } })); return; }
            const [lo, hi] = neighbours(i);
            const line = h('div', { class: 'pbc-line', role: 'slider', tabIndex: 0, aria: { label: W.aria.threshold(i + 1, values.length),
                valuemin: String(lo), valuemax: String(hi), valuenow: String(v), valuetext: figure(v), orientation: 'horizontal' } });
            line.style.left = `${(fractionOf(v, hist) * 100).toFixed(3)}%`;
            const margin = (hist.hi - hist.lo) / 1000;
            line.addEventListener('keydown', (e) => {
                const step = keyStep(hist, e.shiftKey);
                const [a, b] = neighbours(i);
                let target = null;
                if (e.key === 'ArrowRight' || e.key === 'ArrowUp') target = values[i] + step;
                else if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') target = values[i] - step;
                else if (e.key === 'Home') target = i === 0 ? hist.lo : a + keyStep(hist, false);
                else if (e.key === 'End') target = i === values.length - 1 ? hist.hi : b - keyStep(hist, false);
                if (target === null) return;
                e.preventDefault();
                commitMove(i, Math.min(Math.max(target, a + (i > 0 ? margin : 0)), b - (i < values.length - 1 ? margin : 0)));
            });
            line.addEventListener('pointerdown', (e) => {
                if (e.button !== 0) return;
                e.preventDefault();
                line.setPointerCapture(e.pointerId);
                line.focus();
                const rect = line.getBoundingClientRect();
                drag.i = i;
                drag.offset = e.clientX - (rect.left + rect.width / 2);
                drag.value = v;
                readout.hidden = false;
                readout.textContent = figure(v);
                readout.style.left = line.style.left;
            });
            line.addEventListener('pointermove', (e) => {
                if (drag.i !== i) return;
                const box = preview.getBoundingClientRect();
                const [a, b] = neighbours(i);
                const raw = valueAt(Math.min(1, Math.max(0, (e.clientX - drag.offset - box.left) / box.width)), hist);
                drag.value = Math.min(Math.max(raw, a + (i > 0 ? margin : 0)), b - (i < values.length - 1 ? margin : 0));
                place(line, drag.value);
                readout.textContent = figure(drag.value);
                readout.style.left = line.style.left;
            });
            const release = (e, keep) => {
                if (drag.i !== i) return;
                drag.i = -1;
                readout.hidden = true;
                if (line.hasPointerCapture(e.pointerId)) line.releasePointerCapture(e.pointerId);
                if (keep) commitMove(i, drag.value); else place(line, v);
            };
            line.addEventListener('pointerup', (e) => release(e, true));
            line.addEventListener('pointercancel', (e) => release(e, false));
            lines.append(line);
        });
        preview.append(readout);
    }
    const ticks = h('div', { class: `pbc-ticks${preview.classList.contains('has-zero') ? ' has-zero' : ''}`, aria: { hidden: 'true' } });
    if (hist && values.length <= 12) for (const v of values) ticks.append(h('span', { class: 'pbc-tick', text: figure(v), style: `left:${(fractionOf(v, hist) * 100).toFixed(3)}%` }));
    keepTicksFit(ticks);
    return { preview, ticks, lines };
}
