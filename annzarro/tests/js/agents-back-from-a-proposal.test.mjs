/**
 * The way back out of a proposal (app/proposal-host.js, `back`): a change of the user's that has no entry yet gets one right behind the view it was made
 * on, before the step reads the address; and no view is put over the one the user went back to.
 *
 * Run:  node --test annzarro/tests/js/agents-back-from-a-proposal.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const listeners = [];
let subscribed = null, applied = {}, intent = {}, opened = null, stepAsked = false, written = false, bare = false;      // `bare`: the view has no panels
const did = [], panels = {};
globalThis.window = globalThis;
globalThis.location = new URL('http://127.0.0.1:1/?dataset_path=a.zarr#view=x');
globalThis.addEventListener = (type, fn) => { if (type === 'popstate') listeners.push(fn); };
globalThis.history = { state: null, go: (n) => did.push(`go ${n}`), back: () => did.push('back') };
const { encodeViewPayload, syncedLocation } = await import('../../../static/js/utils/deeplink.js');
const { createProposalHost, noteViewFilterWrite, proposalHost } = await import('../../../static/js/app/proposal-host.js');
createProposalHost({
    history: { subscribe: (fn) => { subscribed = fn; }, changedSinceBegun: () => !written, stepAsked: () => stepAsked, underWay: () => true, push: (url, label) => { did.push(`entry ${globalThis.history.state.azIdx + 1}`); globalThis.history.state = { azIdx: globalThis.history.state.azIdx + 1 }; subscribed({}); assert.equal(/view=/.test(url), !bare); assert.ok(label); } },
    labelOf: () => 'a.zarr', keptIntent: () => intent, saveIntent: (kept) => { intent = kept; }, panels,
    open: async () => { at(2); subscribed({}); return { status: 'ok', position: 2, before: opened }; },
    applyView: async (_target, { still }) => { did.push('shown'); applied = { still }; return { status: 'success' }; },
    notify: (title) => did.push(title),
});
const { stepOutLanded } = await import('../../../static/js/app/preview-entry.js');
const host = proposalHost();
const { SessionManager } = await import('../../../static/js/session-manager.js');
const NO_PANELS = () => ({ v: 1, layout: { v: 1, hierarchy: [], panelConfigs: {} } });
const VIEW = () => ({ v: 1, layout: { v: 1, hierarchy: [], panelConfigs: { 'cell-plot-a': { pointSize: 3 } } } });
const at = (index) => { globalThis.history.state = { azIdx: index }; };
/** The browser lands on `index`; its view stands later (`stands`). */
const lands = (index) => { at(index); for (const fn of listeners) fn({ state: globalThis.history.state }); subscribed({}); };
const stands = () => subscribed({ said: null, failed: false, overtaken: false });
const asked = async () => { while (!did.includes('go -1')) await new Promise((resolve) => { setImmediate(resolve); }); };

test.beforeEach(() => { did.length = 0; at(2); });

test('a change gets its own entry as the step out lands, before its view is read', async () => {
    const back = host.back(2, VIEW(), true, 1);
    await asked();
    assert.deepEqual(did, ['go -1'], 'nothing is written before');
    lands(1);
    assert.deepEqual(did, ['go -1', 'entry 2']);
    stands();
    assert.equal(await back, true);
    lands(1); stands();
    assert.deepEqual(did, ['go -1', 'entry 2'], 'once');
});

test('without a change none is made', async () => {
    const back = host.back(2, VIEW(), false, 1);
    lands(1); stands();
    assert.equal(await back, true);
    assert.deepEqual(did, ['go -1']);
});

test('the user leaves by their own Back before the step is asked for: the page steps no further, and the change stands', async () => {
    const back = host.back(2, VIEW(), true, 1);
    lands(1); stands();
    assert.equal(await back, true);
    assert.deepEqual(did, ['entry 2'], 'that step shows it: no view is put over it');
});

test('a proposal that asks for just that change takes nothing from it, and an entry that holds it already gets no second', async () => {
    const theirs = globalThis.location, view = VIEW();
    globalThis.location = new URL(syncedLocation(theirs.href, 'a.zarr', await encodeViewPayload(view)), theirs);
    const same = globalThis.location, back = host.back(2, view, true, 1);
    await asked();
    globalThis.location = theirs;
    lands(1); stands();
    assert.equal(await back, true);
    assert.deepEqual(did, ['go -1', 'entry 2']);
    did.length = 0;
    at(2);
    const again = host.back(2, VIEW(), true, 1);
    await asked();
    globalThis.location = same;
    lands(1); stands();
    globalThis.location = theirs;
    assert.equal(await again, true);
    assert.deepEqual(did, ['go -1']);
});

test('they go further back before it: it is said, and nothing is written later', async () => {
    const back = host.back(2, VIEW(), true, 1);
    lands(0); stands();
    assert.equal(await back, true);
    assert.deepEqual(did, ['Change not kept']);
    lands(1); stands(); lands(0); stands(); lands(1); stands();
    assert.deepEqual(did, ['Change not kept'], 'no entry ahead is cut off');
});

test('a proposal that could not be left is never put over the entry the user went back to', async () => {
    const before = VIEW();
    at(1);
    assert.equal(await host.back(null, before, false, 1), true);
    assert.deepEqual(did, ['shown'], 'on its own entry it is');
    assert.equal(applied.still(), true);
    at(0);
    assert.equal(applied.still(), false, 'asked again as it arrives');
    assert.equal(await host.back(null, before, false, 1), true);
    assert.deepEqual(did, ['shown']);
});

for (const changed of [false, true]) {
    test(`the filter kept has its part for other datasets again, ${changed ? 'also with a change' : 'without a change'}`, async (t) => {
        const sized = (pointSize) => ({ v: 1, layout: { v: 1, hierarchy: [{ type: 'tile', id: 'p' }], panelConfigs: { p: { id: 'p', pointSize } } } });
        const real = Object.getOwnPropertyDescriptor(SessionManager, 'captureView');
        Object.defineProperty(SessionManager, 'captureView', { value: () => sized(3), configurable: true });
        t.after(() => { Object.defineProperty(SessionManager, 'captureView', real); intent = {}; });
        const kept = [{ col: 'a', op: '<', value: 1 }, { col: 'not in this dataset', op: '<', value: 1 }];
        intent = { where: kept };
        at(1); subscribed({});
        opened = sized(changed ? 6.5 : 3);
        const done = await host.open({}, { preview: 'x' });
        assert.equal(done.changed, changed);
        const back = host.back(2, done.before, done.changed, 1);
        await asked();
        lands(1);
        intent = { where: kept.slice(0, 1) };      // the view that lands writes its own filter, without what the dataset lacks (main.js)
        noteViewFilterWrite();
        stands();
        assert.equal(await back, true);
        assert.deepEqual(did, changed ? ['go -1', 'entry 2'] : ['go -1']);
        assert.deepEqual(intent.where, kept);
    });
}

test("each landing is told anew: the page's own step out, or a Back of the user's, also one that is joined with it", async () => {
    const back = host.back(2, VIEW(), false, 1);
    lands(1);
    assert.equal(stepOutLanded(), true, "the page's own");
    lands(0);
    assert.equal(stepOutLanded(), false, "the user's, right behind it");
    stands();
    await back;
    at(2);
    const joined = host.back(2, VIEW(), false, 1);
    lands(0);
    assert.equal(stepOutLanded(), false, 'both in one landing further below');
    stands();
    await joined;
});

test('a Back of the user that lands while Discard is still at work: the filter kept is whole again', async (t) => {
    const real = Object.getOwnPropertyDescriptor(SessionManager, 'captureView');
    const sized = (pointSize) => ({ v: 1, layout: { v: 1, hierarchy: [{ type: 'tile', id: 'p' }], panelConfigs: { p: { id: 'p', pointSize } } } });
    Object.defineProperty(SessionManager, 'captureView', { value: () => sized(3), configurable: true });
    t.after(() => { Object.defineProperty(SessionManager, 'captureView', real); intent = {}; });
    const kept = [{ col: 'a', op: '<', value: 1 }, { col: 'not in this dataset', op: '<', value: 1 }];
    intent = { where: kept };
    opened = sized(6.5);
    at(1); subscribed({});
    const done = await host.open({}, { preview: 'x' });
    const back = host.back(2, done.before, done.changed, 1);
    lands(1);
    intent = { where: kept.slice(0, 1) };
    noteViewFilterWrite();
    stands();
    assert.equal(await back, true);
    assert.deepEqual(did, ['entry 2']);
    assert.deepEqual(intent.where, kept);
});

test("a Back of the user that lands on the proposal's own entry takes nothing along: the page's step goes on, and the change gets its entry", async () => {
    at(3); subscribed({});      // a step the user made on the proposal
    const back = host.back(2, VIEW(), true, 1);
    lands(2); stands();
    let over = false;
    back.then(() => { over = true; });
    while (!over && !did.includes('go -1')) await new Promise((resolve) => { setImmediate(resolve); });
    assert.deepEqual(did, ['go -1']);
    lands(1); stands();
    assert.equal(await back, true);
    assert.deepEqual(did, ['go -1', 'entry 2']);
    assert.equal(globalThis.history.state.azIdx, 2);
});

test("Undo of a change that opened unasked is a Back of the user's, each time; a proposal discarded after it has its own way out", async () => {
    const { usersActs } = await import('../../../static/js/app/users-acts.js');
    at(3); subscribed({});
    for (const from of [3, 2]) {
        did.length = 0;
        const before = usersActs(), undone = host.undo(from);
        assert.deepEqual(did, ['back'], `from ${from}`);
        lands(from - 1); stands();
        assert.equal(await undone, true);
        assert.equal(host.position(), from - 1);
        assert.notEqual(usersActs(), before, 'what waits gives way to it');
    }
    did.length = 0;
    assert.equal(await host.undo(3), false, 'not where the page no longer stands on it');
    stepAsked = true;
    assert.equal(await host.undo(1), false, 'nor beside a step that has not landed');
    stepAsked = false;
    assert.deepEqual(did, []);
    at(2); subscribed({});
    const acts = usersActs(), back = host.back(2, VIEW(), true, 1);
    await asked();
    lands(1); stands();
    assert.equal(await back, true);
    assert.deepEqual(did, ['go -1', 'entry 2']);
    assert.equal(usersActs(), acts, "the page's own step is none");
});

for (const way of ['Undo', 'Back']) {
    test(`${way} gives back the whole filter kept before a change that opened unasked`, async (t) => {
        const real = Object.getOwnPropertyDescriptor(SessionManager, 'captureView');
        Object.defineProperty(SessionManager, 'captureView', { value: VIEW, configurable: true });
        t.after(() => { Object.defineProperty(SessionManager, 'captureView', real); intent = {}; });
        const kept = [{ col: 'a', op: '<', value: 1 }, { col: 'not in this dataset', op: '<', value: 1 }];
        intent = { where: kept };
        opened = VIEW();
        at(1); subscribed({});
        await host.open({}, { unasked: true });
        const undone = way === 'Undo' ? host.undo(2) : null;
        lands(1);
        intent = { where: kept.slice(0, 1) };      // the view that lands writes its own
        noteViewFilterWrite();
        stands();
        await undone;
        assert.deepEqual(intent.where, kept);
    });
}

test('a view to return to without its entry, or an entry without a view, is an error, not silence', async () => {
    await assert.rejects(host.back(2, VIEW(), false), /and its entry/);
    await assert.rejects(host.back(2, null, false, 1), /the view it returns to/);
    assert.deepEqual(did, []);
});

test('a change of theirs that got its entry as the proposal opened is none to make, though the view it was asked on lacks it', async (t) => {
    const real = Object.getOwnPropertyDescriptor(SessionManager, 'captureView');
    const theirs = { ...VIEW(), subset: null, annzarro: 'x' };
    const tile = { ...theirs, layout: { ...theirs.layout, hierarchy: [{ id: 'cell-plot-a', type: 'tile' }] }, constants: {} };
    Object.defineProperty(SessionManager, 'captureView', { value: () => tile, configurable: true });
    t.after(() => { Object.defineProperty(SessionManager, 'captureView', real); written = false; });
    opened = { ...NO_PANELS(), constants: {} };
    for (written of [true, false]) {
        at(1); subscribed({});
        const done = await host.open({}, {});
        assert.equal(done.changed, !written);
        assert.deepEqual(done.before.layout, opened.layout, 'the view to return to is without the plot');
        assert.deepEqual(Object.keys(done.before), Object.keys(tile), 'its parts in the order the page writes them');
        assert.equal(host.unwritten(opened, tile, 2), !written);
        assert.equal(host.unwritten(opened, tile, null), true, 'no entry was made: the page has still to write it');
    }
});

test('a change that leaves no panels gets the address the page gives such a view', async () => {
    bare = true;
    const back = host.back(2, NO_PANELS(), true, 1);
    await asked();
    lands(1); stands();
    assert.equal(await back, true);
    assert.deepEqual(did, ['go -1', 'entry 2']);
    bare = false;
});

test("the page stands on the entry of the user's view where that is, also behind it where a change got its own, and nowhere else", async () => {
    const view = VIEW();
    assert.deepEqual([0, 1, 2].map((index) => { at(index); return host.onEntryOf(view, 1); }), [false, true, false]);
    at(2);
    const back = host.back(2, view, true, 1);
    await asked();
    lands(1); stands();
    await back;
    assert.deepEqual([1, 2, 3].map((index) => { at(index); return host.onEntryOf(view, 1); }), [false, true, false]);
});

test("a plot closed now has the settings of the user's view, whether it was open or closed in it", () => {
    const tile = [{ id: 'cell-plot-a', type: 'tile' }], got = [];
    for (const hierarchy of [tile, []]) {
        panels.panelStates = () => new Map([['cell-plot-a', { open: false, config: { pointSize: 9 } }]]);
        panels.restoreClosedPanels = (entries) => got.push(entries.map(({ id, config }) => [id, config.pointSize]));
        host.closeAsBefore({ ...VIEW(), layout: { ...VIEW().layout, hierarchy } }, () => false);
    }
    assert.deepEqual(got, [[['cell-plot-a', 3]], [['cell-plot-a', 3]]]);
});
