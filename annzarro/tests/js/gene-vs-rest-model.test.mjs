/**
 * "Mean difference vs. rest" of a gene in the Gene Plot and the Gene Table (A5 P2b, group-off-rev3-082.md 2.1): the rest is the
 * universe minus the group and the groups that are off (`subtract`), or the sum of the other groups that are on (`merge`). The
 * numbers against NumPy (tests/data/golden/gene_vs_rest_off.json, made from the cells by tests/data/make_gene_vs_rest_golden.py).
 *
 * Run:  node --test annzarro/tests/js/gene-vs-rest-model.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const golden = JSON.parse(fs.readFileSync(path.join(here, '..', 'data', 'golden', 'gene_vs_rest_off.json'), 'utf8'));
const M = await import('../../../static/js/utils/group-stat-model.js');

const EPS = 2.220446049250313e-16;
const genes = golden.genes;

const momentsOf = (c, group) => {
    const out = new Float64Array(genes * 5);
    for (let j = 0; j < genes; j++) out.set(c.moments[j][group], j * 5);
    return out;
};
const universeOf = (c) => {
    const out = new Float64Array(genes * 3);
    for (let j = 0; j < genes; j++) out.set(c.universe[j], j * 3);
    return out;
};
/** An order as `orderOf` gives it, as far as `restPlan` reads it. */
const orderOf = (c) => ({ all: Array.from({ length: c.groups }, (_, g) => ({ key: [`g${g}`], index: g, off: c.off.includes(g) })) });

function close(got, want, { subtract = false, group, c, j }) {
    if (want === null) { assert.ok(Number.isNaN(got), `NaN expected, got ${got}`); return; }
    assert.ok(Number.isFinite(got), `a number expected, got ${got}`);
    const nR = c.sizes.reduce((p, n, g) => (g !== group && !c.off.includes(g) ? p + n : p), 0);
    const mu = c.universe[j][1];
    const mG = c.moments[j][group][1] / Math.max(1, c.moments[j][group][0]);
    const nAll = c.universe[j][0];
    const bound = subtract ? 8 * EPS * (Math.abs(mu) + Math.abs(mG)) * (nAll / Math.max(1, nR)) + 1e-9 * Math.abs(want) : 1e-9 * Math.abs(want) + 1e-12;
    assert.ok(Math.abs(got - want) <= Math.max(bound, 1e-12), `${got} vs ${want} (bound ${bound})`);
}

test('the golden file has every case the design names', () => {
    const names = golden.cases.map((c) => c.name);
    for (const n of ['nothing_off', 'one_off', 'two_off', 'all_but_two_off', 'the_largest_group_off', 'nan_and_all_zero_with_one_off',
        'group_of_one_cell_and_an_empty_off_group', 'rest_of_one_cell', 'one_group_on', 'shifted_mean_1e6_one_off']) assert.ok(names.includes(n), n);
});

test('both forms equal NumPy for every group that is on, in every case', () => {
    for (const c of golden.cases) {
        const U = universeOf(c);
        for (let g = 0; g < c.groups; g++) {
            if (c.off.includes(g)) continue;
            const mine = momentsOf(c, g);
            const offs = c.off.filter((k) => k !== g).map((k) => momentsOf(c, k));
            const ons = Array.from({ length: c.groups }, (_, k) => k).filter((k) => k !== g && !c.off.includes(k)).map((k) => momentsOf(c, k));
            const sub = M.vsRestValues(mine, U, offs, 'subtract');
            const mer = M.vsRestValues(mine, null, ons, 'merge');
            for (let j = 0; j < genes; j++) {
                close(sub[j], c.expected[j][g], { subtract: true, group: g, c, j });
                close(mer[j], c.expected[j][g], { group: g, c, j });
            }
            for (let j = 0; j < genes; j++) {
                if (Number.isFinite(sub[j]) && Number.isFinite(mer[j])) assert.ok(Math.abs(sub[j] - mer[j]) <= 1e-9 * Math.abs(mer[j]) + 1e-9 * (1 + Math.abs(c.universe[j][1])), `${c.name} g${g} j${j}: ${sub[j]} vs ${mer[j]}`);
            }
        }
    }
});

test('NaN where a side has no cell with a value, and `subtract` throws without a universe', () => {
    const c = golden.cases.find((x) => x.name === 'one_group_on');
    const on = c.off.length ? [0, 1, 2].find((g) => !c.off.includes(g)) : 0;
    const v = M.vsRestValues(momentsOf(c, on), universeOf(c), c.off.map((k) => momentsOf(c, k)), 'subtract');
    assert.ok(Array.from(v).every(Number.isNaN), 'one group on: no rest');
    assert.throws(() => M.vsRestValues(momentsOf(c, 0), null, [], 'subtract'), /needs the universe/);
    assert.throws(() => M.vsRestValues(momentsOf(c, 0), null, [], 'nope'), /unknown rest form/);
});

test('restPlan: subtract at a tie and with nothing off, merge when fewer groups are on than off', () => {
    const key = (g) => [`g${g}`];
    const c = golden.cases.find((x) => x.name === 'nothing_off');
    assert.deepEqual(M.restPlan(orderOf(c), key(0)), { form: 'subtract', others: [] });
    assert.deepEqual(M.restPlan(null, key(0)), { form: 'subtract', others: [] }, 'a table\'s cells: nothing off');
    const one = golden.cases.find((x) => x.name === 'one_off');
    assert.deepEqual(M.restPlan(orderOf(one), key(0)), { form: 'subtract', others: [key(3)] });
    assert.deepEqual(M.restPlan(orderOf(one), key(3)), { form: 'subtract', others: [] }, 'the group itself is not in its own list');
    const many = golden.cases.find((x) => x.name === 'all_but_two_off');
    const merge = M.restPlan(orderOf(many), key(6));
    assert.equal(merge.form, 'merge');
    assert.deepEqual(merge.others, [key(7)], 'the other group that is on');
    const tie = { all: [{ key: ['a'], index: 0, off: false }, { key: ['b'], index: 1, off: true }, { key: ['c'], index: 2, off: false }, { key: ['d'], index: 3, off: true }] };
    assert.equal(M.restPlan(tie, ['a']).form, 'merge', '2 off, 1 other on: merge');
    const even = { all: [{ key: ['a'], index: 0, off: false }, { key: ['b'], index: 1, off: true }, { key: ['c'], index: 2, off: false }] };
    assert.equal(M.restPlan(even, ['a']).form, 'subtract', '1 off, 1 other on: a tie subtracts');
});

test('an off group with no cell is in no list', () => {
    const ord = { all: [{ key: ['a'], index: 0, off: false }, { key: ['b'], index: -1, off: true }, { key: ['c'], index: 1, off: false }] };
    assert.deepEqual(M.restPlan(ord, ['a']), { form: 'subtract', others: [] });
});

test('the request and the hash carry the universe only for this statistic', () => {
    const grouping = { partitionings: [{ source: { type: 'obs', key: 'a' } }], small: { threshold: 10 } };
    const plain = M.genesRequest(grouping, ['c:x'], 'X', 0);
    assert.equal('universe' in plain, false);
    const asked = M.genesRequest(grouping, ['c:x'], 'X', 0, null, undefined, true);
    assert.equal(asked.universe, true);
    assert.deepEqual({ ...asked, universe: undefined }, { ...plain, universe: undefined });
    assert.equal('universe' in M.genesRequest(grouping, ['c:x'], 'X', 0, 'zscore', undefined, true), false, 'a transform has none');
    assert.notEqual(M.momentsHash('k', ['c:x'], 'X', 0, null, undefined, true), M.momentsHash('k', ['c:x'], 'X', 0));
    assert.equal(M.momentsHash('k', ['c:x'], 'X', 0, null, undefined, false), M.momentsHash('k', ['c:x'], 'X', 0), 'a request without it keeps its hash');
    const member = M.memberRequest({ sets: { s0: {} } }, 'X', 0, null, undefined, true);
    assert.equal(member.universe, true);
});

test('statValues takes this statistic against the rest it is given, and throws without one', () => {
    const c = golden.cases.find((x) => x.name === 'nothing_off');
    const v = M.statValues('mean_vs_rest', momentsOf(c, 0), genes, { universe: universeOf(c), others: [], form: 'subtract' });
    for (let j = 0; j < genes; j++) close(v[j], c.expected[j][0], { subtract: true, group: 0, c, j });
    assert.throws(() => M.statValues('mean_vs_rest', momentsOf(c, 0), genes), /needs the rest of the group/);
    assert.ok(M.statValues('mean', momentsOf(c, 0), genes).length === genes, 'the others need no rest');
});
