/**
 * The columns of a table, each read by itself (panels/table-utilities/table-columns.js, column-half.js, column-read.js):
 * the series a read makes, the states, the gate, a change of the cells that keeps the old values until the new are there.
 *
 * Run:  node --test annzarro/tests/js/table-columns.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import { DataManager } from '../../../static/js/data-manager.js';
import { seriesOfValues } from '../../../static/js/panels/table-utilities/column-read.js';
import { displayNumber, TableColumns } from '../../../static/js/panels/table-utilities/table-columns.js';
import { widestTexts } from '../../../static/js/panels/table-utilities/table-widths.js';
import { rowsKey, usedColumns, columnView } from '../../../static/js/utils/score-column.js';
import { getColumnKey } from '../../../static/js/utils/column-key.js';

const cells = (n) => Array.from({ length: n }, (_, i) => `cell_${i}`);
const AGE = { type: 'obs', key: 'age' };
const TYPE = { type: 'obs', key: 'celltype' };

function serve(rows, body) {
    const saved = { ...DataManager };
    DataManager.getCells = () => rows;
    DataManager.getCellsForPanel = () => rows;
    DataManager.getGenes = () => [];
    DataManager.loadObs = async ({ columns, signal }) => {
        const answer = body(columns[0], signal);
        return answer instanceof Promise ? answer : { data: { [columns[0]]: answer } };
    };
    return () => Object.assign(DataManager, saved);
}

/** A read the test ends itself. */
function gated() {
    const waiting = new Map();
    return {
        body: (key) => new Promise((resolve) => waiting.set(key, resolve)),
        asked: (key) => waiting.has(key),
        forget: (key) => waiting.delete(key),
        answer: (key, values) => waiting.get(key)({ data: { [key]: values } })
    };
}

const until = async (test, what) => {
    for (let i = 0; i < 400; i++) { if (test()) return; await new Promise((r) => setTimeout(r, 5)); }
    assert.fail(`timed out: ${what}`);
};

test('numbers are one Float64Array with NaN for no value; Yes/No are codes over No and Yes; text is codes over its distinct texts', () => {
    const numbers = seriesOfValues([1.5, null, 3, undefined]);
    assert.ok(numbers.values instanceof Float64Array);
    assert.equal(numbers.values[0], 1.5);
    assert.ok(Number.isNaN(numbers.values[1]) && Number.isNaN(numbers.values[3]));
    const yesNo = seriesOfValues([true, false, null, true]);
    assert.equal(yesNo.boolean, true);
    assert.deepEqual(yesNo.categories, ['No', 'Yes']);
    assert.deepEqual([...yesNo.codes], [1, 0, yesNo.MISSING, 1]);
    const text = seriesOfValues(['b', 'a', null, 'b', 7]);
    assert.deepEqual(text.categories, ['b', 'a', '7'], 'a mix of text and numbers is text');
    assert.equal(text.codes[2], text.MISSING);
    const none = seriesOfValues([null, null]);
    assert.ok(none.values instanceof Float64Array, 'a column of no values at all is numeric: no value everywhere');
    const unseen = seriesOfValues([null, null], true);
    assert.deepEqual([[...unseen.codes], unseen.categories, unseen.boolean], [[unseen.MISSING, unseen.MISSING], [], undefined], 'one of names has no name shown');
    assert.ok(seriesOfValues([null, 1], true).values, 'a value seen says what the column is');
});

test('a float64 value is kept to the last digit (a score is shown as float32, a column of the dataset is not)', async () => {
    const restore = serve(cells(3), () => [123456789.123456, 16777217, 0.1]);
    try {
        TableColumns.release('t1');
        TableColumns.use('t1', 'cells');
        const reader = TableColumns.readerOf('t1', AGE);
        await TableColumns.settle('t1', [AGE], 'cells');
        assert.equal(reader.render('filter', 0), 123456789.123456);
        assert.equal(reader.render('sort', 1), 16777217);
        assert.equal(reader.render('display', 2), '0.1');
    } finally { restore(); TableColumns.release('t1'); }
});

test('a column says "…" while it is read, its state when it ended, and Stop and Retry act on one column', async () => {
    const hold = gated();
    const restore = serve(cells(4), hold.body);
    try {
        TableColumns.release('t2');
        const reader = TableColumns.readerOf('t2', TYPE);
        const other = TableColumns.readerOf('t2', AGE);
        assert.equal(reader.view.kind, 'pending');
        assert.match(reader.render('display', 0), /…/);
        assert.equal(reader.view.suffix, '', 'no word in the header while it is read');
        assert.equal(reader.view.sortable, false);
        await until(() => TableColumns.entry('t2', TYPE).handle, 'entry');
        assert.equal(TableColumns.stop('t2', TYPE), true);
        assert.equal(reader.view.state, 'stopped');
        assert.equal(reader.view.suffix, '(stopped)');
        assert.equal(other.view.kind, 'pending', 'the others are still being read');
        await until(() => hold.asked('age'), 'age asked');
        hold.answer('age', [1, 2, 3, 4]);
        await until(() => other.view.kind === 'ready', 'age arrives');
        hold.forget('celltype');            // the read that was stopped asked once
        assert.equal(TableColumns.retry('t2'), true);
        await until(() => hold.asked('celltype'), 'retry asks again');
        hold.answer('celltype', ['a', 'b', 'a', 'b']);
        await until(() => reader.view.kind === 'ready', 'celltype arrives');
        assert.equal(reader.render('display', 1), 'b');
    } finally { restore(); TableColumns.release('t2'); }
});

test('a column not in the dataset says so, one that failed says failed, and neither can be sorted', async () => {
    const restore = serve(cells(4), (key) => (key === 'age' ? Promise.resolve({ data: {} }) : Promise.reject(new Error('the server did not answer'))));
    try {
        TableColumns.release('t3');
        const absent = TableColumns.readerOf('t3', AGE);
        const failed = TableColumns.readerOf('t3', TYPE);
        await TableColumns.settle('t3', [AGE, TYPE], 'cells');
        assert.equal(absent.view.suffix, '(not in this dataset)');
        assert.equal(failed.view.suffix, '(failed)');
        assert.equal(absent.view.sortable || failed.view.sortable, false);
        assert.equal(absent.view.exportable || failed.view.exportable, false);
        const notice = TableColumns.noticeOf(TableColumns.entry('t3', TYPE));
        assert.deepEqual(notice.actions.map((a) => a[0]), ['score-retry', 'score-remove']);
        assert.equal(TableColumns.noticeOf(TableColumns.entry('t3', AGE)), null, 'absent is said by the coverage notice');
    } finally { restore(); TableColumns.release('t3'); }
});

test('the gate holds the rows while a column the filter names is being read, and only that one', async () => {
    const hold = gated();
    const restore = serve(cells(3), hold.body);
    try {
        TableColumns.release('t4');
        TableColumns.readerOf('t4', AGE);
        TableColumns.readerOf('t4', TYPE);
        const named = { criteria: [{ origData: getColumnKey(AGE), type: 'num', condition: '>', value: ['1'] }], logic: 'AND' };
        const columns = [AGE, TYPE];
        const gate = TableColumns.gateOf('t4', { columns, searchBuilderConfig: named });
        assert.equal(gate.state, 'waiting');
        assert.equal(gate.scoreState, 'reading');
        assert.equal(TableColumns.gateOf('t4', { columns, searchBuilderConfig: { criteria: [] } }), null, 'a column no condition names does not hold the rows');
        const text = TableColumns.gateOf('t4', { columns, searchBuilderConfig: { criteria: [] }, searchText: 'x' });
        assert.ok(text, 'with search text, a column being read holds them');
        await until(() => hold.asked('age') && hold.asked('celltype'), 'asked');
        hold.answer('age', [1, 2, 3]);
        hold.answer('celltype', ['a', 'a', 'b']);
        await TableColumns.settle('t4', columns, 'cells');
        assert.equal(TableColumns.gateOf('t4', { columns, searchBuilderConfig: named }), null);
        assert.equal(TableColumns.gateOf('t4', { columns, searchBuilderConfig: { criteria: [] }, searchText: 'x' }), null, 'once read, nothing holds');
    } finally { restore(); TableColumns.release('t4'); }
});

test('rows made when a column the filter names had no values are held until the table is built again', async () => {
    const restore = serve(cells(3), () => [1, 2, 3]);
    try {
        TableColumns.release('t5');
        TableColumns.readerOf('t5', AGE);
        const named = { criteria: [{ origData: getColumnKey(AGE), type: 'num', condition: '>', value: ['1'] }] };
        const config = { columns: [AGE], searchBuilderConfig: named };
        TableColumns.setShown('t5', 'age:0');               // the key the rows were made with: no values
        await TableColumns.settle('t5', [AGE], 'cells');
        const gate = TableColumns.gateOf('t5', config);
        assert.equal(gate && gate.state, 'waiting', 'the column is there, the rows were made without it');
        TableColumns.setShown('t5', TableColumns.keyOf('t5', config));
        assert.equal(TableColumns.gateOf('t5', config), null, 'built again with the values: not held');
    } finally { restore(); TableColumns.release('t5'); }
});

test('other cells: the old values stay until the new are there, then take their place at once', async () => {
    const hold = gated();
    const restore = serve(cells(3), (key) => { if (!hold.first) { hold.first = true; return Promise.resolve({ data: { [key]: [10, 20, 30] } }); } return hold.body(key); });
    try {
        TableColumns.release('t6');
        const reader = TableColumns.readerOf('t6', AGE);
        await TableColumns.settle('t6', [AGE], 'cells');
        assert.equal(reader.render('display', 0), '10');
        TableColumns.refill('t6', [AGE], 'cells');
        await until(() => hold.asked('age'), 'reread asked');
        assert.equal(reader.render('display', 0), '10', 'the rows still show the old cells');
        assert.equal(reader.view.kind, 'ready', 'and the column is not "reading"');
        const done = TableColumns.settle('t6', [AGE], 'cells');
        hold.answer('age', [7, 8, 9]);
        await done;
        assert.equal(reader.render('display', 0), '10', 'not taken until adopted');
        TableColumns.adopt('t6');
        assert.equal(reader.render('display', 0), '7');
    } finally { restore(); TableColumns.release('t6'); }
});

test('rowsKey: which columns the filter names have values, and with search text which shown columns do', () => {
    const have = new Set([getColumnKey(AGE)]);
    const hasValues = (c) => have.has(getColumnKey(c));
    const named = { criteria: [{ origData: getColumnKey(AGE) }] };
    assert.equal(rowsKey({ searchBuilderConfig: named }, [AGE, TYPE], hasValues, getColumnKey), `${getColumnKey(AGE)}:1`);
    have.clear();
    assert.equal(rowsKey({ searchBuilderConfig: named }, [AGE, TYPE], hasValues, getColumnKey), `${getColumnKey(AGE)}:0`);
    assert.equal(rowsKey({ searchBuilderConfig: { criteria: [] } }, [AGE, TYPE], hasValues, getColumnKey), '', 'no filter, no text: nothing to disagree about');
    assert.match(rowsKey({ searchText: 'x' }, [AGE, TYPE], hasValues, getColumnKey), /~obs_age_main:0\|~obs_celltype_main:0/);
    assert.deepEqual(usedColumns([AGE, TYPE], named, getColumnKey), [AGE]);
});

test('columnView: reading says "…" and nothing in the header; the dataset words are kept', () => {
    const view = columnView({ state: 'reading', words: { the: 'the column', none: 'no values', ready: 'the column is read', cell: 'no value' } }, 'age');
    assert.equal(view.kind, 'pending');
    assert.equal(view.suffix, '');
    assert.equal(view.cell, '…');
    const gone = columnView({ state: 'absent', words: { the: 'the column', none: 'not in this dataset', ready: '', cell: 'no value' } }, 'age');
    assert.equal(gone.suffix, '(not in this dataset)');
    assert.equal(gone.cell, 'no value');
});

const formula = (key, f, of) => ({ type: 'derived', key, column: '', formula: { f, of, text: key } });
const inTime = (work, what) => { let timer; return Promise.race([work, new Promise((_, no) => { timer = setTimeout(() => no(new Error(`never came to an end: ${what}`)), 1000); })]).finally(() => clearTimeout(timer)); };

test('a formula that failed says so again when its cells change, in the same words: the table does not wait for it for ever', async () => {
    const restore = serve(cells(3), () => [1, 2, 3]);
    const lost = formula('lost', '$0 * 2', [{ col: 'obs_gone' }]);
    try {
        await inTime(TableColumns.settle('T-lost', [AGE, lost], 'cells'), 'the first read');
        const entry = TableColumns.entry('T-lost', lost);
        assert.equal(entry.snap.state, 'failed');
        const { message } = entry.snap;
        for (const n of [4, 5]) {
            DataManager.getCells = DataManager.getCellsForPanel = () => cells(n);
            DataManager.loadObs = async () => ({ data: { age: Array.from({ length: n }, (_, i) => i) } });
            await inTime(TableColumns.swap('T-lost', [AGE, lost], 'cells'), `the change to ${n} cells`);
            assert.deepEqual([entry.snap.state, entry.snap.message], ['failed', message]);
            assert.equal(TableColumns.entry('T-lost', AGE).snap.values.length, n, 'the other column has the new values');
        }
    } finally { TableColumns.release('T-lost'); restore(); }
});

test('two formulas that read each other fail once for each read and come to rest', async () => {
    const restore = serve(cells(3), () => [1, 2, 3]);
    const keyOf = (key) => getColumnKey(formula(key, '$0', []));
    const a = formula('a', '$0 + 1', [{ col: keyOf('b') }]), b = formula('b', '$0 + 1', [{ col: keyOf('a') }]);
    let said = 0;
    const off = TableColumns.on((table) => { if (table === 'T-round') said += 1; });
    try {
        await inTime(TableColumns.settle('T-round', [a, b], 'cells'), 'the first read');
        said = 0;
        await inTime(TableColumns.swap('T-round', [a, b], 'cells'), 'the change of cells');
        await new Promise((r) => setTimeout(r, 30));
        assert.equal(said, 2, 'each says once that it failed');
        for (const c of [a, b]) assert.match(TableColumns.entry('T-round', c).snap.message, /reads itself/);
    } finally { off(); TableColumns.release('T-round'); restore(); }
});

test('the search is given a name with & or < so that it reads the name as written; every other answer is the column\'s own', async () => {
    const { searchedAsWritten } = await import('../../../static/js/panels/table-utilities/table-definitions.js');
    const names = ['T & <i>helper</i>', 'NK &amp; <5', 'plain', 'a<b', 7, ''];
    const asked = [];
    const [column] = searchedAsWritten([{ title: 'Group', data: 'k', render: (data, type, row, meta) => { asked.push([data, type, row, meta]); return names[meta.row]; } }]);
    assert.equal(column.title, 'Group');
    const read = (type) => names.map((_, row) => column.render('d', type, 'r', { row }));
    const back = (text) => (typeof text === 'string' ? text.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&amp;/g, '&') : text);
    assert.deepEqual(read('filter').map(back), names, 'read as HTML text it is the name');
    assert.ok(read('filter').every((text) => !/</.test(text)));
    assert.equal(read('filter')[2], 'plain');
    for (const type of ['display', 'sort', 'type', 'export']) assert.deepEqual(read(type), names, type);
    assert.deepEqual(asked[0], ['d', 'filter', 'r', { row: 0 }], 'the column is asked as before');
});

test('a number that is not 0 does not read as 0: two digits of it, as the search and the filter write it; the others as before', () => {
    for (const [v, text] of [[1e-7, '1e-7'], [1.234567e-7, '1.2e-7'], [-2e-6, '-0.000002'], [4.94e-5, '0.000049'], [-1e-300, '-1e-300'],
        [Math.fround(1e-7), '1e-7'], [0, '0'], [-0, '0'], [5e-5, '0.0001'], [6e-5, '0.0001'], [0.12345, '0.1235'], [0.5, '0.5'], [100, '100'], [-3, '-3'], [Infinity, 'Infinity']]) {
        assert.equal(displayNumber(v), text, `of ${v}`);
    }
});

test('a number so large that it is written with an exponent keeps the whole exponent', () => {
    for (const [v, text] of [[1e21, '1e+21'], [1e30, '1e+30'], [2e40, '2e+40'], [1.5e30, '1.5e+30'], [1e100, '1e+100'], [1e300, '1e+300'],
        [-1e21, '-1e+21'], [-1e30, '-1e+30'], [-2e40, '-2e+40'], [-1e300, '-1e+300'],
        [1e20, '100000000000000000000'], [1000, '1000'], [100, '100'], [0.5, '0.5'], [12.34, '12.34'], [1e-7, '1e-7'], [1e-10, '1e-10']]) {
        assert.equal(displayNumber(v), text, `of ${v}`);
        assert.ok(Math.abs(Number(text) - v) <= 1e-4, `${text} is that number`);
    }
});

test('a column is as wide as a small number in any of its rows', () => {
    const vec = new Float64Array(1000).fill(0.5);
    const widest = (values) => widestTexts({ vec: values }).filter((t) => t !== 'no value').reduce((most, t) => (t.length > most ? t.length : most), 0);
    const before = widest(vec);
    vec[7] = -1.2e-6;
    assert.equal(displayNumber(vec[7]).length, 10);
    assert.ok(before < 10 && widest(vec) >= 10, 'though no sample reads that row');
});
