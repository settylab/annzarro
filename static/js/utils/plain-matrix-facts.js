/**
 * What the plain Python file of a Cell-Gene Plot is written from (annzarro/headless/plain_matrix.py): the genes and the groups in the
 * order drawn, the colors and the titles. No number of the matrix is sent: the file computes them from the data.
 * What the file cannot draw is refused here, with the reason, rather than drawn nearly right.
 */
import { GAP_COLOUR } from './plot-theme.js';

/** The plot's element: a function that returns its drawing as it is now, `{model, focused, colorTitle, sizeTitle, legendMax}`. */
export const plainModels = new WeakMap();

const refuse = (why) => { throw new Error(`No plain Python for this plot: ${why}.`); };

/** What the file does with each setting a Cell-Gene Plot can hold; a test holds this to the schema, so none is forgotten. */
// export-unused-ok: the Node tests pin it
export const MATRIX_SETTINGS = Object.freeze({
    drawn: [
        'mode', 'cellAxis', 'sections', 'color', 'size', 'scale', 'swap', 'colorScale', 'reverse', 'limits', 'center', 'printValues', 'dotMin',
        'dotMax', 'dotSizes', 'sortGroups', 'cluster', 'plotTitle', 'tickLabels', 'outlineColor', 'outlineWidth', 'dotOpacity', 'dotScale',
        'dotSmallest', 'colorTitle', 'sizeTitle', 'colorBar', 'sizeLegend', 'strips', 'colorStrips', 'geneLabels', 'groupLabels',
        'exportWidth', 'exportHeight', 'export2x',
    ],
    refused: ['view', 'totals', 'legendMax', 'viewport2D'],
    style: [
        'fontFamily', 'fontSize', 'textColor', 'titleSize', 'bgColor', 'grid', 'gridColor', 'gridWidth', 'axisLines', 'axisColor', 'axisWidth',
        'tickMarks', 'zeroLines', 'tickCount', 'legendSpace', 'legendColumns', 'legendDotMin', 'sizeCount', 'sizeSpacing', 'sizeOrientation',
        'gap', 'marginTop', 'marginRight', 'marginBottom', 'marginLeft', 'exportTransparent', 'styleDefault', 'fontModel',
    ],
    // of boxes, violins, swarms and 3D, which are refused, or of nothing in the figure
    none: [
        'version', 'title', 'id', 'controlsVisible', 'axisTitles', 'sectionTitles', 'boxes', 'cells', 'cellScore', 'printMedians', 'valueScale',
        'valueRef', 'valueRefOff', 'valueTitle', 'groupLegend', 'geneLegend', 'swarmLayout', 'swarmPointSize', 'swarmPointOpacity',
        'swarmMedian', 'boxWhiskers', 'boxPoints', 'violinPoints', 'boxWidth', 'boxOpacity', 'boxColor', 'boxMean', 'boxInner', 'height',
        'heightLimits', 'camera', 'labels3dSide', 'labels3dJustify', 'labels3dRotation', 'labels3dAngle', 'labels3dPadding', 'footprint3d',
        'lighting3d', 'axisBox3d', 'zTitle3d',
    ],
});

/** A group's value in its column from its key; null for the cells without one. */
function valueOf(key) {
    if (key && key.length === 1 && key[0] === '@na') return null;
    if (key && key.length === 1 && String(key[0]).startsWith('c:')) return String(key[0]).slice(2);
    return refuse('one of its groups gathers several values');
}

/**
 * @param {HTMLElement} gd - the plot
 * @param {?{model: Object, focused: ?string, colorTitle: string, sizeTitle: string}} drawn - what is drawn
 * @param {{width: number, height: number, scale: number}} size - the export's
 */
export function matrixFacts(gd, drawn, size) {
    const model = drawn && drawn.model;
    if (!model || !model.rows || !model.rows.length || !model.groups.length) refuse('it shows no matrix');
    if (model.mode !== 'dots' && model.mode !== 'heatmap') refuse('boxes, violins and swarms are not written yet');
    if (model.view === '3d') refuse('this is a 3D plot');
    if (model.rows.some((r) => r.kind !== 'gene')) refuse('a row of it is a whole gene set');
    if (model.rows.some((r) => r.pending)) refuse('it is still reading genes');
    if (model.rows.some((r) => r.section && r.section.title)) refuse('its genes come from a gene panel, drawn under its name');
    if (model.rows.some((r) => r.own)) refuse('a row has a color bar of its own');
    const marks = model.annotations || {};
    if (marks.totals) refuse('it shows the counts of the groups');
    if ((gd.data || []).some((t) => /^dendrogram/.test(t.name || ''))) refuse('it shows a dendrogram (switch the dendrograms off to keep the order without them)');
    const strips = marks.strips || [];
    const labels = model.groups.map((g) => g.label);
    const strip = strips.length === 1 && JSON.stringify(strips[0].levels) === JSON.stringify(labels) ? strips[0] : null;
    if (strips.length && !strip) refuse('it has color strips of its own columns');
    const legend = model.legend || {};
    if (legend.strips !== false && strip && strip.legend && strip.legend.length > drawn.legendMax) refuse('the legend is shortened');
    const axis = (gd._fullLayout || {}).xaxis;
    const bare = !!axis && axis.showticklabels === false;               // Tick labels off takes the names of both axes
    const trace = (gd._fullData || []).find((t) => (t.type === 'heatmap' ? t.colorscale : t.marker && t.marker.colorscale));
    if (!trace) refuse('its colors are not drawn');
    const heat = trace.type === 'heatmap', scale = heat ? trace : trace.marker;
    let stops = scale.colorscale.map(([t, c]) => [t, c]);
    if (scale.reversescale) stops = stops.map(([t, c]) => [1 - t, c]).reverse();
    const { color, size: dots } = model;
    const sized = model.mode === 'dots' && dots && !dots.none;
    return {
        kind: 'matrix', mode: model.mode, swap: !!model.swap, width: size.width, height: size.height, scale: size.scale,
        title: model.plotTitle || '', focused: drawn.focused || null, noValue: GAP_COLOUR,
        genes: model.rows.map((r) => r.label),
        groups: model.groups.map((g, k) => ({ name: g.label, value: valueOf(g.key), color: strip ? strip.colours[k] : '#000000' })),
        color: { stat: color.stat, layer: color.layer || 'X', detectAbove: color.detectAbove, scaling: color.scaling, stops, title: drawn.colorTitle,
            min: color.min ?? null, max: color.max ?? null, center: color.center ?? null, printValues: !!color.printValues },
        size: sized ? { stat: dots.stat, layer: dots.layer || 'X', detectAbove: dots.detectAbove, title: drawn.sizeTitle,
            min: dots.dotMin ?? null, max: dots.dotMax ?? null, scale: dots.scale > 0 ? Math.min(10, dots.scale) : 1,
            largest: dots.largest > 0 ? dots.largest : null, smallest: dots.smallest > 0 ? dots.smallest : 3 } : null,
        oneSize: !sized, outline: model.outline || null, opacity: model.dotOpacity ?? 1,
        colorBar: legend.colorBar !== false, sizeLegend: legend.sizeLegend !== false,
        strip: !!strip, stripLegend: legend.strips !== false, stripTitle: strip ? strip.title : '',
        // positions among the groups, not names: two groups may read alike
        legendOrder: strip && strip.legend ? strip.legend.map((e) => labels.findIndex((label, k) => label === e.label && strip.colours[k] === e.colour)) : labels.map((_, k) => k),
        geneLabels: !bare && (!marks.labels || marks.labels.genes !== false), groupLabels: !bare && (!marks.labels || marks.labels.groups !== false),
        smallUnder: model.smallUnder || 0,
    };
}
