/**
 * The line under a table's bar (static/js/panels/table-utilities/table-filter-words.js): the filter in words, and which
 * conditions are said as drawn lines.
 *
 * Run:  node --test annzarro/tests/js/table-filter-words.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { filterSummary, withoutColumn } = await import('../../../static/js/panels/table-utilities/table-filter-words.js');
const { getColumnKey } = await import('../../../static/js/utils/column-key.js');
const { namesIn } = await import('../../../static/js/utils/saved-names.js');

const c = (data, condition, ...value) => ({ data, origData: `obs_${data}_main`, condition, value });
const all = (...criteria) => ({ logic: 'AND', criteria });
const any = (...criteria) => ({ logic: 'OR', criteria });
const ref = (column) => ({ type: 'obsm', key: 'X_umap', column });
const LINE = { type: 'derived', key: 'y − 2·x', column: '', expr: { y: ref('1'), x: ref('0'), m: 2 } };
const FORMULA = { type: 'derived', key: 'x + 1', column: '', formula: { f: '$0 + 1', of: [ref('0')], text: 'x + 1' } };
const on = (column, condition, ...value) => ({ data: column.key, origData: getColumnKey(column), condition, value });
const line = () => on(LINE, '>=', '3');
const text = (details, columns = [LINE, FORMULA]) => filterSummary(details, columns).text;

test('groups nest either way, in brackets', () => {
    assert.equal(text(all(c('a', '=', '1'), any(c('b', '=', '2'), c('d', '<=', '3')))), 'a = 1 and (b = 2 or d ≤ 3)');
    assert.equal(text(any(c('a', '!=', '1'), all(c('b', '>=', '2'), c('d', '<', '3')))), 'a ≠ 1 or (b ≥ 2 and d < 3)');
});

test('between, empty, not empty and several values', () => {
    assert.equal(text(all(c('a', 'between', '1', '5'), c('b', '!between', '2', '3'))), 'a between 1 and 5 and b not between 2 and 3');
    assert.equal(text(all(c('a', 'null'), c('b', '!null'))), 'a is empty and b is not empty');
    assert.equal(text(all(c('a', '=', 'x', 'y'))), 'a = x, y');
});

test('"no value" picked in a list is a condition in effect', () => {
    const picked = (condition) => ({ ...c('a', condition, ''), type: 'string' });
    assert.deepEqual(filterSummary(all(picked('='), c('b', '>', '1'))), { text: 'a is empty and b > 1', count: 2, drawn: 0 });
    assert.deepEqual(filterSummary(all(picked('!='))), { text: 'a is not empty', count: 1, drawn: 0 });
});

test('"Between" with one end typed filters nothing and is not said', () => {
    for (const ends of [['3'], ['3', ''], ['', '5'], ['3', null]]) {
        for (const condition of ['between', '!between']) {
            assert.deepEqual(filterSummary(all(c('a', condition, ...ends))), { text: '', count: 0, drawn: 0 });
            assert.deepEqual(filterSummary(all(c('a', condition, ...ends), c('b', '>', '1'))), { text: 'b > 1', count: 1, drawn: 0 });
        }
    }
    assert.equal(text(all(c('a', 'between', '0', '5'))), 'a between 0 and 5');
});

test('a date that is not a whole, real day filters nothing and is not said', () => {
    const day = (condition, ...value) => ({ ...c('day', condition, ...value), type: 'date' });
    for (const node of [day('<', '2024-02'), day('=', '10/02/2024'), day('>', '2024-02-30'), day('!=', ' '), day('between', '2024-02-10', '2024-02')]) {
        assert.deepEqual(filterSummary(all(node, c('b', '>', '1'))), { text: 'b > 1', count: 1, drawn: 0 });
    }
    assert.equal(text(all(day('<', '2024-02-10'))), 'day < 2024-02-10');
    assert.equal(text(all(day('between', '2024-02-10', '2024-03-01'))), 'day between 2024-02-10 and 2024-03-01');
    assert.equal(text(all(day('null'))), 'day is empty');
});

test('an unfinished condition is neither said nor counted, and a group of them leaves no brackets', () => {
    const got = filterSummary(all(c('a', '=', '1'), { data: 'b' }, c('d', '='), c('e', '<', ''), any({ ...c('f', '=', ''), type: 'az-text' })));
    assert.deepEqual(got, { text: 'a = 1', count: 1, drawn: 0 });
    assert.deepEqual(filterSummary(undefined), { text: '', count: 0, drawn: 0 });
});

test('lines that every row must pass are counted at the end', () => {
    assert.deepEqual(filterSummary(all(c('a', '=', '1'), line(), line()), [LINE]), { text: 'a = 1 · 2 drawn lines', count: 3, drawn: 2 });
    assert.equal(text(all(line())), '1 drawn line');
});

test('a line beside an or, or inside a group, is said where it stands', () => {
    assert.deepEqual(filterSummary(any(c('a', '=', '1'), line()), [LINE]), { text: 'a = 1 or a drawn line', count: 2, drawn: 1 });
    assert.equal(text(all(c('a', '=', '1'), any(line(), c('b', '=', '2')))), 'a = 1 and (a drawn line or b = 2)');
    assert.equal(text(all(line(), any(line(), all(c('b', '=', '2'), line())))), '(a drawn line or (b = 2 and a drawn line)) · 1 drawn line');
});

test('a formula the user wrote or edited is said like any column', () => {
    assert.deepEqual(filterSummary(all(on(FORMULA, '<', '4'), line()), [LINE, FORMULA]), { text: 'x + 1 < 4 · 1 drawn line', count: 2, drawn: 1 });
    assert.equal(filterSummary(all(on(FORMULA, '<', '4')), [FORMULA]).drawn, 0);
});

test('a value that no row has is said so', () => {
    const NAMES = ['T <new>', 'T <old>', 'B'];
    const namesOf = namesIn([{ data: 'obs_a_main', searchBuilderTitle: 'a', names: () => NAMES }, { data: 'obs_b_main', searchBuilderTitle: 'b', names: () => null }]);
    const said = (...criteria) => filterSummary(all(...criteria), [], namesOf).text;
    assert.equal(said(c('a', '!=', 'T ')), 'a \u2260 T  (cannot be told: choose the condition again)');
    assert.equal(said(c('a', '=', 'gone'), c('a', '=', 'B')), 'a = gone (no row has "gone") and a = B');
    assert.equal(said(c('a', '=', 'T <new>')), 'a = T <new>');
    assert.equal(said(c('a', 'contains', 'T '), c('b', '=', 'T ')), 'a contains T  and b = T ', 'typed, or names not known');
});

test('the conditions without a column are counted, in groups too; an empty filter, a good condition and one that cannot be read are none', () => {
    const lost = { type: '', value: [] }, nulls = { condition: null, data: null, origData: null, type: '', value: [] };
    assert.equal(withoutColumn(all(lost, c('a', '=', '1'), any(nulls, c('b', '=', '2')))), 2);
    for (const none of [undefined, null, {}, all(), all(c('a', '=', '1')), all(null), all({ logic: 'OR', criteria: null }), { criteria: 'x' }]) assert.equal(withoutColumn(none), 0);
});
