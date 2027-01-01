/**
 * N/A in the value list of a table filter: "Equals" it is "Empty", "Not" it is "Not Empty" (utils/search-builder.js, subset.js).
 *
 * Run:  node --test annzarro/tests/js/filter-empty-entry.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { criteriaSearch, searchBuilderPreDefined, emptyEntryCondition } = await import('../../../static/js/utils/search-builder.js');
const { searchBuilderToWhere } = await import('../../../static/js/utils/subset.js');

const score = (condition, value, type = 'num') => ({ condition, data: 'score', origData: 'obs_score_main', type, value });

test('Equals N/A keeps the cells without a value and Not N/A the others, zeros never taken for missing', () => {
    const keeps = (condition, value) => ['', '0', '3', null].filter((cell) => criteriaSearch({
        s: { condition, value, type: 'num', dataIdx: 0, dt: { settings: () => [{ oLanguage: { sDecimal: '', sThousands: '' } }] },
            conditions: { '=': { search: (t, v) => +t === +v[0] }, '!=': { search: (t, v) => +t !== +v[0] } } },
        c: { orthogonal: { search: 'filter' } }
    }, [cell], 0));
    assert.deepEqual(keeps('=', ['']), ['', null]);
    assert.deepEqual(keeps('!=', ['']), ['0', '3']);
    assert.deepEqual(keeps('=', ['0']), ['0'], 'a number of the same list');
    assert.deepEqual(keeps('!=', ['3']), ['', '0', null], 'a number named leaves out that number alone');
});

test('a saved N/A condition opens as Empty or Not Empty, in groups too; a box that is not filled in does not', () => {
    const saved = { logic: 'OR', criteria: [score('=', ['3']), { logic: 'AND', criteria: [score('!=', [''])] }, score('=', [''])] };
    assert.deepEqual(searchBuilderPreDefined(saved), { logic: 'OR',
        criteria: [score('=', ['3']), { logic: 'AND', criteria: [score('!null', [])] }, score('null', [])] });
    for (const type of ['az-num', 'az-text', 'date']) assert.equal(emptyEntryCondition(score('=', [''], type)), null, type);
    assert.equal(emptyEntryCondition(score('<', [''])), null);
    assert.equal(emptyEntryCondition(score('=', [])), null);
});

test('a cell subset that copies the filter asks for the same cells, not for the number 0', () => {
    const where = (criteria, logic = 'AND') => searchBuilderToWhere({ logic, criteria }, [{ type: 'obs', key: 'score' }], () => 'obs_score_main');
    assert.deepEqual(where([score('=', [''])]), { where: [{ col: 'score', op: 'empty' }], unsupported: [] });
    assert.deepEqual(where([score('!=', [''], 'string')]), { where: [{ col: 'score', op: 'not_empty' }], unsupported: [] });
    assert.deepEqual(where([score('=', ['3']), score('=', [''])], 'OR').where,
        [{ any: [{ col: 'score', op: '==', value: 3 }, { col: 'score', op: 'empty' }] }]);
});
