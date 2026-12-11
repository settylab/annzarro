/**
 * The colour scale of a count figure, from the options of the config (WP-6a): one place for the map, Reverse and the
 * fixed range, so a 2D histogram, a 2D density and an UpSet's bars read them alike. Pure.
 */
import { plotlyColorscale, EXTRA_SCALES } from '../../utils/color-scales.js';
import { PLOTLY_SCALE_STOPS } from '../../utils/color-scale-stops.js';
import { asHex } from '../../utils/grouping-colours.js';

/** The map drawn when the config stores none. */
export const DEFAULT_COLORSCALE = 'Viridis';

/** What a diverging measure (a z-score) draws when the config stores no map: RdBu, reversed, around 0. */
// export-unused-ok: the Node tests state it
export const DIVERGING_FALLBACK = Object.freeze({ map: 'RdBu', reverse: true, center: 0 });

/**
 * The fallback the figure of `config` passes to `scaleKeys`: the diverging one for a z-score measure, else none. The builders and the
 * Values pop-over both ask here, so what the control shows is what the plot draws.
 * @param {Object} config - from normalizeCountPlot
 */
export function scaleFallback(config) {
    const diverging = !!config && !!config.value && config.value.kind === 'measure' && !!config.measure && config.measure.stat === 'zscore';
    return diverging ? DIVERGING_FALLBACK : {};
}

/**
 * The fallback of the colour scale of the mode `config` is drawn in: the heatmap and the 2D histogram (heatmap traces) and the 3D bars
 * take `scaleFallback`; a 2D density, an UpSet's bars and a pie's slices draw none.
 */
export function scaleFallbackOf(config) {
    const c = config || {};
    return c.mode === 'hist2d' || c.mode === 'heatmap' || c.view === '3d' ? scaleFallback(c) : {};
}

/**
 * The map, its direction and its center as the figure draws them: the one place `scaleKeys` and the Values pop-over take them from, so
 * a control at Automatic shows the color the plot has, never a second default.
 * @param {{colorscale?: string, colour?: {reverse?: boolean, center?: number}}} options - the drawing's options
 * @param {{map?: string, reverse?: boolean, center?: number}} [fallback] - what the plot draws when the config stores no map
 * @returns {{map: string, reverse: boolean, stored: boolean, center: (number|null)}} `stored`: the config names the map
 */
export function resolvedScale(options, fallback = {}) {
    const o = options || {};
    const colour = o.colour || {};
    const stored = !!o.colorscale;
    const map = o.colorscale || fallback.map || DEFAULT_COLORSCALE;
    // a chosen map is drawn as chosen; the plot's own fallback (a z-score's reversed RdBu) is Reverse's starting point
    const reverse = (!stored && fallback.reverse === true) !== (colour.reverse === true);
    const centre = Number.isFinite(colour.center) ? colour.center : fallback.center;
    return { map, reverse, stored, center: Number.isFinite(centre) ? centre : null };
}

/**
 * The keys of a colour scale for a trace.
 * @param {{colorscale?: string, colour?: {reverse?: boolean, min?: number, max?: number, center?: number}}} options - the
 *   drawing's options (controls-model.js `drawOptions`)
 * @param {'z'|'marker'} family - `z` for a heatmap or contour (`zmin`), `marker` for a marker's (`cmin`)
 * @param {{map?: string, reverse?: boolean, center?: number}} [fallback] - what the plot draws when the config stores
 *   no map: a diverging z-score's RdBu, reversed, around 0
 * @param {[number, number]|null} [range] - the smallest and largest value the scale is drawn over (`finiteRange`). Plotly takes a limit
 *   only when both are given (`zauto`), so with one set the other is given the data's end; a limit past the data's end takes the other
 *   with it. Without a range, or with none finite, a lone limit is written alone, as it always was.
 * @returns {Object} `colorscale`, `reversescale` and the limits that are set
 */
export function scaleKeys(options, family, fallback = {}, range = null) {
    const o = options || {};
    const colour = o.colour || {};
    const { map, reverse, center } = resolvedScale(o, fallback);
    const [lo, hi, mid] = family === 'marker' ? ['cmin', 'cmax', 'cmid'] : ['zmin', 'zmax', 'zmid'];
    const keys = { colorscale: plotlyColorscale(map) };
    if (reverse) keys.reversescale = true;
    const hasMin = Number.isFinite(colour.min);
    const hasMax = Number.isFinite(colour.max);
    if (hasMin) keys[lo] = colour.min;
    if (hasMax) keys[hi] = colour.max;
    if (hasMin !== hasMax && range && Number.isFinite(range[0]) && Number.isFinite(range[1])) {
        if (hasMax) keys[lo] = Math.min(range[0], colour.max);
        else keys[hi] = Math.max(range[1], colour.min);
    }
    if (center !== null) keys[mid] = center;
    return keys;
}

/**
 * The smallest and largest finite value of a list (flat or one level nested: a heatmap's rows), or null when there is none.
 * @param {ArrayLike<any>|null} values
 * @returns {[number, number]|null}
 */
export function finiteRange(values) {
    let lo = Infinity;
    let hi = -Infinity;
    const visit = (list) => {
        for (const v of list) {
            if (v !== null && typeof v === 'object' && v.length !== undefined) visit(v);
            else if (typeof v === 'number' && Number.isFinite(v)) { if (v < lo) lo = v; if (v > hi) hi = v; }
        }
    };
    if (values) visit(values);
    return hi >= lo ? [lo, hi] : null;
}

/**
 * The numbers a figure's colour scale is drawn over: the `z` of its heatmap or contour, else the marker colours of a
 * trace that shows a colour bar. The Values pop-over's range sliders move over them. Null when the figure has no
 * numeric colour scale (a level palette, a most-frequent-level heatmap).
 * @param {Object[]} data - the Plotly traces
 * @returns {Float64Array|null}
 */
export function colourValues(data) {
    const out = [];
    for (const t of data || []) {
        const source = Array.isArray(t.z) && (t.colorbar || t.showscale) ? t.z.flat()
            : t.marker && t.marker.showscale && Array.isArray(t.marker.color) ? t.marker.color : null;
        if (!source) continue;
        for (const v of source) if (typeof v === 'number' && Number.isFinite(v)) out.push(v);
    }
    return out.length ? Float64Array.from(out) : null;
}

const HELD = new WeakMap();

/**
 * The levels of axis `a` of a count table that hold at least one cell, as a flag per level index (cached per table and axis). A legend lists
 * these only: a level no cell fills (a group the cells shown leave empty, one that is off or unticked) is not in the plot, and the entries
 * left keep their colour and place.
 * @param {{count: ArrayLike<number>, dims: number[], stride: number[]}} table - from countTable
 * @param {number} a
 * @returns {Uint8Array}
 */
export function presentLevels(table, a) {
    const cached = HELD.get(table) || [];
    if (cached[a]) return cached[a];
    const n = table.dims[a];
    const seen = new Uint8Array(n);
    for (let r = 0; r < table.count.length; r++) if (table.count[r] > 0) seen[Math.floor(r / table.stride[a]) % n] = 1;
    HELD.set(table, cached);
    cached[a] = seen;
    return seen;
}

/**
 * The colors of the legend's entries of a figure, in order: one per trace that has a legend entry (a bar, a line or a marker of its
 * own color), one per slice of a pie. These are the colors the levels were drawn in, a grouping's own among them. A trace whose
 * color is not a plain string (a color scale) has no entry here.
 * @param {Object[]} data - the Plotly traces
 * @returns {string[]}
 */
export function legendColours(data) {
    const out = [];
    for (const t of data || []) {
        if (t.showlegend === false) continue;
        if (t.type === 'pie' && t.marker && Array.isArray(t.marker.colors)) { out.push(...t.marker.colors.filter((c) => typeof c === 'string')); continue; }
        if (!t.name) continue;
        const c = [t.marker && t.marker.color, t.line && t.line.color, t.fillcolor].find((x) => typeof x === 'string' && x);
        if (c) out.push(c);
    }
    return out;
}

/**
 * The limits the figure's color scale is drawn over, `[lo, hi]`, as Plotly resolved them (an automatic limit is filled in): the first trace
 * with a scale, read from the plot's full data. null when the figure has none. What the Values pop-over's boxes and thumbs show while a
 * limit is automatic, so they say what is drawn, not the data's smallest and largest value (with a Center the two differ).
 * @param {{_fullData?: Object[]}} gd - the Plotly plot
 * @returns {[number, number]|null}
 */
export function drawnLimits(gd) {
    for (const t of (gd && gd._fullData) || []) {
        const pairs = [[t.zmin, t.zmax], [t.marker && t.marker.cmin, t.marker && t.marker.cmax], [t.cmin, t.cmax]];
        const found = pairs.find(([lo, hi]) => Number.isFinite(lo) && Number.isFinite(hi));
        if (found) return [found[0], found[1]];
    }
    return null;
}

const rgbOf = (css) => { const h = asHex(css); return [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)); };

/** The colour of a map at `t` in 0..1 (stops interpolated in RGB, as Plotly draws a colour scale), as `#rrggbb`. */
function mapColourAt(stops, t) {
    const at = Math.min(1, Math.max(0, t));
    let k = 1;
    while (k < stops.length - 1 && stops[k][0] < at) k++;
    const [t0, c0] = stops[k - 1];
    const [t1, c1] = stops[k];
    const f = t1 === t0 ? 0 : Math.min(1, Math.max(0, (at - t0) / (t1 - t0)));
    const a = rgbOf(c0);
    const b = rgbOf(c1);
    return `#${a.map((v, i) => Math.round(v + (b[i] - v) * f).toString(16).padStart(2, '0')).join('')}`;
}

/**
 * The colours a pie's slices take from a continuous colour scale: Plotly maps a number to a colour for a trace, not for a
 * pie's slices, so the figure maps them with the map's own stops and the same range rules as `scaleKeys` (Min, Max and
 * Center as set, else the values' own; Reverse). A value that is not a finite number gets `grey`.
 * @param {Array<number|null>} values
 * @param {{colorscale?: string, colour?: {reverse?: boolean, min?: number, max?: number, center?: number}}} options
 * @param {string} grey
 * @returns {{colours: string[], lo: number, hi: number}} the colours and the range the scale was drawn over
 */
export function scaleColours(values, options, grey) {
    const o = options || {};
    const colour = o.colour || {};
    const name = o.colorscale || DEFAULT_COLORSCALE;
    const stops = EXTRA_SCALES[name] || PLOTLY_SCALE_STOPS[name] || PLOTLY_SCALE_STOPS[DEFAULT_COLORSCALE];
    let lo = Infinity;
    let hi = -Infinity;
    for (const v of values) if (Number.isFinite(v)) { if (v < lo) lo = v; if (v > hi) hi = v; }
    if (Number.isFinite(colour.min)) lo = colour.min;
    if (Number.isFinite(colour.max)) hi = colour.max;
    // Center, as Plotly's cmid: with a limit unset, the range is made symmetric about it
    if (Number.isFinite(colour.center) && !(Number.isFinite(colour.min) && Number.isFinite(colour.max))) {
        const half = Math.max(Math.abs((Number.isFinite(colour.min) ? colour.min : lo) - colour.center), Math.abs((Number.isFinite(colour.max) ? colour.max : hi) - colour.center));
        if (!Number.isFinite(colour.min)) lo = colour.center - half;
        if (!Number.isFinite(colour.max)) hi = colour.center + half;
    }
    const colours = values.map((v) => {
        if (!Number.isFinite(v)) return grey;
        const t = hi > lo ? (v - lo) / (hi - lo) : 0.5;
        return mapColourAt(stops, colour.reverse === true ? 1 - Math.min(1, Math.max(0, t)) : t);
    });
    return { colours, lo, hi };
}
