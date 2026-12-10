/**
 * Duplicate cell names are reported, never silently mapped to the first (colour audit, suspect 10).
 * Run: node --test annzarro/tests/js/duplicate-names.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { duplicateCount, warnDuplicateNames, noteDuplicates, duplicateCheckLine, DUPLICATE_CHECK_LIMIT } from '../../../static/js/utils/duplicate-names.js';

test('unique names count none; repeats are counted', () => {
    assert.equal(duplicateCount(['a', 'b', 'c']), 0);
    assert.equal(duplicateCount(['a', 'b', 'a', 'a']), 2);
    assert.equal(duplicateCount(null), 0);
    assert.equal(duplicateCount(['a']), 0);
});

test('the notice is given once per dataset, with the count, and not for unique names', () => {
    const told = [];
    const notify = (...a) => told.push(a);
    assert.equal(warnDuplicateNames('/d/u.zarr', ['a', 'b'], notify), 0);
    assert.equal(told.length, 0);
    assert.equal(warnDuplicateNames('/d/dup.zarr', ['a', 'a', 'b'], notify), 1);
    assert.equal(warnDuplicateNames('/d/dup.zarr', ['a', 'a', 'b'], notify), 1);
    assert.equal(told.length, 1);
    assert.match(told[0][1], /1 of 3 cell names repeat/);
    assert.equal(told[0][2], 'warning');
});

test('noteDuplicates hands the names on unchanged and says so for repeats', async () => {
    const told = [];
    const names = ['x', 'y', 'x'];
    assert.equal(await noteDuplicates('/d/dup2.zarr', Promise.resolve(names), (...a) => told.push(a)), names);
    assert.equal(told.length, 1);
});

test('names the page does not hold as an array are asked of the server once per dataset, whatever the answer and however many parts are stepped through', async () => {
    const told = [];
    let asked = 0;
    const clean = async () => { asked++; return { known: true, repeats: 0, n: 10, limit: 20 }; };
    const packed = { length: 10, at: () => 'x' };
    assert.equal(await noteDuplicates('/d/clean.zarr', packed, (...a) => told.push(a), clean), packed);
    for (let part = 0; part < 5; part++) await noteDuplicates('/d/clean.zarr', { length: 10 }, (...a) => told.push(a), clean);   // five part steps
    await new Promise((r) => setTimeout(r, 10));
    assert.equal(asked, 1, 'a clean dataset is asked once, not once per part');
    assert.equal(told.length, 0, 'and says nothing');
});

test('repeats are told once with the count', async () => {
    const told = [];
    const probe = async () => ({ known: true, repeats: 4, n: 10, limit: 20 });
    await noteDuplicates('/d/packed.zarr', { length: 10 }, (...a) => told.push(a), probe);
    await noteDuplicates('/d/packed.zarr', { length: 10 }, (...a) => told.push(a), probe);
    await new Promise((r) => setTimeout(r, 10));
    assert.equal(told.length, 1);
    assert.match(told[0][1], /4 of 10 cell names repeat/);
});

test('a dataset above the limit raises no notice; a failing server says nothing', async () => {
    const told = [];
    await noteDuplicates('/d/huge.zarr', { length: 99 }, (...a) => told.push(a), async () => ({ known: false, repeats: null, n: 99, limit: 50 }));
    await noteDuplicates('/d/broken.zarr', { length: 99 }, (...a) => told.push(a), async () => { throw new Error('down'); });
    await new Promise((r) => setTimeout(r, 10));
    assert.equal(told.length, 0, 'no notice (and nothing is kept in the browser)');
});

test('the details of a dataset over the limit carry the "not checked" line; below it, none', () => {
    assert.equal(duplicateCheckLine(DUPLICATE_CHECK_LIMIT), '');
    assert.equal(duplicateCheckLine(1200), '');
    assert.equal(duplicateCheckLine(null), '');
    assert.equal(duplicateCheckLine(DUPLICATE_CHECK_LIMIT + 1), 'Duplicate names: not checked (over 20,000,000 cells)');
});
