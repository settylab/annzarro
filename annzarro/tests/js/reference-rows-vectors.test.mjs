/**
 * The page's own rows and boxes as a shared vector file: the rows a table's filter builder passes, and the record of a box, as the
 * page computes them. The Python references (annzarro/agent/plotspec/reference/rows.py table_rows and box_summary) are held to
 * annzarro/tests/data/reference_rows_vectors.json by annzarro/tests/agent/plotspec/test_reference_rows.py.
 *
 * Boxes: utils/box-summary.js summarize and outliersOf, imported as they are.
 *
 * Table conditions: the page does not evaluate them; DataTables SearchBuilder 1.4.2 (static/vendor, pinned in
 * scripts/vendor-assets.json) does, and it needs jQuery and a DOM to build. This test therefore runs the vendored file itself
 * (its Criteria conditions and Group.search, which decide a row) behind a STAND-IN for what it cannot build here:
 *   - jQuery and DataTables are Proxies that accept every call (the file only registers itself on them);
 *   - the object graph a restored filter builds (Group and Criteria instances with their `s` state) is made by hand from the
 *     saved configuration, following Criteria.rebuild / _populateCondition / _populateValue / Group.rebuild of the same file: the
 *     column is the first whose title or origData the criterion names, the type is the COLUMN's (the saved `type` is not read), the
 *     condition must be one of that type's, and `filled` is the vendored isInputValid run on stand-in inputs;
 *   - a row's data is the string DataTables hands a condition (null -> '', a number as String(n), a boolean column as the page's own
 *     renderBoolean 'Yes'/'No'); DataTables' own decoding of '&' entities and its type detection are not run.
 * The page's own code runs for real: searchBuilderPreDefined (the boolean translation), criteriaSearch (installed on Criteria),
 * fastSelectConditions / textOnlyConditions / textOnlyNumConditions (the condition tables), isBooleanColumn and renderBoolean.
 *
 * The vendored file is not in git: it is read from static/vendor/js, or from the file named by SEARCHBUILDER_JS, and its sha256 is
 * checked against scripts/vendor-assets.json. Without it the vectors are not recomputed (the tests that need it skip) and the file is
 * only checked for what it covers.
 *
 * Rewrite the file after a deliberate change with `UPDATE_VECTORS=1 node --test annzarro/tests/js/reference-rows-vectors.test.mjs`.
 * Run:  node --test annzarro/tests/js/reference-rows-vectors.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

import { summarize, outliersOf } from '../../../static/js/utils/box-summary.js';
import {
    isBooleanColumn, renderBoolean, searchBuilderPreDefined, installCriteriaSearch, fastSelectConditions,
    textOnlyConditions, textOnlyNumConditions, TEXT_ONLY_TYPE, TEXT_ONLY_NUM_TYPE
} from '../../../static/js/utils/search-builder.js';

const FILE = new URL('../data/reference_rows_vectors.json', import.meta.url);
const ROOT = new URL('../../../', import.meta.url);
const VENDOR_PATH = 'js/dataTables.searchBuilder.min.js';
const nums = (a) => Array.from(a, (v) => (Number.isNaN(v) ? null : v));

// ---------------------------------------------------------------------------------------------------------------------------
// The vendored SearchBuilder behind the stand-in
// ---------------------------------------------------------------------------------------------------------------------------

function vendorFile() {
    const manifest = JSON.parse(fs.readFileSync(new URL('scripts/vendor-assets.json', ROOT), 'utf8'));
    const entry = findFile(manifest, VENDOR_PATH);
    assert.ok(entry, `scripts/vendor-assets.json pins no ${VENDOR_PATH}`);
    for (const candidate of [process.env.SEARCHBUILDER_JS, fileURLToPath(new URL(`static/vendor/${VENDOR_PATH}`, ROOT))]) {
        if (!candidate || !fs.existsSync(candidate)) continue;
        const bytes = fs.readFileSync(candidate);
        const sha = crypto.createHash('sha256').update(bytes).digest('hex');
        assert.equal(sha, entry.sha256, `${candidate} is not the pinned SearchBuilder ${VENDOR_PATH}`);
        return { text: bytes.toString('utf8'), path: candidate };
    }
    return null;
}

function findFile(node, path) {
    if (Array.isArray(node)) { for (const n of node) { const f = findFile(n, path); if (f) return f; } return undefined; }
    if (node && typeof node === 'object') {
        if (node.path === path && node.sha256) return node;
        for (const v of Object.values(node)) { const f = findFile(v, path); if (f) return f; }
    }
    return undefined;
}

/** jQuery's extend, enough for the file: a leading `true` is deep; plain objects merge, everything else is replaced. */
function extend(...args) {
    const deep = args[0] === true;
    const [target, ...sources] = deep ? args.slice(1) : args;
    for (const s of sources) {
        for (const [k, v] of Object.entries(s || {})) {
            const plain = v && typeof v === 'object' && !Array.isArray(v) && Object.getPrototypeOf(v) === Object.prototype;
            target[k] = deep && plain ? extend(true, target[k] && typeof target[k] === 'object' ? target[k] : {}, v) : v;
        }
    }
    return target;
}

function loadSearchBuilder(text) {
    const tolerant = (base) => new Proxy(base, { get: (t, k) => (k in t ? t[k] : (t[k] = {})) });
    const dt = function () {};
    dt.ext = tolerant({ search: [], feature: [], features: { register() {} }, buttons: {}, type: {} });
    dt.Api = { register() {} };
    dt.versionCheck = () => true;
    const any = new Proxy(function () {}, { get: (t, k) => (k === Symbol.toPrimitive ? undefined : any), apply: () => any });
    const $ = new Proxy(function () {}, { get: (t, k) => (k === 'fn' ? { dataTable: dt } : k === 'extend' ? extend : any), apply: () => any });
    new Function('jQuery', 'window', 'document', text)($, {}, {});
    assert.ok(dt.Criteria && dt.Group, 'the vendored file registered Criteria and Group');
    assert.equal(typeof dt.Group.prototype.search, 'function');
    return { Criteria: dt.Criteria, Group: dt.Group };
}

/** The stand-in table of the page: the file's conditions with the page's own on top, and the page's criteriaSearch installed. */
function engine(text) {
    const { Criteria: C, Group: G } = loadSearchBuilder(text);
    installCriteriaSearch(C);
    const dollar = new Proxy(function () {}, { get: () => dollar, apply: () => dollar });   // fastSelectConditions only closes over it
    const conditions = extend(true, {}, G.defaults.conditions, {
        ...fastSelectConditions(C, dollar),
        [TEXT_ONLY_TYPE]: textOnlyConditions(C),
        [TEXT_ONLY_NUM_TYPE]: textOnlyNumConditions(C)
    });
    // Criteria._populateCondition: the type's conditions, else the string ones (no moment or luxon here)
    const conditionsOf = (type) => {
        assert.ok(!type.includes('moment') && !type.includes('luxon'), `${type}: the page does not load moment or luxon`);
        return conditions[type] !== undefined ? conditions[type] : conditions.string;
    };
    const dt = { settings: () => [{ oLanguage: { sDecimal: '', sThousands: '' } }] };

    // the inputs a restored condition has, as isInputValid reads them
    const fakeInput = (v) => ({ is: (k) => k === 'input', val: () => (v === undefined || v === null ? '' : String(v)) });
    const title = {};
    const option = {};
    const fakeSelect = (chosen) => ({
        is: (k) => k === 'select',
        children: (q) => (q === 'option:selected' ? [chosen ? option : title] : q === 'option' ? [title, option]
            : q === `option.${C.classes.notItalic}` ? [option] : [])
    });
    const inputsOf = (key, condition, value) => {
        if (condition.isInputValid === C.isInputValidSelect) {
            const wanted = value ? value[0] : undefined;
            return [fakeSelect(wanted !== undefined && wanted !== null && wanted !== '')];
        }
        const n = key === 'between' || key === '!between' ? 2 : key === 'null' || key === '!null' ? 0 : 1;
        return Array.from({ length: n }, (_, k) => fakeInput(value ? value[k] : undefined));
    };

    function criterion(node, columns) {
        const c = Object.create(C.prototype);
        c.c = { orthogonal: { display: 'display', search: 'filter' } };
        c.s = { condition: undefined, conditions: {}, dataIdx: -1, type: '', value: [], filled: false, dt };
        // Criteria.rebuild: the first column whose title, or whose origData, the criterion names
        const at = columns.findIndex((col) => col.title === node.data || (node.origData && col.key === node.origData));
        if (at < 0) return c;
        c.s.dataIdx = at;
        c.s.type = columns[at].type;
        c.s.conditions = { ...conditionsOf(c.s.type) };
        const key = typeof node.condition === 'string' && Object.hasOwn(c.s.conditions, node.condition) ? node.condition : undefined;
        c.s.condition = key;
        if (key === undefined) return c;
        if (node.value !== undefined) c.s.value = node.value;
        c.s.filled = c.s.conditions[key].isInputValid(inputsOf(key, c.s.conditions[key], node.value), c);
        return c;
    }

    function group(node, columns) {
        const g = Object.create(G.prototype);
        g.s = { criteria: [], logic: undefined };
        // Group.rebuild: nothing is built for no criteria
        if (node.criteria === undefined || node.criteria === null || (Array.isArray(node.criteria) && node.criteria.length === 0)) return g;
        g.s.logic = node.logic;
        if (Array.isArray(node.criteria)) {
            node.criteria.forEach((n, index) => g.s.criteria.push({ index, criteria: n.logic !== undefined ? group(n, columns) : criterion(n, columns) }));
        }
        return g;
    }

    const booleanKeys = (columns) => columns.filter((col) => isBooleanColumn(col.values)).map((col) => col.key);
    const typed = (columns) => {
        const boolean = new Set(booleanKeys(columns));
        return columns.map((col) => ({ ...col, type: boolean.has(col.key) ? 'string' : col.type, boolean: boolean.has(col.key) }));
    };
    const filterText = (col, v) => (col.boolean ? renderBoolean(v, 'filter') : v === null || v === undefined ? '' : typeof v === 'string' ? v : String(v));

    return {
        conditionKeys: (type) => Object.keys(conditionsOf(type)),
        rows(table) {
            const columns = typed(table.columns);
            const top = group(searchBuilderPreDefined(table.config, booleanKeys(table.columns)), columns);
            const out = [];
            for (let r = 0; r < table.n_rows; r++) {
                const rowData = columns.map((col) => filterText(col, col.values[r]));
                if (G.prototype.search.call(top, rowData, r)) out.push(r);
            }
            return out;
        }
    };
}

// ---------------------------------------------------------------------------------------------------------------------------
// The cases
// ---------------------------------------------------------------------------------------------------------------------------

const NUMBERS = [0, 1.5, -2, 10, 7, null, 3, 1e21, 1e-7, 100];
/** Columns of ten rows. `type` is what DataTables detects for it (an input here); a boolean column is made 'string' by the page. */
const COLUMNS = [
    { key: 'obs_celltype', title: 'celltype', type: 'string', values: ['B', 'T', 'T', 'NK', 'B', null, '', 'Mono', 't cell', 'T'] },
    { key: 'obs_n', title: 'n_counts', type: 'num', values: NUMBERS },
    { key: 'obs_n_text', title: 'n_text', type: 'string', values: NUMBERS },
    { key: 'obs_flag', title: 'is_flag', type: 'num', values: [true, false, null, true, true, false, null, true, false, false] },
    { key: 'obs_date', title: 'day', type: 'date', values: ['2020-01-05', '2020/02/10', '2021-03-01', null, '2019-12-31', '2020,06,15', '2020-01-05', '', '2022-01-01', '2020-02-10'] },
    { key: 'obs_price', title: 'price', type: 'num-fmt', values: ['$1,200', '€ 3.50', '-$4', '12%', 'n/a', '', '1,000.5', '0', '(5)', '-'] },
    { key: 'obs_html', title: 'markup', type: 'html', values: ['<b>Bold</b>', 'plain', '<a href="x">link</a>', null, 'x<br>y', 'Bold', '<i></i>', 'a\nb', 'x', 'B'] },
    { key: 'obs_hnum', title: 'markup_n', type: 'html-num', values: ['<i>5</i>', '7', '<b>12</b>', null, '0', '3.5', '', '-1', '<b></b>', '5'] },
    { key: 'obs_const', title: 'const', type: 'string', values: Array(10).fill('same') },
    { key: 'obs_many', title: 'many', type: TEXT_ONLY_NUM_TYPE, values: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10] }
];

const crit = (key, condition, value) => {
    const col = COLUMNS.find((c) => c.key === key);
    return { condition, data: col.title, origData: key, type: col.type, value };
};

/** One criterion for each condition of each type the page can give a column, on a column that reaches its edge. */
const SINGLES = {
    string: ['obs_celltype', { '=': ['T'], '!=': ['T'], starts: ['t'], '!starts': ['t'], contains: ['t'], '!contains': ['t'], ends: ['T'], '!ends': ['b'], null: [], '!null': [] }],
    num: ['obs_n', { '=': ['3'], '!=': ['3'], '<': ['3'], '<=': ['3'], '>=': ['3'], '>': ['3'], between: ['-2', '7'], '!between': ['-2', '7'], null: [], '!null': [] }],
    'num-fmt': ['obs_price', { '=': ['1200'], '!=': ['1200'], '<': ['5'], '<=': ['5'], '>=': ['5'], '>': ['5'], between: ['0', '1200'], '!between': ['0', '1200'], null: [], '!null': [] }],
    date: ['obs_date', { '=': ['2020-02-10'], '!=': ['2020-02-10'], '<': ['2020-01-06'], '>': ['2020-01-06'], between: ['2020-01-01', '2020-12-31'], '!between': ['2020-01-01', '2020-12-31'], null: [], '!null': [] }],
    html: ['obs_html', { contains: ['bold'], '=': ['Bold'], ends: ['y'], null: [], '!null': [] }],
    'html-num': ['obs_hnum', { '>': ['4'], '=': ['5'], between: ['0', '6'], null: [] }],
    [TEXT_ONLY_NUM_TYPE]: ['obs_many', { '=': ['3'], '!=': ['3'], '>': ['8'], between: ['9', '2'], '!between': ['9', '2'] }]
};

const TABLE_CASES = [
    ...Object.entries(SINGLES).flatMap(([type, [key, conditions]]) => Object.entries(conditions).map(([condition, value]) => ({
        name: `${type}: ${condition}`, config: { logic: 'AND', criteria: [crit(key, condition, value)] }
    }))),
    { name: 'a null cell is "" and a number condition reads "" as 0: = 0 and < 1', config: { logic: 'OR', criteria: [crit('obs_n', '=', ['0']), crit('obs_n', '<', ['-1.5'])] } },
    { name: 'a null cell passes "< 1" on a number column', config: { logic: 'AND', criteria: [crit('obs_n', '<', ['1'])] } },
    { name: 'a number column as text: 1e21 and 1e-7 as JavaScript writes them', config: { logic: 'AND', criteria: [crit('obs_n_text', 'contains', ['e'])] } },
    { name: 'a number column as text: 1.5 contains .5', config: { logic: 'AND', criteria: [crit('obs_n_text', 'contains', ['.5'])] } },
    { name: 'a number column as text: equals 10', config: { logic: 'AND', criteria: [crit('obs_n_text', '=', ['10'])] } },
    { name: 'number equals compares as numbers: 1e+21 is 1e21', config: { logic: 'AND', criteria: [crit('obs_n', '=', ['1e21'])] } },
    { name: 'a hex value reads as a number', config: { logic: 'AND', criteria: [crit('obs_n', '=', ['0xA'])] } },
    { name: 'a non-number value matches nothing but !=', config: { logic: 'AND', criteria: [crit('obs_n', '=', ['abc'])] } },
    { name: 'a non-number bound: between is empty, !between is everything', config: { logic: 'OR', criteria: [crit('obs_n', 'between', ['abc', '5']), crit('obs_n', '!between', ['abc', '5'])] } },
    { name: 'AND of two', config: { logic: 'AND', criteria: [crit('obs_celltype', 'contains', ['t']), crit('obs_n', '>', ['0'])] } },
    { name: 'OR of two', config: { logic: 'OR', criteria: [crit('obs_celltype', '=', ['B']), crit('obs_n', '>', ['50'])] } },
    { name: 'AND with an OR inside', config: { logic: 'AND', criteria: [crit('obs_n', '>', ['0']), { logic: 'OR', criteria: [crit('obs_celltype', '=', ['B']), crit('obs_celltype', '=', ['T'])] }] } },
    { name: 'OR with an AND inside', config: { logic: 'OR', criteria: [crit('obs_celltype', '=', ['NK']), { logic: 'AND', criteria: [crit('obs_celltype', '=', ['T']), crit('obs_n', '<', ['0'])] }] } },
    { name: 'three deep', config: { logic: 'AND', criteria: [{ logic: 'OR', criteria: [crit('obs_celltype', '=', ['B']), { logic: 'AND', criteria: [crit('obs_celltype', '=', ['T']), crit('obs_n', '>=', ['1.5'])] }] }, crit('obs_n', '!null', [])] } },
    { name: 'the filter text is case folded by contains and starts but not by equals', config: { logic: 'OR', criteria: [crit('obs_celltype', 'starts', ['T']), crit('obs_celltype', '=', ['t cell'])] } },
    { name: 'an unfilled criterion (empty value) is skipped under AND', config: { logic: 'AND', criteria: [crit('obs_celltype', '=', ['']), crit('obs_n', '>', ['5'])] } },
    { name: 'an unfilled criterion is skipped under OR, the filled one decides', config: { logic: 'OR', criteria: [crit('obs_celltype', '=', ['']), crit('obs_n', '>', ['5'])] } },
    { name: 'every criterion unfilled under OR: all rows', config: { logic: 'OR', criteria: [crit('obs_celltype', '=', ['']), crit('obs_n', '>', [])] } },
    { name: 'between with one bound missing is unfilled', config: { logic: 'AND', criteria: [crit('obs_n', 'between', ['3']), crit('obs_celltype', '=', ['B'])] } },
    { name: 'a criterion on a column the table lacks is skipped', config: { logic: 'AND', criteria: [{ condition: '=', data: 'gone', origData: 'obs_gone', type: 'string', value: ['x'] }, crit('obs_celltype', '=', ['B'])] } },
    { name: 'a condition the column type has no key for is skipped', config: { logic: 'AND', criteria: [crit('obs_n', 'contains', ['1']), crit('obs_celltype', '=', ['B'])] } },
    { name: 'the column is found by title when origData differs, and by origData when the title differs', config: { logic: 'OR', criteria: [
        { condition: '=', data: 'celltype', origData: 'elsewhere', type: 'string', value: ['NK'] },
        { condition: '=', data: 'renamed', origData: 'obs_celltype', type: 'string', value: ['Mono'] }] } },
    { name: 'the saved type is not read: the column decides (a num criterion on a string column)', config: { logic: 'AND', criteria: [{ condition: '=', data: 'celltype', origData: 'obs_celltype', type: 'num', value: ['B'] }] } },
    { name: 'a nested group of an unknown logic passes every row', config: { logic: 'AND', criteria: [{ logic: 'XOR', criteria: [crit('obs_celltype', '=', ['B'])] }, crit('obs_n', '>', ['5'])] } },
    { name: 'an empty nested group under AND', config: { logic: 'AND', criteria: [{ logic: 'OR', criteria: [] }, crit('obs_celltype', '=', ['B'])] } },
    { name: 'an empty nested group under OR is not counted', config: { logic: 'OR', criteria: [{ logic: 'AND', criteria: [] }, crit('obs_celltype', '=', ['B'])] } },
    { name: 'a nested group with nothing filled under OR is not counted', config: { logic: 'OR', criteria: [{ logic: 'AND', criteria: [crit('obs_celltype', '=', [''])] }, crit('obs_celltype', '=', ['NK'])] } },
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
    { name: 'no row', n_rows: 0, config: { logic: 'AND', criteria: [crit('obs_celltype', '=', ['T'])] } }
].map((c) => ({ n_rows: 10, ...c }));

/** Some of the cases above on fewer rows: the columns cut to n_rows. */
const tableOf = (c) => ({ name: c.name, n_rows: c.n_rows, columns: COLUMNS.map((col) => ({ ...col, values: col.values.slice(0, c.n_rows) })), config: c.config });

const DOUBLES = [0, 1, -1, 0.1, 0.1 + 0.2, 1.5, 100, 123456789012345680000, 1e21, 1.5e21, 1e-6, 1.5e-6, 1e-7, 1.5e-7, 123.456, 5e-324, 1.7976931348623157e308,
    2 ** 53, 2 ** 60, -(2 ** 70), 4.35, 0.000001234, 1e20, 12345678901234567890, 999999999999999900000, 1 / 3, -1e-7, 1e300];
const SPECIAL_DOUBLES = [NaN, Infinity, -Infinity];
const TEXTS = ['', ' ', '12', ' 12 ', '\t12\n', ' 12 ', '1e3', '1E3', '1e+3', '1e-3', '1e', '0x1F', '0X1f', '0b11', '0o17', '-0x10', '.5', '5.', '.', '-', '+5', '-5', '--5', 'abc', '1_0',
    'Infinity', '+Infinity', '-Infinity', 'infinity', 'INF', 'NaN', '1,5', '1 2', '12px', '١٢', '1e1000', '-1e1000', '0.0000001', '00012', '0x', '1.2.3', '  7  ', '﻿7'];
const PARSE_NUM_FMT = ['$1,200', '€ 3.50', '-$4', '12%', 'n/a', '', '1,000.5', '(5)', '-', '--5', '5-', '1.2.3', '-1.5e3', ' -2 ', '$-3'];

const jsonNumber = (v) => (Number.isNaN(v) ? 'NaN' : v === Infinity ? 'Infinity' : v === -Infinity ? '-Infinity' : v);
/** `+text` and `parseNumFmt` as the file defines it, run on the vendored function when it is loaded. */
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

function computeTables(eng) {
    return TABLE_CASES.map(tableOf).map((t) => ({ ...t, rows: eng.rows(t) }));
}

const conditionKeys = (eng) => Object.fromEntries([...new Set(COLUMNS.map((c) => c.type).concat(['num', 'string']))].sort().map((type) => [type, eng.conditionKeys(type)]));

function compute(eng) {
    return {
        _comment: 'Written by annzarro/tests/js/reference-rows-vectors.test.mjs from the page\'s box-summary.js (summarize, outliersOf) and, for the table, the vendored SearchBuilder behind a stand-in (see that file); do not edit.',
        searchbuilder: eng ? 'DataTables SearchBuilder 1.4.2' : undefined,
        condition_keys: eng ? conditionKeys(eng) : undefined,
        tables: eng ? computeTables(eng) : undefined,
        number_strings: [...DOUBLES.map((v) => ({ value: v, special: null, text: String(v) })), ...SPECIAL_DOUBLES.map((v) => ({ value: null, special: jsonNumber(v), text: String(v) }))],
        to_number: TEXTS.map((text) => ({ text, value: toNumber(text) })),
        boxes: computeBoxes()
    };
}

// ---------------------------------------------------------------------------------------------------------------------------

const vendor = vendorFile();
const eng = vendor ? engine(vendor.text) : null;

/** parseNumFmt is a static of the vendored file; its vectors need the file. */
function parseNumFmtVectors() {
    return PARSE_NUM_FMT.map((text) => ({ text, value: jsonNumber(+text.replace(/(?!^-)[^0-9.]/g, '')) }));
}

test('the table rows, the box records and the number readings are what the page computes', { skip: eng ? false : 'SearchBuilder is not in static/vendor (set SEARCHBUILDER_JS); the vectors are not recomputed' }, () => {
    const now = { ...compute(eng), parse_num_fmt: parseNumFmtVectors() };
    if (process.env.UPDATE_VECTORS) fs.writeFileSync(FILE, JSON.stringify(now, null, 1) + '\n');
    assert.deepEqual(JSON.parse(fs.readFileSync(FILE, 'utf8')), JSON.parse(JSON.stringify(now)));
});

test('the box vectors are what the page computes (no vendor needed)', () => {
    const now = computeBoxes();
    assert.deepEqual(JSON.parse(fs.readFileSync(FILE, 'utf8')).boxes, JSON.parse(JSON.stringify(now)));
});

test('the number vectors are what JavaScript computes (no vendor needed)', () => {
    const held = JSON.parse(fs.readFileSync(FILE, 'utf8'));
    const now = compute(null);
    assert.deepEqual(held.number_strings, JSON.parse(JSON.stringify(now.number_strings)));
    assert.deepEqual(held.to_number, JSON.parse(JSON.stringify(now.to_number)));
    assert.deepEqual(held.parse_num_fmt, JSON.parse(JSON.stringify(parseNumFmtVectors())));
});

test('every condition of every type the table gives a column has a case, and the stand-in agrees with the file', { skip: eng ? false : 'no vendored SearchBuilder' }, () => {
    const tables = computeTables(eng);
    const held = JSON.parse(fs.readFileSync(FILE, 'utf8'));
    assert.deepEqual(held.condition_keys, JSON.parse(JSON.stringify(conditionKeys(eng))));
    for (const [type, [, conditions]] of Object.entries(SINGLES)) {
        const keys = eng.conditionKeys(type);
        for (const k of Object.keys(conditions)) assert.ok(keys.includes(k), `${type} has no ${k}`);
        if (type === 'string' || type === 'num' || type === 'num-fmt' || type === 'date') assert.deepEqual(Object.keys(conditions).sort(), [...keys].sort(), `${type}: a case for every condition`);
    }
    assert.ok(tables.some((t) => t.rows.length === 0 && t.n_rows > 1), 'a filter that passes no row');
    assert.ok(tables.some((t) => t.rows.length === t.n_rows && t.n_rows > 1), 'a filter that passes every row');
    assert.ok(tables.some((t) => t.n_rows === 1), 'a one-row table');
    assert.ok(tables.some((t) => t.n_rows === 0), 'a table with no row');
});

test('the edges the rules are about are reached', { skip: eng ? false : 'no vendored SearchBuilder' }, () => {
    const by = Object.fromEntries(computeTables(eng).map((t) => [t.name, t.rows]));
    assert.deepEqual(by['a null cell passes "< 1" on a number column'], [0, 2, 5, 8], 'a null cell reads as 0 in a number condition');
    assert.ok(by['AND of two'].length > 0 && by['OR of two'].length > by['AND of two'].length, 'AND narrows and OR widens');
    assert.equal(by['no criteria'].length, 10);
    assert.deepEqual(by['a nested group of an unknown logic passes every row'], [3, 4, 7, 9], 'an unknown logic is true: the other criterion decides');
    assert.ok(by['a boolean column saved the old way (num, "true") is Yes'].length > 0, 'the old boolean condition is translated');
    assert.deepEqual(by['an unfilled criterion is skipped under OR, the filled one decides'], by['an unfilled criterion (empty value) is skipped under AND'], 'an unfilled criterion is out of both logics');
    assert.equal(by['every criterion unfilled under OR: all rows'].length, 10);
    assert.deepEqual(by['a criterion on a column the table lacks is skipped'], [0, 4], 'the missing column is skipped, the other decides');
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
});
