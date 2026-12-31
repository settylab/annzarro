// How a large plot follows a continuous resize (static/js/panels/plot-utilities/resize-stretch.js).
// Run: `node --test annzarro/tests/js/resize-stretch.test.mjs`.
import assert from "node:assert/strict";
import test from "node:test";
import { stretchScale, stretchPlace, stretches, stretchDecision, noteFitCost, COST_LIMIT_MS, POINT_FLOOR } from "../../../static/js/panels/plot-utilities/resize-stretch.js";

const full = (over = {}) => ({ width: 800, height: 400, ...over });

test("each side scales by its own ratio", () => {
  assert.deepEqual(stretchScale(full(), 400, 400), { sx: 0.5, sy: 1 });
  assert.deepEqual(stretchScale(full(), 1600, 200), { sx: 2, sy: 0.5 });
});

test("Equal aspect scales both sides by the smaller ratio", () => {
  const equal = full({ yaxis: { scaleanchor: "x" } });
  assert.deepEqual(stretchScale(equal, 400, 400), { sx: 0.5, sy: 0.5 });
  assert.deepEqual(stretchScale(equal, 1600, 200), { sx: 0.5, sy: 0.5 });
});

test("an axis anchored to nothing is not Equal aspect", () => {
  assert.deepEqual(stretchScale(full({ yaxis: {} }), 400, 400), { sx: 0.5, sy: 1 });
});

test("only a drawn large 2D plot is stretched", () => {
  const gd = (over = {}) => ({ __isLarge: true, _fullLayout: full(), ...over });
  assert.equal(stretches(gd()), true);
  assert.equal(stretches(gd({ __isLarge: false })), false);
  assert.equal(stretches(gd({ _fullLayout: undefined })), false);
  assert.equal(stretches(gd({ _fullLayout: full({ scene: {} }) })), false);
  assert.equal(stretches(null), false);
});

const state = (over = {}) => ({ drawn: true, flat: true, large: false, points: 8000, cost: undefined, ...over });

test("a large plot is stretched whatever its last fit cost", () => {
  assert.equal(stretchDecision(state({ large: true, cost: 1, points: 10 })), true);
});

test("a 3D or an undrawn plot is never stretched", () => {
  assert.equal(stretchDecision(state({ large: true, flat: false })), false);
  assert.equal(stretchDecision(state({ large: true, drawn: false })), false);
});

test("a plot that was never fitted is stretched by its number of points", () => {
  assert.equal(stretchDecision(state({ points: POINT_FLOOR })), true);
  assert.equal(stretchDecision(state({ points: POINT_FLOOR - 1 })), false);
});

test("a plot that was fitted is stretched when the fit took longer than the limit", () => {
  assert.equal(stretchDecision(state({ cost: COST_LIMIT_MS + 0.1 })), true);
  assert.equal(stretchDecision(state({ cost: COST_LIMIT_MS })), false);
  assert.equal(stretchDecision(state({ cost: 1 })), false);
});

test("a plot with too few points keeps its live fit however long the fit took", () => {
  assert.equal(stretchDecision(state({ points: POINT_FLOOR - 1, cost: 50 })), false);
});

test("stretches reads the points, the large flag and the measured cost of the graph", () => {
  const gd = { _fullLayout: full(), data: [{ x: new Array(600) }, { x: new Array(600) }] };
  assert.equal(stretches(gd), true);               // 1,200 points, never fitted
  noteFitCost(gd, 2);
  assert.equal(stretches(gd), false);              // cheap
  noteFitCost(gd, 14);
  assert.equal(stretches(gd), true);               // costly
});

// a plot area of 700 x 300 at (50, 20), in a picture of 800 x 400
const equalFull = () => full({ yaxis: { scaleanchor: "x" }, _size: { l: 50, r: 50, t: 20, b: 80, w: 700, h: 300 } });
const extents = { x: { lo: 0, hi: 10 }, y: { lo: 0, hi: 10 } };

test("under Equal aspect a zoom keeps its scale and only the middle of the plot area moves", () => {
  assert.deepEqual(stretchPlace(equalFull(), 1100, 500, { zoomed: true, extents }), { sx: 1, sy: 1, tx: 150, ty: 50 });
});

test("a whole view takes the scale the fit will give: the data's, not the box's", () => {
  // the height binds before and after, so more width moves the picture and leaves its size
  assert.deepEqual(stretchPlace(equalFull(), 1100, 400, { zoomed: false, extents }), { sx: 1, sy: 1, tx: 150, ty: 0 });
  // half the plot area's height: half the size, and the middle of the plot area (400, 170) goes to (400, 95)
  assert.deepEqual(stretchPlace(equalFull(), 800, 250, { zoomed: false, extents }), { sx: 0.5, sy: 0.5, tx: 200, ty: 10 });
});

test("without the data's extents the plot area is fitted into the new one", () => {
  assert.deepEqual(stretchPlace(equalFull(), 450, 400, { zoomed: false, extents: undefined }), { sx: 0.5, sy: 0.5, tx: 25, ty: 85 });
});

test("without Equal aspect the picture is scaled from its corner, as before", () => {
  assert.deepEqual(stretchPlace(full({ _size: { l: 50, r: 50, t: 20, b: 80, w: 700, h: 300 } }), 400, 200, { zoomed: false, extents }),
    { sx: 0.5, sy: 0.5, tx: 0, ty: 0 });
});
