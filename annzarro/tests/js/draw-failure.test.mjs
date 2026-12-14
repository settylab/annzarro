/**
 * A drawing that throws must end "computing" and say so (utils/draw-failure.js): a guarded paint keeps the failure until a draw that
 * ran succeeds. The shared consumer's side (it tells the panel what its `onChange` threw) is in derived-sources.test.mjs.
 *
 * Run:  node --test annzarro/tests/js/draw-failure.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });
const { createDrawFailure, drawFailureText } = await import('../../../static/js/utils/draw-failure.js');

const quiet = async (fn) => { const log = console.error; const seen = []; console.error = (...a) => seen.push(a); try { return await fn(seen); } finally { console.error = log; } };

test('a draw that throws is a failure with a short notice, the details in the console, and the notice goes with a draw that ran', async () => {
    await quiet((seen) => {
        let shown = 0;
        let ran = 0;
        const fail = createDrawFailure({ what: 'The plot', id: 'p1', show: () => { shown++; } });
        assert.equal(fail.say(), null);
        fail.guard(() => { ran++; throw new Error('The reply is needed here: the edges of this binning come from the data.\n    at binCount'); }, () => ran);
        assert.equal(shown, 1);
        assert.equal(fail.say().state, 'failed');
        assert.equal(fail.say().text, 'The plot could not be drawn: The reply is needed here: the edges of this binning come from the data. The details are in the browser console.');
        assert.deepEqual(fail.say().actions, []);
        assert.equal(seen.length, 1, 'the details are logged');
        // a paint that did not draw again (nothing changed) keeps the notice; one that drew clears it
        fail.guard(() => {}, () => ran);
        assert.equal(fail.say().state, 'failed');
        fail.guard(() => { ran++; }, () => ran);
        assert.equal(fail.say(), null);
    });
});

test('a notice that cannot be drawn either does not throw out of the failure', async () => {
    await quiet((seen) => {
        const fail = createDrawFailure({ what: 'The grouping', id: 'g', show: () => { throw new Error('no dom'); } });
        assert.doesNotThrow(() => fail.guard(() => { throw new Error('boom'); }));
        assert.equal(seen.length, 2);
        assert.equal(drawFailureText('The grouping', null), 'The grouping could not be drawn: unknown error. The details are in the browser console.');
    });
});
