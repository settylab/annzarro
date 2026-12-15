/**
 * An UpSet's Labels (Count, Percent, None) and Log count axis, and the numbers on the set-size bars (design-sets-order-ux.md 4, items 9 and
 * 10): the figure and the options the controls read.
 *
 * Run:  node --test annzarro/tests/js/upset-options.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });

const S = await import('../../../static/js/utils/set-plot-model.js');
const M = await import('../../../static/js/utils/count-plot-model.js');
const K = await import('../../../static/js/panels/cell-count/controls-model.js');
const D = await import('../../../static/js/panels/cell-count/draw-sets.js');
const { PLOT_PALETTES } = await import('../../../static/js/utils/plot-theme.js');

const sets = (k) => Array.from({ length: k }, (_, s) => ({ source: { type: 'obs', key: `c${s}` }, member: { op: '>', value: s } }));
function plotOf(config, counts, noValue = []) {
    const k = config.sets.length;
    const axes = Array.from({ length: k }, (_, s) => ({ kind: 'member', levels: ['@in', '@out'], n_outside: [0, 0], ...(noValue[s] !== undefined ? { n_no_value: noValue[s] } : {}) }));
    const total = counts.reduce((a, b) => a + b, 0);
    const grid = M.readGrid({ reply: { n_shown: total, n_counted: total, axes }, counts: Float64Array.from(counts), measures: null });
    return S.setPlotModel(config, M.countTable(config, grid, config.sets.map((_, s) => ({ input: 'sets', set: s }))), { names: ['Old', 'Young', 'HSPC'].slice(0, k) });
}
const COUNTS = [500, 30, 20, 900, 10, 40, 7, 3];
const trace = (fig, name) => fig.data.find((d) => d.name === name);

test('Labels: Count is the default and what a link without the field drew; Percent and None are stored; a bar field is not an UpSet\'s', () => {
    assert.equal(S.upsetLabel({}), 'count');
    assert.equal(S.upsetLabel({ labels: true }), 'count');
    assert.equal(S.upsetLabel({ labels: 'share' }), 'count', 'a Venn\'s or a bar\'s kind is not offered here');
    assert.equal(S.upsetLabel({ labels: 'percent' }), 'percent');
    assert.equal(K.drawOptions({ mode: 'upset' }).labels, 'count');
    assert.equal(K.drawOptions({ mode: 'upset', labels: 'none' }).labels, 'none');
    assert.deepEqual(K.labelChoices({ mode: 'upset' }).map((c) => c.value), ['count', 'percent', 'none']);
    assert.deepEqual(K.labelChoices({ mode: 'bar' }).map((c) => c.value), ['none', 'count', 'share', 'percent']);
    assert.equal(K.drawOptions({ mode: 'upset', log: true }).log, true);
    assert.equal(K.drawOptions({ mode: 'venn', log: true }).log, false);
    assert.equal(K.rowsOf('upset').labels, true);
    assert.equal(K.rowsOf('upset').log, true);
});

test('the bars print their count, their share as a percent, or nothing', () => {
    const config = { version: 1, mode: 'upset', sets: sets(3) };
    const plot = plotOf(config, COUNTS);
    const text = (labels) => trace(D.buildFigure(plot, PLOT_PALETTES.light, { labels, width: 2000 }), 'intersections').text.filter(Boolean);
    assert.ok(text('count').includes('900'));
    assert.ok(text('percent').every((t) => t.endsWith('%')));
    assert.equal(text('none').length, 0);
});

test('Log count axis: both count axes are logarithmic, the set-size axis keeps room for its numbers', () => {
    const plot = plotOf({ version: 1, mode: 'upset', sets: sets(3) }, COUNTS);
    const lin = D.buildFigure(plot, PLOT_PALETTES.light, { width: 2000 });
    const log = D.buildFigure(plot, PLOT_PALETTES.light, { width: 2000, logCounts: true });
    assert.equal(lin.layout.yaxis.type, 'linear');
    assert.equal(log.layout.yaxis.type, 'log');
    assert.equal(log.layout.xaxis2.type, 'log');
    const top = plot.sets.reduce((a, s) => Math.max(a, s.size), 0);
    assert.ok(lin.layout.xaxis2.range[0] > top && lin.layout.xaxis2.range[1] === 0, 'runs leftwards past the longest bar');
    assert.ok(log.layout.xaxis2.range[0] > Math.log10(top));
});

test('the set-size bars carry their cells at the end, and their hover adds the share and the cells without a value', () => {
    const plot = plotOf({ version: 1, mode: 'upset', sets: sets(3) }, COUNTS, [undefined, 25, undefined]);
    const fig = D.buildFigure(plot, PLOT_PALETTES.light, { width: 2000 });
    const bars = trace(fig, 'set sizes');
    assert.deepEqual(bars.text, plot.sets.map((s) => s.size.toLocaleString('en-US')));
    assert.equal(bars.textposition, 'outside');
    const young = plot.sets.findIndex((s) => s.name === 'Young');
    assert.match(bars.hovertext[young], /^Young<br>[\d,]+ cells \(\d+(\.\d)?%\)<br>25 without a value, counted as out$/);
    const old = plot.sets.findIndex((s) => s.name === 'Old');
    assert.equal(bars.hovertext[old].split('<br>').length, 2, 'no line for cells that all have a value');
    // narrow: the numbers sit under the matrix and the axis runs the usual way
    const narrow = D.buildFigure(plot, PLOT_PALETTES.light, { width: 300 });
    assert.deepEqual(narrow.layout.xaxis2.range[0], 0);
});
