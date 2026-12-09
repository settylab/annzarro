// The bounds of a fitted 2D axis (fixed axis padding): the extent of all points plus a margin of 5% of the span, or the radius
// of the largest marker (half the Size slider's maximum) when that is more, which depends on the axis length only.
import assert from "node:assert/strict";
import test from "node:test";
import {
  FIT_RADIUS, fitExtent, fitExtents, fitMargin, fitBounds, fitKeys, isDrawn, undrawn, setFitBounds, isFlat, sceneFlatKeys,
} from "../../../static/js/panels/plot-utilities/axis-fit.js";
import { axisChangeRelayout } from "../../../static/js/panels/plot-utilities/plot-make-helper.js";
import { POINT_SIZE_RANGE } from "../../../static/js/utils/slider-scales.js";

const close = (a, b) => Math.abs(a - b) < 1e-9;

test("the marker term is the radius of the Size slider's maximum, from the code's limit", () => {
  assert.equal(FIT_RADIUS, POINT_SIZE_RANGE.max / 2);
});

test("the extent is over all finite values; a category axis counts its categories", () => {
  assert.deepEqual(fitExtent({ type: "numerical", values: [3, NaN, -1, Infinity, 7, null] }), { lo: -1, hi: 7, category: false });
  assert.deepEqual(fitExtent({ type: "numerical", values: new Float32Array([2, 4]) }), { lo: 2, hi: 4, category: false });
  assert.equal(fitExtent({ type: "numerical", values: [NaN] }), null);
  assert.equal(fitExtent(null), null);
  assert.deepEqual(fitExtent({ type: "categorical", values: ["a", "b", "a", null, "c"] }), { lo: 0, hi: 2, category: true });
});

test("the margin is 5% of the span while 22 R <= L, and exactly R px beyond", () => {
  const R = FIT_RADIUS;
  assert.ok(close(fitMargin(100, 22 * R), 5), "at 22 R the 5% rule");
  assert.ok(close(fitMargin(100, 1000), 5));
  assert.ok(close(fitMargin(100, undefined), 5), "length unknown: 5%");
  // below 22 R the margin spans R px: m / (span + 2 m) * L === R
  for (const L of [150, 198, 219.9, 60]) {
    const m = fitMargin(100, L);
    assert.ok(close(m * L / (100 + 2 * m), R), `L ${L}`);
  }
  assert.ok(fitMargin(100, 150) > 5, "the marker wins in a small plot");
  assert.ok(close(fitMargin(100, 2 * R + 20), 5), "a plot as small as the marker has no sensible margin: 5%");
  assert.ok(close(fitMargin(100, 10), 5));
});

test("the bounds widen the extent by the margin; a zero span and a category axis have a floor", () => {
  const [lo, hi] = fitBounds({ lo: 0, hi: 10, category: false }, 1000);
  assert.ok(close(lo, -0.5) && close(hi, 10.5));
  const flat = fitBounds({ lo: 4, hi: 4, category: false }, 1000);
  assert.ok(close(flat[0], 3.8) && close(flat[1], 4.2));
  assert.deepEqual(fitBounds({ lo: 0, hi: 0, category: false }, 1000), [-0.5, 0.5]);
  assert.deepEqual(fitBounds({ lo: 0, hi: 2, category: true }, 1000), [-0.5, 2.5]);
  const [clo, chi] = fitBounds({ lo: 0, hi: 40, category: true }, 1000);
  assert.ok(close(clo, -2) && close(chi, 42), "5% of 40 categories beats half a category");
  assert.equal(fitBounds(null, 100), null);
});

test("the point size is not an input: the same extent and length give the same bounds", () => {
  assert.deepEqual(fitBounds({ lo: 0, hi: 10, category: false }, 150), fitBounds({ lo: 0, hi: 10, category: false }, 150));
  assert.equal(fitBounds.length, 2, "(extent, length) only");
});

test("fitKeys gives relayout keys, null for an axis with no finite value", () => {
  const keys = fitKeys({ x: { lo: 0, hi: 10, category: false }, y: null }, { x: 1000, y: 1000 });
  assert.ok(close(keys["xaxis.autorangeoptions.minallowed"], -0.5) && close(keys["xaxis.autorangeoptions.maxallowed"], 10.5));
  assert.equal(keys["yaxis.autorangeoptions.minallowed"], null);
  assert.equal(keys["yaxis.autorangeoptions.maxallowed"], null);
});

test("setFitBounds puts autorangeoptions on the layout axes and leaves autorange alone", () => {
  const layout = { xaxis: { autorange: "reversed" }, yaxis: {} };
  setFitBounds(layout, { x: { type: "numerical", values: [0, 10] }, y: { type: "numerical", values: [1, 3] } });
  assert.equal(layout.xaxis.autorange, "reversed");
  assert.ok(close(layout.xaxis.autorangeoptions.minallowed, -0.5));
  assert.ok(close(layout.yaxis.autorangeoptions.maxallowed, 3.1));
});

test("isDrawn and undrawn compare against the graph's layout as given (a zoomed axis keeps its bounds there)", () => {
  const gd = { layout: { xaxis: { autorange: true, autorangeoptions: { minallowed: -0.5 } } } };
  assert.equal(isDrawn(gd, { "xaxis.autorange": true, "xaxis.autorangeoptions.minallowed": -0.5 }), true);
  assert.equal(isDrawn(gd, { "xaxis.autorangeoptions.minallowed": -0.6 }), false);
  assert.equal(isDrawn(gd, { "xaxis.autorangeoptions.maxallowed": null }), true, "not set is null");
  assert.deepEqual(undrawn(gd, { "xaxis.autorange": true, "xaxis.autorangeoptions.minallowed": -0.6 }), { "xaxis.autorangeoptions.minallowed": -0.6 });
  assert.equal(isDrawn({}, { a: 1 }), false);
  assert.equal(isDrawn({ layout: { xaxis: { autorange: false, range: [0, 1], autorangeoptions: { minallowed: -1 } } }, _fullLayout: { xaxis: {} } }, { "xaxis.autorangeoptions.minallowed": -1 }), true, "a zoomed axis");
});

test("a new field on an axis sends its bounds with the autorange", () => {
  const data = { x: { type: "numerical", values: [0, 10] }, y: { type: "numerical", values: [0, 3] } };
  const update = axisChangeRelayout({ x: { type: "obs", key: "a" }, y: { type: "obs", key: "b" } }, data, ["x"], "view", { x: 1000, y: 1000 });
  assert.equal(update["xaxis.autorange"], true);
  assert.ok(close(update["xaxis.autorangeoptions.minallowed"], -0.5));
  assert.ok(close(update["yaxis.autorangeoptions.maxallowed"], 3.15));
  assert.equal(fitExtents(data).x.hi, 10);
});

// a diffusion map's first eigenvector is constant but for float noise: 886 values within 3e-15 of -0.0107664
const NOISY = Float64Array.from({ length: 50 }, (_, i) => -0.010766389836438456 + (i % 7) * 5e-16);

test("an axis that is constant but for float noise is flat, one with a spread is not", () => {
  assert.equal(isFlat(fitExtent({ type: "numerical", values: NOISY })), true);
  assert.equal(isFlat(fitExtent({ type: "numerical", values: [5, 5, 5] })), true);
  assert.equal(isFlat(fitExtent({ type: "numerical", values: [0, 0] })), true);
  assert.equal(isFlat(fitExtent({ type: "numerical", values: [-1, 2] })), false);
  assert.equal(isFlat({ lo: 0, hi: 2, category: true }), false, "a category axis is never flat");
  assert.equal(isFlat(null), false);
});

test("a flat 2D axis is bounded around its value, not by 5% of the noise", () => {
  const [lo, hi] = fitBounds(fitExtent({ type: "numerical", values: NOISY }));
  assert.ok(hi - lo > 5e-4 && lo < -0.0107 && hi > -0.0107, `got ${lo}, ${hi}`);
  assert.deepEqual(fitBounds({ lo: 0, hi: 0, category: false }), [-0.5, 0.5]);
});

test("a flat scene axis is given a padded range and no autorange; others are left to Plotly", () => {
  const keys = sceneFlatKeys({ type: "numerical", values: NOISY }, false);
  assert.equal(keys.autorange, false);
  assert.ok(keys.range[1] - keys.range[0] > 5e-4 && keys.range[0] < -0.0107 && keys.range[1] > -0.0107);
  assert.deepEqual(sceneFlatKeys({ type: "numerical", values: NOISY }, true).range, [keys.range[1], keys.range[0]], "flipped: backwards");
  assert.deepEqual(Object.keys(sceneFlatKeys({ type: "numerical", values: [3, 3] }, false, "scene.xaxis.")), ["scene.xaxis.range", "scene.xaxis.autorange"]);
  assert.equal(sceneFlatKeys({ type: "numerical", values: [1, 2, 3] }, false), null);
  assert.equal(sceneFlatKeys({ type: "categorical", values: ["a", "a"] }, false), null);
  assert.equal(sceneFlatKeys(null, false), null);
});

test("a 3D field change to a flat field fixes the range; to another it fits again", () => {
  const settings = { z: { type: "obsm", key: "k", column: "2" }, x: {}, y: {} };
  const flat = axisChangeRelayout(settings, { x: { type: "numerical", values: NOISY } }, ["x"], "rev");
  assert.equal(flat["scene.xaxis.autorange"], false);
  assert.equal(flat["scene.xaxis.range"].length, 2);
  const fit = axisChangeRelayout(settings, { x: { type: "numerical", values: [1, 2, 3] } }, ["x"], "rev");
  assert.equal(fit["scene.xaxis.autorange"], true);
  assert.equal("scene.xaxis.range" in fit, false);
});
