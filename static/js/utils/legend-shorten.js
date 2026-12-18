/**
 * The legend of a Cell Plot or Gene Plot, shortened (0.9.6, design-legend-length.md D2, D3): the entries are proxy traces
 * (`meta: 'az-legend'`, ordered by `legendrank`), so shortening them is display only. The first `max` stay listed
 * (`showlegend: true`); the others stay in the figure with `showlegend: false`, still hide-able by the Color row's list and
 * still isolated with the rest, and one more proxy, the last line "+ k more" (`azMore: true`), says how many are not listed and
 * (`azHover`) which. Idempotent: a figure that carries a line from before has it replaced.
 *  - `withLegendLength(traces, layout)`: a figure about to be drawn, edited in place (utils/legend-options.js withLegendColumns).
 *  - `relistPlan(gd)`: a drawn graph, for a change of the cap or of the order (a reorder in place); the restyles it needs.
 * The cap is `layout.meta.azLegendMax` (a number or "all"); a layout without it (a count plot's) is left alone.
 * Pure but for `relistPlan`, which brings a drawn graph's data to the plan (Plotly is told by the caller) and `showFullNames` (DOM).
 */
import { readLegendMax, moreLine, moreHover } from './legend-length.js';
import { htmlToText } from './escape-html.js';

const PROXY = 'az-legend';
const isEntry = (t) => !!t && t.meta === PROXY && t.azMore !== true;
const isMore = (t) => !!t && t.meta === PROXY && t.azMore === true;

/** The cap a layout asks for, or null when it asks for none (not a Cell Plot or Gene Plot figure). */
// export-unused-ok: the Node tests hold it
export function capOf(layout) {
    const meta = layout && layout.meta;
    return meta && 'azLegendMax' in meta ? readLegendMax(meta.azLegendMax, 'all') : null;
}

/**
 * What the legend of `traces` lists at cap `max`: pure, nothing is edited.
 * @returns {{listed: boolean[], hidden: string[], more: ?Object}} `listed[i]` for every trace (true for a trace that is no entry);
 *   `hidden` the names not listed, in order; `more` the line (its trace, to be placed after the last entry), or null
 */
// export-unused-ok: the Node tests hold the plan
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
 * What a drawn graph's legend needs to list the cap and the order it has now (utils/legend-options.js planLegendColumns asks at every
 * settle, so a change of the cap, a reorder or a rename in place is followed). `gd.data` is brought to it here (`showlegend`, and the
 * line's name, rank and hover); the returned restyles say the same to Plotly, and `add` is the line's trace when the figure has none yet.
 * @param {HTMLElement} gd
 * @returns {{restyle: Array, add: ?{trace: Object, at: number}}}
 */
export function relistPlan(gd) {
    const out = { restyle: [], add: null };
    const max = gd && gd.layout && Array.isArray(gd.data) ? capOf(gd.layout) : null;
    if (max === null) return out;
    const plan = planLegendLength(gd.data, max);
    const at = []; const show = [];
    gd.data.forEach((t, i) => { if (isEntry(t) && (t.showlegend !== false) !== plan.listed[i]) { at.push(i); show.push(plan.listed[i]); t.showlegend = plan.listed[i]; } });
    if (at.length) out.restyle.push([{ showlegend: show }, at]);
    const lineAt = gd.data.findIndex(isMore);
    if (plan.more && lineAt < 0) {
        let last = -1;
        gd.data.forEach((t, i) => { if (isEntry(t)) last = i; });
        out.add = { trace: plan.more, at: last + 1 };
    } else if (plan.more) {
        const line = gd.data[lineAt];
        line.azHover = plan.more.azHover;
        const now = { name: plan.more.name, legendrank: plan.more.legendrank, showlegend: true };
        if (line.name !== now.name || line.legendrank !== now.legendrank || line.showlegend === false) {
            Object.assign(line, now);
            out.restyle.push([{ name: [now.name], legendrank: [now.legendrank], showlegend: [true] }, [lineAt]]);
        }
    } else if (lineAt >= 0 && gd.data[lineAt].showlegend !== false) {
        gd.data[lineAt].showlegend = false;
        out.restyle.push([{ showlegend: [false] }, [lineAt]]);
    }
    return out;
}

/** Whether a legend click or double click (`event`) is on the "+ k more" line: it does nothing. */
export const isMoreLine = (gd, event) => !!(gd && gd.data && gd.data[event.curveNumber] && gd.data[event.curveNumber].azMore);

/** The entries' hover text: the line says which entries it hides, a cut label its full name (an SVG title on the entry). */
export function showFullNames(gd) {
    try {
        for (const el of gd.querySelectorAll('g.traces')) {
            const full0 = el.__data__ && el.__data__[0] && el.__data__[0].trace;
            const trace = full0 && gd.data[full0.index];
            const full = trace && typeof trace.azHover === 'string' ? trace.azHover : trace && trace.azName !== undefined && trace.azName !== trace.name ? trace.azName : null;
            let title = el.querySelector(':scope > title');
            if (!full) { if (title) title.remove(); continue; }
            if (!title) { title = document.createElementNS('http://www.w3.org/2000/svg', 'title'); el.appendChild(title); }
            if (title.textContent !== full) title.textContent = full;
        }
    } catch { /* a hover hint only */ }
}
