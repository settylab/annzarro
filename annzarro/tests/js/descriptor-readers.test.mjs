// Each page reader that takes a fact from the panel descriptors follows the descriptor: change the descriptor, and the reader answers
// differently. A reader that kept a list of its own would not (design-0100-one-source.md section 4, lane B).
// The descriptors are mutated in place and put back by `with`, which also runs the check when it throws.
import { test } from "node:test";
import assert from "node:assert/strict";
import { diffViews, registerOpenedForm } from "../../../static/js/utils/view-diff.js";
import { comparable, viewJson } from "../../../static/js/utils/url-history.js";
import "../../../static/js/panels/registrations.js";
import { keysWith, focusKeys, DESCRIPTORS, TYPES, PLOT_TYPES as INDEX_PLOTS, tableSourceTypes, fillKindOf } from "../../../static/js/panels/schema/index.js";
import { classOf, defaultTitle, openedForm } from "../../../static/js/panels/schema/opened-form.js";
import { kindLabel } from "../../../static/js/agents/panel-kinds.js";
import { plotTileMin, PLOT_TILE_MIN } from "../../../static/js/agents/draw-plan.js";
import { createPageGuard } from "../../../static/js/agents/draw-guard.js";
import { PLOT_TYPES } from "../../../static/js/utils/stage-plan.js";

/** Replace `target[name]` for the length of `fn`. */
function with_(target, name, value, fn) {
  const had = Object.hasOwn(target, name), old = target[name];
  target[name] = value;
  try { return fn(); } finally { if (had) target[name] = old; else delete target[name]; }
}
const cellPlot = DESCRIPTORS["cell-plot"];
const spec = (type, key) => DESCRIPTORS[type].keys[key];

test("classOf follows `zoom`, `followsSwitch`, `filledAtOpen` and `spellings` of the key's spec", () => {
  assert.equal(classOf("cell-plot", "viewport2D"), "K9");
  with_(cellPlot.keys, "viewport2D", { ...spec("cell-plot", "viewport2D"), zoom: undefined, transient: false }, () => assert.equal(classOf("cell-plot", "viewport2D"), "K1"));
  assert.equal(classOf("cell-plot", "pointSize"), "K3");
  with_(cellPlot.keys, "pointSize", { ...spec("cell-plot", "pointSize"), followsSwitch: undefined }, () => assert.equal(classOf("cell-plot", "pointSize"), "K2", "a size with no switch is a setting whose default the site gives"));
  assert.equal(classOf("cell-plot", "x"), "K4");
  with_(cellPlot.keys, "x", { ...spec("cell-plot", "x"), filledAtOpen: undefined }, () => assert.equal(classOf("cell-plot", "x"), "K5"));
  assert.equal(classOf("cell-plot", "colorMin"), "K6");
  with_(cellPlot.keys, "colorMin", { ...spec("cell-plot", "colorMin"), spellings: undefined }, () => assert.equal(classOf("cell-plot", "colorMin"), "K1"));
  // a key the descriptor lacks is K12 whatever its name
  with_(cellPlot.keys, "hideNaN", undefined, () => { delete cellPlot.keys.hideNaN; assert.equal(classOf("cell-plot", "hideNaN"), "K12"); });
});

test("a zoom is the keys that say `zoom`: the step comparison and the address text drop them", () => {
  assert.equal(comparable({ viewport2D: { xrange: [0, 1] }, hideNaN: true }).viewport2D, undefined);
  // the key is a zoom wherever a descriptor says so: take it from every type that has it
  const owners = TYPES.filter((t) => spec(t, "viewport2D"));
  assert.ok(owners.length >= 3);
  const run = (i) => i === owners.length ? (() => {
    assert.deepEqual(comparable({ viewport2D: { xrange: [0, 1] } }).viewport2D, { xrange: [0, 1] }, "no longer a zoom: kept");
    assert.ok(viewJson({ a: { viewport2D: null } }).includes("viewport2D"), "no longer a zoom: a null stays in the text");
  })() : with_(DESCRIPTORS[owners[i]].keys, "viewport2D", { ...spec(owners[i], "viewport2D"), zoom: undefined }, () => run(i + 1));
  run(0);
});

test("a size that follows its switch is the keys that say `followsSwitch`", () => {
  assert.equal(comparable({ pointSize: 9, autoPointSize: true }).pointSize, undefined, "the switch is on: the size is the page's own");
  assert.equal(comparable({ pointSize: 9, autoPointSize: false }).pointSize, 9);
  assert.equal(comparable({ pointSize: 9 }).pointSize, 9, "no switch: a size that is set is the user's, as point-style.js reads it");
  with_(cellPlot.keys, "pointSize", { ...spec("cell-plot", "pointSize"), followsSwitch: undefined }, () => {
    with_(DESCRIPTORS["gene-plot"].keys, "pointSize", { ...spec("gene-plot", "pointSize"), followsSwitch: undefined }, () => assert.equal(comparable({ pointSize: 9, autoPointSize: true }).pointSize, 9));
  });
});

test("the default title of a type is its descriptor's", () => {
  for (const t of TYPES) assert.equal(defaultTitle(t), DESCRIPTORS[t].defaultTitle, t);
  with_(cellPlot, "defaultTitle", "Scatter", () => assert.equal(defaultTitle("cell-plot"), "Scatter"));
});

test("the kind name of the Agents panel is the descriptor's label", () => {
  for (const t of TYPES) assert.equal(kindLabel(t), DESCRIPTORS[t].label, t);
  with_(cellPlot, "label", "Scatter", () => assert.equal(kindLabel("cell-plot"), "Scatter"));
  assert.equal(kindLabel("mystery"), "Panel");
});

test("the least plot-tile height is the descriptor's `tileMinHeight`; a plot with none takes the tallest measured", () => {
  assert.deepEqual({ ...PLOT_TILE_MIN }, { "cell-plot": 337, "cell-count": 300, "cell-gene": 306 });
  with_(cellPlot, "tileMinHeight", 400, () => assert.equal(plotTileMin("cell-plot-x"), 400));
  assert.equal(plotTileMin("gene-plot-x"), 337);
  assert.equal(plotTileMin("mystery-x"), 337);
});

test("a plot is costed large by the drawing lane only when its type says `largeMode`", async () => {
  const guard = createPageGuard({ takeTurn: async (p) => p, releaseTurn: () => {}, drawCheck: (p) => { seen.push(p); return { verdict: "ok" }; }, largeAbove: () => 10 });
  const seen = [];
  await guard.admit("cell-plot-a", 100);
  assert.equal(seen.pop().large, true);
  await guard.admit("gene-plot-a", 100);
  assert.equal(seen.pop().large, false);
  await with_(cellPlot, "largeMode", false, async () => { await guard.admit("cell-plot-a", 100); assert.equal(seen.pop().large, false); });
});

test("the card's words for a chosen key are the key's label", () => {
  const chooser = { x: { type: "obsm", key: "X_umap", column: "0" }, y: { type: "obsm", key: "X_umap", column: "1" }, z: null };
  const run = () => diffViews({ dataset: "a.zarr", view: { v: 2, layout: { v: 1, hierarchy: [{ type: "tile", id: "cell-plot-1" }], controlState: {}, panelConfigs: { "cell-plot-1": chooser } } } },
    { dataset: "a.zarr", view: { v: 2, layout: { v: 1, hierarchy: [{ type: "tile", id: "cell-plot-1" }], controlState: {}, panelConfigs: { "cell-plot-1": { z: null } } } } }).panels[0].changes.map((c) => c.label);
  assert.ok(run().includes("X: chosen when it opens"), run().join("|"));
  with_(cellPlot.keys, "x", { ...spec("cell-plot", "x"), label: "Horizontal" }, () => assert.ok(run().includes("Horizontal: chosen when it opens"), run().join("|")));
});

test("the card's words for the focus and the cells shown are the view grammar's labels", () => {
  const side = (constants, subset) => ({ dataset: "a.zarr", view: { v: 2, constants, subset, layout: { v: 1, hierarchy: [], controlState: {}, panelConfigs: {} } } });
  const d = diffViews(side({ focusedGene: "A" }), side({ focusedGene: "B" }, { n: 5 }));
  assert.deepEqual(d.view.map((r) => r.label), ["Focused gene", "Cells shown"]);
  assert.deepEqual(focusKeys(), ["focusedGene", "focusedCell", "taxonomyId"], "the focus rows are the constants an author writes, none hand-listed in the card");
  const species = diffViews(side({ taxonomyId: "9606" }), side({ taxonomyId: "10090" }));
  assert.deepEqual(species.view.map((r) => r.label), ["Species"]);
});

test("the panel types a table filter may name, and the plots, are read from the registry and the descriptors", () => {
  assert.deepEqual([...tableSourceTypes()].sort(), ["cell-table", "gene-signature", "gene-table"]);
  assert.deepEqual([...PLOT_TYPES].sort(), [...INDEX_PLOTS].sort());
  assert.deepEqual([...PLOT_TYPES].sort(), ["cell-count", "cell-gene", "cell-plot", "gene-plot"]);
  assert.equal(fillKindOf("cell-plot"), "cells");
  assert.equal(fillKindOf("gene-plot"), "genes");
  assert.equal(fillKindOf("cell-count"), null);
});

test("the opened form of a type reads its descriptor: a type the index lacks has none", () => {
  assert.equal(openedForm("mystery", {}), null);
});

test("Equal aspect is filled at open for a Cell Plot only: the descriptor says so and the opened form reads it", () => {
  assert.deepEqual(keysWith("gene-plot", "filledAtOpen"), ["x", "y", "z", "color"]);
  assert.deepEqual(keysWith("cell-plot", "filledAtOpen"), ["x", "y", "z", "color", "equalAspect"]);
  assert.equal(classOf("gene-plot", "equalAspect"), "K1", "a setting with a default, as the page fills nothing for it");
  const card = () => openedForm("cell-plot", { z: null }, { card: true }).equalAspect;
  assert.deepEqual(card(), { chosenWhenItOpens: true });
  with_(cellPlot.keys, "equalAspect", { ...spec("cell-plot", "equalAspect"), filledAtOpen: undefined }, () => assert.equal(card(), undefined, "the gate is the attribute"));
});

test("the tables a plot's filter settles against are the types its `tableFilter` names", () => {
  const sources = [{ id: "gene-table-1", type: "gene-table", open: true }];
  const settled = () => openedForm("cell-plot", { tableFilter: "gene-table-1" }, { sources }).tableFilter;
  assert.equal(settled(), "none", "a Cell Plot does not follow a gene table");
  with_(cellPlot.keys, "tableFilter", { ...spec("cell-plot", "tableFilter"), panelTypes: ["cell-table", "gene-table"] }, () => assert.equal(settled(), "gene-table-1"));
  // a type with no table filter settles nothing: its form is what it would be without the sources
  assert.deepEqual(openedForm("cell-grouping", {}, { sources }), openedForm("cell-grouping", {}, {}));
  assert.ok(!("tableFilter" in openedForm("cell-grouping", {}, { sources })));
});

// ---- the card after the class change of a Gene Plot's Equal aspect (K4 to K1)
const plotView = (type, config) => ({ dataset: "a.zarr", view: { v: 2, layout: { v: 1, hierarchy: [{ type: "tile", id: `${type}-1` }], controlState: {}, panelConfigs: { [`${type}-1`]: config } } } });
const rowsOf = (type, live, incoming) => diffViews(plotView(type, live), plotView(type, incoming)).panels[0].changes.map((c) => c.label);

test("a Gene Plot that omits Equal aspect and one that writes false are the same plot: the card shows no row (it used to show a spurious one)", () => {
  const axes = { x: { type: "var", key: "a" }, y: { type: "var", key: "b" }, z: null, color: { type: "var", key: "c" } };
  assert.deepEqual(rowsOf("gene-plot", axes, { ...axes, equalAspect: false }), []);
  assert.deepEqual(rowsOf("gene-plot", { ...axes, equalAspect: false }, axes), []);
  assert.deepEqual(rowsOf("gene-plot", axes, { ...axes, equalAspect: true }), ["Equal aspect"], "true is a change");
});

test("a Cell Plot's Equal aspect keeps its class: omitted against false is still a difference the card names", () => {
  const axes = { x: { type: "obs", key: "a" }, y: { type: "obs", key: "b" }, z: null, color: { type: "obs", key: "c" } };
  assert.equal(classOf("cell-plot", "equalAspect"), "K4");
  assert.deepEqual(rowsOf("cell-plot", axes, { ...axes, equalAspect: false }), ["Other settings: equalAspect"]);
});

// ---- the gates that read an attribute: reverting one to a type name fails here
test("the fill of the opened form runs for every type that has a `filledAtOpen` key, not for two named types", () => {
  const extra = { kind: "boolean", doc: "x", filledAtOpen: true };
  const card = () => openedForm("cell-count", {}, { card: true }).equalAspect;
  assert.equal(card(), undefined, "a type with no such key is not filled");
  with_(DESCRIPTORS["cell-count"].keys, "equalAspect", extra, () => assert.deepEqual(card(), { chosenWhenItOpens: true }));
});

test("a plot taken from obs is `chosen when it opens` on a cells row only where its type says `largeMode`", () => {
  const fill = () => ({ x: { type: "obs", key: "a" }, y: { type: "obs", key: "b" } });
  const form = (type) => openedForm(type, {}, { card: true, cellsRow: true, fill });
  const isChosen = (v) => v && v.chosenWhenItOpens === true;
  assert.ok(isChosen(form("cell-plot").x), "a Cell Plot has a large-plot mode");
  assert.ok(!isChosen(form("gene-plot").x), "a Gene Plot has none");
  with_(DESCRIPTORS["gene-plot"], "largeMode", true, () => assert.ok(isChosen(form("gene-plot").x), "the attribute decides"));
  with_(cellPlot, "largeMode", false, () => assert.ok(!isChosen(form("cell-plot").x), "the attribute decides, not the type name"));
});

test("a constant added to the view grammar reaches the card with its label; a transient one gives no row", async () => {
  const { documentGrammar } = await import("../../../static/js/panels/schema/document.js");
  const index = await import("../../../static/js/panels/schema/index.js");
  const { openedForm: of, compareOpened, classOf: co, defaultTitle: dt } = await import("../../../static/js/panels/schema/opened-form.js");
  const c = documentGrammar.view.keys.constants;
  const grammar = { ...documentGrammar, view: { ...documentGrammar.view, keys: { ...documentGrammar.view.keys, constants: { ...c, keys: { ...c.keys,
    focusedPanel: { kind: "string", doc: "A new focus.", label: "Focused panel" }, scratch: { kind: "string", doc: "Kept by the app.", label: "Scratch", transient: true } } } } } };
  const api = { openedForm: of, compareOpened, classOf: co, defaultTitle: dt, labelOf: index.labelOf, viewKeyLabel: index.viewKeyLabel, focusKeys: index.focusKeys,
    fillKindOf: index.fillKindOf, tableSourceTypes: index.tableSourceTypes };
  const side = (constants) => ({ dataset: "a.zarr", view: { v: 2, constants, layout: { v: 1, hierarchy: [], controlState: {}, panelConfigs: {} } } });
  registerOpenedForm({ ...api, viewKeyLabel: (k) => index.viewKeyLabel(k, grammar), focusKeys: () => index.focusKeys(grammar) });
  try {
    const d = diffViews(side({ focusedPanel: "a", scratch: "x" }), side({ focusedPanel: "b", scratch: "y" }));
    assert.deepEqual(d.view.map((r) => r.label), ["Focused panel"], "the new constant has its row, the transient one none");
  } finally { registerOpenedForm(api); }
  assert.deepEqual(diffViews(side({ focusedPanel: "a" }), side({ focusedPanel: "b" })).view, [], "restored");
});
