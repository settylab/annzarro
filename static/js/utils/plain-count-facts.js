/**
 * What the plain Python file of a Cell Count Plot (bars, histogram, heatmap) is written from (annzarro/headless/plain_counts.py):
 * the levels in the order drawn with their labels and colors, and the titles. No count is sent: the file counts the data itself.
 * What the file cannot draw is refused here, with the reason, rather than drawn nearly right.
 */
import { arrangementShown, axisOrder, baseOrder, heightValues } from './count-plot-model.js';
import { readLegendMax } from './legend-length.js';
import { RESERVED } from './level-id.js';

/** The plot's element: a function that returns its drawing as it is now, `{config, table, labels, options}`. */
export const plainCounts = new WeakMap();

const refuse = (why) => { throw new Error(`No plain Python for this plot: ${why}.`); };
const plain = (title) => String((title && title.text !== undefined ? title.text : title) || '')
    .replace(/%\u200b\{/g, '%{').replace(/&lt;/g, '<').replace(/&amp;/g, '&');

/** What the file does with each setting a Cell Count Plot can hold; a test holds this to the schema, so none is forgotten. */
// export-unused-ok: the Node tests pin it
export const COUNT_SETTINGS = Object.freeze({
    drawn: [
        'mode', 'x', 'y', 'split', 'arrangement', 'value', 'labels', 'reverse', 'sort', 'horizontal', 'log', 'color', 'binSpacing', 'plotTitle',
        'tickLabels', 'axisTitles', 'showLegend', 'legendTitle', 'exportWidth', 'exportHeight', 'export2x',
    ],
    refused: ['view', 'viewport2D', 'measure', 'legendMax'],
    style: [
        'fontFamily', 'fontSize', 'textColor', 'titleSize', 'bgColor', 'grid', 'gridColor', 'gridWidth', 'axisLines', 'axisColor', 'axisWidth',
        'tickMarks', 'zeroLines', 'tickCount', 'legendPosition', 'legendSpace', 'legendColumnGap', 'legendColumns', 'marginTop', 'marginRight',
        'marginBottom', 'marginLeft', 'exportTransparent',
    ],
    // of pies, densities, 2D histograms, Venn, UpSet and 3D, which are refused, or of nothing in the figure
    none: [
        'version', 'title', 'id', 'controlsVisible', 'sets', 'height', 'camera', 'sortReverse', 'setOrder', 'ring', 'rings', 'names', 'fade',
        'adjust', 'scale', 'layers', 'style', 'vennLabels', 'vennNames', 'vennArea', 'top', 'minSize', 'pointSize', 'pointOpacity', 'pointFade',
        'holeSize', 'ringRatio', 'ringGap', 'sliceMin', 'slicesMax', 'ringLegend', 'labels3dSide', 'labels3dJustify', 'labels3dRotation',
        'labels3dAngle', 'labels3dPadding', 'footprint3d', 'lighting3d', 'axisBox3d', 'zTitle3d',
    ],
});

/** A level's value in its column from its id; null for the cells without one. */
function valueOf(id) {
    if (id === '@na') return null;
    if (String(id).startsWith('c:')) return String(id).slice(2);
    return refuse('its numbers are in bins');
}

/**
 * @param {HTMLElement} gd - the plot
 * @param {?{config: Object, table: Object, labels: Map[], options: Object}} drawn - what is drawn, with `options` as the figure read them
 * @param {{width: number, height: number, scale: number}} size - the export's
 */
export function countFacts(gd, drawn, size) {
    if (!drawn || !drawn.table) refuse('it shows no counts');
    const { config, table, labels, options } = drawn;
    const mode = config.mode;
    if (mode !== 'bar' && mode !== 'histogram' && mode !== 'heatmap') refuse('only bars, a histogram and a heatmap are written so far');
    if (config.view === '3d') refuse('this is a 3D plot');
    const kind = (config.value && config.value.kind) || 'count';
    if (kind !== 'count' && kind !== 'share') refuse('it shows a statistic or the most frequent group, not a count or a share');
    if (options.labels === 'measure') refuse('its labels are a statistic');
    const full = gd._fullLayout || {}, traces = gd.data || [];
    const axis = (input) => table.axes.findIndex((a) => a.input === input);
    // "other", where the levels not ticked are gathered, is written by its rule: none of the names it hides goes along
    const levels = (a, order) => order.map((l) => {
        const id = table.axes[a].levels[l], label = String((labels[a] && labels[a].get(id)) || id);
        return id === RESERVED.other ? { value: null, rest: true, label } : { value: valueOf(id), label };
    });
    const facts = { kind: 'counts', mode, width: size.width, height: size.height, scale: size.scale, value: kind, base: (config.value && config.value.of) || 'all',
        labels: options.labels || 'none', xTitle: plain(full.xaxis && full.xaxis.title), yTitle: plain(full.yaxis && full.yaxis.title),
        legend: full.showlegend === true, legendTitle: plain(full.legend && full.legend.title),
        title: plain(gd.layout && gd.layout.title),                                     // as given: the full layout holds a placeholder
        bare: !!full.xaxis && full.xaxis.showticklabels === false };                  // Tick labels off takes both axes'
    // of each input with levels, how many values its column had: a column of text or whole numbers does not say it itself
    const had = Object.fromEntries(['x', 'y', 'split'].flatMap((name) => {
        const a = axis(name);
        return a >= 0 && table.axes[a].info?.categories ? [[name, table.axes[a].info.categories.length]] : [];
    }));
    facts.had = had;
    const xa = axis('x');
    if (mode === 'heatmap') {
        const ya = axis('y');
        const trace = (gd._fullData || []).find((t) => t.type === 'heatmap');
        if (xa < 0 || ya < 0 || !trace) refuse('its tiles are not drawn');
        let stops = trace.colorscale.map(([t, c]) => [t, c]);
        if (trace.reversescale) stops = stops.map(([t, c]) => [1 - t, c]).reverse();
        const colour = options.colour || {};
        return { ...facts, x: levels(xa, axisOrder(table, xa, null, { reverse: options.reverse })), y: levels(ya, axisOrder(table, ya, null, { reverse: options.reverse })),
            stops, min: colour.min ?? null, max: colour.max ?? null, center: colour.center ?? null, barTitle: plain(trace.colorbar && trace.colorbar.title) };
    }
    const sa = axis('split');
    const splits = sa >= 0 ? baseOrder(table.axes[sa], table.dims[sa]) : [];
    const arrangement = arrangementShown(config);
    const upsideDown = sa >= 0 && (arrangement === 'stack' || arrangement === 'fill') && !options.horizontal;     // Plotly stacks 'fill' too
    // a click on a legend entry only hides its trace: the file would still draw the group, and name it
    if ((gd._fullData || []).some((t) => t.type === 'bar' && t.visible !== true)) refuse('a group is switched off in its legend (double-click the legend to show all)');
    const bars = traces.filter((t) => t.type === 'bar');
    if (sa >= 0 && full.showlegend === true && bars.length > readLegendMax(config.look && config.look.legendMax, 25)) refuse('the legend is shortened');
    if (upsideDown) bars.reverse();
    const colors = bars.map((t) => t.marker && t.marker.color);
    Object.assign(facts, { arrangement, horizontal: !!options.horizontal, log: !!options.log && kind === 'count', reverse: !!options.reverse,
        split: sa >= 0 ? levels(sa, splits).map((level, k) => ({ ...level, color: colors[k] })) : null, color: colors[0] });
    if (mode === 'bar') return { ...facts, x: levels(xa, axisOrder(table, xa, heightValues(config, table), { sort: options.sort, reverse: options.reverse })) };
    const binning = (config.x && config.x.binning) || { method: 'equal_width' };
    const method = binning.method || 'equal_width';
    const { info, levels: ids } = table.axes[xa];
    if (!['equal_width', 'equal_count', 'manual'].includes(method) || ids.some((id) => !/^bin:\d+$/.test(id))) refuse('its bins are log spaced, or have a bin of zeros or of single values');
    if (binning.edges_within === 'kept' || info.degenerate) refuse('its bins are not ones the file can compute');
    const even = (gd._fullLayout.xaxis.tickmode === 'array' && !options.horizontal) || (gd._fullLayout.yaxis.tickmode === 'array' && !!options.horizontal);
    return { ...facts, even, bins: { method, n: method === 'equal_width' ? info.edges.length - 1 : binning.bins ?? 50, thresholds: binning.thresholds || null,
        range: binning.range || null, outside: binning.outside || 'exclude', from: binning.edges_from || 'shown' } };
}
