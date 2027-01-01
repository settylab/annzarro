/**
 * The generic derived-value store (static/js/utils/derived-store.js): the
 * byte-budget cache, jobs, estimate, tiers and states of score-store.js made
 * independent of what a value is. These tests use a second kind of value (a
 * grouping's codes plus moments: mixed typed arrays) and check that the page's
 * one limiter is shared by stores of different kinds.
 *
 * Run:  node --test annzarro/tests/js/derived-store.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const D = await import('../../../static/js/utils/derived-store.js');

const settle = () => new Promise(resolve => setTimeout(resolve, 5));

/** A fake grouping server: every compute waits for `finish(i)`. */
function fakeApi({ tier = 'auto' } = {}) {
    const calls = { estimate: [], compute: [] };
    const waiting = [];
    return {
        calls,
        api: {
            async estimate(req) {
                calls.estimate.push(req);
                return { estimate: { seconds: 1, tier, auto_max_s: 60, max_s: 600 } };
            },
            compute(req) {
                calls.compute.push(req);
                return new Promise((resolve, reject) => {
                    waiting.push({ req, resolve, reject });
                    req.signal.addEventListener('abort', () =>
                        reject(Object.assign(new Error('Aborted'), { name: 'AbortError' })));
                });
            }
        },
        finish(i, values, header = {}) { waiting[i].resolve({ header, values }); },
        fail(i, error) { waiting[i].reject(error); }
    };
}

/** codes (Uint32, 4 bytes a cell) plus moments (Float64, 8 bytes a value) plus plain level names. */
const grouping = (cells, moments = 2) => ({
    codes: new Uint32Array(cells),
    moments: new Float64Array(moments),
    levels: ['a', 'b']
});
const spec = (hash, extra = {}) => ({ recipe: { hash }, dataset: 'd', subset: null, hash, ...extra });
const owner = () => ({ visible: () => true });

test('bytesOf counts every typed array of a mixed value, and nothing else', () => {
    assert.equal(D.bytesOf(new Float32Array(10)), 40);
    assert.equal(D.bytesOf(grouping(100, 3)), 400 + 24);
    assert.equal(D.bytesOf({ a: [new Uint8Array(5), new Int16Array(2)], b: 'text' }), 9);
    assert.equal(D.bytesOf(null), 0);
});

test('a store of mixed values keeps them whole and evicts by their total bytes', async () => {
    const fake = fakeApi();
    const store = D.createDerivedStore({ api: fake.api, budget: 1000 });
    const o = owner();
    for (const [i, name] of ['k1', 'k2', 'k3'].entries()) {
        store.attach(name, spec(name), o);
        await settle();
        fake.finish(i, grouping(100, 2));       // 416 bytes each
        await settle();
    }
    assert.equal(store.snapshot('k3').state, 'ready');
    assert.ok(store.snapshot('k3').values.codes instanceof Uint32Array);
    assert.ok(store.snapshot('k3').values.moments instanceof Float64Array);
    assert.deepEqual(store.snapshot('k3').values.levels, ['a', 'b']);
    assert.ok(store.cache.bytes <= 1000);
    assert.equal(store.cache.size, 2);
    assert.equal(store.cache.has('k1'), false);
    assert.equal(store.stats().evictions, 1);
});

test('a value larger than the whole budget is handed to the draw and not stored', async () => {
    const fake = fakeApi();
    const store = D.createDerivedStore({ api: fake.api, budget: 100 });
    const seen = [];
    store.on((key, snap) => seen.push(snap));
    store.attach('big', spec('big'), owner());
    await settle();
    fake.finish(0, grouping(1000));
    await settle();
    assert.equal(store.cache.size, 0);
    assert.equal(store.cache.bytes, 0);
    // the cache holds nothing, so the entry is the job's to hand over: the ready snapshot has no values
    assert.ok(seen.some(snap => snap.state === 'ready'));
});

test('one request for however many dependants, and the last one leaving aborts it', async () => {
    const fake = fakeApi();
    const store = D.createDerivedStore({ api: fake.api });
    const a = owner();
    const b = owner();
    store.attach('k', spec('k'), a);
    store.attach('k', spec('k'), b);
    await settle();
    assert.equal(fake.calls.compute.length, 1);
    store.detach('k', a);
    assert.equal(fake.calls.compute[0].signal.aborted, false);
    store.detach('k', b);
    assert.equal(fake.calls.compute[0].signal.aborted, true);
});

test('an empty value settles as noscore with the store\'s own wording', async () => {
    const fake = fakeApi();
    const store = D.createDerivedStore({
        api: fake.api, isEmpty: (out) => !out.values.codes.length, emptyMessage: 'No groups could be made.'
    });
    store.attach('k', spec('k'), owner());
    await settle();
    fake.finish(0, grouping(0));
    await settle();
    const snap = store.snapshot('k');
    assert.equal(snap.state, 'noscore');
    assert.equal(snap.message, 'No groups could be made.');
});

test('a refusal reason is the store\'s to name', async () => {
    const fake = fakeApi();
    const store = D.createDerivedStore({ api: fake.api, refusalReason: 'grouping_too_expensive' });
    store.attach('k', spec('k'), owner());
    await settle();
    fake.fail(0, Object.assign(new Error('too much'), { status: 413, reason: 'grouping_too_expensive', estimate: { tier: 'refused' } }));
    await settle();
    assert.equal(store.snapshot('k').state, 'refused');
});

test('a size cap the route refused (422 with its figures) is a refusal that keeps them, not a failure with Retry', async () => {
    const fake = fakeApi();
    const store = D.createDerivedStore({ api: fake.api, refusalReason: 'groups_too_expensive' });
    store.attach('k', spec('k'), owner());
    await settle();
    fake.fail(0, Object.assign(new Error('Partitioning 3 has 46 levels; a 2d grid takes 8 there.'),
        { status: 422, reason: 'too_many_levels', figures: { count: 46, limit: 8, axis: 2, mode: '2d' } }));
    await settle();
    const snap = store.snapshot('k');
    assert.equal(snap.state, 'refused');
    assert.equal(snap.reason, 'too_many_levels');
    assert.deepEqual(snap.header.refused, { reason: 'too_many_levels', count: 46, limit: 8, axis: 2, mode: '2d',
        message: 'Partitioning 3 has 46 levels; a 2d grid takes 8 there.' });
    // a 422 of another reason, or without figures, stays a failure
    const other = fakeApi();
    const s2 = D.createDerivedStore({ api: other.api, refusalReason: 'groups_too_expensive' });
    s2.attach('k', spec('k'), owner());
    await settle();
    other.fail(0, Object.assign(new Error('bad'), { status: 422, reason: 'too_many_levels' }));
    await settle();
    assert.equal(s2.snapshot('k').state, 'failed');
});

test('an estimate in the refused tier is refused at once: the estimate is the only request, nothing is computed', async () => {
    const fake = fakeApi({ tier: 'refused' });
    const store = D.createDerivedStore({ api: fake.api, refusalReason: 'groups_too_expensive' });
    store.attach('k', spec('k'), owner());
    await settle();
    await settle();
    const snap = store.snapshot('k');
    assert.equal(snap.state, 'refused');
    assert.equal(snap.reason, 'groups_too_expensive');
    assert.equal(snap.estimate.tier, 'refused');
    assert.equal(fake.calls.estimate.length, 1);
    assert.equal(fake.calls.compute.length, 0, 'no compute request: the 413 would only say what the estimate said');
    assert.equal(snap.message, 'The limit is 10 minutes. Use fewer genes or groups, or a subset.');
});

test('a job attached from inside a notification of the store (a consumer changing its option) is started, never left idle', async () => {
    const fake = fakeApi();
    const store = D.createDerivedStore({ api: fake.api });
    const o = owner();
    let moved = false;
    store.on((key) => {
        // the consumer of 'a' moves to 'b' the moment 'a' starts: synchronously, while the store is starting its jobs
        if (key === 'a' && store.snapshot('a').state === 'estimating' && !moved) {
            moved = true;
            store.detach('a', o);
            store.attach('b', spec('b'), o);
        }
    });
    store.attach('a', spec('a'), o);
    await settle();
    await settle();
    assert.ok(moved);
    assert.notEqual(store.snapshot('b').state, 'idle', 'the job attached during the notification was started');
    assert.deepEqual(fake.calls.estimate.map((r) => r.recipe.hash).sort(), ['a', 'b']);
});

test('createLimiter: takes up to max, refuses beyond, and tells waiters on release', () => {
    const limiter = D.createLimiter(2);
    let told = 0;
    limiter.onFree(() => { told++; });
    assert.equal(limiter.tryTake(), true);
    assert.equal(limiter.tryTake(), true);
    assert.equal(limiter.tryTake(), false);
    assert.equal(limiter.active, 2);
    limiter.release();
    assert.equal(limiter.active, 1);
    assert.equal(told, 1);
    assert.equal(limiter.tryTake(), true);
});

test('one limiter across two stores of different kinds never runs more than its max', async () => {
    const limiter = D.createLimiter(2);
    const one = fakeApi();
    const two = fakeApi();
    const scores = D.createDerivedStore({ api: one.api, limiter });
    const groups = D.createDerivedStore({ api: two.api, limiter });
    const o = owner();
    scores.attach('s1', spec('s1'), o);
    scores.attach('s2', spec('s2'), o);
    groups.attach('g1', spec('g1'), o);
    groups.attach('g2', spec('g2'), o);
    await settle();
    assert.equal(one.calls.compute.length + two.calls.compute.length, 2);
    assert.equal(limiter.active, 2);
    // finishing a job in one store starts the waiting job of the other as well as its own
    one.finish(0, new Float32Array(3));
    await settle();
    assert.equal(limiter.active, 2);
    assert.equal(one.calls.compute.length + two.calls.compute.length, 3);
    // drain
    for (let i = 0; i < 4; i++) {
        for (const [fake, n] of [[one, one.calls.compute.length], [two, two.calls.compute.length]]) {
            for (let j = 0; j < n; j++) { try { fake.finish(j, new Float32Array(3)); } catch { /* done */ } }
        }
        await settle();
    }
    assert.equal(limiter.active, 0);
    assert.equal(one.calls.compute.length + two.calls.compute.length, 4);
});

test('a store gives its slot back when its job is aborted, failed or finished', async () => {
    const limiter = D.createLimiter(1);
    const fake = fakeApi();
    const store = D.createDerivedStore({ api: fake.api, limiter });
    const o = owner();
    store.attach('a', spec('a'), o);
    store.attach('b', spec('b'), o);
    await settle();
    assert.equal(limiter.active, 1);
    store.cancel('a');
    await settle();
    assert.equal(limiter.active, 1);       // b took it
    assert.equal(fake.calls.compute.length, 2);
    fake.fail(1, Object.assign(new Error('boom'), { status: 500 }));
    await settle();
    assert.equal(limiter.active, 0);
});

test('without a limiter the store makes its own of maxActive', async () => {
    const fake = fakeApi();
    const store = D.createDerivedStore({ api: fake.api, maxActive: 1 });
    const o = owner();
    store.attach('a', spec('a'), o);
    store.attach('b', spec('b'), o);
    await settle();
    assert.equal(fake.calls.compute.length, 1);
});

test('Cancel on a job that has not started (no dependant on screen) ends it: nothing stays waiting', async () => {
    const fake = fakeApi();
    const store = D.createDerivedStore({ api: fake.api });
    const hidden = { visible: () => false };
    store.attach('a', spec('a'), hidden);
    await settle();
    assert.equal(store.snapshot('a').state, 'idle', 'no request goes out for a job nobody can see');
    assert.equal(fake.calls.estimate.length + fake.calls.compute.length, 0);
    assert.equal(store.cancel('a'), true, 'Cancel finds something to cancel');
    assert.equal(store.snapshot('a').state, 'cancelled');
});

test('clear() while a value is computed: it is asked for again, and the answer of before is neither kept nor shown', async () => {
    const fake = fakeApi(), store = D.createDerivedStore({ api: fake.api }), o = owner(), said = [];
    store.on((key, snapshot) => said.push(snapshot.state));
    store.attach('k', spec('k'), o);
    await settle();
    store.clear();
    fake.finish(0, grouping(10));                 // an answer that comes all the same
    await settle();
    assert.equal(store.snapshot('k').state, 'computing');
    assert.equal(fake.calls.compute.length, 2);
    assert.ok(!said.includes('cancelled') && !said.includes('failed'), 'who waits goes on waiting');
    fake.finish(1, grouping(20));
    await settle();
    assert.equal(store.snapshot('k').state, 'ready');
    assert.equal(store.snapshot('k').values.codes.length, 20);
    assert.equal(store.stats().active, 0);
});

test('clear() twice in a row: one computation goes on, the last', async () => {
    const fake = fakeApi(), store = D.createDerivedStore({ api: fake.api });
    store.attach('k', spec('k'), owner());
    await settle();
    store.clear();
    await settle();
    store.clear();
    await settle();
    assert.deepEqual(fake.calls.compute.map((c) => c.signal.aborted), [true, true, false]);
    fake.finish(2, grouping(30));
    await settle();
    assert.equal(store.snapshot('k').values.codes.length, 30);
});

test('clear() asks nothing where nobody waits, and does not ask the user again for what was agreed to', async () => {
    const fake = fakeApi({ tier: 'confirm' }), store = D.createDerivedStore({ api: fake.api }), o = owner();
    store.attach('left', spec('left'), o);
    await settle();
    store.detach('left', o);
    store.clear();
    await settle();
    assert.equal(fake.calls.compute.length, 0);
    store.attach('k', spec('k'), o);
    await settle();
    assert.equal(store.snapshot('k').state, 'awaiting');
    store.clear();
    assert.equal(store.snapshot('k').state, 'awaiting', 'a question stays a question');
    store.accept('k');
    await settle();
    store.clear();
    await settle();
    assert.equal(store.snapshot('k').state, 'computing');
});

test('a value that is ready is asked for again after clear(), when it is looked at', async () => {
    const fake = fakeApi(), store = D.createDerivedStore({ api: fake.api });
    store.attach('k', spec('k'), owner());
    await settle();
    fake.finish(0, grouping(10));
    await settle();
    store.clear();
    assert.equal(store.snapshot('k').values, null);
    await settle();
    fake.finish(1, grouping(20));
    await settle();
    assert.equal(store.snapshot('k').values.codes.length, 20);
});

for (const [state, end] of [
    ['noscore', (fake) => fake.finish(0, null, { message: 'None of the genes is in the dataset.' })],
    ['failed', (fake) => fake.fail(0, Object.assign(new Error('no such layer'), { status: 404 }))],
    ['refused', (fake) => fake.fail(0, Object.assign(new Error('too large'), { status: 413, reason: 'score_too_expensive' }))]
]) {
    test(`a job that ended as "${state}" on the old files is asked for again after clear(), its sentence gone`, async () => {
        const fake = fakeApi(), store = D.createDerivedStore({ api: fake.api });
        store.attach('k', spec('k'), owner());
        await settle();
        end(fake);
        await settle();
        assert.equal(store.snapshot('k').state, state);
        store.clear();
        assert.deepEqual([store.snapshot('k').message, store.snapshot('k').reason], [null, null]);
        await settle();
        assert.equal(store.snapshot('k').state, 'computing');
        fake.finish(1, grouping(10));
        await settle();
        assert.equal(store.snapshot('k').state, 'ready');
    });
}

test('what the user canceled stays canceled after clear()', async () => {
    const fake = fakeApi(), store = D.createDerivedStore({ api: fake.api });
    store.attach('k', spec('k'), owner());
    await settle();
    store.cancel('k');
    store.clear();
    await settle();
    assert.equal(store.snapshot('k').state, 'cancelled');
    assert.equal(fake.calls.compute.length, 1);
});
