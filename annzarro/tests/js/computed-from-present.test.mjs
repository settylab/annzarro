/**
 * A plot is computed from the present state, always (static/js/utils/derived-sources.js): an edit is applied after the short pause
 * whatever it is estimated to cost, the old numbers are never given as the present ones while the new ones compute, and a newer edit
 * wins over an older answer that comes late. Every edit here is estimated at 30 s: such an edit once waited for a press of Update.
 *
 * Run:  node --test annzarro/tests/js/computed-from-present.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const DS = await import('../../../static/js/utils/derived-store.js');
const D = await import('../../../static/js/utils/derived-sources.js');
const { workUnderWay } = await import('../../../static/js/utils/settle-bus.js');
const { notFinal } = await import('../../../static/js/utils/load-scope.js');

const settle = () => new Promise((resolve) => setTimeout(resolve, 5));

/** One source whose recipe is a list of items; the server answers when the test says, and goes on after a cancel (as a scan stored by cell does). */
function world() {
    const asked = [];
    const api = {
        async estimate() { return { estimate: { seconds: 30, tier: 'auto', auto_max_s: 60, max_s: 600 } }; },
        compute(req) { return new Promise((resolve) => { asked.push({ req, resolve }); }); }
    };
    const store = DS.createDerivedStore({ api, isEmpty: (out) => !out.values });
    const timers = [];
    const src = { title: 'Groups', items: ['x'] };
    src.recipe = () => ({ items: [...src.items] });
    const sources = D.createDerivedSources({
        store,
        sources: { get: (id) => (id === 'G' ? src : null), off: () => false },
        context: () => ({ dataset: 'd.zarr', subset: null, cells: 2 }),
        kind: 'fake', thing: 'grouping',
        variantOf: (r) => ({ recipe: r }),
        hashOf: () => (v) => v.items.join(','),
        editHashOf: (r, hash) => hash(r),
        keyOf: ({ hash, dataset }) => `${hash}\u0001${dataset}`,
        countOf: (values) => values.codes.length,
        liveDelayMs: 10,
        setTimer: (fn, ms) => { const t = { fn, ms, off: false }; timers.push(t); return t; },
        clearTimer: (t) => { if (t) t.off = true; }
    });
    const seen = [];
    const handle = sources.watch('G', { consumer: { kind: 'plot', role: 'color' }, onChange: (s) => seen.push(s) });
    /** The server answers the request `i` with values that name it. */
    const answer = async (i) => { asked[i].resolve({ header: { n: 2 }, values: { codes: new Uint8Array(2).fill(i + 1) } }); await settle(); };
    /** An edit; `inPause` looks at the page before the pause is over. */
    const edit = async (items, inPause = () => {}) => {
        src.items = items;
        sources.sourceChanged('G');
        inPause();
        for (const t of timers.splice(0)) if (!t.off) await t.fn();       // the pause is over
        await settle();
    };
    return { asked, handle, seen, answer, edit };
}

/** The values a snapshot gives as the present ones: those of a 'ready' snapshot; null for any other state. */
const present = (snap) => (snap.state === 'ready' ? snap.values.codes[0] : null);

test('while a new computation runs, the old numbers are not given as the present ones, and nothing may be saved', async () => {
    const w = world();
    w.handle.read();
    await settle();
    await w.answer(0);
    assert.equal(present(w.handle.read()), 1, 'the first values are drawn');

    await w.edit(['x', 'y'], () => {
        assert.match(notFinal(), /Groups/, 'in the pause before the edit is applied nothing may be saved either');
        w.seen.length = 0;
    });
    assert.equal(w.asked.length, 2, 'the edit is computed after the pause, though it is estimated at 30 s');
    assert.deepEqual(w.asked[1].req.recipe.items, ['x', 'y']);
    const during = w.handle.read();
    assert.equal(present(during), null, `while it computes the snapshot is '${during.state}', not the old numbers as the present ones`);
    assert.equal(during.state, 'updating', 'the last drawing stays under the loading state');
    assert.deepEqual(w.seen.map(present).filter((v) => v !== null), [], 'no consumer was told the old numbers as the present ones');
    assert.ok(workUnderWay().some((why) => why.includes('Groups')), 'the computation is work under way');
    assert.match(notFinal(), /Groups/, 'Export, Copy and the CSV files wait for it');

    await w.answer(1);
    assert.equal(present(w.handle.read()), 2, 'then the new numbers');
    assert.equal(notFinal(), '', 'and they may be saved');
});

test('a newer edit wins over an older answer that comes late', async () => {
    const w = world();
    w.handle.read();
    await settle();
    await w.answer(0);
    await w.edit(['x', 'y']);                  // A: asked, not answered yet
    await w.edit(['x', 'y', 'z']);             // B: asked while A is still on its way
    assert.equal(w.asked.length, 3, 'the newer edit is asked for at once');
    assert.deepEqual(w.asked[2].req.recipe.items, ['x', 'y', 'z']);
    assert.equal(w.asked[1].req.signal.aborted, true, 'the older computation is cancelled');

    w.seen.length = 0;
    await w.answer(1);                         // A's answer comes all the same, late
    assert.equal(present(w.handle.read()), null, "the late answer of the older edit is not shown as the present numbers");
    assert.ok(workUnderWay().length > 0, 'the newer edit is still under way');
    await w.answer(2);
    assert.equal(present(w.handle.read()), 3, 'the newer edit is what is shown');
    assert.deepEqual([...new Set(w.seen.map(present).filter((v) => v !== null))], [3], 'no consumer was ever told the older numbers');
});
