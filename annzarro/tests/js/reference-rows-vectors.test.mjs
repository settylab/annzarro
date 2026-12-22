/**
 * The page's own rows and boxes as a shared vector file: the rows a table's filter builder passes, and the record of a box, as the
 * page computes them. The Python references (annzarro/agent/plotspec/reference/rows.py table_rows and box_summary) are held to
 * annzarro/tests/data/reference_rows_vectors.json by annzarro/tests/agent/plotspec/test_reference_rows.py.
 *
 * Boxes: utils/box-summary.js summarize and outliersOf, imported as they are.
 *
 * Table conditions: the page does not evaluate them in plain JavaScript; DataTables SearchBuilder 1.4.2 does, in a DOM, under
 * jQuery and DataTables. The ROWS are therefore not computed here. This file holds the INPUTS (the columns, the cases) and checks
 * them against the committed file; the answers (rows, the type the page gave each column, the condition keys of each type, the
 * readings of formatted numbers) are written by annzarro/tests/browser/test_reference_rows_page.py, which runs the page's own
 * initializeDataTable (table-data.js, headless, as table-background.js calls it) with the vendored jQuery, DataTables and SearchBuilder
 * in headless Chromium (see its header for what runs, and for its WRITER GLUE: the two column definitions of loadTableData and the
 * `list_max` / `force_type` inputs). No stand-in decides a row or a column, a filled criterion, a type or a cell text: the earlier
 * hand-built stand-in of this file is gone, and with it the reading it shared with rows.py (an empty Equals value is a FILLED
 * criterion on the page).
 *
 * Without a browser, every test here still runs: they read the committed answers.
 *
 * Rewrite the file after a deliberate change in TWO steps:
 *   UPDATE_VECTORS=1 node --test annzarro/tests/js/reference-rows-vectors.test.mjs     (inputs, boxes and numbers; the answers are cleared)
 *   python annzarro/tests/browser/test_reference_rows_page.py --write                    (the page's answers; see that file for the environment)
 * Run:  node --test annzarro/tests/js/reference-rows-vectors.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

import { summarize, outliersOf } from '../../../static/js/utils/box-summary.js';

const FILE = new URL('../data/reference_rows_vectors.json', import.meta.url);
const TABLES = new URL('../../../static/js/panels/table-utilities/', import.meta.url);
const CRITERIA_TEXT_ONLY = 'az-num';


// ---------------------------------------------------------------------------------------------------------------------------
// The inputs of the table cases
// ---------------------------------------------------------------------------------------------------------------------------

const NUMBERS = [0, 1.5, -2, 10, 7, null, 3, 1e21, 1e-7, 100];
/**
 * Columns of ten rows. `force_type` is passed to DataTables as the column's type where it would not detect it (the writer glue named in
 * test_reference_rows_page.py); a column without one gets the type DataTables detects, and `list_max` lowers VALUE_LIST_MAX for the page's
 * searchTypeOf so that ten rows reach it. A boolean column is made a string column by the page. The file written by the browser step
 * holds the type each column was given as `type`.
 */
const COLUMNS = [
    { key: 'obs_celltype', title: 'celltype', values: ['B', 'T', 'T', 'NK', 'B', null, '', 'Mono', 't cell', 'T'] },
    { key: 'obs_n', title: 'n_counts', values: NUMBERS },
    { key: 'obs_n_text', title: 'n_text', force_type: 'string', values: NUMBERS },
    { key: 'obs_flag', title: 'is_flag', values: [true, false, null, true, true, false, null, true, false, false] },
    { key: 'obs_date', title: 'day', force_type: 'date', values: ['2020-01-05', '2020/02/10', '2021-03-01', null, '2019-12-31', '2020,06,15', '2020-01-05', '', '2022-01-01', '2020-02-10'] },
    { key: 'obs_price', title: 'price', force_type: 'num-fmt', values: ['$1,200', '€ 3.50', '-$4', '12%', 'n/a', '', '1,000.5', '0', '(5)', '-'] },
    { key: 'obs_html', title: 'markup', values: ['<b>Bold</b>', 'plain', '<a href="x">link</a>', null, 'x<br>y', 'Bold', '<i></i>', 'a\nb', 'x', 'B'] },
    { key: 'obs_hnum', title: 'markup_n', values: ['<i>5</i>', '7', '<b>12</b>', null, '0', '3.5', '', '-1', '<b></b>', '5'] },
    { key: 'obs_const', title: 'const', values: Array(10).fill('same') },
    { key: 'obs_many', title: 'many', list_max: 5, values: [1, 2, 3, 4, 5, 6, 7, 8, 9, null] },
    { key: 'obs_isodate', title: 'iso_day', values: ['2020-01-05', '2020-02-10', '2021-03-01', '2019-12-31', '2020-06-15', '2020-01-05', '2021-12-01', '2022-01-01', '2020-02-10', '2018-07-04'] },
    { key: 'obs_dup1', title: 'dup', values: ['p', 'q', 'p', 'q', 'p', 'q', 'p', 'q', 'p', 'q'] },
    { key: 'obs_dup2', title: 'dup2', values: ['q', 'q', 'q', 'q', 'q', 'p', 'p', 'p', 'p', 'p'] },
    { key: 'obs_dup3', title: 'dup', values: ['p', 'p', 'p', 'p', 'p', 'q', 'q', 'q', 'q', 'q'] },
    { key: 'obs_weird', title: 'weird', force_type: 'weird', values: ['Ab', 'ab', 'AB', null, 'b', '', 'a', 'ba', 'x', 'abc'] },
    { key: 'obs_int', title: 'int', values: [3, 1, 4, 1, 5, 9, 2, 6, 5, 3] },
    { key: 'obs_blank', title: 'blank', values: ['a', '', 'b', 'c', '', 'a', 'b', 'c', 'a', 'b'] }
];

/** A column only some cases carry (the others would each grow by it): markup around formatted numbers, the type `html-num-fmt`. */
const HTML_PRICE = { key: 'obs_hprice', title: 'markup_price', force_type: 'html-num-fmt', values: ['<b>$1,200</b>', '<i>€ 3.50</i>', '-$4', '12%', null, '', '<b>1,000.5</b>', '<h1>1</h1>', '(5)', '$500'] };
const EXTRA_COLUMNS = { obs_hprice: HTML_PRICE };
/** Texts in a number column: which hold a number (a digit, or the word Infinity) and which do not. */
const NUMBER_TEXTS = { key: 'obs_ntexts', title: 'number_texts', force_type: 'num', values: ['5', 'Infinity', '-Infinity', 'NaN', '-', ' ', '1e3', 'about 7', '', null] };

/** The type a criterion saves for a column (never read on restore: the column's decides). */
const SAVED_TYPE = { obs_n: 'num', obs_hnum: 'html-num', obs_html: 'html', obs_many: CRITERIA_TEXT_ONLY, obs_isodate: 'date', obs_int: 'num', obs_flag: 'num' };
const crit = (key, condition, value) => {
    const col = COLUMNS.find((c) => c.key === key) || EXTRA_COLUMNS[key];
    return { condition, data: col.title, origData: key, type: col.force_type || SAVED_TYPE[key] || 'string', value };
};

/** One criterion for each condition of each type the page can give a column, on a column that reaches its edge. */
const SINGLES = {
    string: ['obs_celltype', { '=': ['T'], '!=': ['T'], starts: ['t'], '!starts': ['t'], contains: ['t'], '!contains': ['t'], ends: ['T'], '!ends': ['b'], null: [], '!null': [] }],
    num: ['obs_n', { '=': ['3'], '!=': ['3'], '<': ['3'], '<=': ['3'], '>=': ['3'], '>': ['3'], between: ['-2', '7'], '!between': ['-2', '7'], null: [], '!null': [] }],
    'num-fmt': ['obs_price', { '=': ['1200'], '!=': ['1200'], '<': ['5'], '<=': ['5'], '>=': ['5'], '>': ['5'], between: ['0', '1200'], '!between': ['0', '1200'], null: [], '!null': [] }],
    date: ['obs_date', { '=': ['2020-02-10'], '!=': ['2020-02-10'], '<': ['2020-01-06'], '>': ['2020-01-06'], between: ['2020-01-01', '2020-12-31'], '!between': ['2020-01-01', '2020-12-31'], null: [], '!null': [] }],
    html: ['obs_html', { contains: ['bold'], '=': ['Bold'], ends: ['y'], null: [], '!null': [] }],
    'html-num': ['obs_hnum', { '>': ['4'], '=': ['5'], between: ['0', '6'], null: [] }],
    'html-num-fmt': ['obs_hprice', { '=': ['1200'], '!=': ['1200'], '<': ['5'], '<=': ['5'], '>=': ['5'], '>': ['5'], between: ['0', '1200'], '!between': ['0', '1200'], null: [], '!null': [] }],
    [CRITERIA_TEXT_ONLY]: ['obs_many', { '=': ['3'], '!=': ['3'], '>': ['8'], between: ['9', '2'], '!between': ['9', '2'] }]
};

const TABLE_CASES = [
    ...Object.entries(SINGLES).flatMap(([type, [key, conditions]]) => Object.entries(conditions).map(([condition, value]) => ({
        name: `${type}: ${condition}`, config: { logic: 'AND', criteria: [crit(key, condition, value)] }, ...(EXTRA_COLUMNS[key] ? { columns: [EXTRA_COLUMNS[key]] } : {})
    }))),
    // bounds given high first: the page swaps them (a number and a formatted number, between and not between)
    ...[['num-fmt', 'obs_price', 'between'], ['num-fmt', 'obs_price', '!between'], ['html-num-fmt', 'obs_hprice', 'between'], ['html-num-fmt', 'obs_hprice', '!between'], ['num', 'obs_n', 'between']].map(([type, key, condition]) => ({
        name: `${type}: ${condition} with the bounds reversed`, config: { logic: 'AND', criteria: [crit(key, condition, ['1200', '0'])] }, ...(EXTRA_COLUMNS[key] ? { columns: [EXTRA_COLUMNS[key]] } : {})
    })),
    // a column DataTables detects as a date (the page's own type; a forced one is the 'date' cases above)
    ...Object.entries({ '=': ['2020-02-10'], '<': ['2020-01-06'], between: ['2020-01-01', '2020-12-31'], null: [], '!null': [] }).map(([condition, value]) => ({
        name: `a detected date column: ${condition}`, config: { logic: 'AND', criteria: [crit('obs_isodate', condition, value)] }
    })),
    { name: 'a date condition and a string condition under AND: both apply', config: { logic: 'AND', criteria: [crit('obs_isodate', '=', ['2020-02-10']), crit('obs_celltype', '=', ['B'])] } },
    { name: 'a date condition inside a nested group applies', config: { logic: 'OR', criteria: [crit('obs_celltype', '=', ['NK']), { logic: 'AND', criteria: [crit('obs_date', '>', ['2020-01-06'])] }] } },
    { name: 'a date column with null and !null alone', config: { logic: 'OR', criteria: [crit('obs_isodate', '!null', []), crit('obs_celltype', '=', ['NK'])] } },
    { name: 'a null cell is no number: = 0 or < -1.5', config: { logic: 'OR', criteria: [crit('obs_n', '=', ['0']), crit('obs_n', '<', ['-1.5'])] } },
    { name: 'a null cell does not pass "< 1" on a number column', config: { logic: 'AND', criteria: [crit('obs_n', '<', ['1'])] } },
    { name: 'a number column as text: 1e21 and 1e-7 as JavaScript writes them', config: { logic: 'AND', criteria: [crit('obs_n_text', 'contains', ['e'])] } },
    { name: 'a number column as text: 1.5 contains .5', config: { logic: 'AND', criteria: [crit('obs_n_text', 'contains', ['.5'])] } },
    { name: 'a number column as text: equals 10', config: { logic: 'AND', criteria: [crit('obs_n_text', '=', ['10'])] } },
    { name: 'number equals compares as numbers: 1e+21 is 1e21', config: { logic: 'AND', criteria: [crit('obs_n', '=', ['1e21'])] } },
    { name: 'a hex value reads as a number', config: { logic: 'AND', criteria: [crit('obs_n', '=', ['0xA'])] } },
    { name: 'a non-number value matches nothing but !=', config: { logic: 'AND', criteria: [crit('obs_n', '=', ['abc'])] } },
    { name: 'a non-number bound: between is empty, !between is every cell with a number', config: { logic: 'OR', criteria: [crit('obs_n', 'between', ['abc', '5']), crit('obs_n', '!between', ['abc', '5'])] } },
    { name: 'AND of two', config: { logic: 'AND', criteria: [crit('obs_celltype', 'contains', ['t']), crit('obs_n', '>', ['0'])] } },
    { name: 'OR of two', config: { logic: 'OR', criteria: [crit('obs_celltype', '=', ['B']), crit('obs_n', '>', ['50'])] } },
    { name: 'AND with an OR inside', config: { logic: 'AND', criteria: [crit('obs_n', '>', ['0']), { logic: 'OR', criteria: [crit('obs_celltype', '=', ['B']), crit('obs_celltype', '=', ['T'])] }] } },
    { name: 'OR with an AND inside', config: { logic: 'OR', criteria: [crit('obs_celltype', '=', ['NK']), { logic: 'AND', criteria: [crit('obs_celltype', '=', ['T']), crit('obs_n', '<', ['0'])] }] } },
    { name: 'three deep', config: { logic: 'AND', criteria: [{ logic: 'OR', criteria: [crit('obs_celltype', '=', ['B']), { logic: 'AND', criteria: [crit('obs_celltype', '=', ['T']), crit('obs_n', '>=', ['1.5'])] }] }, crit('obs_n', '!null', [])] } },
    { name: 'the filter text is case folded by contains and starts but not by equals', config: { logic: 'OR', criteria: [crit('obs_celltype', 'starts', ['T']), crit('obs_celltype', '=', ['t cell'])] } },
    // An empty value. A typed box (starts, contains, >, between, a typed Equals) with nothing in it is UNFILLED and skipped. Equals and Not
    // of a column are a list of its values: a saved '' is the option "" (the page's fastSelectInit makes one from a null or empty cell)
    // and is a FILLED criterion, "celltype is empty".
    { name: 'an unfilled criterion (a typed box with an empty value) is skipped under AND', config: { logic: 'AND', criteria: [crit('obs_n', '<', ['']), crit('obs_n', '>', ['5'])] } },
    { name: 'an unfilled criterion is skipped under OR, the filled one decides', config: { logic: 'OR', criteria: [crit('obs_n', '<', ['']), crit('obs_n', '>', ['5'])] } },
    { name: 'every criterion unfilled under OR: all rows', config: { logic: 'OR', criteria: [crit('obs_n', '<', ['']), crit('obs_n', '>', [])] } },
    { name: 'Equals with an empty value on a column that has null and empty cells is filled: celltype is empty, under AND', config: { logic: 'AND', criteria: [crit('obs_celltype', '=', ['']), crit('obs_n', '>', ['5'])] } },
    { name: 'Equals with an empty value on a column that has null and empty cells is filled: celltype is empty, under OR', config: { logic: 'OR', criteria: [crit('obs_celltype', '=', ['']), crit('obs_n', '>', ['5'])] } },
    { name: 'Equals with an empty value, alone', config: { logic: 'AND', criteria: [crit('obs_celltype', '=', [''])] } },
    { name: 'Equals with an empty value on a column with no null and no empty cell is filled and passes nothing', config: { logic: 'AND', criteria: [crit('obs_const', '=', ['']), crit('obs_celltype', '=', ['B'])] } },
    { name: 'Equals with an empty value on a column with no empty cell, alone: no row stays', config: { logic: 'AND', criteria: [crit('obs_const', '=', [''])] } },
    { name: 'Equals with no value at all is unfilled', config: { logic: 'AND', criteria: [crit('obs_celltype', '=', []), crit('obs_n', '>', ['5'])] } },
    { name: 'Equals with a value no row has is filled and passes nothing', config: { logic: 'AND', criteria: [crit('obs_celltype', '=', ['zzz'])] } },
    { name: 'Not of a text column with an empty value is filled: celltype is not empty', config: { logic: 'AND', criteria: [crit('obs_celltype', '!=', [''])] } },
    { name: 'Not of a text column with no value is filled and passes every row, under OR', config: { logic: 'OR', criteria: [crit('obs_celltype', '!=', []), crit('obs_n', '>', ['50'])] } },
    { name: 'Equals with an empty value on a column whose only empty cells are empty texts (no null) is filled', config: { logic: 'AND', criteria: [crit('obs_blank', '=', [''])] } },
    { name: 'Not of a text column with an empty value and no empty cell is filled and passes every row', config: { logic: 'AND', criteria: [crit('obs_const', '!=', ['']), crit('obs_n', '>', ['5'])] } },
    { name: 'Not of a text column with no value is filled and passes every row', config: { logic: 'AND', criteria: [crit('obs_celltype', '!=', []), crit('obs_n', '>', ['5'])] } },
    { name: 'Not of a number column with an empty value: every cell with a value', config: { logic: 'AND', criteria: [crit('obs_n', '!=', [''])] } },
    { name: 'Equals of a number column with an empty value: the null cells, not 0', config: { logic: 'AND', criteria: [crit('obs_n', '=', [''])] } },
    { name: 'Equals of a number column with an empty value and no null cell passes nothing', config: { logic: 'AND', criteria: [crit('obs_int', '=', ['']), crit('obs_celltype', '=', ['B'])] } },
    { name: 'Not of a number column with an empty value and no null cell passes every row', config: { logic: 'AND', criteria: [crit('obs_int', '!=', ['']), crit('obs_celltype', '=', ['B'])] } },
    { name: 'Equals of a typed number column (many values) with an empty value is a box: unfilled', config: { logic: 'AND', criteria: [crit('obs_many', '=', ['']), crit('obs_celltype', '=', ['B'])] } },
    { name: 'Not of a typed number column with an empty value is a box: unfilled', config: { logic: 'AND', criteria: [crit('obs_many', '!=', ['']), crit('obs_celltype', '=', ['B'])] } },
    { name: 'a boolean column: Equals with an empty value is the null cells', config: { logic: 'AND', criteria: [{ condition: '=', data: 'is_flag', origData: 'obs_flag', type: 'num', value: [''] }] } },
    { name: 'a markup column: Equals with an empty value is filled (a null and an empty cell)', config: { logic: 'AND', criteria: [crit('obs_hnum', '=', [''])] } },
    { name: 'between with one bound missing is unfilled', config: { logic: 'AND', criteria: [crit('obs_n', 'between', ['3']), crit('obs_celltype', '=', ['B'])] } },
    { name: 'between with an empty bound is unfilled', config: { logic: 'AND', criteria: [crit('obs_n', 'between', ['', '5']), crit('obs_celltype', '=', ['B'])] } },
    // a saved value that is there and is not a list cannot be built: the page clears the whole filter and every row stays (v0.9.6)
    { name: 'a saved value of null stops the build, whatever else is asked', config: { logic: 'AND', criteria: [crit('obs_celltype', 'contains', null), crit('obs_celltype', '=', ['B'])] } },
    { name: 'a saved value of text, not a list, stops the build', config: { logic: 'AND', criteria: [crit('obs_n', '>', '5'), crit('obs_celltype', '=', ['B'])] } },
    { name: 'a saved value of null on a date condition stops the build', config: { logic: 'AND', criteria: [crit('obs_date', '<', null), crit('obs_celltype', '=', ['B'])] } },
    { name: 'a saved value of null inside a nested group stops the build', config: { logic: 'OR', criteria: [crit('obs_celltype', '=', ['NK']), { logic: 'AND', criteria: [crit('obs_n', '>', null)] }] } },
    { name: 'a saved value of null on Empty', config: { logic: 'AND', criteria: [crit('obs_celltype', 'null', null), crit('obs_n', '>', ['5'])] } },
    { name: 'a saved value of null on a column the table lacks', config: { logic: 'AND', criteria: [{ condition: '=', data: 'gone', origData: 'obs_gone', type: 'string', value: null }, crit('obs_celltype', '=', ['B'])] } },
    { name: 'a saved value of null on a condition its column lacks', config: { logic: 'AND', criteria: [crit('obs_celltype', 'starts_with', null), crit('obs_celltype', '=', ['B'])] } },
    { name: 'no saved value is not a stop: the criterion is unfilled', config: { logic: 'AND', criteria: [{ condition: '<', data: 'day', origData: 'obs_date', type: 'date' }, crit('obs_celltype', '=', ['B'])] } },
    { name: 'a criterion on a column the table lacks is skipped', config: { logic: 'AND', criteria: [{ condition: '=', data: 'gone', origData: 'obs_gone', type: 'string', value: ['x'] }, crit('obs_celltype', '=', ['B'])] } },
    { name: 'a condition the column type has no key for is skipped', config: { logic: 'AND', criteria: [crit('obs_n', 'contains', ['1']), crit('obs_celltype', '=', ['B'])] } },
    { name: 'the column is found by title when origData differs, and by origData when the title differs', config: { logic: 'OR', criteria: [
        { condition: '=', data: 'celltype', origData: 'elsewhere', type: 'string', value: ['NK'] },
        { condition: '=', data: 'renamed', origData: 'obs_celltype', type: 'string', value: ['Mono'] }] } },
    // a criterion with no `data`: what the page makes of the `origData` alone, and of a `data` that is there and is null
    { name: 'a key and no title: under AND', config: { logic: 'AND', criteria: [{ condition: '=', origData: 'obs_celltype', type: 'string', value: ['T'] }, crit('obs_n', '>', ['5'])] } },
    { name: 'a key and no title: alone', config: { logic: 'AND', criteria: [{ condition: '=', origData: 'obs_celltype', type: 'string', value: ['T'] }] } },
    { name: 'a key and no title: under OR', config: { logic: 'OR', criteria: [{ condition: '=', origData: 'obs_celltype', type: 'string', value: ['T'] }, crit('obs_celltype', '=', ['NK'])] } },
    { name: 'a key and no title, with a saved value of null', config: { logic: 'AND', criteria: [{ condition: '=', origData: 'obs_celltype', type: 'string', value: null }, crit('obs_celltype', '=', ['B'])] } },
    { name: 'a key and a title of null', config: { logic: 'AND', criteria: [{ condition: '=', data: null, origData: 'obs_celltype', type: 'string', value: ['T'] }] } },
    { name: 'no key and no title', config: { logic: 'AND', criteria: [{ condition: '=', type: 'string', value: ['T'] }, crit('obs_celltype', '=', ['B'])] } },
    { name: 'a nested group with criteria and no logic', config: { logic: 'AND', criteria: [{ criteria: [crit('obs_celltype', '=', ['T']), crit('obs_n', '>', ['5'])] }] } },
    { name: 'a nested group with criteria and a logic of null', config: { logic: 'AND', criteria: [{ logic: null, criteria: [crit('obs_celltype', '=', ['T'])] }, crit('obs_n', '>', ['5'])] } },
    // The column of a criterion on the page (Criteria.rebuild and installRebuildByKey, run for real): the column whose key is its `origData`,
    // wherever it stands and whatever has the title; with no such column, the LAST one whose title is the criterion's `data`.
    { name: 'two columns have the criterion\'s title: the last of them is the column', config: { logic: 'AND', criteria: [
        { condition: '=', data: 'dup', origData: 'nothing', type: 'string', value: ['p'] }] } },
    { name: 'a key match beats a title match, where the key\'s column is between two of the title', config: { logic: 'AND', criteria: [
        { condition: '=', data: 'dup', origData: 'obs_dup2', type: 'string', value: ['p'] }] } },
    { name: 'the key of a later column beats the title of an earlier one', config: { logic: 'AND', criteria: [
        { condition: '=', data: 'dup2', origData: 'obs_dup3', type: 'string', value: ['p'] }] } },
    { name: 'the key of an earlier column beats the title of a later one', config: { logic: 'AND', criteria: [
        { condition: '=', data: 'dup2', origData: 'obs_dup1', type: 'string', value: ['p'] }] } },
    { name: 'only a key matches: that column', config: { logic: 'AND', criteria: [
        { condition: '=', data: 'nothing', origData: 'obs_dup1', type: 'string', value: ['p'] }] } },
    { name: 'only the key of a later column matches: it is found', config: { logic: 'AND', criteria: [
        { condition: '=', data: 'nothing', origData: 'obs_dup2', type: 'string', value: ['p'] }] } },
    { name: 'the saved type is not read: the column decides (a num criterion on a string column)', config: { logic: 'AND', criteria: [{ condition: '=', data: 'celltype', origData: 'obs_celltype', type: 'num', value: ['B'] }] } },
    { name: 'a column of a type with no conditions of its own takes the string ones: contains', config: { logic: 'AND', criteria: [crit('obs_weird', 'contains', ['a'])] } },
    { name: 'a column of a type with no conditions of its own takes the string ones: Equals and case', config: { logic: 'OR', criteria: [crit('obs_weird', '=', ['ab']), crit('obs_weird', '=', ['x'])] } },
    { name: 'a column of a type with no conditions of its own: a number condition is not there and is skipped', config: { logic: 'AND', criteria: [crit('obs_weird', '>', ['1']), crit('obs_celltype', '=', ['B'])] } },
    { name: 'a column of a type with no conditions of its own: Equals with an empty value', config: { logic: 'AND', criteria: [crit('obs_weird', '=', [''])] } },
    { name: 'a nested group of an unknown logic passes every row', config: { logic: 'AND', criteria: [{ logic: 'XOR', criteria: [crit('obs_celltype', '=', ['B'])] }, crit('obs_n', '>', ['5'])] } },
    { name: 'an empty nested group under AND', config: { logic: 'AND', criteria: [{ logic: 'OR', criteria: [] }, crit('obs_celltype', '=', ['B'])] } },
    { name: 'an empty nested group under OR is not counted', config: { logic: 'OR', criteria: [{ logic: 'AND', criteria: [] }, crit('obs_celltype', '=', ['B'])] } },
    { name: 'a nested group with no criteria key under AND', config: { logic: 'AND', criteria: [{ logic: 'OR' }, crit('obs_celltype', '=', ['B'])] } },
    { name: 'a nested group with nothing filled under OR is not counted', config: { logic: 'OR', criteria: [{ logic: 'AND', criteria: [crit('obs_celltype', 'contains', [''])] }, crit('obs_celltype', '=', ['NK'])] } },
    { name: 'a nested group with an empty Equals under OR is filled and counted', config: { logic: 'OR', criteria: [{ logic: 'AND', criteria: [crit('obs_celltype', '=', [''])] }, crit('obs_celltype', '=', ['NK'])] } },
    { name: 'a top-level OR with nothing in it', config: { logic: 'OR', criteria: [] } },
    { name: 'no criteria', config: { logic: 'AND', criteria: [] } },
    { name: 'no logic is AND', config: { criteria: [crit('obs_celltype', '=', ['B']), crit('obs_n', '>', ['5'])] } },
    { name: 'a boolean column saved the old way (num, "true") is Yes', config: { logic: 'AND', criteria: [{ condition: '=', data: 'is_flag', origData: 'obs_flag', type: 'num', value: ['true'] }] } },
    { name: 'a boolean column "!=" false, nested', config: { logic: 'AND', criteria: [{ logic: 'OR', criteria: [{ condition: '!=', data: 'is_flag', origData: 'obs_flag', type: 'num', value: ['false'] }, crit('obs_celltype', '=', ['NK'])] }] } },
    { name: 'a boolean column: null and !null', config: { logic: 'OR', criteria: [{ condition: 'null', data: 'is_flag', origData: 'obs_flag', type: 'string', value: [] }] } },
    { name: 'a boolean column: contains Y', config: { logic: 'AND', criteria: [{ condition: 'contains', data: 'is_flag', origData: 'obs_flag', type: 'string', value: ['y'] }] } },
    { name: 'a boolean value the translation does not know is kept', config: { logic: 'AND', criteria: [{ condition: '=', data: 'is_flag', origData: 'obs_flag', type: 'num', value: ['maybe'] }] } },
    { name: 'a constant column', config: { logic: 'AND', criteria: [crit('obs_const', '=', ['same'])] } },
    { name: 'a constant column, no row passes', config: { logic: 'AND', criteria: [crit('obs_const', '!=', ['same'])] } },
    { name: 'a markup cell: the tags are stripped before the test', config: { logic: 'OR', criteria: [crit('obs_html', 'contains', ['<b>']), crit('obs_html', 'ends', ['y'])] } },
    { name: 'a newline in a cell is a space', config: { logic: 'AND', criteria: [crit('obs_html', 'contains', ['a b'])] } },
    { name: 'a price with a symbol, a minus and a bare dash', config: { logic: 'AND', criteria: [crit('obs_price', '<', ['0'])] } },
    { name: 'one row', n_rows: 1, config: { logic: 'AND', criteria: [crit('obs_celltype', '=', ['B'])] } },
    { name: 'one row that fails', n_rows: 1, config: { logic: 'AND', criteria: [crit('obs_celltype', '=', ['T'])] } },
    { name: 'no row', n_rows: 0, config: { logic: 'AND', criteria: [crit('obs_celltype', '=', ['T'])] } },
    // The column lookup, with columns that share a title or a key and differ in type (each case has its own columns). With the key of a column
    // that is the column. With a key the table does not have (`unknown key:`, the same cases again) the TYPE (the conditions, the tag strip, the
    // list of Equals) is the first column whose title is `data`, and the cells tested are the last one.
    ...(() => {
        const col = (key, title, values, force) => ({ key, title, values, ...(force ? { force_type: force } : {}) });
        const NUMS = [1, 2, 3, 10, 20];
        const TEXTS5 = ['p', 'q', 'r', 's', 't'];
        const one = (condition, data, origData, type, value) => ({ logic: 'AND', criteria: [{ condition, data, origData, type, value }] });
        const lookup = (name, columns, config) => ({ name, n_rows: columns[0].values.length, columns, config });
        return [
            lookup('lookup: the same title, a number column then a string column; > 5', [col('obs_a', 'x', NUMS), col('obs_b', 'x', TEXTS5)], one('>', 'x', 'obs_a', 'num', ['5'])),
            lookup('lookup: the same title, a string column then a number column; contains p', [col('obs_b', 'x', TEXTS5), col('obs_a', 'x', NUMS)], one('contains', 'x', 'obs_b', 'string', ['p'])),
            lookup('lookup: the same title, two number columns; > 5', [col('obs_a', 'x', NUMS), col('obs_c', 'x', [20, 10, 3, 2, 1])], one('>', 'x', 'obs_a', 'num', ['5'])),
            lookup('lookup: a shared key and no title match, a number column then a string column; > 5', [col('obs_k', 'K1', [1, 2, 10, 20]), col('obs_k', 'K2', [1, 2, 10, 20], 'string')], one('>', 'ZZ', 'obs_k', 'num', ['5'])),
            lookup('lookup: the key of an earlier number column, the title of a later string column; > 5', [col('obs_a', 'A', NUMS), col('obs_b', 'x', TEXTS5)], one('>', 'x', 'obs_a', 'num', ['5'])),
            lookup('lookup: the title of an earlier string column, the key of a later number column; contains 1', [col('obs_b', 'x', TEXTS5), col('obs_a', 'A', NUMS)], one('contains', 'x', 'obs_a', 'string', ['1'])),
            // Equals: the list of values is that of the TYPE column, the test reads the DATA column
            lookup('lookup: Equals, a value only the first of two titled columns has', [col('obs_a', 'x', ['a', 'b', 'c', 'a', 'b']), col('obs_b', 'x', ['b', 'b', 'z', 'q', 'a'])], one('=', 'x', 'obs_a', 'string', ['c'])),
            lookup('lookup: Equals, a value only the last of two titled columns has', [col('obs_a', 'x', ['a', 'b', 'c', 'a', 'b']), col('obs_b', 'x', ['b', 'b', 'z', 'q', 'a'])], one('=', 'x', 'obs_a', 'string', ['z'])),
            lookup('lookup: Equals empty, only the first of two titled columns has an empty cell', [col('obs_a', 'x', ['a', null, 'c', 'a', 'b']), col('obs_b', 'x', ['b', 'b', 'z', 'q', 'a'])], one('=', 'x', 'obs_a', 'string', [''])),
            lookup('lookup: Equals empty, only the last of two titled columns has an empty cell', [col('obs_a', 'x', ['a', 'b', 'c', 'a', 'b']), col('obs_b', 'x', ['b', null, 'z', 'q', 'a'])], one('=', 'x', 'obs_a', 'string', [''])),
            lookup('lookup: Not of a number column with an empty value, only the last of two titled columns has a null', [col('obs_a', 'x', NUMS), col('obs_c', 'x', [1, null, 3, 10, 20])], one('!=', 'x', 'obs_a', 'num', [''])),
            lookup('lookup: Not of a number column with an empty value, only the first of two titled columns has a null', [col('obs_a', 'x', [1, null, 3, 10, 20]), col('obs_c', 'x', [1, 2, 0, 10, 20])], one('!=', 'x', 'obs_a', 'num', [''])),
            // the tag strip: SearchBuilder's own follows the type column, DataTables' own the data column
            lookup('lookup: a markup column then a string column of the title; contains <b>', [col('obs_h', 'm', ['<b>x</b>', 'y', '<i>b</i>', 'z', 'w']), col('obs_s', 'm', ['<b>x</b>', 'b', '<b>', 'z<b>', 'w'], 'string')], one('contains', 'm', 'obs_h', 'html', ['<b>'])),
            lookup('lookup: a string column then a markup column of the title; contains <b>', [col('obs_s', 'm', ['<b>x</b>', 'b', '<b>', 'z<b>', 'w'], 'string'), col('obs_h', 'm', ['<b>x</b>', 'y', '<i>b</i>', 'z', 'w'])], one('contains', 'm', 'obs_s', 'string', ['<b>'])),
            // a date type column first: the date condition tests the cells of the string column, none of them a day
            lookup('lookup: a date column then a string column of the title; = 2020-01-05', [col('obs_d', 'd', ['2020-01-05', '2020-01-06', '2020-01-07', '2020-01-08', '2020-01-09'], 'date'), col('obs_e', 'd', TEXTS5, 'string')], one('=', 'd', 'obs_d', 'date', ['2020-01-05'])),
            // the days of a date column: a time part dropped as written, a cell with no real day matches no condition
            ...(() => {
                const days = [col('obs_t', 't', ['2024-02-10T08:00', '2024-02-10', '2024-02-09 23:59', '2024-02-11', '2024-2-9', '2024-02-30', 'not a date', '', '2024.02.10', null], 'date')];
                return [
                    lookup('date days: = 2024-02-10, a time part is dropped', days, one('=', 't', 'obs_t', 'date', ['2024-02-10'])),
                    lookup('date days: < 2024-02-10, a time on that day is not before it', days, one('<', 't', 'obs_t', 'date', ['2024-02-10'])),
                    lookup('date days: != 2024-02-10, a cell with no day matches none', days, one('!=', 't', 'obs_t', 'date', ['2024-02-10'])),
                    lookup('date days: between with the bounds reversed includes both days', days, one('between', 't', 'obs_t', 'date', ['2024-02-11', '2024-02-10'])),
                    lookup('date days: a typed value that is not a day leaves the condition unfilled', days, one('=', 't', 'obs_t', 'date', ['2024-2-10']))
                ];
            })(),
            lookup('lookup: a string column then a date column of the title; contains p', [col('obs_e', 'd', TEXTS5, 'string'), col('obs_d', 'd', ['2020-01-05', '2020-01-06', '2020-01-07', '2020-01-08', '2020-01-09'], 'date')], one('contains', 'd', 'obs_e', 'string', ['p']))
        ].flatMap((c) => (c.columns.length < 2 || c.columns[0].title !== c.columns[1].title ? [c]
            : [c, { ...c, name: `unknown key: ${c.name}`, config: { logic: 'AND', criteria: [{ ...c.config.criteria[0], origData: 'old_key' }] } }]));
    })(),
    // the empty entry of a value list: by the type the criterion SAVES when the filter is restored, by the column's own type when a row is tested
    ...[['obs_many', '=', 'num'], ['obs_many', '!=', 'num'], ['obs_n', '=', CRITERIA_TEXT_ONLY], ['obs_n', '!=', CRITERIA_TEXT_ONLY], ['obs_int', '!=', CRITERIA_TEXT_ONLY],
        ['obs_celltype', '=', 'date'], ['obs_const', '=', 'date'], ['obs_date', '=', 'string'], ['obs_date', '!=', 'string'], ['obs_celltype', '=', undefined]].map(([key, condition, type]) => ({
        name: `an empty value saved with the type ${type}: ${key} ${condition}`,
        config: { logic: 'AND', criteria: [{ ...crit(key, condition, ['']), type }] } })),
    { name: 'an empty value beside another is no empty entry', config: { logic: 'AND', criteria: [crit('obs_celltype', '=', ['', 'T'])] } },
    { name: 'a saved value of [null] in Equals', config: { logic: 'AND', criteria: [crit('obs_celltype', '=', [null]), crit('obs_n', '>', ['5'])] } },
    { name: 'the empty entry in a nested group, of a column with no empty cell: no row', config: { logic: 'AND', criteria: [crit('obs_celltype', '=', ['NK']), { logic: 'AND', criteria: [crit('obs_int', '=', [''])] }] } },
    { name: 'a number column of texts: which cells hold a number, != 5', columns: [NUMBER_TEXTS], config: { logic: 'AND', criteria: [{ condition: '!=', data: 'number_texts', origData: 'obs_ntexts', type: 'num', value: ['5'] }] } },
    { name: 'a number column of texts: which cells hold a number, <= 10', columns: [NUMBER_TEXTS], config: { logic: 'AND', criteria: [{ condition: '<=', data: 'number_texts', origData: 'obs_ntexts', type: 'num', value: ['10'] }] } },
    { name: 'a number column of texts: the cells with no number are not all empty', columns: [NUMBER_TEXTS], config: { logic: 'AND', criteria: [{ condition: 'null', data: 'number_texts', origData: 'obs_ntexts', type: 'num', value: [] }] } },
    // the key names the column: a saved title that another column has, or that is a text no column has, does not count beside it
    { name: 'the key of one column, the title of two others', config: { logic: 'AND', criteria: [{ condition: '=', data: 'dup', origData: 'obs_blank', type: 'string', value: ['a'] }] } },
    { name: 'the key of a number column, the title of a text column, a text condition', config: { logic: 'AND', criteria: [{ condition: 'contains', data: 'celltype', origData: 'obs_n', type: 'string', value: ['t'] }, crit('obs_celltype', '=', ['B'])] } }
].map((c) => ({ n_rows: 10, ...c }));

/** The inputs of a case: the columns cut to n_rows. The answers (`rows`, each column's `type`) are the page's, written by the browser step. */
const tableOf = (c) => ({ name: c.name, n_rows: c.n_rows, columns: (c.columns || COLUMNS).map((col) => ({ ...col, values: col.values.slice(0, c.n_rows) })), config: c.config });
/** What the browser step may change in a committed table: its answers. */
const inputsOf = (t) => ({ name: t.name, n_rows: t.n_rows, config: t.config,
    columns: t.columns.map((c) => ({ key: c.key, title: c.title, values: c.values, ...(c.force_type ? { force_type: c.force_type } : {}), ...(c.list_max ? { list_max: c.list_max } : {}) })) });

const DOUBLES = [0, 1, -1, 0.1, 0.1 + 0.2, 1.5, 100, 123456789012345680000, 1e21, 1.5e21, 1e-6, 1.5e-6, 1e-7, 1.5e-7, 123.456, 5e-324, 1.7976931348623157e308,
    2 ** 53, 2 ** 60, -(2 ** 70), 4.35, 0.000001234, 1e20, 1.2345678901234567e19, 999999999999999900000, 1 / 3, -1e-7, 1e300];
const SPECIAL_DOUBLES = [NaN, Infinity, -Infinity];
const TEXTS = ['', ' ', '12', ' 12 ', '\t12\n', ' 12 ', '1e3', '1E3', '1e+3', '1e-3', '1e', '0x1F', '0X1f', '0b11', '0o17', '-0x10', '.5', '5.', '.', '-', '+5', '-5', '--5', 'abc', '1_0',
    'Infinity', '+Infinity', '-Infinity', 'infinity', 'INF', 'NaN', '1,5', '1 2', '12px', '١٢', '1e1000', '-1e1000', '0.0000001', '00012', '0x', '1.2.3', '  7  ', '﻿7'];
const PARSE_NUM_FMT = ['$1,200', '€ 3.50', '-$4', '12%', 'n/a', '', '1,000.5', '(5)', '-', '--5', '5-', '1.2.3', '-1.5e3', ' -2 ', '$-3'];

const jsonNumber = (v) => (Number.isNaN(v) ? 'NaN' : v === Infinity ? 'Infinity' : v === -Infinity ? '-Infinity' : v);
/** `+text`: JavaScript's own reading of a text as a number. */
const toNumber = (text) => jsonNumber(+text);

const BOX_VALUES = (a) => a.map((v) => (v === 'NaN' ? NaN : v === 'Infinity' ? Infinity : v === '-Infinity' ? -Infinity : v));
const ramp = (n, f) => Array.from({ length: n }, (_, i) => f(i));
const BOX_CASES = [
    { name: 'odd n = 7, no outliers', values: [3, 1, 4, 1.5, 5, 9, 2], options: { bins: 16, extremes: 4 } },
    { name: 'even n = 8', values: [3, 1, 4, 1.5, 5, 9, 2, 6], options: { bins: 16, extremes: 4 } },
    { name: 'a box of one cell', values: [4.25], options: { bins: 16, extremes: 4 } },
    { name: 'a box of two cells', values: [1, 3], options: { bins: 16, extremes: 4 } },
    { name: 'a constant column (the histogram spans min - 0.5 to max + 0.5)', values: [2, 2, 2, 2, 2], options: { bins: 16, extremes: 4 } },
    { name: 'a constant column of zeros', values: [0, 0, 0, 0], options: { bins: 16, extremes: 4 } },
    { name: 'ties: repeated values and a tie at the median', values: [1, 2, 2, 2, 2, 3, 3, 10], options: { bins: 16, extremes: 4 } },
    { name: 'high outliers only', values: [1, 2, 3, 4, 5, 6, 7, 8, 9, 50, 80], options: { bins: 16, extremes: 4 } },
    { name: 'low outliers only', values: [-90, -40, 1, 2, 3, 4, 5, 6, 7, 8, 9], options: { bins: 16, extremes: 4 } },
    { name: 'outliers on both sides', values: [-60, 1, 2, 3, 4, 5, 6, 7, 8, 9, 70], options: { bins: 16, extremes: 4 } },
    { name: 'more outliers than the extremes kept: some are not drawn', values: [...ramp(60, (i) => i + 1), 500, 501, 502, 503, 504, -400, -401, -402, -403], options: { bins: 16, extremes: 3 } },
    { name: 'a value exactly on the fence is inside', values: [0, 4, 4, 4, 4, 8, 8, 8, 8, 14], options: { bins: 16, extremes: 4 } },
    { name: 'a value exactly on the LOW fence is inside: the whisker is the value at the fence, not the next above it', values: [-2, 4, 4, 4, 4, 8, 8, 8, 8, 10], options: { bins: 16, extremes: 4 } },
    { name: 'the low whisker never lies inside the box: the lowest value above the fence is above Q1, so Q1 is the end', values: [2, 34, 35, 36], options: { bins: 16, extremes: 4 } },
    { name: 'the high whisker never lies inside the box: the highest value below the fence is below Q3, so Q3 is the end', values: [-36, -35, -34, -2], options: { bins: 16, extremes: 4 } },
    { name: 'whisker 1.0', values: [1, 2, 3, 4, 5, 6, 7, 8, 9, 15, -6], options: { whisker: 1, bins: 16, extremes: 4 } },
    { name: 'whisker 3', values: [1, 2, 3, 4, 5, 6, 7, 8, 9, 15, -6, 40], options: { whisker: 3, bins: 16, extremes: 4 } },
    { name: 'whisker range: min to max, no outliers', values: [1, 2, 3, 4, 5, 6, 7, 8, 9, 15, -6, 40], options: { whisker: 'range', bins: 16, extremes: 4 } },
    { name: 'NaN, null and infinite cells are left out and counted', values: [1, 'NaN', 2, null, 3, 'Infinity', 4, '-Infinity', 5], options: { bins: 16, extremes: 4 } },
    { name: 'no cell with a value', values: ['NaN', null, 'Infinity'], options: { bins: 16, extremes: 4 } },
    { name: 'no cell at all', values: [], options: { bins: 16, extremes: 4 } },
    { name: 'zeros are counted', values: [0, 0, 0, 1, 2, 0, 5, -0], options: { bins: 16, extremes: 4 } },
    { name: 'negative values', values: [-5, -4.5, -3, -3, -1, -0.25], options: { bins: 16, extremes: 4 } },
    { name: 'a large offset: the SD is of the spread, not the offset', values: [1e6, 1e6 + 1, 1e6 + 2, 1e6 + 4, 1e6 + 8], options: { bins: 16, extremes: 4 } },
    { name: 'the maximum falls in the last bin', values: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16], options: { bins: 16, extremes: 4 } },
    { name: 'values on bin edges', values: ramp(33, (i) => i / 2), options: { bins: 16, extremes: 4 } },
    { name: 'fewer cells than the extremes kept', values: [3, 1, 2], options: { bins: 16, extremes: 20 } },
    { name: 'extremes 0', values: [3, 1, 2, 9, 100], options: { bins: 16, extremes: 0 } },
    { name: 'a column of 600 with the default 256 bins and 20 extremes', values: ramp(600, (i) => Math.sin(i * 0.37) * (1 + (i % 7)) + (i % 53 === 0 ? 40 : 0)), options: {} },
    { name: 'a column of 301 with tied values and the default options', values: ramp(301, (i) => (i % 11) * 0.5 + (i === 300 ? -30 : 0)), options: {} },
    { name: 'tiny magnitudes', values: [1e-300, 2e-300, 3e-300, 5e-300, 8e-300], options: { bins: 16, extremes: 4 } },
    { name: 'a spread past the double range: the SD is infinity', values: [1e-300, 2e-300, 3e-300, 1e300, 2e300], options: { bins: 16, extremes: 4 } }
];

const record = (values, options) => {
    const r = summarize(BOX_VALUES(values), options);
    const out = outliersOf(r);
    return {
        n: r.n, n_no_value: r.nNoValue, n_zero: r.nZero, min: r.min, lower: r.lower, q1: r.q1, median: r.median, q3: r.q3, upper: r.upper, max: r.max,
        mean: r.mean, sd: r.sd, n_below: r.nBelow, n_above: r.nAbove, hist: Array.from(r.hist), low: Array.from(r.low), high: Array.from(r.high),
        outliers: out.values, not_drawn: out.notDrawn
    };
};
/** NaN is written null; an infinity as its name (JSON has neither). */
const wire = (v) => (Number.isNaN(v) ? null : v === Infinity ? 'Infinity' : v === -Infinity ? '-Infinity' : v);
const clean = (r) => Object.fromEntries(Object.entries(r).map(([k, v]) => [k, Array.isArray(v) ? v.map(wire) : wire(v)]));

function computeBoxes() {
    return BOX_CASES.map((c) => ({ name: c.name, values: c.values.map((v) => (typeof v === 'number' && Object.is(v, -0) ? 0 : v)), options: c.options, record: clean(record(c.values, c.options)) }));
}


function computeTables() {
    return TABLE_CASES.map(tableOf).map((t) => ({ ...t, rows: null }));
}

/** The types the table gives a column, and each condition list, are the page's: the browser step fills them in. */
const CONDITION_TYPES = [...new Set(Object.keys(SINGLES).concat(['num', 'string', 'az-text', 'weird']))].sort();

function compute() {
    return {
        _comment: 'The inputs are written by annzarro/tests/js/reference-rows-vectors.test.mjs; the page\'s answers (rows, the type of each column, condition_keys, parse_num_fmt values) by annzarro/tests/browser/test_reference_rows_page.py from the real initializeDataTable and the vendored SearchBuilder in headless Chromium; the box records from the page\'s box-summary.js; do not edit.',
        searchbuilder: 'DataTables SearchBuilder 1.4.2',
        condition_keys: Object.fromEntries(CONDITION_TYPES.map((t) => [t, null])),
        tables: computeTables(),
        number_strings: [...DOUBLES.map((v) => ({ value: v, special: null, text: String(v) })), ...SPECIAL_DOUBLES.map((v) => ({ value: null, special: jsonNumber(v), text: String(v) }))],
        to_number: TEXTS.map((text) => ({ text, value: toNumber(text) })),
        boxes: computeBoxes(),
        parse_num_fmt: PARSE_NUM_FMT.map((text) => ({ text, value: null }))
    };
}

// ---------------------------------------------------------------------------------------------------------------------------

const held = () => JSON.parse(fs.readFileSync(FILE, 'utf8'));

test('the inputs, the box records and the number readings are what this file computes', () => {
    const now = compute();
    if (process.env.UPDATE_VECTORS) fs.writeFileSync(FILE, JSON.stringify(now, null, 1) + '\n');
    const file = held();
    assert.deepEqual(file.tables.map((t) => inputsOf(t)), JSON.parse(JSON.stringify(now.tables.map((t) => inputsOf(t)))),
        'the table inputs differ from the committed file: UPDATE_VECTORS=1, then the browser step');
    assert.deepEqual(file.boxes, JSON.parse(JSON.stringify(now.boxes)));
    assert.deepEqual(file.number_strings, JSON.parse(JSON.stringify(now.number_strings)));
    assert.deepEqual(file.to_number, JSON.parse(JSON.stringify(now.to_number)));
    assert.deepEqual(Object.keys(file.condition_keys), Object.keys(now.condition_keys));
    assert.deepEqual(file.parse_num_fmt.map((v) => v.text), PARSE_NUM_FMT);
});

test('the page has answered every table, column and condition list (the browser step has been run)', () => {
    const file = held();
    for (const t of file.tables) {
        assert.ok(Array.isArray(t.rows), `${t.name}: no rows from the page (run annzarro/tests/browser/test_reference_rows_page.py --write)`);
        assert.ok(t.rows.every((r, k) => Number.isInteger(r) && r >= 0 && r < t.n_rows && (k === 0 || r > t.rows[k - 1])), `${t.name}: rows ascending and in range`);
        for (const c of t.columns) assert.equal(typeof c.type, 'string', `${t.name}: the type the page gave ${c.key}`);
    }
    for (const [type, keys] of Object.entries(file.condition_keys)) assert.ok(Array.isArray(keys) && keys.length > 0, `${type}: condition keys from the page`);
    for (const v of file.parse_num_fmt) assert.notEqual(v.value, null, `parseNumFmt of ${v.text}`);
});

test('the writer glue of the browser step is still what the page does', () => {
    const flat = (name) => fs.readFileSync(new URL(name, TABLES), 'utf8').replace(/\/\/[^\n]*/g, '').replace(/\s+/g, ' ');
    const need = {
        'table-columns.js': ["if (code === reader.MISSING || reader.categories[code] === undefined) {", "if (reader.missing === null) return '';",
            "if (type === 'sort' && reader.rank) return String(reader.rank[code]).padStart(8, '0'); return reader.categories[code];",
            "if (v !== v) return type === 'display' ? NO_VALUE_CELL : '';", "return reader.exact ? v : Number(v.toPrecision(7));"],
        'table-definitions.js': ["if (reader.vec) return moreDistinctThan(reader.vec, VALUE_LIST_MAX) ? TEXT_ONLY_NUM_TYPE : null;",
            "return reader.categories.length > VALUE_LIST_MAX ? TEXT_ONLY_TYPE : impossibleDayType(reader.categories, filter, key);"]
    };
    for (const [name, sentences] of Object.entries(need)) for (const s of sentences) assert.equal(flat(name).split(s).length - 1, 1, `${name} no longer says (once): ${s}`);
});

test('every condition of every type the table gives a column has a case', () => {
    const file = held();
    for (const [type, [key, conditions]] of Object.entries(SINGLES)) {
        const keys = file.condition_keys[type];
        assert.ok(keys, `the page listed no conditions for ${type}`);
        for (const k of Object.keys(conditions)) assert.ok(keys.includes(k), `${type} has no ${k}`);
        if (['string', 'num', 'num-fmt', 'date'].includes(type)) assert.deepEqual(Object.keys(conditions).sort(), [...keys].sort(), `${type}: a case for every condition`);
        const detected = file.tables.find((t) => t.name === `${type}: ${Object.keys(conditions)[0]}`).columns.find((c) => c.key === key).type;
        assert.equal(detected, type, `${key} is a ${type} column on the page (${detected})`);
    }
    assert.ok(file.tables.some((t) => t.rows.length === 0 && t.n_rows > 1), 'a filter that passes no row');
    assert.ok(file.tables.some((t) => t.rows.length === t.n_rows && t.n_rows > 1), 'a filter that passes every row');
    assert.ok(file.tables.some((t) => t.n_rows === 1), 'a one-row table');
    assert.ok(file.tables.some((t) => t.n_rows === 0), 'a table with no row');
});

test('the edges the rules are about are reached (the page\'s answers)', () => {
    const by = Object.fromEntries(held().tables.map((t) => [t.name, t.rows]));
    const all = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9];
    assert.deepEqual(by['a null cell does not pass "< 1" on a number column'], [0, 2, 8], 'a null cell is no number');
    assert.ok(by['AND of two'].length > 0 && by['OR of two'].length > by['AND of two'].length, 'AND narrows and OR widens');
    assert.equal(by['no criteria'].length, 10);
    assert.deepEqual(by['a nested group of an unknown logic passes every row'], [3, 4, 7, 9], 'an unknown logic is true: the other criterion decides');
    assert.ok(by['a boolean column saved the old way (num, "true") is Yes'].length > 0, 'the old boolean condition is translated');
    assert.deepEqual(by['an unfilled criterion is skipped under OR, the filled one decides'], by['an unfilled criterion (a typed box with an empty value) is skipped under AND'], 'an unfilled criterion is out of both logics');
    assert.equal(by['every criterion unfilled under OR: all rows'].length, 10);
    assert.deepEqual(by['a criterion on a column the table lacks is skipped'], [0, 4], 'the missing column is skipped, the other decides');
    // a saved value that is not a list stops the build: the page clears the whole filter (v0.9.6)
    assert.deepEqual(by['a saved value of null stops the build, whatever else is asked'], all);
    assert.deepEqual(by['a saved value of null inside a nested group stops the build'], all);
    assert.deepEqual(by['a saved value of null on a column the table lacks'], [0, 4], 'skipped before its value is read');
    assert.deepEqual(by['no saved value is not a stop: the criterion is unfilled'], [0, 4]);
    // finding 2: the page treats an empty Equals value as a filled criterion
    assert.deepEqual(by['Equals with an empty value, alone'], [5, 6], 'celltype is empty: the null cell and the empty one');
    assert.deepEqual(by['Equals with an empty value on a column that has null and empty cells is filled: celltype is empty, under AND'], [], 'the filled criterion is not skipped under AND');
    assert.deepEqual(by['Equals with an empty value on a column that has null and empty cells is filled: celltype is empty, under OR'], [3, 4, 5, 6, 7, 9]);
    assert.deepEqual(by['Equals with an empty value on a column with no empty cell, alone: no row stays'], []);
    // the column lookup: the key; without one the type of the first title match and the cells of the last
    assert.deepEqual(by['two columns have the criterion\'s title: the last of them is the column'], [0, 1, 2, 3, 4], 'dup3, the last of the two titled dup');
    assert.deepEqual(by['a key match beats a title match, where the key\'s column is between two of the title'], [5, 6, 7, 8, 9], 'obs_dup2, not the title');
    assert.deepEqual(by['the key of an earlier column beats the title of a later one'], [0, 2, 4, 6, 8]);
    assert.deepEqual(by['the key of a later column beats the title of an earlier one'], [0, 1, 2, 3, 4], 'obs_dup3, not the earlier dup2');
    assert.deepEqual(by['only a key matches: that column'], [0, 2, 4, 6, 8]);
    assert.deepEqual(by['only the key of a later column matches: it is found'], [5, 6, 7, 8, 9]);
    assert.deepEqual(by['a date condition and a string condition under AND: both apply'], [], 'iso_day is 2020-02-10 in rows 1 and 8, celltype is B in rows 0 and 4');
    assert.deepEqual(by['a date condition inside a nested group applies'], [1, 2, 3, 8, 9], 'NK (row 3), or a day after 2020-01-06 (2020/02/10 is one; 2020,06,15 is no day)');
    // the page's date conditions compare days (utils/search-builder.js plainDateConditions)
    assert.deepEqual(by['date days: = 2024-02-10, a time part is dropped'], [0, 1, 8]);
    assert.deepEqual(by['date days: < 2024-02-10, a time on that day is not before it'], [2, 4]);
    assert.deepEqual(by['date days: != 2024-02-10, a cell with no day matches none'], [2, 3, 4]);
    assert.deepEqual(by['date days: between with the bounds reversed includes both days'], [0, 1, 3, 8]);
    assert.deepEqual(by['date days: a typed value that is not a day leaves the condition unfilled'], all);
    // the page's own answers for columns that share a title or a key and differ in type (the review's five tables, and the Equals list)
    assert.deepEqual(by['unknown key: lookup: the same title, a number column then a string column; > 5'], [], 'number conditions on the cells of the later string column');
    assert.deepEqual(by['unknown key: lookup: the same title, a string column then a number column; contains p'], [], 'string conditions on the cells of the later number column');
    assert.deepEqual(by['lookup: a shared key and no title match, a number column then a string column; > 5'], [2, 3], 'the first key match: the type and the cells');
    assert.deepEqual(by['lookup: the key of an earlier number column, the title of a later string column; > 5'], [3, 4], 'the key\'s column');
    assert.deepEqual(by['unknown key: lookup: the same title, two number columns; > 5'], [0, 1], 'the cells of the last of two titled columns');
    assert.deepEqual(by['unknown key: lookup: Equals, a value only the last of two titled columns has'], [2], 'a value the list lacks is added and tested on the data column');
    assert.deepEqual(by['unknown key: lookup: Equals empty, only the first of two titled columns has an empty cell'], [], 'filled by the list of the first column');
    assert.deepEqual(by['unknown key: lookup: Equals empty, only the last of two titled columns has an empty cell'], [1], 'Empty, asked of the cells of the last');
    assert.deepEqual(by['unknown key: lookup: a date column then a string column of the title; = 2020-01-05'], [], 'no cell of the string column is a day');
    // formatted numbers: bounds given high first are swapped
    assert.deepEqual(by['num-fmt: between with the bounds reversed'], by['num-fmt: between'], 'the page swaps reversed bounds');
    assert.deepEqual(by['html-num-fmt: between with the bounds reversed'], by['html-num-fmt: between']);
    assert.ok(by['num-fmt: between with the bounds reversed'].length > 0, 'a reversed range is not empty');
});

test('the box vectors reach the edges the rule is about', () => {
    const boxes = Object.fromEntries(computeBoxes().map((b) => [b.name, b.record]));
    const r = (name) => boxes[name];
    assert.ok(r('high outliers only').n_above > 0 && r('high outliers only').n_below === 0);
    assert.ok(r('low outliers only').n_below > 0 && r('low outliers only').n_above === 0);
    assert.ok(r('outliers on both sides').n_below > 0 && r('outliers on both sides').n_above > 0);
    assert.ok(r('more outliers than the extremes kept: some are not drawn').not_drawn > 0, 'outliers not drawn');
    assert.ok(r('high outliers only').outliers.length > 0, 'outliers drawn');
    assert.equal(r('a box of one cell').sd, 0);
    assert.equal(r('a constant column (the histogram spans min - 0.5 to max + 0.5)').hist.filter((c) => c > 0).length, 1);
    assert.equal(r('no cell with a value').n, 0);
    assert.ok(r('a value exactly on the fence is inside').n_above === 0 && r('a value exactly on the fence is inside').upper === 14, 'the fence value stays');
    assert.ok(r('whisker range: min to max, no outliers').n_above === 0);
    assert.notEqual(r('odd n = 7, no outliers').median, r('even n = 8').median);
    assert.equal(r('a value exactly on the LOW fence is inside: the whisker is the value at the fence, not the next above it').lower, -2);
    const inside = r('the low whisker never lies inside the box: the lowest value above the fence is above Q1, so Q1 is the end');
    assert.ok(inside.lower === inside.q1 && inside.q1 === 26, 'Q1 is the end, not the 34 above it');
    const insideHigh = r('the high whisker never lies inside the box: the highest value below the fence is below Q3, so Q3 is the end');
    assert.ok(insideHigh.upper === insideHigh.q3, 'Q3 is the end');
});
