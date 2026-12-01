// When a Cell Plot uses the large-plot mode (static/js/panels/plot-utilities/
// large-plot.js) and what it tells the user. The mode turns 3D, table filters and extra hover
// columns off, so it must only start where the regular path cannot draw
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
  assert.match(largePlotReason(settings({ z: { type: "obsm", key: "X_umap", column: "2" } }), n), /^3D/);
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
  const text = "This plot shows 95.6M cells, more than the 1M that table filters, 3D and extra hover columns "
    + "can handle. Make a subset of up to 1M cells to use them.";
  assert.equal(tag.title, text);
  assert.equal(tag.pop.text, text);
  assert.deepEqual(tag.pop.actions, [["subset-regular", "Subset to \u22641M for table filters"]]);
});

// --- the panel's controls above and below the threshold ------------------
const { updateLargePlotControls, largePlotTooltip } = await import(js("panels/plot-utilities/large-plot-controls.js"));

/** A control: just what updateLargePlotControls touches. */
function el(desc) {
  const attrs = {};
  if (desc.title) attrs.title = desc.title;
  const classes = new Set(desc.classes || []);
  return { ...desc, disabled: !!desc.disabled, dataset: {},
    classList: { contains: c => classes.has(c), add: c => classes.add(c), remove: c => classes.delete(c) },
    getAttribute: k => (k in attrs ? attrs[k] : null), setAttribute: (k, v) => { attrs[k] = v; },
    removeAttribute: k => { delete attrs[k]; } };
}
function panel() {
  const types = ["obs", "obsm", "obsp", "layer"];
  const select = (axis, extra = []) => el({ tag: "select", cls: "axis-type-select", axis,
    options: [...extra, ...types].map(v => el({ value: v })) });
  const items = [select("x"), select("y"), select("z"), select("color", ["none"]),
    el({ tag: "select", cls: "hover-columns-select", title: "Columns listed in the hover label" }),
    el({ tag: "select", cls: "table-filter-select" }),
    el({ tag: "button", id: "z-axis-toggle-7" }),
    el({ tag: "button", id: "highlight-focused-cell-7", classes: ["btn", "active", "btn-primary"] })];
  const match = (e, sel) => {
    const m = sel.trim().match(/^(\w+)(?:\.([\w-]+))?(?:\[data-axis="(\w+)"\])?(?:\[id\^="([\w-]+)"\])?$/);
    return m && e.tag === m[1] && (!m[2] || e.cls === m[2]) && (!m[3] || e.axis === m[3])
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
  assert.equal(p.items.find(e => e.axis === "z").disabled, true);
  assert.equal(p.items.find(e => e.id === "z-axis-toggle-7").disabled, true);
  // 3D can be turned off (a stored view may open a large plot with 3D set), never on
  const toggle = p.items.find(e => e.id === "z-axis-toggle-7");
  toggle.classList.add("active");
  updateLargePlotControls(p, true, 1000000);
  assert.equal(toggle.disabled, false, "3D is set: the toggle turns it off");
  toggle.classList.remove("active");
  updateLargePlotControls(p, true, 1000000);
  assert.equal(toggle.disabled, true, "3D is off: the toggle cannot turn it on");
  assert.equal(toggle.getAttribute("title"), tip);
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
  // an obsp row is a color of a large plot, not an axis
  assert.equal(largePlotRefusal(settings({ color: { type: "obsp", key: "d", column: "c1" } }), 95624334), null);
  assert.equal(largePlotRefusal(settings({ y: { type: "obsp", key: "d", column: "c1" } }), 95624334), null);
  assert.equal(largePlotRefusal(settings({ y: { type: "varp", key: "d", column: "c1" } }), 95624334),
    "A y axis from varp is not available for 95.6M points: turn on a subset, or choose an embedding (obsm), an obs column or a gene");
  // a table filter is ignored in this mode, not refused
  assert.equal(largePlotRefusal(settings({ tableFilter: "cell-table-1" }), 95624334), null);
  assert.equal(largePlotRefusal(settings({ z: { type: "obsm", key: "X_umap", column: "2" } }), 6e6),
    "3D is not available for 6M points: turn on a subset, or turn 3D off");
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
