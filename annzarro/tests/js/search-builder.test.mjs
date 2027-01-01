/**
 * Table filters restore with their logic, and boolean columns filter.
 *
 * Both gave silently wrong results (Fig 4/5 walkthrough):
 *  - var kompot_de_Young_to_Old_is_de "Equals Yes" kept 0 rows: the saved
 *    condition was {type: 'num', value: ['true']} against raw booleans.
 *  - a saved top-level OR came back as AND (only `criteria` was restored).
 *
 * Run:  node --test annzarro/tests/js/search-builder.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { medianCpuMs } from './helpers/cpu-time.mjs';

const { isBooleanColumn, renderBoolean, searchBuilderPreDefined } =
    await import('../../../static/js/utils/search-builder.js');

test('boolean columns are recognised, mixed ones are not', () => {
    assert.equal(isBooleanColumn([true, false, null, true]), true);
    assert.equal(isBooleanColumn([null, undefined]), false);
    assert.equal(isBooleanColumn([true, 1]), false);
    assert.equal(isBooleanColumn(['Yes', 'No']), false);
});

test('booleans read Yes/No to filtering and type detection, 1/0 to sorting', () => {
    for (const type of ['display', 'filter', 'type', undefined]) {
        assert.equal(renderBoolean(true, type), 'Yes');
        assert.equal(renderBoolean(false, type), 'No');
    }
    assert.equal(renderBoolean(true, 'sort'), 1);
    assert.equal(renderBoolean(false, 'sort'), 0);
    assert.match(renderBoolean(null, 'display'), />no value</);
    assert.equal(renderBoolean(null, 'filter'), '');
});

test('the top-level logic is restored', () => {
    const saved = { logic: 'OR', criteria: [{ condition: '=', data: 'a', origData: 'obs_a_main', type: 'string', value: ['x'] }] };
    assert.equal(searchBuilderPreDefined(saved).logic, 'OR');
    assert.equal(searchBuilderPreDefined({ criteria: [] }).logic, 'AND');
    assert.deepEqual(searchBuilderPreDefined(undefined), { criteria: [], logic: 'AND' });
});

test('a boolean condition saved as num "true" becomes string "Yes", also nested', () => {
    const key = 'var_kompot_de_Young_to_Old_is_de_main';
    const saved = {
        logic: 'AND',
        criteria: [
            { condition: '=', data: 'kompot_de_Young_to_Old_is_de', origData: key, type: 'num', value: ['true'] },
            { logic: 'OR', criteria: [
                { condition: '!=', data: 'kompot_de_Young_to_Old_is_de', origData: key, type: 'num', value: ['false'] },
                { condition: '>', data: 'means', origData: 'var_means_main', type: 'num', value: ['2'] }
            ] }
        ]
    };
    const pre = searchBuilderPreDefined(saved, new Set([key]));
    assert.deepEqual(pre.criteria[0], { condition: '=', data: 'kompot_de_Young_to_Old_is_de', origData: key, type: 'string', value: ['Yes'] });
    assert.equal(pre.criteria[1].logic, 'OR');
    assert.deepEqual(pre.criteria[1].criteria[0].value, ['No']);
    assert.deepEqual(pre.criteria[1].criteria[1], saved.criteria[1].criteria[1], 'a numeric column is untouched');
    assert.equal(saved.criteria[0].value[0], 'true', 'the saved config itself is not mutated');
});

// --- columns with too many values to list -----------------------------------

test('a column with more distinct values than the list limit is filtered by typing', async () => {
    const { moreDistinctThan, textOnlyConditions, TEXT_ONLY_TYPE } = await import('../../../static/js/utils/search-builder.js');
    assert.equal(TEXT_ONLY_TYPE, 'az-text');
    assert.equal(moreDistinctThan(['a', 'b', 'a'], 2), false);
    assert.equal(moreDistinctThan(['a', 'b', 'c'], 2), true);
    const ids = Array.from({ length: 1e6 }, (_, i) => `BC${i}`);
    const { ms, value: more } = medianCpuMs(() => moreDistinctThan(ids, 10000), 3);
    assert.equal(more, true);
    assert.ok(ms < 200, `stops counting at the limit: ${ms.toFixed(1)} ms of CPU (median of 3)`);
    const select = () => 'select', input = () => 'input';
    const Criteria = {
        initInput: input, inputValueInput: input, isInputValidInput: input,
        stringConditions: {
            '=': { conditionName: 'Equals', init: select, inputValue: select, isInputValid: select, search: (t, v) => t === v[0] },
            '!=': { conditionName: 'Not', init: select, inputValue: select, isInputValid: select, search: (t, v) => t !== v[0] },
            contains: { conditionName: 'Contains', init: input }
        }
    };
    const c = textOnlyConditions(Criteria);
    assert.equal(c['='].init, input);
    assert.equal(c['!='].isInputValid, input);
    assert.equal(c['='].search('x', ['x']), true);
    assert.equal(c.contains, Criteria.stringConditions.contains);
    assert.equal(Criteria.stringConditions['='].init, select, 'the shared string conditions are not changed');
});

test('a filter saved by an older release finds the one name it can stand for, and is itself not changed', async () => {
    const { savedAsWritten } = await import('../../../static/js/utils/saved-names.js');
    const names = ['T <new>', 'x &amp; y', 'x <b> &amp; y', 'B', 'A <1>', 'A <2>'];
    const now = (value, of = names, condition = '=') => savedAsWritten({ logic: 'AND', criteria: [{ criteria: [{ condition, value: [value] }] }] }, () => of && { names: of, marked: of, known: 'all' }).criteria[0].criteria[0].value;
    for (const condition of ['=', '!=']) {
        assert.deepEqual(now('T ', names, condition), ['T <new>']);
        assert.deepEqual(now('x & y', names, condition), ['x &amp; y']);
        assert.deepEqual(now('x <b> & y', names, condition), ['x <b> &amp; y'], 'a grouping kept what is between < and >');
    }
    assert.deepEqual(now('x & y', [...names, 'x & y']), ['x & y'], 'one of the names is that name');
    assert.deepEqual(now('A '), ['choose again\u2063'], 'two names fit: not guessed');
    assert.deepEqual(now('gone'), ['gone']);
    assert.deepEqual(now('T ', null), ['T '], 'the names are not known yet');
    assert.deepEqual(now('T ', names, 'contains'), ['T '], 'typed text is what was typed');
    const saved = Object.freeze({ condition: '=', value: Object.freeze(['T ']) });
    assert.deepEqual(savedAsWritten(saved, () => ({ names, marked: names, known: 'all' })).value, ['T <new>']);
    assert.deepEqual(saved.value, ['T ']);
    // where the names are read: the column's own, by its key or its title, as its list has them
    const { namesIn } = await import('../../../static/js/utils/saved-names.js');
    const of = namesIn([{ data: 'k', searchBuilderTitle: 'Type', names: () => ['a\nb', 'c'] }, { data: 'typed', names: () => Array.from({ length: 10001 }, (_, i) => `c${i}`) }, { data: 'n' }, { data: 'late', names: () => null }]);
    for (const none of [undefined, null, {}]) assert.deepEqual(savedAsWritten(none, of), none, 'no filter was saved: none is made');
    assert.deepEqual([of({ origData: 'k' }).names, of({ data: 'Type' }).names, of({ origData: 'typed' }).typed], [['a b', 'c'], ['a b', 'c'], true]);
    assert.deepEqual(['n', 'late', 'gone'].map((origData) => of({ origData, data: origData }) ?? null), [null, null, null]);
});

test('Equals lists each value once, in one pass over the rows, sorted and preselected as SearchBuilder does', async () => {
    const { fastSelectInit, fastSelectConditions } = await import('../../../static/js/utils/search-builder.js');
    // a jQuery of the calls fastSelectInit makes
    const $ = (tag, attrs = {}) => {
        const el = { tag, attrs, classes: new Set(), children: [], props: {}, store: {} };
        Object.assign(el, {
            addClass(c) { el.classes.add(c); return el; }, removeClass(c) { el.classes.delete(c); return el; },
            append(c) { el.children.push(...(Array.isArray(c) ? c : [c])); return el; }, on() { return el; },
            data(k, v) { el.store[k] = v; return el; }, text(t) { el.text = t; return el; },
            prop(k, v) { el.props[k] = v; return el; }, removeProp(k) { delete el.props[k]; return el; }
        });
        return el;
    };
    const Criteria = { classes: { value: 'v', dropDown: 'd', italic: 'i', select: 's', greyscale: 'g' },
        stringConditions: { '=': { init: null }, '!=': { init: null }, contains: {} }, numConditions: { '=': {}, '!=': {} } };
    const rows = ['b', 'a', 'c', 'a', 'b', null, 'c', 'a'];
    let reads = 0;
    const that = (type, rowsIn) => ({
        dom: { data: { children: () => ({ val: () => 0 }) }, valueTitle: $('<option>') },
        c: { orthogonal: { search: 'filter', display: 'display' }, greyscale: false },
        classes: { option: 'o', notItalic: 'n' },
        s: { type, dt: { rows: () => ({ indexes: () => ({ toArray: () => rowsIn.map((_, i) => i) }) }),
            settings: () => [{ oApi: { _fnGetCellData: (_s, row) => { reads++; return rowsIn[row]; } } }] } }
    });
    const init = fastSelectInit(Criteria, $);
    const select = init(that('string', rows), () => {}, ['b']);
    const options = select.children.slice(1);
    assert.deepEqual(options.map(o => o.attrs.value), ['', 'a', 'b', 'c']);    // '' sorts first; a missing value is '', as null threw when it was picked
    assert.equal(options.find(o => o.attrs.value === 'b').props.selected, true);
    assert.ok(!select.classes.has('i'), 'a preselected value is not shown in italics');
    assert.ok(reads <= rows.length + 4, `one pass: ${reads} reads`);             // + a display read per value
    // a saved value that no row has now (another subset's, or one on its way) stays what it is, listed as written beside the names there are
    for (const name of ['x & y', 'x &amp; y', 'T <new>']) {
        const saved = [name], there = name === 'x & y' ? 'x &amp; y' : 'x & y';
        const chosen = init(that('string', [there, 'b']), () => {}, saved).children.slice(1).filter(o => o.props.selected);
        assert.deepEqual([chosen.map(o => o.attrs.value), chosen.map(o => o.text), saved], [[name], [name], [name]]);
    }
    const nums = init(that('num', [10, 9, 100, 9]), () => {}).children.slice(1).map(o => o.attrs.value);
    assert.deepEqual(nums, [9, 10, 100]);
    const conds = fastSelectConditions(Criteria, $);
    assert.equal(conds.string['='].init, conds.string['!='].init);
    assert.ok(conds.string.contains && conds.num['='].init);
});

test('a numeric column with too many values to list keeps the number conditions (v0.4.1)', async () => {
    const { manyValuesType, isNumericColumn, textOnlyNumConditions, TEXT_ONLY_TYPE, TEXT_ONLY_NUM_TYPE } =
        await import('../../../static/js/utils/search-builder.js');
    // a focused-cell layer row of the bm_aging gene table: 16,285 floats
    const floats = Array.from({ length: 16285 }, (_, i) => i / 7);
    assert.equal(manyValuesType(floats, 10000), TEXT_ONLY_NUM_TYPE);
    assert.equal(manyValuesType([...floats.slice(0, 12000), null, null], 10000), TEXT_ONLY_NUM_TYPE,
        'missing values do not make a column text');
    assert.equal(manyValuesType(floats.map(String), 10000), TEXT_ONLY_TYPE);
    assert.equal(manyValuesType(floats.slice(0, 500), 10000), null, 'few values: detected type stands');
    assert.equal(isNumericColumn([null, undefined]), false);
    assert.equal(isNumericColumn([1, 'a']), false);
    const select = () => 'select', input = () => 'input';
    const Criteria = {
        initInput: input, inputValueInput: input, isInputValidInput: input,
        numConditions: {
            '=': { conditionName: 'Equals', init: select, inputValue: select, isInputValid: select, search: (t, v) => +t === +v[0] },
            '!=': { conditionName: 'Not', init: select, inputValue: select, isInputValid: select, search: (t, v) => +t !== +v[0] },
            '>': { conditionName: 'Greater Than', init: input, search: (t, v) => +t > +v[0] }
        }
    };
    const c = textOnlyNumConditions(Criteria);
    assert.equal(c['='].init, input);
    assert.equal(c['>'], Criteria.numConditions['>']);
    assert.equal(c['>'].search(0.6, ['0.5']), true);
    assert.equal(Criteria.numConditions['='].init, select, 'the shared number conditions are not changed');
});

// A condition as SearchBuilder makes it (Criteria, 1.4.2), on a table whose
// settings() is counted: every call built a DataTables API object.
function criterion({ type = 'num', condition = '=', value = ['11'], decimal = '', thousands = '', orthogonal } = {}) {
    const calls = { settings: 0 };
    const settings = {
        oLanguage: { sDecimal: decimal, sThousands: thousands },
        oApi: { _fnGetCellData: (s, row, col, kind) => `${kind}:${row}:${col}` }
    };
    const eq = (t, v) => t === v[0];
    return {
        calls,
        s: {
            condition, value, type, dataIdx: 1,
            conditions: { '=': { search: eq }, contains: { search: (t, v) => t.includes(v[0]) } },
            dt: { settings: () => { calls.settings++; return [settings]; } }
        },
        c: { orthogonal: orthogonal || { display: 'display', search: 'filter' } }
    };
}

test('a filter reads the table settings once, not twice per row (484,125-row landing stall)', async () => {
    const { criteriaSearch } = await import('../../../static/js/utils/search-builder.js');
    const c = criterion();
    let kept = 0;
    for (let i = 0; i < 10000; i++) if (criteriaSearch(c, [`c${i}`, String(i % 20)], i)) kept++;
    assert.equal(kept, 500);
    assert.equal(c.calls.settings, 1);
});

test('a filter tests the value SearchBuilder tests', async () => {
    const { criteriaSearch, installCriteriaSearch } = await import('../../../static/js/utils/search-builder.js');
    assert.equal(criteriaSearch(criterion({ condition: 'between' }), ['a', '11'], 0), undefined, 'not complete');
    assert.equal(criteriaSearch(criterion({ decimal: ',', value: ['1.5'] }), ['a', '1,5'], 0), true, 'decimal mark');
    assert.equal(criteriaSearch(criterion({ thousands: '.', decimal: ',', value: ['1,000.5'] }), ['a', '1.000,5'], 0), true,
        'thousands and decimal marks');
    assert.equal(criteriaSearch(criterion({ type: 'html', value: ['bold'] }), ['a', '<b>bold</b>'], 0), false, 'a name is compared as written');
    assert.equal(criteriaSearch(criterion({ type: 'html', value: ['<b>bold</b>'] }), ['a', '<b>bold</b>'], 0), true);
    assert.equal(criteriaSearch(criterion({ type: 'string', value: ['a b'] }), ['a', 'a\nb'], 0), true, 'line breaks');
    assert.equal(criteriaSearch(criterion({ type: 'string', value: [''] }), ['a', null], 0), true, 'null tests as empty');
    const sorted = criterion({ type: 'array', condition: '=', value: [undefined] });
    sorted.s.conditions['='].search = (t) => t.join() === 'a,b';
    assert.equal(criteriaSearch(sorted, ['x', ['b', 'a']], 0), true, 'arrays sorted');
    assert.equal(criteriaSearch(criterion({ type: 'string', value: ['sort:3:1'], orthogonal: 'sort' }), ['a', 'z'], 3), true,
        'another orthogonal data kind is read from the table');
    function Criteria() {}
    Criteria.prototype.search = () => 'theirs';
    installCriteriaSearch(Criteria);
    const once = Criteria.prototype.search;
    installCriteriaSearch(Criteria);
    assert.equal(Criteria.prototype.search, once, 'put in place once');
    assert.equal(once.call(criterion(), ['a', '11'], 0), true);
});

// SearchBuilder's own number comparisons (1.4.2), as the vendored file has them: an empty cell is +'' = 0
const NUM = {
    '=': (t, i) => +t === +i[0], '!=': (t, i) => +t !== +i[0], '<': (t, i) => +t < +i[0], '<=': (t, i) => +t <= +i[0],
    '>=': (t, i) => +t >= +i[0], '>': (t, i) => +t > +i[0],
    between: (t, i) => (+i[0] < +i[1] ? +i[0] <= +t && +t <= +i[1] : +i[1] <= +t && +t <= +i[0]),
    '!between': (t, i) => !(+i[0] < +i[1] ? +i[0] <= +t && +t <= +i[1] : +i[1] <= +t && +t <= +i[0]),
    null: (t) => t === null || t === undefined || t.length === 0, '!null': (t) => !(t === null || t === undefined || t.length === 0)
};
const numFmt = (t) => +t.replace(/(?!^-)[^0-9.]/g, '');
const NUM_FMT = { '<': (t, i) => numFmt(t) < numFmt(i[0]), '!=': (t, i) => numFmt(t) !== numFmt(i[0]) };

/** The cells one condition keeps, as the table asks (criteriaSearch). */
async function keeps(cells, condition, value, type = 'num', tests = NUM) {
    const { criteriaSearch } = await import('../../../static/js/utils/search-builder.js');
    const c = criterion({ type, condition, value });
    c.s.conditions = Object.fromEntries(Object.entries(tests).map(([k, search]) => [k, { search }]));
    return cells.filter((cell, i) => criteriaSearch(c, ['name', cell], i));
}

test('a cell without a value in a number column passes no comparison but Not, and Empty finds it; a dash there is a name', async () => {
    const cells = ['', '0', '3', '7', '-2', null, '-'];
    for (const type of ['num', 'az-num', 'html-num']) {
        assert.deepEqual(await keeps(cells, '<', ['5'], type), ['0', '3', '-2'], `less than 5 (${type})`);
        assert.deepEqual(await keeps(cells, '=', ['0'], type), ['0'], `equals 0 (${type})`);
    }
    assert.deepEqual(await keeps(cells, '<=', ['0']), ['0', '-2']);
    assert.deepEqual(await keeps(cells, '>=', ['0']), ['0', '3', '7']);
    assert.deepEqual(await keeps(cells, '>', ['-1']), ['0', '3', '7']);
    assert.deepEqual(await keeps(cells, 'between', ['-1', '5']), ['0', '3']);
    for (const type of ['num', 'az-num', 'html-num']) assert.deepEqual(await keeps(cells, '!=', ['3'], type), ['', '0', '7', '-2', null, '-'], `Not (${type})`);
    assert.deepEqual([await keeps(cells, '=', ['-']), await keeps(cells, '!=', ['-'])], [['-'], ['', '0', '3', '7', '-2', null]], 'the name itself');
    assert.deepEqual(await keeps(cells, '!between', ['1', '5']), ['0', '7', '-2'], 'Not Between');
    assert.deepEqual(await keeps(cells, 'null', []), ['', null]);
    assert.deepEqual(await keeps(cells, '!null', []), ['0', '3', '7', '-2', '-']);
    assert.deepEqual(await keeps(['$1', '', '$9'], '<', ['5'], 'num-fmt', NUM_FMT), ['$1'], 'amounts with a sign');
    assert.deepEqual(await keeps(['$1', '', '$9'], '!=', ['1'], 'num-fmt', NUM_FMT), ['', '$9']);
});

test('a text column keeps its rule: an empty cell is empty text, so Not keeps it', async () => {
    const text = { '=': (t, i) => t === i[0], '!=': (t, i) => t !== i[0], '!contains': (t, i) => !t.includes(i[0]) };
    assert.deepEqual(await keeps(['', 'a', 'b'], '!=', ['a'], 'string', text), ['', 'b']);
    assert.deepEqual(await keeps(['', 'a', 'b'], '!contains', ['a'], 'string', text), ['', 'b']);
});

test('a mark such as "<LOD>" among numbers equals itself, is not empty, and is neither smaller nor greater', async () => {
    const { criteriaSearch } = await import('../../../static/js/utils/search-builder.js');
    const cells = ['5', '7', '12', '<LOD>', '<LOQ1>', ''];
    const number = { '=': (v, c) => +v === +c[0], '!=': (v, c) => +v !== +c[0], '<': (v, c) => +v < +c[0], '>': (v, c) => +v > +c[0], null: (v) => v.length === 0, '!null': (v) => v.length > 0 };
    const conditions = Object.fromEntries(Object.entries(number).map(([k, search]) => [k, { search }]));
    const found = (condition, ...value) => cells.filter((cell) => criteriaSearch({ c: { orthogonal: { search: 'filter' } },
        s: { type: 'html-num', condition, conditions, value, dataIdx: 0, dt: { settings: () => [{ oLanguage: { sDecimal: '', sThousands: '' } }] } } }, [cell], 0));
    assert.deepEqual(found('=', '<LOD>'), ['<LOD>']);
    assert.deepEqual(found('!=', '<LOD>'), ['5', '7', '12', '<LOQ1>', '']);
    assert.deepEqual(found('=', '5'), ['5']);
    assert.deepEqual(found('!=', '5'), ['7', '12', '<LOD>', '<LOQ1>', '']);
    assert.deepEqual([found('<', '7'), found('>', '5')], [['5'], ['7', '12']]);
    assert.deepEqual([found('null'), found('!null').length], [[''], 5]);
});

test('two conditions on one column that is still being read keep each its own form', async () => {
    const { heldAsSaved } = await import('../../../static/js/panels/table-utilities/table-definitions.js');
    const node = (condition, value) => ({ condition, data: 'kind', origData: 'k', type: 'html', value });
    const saved = { logic: 'OR', criteria: [node('=', ['']), node('null', [])] };
    const details = { logic: 'OR', criteria: [node('null', []), node('null', [])] };
    assert.deepEqual(heldAsSaved(details, new Map([['k', 'html']]), saved), saved);
});

test('an Equals or a Not with a blank box has no value, in a group too; what else is blank stays', async () => {
    const { blankAsNone } = await import('../../../static/js/utils/search-builder.js');
    const value = (condition, type, held) => blankAsNone({ logic: 'AND', criteria: [{ logic: 'OR', criteria: [{ condition, type, value: held }] }] }).criteria[0].criteria[0].value;
    for (const condition of ['=', '!=']) {
        for (const type of ['az-text', 'az-num', 'date']) assert.deepEqual([value(condition, type, ['']), value(condition, type, ['B'])], [[], ['B']]);
        assert.deepEqual(value(condition, 'string', ['']), [''], 'the N/A picked in a list');
    }
    assert.deepEqual([value('null', 'az-text', []), value('>', 'az-num', ['']), value('between', 'date', ['', '2024-01-10'])], [[], [''], ['', '2024-01-10']]);
    assert.equal(blankAsNone(undefined), undefined);
});

test('Equals and Not in a column of names compare the names, whatever type the condition has; a column not read passes no row', async () => {
    const { criteriaSearch } = await import('../../../static/js/utils/search-builder.js');
    const names = ['1', '01', '1.1', '1.10', '1e1', '10', '1.1 ', '10%', '-', 'two\nlines', ''];
    const conditions = { '=': { search: (a, b) => +a === +b[0] }, '!=': { search: (a, b) => +a !== +b[0] }, '<': { search: (a, b) => +a < +b[0] } };
    const kept = (condition, value, type, nameAt) => names.filter((name, i) => criteriaSearch({ c: { orthogonal: { search: 'filter' } },
        s: { type, condition, conditions, value: [value], dataIdx: 0, dt: { settings: () => [{ oLanguage: { sDecimal: '', sThousands: '' }, aoColumns: [{ nameAt }] }] } } }, [name], i));
    for (const type of ['num', 'num-fmt', 'html-num', 'az-num', 'az-text', 'string']) {
        for (const name of names) {
            const asked = name.replace('\n', ' ');
            assert.deepEqual(kept('=', asked, type, (i) => names[i]), [name], `${type}: ${asked}`);
            assert.deepEqual(kept('!=', asked, type, (i) => names[i]), names.filter((n) => n !== name), `${type}: not ${asked}`);
        }
        assert.deepEqual(kept('=', '3.0', type, (i) => names[i]), [], type);
        assert.deepEqual([kept('=', '1', type, () => undefined), kept('!=', '1', type, () => undefined)], [[], []], `${type}: not read`);
    }
    assert.deepEqual(kept('=', '1.1', 'num', () => null), ['1.1', '1.10', '1.1 '], 'a column of numbers: by the number');
    assert.deepEqual(kept('<', '1.1', 'num', (i) => names[i]), ['1', '01'], 'the order goes by the number');
});

test('a column that is not read lets no row through, whatever is asked of it', async () => {
    const { criteriaSearch } = await import('../../../static/js/utils/search-builder.js');
    const conditions = Object.fromEntries(['=', '!=', '<', '>', 'between', '!between', 'contains', '!contains', '!starts', '!ends', 'null', '!null'].map((c) => [c, { search: () => true }]));
    const passes = (condition, type, nameAt) => criteriaSearch({ c: { orthogonal: { search: 'filter' } },
        s: { type, condition, conditions, value: ['2024-02-10', '2024-02-11'], dataIdx: 0, dt: { settings: () => [{ oLanguage: { sDecimal: '', sThousands: '' }, aoColumns: [{ nameAt }] }] } } }, [''], 0);
    for (const type of ['num', 'az-num', 'date', 'string', 'az-text']) {
        for (const condition of Object.keys(conditions)) assert.equal(passes(condition, type, () => undefined), false, `${condition} (${type})`);
        assert.equal(passes('!=', type, () => null), true, `read, and this cell has no value (${type})`);
    }
});

test('names such as 10.1.1 are no days: the filter has them as names; a day has a year of four digits', async () => {
    const { impossibleDayType } = await import('../../../static/js/utils/search-builder.js');
    for (const names of [['10.1.1', '10.1.2', '11.2.1'], ['2024-01-02', '10.1.1'], ['24-02-10', null, ''], ['10-1-1']]) assert.equal(impossibleDayType(names), 'string', names.join());
    for (const days of [['2024-01-02', '2024/1/3'], ['2024-01-02T08:00'], ['1.1', '1.10'], ['T', '10.1.1'], ['10.1.1', 'T <new>'], ['10.1.1', '<LOD>'], ['10.1.1', '10.1.1x'], []]) assert.equal(impossibleDayType(days), null, days.join());
    assert.equal(impossibleDayType(['2024-02-29', '2024-02-30']), 'date');
});

test('a condition without a value is no question for a name: a cluster called null is not found by it', async () => {
    const { criteriaSearch } = await import('../../../static/js/utils/search-builder.js');
    const asked = (value, condition) => {
        const settings = { oLanguage: { sDecimal: '', sThousands: '' }, aoColumns: [{ nameAt: () => 'null' }] };
        const s = { dt: { settings: () => [settings] }, dataIdx: 0, type: 'string', condition, conditions: { '=': { search: () => 'own' }, '!=': { search: () => 'own' } }, value };
        return criteriaSearch({ s, c: { orthogonal: { search: 'filter' } } }, ['null'], 0);
    };
    for (const condition of ['=', '!=']) {
        for (const none of [[null], [undefined], [], undefined]) assert.equal(asked(none, condition), 'own');
        assert.equal(asked(['null'], condition), condition === '=');
    }
});
