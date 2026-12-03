/**
 * A cell table as a Cell Plot source (grouping-top-level-082.md 6, T5a): the series, the stored form, what names the table.
 *
 * Run:  node --test annzarro/tests/js/cell-table-source.test.mjs
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
const { tableSeries, levelNames, readsTableSource, isTableSetting } = await import('../../../static/js/utils/cell-table-source.js');
const { getSource } = await import('../../../static/js/utils/source-registry.js');
const { referencesWithin, remapReferences } = await import('../../../static/js/utils/panel-references.js');
await import('../../../static/js/panels/summaries/index.js');

test('the two levels are "in T" and "not in T", with fixed ids, in that order', () => {
    assert.deepEqual(levelNames('Table 1'), ['in Table 1', 'not in Table 1']);
    const s = tableSeries(Uint8Array.from([1, 0, 0, 1, 1]), 'Table 1');
    assert.deepEqual([...s.codes], [0, 1, 1, 0, 0]);
    assert.deepEqual(s.categories, ['in Table 1', 'not in Table 1']);
    assert.deepEqual(s.ids, ['in', 'out']);
    assert.deepEqual(s.legendRank, [0, 1]);
    assert.equal(s.type, 'categorical');
    assert.equal(s.colours.length, 2);
    assert.notEqual(s.colours[0], s.colours[1]);
});

test('a table with no row passing is all "not in", one with every row all "in"', () => {
    assert.deepEqual([...tableSeries(new Uint8Array(3), 'T').codes], [1, 1, 1]);
    assert.deepEqual([...tableSeries(Uint8Array.from([1, 1, 1]), 'T').codes], [0, 0, 0]);
});

test('it is a Cell Plot source on colour and every axis, not on hover, not for a Gene Plot', () => {
    const p = getSource('table');
    assert.deepEqual(p.consumers, ['cell-plot']);
    assert.deepEqual(p.axes, ['x', 'y', 'z', 'color']);
    assert.equal(p.valueType, 'categorical');
    assert.equal(p.entity, 'cells');
});

test('readsTableSource: any of colour, x, y, z naming the table', () => {
    const T = { type: 'table', key: 'cell-table-A' };
    assert.equal(readsTableSource({ color: T }, 'cell-table-A'), true);
    assert.equal(readsTableSource({ x: { type: 'obsm' }, z: T }, 'cell-table-A'), true);
    assert.equal(readsTableSource({ color: T }, 'cell-table-B'), false);
    assert.equal(readsTableSource({ color: { type: 'obs', key: 'cell-table-A' } }, 'cell-table-A'), false);
    assert.equal(readsTableSource(null, 'x'), false);
    assert.equal(isTableSetting(T), true);
});

test('a plot that colours by a table uses it: the table is kept in use and follows a remap', () => {
    const plot = { id: 'cell-plot-P', type: 'cell-plot', config: { color: { type: 'table', key: 'cell-table-A', label: 'Table 1' }, tableFilter: 'none' } };
    const table = { id: 'cell-table-A', type: 'cell-table', config: {} };
    const refs = referencesWithin([plot, table]);
    assert.deepEqual(refs.usedBy.get('cell-table-A'), ['cell-plot-P']);
    assert.deepEqual(refs.uses.get('cell-plot-P'), ['cell-table-A']);
    remapReferences([plot.config], new Map([['cell-table-A', 'cell-table-Z']]));
    assert.equal(plot.config.color.key, 'cell-table-Z');
});

test('the codes are the only per-cell array a table colour makes (one byte a cell)', () => {
    const n = 100000;
    const flags = new Uint8Array(n).fill(1);
    const series = tableSeries(flags, 'Table 1');
    const perCell = [];
    const walk = (value, path) => {
        if (ArrayBuffer.isView(value) || Array.isArray(value)) { if (value.length >= n) perCell.push([path, value.length]); return; }
        if (value && typeof value === 'object') for (const [k, v] of Object.entries(value)) walk(v, `${path}.${k}`);
    };
    walk(series, 'series');
    assert.deepEqual(perCell, [['series.codes', n]]);
    assert.equal(series.codes instanceof Uint8Array, true);
    assert.notEqual(series.codes, flags, 'the table\'s own flags (kept by the page for its other readers) are not changed');
    assert.equal(flags.every((v) => v === 1), true);
});

test('the "not in" grey is the one given, and the plot theme\'s by default', () => {
    assert.equal(tableSeries(new Uint8Array(2), 'T', '#123456').colours[1], '#123456');
    assert.match(tableSeries(new Uint8Array(2), 'T').colours[1], /^#[0-9a-f]{6}$/);
});

test('a saved plot coloured by a table is summarized by the table\'s title and uses it', async () => {
    const { summarizeConfig } = await import('../../../static/js/utils/panel-summary.js');
    const config = { x: { type: 'obsm', key: 'X_umap', column: '0' }, y: { type: 'obsm', key: 'X_umap', column: '1' }, z: null,
        color: { type: 'table', key: 'cell-table-A', column: '', label: 'Table 1' }, tableFilter: 'none' };
    const s = summarizeConfig('cell-plot', config, { titleOf: (id) => (id === 'cell-table-A' ? 'Markers' : null) });
    assert.match(s.short, /color Table 1/);
    assert.equal(s.inputs.find((r) => r.label === 'Color by').value, 'Table 1');
});
