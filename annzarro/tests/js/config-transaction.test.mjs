/**
 * A transaction of a panel's configuration (A5 V0, utils/config-transaction.js): a gesture of many previews that is one undo step.
 * Previews push no step and tell nobody; commit pushes one whose `before` is the configuration at begin; cancel restores; a commit of
 * an unchanged configuration pushes none; a change from outside cancels the open transaction; each preview is drawn once at a time,
 * the newest value winning, and the last one always lands.
 *
 * Run:  node --test annzarro/tests/js/config-transaction.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { createTransactions } = await import('../../../static/js/utils/config-transaction.js');

/** A panel in miniature: a configuration, an undo list, a log of what was drawn and what the panel was told. */
function panel({ drawMs = 0, budgetMs, settleMs } = {}) {
    const p = { config: { color: { max: 5 } }, steps: [], drawn: [], told: [], clock: 0, running: 0, overlap: 0, timers: [] };
    p.fire = () => { const t = p.timers.filter((x) => x.fn).pop(); if (t) { const fn = t.fn; t.fn = null; fn(); } };
    const now = () => p.clock;
    p.tx = createTransactions({
        get: () => p.config, set: (c) => { p.config = c; },
        normalize: (next) => JSON.parse(JSON.stringify(next)),
        push: (label, before) => p.steps.push({ label, before: JSON.stringify(before) }),
        draw: async () => {
            p.running++;
            p.overlap = Math.max(p.overlap, p.running);
            p.drawn.push(JSON.stringify(p.config));
            await Promise.resolve();
            p.clock += drawMs;
            p.running--;
        },
        finish: (info) => p.told.push(info),
        now, after: () => Promise.resolve(),
        ...(budgetMs !== undefined ? { budgetMs } : {}), ...(settleMs !== undefined ? { settleMs } : {}),
        setTimer: (fn, ms) => { p.timers.push({ fn, ms }); return p.timers.length; }, clearTimer: (h) => { if (p.timers[h - 1]) p.timers[h - 1].fn = null; }
    });
    return p;
}
const withMax = (max) => ({ color: { max } });

test('previews make no step and tell nobody; commit makes one step whose before is the configuration at begin', async () => {
    const p = panel();
    const tx = p.tx.begin('color maximum');
    for (const v of [6, 7, 8, 9]) tx.preview(withMax(v));
    assert.deepEqual(p.config, withMax(9));
    assert.equal(p.steps.length, 0);
    assert.equal(p.told.length, 0);
    await p.tx.settled();
    assert.equal(tx.commit(), true);
    assert.equal(p.steps.length, 1);
    assert.equal(p.steps[0].label, 'color maximum');
    assert.deepEqual(JSON.parse(p.steps[0].before), withMax(5));
    assert.equal(p.told.length, 1);
    assert.equal(p.tx.active(), false);
});

test('the last preview drew the committed configuration, so the commit asks for no second draw; before it landed it does', async () => {
    const p = panel();
    let tx = p.tx.begin('a');
    tx.preview(withMax(7));
    await p.tx.settled();
    tx.commit();
    assert.deepEqual(p.told, [{ drawn: true }]);
    tx = p.tx.begin('b');
    tx.preview(withMax(8));
    tx.commit();                                // committed before the preview was drawn
    assert.deepEqual(p.told[1], { drawn: false });
});

test('cancel restores the configuration and draws it, with no step', async () => {
    const p = panel();
    const tx = p.tx.begin('x');
    tx.preview(withMax(9));
    await p.tx.settled();
    assert.equal(tx.cancel(), true);
    assert.deepEqual(p.config, withMax(5));
    assert.equal(p.steps.length, 0);
    assert.equal(p.told.length, 0);
    assert.equal(p.drawn[p.drawn.length - 1], JSON.stringify(withMax(5)), 'the plot shows it again');
});

test('a commit of a configuration that is what it was makes no step', async () => {
    const p = panel();
    const tx = p.tx.begin('x');
    tx.preview(withMax(9));
    tx.preview(withMax(5));
    await p.tx.settled();
    assert.equal(tx.commit(), false);
    assert.equal(p.steps.length, 0);
    assert.equal(p.told.length, 0);
});

test('a change from outside cancels the open transaction; so does beginning another', async () => {
    const p = panel();
    const tx = p.tx.begin('x');
    tx.preview(withMax(9));
    assert.equal(p.tx.cancel(), true);
    assert.deepEqual(p.config, withMax(5));
    assert.equal(tx.preview(withMax(3)), false, 'a closed transaction takes no preview');
    assert.equal(tx.commit(), false);
    assert.equal(p.steps.length, 0);
    const first = p.tx.begin('first');
    first.preview(withMax(6));
    const second = p.tx.begin('second');
    assert.deepEqual(p.config, withMax(5), 'the first was cancelled');
    assert.equal(first.commit(), false);
    assert.equal(p.tx.active(), true);
    second.cancel();
    assert.equal(p.tx.active(), false);
});

test('never two draws at once, the newest preview wins, and the last value always lands', async () => {
    const p = panel();
    const tx = p.tx.begin('x');
    for (let v = 1; v <= 40; v++) tx.preview(withMax(v));
    await p.tx.settled();
    assert.equal(p.overlap, 1);
    assert.equal(p.drawn[p.drawn.length - 1], JSON.stringify(withMax(40)));
    assert.ok(p.drawn.length < 40, 'previews that were waiting were folded into the newest');
});

test('the draw time is the median of the last three previews', async () => {
    const p = panel({ drawMs: 10 });
    assert.equal(p.tx.drawMs(), null);
    const tx = p.tx.begin('x');
    for (let v = 1; v <= 5; v++) { tx.preview(withMax(v)); await p.tx.settled(); }
    assert.equal(p.tx.drawMs(), 10);
});

test('a slow plot is drawn on a pause: previews set the configuration and wait; the pause draws the newest one', async () => {
    const p = panel({ drawMs: 400 });                       // every draw takes 400 ms, over the 150 ms budget
    let tx = p.tx.begin('x');
    tx.preview(withMax(6));                                  // the first draw is live: nothing is known yet
    await p.tx.settled();
    assert.equal(p.drawn.length, 1);
    assert.equal(tx.mode(), 'settle', 'the draw took longer than the budget');
    for (const v of [7, 8, 9]) tx.preview(withMax(v));
    assert.equal(p.drawn.length, 1, 'no draw while the gesture moves');
    assert.deepEqual(p.config, withMax(9));
    assert.equal(p.timers.filter((t) => t.fn).length, 1, 'one pause is pending, the newest');
    assert.equal(p.timers[p.timers.length - 1].ms, 120);
    p.fire();
    await p.tx.settled();
    assert.equal(p.drawn[p.drawn.length - 1], JSON.stringify(withMax(9)));
});

test('a fast plot follows the gesture, and a plot that starts in settle (3D) is live once a draw came in under the budget', async () => {
    const fast = panel({ drawMs: 10 });
    const live = fast.tx.begin('x');
    live.preview(withMax(6));
    await fast.tx.settled();
    live.preview(withMax(7));
    await fast.tx.settled();
    assert.equal(live.mode(), 'live');
    assert.equal(fast.drawn.length, 2);
    const three = panel({ drawMs: 10 });
    const tx = three.tx.begin('x', { settle: true });
    assert.equal(tx.mode(), 'settle', 'no draw is known yet');
    tx.preview(withMax(6));
    assert.equal(three.drawn.length, 0);
    three.fire();
    await three.tx.settled();
    assert.equal(tx.mode(), 'live', 'its first draw came in under the budget');
});

test('a commit in settle draws what the pause had not, and a cancel stops the pause', async () => {
    const p = panel({ drawMs: 400 });
    let tx = p.tx.begin('x');
    tx.preview(withMax(6));
    await p.tx.settled();
    tx.preview(withMax(8));
    assert.equal(tx.commit(), true);
    assert.deepEqual(p.told[p.told.length - 1], { drawn: false }, 'the panel draws it');
    tx = p.tx.begin('y');
    tx.preview(withMax(3));
    tx.cancel();
    assert.equal(p.timers.filter((t) => t.fn).length, 0, 'no pause left to draw a cancelled value');
});
