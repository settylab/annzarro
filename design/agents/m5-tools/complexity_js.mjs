#!/usr/bin/env node
/* Cyclomatic complexity of JavaScript files, from the espree AST.

    NODE_MODULES=<dir with espree, eslint-visitor-keys, eslint> node complexity_js.mjs --data DIR [--cls js,tjs,tbrowser] [--out FILE] [--eslint]
    NODE_MODULES=... node complexity_js.mjs --selftest
    (--modules DIR replaces the NODE_MODULES variable)

Reads DIR/files.tsv, parses every .js/.mjs/.cjs file of the named classes under DIR/src (as a module, then as a script,
then as commonjs) and writes one JSON document (default: stdout), the same shape as complexity_py.py:
{"files": {path: {lines, code, comment, doc: 0, top_decisions, constructs, functions: [...]}}, "errors": [...]}.
constructs = decision points of the file by kind (if, loop, catch, ternary, boolean, case, optional, default).

Per function (declaration, function expression, arrow function, method, getter, setter; each is its own unit):
  cc      1 + decision points in the function's own code. A nested function (a callback too) is its own unit: its
          decisions are NOT added to the parent. Default parameter values belong to the function that declares them.
  Decision points (+1 each), exactly the list of ESLint's `complexity` rule, variant "classic" (ESLint 10):
          if, the ternary ?:, for, for-in, for-of, while, do-while, catch, each `case` with a test (not `default`),
          each logical operator && || ??, each logical assignment &&= ||= ??=, each optional chain link ?. (member or call),
          each default value (a = 1 in parameters or destructuring).
          Not counted: else, finally, try itself, switch itself, return / break / continue / throw.
  depth   deepest nesting of if / loops / switch / try inside the function; else-if does not nest.
  params  number of declared parameters (a destructured object is one).
  lines   end line - first line + 1 (nested functions and comments included).
  kind    function | arrow | method | getter | setter | constructor
Class field initialisers and static blocks are not functions here: their decision points count as top_decisions,
together with the decision points of the module's top level.
Per file: lines (newline count), code (lines that carry a token), comment (comment only lines).

--eslint runs ESLint's own complexity rule (threshold 0) over each file and adds "eslint": {path: {agree, units, sum_mine, sum_eslint}}.
ESLint reports one value per function, class field initialiser and static block; the comparison is of the sorted list of
those values per file (ESLint reports the head position of a function, this script its first character, so positions do not join).
*/
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";

const argv = process.argv.slice(2);
const arg = (name, dflt) => { const i = argv.indexOf(name); return i < 0 ? dflt : argv[i + 1]; };
const flag = (name) => argv.includes(name);
const modules = arg("--modules", process.env.NODE_MODULES);
if (!modules) { console.error("set NODE_MODULES or pass --modules"); process.exit(2); }
const require = createRequire(path.join(path.resolve(modules), "..") + path.sep);
const espree = require("espree");
const KEYS = require("eslint-visitor-keys").KEYS;

const FUNC = new Set(["FunctionDeclaration", "FunctionExpression", "ArrowFunctionExpression"]);
const LOOPS = new Set(["ForStatement", "ForInStatement", "ForOfStatement", "WhileStatement", "DoWhileStatement"]);
const PLUS = new Set([...LOOPS, "IfStatement", "ConditionalExpression", "CatchClause", "LogicalExpression", "AssignmentPattern"]);
const LOGICAL_ASSIGN = new Set(["&&=", "||=", "??="]);

const LABEL = { IfStatement: "if", ConditionalExpression: "ternary", CatchClause: "catch", LogicalExpression: "boolean", AssignmentPattern: "default" };

// the construct label of a decision point, or "" when the node is none
function decision(node) {
  if (PLUS.has(node.type)) return LABEL[node.type] || "loop";
  if (node.type === "SwitchCase") return node.test ? "case" : "";
  if (node.type === "AssignmentExpression") return LOGICAL_ASSIGN.has(node.operator) ? "boolean" : "";
  if (node.type === "MemberExpression" || node.type === "CallExpression") return node.optional === true ? "optional" : "";
  return "";
}

function keyName(key, computed) {
  if (computed && key.type !== "Literal") return "[computed]";
  if (key.type === "Identifier") return key.name;
  if (key.type === "PrivateIdentifier") return "#" + key.name;
  if (key.type === "Literal") return String(key.value);
  return "[computed]";
}

function calleeName(c) {
  if (c.type === "Identifier") return c.name;
  if (c.type === "MemberExpression" && !c.computed) return keyName(c.property, false);
  return "call";
}

function ownName(node, parent) {
  if (node.id) return node.id.name;
  if (!parent) return "<anon>";
  if (parent.type === "VariableDeclarator" && parent.id.type === "Identifier") return parent.id.name;
  if (parent.type === "MethodDefinition" || parent.type === "Property" || parent.type === "PropertyDefinition") return keyName(parent.key, parent.computed);
  if (parent.type === "AssignmentExpression" && parent.right === node) {
    const l = parent.left;
    if (l.type === "Identifier") return l.name;
    if (l.type === "MemberExpression" && !l.computed) return keyName(l.property, false);
  }
  if ((parent.type === "CallExpression" || parent.type === "NewExpression") && parent.arguments.includes(node)) return "cb:" + calleeName(parent.callee);
  return "<anon>";
}

function kindOf(node, parent) {
  if (parent && parent.type === "MethodDefinition") return parent.kind === "get" ? "getter" : parent.kind === "set" ? "setter" : parent.kind;
  if (parent && parent.type === "Property" && (parent.kind === "get" || parent.kind === "set")) return parent.kind + "ter";
  return node.type === "ArrowFunctionExpression" ? "arrow" : "function";
}

function parse(text) {
  let last;
  for (const sourceType of ["module", "script", "commonjs"]) {
    try {
      return espree.parse(text, { ecmaVersion: "latest", sourceType, loc: true, range: true, tokens: true, comment: true });
    } catch (e) { last = e; }
  }
  throw last;
}

function measure(text) {
  const ast = parse(text);
  const functions = [];
  const extra = [];            // complexity of each field initialiser and static block, for the ESLint comparison
  let top = 0;
  const constructs = {};
  const add = (unit, label) => { if (!label) return; constructs[label] = (constructs[label] || 0) + 1; if (unit === null) top += 1; else unit.cc += 1; };

  function visit(node, parent, unit, names, depth, elseIf) {
    let here = depth;
    if (FUNC.has(node.type)) {
      const name = ownName(node, parent);
      unit = { name: [...names, name].join("."), line: node.loc.start.line, col: node.loc.start.column, end: node.loc.end.line,
        lines: node.loc.end.line - node.loc.start.line + 1, cc: 1, depth: 0, params: node.params.length, kind: kindOf(node, parent) };
      functions.push(unit);
      names = [...names, name];
      here = 0;
    } else if (node.type === "ClassDeclaration" || node.type === "ClassExpression") {
      names = [...names, ownName(node, parent)];
    } else if (node.type === "StaticBlock") {
      unit = { cc: 1, depth: 0, extra: true };
      extra.push(unit);
      here = 0;
    } else {
      add(unit, decision(node));
      if (node.type === "IfStatement" || LOOPS.has(node.type) || node.type === "SwitchStatement" || node.type === "TryStatement") {
        here = elseIf ? depth : depth + 1;
        if (unit !== null && here > unit.depth) unit.depth = here;
      }
    }
    for (const key of KEYS[node.type] || []) {
      const value = node[key];
      if (!value) continue;
      let childUnit = unit;
      if (node.type === "PropertyDefinition" && key === "value") {
        childUnit = { cc: 1, depth: 0, extra: true };
        extra.push(childUnit);
      }
      if (Array.isArray(value)) {
        for (const v of value) if (v) visit(v, node, childUnit, names, here, false);
      } else {
        visit(value, node, childUnit, names, childUnit === unit ? here : 0, node.type === "IfStatement" && key === "alternate" && value.type === "IfStatement");
      }
    }
  }
  visit(ast, null, null, [], 0, false);
  for (const u of extra) top += u.cc - 1;
  functions.sort((a, b) => a.line - b.line || a.col - b.col);

  const code = new Set(), comment = new Set();
  for (const t of ast.tokens) for (let l = t.loc.start.line; l <= t.loc.end.line; l++) code.add(l);
  for (const c of ast.comments) for (let l = c.loc.start.line; l <= c.loc.end.line; l++) if (!code.has(l)) comment.add(l);
  let lines = 0;
  for (let i = 0; i < text.length; i++) if (text.charCodeAt(i) === 10) lines++;
  return { rec: { lines, code: code.size, comment: comment.size, doc: 0, top_decisions: top, constructs, functions }, units: [...functions.map((f) => f.cc), ...extra.map((u) => u.cc)] };
}

let linter = null;
function eslintValues(text) {
  if (!linter) { const { Linter } = require("eslint"); linter = new Linter({ configType: "flat" }); }
  let last = null;
  for (const sourceType of ["module", "script", "commonjs"]) {
    const msgs = linter.verify(text, { linterOptions: { noInlineConfig: true, reportUnusedDisableDirectives: "off" },
      languageOptions: { ecmaVersion: "latest", sourceType }, rules: { complexity: ["error", 0] } }, { filename: "x.js" });
    if (msgs.some((m) => m.fatal)) { last = msgs.find((m) => m.fatal).message; continue; }
    return msgs.filter((m) => m.ruleId === "complexity").map((m) => {
      const hit = /complexity of (\d+)/.exec(m.message);
      if (!hit) throw new Error("unreadable ESLint message: " + m.message);
      return Number(hit[1]);
    });
  }
  throw new Error(last);
}

const SELFTEST = `// comment only
import x from "./x.js";

const top = x ? 1 : 2;                      // top: 1
export class K {
  f = x?.a ?? 3;                            // field: 2 -> top
  static { if (x) top; }                    // static block: 1 -> top
  constructor(a, { b = 1 } = {}) {          // 2 defaults -> cc 3, params 2
    this.a = a;
  }
  get v() { return this.a || 0; }           // cc 2
  m(a, b) {
    if (a && b || x) {                      // 3, depth 1
      for (const i of a) {                  // 1, depth 2
        while (i) { break; }                // 1, depth 3
      }
    } else if (b) {                         // 1, no extra depth
      a ||= b;                              // 1
    } else {
      try { a(); } catch (e) { b?.(); }     // catch 1 + optional call 1
    }
    switch (a) {                            // 0
      case 1: case 2: break;                // 2
      default: break;                       // 0
    }
    const inner = (q) => q ? 1 : 0;         // own unit, cc 2
    [1].forEach(function (z) { return z; }); // own unit, cc 1
    return a.b?.c;                          // 1
  }
}
const s = \`multi
line\`;
`;

function selftest() {
  const { rec, units } = measure(SELFTEST);
  const got = Object.fromEntries(rec.functions.map((f) => [f.name, [f.cc, f.depth, f.params, f.kind]]));
  const want = { "K.constructor": [3, 0, 2, "constructor"], "K.v": [2, 0, 0, "getter"], "K.m": [13, 3, 2, "method"],
    "K.m.inner": [2, 0, 1, "arrow"], "K.m.cb:forEach": [1, 0, 1, "function"] };
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  if (!same(got, want)) throw new Error("functions " + JSON.stringify(got));
  if (rec.top_decisions !== 4) throw new Error("top " + rec.top_decisions);
  const wantC = { ternary: 2, optional: 3, boolean: 5, if: 3, default: 2, loop: 2, catch: 1, case: 2 };
  const sortK = (o) => JSON.stringify(Object.keys(o).sort().map((k) => [k, o[k]]));
  if (sortK(rec.constructs) !== sortK(wantC)) throw new Error("constructs " + JSON.stringify(rec.constructs));
  if (!same([rec.lines, rec.code, rec.comment], [32, 30, 1])) throw new Error("lines " + [rec.lines, rec.code, rec.comment]);
  const es = eslintValues(SELFTEST).sort((a, b) => a - b), mine = units.slice().sort((a, b) => a - b);
  if (!same(es, mine)) throw new Error("eslint " + es + " mine " + mine);
  // negative control: a changed value must be seen as a disagreement
  const es2 = eslintValues(SELFTEST.replace("a ||= b;", "a = b;")).sort((a, b) => a - b);
  if (same(es2, mine)) throw new Error("the comparison did not see a removed decision point");
  console.log("selftest ok", JSON.stringify(got), "eslint units", es.join(","));
}

function main() {
  if (flag("--selftest")) return selftest();
  const data = arg("--data");
  const want = new Set(arg("--cls", "js").split(","));
  const rows = fs.readFileSync(path.join(data, "files.tsv"), "utf8").split("\n").slice(1).filter(Boolean).map((l) => l.split("\t"));
  const out = { files: {}, errors: [] };
  if (flag("--eslint")) out.eslint = {};
  for (const [p, cls] of rows) {
    if (!want.has(cls) || !/\.(js|mjs|cjs)$/.test(p)) continue;
    const text = fs.readFileSync(path.join(data, "src", p), "utf8");
    let m;
    try { m = measure(text); } catch (e) { out.errors.push([p, String(e.message)]); continue; }
    m.rec.cls = cls;
    out.files[p] = m.rec;
    if (out.eslint) {
      const mine = m.units.slice().sort((a, b) => a - b);
      let es;
      try { es = eslintValues(text).sort((a, b) => a - b); } catch (e) { out.eslint[p] = { agree: false, error: String(e.message) }; continue; }
      const sum = (v) => v.reduce((a, b) => a + b, 0);
      out.eslint[p] = { agree: JSON.stringify(es) === JSON.stringify(mine), units: mine.length, units_eslint: es.length, sum_mine: sum(mine), sum_eslint: sum(es) };
    }
  }
  const sorted = (o) => Object.fromEntries(Object.keys(o).sort().map((k) => [k, o[k]]));
  out.files = sorted(out.files);
  if (out.eslint) out.eslint = sorted(out.eslint);
  const doc = JSON.stringify(out) + "\n";
  if (arg("--out")) fs.writeFileSync(arg("--out"), doc); else process.stdout.write(doc);
}

main();
