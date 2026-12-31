/**
 * The filter intent's "this dataset lacks it" as a shared vector file: the Python reader (annzarro/agent/filter_intent.py, used by
 * `panel-sets check`) and the page (static/js/utils/subset-carry.js `dormantOf`) must give the same dormant parts for the same filter.
 * This test regenerates the vectors from the page's function and compares them with annzarro/tests/data/filter_intent_vectors.json; the
 * Python test (annzarro/tests/agent/test_filter_intent.py) reads the same file. Rewrite it with `UPDATE_VECTORS=1 node --test <this file>`
 * after a deliberate change.
 *
 * Run:  node --test annzarro/tests/js/filter-intent-vectors.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { canonicalSubset } from '../../../static/js/utils/subset.js';

import { dormantOf, sameSubset } from '../../../static/js/utils/subset-carry.js';

const FILE = new URL('../data/filter_intent_vectors.json', import.meta.url);
const IN = (col, values, op = 'in') => ({ col, op, values });
const CMP = (col, op, value) => ({ col, op, value });
const ANY = (...items) => ({ any: items });
const ALL = (...items) => ({ all: items });
// the dataset: its columns, and the levels of each text column as strings (null: not all listed)
const D = { columns: ['cluster', 'batch', 'score', 'wide'], levels: { cluster: ['1', '2', '3'], batch: ['a', 'b'], score: null, wide: null } };

const CASES = [
    ['an absent filter', undefined, D],
    ['an empty filter', [], D],
    ['a missing column', [CMP('ghost', '>', 1)], D],
    ['a condition on a present numeric column', [CMP('score', '>', 1)], D],
    ['a string operator on a present column', [{ col: 'batch', op: 'contains', value: 'a' }], D],
    ['a group naming one missing column', [ANY(CMP('score', '>', 1), CMP('ghost', '<', 2))], D],
    ['a nested group naming one missing column', [ALL(CMP('score', '>', 1), ANY(IN('batch', ['a']), CMP('ghost', '<', 2)))], D],
    ['a group with all columns present', [ANY(CMP('score', '>', 1), IN('batch', ['zzz']))], D],
    ['in with some values gone', [IN('batch', ['a', 'x', 'y'])], D],
    ['in with all values present', [IN('batch', ['a', 'b'])], D],
    ['not_in with all values gone', [IN('batch', ['x', 'y'], 'not_in')], D],
    ['levels unknown', [IN('wide', ['q', 'r'])], D],
    ['levels of a column the facts do not list', [IN('score', ['q'])], D],
    ['number values against text levels (1)', [IN('cluster', [1, 2, 9])], D],
    ['number values against text levels (1.0)', [IN('cluster', [1.0, 3.0])], D],
    ['number values against text levels (1.5)', [IN('cluster', [1.5])], D],
    ['a boolean value against text levels', [IN('cluster', [true])], D],
    ['two conditions on one column and operator', [IN('batch', ['a', 'x']), IN('batch', ['b', 'y'])], D],
    ['a present column with an empty level set', [IN('cluster', ['1'])], { columns: ['cluster'], levels: { cluster: [] } }],
    ['a missing column with values', [IN('ghost', ['a'])], D],
    ['the cell names are in every dataset (M2-CONTRACT 3c)', [IN('_index', ['c1', 'c2']), CMP('ghost', '>', 1)], D],
    ['several parts at once', [CMP('ghost', '==', 1), IN('batch', ['a', 'x']), CMP('score', '<', 3), ANY(IN('ghost2', ['a']))], D]
];

const compute = () => CASES.map(([name, where, d]) => {
    const dormant = dormantOf(where, {
        has: (col) => d.columns.includes(col),
        levels: (col) => (Array.isArray(d.levels[col]) ? new Set(d.levels[col]) : null)
    });
    const out = { name, ...(where === undefined ? {} : { where }), columns: d.columns, levels: d.levels, dormant };
    return out;
});

test('the filter intent vectors are what the page computes', () => {
    const now = compute();
    if (process.env.UPDATE_VECTORS) fs.writeFileSync(FILE, JSON.stringify(now, null, 1) + '\n');
    assert.deepEqual(JSON.parse(fs.readFileSync(FILE, 'utf8')), JSON.parse(JSON.stringify(now)));
});

// ---- the subset the page applied against the one a document asked for (`sameSubset`): annzarro/tests/data/subset_match_vectors.json
const MATCH_FILE = new URL('../data/subset_match_vectors.json', import.meta.url);
const W = (col, values) => ({ col, op: 'in', values });
// `applied` is what the server answers: the canonical form of what it applied (the JS canonicalSubset, which Python's parse_spec must equal)
const canon = (spec) => canonicalSubset(spec);
const MATCH = [
    ['the default spelling', { n: 50 }, canon({ n: 50 })],
    ['values in another order', { n: 50, where: [W('cell_type', ['Kupffer', 'Hepatocyte'])] }, canon({ n: 50, where: [W('cell_type', ['Hepatocyte', 'Kupffer'])] })],
    ['repeated values', { n: 50, where: [W('leiden', ['2', '1', '1'])] }, canon({ n: 50, where: [W('leiden', ['1', '2'])] })],
    ['numbers for a text column', { n: 50, where: [W('leiden', [2, 1])] }, canon({ n: 50, where: [W('leiden', ['1', '2'])] })],
    ['an empty where', { n: 50, where: [] }, canon({ n: 50 })],
    ['a balance and a seed', { n: 50, seed: 3, balance: 'cell_type' }, canon({ n: 50, seed: 3, balance: 'cell_type' })],
    ['another size', { n: 50 }, canon({ n: 51 })],
    ['another filter', { n: 50, where: [W('a', ['x'])] }, canon({ n: 50, where: [W('a', ['y'])] })],
    ['a filter dropped', { n: 50, where: [W('a', ['x'])] }, canon({ n: 50 })],
    ['every cell shown', { n: 50 }, null],
    ['a spec the page would refuse', { n: 5, seed: -1 }, canon({ n: 5 })],
    ['a set that asks for nothing', undefined, null],
    ['null (every cell)', null, null],
    ['a balance in a list', { n: 50, balance: ['cell_type'] }, canon({ n: 50, balance: 'cell_type' })],
    ['a balance of empty text', { n: 50, balance: '' }, canon({ n: 50 })],
    ['a where that is no list', { n: 50, where: {} }, canon({ n: 50 })],
    ['a key the page does not know', { n: 50, bogus: 1 }, canon({ n: 50 })],
    ['a number written as text', { n: 50, where: [{ col: 'a', op: '>', value: '3' }] }, canon({ n: 50, where: [{ col: 'a', op: '>', value: 3 }] })],
    ['a balance in a list, another column shown', { n: 50, balance: ['cell_type'] }, canon({ n: 50, balance: 'leiden' })],
    ['a condition the page refuses', { n: 50, where: [5] }, canon({ n: 50 })]
];

test('the subset match vectors are what the page computes', () => {
    const now = MATCH.map(([name, requested, applied]) => ({ name, ...(requested === undefined ? {} : { requested }), applied, same: sameSubset(requested, applied) }));
    assert.deepEqual(now.map((v) => v.same), [true, true, true, true, true, true, false, false, false, false, false, true, true, true, true, true, true, true, false, false]);
    if (process.env.UPDATE_VECTORS) fs.writeFileSync(MATCH_FILE, JSON.stringify(now, null, 1) + '\n');
    assert.deepEqual(JSON.parse(fs.readFileSync(MATCH_FILE, 'utf8')), JSON.parse(JSON.stringify(now)));
});
