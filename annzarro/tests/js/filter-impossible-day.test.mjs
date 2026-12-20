/**
 * A date column that holds a day no calendar has is one of dates in every browser (utils/search-builder.js).
 *
 * Run:  node --test annzarro/tests/js/filter-impossible-day.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

test('a date column with a day no calendar has is one of dates, whatever the browser reads that day as', async () => {
    const { impossibleDayType } = await import('../../../static/js/utils/search-builder.js');
    const parse = Date.parse;
    // Safari refuses such a day; Chrome (and Node) read it as a day of the next month
    const strict = (t) => (/-02-30|-04-31|\/2\/30/.test(String(t)) ? NaN : parse(t));
    for (const read of [parse, strict]) {
        Date.parse = read;
        try {
            assert.equal(impossibleDayType(['2024-01-05', '2024-02-30', null, '']), 'date');
            assert.equal(impossibleDayType(['2024-01-05T08:30:00', '2023-04-31T08:30:00']), 'date', 'with a time');
            assert.equal(impossibleDayType(['2024/1/5', '2024/2/30']), 'date');
            assert.equal(impossibleDayType(['2024-01-05', '2024-01-06']), null, 'real days only: left as DataTables types it');
            assert.equal(impossibleDayType(['2024-01-05', '2024-13-01']), null, 'a date in no browser');
            assert.equal(impossibleDayType(['2024-02-30', '2024-02-32']), null);
            assert.equal(impossibleDayType(['2024-02-30T25:00']), null);
            assert.equal(impossibleDayType(['2024-02-30', 'unknown']), null, 'text');
            assert.equal(impossibleDayType([20240230, 1]), null, 'numbers');
            assert.equal(impossibleDayType([null, undefined]), null);
        } finally {
            Date.parse = parse;
        }
    }
});

test('a condition saved on such a column as text keeps the column text', async () => {
    const { impossibleDayType } = await import('../../../static/js/utils/search-builder.js');
    const days = ['2024-01-05', '2024-02-30'];
    const saved = (type, key = 'obs_day_main') => ({ logic: 'AND', criteria: [{ logic: 'OR', criteria: [{ condition: '=', type, origData: key, value: ['x'] }] }] });
    assert.equal(impossibleDayType(days, saved('string'), 'obs_day_main'), null);
    assert.equal(impossibleDayType(days, saved('date'), 'obs_day_main'), 'date');
    assert.equal(impossibleDayType(days, saved('string', 'obs_other_main'), 'obs_day_main'), 'date', 'a condition on another column');
});
