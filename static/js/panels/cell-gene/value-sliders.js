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
 * The reference line of Box and Violin (`valueRef`): a slider over the value axis as drawn, and its step box. The track is LINEAR on a
 * linear axis (a reference is a position on the axis, not a percentile: 0, 1, a threshold), with the notch nearest 0 reading exactly 0, and
 * log on a log axis, which never reaches 0. With no line the thumb is hollow ("No line") at 0 when the axis contains 0, else mid-track;
 * the first drag, key or arrow press draws the line from there. A stored line at or below 0 on a log axis stays stored, is not drawn, and
 * leaves the thumb hollow at the low end.
 * @returns {{element: HTMLElement, box: HTMLInputElement, slider: Object, boxes: Object, paint: Function}}
 */
export function mountReferenceLine({ el, ctx, rangeSlider, patchOf }) {
    let resting = null;
    let scale = null;
    const boxes = createRangeBoxes({ el, what: WV.what, group: 'valueRef', ends: [{ label: WV.refLine, option: 'valueRef', hint: false, side: 'low' }],
        stepScale: () => scale, stepFrom: () => resting,
        onCommit: (k, v) => ctx.set({ valueRef: v === null ? undefined : v }, v === null ? WV.undoRefOff : WV.undoRef),
        onReset: () => ctx.set({ valueRef: undefined }, WV.undoRefOff) });
    const slider = rangeSlider({ thumbs: [{ key: 'ref', label: RS.referenceLine, side: 'low' }], boxes, emptyText: RS.noLine,
        label: () => WV.undoRef, next: (key, value, cfg) => patchOf(cfg, { valueRef: value === null ? undefined : value }) });
    boxes.element.insertBefore(slider.element, boxes.element.firstChild);
    return {
        element: boxes.element, box: boxes.fields[0], slider, boxes,
        /**
         * @param {Object} s
         * @param {?number} s.value - the stored line
         * @param {?number[]} s.drawn - [lowest, highest] the value axis is drawn over
         * @param {boolean} s.log - the axis is log (and drawable)
         * @param {?number} s.lowest - the lowest value of the data (above 0 on a log axis)
         */
        paint({ value, drawn, log, lowest }) {
            boxes.set({ limits: [value] });
            const lo = log && Number.isFinite(lowest) && lowest > 0 ? lowest : drawn ? drawn[0] : null;
            const hi = drawn ? drawn[1] : null;
            scale = Number.isFinite(lo) && Number.isFinite(hi) && hi > lo ? (log && lo > 0 ? logScale(lo, hi) : zeroMagnet(linearTrack(lo, hi))) : null;
            const drawable = Number.isFinite(value) && !(log && value <= 0);
            resting = drawable ? value : scale ? (scale.min <= 0 && scale.max >= 0 ? 0 : scale.fromPos(0.5)) : null;
            slider.set({ scales: scale ? [scale] : [], values: [drawable ? value : null], auto: [resting] });
        }
    };
}
