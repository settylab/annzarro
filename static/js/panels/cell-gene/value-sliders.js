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

const RS = VOCABULARY.rangeSlider;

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
