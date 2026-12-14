/**
 * The pie of several rings (Cell Count Plot): a grouping on Slices drawn as one `pie` trace per factor, nested by their `domain` and
 * `hole` (Plotly's pie has no ring widths of its own; the bundle has no sunburst). Each ring's slices are the nodes of the factor
 * hierarchy (utils/factor-hierarchy.js), their labels the nodes' path keys (Plotly sums slices that share a label, and "treated"
 * occurs under every parent), the colours the factor's own. Numbers and names are annotations on the label axes as the single pie's
 * are, at the middle of each ring's band. The legend is the figure's own: named marker traces, a section per ring.
 *
 * A pure function of the config, the table and the options, as draw.js is. Not drawn (null) unless the config asks for rings and
 * the grouping on Slices has two factors or more: the pie is then the single pie of draw-pie.js.
 */
import { shareValues, measureValues } from '../../utils/count-plot-model.js';
import { keyOf, legendOf } from '../../utils/grouping-factors.js';
import { factorHierarchy, ringRadii, ringsOf, pathOf } from '../../utils/factor-hierarchy.js';
import { RING_WORDS } from '../../utils/vocabulary-rings.js';
import { esc, num, frac, measureShow, axisOf, labelSpec, textOf, labelMapsOf, labelFn, colorOf, baseLayout } from './draw-shared.js';
import { textOn, sliceName, pieAxes, pieLayer, pieNote } from './draw-pie.js';

const MOMENTS = 5;
/** A node prints its numbers and names when its arc, at the radius they sit on, is this long (the single pie's 3% at 0.75 of the radius). */
const PIE_LABEL_MIN_ARC = 0.03 * 0.75;
/** A band thinner than this (a fraction of the radius) takes one line of text, not two. */
const RING_TWO_LINES_MIN_BAND = 0.16;
/** The line between slices and between rings. */
const RING_LINE_PX = 1;
/**
 * What a name may take: text is measured in radii at the pie's radius in px, which the panel's plot size gives (`opts.size`; the legend
 * and the margins taken off), a reference radius (a 400 px panel's) without it, and a character is 6.6 px wide. A name is cut to the room its slice has (a rotated box: the ring's band by the arc, seen
 * horizontally, as the text is), down to MIN_NAME_CHARS, else left to the hover; and never reaches past the plot area (radius 1).
 */
const REFERENCE_RADIUS_PX = 180;
/** The pie's radius in px, from the plot's size: the legend beside it and the margins are taken off. */
function radiusPx(size) {
    if (!Array.isArray(size) || !(size[0] > 0) || !(size[1] > 0)) return REFERENCE_RADIUS_PX;
    return Math.max(60, Math.min(size[0] - Math.min(220, 0.4 * size[0]) - 80, size[1] - 80) / 2);
}
const MIN_NAME_CHARS = 4;
const NO_MARK = 'rgba(0,0,0,0)';

/** A ring as the one-axis table the numbers read (`shareValues`, `measureValues`). */
function ringTable(table, nodes) {
    const rows = nodes.length;
    const moments = nodes.some((n) => n.moments) ? new Float64Array(rows * MOMENTS) : null;
    if (moments) nodes.forEach((n, i) => { if (n.moments) moments.set(n.moments, i * MOMENTS); });
    return { rows, axes: [], dims: [], stride: [], count: Float64Array.from(nodes, (n) => n.n), moments, total: table.total, pooled: table.pooled,
        shares: new Map(), measures: new Map() };
}

/**
 * What the figure and the CSV share: the hierarchy, the radii, each node's label and colour. Null when the plot draws no rings.
 * @returns {?{a: number, views: Object[], h: Object, radii: number[][], path: number[], depth: number, repeats: boolean, labelOf: Function,
 *   colourOf: Function, tables: Object[]}}
 */
function ringsModel(config, table, opts) {
    const R = ringsOf(config);
    const a = axisOf(table, 'x');
    const axis = a >= 0 ? table.axes[a] : null;
    const views = axis && axis.info ? axis.info.factors : null;
    if (!R.on || !Array.isArray(views) || views.length < 2) return null;
    const { path } = pathOf(R.factors, views);
    const leaves = axis.levels.map((id, r) => ({ id, key: keyOf(id), n: table.count[r], ...(table.moments ? { moments: table.moments.subarray(r * MOMENTS, (r + 1) * MOMENTS) } : {}) }));
    const order = Array.isArray(axis.info.order) ? axis.info.order : axis.levels;
    const h = factorHierarchy({ leaves, views, path, sort: opts.options.sort, reverse: opts.options.reverse, groups: R.groups ? { order } : null });
    const depth = h.rings.length;
    const radii = ringRadii(depth, { hole: !!opts.options.ring, holeSize: R.holeSize, ratio: R.ratio, gap: R.groups ? R.gap : 0 });
    const labelAt = labelFn(labelMapsOf(config, table, opts));
    const grey = opts.theme.notInTableColor;
    const labelOf = (k, node) => {
        if (node.kind === 'collected') return RING_WORDS.other(node.levels);
        if (node.kind === 'level') return h.rings[k].view.labelOf(node.id);
        return labelAt(node.id, a);
    };
    const colourOf = (k, node) => {
        if (node.kind === 'level') return h.rings[k].view.colourOf(node.id) || grey;
        if (node.kind === 'collected') return grey;
        return colorOf(config, table, a, node.leaves[0], opts);
    };
    return { a, views, h, radii, path, depth, repeats: path.length === views.length, labelOf, colourOf, tables: h.rings.map((ring) => ringTable(table, ring.nodes)), R };
}

/** The node's ancestors, from ring 0 to itself: `[ring, node]` pairs. */
function chain(m, k, node) {
    const out = [];
    let at = node;
    for (let j = k; j >= 0 && at; j--) {
        out.unshift([j, at]);
        at = j > 0 ? m.h.rings[j - 1].nodes[at.parent] : null;
    }
    return out;
}

function hoverOf(config, table, opts, m, k, node, i) {
    const { words, inputNames } = opts;
    const lines = [];
    if (node.kind === 'whole') {
        lines.push(esc(m.labelOf(k, node)));
    } else if (node.kind === 'group') {
        lines.push(`${esc(inputNames.x)}: ${esc(m.labelOf(k, node))}`);
        const key = keyOf(node.id);
        m.views.forEach((v) => { if (key && key[v.index] !== undefined) lines.push(`${esc(v.title)}: ${esc(v.labelOf(key[v.index]))}`); });
    } else {
        for (const [j, at] of chain(m, k, node)) lines.push(`${esc(m.h.rings[j].view.title)}: ${esc(m.labelOf(j, at))}`);
    }
    const rt = m.tables[k];
    lines.push(`${esc(words.hoverCount)}: ${num(node.n)}`);
    const share = shareValues(rt, 'all')[i];
    if (Number.isFinite(share)) lines.push(`${esc(words.hoverShare)}: ${frac(share)}`);
    const parent = k > 0 && node.kind !== 'whole' ? m.h.rings[k - 1].nodes[node.parent] : null;
    if (parent && !(node.kind === 'group' && parent.n === node.n)) lines.push(`${esc(RING_WORDS.shareOf(words.hoverShare, m.labelOf(k - 1, parent)))}: ${frac(node.n / parent.n)}`);
    const measure = config.measure ? measureValues(rt, config.measure.stat) : null;
    if (measure && Number.isFinite(measure[i])) {
        lines.push(`${esc(words.measure(config.measure.stat, opts.measureSource, config.measure.above))}: ${measureShow(config.measure.stat)(measure[i])}`);
    }
    return lines.join('<br>');
}

/** One named marker, the device the heatmap's most frequent level uses for its legend. */
const entry = (name, group, colour) => ({ type: 'scatter', mode: 'markers', x: [null], y: [null], name, legendgroup: group, showlegend: true,
    hoverinfo: 'skip', marker: { symbol: 'square', size: 12, color: colour } });

/** The legend's entries: a section per ring (a bold heading, then the levels some node has), the groups ring's last. */
function legendEntries(m, opts, table) {
    const out = [];
    const last = m.depth - 1;
    const first = m.R.legend ? 0 : last;
    for (let k = first; k <= last; k++) {
        const ring = m.h.rings[k];
        if (m.R.legend) out.push(entry(`<b>${esc(ring.view ? ring.view.title : opts.inputNames.x)}</b>`, `az-ring:${k}:heading`, NO_MARK));
        if (ring.view) {
            // the levels some node has, in the factor's order, each with its label and colour
            const keys = ring.nodes.filter((n) => n.kind === 'level').map((n) => { const key = []; key[ring.view.index] = n.id; return key; });
            for (const e of legendOf(ring.view, keys, opts.theme.notInTableColor, { ordered: true })) out.push(entry(esc(e.label), `az-ring:${k}:${e.id}`, e.colour));
        } else {
            const order = Array.isArray(table.axes[m.a].info.order) ? table.axes[m.a].info.order : [];
            const rank = new Map(order.map((id, i) => [id, i]));
            const groups = ring.nodes.filter((n) => n.kind === 'group').sort((x, y) => (rank.has(x.id) ? rank.get(x.id) : Infinity) - (rank.has(y.id) ? rank.get(y.id) : Infinity));
            for (const node of groups) out.push(entry(esc(m.labelOf(k, node)), `az-ring:${k}:${node.id}`, m.colourOf(k, node)));
        }
    }
    return out;
}

/** The figure of rings, or null when the plot draws none. */
export function ringsFigure(config, table, opts) {
    const m = ringsModel(config, table, opts);
    if (!m) return null;
    const { h, radii, depth } = m;
    const names = !!opts.options.names;
    const data = h.rings.map((ring, k) => {
        const [inner, outer] = radii[k];
        const rt = m.tables[k];
        return {
            type: 'pie', name: esc(ring.view ? ring.view.title : opts.inputNames.x), sort: false, direction: 'clockwise', rotation: 0,
            hole: outer > 0 ? inner / outer : 0, domain: { x: [0.5 - outer / 2, 0.5 + outer / 2], y: [0.5 - outer / 2, 0.5 + outer / 2] },
            labels: ring.nodes.map((n) => n.key), values: Array.from(rt.count), showlegend: false,
            marker: { colors: ring.nodes.map((n) => m.colourOf(k, n)), line: { color: opts.theme.bgColor, width: RING_LINE_PX } },
            hovertext: ring.nodes.map((n, i) => hoverOf(config, table, opts, m, k, n, i)), hoverinfo: 'text', textinfo: 'none'
        };
    });
    data.push(pieLayer());
    data.push(...legendEntries(m, opts, table));
    const layout = baseLayout(opts, { showlegend: true, legend: { title: { text: '' }, itemclick: false, itemdoubleclick: false }, ...pieAxes() });
    const notes = [];
    const CHAR = 6.6 / radiusPx(opts.size);
    const LINE = 15 / radiusPx(opts.size);
    h.rings.forEach((ring, k) => {
        const [inner, outer] = radii[k];
        const at = inner === 0 ? outer * 0.75 : (inner + outer) / 2;
        const thin = outer - inner < RING_TWO_LINES_MIN_BAND;
        const spec = labelSpec(config, m.tables[k], opts);
        ring.nodes.forEach((node, i) => {
            // a sector that runs through the rings names itself once, on the outermost
            if ((node.kind === 'whole' || node.kind === 'collected') && k !== depth - 1) return;
            if (!(h.total > 0) || (node.n / h.total) * at < PIE_LABEL_MIN_ARC) return;
            // the groups ring that repeats the ring inside it prints the name only: the number is the same number twice
            let number = node.kind === 'group' && m.repeats ? '' : textOf(spec, i);
            let name = names ? sliceName(m.labelOf(k, node)) : '';
            // the room of the slice at its label, seen horizontally and vertically, and the room left in the plot to its side
            const theta = ((node.from + node.to) / 2) * 360;
            const turn = (theta * Math.PI) / 180;
            const band = outer - inner;
            const arc = 2 * at * Math.sin(Math.PI * (node.n / h.total));
            const wide = Math.min(band * Math.abs(Math.sin(turn)) + arc * Math.abs(Math.cos(turn)), 2 * (1 - Math.abs(at * Math.sin(turn))));
            const tall = band * Math.abs(Math.cos(turn)) + arc * Math.abs(Math.sin(turn));
            const chars = Math.floor(wide / CHAR);
            if (name.length > chars) name = chars >= MIN_NAME_CHARS ? `${name.slice(0, chars - 1)}…` : '';
            if (number.length > chars) number = '';
            let lines = [name, number].filter(Boolean);
            if (lines.length > 1 && (thin || tall < lines.length * LINE)) lines = [lines[0]];
            if (lines.length === 1 && tall < LINE) lines = [];
            if (lines.length) notes.push(pieNote(at, theta, lines.map(esc).join('<br>'), textOn(m.colourOf(k, node))));
        });
    });
    layout.annotations = notes;
    return { data, layout };
}

/**
 * The rows of the plotted table in rings (CNT-23): one per node of the outermost ring, a column per ring headed by its factor's title
 * (the groups ring's by the grouping's), then the cells, the fraction and the statistic. A collected node or a sector has its name in
 * the first column it exists in. Null when the plot draws no rings.
 */
export function ringsRows(config, table, opts) {
    const m = ringsModel(config, table, opts);
    if (!m) return null;
    const last = m.depth - 1;
    const rt = m.tables[last];
    const share = shareValues(rt, 'all');
    const measure = config.measure ? measureValues(rt, config.measure.stat) : null;
    const header = [...m.h.rings.map((r) => (r.view ? r.view.title : opts.inputNames.x)), opts.headers.count, opts.headers.share, ...(measure ? [opts.headers.measure] : [])];
    const rows = [header];
    m.h.rings[last].nodes.forEach((node, i) => {
        const cells = Array(m.depth).fill('');
        if (node.kind === 'whole') {
            cells[0] = m.labelOf(last, node);
        } else {
            const mine = chain(m, last, node);
            // a collected node's copies belong to the ring that collected them: its name once, there
            const origin = node.kind === 'collected' ? mine.findIndex(([, at]) => !at.carried && at.kind === 'collected') : -1;
            mine.forEach(([j, at]) => {
                if (at.kind === 'collected') { if (origin >= 0 && j === mine[origin][0]) cells[j] = m.labelOf(j, at); } else cells[j] = m.labelOf(j, at);
            });
        }
        const row = [...cells, node.n, Number.isNaN(share[i]) ? null : share[i]];
        if (measure) row.push(Number.isNaN(measure[i]) ? null : measure[i]);
        rows.push(row);
    });
    return rows;
}
