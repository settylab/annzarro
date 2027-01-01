/**
 * What a table's saved condition means where its value is a name (static/js/utils/saved-names.js): the one name, none, or it cannot be told.
 *
 * Run:  node --test annzarro/tests/js/saved-names.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { asSaved, judged, namesIn, refusedIn, savedAsWritten, standsAsWritten, isUntold } = await import('../../../static/js/utils/saved-names.js');
const { criteriaSearch } = await import('../../../static/js/utils/search-builder.js');
const { filterSummary, refusal } = await import('../../../static/js/panels/table-utilities/table-filter-words.js');
const { searchBuilderToWhere } = await import('../../../static/js/utils/subset.js');

const of = (names, known = 'all', typed = false) => () => names && ({ names, marked: names.filter((name) => /[&<]/.test(name)), known, typed });
const c = (condition, value, more = {}) => ({ data: 'kind', origData: 'obs_kind_main', type: 'html', condition, value, ...more });
const all = (...criteria) => ({ logic: 'AND', criteria });
const EMPTY = [c('=', ['']), c('!=', ['']), c('null', []), c('!null', [])];

test('"Empty" is refused where a name was kept as nothing, taken for the one name where every cell has a value', () => {
    for (const node of EMPTY) {
        const is = (...a) => judged(node, of(...a));
        assert.deepEqual(is(['<low>', 'B', '']), { refused: true });
        assert.deepEqual(is(['<low>', '<high>', 'B']), { refused: true });
        assert.deepEqual(is(['<low>', 'B']), { name: '<low>' });
        assert.deepEqual(is(['<low>', 'B'], 'names'), { refused: true }, 'with a part of the cells shown, a cell without a value may be among the others');
        assert.deepEqual(is(['<low>', 'B'], ''), { refused: true });
        assert.deepEqual(is(['<low>', 'B'], 'all', true), { refused: true }, 'too many names for a list');
        for (const names of [['B', ''], ['T <new>', 'x & y', ''], null]) assert.equal(is(names), null);
        assert.equal(judged({ ...node, chosen: true }, of(['<low>', ''])), null, 'chosen in the page');
        assert.equal(judged({ ...node, origData: 'cell-group_A_main' }, of(['<low>', ''])), null, 'a grouping kept its names whole');
    }
});

test('a value is one of the names, the one it was kept for, none of them, or cannot be told', () => {
    const names = ['T <a>', 'T <b>', 'x &amp; y', 'B'];
    assert.equal(judged(c('=', ['B']), of(names)), null);
    assert.deepEqual(judged(c('!=', ['T ']), of(names)), { refused: true });
    assert.deepEqual(judged(c('=', ['x & y']), of(names)), { name: 'x &amp; y' });
    assert.deepEqual(judged(c('=', ['x & y']), of(names, 'names')), { name: 'x &amp; y' });
    assert.deepEqual(judged(c('=', ['x & y']), of(names, '')), { refused: true }, 'the other name may be among the cells not shown');
    assert.equal(judged(c('=', ['x & y']), of([...names, 'x & y'])), null, 'as written');
    assert.deepEqual(judged(c('=', ['gone']), of(names)), { none: 'gone' });
    assert.equal(judged(c('=', ['T ']), of(names, 'all', true)), null, 'typed text is what was typed');
    assert.equal(judged(c('contains', ['T ']), of(names)), null);
    // for the cell subset: the name that is meant, and a refused one as it is saved
    assert.deepEqual(savedAsWritten(all(c('=', ['T ']), c('null', [])), of(['T <new>', '<low>']), true).criteria.map((n) => [n.condition, ...n.value]), [['=', 'T <new>'], ['=', '<low>']]);
    assert.deepEqual(savedAsWritten(all(...EMPTY), of(['<low>', '']), true), all(...EMPTY));
});

test('a refused condition is saved as it came, one chosen in the page is marked, one still waiting for its names is neither', () => {
    const names = of(['<low>', 'B', '']);
    for (const node of EMPTY) {
        const saved = all(node), built = savedAsWritten(saved, names);
        assert.deepEqual(built.criteria[0].value, ['choose again\u2063']);
        assert.deepEqual(asSaved(built, saved, built), saved);
        const now = c(node.condition === '=' || node.condition === 'null' ? 'null' : '!null', []);
        assert.deepEqual(asSaved(all(now), saved, built).criteria[0], { ...now, chosen: true });
        const waiting = savedAsWritten(saved, of(null));
        assert.deepEqual(asSaved(all(now), saved, waiting).criteria[0], now);
        const marked = all({ ...now, chosen: true });
        assert.deepEqual(asSaved(all(now), marked, savedAsWritten(marked, names)), marked);
    }
    const chosen = asSaved(all(c('=', [''])), undefined, undefined).criteria[0];
    assert.equal(chosen.chosen, true, 'also while the values are on their way');
    assert.equal(judged(chosen, names), null);
});

test('the reason is one sentence, in the line, for the table and for the subset', () => {
    const names = of(['<low>', 'T <a>', 'T <b>', '']);
    const tell = '(cannot be told: choose the condition again)';
    assert.equal(filterSummary(all(c('null', [])), [], names).text, `kind is empty ${tell}`);
    assert.equal(filterSummary(all(c('!=', [''])), [], names).text, `kind is not empty ${tell}`);
    assert.equal(filterSummary(all(c('=', ['T '])), [], names).text, `kind = T  ${tell}`);
    assert.equal(filterSummary(all(c('=', ['gone'])), [], names).text, 'kind = gone (no row has "gone")');
    assert.equal(refusal(c('null', [])), 'It cannot be told which cells "kind is empty" means: choose the condition again.');
    const config = all(c('=', ['B'], { origData: 'obs_other_main' }), { logic: 'OR', criteria: [c('!null', [])] });
    assert.equal(refusedIn(config, names).condition, '!null');
    const { where, unsupported } = searchBuilderToWhere(all(c('null', [])), [{ type: 'obs', key: 'kind' }], () => 'obs_kind_main', undefined, undefined, undefined, () => 'why');
    assert.deepEqual([where, unsupported], [[], ['why']]);
});

test('the names of a column are made once for the names it gives, and a renamed group is read anew', () => {
    let made = 0;
    const name = (text) => ({ toString() { made += 1; return text; } });
    let given = [name('A'), name('T <new>')];
    const names = namesIn([{ data: 'obs_kind_main', names: () => given }]);
    for (let i = 0; i < 3; i++) assert.deepEqual(judged(c('=', ['T ']), names), { name: 'T <new>' });
    assert.equal(made, 2);
    given = ['A', 'B'];
    assert.deepEqual(judged(c('=', ['T ']), names), { none: 'T ' });
});

test('a name that reads as the list\'s entry for a refused "Empty" is a name', () => {
    const saved = all(c('null', []));
    const built = savedAsWritten(saved, of(['<low>', '', 'choose again']));
    assert.equal(built.criteria[0].value[0].replace('\u2063', ''), 'choose again');
    assert.deepEqual(asSaved(all(c('=', ['choose again'])), saved, built), all(c('=', ['choose again'])));
    assert.deepEqual(asSaved(built, saved, built).criteria[0].condition, 'null');
});

test('a condition its column does not have is refused by the column\'s kind, and saved as it came', () => {
    const of = (is) => (node, kindOnly) => (kindOnly ? is : null);
    const asked = (condition, is, value = ['1', '2']) => judged(c(condition, value), of(is));
    for (const condition of ['contains', '!contains', 'starts', '!starts', 'ends', '!ends']) {
        assert.deepEqual(asked(condition, 'numbers'), { refused: true, of: 'numbers' });
        assert.deepEqual(asked(condition, 'days'), { refused: true, of: 'days' });
        assert.equal(asked(condition, 'words'), null);
    }
    for (const condition of ['<', '<=', '>', '>=', 'between', '!between']) {
        assert.deepEqual(asked(condition, 'words'), { refused: true, of: 'words' });
        assert.equal(asked(condition, 'numbers'), null);
        assert.equal(asked(condition, null), null, 'not known: nothing is refused');
    }
    assert.deepEqual([asked('<', 'days'), asked('between', 'days'), asked('<=', 'days')], [null, null, { refused: true, of: 'days' }]);
    for (const is of ['numbers', 'words', 'days']) for (const condition of ['=', '!=', 'null', '!null']) assert.equal(asked(condition, is), null);
    // without its value it is only begun: nothing to refuse
    for (const value of [[], ['']]) for (const [condition, is] of [['<', 'words'], ['between', 'words'], ['starts', 'numbers'], ['!contains', 'days']]) assert.equal(asked(condition, is, value), null);
    for (const value of [['1'], ['1', ''], ['', '1'], ['1', null]]) for (const condition of ['between', '!between']) assert.equal(asked(condition, 'words', value), null);

    const saved = all(c('contains', ['T'], { type: 'string' }), c('starts', ['x'], { type: 'string' }), c('<', ['3'], { type: 'num' }));
    const built = savedAsWritten(saved, of('numbers'));
    assert.deepEqual(built.criteria.map((n) => [n.condition, n.value[0]]), [['=', 'choose again\u2063'], ['=', 'choose again\u2063 (2)'], ['<', '3']]);
    assert.deepEqual(asSaved(built, saved, built), saved, 'two on one column, each its own');
    const own = all(c('=', ['choose again']));
    assert.deepEqual(asSaved(own, own, own), own, 'a value of the user\'s own');
    const refused = refusedIn(saved, of('numbers'));
    assert.equal(refusal(refused), '"kind contains T" cannot be used on a column of numbers: choose the condition again.');
    assert.equal(filterSummary(all(saved.criteria[0]), [], of('numbers')).text, 'kind contains T (cannot be used on a column of numbers: choose the condition again)');
    assert.equal(refusal(refusedIn(all(c('<', ['10'])), of('words'))), '"kind < 10" cannot be used on a column of words: choose the condition again.');
});

test('while a column is on its way the filter keeps the conditions that the type it is held as does not have', () => {
    const saved = all(c('=', ['B'], { type: 'string' }), c('<', ['10'], { type: 'num' }));
    const columns = [{ data: 'obs_kind_main', searchBuilderTitle: 'kind', heldKind: 'words' }];
    const built = savedAsWritten(saved, namesIn(columns, true));
    assert.deepEqual(built.criteria.map((n) => [n.condition, n.value[0]]), [['=', 'B'], ['=', 'choose again\u2063']]);
    assert.deepEqual(asSaved(built, saved, built), saved);
    assert.equal(refusedIn(saved, namesIn(columns)), null, 'nothing is said of it before its values are there');
});

test('of several refused conditions on one column each is saved as it came, also where another is taken away', () => {
    const [T, x, end, three] = [c('contains', ['T']), c('starts', ['x']), c('ends', ['y']), c('<', ['3'])];
    const numbers = (node, kindOnly) => (kindOnly ? 'numbers' : null);
    const one = savedAsWritten(all(three, T), numbers);
    assert.equal(one.criteria[1].value[0], 'choose again\u2063', 'one alone has no number');
    const saved = { logic: 'AND', criteria: [T, three, { logic: 'OR', criteria: [x, end] }, { ...x, origData: 'obs_other_main' }] };
    const built = savedAsWritten(saved, numbers), [t, , { criteria: [bx, bend] }, other] = built.criteria;
    assert.deepEqual([t, bx, bend, other].map((n) => n.value[0]), ['choose again\u2063', 'choose again\u2063 (2)', 'choose again\u2063 (3)', 'choose again\u2063']);
    const chosen = c('=', ['4']);
    const kept = (...nodes) => asSaved(all(...nodes), saved, built).criteria;
    assert.deepEqual(kept(t, bx, bend), [T, x, end]);
    assert.deepEqual(kept(bx, bend), [x, end], 'the first taken away');
    assert.deepEqual(kept(t, bend), [T, end], 'the second');
    assert.deepEqual(kept(bend), [end]);
    assert.deepEqual(kept(chosen, bx), [chosen, x], 'the first chosen anew');
    assert.deepEqual(kept(bend, t, bx), [end, T, x], 'in another order');
    assert.deepEqual(kept({ ...t, origData: 'obs_other_main', value: ['choose again\u2063 (3)'] }), [{ ...t, origData: 'obs_other_main', value: [] }], 'another column chosen for it');
    assert.deepEqual(asSaved(built, saved, built), saved);
    for (const words of ['choose again (2)', 'chooseagain (2)']) assert.deepEqual(asSaved(all(c('=', [words])), saved, one).criteria, [c('=', [words])], 'a value of the user\'s own');
});

test('a table stands with its filter only while each condition means what it was built with', () => {
    const numbers = (node, kindOnly) => (kindOnly ? 'numbers' : null), words = (node, kindOnly) => (kindOnly ? 'words' : null);
    const contains = all(c('contains', ['1'])), less = all(c('<', ['3'])), name = all(c('=', ['T ']));
    for (const [saved, then, now] of [[contains, numbers, words], [less, words, numbers], [EMPTY[0], of(['<low>', 'B'], ''), of(['<low>', 'B'])], [name, of(['T <new>'], ''), of(['T <new>'])]]) {
        const standing = savedAsWritten(saved, then), other = savedAsWritten(saved, now);
        assert.deepEqual([standsAsWritten(standing, saved, then), standsAsWritten(standing, saved, now)], [true, false]);
        assert.deepEqual([standsAsWritten(other, saved, now), standsAsWritten(other, saved, then)], [true, false]);
    }
    assert.equal(standsAsWritten(undefined, undefined, words), true, 'no filter');
    for (const [standing, saved] of [[c('null', []), c('=', [''])], [c('!null', []), c('!=', [''])], [c('<', ['5']), c('<', [5])], [c(undefined, []), c(undefined, undefined)]]) {
        assert.equal(standsAsWritten(all(standing), all(saved), of(null)), true, 'the same in another form');
    }
});

test('what stands in the table for a refused condition is passed by no cell, whatever was asked', () => {
    const numbers = (node, kindOnly) => (kindOnly ? 'numbers' : null);
    for (const node of EMPTY) assert.deepEqual([savedAsWritten(node, of(['<low>', '']))].map((n) => [n.condition, ...n.value]), [[/!/.test(node.condition) ? '!=' : '=', 'choose again\u2063']]);
    for (const [condition, sign] of [['contains', '='], ['!contains', '!='], ['!starts', '!='], ['!ends', '!=']]) assert.equal(savedAsWritten(c(condition, ['1']), numbers).condition, sign);
    const search = { '=': (a, [b]) => a === b, '!=': (a, [b]) => a !== b, contains: (a, [b]) => a.includes(b), '!contains': (a, [b]) => !a.includes(b), null: (a) => a === '', '<': (a, [b]) => a < b };
    const passes = (condition, value) => criteriaSearch({ c: { orthogonal: 'filter' }, s: { condition, value: [value], type: 'html', dataIdx: 0, conditions: { [condition]: { search: search[condition] } },
        dt: { settings: () => [{ oLanguage: { sDecimal: '', sThousands: '' }, oApi: { _fnGetCellData: () => 'B' } }] } } }, ['B'], 0);
    for (const condition of Object.keys(search)) for (const text of ['choose again\u2063', 'choose again\u2063 (2)']) assert.equal(passes(condition, text), false, condition);
    assert.deepEqual([passes('=', 'B'), passes('!=', 'B'), passes('!=', 'choose again')], [true, false, true]);
});

test('a condition that cannot be read is refused and stays as it came', () => {
    const none = () => null, all = (...criteria) => ({ logic: 'AND', criteria });
    const bad = [c('<', null), c('between', 'x'), c('>', 5), c('=', { a: 1 }), c('>', [null]), c('nearly', ['1'])];
    for (const node of bad) {
        assert.deepEqual(judged(node, none), { refused: true, unread: true }, JSON.stringify(node));
        assert.equal(refusal(refusedIn(all(node), none)), 'The condition on "kind" cannot be read: choose the condition again.');
        const built = savedAsWritten(all(node), none);
        assert.ok(isUntold(built.criteria[0].value[0]));
        assert.deepEqual(asSaved(built, all(node), built).criteria, [node], 'saved as it came');
    }
    const unfinished = c('>', []);
    delete unfinished.value;
    for (const node of [unfinished, c('=', [null]), c('null', null), c('!null', []), c(undefined, []), c('>=', ['1']), c('!between', ['1', '2'])]) assert.ok(!judged(node, none)?.unread, JSON.stringify(node));
});

test('an entry that is no condition, and one on a column the table does not have, hold the rows by the column of the names and are saved as they came', () => {
    const table = namesIn([{ data: '_index', title: 'Cell ID' }, { data: 'obs_depth_main', searchBuilderTitle: 'depth' }]);
    const good = { data: 'depth', origData: 'obs_depth_main', type: 'num', condition: '>', value: ['1'] };
    const gone = { data: 'age', origData: 'obs_age_main', type: 'num', condition: '!=', value: ['1'] };
    for (const [node, says] of [[null, 'A condition of the filter cannot be read'], [{ logic: 'OR' }, 'A condition of the filter cannot be read'],
        [gone, 'The condition on "age" cannot be applied, the table has no such column']]) {
        const saved = { logic: 'AND', criteria: [node, good, { logic: 'OR', criteria: [node, good] }] };
        assert.equal(refusal(refusedIn(saved, table)), `${says}: choose the condition again.`);
        const built = savedAsWritten(saved, table);
        const held = [built.criteria[0], built.criteria[2].criteria[0]];
        for (const at of held) assert.ok(at.origData === '_index' && at.data === 'Cell ID' && isUntold(at.value[0]) && !('logic' in at), JSON.stringify(at));
        assert.notEqual(held[0].value[0], held[1].value[0], 'each its own');
        assert.deepEqual(asSaved(built, saved, built), saved);
        assert.deepEqual(asSaved({ ...built, criteria: built.criteria.slice(1) }, saved, built).criteria, saved.criteria.slice(1), 'also where the first is taken away');
        assert.equal(filterSummary(saved, [], table).count, 4);
    }
    for (const node of [{}, { type: '', value: [] }, { ...good, value: [''] }, { ...good, condition: 'between', value: ['1', ''] }, { data: 'Cell ID', origData: '_index', condition: '=', value: ['a'] }, { ...good, origData: 'an older key' }]) {
        assert.equal(refusedIn({ criteria: [node] }, table), null, JSON.stringify(node));
    }
});

test('a filter the table could not be built with is refused as a whole, as long as that table stands, and is not marked where it is saved', async () => {
    const { FAILED } = await import('../../../static/js/utils/saved-names.js');
    const { describeHeldRows } = await import('../../../static/js/utils/score-column.js');
    const none = namesIn([]), filter = { logic: 'AND', criteria: [{ condition: '>', value: ['1'] }] }, before = JSON.stringify(filter);
    assert.equal(refusedIn(filter, none), null);
    FAILED.add(filter);
    assert.equal(refusal(refusedIn(filter, none)), 'A condition of the filter cannot be read: choose the condition again.');
    assert.equal(JSON.stringify(filter), before);
    assert.equal(refusedIn(JSON.parse(before), none), null, 'opened again it is tried again');
    FAILED.delete(undefined);
    const gate = { state: 'refused', scoreState: 'refused', title: undefined, detail: 'Why.' };
    assert.deepEqual(describeHeldRows(gate), { headline: 'Filter not applied.', text: 'Why.' });
});
