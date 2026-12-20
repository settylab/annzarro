/**
 * When a headless export may take the figures: the verdict table, the settle bus, and the waiter that needs no timer.
 *
 * Run:  node --test annzarro/tests/js/headless-ready.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { settledVerdict, settled, noticeEnd } = await import('../../../static/js/utils/headless-ready.js');
const { onSettleChange, notifySettle, beginWork, reportWork, workUnderWay } = await import('../../../static/js/utils/settle-bus.js');
const { beginLoad, endLoad, loadsInFlight } = await import('../../../static/js/utils/load-scope.js');
const { debounced, restyleDone } = await import('../../../static/js/utils/view-point-style.js');

const drawn = { drawn: true, pending: false, terminal: null };
const base = (over = {}) => ({ opened: true, loadingDataset: false, noData: false, loads: 0, fonts: true, panels: { a: drawn }, ...over });

test('everything drawn and quiet is settled, with the panel ready', () => {
    const v = settledVerdict(base());
    assert.equal(v.settled, true);
    assert.deepEqual(v.panels, { a: { state: 'ready', message: '' } });
});

const WAITS = [
    ['the set is still being applied', { opened: false }, null],
    ['the dataset is loading', { loadingDataset: true }, null],
    ['loads are in flight', { loads: 2 }, null],
    ['the fonts are loading', { fonts: false }, null],
    ['a panel is not drawn', { panels: { a: { drawn: false, pending: false, terminal: null } } }, 'a'],
    ['an automatic size is pending', { panels: { a: { drawn: true, pending: true, terminal: null } } }, 'a']
];
for (const [name, over, panel] of WAITS) {
    test(`not settled while ${name}`, () => {
        const v = settledVerdict(base(over));
        assert.equal(v.settled, false);
        assert.ok(v.waiting.length >= 1);
        assert.equal(v.waiting[0].panel, panel);
    });
}

test('a panel that will not draw is final, with the text it shows', () => {
    for (const state of ['error', 'refused', 'question']) {
        const v = settledVerdict(base({ panels: { a: { drawn: false, pending: false, terminal: { state, message: `says ${state}` } }, b: drawn } }));
        assert.equal(v.settled, true);
        assert.deepEqual(v.panels.a, { state, message: `says ${state}` });
        assert.equal(v.panels.b.state, 'ready');
    }
});

test('a panel that says it is computing is waited for, and the wait names what it says', () => {
    const v = settledVerdict(base({ panels: { a: { drawn: false, pending: false, terminal: null, note: 'Counting 200 cells…' } } }));
    assert.equal(v.settled, false);
    assert.match(v.waiting[0].why, /Counting 200 cells/);
});

test('a load parked on a question does not hold the verdict, another load does', () => {
    const ask = { panels: { a: { drawn: false, pending: false, terminal: { state: 'question', message: 'Load all anyway?' } } } };
    assert.equal(settledVerdict(base({ ...ask, loads: 1, asking: 1 })).settled, true);
    assert.equal(settledVerdict(base({ ...ask, loads: 2, asking: 1 })).settled, false);
});

test('no data: every panel is reported nodata and nothing is awaited', () => {
    const v = settledVerdict(base({ noData: true, loads: 3, panels: { a: { drawn: false, pending: false, terminal: null } } }));
    assert.equal(v.settled, true);
    assert.equal(v.panels.a.state, 'nodata');
});

test('the settle bus: listeners are called, stop when unsubscribed, and one that throws does not stop the others', () => {
    let calls = 0;
    const originalWarn = console.warn;
    console.warn = () => {};
    const stopBad = onSettleChange(() => { throw new Error('bad'); });
    const stop = onSettleChange(() => { calls += 1; });
    try {
        notifySettle();
        assert.equal(calls, 1);
        stop();
        notifySettle();
        assert.equal(calls, 1);
    } finally {
        stopBad();
        console.warn = originalWarn;
    }
});

test('the end of a load, and of a debounced style pass, notify', async () => {
    let n = 0;
    const stop = onSettleChange(() => { n += 1; });
    try {
        const host = {};
        const signal = beginLoad(host, 'plot');
        assert.equal(loadsInFlight(), 1);
        const before = n;
        endLoad(host, signal);
        assert.ok(n > before, 'endLoad notifies');
        assert.equal(loadsInFlight(), 0);

        const ran = [];
        const call = debounced(() => ran.push(1), 1);
        const mark = n;
        call.cancel();
        assert.equal(n, mark, 'cancel with nothing waiting is no change');
        call();
        call.cancel();
        assert.equal(n, mark + 1, 'cancel of a waiting call notifies');
        const gd = { __azRestyling: 1 };
        const atRestyle = n;
        restyleDone(gd);
        assert.equal(gd.__azRestyling, 0);
        assert.equal(n, atRestyle + 1, 'the end of a restyle notifies');
        call();
        await new Promise((resolve) => { const s = onSettleChange(() => { s(); resolve(); }); });
        assert.deepEqual(ran, [1]);
        assert.ok(n >= mark + 3, 'the run notifies after it ran');
    } finally {
        stop();
    }
});

function harness(initial) {
    let facts = initial;
    const listeners = new Set();
    let frames = 0;
    return {
        set(next) { facts = next; },
        notify() { for (const fn of [...listeners]) fn(); },
        frames: () => frames,
        listeners: () => listeners.size,
        deps: {
            facts: () => facts,
            subscribe: (fn) => { listeners.add(fn); return () => listeners.delete(fn); },
            frame: async () => { frames += 1; }
        }
    };
}

test('settled() resolves at once when the figures are final, after two frames', async () => {
    const h = harness(base());
    const panels = await settled(['a'], h.deps);
    assert.equal(panels.a.state, 'ready');
    assert.equal(h.frames(), 2);
    assert.equal(h.listeners(), 0, 'it unsubscribes');
});

test('settled() waits for the page to say so, and no longer', async () => {
    const h = harness(base({ loads: 1 }));
    let done = false;
    const run = settled(['a'], h.deps).then((p) => { done = true; return p; });
    await Promise.resolve();
    await Promise.resolve();
    assert.equal(done, false);
    h.notify();                       // a change that leaves it unsettled
    await Promise.resolve();
    assert.equal(done, false);
    h.set(base());
    h.notify();
    assert.equal((await run).a.state, 'ready');
});

test('settled() looks again when a restyle starts during the two frames', async () => {
    const h = harness(base());
    let first = true;
    h.deps.frame = async () => {
        if (first) { first = false; h.set(base({ panels: { a: { drawn: true, pending: true, terminal: null } } })); }
    };
    let done = false;
    const run = settled(['a'], h.deps).then((p) => { done = true; return p; });
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(done, false, 'the pending restyle holds it');
    h.set(base());
    h.notify();
    assert.equal((await run).a.state, 'ready');
});

test('settled() rejects with what it was waiting for when its deadline passes', async () => {
    const h = harness(base({ loads: 1, panels: { a: { drawn: false, pending: false, terminal: null } } }));
    let timeUp;
    h.deps.deadline = new Promise((resolve) => { timeUp = resolve; });
    const run = settled(['a'], h.deps);
    timeUp();
    await assert.rejects(run, (e) => e.late === true && e.waiting.some((w) => w.panel === 'a') && e.waiting.some((w) => /load/.test(w.why)));
    assert.equal(h.listeners(), 0);
});

test('a notice is work to wait for or an end, by its kind', () => {
    for (const kind of ['idle', 'estimating', 'queued', 'computing', 'updating', 'building', 'drawing']) {
        assert.equal(noticeEnd(kind), null, kind);
    }
    assert.equal(noticeEnd('cancelled'), 'cancelled');
    assert.equal(noticeEnd('failed'), 'error');
    assert.equal(noticeEnd('error'), 'error');
    assert.equal(noticeEnd('ask'), 'question');
    assert.equal(noticeEnd('awaiting'), 'question', 'a computation that asks first is not started by an export');
    assert.equal(noticeEnd('refused'), 'refused');
    assert.equal(noticeEnd('stopped'), 'refused');
    assert.equal(noticeEnd('nolayer'), 'nodata');
    assert.equal(noticeEnd(''), 'nodata');
});

test('work under way on the page holds the verdict, by its own words, until it ends', () => {
    const v = settledVerdict(base({ work: ['new values of Grouping 1'] }));
    assert.equal(v.settled, false);
    assert.deepEqual(v.waiting, [{ panel: null, why: 'new values of Grouping 1' }]);
    assert.equal(settledVerdict(base({ work: [] })).settled, true);
});

test('the list of work: one piece, a module that reports its own, each ended once and told', () => {
    let told = 0;
    const stop = onSettleChange(() => { told++; });
    const before = workUnderWay();
    const end = beginWork('a draw');
    const same = beginWork('a draw');
    let mine = ['an answer'];
    const quiet = reportWork(() => mine);
    assert.deepEqual(workUnderWay().filter((w) => !before.includes(w)), ['a draw', 'an answer']);
    end(); end();
    assert.equal(told, 1, 'a second end is none');
    assert.ok(workUnderWay().includes('a draw'), 'the other draw goes on');
    same();
    mine = [];
    assert.deepEqual(workUnderWay(), before);
    quiet();
    stop();
});
