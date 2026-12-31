/**
 * Which way a layout change moves (utils/view-motion.js chooseMotion): the server's layout_motion, the address's override, the
 * browser's support and reduced motion.
 *
 * Run:  node --test annzarro/tests/js/view-motion.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { location: { search: '' }, matchMedia: () => ({ matches: false }), addEventListener() {} };
globalThis.document = { addEventListener() {}, createElement: () => ({ style: {}, classList: { add() {}, remove() {} } }), querySelector: () => null, querySelectorAll: () => [] };
const { chooseMotion } = await import('../../../static/js/utils/view-motion.js');

const api = { hasApi: true, reducedMotion: false };

test('auto uses view transitions where the browser has them and basic where it does not', () => {
    assert.equal(chooseMotion({ configured: 'auto', ...api }), 'view-transitions');
    assert.equal(chooseMotion({ configured: 'auto', hasApi: false, reducedMotion: false }), 'basic');
});

test('view-transitions forces them, with basic where the browser lacks them', () => {
    assert.equal(chooseMotion({ configured: 'view-transitions', ...api }), 'view-transitions');
    assert.equal(chooseMotion({ configured: 'view-transitions', hasApi: false, reducedMotion: false }), 'basic');
});

test('basic is basic', () => {
    assert.equal(chooseMotion({ configured: 'basic', ...api }), 'basic');
});

test('reduced motion overrides every mode, the address too', () => {
    for (const configured of ['auto', 'view-transitions', 'basic']) {
        assert.equal(chooseMotion({ configured, hasApi: true, reducedMotion: true }), 'basic');
    }
    assert.equal(chooseMotion({ configured: 'basic', override: 'view-transitions', hasApi: true, reducedMotion: true }), 'basic');
});

test('the address beats the setting; a value nobody knows is auto', () => {
    assert.equal(chooseMotion({ configured: 'auto', override: 'basic', ...api }), 'basic');
    assert.equal(chooseMotion({ configured: 'basic', override: 'view-transitions', ...api }), 'view-transitions');
    assert.equal(chooseMotion({ configured: 'nonsense', ...api }), 'view-transitions');
    assert.equal(chooseMotion({ configured: 'basic', override: 'nonsense', ...api }), 'basic');
    assert.equal(chooseMotion({ ...api }), 'view-transitions');
});

test('with the Agents interface in the page it is basic, whatever the setting and the address say', () => {
    for (const configured of ['auto', 'view-transitions', 'basic']) {
        assert.equal(chooseMotion({ configured, override: 'view-transitions', agents: true, ...api }), 'basic');
        assert.equal(chooseMotion({ configured, override: 'view-transitions', agents: false, ...api }), 'view-transitions');
    }
});
