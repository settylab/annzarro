// How far Undo and Redo reach (utils/view-steps.js): from the browser's entries where it has them, from the page's ledger where not.
import test from 'node:test';
import assert from 'node:assert/strict';
import { reach } from '../../../static/js/utils/view-steps.js';

const view = (n) => ({ sameDocument: true, url: `http://h/?dataset_path=a.zarr#view=${n}` });
const welcome = { sameDocument: true, url: 'http://h/' };
const foreign = { sameDocument: false, url: 'http://h/?dataset_path=a.zarr#view=x' };
const other = { sameDocument: false, url: 'https://elsewhere.example/' };

test('first, middle and last entry of a chain of views', () => {
    const entries = [view(0), view(1), view(2), view(3)];
    assert.deepEqual(reach({ entries, at: 0, idx: 0, top: 3 }), { undo: 0, redo: 3 });
    assert.deepEqual(reach({ entries, at: 2, idx: 2, top: 3 }), { undo: 2, redo: 1 });
    assert.deepEqual(reach({ entries, at: 3, idx: 3, top: 3 }), { undo: 3, redo: 0 });
});

test('a foreign document behind, the welcome screen behind, another site ahead: the step stops there', () => {
    assert.deepEqual(reach({ entries: [foreign, view(1), view(2)], at: 2, idx: 2, top: 2 }), { undo: 1, redo: 0 });
    assert.deepEqual(reach({ entries: [welcome, view(1), view(2)], at: 2, idx: 2, top: 2 }), { undo: 1, redo: 0 });
    assert.deepEqual(reach({ entries: [view(0), view(1), other], at: 1, idx: 1, top: 1 }), { undo: 1, redo: 0 });
});

test('three view entries behind give three', () => {
    const entries = [other, view(0), view(1), view(2), view(3)];
    assert.deepEqual(reach({ entries, at: 4, idx: 3, top: 3 }), { undo: 3, redo: 0 });
});

test('without the Navigation API: the page knows its own entries only', () => {
    assert.deepEqual(reach({ entries: null, at: 0, idx: 0, top: 0 }), { undo: 0, redo: 0 });
    assert.deepEqual(reach({ entries: null, at: 3, idx: 3, top: 3 }), { undo: 3, redo: 0 });
    assert.deepEqual(reach({ entries: null, at: 1, idx: 1, top: 4 }), { undo: 1, redo: 3 });
});

test('without the Navigation API: the browser keeps 50 entries', () => {
    assert.deepEqual(reach({ entries: null, at: 60, idx: 60, top: 60 }), { undo: 49, redo: 0 });
    assert.deepEqual(reach({ entries: null, at: 55, idx: 55, top: 60 }), { undo: 44, redo: 5 });
});
