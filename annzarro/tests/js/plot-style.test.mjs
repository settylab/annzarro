/**
 * WP-5a: the shared Plot options of the Cell-Gene Plot and the Cell Count Plot (panels/plot-utilities/options-schema.js,
 * plot-style.js; design note options-ux-080 sections 2f and 3.1; operator decisions 25, 30, 33).
 *
 *  1. The schema: each kind's sections in order, its own defaults (the Cell-Gene Plot draws no grid, the count plot does;
 *     the legend caps differ), a value at its default is written as absent, a stored value is cleaned, the Cell-Gene
 *     Plot's fields of before keep their keys.
 *  2. applyPlotStyle on a Cell-Gene figure (draw.js buildFigure, composed as cell-gene.js does) and on a count figure
 *     (cell-count/draw.js countFigure): font, background, margins, grid; on the Cell-Gene Plot only its main axes.
 *  3. The legend cap: N entries and "+ k more", for a Cell-Gene strip legend and a count plot's levels; the columns of
 *     each; the Cell-Gene legend column's space.
 *  4. Apply to other panels and the session default carry the look, not the titles.
 *
 * Run:  node --test annzarro/tests/js/plot-style.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const S = await import('../../../static/js/panels/plot-utilities/options-schema.js');
const P = await import('../../../static/js/panels/plot-utilities/plot-style.js');
const O = await import('../../../static/js/panels/cell-gene/options.js');     // registers the Cell-Gene Plot's own fields
const D = await import('../../../static/js/panels/cell-gene/draw.js');
const CD = await import('../../../static/js/panels/cell-count/draw.js');
const M = await import('../../../static/js/utils/count-plot-model.js');
const SS = await import('../../../static/js/utils/session-style.js');
const { normalizeCellGene } = await import('../../../static/js/panels/cell-gene/sections.js');
const { PLOT_PALETTES } = await import('../../../static/js/utils/plot-theme.js');

const LIGHT = PLOT_PALETTES.light;
const CG = 'cell-gene';
const CC = 'cell-count';

// --- a Cell-Gene figure, composed as cell-gene.js drawFigure composes it ---------------------------------------------

/** `levels` levels of one factor, one group each; 4 genes. The model as the panel makes it, with the style's parts. */
function cellGene(fields = {}, { levels = 6, pixels = { width: 900, height: 600 } } = {}) {
    const config = normalizeCellGene({
        version: 1, mode: 'dots', cellAxis: { type: 'obs', key: 'cell_type' }, sections: [{ source: 'S1', rows: 'genes' }],
        color: { stat: 'mean', layer: 'logged' }, size: { stat: 'fraction_of_cells', layer: 'logged' }, ...fields
    }).config;
    const ids = Array.from({ length: levels }, (_, i) => `c:L${i}`);
    const reply = { partitionings: [{ levels: ids }], groups: ids.map((id, i) => ({ key: [id], n: 10 + i })), n_shown: 100 };
    const recipe = { partitionings: [{ source: { type: 'obs', key: 'cell_type' } }] };
    const G = levels;
    const R = 4;
    const order = { rows: Int32Array.from({ length: R }, (_, i) => i), groups: Int32Array.from({ length: G }, (_, i) => i), rowBlocks: [], groupBlocks: [] };
    const extras = O.figureExtras(config, { reply, recipe, order, titleOf: () => undefined });
    const look = S.resolveStyle(config, CG);
    const values = Float64Array.from({ length: R * G }, (_, i) => (i % 5) / 2);
    const model = {
        mode: config.mode, pixels,
        groups: ids.map((_, g) => ({ label: `group ${g}`, n: 10 + g })),
        rows: Array.from({ length: R }, (_, r) => ({ label: `Gene${r}`, section: { index: 0, title: 'Markers' } })),
        color: { id: 'm', stat: 'mean', layer: 'logged', scaling: 'none', ...O.barSettings(config), ...extras.color, values, raw: values },
        size: { id: 's', stat: 'fraction_of_cells', layer: 'logged', detectAbove: 0, ...extras.size, values: Float64Array.from({ length: R * G }, (_, i) => (i * 7) % 100) },
        legend: extras.legend, plotTitle: extras.plotTitle, annotations: extras.annotations, outline: extras.outline,
        legendLayout: P.cellGeneLegend(look)
    };
    const figure = P.applyPlotStyle(D.buildFigure(model, P.styleTheme(look, LIGHT)), look, CG);
    return { config, look, figure };
}

// --- a count figure ---------------------------------------------------------------------------------------------------

const words = {
    count: 'Cell count', fill: '% of cells in each bar', hoverCount: 'Cells', hoverShare: 'Share',
    share: (base) => `Share of ${base}`, measure: (stat, source) => `${stat} of ${source}`, topLevel: (name) => `Most frequent level of ${name}`
};

/** A bar plot of 3 levels split by `split` levels (one trace per split level, each a legend entry). */
function count(look = {}, { split = 4 } = {}) {
    const config = M.normalizeCountPlot({ version: 1, mode: 'bar', x: { source: { type: 'obs', key: 'k' } }, split: { source: { type: 'obs', key: 'c' } }, ...look }).config;
    const ids = Array.from({ length: split }, (_, i) => `c:s${i}`);
    const reply = { n_shown: 100, n_counted: 100, axes: [{ levels: ['c:a', 'c:b', 'c:c'], n_outside: [0, 0] }, { levels: ids, n_outside: [0, 0] }] };
    const table = M.countTable(config, M.readGrid({ reply, counts: Array.from({ length: 3 * split }, (_, i) => i + 1), measures: null }), [{ input: 'x' }, { input: 'split' }]);
    const style = S.resolveStyle(config, CC);
    const palette = ['#111111', '#222222', '#333333', '#444444'];
    const fig = CD.countFigure(config, table, { options: {}, words, inputNames: { x: 'k', split: 'c' }, palette, theme: P.styleTheme(style, LIGHT) });
    return { config, style, figure: P.applyPlotStyle(fig, style, CC) };
}

const named = (fig, name) => fig.data.filter((t) => t.name === name);
const proxies = (fig) => fig.data.filter((t) => t.meta === 'az-legend');

// ================================================================================================ 1. the schema

test('each kind has the common sections in order, with its own sections between them', () => {
    assert.deepEqual(S.sectionsOf(CG).map((s) => s.id),
        ['presets', 'text', 'background', 'axes', 'panel:dots', 'panel:box', 'panel:sections', 'view3d', 'legend', 'panel:annotations', 'margins', 'export', 'apply']);
    // the count plot's own sections are its Points (A5 M7a), its Pie (the rings design 3) and the 3D one both panels share (option-groups.js)
    assert.deepEqual(S.sectionsOf(CC).map((s) => s.id), ['presets', 'text', 'background', 'axes', 'panel:points', 'panel:pie', 'view3d', 'legend', 'margins', 'export', 'apply']);
    // the Cell-Gene Plot's fields of before are in the schema, at the keys they always had
    const cg = Object.fromEntries(S.fieldsOf(CG).map((f) => [f.id, f.path]));
    assert.equal(cg.outlineWidth, 'outline.width');
    assert.equal(cg.geneLabels, 'labels.genes');
    assert.equal(cg.strips, 'legend.strips');
    assert.equal(cg.totals, 'totals');
    assert.equal(cg.plotTitle, 'titles.plot');
    // the count plot's legend has a position; the Cell-Gene Plot's legend column is always on the right
    assert.ok(S.fieldOf(CC, 'legendPosition'));
    assert.equal(S.fieldOf(CG, 'legendPosition'), null);
});

test('per-kind defaults: no grid on the Cell-Gene Plot, a grid on the count plot; Open Sans on both; their own legend caps', () => {
    const g = S.resolveStyle({}, CG);
    const c = S.resolveStyle({}, CC);
    assert.equal(g.grid, false);
    assert.equal(c.grid, true);
    assert.match(g.fontFamily, /Open Sans/);
    assert.match(c.fontFamily, /Open Sans/);
    assert.equal(g.fontSize, 12);
    assert.equal(g.legendMax, 20);
    assert.equal(c.legendMax, 25);
    assert.equal(g.legendColumns, 1);
    assert.equal(g.export2x, true);
    assert.equal(g.bgColor, null, 'the background follows the app theme until set');
});

test('a value at its default is written as absent, and a stored value is cleaned', () => {
    const size = S.fieldOf(CG, 'fontSize');
    let config = S.writeField({}, size, 16, CG);
    assert.deepEqual(config, { look: { fontSize: 16 } });
    config = S.writeField(config, size, 12, CG);
    assert.deepEqual(config, {}, 'the default leaves nothing, not an empty look');
    assert.equal(S.readField({ look: { fontSize: 400 } }, size, CG), 36, 'clamped');
    assert.equal(S.readField({ look: { fontSize: 'big' } }, size, CG), 12, 'not a number: the default');
    assert.equal(S.readField({ look: { textColor: 'red;x' } }, S.fieldOf(CG, 'textColor'), CG), null);
    // a per-kind default: the grid on is the Cell-Gene Plot's own value, the count plot's default
    const grid = S.fieldOf(CG, 'grid');
    assert.deepEqual(S.writeField({}, grid, true, CG), { look: { grid: true } });
    assert.deepEqual(S.writeField({}, grid, true, CC), {});
    // the outline's default is the panel's (cell-gene/options.js), at its old key
    const width = S.fieldOf(CG, 'outlineWidth');
    assert.deepEqual(S.writeField({ outline: { color: '#ff0000' } }, width, 2, CG), { outline: { color: '#ff0000', width: 2 } });
    assert.deepEqual(S.writeField({ outline: { width: 2 } }, width, S.defaultOf(width, CG), CG), {});
});

// ================================================================================================ 2. applyPlotStyle

test('applyPlotStyle on a Cell-Gene figure: font, background, margins and grid, the grid on its main axes only', () => {
    const plain = cellGene().figure;
    assert.equal(plain.layout.xaxis.showgrid, false, 'the Cell-Gene Plot draws no grid by default (operator)');
    assert.equal(plain.layout.yaxis.showgrid, false);
    const { figure } = cellGene({ look: { fontSize: 16, fontFamily: 'Georgia, serif', textColor: '#112233', bgColor: '#fafafa', grid: true,
        gridColor: '#cccccc', gridWidth: 2, margins: { t: 5, r: 6, b: 7, l: 8 } }, titles: { plot: 'My plot' } });
    const L = figure.layout;
    const base = cellGene({ look: { fontSize: 16, fontFamily: 'Georgia, serif' }, titles: { plot: 'My plot' } }).figure.layout.margin;
    assert.deepEqual(L.font, { family: 'Georgia, serif', size: 16, color: '#112233' });
    assert.equal(L.paper_bgcolor, '#fafafa');
    assert.equal(L.plot_bgcolor, '#fafafa');
    assert.deepEqual([L.margin.t, L.margin.r, L.margin.b, L.margin.l], [base.t + 5, base.r + 6, base.b + 7, base.l + 8], 'added to the builder\'s');
    assert.equal(base.l, 10, 'the builder\'s own margin');
    assert.equal(L.title.font.size, 20, 'the title 4 px above the font');
    for (const a of ['xaxis', 'yaxis']) {
        assert.equal(L[a].showgrid, true, a);
        assert.equal(L[a].gridcolor, '#cccccc', a);
        assert.equal(L[a].gridwidth, 2, a);
    }
    // the legend column's and the bands' small axes are left alone
    const others = Object.keys(L).filter((k) => /^[xy]axis\d+$/.test(k));
    assert.ok(others.length > 0, 'the figure has legend subplots');
    for (const k of others) {
        assert.notEqual(L[k].gridcolor, '#cccccc', k);
        assert.notEqual(L[k].gridwidth, 2, k);
    }
    // the builder measured its labels with the style's font, so its text annotations are in the style's colour
    assert.ok(L.annotations.filter((a) => a.font && a.font.color).every((a) => a.font.color === '#112233' || a.font.color === 'rgba(0,0,0,0)'));
});

test('applyPlotStyle on a count figure: font, background, margins, title; grid off on every 2D axis', () => {
    const plain = count().figure;
    assert.notEqual(plain.layout.xaxis.showgrid, false, 'the count plot keeps its grid by default');
    const { figure } = count({ look: { fontSize: 14, bgColor: '#000000', grid: false, margins: { l: 20 } }, titles: { plot: 'Counts' } });
    const L = figure.layout;
    assert.equal(L.font.size, 14);
    assert.equal(L.paper_bgcolor, '#000000');
    assert.equal(L.xaxis.showgrid, false);
    assert.equal(L.yaxis.showgrid, false);
    assert.equal(L.margin.l, plain.layout.margin.l + 20);
    assert.equal(L.title.text, 'Counts');
    assert.equal(L.title.font.size, 18);
    assert.ok(L.margin.t > plain.layout.margin.t, 'room for the title');
});

// ================================================================================================ 3. the legend

test('the legend cap on a Cell-Gene strip legend: the first N levels and "+ k more"', () => {
    const tall = { pixels: { width: 900, height: 2400 } };
    const all = cellGene({}, { levels: 30, ...tall }).figure;
    const capped = named(all, 'strip legend')[0];
    assert.equal(capped.text.length, 21, '20 levels (the default cap) and the "+ 10 more" line');
    assert.equal(capped.text[20], '+ 10 more');
    const five = named(cellGene({ look: { legendMax: 5 } }, { levels: 30, ...tall }).figure, 'strip legend')[0];
    assert.deepEqual(five.text, ['L0', 'L1', 'L2', 'L3', 'L4', '+ 25 more']);
    const under = named(cellGene({ look: { legendMax: 5 } }, { levels: 4 }).figure, 'strip legend')[0];
    assert.deepEqual(under.text, ['L0', 'L1', 'L2', 'L3'], 'no "more" line under the cap');
    // the rule (draw.js legendStack, stripLegendParts), for 30 levels, the default cap of 20, a 900 x 600 px figure: the one strip legend
    // takes the whole legend column, 15 lines (14 levels and the "more" line) in one column; at 900 px the column is 21 characters wide,
    // too narrow to wrap by itself (a label keeps 8 characters and 3 go to the swatch). A column list is as long as its room less the
    // "more" line, unless the cap is the lesser: with two columns the room is 30 lines, the cap's 20 levels all fit and 10 are left.
    const short = named(cellGene({}, { levels: 30 }).figure, 'strip legend')[0];
    const shortTwo = named(cellGene({ look: { legendColumns: 2 } }, { levels: 30 }).figure, 'strip legend')[0];
    assert.equal(short.text.length, 15, '14 levels and the "more" line (the slot used to hold 7)');
    assert.equal(short.text[14], '+ 16 more', '30 levels less the 14 listed');
    assert.equal(new Set(short.x).size, 1, 'one column');
    assert.equal(shortTwo.text.length, 21, 'the cap\'s 20 levels and the "more" line');
    assert.equal(shortTwo.text[20], '+ 10 more', '30 levels less the cap\'s 20');
    assert.equal(new Set(shortTwo.x).size, 2, 'two columns');
});

test('"Entries, at most" is what it says: 17 levels with a cap of 100 are all listed, wrapping into columns when one column of the slot is short', () => {
    // operator 2026-11-24: a 17-level category showed 7 entries and "+ 10 more" although the cap was 100
    {
        const legend = named(cellGene({ look: { legendMax: 100 } }, { levels: 17, pixels: { width: 1100, height: 600 } }).figure, 'strip legend')[0];
        assert.equal(legend.text.length, 17, 'a tile of 600 px: every level, no "+ n more" line');
        assert.ok(!legend.text.some((t) => /more$/.test(t)));
    }
    // a short tile (420 px): the colour bar keeps a readable height (draw.js BAR_READABLE_PX) and a long legend takes what is left, in the
    // two columns the legend column's width allows: it was every level when the colour bar was crushed to a sliver
    {
        const legend = named(cellGene({ look: { legendMax: 100 } }, { levels: 17, pixels: { width: 1100, height: 420 } }).figure, 'strip legend')[0];
        assert.equal(legend.text.length, 14, 'a short tile: 13 levels and the "more" line');
        assert.equal(legend.text[13], '+ 4 more');
    }
    // the cap is still the cap, and the line says how many are left
    const below = named(cellGene({ look: { legendMax: 5 } }, { levels: 17, pixels: { width: 1100, height: 600 } }).figure, 'strip legend')[0];
    assert.equal(below.text[below.text.length - 1], '+ 12 more');
    assert.equal(below.text.length, 6);
    // the colour bar and size legend keep a slot of their own while a long strip legend grows
    const figure = cellGene({ look: { legendMax: 100 } }, { levels: 17, pixels: { width: 1100, height: 600 } }).figure;
    assert.ok(figure.layout.annotations.some((a) => a.name === 'strip legend title'));
});

test('Cell-Gene legend columns fill top to bottom; the space moves the legend column', () => {
    const one = named(cellGene({}, { levels: 8 }).figure, 'strip legend')[0];
    assert.deepEqual(new Set(one.x).size, 1, 'one column');
    const two = named(cellGene({ look: { legendColumns: 2 } }, { levels: 8 }).figure, 'strip legend')[0];
    assert.equal(new Set(two.x).size, 2, 'two columns');
    assert.deepEqual(two.y, [0, 1, 2, 3, 0, 1, 2, 3]);
    const wide = cellGene({ look: { legendSpace: 40 } }).figure;
    const plain = cellGene().figure;
    assert.ok(wide.layout.xaxis.domain[1] < plain.layout.xaxis.domain[1] - 0.1, 'a wider legend column leaves the matrix less room');
    assert.ok(Math.abs(wide.layout.xaxis.domain[1] - (0.6 - 0.05)) < 1e-9);
});

test('the legend cap on a count plot: N proxies, the bars they stand for kept, and "+ k more"', () => {
    const { figure } = count({ look: { legendMax: 2 } }, { split: 4 });
    const p = proxies(figure);
    assert.deepEqual(p.map((t) => t.name), ['s0', 's1', '+ 2 more']);
    const bars = figure.data.filter((t) => t.type === 'bar');
    assert.equal(bars.length, 4, 'every level is still drawn');
    assert.ok(bars.every((t) => t.showlegend === false), 'the bars are listed by their proxies');
    // the stack is drawn upside down (the first group on top): its bars are in reverse of the legend
    assert.equal(p[0].legendgroup, bars[bars.length - 1].legendgroup, 'a click on an entry hides its bars');
    assert.deepEqual(figure.legendShown, { entries: 4, shown: 2, more: 2, proxies: true });
    // under the cap, one column, no space set: Plotly's own legend, untouched
    const plain = count({}, { split: 4 }).figure;
    assert.equal(proxies(plain).length, 0);
    assert.equal(plain.data.filter((t) => t.showlegend !== false && t.type === 'bar').length, 4);
});

test('count plot legend columns, position and space reach the legend machinery of Cell Plot (legend-options.js)', () => {
    const { figure } = count({ look: { legendColumns: 2, legendPosition: 'bottom', legendSpace: 30 } }, { split: 4 });
    assert.equal(figure.layout.meta.azLegendColumns, 2);
    assert.equal(figure.layout.meta.azLegendPosition, 'bottom');
    assert.equal(figure.layout.meta.azLegendShare, 0.3);
    assert.equal(figure.layout.legend.orientation, 'h');
    assert.equal(proxies(figure).length, 4);
    const hidden = count({ look: { showLegend: false } }).figure;
    assert.equal(hidden.layout.showlegend, false);
});

// ================================================================================================ 4. the look copied

test('a picked look carries the look, not the titles, and adopting it puts unset fields back to their defaults', () => {
    const from = normalizeCellGene({ look: { fontSize: 18 }, outline: { width: 2 }, titles: { plot: 'Mine' } }).config;
    const look = S.pickLook(from, CG);
    assert.equal(look['look.fontSize'], 18);
    assert.equal(look['outline.width'], 2);
    assert.equal(look['look.grid'], null, 'at its default');
    assert.ok(!('titles.plot' in look), 'a title is not a look');
    const to = S.adoptLook({ look: { bgColor: '#ffffff' }, titles: { plot: 'Theirs' }, totals: true }, look, CG);
    assert.deepEqual(to.look, { fontSize: 18 });
    assert.deepEqual(to.outline, { width: 2 });
    assert.equal(to.titles.plot, 'Theirs');
    assert.equal(to.totals, undefined, 'the totals switch is part of the look and was off');
});

test('the session default of the new kinds keeps their look by path, and a plot on Default follows it', () => {
    assert.ok('cell-gene' in SS.STYLE_TYPES && 'cell-count' in SS.STYLE_TYPES);
    SS.clearSessionStyle();
    const set = SS.setSessionStyle(CG, { look: { fontSize: 20, grid: true }, titles: { plot: 'x' } });
    assert.equal(set, true);
    assert.deepEqual(SS.sessionStyle(CG), { 'look.fontSize': 20, 'look.grid': true });
    const follows = SS.followLook({ version: 1, mode: 'dots', styleDefault: true, look: { bgColor: '#ffffff' } }, CG);
    assert.deepEqual(follows.look, { fontSize: 20, grid: true });
    assert.equal(follows.styleDefault, true);
    // a stored default is cleaned by path: what is not a look of the kind is dropped
    assert.deepEqual(SS.cleanSessionStyles({ 'cell-gene': { 'look.fontSize': 14, 'titles.plot': 'no', evil: 1 } }), { 'cell-gene': { 'look.fontSize': 14 } });
    SS.clearSessionStyle();
});

// ================================================================================================ 5. every option that applies

test('a field that does not apply to a kind is not offered: the Cell-Gene Plot has axis titles, zero lines and ticks per axis in 3D only, no legend position', () => {
    const cg = new Set(S.fieldsOf(CG).map((f) => f.id));
    const cc = new Set(S.fieldsOf(CC).map((f) => f.id));
    for (const id of ['axisLines', 'axisColor', 'axisWidth', 'tickMarks', 'grid', 'legendColumns', 'legendMax', 'legendSpace', 'tickLabels', 'axisTitles', 'zeroLines', 'tickCount']) {
        assert.ok(cg.has(id) && cc.has(id), id);
    }
    // the Cell-Gene Plot's 2D axes carry no title, no zero line and no tick count: those are shown in 3D only (the Count Plot's always)
    for (const id of ['axisTitles', 'zeroLines', 'tickCount']) {
        const field = S.fieldOf(CG, id);
        assert.equal(field.when({ view: '3d' }, CG), true, id);
        assert.equal(field.when({}, CG), false, id);
        assert.equal(S.fieldOf(CC, id).when({}, CC), true, id);
    }
    for (const id of ['legendTitle', 'legendColumnGap', 'legendPosition', 'showLegend']) {
        assert.ok(cc.has(id) && !cg.has(id), id);
    }
    for (const id of ['geneLabels', 'groupLabels', 'outlineWidth', 'totals']) assert.ok(cg.has(id) && !cc.has(id), id);
});

test('axis lines, tick marks and the count plot\'s axis titles, tick labels, zero lines and tick count reach the figure', () => {
    const cg = cellGene({ look: { axisLines: true, axisColor: '#ff0000', axisWidth: 2, tickMarks: true } }).figure.layout;
    assert.equal(cg.xaxis.showline, true);
    assert.equal(cg.xaxis.linecolor, '#ff0000');
    assert.equal(cg.yaxis.linewidth, 2);
    assert.notEqual(cg.yaxis.ticks, '', "on: the builder's tick colour makes Plotly draw them, so none is asked for");
    assert.equal(cg.yaxis.tickcolor, '#ff0000', "the axis colour is the ticks'");
    assert.equal(cellGene({ look: { tickMarks: false } }).figure.layout.yaxis.ticks, '', 'off: none');
    assert.equal(cellGene({}).figure.layout.yaxis.ticks, undefined, 'unset: what the builder draws');
    const cc = count({ look: { axisTitles: false, tickLabels: false, zeroLines: false, tickCount: 4 } }).figure.layout;
    assert.equal(cc.yaxis.title.text, '');
    assert.equal(cc.yaxis.showticklabels, false);
    assert.equal(cc.yaxis.zeroline, false);
    assert.equal(cc.yaxis.nticks, 4, 'the count axis takes the tick count');
    assert.equal(cc.xaxis.nticks, undefined, 'a category axis keeps a tick per level');
});

test('presets: Publication and Bare set the look of the kind; Default puts every copied field back', () => {
    const pub = S.applyPreset({ titles: { plot: 'Kept' } }, 'publication', CC);
    assert.deepEqual(pub.look, { bgColor: '#ffffff', textColor: '#000000', axisColor: '#000000', fontFamily: 'Arial, Helvetica, sans-serif',
        fontSize: 16, grid: false, axisLines: true, axisWidth: 1.5, tickMarks: true, zeroLines: false });
    assert.equal(pub.titles.plot, 'Kept');
    const bare = S.applyPreset({}, 'bare', CG);
    assert.deepEqual(bare.legend, { colorBar: false, sizeLegend: false, strips: false }, 'the Cell-Gene legends are off');
    assert.deepEqual(bare.look, { tickMarks: false }, 'no grid is already the Cell-Gene default; Bare also switches its tick marks off, which are on by default in 2D');
    assert.deepEqual(S.applyPreset(pub, 'default', CC), { titles: { plot: 'Kept' } });
});

test('a declared kind (WP-5b) brings its own order, defaults and the fields it takes', () => {
    S.registerKind('test-kind', { order: ['text', 'axes', 'export'], defaults: { fontSize: 14, grid: false }, applies: ['zeroLines'] });
    assert.deepEqual(S.sectionsOf('test-kind').map((s) => s.id), ['text', 'axes', 'export']);
    assert.equal(S.resolveStyle({}, 'test-kind').fontSize, 14);
    assert.ok(S.fieldOf('test-kind', 'zeroLines'));
    assert.equal(S.fieldOf('test-kind', 'legendPosition'), null);
});


test('the colour bar of a crowded legend column keeps a readable height and ticks that do not touch', () => {
    // a small tile (about 750 x 690, its plot area about 410 px tall), a group legend of six levels beside the colour bar and the size legend
    for (const height of [420, 520, 700]) {
        const fig = cellGene({}, { levels: 6, pixels: { width: 750, height } }).figure;
        const bar = fig.data.find((t) => t.marker && t.marker.colorbar).marker.colorbar;
        const plotPx = height - 20;
        const titleLines = bar.title && bar.title.text ? bar.title.text.split('<br>').length : 0;
        const barPx = bar.len * plotPx - 2 * 4 - titleLines * 17;
        assert.ok(barPx >= 60, `the bar is ${Math.round(barPx)} px tall at ${height} px`);
        assert.ok(bar.nticks >= 2 && barPx / bar.nticks >= 19, `${bar.nticks} ticks on ${Math.round(barPx)} px: no two closer than a line`);
    }
});

// ================================================================================================ 5. legend length (0.9.6)

const barY = (fig) => fig.data.filter((t) => t.type === 'bar').map((t) => [t.name, t.y]);
const lines = (fig) => proxies(fig).map((t) => t.name);

test('legend length on the count plot: the default is as before, "all" keeps the figure\'s own legend, the plot is drawn the same', () => {
    const none = count({}, { split: 30 });
    assert.equal(proxies(none.figure).length, 26, 'the default 25 and the "+ 5 more" line');
    assert.equal(lines(none.figure)[25], '+ 5 more');
    const all = count({ look: { legendMax: 'all' } }, { split: 30 });
    assert.equal(proxies(all.figure).length, 0, 'no proxies: the figure\'s own legend lists all 30');
    assert.equal(all.figure.data.filter((t) => t.type === 'bar' && t.showlegend !== false).length, 30);
    assert.equal(all.figure.legendShown.more, 0);
    assert.deepEqual(barY(none.figure), barY(all.figure), 'display only: every bar is drawn with its values');
    assert.equal(none.figure.data.filter((t) => t.type === 'bar').length, 30, 'every bar is drawn');
    // all in columns: every entry, no line
    const columns = count({ look: { legendMax: 'all', legendColumns: 2 } }, { split: 30 });
    assert.equal(proxies(columns.figure).length, 30);
});

test('the "+ N more" line of the count plot: its hover names the hidden entries in order, and a click does nothing', () => {
    const f = count({ look: { legendMax: 3 } }, { split: 40 }).figure;
    const more = proxies(f).filter((t) => t.azMore === true);
    assert.equal(more.length, 1);
    assert.equal(more[0].name, '+ 37 more');
    const hover = more[0].azHover.split('\n');
    assert.equal(hover.length, 32, '30 names, "and 7 more", and the way out');
    assert.equal(hover[0], 's3');
    assert.equal(hover[29], 's32');
    assert.equal(hover[30], 'and 7 more');
    assert.equal(hover[31], 'Plot options › Legend lists all.');
    assert.equal(proxies(f).filter((t) => !t.azMore && t.azHover !== undefined).length, 0, 'only the line has a hover');
});

test('a stored "all" and the cap read by the Cell-Gene legend layout', () => {
    assert.equal(P.cellGeneLegend(S.resolveStyle({ look: { legendMax: 'all' } }, CG)).max, Infinity);
    assert.equal(P.cellGeneLegend(S.resolveStyle({}, CG)).max, 20);
    assert.equal(P.cellGeneLegend(S.resolveStyle({ look: { legendMax: 7 } }, CG)).max, 7);
});

test('legend length on the Cell-Gene Plot: "all" lists every level in a tall tile; a short one says "+ N more" and that there is no room', () => {
    const tall = { pixels: { width: 900, height: 2400 } };
    const all = named(cellGene({ look: { legendMax: 'all' } }, { levels: 30, ...tall }).figure, 'strip legend')[0];
    assert.equal(all.text.length, 30, 'all 30 levels (the default 20 cut at 20)');
    assert.ok(!all.text.some((t) => /more$/.test(t)));
    const short = named(cellGene({ look: { legendMax: 'all' } }, { levels: 30 }).figure, 'strip legend')[0];
    const last = short.text.length - 1;
    assert.match(short.text[last], /^\+ \d+ more$/);
    assert.ok(short.text.length < 30, 'the room, not the number, cut it');
    assert.equal(short.hoverinfo, 'text');
    const hover = short.hovertext[last].split('<br>');
    assert.equal(hover[0], `L${last}`, 'the first hidden level');
    assert.equal(hover[hover.length - 1], 'No room for the rest: enlarge the plot, or give the legend more Space.');
    // a number the room allows: the hover says how to list all
    const five = named(cellGene({ look: { legendMax: 5 } }, { levels: 30, ...tall }).figure, 'strip legend')[0];
    assert.equal(five.hovertext[5].split('<br>').pop(), 'Plot options › Legend lists all.');
    // no line, no hover where nothing is cut
    const none = named(cellGene({}, { levels: 4 }).figure, 'strip legend')[0];
    assert.equal(none.hoverinfo, 'skip');
});

test('legend length on the Cell-Gene Plot: "all" wraps into more columns than a number does', () => {
    const wide = { pixels: { width: 2400, height: 420 } };
    const number = named(cellGene({ look: { legendMax: 100 } }, { levels: 40, ...wide }).figure, 'strip legend')[0];
    const all = named(cellGene({ look: { legendMax: 'all' } }, { levels: 40, ...wide }).figure, 'strip legend')[0];
    assert.ok(new Set(number.x).size <= 4, 'a number wraps into at most 4 columns');
    assert.ok(new Set(all.x).size > new Set(number.x).size, 'all takes more');
    assert.ok(new Set(all.x).size <= 8);
});

test('a box figure with a title of its own has the room for it, one without is as before, and a matrix keeps the room it makes itself', async () => {
    const { boxFigure } = await import('../../../static/js/panels/cell-gene/draw-box.js'), { summarize } = await import('../../../static/js/utils/box-summary.js');
    const item = { label: 'A', section: { index: 0, title: '' }, record: summarize(Float64Array.from([0, 1, 2])), count: 3, unit: 'cells' };
    const top = (plotTitle, look = {}) => P.applyPlotStyle(boxFigure({ mode: 'box', items: [item], pixels: { width: 900, height: 600 }, plotTitle }, LIGHT), S.resolveStyle({ look, titles: { plot: plotTitle } }, 'cell-gene'), 'cell-gene').layout.margin.t;
    const none = top(undefined);
    assert.equal(top('T', { fontSize: 12 }) - none, 12 + 4 + 16);
    assert.equal(top('T', { fontSize: 21 }) - none, 21 + 4 + 16);
    const matrix = { data: [], layout: { margin: { t: 40, l: 0, r: 0, b: 0 }, title: { text: 'T' } } };
    assert.equal(P.applyPlotStyle(matrix, S.resolveStyle({ titles: { plot: 'T' } }, 'cell-gene'), 'cell-gene').layout.margin.t, 40);
});
