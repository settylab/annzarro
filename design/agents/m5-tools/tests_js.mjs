// Static inventory of the Node test files (cls tjs in files.tsv), read with espree only: nothing is imported from the measured tree.
//
//   NODE_MODULES=<dir with espree> node --max-old-space-size=2048 tests_js.mjs --data DATA     -> DATA/tests_js.json
//   NODE_MODULES=... node tests_js.mjs --selftest        planted positive and negative controls, exit 1 on a miss
//
// For every .mjs/.js/.cjs file of class tjs: its tests (calls of test(), it() and their .skip/.only/.todo, and <x>.test() subtests
// inside a test), describe() suites, top-level helpers (functions, arrow constants, classes) and other top-level statements, and
// per test:
//   tok      the call's tokens; strings, templates and regexes are marked \u0001S, numbers \u0001N, so a reader keeps or drops them
//   targets  product symbols used: <module under static/js>:<export>, through same-file helpers and constants too
//   asserts  one key per assert(...) / assert.<fn>(...) call: the source of its first two arguments, whitespace folded
//   alits    string (len >= 4) and number literals inside those calls
//   srcread  source files the test reads as text (readFileSync and friends), directly or through a same-file helper or constant
//   sels     CSS selectors inside strings (.class, #id, [data-…])
// A second, independent count (count2) per file is a line regex in the manner of tests/static/test_test_ratchet.py.
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const args = process.argv.slice(2);
const opt = (name) => { const i = args.indexOf(name); return i < 0 ? null : args[i + 1]; };
const nodeModules = opt('--node-modules') || process.env.NODE_MODULES;
if (!nodeModules) { console.error('NODE_MODULES or --node-modules is needed'); process.exit(2); }
const require = createRequire(path.join(path.dirname(nodeModules), '/'));
const espree = require('espree');

const S = '\u0001S', N = '\u0001N';
const READS = new Set(['readFileSync', 'readFile', 'readdirSync', 'readdir']);
const SEL = /(?<![\w/])([.#][A-Za-z][\w-]{3,}|\[data-[\w-]+)/g;
const SRCFILE = /[\w./-]+\.(?:js|mjs|css|html|py|md)$/;
const IS_SOURCE = /static\/(js|css)|templates|\.(?:js|mjs|css|html|py)$/;
const NODE_TEST = /^\s*(?:test|it)(?:\.(?:only|skip|todo))?\(\s*(?:(['"`])((?:\\.|(?!\1).)*)\1|([^,()\s][^,()]*))/gm;

function walk(node, visit, parent) {
    if (!node || typeof node.type !== 'string') return;
    if (visit(node, parent) === false) return;
    for (const key of Object.keys(node)) {
        if (key === 'parent' || key === 'loc' || key === 'range') continue;
        const v = node[key];
        if (Array.isArray(v)) { for (const c of v) if (c && typeof c.type === 'string') walk(c, visit, node); }
        else if (v && typeof v.type === 'string') walk(v, visit, node);
    }
}

function tokText(t) {
    if (t.type === 'String' || t.type === 'Template' || t.type === 'RegularExpression') return S + t.value;
    if (t.type === 'Numeric') return N + t.value;
    return t.value;
}

/** Product module path below static/js, or null. */
function productModule(spec) {
    const m = /static\/js\/(.+)$/.exec(spec || '');
    return m ? m[1] : null;
}

function importSpec(node) {
    // await import('x') | import('x')
    let n = node;
    if (n && n.type === 'AwaitExpression') n = n.argument;
    if (n && n.type === 'ImportExpression' && n.source.type === 'Literal') return n.source.value;
    return null;
}

function analyse(file, text) {
    const ast = espree.parse(text, { ecmaVersion: 'latest', sourceType: 'module', range: true, loc: true, tokens: true });
    const toks = ast.tokens;
    const starts = toks.map((t) => t.range[0]);
    const lower = (pos) => { let lo = 0, hi = starts.length; while (lo < hi) { const mid = (lo + hi) >> 1; if (starts[mid] < pos) lo = mid + 1; else hi = mid; } return lo; };
    const tokensOf = (node) => toks.slice(lower(node.range[0]), lower(node.range[1])).map(tokText);
    const src = (node) => text.slice(node.range[0], node.range[1]).replace(/\s+/g, ' ');

    const ns = new Map();       // local name -> product module (namespace)
    const named = new Map();    // local name -> module:export
    const support = new Map();  // local name -> test-support module (./helpers/x.mjs, ./fake-dom.mjs)
    const bind = (id, spec) => {
        const mod = productModule(spec);
        if (id.type === 'Identifier') { if (mod) ns.set(id.name, mod); else if (spec.startsWith('.')) support.set(id.name, spec); }
        else if (id.type === 'ObjectPattern') {
            for (const p of id.properties) {
                if (p.type !== 'Property' || p.key.type !== 'Identifier') continue;
                const local = p.value.type === 'Identifier' ? p.value.name : (p.value.type === 'AssignmentPattern' && p.value.left.type === 'Identifier' ? p.value.left.name : null);
                if (!local) continue;
                if (mod) named.set(local, mod + ':' + p.key.name); else if (spec.startsWith('.')) support.set(local, spec + ':' + p.key.name);
            }
        }
    };
    walk(ast, (n) => {
        if (n.type === 'ImportDeclaration') {
            const spec = n.source.value, mod = productModule(spec);
            for (const s of n.specifiers) {
                if (s.type === 'ImportNamespaceSpecifier') { if (mod) ns.set(s.local.name, mod); else if (spec.startsWith('.')) support.set(s.local.name, spec); }
                else {
                    const exp = s.type === 'ImportDefaultSpecifier' ? 'default' : s.imported.name;
                    if (mod) named.set(s.local.name, mod + ':' + exp); else if (spec.startsWith('.')) support.set(s.local.name, spec + ':' + exp);
                }
            }
        } else if (n.type === 'VariableDeclarator' && n.init) {
            const spec = importSpec(n.init);
            if (spec) bind(n.id, spec);
        }
    });

    const isTestCallee = (c) => {
        if (c.type === 'Identifier') return (c.name === 'test' || c.name === 'it') ? 'test' : (c.name === 'describe' ? 'describe' : null);
        if (c.type === 'MemberExpression' && !c.computed && c.property.type === 'Identifier') {
            const o = c.object, p = c.property.name;
            if (o.type === 'Identifier' && (o.name === 'test' || o.name === 'it') && ['skip', 'only', 'todo'].includes(p)) return 'test';
            if (o.type === 'Identifier' && o.name === 'describe' && ['skip', 'only', 'todo'].includes(p)) return 'describe';
            if (o.type === 'Identifier' && p === 'test' && o.name !== 'test') return 'subtest';
        }
        return null;
    };

    function features(node) {
        const f = { targets: new Set(), asserts: [], alits: new Set(), srcread: new Set(), sels: new Set(), names: new Set(), reads: false, strs: [], jsmods: new Set() };
        walk(node, (n, parent) => {
            if (n.type === 'Identifier') {
                f.names.add(n.name);
                if (named.has(n.name) && !(parent && parent.type === 'Property' && parent.key === n && !parent.shorthand)
                    && !(parent && parent.type === 'MemberExpression' && parent.property === n && !parent.computed)) f.targets.add(named.get(n.name));
            } else if (n.type === 'MemberExpression' && !n.computed && n.object.type === 'Identifier' && ns.has(n.object.name) && n.property.type === 'Identifier') {
                f.targets.add(ns.get(n.object.name) + ':' + n.property.name);
            } else if (n.type === 'CallExpression') {
                const c = n.callee;
                const name = c.type === 'Identifier' ? c.name : (c.type === 'MemberExpression' && c.property.type === 'Identifier' ? c.property.name : '');
                if (READS.has(name)) f.reads = true;
                const isAssert = (c.type === 'Identifier' && c.name === 'assert')
                    || (c.type === 'MemberExpression' && c.object.type === 'Identifier' && c.object.name === 'assert');
                if (isAssert) {
                    const fn = c.type === 'Identifier' ? 'ok' : name;
                    const n2 = ['ok', 'throws', 'rejects', 'doesNotThrow', 'doesNotReject', 'ifError', 'fail'].includes(fn) ? 1 : 2;
                    const keyArgs = n.arguments.slice(0, fn === 'throws' || fn === 'rejects' ? 2 : n2);
                    f.asserts.push(fn + '(' + keyArgs.map(src).join(', ') + ')');
                    for (const a of keyArgs) walk(a, (m) => {
                        if (m.type === 'Literal') {
                            if (typeof m.value === 'string' && m.value.length >= 4) f.alits.add('s:' + m.value.slice(0, 200));
                            else if (typeof m.value === 'number' && ![0, 1, 2, -1, 200].includes(m.value)) f.alits.add('n:' + String(m.value));
                            else if (m.regex) f.alits.add('r:' + m.regex.pattern.slice(0, 200));
                        } else if (m.type === 'TemplateElement' && m.value.cooked && m.value.cooked.length >= 4) f.alits.add('s:' + m.value.cooked.slice(0, 200));
                    });
                }
            } else if (n.type === 'ImportExpression' && n.source.type === 'Literal') {
                const mod = productModule(n.source.value);
                if (mod) f.jsmods.add(mod);
            }
            if (n.type === 'Literal' && typeof n.value === 'string') f.strs.push(n.value);
            else if (n.type === 'TemplateElement' && n.value.cooked) f.strs.push(n.value.cooked);
        });
        for (const s of f.strs) {
            if (SRCFILE.test(s) && !s.includes('\n') && s.length < 200) f.srcread.add(s);
            for (const m of s.matchAll(SEL)) f.sels.add(m[1]);
        }
        return f;
    }

    // top-level helpers and constants
    const topFeats = new Map();
    const topNodes = new Map(), topIsFunction = new Set();
    const helpers = [], stmts = [];
    const line = (n) => n.loc.start.line, endLine = (n) => n.loc.end.line;
    const addHelper = (name, node, kind) => helpers.push({ name, kind, line: line(node), end: endLine(node), lines: endLine(node) - line(node) + 1, tok: tokensOf(node) });
    for (const st of ast.body) {
        let node = st;
        if (st.type === 'ExportNamedDeclaration' && st.declaration) node = st.declaration;
        if (node.type === 'ImportDeclaration') continue;
        if (node.type === 'FunctionDeclaration' || node.type === 'ClassDeclaration') {
            topFeats.set(node.id.name, features(node));
            topNodes.set(node.id.name, node); if (node.type === 'FunctionDeclaration') topIsFunction.add(node.id.name);
            addHelper(node.id.name, node, node.type === 'ClassDeclaration' ? 'class' : 'function');
        } else if (node.type === 'VariableDeclaration') {
            for (const d of node.declarations) {
                if (!d.init) continue;
                const names = [];
                walk(d.id, (m) => { if (m.type === 'Identifier') names.push(m.name); });
                const f = features(d.init);
                for (const nm of names) topFeats.set(nm, f);
                if (importSpec(d.init)) continue;
                const fn = d.init.type === 'ArrowFunctionExpression' || d.init.type === 'FunctionExpression';
                for (const nm of names) { topNodes.set(nm, d.init); if (fn) topIsFunction.add(nm); }
                if (d.id.type === 'Identifier' && fn) addHelper(d.id.name, node.declarations.length === 1 ? node : d, 'function');
                else stmts.push({ name: names.join(','), line: line(d), lines: endLine(d) - line(d) + 1, tok: tokensOf(d) });
            }
        } else if (node.type === 'ExpressionStatement') {
            let c = node.expression;
            if (c.type === 'AwaitExpression') c = c.argument;
            if (c.type === 'CallExpression' && isTestCallee(c.callee)) continue;
            stmts.push({ name: '', line: line(node), lines: endLine(node) - line(node) + 1, tok: tokensOf(node) });
        } else {
            stmts.push({ name: '', line: line(node), lines: endLine(node) - line(node) + 1, tok: tokensOf(node) });
        }
    }

    // what a node reads as text: strings inside a reading call (or a call of a top-level helper that reads), the top-level
    // constants named there, and what such a helper reads itself
    const stringsIn = (node) => { const out = []; walk(node, (m) => {
        if (m.type === 'ImportExpression') return false;
        if (m.type === 'Literal' && typeof m.value === 'string') out.push(m.value);
        else if (m.type === 'TemplateElement' && m.value.cooked) out.push(m.value.cooked);
        return undefined; }); return out; };
    const calleeName = (n) => (n.callee.type === 'Identifier' ? n.callee.name : (n.callee.type === 'MemberExpression' && n.callee.property.type === 'Identifier' ? n.callee.property.name : ''));
    const readers = new Set();
    for (let grew = true; grew;) {
        grew = false;
        for (const [name, node] of topNodes) {
            if (readers.has(name) || !topIsFunction.has(name)) continue;
            let reads = false;
            walk(node, (m) => { if (m.type === 'CallExpression' && (READS.has(calleeName(m)) || readers.has(calleeName(m)))) reads = true; });
            if (reads) { readers.add(name); grew = true; }
        }
    }
    const constStrings = (name, seen) => {
        if (seen.has(name) || !topNodes.has(name) || topIsFunction.has(name)) return [];
        seen.add(name);
        const node = topNodes.get(name), out = stringsIn(node);
        walk(node, (m) => { if (m.type === 'Identifier') out.push(...constStrings(m.name, seen)); });
        return out;
    };
    const readStrings = (node, seen = new Set()) => {
        const out = [];
        walk(node, (m) => {
            if (m.type !== 'CallExpression') return;
            const name = calleeName(m);
            if (READS.has(name) || readers.has(name)) {
                out.push(...stringsIn(m));
                walk(m, (k) => { if (k.type === 'Identifier') out.push(...constStrings(k.name, new Set())); });
            }
            if (readers.has(name) && !seen.has(name)) { seen.add(name); out.push(...readStrings(topNodes.get(name), seen)); }
        });
        return out;
    };
    const sourceReads = (node, names) => {
        const out = readStrings(node);
        for (const name of names) {
            if (!topNodes.has(name) || topIsFunction.has(name)) continue;
            out.push(...readStrings(topNodes.get(name)));
            walk(topNodes.get(name), (m) => { if (m.type === 'Identifier' && topNodes.has(m.name) && !topIsFunction.has(m.name)) out.push(...readStrings(topNodes.get(m.name))); });
        }
        return [...new Set(out.filter((x) => IS_SOURCE.test(x) && !x.includes('\n') && x.length < 200))].sort();
    };

    function closed(f) {
        const seen = new Set(), todo = [...f.names];
        const out = { targets: new Set(f.targets), srcread: new Set(f.srcread), sels: new Set(f.sels), jsmods: new Set(f.jsmods), helpers: new Set(), support: new Set(), reads: f.reads };
        while (todo.length) {
            const name = todo.pop();
            if (seen.has(name)) continue;
            seen.add(name);
            if (support.has(name)) out.support.add(support.get(name));
            const g = topFeats.get(name);
            if (!g) continue;
            out.helpers.add(name);
            for (const k of ['targets', 'srcread', 'sels', 'jsmods']) for (const v of g[k]) out[k].add(v);
            out.reads = out.reads || g.reads;
            todo.push(...g.names);
        }
        return out;
    }

    const tests = [], describes = [];
    const visitCalls = (root, depth, parentName) => walk(root, (n) => {
        if (n.type !== 'CallExpression') return undefined;
        const kind = isTestCallee(n.callee);
        if (!kind) return undefined;
        if (kind === 'subtest' && depth === 0) return undefined;
        const a0 = n.arguments[0];
        const name = !a0 ? '' : (a0.type === 'Literal' ? String(a0.value) : (a0.type === 'TemplateLiteral' && a0.expressions.length === 0 ? a0.quasis[0].value.cooked : src(a0)));
        if (kind === 'describe') {
            describes.push({ name, line: line(n), end: endLine(n) });
            for (const a of n.arguments) visitCalls(a, depth, name);
            return false;
        }
        const f = features(n), c = closed(f);
        // in a loop or a callback of forEach/for…of: one source test makes many
        tests.push({
            name, kind, depth, parent: parentName || '', line: line(n), end: endLine(n), lines: endLine(n) - line(n) + 1,
            dynamic_name: !!a0 && !(a0.type === 'Literal' || (a0.type === 'TemplateLiteral' && a0.expressions.length === 0)),
            tok: tokensOf(n), targets: [...c.targets].sort(), asserts: f.asserts, alits: [...f.alits].sort(),
            srcread: sourceReads(n, new Set([...f.names, ...c.helpers])), sels: [...c.sels].sort(), jsmods: [...c.jsmods].sort(),
            helpers: [...c.helpers].sort(), support: [...c.support].sort(),
        });
        for (const a of n.arguments.slice(1)) visitCalls(a, depth + 1, name);
        return false;
    });
    visitCalls(ast, 0, '');

    const count2 = [...text.matchAll(NODE_TEST)].length;
    return { tests, describes, helpers, stmts, count2, imports: [...new Set([...ns.values(), ...[...named.values()].map((v) => v.split(':')[0])])].sort(),
        support_imports: [...new Set([...support.values()].map((v) => v.split(':')[0]))].sort() };
}

function selftest() {
    const text = `
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { near } from './helpers/scaling.mjs';
const M = await import('../../../static/js/utils/model.js');
const { pick, other } = await import('../../../static/js/utils/pick.js');
const SRC = readFileSync(new URL('../../../static/js/utils/model.js', import.meta.url), 'utf8');
const make = (x) => M.build(x);
const GOLDEN = JSON.parse(readFileSync(new URL('./fixtures/golden.json', import.meta.url), 'utf8'));
function unused() { return other(1); }
test('first', () => {
    const m = make(3);
    assert.equal(pick(m), 'expected value', 'message is not part of the key');
    assert.deepEqual(M.list(), [42, 'four']);
    assert.ok(GOLDEN);
});
test.skip('reads the source', () => { assert.match(SRC, /function build\\(/); });
describe('suite', () => { it('inner', async (t) => { await t.test('sub', () => { assert.ok(near(1, 1)); }); }); });
for (const k of [1, 2]) test(\`case \${k}\`, () => { assert.ok(k); });
// test('commented out', () => {});
`;
    const r = analyse('x.test.mjs', text);
    const by = Object.fromEntries(r.tests.map((t) => [t.name, t]));
    const checks = [
        [r.tests.length === 5, 'five tests (first, reads, inner, sub, loop): ' + r.tests.map((t) => t.name)],
        [r.tests.filter((t) => t.kind === 'subtest').length === 1, 'one subtest'],
        [r.count2 === 2, 'line regex sees the two at line start: ' + r.count2],
        [r.describes.length === 1, 'describe'],
        [JSON.stringify(by.first.targets) === JSON.stringify(['utils/model.js:build', 'utils/model.js:list', 'utils/pick.js:pick']), 'targets through helper: ' + by.first.targets],
        [!by.first.targets.includes('utils/pick.js:other'), 'negative control: helper not called is no target'],
        [by.first.asserts[0] === "equal(pick(m), 'expected value')", 'assert key without message: ' + by.first.asserts[0]],
        [by.first.alits.includes('s:expected value') && by.first.alits.includes('n:42'), 'assert literals'],
        [by['reads the source'].srcread.length === 1 && by['reads the source'].srcread[0].endsWith('utils/model.js'), 'source read (positive)'],
        [by.first.srcread.length === 0, 'source read (negative control: a fixture read beside a module import): ' + by.first.srcread],
        [by.sub.support.includes('./helpers/scaling.mjs:near'), 'support import'],
        [r.helpers.map((h) => h.name).join() === 'make,unused', 'helpers: ' + r.helpers.map((h) => h.name)],
        [Object.values(by).some((t) => t.dynamic_name), 'dynamic name flagged'],
    ];
    const bad = checks.filter(([ok]) => !ok).map(([, m]) => m);
    console.log(`selftest: ${checks.length} checks, ${bad.length} failed`, bad);
    return bad.length ? 1 : 0;
}

function main() {
    if (args.includes('--selftest')) process.exit(selftest());
    const data = opt('--data');
    const rows = fs.readFileSync(path.join(data, 'files.tsv'), 'utf8').split('\n').slice(1).filter(Boolean).map((l) => l.split('\t'))
        .filter((r) => r[1] === 'tjs').sort((a, b) => (a[0] < b[0] ? -1 : 1));
    const out = [], failed = [];
    for (const r of rows) {
        const text = fs.readFileSync(path.join(data, 'src', r[0]), 'utf8');
        let rec;
        try { rec = analyse(r[0], text); } catch (e) { failed.push([r[0], String(e.message)]); continue; }
        out.push({ path: r[0], cls: r[1], lines: Number(r[2]), main_owned: Number(r[3]), hot: Number(r[4]), churn30: Number(r[5]), branch_changed: Number(r[6]),
            is_test_file: /\.test\.(mjs|js|cjs)$/.test(r[0]), ...rec });
    }
    fs.writeFileSync(path.join(data, 'tests_js.json'), JSON.stringify({ files: out, parse_failed: failed }));
    const nt = out.reduce((a, f) => a + f.tests.length, 0);
    console.log(`files=${out.length} test_files=${out.filter((f) => f.is_test_file).length} tests=${nt} subtests=${out.reduce((a, f) => a + f.tests.filter((t) => t.kind === 'subtest').length, 0)} count2=${out.reduce((a, f) => a + f.count2, 0)} helpers=${out.reduce((a, f) => a + f.helpers.length, 0)} parse_failed=${failed.length}`);
}
main();
