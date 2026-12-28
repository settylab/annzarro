import test from "node:test";
import assert from "node:assert/strict";
import { rangesForSize, askForSize, drawnForSize, noteZoom, zoomAsDrawn, zoomAsMade } from "../../../static/js/panels/plot-utilities/zoom-for-size.js";

let panels = 0;
const layout = (xr, yr, w, h) => ({
  width: w + 80, height: h + 60,
  xaxis: { type: "linear", autorange: false, range: xr, _length: w }, yaxis: { type: "linear", autorange: false, range: yr, _length: h, scaleanchor: "x" },
});
const STORED = { axes: "u", xrange: [0, 100], yrange: [50, 100] };

/** A plot the user zoomed in at 400 x 200, and its settings. */
function plot() {
  const gd = { _fullLayout: layout([0, 100], [50, 100], 400, 200) }, settings = { id: `cell-plot-${++panels}`, equalAspect: true, viewport2D: { ...STORED } };
  noteZoom(gd, settings, true);
  return { gd, settings };
}

/** The same panel built anew for a view whose stored zoom is `zoom`, drawn at another size from the ranges the page starts from. */
function anew(settings, w, h, zoom = STORED) {
  const now = structuredClone({ ...settings, viewport2D: zoom }), from = zoomAsDrawn(now);
  const gd = { _fullLayout: layout([...from.xrange], [...from.yrange], w, h) };
  return { gd, settings: now, keys: noteZoom(gd, now) };
}

/** The page fits the plot to another size: `(event)` of its relayout. */
function resized(gd, w, h) {
  const keys = askForSize(gd, rangesForSize(gd.__azZoom, layout([], [], w, h)));
  gd._fullLayout = layout(keys["xaxis.range"], keys["yaxis.range"], w, h);
  return { autosize: true, ...structuredClone(keys) };
}

test("a new size stores nothing: the zoom stays the user's to the digit, and a redraw starts from what is drawn", () => {
  const { gd, settings } = plot();
  assert.equal(drawnForSize(gd, settings, resized(gd, 200, 200)), true);
  assert.deepEqual(settings.viewport2D, STORED);
  assert.deepEqual(zoomAsDrawn(settings), { xrange: [25, 75], yrange: [50, 100] });
});

test("the first size again: the first ranges, as drawn and as stored", () => {
  const { gd, settings } = plot();
  drawnForSize(gd, settings, resized(gd, 233, 187));
  const event = resized(gd, 400, 200);
  assert.deepEqual([event["xaxis.range"], event["yaxis.range"]], [[0, 100], [50, 100]]);
  assert.equal(drawnForSize(gd, settings, event), true);
  assert.deepEqual(settings.viewport2D, STORED);
  assert.deepEqual(zoomAsDrawn(settings), { xrange: [0, 100], yrange: [50, 100] });
});

test("two new sizes before the first event has come: both are the page's", () => {
  const { gd, settings } = plot();
  const one = resized(gd, 300, 200), two = resized(gd, 200, 200);
  assert.deepEqual([one, two].map((event) => drawnForSize(gd, settings, event)), [true, true]);
  assert.deepEqual(zoomAsDrawn(settings).xrange, [25, 75]);
});

test("a hand's zoom or pan is never taken for it, however small, and the same ranges by hand later are a hand's", () => {
  const { gd, settings } = plot();
  const event = resized(gd, 200, 200), pan = (by) => ({ "xaxis.range": event["xaxis.range"].map((v) => v + by), "yaxis.range": event["yaxis.range"] });
  assert.equal(drawnForSize(gd, settings, pan(0.1)), false, "0.4 of a pixel");
  assert.equal(drawnForSize(gd, settings, event), true);
  assert.equal(drawnForSize(gd, settings, event), false, "asked once, answered once");
  assert.equal(drawnForSize(gd, settings, { "xaxis.range[0]": 1, "xaxis.range[1]": 2 }), false);
});

test("a zoom stored anew is drawn as stored", () => {
  const { gd, settings } = plot();
  drawnForSize(gd, settings, resized(gd, 200, 200));
  settings.viewport2D = { axes: "u", xrange: [1, 2], yrange: [3, 4] };
  assert.equal(zoomAsDrawn(settings), settings.viewport2D);
});

test("nothing to ask for, nothing noted; no zoom stored: not the page's to keep", () => {
  const { gd, settings } = plot();
  assert.equal(askForSize(gd, null), null);
  const event = resized(gd, 200, 200);
  settings.viewport2D = null;
  assert.equal(drawnForSize(gd, settings, event), false);
});

test("the first of two events never comes: the second is the page's, and nothing is left that a hand could meet", () => {
  const { gd, settings } = plot();
  const lost = resized(gd, 300, 200), told = resized(gd, 200, 200);
  assert.equal(drawnForSize(gd, settings, told), true);
  assert.equal(drawnForSize(gd, settings, lost), false, "forgotten with the one told");
  assert.deepEqual(settings.viewport2D, STORED);
  assert.deepEqual(zoomAsDrawn(settings).xrange, [25, 75]);
});

test("built anew with the same stored zoom: at the size it stands at from what was drawn there, at another at the same centre and scale", () => {
  const { gd, settings } = plot();
  drawnForSize(gd, settings, resized(gd, 200, 200));
  const same = anew(settings, 200, 200);
  assert.deepEqual([same.gd._fullLayout.xaxis.range, same.keys], [[25, 75], null], "nothing more to draw");
  assert.deepEqual(anew(settings, 400, 200).keys, { "xaxis.range": [0, 100], "yaxis.range": [50, 100] });
  assert.deepEqual(anew(settings, 800, 200).keys["xaxis.range"], [-50, 150]);
});

test("a zoom that came by a link: noted as its rectangle is first drawn whole, and no drawing writes over a note", () => {
  const { gd, settings, keys } = anew({ id: `cell-plot-${++panels}`, equalAspect: true }, 400, 200);
  assert.equal(keys, null, "drawn whole");
  drawnForSize(gd, settings, resized(gd, 200, 200));
  const again = anew(settings, 200, 200);
  noteZoom(again.gd, again.settings);
  assert.deepEqual(anew(settings, 400, 200).keys["xaxis.range"], [0, 100]);
});

test("a step onto a zoom: as it was made, whatever stood there; one nobody has noted: null", () => {
  const { gd, settings } = plot();
  drawnForSize(gd, settings, resized(gd, 200, 200));
  settings.viewport2D = { axes: "u", xrange: [10, 20], yrange: [50, 60] };
  gd._fullLayout = layout([10, 20], [50, 60], 200, 200);
  noteZoom(gd, settings, true);
  settings.viewport2D = structuredClone(STORED);
  const keys = zoomAsMade(gd, settings);
  assert.deepEqual(keys, { "xaxis.range": [25, 75], "yaxis.range": [50, 100] });
  assert.equal(drawnForSize(gd, settings, { ...keys }), true, "and it is the page's");
  assert.deepEqual(settings.viewport2D, STORED);
  settings.viewport2D = { axes: "u", xrange: [1, 2], yrange: [3, 4] };
  assert.equal(zoomAsMade(gd, settings), null);
});

test("what is another plot's or another picture has no note: another panel, no Equal aspect, a flipped axis", () => {
  const { gd, settings } = plot();
  drawnForSize(gd, settings, resized(gd, 200, 200));
  for (const other of [{ id: "cell-plot-other" }, { equalAspect: false }, { flipX: true }, { id: undefined }]) {
    const now = { ...settings, ...other };
    assert.equal(zoomAsDrawn(now), now.viewport2D, JSON.stringify(other));
  }
});

test("the ranges the page puts back after a mark are its own: the stored zoom stays", () => {
  const { gd, settings } = plot();
  drawnForSize(gd, settings, resized(gd, 200, 200));
  const { xrange, yrange } = zoomAsDrawn(settings), restore = askForSize(gd, { "xaxis.range": [...xrange], "yaxis.range": [...yrange], "xaxis.title.text": "x" });
  assert.equal(drawnForSize(gd, settings, structuredClone(restore)), true);
  assert.deepEqual(settings.viewport2D, STORED);
  assert.deepEqual(zoomAsDrawn(settings), { xrange: [25, 75], yrange: [50, 100] });
  askForSize(gd, { "xaxis.autorange": true, "yaxis.autorange": true });
  assert.equal(drawnForSize(gd, settings, { "xaxis.autorange": true, "yaxis.autorange": true }), false, "a fit is no zoom");
});

/** What the plot library draws of ranges under Equal aspect: the axis with fewer units per pixel is widened about its centre. */
function widened(xr, yr, width, [beside, below]) {
  const w = width - beside, h = 200 - below, p = Math.max((xr[1] - xr[0]) / w, (yr[1] - yr[0]) / h);
  const wide = ([a, b], length) => [(a + b - p * length) / 2, (a + b + p * length) / 2];
  return { ...layout(wide(xr, w), wide(yr, h), w, h), width, height: 260 };
}

for (const [place, legend] of [["beside", [60, 0]], ["below", [0, 40]]]) test(`a legend ${place} the plot comes, the plot gets narrower, the legend goes, the plot gets its width back, twice: the scale it was made with`, () => {
  const settings = { id: `cell-plot-${++panels}`, equalAspect: true, viewport2D: { ...STORED } };
  const scale = (gd) => +((gd._fullLayout.xaxis.range[1] - gd._fullLayout.xaxis.range[0]) / gd._fullLayout.xaxis._length).toFixed(6);
  const show = (gd, keys, width, legend) => {
    if (keys) { gd._fullLayout = widened(keys["xaxis.range"], keys["yaxis.range"], width, legend); drawnForSize(gd, settings, structuredClone(keys)); }
    return gd;
  };
  const built = (width, legend) => {
    const { xrange, yrange } = zoomAsDrawn(settings), gd = { _fullLayout: widened(xrange, yrange, width, legend) };
    return show(gd, noteZoom(gd, settings), width, legend);
  };
  const fit = (gd, width, legend) => show(gd, askForSize(gd, rangesForSize(gd.__azZoom, widened([0, 1], [0, 1], width, legend))), width, legend);
  const first = { _fullLayout: widened(STORED.xrange, STORED.yrange, 400, [0, 0]) };
  noteZoom(first, settings, true);
  for (const round of [1, 2]) {
    fit(built(400, legend), 280, legend);
    const back = built(280, [0, 0]);
    assert.equal(scale(back), scale(first), `round ${round}: the legend is gone`);
    fit(back, 400, [0, 0]);
    assert.equal(scale(back), scale(first), `round ${round}: the width is back`);
  }
});
