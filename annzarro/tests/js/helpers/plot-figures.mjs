/**
 * The figure a panel would draw, built in Node from a configuration (0.8.2, plot unification M0). The Count Plot's
 * chain is `resolveStyle` -> `styleTheme` -> the mode's builder (`countFigure`, `densityFigure`, the sets figure,
 * `figure3d` with `view3dOptions`) -> `applyPlotStyle`; the Cell-Gene Plot's is `resolveStyle` -> `figureExtras` ->
 * `buildFigure(model with legendLayout, styleTheme)` -> `applyPlotStyle`: the same calls the panels make
 * (panels/cell-count.js draw, panels/cell-gene.js draw). Later phases keep this file in step with the panels' glue.
 *
 * A CASE is one (kind, mode, view) with one data fixture; cases of a group (`group`) are the data variants of that
 * mode and view, the ones with `legend: true` having something for the legend fields to act on (a Color by, strips).
 *
 *   figureOf(case, patch)  the figure of the case's configuration with `patch` (a configuration fragment, as
 *                          options-schema.js `writeField` makes) laid over it
 *   serialize(figure)      a stable string: typed arrays as arrays, numbers to 12 significant digits
 *
 * Used by option-parity, no-dead-control and figure-defaults (annzarro/tests/js).
 */
import { fileURLToPath } from 'node:url';
import { expected } from '../fixtures/grouping.mjs';
import { readOracleJson } from './oracle-json.mjs';

const root = (p) => new URL(`../../../../${p}`, import.meta.url).href;
const imp = (p) => import(root(p));

export const schema = await imp('static/js/panels/plot-utilities/options-schema.js');
await imp('static/js/panels/cell-count/options.js');
const OG = await imp('static/js/panels/plot-utilities/option-groups.js');
const CGO = await imp('static/js/panels/cell-gene/options.js');
const { applyPlotStyle, styleTheme, cellGeneLegend } = await imp('static/js/panels/plot-utilities/plot-style.js');
const M = await imp('static/js/utils/count-plot-model.js');
const D = await imp('static/js/panels/cell-count/draw.js');
const DD = await imp('static/js/panels/cell-count/draw-density.js');
const DS = await imp('static/js/panels/cell-count/draw-sets.js');
const D3 = await imp('static/js/panels/cell-count/draw-3d.js');
const CM = await imp('static/js/panels/cell-count/controls-model.js');
const G = await imp('static/js/panels/cell-gene/draw.js');
const { boxesOf } = await imp('static/js/utils/box-summary.js');
const { boxPositions } = await imp('static/js/panels/cell-gene/draw-box.js');
const { PLOT_PALETTES } = await imp('static/js/utils/plot-theme.js');

export const KINDS = Object.freeze(['cell-count', 'cell-gene']);
export const { fieldsOf, fieldOf, defaultOf, writeField, readField, resolveStyle, disabledOf } = schema;

// ------------------------------------------------------------------------------------------------ plain helpers

const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v) && !ArrayBuffer.isView(v);
/** `a` with `b` laid over it, objects merged key by key (a copy). */
export function overlay(a, b) {
    if (!isObject(a) || !isObject(b)) return b === undefined ? a : b;
    const out = { ...a };
    for (const [k, v] of Object.entries(b)) out[k] = k in out ? overlay(out[k], v) : v;
    return out;
}

/** A stable string of a figure: typed arrays as arrays, numbers to `digits` (12) significant digits, functions left out. */
export function serialize(fig, space, digits = 12) {
    const round = (v) => (Number.isFinite(v) ? Number(v.toPrecision(digits)) : v === undefined ? null : String(v));
    return JSON.stringify(fig, (k, v) => {
        if (ArrayBuffer.isView(v)) return Array.from(v, round);
        if (typeof v === 'number') return round(v);
        if (typeof v === 'function') return undefined;
        return v;
    }, space);
}

// ------------------------------------------------------------------------------------------------ Count Plot fixtures
// (the fixtures of count-3d.test.mjs, draw-density.test.mjs and draw-sets.test.mjs)

const obs = (key) => ({ source: { type: 'obs', key } });
const norm = (config) => M.normalizeCountPlot({ version: 1, ...config }).config;
const words = {
    count: 'Cell count', fill: '% of cells in each bar', hoverCount: 'Cells', hoverShare: 'Share', share: (b) => `Share of ${b}`,
    measure: (s) => s, topLevel: (n) => n
};
const PALETTE = ['#111111', '#222222', '#333333', '#444444'];
const inputNames = { x: 'a', y: 'b', split: 'b', factor: 's' };
const withContract = ({ counts, measure, ...reply }) => ({
    reply: { n_shown: reply.n_counted, ...reply,
        axes: reply.axes.map((a) => {
            const bins = a.levels.filter((id) => id.startsWith('bin:')).length;
            const binned = bins ? { edges: Array.from({ length: bins + 1 }, (_, k) => k * 10), bins_made: bins, degenerate: false } : {};
            return { n_outside: [0, 0], ...binned, ...a };
        }) },
    counts, measures: measure || null });
const tableOf = (config, reply, inputs) => M.countTable(config, M.readGrid(withContract(reply)), inputs.map((input) => ({ input })));

/** x: 3 levels or bins, y: 2; counts z = [[1, 2, 4], [0, 3, 5]]. */
function rect(mode, over = {}) {
    const binned = mode === 'hist2d';
    const config = norm({ mode, x: binned ? { source: { type: 'obs', key: 'a' }, binning: { method: 'equal_width', bins: 3 } } : obs('a'),
        y: binned ? { source: { type: 'obs', key: 'b' }, binning: { method: 'equal_width', bins: 2 } } : obs('b'), ...over });
    const xl = binned ? ['bin:0', 'bin:1', 'bin:2'] : ['c:p', 'c:q', 'c:r'];
    const yl = binned ? ['bin:0', 'bin:1'] : ['c:u', 'c:v'];
    return { config, table: tableOf(config, { axes: [{ levels: xl }, { levels: yl }], counts: [1, 0, 2, 3, 4, 5], n_counted: 15 }, ['x', 'y']) };
}
/** A heatmap of the most frequent level of a factor: its levels are listed in a legend (2D) or as scene markers (3D). */
function topLevel(over = {}) {
    const config = norm({ mode: 'heatmap', x: obs('a'), y: obs('b'), value: { kind: 'top_level', factor: obs('f') }, ...over });
    const reply = { axes: [{ levels: ['c:p', 'c:q'] }, { levels: ['c:u', 'c:v'] }, { levels: ['c:A', 'c:B'] }], counts: [3, 1, 1, 1, 0, 4, 0, 0], n_counted: 10 };
    return { config, table: tableOf(config, reply, ['x', 'y', 'factor']) };
}
function one(mode, over = {}) {
    const config = norm({ mode, x: obs('a'), ...over });
    // a pie's slices include thin ones (3% and 2%), so Smallest slice and Most slices have something to act on
    const reply = mode === 'pie' ? { axes: [{ levels: ['c:p', 'c:q', 'c:r', 'c:s', 'c:t'] }], counts: [600, 300, 50, 30, 20], n_counted: 1000 }
        : { axes: [{ levels: ['c:p', 'c:q', 'c:r'] }], counts: [1, 2, 4], n_counted: 7 };
    // the table is made from the config, as the panel makes it: a pie's Most slices decides what it collects
    return { config, table: tableOf(config, reply, ['x']), rebuild: (c) => tableOf(c, reply, ['x']) };
}
function split(mode, over = {}) {
    const config = norm({ mode, x: obs('a'), split: obs('b'), ...over });
    return { config, table: tableOf(config, { axes: [{ levels: ['c:p', 'c:q', 'c:r'] }, { levels: ['c:u', 'c:v'] }], counts: [1, 0, 2, 3, 4, 5], n_counted: 15 }, ['x', 'split']) };
}
/** A bar plot of cell types by condition with a measure: the fixture of the 3D tests. */
function barMeasure(over = {}) {
    const config = norm({ mode: 'bar', x: obs('cell_type'), split: obs('condition'), measure: { stat: 'mean', source: { type: 'obs', key: 'score' }, above: 5 }, view: '3d', ...over });
    return { config, table: M.countTable(config, M.readGrid(withContract({ ...expected.grid.cell_type_x_condition })), [{ input: 'x' }, { input: 'split' }]) };
}

const oracle = readOracleJson(fileURLToPath(new URL('../../data/oracle/kde.json.gz', import.meta.url)));
const dense = (c) => { const a = new Float64Array(c.grid ** c.dims); c.cells.forEach((cell, i) => { a[cell] = c.counts[i]; }); return a; };
function densityAxis(c, d) {
    const step = (c.step[d] * c.bins) / c.grid;
    return { levels: Array.from({ length: c.grid }, (_, i) => `bin:${i}`), edges: Array.from({ length: c.grid + 1 }, (_, i) => c.lo[d] + i * step),
        bins_made: c.grid, degenerate: false, n_outside: [c.n_out, 0],
        density: { n: c.n, sigma: c.sigma[d], bandwidth: c.sigma[d] * c.n ** (-1 / (c.dims + 4)), quantiles: [c.lo[d], c.hi[d]], range: [c.lo[d], c.hi[d]] } };
}
function density(name, twoD, withSplit) {
    const c = oracle.cases[name];
    const config = norm({ mode: twoD ? 'density2d' : 'density', x: obs('score'), ...(twoD ? { y: obs('depth') } : {}), ...(withSplit ? { split: obs('cell_type') } : {}) });
    const axes = twoD ? [densityAxis(c, 0), densityAxis(c, 1)] : [densityAxis(c, 0)];
    let counts = dense(c);
    if (withSplit) {
        axes.push({ levels: ['c:a', 'c:b'], n_outside: [0, 0] });
        counts = Array.from(counts).flatMap((n) => [Math.floor(n / 3), n - Math.floor(n / 3)]);
    }
    const grid = M.readGrid({ reply: { n_shown: c.n_in + 5, n_counted: c.n_in, axes }, counts, measures: null });
    return { config, table: M.countTable(config, grid, axes.map((_, i) => ({ input: ['x', 'y', 'split'][twoD ? i : i === 0 ? 0 : 2] }))) };
}

/** A SetPlot as V1 makes it (draw-sets.test.mjs fakePlot): every region of degree >= 1. */
function setPlot(k, mode, extra = {}) {
    const NAMES = ['in Table 1', 'cell_type is T cell, NK', 'Cd3e > 0.5 (logged_counts)'];
    const total = (1 << k) - 1;
    const regions = [];
    for (let code = 1; code <= total; code++) {
        const key = new Uint8Array(k);
        let degree = 0;
        for (let s = 0; s < k; s++) if (code & (1 << s)) { key[s] = 1; degree++; }
        regions.push({ key, degree, count: 100 * code, share: 0, color: null });
    }
    const inSets = regions.reduce((a, r) => a + r.count, 0);
    const universe = inSets + 3402;
    for (const r of regions) r.share = r.count / universe;
    const sets = Array.from({ length: k }, (_, i) => ({ index: i, letter: String.fromCharCode(65 + i), name: NAMES[i] ?? `set ${i}`,
        size: regions.filter((r) => r.key[i]).reduce((a, r) => a + r.count, 0), noValue: i === 2 ? 312 : 0, state: 'ok' }));
    const shown = regions.map((_, i) => i);
    return { mode, universe, inNone: universe - inSets, sets, regions, shown, hidden: { regions: 0, cells: 0, share: 0 },
        options: mode === 'upset' ? { sort: 'size', top: 40, minSize: 0 } : null, color: null, ...extra };
}

// ------------------------------------------------------------------------------------------------ Count Plot builders

/** The Count Plot's figure as panels/cell-count.js draw() makes it, for a `made` fixture and the config shown. */
function countFigure(made, config, how = {}) {
    const look = resolveStyle(config, 'cell-count');
    const opts = { options: CM.drawOptions(config), words, inputNames, palette: PALETTE, theme: styleTheme(look, PLOT_PALETTES.light), measureSource: 'score' };
    const fig = made.sets ? DS.buildFigure(made.sets(config), opts.theme, { width: 900 })
        : config.view === '3d' && !how.force2d ? D3.figure3d(config, made.table, { ...opts, view3d: OG.view3dOptions(look) })
        : ['density', 'density2d'].includes(config.mode) ? DD.densityFigure(config, made.table, opts)
        : D.countFigure(config, made.rebuild && config.mode === 'pie' ? made.rebuild(config) : made.table, opts);
    return applyPlotStyle(fig, look, 'cell-count');
}

// ------------------------------------------------------------------------------------------------ Cell-Gene Plot builders

/** A drawing model of the panel: 3 genes by 2 groups, colored (and sized in dots), with the options' extras as the panel adds them. */
function geneModel(config, opts = {}) {
    const rows = 3;
    const groups = 2;
    const color = new Float64Array(rows * groups);
    const size = new Float64Array(rows * groups);
    for (let r = 0; r < rows; r++) for (let g = 0; g < groups; g++) { color[r * groups + g] = r + 1 + g / 10; size[r * groups + g] = 10 * (g + 1); }
    const extras = CGO.figureExtras(config, {});
    const look = resolveStyle(config, 'cell-gene');
    const mode = config.mode;
    const model = {
        mode, swap: false,
        pixels: { width: 900, height: 600 },
        groups: Array.from({ length: groups }, (_, g) => ({ label: `group ${g}`, n: 100 * (g + 1) })),
        // two sections (the second from the last row), so the gap between them has something to act on
        rows: Array.from({ length: rows }, (_, r) => ({ kind: 'gene', label: `Gene${r}`, section: { index: r === rows - 1 ? 1 : 0, title: r === rows - 1 ? 't' : 's' },
            gapBefore: r === rows - 1 ? extras.gap : 0 })),
        color: { id: 'mean|X', stat: 'mean', layer: 'X', scaling: 'none', ...CGO.barSettings(config), ...extras.color, values: color, raw: color },
        size: mode === 'dots' ? { id: 'pct|X', stat: 'fraction_of_cells', layer: 'X', detectAbove: 0, ...extras.size, values: size } : { none: '' },
        legend: extras.legend, plotTitle: extras.plotTitle, labels3d: extras.labels3d, annotations: { ...extras.annotations }, outline: extras.outline,
        dotOpacity: extras.dotOpacity, legendLayout: cellGeneLegend(look), view3d: OG.view3dOptions(look), pendingText: ''
    };
    // the strips as options.js groupStrips makes them: one per factor, the Group band alone, or none (Color strips)
    const shown = config.colorStrips || 'factors';
    // the grouping has factors to draw as strips whenever Color strips is not none (a case without strips says none in its configuration)
    if (shown === 'factors') {
        model.annotations.strips = [{ title: 'cell_type', colours: ['#e41a1c', '#377eb8'], levels: ['B', 'T'],
            legend: [{ label: 'B', colour: '#e41a1c' }, { label: 'T', colour: '#377eb8' }, { label: 'NK', colour: '#4daf4a' }] }];
    } else if (shown === 'group') {
        model.annotations.strips = [{ title: 'Group', colours: ['#e41a1c', '#377eb8'], levels: ['group 0', 'group 1'],
            legend: [{ label: 'group 0', colour: '#e41a1c' }, { label: 'group 1', colour: '#377eb8' }] }];
    }
    if (config.view === '3d' && !opts.force2d) {
        model.view = '3d';
        model.height = { same: true, values: color, ...extras.height };
        if (config.camera) model.camera = config.camera;
    }
    return model;
}

function geneFigure(made, config, opts = {}) {
    const look = resolveStyle(config, 'cell-gene');
    const fig = G.buildFigure(geneModel(config, opts), styleTheme(look, PLOT_PALETTES.light));
    return applyPlotStyle(fig, look, 'cell-gene');
}

/**
 * The drawing model of a Box or Violin plot as panels/cell-gene.js boxModelOf makes it: 3 rows (two sections) by 12 groups, one far
 * outlier in each row, the boxes of the arrangement `config.boxes`, and Plot options' labels, section titles, gap and Group legend.
 */
function boxModel(config) {
    const R = 3;
    const G12 = 12;
    const values = new Float64Array(R * G12);
    for (let r = 0; r < R; r++) for (let g = 0; g < G12; g++) values[r * G12 + g] = r + ((g * 7) % 12) / 4 + (g === 5 ? 40 : 0);
    const rows = Array.from({ length: R }, (_, r) => ({ kind: 'gene', label: `Gene${r}`, section: { index: r === R - 1 ? 1 : 0, title: r === R - 1 ? 'Signature' : 'Markers' } }));
    const groups = Array.from({ length: G12 }, (_, g) => ({ label: `group ${g}`, n: 100 }));
    const arrangement = config.boxes === 'group_genes' ? 'group_genes' : 'gene_groups';
    const look = config.box || {};
    const extras = CGO.figureExtras(config, {});
    const items = boxesOf({ values, rows: R, groups: G12 }, rows, groups, arrangement, { whisker: look.whiskers === 'range' ? 'range' : 1.5, extremes: 12 });
    const colours = ['#e41a1c', '#377eb8', '#4daf4a', '#984ea3', '#ff7f00', '#a65628', '#f781bf', '#999999', '#66c2a5', '#fc8d62', '#8da0cb', '#e78ac3'];
    for (const item of items) {
        item.unit = arrangement === 'group_genes' ? 'genes' : 'groups';
        if (arrangement === 'group_genes') item.colour = colours[item.group];
    }
    const labels = extras.annotations.labels || {};
    const model = { mode: config.mode, boxes: arrangement, swap: !!config.swap, items, box: look, gap: extras.gap,
        labels: arrangement === 'group_genes' ? labels.groups !== false : labels.genes !== false,
        sectionTitles: extras.annotations.brackets.titles !== false, valueRange: { min: CGO.barSettings(config).min, max: CGO.barSettings(config).max },
        valueTitle: (config.titles && config.titles.value) || 'Mean · X', plotTitle: extras.plotTitle, pixels: { width: 900, height: 600 },
        legendLayout: cellGeneLegend(resolveStyle(config, 'cell-gene')) };
    if (arrangement === 'group_genes' && extras.legend && extras.legend.groups === true) {
        model.groupLegend = { title: 'cell_type', entries: groups.map((g, j) => ({ label: g.label, colour: colours[j] })) };
    }
    model.positions = boxPositions(items, extras.gap).pos;
    return model;
}

function boxFigure(config) {
    const look = resolveStyle(config, 'cell-gene');
    return applyPlotStyle(G.buildFigure(boxModel(config), styleTheme(look, PLOT_PALETTES.light)), look, 'cell-gene');
}

// ------------------------------------------------------------------------------------------------ the cases

/**
 * @typedef {Object} Case
 * @property {string} id      unique, file-name safe: <kind>-<mode>[-3d][-legend]
 * @property {string} group   <kind>:<mode>:<2d|3d>; the variants of one mode and view share it
 * @property {string} kind
 * @property {string} mode
 * @property {string} view    '2d' | '3d'
 * @property {boolean} legend the data has a legend (a Color by, strips) for the legend fields to act on
 * @property {Object} base    the plot's configuration (what a pop-over's `when` sees)
 * @property {(config: Object) => Object} build  the figure for a configuration
 */
function countCase(mode, view, variant, made, legend) {
    const config = made.config || { mode };
    return { id: `cell-count-${mode}${view === '3d' ? '-3d' : ''}${variant ? `-${variant}` : ''}`, group: `cell-count:${mode}:${view}`, kind: 'cell-count',
        mode, view, legend, base: config, build: (c, opts) => countFigure(made, c, opts) };
}
function geneCase(mode, view, strips) {
    // a case with no strips says so in its configuration (Color strips: none), as a plot with no strips does
    const base = { mode, ...(view === '3d' ? { view: '3d' } : {}), ...(strips ? {} : { colorStrips: 'none' }) };
    return { id: `cell-gene-${mode}${view === '3d' ? '-3d' : ''}${strips ? '-legend' : ''}`, group: `cell-gene:${mode}:${view}`, kind: 'cell-gene',
        mode, view, legend: strips, base, build: (c, opts) => geneFigure({ strips }, c, opts) };
}

/** A Box or Violin case: `boxes` is the arrangement; the Group legend is on in Group, over genes (so the legend's layout has something to act on). */
function boxCase(mode, boxes) {
    const base = { mode, ...(boxes === 'group_genes' ? { boxes, legend: { groups: true } } : {}) };
    return { id: `cell-gene-${mode}-${boxes.replace('_', '-')}`, group: `cell-gene:${mode}:2d:${boxes}`, kind: 'cell-gene', mode, view: '2d', legend: boxes === 'group_genes',
        base, build: (c) => boxFigure(c) };
}

/**
 * The case `c` (a 2D one) as a stored 3D that is drawn in 2D because it is over the bar cap: its configuration says `view: '3d'`, the panel
 * says it drew 2D (`env.drawn3d` false), and the figure is the 2D one. Its controls must follow the drawn view.
 */
function overTheCap(c) {
    return { ...c, id: `${c.id}-over-the-cap`, group: `${c.group}:over-the-cap`, view: '3d-over-cap', base: { ...c.base, view: '3d' }, env: { drawn3d: false },
        build: (cfg) => c.build(cfg, { force2d: true }) };
}

/**
 * A case after a preset (Publication, Bare) is applied to its configuration: the plot as the preset leaves it. Its controls must still all act
 * (or say why they cannot): a preset leaves no state that makes a shown control inert.
 */
export function afterPreset(c, name) {
    return { ...c, id: `${c.id}-after-${name}`, group: `${c.group}:after-${name}`, base: schema.applyPreset(c.base, name, c.kind), preset: name };
}

/** Every case, in a fixed order. */
export const CASES = Object.freeze([
    countCase('bar', '2d', '', one('bar'), false),
    countCase('bar', '2d', 'color', split('bar'), true),
    countCase('histogram', '2d', '', one('histogram'), false),
    countCase('histogram', '2d', 'color', split('histogram'), true),
    countCase('hist2d', '2d', '', rect('hist2d'), false),
    countCase('heatmap', '2d', '', rect('heatmap'), false),
    countCase('pie', '2d', '', one('pie'), true),
    countCase('density', '2d', '', density('depth__a1', false, false), false),
    countCase('density', '2d', 'color', density('depth__a1', false, true), true),
    countCase('density2d', '2d', '', density('corr__a1', true, false), false),
    countCase('density2d', '2d', 'color', density('corr__a1', true, true), true),
    countCase('venn', '2d', '', { config: { mode: 'venn' }, sets: () => setPlot(3, 'venn') }, false),
    countCase('upset', '2d', '', { config: { mode: 'upset' }, sets: () => setPlot(3, 'upset') }, false),
    countCase('heatmap', '2d', 'level', topLevel(), true),
    countCase('heatmap', '3d', '', rect('heatmap', { view: '3d' }), false),
    countCase('heatmap', '3d', 'level', topLevel({ view: '3d' }), true),
    countCase('hist2d', '3d', '', rect('hist2d', { view: '3d' }), false),
    countCase('bar', '3d', 'color', barMeasure(), true),
    geneCase('dots', '2d', false),
    geneCase('dots', '2d', true),
    geneCase('heatmap', '2d', false),
    geneCase('heatmap', '2d', true),
    geneCase('dots', '3d', false),
    geneCase('dots', '3d', true),
    geneCase('heatmap', '3d', false),
    geneCase('heatmap', '3d', true),
    // Box and Violin, in the two arrangements the browser makes (Gene, over cells comes with the server's boxes)
    boxCase('box', 'gene_groups'),
    boxCase('box', 'group_genes'),
    boxCase('violin', 'gene_groups'),
    boxCase('violin', 'group_genes'),
    // a stored 3D drawn in 2D over the bar cap
    overTheCap(countCase('heatmap', '2d', '', rect('heatmap'), false)),
    overTheCap(geneCase('heatmap', '2d', false))
]);

/** The cases a preset is applied to: one of each kind and view that has axes or a legend to switch. */
const PRESET_BASES = ['cell-count-bar-color', 'cell-count-heatmap-3d', 'cell-count-hist2d', 'cell-gene-dots-legend', 'cell-gene-heatmap-3d-legend'];
export const PRESET_CASES = Object.freeze(['publication', 'bare'].flatMap((name) => PRESET_BASES.map((id) => afterPreset(CASES.find((c) => c.id === id), name))));

/** The figure of `c` with `patch` (a configuration fragment) laid over its base configuration. */
export function figureOf(c, patch = {}) {
    return c.build(overlay(c.base, patch));
}

// ------------------------------------------------------------------------------------------------ field values

/** What a field's non-default value is, for a "does it act" probe. `special` maps a field id to a value (a cap of 1 entry shows). */
// sizeSpacing: Round values, since Even in area equals Even in value when a short slot holds only the two ends (it acts with more dots)
const SPECIAL = Object.freeze({ legendMax: 1, tickCount: 12, legendSpace: 30, titleSize: 30, legendColumns: 2, legendColumnGap: 60, sizeSpacing: 'round', slicesMax: 2, sliceMin: 5 });
export function altValue(field, kind, config, env) {
    // a value other than the one the configuration holds now (its default, or what a preset set); a control whose unset value is what the
    // view on screen draws (`shown`, Tick marks) is flipped from that
    let d = config && typeof config === 'object' ? readField(config, field, kind) : defaultOf(field, kind, config);
    if (d === null && field.type === 'check' && typeof field.shown === 'function') d = !!field.shown(config || {}, env || {});
    if (field.id in SPECIAL) return SPECIAL[field.id] === d ? field.max : SPECIAL[field.id];
    if (field.type === 'check') return !d;
    if (field.type === 'color') return d === '#123456' ? '#654321' : '#123456';
    if (field.type === 'select') { const c = field.choices.map((x) => (Array.isArray(x) ? x[0] : x)).find((v) => v !== d); return c; }
    if (field.type === 'number' || field.type === 'range') return [field.max, field.min, (field.min + field.max) / 2].find((v) => v !== d);
    return d === 'T' ? 'U' : 'T';
}

/** Fields that only show with another one set: stored together with it, on both sides of the comparison. */
export const NEEDS = Object.freeze({
    gridColor: { grid: true }, gridWidth: { grid: true },
    axisColor: { axisLines: true }, axisWidth: { axisLines: true },
    titleSize: { plotTitle: 'T' },
    labels3dAngle: { labels3dRotation: 'angle' }
});
/** The configuration fragment of a set of field values by id. */
export function patchOf(kind, values, base = {}) {
    let cfg = base;
    for (const [id, v] of Object.entries(values)) cfg = writeField(cfg, fieldOf(kind, id), v, kind);
    return cfg;
}

export const shows = (c, f) => {
    const cfg = patchOf(c.kind, NEEDS[f.id] || {}, c.base);
    const env = { kind: c.kind, ...(c.env || {}) };
    return (typeof f.when !== 'function' || f.when(cfg, c.kind, env)) && disabledOf(f, cfg, env) === '';
};

/** The fields the pop-over would show for `c`: its `when` is true or absent and `disabledOf` is empty. Export is not counted (it acts on the export). */
export function shownFields(c) {
    return fieldsOf(c.kind).filter((f) => f.section !== 'export' && shows(c, f));
}
