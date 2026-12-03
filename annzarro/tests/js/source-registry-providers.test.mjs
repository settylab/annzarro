/**
 * The providers each consumer is offered, exactly (utils/source-registry.js), with the page's own set registered in the order
 * main.js imports them.
 *
 * A new provider changes these lists on purpose, and this test is where that is said: a test that read the lists through a
 * browser (test_gene_score_plots.py, the registry test) went stale when T5a added the Cell Table as a Cell Plot source, and
 * the browser suite is not what runs on every change. This one runs in the Node stage of L1, always, in milliseconds.
 * A Cell Plot lists gene scores, groupings and cell tables; a Gene Plot lists group and table statistics, and neither a gene
 * score nor a cell source.
 *
 * Run:  node --test annzarro/tests/js/source-registry-providers.test.mjs
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';

// the order main.js imports them: it is the order a menu lists them
await import('../../../static/js/utils/score-source.js');
await import('../../../static/js/utils/cell-group-source.js');
await import('../../../static/js/utils/cell-table-source.js');
await import('../../../static/js/utils/group-stat-source.js');
await import('../../../static/js/utils/table-stat-source.js');
const R = await import('../../../static/js/utils/source-registry.js');

const types = (consumer, roles) => R.sourcesFor(consumer, roles).map((p) => p.type);

test('a Cell Plot is offered gene scores, groupings and cell tables on every axis and as its colour', () => {
    for (const role of ['x', 'y', 'z', 'color']) {
        assert.deepEqual(types('cell-plot', [role]), ['gene-score', 'cell-group', 'table'], `Cell Plot ${role}`);
    }
});

test('only a grouping is a Cell Plot hover source', () => {
    assert.deepEqual(R.hoverSources('cell-plot').map((p) => p.type), ['cell-group']);
});

test('a Gene Plot is offered group statistics and table statistics on every axis and as its colour, no cell source', () => {
    for (const role of ['x', 'y', 'z', 'color']) {
        assert.deepEqual(types('gene-plot', [role]), ['group-stat', 'table-stat'], `Gene Plot ${role}`);
    }
});

test('a cell table is a source of the Cell Plot alone: not a Gene Plot, not a Cell Table column', () => {
    assert.ok(!types('gene-plot', ['x']).includes('table'));
    assert.ok(!types('cell-table', ['column']).includes('table'));
});
