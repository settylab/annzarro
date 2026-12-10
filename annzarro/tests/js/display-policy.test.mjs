/**
 * The site's plot display defaults from the policy (static/js/utils/display-policy.js), the 3D blend fallback flag
 * (utils/blend-fallback.js).
 *
 * Run:  node --test annzarro/tests/js/display-policy.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { applyDisplayPolicy, followDisplayPolicy, DISPLAY_KEYS } from '../../../static/js/utils/display-policy.js';
import { isBlendFallback, followBlendFallback } from '../../../static/js/utils/blend-fallback.js';
import { applyAutoPointStyle } from '../../../static/js/utils/point-style.js';

const DEFAULTS = () => ({ POINT_SIZE: 5, POINT_OPACITY: 1, AUTO_OPACITY_LEVEL: 0.2, AUTO_SIZE_SCALE: 1 });

test('the policy values replace the defaults, within the ranges of the keys', () => {
    const d = DEFAULTS();
    const values = { 'ui.defaults.point_size': 3, 'ui.defaults.point_opacity': 0.8, 'ui.defaults.auto_opacity_level': 0.5, 'ui.defaults.auto_size_scale': 2 };
    assert.equal(applyDisplayPolicy((k) => values[k], d), true);
    assert.deepEqual(d, { POINT_SIZE: 3, POINT_OPACITY: 0.8, AUTO_OPACITY_LEVEL: 0.5, AUTO_SIZE_SCALE: 2 });
    assert.equal(applyDisplayPolicy((k) => values[k], d), false, 'nothing new');
});

test('a value that is missing, not a number or out of range leaves the default', () => {
    for (const [name, [key, min, max]] of Object.entries(DISPLAY_KEYS)) {
        for (const bad of [undefined, null, NaN, 'x', Infinity, min / 2, max * 2, true]) {
            const d = DEFAULTS();
            assert.equal(applyDisplayPolicy((k) => (k === key ? bad : undefined), d), false, `${name} ${bad}`);
            assert.deepEqual(d, DEFAULTS());
        }
    }
});

test('the limits are those of the server keys', () => {
    assert.deepEqual(DISPLAY_KEYS.AUTO_OPACITY_LEVEL, ['ui.defaults.auto_opacity_level', 0.02, 2]);
    assert.deepEqual(DISPLAY_KEYS.AUTO_SIZE_SCALE, ['ui.defaults.auto_size_scale', 0.25, 4]);
});

test('followDisplayPolicy applies now and when the policy changes', () => {
    const d = DEFAULTS();
    let values = { 'ui.defaults.auto_opacity_level': 0.4 };
    let listener = null;
    const policy = { get: (k) => values[k], onChange: (cb) => { listener = cb; return () => { listener = null; }; } };
    const stop = followDisplayPolicy(policy, d);
    assert.equal(d.AUTO_OPACITY_LEVEL, 0.4);
    values = { 'ui.defaults.auto_opacity_level': 0.1 };
    listener();
    assert.equal(d.AUTO_OPACITY_LEVEL, 0.1);
    stop();
    assert.equal(listener, null);
});

test('blend fallback: only a browser that falls short counts, not a choice or a scene with nothing to blend', () => {
    assert.equal(isBlendFallback({ mode: 'legacy', reason: 'no-float-target' }), true);
    assert.equal(isBlendFallback({ mode: 'legacy', reason: 'alloc-failed' }), true);
    for (const st of [null, undefined, {}, { mode: 'none' }, { mode: 'oit', reason: null }, { mode: 'legacy', reason: 'off' }, { mode: 'legacy', reason: 'no-oit-objects' }]) {
        assert.equal(isBlendFallback(st), false, JSON.stringify(st));
    }
});

test('the blend fallback flag follows the scene status; the automatic 3D opacity is 1 either way', () => {
    const settings = { z: { type: 'obs' }, autoPointSize: true, autoPointOpacity: true, pointSize: 5, pointOpacity: 1 };
    const base = { size: 5, opacity: 1 };
    const handlers = {};
    const gd = { on: (e, h) => { handlers[e] = h; }, removeListener: (e, h) => { if (handlers[e] === h) delete handlers[e]; } };
    let followed = 0;
    followBlendFallback(gd, settings, () => { followed++; });
    handlers.plotly_oitstatus({ mode: 'legacy', reason: 'no-float-target' });
    assert.equal(followed, 1);
    applyAutoPointStyle(settings, 1e6, base);
    assert.equal(settings.pointOpacity, 1);
    handlers.plotly_oitstatus({ mode: 'legacy', reason: 'no-float-target' });
    assert.equal(followed, 1, 'the same status again changes nothing');
    handlers.plotly_oitstatus({ mode: 'oit', reason: null });
    assert.equal(followed, 2);
    applyAutoPointStyle(settings, 1e6, base);
    assert.equal(settings.pointOpacity, 1);
    // a 2D panel clears the flag and attaches nothing
    followBlendFallback(gd, { ...settings, z: null }, () => {});
    assert.equal(handlers.plotly_oitstatus, undefined);
});
