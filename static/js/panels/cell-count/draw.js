/**
 * What a count plot draws (CNT-15, CNT-18 to CNT-20, CNT-23): the Plotly figure of a count table for a bar, a
 * histogram, a 2D histogram, a heatmap and a pie, and the CSV of the plotted table.
 *
 * The figure is a pure function of the stored config, the table of one reply (`countTable`) and the panel's options,
 * so Node tests cover every mode. It is made once per reply or option change and costs the table's rows; nothing here
 * runs on a paint, a hover or a progress frame, and the table is never changed. Only the bundled traces are used
 * (bar, heatmap, pie, scatter for the legend of a rectangle's most frequent level).
 *
 * Words, sizes of the interface and colors are the caller's: the panel passes `words` (interface text from
 * `utils/vocabulary.js`), `labels` (the level labels it shows, renames applied), `inputNames`, a `palette` and the
 * plot theme's colors. A level's label is never made here.
 */
import { arrangementShown, axisOrder, baseOrder, tableRows, tableCsv } from '../../utils/count-plot-model.js';
import { defaultLabelMaps } from '../../utils/cell-grouping.js';
import { asHex, factorColours, plotPaletteOf } from '../../utils/grouping-colours.js';
import { scaleKeys, scaleFallback, finiteRange, presentLevels } from './colour.js';
import {
    esc, frac, FRACTION_TICKS, axisOf, valueOf, valueSpec, zeroIsValue, zeroLine, labelSpec, textOf, hoverOf, labelMapsOf,
    labelFn, colorOf, drawnBins, axisStyle, baseLayout
} from './draw-shared.js';
import { logTicks } from '../../utils/log-ticks.js';
import { pieFigure } from './draw-pie.js';
import { ringsFigure, ringsRows } from './draw-rings.js';

/** The modes this module draws; the others (density, Venn, UpSet) have their own drawing. */
// export-unused-ok: C2a offers the count modes that draw here
export const DRAWN_MODES = Object.freeze(['bar', 'histogram', 'hist2d', 'heatmap', 'pie']);

/** How many steps of fade a rectangle's share of its most frequent level is drawn in (CNT-18). */
const FADE_STEPS = 4;
const FADE_FROM = 0.3;

/** A category axis: positions 0..n-1 with one tick of text each, so two levels with one label are never merged. */
function categoryAxis(theme, labels, title, extra = {}) {
    return axisStyle(theme, {
        title: { text: title ? esc(title) : '' }, tickmode: 'array', tickvals: labels.map((_, i) => i), ticktext: labels.map(esc), ...extra
    });
}

// --- bar and histogram -----------------------------------------------------------------------------------------------

/** The translucency of overlaid bars: each level over the others, the ones behind still seen. */
const OVERLAY_OPACITY = 0.6;

function barMode(config, spec) {
    if (spec.kind === 'measure') return { barmode: 'group' };
    const arrangement = arrangementShown(config);
    if (arrangement === 'overlay') return { barmode: 'overlay' };
    if (arrangement === 'dodge') return { barmode: 'group' };
    if (arrangement === 'fill') return { barmode: 'stack', barnorm: 'fraction' };
    return { barmode: 'stack' };
}

/**
 * The level ids of each input as the figure draws them, for "Use this order in the grouping". A property that does not list, so a
 * figure compared as data (a recorded link's) is the same figure.
 */
function withShownOrder(fig, order) {
    Object.defineProperty(fig, 'shownOrder', { value: order, enumerable: false });
    return fig;
}

function barFigure(config, table, opts) {
    const histogram = config.mode === 'histogram';
    const xa = axisOf(table, 'x');
    const sa = axisOf(table, 'split');
    const spec = valueSpec(config, table, opts);
    const labelsOn = labelSpec(config, table, opts);
    const maps = labelMapsOf(config, table, opts);
    const labelAt = labelFn(maps);
    const { horizontal, log, sort, reverse } = opts.options;
    const inOrder = histogram ? axisOrder(table, xa, null, {}) : null;
    const drawn = histogram ? drawnBins(config, table, 'x', inOrder) : { even: null, values: null };
    const bins = drawn.values;
    const even = drawn.even;
    const order = bins || even ? inOrder : axisOrder(table, xa, spec.values, { sort, reverse });
    const xLabels = order.map((l) => labelAt(table.axes[xa].levels[l], xa));
    // the split's levels in the grouping's order when it is a grouping (a column's are the engine's): the stack and the legend follow it
    const splits = sa >= 0 ? baseOrder(table.axes[sa], table.dims[sa]) : [null];
    const mode = barMode(config, spec);
    const data = splits.map((s) => {
        const at = (l) => l * table.stride[xa] + (s === null ? 0 : s * table.stride[sa]);
        const along = order.map((l, k) => (bins ? bins.centers[l] : k));
        const trace = {
            type: 'bar', orientation: horizontal ? 'h' : 'v',
            [horizontal ? 'y' : 'x']: along, [horizontal ? 'x' : 'y']: order.map((l) => (Number.isFinite(spec.values[at(l)]) ? spec.values[at(l)] : null)),
            marker: { color: s === null ? opts.palette[0] : colorOf(config, table, sa, s, opts) },
            hovertext: order.map((l) => hoverOf(config, table, opts, at(l), labelAt)), hoverinfo: 'text',
            showlegend: s !== null && presentLevels(table, sa)[s] === 1, cliponaxis: false
        };
        if (bins) trace.width = order.map((l) => bins.widths[l]);
        if (even) trace.width = order.map(() => 1);
        if (s !== null) trace.name = esc(labelAt(table.axes[sa].levels[s], sa));
        if (labelsOn) Object.assign(trace, { text: order.map((l) => textOf(labelsOn, at(l))), textposition: 'auto' });
        if (mode.barmode === 'overlay') trace.opacity = OVERLAY_OPACITY;
        return trace;
    });
    // reading order: the group list's top-to-bottom order is read top to bottom everywhere. A vertical stack grows upwards, so its first
    // trace is its bottom: the traces go in reverse (the first group on top, "other" and "no value", the last, at the bottom) and the legend
    // lists them in reverse of that, which is the group list's order. Everywhere else the first trace is the first (left, or top)
    const upsideDown = sa >= 0 && mode.barmode === 'stack' && !horizontal;
    if (upsideDown) data.reverse();
    const xTitle = opts.inputNames.x;
    const value = {
        title: { text: esc(mode.barnorm ? opts.words.fill : spec.title) },
        ...(log && spec.kind === 'count' ? { type: 'log', ...logTicks(spec.values) } : { rangemode: spec.kind === 'measure' ? 'normal' : 'tozero' }),
        ...(spec.fraction || mode.barnorm ? { exponentformat: FRACTION_TICKS } : {})
    };
    const level = even ? { title: { text: esc(xTitle) }, tickmode: 'array', tickvals: even.tickvals, ticktext: even.ticktext, zeroline: false, ...(reverse ? { autorange: 'reversed' } : {}) }
        : bins ? { title: { text: esc(xTitle) }, ...(reverse ? { autorange: 'reversed' } : {}) }
        : categoryAxis(opts.theme, xLabels, xTitle, horizontal ? { autorange: 'reversed' } : {});
    const layout = baseLayout(opts, {
        ...mode, bargap: histogram ? 0.02 : 0.15, showlegend: sa >= 0,
        ...(sa >= 0 ? { legend: { title: { text: esc(opts.inputNames.split) }, traceorder: upsideDown ? 'reversed' : 'normal' } } : {}),
        [horizontal ? 'yaxis' : 'xaxis']: axisStyle(opts.theme, level),
        [horizontal ? 'xaxis' : 'yaxis']: axisStyle(opts.theme, value)
    });
    // the level ids of X as drawn, for "Use this order in the grouping"
    return withShownOrder({ data, layout }, { x: order.map((l) => table.axes[xa].levels[l]) });
}

// --- 2D histogram and heatmap ----------------------------------------------------------------------------------------

/** The stepped colorscale that gives code `c` of `n` its own color, for a plot colored by a level. */
function steppedScale(colors) {
    const n = colors.length;
    return colors.flatMap((color, c) => [[c / n, color], [(c + 1) / n, color]]);
}

/** `colour` mixed towards the plot background by `alpha` (a color the heatmap can step through), from '#rrggbb'. */
function faded(colour, background, alpha) {
    const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
    if (!/^#[0-9a-f]{6}$/i.test(colour) || !/^#[0-9a-f]{6}$/i.test(background)) return colour;
    const [c, b] = [rgb(colour), rgb(background)];
    return `#${c.map((v, i) => Math.round(v * alpha + b[i] * (1 - alpha)).toString(16).padStart(2, '0')).join('')}`;
}

/**
 * Labels of the most frequent level's factor: the default of each level, read from the factor's axis of the reply as an
 * axis's are (a boolean column's two levels, a grouping's group names), with the factor's own renames over them.
 */
export function topLabels(config, table, opts) {
    const factor = config.value.factor;
    const [map] = defaultLabelMaps({ partitionings: [factor] }, { partitionings: [{ ...table.top.info, levels: table.top.levels }] }, opts.titleOf);
    for (const [id, text] of Object.entries(factor.labels || {})) map.set(id, text);
    return map;
}

function rectFigure(config, table, opts) {
    const hist2d = config.mode === 'hist2d';
    const xa = axisOf(table, 'x');
    const ya = axisOf(table, 'y');
    const spec = valueSpec(config, table, opts);
    const labelsOn = labelSpec(config, table, opts);
    const maps = labelMapsOf(config, table, opts);
    const labelAt = labelFn(maps);
    const { reverse } = opts.options;
    const orderOf = (a) => axisOrder(table, a, null, { reverse: hist2d ? false : reverse });
    const [xo, yo] = [orderOf(xa), orderOf(ya)];
    const drawnX = hist2d ? drawnBins(config, table, 'x', xo) : { even: null, values: null };
    const drawnY = hist2d ? drawnBins(config, table, 'y', yo) : { even: null, values: null };
    const [xb, yb] = [drawnX.values, drawnY.values];
    const [xe, ye] = [drawnX.even, drawnY.even];
    const top = spec.kind === 'top_level' ? table.top : null;
    const names = top ? topLabels(config, table, opts) : null;
    const stepsOf = top && opts.options.fade ? FADE_STEPS : 1;
    const at = (xl, yl) => xl * table.stride[xa] + yl * table.stride[ya];
    const z = [];
    const hover = [];
    const text = [];
    for (const yl of yo) {
        const zr = [];
        const hr = [];
        const tr = [];
        for (const xl of xo) {
            const r = at(xl, yl);
            let v = null;
            let zeroed = false;
            if (top) {
                if (top.level[r] >= 0) v = top.level[r] * stepsOf + (stepsOf === 1 ? 0 : Math.min(stepsOf - 1, Math.floor(top.share[r] * stepsOf)));
            } else if (Number.isFinite(spec.values[r])) {
                v = spec.values[r];
            } else if (hist2d && table.count[r] === 0 && zeroIsValue(config, spec)) {
                v = 0;
                zeroed = true;       // a tile without cells is a real 0 of this statistic, drawn in the scale's 0 colour
            }
            zr.push(v);
            hr.push(hoverOf(config, table, opts, r, labelAt) + (top && top.level[r] >= 0
                ? `<br>${esc(names.get(top.levels[top.level[r]]) || top.levels[top.level[r]])}: ${frac(top.share[r])}` : '')
                + (zeroed && spec.kind !== 'count' ? `<br>${esc(zeroLine(config, spec, opts))}` : ''));
            tr.push(textOf(labelsOn, r));
        }
        z.push(zr);
        hover.push(hr);
        text.push(tr);
    }
    const xs = xo.map((l, i) => (xb ? xb.centers[l] : i));
    const ys = yo.map((l, i) => (yb ? yb.centers[l] : i));
    const trace = { type: 'heatmap', x: xs, y: ys, z, hovertext: hover, hoverinfo: 'text', hoverongaps: false };
    if (labelsOn) Object.assign(trace, { text, texttemplate: '%{text}' });
    const extra = [];
    if (top) {
        const topColours = factorColours(plotPaletteOf(config, config.value.factor), top.info, top.levels);
        const topColour = (id) => (topColours.get(id) ? asHex(topColours.get(id)) : opts.theme.notInTableColor);
        const colors = top.levels.flatMap((id) => Array.from({ length: stepsOf }, (__, s) => {
            const base = topColour(id);
            return stepsOf === 1 ? base : faded(base, opts.theme.bgColor, FADE_FROM + (1 - FADE_FROM) * ((s + 1) / stepsOf));
        }));
        Object.assign(trace, { colorscale: steppedScale(colors), zmin: -0.5, zmax: colors.length - 0.5, showscale: false });
        // the legend lists the factor's levels in the grouping's order when it is one (the cells keep the level's own number)
        baseOrder({ levels: top.levels, info: top.info }, top.levels.length).filter((i) => top.held[i] === 1).map((i) => top.levels[i]).forEach((id) => extra.push({
            type: 'scatter', mode: 'markers', x: [null], y: [null], name: esc(names.get(id) || id), hoverinfo: 'skip',
            marker: { symbol: 'square', size: 10, color: topColour(id) }
        }));
    } else {
        Object.assign(trace, {
            ...scaleKeys(opts.options, 'z', scaleFallback(config), finiteRange(z)),
            colorbar: { title: { text: esc(spec.title) }, exponentformat: spec.fraction ? FRACTION_TICKS : undefined }
        });
    }
    const axisFor = (a, positions, order, title, extra2, even) => (even
        ? axisStyle(opts.theme, { title: { text: esc(title) }, tickmode: 'array', tickvals: even.tickvals, ticktext: even.ticktext, zeroline: false, ...extra2 })
        : positions
        ? axisStyle(opts.theme, { title: { text: esc(title) }, ...extra2 })
        : categoryAxis(opts.theme, order.map((l) => labelAt(table.axes[a].levels[l], a)), title, extra2));
    const layout = baseLayout(opts, {
        showlegend: !!top, ...(top ? { legend: { title: { text: esc(opts.inputNames.factor) } } } : {}),
        xaxis: axisFor(xa, xb, xo, opts.inputNames.x, {}, xe),
        yaxis: axisFor(ya, yb, yo, opts.inputNames.y, hist2d ? {} : { autorange: 'reversed' }, ye)
    });
    return withShownOrder({ data: [trace, ...extra], layout }, { x: xo.map((l) => table.axes[xa].levels[l]), y: yo.map((l) => table.axes[ya].levels[l]) });
}

/** `colour` ('#rrggbb') as an rgba() of `alpha`; any other color is kept. */
function withAlpha(colour, alpha) {
    if (!/^#[0-9a-f]{6}$/i.test(colour)) return colour;
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(colour.slice(i, i + 2), 16));
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

/** The opacity of a level's color where its count is highest: below 1, so a level under another still shows. */
const LAYER_ALPHA = 0.9;

/** The top of the layers' scale: the config's Max where it is set, else the highest count. */
function layerMax(opts, peak) {
    const max = opts.options && opts.options.colour ? opts.options.colour.max : undefined;
    return Number.isFinite(max) && max > 0 ? max : peak || 1;
}

/**
 * A 2D histogram with a Color by: one layer of rectangles per level, each from transparent to the level's color, the
 * count as the opacity on one scale for every level (0 to the highest count of any level in any rectangle), so a level
 * with few cells stays faint. A marker names each level in the legend, as a rectangle's most frequent level does.
 */
function layerFigure(config, table, opts) {
    const xa = axisOf(table, 'x');
    const ya = axisOf(table, 'y');
    const sa = axisOf(table, 'split');
    const labelAt = labelFn(labelMapsOf(config, table, opts));
    const [xo, yo] = [xa, ya].map((a) => axisOrder(table, a, null, { reverse: false }));
    const [drawnX, drawnY] = [drawnBins(config, table, 'x', xo), drawnBins(config, table, 'y', yo)];
    const [xb, yb] = [drawnX.values, drawnY.values];
    const at = (xl, yl, s) => xl * table.stride[xa] + yl * table.stride[ya] + s * table.stride[sa];
    let peak = 0;
    for (let r = 0; r < table.count.length; r++) if (table.count[r] > peak) peak = table.count[r];
    const levels = baseOrder(table.axes[sa], table.dims[sa]);
    const colors = levels.map((s) => colorOf(config, table, sa, s, opts));
    const xs = xo.map((l, i) => (xb ? xb.centers[l] : i));
    const ys = yo.map((l, i) => (yb ? yb.centers[l] : i));
    // the first group is drawn last, so it lies on top; the legend (the markers below) lists them in the group list's order
    const layers = levels.map((s, i) => [s, i]).reverse().map(([s, i]) => ({
        type: 'heatmap', x: xs, y: ys, name: esc(labelAt(table.axes[sa].levels[s], sa)), showscale: false, showlegend: false, hoverongaps: false,
        // an empty tile of a level is a real 0 (the transparent end of its scale), so its hover says "0 cells"
        z: yo.map((yl) => xo.map((xl) => table.count[at(xl, yl, s)])),
        hovertext: yo.map((yl) => xo.map((xl) => hoverOf(config, table, opts, at(xl, yl, s), labelAt))), hoverinfo: 'text',
        zmin: 0, zmax: layerMax(opts, peak), colorscale: [[0, withAlpha(colors[i], 0)], [1, withAlpha(colors[i], LAYER_ALPHA)]]
    }));
    const markers = levels.map((s, i) => [s, i]).filter(([s]) => presentLevels(table, sa)[s] === 1).map(([s, i]) => ({
        type: 'scatter', mode: 'markers', x: [null], y: [null], name: esc(labelAt(table.axes[sa].levels[s], sa)), hoverinfo: 'skip',
        marker: { symbol: 'square', size: 10, color: colors[i] }
    }));
    const axisFor = (a, positions, order, title, even) => (even
        ? axisStyle(opts.theme, { title: { text: esc(title) }, tickmode: 'array', tickvals: even.tickvals, ticktext: even.ticktext, zeroline: false })
        : positions
        ? axisStyle(opts.theme, { title: { text: esc(title) } })
        : categoryAxis(opts.theme, order.map((l) => labelAt(table.axes[a].levels[l], a)), title));
    const layout = baseLayout(opts, {
        showlegend: true, legend: { title: { text: esc(opts.inputNames.split) } },
        xaxis: axisFor(xa, xb, xo, opts.inputNames.x, drawnX.even), yaxis: axisFor(ya, yb, yo, opts.inputNames.y, drawnY.even)
    });
    return { data: [...layers, ...markers], layout };
}

// --- the figure and the CSV ------------------------------------------------------------------------------------------

/**
 * The Plotly figure of a count table.
 * @param {Object} config - from normalizeCountPlot
 * @param {Object} table - from countTable, for the inputs of the config's mode
 * @param {Object} opts
 * @param {{labels?: string, horizontal?: boolean, log?: boolean, sort?: string, reverse?: boolean, ring?: boolean,
 *   fade?: boolean, colorscale?: string}} opts.options - the panel's options: printed labels ('none', 'count', 'share'
 *   or 'measure'), orientation, a log count axis, the sort ('height' or the engine's order), reverse, a pie as a ring,
 *   the fade by a level's share, the color map of a numeric color
 * @param {Object} opts.words - the interface text: `count`, `fill`, `hoverCount`, `hoverShare` (strings) and
 *   `share(base, inputNames)`, `measure(stat, source, above)` and `topLevel(factorName)` (functions)
 * @param {Object} opts.inputNames - the title of each input by its name (`x`, `y`, `split`, `factor`)
 * @param {string[]} opts.palette - the color of a plot with no split, its first (the levels are colored by utils/grouping-colours.js)
 * @param {Object} opts.theme - the plot theme's `textColor`, `axisColor`, `gridColor`, `zeroLineColor`, `bgColor`, `notInTableColor`
 * @param {Map[]} [opts.labels] - one Map per table axis, level id to the label shown; defaults to `levelLabelsOf`. The
 *   most frequent level's factor is labelled from the table's `top.info` and the factor's own `labels`
 * @param {string} [opts.measureSource] - the measure's source as the axis names it ("Mrpl15 · logged_counts")
 * @param {Function} [opts.titleOf] - the title of the panel behind a source, for the default labels
 * @returns {{data: Object[], layout: Object}}
 */
// export-unused-ok: C2a draws the plot with it
export function countFigure(config, table, opts) {
    switch (config.mode) {
        case 'bar':
        case 'histogram': return barFigure(config, table, opts);
        case 'hist2d': return axisOf(table, 'split') >= 0 ? layerFigure(config, table, opts) : rectFigure(config, table, opts);
        case 'heatmap': return rectFigure(config, table, opts);
        case 'pie': return ringsFigure(config, table, opts) || pieFigure(config, table, opts);
        default: throw new Error(`The count plot draws ${DRAWN_MODES.join(', ')} here; ${config.mode} has its own drawing.`);
    }
}

/**
 * The rows of the plotted table (CNT-23), headers first: the levels of each input, the count, the share and the measure.
 * The CSV and Show as table are these rows (one column specification).
 * @param {Object} config
 * @param {Object} table
 * @param {{labels?: Map[], inputNames: Object, headers: {count: string, share: string, measure?: string}, titleOf?: Function}} opts
 */
// export-unused-ok: the CSV's rows; Node tests read them (Show as table, their other reader, was dropped in WP-6a)
export function countRows(config, table, opts) {
    return ringsRows(config, table, opts) || tableRows(config, table, {
        labelOf: labelFn(labelMapsOf(config, table, opts)), inputNames: opts.inputNames, headers: opts.headers, shareBase: valueOf(config).base
    });
}

/**
 * The CSV of the plotted table (CNT-23): `countRows` as text.
 * @param {Object} config
 * @param {Object} table
 * @param {Object} opts - as countRows
 */
export function countCsv(config, table, opts) {
    return tableCsv(countRows(config, table, opts));
}
