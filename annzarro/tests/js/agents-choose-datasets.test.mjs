// The question that allows an agent, asked until it is answered (static/js/agents/choose-datasets.js).
//
// Run: `node --test annzarro/tests/js/agents-choose-datasets.test.mjs` (node >= 18).
import test from 'node:test';
import assert from 'node:assert/strict';
import { allowWithDatasets } from '../../../static/js/agents/choose-datasets.js';

const OPEN = [{ path: '/d/a.zarr', label: 'a.zarr' }];
const settle = () => new Promise((resolve) => setImmediate(resolve));
const held = () => { let give; const promise = new Promise((resolve) => { give = resolve; }); return { promise, give }; };

/** A question whose dialog and whose server the test answers. */
function question(over = {}) {
    const asks = [], sends = [];
    const done = allowWithDatasets(OPEN, {
        still: () => true,
        again: async () => ({}),
        ask: (kept) => { const h = held(); asks.push({ kept, answer: h.give }); return h.promise; },
        send: (answer) => { const h = held(); sends.push({ answer, reply: h.give }); return h.promise; },
        ...over,
    });
    return { asks, sends, done };
}
const yes = { datasets: ['/d/a.zarr'], seeView: false };

test('no second question while one is asked, but at once while an answer is on its way', async () => {
    const first = question();
    const early = question();
    await early.done;
    assert.equal(early.asks.length, 0);
    first.asks[0].answer(yes);
    await settle();
    const second = question();
    assert.equal(second.asks.length, 1, 'the server has not answered the first yet');
    first.sends[0].reply(null);
    await first.done;
    const third = question();
    assert.equal(third.asks.length, 0, 'the second still stands');
    second.asks[0].answer(null);
    await second.done;
});

test('a refused answer comes back only when the question the user went on to is over', async () => {
    const first = question();
    first.asks[0].answer(yes);
    await settle();
    const second = question();
    first.sends[0].reply(['/d/a.zarr']);
    await settle();
    assert.equal(first.asks.length, 1, 'not over the second');
    second.asks[0].answer(null);
    await second.done;
    await settle();
    assert.equal(first.asks.length, 2);
    assert.equal(first.asks[1].kept.datasets[0].off, true);
    assert.match(first.asks[1].kept.note, /a\.zarr cannot be opened/);
    first.asks[1].answer(null);
    await first.done;
});

test('what is gone is not asked about again, nor on a page that was locked', async () => {
    for (const over of [{ again: async () => null }, { still: () => false }]) {
        const one = question(over);
        one.asks[0].answer(yes);
        await settle();
        if (one.sends.length) one.sends[0].reply(['/d/a.zarr']);
        await one.done;
        assert.equal(one.asks.length, 1);
    }
    const next = question();
    assert.equal(next.asks.length, 1, 'the turn was given back');
    next.asks[0].answer(null);
    await next.done;
});
