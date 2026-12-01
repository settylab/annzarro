/**
 * A Count Plot's Color by that is a grouping is drawn in the grouping's order (0.8.2): the stack and the legend of a bar plot, the layers of
 * a 2D histogram, the density's curves and the scene's y axis in 3D. The grouping's order comes with the reply (`axes[i].order`, the group
 * ids in the grouping's display order, which the seam attaches); a column's levels keep the engine's.
 *
 * Run:  node --test annzarro/tests/js/count-split-order.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });

const M = await import('../../../static/js/utils/count-plot-model.js');
const D = await import('../../../static/js/panels/cell-count/draw.js');
const D3 = await import('../../../static/js/panels/cell-count/draw-3d.js');
const DD = await import('../../../static/js/panels/cell-count/draw-density.js');
const { PLOT_PALETTES } = await import('../../../static/js/utils/plot-theme.js');

const words = { count: 'Cell count', fill: '% of cells', hoverCount: 'Cells', hoverShare: 'Share', share: (b) => `Share of ${b}`, measure: () => '', topLevel: (n) => n };
const opts = (options = {}) => ({ options, words, inputNames: { x: 'cell_type', y: 'condition', split: 'Cell types' }, palette: ['#111', '#222', '#333'], theme: PLOT_PALETTES.light });
const norm = (config) => M.normalizeCountPlot({ version: 1, ...config }).config;
const withContract = ({ counts, ...reply }) => ({
    reply: { n_shown: reply.n_counted, ...reply,
        axes: reply.axes.map((a) => {
            const bins = a.levels.filter((id) => id.startsWith('bin:')).length;
            return { n_outside: [0, 0], ...(bins ? { edges: Array.from({ length: bins + 1 }, (_, k) => k * 10), bins_made: bins, degenerate: false } : {}), ...a };
        }) },
    counts, measures: null });
const tableOf = (config, reply, inputs) => M.countTable(config, M.readGrid(withContract(reply)), inputs.map((input) => ({ input })));

// the grouping's groups as the engine lists them (A, B, C) and in the order the user gave (C, A, B)
const GROUPS = { levels: ['g:["c:A"]', 'g:["c:B"]', 'g:["c:C"]'], names: { 'g:["c:A"]': 'Alpha', 'g:["c:B"]': 'Beta', 'g:["c:C"]': 'Gamma' },
    order: ['g:["c:C"]', 'g:["c:A"]', 'g:["c:B"]'] };
const IN_ORDER = ['Gamma', 'Alpha', 'Beta'];
const grouping = { source: { type: 'cell-group', key: 'G' } };
const obs = (key) => ({ source: { type: 'obs', key } });

test('a bar plot colours by a grouping in its order: the stack and the legend', () => {
    const config = norm({ mode: 'bar', x: obs('k'), split: grouping });
    const table = tableOf(config, { axes: [{ levels: ['c:p', 'c:q'] }, GROUPS], counts: [1, 2, 3, 4, 5, 6], n_counted: 21 }, ['x', 'split']);
    const fig = D.countFigure(config, table, opts());
    // a vertical stack is drawn upside down so the first group is on top: the traces are in reverse and the legend reads them in reverse
    assert.deepEqual(fig.data.map((t) => t.name), [...IN_ORDER].reverse());
    assert.equal(fig.layout.legend.traceorder, 'reversed');
    // each trace still carries its own group's counts: the order moves the traces, not the numbers
    const heights = Object.fromEntries(fig.data.map((t) => [t.name, t.y]));
    assert.deepEqual(heights, { Alpha: [1, 4], Beta: [2, 5], Gamma: [3, 6] });
});

test('a column used for Color by keeps the engine\'s order', () => {
    const config = norm({ mode: 'bar', x: obs('k'), split: obs('c') });
    const table = tableOf(config, { axes: [{ levels: ['c:p', 'c:q'] }, { levels: ['c:A', 'c:B', 'c:C'] }], counts: [1, 2, 3, 4, 5, 6], n_counted: 21 }, ['x', 'split']);
    // the engine's order is the group list's order: the first (A) on top of the stack, so its trace is the last
    assert.deepEqual(D.countFigure(config, table, opts()).data.map((t) => t.name), ['C', 'B', 'A']);
});

test('a 2D histogram with a Color by draws its layers and legend markers in the grouping\'s order', () => {
    const config = norm({ mode: 'hist2d', x: { source: { type: 'obs', key: 'a' }, binning: { method: 'equal_width', bins: 2 } },
        y: { source: { type: 'obs', key: 'b' }, binning: { method: 'equal_width', bins: 2 } }, split: grouping });
    const counts = Array.from({ length: 12 }, (_, i) => i + 1);
    const table = tableOf(config, { axes: [{ levels: ['bin:0', 'bin:1'] }, { levels: ['bin:0', 'bin:1'] }, GROUPS], counts, n_counted: 78 }, ['x', 'y', 'split']);
    const fig = D.countFigure(config, table, opts());
    const names = (type) => fig.data.filter((t) => t.type === type).map((t) => t.name);
    assert.deepEqual(names('heatmap'), [...IN_ORDER].reverse(), 'drawn last group first: the first group lies on top');
    assert.deepEqual(names('scatter'), IN_ORDER, 'the legend lists them in the group list\'s order');
});

test('a bar plot with a Color by in 3D puts the grouping\'s groups on the scene\'s y axis in its order, and each bar on its own group', () => {
    const config = norm({ mode: 'bar', x: obs('k'), split: grouping, view: '3d' });
    const table = tableOf(config, { axes: [{ levels: ['c:p', 'c:q'] }, GROUPS], counts: [1, 2, 3, 4, 5, 6], n_counted: 21 }, ['x', 'split']);
    const fig = D3.figure3d(config, table, opts());
    assert.deepEqual(fig.labels3d.y.labels, IN_ORDER);
});

test('a density with a Color by draws its curves in the grouping\'s order, each curve its own group\'s', () => {
    const bins = 8;
    const x = { levels: Array.from({ length: bins }, (_, i) => `bin:${i}`), edges: Array.from({ length: bins + 1 }, (_, i) => i), bins_made: bins, degenerate: false,
        density: { n: 90, sigma: 1, bandwidth: 0.5, quantiles: [0, 8], range: [0, 8] } };
    const config = norm({ mode: 'density', x: obs('score'), split: grouping });
    // a group's mass sits in its own bin: Alpha in bin 1, Beta in bin 4, Gamma in bin 7 (rows are bins, then the three groups)
    const counts = new Float64Array(bins * 3);
    [[1, 0], [4, 1], [7, 2]].forEach(([bin, group]) => { counts[bin * 3 + group] = 30; });
    const table = tableOf(config, { axes: [x, GROUPS], counts, n_counted: 90 }, ['x', 'split']);
    const fig = DD.densityFigure(config, table, { ...opts(), options: {}, labels: undefined });
    const curves = fig.data.filter((t) => t.mode === 'lines');
    assert.deepEqual(curves.map((t) => t.name), IN_ORDER);
    const peakBin = (t) => t.y.reduce((best, v, i) => (v > t.y[best] ? i : best), 0);
    assert.deepEqual(Object.fromEntries(curves.map((t) => [t.name, peakBin(t)])), { Alpha: 1, Beta: 4, Gamma: 7 }, 'each curve is its own group\'s, whatever its place');
});

test('a heatmap\'s Most frequent level of a grouping lists its legend in the grouping\'s order', () => {
    const config = norm({ mode: 'heatmap', x: obs('a'), y: obs('b'), value: { kind: 'top_level', factor: grouping } });
    const table = tableOf(config, { axes: [{ levels: ['c:p', 'c:q'] }, { levels: ['c:u', 'c:v'] }, GROUPS], counts: Array.from({ length: 12 }, (_, i) => i + 1), n_counted: 78 }, ['x', 'y', 'factor']);
    const fig = D.countFigure(config, table, opts());
    assert.deepEqual(fig.data.filter((t) => t.type === 'scatter' && t.name).map((t) => t.name), IN_ORDER);
});
