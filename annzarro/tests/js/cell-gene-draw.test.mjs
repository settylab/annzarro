/**
 * The Cell-Gene Plot's matrix and legends (static/js/panels/cell-gene/draw.js, CXG-9, CXG-12, CXG-15, CXG-16,
 * CXG-20; UX 3.2 "in the plot", 3.3). `buildFigure(model, theme)` is pure, so the figure is held here, with no
 * browser: dots and heatmap, swap, the color bar, the size legend, hover text, missing values, No size, and the
 * legends of a one-row section on a different quantity (Q1).
 *
 * Run:  node --test annzarro/tests/js/cell-gene-draw.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { cpuMsOnce } from './helpers/cpu-time.mjs';
import { measureGrowth, say } from './helpers/scaling.mjs';

const D = await import('../../../static/js/panels/cell-gene/draw.js');
const { PLOT_PALETTES, GAP_COLOUR } = await import('../../../static/js/utils/plot-theme.js');
const { VOCABULARY: V } = await import('../../../static/js/utils/vocabulary.js');
const { CHAR_EM } = await import('../../../static/js/utils/scene-3d.js');

const W = V.cellGene;
const LIGHT = PLOT_PALETTES.light;
const DARK = PLOT_PALETTES.dark;

/** A model of `rows` genes in `groups` groups; colour is r + g / 10, size is 0.1 * (g + 1) (a fraction). */
function model({ rows = 3, groups = 2, mode = 'dots', ...over } = {}) {
    const colour = new Float64Array(rows * groups);
    const size = new Float64Array(rows * groups);
    for (let r = 0; r < rows; r++) {
        for (let g = 0; g < groups; g++) {
            colour[r * groups + g] = r + g / 10;
            size[r * groups + g] = 0.1 * (g + 1);
        }
    }
    return {
        mode,
        groups: Array.from({ length: groups }, (_, g) => ({ label: `group ${g}`, n: 100 * (g + 1) })),
        rows: Array.from({ length: rows }, (_, r) => ({ label: `Gene${r}` })),
        color: { id: 'mean|X', stat: 'mean', layer: 'X', scaling: 'none', values: colour, colorscale: 'Viridis' },
        size: { id: 'pct|X', stat: 'fraction_of_cells', layer: 'X', detectAbove: 0, values: size },
        ...over
    };
}

const traces = (fig, type) => fig.data.filter((t) => t.type === type);
const lines = (title) => title.text.split('<br>');
const bars = (fig) => fig.data.filter((t) => t.marker && t.marker.colorbar || t.colorbar);
const sizeLegend = (fig) => fig.data.find((t) => t.name === 'size legend');

// --- dots -------------------------------------------------------------------------------------------------------

test('dots: one point per cell of the matrix, groups on y, genes on x, colored and sized by the matrices', () => {
    const fig = D.buildFigure(model(), LIGHT);
    const [t] = fig.data.filter((d) => d.mode === 'markers' && d.name !== 'size legend');
    assert.equal(t.x.length, 6);
    assert.deepEqual([...new Set(t.x)].sort(), [0, 1, 2]);
    assert.deepEqual([...new Set(t.y)].sort(), [0, 1]);
    assert.deepEqual(t.marker.color, [0, 0.1, 1, 1.1, 2, 2.1]);
    assert.equal(fig.layout.xaxis.ticktext.join(), 'Gene0,Gene1,Gene2');
    assert.equal(fig.layout.yaxis.ticktext.join(), 'group 0,group 1');
});

test('dot sizes run from the smallest to the largest dot over the range of the size values', () => {
    const m = model();
    m.size.smallest = 4;
    m.size.largest = 20;
    const [t] = traces(D.buildFigure(m, LIGHT), 'scatter');
    assert.deepEqual([...new Set(t.marker.size)].sort((a, b) => a - b), [4, 20]);
});

test('dot_min and dot_max clamp the size range', () => {
    const m = model();
    m.size.smallest = 4;
    m.size.largest = 20;
    m.size.dotMin = 0;
    m.size.dotMax = 0.4;
    const [t] = traces(D.buildFigure(m, LIGHT), 'scatter');
    assert.deepEqual([...new Set(t.marker.size)].sort((a, b) => a - b), [4 + 16 * 0.25, 4 + 16 * 0.5]);
    m.size.dotMin = 0.15;
    m.size.dotMax = 0.150001;
    const sizes = new Set(traces(D.buildFigure(m, LIGHT), 'scatter')[0].marker.size);
    assert.deepEqual([...sizes].sort((a, b) => a - b), [4, 20], 'values under dot_min draw smallest, over dot_max largest');
});

test('up to DOT_SVG_MAX dots are scatter, for a vector export; above, scattergl', () => {
    const few = D.buildFigure(model({ rows: 50, groups: 100 }), LIGHT);
    assert.equal(traces(few, 'scatter').length >= 1, true);
    assert.equal(traces(few, 'scattergl').length, 0);
    const many = D.buildFigure(model({ rows: 51, groups: 100 }), LIGHT);
    assert.equal(traces(many, 'scattergl').length, 1);
    assert.equal(traces(many, 'scatter').filter((t) => t.name !== 'size legend').length, 0);
});

test('a missing value is no dot, and a missing size is no dot', () => {
    const m = model();
    m.color.values[1] = NaN;
    m.size.values[2] = NaN;
    const [t] = traces(D.buildFigure(m, LIGHT), 'scatter');
    assert.equal(t.x.length, 4);
    assert.ok(!t.marker.color.some(Number.isNaN));
});

test('the color range is the range of the data; Min, Max and Center set it, a center keeps it symmetric', () => {
    let [t] = traces(D.buildFigure(model(), LIGHT), 'scatter');
    assert.deepEqual([t.marker.cmin, t.marker.cmax], [0, 2.1]);
    const m = model();
    m.color.min = -1;
    m.color.max = 5;
    [t] = traces(D.buildFigure(m, LIGHT), 'scatter');
    assert.deepEqual([t.marker.cmin, t.marker.cmax], [-1, 5]);
    m.color.center = 0;
    [t] = traces(D.buildFigure(m, LIGHT), 'scatter');
    assert.deepEqual([t.marker.cmin, t.marker.cmax], [-5, 5]);
    const flat = model();
    flat.color.values.fill(3);
    [t] = traces(D.buildFigure(flat, LIGHT), 'scatter');
    assert.ok(t.marker.cmax > t.marker.cmin, 'a constant matrix still has a range');
});

// --- heatmap ----------------------------------------------------------------------------------------------------

test('heatmap: z is groups by genes, x the genes and y the groups, first group on top', () => {
    const fig = D.buildFigure(model({ mode: 'heatmap' }), LIGHT);
    const [h] = traces(fig, 'heatmap');
    assert.deepEqual(h.z.map((r) => [...r]), [[0, 1, 2], [0.1, 1.1, 2.1]]);
    assert.deepEqual([...h.x], [0, 1, 2]);
    assert.deepEqual([...h.y], [0, 1]);
    assert.deepEqual(fig.layout.yaxis.range, [1.5, -0.5], 'the first group is at the top');
    assert.equal(h.colorscale, 'Viridis');
    assert.equal(h.xgap === undefined || h.xgap === 0, true);
});

test('heatmap: a missing value is the app\'s gap color, and hover says it has no value', () => {
    const m = model({ mode: 'heatmap' });
    m.color.values[0] = NaN;
    const fig = D.buildFigure(m, LIGHT);
    const [main, gap] = traces(fig, 'heatmap');
    assert.ok(Number.isNaN(main.z[0][0]), 'the value layer has nothing there');
    assert.equal(gap.z[0][0], 1);
    assert.ok(Number.isNaN(gap.z[0][1]), 'the gap layer marks only the missing cell');
    assert.deepEqual(gap.colorscale.map((s) => s[1]), [GAP_COLOUR, GAP_COLOUR]);
    assert.equal(gap.showscale, false);
    assert.match(gap.text[0][0], new RegExp(`${V.word.noValue}`));
    assert.match(gap.text[0][0], /Gene0/);
    assert.equal(traces(D.buildFigure(model({ mode: 'heatmap' }), LIGHT), 'heatmap').length, 1, 'no gap layer when nothing is missing');
});

test('heatmap: Print values in cells writes the values into the cells', () => {
    const [h] = traces(D.buildFigure(model({ mode: 'heatmap', color: { ...model().color, printValues: true } }), LIGHT), 'heatmap');
    assert.ok(h.texttemplate, 'a text template is set');
    assert.equal(traces(D.buildFigure(model({ mode: 'heatmap' }), LIGHT), 'heatmap')[0].texttemplate, undefined);
});

// --- swap (CXG-12) ----------------------------------------------------------------------------------------------

test('swap puts the genes on y and the groups on x, dots and heatmap', () => {
    const plain = traces(D.buildFigure(model(), LIGHT), 'scatter')[0];
    const swapped = D.buildFigure(model({ swap: true }), LIGHT);
    const s = traces(swapped, 'scatter')[0];
    assert.deepEqual(s.x, plain.y);
    assert.deepEqual(s.y, plain.x);
    assert.equal(swapped.layout.xaxis.ticktext.join(), 'group 0,group 1');
    assert.equal(swapped.layout.yaxis.ticktext.join(), 'Gene0,Gene1,Gene2');
    assert.deepEqual(swapped.layout.yaxis.range, [2.5, -0.5], 'the first gene is at the top');

    const hm = traces(D.buildFigure(model({ mode: 'heatmap', swap: true }), LIGHT), 'heatmap')[0];
    assert.deepEqual(hm.z.map((r) => [...r]), [[0, 0.1], [1, 1.1], [2, 2.1]]);
});

// --- legends (UX 3.3) -------------------------------------------------------------------------------------------

test('the color bar has two lines when scaled: statistic and layer, then the scaling', () => {
    let fig = D.buildFigure(model(), LIGHT);
    const [bar] = bars(fig);
    assert.deepEqual(lines((bar.marker ? bar.marker.colorbar : bar.colorbar).title), [`${W.statistic.mean} · X`]);
    const m = model();
    m.color.scaling = 'var';
    fig = D.buildFigure(m, LIGHT);
    assert.deepEqual(lines(bars(fig)[0].marker.colorbar.title), [`${W.statistic.mean} · X`, W.scaled.var]);
});

test('a title the user edited replaces the default, on the color bar and the size legend', () => {
    const m = model();
    m.color.title = 'My colors';
    m.size.title = 'My sizes';
    const fig = D.buildFigure(m, LIGHT);
    assert.deepEqual(lines(bars(fig)[0].marker.colorbar.title), ['My colors']);
    assert.ok(fig.layout.annotations.some((a) => a.text === 'My sizes'));
});

test('the size legend: five reference dots from dot_min to dot_max, titled with statistic, threshold and layer', () => {
    const m = model();
    m.size.dotMin = 0;
    m.size.dotMax = 1;
    m.size.smallest = 4;
    m.size.largest = 24;
    const fig = D.buildFigure(m, LIGHT);
    const legend = sizeLegend(fig);
    assert.equal(legend.marker.size.length, 5);
    assert.deepEqual(legend.marker.size, [4, 9, 14, 19, 24]);
    assert.deepEqual(legend.text, ['0', '0.25', '0.5', '0.75', '1'], 'a fraction, two decimals at most, no % sign');
    assert.ok(fig.layout.annotations.some((a) => a.text === `${W.statistic.fraction_of_cells} (> 0) · X`));
    assert.equal(legend.hoverinfo, 'skip');
});

test('Plot options can hide the color bar and the size legend', () => {
    const fig = D.buildFigure(model({ legend: { colorBar: false, sizeLegend: false } }), LIGHT);
    assert.equal(bars(fig).length, 0);
    assert.equal(sizeLegend(fig), undefined);
    assert.equal(traces(fig, 'scatter').length, 1);
});

test('a heatmap has a color bar and no size legend', () => {
    const fig = D.buildFigure(model({ mode: 'heatmap' }), LIGHT);
    assert.equal(sizeLegend(fig), undefined);
    assert.deepEqual(lines(traces(fig, 'heatmap')[0].colorbar.title), [`${W.statistic.mean} · X`]);
});

// --- No size (SHR-27) -------------------------------------------------------------------------------------------

test('No size: every dot at one size, the size legend replaced by the sentence it is given', () => {
    const says = "Fraction of cells cannot be computed on 'X': it has negative values. Choose a layer.";
    const m = model({ size: { none: says } });
    const fig = D.buildFigure(m, LIGHT);
    const [t] = traces(fig, 'scatter');
    assert.equal(new Set(t.marker.size).size, 1);
    assert.equal(t.x.length, 6, 'every cell with a color is still drawn');
    assert.equal(sizeLegend(fig), undefined);
    assert.ok(fig.layout.annotations.some((a) => a.text === says));
});

// --- a one-row section on a different quantity (Q1) -------------------------------------------------------------

const withOwnRows = (over = {}) => {
    const m = model({ rows: 4, groups: 2, ...over });
    m.rows[2] = { label: 'B cell score', section: { index: 1, title: 'Pathway' },
        own: { color: { id: 'score_mean|B', label: 'z-score mean · X, averaged' }, size: { id: 'mean_of_means|X', label: "Mean of the genes' means" } } };
    m.rows[3] = { label: 'T score', section: { index: 2, title: 'Immune' },
        own: { color: { id: 'mean|X', label: 'Mean · X' }, size: { id: 'pct|X', label: 'Fraction of cells' } } };
    return m;
};

test('a one-row section on a different quantity gets its own color bar, titled with the section', () => {
    const fig = D.buildFigure(withOwnRows(), LIGHT);
    const own = bars(fig);
    assert.equal(own.length, 2, 'the genes\' bar and the section\'s');
    const titles = own.map((t) => lines(t.marker.colorbar.title));
    assert.deepEqual(titles[0], [`${W.statistic.mean} · X`]);
    assert.deepEqual(titles[1], ['Pathway', 'z-score mean · X, averaged']);
    const [genes, section] = fig.data.filter((t) => t.name !== 'size legend' && t.marker && t.marker.colorbar);
    assert.equal(genes.x.length + section.x.length, 8 - 0, 'rows are split between the traces, none lost or doubled');
});

test('a one-row section on the same quantity shares the genes\' color bar', () => {
    const fig = D.buildFigure(withOwnRows(), LIGHT);
    const gene = fig.data.find((t) => t.marker && t.marker.colorbar && lines(t.marker.colorbar.title).length === 1);
    assert.equal(gene.x.length, 6, 'two gene rows and the section whose quantity is the same, over two groups');
});

test('under a 0-to-1 or z-score scaling one color bar serves every row', () => {
    for (const scaling of ['var', 'group', 'z_groups', 'z_pooled']) {
        const m = withOwnRows();
        m.color.scaling = scaling;
        assert.equal(bars(D.buildFigure(m, LIGHT)).length, 1, scaling);
    }
    const none = withOwnRows();
    assert.equal(bars(D.buildFigure(none, LIGHT)).length, 2);
});

test('a one-row section whose size is not the genes\' size gets its own size legend, titled with the section', () => {
    const fig = D.buildFigure(withOwnRows(), LIGHT);
    const legends = fig.data.filter((t) => t.name === 'size legend');
    assert.equal(legends.length, 2);
    const titles = fig.layout.annotations.map((a) => a.text);
    assert.ok(titles.includes(`Pathway<br>Mean of the genes' means`), titles.join('|'));
    assert.ok(titles.includes(`${W.statistic.fraction_of_cells} (> 0) · X`));
    assert.ok(!titles.some((t) => t.startsWith('Immune')), 'the section on the genes\' size draws no legend of its own');
    const own = legends[1];
    assert.equal(own.marker.size.length, 5);
});

test('a heatmap gives a one-row section on a different quantity its own layer and color bar', () => {
    const fig = D.buildFigure(withOwnRows({ mode: 'heatmap' }), LIGHT);
    const layers = traces(fig, 'heatmap').filter((t) => t.colorbar);
    assert.equal(layers.length, 2);
    const [genes, section] = layers;
    assert.ok(Number.isNaN(genes.z[0][2]), 'the genes\' layer is empty where the section is');
    assert.equal(section.z[0][2], 0 + 0 / 10 + 2, 'the section\'s layer holds its own values');
    assert.ok(Number.isNaN(section.z[0][0]));
    assert.deepEqual(lines(section.colorbar.title), ['Pathway', 'z-score mean · X, averaged']);
});

// --- hover (CXG-15) ---------------------------------------------------------------------------------------------

test('hover names the group and its cells, the gene, and each value with its statistic and layer', () => {
    const [t] = traces(D.buildFigure(model(), LIGHT), 'scatter');
    const i = t.x.findIndex((x, k) => x === 1 && t.y[k] === 1);
    const lines2 = t.text[i].split('<br>');
    assert.equal(lines2[0], `group 1 · ${W.csv.cells}: 200`);
    assert.equal(lines2[1], 'Gene1');
    assert.equal(lines2[2], `${W.statistic.mean} · X: 1.1`);
    assert.equal(lines2[3], `${W.statistic.fraction_of_cells} (> 0) · X: 0.2`);
    assert.equal(t.hoverinfo, 'text');
});

test('hover shows the value as computed and as scaled, and says when no cell expresses', () => {
    const m = model();
    m.color.scaling = 'var';
    m.color.raw = Float64Array.from(m.color.values, (v) => v * 10);
    m.color.noExpressing = new Uint8Array(6);
    m.color.noExpressing[0] = 1;
    const [t] = traces(D.buildFigure(m, LIGHT), 'scatter');
    assert.match(t.text[0], new RegExp(`${W.statistic.mean} · X: 0 \\(${W.scaled.var}: 0\\)`));
    assert.match(t.text[0], new RegExp(W.noExpressingCells));
    assert.doesNotMatch(t.text[1], new RegExp(W.noExpressingCells));
});

test('hover on a one-row section names the section and its aggregation', () => {
    const fig = D.buildFigure(withOwnRows(), LIGHT);
    const section = fig.data.find((t) => t.marker && t.marker.colorbar && lines(t.marker.colorbar.title).length === 2);
    assert.match(section.text[0], /Pathway · B cell score/);
    assert.match(section.text[0], /z-score mean · X, averaged: 2/);
});

test('hover text is HTML-safe: a gene name with angle brackets cannot make markup', () => {
    const m = model();
    m.rows[0].label = 'A<b>1';
    const [t] = traces(D.buildFigure(m, LIGHT), 'scatter');
    assert.ok(t.text.every((s) => !s.includes('<b>')));
    assert.ok(t.text[0].includes('A&lt;b>1'));
});

// --- rows, gaps, theme ------------------------------------------------------------------------------------------

test('a gap before a row leaves that many empty positions on the gene axis', () => {
    const m = model();
    m.rows[2].gapBefore = 2;
    const fig = D.buildFigure(m, LIGHT);
    assert.deepEqual(fig.layout.xaxis.tickvals, [0, 1, 4]);
    assert.deepEqual(fig.layout.xaxis.range, [-0.5, 4.5]);
    // a heatmap draws one trace per run of rows a position apart: the gap is the space between two traces (it can be any fraction)
    const hms = traces(D.buildFigure({ ...m, mode: 'heatmap' }, LIGHT), 'heatmap');
    assert.equal(hms.length, 2, 'two runs: the rows before the gap and the row after it');
    assert.deepEqual([[...hms[0].x], [...hms[1].x]], [[0, 1], [4]]);
    assert.equal(hms[0].z[0].length, 2);
    assert.equal(hms[1].z[0][0], 2);
    const gapRows = D.buildFigure({ ...m, mode: 'heatmap', color: { ...m.color, values: Float64Array.from(m.color.values).fill(NaN) } }, LIGHT);
    // a gap is not a missing value: the missing-value layers cover the rows, not the empty space between the runs
    assert.deepEqual(traces(gapRows, 'heatmap').filter((t) => t.colorscale[0] && t.colorscale[0][1] === GAP_COLOUR).map((t) => [...t.x]), [[0, 1], [4]]);
});

test('a one-row section label is italic, and a gene label is not', () => {
    const fig = D.buildFigure(withOwnRows(), LIGHT);
    assert.deepEqual(fig.layout.xaxis.ticktext.slice(0, 3), ['Gene0', 'Gene1', '<i>B cell score</i>']);
});

test('the theme sets the colors, the font and the plot title; dark differs from light', () => {
    const light = D.buildFigure(model({ plotTitle: 'Markers' }), LIGHT);
    const dark = D.buildFigure(model(), { ...DARK, fontFamily: 'Georgia', fontSize: 14 });
    assert.equal(light.layout.paper_bgcolor, LIGHT.bgColor);
    assert.equal(dark.layout.paper_bgcolor, DARK.bgColor);
    assert.equal(dark.layout.font.color, DARK.textColor);
    assert.equal(dark.layout.font.family, 'Georgia');
    assert.equal(dark.layout.font.size, 14);
    assert.equal(light.layout.title.text, 'Markers');
    assert.equal(dark.layout.title, undefined);
    assert.equal(light.layout.showlegend, false);
    assert.equal(D.buildFigure(model(), undefined).layout.paper_bgcolor, LIGHT.bgColor, 'light by default');
});

test('the figure leaves the model alone and survives a JSON round trip', () => {
    const m = withOwnRows();
    const before = JSON.stringify({ ...m, color: { ...m.color, values: [...m.color.values] }, size: { ...m.size, values: [...m.size.values] } });
    const fig = D.buildFigure(m, LIGHT);
    JSON.parse(JSON.stringify(fig));
    const after = JSON.stringify({ ...m, color: { ...m.color, values: [...m.color.values] }, size: { ...m.size, values: [...m.size.values] } });
    assert.equal(after, before);
});

test('an empty matrix draws an empty figure, not an error', () => {
    for (const mode of ['dots', 'heatmap']) {
        const fig = D.buildFigure(model({ rows: 0, groups: 2, mode }), LIGHT);
        assert.ok(Array.isArray(fig.data));
    }
});

test('a model that is not recognised is refused', () => {
    assert.throws(() => D.buildFigure(model({ mode: 'bubbles' }), LIGHT), /mode/);
});

// --- scaling (CXG-17: 400,000 cells) ----------------------------------------------------------------------------

/** The CPU milliseconds (user + system) of `reps` calls of `fn` in this process, the quickest of `runs` samples. */
const bestCpu = (fn, reps, runs = 7) => {
    let t = Infinity;
    for (let i = 0; i < runs; i++) {
        const s = process.cpuUsage();
        for (let k = 0; k < reps; k++) fn();
        const d = process.cpuUsage(s);
        t = Math.min(t, (d.user + d.system) / 1000);
    }
    return t;
};

test('scaling: the time grows with the cells and not with their square, heatmap and dots', async () => {
    // Two sizes and a ratio measured the collector: only the large build leaves garbage behind, and the CPU time of the process counts the
    // collector's helper threads. So: this thread's CPU time, three sizes and the exponent of the growth (helpers/scaling.mjs). 1 is linear; it
    // reads 0.8 to 1 here. The bound is under the shared 1.5, so that it is no looser than the fifteen times for ten times the cells before it.
    const BOUND = 1.3;
    for (const mode of ['heatmap', 'dots']) {
        const models = new Map([20, 200, 600].map((rows) => [rows * 200, model({ rows, groups: 200, mode })]));
        const build = (n) => D.buildFigure(models.get(n), LIGHT);
        build(4000);
        build(40000);
        const grown = await measureGrowth([...models.keys()], (n) => {
            const reps = Math.max(1, 40000 / n);           // the small size in a batch, so that no sample is a fraction of a millisecond
            return cpuMsOnce(() => { for (let k = 0; k < reps; k++) build(n); }).ms / Math.ceil(reps);
        }, 5);
        assert.ok(grown.exponent < BOUND, `${mode}: ${say(grown)}; the bound of this test is ${BOUND}`);
    }
});

test('a 400,000-cell heatmap figure builds in well inside the 2 s drawing budget', () => {
    const m = model({ rows: 2000, groups: 200, mode: 'heatmap' });
    const t = bestCpu(() => D.buildFigure(m, LIGHT), 1, 3);
    assert.ok(t < 1500, `${t.toFixed(0)} ms of CPU`);
});

// --- colourBars: one definition for the drawing and the clustering (X2b) ----------------------------------------

const barMatrix = (rows, groups, fill) => {
    const values = new Float64Array(rows * groups);
    for (let i = 0; i < values.length; i++) values[i] = fill(Math.floor(i / groups), i % groups);
    return { values, rows, groups };
};
const settings = (over = {}) => ({ id: 'mean|X', stat: 'mean', layer: 'X', scaling: 'none', ...over });
const sectionsFor = () => [
    { title: 'Markers', rows: [0, 1, 2] },
    { title: 'Pathway', rows: [3], own: { id: 'score_mean|B', label: 'z-score mean · X, averaged' } },
    { title: 'Same', rows: [4], own: { id: 'mean|X', label: 'Mean · X' } }
];

test('colourBars: rows of one quantity share a bar, and every row is in exactly one bar', () => {
    const bars2 = D.colourBars(barMatrix(5, 2, (r, g) => r + g), [sectionsFor()[0], sectionsFor()[2]], settings());
    assert.equal(bars2.length, 1);
    assert.deepEqual([...bars2[0].rows], [0, 1, 2, 4]);
    const all = D.colourBars(barMatrix(5, 2, (r, g) => r + g), sectionsFor(), settings());
    const seen = all.flatMap((b) => [...b.rows]).sort((a, b) => a - b);
    assert.deepEqual(seen, [0, 1, 2, 3, 4]);
});

test('colourBars: under no scaling a one-row section on another quantity has its own bar, titled with the section', () => {
    const bars2 = D.colourBars(barMatrix(5, 2, (r, g) => r + g), sectionsFor(), settings());
    assert.equal(bars2.length, 2);
    assert.deepEqual([...bars2[0].rows], [0, 1, 2, 4], 'the section on the same quantity shares the genes\' bar');
    assert.deepEqual([...bars2[1].rows], [3]);
    assert.equal(bars2[1].title, `Pathway<br>z-score mean · X, averaged`);
    assert.equal(bars2[0].title, `${W.statistic.mean} · X`);
    assert.equal(bars2[0].rows instanceof Int32Array, true);
});

test('colourBars: under a 0-to-1 or z-score scaling there is one bar for all rows', () => {
    for (const scaling of ['var', 'group', 'z_groups', 'z_pooled']) {
        const bars2 = D.colourBars(barMatrix(5, 2, (r, g) => r + g), sectionsFor(), settings({ scaling }));
        assert.equal(bars2.length, 1, scaling);
        assert.deepEqual([...bars2[0].rows], [0, 1, 2, 3, 4]);
        assert.equal(bars2[0].title, `${W.statistic.mean} · X<br>${W.scaled[scaling]}`);
    }
});

test('colourBars: lo and hi skip NaN, and an own bar ranges over its own rows', () => {
    const m = barMatrix(5, 2, (r, g) => (r === 0 && g === 0 ? NaN : r === 3 ? 100 + g : r + g));
    const [genes, own] = D.colourBars(m, sectionsFor(), settings());
    assert.deepEqual([genes.lo, genes.hi], [1, 5]);
    assert.deepEqual([own.lo, own.hi], [100, 101]);
    assert.deepEqual([D.colourBars(m, sectionsFor(), settings({ min: 0, max: 9 }))[0].lo], [0]);
});

test('the figure takes its color bars from colourBars', () => {
    const m = withOwnRows();
    const fig = D.buildFigure(m, LIGHT);
    const rows = m.rows.length;
    const sections = m.rows.map((r, i) => (r.own ? { title: r.section.title, rows: [i], own: r.own.color } : null)).filter(Boolean);
    const genes = { title: '', rows: m.rows.map((r, i) => (r.own ? -1 : i)).filter((i) => i >= 0) };
    const expected = D.colourBars({ values: m.color.values, rows, groups: 2 }, [genes, ...sections], m.color);
    const drawn = fig.data.filter((t) => t.marker && t.marker.colorbar);
    assert.deepEqual(drawn.map((t) => [t.marker.cmin, t.marker.cmax]), expected.map((b) => [b.lo, b.hi]));
    assert.deepEqual(drawn.map((t) => t.marker.colorbar.title.text), expected.map((b) => b.title));
});

// X4b replaces X4a's stopgap (at most 120 labels, every n-th) with thinning by the pixels the axis has.
test('an axis of thousands of genes thins its labels by pixels, the first among them, and hover still names every gene', () => {
    const fig = D.buildFigure(model({ rows: 2000, groups: 3, mode: 'heatmap' }), LIGHT);
    const axis = fig.layout.xaxis;
    assert.ok(axis.tickvals.length < 120 && axis.tickvals.length === axis.ticktext.length);
    assert.equal(axis.ticktext[0], 'Gene0');
    assert.match(traces(fig, 'heatmap')[0].text[0][1999], /Gene1999/);
    const wide = D.buildFigure(model({ rows: 300, groups: 2, pixels: { width: 6000, height: 400 } }), LIGHT);
    assert.equal(wide.layout.xaxis.ticktext.length, 300, 'with the room, nothing is dropped, past the old cap');
});

test('the legend column starts below the modebar, at any figure height', () => {
    for (const height of [300, 600, 1200]) {
        const fig = D.buildFigure(model({ pixels: { width: 900, height } }), LIGHT);
        const bar = bars(fig)[0].marker.colorbar;
        assert.ok((1 - bar.y) * (height - 20) >= 36 - 1e-6, `colour bar top ${bar.y} at ${height}px`);
        // the legend column follows the plot, which a few columns narrow: the title is where the colour bar is
        const title = fig.layout.annotations.find((a) => a.text && a.xref === 'paper' && a.x === bar.x);
        assert.ok((1 - title.y) * (height - 20) >= 36 - 1e-6);
    }
});

// --- the size legend's smallest dot is clearly visible (operator, 2026-11-30) --------------------------------------------

/** A model with a size range 0 to 1 and the given smallest and largest dot in px, and the legend's minimum when given. */
function legendModel({ smallest, largest = 24, legendMin, dotMin = 0, dotMax = 1 } = {}) {
    const m = model();
    m.size.dotMin = dotMin;
    m.size.dotMax = dotMax;
    m.size.smallest = smallest;
    m.size.largest = largest;
    if (legendMin !== undefined) m.size.legendMin = legendMin;
    return m;
}

test('the legend starts at the value whose dot first reaches 4 px, labelled with it; the dots in the plot keep their sizes', () => {
    const fig = D.buildFigure(legendModel({ smallest: 3, largest: 24 }), LIGHT);
    const legend = sizeLegend(fig);
    // 3 px at 0 and 24 px at 1: 4 px at (4 - 3) / 21 of the range
    const first = 1 / 21;
    assert.ok(Math.abs(legend.marker.size[0] - 4) < 1e-9, `the first reference dot is 4 px, was ${legend.marker.size[0]}`);
    assert.ok(legend.marker.size.every((d) => d >= 4 - 1e-9));
    assert.equal(legend.marker.size[legend.marker.size.length - 1], 24);
    assert.equal(legend.text[0], first.toFixed(2).replace(/0+$/, ''), 'the label is the inverted value, formatted like the others');
    assert.equal(legend.text[legend.text.length - 1], '1');
    // the dots of the plot are drawn on the same scale as before: the model's smallest value (0.1) is 3 + 21 * 0.1 px
    const dots = fig.data.find((t) => t.mode === 'markers' && t.name !== 'size legend');
    assert.ok(Math.abs(dots.marker.size.reduce((a, b) => (b < a ? b : a), Infinity) - (3 + 21 * 0.1)) < 1e-9, 'the plot draws its dots as before');
});

test('raising the legend\'s smallest dot moves its first entry up; 1 px puts it back at the range\'s start', () => {
    const firstOf = (legendMin) => {
        const legend = sizeLegend(D.buildFigure(legendModel({ smallest: 3, largest: 24, legendMin }), LIGHT));
        return { value: Number(legend.text[0]), size: legend.marker.size[0] };
    };
    const [four, eight, one] = [firstOf(4), firstOf(8), firstOf(1)];
    assert.ok(eight.value > four.value && four.value > 0);
    assert.ok(Math.abs(eight.size - 8) < 1e-9);
    assert.equal(one.value, 0, 'a minimum under the smallest dot changes nothing');
});

test('with a smallest dot of 4 px or more the legend is what it was: five entries from the range\'s start', () => {
    const legend = sizeLegend(D.buildFigure(legendModel({ smallest: 4, largest: 24 }), LIGHT));
    assert.deepEqual(legend.marker.size, [4, 9, 14, 19, 24]);
    assert.deepEqual(legend.text, ['0', '0.25', '0.5', '0.75', '1']);
    const same = sizeLegend(D.buildFigure(legendModel({ smallest: 6, largest: 24, legendMin: 4 }), LIGHT));
    assert.equal(same.text[0], '0');
});

test('a link with no legend key looks the same as the 4 px default', () => {
    const absent = sizeLegend(D.buildFigure(legendModel({ smallest: 3, largest: 24 }), LIGHT));
    const four = sizeLegend(D.buildFigure(legendModel({ smallest: 3, largest: 24, legendMin: 4 }), LIGHT));
    assert.deepEqual(absent.marker.size, four.marker.size);
    assert.deepEqual(absent.text, four.text);
});

test('a range whose largest dot is under the minimum has one entry, the end of the range', () => {
    const legend = sizeLegend(D.buildFigure(legendModel({ smallest: 2, largest: 3 }), LIGHT));
    assert.equal(legend.text.length, 1);
    assert.equal(legend.text[0], '1');
});

test('a legend scaled down to fit its slot starts at the first dot it DRAWS at the minimum: entry count and labels', () => {
    // a 300 px plot with a 60 px largest dot: the slot holds two reference dots, drawn at 1:3 (the plot's 3 px smallest dot is 1 px there)
    const at = (legendMin) => {
        const m = legendModel({ smallest: 3, largest: 60, legendMin });
        m.pixels = { width: 900, height: 300 };
        const fig = D.buildFigure(m, LIGHT);
        const legend = sizeLegend(fig);
        assert.ok(fig.layout.annotations.some((a) => a.name === 'size legend scale'), 'the legend says it is drawn scaled');
        return legend;
    };
    // drawn: 1 px at 0 and 20 px at 1, so 2 px is at 1/19 of the range, 4 px at 3/19
    const two = at(2);
    assert.deepEqual(two.text, ['0.05', '1']);
    assert.deepEqual(two.marker.size.map((d) => Math.round(d * 1e6) / 1e6), [2, 20]);
    const four = at(4);
    assert.deepEqual(four.text, ['0.16', '1']);
    assert.deepEqual(four.marker.size.map((d) => Math.round(d * 1e6) / 1e6), [4, 20]);
    // a minimum at or under the drawn smallest dot keeps the range's start
    const off = at(1);
    assert.deepEqual(off.text, ['0', '1']);
    assert.ok(Number(two.text[0]) < Number(four.text[0]), 'the larger the minimum, the higher the first entry');
});

// --- the size legend's dots: count, spacing, orientation (design cellgene-box-legend-083 B, slice L1) ------------------

const values = (o) => D.sizeLegendValues({ dStart: 4, dHi: 30, count: 5, spacing: 'value', ...o });
const near = (a, b, tol = 1e-9) => a.length === b.length && a.every((v, i) => Math.abs(v - b[i]) <= tol * Math.max(1, Math.abs(b[i])));

test('Round values: the design table, value for value', () => {
    const table = [
        [0.0345, 0.87, { 3: [0.25, 0.5, 0.75], 5: [0.2, 0.4, 0.6, 0.8], 8: [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8] }],
        [0, 1, { 3: [0, 0.5, 1], 5: [0, 0.25, 0.5, 0.75, 1], 8: [0, 0.2, 0.4, 0.6, 0.8, 1] }],
        [3, 1840, { 3: [500, 1000, 1500], 5: [500, 1000, 1500], 8: [250, 500, 750, 1000, 1250, 1500, 1750] }],
        [-2.3, 4.1, { 3: [0, 2.5], 5: [-2, 0, 2, 4], 8: [-2, -1, 0, 1, 2, 3, 4] }],
        [0.413, 0.418, { 3: [0.414, 0.416, 0.418], 5: [0.413, 0.414, 0.415, 0.416, 0.417, 0.418], 8: [0.413, 0.414, 0.415, 0.416, 0.417, 0.418] }]
    ];
    for (const [start, hi, byCount] of table) {
        for (const [count, want] of Object.entries(byCount)) {
            assert.deepEqual(values({ lo: start, hi, start, count: Number(count), spacing: 'round' }), want, `${start} to ${hi}, ${count}`);
        }
    }
});

test('Round values are multiples of one step inside the range, at least two', () => {
    for (const [start, hi] of [[0.0345, 0.87], [3, 1840], [-2.3, 4.1], [0.413, 0.418], [1e-5, 3e-5], [12, 13]]) {
        for (let count = 2; count <= 10; count++) {
            const v = values({ lo: start, hi, start, count, spacing: 'round' });
            assert.ok(v.length >= 2, `${start}..${hi} ${count}`);
            assert.ok(v.every((x) => x >= start - 1e-12 && x <= hi + 1e-12));
            const step = v[1] - v[0];
            assert.ok(v.every((x, i) => Math.abs(x - v[0] - i * step) <= 1e-9 * Math.max(1, Math.abs(hi))), `${v}`);
            assert.ok(v.every((x) => Math.abs(x / step - Math.round(x / step)) < 1e-6), `multiples of ${step}: ${v}`);
        }
    }
});

test('Even in value is today\'s rule; Even in area takes equal steps of the squared diameter, both ends kept', () => {
    assert.ok(near(values({ lo: 0, hi: 0.87, start: 0.0345 }), [0.0345, 0.2434, 0.4523, 0.6611, 0.87], 1e-3));
    const area = values({ lo: 0, hi: 0.87, start: 0.0345, spacing: 'area' });
    assert.ok(near(area, [0.0345, 0.4007, 0.5937, 0.7433, 0.87], 1e-3), `${area}`);
    assert.equal(area[0], 0.0345);
    assert.equal(area[4], 0.87);
    const d = area.map((v) => 4 + ((v - 0.0345) / (0.87 - 0.0345)) * 26);
    const steps = d.slice(1).map((x, i) => x * x - d[i] * d[i]);
    assert.ok(steps.every((s) => Math.abs(s - steps[0]) <= 1e-9 * steps[0]), `${steps}`);
    for (let count = 2; count <= 10; count++) {
        const v = values({ lo: 0, hi: 1, start: 0.1, count, spacing: 'area' });
        assert.equal(v.length, count);
        assert.equal(v[0], 0.1);
        assert.equal(v[count - 1], 1);
    }
});

/** A legend model of a size range 0 to 1 at a given height, with the settings of the three fields. */
function countedModel(height, settings = {}) {
    const m = legendModel({ smallest: 4, largest: 14 });
    m.pixels = { width: 900, height };
    Object.assign(m.size, settings);
    return m;
}

test('a set count of 8 draws 8 in a tall plot; in a short one it wraps into columns; only where no column fits are there fewer, both ends kept', () => {
    const tall = sizeLegend(D.buildFigure(countedModel(900, { legendCount: 8 }), LIGHT));
    assert.equal(tall.text.length, 8);
    assert.equal(tall.text[0], '0');
    assert.equal(tall.text[7], '1');
    assert.equal(new Set(tall.x).size, 1, 'one column where they fit');
    // operator, 2026-12-02: "when vertical, never more than 3 dots are displayed": a short slot holds a few lines, so the dots fill more columns
    const short = sizeLegend(D.buildFigure(countedModel(260, { legendCount: 8 }), LIGHT));
    assert.equal(short.text.length, 8, `${short.text}`);
    assert.ok(new Set(short.x).size > 1, 'in several columns');
    assert.equal(short.text[0], '0');
    assert.equal(short.text[7], '1');
    // the columns fill top to bottom, the first column first
    assert.ok(short.x.every((x, i) => i === 0 || x >= short.x[i - 1]) && short.y[0] === 0);
    // a legend column too narrow for a second column gives up dots, both ends kept
    const narrow = countedModel(260, { legendCount: 8 });
    narrow.pixels = { width: 300, height: 260 };
    const few = sizeLegend(D.buildFigure(narrow, LIGHT));
    assert.ok(few.text.length < 8 && few.text.length >= 2, `${few.text}`);
    assert.equal(few.text[0], '0');
    assert.equal(few.text[few.text.length - 1], '1');
    const three = sizeLegend(D.buildFigure(countedModel(900, { legendCount: 3 }), LIGHT));
    assert.deepEqual(three.text, ['0', '0.5', '1']);
});

test('a set count asks the legend column for room: the size legend\'s slot grows, the colour bar keeps a readable height', () => {
    const slot = (fig) => { const ax = Object.entries(fig.layout).find(([k, v]) => /^yaxis\d+$/.test(k) && v.domain && fig.data.some((t) => t.name === 'size legend' && `yaxis${t.yaxis.slice(1)}` === k)); return ax[1].domain[1] - ax[1].domain[0]; };
    const auto = D.buildFigure(countedModel(500), LIGHT);
    const ten = D.buildFigure(countedModel(500, { legendCount: 10 }), LIGHT);
    assert.ok(slot(ten) > slot(auto), `${slot(ten)} > ${slot(auto)}`);
    const bar = bars(ten)[0].marker.colorbar;
    assert.ok(bar.len * (500 - 20) >= 64, `the colour bar keeps ${bar.len * 480} px`);
});

test('horizontal: centres on one line, x strictly increasing, labels below, the pitch at least the widest label', () => {
    const fig = D.buildFigure(countedModel(600, { legendOrientation: 'horizontal' }), LIGHT);
    const legend = sizeLegend(fig);
    assert.equal(legend.text.length, 5);
    assert.ok(legend.y.every((y) => y === legend.y[0]));
    assert.ok(legend.x.every((x, i) => i === 0 || x > legend.x[i - 1]));
    // the labels: their own trace, the same values centred under the dots, all on one line below the largest dot
    const labels = fig.data.find((t) => t.name === 'size legend labels');
    assert.equal(labels.textposition, 'bottom center');
    assert.deepEqual(labels.text, legend.text);
    assert.deepEqual(labels.x, legend.x);
    const largest = legend.marker.size.reduce((a, d) => Math.max(a, d), 0);
    assert.ok(labels.y.every((y) => y === labels.y[0] && y <= legend.y[0] - largest / 2), 'below the largest dot, on one line');
    const ax = fig.layout[`xaxis${legend.xaxis.slice(1)}`];
    const pxPerUnit = ((ax.domain[1] - ax.domain[0]) * (900 - 20)) / (ax.range[1] - ax.range[0]);
    const pitch = (legend.x[1] - legend.x[0]) * pxPerUnit;
    const fontPx = LIGHT.fontSize || 12;
    const widest = legend.text.reduce((a, t) => Math.max(a, t.length), 0) * CHAR_EM * fontPx;
    assert.ok(pitch + 1e-9 >= widest, `pitch ${pitch} px, widest label ${widest} px`);
    assert.ok(pitch + 1e-9 >= legend.marker.size.reduce((a, d) => Math.max(a, d), 0) + 4);
    // the whole row fits the legend column
    assert.ok(legend.x[legend.x.length - 1] <= ax.range[1]);
});

test('horizontal in a narrow column: dots drawn 1:N, then fewer dots with both ends when the labels do not fit', () => {
    const m = countedModel(600, { legendOrientation: 'horizontal', legendCount: 10, largest: 40 });
    m.pixels = { width: 500, height: 600 };
    const fig = D.buildFigure(m, LIGHT);
    const legend = sizeLegend(fig);
    assert.ok(legend.text.length < 10 && legend.text.length >= 2);
    // the ends kept: the legend's start (above 0 here: drawn 1:N, the 4 px minimum is reached higher up) and the range's end
    const full = { ...m, pixels: { width: 4000, height: 600 } };
    const wide = sizeLegend(D.buildFigure(full, LIGHT));
    assert.equal(legend.text[legend.text.length - 1], '1');
    assert.ok(Number(legend.text[0]) <= Number(legend.text[1]) && Number(legend.text[0]) < 0.25, `${legend.text}`);
    assert.ok(wide.text.length > legend.text.length, 'a wide column holds more of them');
    assert.ok(fig.layout.annotations.some((a) => a.name === 'size legend scale'), 'drawn 1:N, and said so');
});

test('the three settings absent give today\'s figure, deep-equal', () => {
    for (const [height, width] of [[600, 900], [300, 900], [600, 400]]) {
        const plain = countedModel(height);
        plain.pixels.width = width;
        const set = countedModel(height, { legendCount: undefined, legendSpacing: 'value', legendOrientation: 'vertical' });
        set.pixels.width = width;
        assert.deepEqual(D.buildFigure(set, LIGHT), D.buildFigure(plain, LIGHT));
    }
});

test('a one-row section\'s own size legend follows the same settings', () => {
    const m = withOwnRows();
    m.pixels = { width: 900, height: 900 };
    m.size.legendSpacing = 'round';
    m.size.legendOrientation = 'horizontal';
    m.size.legendCount = 3;
    const legends = D.buildFigure(m, LIGHT).data.filter((t) => t.name === 'size legend');
    assert.equal(legends.length, 2);
    for (const l of legends) assert.ok(l.y.every((y) => y === l.y[0]));
    assert.equal(D.buildFigure(m, LIGHT).data.filter((t) => t.name === 'size legend labels').length, 2);
});

test('a set count with dots larger than their lines draws them 1:N so the count fits, and says so', () => {
    const m = countedModel(800, { legendCount: 5, largest: 60 });
    const fig = D.buildFigure(m, LIGHT);
    const legend = sizeLegend(fig);
    assert.equal(legend.text.length, 5);
    assert.ok(fig.layout.annotations.some((a) => a.name === 'size legend scale'));
    const auto = sizeLegend(D.buildFigure(countedModel(800, { largest: 60 }), LIGHT));
    assert.ok(auto.text.length < 5, 'automatic keeps today\'s rule: two of the largest under the title');
});

test('Legend layout Columns applies to the size legend too: the dots fill that many columns, top to bottom, inside the legend column', () => {
    const m = countedModel(900, { legendCount: 6 });
    m.legendLayout = { columns: 2 };
    const fig = D.buildFigure(m, LIGHT);
    const t = sizeLegend(fig);
    assert.equal(t.text.length, 6);
    assert.deepEqual([...new Set(t.x)].length, 2);
    assert.deepEqual(t.y, [0, 1, 2, 0, 1, 2], 'three to a column');
    const ax = fig.layout[`xaxis${t.xaxis.slice(1)}`];
    assert.ok(t.x.every((x) => x >= ax.range[0] && x <= ax.range[1]), 'inside the axis');
    // the widest label of the last column still fits the legend column
    const pxPerUnit = ((ax.domain[1] - ax.domain[0]) * (900 - 20)) / (ax.range[1] - ax.range[0]);
    const lastX = t.x.reduce((a, x) => (x > a ? x : a), -Infinity);
    const widest = t.text.reduce((a, s) => Math.max(a, s.length), 0) * CHAR_EM * (LIGHT.fontSize || 12);
    assert.ok((lastX - ax.range[0]) * pxPerUnit + 7 + widest <= (ax.range[1] - ax.range[0]) * pxPerUnit + 1, 'the last label fits');
    // unset: one column, as before
    const one = sizeLegend(D.buildFigure(countedModel(900, { legendCount: 6 }), LIGHT));
    assert.equal(new Set(one.x).size, 1);
});

test('horizontal: a set count that one row of the legend column cannot hold wraps into rows that level out, and keeps every dot while the slot holds the rows', () => {
    // operator, 2026-12-02: "when horizontal spacing might not be used ideally": dots were dropped where a second row would hold them
    const wrap = (width, height) => {
        const m = countedModel(height, { legendOrientation: 'horizontal', legendCount: 8, largest: 24 });
        m.pixels = { width, height };
        const fig = D.buildFigure(m, LIGHT);
        return { fig, t: sizeLegend(fig), labels: fig.data.find((t) => t.name === 'size legend labels') };
    };
    const narrow = wrap(700, 700);
    assert.equal(narrow.t.text.length, 8, `${narrow.t.text}`);
    assert.deepEqual([...new Set(narrow.t.y)].length, 2, 'two rows');
    assert.deepEqual(narrow.t.x.slice(0, 4), narrow.t.x.slice(4), 'four and four: the rows share their columns');
    assert.ok(narrow.t.x.slice(0, 4).every((x, i, a) => i === 0 || x > a[i - 1]), 'left to right, the first row first');
    assert.deepEqual(narrow.labels.x, narrow.t.x);
    assert.ok(narrow.labels.y.every((y, i) => y < narrow.t.y[i]), 'each label under its dot');
    const ay = narrow.fig.layout[`yaxis${narrow.t.yaxis.slice(1)}`];
    assert.ok(narrow.labels.y.every((y) => y >= ay.range[0]), 'the last row is inside the slot');
    // a column that holds the row keeps it one row; a slot too short for a second row keeps the old behaviour (fewer dots)
    assert.equal(new Set(wrap(900, 700).t.y).size, 1);
    const short = wrap(500, 400);
    assert.ok(short.t.text.length < 8 && short.t.text.length >= 2);
    assert.equal(short.t.text[0], '0');
    assert.equal(short.t.text[short.t.text.length - 1], '1');
});

test('horizontal: the dots spread evenly from the title\'s left edge, the pitch at most twice the natural one, labels under their dots', () => {
    // operator, 2026-12-02: a left-aligned row left about 40% of a wide column empty; then the row must start under its title, not centred
    const at = (width, count) => {
        const m = countedModel(700, { legendOrientation: 'horizontal', legendCount: count, largest: 24 });
        m.pixels = { width, height: 700 };
        const fig = D.buildFigure(m, LIGHT);
        const t = sizeLegend(fig);
        const ax = fig.layout[`xaxis${t.xaxis.slice(1)}`];
        const pxPerUnit = ((ax.domain[1] - ax.domain[0]) * (width - 20)) / (ax.range[1] - ax.range[0]);
        const title = fig.layout.annotations.find((a) => a.xref === 'paper' && /Fraction/.test(a.text || ''));
        return { t, ax, pxPerUnit, title, width, labels: fig.data.find((d) => d.name === 'size legend labels') };
    };
    const leftEdgeGap = (r) => (r.ax.domain[0] - r.title.x) * (r.width - 20) + (r.t.x[0] - r.ax.range[0]) * r.pxPerUnit - r.t.marker.size[0] / 2;
    const wide = at(900, 8);
    const gaps = wide.t.x.slice(1).map((x, i) => x - wide.t.x[i]);
    assert.ok(gaps.every((g) => Math.abs(g - gaps[0]) < 1e-9), 'even');
    assert.ok(gaps[0] * wide.pxPerUnit > (24 + 4) * 1.2, `spread: ${gaps[0] * wide.pxPerUnit} px`);
    assert.ok(gaps[0] <= 2 + 1e-9, 'at most twice the natural pitch');
    assert.ok(Math.abs(leftEdgeGap(wide)) <= 1, `the first dot's left edge is the title's: ${leftEdgeGap(wide)} px apart`);
    // 3 dots in a wide column: capped at 2x, starting at the title, not flung apart or centred
    const few = at(1400, 3);
    assert.ok(Math.abs(few.t.x[1] - few.t.x[0] - 2) < 1e-9, 'capped at 2 natural pitches');
    assert.ok(Math.abs(leftEdgeGap(few)) <= 1, `${leftEdgeGap(few)} px`);
    assert.ok(few.t.x[2] <= few.ax.range[1], 'inside the axis');
    assert.deepEqual(few.labels.x, few.t.x, 'labels under their dots');
});

// --- the legends use the room they have (UI review 2, A2) -------------------------------------------------------

const strips = (levels) => ({ strips: [{ title: 'cell type', colours: ['#000'], legend: Array.from({ length: levels }, (_, i) => ({ label: `type ${i}`, colour: '#000' })) }] });

test('a strip legend that would list no level is dropped, and the size legend keeps its title', () => {
    const fig = D.buildFigure(model({ pixels: { width: 900, height: 170 }, annotations: strips(19) }), LIGHT);
    assert.equal(fig.data.find((t) => t.name === 'strip legend'), undefined);
    // at the plot height of a 1000 x 700 window the size legend keeps its title above its scaled dots
    const short = D.buildFigure(model({ pixels: { width: 900, height: 260 }, annotations: strips(19) }), LIGHT);
    assert.ok(short.layout.annotations.some((a) => a.text.startsWith('Fraction of cells')), 'the size title is there');
    // a strip that does list levels does not squeeze the size title away either
    const some = D.buildFigure(model({ rows: 1, pixels: { width: 900, height: 330 }, annotations: strips(19) }), LIGHT);
    assert.ok(some.data.find((t) => t.name === 'strip legend'), 'levels are listed');
    assert.ok(some.layout.annotations.some((a) => a.text.startsWith('Fraction of cells')), 'under a size title');
    const tall = D.buildFigure(model({ pixels: { width: 900, height: 700 }, annotations: strips(19) }), LIGHT);
    assert.ok(tall.data.find((t) => t.name === 'strip legend'), 'with room it is drawn');
});

test('next to a narrow matrix the titles take the free width and the dots and swatches start under them', () => {
    const fig = D.buildFigure(model({ rows: 1, pixels: { width: 1400, height: 600 }, annotations: strips(3) }), LIGHT);
    const title = fig.layout.annotations.find((a) => a.text.startsWith('Fraction of cells'));
    assert.equal(title.text, 'Fraction of cells (> 0) · X', 'one line, nothing cut');
    for (const name of ['size legend', 'strip legend']) {
        const t = fig.data.find((d) => d.name === name);
        const axis = fig.layout[`xaxis${t.xaxis.slice(1)}`];
        const [lo, hi] = axis.range;
        const px = (axis.domain[1] - axis.domain[0]) * (1400 - 20);
        const first = ((t.x[0] - lo) / (hi - lo)) * px;                // the first marker's centre, in px from the axis' start
        assert.ok(first <= 20, `${name}: ${first} px`);
    }
});
