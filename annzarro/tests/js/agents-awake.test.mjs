/** A time that does not count while the page stands still (static/js/agents/awake.js). */
import test from 'node:test';
import assert from 'node:assert/strict';
import { afterAwake, sinceAwake } from '../../../static/js/agents/awake.js';

const later = (ms) => new Promise((done) => setTimeout(done, ms));
const standStill = (ms) => { const end = performance.now() + ms; while (performance.now() < end); };

test('what arrived while the page stood still is taken in before the time is over', async () => {
    const order = [];
    const cancel = afterAwake(700, () => order.push('over'));
    setTimeout(() => { setTimeout(() => { order.push('answer'); cancel(); }, 20); standStill(1500); }, 10);
    await later(2300);
    assert.deepEqual(order, ['answer']);
});

test('without an answer the time ends all the same, and not before it has passed awake', async () => {
    const began = performance.now();
    let over = 0;
    afterAwake(700, () => { over = performance.now() - began; });
    setTimeout(() => standStill(1500), 10);
    await later(3200);
    assert.ok(over >= 1500 + 300, `${over} ms`);
});

test('how long ago something was leaves a standstill out, also where it is asked before anything else has run', async () => {
    const press = sinceAwake(700);
    assert.equal(press.ms(), 700, 'nothing was yet');
    press.begin();
    standStill(1500);
    assert.ok(press.ms() < 300, `${press.ms()} ms, asked at once`);
    let there = null;
    setTimeout(() => { there = press.ms() < 700; }, 0);
    await later(50);
    assert.equal(there, true, 'what waited meanwhile is taken in first');
    await later(1100);
    assert.equal(press.ms(), 700, 'awake it goes by');
});

test('it is over after its time awake, and begins anew each time', async () => {
    const press = sinceAwake(700);
    press.begin();
    await later(400);
    press.begin();
    await later(400);
    assert.ok(press.ms() < 700, `${press.ms()} ms after the second`);
    await later(600);
    assert.equal(press.ms(), 700);
});
