import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const { FILTER_ABOVE, ROW_HEIGHT, VISIBLE_ROWS, OVERSCAN, queryTerms, hitRanges, filterRows, stepActive, windowOf, scrollToCenter,
  scrollToNearest, opensOn, eligible } = await import("../../../static/js/ui/select-filter.js");

const opt = (text, extra = {}) => ({ type: "option", index: 0, value: text, text, lower: text.toLowerCase(), alt: "", altLower: "",
  inGroup: false, disabled: false, title: text, placeholder: false, ...extra });
const grp = (label) => ({ type: "group", label });
const names = (rows) => rows.map((r) => (r.type === "group" ? `[${r.label}]` : r.text));

test("queryTerms trims, splits at white space, lowercases and drops empties", () => {
  assert.deepEqual(queryTerms("  Pca   1 "), ["pca", "1"]);
  assert.deepEqual(queryTerms(""), []);
  assert.deepEqual(queryTerms(undefined), []);
});

test("hitRanges: one term, two terms in either order, a term twice, overlap merged", () => {
  assert.deepEqual(hitRanges("is_landmarks_v2", ["land"]), [[3, 7]]);
  assert.deepEqual(hitRanges("X_pca.1", ["pca", "1"]), [[2, 5], [6, 7]]);
  assert.deepEqual(hitRanges("X_pca.1", ["1", "pca"]), [[2, 5], [6, 7]]);
  assert.deepEqual(hitRanges("abab", ["ab"]), [[0, 4]]);
  assert.deepEqual(hitRanges("landmark", ["land", "dmar"]), [[0, 7]]);
});

test("hitRanges: regex characters are literal; case folds; no hit is null; no terms is []", () => {
  for (const [text, term] of [["a.b", "."], ["a(b", "("], ["a[b", "["], ["a*b", "*"], ["a-b", "-"], ["a_b", "_"]]) {
    assert.equal(hitRanges(text, [term]).length, 1, term);
  }
  assert.equal(hitRanges("axb", ["."]), null);
  assert.deepEqual(hitRanges("LandMark", ["landmark"]), [[0, 8]]);
  assert.equal(hitRanges("abc", ["abd"]), null);
  assert.equal(hitRanges("abc", ["a", "z"]), null);
  assert.deepEqual(hitRanges("abc", []), []);
});

test("filterRows keeps the order, the count and drops what misses", () => {
  const e = [opt("b_land"), opt("a"), opt("land_c")];
  const r = filterRows(e, "land");
  assert.deepEqual(names(r.rows), ["b_land", "land_c"]);
  assert.equal(r.count, 2);
  assert.equal(r.total, 3);
  assert.deepEqual(r.rows[0].ranges, [[2, 6]]);
});

test("filterRows: a heading is kept only with a hit under it; entries after the group are not under it", () => {
  const e = [opt("top"), grp("G1"), opt("apple", { inGroup: true }), grp("G2"), opt("pear", { inGroup: true }), opt("loose")];
  assert.deepEqual(names(filterRows(e, "").rows), ["top", "[G1]", "apple", "[G2]", "pear", "loose"]);
  assert.deepEqual(names(filterRows(e, "pea").rows), ["[G2]", "pear"]);
  assert.deepEqual(names(filterRows(e, "loo").rows), ["loose"]);
});

test("filterRows: disabled kept and flagged; a hit by alt only; the placeholder dropped under a filter", () => {
  const e = [opt("Choose", { value: "", placeholder: true }), opt("x_1", { disabled: true }), opt("zeta", { alt: "Alpha", altLower: "alpha" })];
  assert.equal(filterRows(e, "").rows.length, 3);
  const d = filterRows(e, "x_");
  assert.deepEqual(names(d.rows), ["x_1"]);
  assert.equal(d.rows[0].disabled, true);
  const a = filterRows(e, "alph");
  assert.deepEqual(names(a.rows), ["zeta"]);
  assert.equal(a.rows[0].viaAlt, true);
  assert.deepEqual(a.rows[0].ranges, []);
  assert.equal(filterRows(e, "choo").count, 0);
});

test("filterRows reads each entry once: one pass over 5,000", () => {
  let reads = 0;
  const e = Array.from({ length: 5000 }, (_, i) => {
    const t = `col_${i}`;
    return { ...opt(t), get lower() { reads++; return t; } };
  });
  const r = filterRows(e, "col_49");
  assert.equal(r.count, 111);
  assert.equal(reads - r.rows.length, 5000);      // one read per entry; copying each hit into its row reads it once more
});

test("filterRows costs the same per entry at 10x the entries (linear)", () => {
  // Equal total work at both sizes (500 x 150 runs, 5000 x 15), timed in turn, so a busy moment of the machine falls on both; the fastest
  // of each is compared. The ratio does not depend on the machine's speed, as an absolute bound does. Measured:
  // 1.2 as it is, 4 when every entry searches the whole list.
  const sizes = [[500, 150], [5000, 15]].map(([n, runs]) => ({ n, runs, e: Array.from({ length: n }, (_, i) => opt(`gene_${i}_x`)), fastest: Infinity }));
  for (let rep = 0; rep < 12; rep++) {
    for (const size of sizes) {
      const t0 = performance.now();
      for (let i = 0; i < size.runs; i++) filterRows(size.e, "gene 7");
      if (rep >= 2) size.fastest = Math.min(size.fastest, performance.now() - t0);      // the first two warm up the compiled code
    }
  }
  const [small, large] = sizes.map((size) => size.fastest / (size.n * size.runs));
  const ratio = large / small;
  assert.ok(ratio < 2.5, `per entry, 5000 entries cost ${ratio.toFixed(2)}x 500 (1.2 is usual, 4 is a search of the whole list per entry)`);
});

test("stepActive steps over disabled rows and headings, stops at both ends, pages, and starts from none", () => {
  const rows = [grp("G"), opt("a"), opt("b", { disabled: true }), opt("c"), grp("H"), opt("d")];
  assert.equal(stepActive(rows, -1, "ArrowDown"), 1);
  assert.equal(stepActive(rows, 1, "ArrowDown"), 3);
  assert.equal(stepActive(rows, 3, "ArrowDown"), 5);
  assert.equal(stepActive(rows, 5, "ArrowDown"), 5);
  assert.equal(stepActive(rows, 1, "ArrowUp"), 1);
  assert.equal(stepActive(rows, -1, "ArrowUp"), 5);
  assert.equal(stepActive(rows, 5, "ArrowUp"), 3);
  assert.equal(stepActive(rows, 3, "Home"), 1);
  assert.equal(stepActive(rows, 1, "End"), 5);
  assert.equal(stepActive(rows, 1, "PageDown"), 5);
  assert.equal(stepActive(rows, 5, "PageUp"), 1);
  assert.equal(stepActive(rows, 3, "x"), 3);
  assert.equal(stepActive([grp("G"), opt("a", { disabled: true })], -1, "ArrowDown"), -1);
  const long = Array.from({ length: 40 }, (_, i) => opt(`r${i}`));
  assert.equal(stepActive(long, 0, "PageDown"), 10);
  assert.equal(stepActive(long, 35, "PageDown"), 39);
});

test("windowOf and scrollToCenter over 5,000 rows", () => {
  const view = Math.round(VISIBLE_ROWS * ROW_HEIGHT);
  const total = 5000;
  for (const top of [0, 2500 * ROW_HEIGHT, total * ROW_HEIGHT - view]) {
    const w = windowOf(top, view, total);
    assert.ok(w.end - w.start <= Math.ceil(view / ROW_HEIGHT) + 1 + 2 * OVERSCAN, `${top}: ${w.end - w.start}`);
    assert.ok(w.start >= 0 && w.end <= total);
  }
  assert.equal(windowOf(0, view, total).start, 0);
  assert.equal(windowOf(total * ROW_HEIGHT - view, view, total).end, total);
  assert.deepEqual(windowOf(0, 100, 2), { start: 0, end: 2 });
  assert.equal(scrollToCenter(0, view, total), 0);
  assert.equal(scrollToCenter(total - 1, view, total), total * ROW_HEIGHT - view);
  const mid = scrollToCenter(2500, view, total);
  assert.ok(Math.abs(mid + view / 2 - (2500 * ROW_HEIGHT + ROW_HEIGHT / 2)) < 1);
  assert.equal(scrollToCenter(1, 1000, 3), 0);
  assert.equal(scrollToNearest(5, 0, 100), 5 * ROW_HEIGHT + ROW_HEIGHT - 100);
  assert.equal(scrollToNearest(0, 200, 100), 0);
  assert.equal(scrollToNearest(8, 200, 100), 200);
});

test("opensOn: the keys of the design, with and without macOS", () => {
  const k = (key, extra = {}) => ({ key, ...extra });
  for (const mac of [true, false]) {
    for (const key of [" ", "Enter", "F4"]) assert.deepEqual(opensOn(k(key), { mac }), { text: "" }, key);
    assert.deepEqual(opensOn(k("ArrowDown", { altKey: true }), { mac }), { text: "" });
    assert.deepEqual(opensOn(k("ArrowUp", { altKey: true }), { mac }), { text: "" });
    assert.deepEqual(opensOn(k("l"), { mac }), { text: "l" });
    assert.deepEqual(opensOn(k("L", { shiftKey: true }), { mac }), { text: "L" });
    for (const key of ["Tab", "Escape", "Home", "End", "PageUp", "PageDown", "ArrowLeft", "Shift"]) assert.equal(opensOn(k(key), { mac }), null, key);
    assert.equal(opensOn(k("a", { ctrlKey: true }), { mac }), null);
    assert.equal(opensOn(k("a", { metaKey: true }), { mac }), null);
    assert.equal(opensOn(k("a", { altKey: true }), { mac }), null);
    assert.equal(opensOn(k("Process"), { mac }), null);
    assert.equal(opensOn(k("a", { isComposing: true }), { mac }), null);
  }
  assert.deepEqual(opensOn(k("ArrowDown"), { mac: true }), { text: "" });
  assert.deepEqual(opensOn(k("ArrowUp"), { mac: true }), { text: "" });
  assert.equal(opensOn(k("ArrowDown"), { mac: false }), null);
  assert.equal(opensOn(k("ArrowUp"), { mac: false }), null);
});

test("eligible: each condition turned off in turn; 10 options no, 11 yes", () => {
  const ok = { multiple: false, size: 0, disabled: false, inert: false, optedOut: false, coarse: false, count: FILTER_ABOVE + 1 };
  assert.equal(eligible(ok), true);
  assert.equal(eligible({ ...ok, count: FILTER_ABOVE }), false);
  assert.equal(eligible({ ...ok, multiple: true }), false);
  assert.equal(eligible({ ...ok, size: 3 }), false);
  assert.equal(eligible({ ...ok, size: 1 }), true);
  assert.equal(eligible({ ...ok, disabled: true }), false);
  assert.equal(eligible({ ...ok, inert: true }), false);
  assert.equal(eligible({ ...ok, optedOut: true }), false);
  assert.equal(eligible({ ...ok, coarse: true }), false);
  assert.equal(FILTER_ABOVE, 10);
});

test("ROW_HEIGHT equals --az-sf-row in select-filter.css", () => {
  const css = readFileSync(new URL("../../../static/css/select-filter.css", import.meta.url), "utf8");
  assert.equal(Number(/--az-sf-row:\s*(\d+)px/.exec(css)[1]), ROW_HEIGHT);
});
