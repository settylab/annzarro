/**
 * The Cell-Gene Plot's Box and Violin figure (design-next cellgene-box-legend-083 A.4, A.5; slice A2): `boxFigure(model, theme)`
 * returns the Plotly figure `{data, layout, config, outliersNotDrawn}`. Pure, no DOM, so Node tests hold the figure.
 *
 * Plotly's own `box` trace takes one color per trace and its `violin` wants the raw samples, which do not exist at scale. So a
 * box is built from three plain traces whatever the number of boxes: a `bar` for the boxes (`base` is Q1, the length Q3 - Q1,
 * one color per box, the hover text on it), a `scatter` of lines for whiskers, caps and medians (segments separated by nulls) and a
 * `scatter` of markers for the points. A violin is a filled polygon; the polygons of one fill color share one trace
 * (`fill: 'toself'`), with a thin bar for the inner box and a dot at each median (which also carries the hover). It exports as SVG,
 * follows the theme and is deterministic.
 *
 * **The model** (the panel builds it; the items come from utils/box-summary.js `boxesOf` or the server's records):
 * ```
 * { mode: 'box' | 'violin', boxes: 'gene_groups' | 'gene_cells' | 'group_genes', swap?: boolean,
 *   items: [{ label, section?: { index, title }, record, count, unit?: 'groups'|'genes'|'cells', colour?, values?, names? }],
 *   box: { whiskers?: 'tukey'|'range', points?: 'outliers'|'all'|'none', width?: number, opacity?: number, color?: string, inner?: boolean, violinPoints?: 'all' },
 *   valueTitle?: string, plotTitle?: string, groupLegend?: { title, entries: [{label, colour}] },
 *   labels?: boolean            the category axis's tick labels (Plot options' Gene or Group labels), true when absent
 *   sectionTitles?: boolean     the sections' titles over their runs, true when absent
 *   valueRange?: { min?, max? } the value axis's range (Values ▾ Min and Max; absent ends are the data's)
 *   refLine?: number a dashed line across the plot at this value of the value axis (Values ▾); printMedians?: boolean the median of each box as text
 *   (Values ▾); box.mean (Plot options ▸ Boxes): a marker at each box's mean
 *   valueScale?: 'log' a logarithmic value axis (a Box or a Swarm only, and only when every value is above 0: `lowestOf(items)`); anything else is linear
 *   legendLayout?, pixels?: {width, height}, gap?: number }
 * ```
 * `colour` is the box's own color (Group, over genes: its group's); without one the box takes `box.color`. `values` (with `names`)
 * are the box's values, drawn under `points: 'all'`, and in a violin under `violinPoints: 'all'` when they are all there and few enough (`allValuesOf`). The category axis (the genes, or the groups) keeps the order of `items`, with
 * `gap` empty positions between sections; Swap only exchanges the axes.
 */
import { DEFAULT_FONT } from '../../utils/fonts.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { PLOT_PALETTES, MODEBAR_REMOVE } from '../../utils/plot-theme.js';
import { esc, fmt } from '../../utils/scene-3d.js';
import { paletteColours } from '../../utils/palettes.js';
import { asHex } from '../../utils/grouping-colours.js';
import { allValuesOf, capOutliers, densityOf, OUTLIER_CAP } from '../../utils/box-summary.js';
import { jitterOffsets } from '../../utils/swarm-layout.js';
import { boxLegendParts } from './draw.js';
import { swarmTraces } from './draw-swarm.js';
import { methodShort } from '../../utils/signature-options.js';
import { ONE_ROW_WORDS } from '../../utils/vocabulary-one-row.js';

const W = VOCABULARY.cellGene.box;
const W_CSV = W.csv;

const MARGIN = Object.freeze({ l: 10, r: 10, t: 10, b: 10 });
const PLOT_RIGHT = 0.78;
/** The violin's inner box is this share of the violin's width, its median dot this many px. */
const INNER_SHARE = 0.18;
const MEDIAN_PX = 6;
/** The mean marker's size in px. */
const MEAN_PX = 8;
const DEFAULT_WIDTH = 0.7;
const DEFAULT_OPACITY = 0.5;
/** Points of a violin's outline on each side. */
const VIOLIN_POINTS = 64;
/** The most a point is moved sideways by the fixed jitter, as a share of the box width. */
const JITTER_SHARE = 0.5;

/** A fixed number in [-0.5, 0.5) from an index, so a figure is reproducible. */
const jitterOf = (i) => ((i * 0.6180339887498949) % 1) - 0.5;

function rgba(css, opacity) {
    const hex = asHex(css);
    const m = /^#([0-9a-f]{6})$/i.exec(typeof hex === 'string' ? hex : '');
    if (!m) return css;
    const n = parseInt(m[1], 16);
    return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${opacity})`;
}

/** The hover text of one box: every number of design A.4. */
// export-unused-ok: the Node test (cell-gene-box-draw.test.mjs) holds it
export function boxHover(item, drawn, options = {}) {
    const r = item.record;
    const head = esc(item.section && item.section.title && !item.oneRow && !item.scoredBy ? `${item.label} · ${item.section.title}` : item.label);
    if (!r || r.n === 0) return `${head}<br>${W.noValue}`;
    const unit = W.unit[item.unit || 'groups'];
    const holds = W.holds(r.n, item.count === undefined ? r.n + r.nNoValue : item.count, unit);
    const range = options.whiskers === 'range';
    const lines = [head, ...(item.scoredBy ? [ONE_ROW_WORDS.hover(methodShort(item.scoredBy.method), item.scoredBy.layer)] : []), holds];
    lines.push(range ? `${W.max} ${fmt(r.max)}` : `${W.max} ${fmt(r.max)} · ${W.upperWhisker} ${fmt(r.upper)}`);
    lines.push(`${W.q3} ${fmt(r.q3)} · ${W.median} ${fmt(r.median)} · ${W.q1} ${fmt(r.q1)}`);
    lines.push(range ? `${W.min} ${fmt(r.min)}` : `${W.lowerWhisker} ${fmt(r.lower)} · ${W.min} ${fmt(r.min)}`);
    lines.push(`${W.mean} ${fmt(r.mean)}`);
    const beyond = r.nBelow + r.nAbove;
    if (beyond > 0) lines.push(W.outliers(beyond, Math.min(beyond, drawn)));
    if (item.unit === 'cells' && r.nZero > 0) lines.push(W.zeros(String(Number(((100 * r.nZero) / r.n).toFixed(1)))));
    return lines.join('<br>');
}

/** Where each item sits on the category axis: one position each, `gap` more before the first of every section after the first. */
// export-unused-ok: the panel's clicks find the box under a click by these positions
export function boxPositions(items, gap) {
    return positionsOf(items, gap);
}

/** The share of its slot the boxes of a cluster take together: each of `m` boxes in a tick takes `1/m` of it (design 2.4). */
const DODGE_SLOT = 0.8;

/**
 * Where each item sits on the category axis. One position each, `gap` more before the first of every section after the first; or, when items
 * carry a `cluster` (single cells: the boxes of one tick, side by side), one tick per cluster and each item of it `dodge: {k, m}` beside the
 * others: `share[i]` is its width as a share of the one box a tick holds, `ticks` the places and labels of the axis.
 */
function positionsOf(items, gap) {
    const pos = [];
    const share = [];
    const ticks = { at: [], label: [] };
    let at = 0;
    let lastCluster;
    items.forEach((item, i) => {
        const clustered = item.cluster !== undefined;
        const fresh = !clustered || i === 0 || item.cluster !== lastCluster;
        if (i > 0 && gap > 0 && fresh) {
            const before = items[i - 1].section;
            const here = item.section;
            if ((before ? before.index : null) !== (here ? here.index : null)) at += gap;
        }
        if (clustered && !fresh) at -= 1;
        const m = clustered && item.dodge ? item.dodge.m : 1;
        pos.push(m > 1 ? at + ((item.dodge.k + 0.5) / m - 0.5) * DODGE_SLOT : at);
        share.push(1 / m);
        if (fresh) { ticks.at.push(at); ticks.label.push(clustered && item.clusterLabel !== undefined ? item.clusterLabel : item.label); }
        lastCluster = item.cluster;
        at += 1;
    });
    return { pos, extent: at, share, ticks };
}

/** The sections' runs on the axis: title, first and last position. A figure with one untitled section has none. */
function runsOf(items, pos) {
    const runs = [];
    items.forEach((item, i) => {
        const key = item.section ? item.section.index : null;
        const last = runs[runs.length - 1];
        if (last && last.key === key) last.to = pos[i];
        else runs.push({ key, title: item.section && !item.oneRow ? item.section.title || '' : '', from: pos[i], to: pos[i] });      // a one-row section's box is labelled with its name already
    });
    return runs.filter((run) => run.title);         // an untitled block (single genes) has no title above it
}

/** The lowest value of any box (its record's minimum, outliers included), or null with no value: what a log axis needs above 0. */
// export-unused-ok: the panel's Values pop-over gives the reason a log scale is off (options.js)
export function lowestOf(items) {
    let lo = Infinity;
    for (const item of items || []) if (item.record && item.record.n > 0 && item.record.min < lo) lo = item.record.min;
    return Number.isFinite(lo) ? lo : null;
}

/**
 * The cells a swarm draws of the cells it holds, counted over the boxes of one feature (every feature shows the same cells):
 * `{drawn, held, most}`, or null when every swarm is drawn whole.
 */
function sampledOf(items) {
    const first = items.reduce((lowest, item) => (item.feature !== undefined && item.feature < lowest ? item.feature : lowest), Infinity);
    const mine = items.filter((item) => item.values && (item.feature === undefined || item.feature === first));
    const drawn = mine.reduce((sum, item) => sum + item.values.length, 0);
    const held = mine.reduce((sum, item) => sum + (Number(item.count) || 0), 0);
    return held > drawn ? { drawn, held, most: mine.reduce((most, item) => Math.max(most, item.values.length), 0) } : null;
}

/** The finished violin of a record, or null: the outline as `[x offset, value]` pairs around the center, the greatest half width 0.5. */
function violinOf(r) {
    if (!r || r.n === 0) return null;
    const d = r.min === r.max ? null : densityOf(r.hist, r.min, r.max, r.n, r.sd, VIOLIN_POINTS);
    if (!d) return { line: true, value: r.min };
    let top = 0;
    for (const y of d.y) if (y > top) top = y;
    return { x: d.x, half: Array.from(d.y, (y) => (top > 0 ? 0.5 * (y / top) : 0)) };
}

/** Every value of the violins as a dot inside its outline: a fixed sequence by the value's place, times the outline's half width at the value. */
function violinPoints(items, pos, wd, put, th) {
    const along = [];
    const across = [];
    const texts = [];
    items.forEach((item, i) => {
        const v = violinOf(item.record);
        if (!v) return;
        const offsets = jitterOffsets(item.values, wd[i] / 2, v.line ? null : { x: v.x, y: v.half });
        for (let k = 0; k < item.values.length; k++) {
            const value = item.values[k];
            if (!Number.isFinite(value)) continue;
            const name = item.pointName ? item.pointName(k) : item.names && item.names[k];
            along.push(pos[i] + offsets[k]);
            across.push(value);
            texts.push(esc(`${name !== undefined && name !== null ? `${name} · ` : ''}${item.label} · ${fmt(value)}`));
        }
    });
    return { type: 'scatter', mode: 'markers', name: 'points', ...put(along, across), marker: { size: 4, color: th.textColor, opacity: 0.7 },
        hovertext: texts, hoverinfo: 'text', showlegend: false };
}

/**
 * @param {object} model - see the top of this file
 * @param {{bgColor: string, gridColor: string, axisColor: string, textColor: string, fontFamily?: string, fontSize?: number}} [theme]
 * @returns {{data: object[], layout: object, config: object, outliersNotDrawn: number, hidden: string[]}}
 */
// export-unused-ok: slice A3 draws the panel with it
export function boxFigure(model, theme) {
    if (model.mode !== 'box' && model.mode !== 'violin' && model.mode !== 'swarm') throw new Error(`unknown mode ${model.mode}`);
    const th = { ...PLOT_PALETTES.light, ...theme };
    const violin = model.mode === 'violin';
    const swarm = model.mode === 'swarm';
    let swarmInfo = null;
    let valuesNotDrawn = null;
    const swap = !!model.swap;
    const options = model.box || {};
    const width = Number.isFinite(options.width) ? options.width : DEFAULT_WIDTH;
    const opacity = Number.isFinite(options.opacity) ? options.opacity : DEFAULT_OPACITY;
    const whiskers = options.whiskers === 'range' ? 'range' : 'tukey';
    const items = model.items || [];
    // All values needs the values; a box of single cells holds only its record, so the outliers it kept are drawn instead (design A.6)
    const points = options.points === 'none' || (options.points === 'all' && items.every((item) => item.values)) ? options.points : 'outliers';
    const own = options.color || paletteColours('default', 1)[0];
    const { pos, extent, share, ticks } = positionsOf(items, Number.isFinite(model.gap) ? model.gap : 1);
    const wd = share.map((x) => width * x);
    const even = share.every((x) => x === 1);        // no boxes side by side: one width for all, as a figure always had
    const colours = items.map((item) => item.colour || own);
    const records = items.map((item) => item.record);
    const capped = !violin && !swarm && points === 'outliers' ? capOutliers(records, OUTLIER_CAP) : null;
    const hovers = items.map((item, i) => boxHover(item, capped ? capped.points[i].length : 0, { whiskers }));
    const valid = (r) => r && r.n > 0;
    // `along` is the category axis, `across` the value axis: the same arrays go to x and y, or y and x, with Swap
    const put = (along, across) => (swap ? { x: across, y: along } : { x: along, y: across });
    // a log axis (a Box or a Swarm, and only when every value is above 0)
    const lowest = lowestOf(items);
    const log = model.valueScale === 'log' && !violin && lowest !== null && lowest > 0;
    const data = [];

    if (violin) {
        const byColour = new Map();
        items.forEach((item, i) => {
            const v = violinOf(item.record);
            if (!v) return;
            if (!byColour.has(colours[i])) byColour.set(colours[i], { along: [], across: [] });
            const out = byColour.get(colours[i]);
            if (v.line) {
                out.along.push(pos[i] - wd[i] / 2, pos[i] + wd[i] / 2, pos[i] - wd[i] / 2, null);
                out.across.push(v.value, v.value, v.value, null);
                return;
            }
            const n = v.x.length;
            for (let k = 0; k < n; k++) { out.along.push(pos[i] - v.half[k] * wd[i]); out.across.push(v.x[k]); }
            for (let k = n - 1; k >= 0; k--) { out.along.push(pos[i] + v.half[k] * wd[i]); out.across.push(v.x[k]); }
            out.along.push(pos[i] - v.half[0] * wd[i], null);
            out.across.push(v.x[0], null);
        });
        for (const [colour, o] of byColour) {
            data.push({ type: 'scatter', mode: 'lines', name: 'violins', ...put(o.along, o.across), fill: 'toself', fillcolor: rgba(colour, opacity),
                line: { color: th.axisColor, width: 1 }, hoverinfo: 'skip', showlegend: false });
        }
        if (options.violinPoints === 'all') {
            valuesNotDrawn = allValuesOf(items);
            if (valuesNotDrawn.ok) { valuesNotDrawn = null; data.push(violinPoints(items, pos, wd, put, th)); }
        }
        if (options.inner !== false) {
            const ok = items.map((_, i) => valid(records[i]));
            data.push({ type: 'bar', name: 'inner box', orientation: swap ? 'h' : 'v', ...put(pos.filter((_, i) => ok[i]), records.filter((_, i) => ok[i]).map((r) => r.q3 - r.q1)),
                base: records.filter((_, i) => ok[i]).map((r) => r.q1), width: even ? width * INNER_SHARE : wd.filter((_, i) => ok[i]).map((w) => w * INNER_SHARE), marker: { color: th.textColor, opacity: 1 }, hoverinfo: 'skip', showlegend: false });
        } else {
            data.push({ type: 'bar', name: 'inner box', orientation: swap ? 'h' : 'v', x: [], y: [], hoverinfo: 'skip', showlegend: false });
        }
        const at = items.map((_, i) => i).filter((i) => valid(records[i]));
        data.push({ type: 'scatter', mode: 'markers', name: 'medians', ...put(at.map((i) => pos[i]), at.map((i) => records[i].median)),
            marker: { size: MEDIAN_PX, color: options.inner === false ? 'rgba(0,0,0,0)' : th.bgColor, line: { color: options.inner === false ? 'rgba(0,0,0,0)' : th.textColor, width: 1 } },
            hovertext: at.map((i) => hovers[i]), hoverinfo: 'text', showlegend: false });
    } else if (swarm) {
        const made = swarmTraces({ items, pos, widths: wd, options, theme: th, swap, log, pixels: model.pixels, extent, right: model.groupLegend && model.groupLegend.entries && model.groupLegend.entries.length ? PLOT_RIGHT : 1, hovers, own, maxPoints: model.maxSwarmPoints });
        data.push(...made.data);
        swarmInfo = made.jittered;
    } else {
        const at = items.map((_, i) => i).filter((i) => valid(records[i]));
        data.push({ type: 'bar', name: 'boxes', orientation: swap ? 'h' : 'v', ...put(at.map((i) => pos[i]), at.map((i) => records[i].q3 - records[i].q1)),
            base: at.map((i) => records[i].q1), width: even ? width : at.map((i) => wd[i]), marker: { color: at.map((i) => colours[i]), opacity, line: { color: th.axisColor, width: 1 } },
            hovertext: at.map((i) => hovers[i]), hoverinfo: 'text', showlegend: false });
        // whiskers, caps and medians: one segment list, nulls between
        const along = [];
        const across = [];
        const seg = (a1, v1, a2, v2) => { along.push(a1, a2, null); across.push(v1, v2, null); };
        for (const i of at) {
            const r = records[i];
            const p = pos[i];
            const cap = wd[i] / 4;
            if (whiskers === 'tukey' || r.lower < r.q1) seg(p, r.lower, p, r.q1);
            if (whiskers === 'tukey' || r.upper > r.q3) seg(p, r.q3, p, r.upper);
            seg(p - cap, r.lower, p + cap, r.lower);
            seg(p - cap, r.upper, p + cap, r.upper);
            seg(p - wd[i] / 2, r.median, p + wd[i] / 2, r.median);
        }
        data.push({ type: 'scatter', mode: 'lines', name: 'whiskers', ...put(along, across), line: { color: th.textColor, width: 1.5 }, hoverinfo: 'skip', showlegend: false });
        // the points: the outliers the records kept (capped), or every value, or none
        const pAlong = [];
        const pAcross = [];
        const texts = [];
        if (points === 'outliers') {
            capped.points.forEach((list, i) => {
                list.forEach((v) => {
                    pAlong.push(pos[i]);
                    pAcross.push(v);
                    texts.push(esc(`${items[i].label} · ${fmt(v)}`));
                });
            });
        } else if (points === 'all') {
            items.forEach((item, i) => {
                const values = item.values;
                if (!values) return;
                for (let k = 0; k < values.length; k++) {
                    if (!Number.isFinite(values[k])) continue;
                    pAlong.push(pos[i] + jitterOf(k) * wd[i] * JITTER_SHARE);
                    pAcross.push(values[k]);
                    texts.push(esc(`${item.names && item.names[k] !== undefined ? item.names[k] : item.label} · ${fmt(values[k])}`));
                }
            });
        }
        data.push({ type: 'scatter', mode: 'markers', name: 'points', ...put(pAlong, pAcross), marker: { size: 4, color: th.textColor, opacity: 0.7 },
            hovertext: texts, hoverinfo: 'text', showlegend: false });
    }

    // a marker at each box's mean, and the median as text (both only when asked: the figure of a plot that asks for neither is what it was)
    {
        const drawn = items.map((_, i) => i).filter((i) => valid(records[i]));
        if (options.mean === true && drawn.length) {
            data.push({ type: 'scatter', mode: 'markers', name: 'means', ...put(drawn.map((i) => pos[i]), drawn.map((i) => records[i].mean)),
                marker: { size: MEAN_PX, symbol: 'diamond', color: th.bgColor, line: { color: th.textColor, width: 1.5 } }, hoverinfo: 'skip', showlegend: false });
        }
        if (model.printMedians === true && drawn.length) {
            // beside the box (Swap off: to its right; on: above it), clear of the median's own line
            const side = pos.map((p, i) => p + (swap ? -1 : 1) * wd[i] / 2);
            data.push({ type: 'scatter', mode: 'text', name: 'median labels', ...put(drawn.map((i) => side[i]), drawn.map((i) => records[i].median)),
                text: drawn.map((i) => fmt(records[i].median)), textposition: swap ? 'top center' : 'middle right',
                textfont: { color: th.textColor, size: 11 }, hoverinfo: 'skip', showlegend: false, cliponaxis: false });
        }
    }

    // the axes
    const legend = model.groupLegend && model.groupLegend.entries && model.groupLegend.entries.length ? model.groupLegend : null;
    const right = legend ? PLOT_RIGHT : 1;
    const category = {
        tickvals: ticks.at, ticktext: ticks.label.map((l) => esc(l)), range: [-0.5, extent - 0.5], zeroline: false, showgrid: false,
        automargin: true, linecolor: th.axisColor, tickcolor: th.axisColor, fixedrange: false, showticklabels: model.labels !== false
    };
    const value = {
        title: { text: esc(model.valueTitle || W.valueTitle) }, zeroline: false, gridcolor: th.gridColor, linecolor: th.axisColor, tickcolor: th.axisColor, automargin: true
    };
    // Values ▾ Min and Max set the axis; a value outside is clipped by it, not removed from its box (an end left out is the data's)
    const fixed = model.valueRange || {};
    if (log) value.type = 'log';
    if (Number.isFinite(fixed.min) || Number.isFinite(fixed.max)) {
        let lo = Infinity;
        let hi = -Infinity;
        for (const r of records) if (r && r.n > 0) { lo = Math.min(lo, r.min); hi = Math.max(hi, r.max); }
        // a log axis cannot start at or below 0: its Min is the data's then
        const a = Number.isFinite(fixed.min) && (!log || fixed.min > 0) ? fixed.min : lo;
        const b = Number.isFinite(fixed.max) && (!log || fixed.max > 0) ? fixed.max : hi;
        if (Number.isFinite(a) && Number.isFinite(b)) { value.range = log ? [Math.log10(a), Math.log10(b)] : [a, b]; value.autorange = false; }
    }
    const layout = {
        paper_bgcolor: th.bgColor, plot_bgcolor: th.bgColor, showlegend: false, hovermode: 'closest', barmode: 'overlay',
        font: { family: th.fontFamily || DEFAULT_FONT, size: th.fontSize || 12, color: th.textColor }, margin: { ...MARGIN }, annotations: [],
        ...(swap
            ? { xaxis: { ...value, domain: [0, right] }, yaxis: { ...category, range: [extent - 0.5, -0.5], domain: [0, 1] } }
            : { xaxis: { ...category, domain: [0, right] }, yaxis: { ...value, domain: [0, 1] } })
    };
    // a reference line at a value of the value axis (not at or below 0 on a log axis, which has none)
    if (Number.isFinite(model.refLine) && (!log || model.refLine > 0)) {
        const at = model.refLine;
        layout.shapes = [{ type: 'line', name: 'reference line', layer: 'above', line: { color: th.textColor, width: 1, dash: 'dash' }, opacity: 0.7,
            ...(swap ? { xref: 'x', yref: 'paper', x0: at, x1: at, y0: 0, y1: 1 } : { xref: 'paper', yref: 'y', x0: 0, x1: 1, y0: at, y1: at }) }];
    }
    if (model.plotTitle) layout.title = { text: esc(model.plotTitle), font: { color: th.textColor } };
    const runs = model.sectionTitles === false ? [] : runsOf(items, pos);
    // room above the plot for the sections' titles (Swap off)
    if (runs.length && !swap) layout.margin = { ...MARGIN, t: MARGIN.t + 16 };
    for (const run of runs) {
        const mid = (run.from + run.to) / 2;
        layout.annotations.push(swap
            ? { name: 'section title', xref: 'paper', yref: 'y', x: right, y: mid, xanchor: 'left', yanchor: 'middle', showarrow: false, text: `<b>${esc(run.title)}</b>`, textangle: -90, font: { color: th.textColor } }
            : { name: 'section title', xref: 'x', yref: 'paper', x: mid, y: 1, xanchor: 'center', yanchor: 'bottom', showarrow: false, text: `<b>${esc(run.title)}</b>`, font: { color: th.textColor } });
    }
    if (legend) {
        const parts = boxLegendParts(model, legend, th);
        data.push(parts.trace);
        Object.assign(layout, parts.axes);
        layout.annotations.push(parts.title);
    }
    const config = { responsive: true, displaylogo: false, modeBarButtonsToRemove: [...MODEBAR_REMOVE] };
    return { data, layout, config, outliersNotDrawn: capped ? capped.notDrawn : 0, hidden: [], ...(valuesNotDrawn ? { valuesNotDrawn } : {}), ...(swarm ? { swarm: swarmInfo, swarmTotal: items.length, swarmNoValues: items.length > 0 && items.every((item) => !item.values), sampled: sampledOf(items) } : {}) };
}

/**
 * The CSV of the boxes drawn (Plot options ▸ Export ▸ Download CSV): one line per box, `section, box, values, no value, min, lower whisker,
 * q1, median, q3, upper whisker, max, mean, sd, outliers`, in the order on screen. An empty box has its counts and no numbers.
 * @param {{label: string, section?: {title?: string}|null, record: Object}[]} items
 * @param {boolean} [withPoints] - a Swarm: the number of cells each swarm draws, as a last column
 * @returns {string}
 */
// export-unused-ok: Plot options' Download CSV calls it (panels/cell-gene/options.js) and the Node test holds it
export function boxCsv(items, withPoints = false) {
    const cell = (v) => {
        if (typeof v === 'number') return Number.isFinite(v) ? String(v) : '';
        const text = String(v === undefined || v === null ? '' : v);
        return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
    };
    // columns appended after the others when the boxes are of single cells in groups (`group`) or carry a sample (`points drawn`): the first fourteen keep their place
    const withGroup = items.some((item) => item.groupName !== undefined);
    const lines = [[...W_CSV.header, ...(withGroup ? ['group'] : []), ...(withPoints ? ['points drawn'] : [])].join(',')];
    for (const item of items) {
        const r = item.record;
        lines.push([item.section && item.section.title ? item.section.title : '', item.scoredBy ? ONE_ROW_WORDS.csv(item.label, methodShort(item.scoredBy.method)) : item.label, r.n, r.nNoValue, r.min, r.lower, r.q1, r.median, r.q3, r.upper,
            r.max, r.mean, r.sd, r.nBelow + r.nAbove, ...(withGroup ? [item.groupName] : []), ...(withPoints ? [item.values ? item.values.length : ''] : [])].map(cell).join(','));
    }
    return `${lines.join('\n')}\n`;
}
