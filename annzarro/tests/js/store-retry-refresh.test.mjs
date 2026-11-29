/**
 * F0 with A5 P0: the header Refresh (group-host.js `forgetGroupResults`) clears every pending "asking again" of an old
 * answer; a released record is no longer cleared; a series cleared by Refresh counts from zero.
 *
 * Run:  node --test annzarro/tests/js/store-retry-refresh.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { createStoreRetry, clearAllStoreRetries } = await import('../../../static/js/utils/store-retry.js');

const CHANGING = { state: 'failed', reason: 'store_changing', retryAfterS: 2 };

function rig() {
    const timers = new Map();
    let next = 1;
    const state = { retries: 0 };
    const series = createStoreRetry({
        retry: () => { state.retries++; }, visible: () => true,
        timers: { set: (fn) => { const id = next++; timers.set(id, fn); return id; }, clear: (id) => timers.delete(id) }
    });
    return { series, state, timers };
}

test('a Refresh cancels the pending retry of every live series and starts their counts again', () => {
    const a = rig();
    const b = rig();
    a.series.observe(CHANGING);
    b.series.observe(CHANGING);
    assert.equal(a.timers.size + b.timers.size, 2);
    clearAllStoreRetries();
    assert.equal(a.timers.size + b.timers.size, 0, 'no timer of the old answers is left to fire');
    assert.equal(a.series.exhausted(), false);
    a.series.observe(CHANGING);
    assert.equal(a.timers.size, 1, 'the next answer starts a new series');
});

test('a released series is left alone by a Refresh', () => {
    const a = rig();
    a.series.observe(CHANGING);
    a.series.release();
    assert.equal(a.timers.size, 0);
    a.series.observe(CHANGING);               // (a record that is gone is not observed; this only shows release removed it)
    clearAllStoreRetries();
    assert.equal(a.timers.size, 1, 'not cleared: it is no longer registered');
});
