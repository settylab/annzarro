import { test } from "node:test";
import assert from "node:assert/strict";
import { diffViews, changeText, STATUS_WORDS, OTHER_SETTINGS } from "../../../static/js/utils/view-diff.js";
import "../../../static/js/panels/summaries/index.js";

const umap = (c) => ({ type: "obsm", key: "X_umap", column: String(c) });
const plot = (extra = {}) => ({ x: umap(0), y: umap(1), z: null, color: { type: "obs", key: "cell_type", column: "" },
  autoPointSize: true, colorScale: "Portland", ...extra });
// a view with these tiles open and these configs; `closed` ids have settings and no tile
const view = ({ open = {}, closed = {}, constants, subset, extra = {} } = {}) => {
  const view = { v: 2, layout: { v: 1, hierarchy: Object.keys(open).map(id => ({ type: "tile", id })), controlState: {},
    panelConfigs: { ...open, ...closed } }, ...extra };
  if (constants) view.constants = constants;
  if (subset !== undefined) view.subset = subset;
  return view;
};
const side = (v, dataset = "a.zarr") => ({ dataset, view: v });
const status = (diff, id) => (diff.panels.find(p => p.id === id) || {}).status;

test("status words are the design's", () => {
  assert.deepEqual(STATUS_WORDS, { new: "New", changed: "Changed", unchanged: "Unchanged", closed: "Closed by this" });
});

test("the same view changes nothing", () => {
  const v = view({ open: { "cell-plot-1": plot() } });
  const d = diffViews(side(v), side(JSON.parse(JSON.stringify(v))));
  assert.equal(d.same, true);
  assert.equal(status(d, "cell-plot-1"), "unchanged");
  assert.deepEqual(d.counts, { new: 0, changed: 0, unchanged: 1, closed: 0, arrivesClosed: 0 });
  assert.equal(d.dataset, null);
  assert.deepEqual(d.view, []);
});

test("New, Changed, Unchanged and Closed by this, with old and new values", () => {
  const before = view({ open: { "cell-plot-1": plot(), "cell-plot-2": plot(), "gene-plot-3": plot() } });
  const after = view({ open: { "cell-plot-1": plot(), "cell-plot-2": plot({ colorScale: "Viridis" }), "cell-table-9": { title: "T" } } });
  const d = diffViews(side(before), side(after));
  assert.equal(status(d, "cell-plot-1"), "unchanged");
  assert.equal(status(d, "cell-plot-2"), "changed");
  assert.equal(status(d, "cell-table-9"), "new");
  assert.equal(status(d, "gene-plot-3"), "closed");
  assert.equal(d.same, false);
  const change = d.panels.find(p => p.id === "cell-plot-2").changes;
  assert.deepEqual(change, [{ label: "Color map", old: "default", new: "Viridis" }]);
  assert.equal(changeText(change[0]), "Color map: default → Viridis");
  assert.deepEqual(d.counts, { new: 1, changed: 1, unchanged: 1, closed: 1, arrivesClosed: 0 });
});

test("a changed input shows both values; a title change is a change", () => {
  const before = view({ open: { "cell-plot-1": plot({ title: "A" }) } });
  const after = view({ open: { "cell-plot-1": plot({ title: "B", color: { type: "obs", key: "age", column: "" } }) } });
  const c = diffViews(side(before), side(after)).panels[0].changes;
  assert.deepEqual(c.find(x => x.label === "Color by"), { label: "Color by", old: "cell_type", new: "age" });
  assert.deepEqual(c.find(x => x.label === "Title"), { label: "Title", old: "A", new: "B" });
});

test("a difference no summary row shows is still a change, never Unchanged", () => {
  const before = view({ open: { "cell-plot-1": plot({ secretNewField: 1 }) } });
  const after = view({ open: { "cell-plot-1": plot({ secretNewField: 2 }) } });
  const d = diffViews(side(before), side(after));
  assert.equal(status(d, "cell-plot-1"), "changed");
  assert.deepEqual(d.panels[0].changes, [{ label: OTHER_SETTINGS, old: null, new: null }]);
  assert.equal(changeText(d.panels[0].changes[0]), OTHER_SETTINGS);
});

test("key order and the closed marker do not make a change", () => {
  const a = { ...plot(), flipX: true };
  const b = { flipX: true, ...plot(), _closed: undefined };
  assert.equal(diffViews(side(view({ open: { "cell-plot-1": a } })), side(view({ open: { "cell-plot-1": b } }))).same, true);
});

test("a panel that arrives closed and is not open now changes nothing; one that is open now is Closed by this", () => {
  const before = view({ open: { "cell-plot-1": plot() }, closed: { "cell-plot-5": plot() } });
  const after = view({ closed: { "cell-plot-1": plot(), "cell-plot-7": plot() } });
  const d = diffViews(side(before), side(after));
  assert.equal(status(d, "cell-plot-1"), "closed");
  assert.equal(d.panels.length, 1);
  assert.equal(d.counts.arrivesClosed, 1, "only the-7 is a panel that arrives closed and was not open");
});

test("a panel closed now and open in the incoming view is New", () => {
  const before = view({ closed: { "cell-plot-1": plot() } });
  const after = view({ open: { "cell-plot-1": plot() } });
  assert.equal(status(diffViews(side(before), side(after)), "cell-plot-1"), "new");
});

test("an unrelated view: every panel New, every open one Closed by this", () => {
  const d = diffViews(side(view({ open: { "cell-plot-1": plot() } })), side(view({ open: { "cell-plot-2": plot() } })));
  assert.equal(status(d, "cell-plot-2"), "new");
  assert.equal(status(d, "cell-plot-1"), "closed");
});

test("focus and subset changes come first, in their own list, as old and new", () => {
  const before = view({ constants: { focusedGene: "CD3E", focusedCell: null }, subset: { n: 1000, seed: 0 } });
  const after = view({ constants: { focusedGene: "MPO", focusedCell: { name: "AAAC" }, taxonomyId: 9606 }, subset: null });
  const d = diffViews(side(before), side(after));
  assert.deepEqual(d.view.map(c => c.key), ["focusedGene", "focusedCell", "taxonomyId", "subset"]);
  assert.deepEqual(d.view[0], { key: "focusedGene", label: "Focused gene", old: "CD3E", new: "MPO" });
  assert.equal(d.view[1].new, "AAAC");
  assert.equal(d.view[1].old, "none");
  assert.deepEqual(d.view[3], { key: "subset", label: "Cells shown", old: "1,000 cells", new: "every cell" });
});

test("a view silent about focus or subset claims nothing", () => {
  const before = view({ constants: { focusedGene: "CD3E" }, subset: { n: 5, seed: 0 } });
  const after = view({});
  assert.deepEqual(diffViews(side(before), side(after)).view, []);
});

test("a dataset change is stated on its own, by name, and is not same", () => {
  const d = diffViews(side(view(), "/data/proj-x/a.zarr"), side(view(), "/data/proj-x/b.zarr/"));
  assert.deepEqual(d.dataset, { old: "a.zarr", new: "b.zarr" });
  assert.equal(d.same, false);
  assert.equal(diffViews(side(view(), "a.zarr"), side(view(), "a.zarr")).dataset, null);
  assert.equal(diffViews(side(view(), "a.zarr"), { view: view() }).dataset, null, "an incoming view that names no dataset keeps the open one");
});

test("panels given directly (a set with only panelConfigs) compare like a view's", () => {
  const was = [{ id: "cell-plot-1", type: "cell-plot", title: "P", config: plot() }];
  const will = [{ id: "cell-plot-1", type: "cell-plot", title: "P", config: plot({ colorScale: "Viridis" }) }, { id: "x", type: "cell-plot", isSelectionTile: true, config: { isSelectionTile: true } }];
  const d = diffViews(side(view({ open: { "cell-plot-1": plot() } })), { dataset: "a.zarr", panels: will });
  assert.equal(status(d, "cell-plot-1"), "changed");
  assert.equal(d.panels.length, 1, "selection tiles are not panels");
  assert.equal(diffViews({ dataset: "a.zarr", panels: was }, { dataset: "a.zarr", panels: was }).same, true);
});

test("nothing on either side is no change and does not throw", () => {
  assert.equal(diffViews(null, null).same, true);
  assert.equal(diffViews({}, { view: {} }).same, true);
});

test("the module is pure: no DOM, no fetch, no data manager", () => {
  const text = readSource();
  assert.ok(!/\bdocument\b|\bfetch\(|data-manager|\bwindow\b/.test(text.replace(/\/\*[\s\S]*?\*\//g, "")));
});

import { readFileSync } from "node:fs";
function readSource() { return readFileSync(new URL("../../../static/js/utils/view-diff.js", import.meta.url), "utf8"); }

test("a setting only the incoming panel holds, and no summary shows, is not claimed as a change; one both hold is", () => {
  const live = view({ open: { "cell-plot-1": plot() } });
  assert.equal(diffViews(side(live), side(view({ open: { "cell-plot-1": plot({ somethingNew: 1 }) } }))).same, true);
  assert.equal(diffViews(side(view({ open: { "cell-plot-1": plot({ somethingNew: 1 }) } })), side(live)).same, true);
  assert.equal(diffViews(side(view({ open: { "cell-plot-1": plot({ somethingNew: 1 }) } })), side(view({ open: { "cell-plot-1": plot({ somethingNew: 2 }) } }))).same, false);
});

test("a sparse incoming panel against a full live one: the summaries decide, so equal defaults are unchanged", () => {
  const live = view({ open: { "cell-plot-1": plot({ flipX: false, showGrid: true, equalAspect: true }) } });
  const sparse = view({ open: { "cell-plot-1": { x: umap(0), y: umap(1), z: null, color: { type: "obs", key: "cell_type", column: "" } } } });
  assert.equal(diffViews(side(live), side(sparse)).same, true);
});

test("the same store by a relative and an absolute path is not a dataset change; two stores of one name show their paths", () => {
  assert.equal(diffViews(side(view(), "/data/proj-x/a.zarr"), side(view(), "a.zarr")).dataset, null);
  assert.deepEqual(diffViews(side(view(), "/data/proj-x/a.zarr"), side(view(), "/data/proj-y/a.zarr")).dataset,
    { old: "/data/proj-x/a.zarr", new: "/data/proj-y/a.zarr" });
});
