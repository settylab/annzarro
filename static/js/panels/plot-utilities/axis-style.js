/**
 * The Axes fields of Plot Options as Plotly axis attributes, for a 2D axis and for an axis of a 3D scene, from the same fields
 * (plot unification M3; design 2.4 P-D and 3.5). `axisLook(style, { kind, scene, dim, axis })` returns the attributes to lay
 * over `axis`; pure, so annzarro/tests/js/axis-style.test.mjs holds each field in Node.
 *
 * 2D (`scene` false): exactly what `applyPlotStyle` has always set on an axis: grid lines on or off, their color and width, axis
 * lines (with their color and width), tick marks, and for a Count Plot the axis title, the tick labels, the zero line and the
 * tick count (an axis with ticks of its own keeps them). The Cell-Gene Plot's category axes take Tick labels too.
 *
 * 3D (`scene` true, `dim` 'x', 'y' or 'z'): only what differs from the figure its builder draws at the defaults, so a plot at its
 * defaults is byte-identical: grid lines off, a grid width other than 1, axis lines on (their width and color), tick marks, the
 * height axis's zero line off and its tick count. The category axes' tick labels and titles are annotations
 * (utils/scene-3d.js `sceneLabels`), switched by `labelFlags`; the Count Plot's height axis is Plotly's own, so its labels and
 * title go here (`showticklabels`, an empty title).
 */

/** The plot's default grid width and axis width (the schema's): a scene axis is written only for another. */
const DEFAULT_GRID_WIDTH = 1;

/**
 * @param {Object} style - options-schema.js resolveStyle(config, kind)
 * @param {{kind: 'cell-gene'|'cell-count', scene?: boolean, dim?: 'x'|'y'|'z', axis?: Object}} given - `axis` is the axis as the builder made it
 * @returns {Object} Plotly axis attributes
 */
export function axisLook(style, { kind, scene = false, dim = 'x', axis = {} }) {
    const s = style;
    const out = {};
    if (!scene) {
        if (!s.grid) out.showgrid = false;
        else if (kind === 'cell-gene') out.showgrid = true;
        if (s.gridColor) out.gridcolor = s.gridColor;
        out.gridwidth = s.gridWidth;
        // axis lines and tick marks (both kinds); the count plot's titles, tick labels, zero lines and tick count
        out.showline = !!s.axisLines;
        if (s.axisLines) {
            out.linewidth = s.axisWidth;
            if (s.axisColor) out.linecolor = s.axisColor;
        }
        if (s.tickMarks) {
            out.ticks = 'outside';
            if (s.axisColor) out.tickcolor = s.axisColor;
        }
        if (kind === 'cell-count') {
            if (s.axisTitles === false && axis.title) out.title = { ...(typeof axis.title === 'object' ? axis.title : {}), text: '' };
            if (s.tickLabels === false) out.showticklabels = false;
            if (s.zeroLines === false) out.zeroline = false;
            if (s.tickCount && !axis.tickvals) out.nticks = s.tickCount;
        } else if (s.tickLabels === false) out.showticklabels = false;
        return out;
    }
    // a scene axis: only what the style changes from what the builder draws
    if (s.grid === false) out.showgrid = false;
    if (s.gridWidth !== undefined && s.gridWidth !== null && s.gridWidth !== DEFAULT_GRID_WIDTH) out.gridwidth = s.gridWidth;
    if (s.axisLines) {
        out.showline = true;
        out.linewidth = s.axisWidth;
        if (s.axisColor) out.linecolor = s.axisColor;
    }
    if (s.tickMarks) {
        out.ticks = 'outside';
        if (s.axisColor) out.tickcolor = s.axisColor;
    }
    if (s.axisColor) out.zerolinecolor = s.axisColor;
    if (dim === 'z') {
        if (s.zeroLines === false) out.zeroline = false;
        // the height axis's own labels and title (Plotly's, in the Count Plot): the Cell-Gene Plot's are annotations
        if (kind === 'cell-count') {
            if (s.tickLabels === false) out.showticklabels = false;
            if (s.axisTitles === false && axis.title) out.title = { ...(typeof axis.title === 'object' ? axis.title : {}), text: '' };
            if (s.tickCount && !axis.tickvals) out.nticks = s.tickCount;
        }
    }
    return out;
}

/**
 * Which of a scene's labels and titles are drawn, from Tick labels and Axis titles: the flags `sceneLabels` reads on each
 * category axis (`showLabels`, `showTitle`) and for the height (`showZLabels`, `showZTitle`).
 * @param {Object} style
 * @returns {{showLabels: boolean, showTitle: boolean}}
 */
export function labelFlags(style) {
    return { showLabels: style.tickLabels !== false, showTitle: style.axisTitles !== false };
}
