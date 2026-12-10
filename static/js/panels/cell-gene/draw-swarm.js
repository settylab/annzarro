/**
 * The traces of a Swarm (0.9.1 swarm design 1.4): one `points` trace for every swarm (a point per value, in its own colour), one
 * `medians` line trace and an invisible marker at each median that carries the swarm's hover. Pure, no DOM. The sideways offsets
 * come from utils/swarm-layout.js: a beeswarm where the swarm fits its slot, density-shaped jitter where it does not, per swarm.
 *
 * `swarmTraces({items, pos, widths, options, theme, swap, pixels, extent, right, hovers, own})` returns
 * `{data, jittered: {count, fit, swarms}}`: how many swarms were drawn as jitter by Auto, and why.
 * An item holds `values` (and `names`: what each value is, a group or a gene), optionally `pointColours` (one per value) or `colour`.
 */
import { esc, fmt } from '../../utils/scene-3d.js';
import { densityOf } from '../../utils/box-summary.js';
import { swarmOffsets } from '../../utils/swarm-layout.js';
import { asHex } from '../../utils/grouping-colours.js';

const DEFAULT_SIZE = 4;
const DEFAULT_OPACITY = 0.8;
/** Past this many points the trace is `scattergl`, as the dot plots do above their vector threshold (a vector export stays vector below). */
const SVG_POINTS_MAX = 20000;
/** What the axes' margins and ticks take of the plot's size, in px. */
const AXIS_PX = 70;
const MEDIAN_HOVER_PX = 12;

function withOpacity(css, opacity) {
    const hex = asHex(css);
    const m = /^#([0-9a-f]{6})$/i.exec(typeof hex === 'string' ? hex : '');
    if (!m) return css;
    const n = parseInt(m[1], 16);
    return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${opacity})`;
}

/** Why a swarm is drawn as jitter, in the words of its hover. */
const WHY = Object.freeze({ count: 'jittered: too many cells', fit: 'jittered: does not fit' });

/**
 * @param {object} p
 * @returns {{data: object[], jittered: {count: number, fit: number, swarms: number}, swarmOf: Array<{beeswarm: boolean, reason: string|null}>}}
 */
export function swarmTraces({ items, pos, widths, options, theme, swap, log, pixels, extent, right, hovers, own, maxPoints }) {
    const size = Number.isFinite(options.pointSize) ? options.pointSize : DEFAULT_SIZE;
    const opacity = Number.isFinite(options.pointOpacity) ? options.pointOpacity : DEFAULT_OPACITY;
    const layout = options.swarm === 'jitter' ? 'jitter' : 'auto';
    const px = pixels || { width: 900, height: 600 };
    // the plot's size in px along the value axis and along the category axis, to turn the point's diameter into axis units
    const valuePx = Math.max(60, (swap ? px.width * right : px.height) - AXIS_PX);
    const categoryPx = Math.max(60, (swap ? px.height : px.width * right) - AXIS_PX);
    let lo = Infinity;
    let hi = -Infinity;
    // on a log axis the points are laid out in log space (the axis is drawn in it), so a swarm is as tight at 1 as at 1,000
    const along0 = log ? Math.log10 : (v) => v;
    for (const item of items) {
        const r = item.record;
        if (r && r.n > 0) { lo = Math.min(lo, along0(r.min)); hi = Math.max(hi, along0(r.max)); }
    }
    const span = hi > lo ? hi - lo : 1;
    const dValue = (size * span) / valuePx;
    const dSlot = (size * extent) / categoryPx;
    const along = [];
    const across = [];
    const colours = [];
    const texts = [];
    const jittered = { count: 0, fit: 0, swarms: 0 };
    const swarmOf = [];
    items.forEach((item, i) => {
        const values = item.values;
        if (!values || !values.length) { swarmOf.push({ beeswarm: false, reason: null }); return; }
        const r = item.record;
        const linear = r && r.n > 0 && r.min < r.max && r.hist ? densityOf(r.hist, r.min, r.max, r.n, r.sd, 64) : null;
        // the density's shape in the space the points are laid out in: on a log axis, in log values (a change of variables: f(x) * x)
        const density = linear && log ? { x: linear.x.map(along0), y: linear.y.map((y, k) => y * linear.x[k]) } : linear;
        const laid = swarmOffsets(log ? values.map(along0) : values, { dValue, dSlot, halfWidth: widths[i] / 2, layout, density, ...(maxPoints ? { maxPoints } : {}) });
        swarmOf.push({ beeswarm: laid.beeswarm, reason: laid.reason });
        if (laid.reason) { jittered[laid.reason]++; jittered.swarms++; }
        const base = item.colour || own;
        for (let k = 0; k < values.length; k++) {
            if (!Number.isFinite(values[k])) continue;
            along.push(pos[i] + laid.offsets[k]);
            across.push(values[k]);
            colours.push(withOpacity(item.pointColours && item.pointColours[k] ? item.pointColours[k] : base, opacity));
            const named = item.pointName ? item.pointName(k) : item.names && item.names[k];
            const what = named !== undefined && named !== null ? esc(String(named)) : '';
            texts.push(`${what ? `${what}<br>` : ''}${esc(item.label)} · ${fmt(values[k])}`);
        }
    });
    const put = (a, c) => (swap ? { x: c, y: a } : { x: a, y: c });
    const type = along.length > SVG_POINTS_MAX ? 'scattergl' : 'scatter';
    const data = [{ type, mode: 'markers', name: 'swarm points', ...put(along, across), marker: { size, color: colours, line: { width: 0 } },
        hovertext: texts, hoverinfo: 'text', showlegend: false }];
    // the median of each swarm: a line across its slot, and an invisible marker carrying the swarm's hover
    const at = items.map((_, i) => i).filter((i) => items[i].record && items[i].record.n > 0);
    if (options.median !== false && at.length) {
        const a = [];
        const c = [];
        for (const i of at) { a.push(pos[i] - widths[i] / 2, pos[i] + widths[i] / 2, null); c.push(items[i].record.median, items[i].record.median, null); }
        data.push({ type: 'scatter', mode: 'lines', name: 'medians', ...put(a, c), line: { color: theme.textColor, width: 2 }, hoverinfo: 'skip', showlegend: false });
    }
    data.push({ type: 'scatter', mode: 'markers', name: 'median hover', ...put(at.map((i) => pos[i]), at.map((i) => items[i].record.median)),
        marker: { size: MEDIAN_HOVER_PX, color: 'rgba(0,0,0,0)', line: { width: 0 } },
        hovertext: at.map((i) => [hovers[i], items[i].drawn > 0 && items[i].drawn < items[i].count ? `${fmt(items[i].drawn)} of ${fmt(items[i].count)} cells drawn` : '',
            swarmOf[i] && swarmOf[i].reason ? WHY[swarmOf[i].reason] : ''].filter(Boolean).join('<br>')), hoverinfo: 'text', showlegend: false });
    return { data, jittered, swarmOf };
}
