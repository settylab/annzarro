// The history entries of a preview (static/js/app/preview-entry.js): what is written while another proposal's entry, or a kept one's, is the one on screen.
import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';

const A = 'http://127.0.0.1:1/?dataset_path=a.zarr#view=A', B = 'http://127.0.0.1:1/?dataset_path=a.zarr#view=B', USERS = 'http://127.0.0.1:1/?dataset_path=a.zarr#view=U';
const OTHERWISE = 'http://127.0.0.1:1/?dataset_path=/data/a.zarr#view=U', NONE = 'http://127.0.0.1:1/';      // the same dataset as a link may name it, and an address without one
const kept = new Map();
const storage = { getItem: (key) => (kept.has(key) ? kept.get(key) : null), setItem: (key, value) => kept.set(key, String(value)), removeItem: (key) => kept.delete(key) };
const heard = {};      // the page's listeners by name
const window = globalThis.window = { sessionStorage: storage, location: { href: USERS, origin: 'http://127.0.0.1:1', pathname: '/' }, history: { state: null, go: () => {} }, addEventListener: (name, fn) => { heard[name] = fn; }, removeEventListener: () => {} };
const entry = await import('../../../static/js/app/preview-entry.js');

/** The page stands on the entry with `state` at `href`. */
const on = (state, href) => { window.history.state = state; window.location.href = href; };
/** The user's entry 1; a proposal previewed from there has entry 2. Returns the proposal's id and its entry. */
function previewed(href) {
    on({ azIdx: 1 }, USERS);
    const id = entry.beginPreview();
    const state = { ...entry.stateFor(window.history.state, href, id), azIdx: 2 };
    on(entry.noted(state, href), href);
    return { id, state };
}
const discarded = (href) => { const one = previewed(href); entry.closePreview(); on({ azIdx: 1 }, USERS); entry.previewSettled(); return one; };

beforeEach(() => { kept.clear(); entry.closePreview(); entry.previewSettled(); on(null, USERS); });

test('a proposal on screen is never written onto the entry of another: it gets one of its own, which leads back to the user\u2019s', () => {
    const { state } = discarded(A);
    on({ azIdx: 1 }, USERS);
    const id = entry.beginPreview();
    entry.proposalShown();
    on(state, A);      // a Forward has landed on the entry of the first
    assert.equal(entry.needsOwnEntry(state, id), true);
    const written = entry.stateFor(state, B, id);
    assert.deepEqual(written.azPreview, { id, back: 1, path: 'a.zarr' });
});

test('a preview that begins on the entry of a discarded one leads back to the user\u2019s entry, and its address is not given as theirs', () => {
    const { state } = discarded(A);
    on(state, A);
    const id = entry.beginPreview();
    assert.deepEqual(entry.stateFor(state, B, id).azPreview, { id, back: 1, path: 'a.zarr' });
    assert.ok(!entry.usersAddress().includes('view=A'), entry.usersAddress());
});

test('over the entry of a kept proposal, which is the user\u2019s, the next one has its own and leads back there', () => {
    const { state } = previewed(A);
    entry.keepPreview(() => {});      // another entry than the one on screen keeps its mark
    on(state, A);
    const id = entry.beginPreview();
    entry.proposalShown();
    assert.equal(entry.needsOwnEntry(state, id), true);
    assert.deepEqual(entry.stateFor(state, B, id).azPreview, { id, back: 2, path: 'a.zarr' });
    assert.equal(entry.usersAddress(), A);
});

test('a proposal\u2019s own entry is rewritten and keeps its mark; the user\u2019s view takes the mark off', () => {
    const { id, state } = previewed(A);
    assert.equal(entry.needsOwnEntry(state, id), false);
    assert.equal(entry.stateFor(state, B, id), state);
    entry.closePreview();
    entry.previewSettled();
    assert.equal(entry.needsOwnEntry(state, null), false);
    assert.equal(entry.stateFor(state, USERS).azPreview, undefined);
});

for (const [name, address] of Object.entries({ 'another spelling of the dataset': OTHERWISE, 'no dataset': NONE })) {
    test(`a proposal shown while the address had ${name} has an entry of its own all the same; the user\u2019s view on the entry before it has no mark`, () => {
        on(null, address);
        const id = entry.beginPreview();
        entry.proposalShown();
        const opening = entry.stateFor({}, USERS);
        assert.equal(entry.needsOwnEntry({}, null), false);
        assert.equal(opening.azPreview, undefined);
        assert.equal(entry.needsOwnEntry(opening, id), true);
        assert.deepEqual(entry.stateFor(opening, B, id).azPreview, { id, back: 0, path: 'a.zarr' });
    });
}

test('the entry of a proposal keeps its mark where the dataset is spelled in another way from now on, and is stepped out of once it is over', () => {
    const { id, state } = previewed(A);
    const again = entry.stateFor(state, OTHERWISE, id);
    assert.deepEqual(again.azPreview, { ...state.azPreview, path: '/data/a.zarr' });
    on(again, OTHERWISE);
    entry.closePreview();
    entry.previewSettled();
    assert.equal(entry.stepsOutOfPreview(), -1);
});

test('the entry of a proposal that an earlier version of the page marked, in a tab open over the update, is stepped out of', () => {
    on({ azIdx: 3, azPage: 'x', azPreview: { id: 'lx1-abc', back: 1, path: 'a.zarr' } }, A);
    assert.equal(entry.stepsOutOfPreview(), -2);
});

test('what was taken from a proposal that the user kept meanwhile is theirs', () => {
    const { id, state } = previewed(A);
    entry.keepPreview(() => {});
    assert.equal(entry.needsOwnEntry({ azIdx: 1 }, id), false);
    assert.equal(entry.stateFor(state, B, id).azPreview, undefined);
});

for (const changes of [0, 2]) test(`Redo reaches the first entry of a proposal that was kept behind the entry of a discarded one, ${changes} changes made in it`, () => {
    const { state } = discarded(A);
    on(state, A);
    const id = entry.beginPreview();
    on(entry.noted({ ...entry.stateFor(state, B, id), azIdx: 3 }, B), B);
    for (let at = 4; at < 4 + changes; at += 1) on(entry.noted({ ...entry.stateFor(window.history.state, B, id), azIdx: at }, B), B);
    entry.keepPreview((next) => on(next, B));
    assert.equal(window.history.state.azPreview, undefined);
    assert.deepEqual(entry.redoSteps(1, 1, 3 + changes), { steps: 1, by: 2 });
});

test('Keep takes the mark off an entry of its own proposal alone: that of another stays nobody\u2019s', () => {
    const { id, state } = discarded(A);
    entry.beginPreview();
    entry.proposalShown();
    on(state, A);
    entry.keepPreview((next) => on(next, window.location.href));
    assert.equal(window.history.state.azPreview.id, id);
    assert.equal(entry.stepsOutOfPreview(), -1);
});

/** The page starts anew at `href` with `state`, by `how`; what the entry holds then. */
async function started(href, state = null, how = 'reload') {
    on(state, href);
    window.performance = { getEntriesByType: () => [{ type: how }] };
    await entry.leaveUndecidedPreview((given) => { window.history.state = given; });
    return window.history.state;
}

test('a reload that lost the state gives the user\u2019s entry its number back; the name of its step, which may speak of a discarded proposal, is not kept', async () => {
    on({ azIdx: 2, azDid: 'close a plot' }, A);
    entry.noted({ azIdx: 3, azDid: 'text size' }, B);      // written as the page is being reloaded: the new page has the address from before it
    for (const href of [A, B]) assert.deepEqual(await started(href), { azIdx: 3 });
    assert.ok(![...kept.values()].some((value) => value.includes('text size')));
    on({ azIdx: 3, azDid: 'text size' }, B);
    entry.noted({ azIdx: 3, azDid: 'text size' }, USERS);      // rewritten: each address it had is its own
    for (const href of [B, USERS]) assert.deepEqual(await started(href), { azIdx: 3 });
});

test('no number is given to a link, to another address, to an entry that has a state, or by a copy of the app in a frame', async () => {
    on({ azIdx: 2 }, A);
    entry.noted({ azIdx: 3 }, B);
    assert.equal(await started(A, null, 'navigate'), null, 'the older address, typed or pasted');
    assert.equal(await started(USERS), null, 'an address that entry never had');
    assert.deepEqual(await started(B, { azPage: 'p' }), { azPage: 'p' });
    window.self = window; window.top = {};
    try {
        on({ azIdx: 7 }, A);
        entry.noted({ azIdx: 8 }, USERS);
        assert.equal(await started(B), null);
    } finally { delete window.self; delete window.top; }
    assert.deepEqual(await started(B), { azIdx: 3 }, 'what the frame wrote is not kept');
});

test('after a step back the entry on screen is the one a reload finds: not the later one\u2019s number; none on a fragment somebody typed', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });      // a landing starts the clock of a step that is never applied
    const landed = (state, href) => { on(state, href); heard.popstate({ state, stopImmediatePropagation() {} }); };
    on({ azIdx: 2, azDid: 'subset' }, A);
    entry.noted({ azIdx: 3, azDid: 'text size' }, B);
    landed({ azIdx: 2, azDid: 'subset', azPage: 'p' }, A);
    assert.deepEqual(await started(A), { azIdx: 2 }, 'the address the later one was pushed from is this entry\u2019s own');
    assert.equal(await started(B), null);
    landed(null, B);
    for (const href of [A, B]) assert.equal(await started(href), null);
});
