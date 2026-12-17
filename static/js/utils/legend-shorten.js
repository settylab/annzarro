/**
 * The legend of a Cell Plot or Gene Plot, shortened (0.9.6, design-legend-length.md D2, D3): the entries are proxy traces
 * (`meta: 'az-legend'`, ordered by `legendrank`), so shortening them is display only. The first `max` stay listed
 * (`showlegend: true`); the others stay in the figure with `showlegend: false`, still hide-able by the Color row's list and
 * still isolated with the rest, and one more proxy, the last line "+ k more" (`azMore: true`), says how many are not listed and
 * (`azHover`) which. Idempotent: a figure that carries a line from before has it replaced.
 *  - `withLegendLength(traces, layout)`: a figure about to be drawn, edited in place (utils/legend-options.js withLegendColumns).
 *  - `relistLegend(gd)`: a drawn graph, with restyles; for a change of the cap or of the order (a reorder in place).
 * The cap is `layout.meta.azLegendMax` (a number or "all"); a layout without it (a count plot's) is left alone.
 * Pure but for `relistLegend`, which needs Plotly.
 */
import { readLegendMax, moreLine, moreHover } from './legend-length.js';
import { htmlToText } from './escape-html.js';

const PROXY = 'az-legend';
const isEntry = (t) => !!t && t.meta === PROXY && t.azMore !== true;
const isMore = (t) => !!t && t.meta === PROXY && t.azMore === true;

/** The cap a layout asks for, or null when it asks for none (not a Cell Plot or Gene Plot figure). */
export function capOf(layout) {
    const meta = layout && layout.meta;
    return meta && 'azLegendMax' in meta ? readLegendMax(meta.azLegendMax, 'all') : null;
}

/**
 * What the legend of `traces` lists at cap `max`: pure, nothing is edited.
 * @returns {{listed: boolean[], hidden: string[], more: ?Object}} `listed[i]` for every trace (true for a trace that is no entry);
 *   `hidden` the names not listed, in order; `more` the line (its trace, to be placed after the last entry), or null
 */
export function planLegendLength(traces, max) {
    const entries = traces.map((t, i) => [t, i]).filter(([t]) => isEntry(t))
        .sort((a, b) => ((a[0].legendrank ?? 1000) - (b[0].legendrank ?? 1000)) || (a[1] - b[1]));
    const keep = new Set(entries.slice(0, Math.max(1, max)).map(([, i]) => i));
    const listed = traces.map((t, i) => !isEntry(t) || keep.has(i));
    const cut = entries.filter(([, i]) => !keep.has(i));
    if (!cut.length) return { listed, hidden: [], more: null };
    const hidden = cut.map(([t]) => htmlToText(t.azName !== undefined ? t.azName : t.name));
    const last = entries[entries.findLastIndex(([, i]) => keep.has(i))][0];
    const size = last.marker && last.marker.size;
    const line = { type: last.type, mode: 'markers', name: moreLine(cut.length), legendgroup: 'az-more', meta: PROXY, azMore: true, showlegend: true,
        legendrank: (entries[entries.length - 1][0].legendrank ?? 1000) + 1, x: [null], y: [null], hoverinfo: 'skip',
        azHover: moreHover(hidden), marker: { size: size || 12, opacity: 1, color: 'rgba(0,0,0,0)', line: { width: 0 } } };
    for (const key of ['z', 'xaxis', 'yaxis', 'scene']) if (last[key] !== undefined) line[key] = key === 'z' ? [null] : last[key];
    return { listed, hidden, more: line };
}

/** Apply the cap of `layout` to the figure about to be drawn (in place): entries past it unlisted, the "+ k more" line after the last entry. */
export function withLegendLength(traces, layout) {
    const max = capOf(layout);
    if (max === null || !Array.isArray(traces)) return traces;
    for (let i = traces.length - 1; i >= 0; i--) if (isMore(traces[i])) traces.splice(i, 1);
    const plan = planLegendLength(traces, max);
    traces.forEach((t, i) => { if (isEntry(t)) t.showlegend = plan.listed[i]; });
    if (plan.more) {
        let at = -1;
        traces.forEach((t, i) => { if (isEntry(t)) at = i; });
        traces.splice(at + 1, 0, plan.more);
    }
    return traces;
}

/**
 * Bring the legend of a drawn graph to its cap and its order, with restyles (and one added trace when the line is new). Resolves
 * to whether anything changed; the caller settles the columns (utils/legend-options.js syncLegendColumns).
 * @param {HTMLElement} gd
 */
export async function relistLegend(gd) {
    const Plotly = globalThis.Plotly;
    const max = gd && gd.layout ? capOf(gd.layout) : null;
    if (max === null || !Array.isArray(gd.data) || !Plotly) return false;
    const plan = planLegendLength(gd.data, max);
    const at = []; const show = [];
    gd.data.forEach((t, i) => { if (isEntry(t) && (t.showlegend !== false) !== plan.listed[i]) { at.push(i); show.push(plan.listed[i]); } });
    const lineAt = gd.data.findIndex(isMore);
    let changed = at.length > 0;
    if (at.length) await Plotly.restyle(gd, { showlegend: show }, at);
    if (plan.more && lineAt < 0) {
        let last = -1;
        gd.data.forEach((t, i) => { if (isEntry(t)) last = i; });
        await Plotly.addTraces(gd, [plan.more], last + 1);
        changed = true;
    } else if (plan.more) {
        const line = gd.data[lineAt];
        line.azHover = plan.more.azHover;
        const now = { name: plan.more.name, legendrank: plan.more.legendrank, showlegend: true };
        if (line.name !== now.name || line.legendrank !== now.legendrank || line.showlegend === false) {
            await Plotly.restyle(gd, { name: [now.name], legendrank: [now.legendrank], showlegend: [true] }, [lineAt]);
            changed = true;
        }
    } else if (lineAt >= 0 && gd.data[lineAt].showlegend !== false) {
        await Plotly.restyle(gd, { showlegend: [false] }, [lineAt]);
        changed = true;
    }
    return changed;
}
