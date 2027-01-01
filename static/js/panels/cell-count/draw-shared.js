/**
 * What the count plot's drawings share (split out of draw.js so the pie's own module can use it without an import
 * cycle): the text helpers, the value and its words, the hover, the level labels and colours, the bins' places and the
 * base layout. Pure functions of the config, the table and the panel's options.
 */
import { shareText } from '../cell-grouping/group-rows.js';
import { binSpacingOf, heightValues, shareValues, measureValues, levelLabelsOf, levelsAt } from '../../utils/count-plot-model.js';
import { formatFraction } from '../../utils/cell-gene-model.js';
import { parseLevelId, RESERVED } from '../../utils/level-id.js';
import { tableLevelColour } from '../../utils/grouping-colours.js';
import { plotlyText } from '../../utils/escape-html.js';
import { VOCABULARY } from '../../utils/vocabulary.js';

const P = VOCABULARY.phrase;

// a name as Plotly's text: tags, entities and %{...} are literal (utils/escape-html.js); this plot also writes `>` as an entity
export const esc = (s) => plotlyText(s).replace(/>/g, '&gt;');
/** Facts about a figure that are not Plotly's (the colours the levels were drawn in, what a pie collected): on it, but not in it, so it serialises and exports as it did. */
export const attach = (fig, facts) => { for (const [key, value] of Object.entries(facts)) Object.defineProperty(fig, key, { value, enumerable: false }); return fig; };
export const num = (v) => (Number.isInteger(v) ? v.toLocaleString('en-US') : String(Number(v.toPrecision(4))));
/** The measure statistics that are fractions (0 to 1). */
const FRACTION_STATS = Object.freeze(['fraction_of_cells']);
/** A fraction (0 to 1) as text: hover and labels read `0.25`, `0.342` (utils/cell-gene-model.js formatFraction). */
export const frac = (f) => formatFraction(f, 3);
export const measureShow = (stat) => (FRACTION_STATS.includes(stat) ? frac : num);
/** The `exponentformat` of an axis or a colour bar of fractions: ticks as Plotly rounds them, to the step between two, a small one written `0.0002` and not `200μ`. */
export const FRACTION_TICKS = 'none';
export const axisOf = (table, input) => table.axes.findIndex((a) => a.input === input);

// --- what is drawn: the value and its words --------------------------------------------------------------------------

/** The kind of value a height or a color shows and the base of its share. */
export function valueOf(config) {
    const v = config.value || { kind: 'count' };
    return { kind: v.kind, base: v.of || 'all' };
}

/**
 * The numbers a bar's height or a rectangle's color shows, with the axis title and the format that go with them.
 * @returns {{kind: string, values: ArrayLike<number>|null, title: string, show: (v: number) => string, fraction: boolean}}
 */
export function valueSpec(config, table, opts) {
    const { kind, base } = valueOf(config);
    const { words, inputNames } = opts;
    if (kind === 'share') return { kind, values: heightValues(config, table), title: words.share(base, inputNames), show: frac, fraction: true };
    if (kind === 'measure') {
        const values = heightValues(config, table);
        if (!values) throw new Error('A measure height needs the grid\'s measure block and the config\'s measure.');
        return { kind, values, title: words.measure(config.measure.stat, opts.measureSource, config.measure.above),
            show: measureShow(config.measure.stat), fraction: FRACTION_STATS.includes(config.measure.stat) };
    }
    if (kind === 'top_level') return { kind, values: null, title: words.topLevel(inputNames.factor), show: num, fraction: false };
    return { kind: 'count', values: heightValues(config, table), title: words.count, show: num, fraction: false };
}

/**
 * Whether a tile without cells is a real 0 of the colour's statistic (a count, a share, a sum) and so is drawn in the
 * scale's 0 colour; the others (mean, SD, fraction of cells, z-score) are undefined with no cells and the tile stays empty.
 */
export function zeroIsValue(config, spec) {
    return spec.kind === 'count' || spec.kind === 'share' || (spec.kind === 'measure' && config.measure.stat === 'sum');
}

/** The hover line of a zero tile whose statistic the table has no number for: "Fraction: 0", "sum of score: 0". */
export function zeroLine(config, spec, opts) {
    return `${spec.kind === 'share' ? opts.words.hoverShare : spec.title}: ${spec.show(0)}`;
}

/** The numbers a printed label shows (CNT-19), chosen apart from height and color; null for none. */
export function labelSpec(config, table, opts) {
    const kind = opts.options.labels;
    if (!kind || kind === 'none') return null;
    if (kind === 'count') return { values: table.count, show: num };
    if (kind === 'share') return { values: shareValues(table, valueOf(config).kind === 'share' ? valueOf(config).base : 'all'), show: frac };
    // the same share as a percent, written as the group list and the Venn write it ("22.8%")
    if (kind === 'percent') return { values: shareValues(table, valueOf(config).kind === 'share' ? valueOf(config).base : 'all'), show: shareText };
    if (kind === 'measure') {
        const values = config.measure ? measureValues(table, config.measure.stat) : null;
        return values ? { values, show: measureShow(config.measure.stat) } : null;
    }
    throw new Error(`Unknown label kind: ${kind}`);
}

export const textOf = (spec, r) => (spec && Number.isFinite(spec.values[r]) ? spec.show(spec.values[r]) : '');

/** The hover of row `r` (CNT-21): the levels, the count, the share and, when there is one, the measure. */
/**
 * The labels of row `r`'s levels for the hover line: each its own name, except that a name two axes share reads
 * `column=name` for both (SHR-9), since "0 × 0" says nothing. A boolean axis is never qualified.
 */
function hoverLevels(table, r, labelAt, inputNames) {
    const texts = levelsAt(table, r).map(labelAt);
    return texts.map((text, a) => {
        const name = inputNames && inputNames[table.axes[a].input];
        const axis = table.axes[a];
        const shared = texts.some((other, b) => b !== a && other === text && !(table.axes[b].info && table.axes[b].info.boolean));
        return name && shared && !(axis.info && axis.info.boolean) ? P.qualified(name, text) : text;
    });
}

export function hoverOf(config, table, opts, r, labelAt) {
    const { words } = opts;
    const share = shareValues(table, valueOf(config).kind === 'share' ? valueOf(config).base : 'all');
    const lines = [hoverLevels(table, r, labelAt, opts.inputNames).map(esc).join(' × '), `${esc(words.hoverCount)}: ${num(table.count[r])}`];
    if (Number.isFinite(share[r])) lines.push(`${esc(words.hoverShare)}: ${frac(share[r])}`);
    const measure = config.measure ? measureValues(table, config.measure.stat) : null;
    if (measure && Number.isFinite(measure[r])) {
        lines.push(`${esc(words.measure(config.measure.stat, opts.measureSource, config.measure.above))}: ${measureShow(config.measure.stat)(measure[r])}`);
    }
    return lines.join('<br>');
}

// --- levels, positions and colors ------------------------------------------------------------------------------------

/** One Map per axis: level id to the label shown. */
export const labelMapsOf = (config, table, opts) => opts.labels || levelLabelsOf(config, table, opts.titleOf);

/** The label of a level of axis `a`: the caller's, or the id (a level the labels do not know). */
export const labelFn = (maps) => (id, a) => (maps[a] && maps[a].get(id)) || id;

export function colorOf(config, table, a, i, opts) {
    return tableLevelColour(config, table, a, i, opts.theme.notInTableColor);
}

/**
 * The numeric centers and widths of a binned axis's levels from the reply's edges, or null when the axis is not a
 * run of bins (the levels are then drawn as a category axis). A zero bin sits just below the first edge.
 */
export function binPositions(table, a, { lenient = false } = {}) {
    const { levels, info } = table.axes[a];
    const edges = info.edges;
    if (!Array.isArray(edges) || edges.length < 2) return null;
    const centers = [];
    const widths = [];
    for (const id of levels) {
        if (id === RESERVED.zero) {
            const w = Math.min(edges[1] - edges[0], 2 * Math.abs(edges[0])) || edges[1] - edges[0];
            centers.push(0);
            widths.push(w);
            continue;
        }
        const level = parseLevelId(id);
        // a pie's colours skip a level that is no bin (the bins merged into "other") instead of giving up on the rest
        if (lenient && level && level.kind === 'reserved') { centers.push(null); widths.push(null); continue; }
        if (!level || level.kind !== 'bin' || level.index + 1 >= edges.length) return null;
        centers.push((edges[level.index] + edges[level.index + 1]) / 2);
        widths.push(edges[level.index + 1] - edges[level.index]);
    }
    return { centers, widths };
}

/** A bin edge as a tick or a hover shows it: three significant figures. */
const edgeText = (v) => String(Number(Number(v).toPrecision(3)));

/** Ticks of an index axis are thinned to about this many labels. */
const MAX_BORDER_LABELS = 12;

/**
 * The bins of axis `a` drawn evenly (WP-9, decision 28): each level at its index in `order` with width 1, and the ticks
 * at the borders between them (`k - 0.5`), labelled with the edges and thinned to about twelve labels. A bin's own
 * range is in its label, so the hover keeps it. Null when the axis is not a run of bins (a no-value level, categories):
 * it is then drawn as before. A manual binning's end bins are open, so the border outside them has no edge and no tick;
 * a zero bin is a slot at its place labelled 0.
 * @param {Object} table
 * @param {number} a - the axis
 * @param {number[]} order - the level indexes in drawing order
 * @returns {{positions: number[], tickvals: number[], ticktext: string[]}|null}
 */
export function evenBins(table, a, order) {
    const { levels, info } = table.axes[a];
    const edges = info.edges;
    if (!Array.isArray(edges) || edges.length < 1) return null;
    const manual = edges.length < levels.filter((id) => id !== RESERVED.zero).length + 1;
    const ranges = [];
    for (const l of order) {
        const id = levels[l];
        if (id === RESERVED.zero) { ranges.push({ lo: 0, hi: null, zero: true }); continue; }
        const level = parseLevelId(id);
        if (!level || level.kind !== 'bin') return null;
        const i = level.index;
        if (manual) ranges.push({ lo: i === 0 ? null : edges[i - 1], hi: i < edges.length ? edges[i] : null });
        else if (i + 1 < edges.length) ranges.push({ lo: edges[i], hi: edges[i + 1] });
        else return null;
    }
    const n = order.length;
    const all = [];
    for (let k = 0; k <= n; k++) {
        const next = k < n ? ranges[k] : null;
        const prev = k > 0 ? ranges[k - 1] : null;
        let value = null;
        if (next && (next.zero || next.lo !== null)) value = next.zero ? 0 : next.lo;
        else if (prev && !prev.zero && prev.hi !== null) value = prev.hi;
        if (value !== null) all.push({ at: k - 0.5, text: edgeText(value), k });
    }
    const step = Math.max(1, Math.ceil((n + 1) / MAX_BORDER_LABELS));
    const kept = all.filter((t) => t.k % step === 0);
    return { positions: order.map((_, k) => k), tickvals: kept.map((t) => t.at), ticktext: kept.map((t) => t.text) };
}

/** The bins of axis `a` as the figure draws them: evenly (index axis) or at their values, per the config's switch. */
export function drawnBins(config, table, input, order) {
    const a = axisOf(table, input);
    if (a < 0) return { even: null, values: null };
    const even = binSpacingOf(config, input) === 'even' ? evenBins(table, a, order) : null;
    return { even, values: even ? null : binPositions(table, a) };
}

// --- shared layout ---------------------------------------------------------------------------------------------------

export function axisStyle(theme, extra) {
    return { color: theme.axisColor, gridcolor: theme.gridColor, zerolinecolor: theme.zeroLineColor, automargin: true, ...extra };
}

export function baseLayout(opts, extra) {
    const { theme } = opts;
    return {
        paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: theme.bgColor, font: { color: theme.textColor },
        uniformtext: { mode: 'hide', minsize: 8 }, margin: { l: 60, r: 20, t: 20, b: 50 }, ...extra
    };
}

