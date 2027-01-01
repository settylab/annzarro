/** Whether the page began to go since the user last acted, also on a computer that slept: performance.now() may stand still then, the wall clock goes on. */
import test from 'node:test';
import assert from 'node:assert/strict';

const page = globalThis.window = new EventTarget();
const { leftSinceAct } = await import('../../../static/js/utils/page-leaving.js');
const pause = (ms) => new Promise((done) => setTimeout(done, ms));

for (const [name, behind] of [['the two clocks agree', 0], ['the computer slept for an hour', 3600e3], ['the wall clock was set back', -3600e3]]) {
    test(`an act before the page goes, and one after it: ${name}`, async () => {
        const own = Date.now;
        Date.now = () => own() + behind;
        try {
            const act = Date.now();
            await pause(5);
            assert.equal(leftSinceAct(act), false, 'the page stands');
            page.dispatchEvent(new Event('beforeunload'));
            await pause(5);
            assert.equal(leftSinceAct(act), true, 'the page went after the act');
            assert.equal(leftSinceAct(Date.now()), false, 'who stayed and acts again is judged as ever');
        } finally { Date.now = own; }
    });
}
