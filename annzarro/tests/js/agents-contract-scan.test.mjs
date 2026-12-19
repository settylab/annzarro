// Holds the page to "types none of the contract's values again" by VALUE: every string of headers, patterns, api, handshake, commands and
// documents, and every number of limits beyond 0 and 1, is banned as a literal in the code (comments removed) of static/js/agents/ and of the
// desktop's agents-logic.js. A rename of a constant, `Number('24')`, `+'30000'` or `10 * 60 * 1000` keeps the value and so is still reported.
// Run: `node --test annzarro/tests/js/agents-contract-scan.test.mjs`.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

const root = path.resolve(import.meta.dirname, '../../..');
const agentsDir = path.join(root, 'static/js/agents');
const contract = JSON.parse(fs.readFileSync(path.join(agentsDir, 'contract.json'), 'utf8'));
const { minutes } = await import('../../../static/js/agents/connect-prompt.js');
const { viewBody } = await import('../../../static/js/agents/view-upload.js');

const strings = (v) => (typeof v === 'string' ? [v] : v && typeof v === 'object' ? Object.values(v).flatMap(strings) : []);

/** The banned strings and numbers, by value, read from the published contract. */
function banned(c) {
    const bodies = strings(c.patterns).map((p) => p.replace(/^\^/, '').replace(/\$$/, ''));     // `[0-9a-f]{16}` inside a longer regex or string
    const prefixes = ['/api/v1/', 'X-AnnZarro-'];                                                 // a root or a header name written in pieces
    const texts = [...strings(c.headers), ...strings(c.patterns), ...strings(c.api), ...strings(c.handshake), ...strings(c.commands), ...strings(c.documents), ...bodies, ...prefixes];
    const numbers = new Map();
    const add = (n, why) => { if (n !== 0 && n !== 1 && !numbers.has(n)) numbers.set(n, why); };
    for (const [name, n] of Object.entries(c.limits)) {
        if (n === 0 || n === 1) continue;
        add(n, `limits.${name}`);
        if (/S$/.test(name)) add(n * 1000, `limits.${name} in milliseconds`);
    }
    const minuteNumbers = new Map();
    for (const [name, n] of Object.entries(c.limits)) if (/S$/.test(name) && n % 60 === 0) minuteNumbers.set(n / 60, `limits.${name} in minutes`);
    const secondNumbers = new Map();
    for (const [name, n] of Object.entries(c.limits)) if (/S$/.test(name)) secondNumbers.set(n, `limits.${name} in seconds`);
    return { texts, numbers, minuteNumbers, secondNumbers, enums: Object.entries(c.enums) };
}

const cook = (s) => s.replace(/\\(u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|0|n|t|r|.)/g, (m, e) =>
    e[0] === 'u' || e[0] === 'x' ? String.fromCharCode(parseInt(e.slice(1), 16)) : ({ 0: '\0', n: '\n', t: '\t', r: '\r' })[e] ?? e);

/** Tokens of JavaScript code with the comments gone: strings and template text as `str`, regex sources as `str`, numbers as `num`, the rest as `op`. */
function tokens(src) {
    const out = [];
    let i = 0;
    let line = 1;
    const prevAllows = () => {
        const last = out[out.length - 1];
        return !last || (last.t === 'op' && !/^[)\]}]$/.test(last.v)) || (last.t === 'id' && /^(return|typeof|case|in|of|else|do)$/.test(last.v));
    };
    const template = (depthEnd) => {            // reads template text from i (after the backtick) to its closing backtick; `${` recurses
        let text = '';
        while (i < src.length && src[i] !== '`') {
            if (src[i] === '\\') { text += src.slice(i, i + 2); i += 2; continue; }
            if (src[i] === '$' && src[i + 1] === '{') {
                if (text) out.push({ t: 'str', v: cook(text), line });
                text = '';
                i += 2;
                let depth = 1;
                const start = out.length;
                while (i < src.length && depth) {
                    const before = i;
                    const tk = next(true);
                    if (tk && tk.t === 'op' && tk.v === '{') depth++;
                    if (tk && tk.t === 'op' && tk.v === '}') depth--;
                    if (i === before) i++;
                }
                void start;
                continue;
            }
            if (src[i] === '\n') line++;
            text += src[i++];
        }
        i++;
        if (text) out.push({ t: 'str', v: cook(text), line });
        void depthEnd;
    };
    const next = (inner) => {
        while (i < src.length) {
            const c = src[i];
            if (c === '\n') { line++; i++; continue; }
            if (/\s/.test(c)) { i++; continue; }
            if (c === '/' && src[i + 1] === '/') { while (i < src.length && src[i] !== '\n') i++; continue; }
            if (c === '/' && src[i + 1] === '*') { const e = src.indexOf('*/', i + 2); const stop = e < 0 ? src.length : e + 2; line += (src.slice(i, stop).match(/\n/g) || []).length; i = stop; continue; }
            if (c === "'" || c === '"') {
                let j = i + 1;
                while (j < src.length && src[j] !== c && src[j] !== '\n') j += src[j] === '\\' ? 2 : 1;
                const tk = { t: 'str', v: cook(src.slice(i + 1, j)), line };
                i = j + 1;
                if (!inner) out.push(tk); else out.push(tk);
                return tk;
            }
            if (c === '`') { i++; template(); return out[out.length - 1]; }
            if (c === '/' && prevAllows()) {                     // a regex literal: its source is a string to compare
                let j = i + 1;
                let cls = false;
                while (j < src.length && (src[j] !== '/' || cls) && src[j] !== '\n') { if (src[j] === '\\') j++; else if (src[j] === '[') cls = true; else if (src[j] === ']') cls = false; j++; }
                const tk = { t: 'str', v: src.slice(i + 1, j), line };
                i = j + 1;
                while (/[a-z]/.test(src[i] || '')) i++;
                out.push(tk);
                return tk;
            }
            const num = /^(?:0[xX][0-9a-fA-F_]+|(?:\d[\d_]*\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)/.exec(src.slice(i, i + 40));
            if (num && !/[\w$]/.test(src[i - 1] || '')) {
                const tk = { t: 'num', v: Number(num[0].replace(/_/g, '')), raw: num[0], line };
                i += num[0].length;
                out.push(tk);
                return tk;
            }
            const id = /^[A-Za-z_$][\w$]*/.exec(src.slice(i, i + 80));
            if (id) { const tk = { t: 'id', v: id[0], line }; i += id[0].length; out.push(tk); return tk; }
            const tk = { t: 'op', v: c, line };
            i++;
            out.push(tk);
            return tk;
        }
        return null;
    };
    while (i < src.length) { const before = i; next(false); if (i === before) i++; }
    return out;
}

/** A line that holds a banned literal on purpose says why: `// contract-value-ok: <reason of at least ten characters>`. */
const MARK = /\/\/\s*contract-value-ok:\s*(\S.{9,})/;
const markedLines = (src) => new Set(src.split('\n').flatMap((l, k) => (MARK.test(l) ? [k + 1] : [])));

/** The key sets of the object literals of `toks`: `{ line, keys, inWordsFor }`. A key is an identifier or a string after `{` or `,` and before `:`. */
function objectKeys(toks) {
    const stack = [];
    const out = [];
    for (let k = 0; k < toks.length; k++) {
        const tk = toks[k];
        if (tk.t !== 'op') {
            const top = stack[stack.length - 1];
            const prev = toks[k - 1];
            const after = toks[k + 1];
            if (top && top.curly && (tk.t === 'str' || tk.t === 'id') && prev && prev.t === 'op' && (prev.v === '{' || prev.v === ',') && after && after.t === 'op' && after.v === ':') top.keys.push(tk.v);
            continue;
        }
        if (tk.v === '(' || tk.v === '[' || tk.v === '{') {
            const before = toks[k - 1];
            const parent = stack[stack.length - 1];
            const frame = { curly: tk.v === '{', keys: [], line: tk.line, wordsFor: tk.v === '(' && before && before.t === 'id' && before.v === 'wordsFor' };
            frame.inWordsFor = Boolean(parent && parent.wordsFor);
            stack.push(frame);
        } else if (tk.v === ')' || tk.v === ']' || tk.v === '}') {
            const frame = stack.pop();
            if (frame && frame.curly) out.push(frame);
        }
    }
    return out;
}

/** The numbers of an expression of `*`, `**`, `+` and `-` between number tokens from `k`: `{ terms: [[value, raw]], end }`. */
function arithmetic(toks, k) {
    const terms = [];
    let end = k;
    let sum = 0;
    let sign = 1;
    for (;;) {
        let value = toks[end].v;
        let raw = toks[end].raw;
        while (toks[end + 1] && toks[end + 1].t === 'op' && toks[end + 1].v === '*') {
            const power = toks[end + 2] && toks[end + 2].t === 'op' && toks[end + 2].v === '*';
            const operand = toks[end + (power ? 3 : 2)];
            if (!operand || operand.t !== 'num') break;
            value = power ? value ** operand.v : value * operand.v;
            raw += power ? ` ** ${operand.raw}` : ` * ${operand.raw}`;
            end += power ? 3 : 2;
        }
        terms.push([value, raw, sign]);
        sum += sign * value;
        const op = toks[end + 1];
        if (op && op.t === 'op' && (op.v === '+' || op.v === '-') && toks[end + 2] && toks[end + 2].t === 'num') { sign = op.v === '+' ? 1 : -1; end += 2; continue; }
        break;
    }
    return { terms, sum, raw: terms.map(([, r, sg], i) => (i ? `${sg < 0 ? '-' : '+'} ` : '') + r).join(' '), end };
}

/**
 * Every banned literal of `src` as `{file, line, literal, why}`. A word of lower-case letters is banned by equality only: inside prose it is
 * just a word. A line carrying a `contract-value-ok` marker is left out unless `raw`.
 */
function scan(src, name, ban, raw = false) {
    const hits = [];
    const toks = tokens(src);
    const lines = src.split('\n');
    const minuteLines = new Set(toks.filter((t) => t.t === 'str' && /minutes?\b/i.test(t.v)).map((t) => t.line));   // a word of the code's own text, not of a comment
    const nearMinute = (line) => minuteLines.has(line);
    const hit = (line, literal, why) => hits.push({ file: name, line, literal, why, text: (lines[line - 1] || '').trim() });
    const test = (v, line, text) => {
        if (typeof v === 'string') {
            for (const b of ban.texts) {
                const word = /^[a-z]+$/.test(b);
                const [x, y] = /^x-annzarro-/i.test(b) ? [v.toLowerCase(), b.toLowerCase()] : [v, b];       // a header name is case-insensitive
                if (x === y || (b.length >= 4 && !word && x.includes(y))) { hit(line, v, `contract value ${JSON.stringify(b)}`); return; }
            }
            for (const m of v.matchAll(/(\d+)[\s-]*(minutes?|mins?|seconds?|secs?)\b/gi)) {       // a lifetime in a sentence: 'for 5 minutes', 'valid 10 minutes', 'a 5-minute window'
                const table = /^m/i.test(m[2]) ? ban.minuteNumbers : ban.secondNumbers;
                if (table.has(Number(m[1]))) hit(line, m[0], table.get(Number(m[1])));
            }
            const n = /^\s*[+-]?\d+(\.\d+)?\s*$/.test(v) ? Number(v) : NaN;     // Number('24'), +'30000'
            if (ban.numbers.has(n)) hit(line, v, ban.numbers.get(n));
        } else if (ban.numbers.has(v)) hit(line, text ?? String(v), ban.numbers.get(v));
        else if (ban.minuteNumbers.has(v) && nearMinute(line)) hit(line, text ?? String(v), ban.minuteNumbers.get(v));
    };
    for (let k = 0; k < toks.length; k++) {
        const tk = toks[k];
        if (tk.t === 'str') { test(tk.v, tk.line); continue; }
        if (tk.t !== 'num') continue;
        const sum = arithmetic(toks, k);
        for (const [value, rawText] of sum.terms) test(value, tk.line, rawText);
        if (sum.terms.length > 1) test(sum.sum, tk.line, sum.raw);          // `8191 + 1` is 8192
        k = sum.end;
    }
    for (const frame of objectKeys(toks)) {                                  // a hand-written table keyed by the members of an enumeration
        if (frame.inWordsFor) continue;
        for (const [enumName, members] of ban.enums) {
            const keys = frame.keys.filter((key, i) => members.includes(key) && frame.keys.indexOf(key) === i);
            if (keys.length >= 2) hit(frame.line, `{ ${keys.join(', ')} }`, `keys of enums.${enumName}: use wordsFor`);
        }
    }
    const marked = raw ? new Set() : markedLines(src);
    const found = hits.filter((h, k) => hits.findIndex((o) => o.file === h.file && o.line === h.line && o.literal === h.literal) === k);
    return found.filter((h) => !marked.has(h.line));
}

/**
 * The allowed coincidences, keyed by the text of the line (trimmed) and the file: a banned value that is another quantity there. A file of
 * this lane marks its own line instead: `// contract-value-ok: reason`. Neither passes a second, different literal on another line.
 */
const ALLOWED = [
    { file: 'static/js/agents/button-state.js', line: 'const ACTIVE_MS = 5 * 60 * 1000;', why: 'how recently an agent counts as active in the button, 5 minutes; not the unlock key lifetime' },
    { file: 'static/js/agents/panel-waiting.js', line: "const where = r.current ? ` ${panelWords({ type: r.current.type || ((r.panels || []).find((x) => x.id === r.current.panel) || {}).type, title: r.current.title }, 40)} (${Math.min(total, Math.max(1, Number(r.current.index) || 1))} of ${total})` : '';", why: 'a title length for a panel, not limits.nameChars; coincidence' },
];

const electron = path.join(root, 'annzarro/desktop/electron');
/** The modules the main process loads, found by following `require('./x')` from main.js (contract.js is the reader, not a user). */
function mainProcessFiles() {
    const seen = new Set();
    const walk = (name) => {
        if (seen.has(name) || name === 'contract') return;
        const file = path.join(electron, `${name}.js`);
        if (!fs.existsSync(file)) return;
        seen.add(name);
        for (const m of fs.readFileSync(file, 'utf8').matchAll(/require\('\.\/([\w-]+)'\)/g)) walk(m[1]);
    };
    walk('main');
    return [...seen].sort().map((n) => [`annzarro/desktop/electron/${n}.js`, path.join(electron, `${n}.js`)]);
}

const files = () => [
    ...fs.readdirSync(agentsDir).filter((n) => n.endsWith('.js') && n !== 'contract.js').map((n) => [`static/js/agents/${n}`, path.join(agentsDir, n)]),
    ...mainProcessFiles(),
];
const rawHits = () => {
    const ban = banned(contract);
    return files().flatMap(([name, file]) => scan(fs.readFileSync(file, 'utf8'), name, ban, true).map((h) => ({ ...h, marked: markedLines(fs.readFileSync(file, 'utf8')).has(h.line) })));
};
const allowed = (h) => h.marked || ALLOWED.some((a) => a.file === h.file && a.line === h.text);

test('the scanner reports a retyped value however it is spelled, and not a comment', () => {
    const ban = banned(contract);
    const lines = ["const MANY = Number('24');", "RENEW_MS = +'30000'", "const H = 'X-AnnZarro-Owner'", 'const A = 10 * 60 * 1000;',
        'const U = `${base}/api/v1/agent/stage`', 'const S = 8192', 'const R = /^[0-9a-f]{16}$/', 'const W = 5 * 60 * 1000',
        // N2(b): a root or a header name written in pieces, and a number written as a sum
        "const H = 'X-AnnZarro-' + 'Owner'", "const h = { ['X-AnnZarro-' + 'Owner']: owner }", "url('/api/v1/' + 'agent/' + path)", 'const MAX = 8191 + 1;', 'const T = 2 ** 13', 'const L = 9000 - 1200 + 392',
        // N3(1): a lifetime in a sentence, in minutes or seconds
        "const t = 'for 5 minutes'", "const t = '(valid 10 minutes, works once)'", "const t = `valid 10 minutes`", "const t = 'about 300 seconds'", "const t = '600 s'.replace(1, '600 seconds')", "const t = '1 minute then 30 seconds'",
        // N3(2): a table of words keyed by the members of one enumeration, quoted or not
        "export const MODE_WORDS = { replace: 'Replace', add: 'Add' };", 'const ENDED_WORDS = { accepted: 1, declined: 2 };', 'const q = { ask: 0, add: 1, change: 2 };',
        "const q = { 'ask': 0, 'change': 2 };", 'const q = { a: 1, hidden: 1, visible: 2 }',
        // N3(3): the body of an id pattern inside a regex or a string
        'const r = /x[0-9a-f]{16}/', "const r = new RegExp('[0-9a-f]{32}')", 'const r = /^[0-9a-f]{64}/u', "const r = '([0-9a-f]{16})-'",
        // R4 (L1): a header name in lower case (names are case-insensitive), a lifetime written as a hyphenated adjective
        "const v = response.headers.get('x-annzarro-instance')", "const h = 'x-annzarro-' + 'owner'", "const t = 'a 5-minute window'", "const t = 'a 10-minute key'"];
    for (const line of lines) assert.equal(scan(line, 'x.js', ban).length > 0, true, `not reported: ${line}`);
    for (const line of ['// const H = "X-AnnZarro-Owner"; 8192', '/* RENEW_MS = 30000 */ const q = 2', 'const x = 2 * 1000; // 10 * 60 * 1000', "const t = 'a // 8192'; const u = 7",
        "const t = 'in 2 minutes'", "const t = '1 minute'", 'const q = { ask: 0 }', "const q = { replace: 1, other: 2 }", "const w = wordsFor(enums.proposalModes, { replace: 'R', add: 'A' });",
        'const b = 7 + 1;', "const t = '7 minutes'"]) {
        const hits = scan(line, 'x.js', ban);
        assert.deepEqual(hits.filter((h) => !/a \/\/ 8192/.test(h.literal)), [], `a comment, a wordsFor argument or an unrelated value was reported: ${line}`);
    }
    assert.equal(scan("const m = `${n} minutes`; const k = 5;", 'x.js', ban).length, 1, 'a 5 on a line that says minutes is the lifetime');
    assert.equal(scan('const k = 5; // minutes', 'x.js', ban).length, 0, 'a 5 beside a comment that says minutes is not');
});

test('a marker on a line allows that line and no other', () => {
    const ban = banned(contract);
    const src = ["const a = 8192; // contract-value-ok: a pixel count of a test image, not the side", 'const b = 8192;'].join('\n');
    assert.deepEqual(scan(src, 'x.js', ban).map((h) => h.line), [2]);
    assert.equal(scan(src, 'x.js', ban, true).length, 2, 'raw keeps the marked line');
    assert.deepEqual(scan('const a = 8192; // contract-value-ok: short', 'x.js', ban).map((h) => h.line), [1], 'a marker with no real reason allows nothing');
});

test('the scan walks the page and the main process', () => {
    const names = files().map(([name]) => name);
    for (const must of ['annzarro/desktop/electron/agents-main.js', 'annzarro/desktop/electron/agents-logic.js', 'annzarro/desktop/electron/main.js', 'static/js/agents/api.js']) {
        assert.ok(names.includes(must), `the value scan does not read ${must}`);
    }
    assert.ok(!names.includes('annzarro/desktop/electron/contract.js'));
});

test('no module of the page or the main process retypes a value of the contract', () => {
    const left = rawHits().filter((h) => !allowed(h));
    assert.deepEqual(left.map((h) => `${h.file}:${h.line}: ${h.literal}  (${h.why})`), [], 'read it from the contract, or allow the line with a `// contract-value-ok: reason` marker (or an entry of ALLOWED)');
    for (const a of ALLOWED) assert.ok(a.why && a.why.length > 10, `${a.file} ${a.line}: an allowance gives its reason`);
});

test('every allowance still matches something', () => {
    const hits = rawHits();
    const stale = ALLOWED.filter((a) => !hits.some((h) => h.file === a.file && h.text === a.line)).map((a) => `${a.file}: ${a.line}`);
    assert.deepEqual(stale, [], 'an ALLOWED line that no longer holds a banned literal goes');
    const names = files();
    const idle = names.flatMap(([name, file]) => [...markedLines(fs.readFileSync(file, 'utf8'))].filter((line) => !hits.some((h) => h.file === name && h.line === line)).map((line) => `${name}:${line}`));
    assert.deepEqual(idle, [], 'a contract-value-ok marker on a line that holds nothing banned goes');
});

test('minutes() says whole minutes: a lifetime between two minutes is floored, never 1.5', () => {
    assert.equal(minutes(90), '1 minute');
    assert.equal(minutes(60), '1 minute');
    assert.equal(minutes(600), '10 minutes');
    assert.equal(minutes(30), '0 minutes');       // below a minute no lifetime is offered (the contract's shortest is 300 s); floored, not "0.5 minutes"
    assert.equal(minutes(0), '0 minutes');
});

test('F8b: a dormant count over the maximum says the range it must be in', () => {
    const maximum = contract.routes.view_put.body.properties.dormant.maximum;
    const page = 'a'.repeat(16);
    assert.throws(() => viewBody({ v: 1 }, [], null, maximum + 1, page, 'data/a.zarr'), new RegExp(`from 0 to ${maximum}\\b`));
    assert.doesNotThrow(() => viewBody({ v: 1 }, [], null, maximum, page, 'data/a.zarr'));
});
