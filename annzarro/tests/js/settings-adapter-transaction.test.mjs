/**
 * The Cell Plot and Gene Plot adapter's transaction (A5 V3): a slider dragged in Plot Options previews live through the field's hook, tells
 * nobody until it ends (Undo listens), and a cancel puts back the settings of its start.
 *
 * Run:  node --test annzarro/tests/js/settings-adapter-transaction.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { createSettingsAdapter } = await import('../../../static/js/panels/plot-utilities/plot-aesthetics-adapter.js');
const S = await import('../../../static/js/panels/plot-utilities/options-schema.js');
await import('../../../static/js/panels/plot-utilities/aesthetics-kinds.js');

function make() {
    const settings = { fontSize: 12 };
    const filled = (s) => { if (s.filledDefault === undefined) s.filledDefault = null; };
    const log = { hooks: 0, told: [] };
    const adapter = createSettingsAdapter({ kind: 'cell-plot', settings, hooks: { fontSize: () => { log.hooks++; } }, initialize: filled,
        relook: () => {}, notify: (setting, value) => log.told.push([setting, value]) });
    return { settings, log, adapter };
}
const withSize = (s, n) => ({ ...s, fontSize: n });

test('previews run the hook and tell nobody; the commit tells once per setting', () => {
    const { settings, log, adapter } = make();
    const tx = adapter.transaction('font size');
    assert.equal(tx.preview(withSize(settings, 14)), true);
    assert.equal(tx.preview(withSize(settings, 16)), true);
    assert.equal(settings.fontSize, 16);
    assert.equal(log.hooks, 2, 'the plot follows the thumb');
    assert.deepEqual(log.told, [], 'Undo has heard nothing');
    assert.equal(tx.commit(), true);
    assert.deepEqual(log.told, [['fontSize', 16]]);
    assert.equal(tx.preview(withSize(settings, 20)), false, 'a closed transaction takes no preview');
});

test('a cancel puts back the settings of the start, and what it tells is the restored value', () => {
    const { settings, log, adapter } = make();
    const tx = adapter.transaction('font size');
    tx.preview(withSize(settings, 18));
    assert.equal(tx.cancel(), true);
    assert.equal(settings.fontSize, 12);
    assert.equal(tx.cancel(), false);
    assert.ok(log.told.every(([, v]) => v === 12), JSON.stringify(log.told));
});

test('without a transaction open a commit tells at once, as it always did', () => {
    const { settings, log, adapter } = make();
    adapter.commit(withSize(settings, 15), 'font size');
    assert.deepEqual(log.told, [['fontSize', 15]]);
    assert.ok(S.fieldsOf('cell-plot').length > 0);
});

test('a cancel leaves the settings deep-equal to the start: a key `initialize` filled meanwhile and that was absent is absent again', () => {
    const { settings, adapter } = make();
    const start = JSON.parse(JSON.stringify(settings));
    assert.ok(!('filledDefault' in start));
    const tx = adapter.transaction('font size');
    tx.preview(withSize(settings, 18));
    assert.ok('filledDefault' in settings, 'a commit fills the defaults the plot stores');
    tx.cancel();
    assert.deepEqual(settings, start);
    assert.ok(!('filledDefault' in settings), 'absent, not null');
});
