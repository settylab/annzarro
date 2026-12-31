// Dead exports and unreachable code in the JavaScript (M5 inventory, section 3).
//
//   NODE_MODULES=<dir with espree, eslint-scope, eslint-visitor-keys> \
//   node --max-old-space-size=2048 dead_js.mjs --data DIR [--root DIR/src] [--vendor DIR] [--selftest]
//
// --vendor DIR: the vendored libraries (static/vendor/js of a checkout, untracked): a function valued property whose
// name occurs in one of them is an option a library reads, and is not reported.
//
// Reads DIR/files.tsv (which files, and their class) and DIR/allfiles.txt (every tracked path, for the text
// search over docs, YAML and JSON) and the sources under --root. Writes DIR/dead_js.json. --selftest runs the
// detector on a planted tree in memory (positives and negative controls) and exits non zero when one is missed.
//
// Method: a tree shake at the grain of top level bindings.
//   * A module is LOADED when a page entry reaches it: <script src> in an HTML file, package.json "main", a string
//     naming a sibling file (Electron preload, Worker URL), static import / export from, and import() in live code.
//   * A top level binding is LIVE when live code refers to it. Live code is the eager top level code of a loaded
//     module (anything that is not a function, a class or a declaration with a side effect free initialiser), and
//     the body of every live binding. An import is resolved through re-export chains to the declaring module.
//     `import * as ns` counts ns.name as a use of name and any other use of ns as a use of everything; the same
//     holds for `const m = await import(..)`, destructured dynamic imports and `.then(({a}) => ..)`.
//   * The product pass starts at page entries. The test pass adds every test and tool module (all of its code),
//     and every (module path, export name) pair that a Python, HTML or Markdown file under tests or docs names.
//   * CommonJS (Electron) is mapped on the same model: require('./x') and module.exports = { .. }.
// Besides: class methods whose name occurs as a token nowhere else (comments excluded in JavaScript, included in
// other text), statements after return / throw / break / continue, and conditions that are a literal.
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const args = process.argv.slice(2);
const opt = (name, dflt) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : dflt; };
const DATA = opt('--data', process.env.DATA);
const SELFTEST = args.includes('--selftest');
if (!DATA && !SELFTEST) { console.error('usage: dead_js.mjs --data DIR [--root DIR/src] [--selftest]'); process.exit(2); }
const ROOT = opt('--root', DATA ? path.join(DATA, 'src') : '');
const NM = process.env.NODE_MODULES || opt('--node-modules');
if (!NM) { console.error('set NODE_MODULES to the directory holding espree and eslint-scope'); process.exit(2); }
const require = createRequire(path.join(path.resolve(NM), '..') + path.sep);
const espree = require('espree');
const eslintScope = require('eslint-scope');
const KEYS = require('eslint-visitor-keys').KEYS;

// Method names a runtime calls without the name appearing at a call site.
const PROTOCOL = new Set(['constructor', 'toString', 'toJSON', 'valueOf', 'then', 'catch', 'finally', 'next', 'return', 'throw',
  'connectedCallback', 'disconnectedCallback', 'attributeChangedCallback', 'adoptedCallback', 'handleEvent', 'observedAttributes',
  'get', 'set', 'has', 'deleteProperty', 'ownKeys', 'apply', 'construct', 'length', 'size', 'name', 'message']);
const PURE_NEW = new Set(['Map', 'Set', 'WeakMap', 'WeakSet', 'Array', 'RegExp', 'Error', 'Float32Array', 'Float64Array', 'Uint8Array',
  'Uint16Array', 'Uint32Array', 'Int8Array', 'Int16Array', 'Int32Array', 'Uint8ClampedArray', 'TextEncoder', 'TextDecoder', 'Intl.Collator',
  'Intl.NumberFormat', 'Intl.DateTimeFormat', 'URLSearchParams', 'AbortController', 'EventTarget']);
const PURE_CALL = new Set(['Object.freeze', 'Object.keys', 'Object.values', 'Object.entries', 'Object.fromEntries', 'Object.assign',
  'Object.create', 'Symbol', 'Symbol.for', 'Array.from', 'Array.of', 'String', 'Number', 'Boolean', 'Math.max', 'Math.min', 'Math.pow',
  'Math.sqrt', 'Math.log', 'Math.round', 'Math.floor', 'Math.ceil', 'JSON.parse', 'JSON.stringify', 'Number.parseInt', 'Number.parseFloat',
  'parseInt', 'parseFloat']);
const TEXT_EXT = new Set(['.py', '.html', '.md', '.rst', '.txt', '.json', '.yml', '.yaml', '.sh', '.toml', '.cfg', '.css', '.in']);
const WORD = /[A-Za-z_$][\w$]*/g;

function calleeName(n) {
  if (n.type === 'Identifier') return n.name;
  if (n.type === 'MemberExpression' && !n.computed && n.object.type === 'Identifier' && n.property.type === 'Identifier') return n.object.name + '.' + n.property.name;
  return null;
}
function pure(n) {
  if (!n) return true;
  switch (n.type) {
    case 'Literal': case 'Identifier': case 'FunctionExpression': case 'ArrowFunctionExpression': case 'ThisExpression': case 'MetaProperty': return true;
    case 'ClassExpression': return !classEager(n);
    case 'TemplateLiteral': return n.expressions.every(pure);
    case 'ObjectExpression': return n.properties.every((p) => p.type === 'SpreadElement' ? pure(p.argument) : (!p.computed || pure(p.key)) && pure(p.value));
    case 'ArrayExpression': return n.elements.every((e) => !e || (e.type === 'SpreadElement' ? pure(e.argument) : pure(e)));
    case 'UnaryExpression': return n.operator !== 'delete' && pure(n.argument);
    case 'BinaryExpression': case 'LogicalExpression': return pure(n.left) && pure(n.right);
    case 'ConditionalExpression': return pure(n.test) && pure(n.consequent) && pure(n.alternate);
    case 'MemberExpression': return pure(n.object) && (!n.computed || pure(n.property));
    case 'ChainExpression': return pure(n.expression);
    case 'NewExpression': return PURE_NEW.has(calleeName(n.callee)) && n.arguments.every(pure);
    case 'CallExpression': return PURE_CALL.has(calleeName(n.callee)) && n.arguments.every((a) => a.type === 'SpreadElement' ? pure(a.argument) : pure(a));
    case 'TaggedTemplateExpression': return false;
    default: return false;
  }
}
function classEager(n) {
  return n.body.body.some((m) => m.type === 'StaticBlock' || (m.type === 'PropertyDefinition' && m.static && !pure(m.value)));
}
function patternNames(p, out = []) {
  if (!p) return out;
  if (p.type === 'Identifier') out.push(p.name);
  else if (p.type === 'ObjectPattern') p.properties.forEach((q) => patternNames(q.type === 'RestElement' ? q.argument : q.value, out));
  else if (p.type === 'ArrayPattern') p.elements.forEach((q) => patternNames(q, out));
  else if (p.type === 'AssignmentPattern') patternNames(p.left, out);
  else if (p.type === 'RestElement') patternNames(p.argument, out);
  return out;
}
function walk(node, parent, fn) {
  if (!node || typeof node.type !== 'string') return;
  node.parent = parent;
  fn(node);
  for (const k of KEYS[node.type] || []) {
    const c = node[k];
    if (Array.isArray(c)) for (const x of c) walk(x, node, fn); else if (c) walk(c, node, fn);
  }
}
const posix = (p) => p.split(path.sep).join('/');
function resolveSpec(fromRel, spec, has) {
  if (typeof spec !== 'string') return null;
  let rel = null;
  const m = /^(?:\.?\/)?(?:static\/)(js\/.*)$/.exec(spec);
  if (spec.startsWith('.')) rel = posix(path.posix.normalize(path.posix.join(path.posix.dirname(fromRel), spec)));
  if (m && !(rel && has(rel))) rel = 'static/' + m[1];
  if (!rel) return null;
  rel = rel.replace(/[?#].*$/, '');
  for (const c of [rel, rel + '.js', rel + '/index.js', rel + '.mjs']) if (has(c)) return c;
  return { missing: rel };
}

// ---- one module -> intermediate form -------------------------------------------------------------------------
function analyse(rel, text, kind) {
  // kind: 'esm' | 'cjs' | 'script'
  let ast = null; let srcType = kind === 'esm' ? 'module' : 'script'; let err = null;
  const parse = (sourceType) => espree.parse(text, { ecmaVersion: 'latest', sourceType, range: true, loc: true, comment: true, tokens: true,
    ecmaFeatures: { globalReturn: sourceType !== 'module' } });
  try { ast = parse(srcType); } catch (e) {
    err = String(e.message);
    try { srcType = srcType === 'module' ? 'script' : 'module'; ast = parse(srcType); err = null; } catch (e2) { return { rel, error: err }; }
  }
  const isModule = srcType === 'module';
  const cjs = !isModule && kind === 'cjs';
  const mod = { rel, kind: isModule ? 'esm' : (cjs ? 'cjs' : 'script'), lines: text.split('\n').length - (text.endsWith('\n') ? 1 : 0),
    units: [], bindings: Object.create(null), imports: Object.create(null), sideImports: [], exports: Object.create(null), stars: [], rootRefs: [], dyn: [], strings: [], methods: [],
    unreachable: [], constcond: [], tokens: new Map(), unresolvedDyn: [], marks: {} };
  // tokens (comments are not in the token list); words inside strings and templates count too
  const bump = (w) => mod.tokens.set(w, (mod.tokens.get(w) || 0) + 1);
  for (const t of ast.tokens) {
    if (t.type === 'Identifier' || t.type === 'Keyword' || t.type === 'Boolean' || t.type === 'Null') bump(t.value);
    else if (t.type === 'PrivateIdentifier') bump('#' + t.value);
    else if (t.type === 'String' || t.type === 'Template' || t.type === 'RegularExpression' || t.type === 'JSXText') for (const w of t.value.match(WORD) || []) bump(w);
  }
  const commentEnd = new Map();
  for (const c of ast.comments) commentEnd.set(c.loc.end.line, c);
  const lineText = text.split('\n');
  const span = (node) => {
    let start = node.loc.start.line;
    for (;;) {
      const c = commentEnd.get(start - 1);
      if (!c || lineText[c.loc.start.line - 1].slice(0, c.loc.start.column).trim() !== '') break;
      start = c.loc.start.line;
    }
    return [start, node.loc.end.line];
  };
  const okMark = (line) => /export-unused-ok:/.test((lineText[line - 1] || '') + (lineText[line - 2] || ''));

  walk(ast, null, () => {});
  const scopeManager = eslintScope.analyze(ast, { ecmaVersion: 2022, sourceType: srcType, nodejsScope: cjs, childVisitorKeys: KEYS, fallback: 'iteration' });
  let top = scopeManager.globalScope;
  if (isModule || cjs) top = top.childScopes[0] || top;

  // top level statements -> units
  const addUnit = (node, names, lazy, extra = {}) => {
    const [s, e] = span(extra.spanNode || node);
    const u = { id: mod.units.length, range: (extra.rangeNode || node).range, names, lazy, start: s, end: e, line: node.loc.start.line,
      refs: new Set(), uses: [], dyn: [], type: extra.type || node.type };
    mod.units.push(u);
    for (const n of names) mod.bindings[n] = { unit: u.id, name: n, line: node.loc.start.line, start: s, end: e, lazy, kind: extra.type || node.type, mark: okMark(node.loc.start.line) };
    return u;
  };
  const declUnits = (decl, outer) => {
    if (decl.type === 'FunctionDeclaration') addUnit(decl, decl.id ? [decl.id.name] : ['*default*'], true, { spanNode: outer, rangeNode: outer });
    else if (decl.type === 'ClassDeclaration') addUnit(decl, decl.id ? [decl.id.name] : ['*default*'], !classEager(decl), { spanNode: outer, rangeNode: outer });
    else if (decl.type === 'VariableDeclaration') {
      const one = decl.declarations.length === 1;
      for (const d of decl.declarations) {
        addUnit(d, patternNames(d.id), pure(d.init), { spanNode: one ? outer : d, rangeNode: one ? outer : d,
          type: d.init && /Function/.test(d.init.type) ? 'function' : (d.init && d.init.type === 'ClassExpression' ? 'class' : decl.kind) });
      }
    }
  };
  const cjsExport = (stmt) => {
    // module.exports = {a, b: c}; module.exports.x = y; exports.x = y  -> true when the statement was consumed
    if (stmt.type !== 'ExpressionStatement' || stmt.expression.type !== 'AssignmentExpression') return false;
    const l = stmt.expression.left; const r = stmt.expression.right;
    const isME = (n) => n.type === 'MemberExpression' && !n.computed && n.object.type === 'Identifier' && n.object.name === 'module' && n.property.name === 'exports';
    const setExp = (name, value, at) => {
      if (value.type === 'Identifier' && mod.bindings[value.name]) { mod.exports[name] = { local: value.name, line: at.loc.start.line }; return true; }
      return false;
    };
    if (isME(l) && r.type === 'ObjectExpression') {
      let all = true; const rest = [];
      for (const p of r.properties) {
        if (p.type === 'Property' && !p.computed && p.key.type === 'Identifier' && setExp(p.key.name, p.value, p)) continue;
        all = false; rest.push(p);
      }
      mod.cjsExportRest = rest.map((p) => p.range);
      mod.cjsExportStmt = stmt.range;
      return all ? true : 'partial';
    }
    const target = l.type === 'MemberExpression' && !l.computed && (isME(l.object) || (l.object.type === 'Identifier' && l.object.name === 'exports')) ? l.property.name : null;
    if (target && setExp(target, r, stmt)) return true;
    return false;
  };
  const rootRanges = [];
  const body = ast.body;
  // first pass: declarations (so that module.exports can see every binding)
  for (const stmt of body) {
    if (stmt.type === 'ImportDeclaration') continue;
    if (stmt.type === 'ExportNamedDeclaration' && stmt.declaration) declUnits(stmt.declaration, stmt);
    else if (stmt.type === 'ExportDefaultDeclaration') {
      const d = stmt.declaration;
      if (d.type === 'FunctionDeclaration' || d.type === 'ClassDeclaration') declUnits(d, stmt);
      else if (d.type !== 'Identifier') addUnit(stmt, ['*default*'], pure(d), { type: 'default' });
    } else if (stmt.type === 'FunctionDeclaration' || stmt.type === 'ClassDeclaration' || stmt.type === 'VariableDeclaration') declUnits(stmt, stmt);
  }
  for (const stmt of body) {
    if (stmt.type === 'ImportDeclaration') {
      const src = stmt.source.value;
      if (!stmt.specifiers.length) mod.sideImports.push(src);
      for (const s of stmt.specifiers) {
        mod.imports[s.local.name] = { src, name: s.type === 'ImportNamespaceSpecifier' ? '*' : s.type === 'ImportDefaultSpecifier' ? 'default' : (s.imported.name ?? s.imported.value), line: stmt.loc.start.line };
      }
      mod.sideImports.push(src);
    } else if (stmt.type === 'ExportAllDeclaration') {
      if (stmt.exported) mod.exports[stmt.exported.name] = { from: stmt.source.value, name: '*', line: stmt.loc.start.line, mark: okMark(stmt.loc.start.line) };
      else mod.stars.push(stmt.source.value);
      mod.sideImports.push(stmt.source.value);
    } else if (stmt.type === 'ExportNamedDeclaration') {
      if (stmt.declaration) {
        const d = stmt.declaration;
        const names = d.type === 'VariableDeclaration' ? d.declarations.flatMap((x) => patternNames(x.id)) : [d.id.name];
        for (const n of names) mod.exports[n] = { local: n, line: stmt.loc.start.line, mark: okMark(stmt.loc.start.line) };
      } else {
        for (const s of stmt.specifiers) {
          const exported = s.exported.name ?? s.exported.value; const local = s.local.name ?? s.local.value;
          const mark = okMark(s.loc.start.line) || okMark(stmt.loc.start.line);
          if (stmt.source) mod.exports[exported] = { from: stmt.source.value, name: local, line: s.loc.start.line, mark };
          else if (mod.imports[local]) mod.exports[exported] = { from: mod.imports[local].src, name: mod.imports[local].name, line: s.loc.start.line, mark };
          else mod.exports[exported] = { local, line: s.loc.start.line, mark, list: true };
        }
        if (stmt.source) mod.sideImports.push(stmt.source.value);
      }
    } else if (stmt.type === 'ExportDefaultDeclaration') {
      const d = stmt.declaration;
      if (d.type === 'Identifier') {
        mod.exports.default = mod.imports[d.name] ? { from: mod.imports[d.name].src, name: mod.imports[d.name].name, line: stmt.loc.start.line }
          : { local: d.name, line: stmt.loc.start.line, mark: okMark(stmt.loc.start.line), list: true };
      } else mod.exports.default = { local: '*default*', line: stmt.loc.start.line, mark: okMark(stmt.loc.start.line) };
    } else if (stmt.type === 'FunctionDeclaration' || stmt.type === 'ClassDeclaration' || stmt.type === 'VariableDeclaration') {
      // done in the first pass
    } else if (cjs && cjsExport(stmt) === true) {
      // consumed: an export list is not a use
    } else rootRanges.push(stmt.range);
  }
  // CommonJS imports: const x = require('./y'); const {a} = require('./y')
  if (cjs) {
    for (const u of mod.units) {
      const node = findDeclarator(body, u);
      if (!node || !node.init) continue;
      const init = node.init;
      if (init.type === 'CallExpression' && init.callee.type === 'Identifier' && init.callee.name === 'require' && init.arguments[0] && init.arguments[0].type === 'Literal') {
        const src = init.arguments[0].value;
        if (typeof src !== 'string' || !src.startsWith('.')) continue;
        if (node.id.type === 'Identifier') mod.imports[node.id.name] = { src, name: '*', line: node.loc.start.line, cjsUnit: u.id };
        else if (node.id.type === 'ObjectPattern' && node.id.properties.every((p) => p.type === 'Property' && !p.computed && p.value.type === 'Identifier')) {
          for (const p of node.id.properties) mod.imports[p.value.name] = { src, name: p.key.name, line: node.loc.start.line, cjsUnit: u.id };
        } else continue;
        mod.sideImports.push(src);
        for (const n of u.names) delete mod.bindings[n];
        u.isRequire = true;
      }
    }
  }
  const unitAt = (pos) => {
    let lo = 0; let hi = mod.units.length - 1;
    while (lo <= hi) { const mid = (lo + hi) >> 1; const u = mod.units[mid]; if (pos < u.range[0]) hi = mid - 1; else if (pos >= u.range[1]) lo = mid + 1; else return u; }
    return null;
  };
  mod.units.sort((a, b) => a.range[0] - b.range[0]);
  mod.units.forEach((u, i) => { u.id = i; for (const n of u.names) if (mod.bindings[n]) mod.bindings[n].unit = i; });
  for (const k of Object.keys(mod.imports)) if (mod.imports[k].cjsUnit !== undefined) delete mod.imports[k].cjsUnit;
  const inRanges = (pos, ranges) => ranges && ranges.some((r) => pos >= r[0] && pos < r[1]);
  const sink = (pos) => {
    // which unit owns the code at pos; null = eager top level code
    if (cjs && mod.cjsExportStmt && pos >= mod.cjsExportStmt[0] && pos < mod.cjsExportStmt[1] && !inRanges(pos, mod.cjsExportRest)) return 'skip';
    const u = unitAt(pos);
    if (!u || u.isRequire) return null;
    return u;
  };
  const addUse = (pos, use) => { const u = sink(pos); if (u === 'skip') return; if (u && u.lazy) u.uses.push(use); else mod.rootRefs.push(use); };
  const nsUse = (id) => {
    const p = id.parent;
    if (p && p.type === 'MemberExpression' && p.object === id) {
      if (!p.computed && p.property.type === 'Identifier') return p.property.name;
      if (p.computed && p.property.type === 'Literal' && typeof p.property.value === 'string') return p.property.value;
    }
    return '*';
  };
  // references to top level variables
  for (const v of top.variables) {
    const imp = mod.imports[v.name];
    const isBinding = !!mod.bindings[v.name];
    if (!imp && !isBinding) continue;
    for (const ref of v.references) {
      const id = ref.identifier;
      if (ref.init && !imp) continue;
      const p = id.parent;
      if (p && p.type === 'ExportSpecifier') continue;
      if (p && p.type === 'ExportDefaultDeclaration' && p.declaration === id) continue;
      if (imp) {
        if (ref.init) continue;
        addUse(id.range[0], { src: imp.src, name: imp.name === '*' ? nsUse(id) : imp.name });
      } else addUse(id.range[0], { local: v.name });
    }
  }
  // dynamic imports, require() not bound at top level, worker URLs, strings naming scripts
  const varUses = (declarator) => {
    // names taken from `const m = <import>` through m.name; '*' when m escapes
    if (declarator.id.type === 'ObjectPattern') {
      if (declarator.id.properties.some((q) => q.type === 'RestElement' || q.computed)) return ['*'];
      return declarator.id.properties.map((q) => q.key.name ?? q.key.value);
    }
    if (declarator.id.type !== 'Identifier') return ['*'];
    const sc = scopeManager.acquire(enclosingFunction(declarator)) || top;
    let v = null;
    for (let s = innermostScope(scopeManager, declarator); s && !v; s = s.upper) v = s.set.get(declarator.id.name) || null;
    if (!v) return ['*'];
    void sc;
    const names = new Set();
    for (const r of v.references) { if (r.init || r.identifier === declarator.id) continue; names.add(nsUse(r.identifier)); }
    return names.has('*') ? ['*'] : [...names];
  };
  const importNames = (node) => {
    let p = node.parent; let cur = node;
    while (p && (p.type === 'AwaitExpression' || p.type === 'ChainExpression' || p.type === 'ParenthesizedExpression')) { cur = p; p = p.parent; }
    if (!p) return ['*'];
    if (p.type === 'MemberExpression' && p.object === cur) {
      if (!p.computed && p.property.type === 'Identifier' && p.property.name === 'then' && p.parent.type === 'CallExpression' && p.parent.callee === p) {
        const f = p.parent.arguments[0];
        if (f && /Function/.test(f.type) && f.params.length === 1) {
          const a = f.params[0];
          if (a.type === 'ObjectPattern' && !a.properties.some((q) => q.type === 'RestElement' || q.computed)) return a.properties.map((q) => q.key.name ?? q.key.value);
          if (a.type === 'Identifier') {
            const fs2 = scopeManager.acquire(f); const v = fs2 && fs2.set.get(a.name);
            if (v) { const names = new Set(v.references.map((r) => nsUse(r.identifier))); return names.has('*') ? ['*'] : [...names]; }
          }
        }
        if (f && /Function/.test(f.type) && f.params.length === 0) return [];
        return ['*'];
      }
      if (!p.computed && p.property.type === 'Identifier' && (p.property.name === 'catch' || p.property.name === 'finally')) return cur.type === 'AwaitExpression' ? ['*'] : [];
      return [nsUse(cur.type === 'Identifier' ? cur : Object.assign({}, cur, { parent: p }))].map((x) => x);
    }
    if (p.type === 'VariableDeclarator' && p.init === cur) return varUses(p);
    if (p.type === 'ExpressionStatement') return [];
    return ['*'];
  };
  walk(ast, null, (n) => {
    if (n.type === 'ImportExpression' || (cjs && n.type === 'CallExpression' && n.callee.type === 'Identifier' && n.callee.name === 'require' && !isTopRequire(n, mod, unitAt))) {
      const a = n.type === 'ImportExpression' ? n.source : n.arguments[0];
      const u0 = sink(n.range[0]);
      const u = u0 === 'skip' ? null : u0;
      let spec = null; let pattern = false;
      if (a && a.type === 'Literal' && typeof a.value === 'string') spec = a.value;
      else if (a && a.type === 'TemplateLiteral') { spec = a.quasis.map((q) => q.value.cooked).join('\u0001'); pattern = a.expressions.length > 0; }
      if (spec === null) { if (n.type === 'ImportExpression') mod.unresolvedDyn.push(n.loc.start.line); return; }
      if (n.type !== 'ImportExpression' && !spec.startsWith('.')) return;
      const rec = { src: spec, pattern, names: pattern ? ['*'] : importNames(n), line: n.loc.start.line };
      if (u && u.lazy) u.dyn.push(rec); else mod.dyn.push(rec);
    } else if (n.type === 'Literal' && typeof n.value === 'string' && /\.m?js$/.test(n.value) && n.value.length < 200) {
      const p = n.parent;
      if (p && (p.type === 'ImportDeclaration' || p.type === 'ExportNamedDeclaration' || p.type === 'ExportAllDeclaration' || p.type === 'ImportExpression')) return;
      const u0 = sink(n.range[0]);
      mod.strings.push({ value: n.value, line: n.loc.start.line, unit: u0 && u0 !== 'skip' && u0.lazy ? u0.id : null });
    } else if (n.type === 'TemplateElement' && /[\w-]+\.m?js$/.test(n.value.cooked || '')) {
      const tail = /[\w./-]+\.m?js$/.exec(n.value.cooked)[0];
      mod.strings.push({ value: tail, line: n.loc.start.line, unit: -1, template: true });
    } else if (n.type === 'MethodDefinition' || (n.type === 'PropertyDefinition' && n.value && /Function/.test(n.value.type))) {
      if (n.computed) return;
      const name = n.key.type === 'PrivateIdentifier' ? '#' + n.key.name : (n.key.name ?? String(n.key.value));
      const cls = n.parent.parent;
      const [s, e] = span(n);
      const u0 = sink(n.range[0]);
      mod.methods.push({ name, cls: cls.id ? cls.id.name : '(anonymous)', kind: n.kind || 'field', static: !!n.static, line: n.loc.start.line, start: s, end: e,
        unit: u0 && u0 !== 'skip' ? u0.id : null });
    } else if (n.type === 'AssignmentExpression' && n.operator === '=' && /Function/.test(n.right.type) && n.left.type === 'MemberExpression' && !n.left.computed && n.left.property.type === 'Identifier') {
      const proto = n.left.object.type === 'MemberExpression' && !n.left.object.computed && n.left.object.property.name === 'prototype';
      const owner = proto ? text.slice(n.left.object.object.range[0], n.left.object.object.range[1]) : text.slice(n.left.object.range[0], Math.min(n.left.object.range[1], n.left.object.range[0] + 40));
      const stmt = n.parent.type === 'ExpressionStatement' ? n.parent : n;
      const [s, e] = span(stmt);
      const u0 = sink(n.range[0]);
      mod.methods.push({ name: n.left.property.name, cls: owner, kind: proto ? 'proto' : 'assign', static: false, line: n.loc.start.line, start: s, end: e, unit: u0 && u0 !== 'skip' ? u0.id : null });
    } else if (n.type === 'Property' && n.parent.type === 'ObjectExpression' && !n.computed && /Function/.test(n.value.type) && (n.key.type === 'Identifier' || typeof n.key.value === 'string')) {
      const [s, e] = span(n);
      const u0 = sink(n.range[0]);
      mod.methods.push({ name: n.key.name ?? n.key.value, cls: '{}', kind: 'prop', static: false, line: n.loc.start.line, start: s, end: e, unit: u0 && u0 !== 'skip' ? u0.id : null });
    } else if (n.type === 'BlockStatement' || n.type === 'Program' || n.type === 'SwitchCase') {
      const list = n.type === 'SwitchCase' ? n.consequent : n.body;
      const i = list.findIndex((s) => s.type === 'ReturnStatement' || s.type === 'ThrowStatement' || s.type === 'BreakStatement' || s.type === 'ContinueStatement');
      if (i >= 0) {
        const after = list.slice(i + 1).filter((s) => s.type !== 'FunctionDeclaration' && !(s.type === 'VariableDeclaration' && s.kind === 'var' && s.declarations.every((d) => !d.init)) && s.type !== 'EmptyStatement');
        if (after.length) mod.unreachable.push({ line: after[0].loc.start.line, end: after[after.length - 1].loc.end.line, after: list[i].type });
      }
    } else if (n.type === 'IfStatement' || n.type === 'ConditionalExpression' || n.type === 'WhileStatement' || n.type === 'DoWhileStatement' || n.type === 'ForStatement') {
      const t = n.test;
      const lit = (x) => x && (x.type === 'Literal' || (x.type === 'UnaryExpression' && x.operator === '!' && lit(x.argument)) || (x.type === 'Identifier' && x.name === 'undefined')
        || (x.type === 'TemplateLiteral' && !x.expressions.length) || x.type === 'ArrayExpression' || x.type === 'ObjectExpression' || /Function/.test(x.type));
      let constant = lit(t);
      if (!constant && t && t.type === 'LogicalExpression') constant = (lit(t.left) || lit(t.right)) ? 'part' : false;
      if (!constant && t && t.type === 'Identifier' && mod.bindings[t.name]) {
        const d = findDeclarator(body, mod.units[mod.bindings[t.name].unit]);
        if (d && d.parent && d.parent.kind === 'const' && d.init && d.init.type === 'Literal' && d.id.type === 'Identifier') constant = 'const ' + t.name;
      }
      if (constant && !((n.type === 'WhileStatement' || n.type === 'ForStatement' || n.type === 'DoWhileStatement') && t && t.type === 'Literal' && t.value === true)) {
        mod.constcond.push({ line: n.loc.start.line, type: n.type, how: constant === true ? 'literal' : constant, text: text.slice(t.range[0], Math.min(t.range[1], t.range[0] + 60)) });
      }
    }
  });
  return mod;
}
function findDeclarator(body, u) {
  if (!u) return null;
  for (const stmt of body) {
    if (stmt.range[1] <= u.range[0] || stmt.range[0] >= u.range[1]) continue;
    const d = stmt.type === 'ExportNamedDeclaration' && stmt.declaration ? stmt.declaration : stmt;
    if (d.type !== 'VariableDeclaration') return null;
    return d.declarations.find((x) => x.range[0] >= u.range[0] && x.range[1] <= u.range[1]) || null;
  }
  return null;
}
function isTopRequire(n, mod, unitAt) {
  const p = n.parent;
  if (!p || p.type !== 'VariableDeclarator' || p.init !== n) return false;
  const u = unitAt(n.range[0]);
  return !!(u && u.isRequire);
}
function enclosingFunction(n) { let p = n.parent; while (p && !/Function|Program/.test(p.type)) p = p.parent; return p; }
function innermostScope(sm, n) { for (let p = n; p; p = p.parent) { const s = sm.acquire(p, true); if (s) return s; } return null; }

// ---- the whole tree ------------------------------------------------------------------------------------------
function run(files, read) {
  // files: [{path, cls}] with cls from files.tsv; read(path) -> text or null
  const jsClass = (f) => {
    const p = f.path;
    if (!/\.(js|mjs|cjs)$/.test(p) || p.startsWith('@vendor/')) return null;
    if (/^static\/vendor\//.test(p) || /(^|\/)node_modules\//.test(p) || /\.min\.js$/.test(p)) return null;
    if (p.startsWith('annzarro/desktop/electron/test/')) return 'test';
    if (f.cls === 'js') return 'product';
    if (f.cls === 'tjs' || f.cls === 'tbrowser') return 'test';
    if (f.cls === 'tool') return 'tool';
    return null;
  };
  const mods = new Map(); const parseErrors = [];
  for (const f of files) {
    const role = jsClass(f);
    if (!role) continue;
    const text = read(f.path);
    if (text === null) continue;
    const kind = f.path.endsWith('.mjs') ? 'esm' : f.path.endsWith('.cjs') ? 'cjs' : (f.path.startsWith('static/js/') ? 'esm' : (/^\s*(import|export)\s/m.test(text) ? 'esm' : 'cjs'));
    const m = analyse(f.path, text, kind);
    if (m.error) { parseErrors.push({ path: f.path, error: m.error }); continue; }
    m.role = role; m.fileCls = f.cls;
    mods.set(f.path, m);
  }
  const has = (p) => mods.has(p);
  const product = [...mods.values()].filter((m) => m.role === 'product');

  // text files: script tags (entries), import mentions, tokens
  const textFiles = [];
  for (const f of files) {
    if (mods.has(f.path)) continue;
    const ext = path.posix.extname(f.path);
    const vendor = f.path.startsWith('@vendor/');
    if (!vendor && (!TEXT_EXT.has(ext) || /package-lock\.json$/.test(f.path) || /^static\/vendor\//.test(f.path) || /base_js_modules\.json$/.test(f.path))) continue;
    const text = read(f.path);
    if (text === null || text.length > (vendor ? 3e7 : 3e6)) continue;
    if (vendor) { textFiles.push({ path: f.path, role: 'vendor', text }); continue; }
    const role = f.cls === 'py' || f.cls === 'web' ? 'product' : (f.cls === 'tpy' || f.cls === 'tjs' || f.cls === 'tbrowser' ? 'test' : 'doc');
    textFiles.push({ path: f.path, role: /^annzarro\/tests\/|^tests\//.test(f.path) ? 'test' : role, text });
  }
  const entries = new Map(); // module -> reason
  const mentions = []; // {file, role, module, importish}
  const MOD_RE = /(?:static\/|['"`(/\s])(js\/[\w./-]+?\.js)\b/g;
  for (const t of textFiles) {
    if (t.role === 'vendor') continue;
    if (t.path.endsWith('.html')) {
      for (const m of t.text.matchAll(/<script\b[^>]*\bsrc\s*=([^>]+)>/g)) {
        const mm = /js\/[\w./-]+\.js/.exec(m[1]);
        if (mm && has('static/' + mm[0])) entries.set('static/' + mm[0], entries.get('static/' + mm[0]) || 'script tag in ' + t.path);
      }
    }
    const seen = new Set();
    for (const m of t.text.matchAll(MOD_RE)) {
      const target = 'static/' + m[1];
      if (!has(target)) continue;
      const before = t.text.slice(Math.max(0, m.index - 160), m.index);
      const importish = /\bimport\b[^;\n]*$|\bfrom\s*$|<script\b[^>]*$|\bsrc\s*=\s*$/.test(before);
      const key = target + '|' + importish;
      if (seen.has(key)) continue;
      seen.add(key);
      mentions.push({ file: t.path, role: t.role, module: target, importish });
    }
  }
  // package.json main and scripts naming JS files outside static/js
  for (const t of textFiles) {
    if (!/package\.json$/.test(t.path)) continue;
    let j = null; try { j = JSON.parse(t.text); } catch { continue; }
    const dir = path.posix.dirname(t.path);
    const cand = [];
    if (j.main) cand.push(j.main);
    for (const s of Object.values(j.scripts || {})) for (const w of String(s).match(/[\w./-]+\.m?js/g) || []) cand.push(w);
    const deep = (o) => { if (typeof o === 'string') { if (/\.m?js$/.test(o) && !o.includes('*')) cand.push(o); } else if (o && typeof o === 'object') Object.entries(o).forEach(([k, v]) => { if (k !== 'files') deep(v); }); };
    deep(j.build || {});
    for (const c of cand) {
      const r = posix(path.posix.normalize(path.posix.join(dir, c)));
      if (has(r) && mods.get(r).role === 'product') entries.set(r, entries.get(r) || 'named in ' + t.path);
    }
  }
  // any other text file naming a product script outside static/js by its file name (build scripts called from Python or YAML)
  for (const m of product) {
    if (m.rel.startsWith('static/js/') || entries.has(m.rel)) continue;
    const base = path.posix.basename(m.rel);
    const hit = textFiles.find((t) => t.role !== 'test' && t.role !== 'vendor' && !/package\.json$/.test(t.path) && t.text.includes(base) && /\.(py|yml|yaml|sh|toml)$/.test(t.path));
    if (hit) entries.set(m.rel, 'named in ' + hit.path);
  }

  // ---- propagation
  const state = { loaded: new Map(), live: new Map(), expUse: new Map(), missing: [] };
  const liveKey = (rel, name) => rel + '\u0000' + name;
  let phase = 'product';
  const queue = [];
  const resolve = (fromRel, spec) => {
    const r = resolveSpec(fromRel, spec, has);
    if (r && r.missing) { if (!/\.json$/.test(spec) && (spec.startsWith('.') || spec.includes('static/js'))) state.missing.push({ from: fromRel, spec }); return null; }
    return r;
  };
  const load = (rel, why) => {
    if (!rel || state.loaded.has(rel)) return;
    state.loaded.set(rel, { phase, why });
    queue.push(['module', rel]);
  };
  const liveBinding = (rel, name) => {
    const k = liveKey(rel, name);
    if (state.live.has(k)) return;
    state.live.set(k, phase);
    queue.push(['binding', rel, name]);
  };
  const exportNames = (rel, seen = new Set()) => {
    if (seen.has(rel) || !mods.has(rel)) return [];
    seen.add(rel);
    const m = mods.get(rel);
    const out = Object.keys(m.exports);
    for (const s of m.stars) { const r = resolve(rel, s); if (r) out.push(...exportNames(r, seen).filter((n) => n !== 'default')); }
    return out;
  };
  const useExport = (rel, name, fromRel, depth = 0) => {
    if (!mods.has(rel) || depth > 40) return;
    const m = mods.get(rel);
    if (name === '*') { for (const n of new Set(exportNames(rel))) useExport(rel, n, fromRel, depth + 1); return; }
    const e = m.exports[name];
    if (!e) {
      for (const s of m.stars) { const r = resolve(rel, s); if (r && exportNames(r).includes(name)) useExport(r, name, fromRel, depth + 1); }
      return;
    }
    const k = liveKey(rel, name);
    let rec = state.expUse.get(k);
    if (!rec) { rec = { product: new Set(), test: new Set() }; state.expUse.set(k, rec); }
    if (fromRel !== rel) rec[phase === 'product' ? 'product' : 'test'].add(fromRel);
    if (e.local) liveBinding(rel, e.local);
    else { const r = resolve(rel, e.from); if (r) { load(r, 'import'); useExport(r, e.name, fromRel === rel ? rel : fromRel, depth + 1); } }
  };
  const applyUse = (rel, use) => {
    if (use.local) { liveBinding(rel, use.local); return; }
    const r = resolve(rel, use.src);
    if (r) useExport(r, use.name, rel);
  };
  const applyDyn = (rel, d) => {
    if (d.pattern) {
      const base = d.src.startsWith('.') ? posix(path.posix.normalize(path.posix.join(path.posix.dirname(rel), d.src))) : d.src.replace(/^\.?\/?static\//, 'static/');
      const re = new RegExp('^' + base.split('\u0001').map((s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('.*') + '$');
      for (const cand of mods.keys()) if (re.test(cand)) { load(cand, 'import() pattern in ' + rel); useExport(cand, '*', rel); }
      return;
    }
    const r = resolve(rel, d.src);
    if (!r) return;
    load(r, 'import() in ' + rel);
    for (const n of d.names) useExport(r, n, rel);
  };
  const applyStrings = (rel, strings, unitId) => {
    for (const s of strings) {
      if (s.unit !== unitId) continue;
      const r = resolveSpec(rel, s.value.startsWith('.') || s.value.includes('/') ? s.value : './' + s.value, has);
      if (r && !r.missing && r !== rel && mods.get(r).role === 'product') load(r, 'string in ' + rel + ':' + s.line);
    }
  };
  const drain = () => {
    while (queue.length) {
      const [what, rel, name] = queue.pop();
      const m = mods.get(rel);
      if (what === 'module') {
        for (const s of m.sideImports) { const r = resolve(rel, s); if (r) load(r, 'import in ' + rel); }
        for (const u of m.rootRefs) applyUse(rel, u);
        for (const d of m.dyn) applyDyn(rel, d);
        applyStrings(rel, m.strings, null);
        // eager units: the body runs at load, the names stay dead until referenced
        for (const u of m.units) if (!u.lazy) { for (const d of u.dyn) applyDyn(rel, d); for (const n of u.names) if (m.bindings[n]) liveBinding(rel, n); }
        if (m.kind === 'script') for (const n of Object.keys(m.bindings)) void n;
      } else {
        const b = m.bindings[name];
        if (!b) continue;
        const u = m.units[b.unit];
        if (u.done) continue;
        u.done = phase;
        for (const n of u.names) if (!state.live.has(liveKey(rel, n))) state.live.set(liveKey(rel, n), phase + '-sibling');
        if (!u.lazy) continue;
        for (const use of u.uses) applyUse(rel, use);
        for (const d of u.dyn) applyDyn(rel, d);
        applyStrings(rel, m.strings, u.id);
      }
    }
  };
  // a path a test builds through a helper, js("utils/x.js") or path.resolve(dir, "../static/js/x.js"): match by suffix
  const bySuffix = (value) => {
    const norm = String(value).replace(/^(\.{1,2}\/)+/, '').replace(/^\//, '').replace(/[?#].*$/, '');
    if (!/[\w-]+\.m?js$/.test(norm)) return [];
    return product.filter((m) => m.rel === norm || m.rel.endsWith('/' + norm)).map((m) => m.rel);
  };
  // product pass
  for (const [rel, why] of entries) load(rel, why);
  for (const mn of mentions) {
    if (mn.role !== 'product' || !mn.importish) continue;
    const t = textFiles.find((x) => x.path === mn.file);
    if (t.path.endsWith('.html') && entries.has(mn.module)) continue;
    load(mn.module, 'import text in ' + mn.file);
    const words = new Set(t.text.match(WORD) || []);
    for (const n of exportNames(mn.module)) if (words.has(n)) useExport(mn.module, n, mn.file);
  }
  drain();
  // classic scripts share one global scope: a top level name of a loaded classic script is live when its token occurs in another file
  // (handled below through the token index, after counting)
  // test pass
  phase = 'test';
  for (const m of mods.values()) {
    if (m.role === 'product') continue;
    load(m.rel, m.role + ' module');
  }
  drain();
  for (const m of mods.values()) {
    if (m.role === 'product') continue;
    for (const u of m.units) { for (const use of u.uses) applyUse(m.rel, use); for (const d of u.dyn) applyDyn(m.rel, d); }
    for (const s of m.strings) {
      for (const cand of bySuffix(s.value)) {
        load(cand, 'string in ' + m.rel + ':' + s.line);
        for (const n of exportNames(cand)) if (m.tokens.has(n)) useExport(cand, n, m.rel);
      }
    }
  }
  const wordsOf = new Map();
  for (const mn of mentions) {
    if (mn.role === 'product') continue;
    const t = textFiles.find((x) => x.path === mn.file);
    if (!wordsOf.has(t.path)) wordsOf.set(t.path, new Set(t.text.match(WORD) || []));
    if (mn.importish) load(mn.module, 'import text in ' + mn.file);
    const words = wordsOf.get(t.path);
    for (const n of exportNames(mn.module)) if (words.has(n)) useExport(mn.module, n, mn.file);
  }
  for (const t of textFiles) {
    if (t.role !== 'test' && t.role !== 'doc') continue;
    if (!/\.(py|md|rst|html|sh|yml|yaml)$/.test(t.path)) continue;
    let words = null;
    for (const m of t.text.matchAll(/['"`]([\w./-]+\.m?js)['"`]/g)) {
      for (const cand of bySuffix(m[1])) {
        if (t.role === 'test') load(cand, 'string in ' + t.path);
        words = words || wordsOf.get(t.path) || new Set(t.text.match(WORD) || []);
        for (const n of exportNames(cand)) if (words.has(n)) useExport(cand, n, t.path);
      }
    }
  }
  drain();

  // ---- token index for the names we report
  const want = new Set();
  for (const m of product) {
    for (const n of Object.keys(m.bindings)) want.add(n);
    for (const n of Object.keys(m.exports)) want.add(n);
    for (const x of m.methods) want.add(x.name);
  }
  const tok = new Map(); // name -> {own: Map(file->n)}
  const add = (name, file, n, role) => {
    let r = tok.get(name);
    if (!r) { r = { files: new Map() }; tok.set(name, r); }
    r.files.set(file, { n, role });
  };
  for (const m of mods.values()) for (const [w, n] of m.tokens) if (want.has(w)) add(w, m.rel, n, m.role);
  for (const t of textFiles) {
    const counts = new Map();
    for (const w of t.text.match(WORD) || []) if (want.has(w)) counts.set(w, (counts.get(w) || 0) + 1);
    for (const [w, n] of counts) add(w, t.path, n, t.role);
    for (const w of t.text.match(/#[A-Za-z_$][\w$]*/g) || []) void w;
  }
  const elsewhere = (name, own) => {
    const r = tok.get(name); const out = { product: 0, test: 0, doc: 0, tool: 0, vendor: 0, files: [] };
    if (!r) return out;
    for (const [f, v] of r.files) { if (f === own) continue; out[v.role] = (out[v.role] || 0) + 1; if (out.files.length < 6) out.files.push(f); }
    return out;
  };

  // ---- results
  const out = { modules: [], unreachableModules: [], bindings: [], exports: [], methods: [], unreachable: [], constcond: [], parseErrors,
    unresolvedDyn: [], missing: state.missing, entries: [...entries].map(([m, why]) => ({ module: m, why })).sort((a, b) => a.module < b.module ? -1 : 1) };
  for (const m of product.sort((a, b) => (a.rel < b.rel ? -1 : 1))) {
    const ld = state.loaded.get(m.rel);
    const modState = !ld ? 'never' : ld.phase;
    out.modules.push({ path: m.rel, kind: m.kind, lines: m.lines, loaded: modState, why: ld ? ld.why : null, exports: Object.keys(m.exports).length, bindings: Object.keys(m.bindings).length });
    for (const l of m.unresolvedDyn) out.unresolvedDyn.push({ path: m.rel, line: l });
    if (modState !== 'product') {
      const ment = mentions.filter((x) => x.module === m.rel).map((x) => x.file + (x.importish ? ' (import)' : ''));
      out.unreachableModules.push({ path: m.rel, lines: m.lines, loaded: modState, why: ld ? ld.why : null, mentions: ment.slice(0, 8) });
    }
    const exportedLocal = new Map();
    for (const [n, e] of Object.entries(m.exports)) if (e.local) { if (!exportedLocal.has(e.local)) exportedLocal.set(e.local, []); exportedLocal.get(e.local).push(n); }
    for (const [name, b] of Object.entries(m.bindings)) {
      const st = state.live.get(liveKey(m.rel, name));
      const u = m.units[b.unit];
      let cls = !st ? 'nothing' : (st.startsWith('test') ? 'tests' : 'live');
      const el = elsewhere(name, m.rel);
      if (m.kind === 'script' && cls !== 'live') {
        // classic script: a top level name is a page global
        if (el.product) cls = 'live'; else if (el.test + el.doc + el.tool && cls === 'nothing') cls = 'tests';
      }
      if (cls === 'live') continue;
      out.bindings.push({ path: m.rel, name, line: b.line, start: b.start, end: b.end, lines: b.end - b.start + 1, kind: b.kind, cls, lazy: u.lazy,
        exported: exportedLocal.get(name) || [], mark: b.mark || (exportedLocal.get(name) || []).some((n) => m.exports[n].mark), siblings: u.names.length,
        moduleLoaded: modState, ownTokens: (m.tokens.get(name) || 0), elsewhere: el });
    }
    for (const [name, e] of Object.entries(m.exports)) {
      const rec = state.expUse.get(liveKey(m.rel, name)) || { product: new Set(), test: new Set() };
      const localState = e.local ? state.live.get(liveKey(m.rel, e.local)) : null;
      let cls;
      if (rec.product.size) cls = 'used';
      else if (e.local && localState && !localState.startsWith('test')) cls = rec.test.size ? 'export-tests-only' : 'export-surplus';
      else if (e.local) cls = rec.test.size || (localState && localState.startsWith('test')) ? 'dead-tests' : 'dead-nothing';
      else cls = rec.test.size ? 'reexport-tests-only' : 'reexport-unused';
      if (cls === 'used') continue;
      out.exports.push({ path: m.rel, name, line: e.line, cls, local: e.local || null, from: e.from || null, mark: !!e.mark, moduleLoaded: modState,
        testUsers: [...rec.test].sort().slice(0, 5), nTestUsers: rec.test.size, elsewhere: elsewhere(name, m.rel) });
    }
    const defs = new Map();
    for (const x of m.methods) defs.set(x.name, (defs.get(x.name) || 0) + 1);
    for (const x of m.methods) {
      if (PROTOCOL.has(x.name) || x.kind === 'constructor' || !tok.has(x.name)) continue;
      const own = (m.tokens.get(x.name) || 0);
      const el = elsewhere(x.name, m.rel);
      let allDefs = 0;
      for (const mm of mods.values()) for (const y of mm.methods) if (y.name === x.name && mm.rel !== m.rel) allDefs += 0;
      void allDefs;
      const ownRefs = own - defs.get(x.name);
      let cls = null;
      if (x.kind === 'assign' && /^on[a-z]/.test(x.name)) continue;
      if (el.vendor) continue;
      if (ownRefs <= 0 && !el.product && !el.test && !el.doc && !el.tool) cls = 'nothing';
      else if (ownRefs <= 0 && !el.product) cls = 'tests';
      if (!cls) continue;
      const u = x.unit === null ? null : m.units[x.unit];
      const ownerLive = u ? u.names.some((n) => { const s = state.live.get(liveKey(m.rel, n)); return s && !s.startsWith('test'); }) : true;
      out.methods.push({ path: m.rel, cls: cls, klass: x.cls, name: x.name, kind: x.kind, static: x.static, line: x.line, start: x.start, end: x.end, lines: x.end - x.start + 1,
        ownerLive, computedAccess: m.tokens.has('this') && /\bthis\s*\[/.test(read(m.rel) || ''), elsewhere: el });
    }
    for (const x of m.unreachable) out.unreachable.push({ path: m.rel, ...x, lines: x.end - x.line + 1 });
    for (const x of m.constcond) out.constcond.push({ path: m.rel, ...x });
  }
  // totals
  const sum = (a, f) => a.reduce((s, x) => s + f(x), 0);
  const by = (a, k) => { const o = {}; for (const x of a) { const key = typeof k === 'function' ? k(x) : x[k]; o[key] = o[key] || { n: 0, lines: 0 }; o[key].n++; o[key].lines += x.lines || 0; } return o; };
  out.totals = {
    productModules: product.length, productLines: sum(product, (m) => m.lines), testAndToolModules: mods.size - product.length,
    textFiles: textFiles.length, entries: entries.size,
    modulesLoaded: by(out.modules, 'loaded'),
    exportsTotal: sum(product, (m) => Object.keys(m.exports).length), bindingsTotal: sum(product, (m) => Object.keys(m.bindings).length),
    methodsTotal: sum(product, (m) => m.methods.length),
    exportsByClass: by(out.exports, 'cls'), bindingsByClass: by(out.bindings.filter((b) => b.moduleLoaded === 'product'), 'cls'),
    bindingsInUnloadedModules: by(out.bindings.filter((b) => b.moduleLoaded !== 'product'), 'cls'),
    methodsByClass: by(out.methods, 'cls'), unreachable: out.unreachable.length, constcond: out.constcond.length,
    marksOnDead: out.exports.filter((e) => e.mark).length,
  };
  return out;
}

// ---- self test -------------------------------------------------------------------------------------------------
function selftest() {
  const tree = {
    'templates/index.html': '<script type="module" src="{{ url_for(\'static\', filename=\'js/main.js\') }}"></script>',
    'static/js/main.js': "import { used, viaNs } from './a.js';\nimport * as ns from './b.js';\nimport './side.js';\nused(); viaNs(); ns.nsUsed();\n"
      + "const { dyn } = await import('./c.js');\ndyn();\nimport('./d.js').then((m) => m.thenUsed());\nfunction lazyDead() { return import('./never.js'); }\n"
      + "new Worker(new URL('./worker.js', import.meta.url));\n",
    'static/js/a.js': "export function used() { return helper(); }\nfunction helper() { return 1; }\nexport function viaNs() {}\n"
      + "export function deadExport() { return deadHelper(); }\nfunction deadHelper() { return 2; }\nexport function testOnly() {}\n"
      + "export function ownOnly() {}\nused.x = ownOnly;\nexport function pyTest() {}\nexport const cycleA = () => cycleB();\nexport const cycleB = () => cycleA();\n"
      + "export class K { live() {} neverCalled() { return 1; }\n  onlyTest() {} }\nnew K().live();\n",
    'static/js/b.js': "export function nsUsed() {}\nexport function nsDead() {}\nexport { reDead, reUsed } from './e.js';\n",
    'static/js/c.js': 'export function dyn() {}\nexport function dynDead() {}\nexport function helperOnly() {}\nexport function valueOf() {}\n',
    'static/js/d.js': 'export function thenUsed() {}\nexport function thenDead() {}\n',
    'static/js/e.js': 'export function reDead() {}\nexport function reUsed() {}\nexport function f() { if (false) { return 1; }\n return 2;\n f(); }\n',
    'static/js/side.js': "import { reUsed } from './b.js';\nreUsed();\n",
    'static/js/never.js': 'export function x() {}\n',
    'static/js/worker.js': 'self.onmessage = () => {};\n',
    'static/js/orphan.js': 'export function orphaned() {}\n',
    'annzarro/tests/js/a.test.mjs': "import { testOnly, K } from '../../../static/js/a.js';\ntestOnly(); new K().onlyTest();\n",
    'annzarro/tests/js/helper.test.mjs': "const js = (p) => new URL('../../../static/js/' + p, import.meta.url);\nconst { helperOnly } = await import(js('c.js'));\nhelperOnly();\n"
      + "const cj = createRequire(import.meta.url)('../../desktop/electron/lib2.js');\ncj.cjsTest();\n",
    'annzarro/tests/browser/test_a.py': "page.evaluate(\"import('/static/js/a.js').then(m => m.pyTest())\")\n",
    'annzarro/desktop/electron/package.json': '{"main": "main.js"}',
    'annzarro/desktop/electron/main.js': "const { a } = require('./lib');\nconst lib2 = require('./lib2');\na(); lib2.c();\nconst p = path.join(__dirname, 'preload.js');\n",
    'annzarro/desktop/electron/lib.js': 'function a() {}\nfunction b() {}\nmodule.exports = { a, b };\n',
    'annzarro/desktop/electron/lib2.js': 'function c() {}\nfunction d() {}\nfunction e() {}\nfunction cjsTest() {}\nmodule.exports = { c, d, e, cjsTest };\n',
    'annzarro/desktop/electron/preload.js': "const { d } = require('./lib2');\nd();\n",
  };
  const cls = (p) => p.startsWith('annzarro/tests/browser') ? 'tbrowser' : p.startsWith('annzarro/tests') ? (p.endsWith('.py') ? 'tpy' : 'tjs') : p.endsWith('.html') ? 'web' : p.endsWith('.json') ? 'other' : 'js';
  const out = run(Object.keys(tree).map((p) => ({ path: p, cls: cls(p) })), (p) => tree[p] ?? null);
  const b = (p, n) => (out.bindings.find((x) => x.path === p && x.name === n) || {}).cls || 'live';
  const e = (p, n) => (out.exports.find((x) => x.path === p && x.name === n) || {}).cls || 'used';
  const mth = (n) => (out.methods.find((x) => x.name === n) || {}).cls || 'live';
  const modl = (p) => out.modules.find((x) => x.path === p).loaded;
  const checks = [
    // planted positives
    ['deadExport is dead', b('static/js/a.js', 'deadExport'), 'nothing'], ['deadHelper is dead (only a dead caller)', b('static/js/a.js', 'deadHelper'), 'nothing'],
    ['cycleA is dead (mutual recursion)', b('static/js/a.js', 'cycleA'), 'nothing'], ['testOnly kept by a Node test', b('static/js/a.js', 'testOnly'), 'tests'],
    ['pyTest kept by a Python browser test', b('static/js/a.js', 'pyTest'), 'tests'], ['ownOnly: export keyword surplus', e('static/js/a.js', 'ownOnly'), 'export-surplus'],
    ['nsDead not used through the namespace', b('static/js/b.js', 'nsDead'), 'nothing'], ['dynDead not destructured', b('static/js/c.js', 'dynDead'), 'nothing'],
    ['thenDead not used in then()', b('static/js/d.js', 'thenDead'), 'nothing'], ['reDead re-export unused', e('static/js/b.js', 'reDead'), 'reexport-unused'],
    ['reDead declaration dead', b('static/js/e.js', 'reDead'), 'nothing'], ['orphan module never loaded', modl('static/js/orphan.js'), 'never'],
    ['never.js: import() in dead code', modl('static/js/never.js'), 'never'], ['method neverCalled', mth('neverCalled'), 'nothing'], ['method onlyTest', mth('onlyTest'), 'tests'],
    ['cjs b dead', b('annzarro/desktop/electron/lib.js', 'b'), 'nothing'], ['cjs e dead', b('annzarro/desktop/electron/lib2.js', 'e'), 'nothing'],
    ['helperOnly: a test imports through a path helper', b('static/js/c.js', 'helperOnly'), 'tests'], ['cjsTest: a test requires through createRequire', b('annzarro/desktop/electron/lib2.js', 'cjsTest'), 'tests'],
    ['an export named like an Object.prototype member', b('static/js/c.js', 'valueOf'), 'nothing'],
    ['code after return', out.unreachable.length, 1], ['constant condition', out.constcond.length, 1],
    // negative controls
    ['used is live', b('static/js/a.js', 'used'), 'live'], ['helper is live', b('static/js/a.js', 'helper'), 'live'], ['viaNs live', b('static/js/a.js', 'viaNs'), 'live'],
    ['nsUsed live', b('static/js/b.js', 'nsUsed'), 'live'], ['dyn live', b('static/js/c.js', 'dyn'), 'live'], ['thenUsed live', b('static/js/d.js', 'thenUsed'), 'live'],
    ['reUsed live through the barrel', b('static/js/e.js', 'reUsed'), 'live'], ['reUsed re-export used', e('static/js/b.js', 'reUsed'), 'used'],
    ['worker module loaded', modl('static/js/worker.js'), 'product'], ['side effect import loaded', modl('static/js/side.js'), 'product'],
    ['method live', mth('live'), 'live'], ['cjs a live', b('annzarro/desktop/electron/lib.js', 'a'), 'live'], ['cjs c live (namespace)', b('annzarro/desktop/electron/lib2.js', 'c'), 'live'],
    ['cjs d live (preload by string)', b('annzarro/desktop/electron/lib2.js', 'd'), 'live'], ['K live', b('static/js/a.js', 'K'), 'live'],
  ];
  let bad = 0;
  for (const [what, got, exp] of checks) { const ok = got === exp; if (!ok) bad++; console.log((ok ? 'ok   ' : 'FAIL ') + what + (ok ? '' : `: got ${got}, expected ${exp}`)); }
  console.log(`selftest: ${checks.length - bad}/${checks.length} passed`);
  process.exit(bad ? 1 : 0);
}

if (SELFTEST) selftest();
else {
  const rows = fs.readFileSync(path.join(DATA, 'files.tsv'), 'utf8').split('\n').slice(1).filter(Boolean).map((l) => { const c = l.split('\t'); return { path: c[0], cls: c[1] }; });
  const known = new Set(rows.map((r) => r.path));
  const allPath = path.join(DATA, 'allfiles.txt');
  if (fs.existsSync(allPath)) {
    for (const p of fs.readFileSync(allPath, 'utf8').split('\n').filter(Boolean)) {
      if (known.has(p)) continue;
      const cls = /^annzarro\/tests\/|^tests\//.test(p) ? 'tpy' : (/^(docs|design|scripts|packaging|\.github)\//.test(p) || !p.includes('/') ? 'tool' : 'other');
      if (/\.(js|mjs|cjs)$/.test(p) && !/^design\//.test(p)) continue; // JavaScript is taken from files.tsv only
      rows.push({ path: p, cls });
    }
  }
  const VENDOR = opt('--vendor', null);
  if (VENDOR) for (const n of fs.readdirSync(VENDOR).sort()) if (n.endsWith('.js')) rows.push({ path: '@vendor/' + n, cls: 'vendor' });
  const read = (p) => { try { if (p.startsWith('@vendor/')) return fs.readFileSync(path.join(VENDOR, p.slice(8)), 'utf8'); const st = fs.lstatSync(path.join(ROOT, p)); if (!st.isFile()) return null; return fs.readFileSync(path.join(ROOT, p), 'utf8'); } catch { return null; } };
  const out = run(rows, read);
  fs.writeFileSync(path.join(DATA, 'dead_js.json'), JSON.stringify(out, null, 1) + '\n');
  console.log(JSON.stringify(out.totals, null, 1));
  console.log('parse errors:', out.parseErrors.length, 'unresolved import():', out.unresolvedDyn.length, 'missing targets:', out.missing.length);
}
