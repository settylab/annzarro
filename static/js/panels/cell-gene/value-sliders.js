/**
 * The one-thumb sliders of the Cell-Gene Plot's Values pop-over: the colour Center (this file) and, for Box and Violin, the reference line
 * (design 0.9.1, section 4). Each is a `createRangeSlider` with a single thumb over the number box it belongs to, made by the pop-over's own
 * `rangeSlider` helper, so a drag hides the pop-over, draws live (on a pause in 3D), is one undo step, and Escape cancels; the box has the
 * notch arrows and steps by the slider's notches.
 *
 * The Center's track is the quantiles of the coloured values with no centre transform (the data's minimum to maximum): the Min and Max
 * tracks are built AROUND the centre, so they could not be its extent. Where no centre is set the thumb is hollow, in the middle of the
 * range the plot draws; with a map that is not diverging the line and the box are greyed and out of use.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { createRangeBoxes } from '../../ui/range-boxes.js';
import { logScale, zeroMagnet } from '../../utils/slider-scales.js';
import { linearTrack } from '../plot-utilities/slider-gesture.js';
import { SWARM_WORDS } from '../../utils/vocabulary-swarm.js';
import { refTickPatch } from './box-config.js';

const RS = VOCABULARY.rangeSlider;
const WV = VOCABULARY.cellGene.box.options.values;

/**
 * @param {Object} o
 * @param {Function} o.rangeSlider - options.js' helper: ({thumbs, label, next, boxes}) => slider
 * @param {Object} o.colorRange - the colour range boxes (ui/range-boxes.js); the Center is its third box
 * @param {Function} o.patchOf - (config, patch) => config, absent where the patch says undefined
 * @param {Function} o.scaleOf - memoized (values) => the Center's track
 * @returns {{slider: Object, scaleOf: Function, stepFrom: Function, paint: Function}}
 */
export function mountCenterSlider({ rangeSlider, colorRange, patchOf, scaleOf }) {
    const BOX = 2;
    let resting = null;                                   // where the hollow thumb stands: an empty box steps from there
    const slider = rangeSlider({
        thumbs: [{ key: 'center', label: RS.colorCenter, side: 'low' }],
        boxes: { preview: (_, value) => colorRange.preview(BOX, value) },
        label: () => 'color center',
        next: (key, value, cfg) => patchOf(cfg, { center: value === null ? undefined : value })
    });
    // slider, Min, Max, Center slider, Center, reset: the line sits directly above its own box
    colorRange.element.insertBefore(slider.element, colorRange.element.children[BOX]);
    const box = colorRange.fields[BOX];
    return {
        slider,
        scaleOf: () => slider.scaleOf(0),
        stepFrom: () => resting,
        /**
         * @param {Object} s
         * @param {boolean} s.hidden - Box and Violin have no colour: no Center
         * @param {boolean} s.diverging - the map is diverging, so a Center applies
         * @param {?number} s.center - the Center the plot draws with (null: none)
         * @param {?ArrayLike<number>} s.values - the coloured values
         * @param {?number[]} s.drawn - [lowest, highest] the plot draws
         */
        paint({ hidden, diverging, center, values, drawn }) {
            slider.element.hidden = hidden;
            box.parentElement.hidden = hidden;
            slider.disable(!diverging);
            box.disabled = !diverging;
            if (!diverging) box.title = VOCABULARY.cellGene.options.centerDiverging;      // the boxes' own title (ui/range-boxes.js) says it follows the drawn values
            const scale = values ? scaleOf(values) : null;
            resting = Number.isFinite(center) ? center : drawn ? (drawn[0] + drawn[1]) / 2 : null;
            slider.set({ scales: scale ? [scale] : [], values: [center], auto: [resting] });
        }
    };
}

/**
 * The reference line of Box, Violin and Swarm (`valueRef`, with `valueRefOff: true` beside it while the line is switched off): a tick box
 * beside the title, and below it a slider over the value axis as drawn, its step box and ↺ (design 0.9.1, amendment 2026-12-10).
 * - Checked means a line is drawn. Unticking hides it and keeps the value (the thumb is hollow, the box keeps its number); ticking draws it
 *   at the kept value, or at the resting place (0 when the axis contains 0, else mid-axis) when there is none.
 * - Dragging the thumb or typing a number sets the value and ticks the box in the same step. Emptying the box, ↺ and a double-click on the
 *   thumb REMOVE the value: both keys are gone, and the next tick starts from the resting place.
 * The track is LINEAR on a linear axis (a reference is a position on the axis, not a percentile: 0, 1, a threshold), with the notch nearest
 * 0 reading exactly 0, and log on a log axis, which never reaches 0. A stored line at or below 0 on a log axis stays stored and ticked, is
 * not drawn, and leaves the thumb hollow at the low end.
 * @returns {{element: HTMLElement, box: HTMLInputElement, slider: Object, boxes: Object, check: HTMLInputElement, paint: Function}}
 */
export function mountReferenceLine({ el, ctx, rangeSlider, patchOf }) {
    let resting = null;
    let scale = null;
    const GONE = { valueRef: undefined, valueRefOff: undefined };
    const boxes = createRangeBoxes({ el, what: WV.what, group: 'valueRef', ends: [{ label: WV.refLine, option: 'valueRef', hint: false, side: 'low' }],
        stepScale: () => scale, stepFrom: () => resting,
        onCommit: (k, v) => ctx.set(v === null ? GONE : { valueRef: v, valueRefOff: undefined }, v === null ? WV.undoRefOff : WV.undoRef),
        onReset: () => ctx.set(GONE, WV.undoRefOff) });
    const slider = rangeSlider({ thumbs: [{ key: 'ref', label: RS.referenceLine, side: 'low' }], boxes, emptyText: RS.noLine,
        label: () => WV.undoRef, next: (key, value, cfg) => patchOf(cfg, value === null ? GONE : { valueRef: value, valueRefOff: undefined }) });
    boxes.element.insertBefore(slider.element, boxes.element.firstChild);
    // the title is the tick box's: the box inside keeps its accessible name but not a second visible label
    boxes.element.querySelector('.az-range__label').hidden = true;
    boxes.element.classList.add('az-range--inline');
    const check = el('input', { type: 'checkbox', class: 'form-check-input', data: { option: 'valueRefOn' }, aria: { label: WV.refLine },
        on: { change: () => {
            const step = refTickPatch(check.checked, held, resting);
            if (step) ctx.set(step.patch, step.label === 'on' ? SWARM_WORDS.refOn : SWARM_WORDS.refOff);
            else check.checked = !check.checked;
        } } });
    const status = el('span', { class: 'visually-hidden', role: 'status' });
    const title = el('div', { class: 'az-pop-field az-pop-field--check' }, el('label', { class: 'cgene-opt az-pop-check' }, check, el('span', { text: ` ${WV.refLine}` })), status);
    const element = el('div', { class: 'cgene-refline' }, title, boxes.element);
    let held = null;
    return {
        element, box: boxes.fields[0], slider, boxes, check,
        /**
         * @param {Object} s
         * @param {?number} s.value - the stored line
         * @param {boolean} s.off - the line is switched off (`valueRefOff`), its value kept
         * @param {?number[]} s.drawn - [lowest, highest] the value axis is drawn over
         * @param {boolean} s.log - the axis is log (and drawable)
         * @param {?number} s.lowest - the lowest value of the data (above 0 on a log axis)
         */
        paint({ value, off = false, drawn, log, lowest }) {
            held = Number.isFinite(value) ? value : null;
            boxes.set({ limits: [value] });
            const lo = log && Number.isFinite(lowest) && lowest > 0 ? lowest : drawn ? drawn[0] : null;
            const hi = drawn ? drawn[1] : null;
            scale = Number.isFinite(lo) && Number.isFinite(hi) && hi > lo ? (log && lo > 0 ? logScale(lo, hi) : zeroMagnet(linearTrack(lo, hi))) : null;
            const drawable = Number.isFinite(value) && !off && !(log && value <= 0);
            const rest = scale ? (scale.min <= 0 && scale.max >= 0 ? 0 : scale.fromPos(0.5)) : null;
            resting = Number.isFinite(value) && !(log && value <= 0) ? value : rest;
            slider.set({ scales: scale ? [scale] : [], values: [drawable ? value : null], auto: [resting] });
            // unticked with a kept value the thumb says so; with none it says "No line"
            const thumb = slider.element.querySelector('input[data-thumb="ref"]');
            if (thumb && held !== null && off) thumb.setAttribute('aria-valuetext', SWARM_WORDS.refOffAt(value));
            check.checked = held !== null && !off;
            status.textContent = check.checked ? SWARM_WORDS.refAt(value) : SWARM_WORDS.refIsOff;
        }
    };
}
