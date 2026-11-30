/**
 * The Count Plot's own fields of the shared Plot Options (WP-5a, plot-utilities/options-schema.js): the 3D section (UX 6b,
 * WP-11), shown only while the plot is in 3D. Its values are stored under `view3d` (`footprint`, `lighting`, `box`,
 * `zTitle`), each absent at its default, and read by the 3D figure (draw-3d.js `figure3d`'s `opts.view3d`).
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { pointsUse } from './controls-model.js';
import { BAR_FILL } from '../../utils/bars-3d.js';
import { registerPanelFields, registerDisabled, drawnIn3d } from '../plot-utilities/options-schema.js';
import { labels3dFields } from '../plot-utilities/option-groups.js';

const WO = VOCABULARY.countPlot.view3d.options;
const CL = VOCABULARY.countPlot.colour;

/** Whether the plot is in 3D: the section's fields are shown only then. */
const in3d = (config, kind, env) => drawnIn3d(config, env);

/** The Points section (A5 M7a): the Cell points layer of a 2D density, shown while it is a layer. */
const onPoints = (config) => pointsUse(config || {}).points;
const onFade = (config) => pointsUse(config || {}).fade;

const FIELDS = Object.freeze([
    // the stored keys are the ones the Values pop-over's Cell points always wrote, at the top of the configuration, so a link made
    // before opens the same; a view, not a look (`look: false`), and not carried by Apply to other panels
    { id: 'pointSize', section: 'panel:points', type: 'number', path: 'pointSize', label: CL.pointSize, dflt: 3, min: 1, max: 12, step: 1, copy: false, look: false, when: onPoints },
    { id: 'pointOpacity', section: 'panel:points', type: 'number', path: 'pointOpacity', label: CL.pointOpacity, dflt: 1, min: 0.05, max: 1, step: 0.05, copy: false, look: false, when: onPoints },
    { id: 'pointFade', section: 'panel:points', type: 'check', path: 'pointFade', label: CL.pointFade, dflt: false, copy: false, look: false, when: onFade },
    { id: 'footprint3d', section: 'panel:view3d', type: 'range', path: 'view3d.footprint', label: WO.footprint, dflt: BAR_FILL, min: 0.5, max: 1, step: 0.05, when: in3d },
    { id: 'lighting3d', section: 'panel:view3d', type: 'check', path: 'view3d.lighting', label: WO.lighting, dflt: true, when: in3d },
    { id: 'axisBox3d', section: 'panel:view3d', type: 'check', path: 'view3d.box', label: WO.box, dflt: true, when: in3d },
    { id: 'zTitle3d', section: 'panel:view3d', type: 'text', path: 'view3d.zTitle', label: WO.zTitle, dflt: '', copy: false, when: in3d },
    // the labels' side, justification, rotation, angle and padding: the Cell-Gene Plot's fields (plot-utilities/option-groups.js)
    ...labels3dFields('panel:view3d')
]);
registerPanelFields('cell-count', FIELDS);

/** The panel's sections for the pop-over (options-popover.js `sections`). */
export const COUNT_SECTIONS = Object.freeze({ 'panel:points': { title: CL.pointsSection, when: onPoints }, 'panel:view3d': { title: WO.section, when: (c, env) => drawnIn3d(c, env) } });

/** The 3D figure's options from a resolved style (options-schema.js `resolveStyle`). */
export function view3dOptions(look) {
    return { footprint: look.footprint3d, lighting: look.lighting3d, box: look.axisBox3d, zTitle: look.zTitle3d };
}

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
    if (AXES_FIELDS.has(field.id)) {
        if (c.mode === 'pie' || c.mode === 'venn') return WHY.noAxes;
        if (field.id === 'tickCount' && c.mode === 'heatmap' && !scene3d(c, env)) return WHY.categoryTicks;
    }
    if (LEGEND_FIELDS.has(field.id)) {
        if (!drawsLegend(c, env)) return WHY.noLegend;
        // the scene lists its levels with markers of its own: only Show legend reaches them
        if (scene3d(c, env) && field.id !== 'showLegend') return WHY.notIn3d;
    }
    return '';
});
