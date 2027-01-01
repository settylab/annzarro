/**
 * Which words name a value under "is one of" and "is not one of" (utils/truth-words.js): the table of cases the server's rows ask too, and what the
 * dialog makes of it. Run:  node --test annzarro/tests/js/truth-words.test.mjs
 */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const { namedBy, wordsOf } = await import("../../../static/js/utils/truth-words.js");
const { dormantOf } = await import("../../../static/js/utils/subset-carry.js");
const { summaryText } = await import("../../../static/js/ui/subset-level-ticks.js");
const { words, values } = JSON.parse(readFileSync(new URL("./yes-no-cases.json", import.meta.url), "utf8"));

test("each value is named by its own words and no other, and a column that holds it knows just those", () => {
  assert.ok(words.length > 10 && values.length > 5);
  for (const { value, named_by } of values) {
    assert.deepEqual(words.filter((w) => namedBy([w])(value)), named_by, JSON.stringify(value));
    if (value !== null) assert.deepEqual(words.filter((w) => wordsOf([value]).has(w)), named_by, `levels ${JSON.stringify(value)}`);
  }
});

const lacking = (levels, typed) => dormantOf([{ col: "flag", op: "not_in", values: typed }], { has: () => true, levels: () => wordsOf(levels) })
  .flatMap((c) => c.values);

test("a Yes/No column lacks a slip and neither Yes nor true; a text column lacks what is not written there", () => {
  assert.deepEqual(lacking([false, true], ["Yes", "no", "TRUE", "false", "Yess"]), ["Yess"]);
  assert.deepEqual(lacking(["false", "true"], ["Yes", "true"]), ["Yes"]);
  assert.deepEqual(lacking([true], ["Yes", "No"]), ["No"]);
  assert.deepEqual(lacking([true, "Yes"], ["Yes", "yes", "Yess"]), ["Yess"], "true beside the text Yes: value by value");
});

test("the button of a tick list says Yes for true, once, and leaves names as they are", () => {
  assert.equal(summaryText(["true"], [false, true]), "1 of 2 levels: Yes");
  assert.equal(summaryText(["Yes", "true", "no"], [false, true]), "2 of 2 levels: Yes, No");
  assert.equal(summaryText(["true"], ["false", "true"]), "1 of 2 levels: true");
  assert.equal(summaryText(["NK", "B"], ["B", "NK", "T"]), "2 of 3 levels: NK, B");
  assert.equal(summaryText([], ["B"]), "Choose levels (1)");
});
