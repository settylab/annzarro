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
    const texts = [...strings(c.headers), ...strings(c.patterns), ...strings(c.api), ...strings(c.handshake), ...strings(c.commands), ...strings(c.documents)];
    const numbers = new Map();
    const add = (n, why) => { if (n !== 0 && n !== 1 && !numbers.has(n)) numbers.set(n, why); };
    for (const [name, n] of Object.entries(c.limits)) {
        if (n === 0 || n === 1) continue;
        add(n, `limits.${name}`);
        if (/S$/.test(name)) add(n * 1000, `limits.${name} in milliseconds`);
    }
    const minuteNumbers = new Map();
    for (const [name, n] of Object.entries(c.limits)) if (/S$/.test(name) && n % 60 === 0) minuteNumbers.set(n / 60, `limits.${name} in minutes`);
    return { texts, numbers, minuteNumbers };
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

/** Every banned literal of `src` as `name:line: literal (why)`. A word of lower-case letters is banned by equality only: inside prose it is just a word. */
function scan(src, name, ban) {
    const hits = [];
    const toks = tokens(src);
    const minuteLines = new Set(toks.filter((t) => t.t === 'str' && /minutes?\b/i.test(t.v)).map((t) => t.line));   // a word of the code's own text, not of a comment
    const nearMinute = (line) => minuteLines.has(line);
    const test = (v, line, text) => {
        if (typeof v === 'string') {
            for (const b of ban.texts) {
                const word = /^[a-z]+$/.test(b);
                if (v === b || (b.length >= 4 && !word && v.includes(b))) { hits.push({ file: name, line, literal: v, why: `contract value ${JSON.stringify(b)}` }); return; }
            }
            const n = /^\s*[+-]?\d+(\.\d+)?\s*$/.test(v) ? Number(v) : NaN;     // Number('24'), +'30000'
            if (ban.numbers.has(n)) hits.push({ file: name, line, literal: v, why: ban.numbers.get(n) });
        } else if (ban.numbers.has(v)) hits.push({ file: name, line, literal: text ?? String(v), why: ban.numbers.get(v) });
        else if (ban.minuteNumbers.has(v) && nearMinute(line)) hits.push({ file: name, line, literal: text ?? String(v), why: ban.minuteNumbers.get(v) });
    };
    for (let k = 0; k < toks.length; k++) {
        const tk = toks[k];
        if (tk.t === 'str') { test(tk.v, tk.line); continue; }
        if (tk.t !== 'num') continue;
        let value = tk.v;
        let raw = tk.raw;
        let end = k;
        while (toks[end + 1] && toks[end + 1].t === 'op' && toks[end + 1].v === '*' && toks[end + 2] && toks[end + 2].t === 'num') {
            value *= toks[end + 2].v;
            raw += ` * ${toks[end + 2].raw}`;
            end += 2;
        }
        test(value, tk.line, raw);
        k = end;
    }
    return hits.filter((h, k) => hits.findIndex((o) => o.file === h.file && o.line === h.line && o.literal === h.literal) === k);
}

/** The allowed coincidences: a banned number that is another quantity here. Each entry names its file, literal and reason. */
const ALLOWED = [
    { file: 'static/js/agents/button-state.js', literal: '5 * 60 * 1000', why: 'how recently an agent counts as active in the button, 5 minutes; not the unlock key lifetime' },
    { file: 'static/js/agents/connect-prompt.js', literal: '300', why: 'a character count for text the agent sends (cleanBlock, oneLine); not limits.unlockKeyS seconds' },
    { file: 'static/js/agents/connect-prompt.js', literal: '10', why: 'the first octet of the 10.0.0.0/8 private range' },
    { file: 'static/js/agents/connect-prompt.js', literal: '3', why: 'the third capture group of the proxy pattern (the port); not limits.undosMax' },
    { file: 'static/js/agents/draw-lane.js', literal: '3', why: 'seconds to wait when a refusal gives no retry time; not limits.undosMax' },
    { file: 'static/js/agents/unlock-dialog.js', literal: 'unlock', why: 'the focus key of the Unlock button in the dialog, a name for the page; not the handshake purpose' },
    { file: 'annzarro/desktop/electron/agents-logic.js', literal: '10000', why: 'how often the hidden window is remade (M3-CONTRACT 10.3), not the heartbeat; the app reads no limit for it' },
    { file: 'static/js/agents/frame.js', literal: '300', why: 'a character count for an agent text; not limits.unlockKeyS seconds' },
    // The three below ARE the contract's values and belong to files outside this worker's list: each entry goes when the file reads the contract.
    { file: 'static/js/agents/panel-waiting.js', literal: '40', why: 'a title length for a panel, not limits.nameChars; coincidence' },
];

const files = () => [
    ...fs.readdirSync(agentsDir).filter((n) => n.endsWith('.js') && n !== 'contract.js').map((n) => [`static/js/agents/${n}`, path.join(agentsDir, n)]),
    ['annzarro/desktop/electron/agents-logic.js', path.join(root, 'annzarro/desktop/electron/agents-logic.js')],
];

test('the scanner reports a retyped value however it is spelled, and not a comment', () => {
    const ban = banned(contract);
    const lines = ["const MANY = Number('24');", "RENEW_MS = +'30000'", "const H = 'X-AnnZarro-Owner'", 'const A = 10 * 60 * 1000;',
        'const U = `${base}/api/v1/agent/stage`', 'const S = 8192', 'const R = /^[0-9a-f]{16}$/', 'const W = 5 * 60 * 1000'];
    for (const line of lines) assert.equal(scan(line, 'x.js', ban).length > 0, true, `not reported: ${line}`);
    for (const line of ['// const H = "X-AnnZarro-Owner"; 8192', '/* RENEW_MS = 30000 */ const q = 2', 'const x = 2 * 1000; // 10 * 60 * 1000', "const t = 'a // 8192'; const u = 7"]) {
        const hits = scan(line, 'x.js', ban);
        assert.deepEqual(hits.filter((h) => !/a \/\/ 8192/.test(h.literal)), [], `a comment was reported: ${line}`);
    }
    assert.equal(scan("const m = `${n} minutes`; const k = 5;", 'x.js', ban).length, 1, 'a 5 on a line that says minutes is the lifetime');
    assert.equal(scan('const k = 5; // minutes', 'x.js', ban).length, 0, 'a 5 beside a comment that says minutes is not');
});

test('no module of the page retypes a value of the contract', () => {
    const ban = banned(contract);
    const hits = files().flatMap(([name, file]) => scan(fs.readFileSync(file, 'utf8'), name, ban));
    const left = hits.filter((h) => !ALLOWED.some((a) => a.file === h.file && a.literal === h.literal));
    assert.deepEqual(left.map((h) => `${h.file}:${h.line}: ${h.literal}  (${h.why})`), [], 'read it from static/js/agents/contract.js, or allow it with a reason in ALLOWED');
    for (const a of ALLOWED) assert.ok(a.why && a.why.length > 10, `${a.file} ${a.literal}: an allowance gives its reason`);
});

test('every allowance still matches something', () => {
    const ban = banned(contract);
    const hits = files().flatMap(([name, file]) => scan(fs.readFileSync(file, 'utf8'), name, ban));
    const stale = ALLOWED.filter((a) => !hits.some((h) => h.file === a.file && h.literal === a.literal)).map((a) => `${a.file}: ${a.literal}`);
    assert.deepEqual(stale, []);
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
