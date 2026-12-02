/**
 * The growth-exponent guard catches what it is for: a builder whose work is quadratic fails it, one whose work is linear passes it
 * (helpers/scaling.mjs; the guard of cell-export.test.mjs and set-plot-model.test.mjs). The builders are tiny fakes that only spend CPU.
 *
 * Run:  node --test annzarro/tests/js/scaling-guard.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { MAX_EXPONENT, growthExponent, cpuMs, measureGrowth, say } from './helpers/scaling.mjs';

let sink = 0;
/** n units of work. */
const linear = (n) => { let s = 0; for (let i = 0; i < n; i++) s += Math.sqrt(i); sink += s; };
/** n * n / 64 units of work. */
const quadratic = (n) => { let s = 0; for (let i = 0; i < n; i++) for (let j = 0; j < n >> 3; j++) s += Math.sqrt(i + j); sink += s; };

test('growthExponent: exact on exact powers', () => {
    const pts = (p) => [250000, 500000, 1000000].map((n) => ({ n, ms: 1e-6 * n ** p }));
    for (const p of [1, 1.5, 2]) assert.ok(Math.abs(growthExponent(pts(p)) - p) < 1e-9, `exponent ${p}`);
});

test('a quadratic builder fails the guard, a linear one passes it', async () => {
    const lin = await measureGrowth([1000000, 2000000, 4000000], (n) => cpuMs(() => linear(n)), 5);
    assert.ok(lin.exponent < MAX_EXPONENT, `a linear builder: ${say(lin)}`);
    const quad = await measureGrowth([4000, 8000, 16000], (n) => cpuMs(() => quadratic(n)), 5);
    assert.ok(!(quad.exponent < MAX_EXPONENT), `a quadratic builder must fail: ${say(quad)}`);
    assert.ok(quad.exponent > 1.7, `and read near 2: ${say(quad)}`);
    assert.ok(sink > 0);
});
