/** A store's fingerprint arriving late, and an automatic size worked out again, are no change of the view (utils/url-history.js sameButFilledIn). */
import "../../../static/js/panels/registrations.js";
import test from 'node:test';
import assert from 'node:assert/strict';

import { comparable, sameButFilledIn, viewJson } from '../../../static/js/utils/url-history.js';

const key = (path, view) => `${path}\n${view ? viewJson(view) : ''}`;
const view = (title, fp) => ({ v: 1, layout: { panelConfigs: { p: { title } } }, store: { path: 'a.zarr', ...(fp ? { fp } : {}) } });

test('two views that differ in the store record only are the same', () => {
    assert.ok(sameButFilledIn(key('a', view('T')), key('a', view('T', { cells: 'x' }))));
    assert.ok(sameButFilledIn(key('a', null), key('a', null)));
});

test('another setting or another dataset is a difference', () => {
    assert.ok(!sameButFilledIn(key('a', view('T')), key('a', view('U', { cells: 'x' }))));
    assert.ok(!sameButFilledIn(key('a', view('T')), key('b', view('T'))));
    assert.ok(!sameButFilledIn(key('a', view('T')), key('a', null)));
});

test('a size the page works out itself is no difference, and one the user set is', () => {
    const plot = (config) => key('a', { v: 1, layout: { panelConfigs: { p: { title: 'T', ...config } } }, store: { path: 'a.zarr' } });
    assert.ok(sameButFilledIn(plot({ autoPointSize: true, pointSize: 4.71 }), plot({ autoPointSize: true, pointSize: 5.1 })));
    assert.ok(sameButFilledIn(plot({ autoPointOpacity: true }), plot({ autoPointOpacity: true, pointOpacity: 0.6 })));
    assert.ok(!sameButFilledIn(plot({ autoPointSize: false, pointSize: 4 }), plot({ autoPointSize: false, pointSize: 5 })));
    assert.ok(!sameButFilledIn(plot({ autoPointSize: true, pointSize: 4 }), plot({ autoPointSize: false, pointSize: 4 })), 'turning it off is the user\'s');
    assert.ok(!sameButFilledIn(plot({ autoPointSize: true, pointSize: 4 }), plot({ autoPointSize: true, pointSize: 5, title: 'U' })));
});

test('controls that are shown are no difference to a panel that does not say so, and hidden ones are', () => {
    const plot = (config) => key('a', { v: 1, layout: { panelConfigs: { p: { title: 'T', ...config } } }, store: { path: 'a.zarr' } });
    assert.ok(sameButFilledIn(plot({}), plot({ controlsVisible: true })));
    assert.ok(!sameButFilledIn(plot({}), plot({ controlsVisible: false })));
    assert.ok(!sameButFilledIn(plot({ controlsVisible: true }), plot({ controlsVisible: false })));
});

test('a size without a switch is the user\'s: Cell Count keeps its points\' size and opacity so', () => {
    const plot = (config) => key('a', { v: 1, layout: { panelConfigs: { p: { title: 'T', ...config } } }, store: { path: 'a.zarr' } });
    for (const [was, now] of [[{}, { pointSize: 6 }], [{ pointSize: 6 }, { pointSize: 9 }], [{ pointOpacity: 1 }, { pointOpacity: 0.4 }]]) {
        assert.ok(!sameButFilledIn(plot(was), plot(now)));
        assert.notDeepEqual(comparable(was), comparable(now), 'and a step back redraws the plot');
    }
});
