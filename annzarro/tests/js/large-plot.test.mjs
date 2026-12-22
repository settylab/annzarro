// When a Cell Plot uses the large-plot mode (static/js/panels/plot-utilities/
// large-plot.js) and what it tells the user. The mode turns table filters and extra hover
// columns off (3D draws in it up to the 3D ceiling, large-3d-083.md), so it must only start where the regular path cannot draw
// (default above 1M points, configurable) and must always say so on the panel.
//
// Run: `node --test annzarro/tests/js/large-plot.test.mjs` (node >= 18).
import assert from "node:assert/strict";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const js = p => pathToFileURL(path.resolve(__dirname, "../../../static/js", p)).href;
const { largePlotReason, largePlotPoints, largePlotTag, cancelIndexBuild } = await import(js("panels/plot-utilities/large-plot.js"));
const { Config, readUiSettings } = await import(js("config.js"));

const settings = (over = {}) => ({
  x: { type: "obsm", key: "X_umap", column: "0" },
  y: { type: "obsm", key: "X_umap", column: "1" },
  color: { type: "obs", key: "cell_type", column: "" },
  z: null, tableFilter: "none", ...over
});

test("default threshold is 1M points: at 1M the regular path is kept, at 1.5M it is large", () => {
  // the rule is n > largePlotPoints() (plot-make.js): the threshold itself is regular
  assert.equal(largePlotPoints(), 1000000);
  assert.equal(Config.DEFAULTS.LARGE_PLOT_POINTS, 1000000);
  assert.notEqual(largePlotReason(settings(), 1000000), null);
  assert.equal(largePlotReason(settings(), 1000001), null);
  assert.equal(largePlotReason(settings(), 1500000), null);
});

test("the threshold follows Config (server ui.defaults.large_plot_points)", () => {
  const saved = Config.DEFAULTS.LARGE_PLOT_POINTS;
  try {
    Config.DEFAULTS.LARGE_PLOT_POINTS = 1000;
    assert.equal(largePlotReason(settings(), 1001), null);
    assert.notEqual(largePlotReason(settings(), 1000), null);
  } finally {
    Config.DEFAULTS.LARGE_PLOT_POINTS = saved;
  }
  assert.equal(readUiSettings({ ui: { defaults: { large_plot_points: 2e7 } } }).largePlotPoints, 2e7);
  assert.equal(readUiSettings({ ui_large_plot_points: 3 }).largePlotPoints, 3);
  assert.equal(readUiSettings({}).largePlotPoints, null);
});

test("settings the mode cannot draw keep the regular path", () => {
  const n = 9e7;
  // 3D is drawn in this mode up to the 3D ceiling (100M by default): 90M is not refused, 100,000,001 is
  const z3 = { type: "obsm", key: "X_umap", column: "2" };
  assert.equal(largePlotReason(settings({ z: z3 }), n), null);
  assert.match(largePlotReason(settings({ z: z3 }), 100000001), /^3D plots above 100M cells are drawn only on request/);
  assert.equal(largePlotReason(settings({ tableFilter: "cell-table-1" }), n), null, "a table filter does not stop the mode drawing");
  assert.match(largePlotReason(settings({ x: { type: "varp", key: "c", column: "a" } }), n), /x axis from varp/);
});

test("the strip tag says a table filter set for the plot is not applied there", () => {
  const plain = largePlotTag(95624334, { tableFilter: "none" });
  assert.doesNotMatch(plain.pop.text, /not applied/);
  const tag = largePlotTag(95624334, { tableFilter: "cell-table-1" });
  assert.match(tag.pop.text, /The table filter set for this plot is not applied in large-plot mode; it applies again when the plot is no longer in this mode\.$/);
  assert.equal(tag.title, tag.pop.text);
});

test("the strip tag names the mode; its popover the point count, the limit and the way out", () => {
  const tag = largePlotTag(95624334);
  assert.equal(tag.text, "Large plot");
  const text = "This plot shows 95.6M cells, more than the 1M that table filters and extra hover columns "
    + "can handle. Make a subset of up to 1M cells to use them.";
  assert.equal(tag.title, text);
  assert.equal(tag.pop.text, text);
  assert.deepEqual(tag.pop.actions, [["subset-regular", "Subset to \u22641M for table filters"]]);
});

// --- the panel's controls above and below the threshold ------------------
const { updateLargePlotControls, largePlotTooltip, threeDMax, threeDLimitTip } = await import(js("panels/plot-utilities/large-plot-controls.js"));

/** A control: just what updateLargePlotControls touches. */
const made = new Map();     // elements the toggle's description span was inserted as, by id
const doc = {
  createElement: () => el({ tag: "span" }),
  getElementById: id => made.get(id) || null
};
function el(desc) {
  const attrs = {};
  if (desc.title) attrs.title = desc.title;
  const classes = new Set(desc.classes || []);
  const e = { ...desc, disabled: !!desc.disabled, dataset: {}, ownerDocument: doc, textContent: "",
    classList: { contains: c => classes.has(c), add: c => classes.add(c), remove: c => classes.delete(c) },
    getAttribute: k => (k in attrs ? attrs[k] : null), setAttribute: (k, v) => { attrs[k] = v; },
    removeAttribute: k => { delete attrs[k]; },
    insertAdjacentElement: (where, other) => { made.set(other.id, other); return other; },
    remove() { made.delete(this.id); } };
  return e;
}
function panel() {
  const types = ["obs", "obsm", "obsp", "layer"];
  const select = (axis, extra = []) => el({ tag: "select", cls: "axis-type-select", axis,
    options: [...extra, ...types].map(v => el({ value: v })) });
  const items = [select("x"), select("y"), select("z"), select("color", ["none"]),
    el({ tag: "select", cls: "hover-columns-select", title: "Columns listed in the hover label" }),
    el({ tag: "select", cls: "table-filter-select" }),
    el({ tag: "button", id: "z-axis-toggle-7" }),
    el({ tag: "input", id: "point-opacity-7", title: "Marker opacity (log scale)" }),
    el({ tag: "input", id: "point-opacity-input-7", title: "Marker opacity, 0 to 1" }),
    el({ tag: "button", id: "point-opacity-auto-7", title: "Automatic opacity" }),
    el({ tag: "button", id: "highlight-focused-cell-7", classes: ["btn", "active", "btn-primary"] })];
  const match = (e, sel) => {
    const m = sel.trim().match(/^(\w*)(?:\.([\w-]+))?(?:\[data-axis="(\w+)"\])?(?:\[id\^="([\w-]+)"\])?$/);
    return m && (!m[1] || e.tag === m[1]) && (!m[2] || e.cls === m[2]) && (!m[3] || e.axis === m[3])
      && (!m[4] || (e.id || "").startsWith(m[4]));
  };
  return { items, querySelectorAll: s => items.filter(e => s.split(",").some(p => match(e, p))) };
}
const opt = (p, axis, v) => p.items.find(e => e.axis === axis).options.find(o => o.value === v);
const byCls = (p, c) => p.items.find(e => e.cls === c);

test("above the threshold: unsupported types, 3D, Hover and table filter off with the tooltip; the highlight stays", () => {
  const p = panel();
  updateLargePlotControls(p, true, 1000000);
  const tip = largePlotTooltip(1000000);
  assert.equal(tip, "Not available for more than 1M cells. Make a subset of up to 1M cells to use it.");
  // an obsp row is an axis or the color of a large plot: the row of the cell clicked
  for (const axis of ["x", "y", "color"]) {
    assert.equal(opt(p, axis, "obsp").disabled, false, axis);
    assert.equal(opt(p, axis, "obsp").getAttribute("title"), null);
  }
  for (const axis of ["x", "y", "color"]) {
    for (const v of ["obs", "obsm", "layer"]) assert.equal(opt(p, axis, v).disabled, false, `${axis} ${v}`);
  }
  assert.equal(opt(p, "color", "none").disabled, false);
  for (const c of ["hover-columns-select", "table-filter-select"]) {
    assert.equal(byCls(p, c).disabled, true, c);
    assert.equal(byCls(p, c).getAttribute("title"), tip);
  }
  // 3D draws in this mode: the toggle and the z selects stay on up to the ceiling (extra says how many cells and the ceiling)
  const toggle = p.items.find(e => e.id === "z-axis-toggle-7");
  assert.equal(p.items.find(e => e.axis === "z").disabled, false);
  assert.equal(toggle.disabled, false);
  updateLargePlotControls(p, true, 1000000, null, { n: 6e6, threeDMax: 1e8 });
  assert.equal(toggle.disabled, false);
  assert.equal(toggle.getAttribute("aria-disabled"), null);
  // above the line with 3D off: the toggle is never disabled and never aria-disabled (a click opens the question); it carries the reason on
  // hover and keyboard focus, and its description names it for a screen reader. The z selects stay on.
  const why = threeDLimitTip(120e6, 1e8);
  assert.equal(why, "3D plots above 100M cells are drawn only on request: little or nothing is tested beyond that size. This plot has 120M. Click for the estimate and the choice to try it.");
  updateLargePlotControls(p, true, 1000000, null, { n: 120e6, threeDMax: 1e8 });
  assert.equal(toggle.disabled, false);
  assert.equal(toggle.getAttribute("aria-disabled"), null);
  assert.equal(toggle.getAttribute("title"), why);
  assert.equal(toggle.classList.contains("az-ctl-off"), false);
  assert.equal(made.get(toggle.getAttribute("aria-describedby")).textContent, why);
  assert.equal(p.items.find(e => e.axis === "z").disabled, false);
  // 3D set (a link, a stored view): the toggle turns it off, with no reason
  toggle.classList.add("active");
  updateLargePlotControls(p, true, 1000000, null, { n: 120e6, threeDMax: 1e8 });
  assert.equal(toggle.getAttribute("aria-describedby"), null);
  toggle.classList.remove("active");
  // back at or below the line: the reason is gone, the title too
  updateLargePlotControls(p, true, 1000000, null, { n: 120e6, threeDMax: 1e8 });
  updateLargePlotControls(p, true, 1000000, null, { n: 6e6, threeDMax: 1e8 });
  assert.equal(toggle.getAttribute("aria-describedby"), null);
  assert.equal(toggle.getAttribute("title"), null);
  assert.equal(made.size, 0, "the description span is gone");
  assert.equal(p.items.find(e => e.axis === "z").disabled, false);
  const hl = p.items.find(e => e.id === "highlight-focused-cell-7");
  assert.equal(hl.disabled, false, "the focus highlight is drawn in this mode");
  assert.equal(hl.dataset.largeOff, undefined);
  assert.equal(hl.classList.contains("active"), true);
});

test("below the threshold (or a subset on) everything comes back, with its own tooltip", () => {
  const p = panel();
  updateLargePlotControls(p, true, 1000000);
  updateLargePlotControls(p, true, 1000000);            // idempotent
  updateLargePlotControls(p, false, 1000000);
  for (const axis of ["x", "y", "color"]) {
    assert.equal(opt(p, axis, "obsp").disabled, false);
    assert.equal(opt(p, axis, "obsp").getAttribute("title"), null);
  }
  assert.equal(byCls(p, "hover-columns-select").disabled, false);
  assert.equal(byCls(p, "hover-columns-select").getAttribute("title"), "Columns listed in the hover label");
  assert.equal(byCls(p, "table-filter-select").disabled, false);
  assert.equal(p.items.find(e => e.id === "z-axis-toggle-7").disabled, false);
  const hl = p.items.find(e => e.id === "highlight-focused-cell-7");
  assert.equal(hl.disabled, false);
  assert.equal(hl.classList.contains("active"), true, "the highlight comes back as it was");
  assert.equal(hl.dataset.largeOff, undefined);
  assert.equal(hl.getAttribute("title"), null);
});

test("a highlight toggle keeps its state through the mode", () => {
  const p = panel();
  const hl = p.items.find(e => e.id === "highlight-focused-cell-7");
  hl.classList.remove("active");
  updateLargePlotControls(p, true, 100);
  updateLargePlotControls(p, false, 100);
  assert.equal(hl.classList.contains("active"), false);
  assert.equal(hl.disabled, false);
});

test("a control that was already disabled stays disabled when the mode ends", () => {
  const p = panel();
  byCls(p, "table-filter-select").disabled = true;
  updateLargePlotControls(p, true, 100);
  updateLargePlotControls(p, false, 100);
  assert.equal(byCls(p, "table-filter-select").disabled, true);
});

test("unsupported settings above the threshold are refused with the ways out, not drawn", async () => {
  const { largePlotRefusal } = await import(js("panels/plot-utilities/large-plot.js"));
  const { largeAccepts } = await import(js("utils/source-registry.js"));
  // an obsp row is a color of a large plot, not an axis
  assert.equal(largePlotRefusal(settings({ color: { type: "obsp", key: "d", column: "c1" } }), 95624334), null);
  assert.equal(largePlotRefusal(settings({ y: { type: "obsp", key: "d", column: "c1" } }), 95624334), null);
  assert.equal(largePlotRefusal(settings({ y: { type: "varp", key: "d", column: "c1" } }), 95624334),
    "A y axis from varp is not available for 95.6M points: turn on a subset, or choose an embedding (obsm), an obs column or a gene");
  // a table filter is ignored in this mode, not refused
  assert.equal(largePlotRefusal(settings({ tableFilter: "cell-table-1" }), 95624334), null);
  // a 3D plot of 6M is drawn; one above the ceiling is refused with its sentence
  assert.equal(largePlotRefusal(settings({ z: { type: "obsm", key: "X_umap", column: "2" } }), 6e6), null);
  assert.equal(largePlotRefusal(settings({ z: { type: "obsm", key: "X_umap", column: "2" } }), 100000001),
    "3D plots above 100M cells are drawn only on request, and this plot has 100M: show up to 100M cells, turn 3D off, or try it anyway");
  assert.equal(largePlotRefusal(settings({ z: { type: "obsm", key: "X_umap", column: "2" } }), 120e6),
    "3D plots above 100M cells are drawn only on request, and this plot has 120M: show up to 100M cells, turn 3D off, or try it anyway");
  // the z axis follows the x and y rule
  assert.equal(largePlotRefusal(settings({ z: { type: "varp", key: "d", column: "c" } }), 6e6),
    "A z axis from varp is not available for 6M points: turn on a subset, or choose an embedding (obsm), an obs column or a gene");
  assert.equal(largeAccepts("obsm", "z"), true);
  assert.equal(largeAccepts("varp", "z"), false);
  // THREE_D_MAX_POINTS 0 is the 0.8.2 rule: the ceiling is the threshold
  const saved = { ...Config.DEFAULTS };
  try {
    Object.assign(Config.DEFAULTS, { LARGE_PLOT_POINTS: 100, THREE_D_MAX_POINTS: 0 });
    assert.equal(largePlotRefusal(settings({ z: { type: "obsm", key: "X_umap", column: "2" } }), 200),
      "3D plots above 100 cells are drawn only on request, and this plot has 200: show up to 100 cells, turn 3D off, or try it anyway");
    // the ceiling is never below the threshold
    Object.assign(Config.DEFAULTS, { LARGE_PLOT_POINTS: 10e6, THREE_D_MAX_POINTS: 5e6 });
    assert.equal(threeDMax(Config.DEFAULTS), 10e6);
  } finally {
    Object.assign(Config.DEFAULTS, saved);
  }
  assert.equal(largePlotRefusal(settings({ x: { type: "varp", key: "d", column: "c" } }), 6e6),
    "An x axis from varp is not available for 6M points: turn on a subset, or choose an embedding (obsm), an obs column or a gene");
  assert.equal(largePlotRefusal(settings(), 6e6), null);
});

test("a closing panel stops an unfinished point-index build and drops the index", () => {
  const job = { cancelled: false };
  const gd = { __indexBuild: job, __largeState: { index: { bytes: 1 }, seq: 0 } };
  cancelIndexBuild(gd);
  assert.equal(job.cancelled, true);
  assert.equal(gd.__largeState, null);   // the interaction goes with it: nothing holds the index
  cancelIndexBuild({});   // a panel that never drew a large plot
});

test("an obsp row is spread over the cells: NaN where the matrix has no entry, the count of those that have one", async () => {
  const { expandObspRow } = await import(js("panels/plot-utilities/large-plot.js"));
  const got = expandObspRow({ n: 6, columns: [1, 4, 5], data: [0.5, null, 2] });
  assert.ok(got.values instanceof Float32Array);
  assert.equal(got.values.length, 6);
  assert.deepEqual([...got.values].map(v => (v !== v ? "nan" : v)), ["nan", 0.5, "nan", "nan", "nan", 2]);
  assert.equal(got.have, 3);
  assert.equal(expandObspRow({ n: 3, columns: [], data: [] }).have, 0);
});

test("three_d_max_points is read from the server's ui settings", () => {
  assert.equal(readUiSettings({ ui: { defaults: { three_d_max_points: 5e7 } } }).threeDMaxPoints, 5e7);
  assert.equal(readUiSettings({ ui_three_d_max_points: 0 }).threeDMaxPoints, 0);
  assert.equal(readUiSettings({}).threeDMaxPoints, null);
  assert.equal(Config.DEFAULTS.THREE_D_MAX_POINTS, 100000000);
  assert.equal(threeDMax(Config.DEFAULTS), 100000000);
});

// --- large 3D: the traces, cut and checked against the fork's typed path (large-3d-083.md 1.3) -----
const { pointTraces3d, tracePoints3d, large3dOpacity, large3dPointSize, opaqueColour, focusTrace3d } =
  await import(js("panels/plot-utilities/large-plot.js"));
/** Buffers that remember the range asked of them, so a test can cover 40M points without allocating them. */
const buffers = () => ({ X: { subarray: (a, b) => ({ of: "X", a, b }) }, Y: { subarray: (a, b) => ({ of: "Y", a, b }) },
  Z: { subarray: (a, b) => ({ of: "Z", a, b }) } });
const look = { uid: "az3d-1-1", size: 3, opacity: 0.5, pick: true };

test("a 3D run longer than a trace can pick is cut into equal parts covering the run exactly", () => {
  assert.equal(tracePoints3d(), 16777215);
  const cut = pointTraces3d(buffers(), 0, 40e6, "A", "#123456", "A", 4, look);
  assert.deepEqual(cut.map(t => [t.x.a, t.x.b]), [[0, 13333334], [13333334, 26666668], [26666668, 40e6]]);
  assert.deepEqual(cut.map(t => t.x.b - t.x.a), [13333334, 13333334, 13333332]);
  for (const t of cut) {
    assert.deepEqual([t.y.a, t.y.b, t.z.a, t.z.b], [t.x.a, t.x.b, t.x.a, t.x.b], "x, y and z of a part are the same range");
    assert.equal(t.legendgroup, "A"); assert.equal(t.legendrank, 4); assert.equal(t.name, "A");
  }
  assert.equal(new Set(cut.map(t => t.uid)).size, 3, "every part has its own uid");
  assert.equal(pointTraces3d(buffers(), 0, 16777215, "A", "#fff", "A", undefined, look).length, 1);
  assert.equal(pointTraces3d(buffers(), 0, 16777216, "A", "#fff", "A", undefined, look).length, 2);
  assert.equal(pointTraces3d(buffers(), 5, 5, "A", "#fff", "A", undefined, look).length, 0, "an empty run is no trace");
  const saved = Config.DEFAULTS.LARGE_3D_TRACE_POINTS;
  try {
    Config.DEFAULTS.LARGE_3D_TRACE_POINTS = 50;
    const small = pointTraces3d(buffers(), 0, 120, "A", "#fff", "A", undefined, look);
    assert.deepEqual(small.map(t => t.x.b - t.x.a), [40, 40, 40]);
  } finally { Config.DEFAULTS.LARGE_3D_TRACE_POINTS = saved; }
});

test("a large 3D point trace has exactly the attributes that keep the fork on its typed path", () => {
  const [t] = pointTraces3d(buffers(), 10, 20, "B", "rgba(10, 20, 30, 0.4)", "grp", 7, look);
  // exact keys and values: an attribute that would make the fork fall back to its per-point path cannot slip in unseen
  assert.deepEqual(t, {
    type: "scatter3d", mode: "markers", uid: "az3d-1-1-0-10", name: "B", legendgroup: "grp", showlegend: false, meta: "az-points",
    legendrank: 7, x: { of: "X", a: 10, b: 20 }, y: { of: "Y", a: 10, b: 20 }, z: { of: "Z", a: 10, b: 20 }, hoverinfo: "none",
    marker: { symbol: "circle", size: 3, opacity: 0.5, color: "rgb(10, 20, 30)", line: { width: 0 } }
  });
  const [skipped] = pointTraces3d(buffers(), 0, 1, "B", "#fff", "B", undefined, { ...look, pick: false });
  assert.equal(skipped.hoverinfo, "skip");
  assert.ok(!("legendrank" in skipped));
  for (const k of ["text", "customdata", "hovertemplate", "error_x", "projection", "surfaceaxis", "line"]) assert.ok(!(k in t), k);
});

test("a large 3D plot draws the opacity set, 1 above the translucency cap, and no marker above the cap size", () => {
  const defaults = { LARGE_3D_TRANSLUCENT_MAX_POINTS: 20e6, LARGE_3D_MAX_POINT_SIZE: 20 };
  assert.equal(large3dOpacity({ pointOpacity: 0.3 }, 20e6, defaults), 0.3);
  assert.equal(large3dOpacity({ pointOpacity: 0.3 }, 20e6 + 1, defaults), 1);
  assert.equal(large3dOpacity({ pointOpacity: 0.3 }, 95e6, { ...defaults, LARGE_3D_TRANSLUCENT_MAX_POINTS: 0 }), 0.3, "0 is no cap");
  assert.equal(large3dOpacity({ pointOpacity: undefined }, 1e6, defaults), 1);
  assert.equal(large3dPointSize({ pointSize: 25 }, defaults), 20);
  assert.equal(large3dPointSize({ pointSize: 5 }, defaults), 5);
  assert.equal(large3dPointSize({ pointSize: 25 }, defaults, 10), 10, "the browser's own limit (the canary) lowers it further");
  // the default is no cap: translucent points held 62 camera updates a second at all 95.6M cells of the real store (plan-083.md)
  assert.equal(Config.DEFAULTS.LARGE_3D_TRANSLUCENT_MAX_POINTS, 0);
  assert.equal(large3dOpacity({ pointOpacity: 0.3 }, 95e6, Config.DEFAULTS), 0.3);
  assert.equal(Config.DEFAULTS.LARGE_3D_MAX_POINT_SIZE, 20);
});

test("colours handed to a large 3D plot are opaque: a translucent one turns depth blending on by another door", () => {
  assert.equal(opaqueColour("rgba(1, 2, 3, 0.2)"), "rgb(1, 2, 3)");
  assert.equal(opaqueColour("rgba(150, 150, 150, 1.)"), "rgb(150, 150, 150)");
  assert.equal(opaqueColour("#11223344"), "#112233");
  assert.equal(opaqueColour("#1234"), "#123");
  assert.equal(opaqueColour("#1f77b4"), "#1f77b4");
  assert.equal(opaqueColour("rgb(1,2,3)"), "rgb(1,2,3)");
});

test("the focused cell's 3D trace is one point with no position until a cell is focused, drawn over the cloud", () => {
  const t = focusTrace3d({ pointSize: 4 }, look);
  assert.equal(t.type, "scatter3d"); assert.equal(t.name, "Focused cell"); assert.equal(t.alwaysontop, true);
  assert.deepEqual([t.x, t.y, t.z], [[null], [null], [null]]);
  assert.equal(t.hoverinfo, "skip"); assert.equal(t.showlegend, false);
  assert.deepEqual(focusTrace3d({ pointSize: 4 }, look, [1, 2, 3]).z, [3]);
});

test("above the translucency cap the opacity controls are off with the reason and come back with their own titles", () => {
  const p = panel();
  const ids = ["point-opacity-7", "point-opacity-input-7", "point-opacity-auto-7"];
  const get = id => p.items.find(e => e.id === id);
  const why = "Not applied to a 3D plot of more than 20M cells. Show up to 20M cells, or turn 3D off, to use it.";
  updateLargePlotControls(p, true, 1000000, null, { n: 30e6, threeDMax: 1e8, opacityOff: why });
  for (const id of ids) { assert.equal(get(id).disabled, true, id); assert.equal(get(id).getAttribute("title"), why, id); }
  updateLargePlotControls(p, true, 1000000, null, { n: 30e6, threeDMax: 1e8, opacityOff: null });
  assert.equal(get("point-opacity-7").disabled, false);
  assert.equal(get("point-opacity-7").getAttribute("title"), "Marker opacity (log scale)");
  assert.equal(get("point-opacity-auto-7").getAttribute("title"), "Automatic opacity");
  updateLargePlotControls(p, true, 1000000, null, { n: 30e6, threeDMax: 1e8, opacityOff: why });
  updateLargePlotControls(p, false, 1000000);
  assert.equal(get("point-opacity-input-7").disabled, false);
  assert.equal(get("point-opacity-input-7").getAttribute("title"), "Marker opacity, 0 to 1");
});

test("the translucency cap: where a 3D plot is drawn opaque, and the words of its opacity controls", async () => {
  const { opacityTip, aboveTranslucencyCap } = await import(js("utils/large-3d-look.js"));
  const D = { ...Config.DEFAULTS, LARGE_3D_TRANSLUCENT_MAX_POINTS: 20e6 };       // the default is no cap; a site may set one
  assert.equal(aboveTranslucencyCap(20e6, D), false);
  assert.equal(aboveTranslucencyCap(20e6 + 1, D), true);
  assert.equal(aboveTranslucencyCap(95e6, { ...D, LARGE_3D_TRANSLUCENT_MAX_POINTS: 0 }), false);
  assert.equal(opacityTip(D), "Not applied to a 3D plot of more than 20M cells. Show up to 20M cells, or turn 3D off, to use it.");
  const { canarySizes } = await import(js("utils/disc-canary.js"));
  assert.deepEqual(canarySizes(20), [20, 10, 5, 2], "the canary tries the cap, then 10, 5 and 2 px");
  assert.deepEqual(canarySizes(8), [8, 5, 2]);
  assert.deepEqual(canarySizes(1), [1]);
});

test("the tag says hover and click are off in 3D above the lever's size, only there", () => {
  const D = { ...Config.DEFAULTS, LARGE_3D_HOVER_MAX_POINTS: 50e6 };
  const sentence = " Hover and click are off in 3D above 50M cells.";
  assert.ok(largePlotTag(60e6, { z: { type: "obs" } }, { defaults: D }).title.endsWith(sentence));
  assert.ok(!largePlotTag(40e6, { z: { type: "obs" } }, { defaults: D }).title.includes("Hover and click"), "below the lever");
  assert.ok(!largePlotTag(60e6, { z: null }, { defaults: D }).title.includes("Hover and click"), "a 2D plot");
  assert.ok(!largePlotTag(60e6, { z: { type: "obs" } }).title.includes("Hover and click"), "the lever ships at 0");
});

test("a 3D plot above the line is refused until the user's grant; the line rises to the largest 3D plot this browser drew", async () => {
  const { largePlotRefusal } = await import(js("panels/plot-utilities/large-plot.js"));
  const ui = await import(js("utils/memory-guard-ui.js"));
  const z3 = { z: { type: "obsm", key: "X_umap", column: "2" } };
  assert.ok(largePlotRefusal(settings(z3), 120e6));
  assert.equal(largePlotRefusal(settings(z3), 120e6, { granted: true }), null, "a granted plot is not refused");
  assert.equal(ui.threeDAskAbove(), 100e6, "no record: the server's line");
  // a stored record of a 3D plot drawn here raises it; it never goes below the server's line
  const mem = new Map();
  globalThis.window = { localStorage: { getItem: k => (mem.has(k) ? mem.get(k) : null), setItem: (k, v) => mem.set(k, String(v)), removeItem: k => mem.delete(k) },
    addEventListener() {} };
  try {
    ui.noteDrawn(150e6, true);
    assert.equal(ui.threeDAskAbove(), 150e6);
    assert.equal(largePlotRefusal(settings(z3), 120e6), null, "a size this browser drew is tested here");
    assert.ok(largePlotRefusal(settings(z3), 160e6));
    ui.noteDrawn(10e6, true);
    assert.equal(ui.threeDAskAbove(), 150e6, "a smaller plot is not a new maximum");
    ui.resetLearned();
    assert.equal(ui.threeDAskAbove(), 100e6, "Reset the margin forgets what was tried");
  } finally { delete globalThis.window; }
});

test("a large draw of other settings is stopped at once by the next load of the panel; one of the same settings is left to join", async () => {
  const { dropStaleLargeDraw, createLargePlot } = await import(js("panels/plot-utilities/large-plot.js"));
  const { DataManager } = await import(js("data-manager.js"));
  const saved = DataManager.getDatasetStructure;
  const RealController = globalThis.AbortController;
  const made = [];
  globalThis.AbortController = class extends RealController { constructor() { super(); made.push(this); } };
  DataManager.getDatasetStructure = () => new Promise(() => {});       // the draw stays at its first read
  try {
    const host = { dataset: {}, style: {}, classList: { add() {}, remove() {} }, querySelector: () => null, querySelectorAll: () => [] };
    const caller = new RealController();
    createLargePlot(host, settings(), {}, null, null, caller.signal).catch(() => {});
    const drawn = made[made.length - 1].signal;      // the draw's own signal
    assert.equal(dropStaleLargeDraw(host, settings()), false, "the same settings join the draw in flight");
    assert.equal(drawn.aborted, false);
    assert.equal(dropStaleLargeDraw(host, settings({ x: { type: "obsm", key: "X_pca", column: "0" } })), true, "other settings stop it now");
    assert.equal(drawn.aborted, true);
    assert.equal(drawn.reason.name, "AbortError");
    caller.abort();
  } finally {
    globalThis.AbortController = RealController;
    DataManager.getDatasetStructure = saved;
  }
});

// The draw's join grace (JOIN_GRACE_MS = 300 in large-plot.js). The draw stays at its first read, so its `finally` never
// runs and an aborted entry is still there for the next caller to find.
async function heldDraw(t, body) {
  const { createLargePlot } = await import(js("panels/plot-utilities/large-plot.js"));
  const { DataManager } = await import(js("data-manager.js"));
  const saved = DataManager.getDatasetStructure;
  const RealController = globalThis.AbortController;
  const made = [];
  globalThis.AbortController = class extends RealController { constructor() { super(); made.push(this); } };
  DataManager.getDatasetStructure = () => new Promise(() => {});
  t.mock.timers.enable({ apis: ["setTimeout"] });
  try {
    const host = { dataset: {}, style: {}, classList: { add() {}, remove() {} }, querySelector: () => null, querySelectorAll: () => [] };
    const call = () => {
      const caller = new RealController();
      const promise = createLargePlot(host, settings(), {}, null, null, caller.signal);
      promise.catch(() => {});
      return { caller, promise, leave: () => { caller.abort(); return assert.rejects(promise, { name: "AbortError" }); } };
    };
    await body(call, made);
  } finally {
    t.mock.timers.reset();
    globalThis.AbortController = RealController;
    DataManager.getDatasetStructure = saved;
  }
}

test("a large draw's grace runs from the last caller to leave: an earlier leave does not stop the draw early", (t) =>
  heldDraw(t, async (call, made) => {
    const a = call();
    const drawn = made[0].signal;      // the draw's own signal
    await a.leave();                   // the first leaves: its grace starts
    t.mock.timers.tick(200);
    const b = call();                  // a newer load of the same settings joins ...
    await b.leave();                   // ... and is replaced too
    t.mock.timers.tick(299);           // past the first leave's grace, within the second's
    assert.equal(drawn.aborted, false, "the next load still has its moment to join");
    t.mock.timers.tick(1);
    assert.equal(drawn.aborted, true);
    assert.equal(made.length, 1, "one draw served both");
  }));

test("a large draw that was stopped is not joined: the next load of the same settings draws anew", (t) =>
  heldDraw(t, async (call, made) => {
    await call().leave();
    t.mock.timers.tick(300);
    assert.equal(made[0].signal.aborted, true);
    const next = call();               // the stopped draw has not unwound yet
    assert.equal(made.length, 2, "a new draw, not the stopped one");
    assert.equal(made[1].signal.aborted, false);
    await next.leave();
  }));
