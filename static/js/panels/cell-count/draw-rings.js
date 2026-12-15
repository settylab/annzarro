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
import { pieCollect } from '../../utils/pie-slices.js';
import { RING_WORDS } from '../../utils/vocabulary-rings.js';
import { esc, num, frac, measureShow, axisOf, labelSpec, textOf, labelMapsOf, labelFn, colorOf, baseLayout, attach } from './draw-shared.js';
import { fitLines, radiusPx } from './label-fit.js';
import { textOn, sliceName, pieAxes, pieLayer, pieNote } from './draw-pie.js';

const MOMENTS = 5;
/** A node prints its numbers and names when its arc, at the radius they sit on, is this long (the single pie's 3% at 0.75 of the radius). */
const PIE_LABEL_MIN_ARC = 0.03 * 0.75;
/** A band thinner than this (a fraction of the radius) takes one line of text, not two. */
const RING_TWO_LINES_MIN_BAND = 0.16;
/** The line between slices and between rings. */
const RING_LINE_PX = 1;
/** The label radii tried across a ring's band. */
const LABEL_RADII = 12;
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
    const h = factorHierarchy({ leaves, views, path, collect: pieCollect(config), sort: opts.options.sort, reverse: opts.options.reverse, groups: R.groups ? { order } : null });
    const depth = h.rings.length;
    const radii = ringRadii(depth, { hole: !!opts.options.ring, holeSize: R.holeSize, ratio: R.ratio, gap: R.groups ? R.gap : 0 });
    const labelAt = labelFn(labelMapsOf(config, table, opts));
    const grey = opts.theme.notInTableColor;
    const labelOf = (k, node) => {
        if (node.kind === 'collected') return RING_WORDS.other(node.levels);
        // a run of thin bins drawn as one node: its first and last bin, and how many
        if (node.merged) return `${h.rings[k].view.labelOf(node.merged[0])} … ${h.rings[k].view.labelOf(node.merged.at(-1))} (${RING_WORDS.slices.bins(node.merged.length)})`;
        if (node.kind === 'level') return h.rings[k].view.labelOf(node.id);
        return labelAt(node.id, a);
    };
    const colourOf = (k, node) => {
        if (node.kind === 'level') return h.rings[k].view.colourOf(node.merged ? node.merged[Math.floor(node.merged.length / 2)] : node.id) || grey;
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

/** A ring's heading: its factor's title, the groups ring's (it has no factor) the input's name. */
function ringTitle(ring, opts) {
    return ring.view ? ring.view.title : opts.inputNames.x;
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
        for (const [j, at] of chain(m, k, node)) lines.push(`${esc(ringTitle(m.h.rings[j], opts))}: ${esc(m.labelOf(j, at))}`);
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
        if (m.R.legend) out.push(entry(`<b>${esc(ringTitle(ring, opts))}</b>`, `az-ring:${k}:heading`, NO_MARK));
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

/**
 * Whether node `i` of ring `k` is the one group the groups ring draws over it, with the same cells: the number is then printed on the
 * groups ring, not here. Only the ring just inside a groups ring that repeats it; a node split into several groups (a merged run of
 * thin bins, groups collected into one other) keeps its number.
 */
function repeatedByGroup(m, k, i) {
    if (!m.repeats || !m.R.groups || k !== m.depth - 2) return false;
    const node = m.h.rings[k].nodes[i];
    if (node.kind !== 'level') return false;
    const kids = m.h.rings[k + 1].nodes.filter((n) => n.parent === i);
    return kids.length === 1 && kids[0].kind === 'group' && kids[0].n === node.n;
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
            type: 'pie', name: esc(ringTitle(ring, opts)), sort: false, direction: 'clockwise', rotation: 0,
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
    const fontPx = opts.fontPx > 0 ? opts.fontPx : 12;
    const rpx = radiusPx(opts.size, data.filter((t) => t.showlegend === true && typeof t.name === 'string').map((t) => t.name), fontPx);
    h.rings.forEach((ring, k) => {
        const [inner, outer] = radii[k];
        const thin = outer - inner < RING_TWO_LINES_MIN_BAND;
        const spec = labelSpec(config, m.tables[k], opts);
        // what each node prints: a ring that runs through (a sector) names itself once, on the outermost
        const wanted = [];
        ring.nodes.forEach((node, i) => {
            if ((node.kind === 'whole' || node.kind === 'collected') && k !== depth - 1) return;
            // the number sits on the groups ring; the ring inside, whose node is that one group, prints the name only
            const number = repeatedByGroup(m, k, i) ? '' : textOf(spec, i);
            const name = names ? sliceName(m.labelOf(k, node)) : '';
            if (name || number) wanted.push({ node, name, number });
        });
        // one radius for the ring: of those across its band (the core without a hole, 0.35 to 0.8 of its radius), the one that fits the most
        // labels at their fullest, the middle of the band (three quarters of the core's radius) among equals
        const band = outer - inner;
        const middle = inner === 0 ? outer * 0.75 : (inner + outer) / 2;
        const [lo, hi] = inner === 0 ? [0.35 * outer, 0.8 * outer] : [inner + 0.15 * band, inner + 0.85 * band];
        const tries = [middle, ...Array.from({ length: LABEL_RADII + 1 }, (_, j) => lo + ((hi - lo) * j) / LABEL_RADII)];
        let best = null;
        for (const at of tries) {
            const fits = wanted.map(({ node, name, number }) => {
                if (!(h.total > 0) || (node.n / h.total) * at < PIE_LABEL_MIN_ARC) return { lines: null, cost: 0 };
                const turn = (((node.from + node.to) / 2) * 2 * Math.PI);
                return fitLines({ name, number, thin }, { x: at * Math.sin(turn), y: at * Math.cos(turn) },
                    { inner, outer, a0: node.from * 2 * Math.PI, a1: node.to * 2 * Math.PI }, rpx, fontPx);
            });
            const cost = fits.reduce((c, f) => c + f.cost, 0);
            if (!best || cost < best.cost - 1e-9 || (Math.abs(cost - best.cost) < 1e-9 && Math.abs(at - middle) < Math.abs(best.at - middle) - 1e-12)) best = { at, cost, fits };
        }
        wanted.forEach(({ node }, j) => {
            const lines = best.fits[j].lines;
            if (lines) notes.push(pieNote(best.at, ((node.from + node.to) / 2) * 360, lines.map(esc).join('<br>'), textOn(m.colourOf(k, node))));
        });
    });
    layout.annotations = notes;
    return attach({ data, layout }, { collectedPerSlice: h.rings.some((ring) => ring.nodes.some((n) => n.kind === 'collected' && !n.carried)) });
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
    const header = [...m.h.rings.map((r) => ringTitle(r, opts)), opts.headers.count, opts.headers.share, ...(measure ? [opts.headers.measure] : [])];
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
