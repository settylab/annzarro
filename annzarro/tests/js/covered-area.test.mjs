/**
 * The area the points of a 2D plot cover (static/js/utils/covered-area.js, design-091-auto-opacity.md 2a).
 *
 * Run:  node --test annzarro/tests/js/covered-area.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { FIT_SHARE, axisShare, coveredShare, coveredArea, fittedShare, predictedEqualShare } from '../../../static/js/utils/covered-area.js';
import { fitBounds } from '../../../static/js/panels/plot-utilities/axis-fit.js';
import { REF_AREA, autoPointStyle } from '../../../static/js/utils/point-style.js';

const BASE = { size: 5, opacity: 1 };
const near = (a, b, eps = 1e-9) => assert.ok(Math.abs(a - b) <= eps * Math.max(1, Math.abs(b)), `${a} vs ${b}`);

test('FIT_SHARE is the share of a fitted plot: the extent plus 5% each side', () => {
    near(FIT_SHARE, 1 / 1.21);
    const e = { x: { lo: 0, hi: 100 }, y: { lo: -3, hi: 7 } };
    const rx = [-5, 105], ry = [-3.5, 7.5];
    near(coveredShare(e, rx, ry), FIT_SHARE);
});

test('a fitted plot, and a view zoomed inside the data, are the whole rectangle: the sizes there do not move', () => {
    const w = 660, h = 332;
    const e = { x: { lo: 0, hi: 100 }, y: { lo: 0, hi: 50 } };
    const bounds = (ex) => fitBounds(ex, 600);
    const fitted = coveredArea(w, h, coveredShare(e, bounds(e.x), bounds(e.y)));
    assert.equal(fitted, w * h);
    const zoomed = coveredArea(w, h, coveredShare(e, [20, 40], [10, 20]));
    assert.equal(zoomed, w * h);
    // and the style they draw is today's
    assert.deepEqual(autoPointStyle(1e6, BASE, false, fitted), autoPointStyle(1e6, BASE, false, REF_AREA));
});

test('Equal aspect: square data in a 2:1 panel cover half of it', () => {
    const e = { x: { lo: 0, hi: 100 }, y: { lo: 0, hi: 100 } };
    // the 2:1 panel: the y range stays the fitted [-5, 105], x is widened to twice its length: [-60, 160]
    const share = coveredShare(e, [-55, 155], [-5, 105]);
    near(share, (100 / 210) * (100 / 110));
    near(coveredArea(660, 332, share) / (660 * 332), (100 / 210) * (100 / 110) / FIT_SHARE, 1e-9);
    // 0.526: about half, the design's example
    assert.ok(coveredArea(660, 332, share) / (660 * 332) > 0.5 && coveredArea(660, 332, share) / (660 * 332) < 0.56);
});

test('Equal aspect predicted before the draw: FIT_SHARE * min(q, 1/q); the plot of the data shape is the whole rectangle', () => {
    const e = { x: { lo: 0, hi: 100 }, y: { lo: 0, hi: 100 } };
    near(predictedEqualShare(e, 200, 100), FIT_SHARE * 0.5);
    near(predictedEqualShare(e, 100, 200), FIT_SHARE * 0.5);
    near(predictedEqualShare(e, 100, 100), FIT_SHARE);
    assert.equal(coveredArea(200, 100, predictedEqualShare(e, 200, 100)), 200 * 100 * 0.5);
    assert.equal(predictedEqualShare(e, 100, 100) && coveredArea(100, 100, predictedEqualShare(e, 100, 100)), 100 * 100);
    assert.equal(predictedEqualShare(null, 1, 1), null);
    assert.equal(predictedEqualShare({ x: { lo: 1, hi: 1 }, y: { lo: 0, hi: 1 } }, 1, 1), null);
});

test('a view half past the data edge covers half of the plot', () => {
    const e = { x: { lo: 0, hi: 100 }, y: { lo: 0, hi: 100 } };
    // x shows [50, 150]: half is data; y shows the data's own range
    near(axisShare(e.x, [50, 150]), 0.5);
    near(coveredShare(e, [50, 150], [0, 100]), 0.5);
    near(coveredArea(660, 332, 0.5) / (660 * 332), 0.5 / FIT_SHARE);
    // a view wholly outside the data: no area, but never zero (the rectangle is the fallback of a share that is not positive)
    assert.equal(coveredShare(e, [200, 300], [0, 100]), 0);
    assert.equal(coveredArea(660, 332, 0), 660 * 332);
});

test('what is not known leaves the whole rectangle: no extent, category or constant axis, odd ranges', () => {
    assert.equal(axisShare(null, [0, 1]), 1);
    assert.equal(axisShare({ lo: 0, hi: 1, category: true }, [0, 1]), 1);
    assert.equal(axisShare({ lo: 3, hi: 3 }, [0, 5]), 1);
    assert.equal(axisShare({ lo: 0, hi: 1 }, null), 1);
    assert.equal(axisShare({ lo: 0, hi: 1 }, [2, 2]), 1);
    assert.equal(axisShare({ lo: -Infinity, hi: 1 }, [0, 5]), 1);
    assert.equal(coveredShare(null, [0, 1], [0, 1]), 1);
    // a reversed (flipped) axis range is the same range
    near(axisShare({ lo: 0, hi: 50 }, [100, 0]), 0.5);
});

test('size and opacity follow the covered area under Equal aspect', () => {
    const full = autoPointStyle(5e5, BASE, false, 1309693);
    const half = autoPointStyle(5e5, BASE, false, 1309693 * 0.5);
    assert.ok(half.size < full.size, `${half.size} < ${full.size}`);
    assert.ok(half.opacity < full.opacity || half.size < full.size);
});

test('a plot shorter than the marker\'s room is fitted with a larger margin: its fitted share is the whole rectangle too', () => {
    const e = { x: { lo: 0, hi: 100 }, y: { lo: 0, hi: 50 } };
    // 1400 x 150 px: the y axis is under 22 marker radii, so its margin is more than 5%
    const fit = fittedShare(e, 1400, 150);
    assert.ok(fit < FIT_SHARE, `${fit}`);
    const bounds = (ex, len) => fitBounds(ex, len);
    const share = coveredShare(e, bounds(e.x, 1400), bounds(e.y, 150));
    near(share, fit);
    assert.equal(coveredArea(1400, 150, share, fit), 1400 * 150);
    // normal sizes: the 5% share
    near(fittedShare(e, 600, 400), FIT_SHARE);
    near(fittedShare(null, 600, 400), FIT_SHARE);
    near(fittedShare({ x: { category: true }, y: { lo: 0, hi: 1 } }, 600, 400), 1 / 1.1);
});
