// The nine probes of design-0100-view-diff.md section 1 and the properties of section 9, as named cases through the card's own diff.
import { test } from "node:test";
import assert from "node:assert/strict";
import { diffViews } from "../../../static/js/utils/view-diff.js";
import "../../../static/js/panels/registrations.js";
import { fillFromDataset } from "../../../static/js/panels/plot-utilities/dataset-fill.js";
import { openedForm } from "../../../static/js/panels/schema/opened-form.js";

const umap = (c) => ({ type: "obsm", key: "X_umap", column: String(c) });
const color = { type: "obs", key: "leiden", column: "" };
const chooser = { x: umap(0), y: umap(1), z: null, color, equalAspect: true, autoPointSize: true, autoPointOpacity: true };
const view = ({ open = {}, closed = {}, tiles, constants } = {}) => ({
  v: 2, ...(constants ? { constants } : {}),
  layout: { v: 1, hierarchy: (tiles || Object.keys(open)).map(id => ({ type: "tile", id })), controlState: {}, panelConfigs: { ...open, ...closed } }
});
const side = (v, extra = {}) => ({ dataset: "a.zarr", view: v, ...extra });
const one = (live, incoming, before = {}) => diffViews(side(view({ open: { "cell-plot-1": live } }), before), side(view({ open: { "cell-plot-1": incoming } })));
const labels = (d, id = "cell-plot-1") => d.panels.find(p => p.id === id).changes.map(c => c.label);
const structure = { obsm: { dataframes: { X_umap: { columns: ["0", "1"] } } }, obs: { columns: ["_index", "leiden"] } };
const fill = (type, config) => fillFromDataset(type === "gene-plot" ? "genes" : "cells", config, structure);

test("probe 1: automatic point size, incoming writes a size and no switch: the size is chosen, so it is Changed", () => {
  const d = one({ ...chooser }, { ...chooser, autoPointSize: undefined, pointSize: 9 });
  assert.equal(d.panels[0].status, "changed");
});

test("probe 2: the same for opacity", () => {
  const d = one({ ...chooser }, { ...chooser, autoPointOpacity: undefined, pointOpacity: 0.4 });
  assert.equal(d.panels[0].status, "changed");
});

test("probe 3: a chooser-made plot against an incoming one that omits its axes, Equal aspect and colour", () => {
  const sparse = { z: null };
  const before = one({ ...chooser }, sparse);
  assert.deepEqual(labels(before).sort(), ["Color by: chosen when it opens", "Equal aspect: chosen when it opens", "X: chosen when it opens", "Y: chosen when it opens"], "no structure yet: said in words");
  const after = one({ ...chooser }, sparse, { fill });
  assert.equal(after.panels[0].status, "unchanged", `with the dataset's fill the plot keeps what it has: ${JSON.stringify(after.panels[0].changes)}`);
});

test("probe 4 (design 12.1): a tile with no settings entry is the entry {}: the open panel is rebuilt from nothing", () => {
  const link = { v: 2, layout: { v: 1, hierarchy: [{ type: "tile", id: "cell-plot-1" }], controlState: {}, panelConfigs: {} } };
  // a live panel that differs from a {}-built one: Changed, whatever it writes
  const changed = diffViews(side(view({ open: { "cell-plot-1": { ...chooser, title: "Mine", hideNaN: true } } }), { fill }), side(link));
  assert.equal(changed.panels[0].status, "changed");
  assert.deepEqual(labels(changed).sort(), ["Other settings: hideNaN", "Title"]);
  // a live panel that is itself {}-built (the dataset's fill, the default title): Unchanged
  const built = diffViews(side(view({ open: { "cell-plot-1": { ...chooser } } }), { fill }), side(link));
  assert.equal(built.panels[0].status, "unchanged", JSON.stringify(built.panels[0].changes));
  assert.equal(built.same, true);
});

const table = (searchText) => ({ searchText });
const plotOf = (extra = {}) => ({ ...chooser, tableFilter: "cell-table-2", ...extra });

test("probe 5: a plot follows a table that changes its filter", () => {
  const d = diffViews(side(view({ open: { "cell-plot-1": plotOf(), "cell-table-2": table("a") } })), side(view({ open: { "cell-plot-1": plotOf(), "cell-table-2": table("b") } })));
  assert.equal(d.panels.find(p => p.id === "cell-table-2").status, "changed");
  assert.equal(d.panels.find(p => p.id === "cell-plot-1").status, "unchanged", "the table says it: the plot itself is not claimed changed");
});

test("probe 6 and round trip 3: the table closed on both sides with a different filter: the plot following it is Changed, never 'Nothing on screen changes'", () => {
  const was = view({ open: { "cell-plot-1": plotOf() }, closed: { "cell-table-2": { ...table("a"), _closed: true } } });
  const will = view({ open: { "cell-plot-1": plotOf() }, closed: { "cell-table-2": { ...table("b"), _closed: true } } });
  const d = diffViews(side(was), side(will));
  assert.equal(d.same, false);
  assert.equal(d.panels[0].status, "changed");
  assert.deepEqual(labels(d), ["Follows cell-table-2, which changes"]);
  const equal = diffViews(side(was), side(was));
  assert.equal(equal.same, true);
});

test("probe 6b: the chain: a follower of the follower changes too", () => {
  const cfg = (text) => ({ "cell-plot-1": plotOf({ tableFilter: "gene-set-3" }), "gene-set-3": { tableFilter: "cell-table-2" }, "cell-table-2": { ...table(text), _closed: true } });
  const d = diffViews(side(view({ open: {}, closed: {}, tiles: ["cell-plot-1", "gene-set-3"], ...{ open: { "cell-plot-1": cfg("a")["cell-plot-1"], "gene-set-3": cfg("a")["gene-set-3"] }, closed: { "cell-table-2": cfg("a")["cell-table-2"] } } })),
    side(view({ tiles: ["cell-plot-1", "gene-set-3"], open: { "cell-plot-1": cfg("b")["cell-plot-1"], "gene-set-3": cfg("b")["gene-set-3"] }, closed: { "cell-table-2": cfg("b")["cell-table-2"] } })));
  assert.equal(d.panels.find(p => p.id === "gene-set-3").status, "changed");
  assert.equal(d.panels.find(p => p.id === "cell-plot-1").status, "changed");
});

test("probe 7: a focus the incoming view writes as null, empty or not at all says nothing", () => {
  for (const focusedGene of [null, "", undefined]) {
    const d = diffViews(side(view({ open: { "cell-plot-1": chooser }, constants: { focusedGene: "CD3E" } })), side(view({ open: { "cell-plot-1": chooser }, constants: { focusedGene } })));
    assert.deepEqual(d.view, [], String(focusedGene));
  }
  const d = diffViews(side(view({ open: { "cell-plot-1": chooser }, constants: { focusedGene: "CD3E" } })), side(view({ open: { "cell-plot-1": chooser }, constants: { focusedGene: "MS4A1" } })));
  assert.deepEqual(d.view.map(r => r.label), ["Focused gene"]);
});

test("probe 8: a zoomed live plot against an incoming one with no viewport: reset", () => {
  const d = one({ ...chooser, viewport2D: { xrange: [0, 1], yrange: [0, 1] } }, { ...chooser });
  assert.deepEqual(labels(d), ["Zoom: reset"]);
  assert.deepEqual(labels(one({ ...chooser }, { ...chooser, viewport2D: { xrange: [0, 1], yrange: [0, 1] } })), ["Zoom: changed"]);
});

test("probe 9: both on the Default look, the incoming one carries an old look key: it is not read", () => {
  const siteStyle = { showGrid: true, bgColor: null };
  const live = { ...chooser, styleDefault: true };
  const d = one(live, { ...chooser, styleDefault: true, showGrid: false, bgColor: "#ff0000" }, { siteStyle });
  assert.equal(d.panels[0].status, "unchanged", JSON.stringify(d.panels[0].changes));
});

test("pair 12: a plot on Default and one with its own look, the incoming view carries no default look and the page has one: the Default plot changes", () => {
  const siteStyle = { showGrid: true };
  const sessionStyles = { "cell-plot": { showGrid: false } };
  const live = view({ open: { "cell-plot-1": { ...chooser, styleDefault: true, showGrid: false }, "cell-plot-2": { ...chooser, showGrid: false } } });
  const link = view({ open: { "cell-plot-1": { ...chooser, styleDefault: true }, "cell-plot-2": { ...chooser, showGrid: false } } });
  const d = diffViews(side(live, { siteStyle, sessionStyles }), side(link));
  assert.deepEqual(d.view.map(r => r.label), ["Default plot look"]);
  assert.equal(d.panels.find(p => p.id === "cell-plot-1").status, "changed");
  assert.equal(d.panels.find(p => p.id === "cell-plot-2").status, "unchanged");
});

test("pair 10: a plot with hideNaN on, the incoming one omits it: Changed, and the row names it", () => {
  assert.deepEqual(labels(one({ ...chooser, hideNaN: true }, { ...chooser })), ["Other settings: hideNaN"]);
});

test("pair 11: the same panels in another arrangement and with other tile shares: one layout row, every panel Unchanged", () => {
  const two = (direction, share) => ({ v: 2, layout: { v: 1, controlState: {}, panelConfigs: { "cell-plot-1": chooser, "cell-plot-2": chooser },
    hierarchy: [{ type: "split", direction, children: [{ type: "tile", id: "cell-plot-1" }, { type: "tile", id: "cell-plot-2" }], panes: [{ size: share }, { size: 100 - share }] }] } });
  const d = diffViews(side(two("row", 30)), side(two("column", 70)));
  assert.deepEqual(d.view.map(r => r.label), ["Layout: arrangement changed"]);
  assert.deepEqual(diffViews(side(two("row", 30)), side(two("row", 70))).view, []);
  assert.ok(d.panels.every(p => p.status === "unchanged"));
});

test("a view against itself, and against its sparse form (defaults removed), is the same", () => {
  const full = { ...chooser, colorScale: "Portland", colorReversed: false, hideNaN: false, enableZoom: true, showGrid: true };
  const sparse = { ...chooser };
  assert.equal(one(full, sparse).same, true);
  assert.equal(one(full, full).same, true);
});

test("a difference in any single plain setting is never same", () => {
  for (const [key, value] of [["colorScale", "Viridis"], ["hideNaN", true], ["sortByColor", false], ["enablePan", false], ["pointSize", 9], ["lockColorRange", true]]) {
    const written = key === "pointSize" ? { autoPointSize: false, pointSize: value } : { [key]: value };
    assert.equal(one({ ...chooser }, { ...chooser, ...written }).same, false, key);
  }
});

test("fillFromDataset: two columns, three columns, none, colour, and it never mutates", () => {
  const frozen = Object.freeze({ z: null });
  const two = fillFromDataset("cells", frozen, structure);
  assert.deepEqual(Object.keys(two).sort(), ["color", "equalAspect", "x", "y"]);
  assert.equal(two.equalAspect, true);
  const three = fillFromDataset("cells", { }, { ...structure, obsm: { dataframes: { X_umap: { columns: ["0", "1", "2"] } } } });
  assert.deepEqual(three.z, { type: "obsm", key: "X_umap", column: "2" });
  assert.equal(fillFromDataset("cells", { z: null }, { ...structure, obsm: { dataframes: { X_umap: { columns: ["0", "1", "2"] } } } }).z, undefined, "a written null stays");
  const annotation = fillFromDataset("cells", {}, { obs: { columns: ["_index", "a", "b"] } });
  assert.equal(annotation.x.type, "obs");
  assert.equal(annotation.equalAspect, undefined, "only for one embedding");
  const bare = fillFromDataset("cells", {}, { obs: { columns: ["_index"] } });
  assert.deepEqual([bare.x, bare.y], [{ type: "obs", key: "_index", column: "" }, { type: "obs", key: "_index", column: "" }], "nothing usable: the axis rows still settle on _index (design 12.2)");
  assert.equal(bare.equalAspect, undefined);
  assert.equal(fillFromDataset("cells", { color: { type: "obs", key: "a", column: "", auto: true } }, structure).color.key, "leiden", "an auto colour the dataset lacks is chosen again");
  assert.equal(fillFromDataset("cells", { color: { type: "obs", key: "mine", column: "" } }, structure).color, undefined, "a colour the user picked stays");
  assert.equal(fillFromDataset("cells", { color: { type: "none", key: "", column: "" } }, structure).color, undefined, "so does a none the user picked");
  assert.equal(fillFromDataset("cells", { color: { type: "none", key: "", column: "", auto: true } }, structure).color.key, "leiden", "a none nobody picked is filled");
  const card = (color) => openedForm("cell-plot", { color }, { card: true, fill }).color;
  assert.deepEqual([card({ type: "none", key: "", column: "" }).type, card(undefined).key], ["none", "leiden"], "the card says the same");
  assert.ok("color" in fillFromDataset("cells", { color: { type: "obs", key: "gone", column: "", auto: true } }, { obs: { columns: ["_index", "a", "b"] } }), "an auto colour with no replacement is dropped");
  assert.equal(fillFromDataset("genes", {}, { var: { columns: ["_index", "highly_variable"] } }).color.key, "highly_variable");
  for (const [kind, has] of [["cells", structure], ["genes", { var: { columns: ["_index", "highly_variable"] } }]]) {
    assert.equal(fillFromDataset(kind, { color: { type: "none", key: "", column: "" } }, has).color, undefined, "a stored none is the user's choice");
    assert.ok(fillFromDataset(kind, { color: { type: "none", key: "", column: "", auto: true } }, has).color.key, "the page's own none gets the default");
  }
});

test("the Cells shown row is the page's own comparison: two spellings of one filter say nothing, a different filter says so (mutant: a text compare)", () => {
  const a = { n: 5, where: [{ col: "a", op: "in", values: ["x", "y"] }] };
  const reordered = { n: 5, where: [{ col: "a", op: "in", values: ["y", "x"] }] };
  const at = (subset) => diffViews({ dataset: "a.zarr", view: { ...view({ open: { "cell-plot-1": chooser } }), subset: a } }, { dataset: "a.zarr", view: { ...view({ open: { "cell-plot-1": chooser } }), subset } });
  assert.deepEqual(at(reordered).view, [], "the same cells, spelled otherwise");
  assert.deepEqual(at({ n: 5, where: [{ col: "a", op: "in", values: ["x", "z"] }] }).view.map(r => r.key), ["subset"]);
});
