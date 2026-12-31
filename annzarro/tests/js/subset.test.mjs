// The cell subset in the browser (static/js/utils/subset.js): the spec and
// its wire form, what deep links carry, what the header says, and which
// cell-table filters can be applied to every cell.
//
// Run: `node --test annzarro/tests/js/subset.test.mjs`. Also driven by the
// pytest wrapper test_js_panels.py.
import assert from "node:assert/strict";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const load = (rel) => import(pathToFileURL(path.resolve(__dirname, "../../../static/js", rel)).href);

const {
  unreadFilterWords, canonicalSubset, describeCondition, subsetParam, normalizeViewSubset, sameSubset, describeSubset,
  searchBuilderToWhere, MAX_SEED, opsFor, SUBSET_OPS
} = await load("utils/subset.js");
const { normalizeView } = await load("utils/deeplink.js");

test("canonical spec: fixed key order, defaults, sorted unique text values", () => {
  assert.deepEqual(canonicalSubset({ seed: 3, n: 10 }), { n: 10, seed: 3 });
  assert.deepEqual(canonicalSubset({ n: 5 }), { n: 5, seed: 0 });
  assert.deepEqual(
    canonicalSubset({ n: null, where: [{ col: "c", op: "in", values: ["b", "a", "b", 3] }] }),
    { n: null, seed: 0, where: [{ col: "c", op: "in", values: ["3", "a", "b"] }] });
  assert.deepEqual(
    canonicalSubset({ n: 1, where: [{ col: "x", op: "between", value: ["9", 2] }] }).where,
    [{ col: "x", op: "between", value: [2, 9] }]);
  assert.equal(subsetParam({ seed: 1, n: 2 }), '{"n":2,"seed":1}');
  assert.equal(subsetParam(null), "all");
  assert.equal(canonicalSubset(null), null);
});

test("malformed specs are refused with a sentence", () => {
  for (const bad of [{ n: 0 }, { n: 1.5 }, { n: "10" }, { n: 5, seed: -1 }, { n: 5, seed: MAX_SEED + 1 },
                     { n: null, balance: "g" }, { n: 5, where: [{ col: "x", op: ">", value: "" }] },
                     { n: 5, where: [{ col: "x", op: "in", values: [] }] },
                     { n: 5, where: [{ op: "in", values: ["a"] }] }, { n: 5, where: [{ col: "x", op: "~" }] }]) {
    assert.throws(() => canonicalSubset(bad), Error, JSON.stringify(bad));
  }
});

test("deep links: absent stays absent, null is every cell, junk is dropped", () => {
  assert.equal(normalizeViewSubset(undefined), undefined);
  assert.equal(normalizeViewSubset(null), null);
  assert.equal(normalizeViewSubset("all"), null);
  assert.equal(normalizeViewSubset({ n: -4 }), undefined);
  assert.deepEqual(normalizeViewSubset({ seed: 2, n: 7 }), { n: 7, seed: 2 });

  assert.equal("subset" in normalizeView({ constants: {} }), false);
  assert.equal(normalizeView({ subset: null }).subset, null);
  assert.deepEqual(normalizeView({ subset: { n: 100000, seed: 0 } }).subset, { n: 100000, seed: 0 });
  assert.equal("subset" in normalizeView({ subset: { n: "lots" } }), false);
});

test("sameSubset compares meaning, not spelling", () => {
  assert.ok(sameSubset({ seed: 0, n: 5 }, { n: 5 }));
  assert.ok(sameSubset(null, "all"));
  assert.ok(!sameSubset({ n: 5 }, { n: 5, seed: 1 }));
  assert.ok(!sameSubset(null, { n: 5 }));
});

test("header text: counts, seed, filter, and every cell", () => {
  const info = { subset: { n: 100000, seed: 0 }, n: 100000, n_total: 1160000, n_eligible: 1160000 };
  const d = describeSubset(info);
  assert.equal(d.count, "100,000 of 1,160,000");
  assert.equal(d.badge, "Subset · seed 0");
  assert.ok(d.active);
  assert.match(d.title, /Showing 100,000 of 1,160,000 cells \(seed 0\)/);

  const filtered = describeSubset({ subset: { n: 10, seed: 4, balance: "batch",
    where: [{ col: "cluster", op: "in", values: ["3", "5"] }] }, n: 10, n_total: 500, n_eligible: 42 });
  assert.match(filtered.title, /seed 4, balanced by batch, cluster in \{3, 5\}/);
  assert.match(filtered.title, /42 cells pass the filter/);
  // the balance and the filter are in the badge itself, not only its tooltip
  assert.equal(filtered.badge, "Subset · seed 4 · balanced by batch · filtered");
  assert.deepEqual(filtered.badgeParts, ["Subset", "seed 4", "balanced by batch", "filtered"]);
  const balanced = describeSubset({ subset: { n: 100000, seed: 0, balance: "cell_line_id" }, n: 100000, n_total: 95624334, n_eligible: 95624334 });
  assert.equal(balanced.badge, "Subset · seed 0 · balanced by cell_line_id");

  const all = describeSubset({ subset: null, n: 8090, n_total: 8090 });
  assert.equal(all.count, "8,090");
  assert.equal(all.badge, "All cells");
  assert.ok(!all.active);
  assert.equal(describeSubset(null, 12).count, "12");
});

const COLS = [{ type: "obs", key: "cluster" }, { type: "obs", key: "n counts" },
              { type: "obsm", key: "X_umap", column: "0" }, { type: "obs", key: "doublet" },
              { type: "obs", key: "drug" }];
const KEY = (c) => `${c.type}_${c.key}_${c.column || "main"}`.replace(/\s+/g, "_");
const sb = (condition, data, value, type = "string") =>
  ({ condition, data, origData: `obs_${data.replace(/\s+/g, "_")}_main`, type, value: value === undefined ? [] : value });

test("a cell table's AND filter on obs columns becomes subset conditions", () => {
  const details = { logic: "AND", criteria: [
    { condition: "=", data: "cluster", origData: "obs_cluster_main", type: "string", value: ["5"] },
    { condition: "between", data: "n counts", origData: "obs_n_counts_main", type: "num", value: ["10", "20"] },
    { condition: ">=", data: "n counts", origData: "obs_n_counts_main", type: "num", value: ["3"] },
    { condition: "=", data: "doublet", origData: "obs_doublet_main", type: "string", value: ["No"] },
    { condition: ">", data: "X_umap:0", origData: "obsm_X_umap_0", type: "num", value: ["1"] },
    { condition: "!between", data: "n counts", origData: "obs_n_counts_main", type: "num", value: ["1", "2"] },
    { logic: "OR", criteria: [] }
  ] };
  const { where, unsupported } = searchBuilderToWhere(details, COLS, KEY, new Set(["doublet"]));
  assert.deepEqual(where, [
    { col: "cluster", op: "in", values: ["5"] },
    { col: "n counts", op: "between", value: [10, 20] },
    { col: "n counts", op: ">=", value: 3 },
    { col: "doublet", op: "in", values: ["false"] },
    { any: [{ col: "n counts", op: "<", value: 1 }, { col: "n counts", op: ">", value: 2 }] }
  ]);
  // the umap column is reported; an empty group is just nothing
  assert.equal(unsupported.length, 1);
  assert.ok(unsupported.some(u => /X_umap/.test(u)));
});

test("every SearchBuilder text condition has a subset op, with the text as typed", () => {
  const cases = [["contains", "contains"], ["!contains", "not_contains"], ["starts", "starts_with"],
                 ["!starts", "not_starts_with"], ["ends", "ends_with"], ["!ends", "not_ends_with"]];
  for (const [condition, op] of cases) {
    const r = searchBuilderToWhere({ logic: "AND", criteria: [sb(condition, "drug", ["Mab"])] }, COLS, KEY);
    assert.deepEqual(r, { where: [{ col: "drug", op, value: "Mab" }], unsupported: [] }, condition);
    // and the spec carrying it is valid on the wire
    assert.deepEqual(canonicalSubset({ n: null, where: r.where }).where, r.where);
  }
  const e = searchBuilderToWhere({ logic: "AND", criteria: [sb("null", "drug"), sb("!null", "cluster")] }, COLS, KEY);
  assert.deepEqual(e.where, [{ col: "drug", op: "empty" }, { col: "cluster", op: "not_empty" }]);
  assert.deepEqual(e.unsupported, []);
});

test("text conditions with nothing to apply are reported, not copied", () => {
  const r = searchBuilderToWhere({ logic: "AND", criteria: [
    sb("contains", "drug", [""]), sb("contains", "doublet", ["y"]), sb("contains", "drug", ["x".repeat(201)])] },
    COLS, KEY, new Set(["doublet"]));
  assert.deepEqual(r.where, []);
  assert.equal(r.unsupported.length, 3);
  assert.ok(r.unsupported.every(u => /^(drug|doublet) contains \(/.test(u)), r.unsupported.join("|"));
});

test("numbers stored as text are sent to be read as numbers, and columns of numbers as before", () => {
  const texts = new Set(["cluster", "drug", "doublet"]);
  const copy = (criteria, logic = "AND") => searchBuilderToWhere({ logic, criteria }, COLS, KEY, new Set(["doublet"]), texts);
  const num = (condition, data, ...value) => sb(condition, data, value, "num");
  for (const [condition, op] of [["=", "=="], ["!=", "!="], ["<", "<"], ["<=", "<="], [">", ">"], [">=", ">="]]) {
    const r = copy([num(condition, "cluster", "01"), num(condition, "n counts", "1")]);
    assert.deepEqual(r, { where: [{ col: "cluster", op, value: 1, as: "number" }, { col: "n counts", op, value: 1 }], unsupported: [] });
    assert.equal(JSON.stringify(canonicalSubset({ n: null, where: r.where }).where), JSON.stringify(r.where), "on the wire as the server writes it");
  }
  assert.deepEqual(copy([num("between", "cluster", "3", "1")]).where, [{ col: "cluster", op: "between", value: [3, 1], as: "number" }]);
  assert.deepEqual(copy([num("!between", "cluster", "3", "1")]).where,
    [{ any: [{ col: "cluster", op: "<", value: 1, as: "number" }, { col: "cluster", op: ">", value: 3, as: "number" }] }]);
  // "5%" is a number to the table and not to the server: said, not copied as a filter that passes no cell
  const signs = copy([sb("<", "drug", ["5"], "num-fmt")]);
  assert.deepEqual(signs.where, []);
  assert.match(signs.unsupported[0], /drug < \(numbers stored as text with other signs/);
  // `as` is of a number condition alone
  assert.deepEqual(canonicalSubset({ n: null, where: [{ col: "a", op: "in", values: ["1"], as: "number" }] }).where, [{ col: "a", op: "in", values: ["1"] }]);
});

test("Not keeps a cell without a value where the table does: in text and Yes/No columns, not in dates", () => {
  const copy = (criteria, logic = "AND") => searchBuilderToWhere({ logic, criteria }, COLS, KEY, new Set(["doublet"]));
  const not = (col, v) => ({ col, op: "not_in", values: [v] }), empty = (col) => ({ col, op: "empty" });
  assert.deepEqual(copy([sb("!=", "drug", ["T"])]).where, [{ any: [not("drug", "T"), empty("drug")] }]);
  assert.deepEqual(copy([sb("!=", "doublet", ["Yes"])]).where, [{ any: [not("doublet", "true"), empty("doublet")] }]);
  assert.deepEqual(copy([sb("!=", "drug", ["2024-02-05"], "date")]).where, [not("drug", "2024-02-05"), { col: "drug", op: "not_empty" }]);   // both joined by the AND they are in
  // in an OR it joins the OR and needs no group of its own
  const or = copy([sb("!=", "drug", ["T"]), sb("=", "cluster", ["3"])], "OR");
  assert.deepEqual(or.where, [{ any: [not("drug", "T"), empty("drug"), { col: "cluster", op: "in", values: ["3"] }] }]);
  // where the server would refuse the depth it is reported, not sent
  const inner = { logic: "OR", criteria: [sb("=", "cluster", ["1"]), { logic: "AND", criteria: [sb("!=", "drug", ["T"]), sb("=", "cluster", ["2"])] }] };
  const deep = copy([inner, sb("=", "cluster", ["3"])]);
  assert.match(deep.unsupported.join("|"), /drug != \(in a group of conditions nested this deep\)/);
  // a member lost from an AND only widens the filter, so the rest of it is copied
  const one = (v) => ({ col: "cluster", op: "in", values: [v] });
  assert.deepEqual(deep.where, [{ any: [one("1"), one("2")] }, one("3")]);
});

test("a date condition is copied only where every date is written as it is typed", () => {
  const copy = (condition, odd) => searchBuilderToWhere({ logic: "AND", criteria: [sb(condition, "drug", ["2024-02-05"], "date")] },
    COLS, KEY, new Set(), new Set(["drug"]), new Set(odd));
  for (const condition of ["=", "!="]) {
    const r = copy(condition, ["drug"]);
    assert.deepEqual(r.where, [], condition);
    assert.match(r.unsupported[0], /not all its dates are written as YYYY-MM-DD/);
    assert.deepEqual(copy(condition, ["cluster"]).unsupported, [], "another column's dates do not matter");
  }
});

test("a group of which nothing can be copied is lost, and gives up the OR it is in", () => {
  const lost = { condition: ">", data: "X_umap:0", origData: "obsm_X_umap_0", type: "num", value: ["1"] };
  const kept = sb("=", "cluster", ["1"]);
  const copy = (logic, ...criteria) => searchBuilderToWhere({ logic, criteria }, COLS, KEY);
  const group = (...criteria) => ({ logic: "AND", criteria });
  assert.deepEqual(copy("OR", kept, group(lost, lost)).where, []);
  assert.deepEqual(copy("AND", { logic: "OR", criteria: [kept, group(lost)] }).where, []);
  // in an AND the rest is copied, as a wider filter; so is an OR whose group keeps a member
  assert.deepEqual(copy("AND", kept, group(lost)).where, [{ col: "cluster", op: "in", values: ["1"] }]);
  assert.equal(copy("OR", kept, group(lost, sb("=", "drug", ["a"]))).where[0].any.length, 2);
  // a group with no condition in it filters nothing and loses nothing
  assert.equal(copy("OR", kept, group()).where.length, 1);
});

test("OR and nested groups translate, up to two deep", () => {
  const or = searchBuilderToWhere({ logic: "OR", criteria: [sb("contains", "drug", ["a"]), sb("=", "cluster", ["3"])] }, COLS, KEY);
  assert.deepEqual(or, { where: [{ any: [{ col: "drug", op: "contains", value: "a" },
                                         { col: "cluster", op: "in", values: ["3"] }] }], unsupported: [] });
  const nested = searchBuilderToWhere({ logic: "AND", criteria: [
    sb("!contains", "drug", ["b"]),
    { logic: "OR", criteria: [sb("starts", "drug", ["c"]), { logic: "AND", criteria: [sb("null", "drug"), sb(">", "n counts", ["2"], "num")] }] }] },
    COLS, KEY);
  assert.deepEqual(nested.where, [
    { col: "drug", op: "not_contains", value: "b" },
    { any: [{ col: "drug", op: "starts_with", value: "c" },
            { all: [{ col: "drug", op: "empty" }, { col: "n counts", op: ">", value: 2 }] }] }]);
  assert.deepEqual(nested.unsupported, []);
  assert.deepEqual(canonicalSubset({ n: null, where: nested.where }).where, nested.where);

  // a third level of groups is past what the server takes
  const deep = { logic: "AND", criteria: [{ logic: "AND", criteria: [{ logic: "AND", criteria: [
    { logic: "AND", criteria: [sb("=", "cluster", ["1"])] }] }] }] };
  const d = searchBuilderToWhere(deep, COLS, KEY);
  assert.deepEqual(d.where, []);
  assert.match(d.unsupported[0], /nested more than 2 deep/);
  assert.throws(() => canonicalSubset({ n: null, where: [{ all: [{ all: [{ all: [{ col: "a", op: "empty" }] }] }] }] }), /nest at most 2/);
});

test("an OR with a condition that cannot be applied is not copied at all", () => {
  const r = searchBuilderToWhere({ logic: "OR", criteria: [
    sb("contains", "drug", ["a"]), { condition: ">", data: "X_umap:0", origData: "obsm_X_umap_0", type: "num", value: ["1"] }] },
    COLS, KEY);
  // dropping one side of an OR would keep fewer cells than the table does
  assert.deepEqual(r.where, []);
  assert.match(r.unsupported[0], /X_umap/);
  // the same loss in an AND only keeps more cells, so the rest is copied
  const and = searchBuilderToWhere({ logic: "AND", criteria: [
    sb("contains", "drug", ["a"]), { condition: ">", data: "X_umap:0", origData: "obsm_X_umap_0", type: "num", value: ["1"] }] },
    COLS, KEY);
  assert.equal(and.where.length, 1);
});

test("conditions read back in words", () => {
  assert.equal(describeCondition({ col: "drug", op: "contains", value: "mab" }), 'drug contains "mab"');
  assert.equal(describeCondition({ col: "drug", op: "empty" }), "drug is empty");
  assert.equal(describeCondition({ any: [{ col: "a", op: "empty" }, { all: [{ col: "b", op: "not_empty" }, { col: "c", op: ">", value: 1 }] }] }),
    "a is empty or (b is not empty and c > 1)");
});

test("a spec too long for a request line is refused before it is sent", () => {
  const values = Array.from({ length: 150 }, (_, i) => `cell_type_${i}`);
  assert.throws(() => canonicalSubset({ n: 5, where: [{ col: "c", op: "in", values }] }), /characters long/);
});

// ------------------------------------------------------------------ the badge says what the intent holds back (keep-growth-guard S2)

test("the tooltip says when the filter kept is wider than the one applied", () => {
  const info = { subset: { n: 200, seed: 0, where: [{ col: "cell_type", op: "in", values: ["T"] }] }, n: 200, n_total: 400, n_eligible: 250 };
  const intent = { size: 200, where: [{ col: "cell_type", op: "in", values: ["NK", "T"] }, { col: "batch", op: "in", values: ["b1"] }], balance: "donor" };
  const same = describeSubset(info, null, 200, { size: 200, where: info.subset.where });
  assert.ok(!same.title.includes("Your filter also names"), "what is kept is what is applied: no extra line");
  const wider = describeSubset(info, null, 200, intent);
  assert.match(wider.title, /\nYour filter also names batch and donor; it applies again on a dataset that has it\.\n/);
  assert.equal(describeSubset(info, null, 200).title, same.title, "no intent given: the tooltip is as it was");
  // every cell shown, an intent with a filter that did not apply at all
  const all = describeSubset({ subset: null, n: 400, n_total: 400 }, null, 200, { size: 200, where: [{ col: "batch", op: "in", values: ["b1"] }] });
  assert.match(all.title, /Your filter also names batch; it applies again on a dataset that has it\./);
  const three = describeSubset(info, null, 200, { where: [{ any: [{ col: "a", op: "empty" }, { col: "b", op: "empty" }] }, { col: "c", op: "empty" }] });
  assert.match(three.title, /also names a, b and c;/, "columns of a group count; three are joined with a comma and and");
});

// P1: an unfinished bound is missing, not 0 (the dialog read an empty box as 0: "0 <= score <= 2000")
test("between with a missing bound throws and is marked incomplete", () => {
  const between = (value) => () => canonicalSubset({ n: 1, where: [{ col: "score", op: "between", value }] });
  for (const value of [["", ""], [2000, ""], ["", 2000], [null, 5], [undefined, 5], [" ", "3"], ["4"], [], undefined, "7"]) {
    assert.throws(between(value), (e) => e.incomplete === true && /between needs two numbers/.test(e.message), JSON.stringify(value));
  }
  assert.throws(between(["a", 3]), (e) => !e.incomplete && /between needs two numbers/.test(e.message));
  assert.deepEqual(canonicalSubset({ n: 1, where: [{ col: "s", op: "between", value: ["0", 0] }] }).where, [{ col: "s", op: "between", value: [0, 0] }]);
  assert.deepEqual(canonicalSubset({ n: 1, where: [{ col: "s", op: "between", value: [3, "2.5"] }] }).where, [{ col: "s", op: "between", value: [2.5, 3] }]);
});

test("an empty value, text or number is incomplete and names the condition's index", () => {
  for (const cond of [{ col: "c", op: "in", values: [] }, { col: "c", op: "contains", value: "" }, { col: "c", op: ">", value: "" },
    { col: "c", op: ">", value: "  " }, { col: "c", op: "==", value: null }]) {
    assert.throws(() => canonicalSubset({ n: 1, where: [{ col: "k", op: "empty" }, cond] }), (e) => e.incomplete === true && e.conditionIndex === 1, JSON.stringify(cond));
  }
  assert.throws(() => canonicalSubset({ n: 1, where: [{ col: "c", op: ">", value: "abc" }] }), (e) => !e.incomplete);
  assert.deepEqual(canonicalSubset({ n: 1, where: [{ col: "c", op: ">", value: "0" }] }).where, [{ col: "c", op: ">", value: 0 }]);
});

// P2: the operators that fit a column
test("opsFor: list and text operators for categories, strings and booleans, number operators for numbers", () => {
  const names = (type) => opsFor(type).map(o => o.op);
  for (const type of ["categorical", "bool", "object", "string-array", "nullable-boolean", "other"]) {
    const ops = names(type);
    assert.ok(ops.includes("in") && ops.includes("contains") && ops.includes("empty"), type);
    assert.ok(!ops.includes(">") && !ops.includes("between"), type);
    assert.equal(ops[0], "in");
  }
  for (const type of ["float64", "int32", "uint8", "float32", "nullable-integer"]) {
    const ops = names(type);
    assert.deepEqual(ops.filter(o => o !== "empty" && o !== "not_empty"), [">", ">=", "<", "<=", "==", "!=", "between"], type);
    assert.ok(ops.includes("empty") && ops.includes("not_empty"), type);
    assert.equal(ops[0], ">", type);
    assert.ok(!ops.includes("in") && !ops.includes("contains"), type);
  }
  assert.deepEqual(opsFor(""), SUBSET_OPS);
  assert.deepEqual(opsFor(undefined), SUBSET_OPS);
});

test("opsFor: a category column whose levels are all numbers takes the number operators too", () => {
  const names = opsFor("categorical", true).map(o => o.op);
  assert.ok(names.includes("in") && names.includes("contains") && names.includes(">") && names.includes("between") && names.includes("empty"));
  assert.ok(!opsFor("categorical").map(o => o.op).includes(">"));
  assert.ok(!opsFor("float64", true).map(o => o.op).includes("in"));
});

test('a filter that cannot be read, whole or in part, is marked in the view and said', () => {
    const is = { col: 'donor', op: 'in', values: ['7'] };
    const said = (subset) => unreadFilterWords(normalizeView({ v: 1, subset }), 'link', null)[0];
    const marked = (subset) => said(subset) && (said(subset).startsWith('A part') ? 'part' : 'all');
    for (const subset of ['donor_7', { where: [{ key: 'donor', op: 'in', values: ['7'] }] }, { where: [{ ...is, op: 'matches' }] }, { conditions: [is] }, { n: null, where: is }]) {
        assert.equal(marked(subset), 'all', JSON.stringify(subset));
    }
    for (const subset of [{ where: [is], within: 3 }, { where: [{ ...is, negate: true }] }, { n: 10, balanced: 'donor' }, { where: [{ any: [is], all: [is] }] }, { n: 10, where: is }]) {
        assert.equal(marked(subset), 'part', JSON.stringify(subset));
    }
    for (const subset of [undefined, null, 'all', {}, { n: 5, seed: 1, balance: 'donor', where: [is], part: 1 }, { n: null, where: [{ any: [is, { ...is, value: null }] }] }]) {
        assert.equal(marked(subset), undefined, JSON.stringify(subset));
    }
    const twice = normalizeView(normalizeView({ v: 1, subset: 'donor_7' }));
    assert.deepEqual([unreadFilterWords(twice, 'link', null).length, 'subset' in twice], [1, false], 'a view read twice still says it');
    const kept = JSON.parse(JSON.stringify(twice));                // as a set, a link or the last session keeps it
    assert.deepEqual([Object.keys(twice), unreadFilterWords(normalizeView(kept), 'link', null)], [['v'], []], 'the mark is the page\'s own and does not travel');
    assert.deepEqual(unreadFilterWords(normalizeView({ v: 1, filterUnread: 'all' }), 'link', null), [], 'nor is one believed that comes in');
    assert.deepEqual(unreadFilterWords(normalizeView({ v: 1, subset: { where: 'x' } }), 'link', null), ['The filter of this link could not be read, so all cells are shown.']);
    assert.deepEqual(unreadFilterWords(normalizeView({ v: 1, subset: { where: 'x' } }), 'view', { n: 100 }), ['The filter of this view could not be read, so it is not applied.']);
    assert.deepEqual(unreadFilterWords(normalizeView({ v: 1, subset: { n: 5, within: 3 } }), 'link', { n: 100 }), ['A part of the filter of this link could not be read, so other cells may be shown than it says.']);
    assert.deepEqual(unreadFilterWords({}, 'link', null), []);
});
