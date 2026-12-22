import { test } from "node:test";
import assert from "node:assert/strict";

const { tickModel } = await import("../../../static/js/ui/tick-list.js");

const dims = (n, key = "pca") => Array.from({ length: n }, (_, i) => ({ id: `${key}:${i}`, text: `${key}:${i}` }));
const groups = [
  { heading: "obs", items: [{ id: "age", text: "age" }, { id: "pct_mito", text: "pct_mito" }] },
  { heading: "obsm \u00b7 pca", short: "pca", word: "dimensions", all: true, items: dims(50) },
];
const names = (rows) => rows.map((r) => (r.type === "group" ? `[${r.label}]` : r.text));

test("a group with all: true has the all row right under its heading, counting the rows under it", () => {
  const m = tickModel(groups, "");
  const at = m.rows.findIndex((r) => r.type === "group" && r.all);
  assert.equal(m.rows[at + 1].text, "All 50 dimensions");
  assert.equal(m.rows[at + 1].ids.length, 50);
  assert.equal(m.count, 52, "the all row is not a column");
  assert.ok(!m.rows.some((r) => r.ids && r.text.startsWith("All") && r.ids.includes("age")), "a group without all has none");
});

test("a typed filter makes the all row count only the rows shown", () => {
  const m = tickModel(groups, "pca:4");
  assert.equal(names(m.rows)[1], "All 11 dimensions");
  assert.deepEqual(m.rows[1].ids.slice(0, 3), ["pca:4", "pca:40", "pca:41"]);
});

test("a term a-b keeps the numbers a to b and the all row says so", () => {
  const m = tickModel(groups, "pca 0-9");
  assert.equal(m.count, 10);
  assert.deepEqual(m.range, [0, 9]);
  const all = m.rows.find((r) => r.ids);
  assert.equal(all.text, "pca: dimensions 0 to 9 \u00b7 10 columns");
  assert.deepEqual(all.ids, Array.from({ length: 10 }, (_, i) => `pca:${i}`));
  assert.equal(names(m.rows)[0], "[obsm \u00b7 pca]", "obs has no number in the range and goes");
});

test("a range with no match keeps nothing, and a plain name is no range", () => {
  assert.equal(tickModel(groups, "pca 70-80").rows.length, 0);
  assert.equal(tickModel(groups, "age").count, 1);
});
