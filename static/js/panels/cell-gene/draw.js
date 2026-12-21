/**
 * The Cell-Gene Plot's matrix and its legends (0.8.0 step X4a; CXG-9, CXG-12, CXG-15, CXG-16, CXG-20; UX 3.2 "in the
 * plot" and 3.3): `buildFigure(model, theme)` returns the Plotly figure `{data, layout, config}` for dots or a heatmap,
 * with the color bar, the size legend and the hover text. It is pure and holds no DOM, so Node tests hold the figure.
 * Brackets, strips, totals, dendrograms and label thinning are draw-annotations.js's (X4b), applied at the end of
 * buildFigure; the model's `pixels` and `annotations` fields are described there.
 *
 * **The model** (the panel builds it from utils/cell-gene-model.js; every word the user reads is passed in or comes from
 * utils/vocabulary.js):
 * ```
 * { mode: 'dots' | 'heatmap', swap?: boolean,
 *   groups: [{ label, n }],                       the cell axis, in order; `n` is the group's cells
 *   rows: [{ label, gapBefore?,                   the gene axis, in order; `gapBefore` empty positions before it
 *            section?: { index, title },          the row's section (needed when `own` is given)
 *            own?: { color?: { id, label }, size?: { id, label } } }],   a one-row section's own quantity
 *   color: { id, stat, layer?, detectAbove?, scaling, values, raw?, noExpressing?, colorscale, reversescale?,
 *            min?, max?, center?, title?, printValues? },
 *   size:  { id, stat, layer?, detectAbove?, values, dotMin?, dotMax?, smallest?, largest?, title? }
 *        | { none: sentence },                    No size: one dot size, the legend replaced by the sentence
 *   legend?: { colorBar?: boolean, sizeLegend?: boolean, strips?: boolean }, plotTitle?: string,
 *   outline?: { color, width }   the dots' outline, and the size legend's; absent means none; heatmap cells never have one
 *   dotOpacity?: number          the dots' opacity, 0.1 to 1 (1, opaque, when absent); the size legend's dots take the same
 *                                share of their own; a heatmap has none
 *   pendingText?: string,                         what a row still being read says (rows[].pending, CXG-18)
 *   view?: '3d', height?: { same: true, values, min?, max? } | { same: false, stat, layer?, detectAbove?, values, min?, max? },
 *   camera?: { eye, center?, up? }, zTitle?: string,    the 3D view (UX 6b, WP-12), see figure3d
 *   labels3d?: { side?, edges?, justify? } }           its labels' options (Plot options ▸ Axes, in 3D)
 * ```
 * A row with `pending: true` is a placeholder of a section still being read (CXG-18): its cells are drawn faint, with
 * `pendingText` in the hover, never as missing values. A strip of draw-annotations.js with a `legend` ({label, colour}
 * per level) gets a legend in the legend column, below the color bars and size legends (X5).
 * `values` are `rows x groups` Float64Arrays (`values[row * groups + group]`, NaN for no value) as the model's scale()
 * and setRow() write them; `values` of `color` are the values as displayed (scaled), `raw` the statistic as computed.
 *
 * **Which rows share a legend** (UX 3.3, Q1). Gene rows and a one-row section share the color bar when they show the
 * same quantity (`id`) or when a scaling is on, since 0-to-1 and z-score values are on one scale. Otherwise the section
 * gets its own color bar, titled with the section. A one-row section whose size is not the genes' size (`id`) gets its
 * own size legend likewise. The ids are the panel's: equal ids mean the same statistic, layer, threshold and scale.
 *
 * **Cost.** One pass over the matrix for the layout and one for the traces; nothing here grows faster than the cells
 * (a heatmap draws up to 400,000, CXG-17). Hover text is built per cell from strings made once per row and group.
 */
import { DEFAULT_FONT } from '../../utils/fonts.js';
import { formatFraction, isDistributionMode } from '../../utils/cell-gene-model.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { moreLine, moreHover } from '../../utils/legend-length.js';
import { PLOT_PALETTES, GAP_COLOUR, MODEBAR_REMOVE } from '../../utils/plot-theme.js';
import { arrayMin, arrayMax } from '../../utils/array-stats.js';
import { annotateFigure, matrixPixels, rowCoordinates, MODEBAR_PX } from './draw-annotations.js';
import { bars3d, footprintFromSize } from '../../utils/bars-3d.js';
import { CHAR_EM, esc, fmt, labelOptions3d, sceneFigure } from '../../utils/scene-3d.js';
import { sceneColourBar } from '../plot-utilities/colour-bar.js';
import { boxFigure } from './draw-box.js';
import { fitStripLegend } from './legend-fit.js';

const W = VOCABULARY.cellGene;

/** Dots are `scatter` up to this many, so a vector export stays vector; `scattergl` above (plan 1.7). */
const DOT_SVG_MAX = 5000;

const SMALLEST_DOT = 3;
const LARGEST_DOT = 20;
/** The largest dot fills its cell less DOT_GAP_PX, so neighbouring dots never touch, and is never under MIN_LARGEST_DOT. */
const DOT_GAP_PX = 2;
const MIN_LARGEST_DOT = 4;
/** The largest share of its cell a dot is drawn at (1000 %, Largest dot's typed ceiling). */
const MAX_DOT_SCALE = 10;
const ONE_SIZE = 9;
const REFERENCE_DOTS = 5;
/** The smallest reference dot of the size legend in px when the setting is absent: clearly visible, which the plot's smallest dot (3 px) is not. */
const LEGEND_DOT_MIN = 4;
/** A reference dot of the size legend takes at least this many px, so its label never meets the next dot's. */
const REFERENCE_LINE_PX = 16;
/** The figure's margins, px. */
const MARGIN = Object.freeze({ l: 10, r: 10, t: 10, b: 10 });
/**
 * A column of the matrix keeps at least this many px along the gene axis (a dot must be told apart from the next);
 * at a narrow width the bands give way first (fitMatrix).
 */
const MIN_COLUMN_PX = Object.freeze({ dots: 10, heatmap: 4 });
/** The widest a column of dots is drawn (px): fewer columns than the plot has room for keep this pitch, not stretch across it. */
const MAX_DOT_COLUMN_PX = 140;
/** Up to this many columns, every label is kept (a column is at least a label line high); a label line is this many em. */
const LABELLED_COLUMNS_MAX = 20;
const LABEL_LINE_EM = 1.25;
/** The plot takes the left of the figure and the legends stack in the column on its right, in paper units. */
const LEGEND_X = 0.83;
const PLOT_RIGHT = 0.78;
/** The legend column is at least this wide in px, so a narrow figure's legends stay readable (the plot gives way). */
const LEGEND_MIN_PX = 120;
const LEGEND_SLOT_MAX = 0.3;
/** The share of a legend slot its content fills (the rest is the gap to the next), and the least a colour bar or size legend is shrunk to for a long strip legend. */
const LEGEND_SLOT_FILL = 0.82;
const LEGEND_SLOT_FLOOR = 0.18;
/** Most columns a strip legend wraps into by itself, and the fewest characters a label keeps in one. */
const DEFAULT_HEIGHT = 600;
const MAIN = 'main';
/** A character's width in em, on average (as draw-annotations.js measures labels), and the most lines a title wraps to. */
const TITLE_LINES = 3;
/** A color bar: the px a line of its title takes, the least length left to the bar itself, and its padding (Plotly's ypad). */
const TITLE_LINE_PX = 17;
const BAR_MIN_PX = 20;
/** A colour bar is kept at least this tall (px, without its title) when the legend column is crowded: readable, with three ticks. */
const BAR_READABLE_PX = 64;
/** The least px between two ticks of a colour bar (nticks is set so no two are closer). */
const TICK_GAP_PX = 20;
/** The most of the column one colour bar may take to keep that height. */
const BAR_SLOT_MAX = 0.4;
const BAR_PAD_PX = 4;
/** A line of a strip's legend, in px: its levels are listed while they fit, then "+ N more". */
const LEGEND_LINE_PX = 15;
const PENDING_DOT = 5;

/** Plotly reads a little markup in titles, ticks and hover text, so a name holding `<` or `&` is escaped. */
const fmtCount = (n) => n.toLocaleString('en-US');
/** A statistic's value as text: a fraction in the fraction's format (`digits` decimals), any other as `fmt`. */
const fmtOf = (stat, digits = 2) => (stat === 'fraction_of_cells' ? (v) => formatFraction(v, digits) : fmt);

/** "Mean · X", "fraction of cells (> 0) · logged_counts": a quantity named by statistic, threshold and layer. */
function statisticTitle({ stat, layer, detectAbove }) {
    const threshold = (stat === 'fraction_of_cells' || stat === 'mean_expressing') && detectAbove != null ? ` (> ${fmt(detectAbove)})` : '';
    return `${W.statistic[stat]}${threshold}${layer ? ` · ${layer}` : ''}`;
}

/** The lines a colour bar's title, or a box's value axis, says of a quantity: its title, or the statistic with its unit and its scaling. */
export function colourLines(settings) {
    if (settings.title) return [settings.title];
    return [statisticTitle(settings), ...(settings.stat === 'zscore_mean' && W.unit[settings.stat] ? [W.unit[settings.stat]] : []),
        ...(settings.scaling === 'none' ? [] : [W.scaled[settings.scaling]])];
}

// --- which rows share which legend ------------------------------------------------------------------------------

function sizeKeyOf(model, row) {
    const own = row.own && row.own.size;
    return own && own.id !== model.size.id ? `s${row.section.index}` : MAIN;
}

/** The rows of each key, in first-appearance order: `[{ key, rows: [index], section }]`. */
function groupRows(rows, keyOf) {
    const byKey = new Map();
    for (let r = 0; r < rows.length; r++) {
        const key = keyOf(rows[r]);
        if (!byKey.has(key)) byKey.set(key, { key, rows: [], section: rows[r].section });
        byKey.get(key).rows.push(r);
    }
    return [...byKey.values()];
}

/** Lowest and highest finite value of `values` over the given rows; `[Infinity, -Infinity]` when there is none. */
function rangeOver(values, groups, rowIdx) {
    let lo = Infinity;
    let hi = -Infinity;
    for (const r of rowIdx) {
        const part = values.subarray(r * groups, (r + 1) * groups);
        const a = arrayMin(part);
        const b = arrayMax(part);
        if (a < lo) lo = a;
        if (b > hi) hi = b;
    }
    return [lo, hi];
}

/** The color range of a bar: the data's, Min and Max where set, symmetric about Center where set, never empty. */
function colourRange(values, groups, rowIdx, { min, max, center }) {
    let [lo, hi] = rangeOver(values, groups, rowIdx);
    if (min != null) lo = min;
    if (max != null) hi = max;
    if (!Number.isFinite(lo) || !Number.isFinite(hi)) [lo, hi] = [0, 1];
    if (center != null) {
        const half = Math.max(Math.abs(hi - center), Math.abs(center - lo));
        [lo, hi] = [center - half, center + half];
    }
    return hi > lo ? [lo, hi] : [lo - 0.5, lo + 0.5];
}

/**
 * The model's rows as the sections colourBars reads: one entry per one-row section that has a quantity of its own, and
 * the other rows (genes, and one-row sections on the genes' quantity) in a single entry with no `own`.
 */
function sectionsOf(rows) {
    const sections = [];
    let genes = null;
    rows.forEach((row, r) => {
        if (row.own && row.own.color) {
            sections.push({ title: row.section.title, rows: [r], own: row.own.color });
        } else {
            if (!genes) {
                genes = { title: '', rows: [] };
                sections.push(genes);
            }
            genes.rows.push(r);
        }
    });
    return sections;
}

/**
 * The color bars of a matrix: which rows share one, and its range. The drawing and the clustering (X2b: a cell's
 * position on its own bar) both read this, so they cannot disagree (UX 3.3, Q1).
 * - Under a scaling (0 to 1, z-score) every row is on one scale: one bar for all rows.
 * - Unscaled, a section with its own quantity (`own: {id, label}`) different from the genes' (`settings.id`) gets a bar
 *   of its own, titled with the section; every other row shares the genes' bar.
 * Every row is in exactly one bar. `lo` and `hi` skip NaN; Min, Max and Center of `settings` apply to the genes' bar.
 * @param {{values: Float64Array, rows: number, groups: number}} matrix - the displayed values
 * @param {{title: string, rows: number[], own?: {id: string, label: string}}[]} sections - `rows` are matrix rows
 * @param {{id: string, scaling: string, stat: string, layer?: string, detectAbove?: number, title?: string,
 *   min?: number, max?: number, center?: number}} settings
 * @returns {{key: string, rows: Int32Array, lo: number, hi: number, title: string, lines: string[]}[]}
 */
// export-unused-ok: X3a passes it to X2b's order() as bars
export function colourBars(matrix, sections, settings) {
    const groups = new Map();
    const add = (key, section, rowIdx) => {
        if (!groups.has(key)) groups.set(key, { key, section, rows: [] });
        for (const r of rowIdx) groups.get(key).rows.push(r);
    };
    for (const section of sections) {
        const own = section.own && settings.scaling === 'none' && section.own.id !== settings.id;
        add(own ? `s${section.title}\u0000${section.rows[0]}` : MAIN, section, section.rows);
    }
    return [...groups.values()].map((g) => {
        const isOwn = g.key !== MAIN;
        const lines = isOwn ? [g.section.title, g.section.own.label]
            : colourLines(settings);
        const rows = Int32Array.from(g.rows.sort((a, b) => a - b));
        const [lo, hi] = colourRange(matrix.values, matrix.groups, rows, isOwn ? {} : settings);
        return { key: g.key, rows, lo, hi, title: lines.join('<br>'), lines };
    });
}

/**
 * The color range the genes' bar is drawn over, `[lo, hi]` (Min, Max and Center of the model applied, as `colourBars` makes them): what an
 * automatic limit is, for the Values pop-over's boxes and thumbs. The same function the drawing uses, so they cannot differ.
 * @returns {[number, number]|null}
 */
export function drawnColourRange(model) {
    if (model && model.valueRange) return model.valueRange;          // Box and Violin over cells: the boxes' own range
    if (!model || !model.color || !model.color.values || !model.rows || !model.groups) return null;
    const bars = colourBars({ values: model.color.values, rows: model.rows.length, groups: model.groups.length }, sectionsOf(model.rows), model.color);
    const main = bars.find((bar) => bar.key === MAIN) || bars[0];
    return main ? [main.lo, main.hi] : null;
}

/** The model's rows, cells and legends as the traces need them. */
function prepare(model) {
    const { groups, rows, color } = model;
    const G = groups.length;
    // one rule for where rows go, the annotations' (gaps between sections skipped); no rows span nothing here
    const { pos, extent } = rowCoordinates(rows);
    const span = rows.length === 0 ? 0 : extent;

    const colour = colourBars({ values: color.values, rows: rows.length, groups: G }, sectionsOf(rows), color)
        .map((bar) => ({ key: bar.key, rows: Array.from(bar.rows), lines: bar.lines, lo: bar.lo, hi: bar.hi }));

    const sized = !model.size.none;
    const size = !sized ? [] : groupRows(rows, (row) => sizeKeyOf(model, row)).map((k) => {
        const own = k.key !== MAIN;
        const spec = model.size;
        const lines = own ? [k.section.title, rows[k.rows[0]].own.size.label] : spec.title ? [spec.title] : [statisticTitle(spec)];
        const [dataLo, dataHi] = rangeOver(spec.values, G, k.rows);
        const lo = !own && spec.dotMin != null ? spec.dotMin : dataLo;
        const hi = !own && spec.dotMax != null ? spec.dotMax : dataHi;
        return { ...k, lines, lo, hi };
    });
    return { G, pos, span, colour, size };
}

/**
 * The matrix's cell in px, as the figure lays it out: the pitch along the genes or along the groups, whichever is
 * smaller. The axes' domains are annotateFigure's (labels, brackets, strips, trees and totals take their room around the
 * matrix), so the layout is made once here without the traces, which do not move it.
 */
function cellPixels(model, P, th, right) {
    const base = { font: { size: th.fontSize || 12 }, margin: { ...MARGIN }, annotations: [], ...layoutAxes(model, P, th, right) };
    if (model.plotTitle) base.title = { text: esc(model.plotTitle) };
    const { layout } = annotateFigure({ data: [], layout: base, config: {} }, model, th);
    const pixels = model.pixels || { width: 900, height: DEFAULT_HEIGHT };
    const inner = { w: pixels.width - layout.margin.l - layout.margin.r, h: pixels.height - layout.margin.t - layout.margin.b };
    const pitch = (ax, px) => ((ax.domain[1] - ax.domain[0]) * px) / Math.max(Math.abs(ax.range[1] - ax.range[0]), 1);
    return Math.min(pitch(layout.xaxis, inner.w), pitch(layout.yaxis, inner.h));
}

/**
 * The smallest and largest dot in px. By default the largest fills a cell of the matrix (cellPixels) less DOT_GAP_PX,
 * so the dots follow the plot's size and the number of rows and groups (operator, 2026-11-23); the size legend draws
 * them smaller when its slot cannot hold them, and says so. `size.scale` (0.1 to 10) takes that share of the cell (over
 * 1 a dot is larger than its cell and overlaps its neighbours, operator 2026-11-25); a
 * `size.largest` in px (the px range of a link from before) is kept as it is. The smallest dot is never larger than the
 * largest.
 */
function dotRange(model, P, th, right) {
    const size = model.size;
    let largest = size.largest;
    if (!(largest > 0)) {
        const scale = size.scale > 0 ? Math.min(MAX_DOT_SCALE, size.scale) : 1;
        largest = Math.max(MIN_LARGEST_DOT, scale * (cellPixels(model, P, th, right) - DOT_GAP_PX));
    }
    return { smallest: Math.min(size.smallest > 0 ? size.smallest : SMALLEST_DOT, largest), largest };
}

/** The size legend's grey reference dots, at Dot opacity 1. */
const LEGEND_DOT_OPACITY = 0.55;

/** Dot opacity, 0.1 to 1; 1 when absent. */
function dotOpacityOf(model) {
    const v = model.dotOpacity;
    return typeof v === 'number' && Number.isFinite(v) ? Math.max(0.1, Math.min(1, v)) : 1;
}

/**
 * A bar's height under the height range (Values ▾ in 3D, `height.min`, `height.max`): the statistic limited to the range,
 * as a color is limited to its Min and Max. A bar of 0 is not drawn, so a Min above 0 does not raise it.
 */
function limited(h, range) {
    if (!Number.isFinite(h) || h === 0) return h;
    if (range.min !== undefined && h < range.min) return range.min;
    if (range.max !== undefined && h > range.max) return range.max;
    return h;
}

/**
 * The value the size legend starts at: the least value whose dot, as the legend draws it, is `minPx` wide. The dots keep their sizes;
 * only the legend skips the values whose dots are too small to see. When the whole range is at or above `minPx` it is the range's
 * own start. Found by inverting the same scale `diameterOf` draws, and never above the end of the range.
 */
function legendStart(lo, hi, smallest, largest, minPx) {
    if (!(hi > lo) || smallest >= minPx) return lo;
    if (largest <= minPx) return hi;
    return lo + ((minPx - smallest) / (largest - smallest)) * (hi - lo);
}

/** The steps Round values takes, times a power of ten (design cellgene-box-legend-083 B.2). */
const ROUND_STEPS = [1, 2, 2.5, 5];

/**
 * The values of a size legend's dots (design cellgene-box-legend-083 B.2), from `start` (legendStart's) to `hi`:
 *  - `value`: `count` values in equal steps of the value, ends included;
 *  - `area`: `count` values whose dots' areas are in equal steps (a diameter is a straight line in the value, so the
 *    squared diameters are), ends included;
 *  - `round`: the multiples of a step from {1, 2, 2.5, 5} x 10^k inside the range, the step whose number of multiples
 *    is nearest `count` (a tie: the fewer dots), at least two; the range's ends only when round themselves.
 * @param {{lo: number, hi: number, start: number, dStart: number, dHi: number, count: number, spacing?: string}} o -
 *   `dStart`, `dHi`: the drawn diameters at `start` and `hi`
 * @returns {number[]}
 */
// export-unused-ok: draw.js's size legend uses it; exported for the Node test (cell-gene-draw.test.mjs)
export function sizeLegendValues({ hi, start, dStart, dHi, count, spacing = 'value' }) {
    if (!(hi > start)) return [hi];
    const n = Math.max(2, count);
    if (spacing === 'round') {
        const rounded = roundValues(start, hi, n);
        if (rounded) return rounded;
    }
    if (spacing === 'area' && dHi > dStart) {
        const span = dHi * dHi - dStart * dStart;
        return Array.from({ length: n }, (_, j) => {
            if (j === 0) return start;
            if (j === n - 1) return hi;
            const d = Math.sqrt(dStart * dStart + (span * j) / (n - 1));
            return start + ((d - dStart) / (dHi - dStart)) * (hi - start);
        });
    }
    return Array.from({ length: n }, (_, j) => start + ((hi - start) * j) / (n - 1));
}

/** Round values (sizeLegendValues): the multiples of the best step, or null when no step has two inside the range. */
function roundValues(start, hi, want) {
    let best = null;
    const k0 = Math.floor(Math.log10(hi - start));
    for (let k = k0 - 3; k <= k0 + 1; k++) {
        for (const m of ROUND_STEPS) {
            const step = m * 10 ** k;
            const first = Math.ceil(start / step - 1e-9);
            const last = Math.floor(hi / step + 1e-9);
            const n = last - first + 1;
            if (n < 2) continue;
            const miss = Math.abs(n - want);
            // the nearest count; on a tie the fewer dots (the larger step)
            if (!best || miss < best.miss || (miss === best.miss && step > best.step)) best = { step, first, n, miss, m, k };
        }
    }
    if (!best) return null;
    // as many decimals as the step has, so 0.1 * 3 is written 0.3 and not 0.30000000000000004
    const digits = Math.max(0, -best.k + (best.m === 2.5 ? 1 : 0));
    return Array.from({ length: best.n }, (_, j) => Number(((best.first + j) * best.step).toFixed(digits)) + 0);
}

/** `count` of `list`, evenly picked, both ends kept (the room holds fewer dots than asked for). */
function keepEnds(list, count) {
    if (list.length <= count) return list;
    if (count < 2) return [list[list.length - 1]];
    return Array.from({ length: count }, (_, j) => list[Math.round((j * (list.length - 1)) / (count - 1))]);
}

/** A dot's diameter in px for a value on a size legend's range (dot_min to dot_max). */
function diameterOf(v, lo, hi, smallest, largest) {
    if (!(hi > lo)) return (smallest + largest) / 2;
    const t = v <= lo ? 0 : v >= hi ? 1 : (v - lo) / (hi - lo);
    return smallest + (largest - smallest) * t;
}

// --- hover text (CXG-15) ----------------------------------------------------------------------------------------

/** `(r, g, i) => text`: the group and its cells, the gene (or section and aggregation), each shown value. */
function describer(model, P, dots) {
    const { groups, rows, color, size } = model;
    const groupLine = groups.map((g) => `${esc(g.label)} · ${W.csv.cells}: ${fmtCount(g.n)}`);
    const rowLine = rows.map((r) => esc(r.section && r.own ? `${r.section.title} · ${r.label}` : r.label));
    const colourName = rows.map((r) => esc(r.own && r.own.color ? r.own.color.label : statisticTitle(color)));
    const sizeName = dots && !size.none ? rows.map((r) => esc(r.own && r.own.size ? r.own.size.label : statisticTitle(size))) : null;
    const scaled = color.scaling !== 'none';
    const scaledWord = W.scaled[color.scaling];
    const none = VOCABULARY.word.noValue;
    const unit = W.unit[color.stat] ? ` ${W.unit[color.stat]}` : '';        // a z-score is in SD

    return (r, g, i) => {
        const v = color.values[i];
        let colourText;
        if (!Number.isFinite(v)) {
            colourText = `${colourName[r]}: ${color.constant && color.constant[i] ? W.constantGene : none}`;
        } else {
            colourText = scaled
                ? color.raw ? `${colourName[r]}: ${fmt(color.raw[i])} (${scaledWord}: ${fmt(v)})` : `${colourName[r]} (${scaledWord}): ${fmt(v)}`
                : `${colourName[r]}: ${fmtOf(color.stat, 3)(v)}${unit}`;
            if (color.noExpressing && color.noExpressing[i]) colourText += ` (${W.noExpressingCells})`;
        }
        const sizeText = sizeName && Number.isFinite(size.values[i]) ? `<br>${sizeName[r]}: ${fmtOf(size.stat, 3)(size.values[i])}` : '';
        return `${groupLine[g]}<br>${rowLine[r]}<br>${colourText}${sizeText}`;
    };
}

// --- legends ----------------------------------------------------------------------------------------------------

/** Where the legend column starts, in paper units: LEGEND_X, or further left in a narrow figure (LEGEND_MIN_PX). */
function legendX(model, keepMin = true) {
    // the space Plot options sets for the legend column (WP-5a, model.legendLayout: plot-style.js cellGeneLegend)
    const space = model.legendLayout && model.legendLayout.space;
    if (space > 0) return Math.max(0.4, Math.min(0.95, 1 - space));
    if (!keepMin || !model.pixels || !(model.pixels.width > 0)) return LEGEND_X;
    return Math.min(LEGEND_X, 1 - LEGEND_MIN_PX / Math.max(model.pixels.width - 20, 1));
}

/** How many characters a line of the legend column holds at the figure's width; with no width known, any. */
function legendChars(model, th, x) {
    if (!model.pixels || !(model.pixels.width > 0)) return Infinity;
    const px = Math.max(model.pixels.width - 20, 1) * (1 - x);
    return Math.max(4, Math.floor(px / (CHAR_EM * (th.fontSize || 12))));
}

/**
 * A legend title fitted to the legend column: each of its lines wrapped at spaces to `chars` characters, at most
 * TITLE_LINES lines, a word or a last line too long cut with an ellipsis. Returns the markup and, when anything was cut,
 * the whole title for the hover (`full`, else null).
 * @param {string[]} lines
 * @param {number} chars
 * @param {number} [most] - the most lines it takes (TITLE_LINES, or fewer in a short slot; 0: no title, all in the hover)
 * @returns {{text: string, full: (string|null)}}
 */
function fitTitle(lines, chars, most = TITLE_LINES) {
    if (most < 1) return { text: '', full: lines.join(' · ') };
    const out = [];
    let cut = false;
    const push = (line) => {
        if (out.length < most) { out.push(line); return; }
        cut = true;
        const last = out[most - 1];
        out[most - 1] = `${last.slice(0, Math.max(chars - 1, 1))}…`;
    };
    for (const line of lines) {
        let now = '';
        for (const word of words(line)) {
            const w = word.length > chars ? `${word.slice(0, chars - 1)}…` : word;
            if (w !== word) cut = true;
            if (!now) now = w;
            else if (now.length + 1 + w.length <= chars) now = `${now} ${w}`;
            else { push(now); now = w; }
        }
        push(now);
    }
    if (cut && out.length === most && !out[most - 1].endsWith('…')) out[most - 1] = `${out[most - 1].slice(0, Math.max(chars - 1, 1))}…`;
    return { text: out.map(esc).join('<br>'), full: cut ? lines.join(' · ') : null };
}

/** The paper height a fitted title takes at the top of its slot: its lines, at most 45% of the slot. */
function titleRoomOf(model, entry, fitted) {
    const plotPx = Math.max(((model.pixels && model.pixels.height) || DEFAULT_HEIGHT) - 20, 1);
    const lines = fitted.text.split('<br>').length;
    return Math.min(entry.height * 0.45, (lines * LEGEND_LINE_PX + 4) / plotPx);
}

/** A line's words for wrapping: a bracketed part such as "(> 0)" is one word, so it never breaks inside. */
function words(line) {
    const out = [];
    let open = null;
    for (const w of String(line).split(' ')) {
        if (open !== null) {
            open = `${open} ${w}`;
            if (w.includes(')')) { out.push(open); open = null; }
        } else if (w.startsWith('(') && !w.includes(')')) {
            open = w;
        } else {
            out.push(w);
        }
    }
    if (open !== null) out.push(open);
    return out;
}

/** A transparent copy of a cut title over it, whose hover gives the whole title (Plotly titles have no hover). */
function titleHover(fitted, x, y, th) {
    return {
        name: 'legend title hover', xref: 'paper', yref: 'paper', x, y, xanchor: 'left', yanchor: 'top', showarrow: false,
        align: 'left', text: fitted.text, font: { color: 'rgba(0,0,0,0)' }, hovertext: esc(fitted.full), captureevents: true,
        hoverlabel: { bgcolor: th.bgColor, font: { color: th.textColor } }
    };
}

/**
 * Keep the matrix readable at a narrow width: while a column of it would get under MIN_COLUMN_PX along the gene axis,
 * give up, in order, the totals bar, then the groups' dendrogram (both stand beside the matrix along that axis), then
 * the legend column's minimum width. Returns the model drawn and what was given up ('totals', 'dendrogram', 'legend'),
 * which the panel says in its strip. Nothing changes with no width known. Cost: a few passes over the labels.
 */
function fitMatrix(model, P, dots, th) {
    if (!model.pixels || !(model.pixels.width > 0)) return { model, hidden: [], keepMin: true };
    const fontPx = th.fontSize || 12;
    // a plot of few columns keeps every gene's label: a column is at least a label's height (a plot of many columns thins its
    // labels by pixels instead, annotateFigure), so the bands and the legend's minimum width give way first
    const labelled = P.span <= LABELLED_COLUMNS_MAX ? fontPx * LABEL_LINE_EM : 0;
    const need = P.span * Math.max(MIN_COLUMN_PX[dots ? 'dots' : 'heatmap'], labelled);
    const legend = legendStack(model, P, dots, th).length > 0;
    let m = model;
    let keepMin = true;
    const hidden = [];
    const room = () => {
        const right = legend ? legendX(m, keepMin) - (LEGEND_X - PLOT_RIGHT) : 1;
        return matrixPixels(m, { right, fontPx, margin: MARGIN });
    };
    const ann = () => m.annotations || {};
    const steps = [
        ['totals', () => !!ann().totals, () => { m = { ...m, annotations: { ...ann(), totals: false } }; }],
        ['dendrogram', () => !!(ann().dendrograms && ann().dendrograms.groups && ann().dendrograms.groups.length),
            () => { m = { ...m, annotations: { ...ann(), dendrograms: { ...ann().dendrograms, groups: [] } } }; }],
        ['legend', () => legend && !m.swap && legendX(m, true) < LEGEND_X, () => { keepMin = false; }]
    ];
    for (const [name, applies, apply] of steps) {
        if (room() >= need) break;
        if (!applies()) continue;
        apply();
        hidden.push(name);
    }
    return { model: m, hidden, keepMin };
}

/** The room of one strip legend: its title fitted to the column, and how many of its levels the lines under it hold. */
function stripRoom(model, strip, entry) {
    const plotPx = Math.max(((model.pixels && model.pixels.height) || DEFAULT_HEIGHT) - 20, 1);
    const fitted = fitTitle([strip.title], entry.titleChars);
    const titleRoom = titleRoomOf(model, entry, fitted);
    const fit = Math.max(1, Math.floor(((entry.height - titleRoom) * plotPx) / LEGEND_LINE_PX));
    return { plotPx, fitted, titleRoom, fit, ...fitStripLegend(strip.legend, model.legendLayout || {}, { fit, chars: entry.chars }) };
}

/**
 * The legend column, top to bottom: one entry per color bar, then one per size legend (or the sentence that replaces it
 * under No size). `top` and `height` are paper fractions.
 */
function legendStack(model, P, dots, th, keepMin = true, without = []) {
    const x = legendX(model, keepMin);
    const chars = legendChars(model, th, x);
    const items = [];
    const wanted = (k) => !model.legend || model.legend[k] !== false;
    if (wanted('colorBar')) for (const k of P.colour) items.push({ kind: 'bar', key: k.key });
    if (dots && wanted('sizeLegend')) {
        if (model.size.none) items.push({ kind: 'none' });
        else for (const k of P.size) items.push({ kind: 'size', key: k.key });
    }
    const strips = (model.annotations && model.annotations.strips) || [];
    if (wanted('strips')) strips.forEach((strip, i) => { if (strip.legend && strip.legend.length && !without.includes(i)) items.push({ kind: 'strip', index: i }); });
    const plotPx = Math.max(((model.pixels && model.pixels.height) || DEFAULT_HEIGHT) - 20, 1);
    const reserve = MODEBAR_PX / plotPx;
    const total = 0.96 - reserve;
    const base = Math.min(LEGEND_SLOT_MAX, total / Math.max(items.length, 1));
    // a strip legend that lists more levels than its slot holds takes room from the colour bar and size legend (which draw
    // in a short slot) before it wraps into columns, so "Entries, at most" is not cut by the slot alone
    const slots = items.map(() => base);
    const cap = Math.max(1, (model.legendLayout && model.legendLayout.max) || Infinity);
    const wants = items.map((it) => {
        // a size legend with a set count asks for its dots' lines and its title (design B.2 "Count and room")
        if (it.kind === 'size') return sizeWant(model, P.size.find((k) => k.key === it.key), plotPx, total);
        if (it.kind !== 'strip') return 0;
        const lines = Math.min(strips[it.index].legend.length, cap);
        return Math.min(total, (lines * LEGEND_LINE_PX + TITLE_LINES * LEGEND_LINE_PX + 4) / plotPx / LEGEND_SLOT_FILL);
    });
    const needy = items.map((it, i) => wants[i] > base);
    if (needy.some(Boolean)) {
        const floor = Math.min(base, LEGEND_SLOT_FLOOR);
        // a colour bar is not crushed to make room for a long legend: it keeps a readable height (BAR_READABLE_PX and its title), and the
        // legend that wants more takes what is left (and wraps into columns or says "+ N more")
        const barMin = Math.min(BAR_SLOT_MAX, (BAR_READABLE_PX + TITLE_LINE_PX + 2 * BAR_PAD_PX) / plotPx / LEGEND_SLOT_FILL);
        // nor a size legend below its title's line and two dots
        const sizeMin = Math.min(BAR_SLOT_MAX, (TITLE_LINE_PX + 2 * REFERENCE_LINE_PX + 5) / plotPx / LEGEND_SLOT_FILL);
        const squeezed = (it) => Math.max(floor, it.kind === 'bar' ? barMin : it.kind === 'size' ? sizeMin : 0);
        const others = items.filter((_, i) => !needy[i]).length;
        const fits = others * base + wants.reduce((a, w, i) => a + (needy[i] ? w : 0), 0) <= total;
        const otherSlot = (it) => (fits ? base : squeezed(it));
        const othersTotal = items.reduce((a, it, i) => a + (needy[i] ? 0 : otherSlot(it)), 0);
        const left = Math.max(total - othersTotal, floor);
        const sumWant = wants.reduce((a, w, i) => a + (needy[i] ? w : 0), 0);
        items.forEach((it, i) => { slots[i] = needy[i] ? Math.max(fits ? base : floor, fits ? wants[i] : (left * wants[i]) / sumWant) : otherSlot(it); });
    }
    let top = 1 - reserve;
    items.forEach((it, i) => {
        it.top = top;
        top -= slots[i];
        it.height = slots[i] * LEGEND_SLOT_FILL;
        it.chars = chars;           // the characters of a line of the list
        it.titleChars = chars;      // of the title, which takes all the room to the right of a column moved left
        it.x = x;
        it.px = it.height * plotPx;
    });
    // "+ 19 more" with not one level listed says nothing: without it the other legends get its room
    const empty = items.filter((it) => it.kind === 'strip' && !stripRoom(model, strips[it.index], it).shown.length).map((it) => it.index);
    if (empty.length) return legendStack(model, P, dots, th, keepMin, [...without, ...empty]);
    return items;
}

/** The share of the column a size legend with a set count asks for (0: none, the equal share): its dots and title. */
function sizeWant(model, k, plotPx, total) {
    const count = model.size.legendCount;
    if (!(count >= 2) || !k) return 0;
    const titleLines = Math.min(TITLE_LINES, (k.lines && k.lines.length) || 1);
    const dotsPx = model.size.legendOrientation === 'horizontal'
        ? Math.max(REFERENCE_LINE_PX, (model.size.largest || LARGEST_DOT)) + REFERENCE_LINE_PX
        : count * REFERENCE_LINE_PX;
    return Math.min(total, (dotsPx + titleLines * TITLE_LINE_PX + 4) / plotPx / LEGEND_SLOT_FILL);
}

/**
 * A size legend's title and, when its dots are drawn 1:N, the note that says so, in `most` lines: the note on a line of its
 * own, or, where only one line is left, after the title on that line.
 * @returns {{fitted: object, noted: boolean}} `noted`: the note takes a line of its own, under the title
 */
function sizeTitle(k, entry, most, scale) {
    if (!(scale > 1) || most < 1) return { fitted: fitTitle(k.lines, entry.titleChars, most), noted: false };
    if (most > 1) return { fitted: fitTitle(k.lines, entry.titleChars, most - 1), noted: true };
    const note = W.legendScaled(scale);
    const room = entry.titleChars - note.length - 1;
    if (room < 8) return { fitted: fitTitle(k.lines, entry.titleChars, 0), noted: true };
    const fitted = fitTitle([k.lines.join(' · ')], room, 1);
    return { fitted: { ...fitted, text: `${fitted.text} ${esc(note)}`, name: 'size legend scale' }, noted: false };
}

const barOf = (stack, key) => stack.find((it) => it.kind === 'bar' && it.key === key);

/**
 * A color bar's title, as many lines as its slot holds above a bar of BAR_MIN_PX. Plotly takes a top title's height
 * from the bar's length; a title taller than the slot left it a negative length, and Plotly threw ("Something went
 * wrong with axis scaling") and drew nothing: the dots of a crowded legend column at a short plot (operator, 2026-11-23).
 */
function barTitle(entry, lines) {
    const fits = Math.floor((entry.px - 2 * BAR_PAD_PX - BAR_MIN_PX) / TITLE_LINE_PX);
    return fitTitle(lines, entry.titleChars, Math.max(0, Math.min(TITLE_LINES, fits)));
}

/** A Plotly color bar for one key, placed in its slot of the legend column. */
function colourBar(entry, lines, th) {
    const fitted = barTitle(entry, lines);
    const title = fitted.text;
    // the bar's own length, and a tick count that keeps every two ticks TICK_GAP_PX apart (Plotly's own count crowds a short bar)
    const titleLines = title ? title.split('<br>').length : 0;
    const barPx = entry.px - 2 * BAR_PAD_PX - titleLines * TITLE_LINE_PX;
    return {
        ...(title ? { title: { text: title, side: 'top', font: { color: th.textColor } } } : {}),
        nticks: Math.max(2, Math.floor(barPx / TICK_GAP_PX)),
        tickfont: { color: th.textColor },
        x: entry.x, xanchor: 'left', y: entry.top, yanchor: 'top', len: entry.height, lenmode: 'fraction', thickness: 12,
        ypad: BAR_PAD_PX, outlinewidth: 0
    };
}

/**
 * The size legend of one key: up to five reference dots from dot_min to dot_max, on a small subplot of its own; fewer
 * (at least two, the ends) when the slot is too short for each to have its line. The dots keep two lines of the slot;
 * the title takes the whole lines left above them (TITLE_LINE_PX each), so it never stands over the first dot's label.
 * Dots larger than two lines of the slot hold (the largest dot fills its cell) are drawn at 1:`scale`, said under the
 * title.
 */
function sizeLegendParts(model, k, entry, n, th) {
    if (model.size.legendOrientation === 'horizontal') return sizeLegendRow(model, k, entry, n, th);
    const { smallest = SMALLEST_DOT, largest = LARGEST_DOT } = model.size;
    const axisId = n + 2;
    const plotPx = Math.max(((model.pixels && model.pixels.height) || DEFAULT_HEIGHT) - 20, 1);
    const slotPx = entry.height * plotPx;
    const sized = !!model.pixels;
    const most = sized ? Math.max(0, Math.min(TITLE_LINES, Math.floor((slotPx - 4 - 2 * REFERENCE_LINE_PX) / TITLE_LINE_PX))) : TITLE_LINES;
    const roomOf = (lines) => slotPx - (lines ? lines * TITLE_LINE_PX + 4 : 0);
    // the scale the dots are drawn at: 1 while two of the largest fit under the title, else the least whole 1:N that does;
    // with Size legend dots set, while that many fit (each keeping at least its 16 px line), so a set count is drawn
    const set = model.size.legendCount >= 2 ? model.size.legendCount : 0;
    const fitLargest = Math.max(set ? Math.max(roomOf(most) / set, REFERENCE_LINE_PX) : roomOf(most) / 2, 1);
    const scale = sized && largest > fitLargest ? Math.ceil(largest / fitLargest) : 1;
    const { fitted, noted } = sizeTitle(k, entry, most, sized ? scale : 1);
    const titleLines = fitted.text ? fitted.text.split('<br>').length : 0;
    const lines = titleLines + (noted ? 1 : 0);
    const titleRoom = sized ? (slotPx - roomOf(lines)) / plotPx : titleRoomOf(model, entry, fitted);
    const drawn = { smallest: smallest / scale, largest: largest / scale };
    const linePx = Math.max(REFERENCE_LINE_PX, drawn.largest);
    // the minimum is the dot as the legend DRAWS it (a legend scaled down to fit its slot, 1:N, has smaller dots than the plot's): that is the
    // one the eye reads, so that is the one that must be visible
    const start = legendStart(k.lo, k.hi, drawn.smallest, drawn.largest, (model.size.legendMin > 0 ? model.size.legendMin : LEGEND_DOT_MIN));
    const collapsed = !(k.hi > start);                      // the range's dots are all too small for the legend's smallest: its one entry is the end
    // Size legend dots (legendCount): asked for, else up to REFERENCE_DOTS; as many as the slot holds, at least two
    const asked = model.size.legendCount >= 2 ? model.size.legendCount : REFERENCE_DOTS;
    const fit = sized ? Math.max(2, Math.floor(roomOf(lines) / linePx)) : Infinity;
    // Plot options' Columns (model.legendLayout): the dots fill the columns top to bottom, and the dots that one column cannot hold
    // wrap into more columns (as far as the legend column's width holds them) before any is left out, as the strip legend's levels do
    const fmtV = fmtOf(model.size.stat);
    const dStartOf = diameterOf(start, k.lo, k.hi, drawn.smallest, drawn.largest);
    const widest = collapsed ? [k.hi] : sizeLegendValues({ lo: k.lo, hi: k.hi, start, count: asked, spacing: model.size.legendSpacing, dStart: dStartOf, dHi: drawn.largest });
    const labelPx = widest.reduce((a, v) => Math.max(a, String(k.hi > k.lo ? fmtV(v) : fmtV(k.lo)).length), 0) * CHAR_EM * (th.fontSize || 12);
    const columnPx = sized && model.pixels.width > 0 ? Math.max(model.pixels.width - 20, 1) * (1 - entry.x - 0.01) : Infinity;
    const perColumnPx = drawn.largest / 2 + 2 + labelPx + 10;           // a column of dots: the dot, its gap and its label
    const widthMax = sized && Number.isFinite(columnPx) ? Math.max(1, Math.floor(columnPx / perColumnPx)) : 1;
    const setColumns = sized ? Math.max(1, (model.legendLayout && model.legendLayout.columns) || 1) : 1;
    // only a count the user set wraps: the automatic five stay in one column and give up dots in a short slot, as they always did
    const columns = Math.min(widthMax, Math.max(setColumns, set ? Math.min(Math.ceil(asked / fit), widthMax) : 1));
    const refs = collapsed ? [k.hi] : keepEnds(sizeLegendValues({
        lo: k.lo, hi: k.hi, start, count: Math.min(asked, fit * columns), spacing: model.size.legendSpacing,
        dStart: diameterOf(start, k.lo, k.hi, drawn.smallest, drawn.largest), dHi: drawn.largest
    }), fit * columns);
    const count = refs.length;
    const used = Math.max(1, Math.min(columns, count));
    const perColumn = Math.max(1, Math.ceil(count / used));
    const pitchPx = Math.min(perColumnPx * 1.25, columnPx / used);        // a column's width: the dot and its label, not stretched over the column
    const trace = {
        type: 'scatter', mode: 'markers+text', name: 'size legend', hoverinfo: 'skip', showlegend: false,
        xaxis: `x${axisId}`, yaxis: `y${axisId}`,
        x: refs.map((_, j) => (used > 1 ? Math.floor(j / perColumn) * pitchPx : 0)), y: refs.map((_, j) => (used > 1 ? j % perColumn : j)),
        text: refs.map((v) => (k.hi > k.lo ? fmtOf(model.size.stat)(v) : fmtOf(model.size.stat)(k.lo))), textposition: 'middle right', cliponaxis: false,
        marker: { size: refs.map((v) => diameterOf(v, k.lo, k.hi, drawn.smallest, drawn.largest)), color: th.axisColor, opacity: LEGEND_DOT_OPACITY * dotOpacityOf(model), line: model.outline ? { color: model.outline.color, width: model.outline.width } : { width: 0 } }
    };
    const axes = {
        // pixels, so the first dot stands under the title however wide the column is, and columns are one width apart (with no width known, units)
        [`xaxis${axisId}`]: { domain: [entry.x + 0.01, 1], range: Number.isFinite(columnPx) ? [-(drawn.largest / 2 + 2), columnPx - (drawn.largest / 2 + 2)] : [-0.6, 3], visible: false, fixedrange: true },
        [`yaxis${axisId}`]: { domain: [entry.top - entry.height, entry.top - titleRoom], range: [(used > 1 ? perColumn : count) - 0.5, -0.5], visible: false, fixedrange: true }
    };
    const title = {
        ...(fitted.name ? { name: fitted.name } : {}), xref: 'paper', yref: 'paper', x: entry.x, y: entry.top, xanchor: 'left', yanchor: 'top', showarrow: false,
        align: 'left', text: fitted.text, font: { color: th.textColor }, ...(fitted.full ? { hovertext: esc(fitted.full), captureevents: true } : {})
    };
    // the scale the dots are drawn at, on the title's last line
    const note = noted ? {
        name: 'size legend scale', xref: 'paper', yref: 'paper', x: entry.x, y: entry.top - (titleLines * TITLE_LINE_PX) / plotPx,
        xanchor: 'left', yanchor: 'top', showarrow: false, align: 'left', text: esc(W.legendScaled(scale)), font: { color: th.textColor }
    } : null;
    return { trace, axes, title, note };
}

/**
 * The size legend of one key in one row (Size legend orientation: Horizontal; design B.2): the dots' centres on one line,
 * the smallest on the left, each label centred under its dot, the title above. The pitch is the wider of the largest drawn
 * dot plus 4 px and the widest label plus 6 px; the dots are drawn 1:N until the row fits the column's width and the slot's
 * height (said under the title), and when the labels alone do not fit, fewer dots are drawn, both ends kept.
 */
function sizeLegendRow(model, k, entry, n, th) {
    const { smallest = SMALLEST_DOT, largest = LARGEST_DOT } = model.size;
    const axisId = n + 2;
    const fontPx = th.fontSize || 12;
    const plotPx = Math.max(((model.pixels && model.pixels.height) || DEFAULT_HEIGHT) - 20, 1);
    const sized = !!model.pixels;
    const slotPx = entry.height * plotPx;
    const columnPx = sized && model.pixels.width > 0 ? Math.max(model.pixels.width - 20, 1) * (1 - entry.x - 0.01) : Infinity;
    const most = sized ? Math.max(0, Math.min(TITLE_LINES, Math.floor((slotPx - 4 - 2 * REFERENCE_LINE_PX) / TITLE_LINE_PX))) : TITLE_LINES;
    const fmtV = fmtOf(model.size.stat);
    const labelPx = (v) => String(k.hi > k.lo ? fmtV(v) : fmtV(k.lo)).length * CHAR_EM * fontPx;
    const asked = model.size.legendCount >= 2 ? model.size.legendCount : REFERENCE_DOTS;
    const valuesAt = (drawn) => {
        const start = legendStart(k.lo, k.hi, drawn.smallest, drawn.largest, (model.size.legendMin > 0 ? model.size.legendMin : LEGEND_DOT_MIN));
        if (!(k.hi > start)) return [k.hi];
        return sizeLegendValues({ lo: k.lo, hi: k.hi, start, count: asked, spacing: model.size.legendSpacing,
            dStart: diameterOf(start, k.lo, k.hi, drawn.smallest, drawn.largest), dHi: drawn.largest });
    };
    // the scale: 1 while the largest dot and a label line fit under the title (with one line kept for it) and the row fits the column
    const heightRoom = Math.max(slotPx - (most ? TITLE_LINE_PX + 4 : 0) - REFERENCE_LINE_PX, 1);
    let scale = sized && largest > heightRoom ? Math.ceil(largest / heightRoom) : 1;
    let refs = valuesAt({ smallest: smallest / scale, largest: largest / scale });
    const set = model.size.legendCount >= 2;
    let perRow = Infinity;          // the dots one row holds, and the rows the set count wraps into
    let rows = 1;
    const widestLabel = () => refs.reduce((a, v) => Math.max(a, labelPx(v)), 0);
    if (refs.length > 1 && Number.isFinite(columnPx)) {
        const labelPitch = widestLabel() + 6;
        while (refs.length * Math.max(largest / scale + 4, labelPitch) > columnPx && largest / scale + 4 > labelPitch) scale += 1;
        refs = valuesAt({ smallest: smallest / scale, largest: largest / scale });
        const fits = Math.max(2, Math.floor(columnPx / Math.max(largest / scale + 4, widestLabel() + 6)));
        // a count the user set that one row cannot hold wraps into more rows (the mirror of the vertical legend's columns) while the slot holds them
        const rowPxAt = largest / scale + REFERENCE_LINE_PX + 2;
        const rowsHeld = set && sized ? Math.max(1, Math.floor((slotPx - (most ? TITLE_LINE_PX + 4 : 0) - rowPxAt) / rowPxAt) + 1) : 1;
        perRow = fits;
        rows = Math.max(1, Math.min(rowsHeld, Math.ceil(refs.length / fits)));
        refs = keepEnds(refs, fits * rows);
        perRow = Math.max(1, Math.ceil(refs.length / rows));       // the rows level: 4 and 4, not 6 and 2
    }
    const drawn = { smallest: smallest / scale, largest: largest / scale };
    const { fitted, noted } = sizeTitle(k, entry, most, sized ? scale : 1);
    const titleLines = fitted.text ? fitted.text.split('<br>').length : 0;
    const lines = titleLines + (noted ? 1 : 0);
    const titleRoom = sized ? (lines ? lines * TITLE_LINE_PX + 4 : 0) / plotPx : titleRoomOf(model, entry, fitted);
    const pitch = Math.max(drawn.largest + 4, widestLabel() + 6);
    const rowPx = drawn.largest + REFERENCE_LINE_PX + 2;           // the pitch of the rows: the largest dot and a label line
    const count = refs.length;
    // x in units of the pitch, y in px: the row's centres on y = 0, the largest dot's top at the top of the dots' domain
    const inRow = rows > 1 ? perRow : count;
    let lead = 0.01;                                      // the gap (paper) between the legend column's left edge and the axis
    let widthPx = columnPx;
    let units = Number.isFinite(columnPx) ? Math.max(widthPx / pitch, inRow) : count;
    // the dots spread evenly over the column's width (each in a cell of `spread` natural pitches, at most two) from the title's left edge to the right;
    // the axis then starts at the title's edge, so the first dot's left edge is the title's (operator, 2026-12-02)
    let spread = Number.isFinite(columnPx) ? Math.max(1, Math.min(2, units / inRow)) : 1;
    if (spread > 1) {
        lead = 0;
        widthPx = columnPx + 0.01 * Math.max(model.pixels.width - 20, 1);
        units = Math.max(widthPx / pitch, inRow);
        spread = Math.max(1, Math.min(2, units / inRow));
    }
    const first = diameterOf(refs[0], k.lo, k.hi, drawn.smallest, drawn.largest);
    const leftX = spread > 1 ? -0.5 + first / 2 / (widthPx / units) : 0;
    const spreadX = (j) => (spread > 1 ? leftX + j * spread : j);
    const roomPx = Math.max((entry.height - titleRoom) * plotPx, drawn.largest + REFERENCE_LINE_PX + (rows - 1) * rowPx);
    const trace = {
        type: 'scatter', mode: 'markers+text', name: 'size legend', hoverinfo: 'skip', showlegend: false,
        xaxis: `x${axisId}`, yaxis: `y${axisId}`,
        x: refs.map((_, j) => spreadX(rows > 1 ? j % perRow : j)), y: refs.map((_, j) => (rows > 1 ? -Math.floor(j / perRow) * rowPx : 0)),
        // the labels are the row's own trace below (on one line under the largest dot); here they are the dots' values
        text: refs.map((v) => (k.hi > k.lo ? fmtV(v) : fmtV(k.lo))), cliponaxis: false,
        marker: { size: refs.map((v) => diameterOf(v, k.lo, k.hi, drawn.smallest, drawn.largest)), color: th.axisColor, opacity: LEGEND_DOT_OPACITY * dotOpacityOf(model), line: model.outline ? { color: model.outline.color, width: model.outline.width } : { width: 0 } }
    };
    trace.mode = 'markers';
    // each label centred under its dot, all on one line just under the largest dot (Plotly offsets a marker's own text by
    // that marker's size, which would leave the labels of a row of growing dots at as many heights)
    const labels = {
        type: 'scatter', mode: 'text', name: 'size legend labels', hoverinfo: 'skip', showlegend: false,
        xaxis: `x${axisId}`, yaxis: `y${axisId}`, x: trace.x, y: trace.y.map((y) => y - drawn.largest / 2 - 2),
        text: trace.text, textposition: 'bottom center', cliponaxis: false
    };
    const axes = {
        [`xaxis${axisId}`]: { domain: [entry.x + lead, 1], range: [-0.5, units - 0.5], visible: false, fixedrange: true },
        [`yaxis${axisId}`]: { domain: [entry.top - entry.height, entry.top - titleRoom], range: [drawn.largest / 2 - roomPx, drawn.largest / 2], visible: false, fixedrange: true }
    };
    const title = {
        ...(fitted.name ? { name: fitted.name } : {}), xref: 'paper', yref: 'paper', x: entry.x, y: entry.top, xanchor: 'left', yanchor: 'top', showarrow: false,
        align: 'left', text: fitted.text, font: { color: th.textColor }, ...(fitted.full ? { hovertext: esc(fitted.full), captureevents: true } : {})
    };
    const note = noted ? {
        name: 'size legend scale', xref: 'paper', yref: 'paper', x: entry.x, y: entry.top - (titleLines * TITLE_LINE_PX) / plotPx,
        xanchor: 'left', yanchor: 'top', showarrow: false, align: 'left', text: esc(W.legendScaled(scale)), font: { color: th.textColor }
    } : null;
    return { trace, labels, axes, title, note };
}

/**
 * The legend of one strip: its factor as the title, then a swatch and the label of each level, as many as the slot
 * holds, the last line "+ N more" when they do not all fit.
 */
function stripLegendParts(model, strip, entry, n, th) {
    // Plot options' columns and cap (WP-5a, model.legendLayout): the levels fill the columns top to bottom, at most
    // `max` of them, and the last line says how many more there are
    const all = strip.legend;
    const { fitted, titleRoom, fit, columns, shown, more, keep } = stripRoom(model, strip, entry);
    const lines = shown.length + (more ? 1 : 0);
    const perColumn = Math.max(1, Math.ceil(lines / columns));
    const step = 6.6 / columns;
    const chars = Number.isFinite(entry.chars) && columns > 1 ? Math.max(3, Math.floor(entry.chars / columns) - 3) : Infinity;
    const cut = (label) => (label.length > chars ? `${label.slice(0, chars - 1)}…` : label);
    const cutAny = shown.some((e) => String(e.label).length > chars);
    // with the width known the x axis is in px: the swatches start under the title, and a column is as wide as its longest label
    const width = model.pixels && model.pixels.width > 0 ? Math.max(model.pixels.width - 20, 1) * (1 - entry.x - 0.01) : null;
    const widest = shown.reduce((a, e) => Math.max(a, cut(String(e.label)).length), more ? moreLine(more).length : 0);
    const pitch = width === null ? step : Math.min(width / columns, widest * CHAR_EM * (th.fontSize || 12) + 30);
    // the "+ N more" line says which levels it hides; when the room, not the number, cut the list, it says so
    const moreText = more ? moreHover(all.slice(shown.length).map((e) => String(e.label)), { join: '<br>', escape: esc, noRoom: shown.length < keep }) : '';
    const axisId = n + 2;
    const trace = {
        type: 'scatter', mode: 'markers+text', name: 'strip legend', hoverinfo: cutAny || more ? 'text' : 'skip',
        ...(cutAny || more ? { hovertext: [...shown.map((e) => (cutAny ? esc(String(e.label)) : '')), ...(more ? [moreText] : [])] } : {}), showlegend: false,
        xaxis: `x${axisId}`, yaxis: `y${axisId}`,
        x: Array.from({ length: lines }, (_, j) => Math.floor(j / perColumn) * pitch), y: Array.from({ length: lines }, (_, j) => j % perColumn),
        text: [...shown.map((e) => esc(cut(String(e.label)))), ...(more ? [esc(moreLine(more))] : [])], textposition: 'middle right', cliponaxis: false,
        marker: { symbol: 'square', size: 10, color: [...shown.map((e) => e.colour), ...(more ? ['rgba(0,0,0,0)'] : [])], line: { width: 0 } },
        textfont: { color: th.textColor }
    };
    const top = entry.top - titleRoom;
    const axes = {
        [`xaxis${axisId}`]: { domain: [entry.x + 0.01, 1], range: width === null ? [-0.6, 6] : [-5, width - 5], visible: false, fixedrange: true },
        [`yaxis${axisId}`]: { domain: [entry.top - entry.height, top], range: [Math.max(perColumn, fit) - 0.5, -0.5], visible: false, fixedrange: true }
    };
    const title = {
        name: 'strip legend title', xref: 'paper', yref: 'paper', x: entry.x, y: entry.top, xanchor: 'left', yanchor: 'top', showarrow: false,
        align: 'left', text: fitted.text, font: { color: th.textColor }, ...(fitted.full ? { hovertext: esc(fitted.full), captureevents: true } : {})
    };
    return { trace, axes, title };
}

/**
 * The Group legend of Box and Violin (Group, over genes): the strip legend's drawer in the legend column, so `Columns`,
 * `Entries, at most` and `+ N more` apply unchanged.
 * @param {object} model - the box model (`pixels`, `legendLayout`)
 * @param {{title: string, entries: {label: string, colour: string}[]}} legend
 */
// export-unused-ok: draw-box.js draws the Group legend with it
export function boxLegendParts(model, legend, th) {
    const x = legendX(model);
    const plotPx = Math.max(((model.pixels && model.pixels.height) || DEFAULT_HEIGHT) - 20, 1);
    const top = 1 - MODEBAR_PX / plotPx;
    const chars = legendChars(model, th, x);
    const entry = { top, height: Math.max(top - 0.04, 0.1), x, chars, titleChars: chars };
    return stripLegendParts(model, { title: legend.title, legend: legend.entries }, entry, 0, th);
}

/** The hover of a placeholder cell (CXG-18): the group, the row, and what is being read. */
function pendingHover(model) {
    const said = esc(model.pendingText || '');
    return (r, g) => `${esc(model.groups[g].label)}<br>${esc(model.rows[r].label)}<br>${said}`;
}

// --- axes -------------------------------------------------------------------------------------------------------

/**
 * Every tick is given here; annotateFigure (draw-annotations.js) keeps the labels that fit the axis's pixels, so Plotly
 * measures tens of labels, not thousands. The hover still names every cell.
 */
function axisOf(ticks, labels, extent, th, extra, pad = 0) {
    return {
        tickvals: ticks, ticktext: labels, range: [-0.5 - pad, Math.max(extent, 1) - 0.5 + pad], zeroline: false, automargin: true,
        gridcolor: th.gridColor, linecolor: th.axisColor, tickcolor: th.axisColor, ...extra
    };
}

/** How far, in cells, the largest dot reaches past its cell on each side: 0 up to a full cell. */
function overflowOf(model) {
    const size = model.mode === 'dots' && model.size && !model.size.none ? model.size : null;
    return size && size.scale > 1 ? (Math.min(MAX_DOT_SCALE, size.scale) - 1) / 2 : 0;
}

/**
 * Where the matrix's right edge is (paper units) when its columns would be wider than MAX_DOT_COLUMN_PX: a few columns of dots
 * (two one-row sections) are not stretched across the plot, the plot is as wide as they need, and the legend follows it
 * (`buildFigure`). A heatmap's cells fill the plot, and swapped axes (genes down the side) keep the full height.
 */
function cappedRight(model, P, th, right) {
    if (model.mode !== 'dots' || model.swap || !model.pixels || !(model.pixels.width > 0)) return right;
    const along = matrixPixels(model, { right, fontPx: th.fontSize || 12, margin: MARGIN });
    const cells = Math.max(P.span, 1) + 2 * overflowOf(model);
    const cap = cells * MAX_DOT_COLUMN_PX;
    if (!(along > cap)) return right;
    return right - (along - cap) / Math.max(model.pixels.width - MARGIN.l - MARGIN.r, 1);
}

function layoutAxes(model, P, th, right) {
    const groupTicks = model.groups.map((_, g) => g);
    const groupLabels = model.groups.map((g) => esc(g.label));
    const rowLabels = model.rows.map((r) => (r.own ? `<i>${esc(r.label)}</i>` : esc(r.label)));
    // no grid lines, in dots and in a heatmap (operator, 2026-11-23); dots larger than their cell (Largest dot over 100 %)
    // get room at the matrix's edges, so the plot area does not cut the outer ones (half the overflow, in cells)
    const pad = overflowOf(model);
    const group = axisOf(groupTicks, groupLabels, P.G, th, { showgrid: false }, pad);
    const gene = axisOf(P.pos, rowLabels, P.span, th, { showgrid: false }, pad);
    const flip = (axis) => ({ ...axis, range: [axis.range[1], axis.range[0]] });
    // the first group, or the first gene when swapped, is at the top; genes on x are read from above, at an angle
    return model.swap
        ? { xaxis: { ...group, domain: [0, right] }, yaxis: { ...flip(gene), domain: [0, 1] } }
        : { xaxis: { ...gene, domain: [0, right], side: 'top', tickangle: -90 }, yaxis: { ...flip(group), domain: [0, 1] } };
}

// --- dots -------------------------------------------------------------------------------------------------------

function dotTraces(model, P, stack, th) {
    const { color, size, swap } = model;
    const G = P.G;
    const smallest = size.none ? ONE_SIZE : size.smallest != null ? size.smallest : SMALLEST_DOT;
    const largest = size.none ? ONE_SIZE : size.largest != null ? size.largest : LARGEST_DOT;
    const describe = describer(model, P, true);
    const sizeSpec = new Map(P.size.map((k) => [k.key, k]));
    const sizeKey = P.size.length ? model.rows.map((row) => sizeKeyOf(model, row)) : null;

    let total = 0;
    const traces = P.colour.map((k) => {
        const x = [];
        const y = [];
        const sizes = [];
        const colours = [];
        const text = [];
        for (const r of k.rows) {
            const spec = sizeKey ? sizeSpec.get(sizeKey[r]) : null;
            for (let g = 0; g < G; g++) {
                const i = r * G + g;
                const c = color.values[i];
                if (!Number.isFinite(c)) continue;
                let d = ONE_SIZE;
                if (spec) {
                    const s = size.values[i];
                    if (!Number.isFinite(s)) continue;
                    d = diameterOf(s, spec.lo, spec.hi, smallest, largest);
                }
                x.push(swap ? g : P.pos[r]);
                y.push(swap ? P.pos[r] : g);
                sizes.push(d);
                colours.push(c);
                text.push(describe(r, g, i));
            }
        }
        total += x.length;
        const entry = barOf(stack, k.key);
        // Dot opacity, opaque by default: Plotly draws a marker with sizes per point at 0.7 unless told
        const marker = { size: sizes, color: colours, colorscale: color.colorscale, cmin: k.lo, cmax: k.hi, showscale: Boolean(entry), opacity: dotOpacityOf(model) };
        if (color.reversescale) marker.reversescale = true;
        if (model.outline) marker.line = { color: model.outline.color, width: model.outline.width };
        if (entry) marker.colorbar = colourBar(entry, k.lines, th);
        return { type: 'scatter', mode: 'markers', x, y, text, hoverinfo: 'text', showlegend: false, marker };
    });
    const pending = pendingRows(model);
    if (pending.length) {
        const hover = pendingHover(model);
        const x = [];
        const y = [];
        const text = [];
        for (const r of pending) {
            for (let g = 0; g < G; g++) {
                x.push(swap ? g : P.pos[r]);
                y.push(swap ? P.pos[r] : g);
                text.push(hover(r, g));
            }
        }
        traces.push({ type: 'scatter', mode: 'markers', name: 'rows being read', x, y, text, hoverinfo: 'text', showlegend: false,
            marker: { size: PENDING_DOT, symbol: 'circle-open', color: th.axisColor, opacity: 0.6 } });
        total += x.length;
    }
    const type = total > DOT_SVG_MAX ? 'scattergl' : 'scatter';
    for (const t of traces) if (t.name !== 'rows being read') t.type = type;
    return traces;
}

/** The rows still being read (CXG-18). */
function pendingRows(model) {
    const out = [];
    model.rows.forEach((row, r) => { if (row.pending) out.push(r); });
    return out;
}

// --- heatmap ----------------------------------------------------------------------------------------------------

function blank(rows, cols) {
    return Array.from({ length: rows }, () => new Array(cols).fill(NaN));
}

/**
 * The heatmap's traces. Each colour layer is drawn as one trace per RUN of rows that sit a position apart (a section, or
 * sections with no gap between them): Plotly draws a heatmap's cells contiguous, so a gap between sections is the empty
 * space between two traces, and it can be any fraction of a column (the Gap setting).
 */
function heatmapTraces(model, P, stack, th) {
    const { color, swap } = model;
    const G = P.G;
    const groupAt = Array.from({ length: G }, (_, k) => k);
    const describe = describer(model, P, false);
    const noValue = [];
    const pending = new Set(pendingRows(model));

    /** Runs of the rows `list` (ascending): [{rows: [...], at: [...positions]}], a new run where the next row is not one position on. */
    const runsOf = (list) => {
        const runs = [];
        for (const r of [...list].sort((a, b) => a - b)) {
            const last = runs[runs.length - 1];
            if (last && Math.abs(P.pos[r] - last.at[last.at.length - 1] - 1) < 1e-9) { last.rows.push(r); last.at.push(P.pos[r]); }
            else runs.push({ rows: [r], at: [P.pos[r]] });
        }
        return runs;
    };
    /** A trace over one run: cell (row r, group g) is `fill(r, g)`'s [value, text] or nothing. */
    const over = (run, fill, extra) => {
        const n = run.rows.length;
        const Y = swap ? n : G;
        const X = swap ? G : n;
        const z = blank(Y, X);
        const text = Array.from({ length: Y }, () => new Array(X));
        run.rows.forEach((r, c) => {
            for (let g = 0; g < G; g++) {
                const cell = fill(r, g);
                if (!cell) continue;
                const yy = swap ? c : g;
                const xx = swap ? g : c;
                z[yy][xx] = cell[0];
                text[yy][xx] = cell[1];
            }
        });
        return { type: 'heatmap', x: swap ? groupAt : run.at, y: swap ? run.at : groupAt, z, text, hoverinfo: 'text', hoverongaps: false, ...extra };
    };

    // every layer spans every run of the matrix (its cells are empty where it holds none): a gap between sections is the space
    // between two runs
    const runs = runsOf(Array.from(P.pos, (_, r) => r));
    const layers = [];
    P.colour.forEach((k) => {
        const entry = barOf(stack, k.key);
        const mine = new Set(k.rows);
        runs.forEach((run, n) => {
            const trace = over(run, (r, g) => {
                if (!mine.has(r)) return null;
                const i = r * G + g;
                const v = color.values[i];
                if (Number.isFinite(v)) return [v, describe(r, g, i)];
                if (!pending.has(r)) noValue.push(r, g, describe(r, g, i));
                return null;
            }, { colorscale: color.colorscale, zmin: k.lo, zmax: k.hi, showscale: Boolean(entry) && n === 0 });
            if (color.reversescale) trace.reversescale = true;
            if (entry && n === 0) trace.colorbar = colourBar(entry, k.lines, th);
            if (color.printValues) trace.texttemplate = '%{z:.2~f}';
            layers.push(trace);
        });
    });

    if (noValue.length) {
        const cells = new Map();
        for (let j = 0; j < noValue.length; j += 3) cells.set(noValue[j] * G + noValue[j + 1], noValue[j + 2]);
        const missingRows = new Set(noValue.filter((_, j) => j % 3 === 0));
        for (const run of runs.filter((u) => u.rows.some((r) => missingRows.has(r)))) {
            layers.push(over(run, (r, g) => (cells.has(r * G + g) ? [1, cells.get(r * G + g)] : null),
                { showscale: false, colorscale: [[0, GAP_COLOUR], [1, GAP_COLOUR]], zmin: 0, zmax: 1 }));
        }
    }
    if (pending.size) {
        const hover = pendingHover(model);
        for (const run of runs.filter((u) => u.rows.some((r) => pending.has(r)))) {
            layers.push(over(run, (r, g) => (pending.has(r) ? [1, hover(r, g)] : null),
                { name: 'rows being read', showscale: false, colorscale: [[0, th.gridColor], [1, th.gridColor]], zmin: 0, zmax: 1, opacity: 0.6 }));
        }
    }
    return layers;
}

/**
 * The 3D figure (UX 6b): one `mesh3d` of bars (utils/bars-3d.js), genes along x and groups along y (swapped with Swap
 * axes), the height up. Colour, height and, in dots, Size (the footprint's area, footprintFromSize) are all shown. A
 * missing value is not drawn, nor is a bar of height 0; a row being read (CXG-18) has no bar yet. Under a scaling every
 * row shares one colour range; unscaled, a one-row section with a quantity of its own is coloured by where it lies on
 * its own bar, as the clustering reads it, and its hover gives its own value. Dendrograms, strips, brackets, totals,
 * printed values and the size legend are not drawn (the panel's strip says so); the order still applies.
 */
const UIREVISION_3D = 'cgene-3d';

function figure3d(model, th) {
    const dots = model.mode === 'dots';
    const P = prepare(dots ? model : { ...model, size: { none: true } });
    const { groups, rows, color, size, swap } = model;
    const G = P.G;
    const R = rows.length;
    const height = model.height || { same: true, values: color.values };
    const main = P.colour.find((k) => k.key === MAIN) || P.colour[0];
    const rangeOf = new Map();
    for (const k of P.colour) for (const r of k.rows) rangeOf.set(r, k);
    const sizeKey = dots && P.size.length ? new Map(P.size.map((k) => [k.key, k])) : null;

    const n = R * G;
    const xs = new Float64Array(n);
    const ys = new Float64Array(n);
    const heights = new Float64Array(n);
    const values = new Float64Array(n);
    const footprint = sizeKey ? new Float64Array(n) : null;
    const hover = new Array(n);
    const describe = describer(model, P, dots);
    const heightLine = height.same ? W.view3d.heightAsColor : `${W.view3d.height} · ${esc(statisticTitle(height))}`;
    for (let r = 0; r < R; r++) {
        const bar = rangeOf.get(r) || main;
        const sk = sizeKey ? sizeKey.get(sizeKeyOf(model, rows[r])) : null;
        for (let g = 0; g < G; g++) {
            const i = r * G + g;
            xs[i] = swap ? g : P.pos[r];
            ys[i] = swap ? P.pos[r] : g;
            const h = height.values[i];
            heights[i] = rows[r].pending ? NaN : limited(h, height);
            const v = color.values[i];
            // a section on its own bar: its place on that bar, on the main bar's range (one mesh, one colour scale)
            values[i] = bar === main || !(bar.hi > bar.lo) ? v : main.lo + ((v - bar.lo) / (bar.hi - bar.lo)) * (main.hi - main.lo);
            if (footprint) footprint[i] = sk ? footprintFromSize(size.values[i], sk.hi) : 1;
            if (Number.isFinite(h) && Number.isFinite(v)) {
                const [groupLine, rowLine, ...rest] = describe(r, g, i).split('<br>');
                const ownHeight = height.same ? heightLine : `${heightLine}: ${fmt(h)}`;
                hover[i] = [rowLine, groupLine, ...rest, ownHeight].join('<br>');
            }
        }
    }
    // the names as they are: gl3d draws tick text literally, so an escaped '<' would show as '&lt;'; sceneLabels escapes
    // them for the annotations, which Plotly reads as markup (and decodes)
    const geneLabels = rows.map((row) => String(row.label));
    const groupLabels = groups.map((grp) => String(grp.label));
    const legendOn = !model.legend || model.legend.colorBar !== false;
    const v3 = model.view3d || {};
    // the Cell Plot's colour bar (plot-utilities/colour-bar.js): its title runs along the bar, in the plot's font
    const colorbar = legendOn ? sceneColourBar(th, main.lines.map(esc).join(' · ')) : null;
    const built = bars3d({
        xs, ys, heights, footprint, hover,
        // in dots the footprint's area is Size; in a heatmap every bar has Plot options' footprint
        ...(!footprint && Number.isFinite(v3.footprint) ? { fill: v3.footprint } : {}),
        colour: { kind: 'continuous', values, colorscale: color.colorscale, cmin: main.lo, cmax: main.hi, ...(colorbar ? { colorbar } : {}) }
    });
    const trace = built.trace;
    if (color.reversescale) trace.reversescale = true;
    trace.name = 'bars';

    // x:y by the bar counts (clamped), z a share of the longer side (sceneFigure)
    const genePositions = rows.map((_, r) => P.pos[r]);
    const groupPositions = groups.map((_, g) => g);
    const labelOpts = labelOptions3d(model);
    const geneSpec = { labels: geneLabels, positions: genePositions, extent: P.span, title: esc(W.view3d.genes), show: labelOpts.show.genes };
    const groupSpec = { labels: groupLabels, positions: groupPositions, extent: G, title: esc(W.view3d.groups), show: labelOpts.show.groups };
    const zTitle = v3.zTitle || model.zTitle || (height.same ? main.lines.join(' · ') : statisticTitle(height));
    const fig = sceneFigure({ bars: trace, zRange: built.zRange, x: swap ? groupSpec : geneSpec, y: swap ? geneSpec : groupSpec, zTitle: esc(zTitle), th,
        camera: model.camera, title: model.plotTitle, labelOptions: labelOpts, uirevision: UIREVISION_3D,
        view3d: { box: v3.box, lighting: v3.lighting, zTickCount: v3.zTickCount } });
    return { data: fig.data, layout: fig.layout, config: fig.config, hidden: [], bars: built.drawn, labels3d: fig.labels3d };
}

// --- the figure -------------------------------------------------------------------------------------------------

/**
 * @param {object} model - see the top of this file
 * @param {{bgColor: string, gridColor: string, axisColor: string, textColor: string, fontFamily?: string, fontSize?: number}}
 *   [theme] - the plot's resolved colors (plot-theme.js: PLOT_PALETTES or plotColour of the panel's settings); light by default
 * @returns {{data: object[], layout: object, config: object, hidden: string[]}} `hidden`: what a narrow width gave up
 *   so each column of the matrix keeps MIN_COLUMN_PX ('totals', 'dendrogram', 'legend'; fitMatrix). With `view: '3d'`
 *   the figure is figure3d's (one mesh3d in a scene), with `bars` the bars drawn
 */
// export-unused-ok: X3a draws the panel with it
export function buildFigure(given, theme) {
    if (isDistributionMode(given.mode)) return boxFigure(given, { ...PLOT_PALETTES.light, ...theme });
    if (given.mode !== 'dots' && given.mode !== 'heatmap') throw new Error(`unknown mode ${given.mode}`);
    const dots = given.mode === 'dots';
    if (dots && !given.size) throw new Error('dots need a size or a No size sentence');
    const th = { ...PLOT_PALETTES.light, ...theme };
    if (given.view === '3d') return figure3d(given, th);
    const P = prepare(dots ? given : { ...given, size: { none: true } });
    const fitted = fitMatrix(given, P, dots, th);
    const { hidden, keepMin } = fitted;
    const stack = legendStack(fitted.model, P, dots, th, keepMin);
    const full = stack.length ? stack[0].x - (LEGEND_X - PLOT_RIGHT) : 1;
    const right = cappedRight(fitted.model, P, th, full);
    // the legend column follows a plot that was narrowed (unless Plot options set the space for it)
    if (right < full && !(fitted.model.legendLayout && fitted.model.legendLayout.space > 0)) {
        for (const entry of stack) { entry.x -= full - right; entry.titleChars = legendChars(fitted.model, th, entry.x); }
    }
    const model = dots && !fitted.model.size.none
        ? { ...fitted.model, size: { ...fitted.model.size, ...dotRange(fitted.model, P, th, right) } } : fitted.model;

    const data = dots ? dotTraces(model, P, stack, th) : heatmapTraces(model, P, stack, th);
    const layout = {
        paper_bgcolor: th.bgColor, plot_bgcolor: th.bgColor, showlegend: false, hovermode: 'closest',
        font: { family: th.fontFamily || DEFAULT_FONT, size: th.fontSize || 12, color: th.textColor },
        margin: { ...MARGIN }, annotations: [],
        ...layoutAxes(model, P, th, right)
    };
    if (model.plotTitle) layout.title = { text: esc(model.plotTitle), font: { color: th.textColor } };

    let sized = 0;
    for (const entry of stack) {
        if (entry.kind === 'strip') {
            const parts = stripLegendParts(model, model.annotations.strips[entry.index], entry, sized++, th);
            data.push(parts.trace);
            Object.assign(layout, parts.axes);
            layout.annotations.push(parts.title);
        } else if (entry.kind === 'size') {
            const parts = sizeLegendParts(model, P.size.find((k) => k.key === entry.key), entry, sized++, th);
            data.push(parts.trace);
            if (parts.labels) data.push(parts.labels);
            Object.assign(layout, parts.axes);
            layout.annotations.push(parts.title);
            if (parts.note) layout.annotations.push(parts.note);
        } else if (entry.kind === 'bar') {
            const fitted = barTitle(entry, P.colour.find((k) => k.key === entry.key).lines);
            if (fitted.full) layout.annotations.push(titleHover(fitted, entry.x, entry.top, th));
        } else if (entry.kind === 'none') {
            layout.annotations.push({
                xref: 'paper', yref: 'paper', x: entry.x, y: entry.top, xanchor: 'left', yanchor: 'top', showarrow: false,
                align: 'left', width: Number.isFinite(entry.titleChars) ? Math.max(60, Math.round(entry.titleChars * CHAR_EM * (th.fontSize || 12))) : 170, text: model.size.none, font: { color: th.textColor }
            });
        }
    }
    const config = { responsive: true, displaylogo: false, modeBarButtonsToRemove: [...MODEBAR_REMOVE] };
    const figure = annotateFigure({ data, layout, config }, model, th);
    // what a narrow width gave up for the matrix, for the panel's strip
    figure.hidden = hidden;
    return figure;
}
