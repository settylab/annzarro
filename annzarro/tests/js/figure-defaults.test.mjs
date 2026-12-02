/**
 * Frozen default figures (plot unification M0): every case of helpers/plot-figures.mjs, built at default style (nothing
 * stored under `look`), serialized (typed arrays as arrays, numbers to 17 significant digits) and compared with
 * fixtures/figure-defaults/<case>.json. A phase of the unification may not change a figure at default style, except
 * the fixtures its brief names as deliberately regenerated (M4 for the Count Plot's 3D, Q4).
 *
 * THE RULE (helpers/figure-compare.mjs): numbers agree within a relative tolerance of 1e-10, because Linux and macOS
 * differ by about 2e-12 in the same figure (platform floating point), which a text or hash comparison cannot absorb.
 * Strings, booleans, nulls, keys and array lengths match exactly. A number array, or an array of number arrays, of more
 * than 1000 numbers (a density's grid) is kept as a digest {length, sum, sumSq, wsum, min, max, nulls}, compared with
 * the same tolerance (length and nulls exactly); a real change of one element still fails. figure-compare.test.mjs
 * proves the rule fails on a figure that moved.
 *
 * ONLY A BRIEF MAY AUTHORIZE REGENERATING FIXTURES: `UPDATE_FIGURE_DEFAULTS=1 node --test ...` rewrites them. Do not use
 * it to make a red test green; a red test here means a figure at default style moved.
 *
 * Run:  node --test annzarro/tests/js/figure-defaults.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, mkdirSync, readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { CASES, figureOf, serialize } from './helpers/plot-figures.mjs';
import { DIGITS, freeze, firstDifference } from './helpers/figure-compare.mjs';

const DIR = fileURLToPath(new URL('./fixtures/figure-defaults/', import.meta.url));
const UPDATE = process.env.UPDATE_FIGURE_DEFAULTS === '1';

if (UPDATE) mkdirSync(DIR, { recursive: true });

for (const c of CASES) {
    test(`${c.id}: the figure at default style is the frozen one`, () => {
        const now = freeze(serialize(figureOf(c), undefined, DIGITS));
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
