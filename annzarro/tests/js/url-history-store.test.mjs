/** A store's fingerprint arriving late is no change of the view (utils/url-history.js sameButStore). */
import "../../../static/js/panels/registrations.js";
import test from 'node:test';
import assert from 'node:assert/strict';

import { sameButStore, viewJson } from '../../../static/js/utils/url-history.js';

const key = (path, view) => `${path}\n${view ? viewJson(view) : ''}`;
const view = (title, fp) => ({ v: 1, layout: { panelConfigs: { p: { title } } }, store: { path: 'a.zarr', ...(fp ? { fp } : {}) } });

test('two views that differ in the store record only are the same', () => {
    assert.ok(sameButStore(key('a', view('T')), key('a', view('T', { cells: 'x' }))));
    assert.ok(sameButStore(key('a', null), key('a', null)));
});

test('another setting or another dataset is a difference', () => {
    assert.ok(!sameButStore(key('a', view('T')), key('a', view('U', { cells: 'x' }))));
    assert.ok(!sameButStore(key('a', view('T')), key('b', view('T'))));
    assert.ok(!sameButStore(key('a', view('T')), key('a', null)));
});
