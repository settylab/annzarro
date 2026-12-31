// Ticking several datasets in the dataset browser (static/js/utils/dataset-browser-several.js).
//
// Run: `node --test annzarro/tests/js/dataset-browser-several.test.mjs` (node >= 18).
import test from 'node:test';
import assert from 'node:assert/strict';
import { createTicks, sharedNames } from '../../../static/js/utils/dataset-browser-several.js';
import { buildPlaces } from '../../../static/js/utils/dataset-browser-model.js';

const row = (path, more = {}) => ({ path, kind: 'store', name: path.split('/').pop(), ...more });
const [a, b, c] = ['/d/a.zarr', '/d/b.zarr', '/d/sub/a.zarr'].map(path => row(path));

test('a tick is told by its path, not by the name', () => {
    const ticks = createTicks({ max: 50 });
    assert.equal(ticks.toggle(a), true);
    assert.equal(ticks.has(a), true);
    assert.equal(ticks.has(c), false, 'another dataset of the same name');
    assert.equal(ticks.toggle(a), true);
    assert.deepEqual(ticks.paths(), []);
});

test('what was given already is ticked, cannot be cleared and is not given again', () => {
    const ticks = createTicks({ given: ['/d/a.zarr', 'sub/a.zarr'], max: 50 });
    assert.ok(ticks.has(a) && ticks.has({ ...c, rel_path: 'sub/a.zarr' }));
    assert.equal(ticks.has(row('/other/sub/a.zarr', { rel_path: 'x/sub/a.zarr' })), false, 'the end of a path is not the path');
    assert.equal(ticks.toggle(a), false);
    ticks.toggle(b);
    assert.deepEqual(ticks.paths(), ['/d/b.zarr']);
});

test('the most there can be counts what was given; one can be cleared to take another', () => {
    const ticks = createTicks({ given: ['/d/x.zarr'], max: 2 });
    assert.equal(ticks.toggle(a), true);
    assert.equal(ticks.toggle(b), false);
    assert.equal(ticks.words(), '1 dataset chosen. 2 is the most there can be.');
    assert.equal(ticks.toggle(a), true);
    assert.equal(ticks.toggle(b), true);
});

test('a folder and a dataset that cannot be opened take no tick', () => {
    const ticks = createTicks({ max: 50 });
    assert.equal(ticks.toggle({ path: '/d/sub', kind: 'folder' }), false);
    assert.equal(ticks.toggle(row('/d/broken.zarr', { error: 'not a dataset' })), false);
    assert.equal(ticks.words(), 'No dataset chosen');
});

test('a refused dataset loses its tick and the others keep theirs', () => {
    const ticks = createTicks({ max: 50 });
    for (const one of [a, b, c]) ticks.toggle(one);
    ticks.refuse(['/d/b.zarr']);
    assert.deepEqual(ticks.paths(), ['/d/a.zarr', '/d/sub/a.zarr']);
    assert.ok(ticks.refused(b) && !ticks.has(b));
    ticks.toggle(b);
    assert.equal(ticks.refused(b), false, 'ticked again by the user: it is asked again');
});

test('only names that more than one dataset bears are shared', () => {
    const shared = sharedNames([a, b, c, { path: '/d/b.zarr2', kind: 'folder', name: 'b.zarr' }], r => r.name);
    assert.deepEqual([...shared], ['a.zarr']);
});

test('no place for remote stores where they cannot be chosen', () => {
    const me = { remote_stores: true };
    assert.ok(buildPlaces({ me }).some(p => p.kind === 'remote'));
    assert.ok(!buildPlaces({ me, remote: false }).some(p => p.kind === 'remote'));
});
