/**
 * The site's plot display defaults from the policy (static/js/utils/display-policy.js), the 3D blend fallback flag
 * (utils/blend-fallback.js) and the projected data box of a 3D scene (utils/covered-area-3d.js).
 *
 * Run:  node --test annzarro/tests/js/display-policy.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { applyDisplayPolicy, followDisplayPolicy, DISPLAY_KEYS } from '../../../static/js/utils/display-policy.js';
import { isBlendFallback, followBlendFallback } from '../../../static/js/utils/blend-fallback.js';
import { coveredArea3D, projectedBoxArea } from '../../../static/js/utils/covered-area-3d.js';
import { applyAutoPointStyle, autoPointStyle } from '../../../static/js/utils/point-style.js';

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

test('a scene that cannot blend by depth draws the automatic 3D opacity as 1, and back when it can', () => {
    const settings = { z: { type: 'obs' }, autoPointSize: true, autoPointOpacity: true, pointSize: 5, pointOpacity: 1 };
    const base = { size: 5, opacity: 1 };
    const handlers = {};
    const gd = { on: (e, h) => { handlers[e] = h; }, removeListener: (e, h) => { if (handlers[e] === h) delete handlers[e]; } };
    let followed = 0;
    followBlendFallback(gd, settings, () => { followed++; });
    applyAutoPointStyle(settings, 1e6, base);
    const translucent = settings.pointOpacity;
    assert.ok(translucent < 1);
    handlers.plotly_oitstatus({ mode: 'legacy', reason: 'no-float-target' });
    assert.equal(followed, 1);
    applyAutoPointStyle(settings, 1e6, base);
    assert.equal(settings.pointOpacity, 1);
    handlers.plotly_oitstatus({ mode: 'legacy', reason: 'no-float-target' });
    assert.equal(followed, 1, 'the same status again changes nothing');
    handlers.plotly_oitstatus({ mode: 'oit', reason: null });
    assert.equal(followed, 2);
    applyAutoPointStyle(settings, 1e6, base);
    assert.equal(settings.pointOpacity, translucent);
    // a 2D panel clears the flag and attaches nothing
    followBlendFallback(gd, { ...settings, z: null }, () => {});
    assert.equal(handlers.plotly_oitstatus, undefined);
});

test('3D: an opacity that would cross 1 is held in a resize (holdFlip), and the plain call decides it', () => {
    const base = { size: 5, opacity: 1 };
    const s = { z: { type: 'obs' }, autoPointSize: true, autoPointOpacity: true, pointSize: 5, pointOpacity: 1 };
    applyAutoPointStyle(s, 1e6, base, 6e5);
    const was = s.pointOpacity;
    assert.ok(was < 1);
    // a few points: the rule gives 1, a flip to opaque; held
    assert.equal(applyAutoPointStyle(s, 200, base, 6e5, true) && s.pointOpacity !== was, false);
    assert.equal(s.pointOpacity, was);
    applyAutoPointStyle(s, 200, base, 6e5);
    assert.equal(s.pointOpacity, 1);
    // within translucent values it moves
    const t = { z: { type: 'obs' }, autoPointSize: true, autoPointOpacity: true, pointSize: 5, pointOpacity: 1 };
    applyAutoPointStyle(t, 1e6, base, 6e5);
    applyAutoPointStyle(t, 1e6, base, 1.2e6, true);
    assert.equal(t.pointOpacity, autoPointStyle(1e6, base, true, 1.2e6).opacity);
});

test('the data box of a 3D scene: a cube is the whole rectangle, a flat box less, an unreadable ratio the rectangle', () => {
    const rect = 800 * 700;
    assert.equal(coveredArea3D(800, 700, { x: 1, y: 1, z: 1 }), rect);
    const flat = coveredArea3D(800, 700, { x: 1, y: 1, z: 0.2 });
    assert.ok(flat < 0.6 * rect && flat > 0.3 * rect, `${flat / rect}`);
    // taller than a cube is not larger: the area is the rectangle at most
    assert.equal(coveredArea3D(800, 700, { x: 1, y: 1, z: 3 }), rect);
    for (const bad of [null, undefined, {}, { x: 1, y: 1 }, { x: 1, y: 0, z: 1 }, { x: NaN, y: 1, z: 1 }]) {
        assert.equal(coveredArea3D(800, 700, bad), rect, JSON.stringify(bad));
    }
    assert.equal(coveredArea3D(0, 700, { x: 1, y: 1, z: 1 }), 0);
    assert.ok(projectedBoxArea({ x: 1, y: 1, z: 1 }, 800, 700) > 0);
    // a flatter box covers less
    assert.ok(projectedBoxArea({ x: 1, y: 1, z: 0.1 }, 800, 700) < projectedBoxArea({ x: 1, y: 1, z: 0.5 }, 800, 700));
});
