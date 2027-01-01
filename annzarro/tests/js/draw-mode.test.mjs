// A panel can be drawn as a normal plot above the large-plot threshold (design-next/large-3d-083-amendment-2.md): the one decision
// (drawPathFor), the stored key, its field in Plot options and its help in four states, and the four strip tags.
//
// Run: `node --test annzarro/tests/js/draw-mode.test.mjs`
import assert from "node:assert/strict";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const js = p => pathToFileURL(path.resolve(__dirname, "../../../static/js", p)).href;
const { normalMax, drawPathFor, largeFilterTag } = await import(js("panels/plot-utilities/large-plot-controls.js"));
const { largePlotTag, normalPlotTag } = await import(js("panels/plot-utilities/large-plot.js"));
const { drawModeHelp, AESTHETICS_KINDS } = await import(js("panels/plot-utilities/aesthetics-kinds.js"));
const { fieldsOf } = await import(js("panels/plot-utilities/options-schema.js"));
const { normalizePlotOptions } = await import(js("panels/plot-utilities/plot-options.js"));

const D = { LARGE_PLOT_POINTS: 1e6, NORMAL_PLOT_MAX_POINTS: 5e6 };

test("normalMax: 5M by default, never below the threshold, 0 gives the threshold", () => {
  assert.equal(normalMax({ LARGE_PLOT_POINTS: 1e6 }), 5e6);
  assert.equal(normalMax(D), 5e6);
  assert.equal(normalMax({ ...D, NORMAL_PLOT_MAX_POINTS: 0 }), 1e6);
  assert.equal(normalMax({ ...D, NORMAL_PLOT_MAX_POINTS: 200 }), 1e6, "never below the large-plot threshold");
});

test("drawPathFor: the five cases of the one decision", () => {
  assert.deepEqual(drawPathFor(D, { drawMode: "normal" }, 1e6), { large: false, held: null }, "at or below the threshold: regular");
  assert.deepEqual(drawPathFor(D, { drawMode: "auto" }, 3e6), { large: true, held: null }, "auto above it: large");
  assert.deepEqual(drawPathFor(D, { drawMode: "normal" }, 3e6), { large: false, held: null }, "normal within the ceiling");
  assert.deepEqual(drawPathFor(D, { drawMode: "normal" }, 5e6 + 1), { large: true, held: "ceiling" }, "normal above it: large, and says why");
  assert.deepEqual(drawPathFor(D, { drawMode: "forced" }, 3e6), { large: true, held: null }, "an unknown value is auto");
  assert.deepEqual(drawPathFor(D, null, 3e6), { large: true, held: null });
  assert.deepEqual(drawPathFor({ ...D, NORMAL_PLOT_MAX_POINTS: 0 }, { drawMode: "normal" }, 3e6), { large: true, held: null }, "the choice off: plainly large");
});

test("the stored key reads as auto unless it is normal, where a panel has it", () => {
  const s = { drawMode: "normal" }; normalizePlotOptions(s); assert.equal(s.drawMode, "normal");
  const t = { drawMode: "large" }; normalizePlotOptions(t); assert.equal(t.drawMode, "auto");
  const g = {}; normalizePlotOptions(g); assert.ok(!("drawMode" in g), "a Gene Plot has none");
});

test("the Drawing mode field: the Cell Plot's, a view (never copied, never part of a look), with its choices", () => {
  const f = fieldsOf("cell-plot").find(x => x.id === "drawMode");
  assert.ok(f && AESTHETICS_KINDS.includes("cell-plot"));
  assert.equal(f.section, "panel:points"); assert.equal(f.copy, false); assert.equal(f.look, false); assert.equal(f.dflt, "auto");
  assert.deepEqual(f.choices.map(c => c[0]), ["auto", "normal"]);
  assert.equal(f.when({}, "cell-plot", { normalMax: 5e6, largeAbove: 1e6 }), true);
  assert.equal(f.when({}, "gene-plot", { normalMax: 5e6, largeAbove: 1e6 }), false);
  assert.equal(f.when({}, "cell-plot", { normalMax: 1e6, largeAbove: 1e6 }), false, "hidden when the server turned it off");
});

test("the help under Drawing mode in its four states", () => {
  const base = "Above 1M cells a plot is drawn in large-plot mode: no extra hover columns, no categorical axes, no stepping through overlapping points. "
    + "Normal plot brings these back up to 5M cells and takes more memory and time. Table filters stay off above 1M cells.";
  const env = { largeAbove: 1e6, normalMax: 5e6 };
  assert.equal(drawModeHelp({}, { ...env, cells: 800000 }), `${base} This plot has 800,000 cells and is a normal plot either way.`);
  assert.equal(drawModeHelp({}, { ...env, cells: 3e6 }), base);
  assert.equal(drawModeHelp({}, { ...env, cells: 7e6, held: "ceiling" }), `${base} This plot has 7M cells and is drawn in large-plot mode.`);
  assert.equal(drawModeHelp({}, { ...env, cells: 3e6, held: "memory" }), `${base} A normal plot does not fit in memory now: drawn in large-plot mode.`);
});

test("the four tags: normal, large with the choice offered, held by the ceiling, held by memory", () => {
  const tag = normalPlotTag(3e6);
  assert.equal(tag.text, "Normal plot");
  assert.equal(tag.pop.text, "This plot draws 3M cells as a normal plot, as set in Plot options. It takes more memory and time than large-plot mode. Table filters are not applied above 1M cells.");
  assert.deepEqual(tag.pop.actions.map(a => a[0]), ["draw-large", "subset-regular"]);
  const large = largePlotTag(3e6, {}, { defaults: D });
  assert.equal(large.text, "Large plot");
  assert.deepEqual(large.pop.actions.map(a => a[0]), ["draw-normal", "subset-regular"], "the choice is offered where it can be honoured");
  assert.deepEqual(largePlotTag(7e6, {}, { defaults: D }).pop.actions.map(a => a[0]), ["subset-regular"], "above the ceiling it is not");
  const ceiling = largePlotTag(7e6, { drawMode: "normal" }, { held: "ceiling", defaults: D });
  assert.equal(ceiling.text, "Large plot (normal up to 5M)");
  assert.ok(ceiling.pop.text.startsWith("Normal plots are drawn up to 5M cells, and this plot has 7M: it is drawn in large-plot mode. The choice is kept and applies again at or below 5M cells."));
  const memory = largePlotTag(3e6, { drawMode: "normal" }, { held: "memory", why: "needs ~12 GB; 4 GB free with 2 plots open", defaults: D });
  assert.equal(memory.text, "Large plot (normal does not fit)");
  assert.equal(memory.severity, "warning");
  assert.ok(memory.pop.text.startsWith("Drawn in large-plot mode: as a normal plot it needs ~12 GB; 4 GB free with 2 plots open."));
  assert.deepEqual(memory.pop.actions.map(a => a[0]), ["try-normal", "subset-regular"]);
  const off = largePlotTag(3e6, {}, { defaults: { ...D, NORMAL_PLOT_MAX_POINTS: 0 } });
  assert.deepEqual(off.pop.actions.map(a => a[0]), ["subset-regular"], "with the choice off no action is added");
});

test("the tag of a filter that is not applied: a refused file gives the same reason, and the way out is in it", () => {
  const tag = largeFilterTag(1e6 + 1, D);
  assert.equal(tag.text, "Table filter not applied: large plot");
  assert.ok(tag.title.startsWith(tag.text) && tag.title === tag.pop.text);
  assert.deepEqual(tag.pop.actions.map(a => a[0]), ["table-filter-off", "subset-regular"]);
});
