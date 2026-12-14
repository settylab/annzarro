/**
 * The Count Plot's own fields of the shared Plot Options (WP-5a, plot-utilities/options-schema.js): the Points section of a 2D density
 * and the 3D section (UX 6b, WP-11; the same nine fields as the Cell-Gene Plot's, plot-utilities/option-groups.js), shown only while the
 * plot is in 3D. The 3D values are stored under `view3d`, each absent at its default, and read by the 3D figure (draw-3d.js).
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { pointsUse } from './controls-model.js';
import { registerPanelFields, registerDisabled, drawnIn3d } from '../plot-utilities/options-schema.js';
import { view3dFields } from '../plot-utilities/option-groups.js';
import { RING_WORDS } from '../../utils/vocabulary-rings.js';
import { ringsOf } from '../../utils/factor-hierarchy.js';
import { PIE_MIN_SHARE, SLICE_MIN, SLICES_MAX } from '../../utils/pie-slices.js';

const CL = VOCABULARY.countPlot.colour;
const RW = RING_WORDS.options;

/** The Points section (A5 M7a): the Cell points layer of a 2D density, shown while it is a layer. */
const onPoints = (config) => pointsUse(config || {}).points;
const onPie = (config) => !!config && config.mode === 'pie';
const onFade = (config) => pointsUse(config || {}).fade;

const FIELDS = Object.freeze([
    // the stored keys are the ones the Values pop-over's Cell points always wrote, at the top of the configuration, so a link made
    // before opens the same; a view, not a look (`look: false`), and not carried by Apply to other panels
    { id: 'pointSize', section: 'panel:points', type: 'number', path: 'pointSize', label: CL.pointSize, dflt: 3, min: 1, max: 12, step: 1, copy: false, look: false, when: onPoints },
    { id: 'pointOpacity', section: 'panel:points', type: 'number', path: 'pointOpacity', label: CL.pointOpacity, dflt: 1, min: 0.05, max: 1, step: 0.05, copy: false, look: false, when: onPoints },
    { id: 'pointFade', section: 'panel:points', type: 'check', path: 'pointFade', label: CL.pointFade, dflt: false, copy: false, look: false, when: onFade },
    // the Pie section: the hole, the rings' widths and the gap before the groups ring are a look (the rings themselves are chosen in the Slices select)
    { id: 'holeSize', section: 'panel:pie', type: 'number', path: 'hole', label: RW.holeSize, dflt: 50, min: 10, max: 90, step: 5, help: RW.holeHelp, when: onPie },
    { id: 'ringRatio', section: 'panel:pie', type: 'number', path: 'rings.ratio', label: RW.ratio, dflt: 1, min: 0.25, max: 4, step: 0.05, help: RW.ratioHelp, when: onPie },
    { id: 'ringGap', section: 'panel:pie', type: 'number', path: 'rings.gap', label: RW.gap, dflt: 3, min: 0, max: 10, step: 1, help: RW.gapHelp, when: onPie },
    // not a look: it decides what is shown, so Apply to other plots does not carry it
    { id: 'sliceMin', section: 'panel:pie', type: 'number', path: 'sliceMin', label: RW.sliceMin, dflt: PIE_MIN_SHARE * 100, min: SLICE_MIN.min, max: SLICE_MIN.max, step: 0.1, help: RW.sliceMinHelp, copy: false, look: false, when: onPie },
    { id: 'slicesMax', section: 'panel:pie', type: 'number', path: 'slicesMax', label: RW.slices, dflt: null, min: SLICES_MAX.min, max: SLICES_MAX.max, step: 1, help: RW.slicesHelp, copy: false, look: false, when: onPie },
    { id: 'ringLegend', section: 'legend', type: 'check', path: 'rings.legend', label: RW.legend, dflt: true, help: RW.legendHelp, when: onPie },
    // the 3D section, the same nine fields as the Cell-Gene Plot's (plot-utilities/option-groups.js)
    ...view3dFields()
]);
registerPanelFields('cell-count', FIELDS);

/** The panel's sections for the pop-over (options-popover.js `sections`). */
export const COUNT_SECTIONS = Object.freeze({ 'panel:points': { title: CL.pointsSection, when: onPoints }, 'panel:pie': { title: RW.section, when: onPie } });

// ---------------------------------------------------------------- the controls a plot cannot act on say why (VOCABULARY.plotOptionsWhy)

const WHY = VOCABULARY.plotOptionsWhy;
const AXES_FIELDS = new Set(['grid', 'gridColor', 'gridWidth', 'axisLines', 'axisColor', 'axisWidth', 'tickMarks', 'axisTitles', 'tickLabels', 'zeroLines', 'tickCount']);
const LEGEND_FIELDS = new Set(['showLegend', 'legendPosition', 'legendSpace', 'legendTitle', 'legendColumnGap', 'legendColumns', 'legendMax']);

/** Whether the configuration is drawn as a 3D scene: 3D is on and the mode has bars (a bar plot needs its Color by, a 2D histogram has none). */
function scene3d(c, env) {
    return !!c && drawnIn3d(c, env) && (c.mode === 'heatmap' || (c.mode === 'bar' && !!c.split) || (c.mode === 'hist2d' && !c.split));
}

/**
 * Whether the plot lists levels in a legend: a pie its slices, a Color by its levels (a 2D histogram's layers too), a heatmap of the
 * most frequent level its levels; a plot with no Color by (and a Venn or an UpSet) has none.
 */
function drawsLegend(c, env) {
    if (!c) return false;
    if (c.mode === 'pie') return true;
    if (c.mode === 'venn' || c.mode === 'upset') return false;
    // a scene lists levels only for a heatmap of the most frequent level (a bar plot's Color by stands on its own axis)
    if (scene3d(c, env)) return c.mode === 'heatmap' && !!c.value && c.value.kind === 'top_level';
    if (c.mode === 'heatmap') return !!c.value && c.value.kind === 'top_level';
    return !!c.split;
}

registerDisabled('cell-count', (field, c, env) => {
    if (field.id === 'holeSize' && c.ring !== true) return RING_WORDS.optionsWhy.hole;
    if (field.id === 'ringRatio' && !ringsOf(c).on) return RING_WORDS.optionsWhy.oneRing;
    if (field.id === 'ringGap' && !ringsOf(c).groups) return RING_WORDS.optionsWhy.noGroupsRing;
    if (field.id === 'slicesMax' && env.slicesAreBins) return RING_WORDS.optionsWhy.binsNoCap;
    if (field.id === 'ringLegend' && !ringsOf(c).on) return RING_WORDS.optionsWhy.oneRing;
    if (AXES_FIELDS.has(field.id)) {
        if (c.mode === 'pie' || c.mode === 'venn') return WHY.noAxes;
        if (field.id === 'tickCount' && c.mode === 'heatmap' && !scene3d(c, env)) return WHY.categoryTicks;
    }
    if (LEGEND_FIELDS.has(field.id)) {
        if (!drawsLegend(c, env)) return WHY.noLegend;
        // the scene lists its levels with markers of its own: only Show legend reaches them
        if (scene3d(c, env) && field.id !== 'showLegend') return WHY.notIn3d;
        // Show legend off (the Bare preset does it) leaves the legend's own settings nothing to act on
        if (field.id !== 'showLegend' && c.look && c.look.showLegend === false) return WHY.legendOff;
    }
    return '';
});
