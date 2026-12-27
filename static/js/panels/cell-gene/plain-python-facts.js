/**
 * What the plain Python file of a Cell-Gene Plot is written from (annzarro/headless/plain_matrix.py): the genes and the groups in the
 * order drawn, the colors and the titles. No number of the matrix is sent: the file computes them from the data.
 * What the file cannot draw is refused here, with the reason, rather than drawn nearly right.
 */
import { colourLines, statisticTitle } from './draw.js';
import { GAP_COLOUR } from '../../utils/plot-theme.js';

/** The plot's element: a function that returns its drawing as it is now, `{model, focused}`. */
export const plainModels = new WeakMap();

const refuse = (why) => { throw new Error(`No plain Python for this plot: ${why}.`); };

/** A group's value in its column from its key; null for the cells without one. */
function valueOf(key) {
    if (key && key.length === 1 && key[0] === '@na') return null;
    if (key && key.length === 1 && String(key[0]).startsWith('c:')) return String(key[0]).slice(2);
    return refuse('one of its groups gathers several values');
}

/**
 * @param {HTMLElement} gd - the plot
 * @param {?{model: Object, focused: ?string}} drawn - what is drawn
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
    if (model.groups.some((g) => g.small)) refuse('it marks small groups');
    const marks = model.annotations || {};
    if (marks.totals) refuse('it shows the counts of the groups');
    if ((gd.data || []).some((t) => /^dendrogram/.test(t.name || ''))) refuse('it shows a dendrogram (switch the dendrograms off to keep the order without them)');
    const strips = marks.strips || [];
    const labels = model.groups.map((g) => g.label);
    const strip = strips.length === 1 && JSON.stringify(strips[0].levels) === JSON.stringify(labels) ? strips[0] : null;
    if (strips.length && !strip) refuse('it has color strips of its own columns');
    const trace = (gd._fullData || []).find((t) => (t.type === 'heatmap' ? t.colorscale : t.marker && t.marker.colorscale));
    if (!trace) refuse('its colors are not drawn');
    const heat = trace.type === 'heatmap', scale = heat ? trace : trace.marker;
    let stops = scale.colorscale.map(([t, c]) => [t, c]);
    if (scale.reversescale) stops = stops.map(([t, c]) => [1 - t, c]).reverse();
    const legend = model.legend || {};
    const { color, size: dots } = model;
    const sized = model.mode === 'dots' && dots && !dots.none;
    return {
        kind: 'matrix', mode: model.mode, swap: !!model.swap, width: size.width, height: size.height, scale: size.scale,
        title: model.plotTitle || '', focused: drawn.focused || null, noValue: GAP_COLOUR,
        genes: model.rows.map((r) => r.label),
        groups: model.groups.map((g, k) => ({ name: g.label, value: valueOf(g.key), color: strip ? strip.colours[k] : '#000000' })),
        color: { stat: color.stat, layer: color.layer || 'X', detectAbove: color.detectAbove, scaling: color.scaling, stops, title: colourLines(color).join('\n'),
            min: color.min ?? null, max: color.max ?? null, center: color.center ?? null, printValues: !!color.printValues },
        size: sized ? { stat: dots.stat, layer: dots.layer || 'X', detectAbove: dots.detectAbove, title: dots.title || statisticTitle(dots),
            min: dots.dotMin ?? null, max: dots.dotMax ?? null, scale: dots.scale > 0 ? Math.min(10, dots.scale) : 1,
            largest: dots.largest > 0 ? dots.largest : null, smallest: dots.smallest > 0 ? dots.smallest : 3 } : null,
        oneSize: !sized, outline: model.outline || null, opacity: model.dotOpacity ?? 1,
        colorBar: legend.colorBar !== false, sizeLegend: legend.sizeLegend !== false,
        strip: !!strip, stripLegend: legend.strips !== false, stripTitle: strip ? strip.title : '',
        legendOrder: strip && strip.legend ? strip.legend.map((entry) => entry.label) : labels,
        geneLabels: !marks.labels || marks.labels.genes !== false, groupLabels: !marks.labels || marks.labels.groups !== false,
    };
}
