// The formula language of custom table columns (static/js/utils/formula.js).
// Run: `node --test annzarro/tests/js/formula.test.mjs`.
import assert from "node:assert/strict";
import test from "node:test";
import { evaluate, fromLine, fromSlots, namesIn, parseFormula, toSlots } from "../../../static/js/utils/formula.js";
import { derivedValues } from "../../../static/js/utils/line-select.js";

/** One value of a formula over named columns (a single row). */
const calc = (text, cols = {}) => evaluate(parseFormula(text), cols, 1)[0];
const said = (text, slots) => { try { parseFormula(text, slots); } catch (e) { return e.message; } return "no error"; };

test("precedence and associativity", () => {
  assert.equal(calc("2^3^2"), 512);
  assert.equal(calc("-2^2"), -4);
  assert.equal(calc("2^-1"), 0.5);
  assert.equal(calc("10-4-3"), 3);
  assert.equal(calc("100/10/5"), 2);
  assert.equal(calc("2+3*4"), 14);
  assert.equal(calc("(2+3)*4"), 20);
  assert.equal(calc("- - 3"), 3);
  assert.equal(calc("2*-3"), -6);
  assert.equal(calc("1.5 + .5 + 1e-3 + 1E+3"), 1002.001);
});

test("names: bare, in brackets, called like a function", () => {
  const cols = { a: [4], "embedding:0": [1], "X: gene a": [2], "a - b": [8], "x]y": [16], log: [3], min: [5], "ü_1": [7] };
  assert.equal(calc("a + [embedding:0]", cols), 5);
  assert.equal(calc("[X: gene a] * 2", cols), 4);
  assert.equal(calc("[a - b] - 1", cols), 7);
  assert.equal(calc("[x]]y]", cols), 16, "a ] inside a name is written twice");
  assert.equal(calc("log + min", cols), 8);
  assert.equal(calc("log(1) + log", cols), 3);
  assert.equal(calc("[log]", cols), 3);
  assert.equal(calc("ü_1", cols), 7);
  assert.deepEqual(namesIn(parseFormula("b + [c d] * b - a")), ["b", "c d", "a"]);
  assert.deepEqual(namesIn(parseFormula("1 + 2")), []);
});

test("the signs a line column's name is written with are read", () => {
  assert.equal(calc("5 \u2212 2 \u00b7 2 \u00d7 3 \u00f7 4"), 2);
  assert.equal(calc("[a \u2212 b]", { "a \u2212 b": [9] }), 9, "kept exactly inside brackets");
});

test("functions and their number of arguments", () => {
  assert.equal(calc("abs(-3)"), 3);
  assert.equal(calc("sqrt(9)"), 3);
  assert.equal(calc("exp(0)"), 1);
  assert.equal(calc("log(1)"), 0);
  assert.equal(calc("log2(8)"), 3);
  assert.equal(calc("log10(1000)"), 3);
  assert.equal(calc("log1p(0)"), 0);
  assert.equal(calc("min(3, 1, 2)"), 1);
  assert.equal(calc("max(3, 1)"), 3);
  assert.equal(calc("max(1, min(5, 7)) + 1"), 6);
});

test("every error says what and where", () => {
  assert.equal(said(""), "The formula is empty.");
  assert.equal(said("   "), "The formula is empty.");
  assert.equal(said("(1 + 2"), "A closing bracket ) is missing.");
  assert.equal(said("log(1"), "A closing bracket ) is missing.");
  assert.equal(said("1 + 2)"), "A closing bracket ) has no opening bracket.");
  assert.equal(said("[a + 1"), "A closing bracket ] is missing.");
  assert.equal(said("[] + 1"), "A name in square brackets is empty.");
  assert.equal(said("2 *"), "Something is missing after *.");
  assert.equal(said("2 * * 3"), "Something is missing after *.");
  assert.equal(said("()"), "Something is missing after (.");
  assert.equal(said("* 3"), "Something is missing before *.");
  assert.equal(said("a b"), "An operator (+ - * / ^) is missing before b.");
  assert.equal(said("2 x"), "An operator (+ - * / ^) is missing before x.");
  assert.equal(said("(a b)"), "An operator (+ - * / ^) is missing before b.");
  assert.equal(said("1, 2"), "A comma belongs only inside the brackets of a function.");
  assert.equal(said("log(1, 2)"), "log takes one value, not 2.");
  assert.equal(said("log()"), "log takes one value, not 0.");
  assert.equal(said("min(1)"), "min takes two or more values, not 1.");
  assert.match(said("frob(1)"), /^frob is not a function\. The functions are abs, sqrt/);
  assert.equal(said("a # b"), "The sign # at place 3 is not part of a formula.");
  assert.equal(said("$0 + 1"), "The sign $ at place 1 is not part of a formula.", "a user may not write a slot");
  assert.equal(said("$0 + 1", true), "no error", "the stored form has them");
});

test("a very long or deep hostile text is an error sentence, not a stack overflow", () => {
  const deep = "The formula is too deeply nested.";
  assert.equal(said("(".repeat(100000) + "1" + ")".repeat(100000)), deep);
  assert.equal(said("-".repeat(100000) + "1"), deep);
  assert.equal(said("1^".repeat(100000) + "1"), deep);
  assert.equal(said("1+".repeat(100000) + "1"), deep);
  assert.equal(said("abs(".repeat(100000)), deep);
  assert.equal(calc("(".repeat(30) + "1" + ")".repeat(30)), 1);
  assert.equal(calc("1+".repeat(500) + "1"), 501);
});

test("an empty cell for a missing value or a result that is not a number", () => {
  const cols = { a: [1, null, 3, NaN, Infinity, undefined], b: new Float32Array([2, 2, 2, 2, 2, 2]), t: [1, 2, 3, 4, 5, 6] };
  const out = evaluate(parseFormula("a + b"), cols, 6);
  assert.ok(out instanceof Float64Array && out.length === 6);
  assert.deepEqual([...out], [3, NaN, 5, NaN, NaN, NaN]);
  assert.deepEqual([...evaluate(parseFormula("a ^ 0"), cols, 3)], [1, NaN, 1], "an empty cell stays empty under ^0");
  assert.deepEqual([...evaluate(parseFormula("t + missing"), cols, 2)], [NaN, NaN], "no such array: all empty");
  assert.deepEqual([...evaluate(parseFormula("t + gone"), { t: cols.t, gone: null }, 2)], [NaN, NaN]);
  assert.deepEqual([...evaluate(parseFormula("t * 2"), new Map([["t", new Int16Array([1, 2])]]), 2)], [2, 4], "a Map and an integer array");
  assert.deepEqual([...evaluate(parseFormula("toString + 1"), {}, 1)], [NaN], "no inherited property is read");
  assert.equal(calc("1/0"), NaN);
  assert.equal(calc("0/0"), NaN);
  assert.equal(calc("log(0)"), NaN);
  assert.equal(calc("log(-1)"), NaN);
  assert.equal(calc("sqrt(-1)"), NaN);
  assert.equal(calc("exp(1000)"), NaN);
  assert.equal(calc("10^400"), NaN);
  assert.equal(calc("exp(log(0))"), NaN, "an infinity in the middle is empty, not a zero");
  assert.equal(calc("max(1, 1/0)"), NaN);
  assert.equal(calc("1e308 * 10"), NaN);
});

test("stored form: names to slots and back, with a renamed operand", () => {
  const refs = { Age: { key: "k1" }, "X: g": { key: "k2" } };
  const stored = toSlots("[X: g] * 2 - Age / (Age + 1)", (name) => refs[name]);
  assert.deepEqual(stored, { f: "$0 * 2 - $1 / ($1 + 1)", of: [refs["X: g"], refs.Age] });
  assert.equal(fromSlots(stored, (r) => (r === refs.Age ? "Years" : "X: g")), "[X: g] * 2 - Years / (Years + 1)");
  assert.equal(fromSlots(stored, (r) => (r === refs.Age ? "a]b c" : "z")), "z * 2 - [a]]b c] / ([a]]b c] + 1)");
  const back = toSlots(fromSlots(stored, () => "q"), () => ({}));
  assert.equal(back.f, "$0 * 2 - $0 / ($0 + 1)", "two operands renamed alike are one operand");
  assert.throws(() => fromSlots({ f: "$3", of: [1] }, String), /holds 1 columns/);
  assert.throws(() => toSlots("a + 1)", () => 1), /no opening bracket/);
  // the one evaluator: a text over names and the stored form over slots give the same numbers
  const a = [1, 2, null, 4], b = [10, 20, 30, 40];
  const viaText = evaluate(parseFormula("a - 0.5 * b"), { a, b }, 4);
  const s = toSlots("a - 0.5 * b", (n) => n);
  const viaSlots = evaluate(parseFormula(s.f, true), { $0: a, $1: b }, 4);
  assert.deepEqual([...viaSlots], [...viaText]);
});

test("printing keeps the tree: brackets only where they matter", () => {
  const same = (text, shown) => {
    const { f } = toSlots(text, (n) => n);
    assert.equal(f.replace(/\$(\d)/g, (_, d) => "abc"[d]), shown ?? text);
  };
  same("a - (b - c)");
  same("a - b - c");
  same("a / (b * c)");
  same("(a ^ b) ^ c", "(a^b)^c");
  same("a ^ b ^ c", "a^b^c");
  same("-(a * b)");
  same("(-a) ^ 2", "(-a)^2");
  same("-a ^ 2", "-a^2");
  same("a * -b");
  same("((a))", "a");
  same("min(a, b + 1, c)");
});

/** All the awkward operands and slopes of a drawn line. */
const SLOPES = [0, -0, 1, -1, 0.1, -0.1875, 0.83, -2.5, 1e-7, -1e-300, 5e-324, 1e21, -1e21, 1.7e308, 1e-7 * 3, 123456789.12345679, 2 ** 53];
const OPERANDS = [0, -0, 1, -1, 0.1, 3.5, -7.25, 1e-10, 1e10, 1e300, -1e300, Number.MAX_VALUE, 5e-324, Math.PI, 12345.6789, NaN, Infinity, -Infinity, null];

test("a drawn line gives exactly the numbers of derivedValues, bit for bit", () => {
  assert.deepEqual(fromLine({ y: "Y", x: "X", m: -0.1875 }), { f: "$0 - -0.1875 * $1", of: ["Y", "X"] });
  assert.equal(fromLine({ y: 1, x: 2, m: 1e21 }).f, "$0 - 1e+21 * $1");
  assert.equal(fromLine({ y: 1, x: 2, m: 1e-7 }).f, "$0 - 1e-7 * $1");
  assert.throws(() => fromLine({ y: 1, x: 2, m: NaN }), /not a finite number/);
  const n = OPERANDS.length * OPERANDS.length;
  const yy = [], xx = [];
  for (const a of OPERANDS) for (const b of OPERANDS) { yy.push(a); xx.push(b); }
  const f32 = [Float32Array.from(yy.map((v) => v ?? NaN)), Float32Array.from(xx.map((v) => v ?? NaN))];
  let checked = 0;
  for (const m of [...SLOPES, ...Array.from({ length: 200 }, (_, i) => Math.sin(i * 7.1) * 10 ** ((i % 31) - 15))]) {
    const tree = parseFormula(fromLine({ y: 0, x: 1, m }).f, true);
    for (const [y, x] of [[yy, xx], f32]) {
      const got = evaluate(tree, { $0: y, $1: x }, n);
      const want = derivedValues(y, x, m);
      for (let i = 0; i < n; i++) {
        const w = want[i] === null || !Number.isFinite(want[i]) ? NaN : want[i];
        assert.ok(Object.is(got[i], w), `m=${m} y=${y[i]} x=${x[i]}: ${got[i]} vs ${w}`);
        checked++;
      }
    }
  }
  assert.ok(checked > 100000);
});

test('a number beyond the range of a double is refused, not kept as a name', () => {
    assert.throws(() => toSlots('a + 1e999', (n) => n), { message: 'The number 1e999 is too large.' });
    assert.equal(toSlots('a + 1e300', (n) => n).f, '$0 + 1e+300');
});
