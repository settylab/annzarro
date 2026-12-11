/**
 * The view a figure's recipe carries is the saved view, the same from every window (utils/recipe-view.js).
 *
 * Run:  node --test annzarro/tests/js/recipe-view.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { recipeView } from '../../../static/js/utils/recipe-view.js';

const view = () => ({ layout: {
    hierarchy: [{ type: 'split', width: 1500, height: 890, children: [{ type: 'tile', id: 'a', width: 500, height: 400 }, { type: 'tile', id: 'b' }] }],
    panelConfigs: {
        a: { id: 'a', autoPointSize: true, autoPointOpacity: true, pointSize: 4.71, pointOpacity: 0.25 },
        b: { id: 'b', autoPointSize: true, autoPointOpacity: false, pointSize: 5.1, pointOpacity: 0.7 },
        c: { id: 'c', autoPointSize: false, pointSize: 9 }
    } } });

test('the exported panel carries the values of its export, the others stay automatic', () => {
    const v = recipeView(view(), 'a', { pointSize: 3, pointOpacity: 0.5 }).layout.panelConfigs;
    assert.equal(v.a.pointSize, 3);
    assert.equal(v.a.pointOpacity, 0.5);
    assert.equal('pointSize' in v.b, false, 'another panel keeps no resolved size');
    assert.equal(v.b.pointOpacity, 0.7, 'a manual opacity is the view');
    assert.equal(v.c.pointSize, 9, 'a manual size is the view');
});

test('with no export values the automatic fields are left unresolved', () => {
    const v = recipeView(view(), 'a', null).layout.panelConfigs;
    assert.equal('pointSize' in v.a, false);
    assert.equal('pointOpacity' in v.a, false);
});

test('the window\'s pixel sizes of the panes are not in the recipe, their structure is', () => {
    const h = recipeView(view(), 'a', null).layout.hierarchy;
    assert.deepEqual(h, [{ type: 'split', children: [{ type: 'tile', id: 'a' }, { type: 'tile', id: 'b' }] }]);
});

test('the same view from two windows is the same recipe', () => {
    const one = view(), two = view();
    two.layout.hierarchy[0].height = 590;
    two.layout.panelConfigs.a.pointSize = 5.1;
    two.layout.panelConfigs.b.pointSize = 4.71;
    const shown = { pointSize: 3, pointOpacity: 0.5 };
    assert.deepEqual(recipeView(one, 'a', shown), recipeView(two, 'a', shown));
});

test('a view with no layout is returned as it is', () => {
    assert.deepEqual(recipeView({}, 'a', null), {});
});

test('a panel on the closed list leaves its bookkeeping out: no key of the recipe starts with an underscore', () => {
    const v = view();
    v.layout.panelConfigs.b._closed = true;
    v.layout.panelConfigs.a._seen = 3;
    const configs = recipeView(v, 'a', null).layout.panelConfigs;
    const underscored = (value, path = '') => (value && typeof value === 'object'
        ? Object.entries(value).flatMap(([k, x]) => (k.startsWith('_') ? [path + k] : []).concat(underscored(x, `${path}${k}.`))) : []);
    assert.deepEqual(underscored(configs), []);
    assert.equal(configs.b.id, 'b', 'the settings stay');
});
