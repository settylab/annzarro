/**
 * A level of a categorical column is shown by its own name in a count plot's lists (the levels pop-over, the ticks, the legend), also
 * when another axis has a level of the same text: v0.9.5 read "leiden=0" and "leiden=1" there but "2", "3", "4" (a split by a column
 * whose levels are 0 and 1). The `column=name` form is SHR-9's for a label two axes share, and a line that joins two axes (the hover)
 * is where that is needed; a boolean column is never qualified (cell-grouping-model.test.mjs, "a boolean factor reads its name").
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const M = await import('../../../static/js/utils/count-plot-model.js');
const D = await import('../../../static/js/panels/cell-count/draw.js');
const { PLOT_PALETTES } = await import('../../../static/js/utils/plot-theme.js');

const obs = (key) => ({ source: { type: 'obs', key } });
const words = { count: 'Cell count', fill: 'Fill', hoverCount: 'Cells', hoverShare: 'Share', share: () => 'Share', measure: () => 'm', topLevel: () => 'top' };
const opts = () => ({ options: {}, words, inputNames: { x: 'leiden', split: 'twin' }, palette: ['#111111'], theme: PLOT_PALETTES.light });
const norm = (config) => M.normalizeCountPlot({ version: 1, ...config }).config;

const contract = (axes, counts, n) => ({ reply: { n_shown: n, n_counted: n, axes: axes.map((a) => ({ n_outside: [0, 0], ...a })) }, counts, measures: null });
const tableOf = (config, axes, counts, inputs) => M.countTable(config, M.readGrid(contract(axes, counts, counts.reduce((a, b) => a + b, 0))), inputs.map((input) => ({ input })));

const LEIDEN = ['c:0', 'c:1', 'c:2', 'c:3', 'c:4'];
const TWIN = ['c:0', 'c:1'];

test('levels 0 and 1 of a column read as their own names though another axis has levels 0 and 1', () => {
    const config = norm({ mode: 'bar', x: obs('leiden'), split: obs('twin') });
    const table = tableOf(config, [{ levels: LEIDEN }, { levels: TWIN }], Array.from({ length: 10 }, (_, i) => i + 1), ['x', 'split']);
    const [x, split] = M.levelLabelsOf(config, table);
    assert.deepEqual(LEIDEN.map((id) => x.get(id)), ['0', '1', '2', '3', '4']);
    assert.deepEqual(TWIN.map((id) => split.get(id)), ['0', '1']);
    assert.deepEqual(D.countFigure(config, table, opts()).layout.xaxis.ticktext, ['0', '1', '2', '3', '4']);
});

test('the hover line that joins two axes qualifies the label they share, and only that one', () => {
    const config = norm({ mode: 'bar', x: obs('leiden'), split: obs('twin') });
    const table = tableOf(config, [{ levels: LEIDEN }, { levels: TWIN }], Array.from({ length: 10 }, (_, i) => i + 1), ['x', 'split']);
    const hover = D.countFigure(config, table, opts()).data.flatMap((t) => t.hovertext);
    assert.ok(hover.some((h) => h.startsWith('leiden=0 × twin=0<br>')), hover.join(' | '));
    assert.ok(hover.some((h) => h.startsWith('2 × 1<br>')), hover.join(' | '));
});

test('a boolean axis keeps the name the design gives it, and is never qualified', () => {
    const config = norm({ mode: 'bar', x: obs('leiden'), split: obs('is_doublet') });
    const table = tableOf(config, [{ levels: LEIDEN }, { levels: ['c:false', 'c:true'], boolean: true }], Array.from({ length: 10 }, (_, i) => i + 1), ['x', 'split']);
    const [x, split] = M.levelLabelsOf(config, table);
    assert.deepEqual(LEIDEN.map((id) => x.get(id)), ['0', '1', '2', '3', '4']);
    assert.deepEqual([split.get('c:false'), split.get('c:true')], ['not is_doublet', 'is_doublet']);
});

test('a categorical column with two levels is not boolean: A and B, and 0 and 1, read as their names, hover included', () => {
    for (const levels of [['c:A', 'c:B'], ['c:0', 'c:1']]) {
        const config = norm({ mode: 'bar', x: obs('leiden'), split: obs('two') });
        const table = tableOf(config, [{ levels: LEIDEN }, { levels }], Array.from({ length: 10 }, (_, i) => i + 1), ['x', 'split']);
        const [, split] = M.levelLabelsOf(config, table);
        assert.deepEqual(levels.map((id) => split.get(id)), levels.map((id) => id.slice(2)));
        const o = { ...opts(), inputNames: { x: 'leiden', split: 'two' } };
        const hover = D.countFigure(config, table, o).data.flatMap((t) => t.hovertext).map((h) => h.split('<br>')[0]);
        assert.ok(hover.includes(`2 × ${levels[1].slice(2)}`), hover.join(' | '));
    }
});
