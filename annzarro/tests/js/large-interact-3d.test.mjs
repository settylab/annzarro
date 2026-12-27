// pointOfEvent of a large 3D plot (static/js/panels/plot-utilities/large-interact.js): Plotly's pick names a trace and a point number;
// the trace's place in the drawn points' buffer says which drawn point and which row that is.
//
// Run: `node --test annzarro/tests/js/large-interact-3d.test.mjs`
import assert from "node:assert/strict";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const js = p => pathToFileURL(path.resolve(__dirname, "../../../static/js", p)).href;
const { pointOfEvent } = await import(js("panels/plot-utilities/large-interact.js"));

// ten drawn points in one buffer per axis; traces are views of them
const buffer = new Float32Array(10), other = new Float32Array(10);
const rows = Uint32Array.from([100, 101, 102, 103, 104, 105, 106, 107, 108, 109]);
const st = { kind: "3d", points: buffer, kept: 10, rows };
const trace = (x, meta = "az-points") => ({ meta, x });
const gd = { data: [
  trace(buffer.subarray(0, 4)),            // 0: points 0..3
  trace(buffer.subarray(4, 7)),            // 1: points 4..6, the middle of the buffer
  trace(buffer.subarray(7, 10)),           // 2: the second part of a cut run: points 7..9
  { meta: "az-legend", x: [null] },        // 3: a legend proxy
  { name: "Focused cell", meta: "az-focus", x: [null] },     // 4: the focus trace
  trace(other.subarray(0, 3)),             // 5: a view of another buffer
  trace(new Float32Array([1, 2, 3, 4, 5])) // 6: a buffer of its own
] };

test("a point of a trace in the middle of the buffer is the drawn point at the trace's offset plus its number", () => {
  assert.deepEqual(pointOfEvent(gd, st, { curveNumber: 0, pointNumber: 2 }), { p: 2, row: 102 });
  assert.deepEqual(pointOfEvent(gd, st, { curveNumber: 1, pointNumber: 0 }), { p: 4, row: 104 });
  assert.deepEqual(pointOfEvent(gd, st, { curveNumber: 1, pointNumber: 2 }), { p: 6, row: 106 });
});

test("the second part of a cut run maps to the points after the first part", () => {
  assert.deepEqual(pointOfEvent(gd, st, { curveNumber: 2, pointNumber: 0 }), { p: 7, row: 107 });
  assert.deepEqual(pointOfEvent(gd, st, { curveNumber: 2, pointNumber: 2 }), { p: 9, row: 109 });
});

test("a proxy, the focus trace, a foreign buffer and a point past the trace's end are no drawn point", () => {
  assert.equal(pointOfEvent(gd, st, { curveNumber: 3, pointNumber: 0 }), null);
  assert.equal(pointOfEvent(gd, st, { curveNumber: 4, pointNumber: 0 }), null);
  assert.equal(pointOfEvent(gd, st, { curveNumber: 5, pointNumber: 0 }), null);
  assert.equal(pointOfEvent(gd, st, { curveNumber: 6, pointNumber: 1 }), null);
  assert.equal(pointOfEvent(gd, st, { curveNumber: 1, pointNumber: 3 }), null, "the trace has three points");
  assert.equal(pointOfEvent(gd, st, { curveNumber: 9, pointNumber: 0 }), null, "no such trace");
  assert.equal(pointOfEvent(gd, st, { curveNumber: 0, pointNumber: -1 }), null);
  assert.equal(pointOfEvent(gd, st, undefined), null);
});

test("a point beyond the points kept is none (the probe's buffers may be longer than what is drawn)", () => {
  assert.equal(pointOfEvent(gd, { ...st, kept: 8 }, { curveNumber: 2, pointNumber: 1 }), null);
  assert.deepEqual(pointOfEvent(gd, { ...st, kept: 8 }, { curveNumber: 2, pointNumber: 0 }), { p: 7, row: 107 });
});

test("a plot with no points buffer (released) names no point", () => {
  assert.equal(pointOfEvent(gd, { ...st, points: null }, { curveNumber: 0, pointNumber: 0 }), null);
});
