/**
 * What the desktop app says about an .h5ad file marked "open for writing" (utils/write-flag.js).
 *
 * Run:  node --test annzarro/tests/js/write-flag.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const W = await import('../../../static/js/utils/write-flag.js');

const SERVER = 'This file is marked as open for writing. If a program is writing it, wait for it to finish. If that program crashed, the mark is stale: ' +
    'run `annzarro store repair --clear-write-flag /data/pbmc.h5ad`.';

test('the desktop notice drops the command sentence and keeps the rest', () => {
    assert.equal(W.staleNoticeText(SERVER),
        'This file is marked as open for writing. If a program is writing it, wait for it to finish. If that program crashed, the mark is stale.');
    assert.equal(W.staleNoticeText('Some other error.'), 'Some other error.');
    assert.equal(W.staleNoticeText(null), '');
});

test('what a flagged file is shown, by its state', () => {
    assert.deepEqual(W.flagOffer({ flagged: true, checksum_ok: true, lock: 'free' }), { kind: 'clear', text: '' });
    const busy = W.flagOffer({ flagged: true, checksum_ok: true, lock: 'in_use', holders: [{ pid: 4211, name: 'python3.12' }, { pid: 5120, name: 'RStudio' }] });
    assert.deepEqual(busy, { kind: 'in_use', text: 'A program has this file open: python3.12 (4211), RStudio (5120). Wait for it to finish, or close it.' });
    assert.equal(W.flagOffer({ flagged: true, checksum_ok: true, lock: 'in_use', holders: null }).text, 'A program has this file open.');
    assert.equal(W.flagOffer({ flagged: true, checksum_ok: true, lock: 'undetectable' }).text,
        'On this storage AnnZarro cannot tell whether a program is still writing this file, so it will not clear the mark here.');
    assert.deepEqual(W.flagOffer({ flagged: true, checksum_ok: false, lock: 'free' }),
        { kind: 'damaged', text: "The file's header is damaged, so AnnZarro will not change it." });
    for (const state of [null, undefined, { flagged: false, lock: 'free' }, { flagged: true, lock: 'unknown' }]) assert.equal(W.flagOffer(state).kind, 'none');
});

test('the confirmation says what the design says, with the file named', () => {
    const c = W.confirmLines('pbmc.h5ad');
    assert.equal(c.title, 'Clear the "open for writing" mark?');
    assert.ok(c.intro.startsWith('pbmc.h5ad is marked as open for writing. A program sets this mark while it writes the file and removes it when it finishes.'));
    assert.ok(c.intro.endsWith('While the mark is there, the file cannot be opened.'));
    assert.equal(c.before, 'Before you clear it:');
    assert.equal(c.risks.length, 2);
    assert.match(c.risks[0], /another computer that uses the same network drive/);
    assert.match(c.risks[1], /Clearing removes the mark only/);
    assert.equal(c.keeps, "AnnZarro changes 5 bytes in the file's header and keeps the old ones, so you can undo this.");
    assert.deepEqual([c.yes, c.no], ['Clear the mark', 'Cancel']);
});

test('the notices after a clear, an undo and a refusal', () => {
    assert.deepEqual(W.clearedNotice('pbmc.h5ad', true), { title: 'Mark cleared', message: 'The mark was cleared and pbmc.h5ad opens again.', type: 'info' });
    assert.deepEqual(W.clearedNotice('pbmc.h5ad', false, 'bad object header'),
        { title: 'Mark cleared', message: 'The mark was cleared, but the file still cannot be read: bad object header.', type: 'error' });
    assert.equal(W.restoredNotice('pbmc.h5ad').message, 'pbmc.h5ad is marked as open for writing again.');
    assert.equal(W.refusalText({ reason: 'in_use', body: { holders: [{ pid: 7, name: 'x' }] } }), 'A program has this file open: x (7). Wait for it to finish, or close it.');
    assert.equal(W.refusalText({ reason: 'changed_since', message: 'The file changed since the mark was cleared, so it cannot be put back.' }),
        'The file changed since the mark was cleared, so it cannot be put back.');
    assert.equal(W.refusalText(null), 'The mark could not be changed.');
});
