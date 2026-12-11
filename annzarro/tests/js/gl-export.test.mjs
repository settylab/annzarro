// The WebGL canvas of an export (static/js/utils/gl-export.js): its ratio per action, and what it costs the memory check.
// Run: `node --test annzarro/tests/js/gl-export.test.mjs`.
import test from 'node:test';
import assert from 'node:assert/strict';
import { exportCost } from '../../../static/js/utils/memory-guard.js';

globalThis.window = globalThis.window || { devicePixelRatio: 1, location: { search: '' } };
const { glRatioFor } = await import('../../../static/js/utils/gl-export.js');

test('a download, Copy at export size and the headless export draw WebGL at Scale, whatever the screen', () => {
    assert.equal(glRatioFor({ scale: 2 }), 2);
    assert.equal(glRatioFor({ scale: 1 }, { dpr: 3 }), 1, 'the screen is not read unless the copy is at the size on screen');
});

test('Copy at size on screen draws WebGL at Scale x the screen ratio, never below Scale', () => {
    assert.equal(glRatioFor({ scale: 2 }, { onScreen: true, dpr: 2 }), 4);
    assert.equal(glRatioFor({ scale: 2 }, { onScreen: true, dpr: 1 }), 2);
    assert.equal(glRatioFor({ scale: 1 }, { onScreen: true, dpr: 0.5 }), 1);
});

test('the canvas of an export counts in the memory check: pixels x ratio squared x bytes per pixel, only for a WebGL plot', () => {
    const base = exportCost({ n: 1000, width: 1000, height: 500, scale: 2 });
    const gl = exportCost({ n: 1000, width: 1000, height: 500, scale: 2, glRatio: 4, glPixelBytes: 8 });
    assert.equal(gl.gpu - base.gpu, 8 * 1000 * 500 * 16);
    assert.equal(gl.off - base.off, 4 * 1000 * 500 * 16, 'the read back of the canvas');
    assert.deepEqual(exportCost({ n: 1000, width: 1000, height: 500, scale: 2, glRatio: 4 }), base, 'no WebGL, no canvas');
});
