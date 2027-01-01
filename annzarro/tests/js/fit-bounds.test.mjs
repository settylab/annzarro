// The bounds of a fitted 2D axis (fixed axis padding): the extent of all points plus a margin of 5% of the span, or the radius
// of the largest marker (half the Size slider's maximum) when that is more, which depends on the axis length only.
import assert from "node:assert/strict";
import test from "node:test";
import {
  FIT_RADIUS, fitExtent, fitExtents, fitMargin, fitBounds, fitKeys, isDrawn, undrawn, setFitBounds, noteExtent, timesFitted, isFlat, sceneFlatKeys, sceneAspectKeys, sceneAnchors,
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
  assert.equal(isFlat(fitExtent({ type: "numerical", values: NOISY }), 1e-6), true, "the 3D rule");
  assert.equal(isFlat(fitExtent({ type: "numerical", values: NOISY })), false, "2D draws it as it is (float64)");
  assert.equal(isFlat(fitExtent({ type: "numerical", values: [5, 5, 5] })), true);
  assert.equal(isFlat(fitExtent({ type: "numerical", values: [0, 0] })), true);
  assert.equal(isFlat(fitExtent({ type: "numerical", values: [-1, 2] })), false);
  assert.equal(isFlat({ lo: 0, hi: 2, category: true }), false, "a category axis is never flat");
  assert.equal(isFlat(null), false);
});

test("a constant 2D axis is bounded around its value", () => {
  assert.deepEqual(fitBounds({ lo: 0, hi: 0, category: false }), [-0.5, 0.5]);
});

const ext = (...cols) => cols.map((v) => fitExtent({ type: "numerical", values: v }));

test("a flat scene axis is given a range one data unit wide and no autorange; others are left to Plotly", () => {
  const e = ext(NOISY, [0, 10], [-2, 2]);
  const keys = sceneFlatKeys(e, [false, false, false], "", []);
  assert.equal(keys["xaxis.autorange"], false);
  const [lo, hi] = keys["xaxis.range"];
  assert.ok(Math.abs(hi - lo - 1) < 1e-9 && lo < -0.0107 && hi > -0.0107, `got ${lo}, ${hi}`);
  assert.equal("yaxis.range" in keys || "zaxis.range" in keys, false, "only the flat axis");
  assert.deepEqual(sceneFlatKeys(e, [true, false, false])["xaxis.range"], [hi, lo], "flipped: backwards");
  assert.deepEqual(Object.keys(sceneFlatKeys(ext([3, 3], [0, 1], [0, 1]), [false, false, false], "scene.", [])).sort(), ["scene.xaxis.autorange", "scene.xaxis.range"]);
  // a changed axis that is not flat is fitted again, in the layout nothing is said for it
  assert.equal(sceneFlatKeys(ext([1, 2], [0, 1], [0, 1]), [false, true, false], "scene.", [1])["scene.yaxis.autorange"], "reversed");
  assert.deepEqual(sceneFlatKeys(ext([1, 2], [0, 1], [0, 1]), [false, false, false], "", [0, 1, 2], true), {});
});

test("Equal aspect off is a cube whatever the ranges; on is the data's own proportions, with the ratio given when an axis is flat", () => {
  const spread = ext([0, 1], [0, 100], [0, 5]);
  assert.deepEqual(sceneAspectKeys(false, spread), { aspectmode: "cube" });
  assert.deepEqual(sceneAspectKeys(false, ext(NOISY, [0, 1], [0, 1]), "scene."), { "scene.aspectmode": "cube" });
  assert.deepEqual(sceneAspectKeys(true, spread, "scene."), { "scene.aspectmode": "data" });
  // Plotly takes 'data' from the data bounds: a flat axis would be a sliver, so the ratio is ours, the flat axis as wide as the widest
  const flat = sceneAspectKeys(true, ext(NOISY, [0, 100], [0, 50]));
  assert.equal(flat.aspectmode, "manual");
  assert.deepEqual(flat.aspectratio, { x: 1, y: 1, z: 0.5 });
  const r = sceneAspectKeys(true, ext([2, 2], [0, 4], [0, 1])).aspectratio;
  assert.ok(Object.values(r).every((v) => v > 0.2 && v <= 1), JSON.stringify(r));
});

test("a 3D field change to a flat field fixes the range; to another it fits again", () => {
  const settings = { z: { type: "obsm", key: "k", column: "2" }, x: {}, y: {} };
  const col = (values) => ({ type: "numerical", values });
  const flat = axisChangeRelayout(settings, { x: col(NOISY), y: col([0, 10]), z: col([0, 5]) }, ["x"], "rev");
  assert.equal(flat["scene.xaxis.autorange"], false);
  assert.equal(flat["scene.xaxis.range"].length, 2);
  assert.equal(flat["scene.aspectmode"], "cube", "Equal aspect off");
  const fit = axisChangeRelayout(settings, { x: col([1, 2, 3]), y: col([0, 10]), z: col([0, 5]) }, ["x"], "rev");
  assert.equal(fit["scene.xaxis.autorange"], true);
  assert.equal("scene.xaxis.range" in fit, false);
  const eq = axisChangeRelayout({ ...settings, equalAspect: true }, { x: col(NOISY), y: col([0, 10]), z: col([0, 5]) }, ["x"], "rev");
  assert.equal(eq["scene.aspectmode"], "manual");
  assert.ok(eq["scene.aspectratio"].x > 0.5, "the flat axis is not a sliver");
});

test("a flat axis gets two invisible anchors one data unit apart, so gl3d scales it as it scales an exactly constant column", () => {
  const a = sceneAnchors(ext(NOISY, [0, 10], [-2, 2]));
  assert.equal(a.length, 2);
  assert.ok(Math.abs(a[1].x - a[0].x - 1) < 1e-12, "one unit apart on the flat axis");
  assert.ok(a.every((n) => n.y === 5 && n.z === 0), "at the middle of the others, inside their bounds");
  assert.ok(a.every((n) => n.showarrow === false && n.font.color === "rgba(0,0,0,0)"), "nothing is drawn");
  assert.deepEqual(sceneAnchors(ext([0, 1], [0, 10], [-2, 2])), []);
  assert.equal(sceneAnchors(ext([1, 1], [2, 2], [0, 4])).length, 4, "one pair per flat axis");
});

test("how many times wider than the fitted view a plot is drawn: the axis where it is least, one scale under Equal aspect", () => {
  const drawn = (x, y, anchor) => ({ _fullLayout: { xaxis: { range: x, _length: 1000 }, yaxis: { range: y, _length: 500, scaleanchor: anchor } } });
  const of = (gd, x, y) => { noteExtent(gd, { x, y }); return timesFitted(gd); };
  const ten = { lo: 0, hi: 10, category: false }, cats = { lo: 0, hi: 3, category: true };      // fitted: 11 wide; 4 categories
  assert.ok(close(of(drawn([-0.5, 10.5], [10.5, -0.5]), ten, ten), 1), "the fitted view, one axis flipped");
  assert.ok(close(of(drawn([0, 5.5], [0, 33]), ten, ten), 0.5), "one axis zoomed in alone counts");
  assert.ok(close(of(drawn([0, 22], [-0.5, 3.5]), ten, cats), 1), "categories");
  assert.ok(close(of(drawn([0, 22], [0, 11], "x"), ten, ten), 1), "Equal aspect: y needs the room, x is fitted at 22");
  assert.ok(close(of(drawn([0, 22], [0, 7]), ten, null), 2), "an axis without a value has no say");
  assert.equal(timesFitted({ _fullLayout: { scene: {} } }), 0, "a 3D plot");
  assert.equal(of(drawn([0, 1], [0, 1]), null, null), 0, "no finite value");
});
