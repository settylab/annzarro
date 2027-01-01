/**
 * What the shared Plot options do to a figure (WP-5a; design note options-ux-080 sections 2f and 3.1; operator decisions
 * 25, 30 and 33). Pure: no DOM and no Plotly, so annzarro/tests/js/plot-style.test.mjs holds it in Node.
 *
 * `applyPlotStyle(figure, style, kind)` is called once by each draw of the new plots, on the figure the panel's builder
 * made, just before it is drawn (panels/cell-gene.js, panels/cell-count.js). `style` is options-schema.js
 * `resolveStyle(config, kind)`. It sets:
 *  - Text: the font's family, size and colour on the layout; the plot title (a count plot's; the Cell-Gene Plot draws
 *    its own) and its size.
 *  - Background: the paper and the plot area.
 *  - Axes: grid lines on, off, their colour and width; axis lines (colour, width) and tick marks; on a count plot also
 *    axis titles, tick labels, zero lines and the tick count (an axis with ticks of its own keeps them). On the Cell-Gene Plot only its main axes (`xaxis`, `yaxis`): the
 *    legend column's small axes and the annotation bands' are left alone. On a count plot every 2D axis; grid on keeps
 *    an axis that draws none on purpose (UpSet's rows) without one.
 *  - Margins: added to the margins the builder made for its labels (they are room, not positions).
 *  - Legend (count plot): shown or not, its position, its columns, its space and its cap. Past the cap the legend lists
 *    the first N entries and a last line "+ k more". Columns, a space or a cap make the legend the one Cell Plot draws in
 *    columns (utils/legend-options.js): each entry a proxy trace (`meta: 'az-legend'`), the bars or lines it stands for
 *    sharing its legend group, so a click still hides them; a pie's slices are listed by proxies too (a click does not
 *    hide a slice then).
 * The Cell-Gene Plot's legend column is laid out in its builder, which needs the space, the columns and the cap before
 * it places anything: `cellGeneLegend(style)` gives them for the model's `legendLayout` (cell-gene/draw.js), and
 * `styleTheme(style, palette)` gives the font and colours its builder measures labels with.
 *
 * Cost: one pass over the traces and the layout's axes.
 */
import { LEGEND_POSITIONS as PLACES } from '../../utils/legend-options.js';
import { isRealName } from '../../utils/legend-entries.js';
import { resolveStyle } from './options-schema.js';
import { readLegendMax } from '../../utils/legend-length.js';
import { shortList, exceeds } from './legend-list.js';
import { plotlyText } from '../../utils/escape-html.js';
import { axisLook, labelFlags } from './axis-style.js';
import { sceneLabels, DEFAULT_CAMERA } from '../../utils/scene-3d.js';
import { modebarOf } from '../../utils/plot-theme.js';

const PROXY = 'az-legend';
// a name as Plotly's text: tags, entities and %{...} are literal (utils/escape-html.js)
const esc = plotlyText;

/** The title's size: set, else 4 px above the text. */
function titleSizeOf(style) {
    return style.titleSize ?? (style.fontSize || 12) + 4;
}

/**
 * The plot theme with the style's font and colours on it, for builders that measure their labels with it (Cell-Gene's
 * draw.js) or colour their parts from it (the count plot's builders).
 * @param {Object} style - resolveStyle(config, kind)
 * @param {Object} palette - utils/plot-theme.js PLOT_PALETTES[theme]
 */
export function styleTheme(style, palette) {
    const out = { ...palette, fontFamily: style.fontFamily, fontSize: style.fontSize };
    if (style.textColor) out.textColor = style.textColor;
    if (style.bgColor) out.bgColor = style.bgColor;
    if (style.gridColor) out.gridColor = style.gridColor;
    return out;
}

/** The Cell-Gene Plot's legend column as its builder takes it: the space (a fraction, or null), the columns, the cap. */
export function cellGeneLegend(style) {
    return { space: style.legendSpace ? style.legendSpace / 100 : null, columns: style.legendColumns || 1, max: readLegendMax(style.legendMax, 20) };
}

/**
 * What exportPlot (plot-aesthetics-menu.js) reads for an image: the size set, else the size of the plot on screen, and
 * twice the pixels unless 2x is off.
 * @param {Object} style
 * @param {{width?: number, height?: number}} [shown] - the plot's size on screen
 */
export function exportSettings(style, shown = {}) {
    const round = (v) => (v > 0 ? Math.round(v) : undefined);
    return { exportWidth: style.exportWidth || round(shown.width), exportHeight: style.exportHeight || round(shown.height), scaleExport: style.export2x !== false, exportTransparent: style.exportTransparent !== false };
}

/** The 2D axes of a layout the grid applies to. */
function axisKeys(layout, kind) {
    if (kind === 'cell-gene') return ['xaxis', 'yaxis'].filter((k) => layout[k]);
    return Object.keys(layout).filter((k) => /^[xy]axis\d*$/.test(k) && layout[k]);
}

/**
 * The text colour on every axis of the layout (in place). A builder colours an axis with `color`, the axis colour, which
 * Plotly takes for the line and also for the tick labels and the title, so the layout's font colour never reached them.
 * Every 2D axis, the small ones of the Cell-Gene Plot's legend column and bands too, gets the colour on its title and its
 * tick labels; a 3D scene's axes the same.
 */
function axisText(L, colour) {
    const paint = (axis) => {
        const title = typeof axis.title === 'string' ? { text: axis.title } : (axis.title || {});
        return { ...axis, tickfont: { ...(axis.tickfont || {}), color: colour }, title: { ...title, font: { ...(title.font || {}), color: colour } } };
    };
    for (const key of Object.keys(L)) {
        if (/^[xy]axis\d*$/.test(key) && L[key]) L[key] = paint(L[key]);
    }
    if (L.scene) {
        for (const key of ['xaxis', 'yaxis', 'zaxis']) if (L.scene[key]) L.scene = { ...L.scene, [key]: paint(L.scene[key]) };
    }
}

/** A trace's colour for its legend proxy. */
function colourOf(t) {
    const pick = (c) => (Array.isArray(c) ? c.find((x) => typeof x === 'string') : typeof c === 'string' ? c : undefined);
    return pick(t.marker && t.marker.color) || pick(t.line && t.line.color) || pick(t.fillcolor) || '#888888';
}

function proxy(name, key, color, i) {
    return { type: 'scatter', mode: 'markers', x: [null], y: [null], name, legendgroup: key, meta: PROXY, showlegend: true,
        hoverinfo: 'skip', legendrank: 1000 + i, marker: { symbol: 'square', size: 12, color } };
}

/**
 * The count plot's legend (in place). Does nothing to a figure that draws no legend.
 * @returns {{entries: number, shown: number, more: number, proxies: boolean}} what the legend lists
 */
function countLegend(figure, s) {
    const L = figure.layout;
    const data = figure.data;
    const none = { entries: 0, shown: 0, more: 0, proxies: false };
    if (!s.showLegend) { L.showlegend = false; return none; }
    if (L.showlegend !== true) return none;
    // a 3D scene lists its levels with its own markers; the proxies are 2D traces
    if (L.scene) return none;
    const pie = data.find((t) => t && t.type === 'pie' && t.showlegend !== false);
    const traces = data.filter((t) => t && t.type !== 'pie' && t.showlegend !== false && t.visible !== false && isRealName(t.name));
    const keyOf = (t) => (typeof t.legendgroup === 'string' && t.legendgroup !== '' ? t.legendgroup : `az:${t.name}`);
    const entries = pie
        ? (pie.labels || []).map((label, i) => ({ name: String(label), key: `az-slice:${i}`, color: ((pie.marker && pie.marker.colors) || [])[i] || '#888888' }))
        : traces.map((t) => ({ name: t.name, key: keyOf(t), color: colourOf(t), trace: t }));
    const max = readLegendMax(s.legendMax, 25);
    // each list is cut to the cap: the whole legend, or a ring pie's section (headings are no entries)
    const capped = exceeds(entries, max);
    const pos = PLACES[s.legendPosition] ? s.legendPosition : 'right';
    const columns = Math.max(1, s.legendColumns || 1);
    const useProxies = capped || columns > 1 || !!s.legendSpace;
    L.meta = { ...(L.meta || {}), azLegendPosition: pos, azLegendColumns: columns, azLegendGap: s.legendColumnGap ?? 24 };
    if (s.legendTitle === false && L.legend && L.legend.title) L.legend = { ...L.legend, title: { ...L.legend.title, text: '' } };
    if (s.legendSpace) L.meta.azLegendShare = s.legendSpace / 100; else delete L.meta.azLegendShare;
    if (pos !== 'right' || useProxies) L.legend = { ...(L.legend || {}), ...PLACES[pos] };
    if (!useProxies) return { entries: entries.length, shown: entries.length, more: 0, proxies: false };

    if (pie) pie.showlegend = false;
    else {
        for (const e of entries) { if (typeof e.trace.legendgroup !== 'string' || e.trace.legendgroup === '') e.trace.legendgroup = e.key; e.trace.showlegend = false; }
        // a stack drawn upside down (the first group on top) has its traces in reverse and its legend `reversed`: the entries are listed
        // here in the order the legend reads, and the proxies' own legend runs normally
        if (L.legend && L.legend.traceorder === 'reversed') { entries.reverse(); L.legend = { ...L.legend, traceorder: 'normal' }; }
    }
    const cut = shortList(entries, max);
    cut.entries.forEach((e, i) => {
        const t = proxy(e.name, e.key, e.color, i);
        // the "+ k more" line: a click does nothing (utils/legend-options.js), and its hover names what it hides
        if (e.more) Object.assign(t, { azMore: true, azHover: e.hover });
        data.push(t);
    });
    // a pie has no axes: the proxies' own stay out of sight
    if (!axisKeys(L, 'cell-count').length) {
        L.xaxis = { visible: false, fixedrange: true };
        L.yaxis = { visible: false, fixedrange: true };
    }
    return { entries: entries.length, shown: cut.shown, more: cut.more, proxies: true };
}

/** The Axes fields on a 3D scene: its three axes, and its labels and titles (annotations, switched through the label spec). */
function styleScene(figure, s, kind) {
    const L = figure.layout;
    const scene = { ...L.scene };
    for (const dim of ['x', 'y', 'z']) {
        const key = `${dim}axis`;
        if (!scene[key]) continue;
        const look = axisLook(s, { kind, scene: true, dim, axis: scene[key] });
        if (Object.keys(look).length) scene[key] = { ...scene[key], ...look };
    }
    L.scene = scene;
    // Tick labels and Axis titles: the labels of the category axes and the height's are annotations placed by sceneLabels
    const spec = figure.labels3d;
    if (spec && (s.tickLabels === false || s.axisTitles === false)) {
        const flags = labelFlags(s);
        spec.x = { ...spec.x, ...flags };
        spec.y = { ...spec.y, ...flags };
        if (spec.zTicks) { spec.showZLabels = flags.showLabels; spec.showZTitle = flags.showTitle; }
        scene.annotations = sceneLabels(spec, scene.camera || DEFAULT_CAMERA);
    }
}

/**
 * Put the style on a figure the panel's builder made. Edits `figure` in place and returns it.
 * @param {{data: Object[], layout: Object}} figure
 * @param {Object} [style] - resolveStyle(config, kind); the kind's defaults when absent
 * @param {'cell-gene'|'cell-count'} kind
 * @returns {Object} the figure; `figure.legendShown` says what a count plot's legend lists
 */
export function applyPlotStyle(figure, style, kind) {
    if (!figure || !figure.layout) return figure;
    const s = style || resolveStyle({}, kind);
    const L = figure.layout;
    const is3d = !!L.scene;

    // Text
    L.font = { ...(L.font || {}), family: s.fontFamily, size: s.fontSize };
    if (s.textColor) { L.font.color = s.textColor; axisText(L, s.textColor); }
    // the modebar takes the text color drawn: the user's Text color, else the theme's (the builder's layout font has it)
    if (L.font.color) L.modebar = modebarOf(L.font.color);
    if (kind === 'cell-count' && s.plotTitle) L.title = { text: esc(s.plotTitle) };
    if (L.title && L.title.text) {
        L.title = { ...L.title, font: { ...(L.title.font || {}), size: titleSizeOf(s), ...(s.textColor ? { color: s.textColor } : {}) } };
    }

    // Background
    if (s.bgColor) {
        L.paper_bgcolor = s.bgColor;
        L.plot_bgcolor = s.bgColor;
        if (is3d) L.scene = { ...L.scene, bgcolor: s.bgColor };
    }

    // Axes: the same fields on a 2D axis and on the axes of a 3D scene (axis-style.js)
    if (!is3d) {
        for (const key of axisKeys(L, kind)) L[key] = { ...L[key], ...axisLook(s, { kind, axis: L[key] }) };
    } else {
        styleScene(figure, s, kind);
    }

    // Margins: added to the builder's
    const m = L.margin || {};
    const base = (side, dflt) => (typeof m[side] === 'number' ? m[side] : dflt);
    L.margin = { ...m, t: base('t', 100) + (s.marginTop || 0), r: base('r', 80) + (s.marginRight || 0),
        b: base('b', 80) + (s.marginBottom || 0), l: base('l', 80) + (s.marginLeft || 0) };
    if ((kind === 'cell-count' && s.plotTitle) || figure.titleAbove) L.margin.t += titleSizeOf(s) + 16;

    // Legend
    if (kind === 'cell-count') figure.legendShown = countLegend(figure, s);
    return figure;
}
