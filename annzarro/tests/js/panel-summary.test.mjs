import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { summarizeConfig, summaryOf, NOT_READABLE } from "../../../static/js/utils/panel-summary.js";
import "../../../static/js/panels/summaries/index.js";
import { panelDetails } from "../../../static/js/ui/panel-entry.js";

const umap = (c) => ({ type: "obsm", key: "X_umap", column: String(c) });
const titles = { "gene-signature-S": "T cell score", "cell-table-A": "Table 1" };
const ctx = { titleOf: (id) => titles[id] || null };
const sum = (type, config) => summarizeConfig(type, config, ctx);
const row = (list, label) => (list.find(r => r.label === label) || {}).value;

test("Cell Plot: the short line names the embedding and the color; a default configuration changes nothing", () => {
  const s = sum("cell-plot", { x: umap(0), y: umap(1), z: null, color: { type: "obs", key: "cell_type", column: "" },
    autoPointSize: true, autoPointOpacity: true, colorScale: "Portland", colorReversed: false, showGrid: true,
    equalAspect: true, flipX: false, flipY: false, hoverInfo: [{ type: "obs", key: "_index" }], tableFilter: "none" });
  assert.equal(s.short, "X_umap · color cell_type");
  assert.deepEqual(s.settings, []);
  assert.equal(row(s.inputs, "X"), "X_umap");
  assert.equal(row(s.inputs, "Color by"), "cell_type");
});

test("Cell Plot: Equal aspect is said only against the page's own expectation: on for one embedding, off elsewhere (design 0100-view-diff 7)", () => {
  // Deliberate change (design 7): the row appeared for every explicit true, which the chooser writes for every embedding plot. The expectation is on when
  // x and y are obsm references of one key, else off.
  const base = { x: umap(0), y: umap(1), z: null, color: { type: "obs", key: "cell_type", column: "" } };
  assert.deepEqual(sum("cell-plot", base).settings, [], "absent says nothing");
  assert.deepEqual(sum("cell-plot", { ...base, equalAspect: true }).settings, [], "on is what an embedding expects");
  assert.equal(row(sum("cell-plot", { ...base, equalAspect: false }).settings, "Equal aspect"), "off");
  const columns = { x: { type: "obs", key: "a", column: "" }, y: { type: "obs", key: "b", column: "" }, z: null };
  assert.deepEqual(sum("cell-plot", { ...columns, equalAspect: false }).settings, [], "off is what two columns expect");
  assert.equal(row(sum("cell-plot", { ...columns, equalAspect: true }).settings, "Equal aspect"), "on");
});

test("Cell Plot: 3D, a score color named by its panel's title, changed settings, hidden levels", () => {
  const s = sum("cell-plot", { x: umap(0), y: umap(1), z: umap(2), color: { type: "gene-score", key: "gene-signature-S", hiddenLevels: ["a", "b"] },
    colorScale: "Viridis", autoPointSize: false, pointSize: 9, colorMin: 0, colorMax: null, flipY: true, tableFilter: "cell-table-A",
    hoverInfo: [{ type: "obs", key: "_index" }, { type: "obs", key: "age" }] });
  assert.equal(s.short, "X_umap 3D · color T cell score");
  assert.equal(row(s.inputs, "Color by"), "T cell score (2 hidden)");
  assert.equal(row(s.inputs, "Table filter"), "Table 1");
  assert.equal(row(s.inputs, "Hover columns"), "age");
  assert.equal(row(s.settings, "Color map"), "Viridis");
  assert.equal(row(s.settings, "Point size"), "9");
  assert.equal(row(s.settings, "Color range"), "0 to auto");
  assert.equal(row(s.settings, "Flip Y"), "yes");
});

test("Gene Signature: counts, and the method only when it is not the default", () => {
  assert.equal(sum("gene-signature", { genes: new Array(42).fill("G"), down: [], input: "X", method: "zscore_mean", clip: 10, detect_above: 0 }).short, "42 genes");
  const two = sum("gene-signature", { genes: new Array(30).fill("G"), down: new Array(12).fill("H"), method: "mean", input: "counts" });
  assert.equal(two.short, "30 up · 12 down");
  assert.equal(row(two.settings, "Score method"), "mean");
  assert.equal(row(two.settings, "Layer"), "counts");
  assert.equal(sum("gene-signature", { genes: ["A"] }).short, "1 gene");
});

test("Cell Grouping: the factors, at most three then +N, and what is saved for groups", () => {
  const f = (k) => ({ source: { type: "obs", key: k } });
  assert.equal(sum("cell-grouping", { partitionings: [f("cell_type"), f("age")] }).short, "cell_type × age");
  assert.equal(sum("cell-grouping", { partitionings: ["a", "b", "c", "d", "e"].map(f) }).short, "a × b × c +2");
  assert.equal(sum("cell-grouping", { partitionings: [] }).short, "no factors");
  const s = sum("cell-grouping", { partitionings: [f("a")], groupOverrides: [{ name: "x" }, { name: "y", off: true }], small: { threshold: 20, mode: "collected" } });
  assert.equal(row(s.settings, "Groups"), "2 custom");
  // which groups are shown: an old set's `off: true` entries and the 0.8.3 `visible` field are both read as saved
  assert.equal(row(s.settings, "Shown"), "all but 1");
  const shown = sum("cell-grouping", { partitionings: [f("a")], visible: { mode: "only", keys: [["c:A"], ["c:B"]] } });
  assert.equal(row(shown.settings, "Shown"), "only 2");
  assert.equal(row(sum("cell-grouping", { partitionings: [f("a")], visible: { mode: "except", keys: [["c:A"]] }, groupOverrides: [{ name: "A", key: ["c:A"], off: true }] }).settings, "Shown"), "all but 1", "one group named twice is one");
  assert.equal(row(s.settings, "Small groups"), "under 20 cells collected");
  assert.equal(row(s.inputs, "Factor 1"), "a");
});

test("Tables, Gene Set, Cell-Gene and Cell Count read their fields", () => {
  const table = sum("cell-table", { columns: [{ type: "obs", key: "a", column: "" }, { type: "obs", key: "b", column: "" }], searchText: "T cell",
    searchBuilderConfig: { criteria: [{}, {}] } });
  assert.equal(table.short, "2 columns · 2 filters · search");
  assert.equal(row(table.settings, "Search"), '"T cell"');
  assert.equal(sum("gene-table", { columns: [] }).short, "0 columns");
  assert.equal(sum("gene-set", { tableFilter: "cell-table-A" }).short, "from Table 1");
  const cg = sum("cell-gene", { mode: "dots", cellAxis: { type: "obs", key: "cell_type" }, sections: [{ source: "gene-signature-S", rows: "set" }, {}] });
  assert.equal(cg.short, "Dots · 2 sections · by cell_type");
  assert.equal(row(cg.inputs, "Section 1"), "T cell score (set)");
  assert.equal(sum("cell-count", { mode: "bar", x: { source: { type: "obs", key: "sample" } }, split: { source: { type: "obs", key: "cell_type" } } }).short, "Bar · sample split by cell_type");
});

test("a configuration a summarizer does not understand is skipped, and one that breaks it does not throw", () => {
  const odd = sum("cell-plot", { x: 5, y: "text", color: [], unknownFutureField: { a: 1 }, hoverInfo: "nope" });
  assert.equal(typeof odd.short, "string");
  for (const bad of [null, undefined, 3, "x", []]) {
    for (const type of ["cell-plot", "gene-plot", "cell-table", "gene-table", "gene-signature", "gene-set", "cell-grouping", "cell-gene", "cell-count"]) {
      assert.doesNotThrow(() => summarizeConfig(type, bad, ctx));
    }
  }
  const thrown = summarizeConfig("cell-plot", { get x() { throw new Error("boom"); } }, ctx);
  assert.equal(thrown.note, NOT_READABLE);
  const unknown = summarizeConfig("brand-new-type", {}, ctx);
  assert.equal(unknown.note, "No summary for this panel type.");
});

test("summaryOf adds the facts every panel has", () => {
  const s = summaryOf({ id: "p", type: "cell-plot", title: "T", config: {}, open: false, from: { set: "S" }, uses: ["U"], usedBy: ["V"] }, ctx);
  assert.deepEqual([s.title, s.open, s.from.set, s.uses, s.usedBy], ["T", false, "S", ["U"], ["V"]]);
});

test("no summarizer imports the data manager or calls fetch", () => {
  const dir = new URL("../../../static/js/panels/summaries/", import.meta.url);
  const files = readdirSync(dir).filter(f => f.endsWith(".js"));
  assert.ok(files.length >= 9);
  for (const f of [...files.map(f => new URL(f, dir)), new URL("../../../static/js/utils/panel-summary.js", import.meta.url)]) {
    const code = readFileSync(f, "utf8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
    assert.doesNotMatch(code, /data-manager|DataManager|\bfetch\s*\(|XMLHttpRequest|\bimport\s*\(/, f.pathname);
    for (const m of code.matchAll(/from\s+['"]([^'"]+)['"]/g)) assert.match(m[1], /^\.\/|^\.\.\/\.\.\/utils\/panel-summary\.js$/, `${f.pathname} imports ${m[1]}`);
  }
});

test("panelDetails is exported for the opener (the DOM is covered in the browser)", () => {
  assert.equal(typeof panelDetails, "function");
});
