// M5 section 1 (duplication): dump the espree tokens of every JavaScript file of files.tsv, with line numbers, the
// functions (name, token span) and the token spans a clone detector should mask (imports, function-free literals).
//
//   NODE_MODULES=<W>/annzarro/node_modules node --max-old-space-size=2048 dup_js_tokens.mjs --data DIR [--root DIR/src]
//
// Reads DIR/files.tsv (rows whose path ends .js/.mjs/.cjs), parses DIR/src/<path> with espree (module, then script).
// Writes DIR/dup_js_tokens.jsonl, one JSON object per file in files.tsv order:
//   {path, cls, k: [kind per token], v: [text per token], l: [line per token],
//    fn: [[name, firstTok, lastTok, firstLine, lastLine, kind]...],   kind: decl | arrow | expr | method | prop
//    imp: [[firstTok, lastTok]...]    import declarations, export-from, top-level require() declarations
//    data: [[firstTok, lastTok]...]   outermost array/object literals of >= 30 tokens that hold no function
//    err: message}                    when the file does not parse (then the other keys are empty)
// kinds: I identifier, K keyword, P punctuator, S string, N number, T template, R regex, B boolean/null.
// Comments are never tokens. Deterministic: no clock, no sort by anything but files.tsv order.
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';

const args = process.argv.slice(2);
const opt = (name, dflt) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : dflt; };
const data = opt('--data');
if (!data) { console.error('usage: dup_js_tokens.mjs --data DIR [--root DIR/src]'); process.exit(2); }
const root = opt('--root', path.join(data, 'src'));
const nm = process.env.NODE_MODULES || opt('--node-modules');
if (!nm) { console.error('NODE_MODULES is not set'); process.exit(2); }
const require = createRequire(path.join(path.dirname(nm), '/'));
const espree = require('espree');

const KIND = { Identifier: 'I', PrivateIdentifier: 'I', Keyword: 'K', Punctuator: 'P', String: 'S', Numeric: 'N', Template: 'T',
    RegularExpression: 'R', Boolean: 'B', Null: 'B', JSXIdentifier: 'I', JSXText: 'S' };
const DATA_MIN = 30;

function parse(src) {
    const base = { ecmaVersion: 'latest', tokens: true, range: true, loc: true };
    try { return espree.parse(src, { ...base, sourceType: 'module' }); }
    catch (e1) {
        try { return espree.parse(src, { ...base, sourceType: 'script', ecmaFeatures: { globalReturn: true } }); }
        catch (e2) { throw e1; }
    }
}

// First token index whose start >= pos, by binary search over token starts.
function lowerBound(starts, pos) {
    let lo = 0, hi = starts.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (starts[mid] < pos) lo = mid + 1; else hi = mid; }
    return lo;
}

const isFn = (n) => n && (n.type === 'FunctionDeclaration' || n.type === 'FunctionExpression' || n.type === 'ArrowFunctionExpression');
const keyName = (k) => !k ? null : k.type === 'Identifier' || k.type === 'PrivateIdentifier' ? k.name : k.type === 'Literal' ? String(k.value) : null;

function walk(node, parent, visit) {
    if (!node || typeof node.type !== 'string') return;
    const holdsFn = visit(node, parent);
    let any = holdsFn === true;
    for (const key of Object.keys(node)) {
        if (key === 'parent' || key === 'loc' || key === 'range' || key === 'tokens' || key === 'comments') continue;
        const child = node[key];
        if (Array.isArray(child)) { for (const c of child) if (c && typeof c.type === 'string') any = walk(c, node, visit) || any; }
        else if (child && typeof child.type === 'string') any = walk(child, node, visit) || any;
    }
    node._fn = any;
    return any;
}

const rows = fs.readFileSync(path.join(data, 'files.tsv'), 'utf8').split('\n').slice(1).filter(Boolean).map((l) => l.split('\t'));
const out = fs.openSync(path.join(data, 'dup_js_tokens.jsonl'), 'w');
let nFiles = 0, nTok = 0, nErr = 0, nFn = 0;
for (const [p, cls] of rows) {
    if (!/\.(js|mjs|cjs)$/.test(p)) continue;
    const rec = { path: p, cls, k: [], v: [], l: [], fn: [], imp: [], data: [] };
    let ast;
    try { ast = parse(fs.readFileSync(path.join(root, p), 'utf8')); }
    catch (e) { rec.err = String(e.message); nErr++; fs.writeSync(out, JSON.stringify(rec) + '\n'); nFiles++; continue; }
    const starts = ast.tokens.map((t) => t.range[0]);
    for (const t of ast.tokens) { rec.k.push(KIND[t.type] || 'P'); rec.v.push(t.value); rec.l.push(t.loc.start.line); }
    const span = (n) => [lowerBound(starts, n.range[0]), lowerBound(starts, n.range[1]) - 1];
    const literals = [];
    walk(ast, null, (n, parent) => {
        if (isFn(n)) {
            let name = null, kind = 'expr';
            if (n.type === 'FunctionDeclaration') { name = n.id ? n.id.name : 'default'; kind = 'decl'; }
            else if (parent && parent.type === 'VariableDeclarator' && parent.init === n) { name = keyName(parent.id); kind = n.type === 'ArrowFunctionExpression' ? 'arrow' : 'expr'; }
            else if (parent && (parent.type === 'MethodDefinition' || parent.type === 'PropertyDefinition')) { name = keyName(parent.key); kind = 'method'; }
            else if (parent && parent.type === 'Property' && parent.value === n) { name = keyName(parent.key); kind = 'prop'; }
            else if (parent && parent.type === 'AssignmentExpression' && parent.right === n) {
                const left = parent.left; name = left.type === 'MemberExpression' ? keyName(left.property) : keyName(left); kind = 'expr';
            }
            if (name) { const [a, b] = span(n); rec.fn.push([name, a, b, n.loc.start.line, n.loc.end.line, kind]); }
            return true;
        }
        if (n.type === 'ImportDeclaration' || ((n.type === 'ExportNamedDeclaration' || n.type === 'ExportAllDeclaration') && n.source)) rec.imp.push(span(n));
        else if (n.type === 'VariableDeclaration' && parent && parent.type === 'Program'
            && n.declarations.every((d) => d.init && d.init.type === 'CallExpression' && d.init.callee.type === 'Identifier' && d.init.callee.name === 'require')) rec.imp.push(span(n));
        if (n.type === 'ArrayExpression' || n.type === 'ObjectExpression') literals.push([n, parent]);
        return false;
    });
    // Outermost function-free literals of DATA_MIN tokens or more.
    const dataNodes = new Set();
    for (const [n] of literals) { if (!n._fn) { const [a, b] = span(n); if (b - a + 1 >= DATA_MIN) dataNodes.add(n); } }
    const spans = [...dataNodes].map(span).sort((x, y) => x[0] - y[0] || y[1] - x[1]);
    let end = -1;
    for (const s of spans) { if (s[0] > end) { rec.data.push(s); end = s[1]; } }
    rec.fn.sort((x, y) => x[1] - y[1] || y[2] - x[2]);
    nFiles++; nTok += rec.k.length; nFn += rec.fn.length;
    fs.writeSync(out, JSON.stringify(rec) + '\n');
}
fs.closeSync(out);
console.log(`dup_js_tokens: files=${nFiles} tokens=${nTok} functions=${nFn} parse_errors=${nErr}`);
