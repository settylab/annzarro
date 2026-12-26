// Which store a saved view belongs to (static/js/utils/view-store.js): the
// record a link or panel set carries, the two-tier fingerprint comparison,
// what the user is told, and which store of the data directory a view whose
// path is not here opens on.
//
// Run: `node --test annzarro/tests/js/view-store.test.mjs`
import assert from "node:assert/strict";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const vs = await import(pathToFileURL(path.resolve(__dirname, "../../../static/js/utils/view-store.js")).href);
const dl = await import(pathToFileURL(path.resolve(__dirname, "../../../static/js/utils/deeplink.js")).href);

const FP = {
  v: 1, n_obs: 200, n_var: 20, cells: "c".repeat(32), genes: "g".repeat(32), data: "d".repeat(32),
  meta: "m".repeat(32), groups: { obs: "11111111", var: "22222222", obsm: "33333333", "/": "44444444" },
  fields: { obs: ["_index", "cell_type", "leiden"], var: ["_index"], obsm: ["X_umap"] },
};

test("storeRecord: relative path inside the data directory, absolute kept as a hint", () => {
  const rec = vs.storeRecord({ path: "/srv/data/bm.zarr", relPath: "bm.zarr", fingerprint: { ...FP, extra: 1 } });
  assert.equal(rec.path, "bm.zarr");
  assert.equal(rec.abs, "/srv/data/bm.zarr");
  assert.equal(rec.name, "bm.zarr");
  assert.deepEqual(Object.keys(rec.fp).sort(), ["cells", "data", "fields", "genes", "groups", "meta", "n_obs", "n_var", "v"]);
});

test("storeRecord: outside the data directory (desktop, admin) keeps the absolute path", () => {
  const rec = vs.storeRecord({ path: "/home/me/x.zarr/", relPath: null, fingerprint: null });
  assert.equal(rec.path, "/home/me/x.zarr/");
  assert.equal(rec.abs, undefined);
  assert.equal(rec.name, "x.zarr");
  assert.equal(rec.fp, undefined);
});

test("compare: no fingerprint (a view from before v0.4.1) is unknown and says nothing", () => {
  const cmp = vs.compareStores(undefined, FP);
  assert.equal(cmp.level, "unknown");
  assert.equal(vs.describeComparison(cmp, "x"), null);
  assert.equal(vs.compareStores({ ...FP, v: 99 }, FP).level, "unknown");
});

test("compare: the same store is silent", () => {
  const cmp = vs.compareStores(FP, { ...FP });
  assert.equal(cmp.level, "same");
  assert.equal(cmp.dataKnown, true);
  assert.equal(vs.describeComparison(cmp, "x"), null);
});

test("compare: other counts are a strong warning, before the names are hashed", () => {
  const pending = { v: 1, n_obs: 300, n_var: 20, meta: "z".repeat(32), groups: {}, fields: {} };
  const cmp = vs.compareStores(FP, pending);
  assert.equal(cmp.level, "different");
  assert.equal(cmp.cells, true);
  assert.equal(cmp.genes, false);
  const said = vs.describeComparison(cmp, "/srv/x.zarr");
  assert.equal(said.strong, true);
  assert.match(said.title, /differs from the one the view was saved on/);
  assert.match(said.message, /200 cells x 20 genes/);
  assert.match(said.message, /300 cells x 20 genes/);
});

test("compare: same counts, other cell names is a strong warning naming the cells", () => {
  const cmp = vs.compareStores(FP, { ...FP, cells: "x".repeat(32), data: "y".repeat(32) });
  assert.equal(cmp.level, "different");
  assert.equal(cmp.cells, true);
  assert.equal(cmp.genes, false);
  assert.match(vs.describeComparison(cmp, "s").message, /other cells than/);
});

test("compare: one obs column more is the mild notice naming it", () => {
  const current = { ...FP, meta: "n".repeat(32), groups: { ...FP.groups, obs: "99999999" },
    fields: { ...FP.fields, obs: [...FP.fields.obs, "new_col"] } };
  const cmp = vs.compareStores(FP, current);
  assert.equal(cmp.level, "fields");
  assert.deepEqual(cmp.changes, ["obs/new_col added"]);
  const said = vs.describeComparison(cmp, "s");
  assert.equal(said.strong, false);
  assert.match(said.message, /Same cells and genes as when this view was saved; fields differ: obs\/new_col added/);
});

test("fieldChanges: missing fields, and groups changed with the same names", () => {
  const current = { ...FP, groups: { ...FP.groups, obsm: "00000000", var: "77777777" },
    fields: { ...FP.fields, obs: ["_index", "cell_type"] } };
  assert.deepEqual(vs.fieldChanges(FP, current), ["obs/leiden is not in this store", "obsm changed", "var changed"]);
  const noLayers = { ...FP, groups: { ...FP.groups } };
  delete noLayers.groups.obsm;
  assert.ok(vs.fieldChanges(FP, noLayers).includes("obsm is not in this store"));
});

test("compare: a large store still hashing compares counts and fields only", () => {
  const pending = { v: 1, n_obs: 200, n_var: 20, meta: FP.meta, groups: FP.groups, fields: FP.fields };
  const cmp = vs.compareStores(FP, pending);
  assert.equal(cmp.level, "same");
  assert.equal(cmp.dataKnown, false);
  const fields = vs.compareStores(FP, { ...pending, meta: "q".repeat(32) });
  assert.equal(fields.level, "fields");
  assert.match(vs.describeComparison(fields, "s").title, /Same size/);
});

test("versionNotice", () => {
  assert.equal(vs.versionNotice("0.4.1", "0.4.1"), null);
  assert.equal(vs.versionNotice(undefined, "0.4.1"), null);
  assert.equal(vs.versionNotice("0.4.1", "0.5.0"),
    "Saved with AnnZarro 0.4.1; this is 0.5.0. The view may look different.");
});

const entries = () => [
  { path: "/d/a.zarr", name: "a.zarr", cells: 200, genes: 20 },
  { path: "/d/bm.zarr", name: "bm.zarr", cells: 999, genes: 20 },
  { path: "/d/copy.zarr", name: "copy.zarr", cells: 200, genes: 20 },
  { path: "/d/z.zarr", name: "z.zarr", cells: 5, genes: 5 },
];

test("orderCandidates: same cells and genes first, then same name, then the rest", () => {
  const list = entries();
  list[2].cmp = vs.compareStores(FP, FP);
  list[0].cmp = vs.compareStores(FP, { ...FP, data: "e".repeat(32), cells: "e".repeat(32) });
  list[1].cmp = vs.compareStores(FP, { ...FP, n_obs: 999 });
  const ordered = vs.orderCandidates(list, { path: "bm.zarr", name: "bm.zarr", fp: FP });
  assert.deepEqual(ordered.map(e => [e.name, e.match]),
    [["copy.zarr", "same"], ["bm.zarr", "name-different"], ["a.zarr", "different"], ["z.zarr", "other"]]);
  assert.deepEqual(vs.offeredCandidates(ordered).map(e => e.name), ["copy.zarr"], "offered: the fingerprint compares names, not numbers");
});

test("offeredCandidates: two matches are both offered, also when one has the saved name", () => {
  const list = entries().map(e => ({ ...e, cmp: vs.compareStores(FP, FP) }));
  list[3].cmp = vs.compareStores(FP, { ...FP, n_obs: 5, n_var: 5 });
  list[1].cmp = vs.compareStores(FP, { ...FP, n_obs: 999 });
  for (const name of ["copy.zarr", "q.zarr"]) {
    const saved = { path: name, name, fp: FP };
    const ordered = vs.orderCandidates(list, saved);
    assert.deepEqual(vs.offeredCandidates(ordered).map(e => e.path).sort(), ["/d/a.zarr", "/d/copy.zarr"]);
  }
});

test("offeredCandidates: without a fingerprint, the store with the saved name", () => {
  const saved = vs.savedStoreOf(null, "/old/server/path/bm.zarr");
  assert.deepEqual(saved, { path: "/old/server/path/bm.zarr", name: "bm.zarr" });
  const ordered = vs.orderCandidates(entries(), saved);
  assert.deepEqual(vs.offeredCandidates(ordered).map(e => e.path), ["/d/bm.zarr"]);
  assert.deepEqual(vs.offeredCandidates(vs.orderCandidates(entries(), vs.savedStoreOf(null, "nope.zarr"))), []);
});

test("offeredCandidates: with a fingerprint, not a store of that name with other cells", () => {
  const list = entries();
  list[1].cmp = vs.compareStores(FP, { ...FP, n_obs: 999 });
  const saved = { path: "bm.zarr", name: "bm.zarr", fp: FP };
  assert.deepEqual(vs.offeredCandidates(vs.orderCandidates(list, saved)), []);
});

test("offeredCandidates: the same cells and genes with other fields", () => {
  const list = entries();
  list[2].cmp = vs.compareStores({ ...FP, meta: "a" }, { ...FP, meta: "b" });
  const saved = { path: "bm.zarr", name: "bm.zarr", fp: { ...FP, meta: "a" } };
  const ordered = vs.orderCandidates(list.filter(e => e.name !== "bm.zarr"), saved);
  assert.equal(ordered[0].match, "fields");
  assert.deepEqual(vs.offeredCandidates(ordered).map(e => e.path), ["/d/copy.zarr"]);
});

test("listedAs: the spellings of one listed store, and no store that only has the name", () => {
  const list = [{ path: "/srv/data/sub/x.zarr", rel_path: "sub/x.zarr", name: "x.zarr" }];
  for (const same of ["/srv/data/sub/x.zarr", "/srv/data/sub/x.zarr/", "/srv//data/sub/x.zarr", "sub/x.zarr", "./sub/x.zarr", "sub\\x.zarr"]) {
    assert.equal(vs.listedAs(list, same), list[0], same);
  }
  for (const other of ["x.zarr", "data/sub/x.zarr", "/old/data/sub/x.zarr", "old/sub/x.zarr", "http://h/data/sub/x.zarr", "", null]) assert.equal(vs.listedAs(list, other), null, String(other));
});

test("offerWords names every store that is offered with its whole path, and why", () => {
  assert.equal(vs.offerWords([{ path: "/d/x.zarr", match: "name" }]), "Not opened: /d/x.zarr has the same name; it can be another dataset.");
  const two = vs.offerWords([{ path: "/d/x.zarr", match: "name" }, { path: "/e/y.zarr", match: "cells" }]);
  assert.ok(two.includes("/d/x.zarr has the same name") && two.includes("/e/y.zarr has the same cells and genes; the numbers can differ"), two);
});

test("normalizeView keeps the store and the version a view was saved with", () => {
  const store = { path: "bm.zarr", abs: "/srv/bm.zarr", name: "bm.zarr", fp: FP };
  const view = dl.normalizeView({ v: 1, store, annzarro: "0.4.1",
    layout: { v: 1, hierarchy: [{ type: "tile", id: "cell-plot-1" }], panelConfigs: {} } });
  assert.deepEqual(view.store, store);
  assert.equal(view.annzarro, "0.4.1");
  const old = dl.normalizeView({ v: 1, layout: { v: 1, hierarchy: [{ type: "tile", id: "cell-plot-1" }] } });
  assert.equal(old.store, undefined);
  assert.equal(old.annzarro, undefined);
});
