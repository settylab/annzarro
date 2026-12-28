// The history entries of a preview (static/js/app/preview-entry.js): what is written while another proposal's entry, or a kept one's, is the one on screen.
import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';

const A = 'http://127.0.0.1:1/?dataset_path=a.zarr#view=A', B = 'http://127.0.0.1:1/?dataset_path=a.zarr#view=B', USERS = 'http://127.0.0.1:1/?dataset_path=a.zarr#view=U';
const kept = new Map();
const storage = { getItem: (key) => (kept.has(key) ? kept.get(key) : null), setItem: (key, value) => kept.set(key, String(value)), removeItem: (key) => kept.delete(key) };
const window = globalThis.window = { sessionStorage: storage, location: { href: USERS, origin: 'http://127.0.0.1:1', pathname: '/' }, history: { state: null, go: () => {} }, addEventListener: () => {}, removeEventListener: () => {} };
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
    entry.proposalShown(B);
    on(state, A);      // a Forward has landed on the entry of the first
    assert.equal(entry.needsOwnEntry(state, B), true);
    const written = entry.stateFor(state, B);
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
    entry.proposalShown(B);
    assert.equal(entry.needsOwnEntry(state, B), true);
    assert.deepEqual(entry.stateFor(state, B).azPreview, { id, back: 2, path: 'a.zarr' });
    assert.equal(entry.usersAddress(), A);
});

test('a proposal\u2019s own entry is rewritten and keeps its mark; the user\u2019s view takes the mark off', () => {
    const { state } = previewed(A);
    assert.equal(entry.needsOwnEntry(state, B), false);
    assert.equal(entry.stateFor(state, B), state);
    entry.closePreview();
    entry.previewSettled();
    assert.equal(entry.needsOwnEntry(state, USERS), false);
    assert.equal(entry.stateFor(state, USERS).azPreview, undefined);
});

for (const changes of [0, 2]) test(`Redo reaches the first entry of a proposal that was kept behind the entry of a discarded one, ${changes} changes made in it`, () => {
    const { state } = discarded(A);
    on(state, A);
    const id = entry.beginPreview();
    on(entry.noted({ ...entry.stateFor(state, B, id), azIdx: 3 }, B), B);
    for (let at = 4; at < 4 + changes; at += 1) on(entry.noted({ ...entry.stateFor(window.history.state, B), azIdx: at }, B), B);
    entry.keepPreview((next) => on(next, B));
    assert.equal(window.history.state.azPreview, undefined);
    assert.deepEqual(entry.redoSteps(1, 1, 3 + changes), { steps: 1, by: 2 });
});

test('Keep takes the mark off an entry of its own proposal alone: that of another stays nobody\u2019s', () => {
    const { id, state } = discarded(A);
    entry.beginPreview();
    entry.proposalShown(B);
    on(state, A);
    entry.keepPreview((next) => on(next, window.location.href));
    assert.equal(window.history.state.azPreview.id, id);
    assert.equal(entry.stepsOutOfPreview(), -1);
});
