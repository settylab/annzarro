/**
 * The date conditions of a table filter compare days, not raw text.
 *
 * Run:  node --test annzarro/tests/js/search-builder-dates.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { dayKey, typedDay, plainDateConditions } = await import('../../../static/js/utils/search-builder.js');

test('a cell is read as the day it shows; a time part is dropped as written', () => {
    assert.equal(dayKey('2024-02-10'), '2024-02-10');
    assert.equal(dayKey('2024-02-10T08:00'), '2024-02-10');
    assert.equal(dayKey('2024-02-10 23:59:59'), '2024-02-10');
    assert.equal(dayKey('2024/2/5'), '2024-02-05');
    assert.equal(dayKey('2024.02.05'), '2024-02-05');
    for (const bad of ['', null, undefined, 'x', '2024-02-30', '24-02-10', '2024-13-01', 5]) assert.equal(dayKey(bad), null, String(bad));
});

test('a typed date must be a real YYYY-MM-DD day', () => {
    assert.equal(typedDay('2024-02-10'), '2024-02-10');
    assert.equal(typedDay(' 2024-02-10 '), '2024-02-10');
    for (const bad of ['2024-2-10', '10/02/2024', '2024-02-30', '2024-02-10T08:00', '', 'tomorrow', null]) assert.equal(typedDay(bad), null, String(bad));
});

const none = () => ({});
const conds = plainDateConditions({
    initInput: none, init2Input: none,
    dateConditions: { '=': {}, '!=': {}, '<': {}, '>': {}, between: {}, '!between': {}, null: { keep: true } }
});
const run = (c, cell, ...v) => conds[c].search(cell, v);

test('Before, After, Equals and Between work on days, with times in the cells', () => {
    assert.equal(run('<', '2024-02-10T08:00', '2024-02-10'), false);
    assert.equal(run('<', '2024-02-09T23:59', '2024-02-10'), true);
    assert.equal(run('>', '2024-02-10T08:00', '2024-02-10'), false);
    assert.equal(run('>', '2024-02-11T00:00', '2024-02-10'), true);
    assert.equal(run('=', '2024-02-10T08:00', '2024-02-10'), true);
    assert.equal(run('!=', '2024-02-10T08:00', '2024-02-10'), false);
    assert.equal(run('between', '2024-02-10T23:00', '2024-02-01', '2024-02-10'), true);
    assert.equal(run('between', '2024-02-11T00:00', '2024-02-01', '2024-02-10'), false);
    assert.equal(run('between', '2024-02-05', '2024-02-10', '2024-02-01'), true);   // the ends in either order
    assert.equal(run('!between', '2024-02-05', '2024-02-01', '2024-02-10'), false);
    assert.equal(run('<', '2024-2-5', '2024-02-10'), true);                         // unpadded cells, no text comparison
});

test('an empty or unreadable cell matches no comparison but Not; an unreadable typed value matches nothing', () => {
    for (const c of ['=', '!=', '<', '>']) {
        assert.equal(run(c, '', '2024-02-10'), c === '!=', c);
        assert.equal(run(c, 'x', '2024-02-10'), c === '!=', c);
        for (const cell of ['2024-02-10', '', 'x']) assert.deepEqual([run(c, cell, 'garbage'), run(c, cell)], [false, false], `${c} ${cell}`);
    }
    assert.equal(run('!between', '', '2024-02-01', '2024-02-10'), false);
    assert.equal(run('between', '2024-02-05', '2024-02-01', 'garbage'), false);
    assert.deepEqual(conds.null, { keep: true });
});
