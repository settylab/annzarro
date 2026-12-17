// The subset size carried across dataset switches (static/js/utils/subset-carry.js):
// the size kept and the dataset's size give the subset a switch asks for; only a
// size chosen by hand changes it; it is kept per server and user, a fresh visit
// forgets it, and storage never throws. The header says when a small dataset shows every cell because of it.
//
// Run: `node --test annzarro/tests/js/subset-carry.test.mjs`.
import assert from "node:assert/strict";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const load = (rel) => import(pathToFileURL(path.resolve(__dirname, "../../../static/js", rel)).href);

const {
  intentAfterView, carriedRequest, sizeAfterChoice, showsAll, carryNote, cleanSize,
  loadSubsetSize, saveSubsetSize, subsetSizeKey, dropSubsetSizes, inStage, loadKept, saveKept
} = await load("utils/subset-carry.js");
const { describeSubset } = await load("utils/subset.js");

const DEFAULTS = { size: 100000, seed: 0, threshold: 200000 };

const memory = () => {
  const m = new Map();
  return {
    m,
    getItem: k => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: k => m.delete(k)
  };
};

test("a switch: a larger dataset is subsampled to the size, a smaller one shows every cell", () => {
  assert.deepEqual(carriedRequest(10000, 30000), { n: 10000, seed: 0 });
  assert.deepEqual(carriedRequest(10000, 30000, { seed: 7 }), { n: 10000, seed: 7 });
  assert.equal(carriedRequest(10000, 3000), null);
  assert.equal(carriedRequest(10000, 10000), null, "as many cells as the size: every cell");
  assert.deepEqual(carriedRequest(10000, 10001), { n: 10000, seed: 0 });
});

test("never chosen: the server's default, as before", () => {
  assert.equal(carriedRequest(undefined, 30000), "auto");
  assert.equal(carriedRequest(undefined, 5e6), "auto");
  assert.equal(carriedRequest("bogus", 5e6), "auto");
  assert.equal(carriedRequest(10000, null), "auto", "a dataset of unknown size");
});

test("every cell, chosen: every cell of every dataset", () => {
  assert.equal(carriedRequest("all", 3000), null);
  assert.equal(carriedRequest("all", 5e6), null);
});

test("a size the memory guard refuses falls back to the server's default", () => {
  assert.equal(carriedRequest("all", 5e7, { maxCells: 2e7 }), "auto");
  assert.equal(carriedRequest(3e7, 5e7, { maxCells: 2e7 }), "auto");
  assert.deepEqual(carriedRequest(1e6, 5e7, { maxCells: 2e7 }), { n: 1e6, seed: 0 });
  assert.equal(carriedRequest(1e6, 3000, { maxCells: 2e7 }), null);
});

test("a size chosen by hand is the new size; the request a switch makes holds the size only (the filter travels as the intent, below)", () => {
  assert.equal(sizeAfterChoice({ n: 10000, seed: 0 }, 30000, undefined, DEFAULTS), 10000);
  assert.equal(sizeAfterChoice({ n: 5000, seed: 3, balance: "batch",
    where: [{ col: "cluster", op: "in", values: ["3"] }], part: 2 }, 30000, 10000, DEFAULTS), 5000);
  // and the request a later switch makes holds the size only
  assert.deepEqual(carriedRequest(5000, 30000), { n: 5000, seed: 0 });
  // a size on a dataset smaller than it is still the user's choice
  assert.equal(sizeAfterChoice({ n: 50000, seed: 0 }, 3000, 10000, DEFAULTS), 50000);
});

test("every cell chosen: a new intent only above the server's threshold", () => {
  // above the threshold: every cell is the new choice, over a smaller number or none
  assert.equal(sizeAfterChoice(null, 300000, 10000, DEFAULTS), "all");
  assert.equal(sizeAfterChoice({ n: null, seed: 0, where: [{ col: "a", op: "empty" }] }, 300000, 10000, DEFAULTS), "all");
  assert.equal(sizeAfterChoice(null, 500000, undefined, DEFAULTS), "all");
  assert.equal(sizeAfterChoice(null, 200001, undefined, DEFAULTS), "all");
  // at and below it: the server would show these in full anyway, so the size is forgotten
  assert.equal(sizeAfterChoice(null, 200000, undefined, DEFAULTS), undefined);
  assert.equal(sizeAfterChoice(null, 50000, undefined, DEFAULTS), undefined);
  assert.equal(sizeAfterChoice(null, 50000, 10000, DEFAULTS), undefined);
  assert.equal(sizeAfterChoice(null, 200000, 10000, DEFAULTS), undefined);
  assert.equal(sizeAfterChoice(null, 30000, 10000, DEFAULTS), undefined);
  // a dataset the size kept already shows in full changes nothing, an 'all' from a large one included
  assert.equal(sizeAfterChoice(null, 3000, 10000, DEFAULTS), 10000);
  assert.equal(sizeAfterChoice(null, 50000, "all", DEFAULTS), "all");
  // a number is kept wherever it was chosen
  assert.equal(sizeAfterChoice({ n: 20000, seed: 0 }, 50000, undefined, DEFAULTS), 20000);
  assert.equal(sizeAfterChoice({ n: 20000, seed: 0 }, 300000, "all", DEFAULTS), 20000);
});

test("every cell chosen: the threshold falls back to the default size, then to no opinion", () => {
  assert.equal(sizeAfterChoice(null, 80000, 10000, { size: 100000 }), undefined);
  assert.equal(sizeAfterChoice(null, 120000, 10000, { size: 100000 }), "all");
  // no defaults known: nothing to compare to, so a larger dataset than the size is a choice of 'all'
  assert.equal(sizeAfterChoice(null, 50000, 10000, null), "all");
  assert.equal(sizeAfterChoice(null, 50000, undefined, null), undefined);
});

test("a kept 'all' that the memory guard refuses falls back to the server's default", () => {
  assert.equal(carriedRequest("all", 100e6, { maxCells: 5e6 }), "auto");
  assert.equal(carriedRequest("all", 1e6, { maxCells: 5e6 }), null);
});

test("showsAll follows the server's threshold for a size never chosen", () => {
  assert.ok(showsAll(undefined, 200000, DEFAULTS));
  assert.ok(!showsAll(undefined, 200001, DEFAULTS));
  assert.ok(showsAll(undefined, 5e9, null), "no defaults known: no opinion, nothing to change");
  assert.ok(showsAll("all", 5e9));
  assert.ok(showsAll(10000, 10000) && !showsAll(10000, 10001));
});

test("the size is kept per server and user, and a broken or blocked storage never throws", () => {
  const st = memory();
  assert.equal(loadSubsetSize(st, "http://a", "local"), undefined);
  saveSubsetSize(st, "http://a", "local", 10000);
  saveSubsetSize(st, "http://a", "user:ada", "all");
  assert.equal(loadSubsetSize(st, "http://a", "local"), 10000);
  assert.equal(loadSubsetSize(st, "http://a", "user:ada"), "all");
  assert.equal(loadSubsetSize(st, "http://b", "local"), undefined);
  assert.equal(st.m.get(subsetSizeKey("http://a", "local")), '{"size":10000}');
  saveSubsetSize(st, "http://a", "local", undefined);
  assert.equal(loadSubsetSize(st, "http://a", "local"), undefined);

  st.setItem(subsetSizeKey("http://a", "local"), "{not json");
  assert.equal(loadSubsetSize(st, "http://a", "local"), undefined);
  st.setItem(subsetSizeKey("http://a", "local"), '{"size": -4}');
  assert.equal(loadSubsetSize(st, "http://a", "local"), undefined);
  st.setItem(subsetSizeKey("http://a", "local"), '{"size": 2.5}');
  assert.equal(loadSubsetSize(st, "http://a", "local"), undefined);

  const blocked = { getItem() { throw new Error("blocked"); }, setItem() { throw new Error("full"); }, removeItem() { throw new Error("blocked"); } };
  assert.equal(loadSubsetSize(blocked, "http://a", "local"), undefined);
  assert.doesNotThrow(() => saveSubsetSize(blocked, "http://a", "local", 5));
  assert.doesNotThrow(() => saveSubsetSize(blocked, "http://a", "local", undefined));
  assert.equal(cleanSize(0), undefined);
  assert.equal(cleanSize("10000"), undefined);
});

test("dropSubsetSizes forgets every kept size and nothing else (the start of a fresh visit, the older keys)", () => {
  const st = memory();
  st.key = (i) => [...st.m.keys()][i] ?? null;
  Object.defineProperty(st, "length", { get: () => st.m.size });
  saveSubsetSize(st, "http://a", "local", 10000);
  saveSubsetSize(st, "http://b", "user:ada", "all");
  st.setItem("annzarro.pins:http://a|local", "[]");
  assert.equal(dropSubsetSizes(st), 2);
  assert.equal(loadSubsetSize(st, "http://a", "local"), undefined);
  assert.equal(loadSubsetSize(st, "http://b", "user:ada"), undefined);
  assert.deepEqual([...st.m.keys()], ["annzarro.pins:http://a|local"]);
  assert.equal(dropSubsetSizes(st), 0);
  const blocked = { get length() { throw new Error("blocked"); } };
  assert.doesNotThrow(() => dropSubsetSizes(blocked));
  assert.equal(dropSubsetSizes(null), 0);
});

test("the header says the size is still in effect on a dataset it shows in full", () => {
  assert.deepEqual(carryNote(undefined, 3000), null);
  assert.deepEqual(carryNote("all", 3000), null);
  assert.deepEqual(carryNote(10000, 30000), null, "a larger dataset is on the subset: nothing to add");
  const small = describeSubset({ subset: null, n: 3000, n_total: 3000 }, null, 10000);
  assert.equal(small.badge, "All cells (≤ 10,000)");
  assert.equal(small.count, "3,000");
  assert.ok(!small.active);
  assert.match(small.title, /no more cells than your subset size \(10,000\)/);
  assert.match(small.title, /Larger datasets you open show a subset of 10,000 cells/);
  assert.equal(describeSubset(null, 3000, 10000).badge, "All cells (≤ 10,000)");
  // without a size, or with every cell chosen, the badge is as it was
  assert.equal(describeSubset({ subset: null, n: 3000, n_total: 3000 }).badge, "All cells");
  assert.equal(describeSubset({ subset: null, n: 3000, n_total: 3000 }, null, "all").badge, "All cells");
  // every cell of a dataset larger than the size (a link said so): no claim about the size
  assert.equal(describeSubset({ subset: null, n: 30000, n_total: 30000 }, null, 10000).badge, "All cells");
});

// ------------------------------------------------------------------ the intent: a size, a filter and a balance (S2)

const {
  cleanIntent, loadSubsetIntent, saveSubsetIntent, intentAfterChoice, preflightSpec, carryNotice, lossSentences
} = await load("utils/subset-carry.js");

const IN_TNK = [{ col: "cell_type", op: "in", values: ["NK", "T"] }];

test("the intent round trips with its filter and balance; an old {size} value still reads as before", () => {
  const st = memory();
  saveSubsetIntent(st, "http://a", "local", { size: "all", where: IN_TNK, balance: "donor" });
  assert.deepEqual(loadSubsetIntent(st, "http://a", "local"), { size: "all", where: [{ col: "cell_type", op: "in", values: ["NK", "T"] }], balance: "donor" });
  assert.equal(loadSubsetSize(st, "http://a", "local"), "all", "the size reader is the same value");
  st.setItem(subsetSizeKey("http://a", "local"), '{"size": 10000}');
  assert.deepEqual(loadSubsetIntent(st, "http://a", "local"), { size: 10000 }, "an old value has no filter");
  // a filter and no size
  saveSubsetIntent(st, "http://a", "local", { where: IN_TNK });
  assert.deepEqual(loadSubsetIntent(st, "http://a", "local"), { where: [{ col: "cell_type", op: "in", values: ["NK", "T"] }] });
  assert.equal(loadSubsetSize(st, "http://a", "local"), undefined);
  // an empty intent forgets the key
  saveSubsetIntent(st, "http://a", "local", {});
  assert.equal(st.m.has(subsetSizeKey("http://a", "local")), false);
});

test("the size writer keeps the filter and balance already kept; a broken filter reads as none", () => {
  const st = memory();
  saveSubsetIntent(st, "http://a", "local", { size: 5000, where: IN_TNK, balance: "donor" });
  saveSubsetSize(st, "http://a", "local", 8000);
  assert.deepEqual(loadSubsetIntent(st, "http://a", "local").size, 8000);
  assert.equal(loadSubsetIntent(st, "http://a", "local").balance, "donor");
  st.setItem(subsetSizeKey("http://a", "local"), JSON.stringify({ size: 10, where: "nonsense", balance: 7 }));
  assert.deepEqual(loadSubsetIntent(st, "http://a", "local"), { size: 10 });
  st.setItem(subsetSizeKey("http://a", "local"), JSON.stringify({ where: [{ col: "a", op: "bogus" }] }));
  assert.deepEqual(loadSubsetIntent(st, "http://a", "local"), {}, "a condition the spec cannot hold is dropped, not carried");
  assert.deepEqual(cleanIntent(null), {});
  const blocked = { getItem() { throw new Error("blocked"); }, setItem() { throw new Error("full"); }, removeItem() { throw new Error("blocked"); } };
  assert.deepEqual(loadSubsetIntent(blocked, "o", "u"), {});
  assert.doesNotThrow(() => saveSubsetIntent(blocked, "o", "u", { size: 5, where: IN_TNK }));
});

test("Apply rewrites the filter and balance only when they differ from the ones in effect before it", () => {
  const intent = { size: 5000, where: IN_TNK, balance: "donor" };
  const pruned = { where: [{ col: "cell_type", op: "in", values: ["T"] }], balance: undefined };   // what dataset B applied of it
  // only the size changed on B: the intent keeps its whole filter, not B's pruned one
  const sizeOnly = intentAfterChoice({ intent, spec: { n: 800, seed: 0, where: pruned.where }, nTotal: 30000, defaults: DEFAULTS, effective: pruned });
  assert.deepEqual(sizeOnly, { size: 800, where: IN_TNK, balance: "donor" });
  // the filter changed: the intent becomes what was applied (the user's choice, by hand)
  const edited = intentAfterChoice({ intent, spec: { n: 800, seed: 0, where: [{ col: "cell_type", op: "in", values: ["B"] }] }, nTotal: 30000, defaults: DEFAULTS, effective: pruned });
  assert.deepEqual(edited, { size: 800, where: [{ col: "cell_type", op: "in", values: ["B"] }] });
  // the balance changed alone
  const balanced = intentAfterChoice({ intent: { size: 5000, where: IN_TNK }, spec: { n: 800, seed: 0, balance: "batch", where: IN_TNK }, nTotal: 30000, defaults: DEFAULTS, effective: { where: IN_TNK } });
  assert.deepEqual(balanced, { size: 800, where: IN_TNK, balance: "batch" });
  // the filter removed by hand (every cell, or a spec with no filter): the intent has none
  const cleared = intentAfterChoice({ intent, spec: null, nTotal: 300000, defaults: DEFAULTS, effective: pruned });
  assert.deepEqual(cleared, { size: "all" });
  // nothing in effect before (a dataset opened on every cell): any filter chosen is new
  const fresh = intentAfterChoice({ intent: {}, spec: { n: 1000, seed: 0, where: IN_TNK }, nTotal: 30000, defaults: DEFAULTS, effective: null });
  assert.deepEqual(fresh, { size: 1000, where: IN_TNK });
  // the size rule is sizeAfterChoice's, unchanged
  assert.equal(intentAfterChoice({ intent: { size: 10000 }, spec: null, nTotal: 50000, defaults: DEFAULTS, effective: null }).size, undefined);
});

test("the pre-flight spec: the kept size with the filter and balance, for a number, 'all' and a size never chosen", () => {
  const where = IN_TNK;
  assert.deepEqual(preflightSpec({ size: 5000, where, balance: "donor" }, DEFAULTS), { n: 5000, seed: 0, balance: "donor", where });
  assert.deepEqual(preflightSpec({ size: "all", where, balance: "donor" }, DEFAULTS), { n: null, seed: 0, where }, "balance needs a number of cells: every cell has none");
  assert.deepEqual(preflightSpec({ where }, { ...DEFAULTS, seed: 4 }), { n: 100000, seed: 4, where }, "never chosen: the server's default size and seed");
  assert.deepEqual(preflightSpec({ where }, null), { n: null, seed: 0, where });
  assert.equal(preflightSpec({ size: 5000 }, DEFAULTS), null, "no filter and no balance: the size-only path");
  assert.equal(preflightSpec({}, DEFAULTS), null);
  assert.deepEqual(preflightSpec({ size: 5000, balance: "donor" }, DEFAULTS), { n: 5000, seed: 0, balance: "donor" }, "a balance alone is carried");
});

const REPORT = (o = {}) => ({ dropped: [], missing_values: [], balance: null, empty: false, kept: 1, ...o });
const CTX = { name: "Dataset B", appliedWhere: [{ col: "cell_type", op: "in", values: ["T"] }], intentWhere: IN_TNK, eligible: 180, total: 400, after: 180 };

test("carryNotice: all kept", () => {
  assert.deepEqual(carryNotice(REPORT(), { ...CTX, appliedWhere: IN_TNK }), {
    type: "info", title: "Filter kept", message: "cell_type in {NK, T}: 180 of 400 cells pass."
  });
});

test("carryNotice: partly kept names what was kept and each loss", () => {
  const r = REPORT({ missing_values: [{ col: "cell_type", values: ["NK"], more: 0 }], dropped: [{ col: "batch", op: "in", reason: "no_column" }], kept: 1 });
  assert.deepEqual(carryNotice(r, CTX), {
    type: "warning", title: "Filter partly kept",
    message: "Kept: cell_type in {T}. Not in this dataset: NK (cell_type). No column 'batch' here."
  });
});

test("carryNotice: nothing fits, and zero cells", () => {
  const none = carryNotice(REPORT({ kept: 0, dropped: [{ col: "batch", op: "in", reason: "no_column" }] }), { ...CTX, appliedWhere: [], after: 100000, total: 400000 });
  assert.deepEqual(none, { type: "warning", title: "Filter not kept", message: "No column 'batch' here. Showing 100,000 of 400,000 cells." });
  const zero = carryNotice(REPORT({ empty: true, kept: 1 }), { ...CTX, after: 100000, total: 400000 });
  assert.deepEqual(zero, { type: "warning", title: "Filter not kept", message: "No cell of Dataset B passes cell_type in {NK, T}. Showing 100,000 of 400,000 cells." });
});

test("carryNotice: nothing to say without a report, or with no filter to lose", () => {
  assert.equal(carryNotice(null, CTX), null, "an old server answers without a report");
  assert.equal(carryNotice(REPORT(), { ...CTX, appliedWhere: [], intentWhere: [] }), null, "no filter in the intent, no loss");
});

test("the loss sentences", () => {
  assert.deepEqual(lossSentences(REPORT({ dropped: [{ col: "n_genes", op: ">", reason: "kind" }] }), CTX), ["'n_genes' is not a number column here."]);
  assert.deepEqual(lossSentences(REPORT({ dropped: [{ col: "cell_type", op: "contains", reason: "kind" }] }), CTX), ["'cell_type' is a number column here."]);
  assert.deepEqual(lossSentences(REPORT({ dropped: [{ col: "cell_type", op: "in", reason: "no_cells" }] }), CTX), ["No cell passes cell_type in {NK, T}."]);
  assert.deepEqual(lossSentences(REPORT({ balance: { col: "donor", reason: "no_column" } }), CTX), ["Sampling is uniform: no column 'donor' here."]);
  assert.deepEqual(lossSentences(REPORT({ balance: { col: "donor", reason: "too_many_categories", categories: 80, limit: 64 } }), CTX), ["Sampling is uniform: 'donor' has 80 categories (over 64)."]);
  assert.deepEqual(lossSentences(REPORT({ missing_values: [{ col: "c", values: ["a", "b", "c", "d", "e"], more: 3 }] }), CTX), ["Not in this dataset: a, b, c and 5 more (c)."]);
  assert.deepEqual(lossSentences(REPORT({ missing_values: [{ col: "c", values: ["a", "b"], more: 0 }] }), CTX), ["Not in this dataset: a, b (c)."]);
  assert.deepEqual(lossSentences(REPORT({ dropped: [{ col: "x", op: "any", reason: "group" }] }), CTX), ["A group of conditions does not fit this dataset."]);
});

// ------------------------------------------------------------------ the switch's pre-flight answer (S3)

const { requestFromPreflight, noticeContext } = await load("utils/subset-carry.js");

const PREFLIGHT = (o = {}) => ({
  n: 200, n_total: 400, n_eligible: 250, subset: { n: 200, seed: 0, where: [{ col: "cell_type", op: "in", values: ["T"] }] },
  carry: { dropped: [], missing_values: [{ col: "cell_type", values: ["NK"], more: 0 }], balance: null, empty: false, kept: 1 }, ...o
});

test("the request a switch makes is the pruned subset the server answered with", () => {
  assert.deepEqual(requestFromPreflight(PREFLIGHT()), { request: { n: 200, seed: 0, where: [{ col: "cell_type", op: "in", values: ["T"] }] } });
  assert.deepEqual(requestFromPreflight(PREFLIGHT({ subset: null, n: 400 })), { request: null }, "every cell shown: the request is every cell");
});

test("a server without the carry report, or no answer, takes the size-only path", () => {
  assert.equal(requestFromPreflight(null), null);
  assert.equal(requestFromPreflight({ n: 5, n_total: 5, subset: null }), null, "an old server ignores carry=1 and answers without a report");
});

test("cells the memory guard refuses fall back to the server's default, as the size-only path does", () => {
  assert.deepEqual(requestFromPreflight(PREFLIGHT({ n: 3e7, n_eligible: 3e7, subset: null }), { maxCells: 2e7 }), { request: "auto" });
  assert.deepEqual(requestFromPreflight(PREFLIGHT({ n: 1e6 }), { maxCells: 2e7 }).request.n, 200);
});

test("the notice context is what the reply says: conditions applied, eligible, total, shown", () => {
  const ctx = noticeContext(PREFLIGHT(), { size: 200, where: IN_TNK }, "Dataset B");
  assert.deepEqual(ctx, { name: "Dataset B", appliedWhere: [{ col: "cell_type", op: "in", values: ["T"] }], intentWhere: IN_TNK, eligible: 250, total: 400, after: 200 });
  const none = noticeContext(PREFLIGHT({ subset: null, n: 400, n_eligible: 400 }), { where: IN_TNK }, "B");
  assert.deepEqual([none.appliedWhere, none.after], [[], 400]);
  // and it feeds carryNotice end to end
  assert.deepEqual(carryNotice(PREFLIGHT().carry, ctx), { type: "warning", title: "Filter partly kept", message: "Kept: cell_type in {T}. Not in this dataset: NK (cell_type)." });
});

test("the server's own report shapes read right: no_values, too_many_categories without counts", () => {
  const r = { dropped: [{ col: "cell_type", op: "in", reason: "no_values" }], missing_values: [], balance: { col: "donor", reason: "too_many_categories" }, empty: false, kept: 0 };
  assert.deepEqual(lossSentences(r, {}), ["No value of 'cell_type' is in this dataset.", "Sampling is uniform: 'donor' has too many categories."]);
});

test("a view's filter and balance become the intent; the size stays, and a view without a filter leaves the intent alone", () => {
  const spec = { n: null, seed: 0, where: [{ col: "cell_type", op: "in", values: ["T", "NK"] }] };
  assert.deepEqual(intentAfterView({ size: 500 }, spec), { size: 500, where: [{ col: "cell_type", op: "in", values: ["NK", "T"] }] });
  // the view's filter replaces the one kept, it is not merged into it
  const older = { size: "all", where: [{ col: "age", op: ">", value: 3 }] };
  assert.deepEqual(intentAfterView(older, spec), { size: "all", where: [{ col: "cell_type", op: "in", values: ["NK", "T"] }] });
  assert.equal(intentAfterView(older, { n: null, seed: 0 }), null);
  assert.equal(intentAfterView(older, null), null);
});

// ------------------------------------------------------------------ the dormant parts of a filter (s32)

const { dormantOf, mergeDormant } = await load("utils/subset-carry.js");

const L2_ALL = { col: "L2_cell_type", op: "in", values: ["B", "NK", "Plasma", "T_CD4", "T_CD8", "T_gd", "Treg"] };
const THERE = (levels, columns = ["L2_cell_type"]) => ({ has: (c) => columns.includes(c), levels: (c) => (levels[c] ? new Set(levels[c]) : null) });
const MISSING = ["T_CD4", "T_gd", "Treg"];

test("dormantOf: a condition on the cell names (_index) is never dormant: every dataset has them", () => {
  const names = { col: "_index", op: "in", values: ["c1", "c2"] };
  assert.deepEqual(dormantOf([names], { has: () => false, levels: () => new Set() }), []);
});

test("dormantOf: the values a column lacks, a whole condition on a column the dataset lacks, nothing else", () => {
  const dataset = THERE({ L2_cell_type: ["B", "NK", "Plasma", "T_CD8"] });
  assert.deepEqual(dormantOf([L2_ALL], dataset), [{ col: "L2_cell_type", op: "in", values: MISSING }]);
  const donor = { col: "donor", op: "in", values: ["d1"] };
  assert.deepEqual(dormantOf([L2_ALL, donor], dataset), [{ col: "L2_cell_type", op: "in", values: MISSING }, donor], "no column donor here: dormant whole");
  const group = { any: [{ col: "donor", op: "==", value: 1 }, { col: "L2_cell_type", op: "in", values: ["B"] }] };
  assert.deepEqual(dormantOf([group], dataset), [group], "a group naming a missing column is dormant whole");
  const age = { col: "L2_cell_type", op: ">", value: 3 };
  assert.deepEqual(dormantOf([age], dataset), [], "a column that is there with a non-text condition is not dormant");
  assert.deepEqual(dormantOf([L2_ALL], THERE({})), [], "levels not known (too many to list): the values are taken as present");
  assert.deepEqual(dormantOf(undefined, dataset), []);
  assert.deepEqual(dormantOf([{ col: "L2_cell_type", op: "in", values: ["B", "NK"] }], dataset), [], "a dataset that has them all has nothing dormant");
});

test("mergeDormant: values join the condition on the same column and operator, anything else is added whole", () => {
  const dormant = [{ col: "L2_cell_type", op: "in", values: MISSING }];
  assert.deepEqual(mergeDormant([{ col: "L2_cell_type", op: "in", values: ["NK"] }], dormant), [{ col: "L2_cell_type", op: "in", values: ["NK", ...MISSING] }]);
  assert.deepEqual(mergeDormant([{ col: "L2_cell_type", op: "not_in", values: ["NK"] }], dormant).length, 2, "another operator is another condition");
  assert.deepEqual(mergeDormant(undefined, dormant), dormant);
  const input = [{ col: "L2_cell_type", op: "in", values: ["NK"] }];
  mergeDormant(input, dormant);
  assert.deepEqual(input[0].values, ["NK"], "the filter given is not changed");
});

const onB = { where: [{ col: "L2_cell_type", op: "in", values: ["B", "NK", "Plasma", "T_CD8"] }] };   // what dataset B applied of the whole filter
const WHOLE = { size: "all", where: [{ col: "L2_cell_type", op: "in", values: ["B", "NK", "Plasma", "T_CD4", "T_CD8", "T_gd", "Treg"] }] };
const DORMANT_L2 = [{ col: "L2_cell_type", op: "in", values: MISSING }];
const choose = (where, carry, extra = {}) => intentAfterChoice({ intent: WHOLE, spec: where === null ? null : { n: null, seed: 0, where }, nTotal: 5000, defaults: DEFAULTS, effective: onB, carry, ...extra });

test("Apply on a dataset that lacks values: unticking a present value keeps the dormant ones", () => {
  const out = choose([{ col: "L2_cell_type", op: "in", values: ["NK", "Plasma", "T_CD8"] }], { dormant: DORMANT_L2, before: DORMANT_L2 });
  assert.deepEqual(out.where, [{ col: "L2_cell_type", op: "in", values: ["NK", "Plasma", "T_CD4", "T_CD8", "T_gd", "Treg"] }], "B is out, the three missing ones stay");
});

test("Apply: removing a dormant value in the dialog drops it, and only it", () => {
  const left = [{ col: "L2_cell_type", op: "in", values: ["T_gd", "Treg"] }];
  const out = choose(onB.where, { dormant: left, before: DORMANT_L2 });
  assert.deepEqual(out.where, [{ col: "L2_cell_type", op: "in", values: ["B", "NK", "Plasma", "T_CD8", "T_gd", "Treg"] }], "the filter applied did not change, the dormant parts did");
  const none = choose(onB.where, { dormant: [], before: DORMANT_L2 });
  assert.deepEqual(none.where, onB.where, "all forgotten: the intent is what applies here");
});

test("Apply: a new condition keeps a dormant condition on a column the dataset lacks", () => {
  const donor = { col: "donor", op: "in", values: ["d1", "d2"] };
  const intent = { size: "all", where: [...WHOLE.where, donor] };
  const effective = onB;
  const out = intentAfterChoice({ intent, spec: { n: null, seed: 0, where: [...onB.where, { col: "score", op: ">", value: 3 }] }, nTotal: 5000, defaults: DEFAULTS, effective,
    carry: { dormant: [...DORMANT_L2, donor], before: [...DORMANT_L2, donor] } });
  assert.deepEqual(out.where.map((c) => c.col).sort(), ["L2_cell_type", "donor", "score"]);
  assert.deepEqual(out.where.find((c) => c.col === "donor"), donor);
  assert.deepEqual(out.where.find((c) => c.col === "L2_cell_type").values, ["B", "NK", "Plasma", "T_CD4", "T_CD8", "T_gd", "Treg"]);
});

test("Apply: Every cell is an explicit no filter and clears the dormant parts too", () => {
  const out = choose(null, { dormant: DORMANT_L2, before: DORMANT_L2 });
  assert.equal(out.where, undefined);
  assert.equal(out.size, "all");
  const noConditions = intentAfterChoice({ intent: WHOLE, spec: { n: 800, seed: 0 }, nTotal: 5000, defaults: DEFAULTS, effective: onB, carry: { dormant: [], before: DORMANT_L2 } });
  assert.equal(noConditions.where, undefined, "every condition removed and the dormant parts forgotten: no filter");
});

test("Apply: a size-only change keeps the whole intent, and no carry replaces as before", () => {
  const sizeOnly = choose(onB.where, { dormant: DORMANT_L2, before: DORMANT_L2 }, { spec: { n: 800, seed: 0, where: onB.where } });
  assert.deepEqual(sizeOnly.where, WHOLE.where, "nothing of the filter changed: the intent's filter is as it was");
  assert.equal(sizeOnly.size, 800);
  const replaced = choose([{ col: "L2_cell_type", op: "in", values: ["B"] }], null);
  assert.deepEqual(replaced.where, [{ col: "L2_cell_type", op: "in", values: ["B"] }], "without the dialog's carry, the applied filter is the intent");
});

test("the stage frame neither reads nor writes the user's kept filter", () => {
  const stored = new Map([[subsetSizeKey("http://x", "local"), JSON.stringify({ where: [{ col: "a", op: "in", values: ["b"] }] })]]);
  const storage = { getItem: k => stored.get(k) ?? null, setItem: (k, v) => stored.set(k, String(v)), removeItem: k => stored.delete(k) };
  const page = { querySelector: () => null };
  const stage = { querySelector: sel => (sel === 'meta[name="annzarro-stage"]' ? {} : null) };
  const before = JSON.stringify([...stored]);
  for (const [doc, framed] of [[page, false], [stage, true]]) {
    globalThis.window = { sessionStorage: storage, location: { origin: "http://x" } };
    globalThis.document = doc;
    assert.equal(inStage(doc), framed);
    const read = loadKept("");
    assert.deepEqual(Object.keys(read), framed ? [] : ["where"], framed ? "a stage frame sees no filter" : "a page sees its own");
    saveKept("", { size: 5 });
    assert.equal(JSON.stringify([...stored]) !== before, !framed, framed ? "nothing was written" : "the page's save is kept");
    stored.clear();
    stored.set(subsetSizeKey("http://x", "local"), JSON.stringify({ where: [{ col: "a", op: "in", values: ["b"] }] }));
  }
  delete globalThis.window;
  delete globalThis.document;
});
