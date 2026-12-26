/**
 * The view a figure's recipe carries is the saved view, the same from every window (utils/recipe-view.js).
 *
 * Run:  node --test annzarro/tests/js/recipe-view.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { recipeView } from '../../../static/js/utils/recipe-view.js';

const view = () => ({ layout: {
    hierarchy: [{ type: 'split', width: 1500, height: 890,
        children: [{ type: 'tile', id: 'cell-plot-a', width: 500, height: 400 }, { type: 'tile', id: 'cell-table-b' }] }],
    panelConfigs: {
        'cell-plot-a': { id: 'cell-plot-a', tableFilter: 'cell-table-b', autoPointSize: true, autoPointOpacity: true, pointSize: 4.71, pointOpacity: 0.25 },
        'cell-table-b': { id: 'cell-table-b', columns: [] },
        'cell-plot-c': { id: 'cell-plot-c', autoPointSize: false, pointSize: 9 }
    } } });
const configsOf = (v, shown = null) => recipeView(v, 'cell-plot-a', shown).layout.panelConfigs;

test('the exported panel carries the values of its export; a manual size is the view', () => {
    const v = configsOf(view(), { pointSize: 3, pointOpacity: 0.5 });
    assert.equal(v['cell-plot-a'].pointSize, 3);
    assert.equal(v['cell-plot-a'].pointOpacity, 0.5);
    assert.equal(recipeView(view(), 'cell-plot-c', { pointSize: 3 }).layout.panelConfigs['cell-plot-c'].pointSize, 9);
});

test('with no export values the automatic fields are left unresolved', () => {
    const v = configsOf(view());
    assert.equal('pointSize' in v['cell-plot-a'], false);
    assert.equal('pointOpacity' in v['cell-plot-a'], false);
});

test('the window\'s pixel sizes of the panes are not in the recipe, their structure is', () => {
    const h = recipeView(view(), 'cell-plot-a', null).layout.hierarchy;
    assert.deepEqual(h, [{ type: 'split', children: [{ type: 'tile', id: 'cell-plot-a' }, { type: 'tile', id: 'cell-table-b' }] }]);
});

test('the same view from two windows is the same recipe', () => {
    const one = view(), two = view();
    two.layout.hierarchy[0].height = 590;
    two.layout.panelConfigs['cell-plot-a'].pointSize = 5.1;
    const shown = { pointSize: 3, pointOpacity: 0.5 };
    assert.deepEqual(recipeView(one, 'cell-plot-a', shown), recipeView(two, 'cell-plot-a', shown));
});

test('a view with no layout gives an empty recipe view', () => {
    assert.deepEqual(recipeView({ constants: { focusedCell: 'x' } }, 'cell-plot-a', null), {});
});

test('a panel on the closed list leaves its bookkeeping out: no key of the recipe starts with an underscore', () => {
    const v = view();
    v.layout.panelConfigs['cell-table-b']._closed = true;
    v.layout.panelConfigs['cell-plot-a']._seen = 3;
    const configs = configsOf(v);
    const underscored = (value, path = '') => (value && typeof value === 'object'
        ? Object.entries(value).flatMap(([k, x]) => (k.startsWith('_') ? [path + k] : []).concat(underscored(x, `${path}${k}.`))) : []);
    assert.deepEqual(underscored(configs), []);
    assert.equal(configs['cell-table-b'].id, 'cell-table-b', 'the settings stay');
});
