/**
 * What the page's reference graph (`dependsOn` of static/js/utils/panel-references.js, read by `findCycle` of
 * static/js/utils/table-resolver.js) says of chains that pass through one panel twice, by different parts of it. A characterization:
 * it pins the behaviour of today (design-0100-plot-spec.md section 5). The graph's nodes are whole panels; its one refinement by part
 * is that a column a table shows and does not filter on is no edge. `annzarro/tests/agent/test_check_reference_chains.py` pins what
 * `check` says of the same four documents, which differs in both directions.
 *
 * Run:  node --test annzarro/tests/js/reference-chains.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { registerReferences, registerPanelSourceType, setReferenceHost, dependsOn, referencesWithin } =
    await import('../../../static/js/utils/panel-references.js');
const { findCycle } = await import('../../../static/js/utils/table-resolver.js');
const { getColumnKey } = await import('../../../static/js/utils/column-key.js');

// The provider types and the grouping's references are registered by modules that need a page (cell-group-source.js,
// group-stat-source.js, cell-grouping.js); these stand in for them with the same shape as cell-grouping/factors.js `sourceReferences`.
registerPanelSourceType('cell-group');
registerPanelSourceType('group-stat');
registerReferences('cell-grouping', (cfg) => (Array.isArray(cfg.partitionings) ? cfg.partitionings : [])
    .map((p) => p && p.source)
    .filter((s) => s && typeof s.key === 'string' && ['table', 'gene-score', 'cell-group'].includes(s.type))
    .map((s) => ({ id: s.key, via: 'partitioning', get: () => s.key, set: (v) => { s.key = v; } })));

function page(panels) {
    setReferenceHost({
        panel: (id) => (Object.prototype.hasOwnProperty.call(panels, id) ? panels[id] : null),
        ids: () => Object.keys(panels)
    });
    return panels;
}

const filteredOn = (column) => ({ logic: 'AND', criteria: [{ origData: getColumnKey(column), condition: '=', value: ['x'] }] });
const groupingOf = (source) => ({ type: 'cell-grouping', config: { partitionings: [{ source }] } });

test('D1: a table that only shows a grouping made from its rows is no loop (the table passes through the chain twice)', () => {
    const column = { type: 'cell-group', key: 'cell-grouping-b' };
    page({
        'cell-table-a': { type: 'cell-table', config: { columns: [column] } },
        'cell-grouping-b': groupingOf({ type: 'table', key: 'cell-table-a' })
    });
    assert.deepEqual(dependsOn('cell-table-a'), [], 'a column shown is no edge');
    assert.deepEqual(dependsOn('cell-grouping-b'), ['cell-table-a']);
    assert.equal(findCycle('cell-table-a', dependsOn), null);
    assert.equal(findCycle('cell-grouping-b', dependsOn), null);
});

test('D1 with the table filtered on that column is a loop', () => {
    const column = { type: 'cell-group', key: 'cell-grouping-b' };
    page({
        'cell-table-a': { type: 'cell-table', config: { columns: [column], searchBuilderConfig: filteredOn(column) } },
        'cell-grouping-b': groupingOf({ type: 'table', key: 'cell-table-a' })
    });
    assert.deepEqual(findCycle('cell-table-a', dependsOn), ['cell-table-a', 'cell-grouping-b', 'cell-table-a']);
});

test('D2: a gene table that only shows the statistic of a grouping made from its score is no loop; filtered on it, it is one', () => {
    const column = { type: 'group-stat', key: 'cell-grouping-b', column: 'mean' };
    const panels = page({
        'gene-table-a': { type: 'gene-table', config: { columns: [column] } },
        'cell-grouping-b': groupingOf({ type: 'gene-score', key: 'gene-table-a' })
    });
    assert.equal(findCycle('gene-table-a', dependsOn), null);
    panels['gene-table-a'].config.searchBuilderConfig = filteredOn(column);
    assert.deepEqual(findCycle('gene-table-a', dependsOn), ['gene-table-a', 'cell-grouping-b', 'gene-table-a']);
});

test('the listing of a saved set still names the shown column as a use of the grouping, though it is no edge', () => {
    const { uses, usedBy } = referencesWithin([
        { id: 'cell-table-a', type: 'cell-table', config: { columns: [{ type: 'cell-group', key: 'cell-grouping-b' }] } },
        { id: 'cell-grouping-b', type: 'cell-grouping', config: { partitionings: [{ source: { type: 'table', key: 'cell-table-a' } }] } }
    ]);
    assert.deepEqual(uses.get('cell-table-a'), []);
    assert.deepEqual(usedBy.get('cell-grouping-b'), ['cell-table-a']);
    assert.deepEqual(uses.get('cell-grouping-b'), ['cell-table-a']);
});
