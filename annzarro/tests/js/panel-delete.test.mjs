/**
 * The notice after a panel is deleted, and the notice's action button (panels-groups-083.md 2, slice X1).
 *
 * Run:  node --test annzarro/tests/js/panel-delete.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { deleteNoticeText, restoredText } = await import('../../../static/js/utils/panel-users.js');
const { notify, NOTIFY_EVENT } = await import('../../../static/js/utils/notify.js');

test('the sentences of a delete and of its Undo, exactly', () => {
    assert.deepEqual(deleteNoticeText('closed', 'Cell Plot 1'), { title: 'Panel deleted', message: "'Cell Plot 1' was closed and deleted." });
    assert.deepEqual(deleteNoticeText('opener', 'Cell Plot 1'), { title: 'Panel deleted', message: "'Cell Plot 1' was deleted." });
    assert.deepEqual(deleteNoticeText('clear', 'Cell Plot 1', 1), { title: 'Panel deleted', message: "'Cell Plot 1' was deleted." }, 'a clear of one is a delete of one');
    assert.deepEqual(deleteNoticeText('clear', 'x', 3), { title: 'Panel deleted', message: '3 closed panels were deleted.' });
    assert.equal(restoredText(['Cell Plot 1']), "Restored 'Cell Plot 1'.");
    assert.equal(restoredText(['a', 'b', 'c']), 'Restored 3 panels.');
    assert.equal(restoredText(['Table 1'], { refs: ['Cell Plot 1'] }), "Restored 'Table 1'. 'Cell Plot 1' uses it again.");
    assert.equal(restoredText(['Table 1'], { changed: ['Cell Plot 1'] }), "Restored 'Table 1'. 'Cell Plot 1' was changed since and keeps its settings.");
    assert.equal(restoredText(['T'], { refs: ['A', 'B'], changed: ['C', 'D'] }), "Restored 'T'. 'A', 'B' use it again. 'C', 'D' were changed since and keep their settings.");
});

test('a notice carries its action only when it has a run function', () => {
    const seen = [];
    globalThis.CustomEvent = class { constructor(type, init) { this.type = type; this.detail = init.detail; } };
    globalThis.document = { dispatchEvent: (e) => seen.push(e) };
    try {
        const run = () => 'back';
        notify('Panel deleted', "'A' was deleted.", 'info', 10000, { label: 'Undo', run });
        notify('Plain', 'no action', 'info');
        notify('Broken', 'no run', 'info', undefined, { label: 'Undo' });
        assert.equal(seen[0].type, NOTIFY_EVENT);
        assert.deepEqual([seen[0].detail.duration, seen[0].detail.action.label, seen[0].detail.action.run()], [10000, 'Undo', 'back']);
        assert.equal('action' in seen[1].detail, false);
        assert.equal('action' in seen[2].detail, false);
    } finally {
        delete globalThis.document;
        delete globalThis.CustomEvent;
    }
});
