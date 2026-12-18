/**
 * The welcome screen's Restore last session (static/js/utils/restore-last.js): which
 * session is promoted, when there is no action, and what the list below still shows.
 *
 * Run:  node --test annzarro/tests/js/restore-last.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { restoreLastModel, showRestoreLast } = await import('../../../static/js/utils/restore-last.js');

const now = new Date(2026, 11, 16, 15, 0);
const last = (key, min, extra = {}, session = {}) => ({
    name: `last-session:${key}`, isLastSession: true,
    entry: { key, savedAt: new Date(2026, 11, 16, 14, min).getTime(), dataset: 'fixture.zarr', panels: 2, unfinished: null, session, ...extra }
});
const saved = { name: 'my set', isLastSession: false };

test('no last session: no action', () => {
    assert.equal(restoreLastModel([], now), null);
    assert.equal(restoreLastModel([saved], now), null);
    assert.equal(restoreLastModel(undefined, now), null);
});

test('the newest last session is promoted, with its dataset, panels and time', () => {
    const m = restoreLastModel([last('a', 32), last('b', 10), saved], now);
    assert.deepEqual(m, { name: 'last-session:a', key: 'a', detail: 'fixture.zarr, 2 panels, autosaved 14:32', others: 1 });
});

test('others counts the other last sessions only; none gives no More', () => {
    assert.equal(restoreLastModel([last('a', 32), saved], now).others, 0);
    assert.equal(restoreLastModel([last('a', 32), last('b', 5), last('c', 1)], now).others, 2);
});

test('a session that did not finish loading keeps its cautious card: no action', () => {
    assert.equal(restoreLastModel([last('a', 32, { unfinished: { reason: 'ended' } }), last('b', 5)], now), null);
});

test('a link that was not opened is not the last session', () => {
    assert.equal(restoreLastModel([last('a', 32, {}, { fromLink: true })], now), null);
});

test('the list below leaves out only the promoted session', () => {
    const list = [last('a', 32), last('b', 5), saved];
    const m = restoreLastModel(list, now);
    assert.ok(m);
    assert.deepEqual(showRestoreLast(null, list, { restore() {} }).map(s => s.name), ['last-session:b', 'my set']);
    const none = [saved];
    assert.equal(showRestoreLast(null, none, { restore() {} }), none, 'no last session: the list as it is');
});
