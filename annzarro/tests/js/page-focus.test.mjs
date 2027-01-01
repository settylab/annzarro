import test from 'node:test';
import assert from 'node:assert/strict';
import { createPageFocus } from '../../../static/js/app/page-focus.js';

const key = (constants, font = 12, path = 'a.zarr') => `${path}\n${JSON.stringify({ v: 1, constants, font })}`;
const said = (type, detail) => ({ type, detail });

test('a focus the page set counts as written', () => {
    const focus = createPageFocus();
    assert.equal(focus.note(said('focusedCellChanged', { byPage: true })), true);
    assert.equal(focus.over(key({ focusedGene: 'G', focusedCell: 'old', cellRows: { old: 7 } }), key({ focusedGene: 'G', focusedCell: 'new' })), key({ focusedGene: 'G', focusedCell: 'new' }));
});

test("what the user set beside it stays the user's", () => {
    const focus = createPageFocus();
    focus.note(said('focusedGeneChanged', {}));
    focus.note(said('taxonomyIdChanged', { source: 'inferred' }));
    const live = key({ focusedGene: 'H', taxonomyId: '9606', taxonomySource: 'inferred' }, 18);
    assert.equal(focus.over(key({ focusedGene: 'G' }), live), key({ focusedGene: 'G', taxonomyId: '9606', taxonomySource: 'inferred' }));
});

test('the user sets the same part after the page: it is theirs', () => {
    const focus = createPageFocus();
    focus.note(said('focusedCellChanged', { byPage: true }));
    assert.equal(focus.note(said('focusedCellChanged', { fromHistory: true })), false);
    assert.deepEqual(focus.parts(), []);
    assert.equal(focus.over(key({ focusedCell: 'a' }), key({ focusedCell: 'b' })), key({ focusedCell: 'a' }));
});

test('another dataset, and an entry without a view, are left as they are', () => {
    const focus = createPageFocus();
    focus.note(said('focusedCellChanged', { byPage: true }));
    assert.equal(focus.over(key({ focusedCell: 'a' }), key({ focusedCell: 'b' }, 12, 'b.zarr')), key({ focusedCell: 'a' }));
    assert.equal(focus.over('a.zarr\n', key({ focusedCell: 'b' })), 'a.zarr\n');
});
