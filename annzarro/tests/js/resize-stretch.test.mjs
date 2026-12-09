// How a large plot follows a continuous resize (static/js/panels/plot-utilities/resize-stretch.js).
// Run: `node --test annzarro/tests/js/resize-stretch.test.mjs`.
import assert from "node:assert/strict";
import test from "node:test";
import { stretchScale, stretches } from "../../../static/js/panels/plot-utilities/resize-stretch.js";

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
