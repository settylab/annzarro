/**
 * A5 P0: a z-score mean asked of a layer that is being written to asks again by itself (utils/store-retry.js): once after
 * `retry_after_s` (5 when absent), at most 12 answers in a row, then it stops and the notice offers Retry.
 *
 * Run:  node --test annzarro/tests/js/store-retry.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { createStoreRetry } = await import('../../../static/js/utils/store-retry.js');

const CHANGING = { state: 'failed', reason: 'store_changing' };

function rig({ visible = true } = {}) {
    const timers = new Map();
    let next = 1;
    const state = { retries: 0, visible, delays: [] };
    const series = createStoreRetry({
        retry: () => { state.retries++; },
        visible: () => state.visible,
        timers: { set: (fn, ms) => { const id = next++; timers.set(id, fn); state.delays.push(ms); return id; }, clear: (id) => timers.delete(id) }
    });
    const fire = () => { const [[id, fn]] = [...timers]; timers.delete(id); fn(); };
    return { series, state, timers, fire };
}

test('a store_changing answer schedules one retry after retry_after_s, and 5 s when it gives none', () => {
    const a = rig();
    a.series.observe({ ...CHANGING, retryAfterS: 2 });
    a.series.observe({ ...CHANGING, retryAfterS: 2 });
    assert.equal(a.timers.size, 1, 'the same answer repeated schedules nothing more');
    assert.deepEqual(a.state.delays, [2000]);
    a.fire();
    assert.equal(a.state.retries, 1);
    const b = rig();
    b.series.observe(CHANGING);
    assert.deepEqual(b.state.delays, [5000]);
});

test('twelve answers in a row end the series: no further timer, and the notice stops saying it asks again', () => {
    const a = rig();
    for (let i = 1; i <= 11; i++) {
        a.series.observe(CHANGING);
        assert.equal(a.series.exhausted(), false, `answer ${i}`);
        a.fire();
        a.series.observe({ state: 'computing' });
    }
    assert.equal(a.state.retries, 11);
    a.series.observe(CHANGING);
    assert.equal(a.series.exhausted(), true);
    assert.equal(a.timers.size, 0, 'the twelfth sets no timer');
    a.series.restart();
    assert.equal(a.series.exhausted(), false, 'Retry starts a new series');
});

test('another answer clears the timer and resets the count', () => {
    const a = rig();
    for (let i = 0; i < 5; i++) { a.series.observe(CHANGING); a.fire(); a.series.observe({ state: 'computing' }); }
    a.series.observe(CHANGING);
    assert.equal(a.timers.size, 1);
    a.series.observe({ state: 'ready' });
    assert.equal(a.timers.size, 0, 'a ready answer clears the timer');
    for (let i = 0; i < 11; i++) { a.series.observe(CHANGING); a.fire(); a.series.observe({ state: 'computing' }); }
    assert.equal(a.series.exhausted(), false, 'the count began again');
    const b = rig();
    b.series.observe(CHANGING);
    b.series.observe({ state: 'failed', reason: 'read_busy' });
    assert.equal(b.timers.size, 0, 'another failure clears it too');
});

test('clear (the setting changed, the record is released) drops the timer', () => {
    const a = rig();
    a.series.observe(CHANGING);
    a.series.clear();
    assert.equal(a.timers.size, 0);
});

test('not visible: no retry until it is', () => {
    const a = rig({ visible: false });
    a.series.observe(CHANGING);
    a.fire();
    assert.equal(a.state.retries, 0, 'a hidden panel asks nothing');
    a.state.visible = true;
    a.series.observe(CHANGING);
    assert.equal(a.state.retries, 1, 'it asks once the panel is visible again');
});
