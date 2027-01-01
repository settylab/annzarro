/**
 * Panels that were stopped before they had drawn are told again, once, when nothing is under way that may bring something else
 * (static/js/app/owed-cells.js).
 *
 * Run:  node --test annzarro/tests/js/owed-cells.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { payOwed } from '../../../static/js/app/owed-cells.js';

/** A page with a step of the history that ends after `looks` looks; `atLook` is called with the number of each. */
function page({ owes = true, looks = 0, atLook = () => {} } = {}) {
    const owed = { cells: owes }, log = [];
    let left = looks, n = 0;
    const by = {
        mine: () => true,
        wait: () => { if (left <= 0) return false; left--; log.push('waits'); atLook(++n, owed); return Promise.resolve(); },
        tell: async () => { owed.cells = false; log.push('tells'); }
    };
    return { owed, log, by, more: (k) => { left += k; } };
}

test('nothing owed: nothing is waited for and nobody is told', async () => {
    const { owed, log, by } = page({ owes: false, looks: 3 });
    await payOwed(owed, by);
    assert.deepEqual(log, []);
});

test('the step is over without a load: told once, after it', async () => {
    const { owed, log, by } = page({ looks: 2 });
    await payOwed(owed, by);
    assert.deepEqual(log, ['waits', 'waits', 'tells']);
    assert.equal(owed.cells, false);
});

test('the step opened its entry: the newer load tells, this one does not', async () => {
    let mine = true;
    const { owed, log, by } = page({ looks: 5, atLook: (n) => { if (n === 2) mine = false; } });
    await payOwed(owed, { ...by, mine: () => mine });
    assert.deepEqual(log, ['waits', 'waits']);
    assert.equal(owed.cells, true, 'the debt is the newer load\'s to strike');
});

test('the newer load has told them already, or a view without data stands: not told again', async () => {
    const { owed, log, by } = page({ looks: 5, atLook: (n, debt) => { if (n === 2) debt.cells = false; } });
    await payOwed(owed, by);
    assert.deepEqual(log, ['waits', 'waits']);
});

test('a second step stops the telling: waited for as well, then told again', async () => {
    const one = page({ looks: 1 });
    let stopped = false;
    const tell = async () => { await one.by.tell(); if (!stopped) { stopped = true; one.owed.cells = true; one.more(2); } };
    await payOwed(one.owed, { ...one.by, tell });
    assert.deepEqual(one.log, ['waits', 'tells', 'waits', 'waits', 'tells']);
});

test('what the page has is another dataset by then: nobody is told', async () => {
    const { owed, log, by } = page({ looks: 1 });
    await payOwed(owed, { ...by, here: () => false });
    assert.deepEqual(log, ['waits']);
});
