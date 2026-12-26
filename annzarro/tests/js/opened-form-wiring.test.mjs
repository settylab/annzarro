// What ties the card to the page (design-0100-view-diff.md sections 8 and 11): the panels build themselves through openedForm, the page's fill is one
// function, the session-style functions are pure twins of the stateful ones, and every summary row says which keys it shows.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { OPENED_TYPES, classOf } from "../../../static/js/panels/schema/opened-form.js";
import "../../../static/js/panels/summaries/index.js";
import { summarizeConfig } from "../../../static/js/utils/panel-summary.js";
import { effectiveStyleOf, effectiveStyle, followLookOf, followLook, replaceSessionStyles, viewStyleChange } from "../../../static/js/utils/session-style.js";

const src = (path) => readFileSync(new URL(`../../../static/js/${path}`, import.meta.url), "utf8");

test("every panel's constructor builds its settings through openedForm (a panel that does not would be a second model of the open path)", () => {
  for (const type of OPENED_TYPES) {
    const text = src(`panels/${type}.js`);
    assert.match(text, new RegExp(`openedForm\\('${type}'`), type);
  }
});

test("the page keeps no copy of the fill rule: trySetDefaultAxes and trySetDefaultColor are gone, fillFromDataset is called", () => {
  const make = src("panels/plot-utilities/panel-ui-make.js");
  assert.doesNotMatch(make, /function trySetDefault(Axes|Color)/);
  assert.match(make, /fillFromDataset\(/);
  assert.match(src("app/kept-filter.js"), /fillFromDataset\(/, "the card's fill is the same function");
});

test("the saved-form modules are gone", () => {
  for (const path of ["utils/saved-form.js", "panels/saved-forms.js", "panels/schema/saved-form.js"]) assert.throws(() => src(path), path);
});

test("effectiveStyleOf and followLookOf give what the stateful functions give, from the table they are handed", () => {
  const table = { "cell-plot": { showGrid: false }, "cell-count": { "look.fontSize": 18 } };
  replaceSessionStyles(table);
  assert.deepEqual(effectiveStyleOf(table, "cell-plot", { showGrid: true, bgColor: null }), effectiveStyle("cell-plot", { showGrid: true, bgColor: null }));
  assert.deepEqual(followLookOf(table, { mode: "bar" }, "cell-count"), followLook({ mode: "bar" }, "cell-count"));
  assert.equal(effectiveStyleOf({}, "cell-plot", { showGrid: true }).showGrid, true, "no table: the built-in look");
  replaceSessionStyles({});
});

test("the incoming table (design 11.2): its own styles, else cleared when a plot is on Default, else the page's", () => {
  const withStyles = { sessionStyles: { "cell-plot": { showGrid: false } }, layout: { panelConfigs: {} } };
  assert.deepEqual(viewStyleChange(withStyles).styles, { "cell-plot": { showGrid: false } });
  assert.deepEqual(viewStyleChange({ layout: { panelConfigs: { "cell-plot-1": { styleDefault: true } } } }).styles, {}, "no styles and a plot on Default: cleared");
  assert.equal(viewStyleChange({ layout: { panelConfigs: { "cell-plot-1": {} } } }), null, "no plot on Default: the page's is left alone");
});

const richConfigs = {
  "cell-plot": { x: { type: "obsm", key: "X_umap", column: "0" }, y: { type: "obsm", key: "X_umap", column: "1" }, z: { type: "obsm", key: "X_umap", column: "2" }, color: { type: "obs", key: "g", column: "", hiddenLevels: ["a"] },
    hoverInfo: [{ type: "obs", key: "age" }], tableFilter: "cell-table-1", colorScale: "Viridis", colorReversed: true, colorMin: 0, colorMax: 1, autoPointSize: false, pointSize: 9, autoPointOpacity: false, pointOpacity: 0.4,
    equalAspect: false, lockColorRange: true, hideNonSubset: true, categoryPalette: "tab10", subsettedCells: ["a"] },
  "cell-table": { columns: [{ type: "obs", key: "a", column: "" }], searchBuilderConfig: { criteria: [{ data: "a" }] }, searchText: "x", searchRegex: true, searchSmart: false, searchCaseInsensitive: false },
  "gene-signature": { genes: ["A"], down: ["B"], method: "ucell", input: "raw", clip: 5, detect_above: 1 },
  "gene-set": { tableFilter: "gene-table-1", idColumn: "id", idType: "symbol", autoUpdate: true, sections: { a: { visible: true } } },
  "cell-grouping": { partitionings: [{ source: { type: "obs", key: "g" } }], groupOverrides: [{ key: ["a"], name: "x" }], small: { threshold: 5 }, order: { by: "size" }, visible: { mode: "only", keys: [["a"]] } },
  "cell-gene": { cellAxis: { type: "obs", key: "g", column: "" }, sections: [{ gene: "A" }, { source: { key: "s" }, rows: 3 }], color: { stat: "mean" }, size: { stat: "frac" }, mode: "box", boxes: "gene_cells", scale: "z", view: "3d", swap: true },
  "cell-count": { x: { source: { type: "obs", key: "a" } }, y: { source: { type: "obs", key: "b" } }, split: { source: { type: "obs", key: "c" } }, color: { source: { type: "obs", key: "d" } }, measure: { stat: "mean", source: { type: "obs", key: "e" } }, mode: "heatmap" }
};

test("every inputs and settings row of the summaries says which keys of the configuration it shows", () => {
  const offenders = [];
  for (const [type, config] of Object.entries(richConfigs)) {
    const s = summarizeConfig(type, config, { titleOf: () => null });
    for (const row of [...s.inputs, ...s.settings]) if (!Array.isArray(row.keys) || !row.keys.length) offenders.push(`${type}: ${row.label}`);
  }
  assert.deepEqual(offenders, []);
});

test("a key a row names is a declared key of the type, or one of the few the summary reads that no descriptor declares", () => {
  const UNDECLARED = new Set(["drawMode", "flipX", "flipY", "flipZ", "box", "subsettedGenes"]);
  const bad = [];
  for (const [type, config] of Object.entries(richConfigs)) {
    const s = summarizeConfig(type, config, { titleOf: () => null });
    for (const row of [...s.inputs, ...s.settings]) for (const k of row.keys || []) if (classOf(type, k) === "K12" && !UNDECLARED.has(k)) bad.push(`${type}.${k}`);
  }
  assert.deepEqual(bad, []);
});
