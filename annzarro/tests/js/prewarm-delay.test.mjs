/**
 * The name-index prewarm (data-manager.js prewarmCellNames) waits 5 s after a large draw and asks the server only when the
 * dataset is still the one it was called for: the server builds the index for up to about 30 s.
 *
 * Run:  node --test annzarro/tests/js/prewarm-delay.test.mjs
 */
import test, { mock } from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.document = { addEventListener() {}, getElementById: () => null };

const { prewarmWhenCurrent, PREWARM_DELAY_MS } = await import('../../../static/js/data-manager.js');

test('no request before 5 s, one when the dataset is still current', async () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        assert.equal(PREWARM_DELAY_MS, 5000);
        let sent = 0;
        const done = prewarmWhenCurrent({ key: 'a#1', current: () => 'a#1', send: () => { sent++; } });
        mock.timers.tick(4999);
        await Promise.resolve();
        assert.equal(sent, 0, 'nothing before the wait is over');
        mock.timers.tick(1);
        assert.equal(await done, true);
        assert.equal(sent, 1);
    } finally { mock.timers.reset(); }
});

test('none when the dataset changed meanwhile', async () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        let now = 'a#1', sent = 0;
        const done = prewarmWhenCurrent({ key: 'a#1', current: () => now, send: () => { sent++; } });
        now = 'b#2';
        mock.timers.tick(5000);
        assert.equal(await done, false);
        assert.equal(sent, 0);
        // back on the first dataset (a new generation): that is a new key and prewarms on its own
        const again = prewarmWhenCurrent({ key: 'a#3', current: () => 'a#3', send: () => { sent++; } });
        mock.timers.tick(5000);
        assert.equal(await again, true);
        assert.equal(sent, 1);
    } finally { mock.timers.reset(); }
});
