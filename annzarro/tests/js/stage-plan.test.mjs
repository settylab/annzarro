/**
 * The plan of a staged headless export: plots to the closed list, everything else as saved, `uses` from the saved references.
 *
 * Run:  node --test annzarro/tests/js/stage-plan.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { stagePlan, pruneHierarchy, PLOT_TYPES } = await import('../../../static/js/utils/stage-plan.js');
const { panelSetToView } = await import('../../../static/js/utils/deeplink.js');

const tile = (id) => ({ type: 'tile', id });
const split = (children, direction = 'horizontal', percentages = null) => ({
    type: 'split', direction, children, panes: children.map((_, i) => ({ percentage: percentages ? percentages[i] : 100 / children.length }))
});
const set = (hierarchy, panelConfigs) => ({ name: 'S', view: { v: 1, layout: { v: 1, controlState: {}, hierarchy, panelConfigs } } });
const ids = (nodes) => JSON.stringify(nodes).match(/"id":"[^"]+"/g)?.map((s) => s.slice(6, -1)) ?? [];

test('the plots are the four image panels', () => {
    assert.deepEqual([...PLOT_TYPES], ['cell-plot', 'gene-plot', 'cell-gene', 'cell-count']);
});

test('open plots leave the layout and are listed in layout order; tables and the rest stay as saved', () => {
    const doc = set([split([tile('cell-plot-1'), split([tile('cell-table-1'), tile('gene-plot-1')], 'vertical'), tile('cell-count-1')])], {
        'cell-plot-1': { id: 'cell-plot-1' }, 'cell-table-1': { id: 'cell-table-1' }, 'gene-plot-1': { id: 'gene-plot-1' },
        'cell-count-1': { id: 'cell-count-1' }, 'gene-table-1': { id: 'gene-table-1' }, 'cell-plot-2': { id: 'cell-plot-2' }
    });
    const plan = panelSetToView(doc);
    const { plan: staged, plots } = stagePlan(plan);
    assert.deepEqual(plots.map((p) => [p.id, p.open]), [['cell-plot-1', true], ['gene-plot-1', true], ['cell-count-1', true], ['cell-plot-2', false]]);
    assert.deepEqual(ids(staged.view.layout.hierarchy), ['cell-table-1'], 'only the table is still a tile');
    assert.deepEqual(Object.keys(staged.view.layout.panelConfigs).sort(), Object.keys(doc.view.layout.panelConfigs).sort(),
        'every panel keeps its saved settings, so the plots come back closed from them');
    assert.deepEqual(ids(plan.view.layout.hierarchy), ['cell-plot-1', 'cell-table-1', 'gene-plot-1', 'cell-count-1'], 'the input is not changed');
});

test('a set of plots only has an empty layout; a set with no plot is unchanged', () => {
    const plots = stagePlan(panelSetToView(set([split([tile('cell-plot-1'), tile('gene-plot-1')])], { 'cell-plot-1': {}, 'gene-plot-1': {} })));
    assert.deepEqual(plots.plan.view.layout.hierarchy, []);
    const plan = panelSetToView(set([tile('cell-table-1')], { 'cell-table-1': {} }));
    const same = stagePlan(plan);
    assert.equal(same.plan, plan);
    assert.deepEqual(same.plots, []);
});

test('a plot that names a table, a grouping or a signature lists it under uses, whether the table is open or closed', () => {
    const doc = set([split([tile('cell-table-1'), tile('cell-plot-1'), tile('cell-plot-2')])], {
        'cell-table-1': { id: 'cell-table-1' },
        'cell-plot-1': { id: 'cell-plot-1', tableFilter: 'cell-table-1' },
        'cell-plot-2': { id: 'cell-plot-2', tableFilter: 'cell-table-2' },
        'cell-table-2': { id: 'cell-table-2' }
    });
    const { plots } = stagePlan(panelSetToView(doc));
    assert.deepEqual(plots.map((p) => [p.id, p.uses]), [['cell-plot-1', ['cell-table-1']], ['cell-plot-2', ['cell-table-2']]]);
    const none = stagePlan(panelSetToView(set([tile('cell-plot-3')], { 'cell-plot-3': { id: 'cell-plot-3', tableFilter: 'cell-table-9' } })));
    assert.deepEqual(none.plots[0].uses, [], 'a reference to a panel the set does not hold counts for nothing');
});

test('a set saved before v0.4.0 (flat panelConfigs) is staged the same way', () => {
    const old = { name: 'Old', panelConfigs: {
        'cell-plot-1': { id: 'cell-plot-1', type: 'cell-plot', title: 'A', config: { id: 'cell-plot-1' } },
        'cell-table-1': { id: 'cell-table-1', type: 'cell-table', title: 'T', config: { id: 'cell-table-1' } },
        'gene-plot-1': { id: 'gene-plot-1', type: 'gene-plot', title: 'G', config: { id: 'gene-plot-1', active: false } } } };
    const { plan, plots } = stagePlan(panelSetToView(old));
    assert.deepEqual(plots.map((p) => [p.id, p.open]), [['cell-plot-1', true], ['gene-plot-1', false]]);
    assert.deepEqual(ids(plan.view.layout.hierarchy), ['cell-table-1']);
});

test('pruning scales the sizes of what is left and collapses a split of one', () => {
    const forest = [split([tile('a-1'), tile('b-1'), tile('c-1')], 'horizontal', [20, 30, 50])];
    const out = pruneHierarchy(forest, new Set(['a-1']));
    assert.deepEqual(out[0].children.map((c) => c.id), ['b-1', 'c-1']);
    assert.deepEqual(out[0].panes.map((p) => p.percentage), [37.5, 62.5]);
    assert.deepEqual(pruneHierarchy(forest, new Set(['a-1', 'b-1'])), [tile('c-1')]);
    assert.deepEqual(pruneHierarchy(forest, new Set(['a-1', 'b-1', 'c-1'])), []);
    assert.deepEqual(pruneHierarchy('nope', new Set()), []);
});

test('a plot knows whether the set gave it a title, and the open titles cover the four plot types', async () => {
    const { OPEN_TITLES } = await import('../../../static/js/utils/stage-plan.js');
    const { plots } = stagePlan(panelSetToView(set([split([tile('cell-plot-1'), tile('gene-plot-1')])], {
        'cell-plot-1': { id: 'cell-plot-1', title: 'Mine' }, 'gene-plot-1': { id: 'gene-plot-1' } })));
    assert.deepEqual(plots.map((p) => [p.id, p.titled]), [['cell-plot-1', true], ['gene-plot-1', false]]);
    assert.deepEqual(Object.keys(OPEN_TITLES).sort(), [...PLOT_TYPES].sort());
});

test('each plot carries a copy of its saved settings, to put it back on the closed list as the set applied it', () => {
    const doc = set([tile('cell-plot-1')], { 'cell-plot-1': { id: 'cell-plot-1', pointSize: 5 } });
    const { plots } = stagePlan(panelSetToView(doc));
    assert.deepEqual(plots[0].config, { id: 'cell-plot-1', pointSize: 5 });
    plots[0].config.pointSize = 9;
    assert.equal(doc.view.layout.panelConfigs['cell-plot-1'].pointSize, 5, 'the set is not changed through it');
});

test('with `only`, the plan holds the plots asked for and what they read, and nothing else of the set, open or closed', () => {
    const doc = set([split([tile('cell-plot-1'), tile('cell-table-1'), tile('cell-table-2'), tile('gene-set-1'), tile('gene-plot-1')])], {
        'cell-plot-1': { id: 'cell-plot-1', tableFilter: 'cell-table-1' }, 'cell-table-1': { id: 'cell-table-1' },
        'cell-table-2': { id: 'cell-table-2' }, 'gene-set-1': { id: 'gene-set-1', tableFilter: 'cell-table-2' },
        'gene-plot-1': { id: 'gene-plot-1' }, 'cell-plot-2': { id: 'cell-plot-2' }, 'gene-table-9': { id: 'gene-table-9' }
    });
    const plan = panelSetToView(doc);
    const { plan: staged, plots } = stagePlan(plan, { only: ['cell-plot-1'] });
    assert.deepEqual(plots.map((p) => p.id), ['cell-plot-1']);
    assert.deepEqual(plots[0].uses, ['cell-table-1']);
    assert.deepEqual(ids(staged.view.layout.hierarchy), ['cell-table-1'], 'the source stays open; the other panels are not opened');
    assert.deepEqual(Object.keys(staged.view.layout.panelConfigs).sort(), ['cell-plot-1', 'cell-table-1']);
    assert.equal(staged.closedPanels.length, 0);
    assert.equal(ids(plan.view.layout.hierarchy).length, 5, 'the input is not changed');
});
