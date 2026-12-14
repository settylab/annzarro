/**
 * What a pie draws (CNT-20): the Plotly figure of a one-input count table as a pie, with its numbers and names as
 * annotations on hidden axes (see PIE_LABEL_RADIUS). Split out of draw.js to make room (and, with draw-shared.js, to
 * avoid an import cycle).
 */
import { axisOrder, binSpacingOf } from '../../utils/count-plot-model.js';
import { parseLevelId, RESERVED } from '../../utils/level-id.js';
import { asHex } from '../../utils/grouping-colours.js';
import { ringsOf } from '../../utils/factor-hierarchy.js';
import { scaleKeys, scaleColours } from './colour.js';
import { mergedSlices, runLabel, runHover } from './pie-merge.js';
import {
    esc, axisOf, labelSpec, textOf, hoverOf, labelMapsOf, labelFn, colorOf, binPositions, baseLayout, num, frac, attach
} from './draw-shared.js';

/**
 * Where a pie's numbers sit (operator, 0.8.0): every slice's at one radius, the middle of a ring's band, and the same
 * fraction of the radius in a full pie, so Ring moves no number. Plotly's own inside text picks a place per slice (the
 * largest slice's moved with Ring), so each number is an annotation, centred on a point of hidden axes of one scale
 * from -1 to 1 (scaleanchor), squeezed to a square in the middle of the plot area as the pie is, so 1 is the pie's
 * radius: at its slice's middle angle, clockwise from 12 o'clock as the pie draws. Annotations are drawn over the pie
 * and follow a resize and an export as the axes do. An empty, hidden scatter trace makes the axes.
 */
const PIE_HOLE = 0.5;
const PIE_LABEL_RADIUS = (1 + PIE_HOLE) / 2;
/** A slice under this share of the whole shows its number in its hover only: it would not fit inside the slice. */
const PIE_LABEL_MIN_SHARE = 0.03;

/** Dark text on a light slice, light on a dark one (relative luminance of the slice's colour). */
export function textOn(colour) {
    const hex = asHex(colour);
    if (!hex) return '#000000';
    const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2] > 0.4 ? '#000000' : '#ffffff';
}

/**
 * The hidden axes the labels sit on: one scale from -1 to 1, squeezed to a square (scaleanchor) as the pie is, so 1 is the pie's radius.
 * @returns {{xaxis: Object, yaxis: Object}}
 */
export function pieAxes() {
    const axis = { visible: false, range: [-1, 1], fixedrange: true, constrain: 'domain' };
    return { xaxis: { ...axis }, yaxis: { ...axis, scaleanchor: 'x', scaleratio: 1 } };
}

/** The empty, hidden scatter trace that makes the label axes (with a colour bar's marker, when a pie has one). */
export const pieLayer = () => ({ type: 'scatter', mode: 'markers', x: [], y: [], hoverinfo: 'skip', showlegend: false, meta: { pieAxes: true } });

/** One label: centred on the point at `radius` (a fraction of the pie's) and `theta` degrees clockwise from 12 o'clock. */
export function pieNote(radius, theta, text, color) {
    const rad = (theta * Math.PI) / 180;
    return { x: radius * Math.sin(rad), y: radius * Math.cos(rad), xref: 'x', yref: 'y', text, showarrow: false, xanchor: 'center', yanchor: 'middle',
        font: { color }, captureevents: false, name: 'pie-label' };
}

/** A name longer than this is cut on its slice (the hover has all of it). */
const PIE_NAME_MAX = 18;
export const sliceName = (name) => (name.length > PIE_NAME_MAX ? `${name.slice(0, PIE_NAME_MAX - 1)}…` : name);

/**
 * What colours a pie's slices when they are bins of a number: each bin's value (its centre, or its order when the config
 * draws the bins evenly or an open end bin has no centre), one per level of the axis. Null when the slices are not bins
 * (categories, a grouping): they keep their level palette.
 * @returns {{values: Array<number|null>, byOrder: boolean, ranks: number[]}|null} `ranks` are the bin levels' indexes in order
 */
function sliceBins(config, table, a) {
    const { levels } = table.axes[a];
    const kinds = levels.map((id) => (id === RESERVED.zero ? 'zero' : (parseLevelId(id) || {}).kind));
    if (!kinds.includes('bin') || kinds.some((k) => k !== 'bin' && k !== 'zero' && k !== 'reserved')) return null;
    const places = binPositions(table, a, { lenient: true });
    const byOrder = binSpacingOf(config, 'x') === 'even' || !places;
    let rank = 0;
    const ranks = [];
    const values = levels.map((id, i) => {
        if (kinds[i] === 'reserved') return null;
        ranks.push(i);
        return byOrder ? rank++ : places.centers[i];
    });
    return { values, byOrder, ranks };
}

export function pieFigure(config, table, opts) {
    const a = axisOf(table, 'x');
    const maps = labelMapsOf(config, table, opts);
    const labelAt = labelFn(maps);
    const { sort, reverse, ring, names } = opts.options;
    const levels = table.axes[a].levels;
    // Hole size (Plot Options): the hole's share of the radius; the numbers sit at the middle of the ring, 0.75 of the radius in a full pie
    const holeSize = ringsOf(config).holeSize;
    const labelRadius = ring ? (1 + holeSize) / 2 : PIE_LABEL_RADIUS;
    // the slices: one level each, or a run of thin bins together (pie-merge.js), then Sort by height and Reverse on top
    const merging = mergedSlices(config, table, a);
    const total = levels.reduce((sum, _, l) => sum + (Number.isFinite(table.count[l]) ? table.count[l] : 0), 0);
    let items;
    if (merging) {
        items = merging.items.map((it) => ({ ...it, first: it.ls[0] }));
        if (sort) items.sort((x, y) => y.n - x.n || x.first - y.first);
        if (reverse) items.reverse();
    } else {
        items = axisOrder(table, a, table.count, { sort, reverse }).map((l) => ({ ls: [l], n: table.count[l], first: l }));
    }
    const single = (it) => it.ls.length === 1;
    const nameOf = (it) => (single(it) ? labelAt(levels[it.first], a) : runLabel(table, a, it.ls, opts.inputNames.x, labelAt));
    // bins of a number take a continuous colour by their value unless the level palette is kept (a continuum reads as one)
    const bins = opts.options.pieColour === 'levels' ? null : sliceBins(config, table, a);
    // a run's value is the middle of its bins' values (their orders, when the bins are drawn evenly)
    const valueOfItem = bins ? (it) => { const v = it.ls.map((l) => bins.values[l]).filter((x) => x !== null); return v.length ? v.reduce((x, y) => x + y, 0) / v.length : null; } : null;
    const itemValues = bins ? items.map(valueOfItem) : null;
    const scaled = bins ? scaleColours(itemValues, opts.options, opts.theme.notInTableColor) : null;
    const colors = items.map((it, k) => (scaled ? scaled.colours[k] : colorOf(config, table, a, it.first, opts)));
    const values = items.map((it) => it.n);
    const labels = items.map((it) => esc(nameOf(it)));
    const hover = items.map((it) => (single(it) ? hoverOf(config, table, opts, it.first, labelAt)
        : runHover(esc(nameOf(it)), { bins: it.ls.length }, num(it.n), frac(total > 0 ? it.n / total : 0), opts.words)));
    const trace = {
        // the trace is named (the input's title): a trace with no name is hidden from the legend (utils/legend-entries.js), and with it a pie's
        type: 'pie', name: esc(opts.inputNames.x || 'Slices'), sort: false, direction: 'clockwise', rotation: 0, hole: ring ? holeSize : 0,
        labels, values,
        marker: { colors },
        hovertext: hover, hoverinfo: 'text', textinfo: 'none'
    };
    const data = [trace];
    const spec = labelSpec(config, table, opts);
    // the colour bar says a continuous colour; the legend lists a level palette's
    const layout = baseLayout(opts, { showlegend: !bins, legend: { title: { text: esc(opts.inputNames.x) } } });
    const printed = (spec || names) && total > 0;
    if (printed || bins) {
        // the layer's axes (an empty, hidden scatter makes them); with a continuous colour it also carries the colour bar
        const layer = pieLayer();
        if (bins) {
            const finite = itemValues.filter((v) => v !== null);
            const title = bins.byOrder ? opts.words.slices.barOrder(opts.inputNames.x) : opts.words.slices.barCentre(opts.inputNames.x);
            const bar = { title: { text: esc(title) } };
            if (bins.byOrder) {
                // an order's numbers mean nothing: the bar's ticks name the bins, a few of them
                const step = Math.max(1, Math.ceil(finite.length / 6));
                const ticks = bins.ranks.map((l, k) => ({ at: k, text: labelAt(levels[l], a) })).filter((t) => t.at % step === 0);
                bar.tickvals = ticks.map((t) => t.at);
                bar.ticktext = ticks.map((t) => esc(t.text));
            }
            Object.assign(layer, {
                x: itemValues.map(() => null), y: itemValues.map(() => null),
                marker: { color: itemValues, colorscale: scaleKeys(opts.options, 'marker').colorscale, ...(opts.options.colour.reverse ? { reversescale: true } : {}),
                    cmin: scaled.lo, cmax: scaled.hi, showscale: true, colorbar: bar }
            });
        }
        data.push(layer);
        Object.assign(layout, pieAxes());
        const shown = [];
        if (printed) {
            // each slice's middle angle, clockwise from 12 o'clock as the pie draws it; the name above the number, one text
            let before = 0;
            items.forEach((it, k) => {
                const v = Number.isFinite(values[k]) ? values[k] : 0;
                const number = single(it) ? textOf(spec, it.first) : (spec ? num(it.n) : '');
                const text = v / total >= PIE_LABEL_MIN_SHARE ? [names ? esc(sliceName(nameOf(it))) : '', number].filter(Boolean).join('<br>') : '';
                if (text) shown.push({ theta: ((before + v / 2) / total) * 360, text, color: textOn(colors[k]) });
                before += v;
            });
        }
        layout.annotations = shown.map((p) => pieNote(labelRadius, p.theta, p.text, p.color));
    }
    // the colour each level is drawn in (a run's levels share its slice's): what the lists beside the plot show as swatches
    const levelColours = { x: new Map(items.flatMap((it, k) => it.ls.map((l) => [levels[l], colors[k]]))) };
    // and the name a run of thin bins is drawn under (its whole range), for the levels it holds
    const levelNames = { x: new Map(items.filter((it) => !single(it)).flatMap((it) => it.ls.map((l) => [levels[l], nameOf(it)]))) };
    return attach({ data, layout }, { levelColours, levelNames, mergedBins: merging ? merging.merged : 0 });
}
