// The page's own discard of a proposal that could not be left gives way to what the user opens (agents/switch-wait.js createGiveWay).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createGiveWay } from '../../../static/js/agents/switch-wait.js';

const settle = async () => { for (let i = 0; i < 20; i += 1) await Promise.resolve(); };

function setUp(t) {
    t.mock.timers.enable({ apis: ['setTimeout', 'Date'] });
    const page = { preview: { proposal: { id: 'p' }, stuck: true }, leaving: false, discards: 0 };
    const way = createGiveWay({ shown: () => page.preview, leaving: () => page.leaving, discard: async () => { page.discards += 1; page.preview = null; } });
    const pass = async (ms) => { for (let done = 0; done < ms; done += 100) { t.mock.timers.tick(100); await settle(); } };
    return { page, way, pass };
}

test('it waits for each view on its way, and is done where none of them came', async (t) => {
    const { page, way, pass } = setUp(t);
    const first = way.hold(), second = way.hold();
    way.unasked({});
    first();
    first();      // told twice: counted once
    await pass(5000);
    assert.equal(page.discards, 0, 'the second is on its way still');
    second();
    await pass(200);
    assert.equal(page.discards, 1);
});

test('nothing is left to discard once the view of the user stands', async (t) => {
    const { page, way, pass } = setUp(t);
    const gone = way.hold();
    way.unasked({});
    page.preview = null;
    gone();
    await pass(1000);
    assert.equal(page.discards, 0);
});

test('the wait has an end', async (t) => {
    const { page, way, pass } = setUp(t);
    way.hold();
    way.unasked({});
    await pass(29000);
    assert.equal(page.discards, 0);
    await pass(2000);
    assert.equal(page.discards, 1);
});

test('one on screen is discarded at once, and one that comes back after a lock is discarded then', async (t) => {
    const { page, way, pass } = setUp(t);
    page.preview = { proposal: { id: 'p' } };
    way.unasked({});
    assert.equal(page.discards, 1);
    page.leaving = true;
    way.unasked({});
    page.preview = { proposal: { id: 'p' }, stuck: true };
    page.leaving = false;
    const before = page.discards;
    await pass(200);
    assert.equal(page.discards, before + 1);
});
