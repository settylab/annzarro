// Formulas for custom table columns: an own tokenizer and recursive-descent parser, no eval.
// Pure: no DOM, no page imports.
//
// Grammar:  sum = product {("+"|"-") product}   product = unary {("*"|"/") unary}
//           unary = "-" unary | power           power = primary ["^" unary]
//           primary = number | name | "[" any name "]" | function "(" sum {"," sum} ")" | "(" sum ")"
// A bare name is letters, digits and _, not starting with a digit; any other name goes in square
// brackets and is kept exactly. A "]" inside brackets is written twice: [a]]b] is the name a]b.
// Outside brackets the signs U+2212, U+00B7, U+00D7 and U+00F7 read as - * * /. A function name
// counts as one only when "(" follows, so a column may be called log or min.
//
// TWO FORMS, ONE EVALUATOR. A text names its columns (parseFormula). The stored form
// ({ f: "$0 - 0.1875 * $1", of: [refA, refB] }) names them by slot; a user may not write $0.
// evaluate(tree, arrays, n) reads `arrays` (a Map, or a plain object) by the tree's own names:
// the column names for a parsed text, "$0", "$1" for a parsed stored form (parseFormula(f, true)).
// A missing array is an empty cell in every row, as is any non-finite value, at any step.

const FUNCS = { abs: [1, 1, Math.abs], sqrt: [1, 1, Math.sqrt], exp: [1, 1, Math.exp], log: [1, 1, Math.log], log2: [1, 1, Math.log2],
    log10: [1, 1, Math.log10], log1p: [1, 1, Math.log1p], min: [2, Infinity, Math.min], max: [2, Infinity, Math.max] };
const SIGNS = { '\u2212': '-', '\u00b7': '*', '\u00d7': '*', '\u00f7': '/' };
const NUMBER = /(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?/y;
const WORD = /[\p{L}_][\p{L}\p{Nd}_]*/uy;
const BARE = /^[\p{L}_][\p{L}\p{Nd}_]*$/u;
const SLOT = /\$\d+/y;
const DEEP = 'The formula is too deeply nested.';
const NEST = 64, HEIGHT = 1000;

function tokenize(text, slots) {
    const out = [], len = text.length;
    let i = 0;
    const sticky = (re) => { re.lastIndex = i; const m = re.exec(text); return m ? m[0] : null; };
    while (i < len) {
        const c = text[i];
        if (/\s/.test(c)) { i++; continue; }
        if (c === '[') {
            let j = i + 1, name = '';
            for (;;) {
                if (j >= len) throw new Error('A closing bracket ] is missing.');
                if (text[j] === ']') { if (text[j + 1] !== ']') break; name += ']'; j += 2; continue; }
                name += text[j++];
            }
            if (!name) throw new Error('A name in square brackets is empty.');
            out.push({ t: 'name', v: name, q: true, s: text.slice(i, j + 1), at: i });
            i = j + 1; continue;
        }
        const num = sticky(NUMBER);
        if (num && !Number.isFinite(Number(num))) throw new Error(`The number ${num} is too large.`);
        if (num) { out.push({ t: 'num', v: Number(num), s: num, at: i }); i += num.length; continue; }
        const word = sticky(WORD) || (slots ? sticky(SLOT) : null);
        if (word) { out.push({ t: 'name', v: word, q: false, s: word, at: i }); i += word.length; continue; }
        const op = SIGNS[c] || c;
        if ('+-*/^(),'.includes(op)) { out.push({ t: op, s: c, at: i }); i++; continue; }
        throw new Error(`The sign ${c} at place ${i + 1} is not part of a formula.`);
    }
    return out;
}

/** text -> tree. Nodes: {n} number, {col} name, {neg}, {op, a, b}, {fn, args}; h is the height. `slots`: read the stored form. */
// export-unused-ok: the table's formula columns (plan step 2 on) consume it
export function parseFormula(text, slots = false) {
    const ts = tokenize(String(text), slots);
    if (!ts.length) throw new Error('The formula is empty.');
    let p = 0, depth = 0;
    const take = (t) => (p < ts.length && ts[p].t === t ? ts[p++] : null);
    const mk = (node, ...kids) => {
        node.h = 1 + kids.reduce((m, k) => (k.h > m ? k.h : m), 0);
        if (node.h > HEIGHT) throw new Error(DEEP);
        return node;
    };
    const missing = () => new Error(p > 0 ? `Something is missing after ${ts[p - 1].s}.` : `Something is missing before ${ts[p].s}.`);
    const stray = () => new Error(ts[p].t === ',' ? 'A comma belongs only inside the brackets of a function.'
        : `An operator (+ - * / ^) is missing before ${ts[p].s}.`);
    const close = () => { if (!take(')')) throw p < ts.length ? stray() : new Error('A closing bracket ) is missing.'); };
    const enter = () => { if (++depth > NEST) throw new Error(DEEP); };
    const sum = () => {
        enter();
        let a = product();
        for (let o; (o = take('+') || take('-'));) { const b = product(); a = mk({ op: o.t, a, b }, a, b); }
        depth--;
        return a;
    };
    const product = () => {
        let a = unary();
        for (let o; (o = take('*') || take('/'));) { const b = unary(); a = mk({ op: o.t, a, b }, a, b); }
        return a;
    };
    const unary = () => {
        enter();
        let a;
        if (take('-')) { const k = unary(); a = mk({ neg: k }, k); } else a = power();
        depth--;
        return a;
    };
    const power = () => {
        const a = primary();
        if (!take('^')) return a;
        const b = unary();
        return mk({ op: '^', a, b }, a, b);
    };
    const primary = () => {
        const t = ts[p];
        if (!t || !(t.t === 'num' || t.t === 'name' || t.t === '(')) throw missing();
        p++;
        if (t.t === 'num') return { n: t.v, h: 1 };
        if (t.t === '(') { const a = sum(); close(); return a; }
        if (t.q || !take('(')) return { col: t.v, h: 1 };
        const f = FUNCS[t.v];
        if (!f) throw new Error(`${t.v} is not a function. The functions are ${Object.keys(FUNCS).join(', ')}.`);
        const args = [];
        if (!take(')')) { do args.push(sum()); while (take(',')); close(); }
        if (args.length < f[0] || args.length > f[1]) {
            throw new Error(`${t.v} takes ${f[1] === 1 ? 'one value' : 'two or more values'}, not ${args.length}.`);
        }
        return mk({ fn: t.v, args }, ...args);
    };
    const tree = sum();
    if (p < ts.length) throw ts[p].t === ')' ? new Error('A closing bracket ) has no opening bracket.') : stray();
    return tree;
}

/** The names a tree reads, each once, in order of first use. */
// export-unused-ok: the table's formula columns (plan step 2 on) consume it
export function namesIn(tree, out = new Set()) {
    if (tree.col !== undefined) out.add(tree.col);
    for (const k of [tree.a, tree.b, tree.neg, ...(tree.args || [])]) if (k) namesIn(k, out);
    return [...out];
}

/** Float64Array of length n; NaN is an empty cell. `arrays`: Map or plain object, see the header. */
// export-unused-ok: the table's formula columns (plan step 2 on) consume it
export function evaluate(tree, arrays, n) {
    const get = (k) => (arrays instanceof Map ? arrays.get(k) : Object.hasOwn(arrays, k) ? arrays[k] : undefined);
    const fin = (v) => (Number.isFinite(v) ? v : NaN);
    const build = (t) => {
        if (t.n !== undefined) return () => t.n;
        if (t.col !== undefined) {
            const a = get(t.col);
            if (a === null || a === undefined) return () => NaN;
            return (i) => { const v = a[i]; return typeof v === 'number' && Number.isFinite(v) ? v : NaN; };
        }
        if (t.neg) { const f = build(t.neg); return (i) => -f(i); }
        if (t.fn) {
            const fs = t.args.map(build), m = FUNCS[t.fn][2];
            return fs.length === 1 ? (i) => fin(m(fs[0](i))) : (i) => fin(m(...fs.map((f) => f(i))));
        }
        const fa = build(t.a), fb = build(t.b);
        switch (t.op) {
            case '+': return (i) => fin(fa(i) + fb(i));
            case '-': return (i) => fin(fa(i) - fb(i));
            case '*': return (i) => fin(fa(i) * fb(i));
            case '/': return (i) => fin(fa(i) / fb(i));
            default: return (i) => { const a = fa(i), b = fb(i); return a !== a || b !== b ? NaN : fin(Math.pow(a, b)); };
        }
    };
    const f = build(tree), out = new Float64Array(n);
    for (let i = 0; i < n; i++) out[i] = f(i);
    return out;
}

const PREC = { '+': 1, '-': 1, '*': 2, '/': 2 };
/** tree -> text with the fewest brackets that read back to the same tree; nameOf(key) writes a column. */
function print(t, nameOf, min = 1) {
    let s, p;
    if (t.n !== undefined) { s = String(t.n); p = 5; }
    else if (t.col !== undefined) { s = nameOf(t.col); p = 5; }
    else if (t.fn) { s = `${t.fn}(${t.args.map((a) => print(a, nameOf)).join(', ')})`; p = 5; }
    else if (t.neg) { s = `-${print(t.neg, nameOf, 3)}`; p = 3; }
    else if (t.op === '^') { s = `${print(t.a, nameOf, 5)}^${print(t.b, nameOf, 3)}`; p = 4; }
    else { p = PREC[t.op]; s = `${print(t.a, nameOf, p)} ${t.op} ${print(t.b, nameOf, p + 1)}`; }
    return p < min ? `(${s})` : s;
}
const quote = (name) => (BARE.test(name) ? name : `[${name.replaceAll(']', ']]')}]`);

/** A text -> the stored form. `resolve(name)` gives the reference kept in `of` (it may throw a sentence). */
// export-unused-ok: the table's formula columns (plan step 2 on) consume it
export function toSlots(text, resolve) {
    const tree = parseFormula(text), names = namesIn(tree);
    const of = names.map((name) => resolve(name));
    return { f: print(tree, (name) => `$${names.indexOf(name)}`), of };
}

/** The stored form -> a text; `nameOf(ref)` gives the operand's name now. */
// export-unused-ok: the table's formula columns (plan step 2 on) consume it
export function fromSlots(expr, nameOf) {
    const tree = parseFormula(expr.f, true);
    return print(tree, (k) => {
        const m = /^\$(\d+)$/.exec(k);
        if (!m) return quote(k);
        if (+m[1] >= expr.of.length) throw new Error(`The formula reads ${k}, but it holds ${expr.of.length} columns.`);
        return quote(nameOf(expr.of[+m[1]]));
    });
}

/** The old form of a drawn line, y - m * x, as the stored form: the same numbers, bit for bit. */
// export-unused-ok: the table's formula columns (plan step 2 on) consume it
export function fromLine({ y, x, m }) {
    if (!Number.isFinite(m)) throw new Error('The slope of the line is not a finite number.');
    return { f: `$0 - ${Object.is(m, -0) ? '-0' : String(m)} * $1`, of: [y, x] };
}
