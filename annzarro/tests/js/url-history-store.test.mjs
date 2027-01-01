/** A store's fingerprint arriving late is no change of the view (utils/url-history.js sameButFilledIn). */
import test from 'node:test';
import assert from 'node:assert/strict';

import { sameButFilledIn, viewJson } from '../../../static/js/utils/url-history.js';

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

test('controls that a panel built again names as shown are no difference; hidden ones are', () => {
    const panel = (more) => ({ v: 1, layout: { panelConfigs: { p: { title: 'T', ...more } } } });
    assert.ok(sameButFilledIn(key('a', panel({})), key('a', panel({ controlsVisible: true }))));
    assert.ok(!sameButFilledIn(key('a', panel({ controlsVisible: true })), key('a', panel({ controlsVisible: false }))));
    assert.ok(!sameButFilledIn(key('a', panel({})), key('a', panel({ controlsVisible: true, title: 'U' }))));
});

test('a size or an opacity the page worked out again is no difference; a chosen one is, and so is the switch itself', () => {
    const panel = (more) => ({ v: 1, layout: { panelConfigs: { p: { title: 'T', ...more } } } });
    const same = (a, b) => sameButFilledIn(key('a', panel(a)), key('a', panel(b)));
    assert.ok(same({ autoPointSize: true, pointSize: 3 }, { autoPointSize: true, pointSize: 3.4 }));
    assert.ok(same({ autoPointOpacity: true, pointOpacity: 0.5 }, { autoPointOpacity: true, pointOpacity: 0.6, controlsVisible: true }));
    assert.ok(!same({ autoPointSize: false, pointSize: 3 }, { autoPointSize: false, pointSize: 3.4 }));
    assert.ok(!same({ pointSize: 3 }, { pointSize: 3.4 }), 'without the switch the size is the user\'s');
    assert.ok(!same({ autoPointSize: true, pointSize: 3 }, { autoPointSize: false, pointSize: 3 }));
    assert.ok(!same({ autoPointSize: true }, { autoPointSize: true, viewport2D: { x: [0, 1], y: [0, 1] } }), 'a zoom is the user\'s');
    assert.ok(!same({}, { viewport3D: { eye: { x: 1, y: 1, z: 1 } } }), 'and so is a camera');
});
