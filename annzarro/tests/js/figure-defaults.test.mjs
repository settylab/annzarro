/**
 * Frozen default figures (plot unification M0): every case of helpers/plot-figures.mjs, built at default style (nothing
 * stored under `look`), serialized (typed arrays as arrays, numbers to 12 significant digits) and compared with
 * fixtures/figure-defaults/<case>.json. A phase of the unification may not change a figure at default style, except
 * the fixtures its brief names as deliberately regenerated (M4 for the Count Plot's 3D, Q4).
 *
 * A number array, or an array of number arrays, of more than 1000 numbers (a density's grid) is kept as its length and the SHA-256 of its text, so the
 * fixtures stay small; a change in it still fails.
 *
 * ONLY A BRIEF MAY AUTHORIZE REGENERATING FIXTURES: `UPDATE_FIGURE_DEFAULTS=1 node --test ...` rewrites them. Do not use
 * it to make a red test green; a red test here means a figure at default style moved.
 *
 * Run:  node --test annzarro/tests/js/figure-defaults.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync, mkdirSync, readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { CASES, figureOf, serialize } from './helpers/plot-figures.mjs';

const DIR = fileURLToPath(new URL('./fixtures/figure-defaults/', import.meta.url));
const BIG = 1000;
const UPDATE = process.env.UPDATE_FIGURE_DEFAULTS === '1';

/** How many numbers an array holds, nested arrays included; -1 when it holds anything else (then it is kept whole). */
function numbers(a) {
    let n = 0;
    for (const x of a) {
        if (typeof x === 'number' || x === null) n++;
        else if (Array.isArray(x) && x.every((y) => typeof y === 'number' || y === null)) n += x.length;
        else if (x && typeof x === 'object' && 'sha256' in x) return -1;
        else return -1;
    }
    return n;
}

/** The figure as the fixture keeps it: parsed from `serialize`, long number arrays as {length, sha256}. */
function frozen(fig) {
    return JSON.parse(serialize(fig), function digest(k, v) {
        if (Array.isArray(v) && numbers(v) > BIG) {
            return { length: v.length, sha256: createHash('sha256').update(JSON.stringify(v)).digest('hex') };
        }
        return v;
    });
}

/** The first path at which two values differ, for the failure message. */
function firstDifference(a, b, path = '') {
    if (JSON.stringify(a) === JSON.stringify(b)) return null;
    if (a && b && typeof a === 'object' && typeof b === 'object') {
        for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) {
            const d = firstDifference(a[k], b[k], `${path}.${k}`);
            if (d) return d;
        }
    }
    return `${path}: fixture ${JSON.stringify(a)?.slice(0, 120)} vs now ${JSON.stringify(b)?.slice(0, 120)}`;
}

if (UPDATE) mkdirSync(DIR, { recursive: true });

for (const c of CASES) {
    test(`${c.id}: the figure at default style is the frozen one`, () => {
        const now = frozen(figureOf(c));
        const file = `${DIR}${c.id}.json`;
        if (UPDATE) { writeFileSync(file, `${JSON.stringify(now, null, 1)}\n`); return; }
        const fixture = JSON.parse(readFileSync(file, 'utf8'));
        const d = firstDifference(fixture, now);
        assert.equal(d, null, `${c.id} moved at default style: ${d}`);
    });
}

test('there is a fixture for every case and a case for every fixture', () => {
    const files = readdirSync(DIR).filter((f) => f.endsWith('.json')).map((f) => f.slice(0, -5)).sort();
    assert.deepEqual(files, CASES.map((c) => c.id).sort());
});
