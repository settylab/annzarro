/* global document -- stubbed on globalThis below */
/**
 * X is a plot/table source, and a missing source is reported, not swapped
 * in silently.
 *
 * Reported by a docs writer: a deep link {type: 'layer', key: 'X', column:
 * 'Penk'} silently became layer.counts.Penk, because the layer menu listed
 * only layers, and populateKeySelector fell back to the first entry without
 * a word. layerKeys offers X first; keyExistsInStructure tells a key missing
 * from the dataset (notify the user) from one of another type (the user
 * switched the type menu).
 *
 * Run:  node --test annzarro/tests/js/structure-keys.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { layerKeys, keyExistsInStructure, sourceKeyMissing } = await import('../../../static/js/utils/structure-keys.js');
const { notify, NOTIFY_EVENT } = await import('../../../static/js/utils/notify.js');

// shape of bm_aging.zarr's /data/dataset_structure (trimmed)
const bm = {
    X: { available: true, shape: [8090, 16285] },
    layers: { available: true, keys: ['counts', 'logged_counts'], details: { keys: ['counts', 'logged_counts'] } },
    obs: { columns: ['highres_celltype', 'Age'] },
    var: { columns: ['highly_variable'] },
    obsm: { keys: ['X_umap', 'spatial'], dataframes: {} },
    obsp: { keys: ['connectivities'] },
    varp: { keys: ['spearman_fold_change'] }
};

test('X is offered first among the layers', () => {
    assert.deepEqual(layerKeys(bm), ['X', 'counts', 'logged_counts']);
});

test('a layer literally named X is not listed twice', () => {
    assert.deepEqual(layerKeys({ X: { available: true }, layers: { keys: ['X', 'a'] } }), ['X', 'a']);
});

test('no X, no X entry', () => {
    assert.deepEqual(layerKeys({ layers: { keys: ['a'] } }), ['a']);
    assert.deepEqual(layerKeys({}), []);
});

test('keyExistsInStructure: missing vs. of another type', () => {
    assert.equal(keyExistsInStructure(bm, 'X'), true);
    assert.equal(keyExistsInStructure(bm, 'highres_celltype'), true, 'an obs column: the user switched type');
    assert.equal(keyExistsInStructure(bm, 'spatial'), true);
    assert.equal(keyExistsInStructure(bm, 'raw_counts'), false, 'not in this dataset: tell the user');
    assert.equal(keyExistsInStructure(bm, ''), false);
});

test('notify dispatches the event main.js shows', () => {
    const seen = [];
    globalThis.document = new EventTarget();
    globalThis.CustomEvent = class extends Event { constructor(t, i = {}) { super(t); this.detail = i.detail; } };
    document.addEventListener(NOTIFY_EVENT, e => seen.push(e.detail));
    notify('Column removed', 'It followed the focused cell.');
    notify('Refresh may not show every change', 'Too large to check.', 'info', 12000);
    assert.deepEqual(seen, [
        { title: 'Column removed', message: 'It followed the focused cell.', type: 'warning' },
        { title: 'Refresh may not show every change', message: 'Too large to check.', type: 'info', duration: 12000 },
    ]);
});

test('sourceKeyMissing is true only when the structure lists that kind without the key', () => {
  const structure = { obs: { columns: ['cell_type'] }, var: { columns: ['gene_name'] },
    obsm: { dataframes: { X_umap: {} } }, layers: { keys: ['counts'] } };
  assert.equal(sourceKeyMissing(structure, 'obs', 'leiden'), true);
  assert.equal(sourceKeyMissing(structure, 'obs', 'cell_type'), false);
  assert.equal(sourceKeyMissing(structure, 'var', 'gene_name'), false);
  assert.equal(sourceKeyMissing(structure, 'obsm', 'X_alt'), true);
  assert.equal(sourceKeyMissing(structure, 'obsm', 'X_umap'), false);
  // unknown structure, a kind it does not list, other types, no key: the server decides
  assert.equal(sourceKeyMissing(null, 'obs', 'leiden'), false);
  assert.equal(sourceKeyMissing({ obs: {} }, 'obs', 'leiden'), false);
  assert.equal(sourceKeyMissing(structure, 'varm', 'X'), false);
  assert.equal(sourceKeyMissing(structure, 'layer', 'nope'), false);
  assert.equal(sourceKeyMissing(structure, 'obs', ''), false);
});

test("sortColumnNames: a plain array's columns 0..40 are in numeric order; other names keep the text rule", async () => {
  const { sortColumnNames } = await import("../../../static/js/utils/structure-keys.js");
  const shuffled = Array.from({ length: 41 }, (_, i) => String(i)).sort((a, b) => a.localeCompare(b));
  assert.deepEqual(shuffled.slice(0, 4), ["0", "1", "10", "11"]);
  assert.deepEqual(sortColumnNames(shuffled), Array.from({ length: 41 }, (_, i) => String(i)));
  const frame = ["pc_b", "pc_10", "pc_2", "_index", "PC_a", "pc_1", "x", "y", "z", "pc_3", "pc_4"];
  assert.deepEqual(sortColumnNames(frame), [...frame].sort((a, b) => a.localeCompare(b)), "a dataframe's names keep the text rule");
  const mixed = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "x"];
  assert.deepEqual(sortColumnNames(mixed), [...mixed].sort((a, b) => a.localeCompare(b)));
  const few = ["b", "a", "10", "2"];
  assert.deepEqual(sortColumnNames(few), few, "10 or fewer stay as stored");
  assert.deepEqual(sortColumnNames(["0", "1", "01", "2", "3", "4", "5", "6", "7", "8", "9"]).slice(0, 3), ["0", "01", "1"]);
});
