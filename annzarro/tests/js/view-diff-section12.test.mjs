// Design-0100-view-diff.md section 12: a tile with no entry, an axis is never left without a source, a reference to a panel is settled against the panels there are.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { diffViews } from "../../../static/js/utils/view-diff.js";
import "../../../static/js/panels/registrations.js";
import { OPENED_TYPES } from "../../../static/js/panels/schema/opened-form.js";
import { completeAxis, fillFromDataset, settlePlotSource, keyList, positionalColumn } from "../../../static/js/panels/plot-utilities/dataset-fill.js";
import { settleSource } from "../../../static/js/panels/gene-set-utilities/state.js";

const src = (path) => readFileSync(new URL(`../../../static/js/${path}`, import.meta.url), "utf8");
const viewOf = (tiles, panels) => ({ v: 2, layout: { v: 1, hierarchy: tiles.map(id => ({ type: "tile", id })), controlState: {}, panelConfigs: panels } });
const side = (view, extra = {}) => ({ dataset: "a.zarr", view, ...extra });

// ---- 12.1
test("12.1: for every type a tile with no entry reads as the entry {}, row for row", () => {
  for (const type of OPENED_TYPES) {
    const id = `${type}-1`;
    const live = { title: "Mine", hideNaN: true, searchText: "x", genes: ["A"] };
    const absent = diffViews(side(viewOf([id], { [id]: live })), side(viewOf([id], {})));
    const empty = diffViews(side(viewOf([id], { [id]: live })), side(viewOf([id], { [id]: {} })));
    assert.deepEqual(absent.panels, empty.panels, type);
  }
});

// ---- 12.2
const bare = { obs: { columns: ["_index"] }, var: { columns: ["_index"] }, varm: { keys: [], dataframes: {} } };

test("12.2 completeAxis: nothing usable but _index, one column, a matrix listed by key only, a blocked column, a typeless axis, a provider", () => {
  assert.deepEqual(completeAxis("genes", "x", undefined, bare), { type: "var", key: "_index", column: "" });
  assert.deepEqual(completeAxis("genes", "y", {}, bare), { type: "var", key: "_index", column: "" });
  assert.deepEqual(completeAxis("cells", "x", {}, { obs: { columns: ["_index", "only"] } }), { type: "obs", key: "only", column: "" });
  assert.deepEqual(completeAxis("cells", "x", {}, { obsm: { dataframes: { X_a: {} } }, obs: { columns: ["_index"] } }), { type: "obsm", key: "X_a", column: "0" });
  assert.equal(completeAxis("cells", "y", { type: "obsm" }, { obsm: { dataframes: { X_a: {} } } }).column, "1");
  assert.equal(completeAxis("cells", "x", {}, { obs: { columns: ["_index", "text", "num"] } }, new Set(["text"])).key, "num", "a blocked key is passed over");
  assert.deepEqual(completeAxis("cells", "x", { type: "obs" }, { obs: { columns: ["_index", "a"] } }), { type: "obs", key: "a", column: "" }, "a written type with no key");
  const provider = { type: "gene-score", key: "S" };
  assert.equal(completeAxis("cells", "x", provider, bare), provider, "a provider's source is not touched");
  assert.equal(completeAxis("cells", "x", { type: "obs", key: "gone" }, { obs: { columns: ["_index", "a"] } }).key, "gone", "a key the dataset lacks is kept as written");
});

test("12.2 fillFromDataset never returns an x or y without a type when the structure has any key, and does not mutate", () => {
  const settings = Object.freeze({});
  for (const [plotType, structure] of [["cells", bare], ["genes", bare], ["cells", { obs: { columns: ["_index", "a"] } }], ["genes", { var: { columns: ["_index", "a"] } }],
                                       ["cells", { obsm: { dataframes: { X_u: { columns: ["0"] } } } }], ["genes", { varm: { keys: ["X_u"], dataframes: { X_u: { columns: ["0"] } } } }]]) {
    {
      const filled = fillFromDataset(plotType, settings, structure);
      for (const axis of ["x", "y"]) assert.ok(filled[axis] && filled[axis].type && filled[axis].key !== undefined, `${plotType} ${JSON.stringify(structure)} ${axis}`);
    }
  }
});

test("12.2: the panel's axis rows and fillFromDataset share the key and column rules (mutant: a copy in panel-ui-update.js)", () => {
  const update = src("panels/plot-utilities/panel-ui-update.js");
  assert.match(update, /keyList\(type, datasetStructure\)/);
  assert.match(update, /positionalColumn\(axis, /);
  assert.match(update, /firstKey\(keyValues/);
  assert.doesNotMatch(update, /axisIndexMap/);
  assert.match(src("panels/plot-utilities/dataset-fill.js"), /completeAxis\(plotType, axis, now/);
  assert.equal(positionalColumn("y", ["_index", "a", "b"]), "a", "the _index column is skipped");
  assert.equal(keyList("obs", { obs: { columns: Array.from({ length: 12 }, (_, i) => `c${11 - i}`) } })[0], "c0", "more than ten are sorted");
});

test("12.2: an x or y still without a type reads 'chosen when it opens', never unset (the safety rule, with the fill given a structure with no key)", () => {
  const link = (id, config) => side(viewOf([id], { [id]: config }));
  const live = link("gene-plot-1", { x: { type: "var", key: "_index", column: "" }, y: { type: "var", key: "_index", column: "" }, z: null });
  const incoming = link("gene-plot-1", { z: null });
  const empty = diffViews({ ...live, fill: () => ({}) }, incoming);
  assert.deepEqual(empty.panels[0].changes.map(c => c.label).sort(), ["X: chosen when it opens", "Y: chosen when it opens"]);
  const done = diffViews({ ...live, fill: (type, config) => fillFromDataset("genes", config, bare) }, incoming);
  assert.equal(done.panels[0].status, "unchanged", JSON.stringify(done.panels[0].changes));
});

// ---- 12.3: the ten rows of the Gene Set table, then the plots' rule
const t = (id, open = true) => ({ id, open });
test("12.3 settleSource: the ten rows", () => {
  assert.equal(settleSource(undefined, [t("T1"), t("T2")]), "T1", "tiles T1, T2");
  assert.equal(settleSource(undefined, [t("T2"), t("T1")]), "T2", "tile order, not id order");
  assert.equal(settleSource("none", [t("T1")]), "T1", "a written none: the open table");
  assert.equal(settleSource("nothing", [t("T1")]), "T1", "an id nothing has");
  assert.equal(settleSource(undefined, [t("T1"), t("S1")]), "T1", "tables before signatures (the caller orders them)");
  assert.equal(settleSource(undefined, [t("T1", false)]), "T1", "a closed entry");
  assert.equal(settleSource("T2", [t("T1"), t("T2")]), "T2", "a written id that names a source");
  assert.equal(settleSource(undefined, []), "none", "no source at all");
  assert.equal(settleSource(undefined, [t("T9", false), t("T1")]), "T1", "an open table before a closed survivor");
  assert.equal(settleSource(undefined, [t("T9", false)]), "T9", "only the survivor");
  assert.equal(settlePlotSource("T1", ["T1"]), "T1");
  assert.equal(settlePlotSource("nothing", ["T1"]), "none");
  assert.equal(settlePlotSource(undefined, ["T1"]), "none");
});

test("12.3 the page's panels call the shared rules (mutants: gene-set.js or updateTableFilterSelect keeping their own)", () => {
  assert.match(src("panels/gene-set.js"), /settleSource\(_settings\.tableFilter/);
  assert.match(src("panels/plot-utilities/panel-ui-update.js"), /settlePlotSource\(currentValue/);
});

const geneSet = (extra = {}) => ({ title: "H", ...extra });
const card = (liveView, incomingView, before = {}) => diffViews(side(liveView, before), side(incomingView));
const row = (d, id) => (d.panels.find(p => p.id === id) || {}).changes;

test("12.3 pair 13: a Gene Set following T1, incoming omits the key and brings T1: Unchanged", () => {
  const d = card(viewOf(["gene-set-H", "gene-table-T1"], { "gene-set-H": geneSet({ tableFilter: "gene-table-T1" }), "gene-table-T1": {} }),
    viewOf(["gene-set-H", "gene-table-T1"], { "gene-set-H": geneSet(), "gene-table-T1": {} }));
  assert.equal(d.panels.find(p => p.id === "gene-set-H").status, "unchanged", JSON.stringify(row(d, "gene-set-H")));
});

test("12.3 pair 14: the incoming tile order has T2 before T1: Changed, Input table", () => {
  const live = viewOf(["gene-set-H", "gene-table-T1", "gene-table-T2"], { "gene-set-H": geneSet({ tableFilter: "gene-table-T1" }), "gene-table-T1": {}, "gene-table-T2": {} });
  const incoming = viewOf(["gene-set-H", "gene-table-T2", "gene-table-T1"], { "gene-set-H": geneSet(), "gene-table-T1": {}, "gene-table-T2": {} });
  const d = card(live, incoming);
  assert.match(row(d, "gene-set-H").map(c => c.label).join("|"), /Input table/);
});

test("12.3 pair 15: a table the open has just closed is picked when the link brings a Gene Set alone; the order of survivors is needed for several", () => {
  const live = viewOf(["gene-table-T9"], { "gene-table-T9": {} });
  const incoming = viewOf(["gene-set-H"], { "gene-set-H": geneSet() });
  const one = card(live, incoming, { sourceOrder: ["gene-table-T9"] });
  assert.equal(one.panels.find(p => p.id === "gene-set-H").status, "new", "the Gene Set is New: it lists no rows");
  const two = card(viewOf(["gene-table-T8", "gene-table-T9"], { "gene-table-T8": {}, "gene-table-T9": {} }),
    viewOf(["gene-set-H", "gene-set-J"], { "gene-set-H": geneSet(), "gene-set-J": geneSet({ tableFilter: "gene-table-T9" }) }), { sourceOrder: ["gene-table-T8", "gene-table-T9"] });
  assert.equal(two.panels.length >= 3, true);
  // an open Gene Set whose settled source changes is Changed, `Input table: T1 -> T9` (the survivor is the first source, an open table of the link none)
  const open = card(viewOf(["gene-set-H", "gene-table-T1"], { "gene-set-H": geneSet({ tableFilter: "gene-table-T1" }), "gene-table-T1": {} }),
    viewOf(["gene-set-H"], { "gene-set-H": geneSet() }), { sourceOrder: ["gene-table-T1"] });
  assert.equal(open.panels.find(p => p.id === "gene-set-H").status, "unchanged", "T1 survives, closed, and is picked again");
});

test("12.3: a Gene Set that names a source the view does not hold keeps it, though another table is open", () => {
  const live = viewOf(["gene-set-H", "gene-table-T1"], { "gene-set-H": geneSet({ tableFilter: "gene-table-T1" }), "gene-table-T1": {} });
  const incoming = viewOf(["gene-set-H", "gene-table-T1"], { "gene-set-H": geneSet({ tableFilter: "gene-table-nothing" }), "gene-table-T1": {} });
  assert.deepEqual(row(card(live, incoming), "gene-set-H").filter(c => c.label === "Input table").map(c => c.new), ["gene-table-nothing"]);
});

test("12.3 pair 16: a plot that writes a table id nothing has keeps it, draws no cell and says so: Changed", () => {
  const live = viewOf(["cell-plot-P"], { "cell-plot-P": { x: { type: "obsm", key: "X_umap", column: "0" }, y: { type: "obsm", key: "X_umap", column: "1" }, color: { type: "obs", key: "g" }, tableFilter: "none" } });
  const incoming = viewOf(["cell-plot-P"], { "cell-plot-P": { x: { type: "obsm", key: "X_umap", column: "0" }, y: { type: "obsm", key: "X_umap", column: "1" }, color: { type: "obs", key: "g" }, tableFilter: "cell-table-nothing" } });
  const [missing] = card(live, incoming).panels;
  assert.equal(missing.status, "changed");
  assert.deepEqual(missing.changes.filter(c => c.label === "Table filter").map(c => [c.new, c.hides]), [["cell-table-nothing", true]], JSON.stringify(missing.changes));
  assert.equal(card(incoming, incoming).panels[0].status, "unchanged", "the same view again changes nothing");
  // and a table that exists is kept
  const withTable = viewOf(["cell-plot-P", "cell-table-T"], { "cell-plot-P": { x: { type: "obsm", key: "X_umap", column: "0" }, y: { type: "obsm", key: "X_umap", column: "1" }, color: { type: "obs", key: "g" }, tableFilter: "cell-table-T" }, "cell-table-T": {} });
  assert.equal(card(live, withTable).panels.find(p => p.id === "cell-plot-P").status, "changed");
});


// ---- review of 6f03d71c: H1 (the live side is a capture) and M1 (the follow rule reads the settled id)
const fillColour = () => ({ color: { type: "obs", key: "leiden", auto: true } });
const plotView = (config) => side(viewOf(["cell-plot-P"], { "cell-plot-P": config }));
const CAPTURED = { x: { type: "obsm", key: "X_umap", column: "0" }, y: { type: "obsm", key: "X_umap", column: "1" } };

test("H1: a live colour of None is not read as the dataset's clustering colour: opening a link that gets one changes the colour", () => {
  const live = { ...plotView({ ...CAPTURED, color: { type: "none", auto: true } }), fill: fillColour };
  const own = diffViews(live, plotView({ ...CAPTURED, color: { type: "none", auto: true } }));
  assert.match(own.panels[0].changes.map(c => c.label).join("|"), /Color by/, "the page refills a none of its own, so the card says so: " + JSON.stringify(own.panels[0]));
  const chosen = { ...CAPTURED, color: { type: "none" } };
  assert.equal(diffViews({ ...plotView(chosen), fill: fillColour }, plotView(chosen)).panels[0].status, "unchanged", "a none the user chose stays");
  const omitted = diffViews(live, plotView({ ...CAPTURED }));
  assert.equal(omitted.panels[0].status, "changed");
});

test("H1: with the structure not yet known the live colour is still as captured, and the incoming one is 'chosen when it opens'", () => {
  const d = diffViews(plotView({ ...CAPTURED, color: { type: "obs", key: "leiden", auto: true } }), plotView({ ...CAPTURED }));
  assert.equal(d.panels[0].status, "changed", JSON.stringify(d.panels[0]));
  assert.match(d.panels[0].changes.map(c => c.label).join("|"), /Color by/);
});

test("M1: the follow rule reads the settled table id, not the written one", () => {
  const gs = { title: "H" };
  const live = viewOf(["gene-set-H"], { "gene-set-H": { ...gs, tableFilter: "gene-table-T1" }, "gene-table-T1": { searchText: "G1", _closed: true } });
  const incoming = viewOf(["gene-set-H"], { "gene-set-H": gs, "gene-table-T1": { searchText: "", _closed: true } });
  const d = diffViews(side(live), side(incoming));
  const row = d.panels.find(p => p.id === "gene-set-H");
  assert.equal(row.status, "changed", JSON.stringify(row));
  assert.ok(row.changes.some(c => c.key === "follows"), "Follows gene-table-T1, which changes");
});

test("L2: view-diff without its registration fails loudly instead of reading everything as Unchanged", () => {
  assert.match(src("utils/view-diff.js"), /const unregistered = \(\) => \{ throw/);
});

test("L1: the panel and the card pass the same blocked set to fillFromDataset", () => {
  assert.match(src("panels/plot-utilities/panel-ui-make.js"), /fillFromDataset\(plotType, settings, datasetStructure, blockedAxisKeys\(/);
  assert.match(src("app/kept-filter.js"), /blockedAxisKeys\(plotType, structure/);
});
