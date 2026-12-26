/**
 * What waited for the user and ended by another press of theirs (ended.js): which ends are told, in which words, and until when.
 *
 * Run:  node --test annzarro/tests/js/agents-ended.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { createEnded } = await import('../../../static/js/agents/ended.js');
const { createTold } = await import('../../../static/js/agents/told.js');
const { waitingCount } = await import('../../../static/js/agents/button-state.js');

const render = (id, status = 'waiting_for_user', status_why = '') => ({ id, grant: 'g1', agent: 'Claude Code', status, status_why });
const proposal = (id) => ({ id, grant: 'g1', agent: 'Claude Code', status: 'pending' });
const agent = (status = 'allowed', more = {}) => ({ id: 'g1', name: 'Claude Code', status, ...more });
const state = (more) => ({ grants: [agent()], renders: [], proposals: [], ...more });
const lines = (before, after) => { const ended = createEnded(createTold(null, 'i')); ended.note(before, after); return ended.shown().map((l) => [l.id, l.agent, l.text]); };

test('a drawing that waited says which press ended it', () => {
    for (const [why, because] of [['The user paused all agents.', 'you paused all agents'], ['The agent was paused.', 'the agent was paused'],
        ['The agent was revoked.', 'the agent was revoked'], ['Images were turned off for this dataset.', 'images were turned off for its dataset']]) {
        const after = state({ renders: [render('r1', 'declined', why)] });
        assert.deepEqual(lines(state({ renders: [render('r1')] }), after), [['r1', 'Claude Code', `’s drawing ended before you answered, because ${because}.`]]);
        assert.equal(waitingCount(after), 0, 'it is not counted');
    }
});

test('nothing is said of what the user answered, of what time or the agent ended, and of what did not wait for them', () => {
    const waited = state({ renders: [render('r1')] });
    for (const why of ['The user declined.', 'The user cancelled it.', 'The agent ended its session.', 'No AnnZarro page that could draw it was open.']) {
        assert.deepEqual(lines(waited, state({ renders: [render('r1', 'declined', why)] })), [], why);
    }
    assert.deepEqual(lines(state({ renders: [render('r1', 'waiting_for_browser')] }), state({ renders: [render('r1', 'declined', 'The user paused all agents.')] })), []);
    assert.deepEqual(lines(null, state({ renders: [render('r1', 'declined', 'The user paused all agents.')] })), [], 'the first answer after loading');
});

test('a proposal is told when its agent was revoked, not when it was decided or its agent ended the session', () => {
    const waited = state({ proposals: [proposal('p1')] });
    const told = [['p1', 'Claude Code', '’s proposal ended before you answered, because the agent’s access ended.']];
    assert.deepEqual(lines(waited, state({ grants: [agent('revoked')] })), told);
    assert.deepEqual(lines({ ...waited, grants: [agent('revoked')] }, state({ grants: [agent('revoked')] })), told, 'the answer to the press named the agent first');
    assert.deepEqual(lines(waited, state()), [], 'accepted, declined or withdrawn');
    assert.deepEqual(lines(waited, state({ grants: [agent('revoked', { ended: 'session' })] })), []);
    assert.deepEqual(lines(waited, state({ proposals: [proposal('p1')], paused: true })), [], 'a pause keeps a proposal');
});

test('a guide that waited is told when a pause or a revoke ended it, not when it was answered, replaced or running', () => {
    const guide = (id, page = null) => ({ id, grant: 'g1', agent: 'Claude Code', page });
    const waited = state({ guides: [guide('a')] });
    const told = (because) => [['a', 'Claude Code', `’s guide ended before you answered, because ${because}.`]];
    assert.deepEqual(lines(waited, state({ guides: [], paused: true, grants: [agent('allowed', { paused: true })] })), told('you paused all agents'));
    assert.deepEqual(lines(waited, state({ guides: [], grants: [agent('allowed', { paused: true })] })), told('the agent was paused'));
    assert.deepEqual(lines(waited, state({ guides: [], grants: [agent('revoked')] })), told('the agent was revoked'));
    // the answer to the press reaches the page before the state without the guide does
    assert.deepEqual(lines({ ...waited, paused: true }, state({ guides: [], paused: true })), told('you paused all agents'));
    assert.deepEqual(lines({ ...waited, grants: [agent('allowed', { paused: true })] }, state({ guides: [], grants: [agent('allowed', { paused: true })] })), told('the agent was paused'));
    assert.deepEqual(lines(waited, { ...waited, paused: true }), [], 'not yet gone');
    assert.deepEqual(lines(waited, state({ guides: [], grants: [agent('revoked', { ended: 'session' })] })), []);
    assert.deepEqual(lines(waited, state({ guides: [] })), [], 'declined, over its time, or started and closed in another tab');
    assert.deepEqual(lines(waited, state({ guides: [guide('b')] })), [], 'a newer one is in its place');
    assert.deepEqual(lines(waited, state({ guides: [guide('a', '0123456789abcdef')] })), [], 'started');
    assert.deepEqual(lines(state({ guides: [guide('a', '0123456789abcdef')] }), state({ guides: [], paused: true })), [], 'one that runs says its end itself');
    const kept = createTold(null, 'i'), over = state({ guides: [], paused: true });
    for (const _ of ['this page', 'after a reload']) {
        const ended = createEnded(kept);
        ended.note(waited, over);
        ended.note(over, over);
        assert.equal(ended.shown().length, _ === 'this page' ? 1 : 0, 'said once, and not again once dismissed');
        ended.dismiss('a');
    }
    assert.equal(waitingCount(over), 0, 'it is not counted');
});

test('a line stays until the user dismisses it, whatever comes later, and none is left for another user', () => {
    const told = createTold(null, 'i');
    const ended = createEnded(told);
    const over = state({ renders: [render('r1', 'declined', 'The user paused all agents.'), render('r2', 'declined', 'The user paused all agents.')] });
    ended.note(state({ renders: [render('r1'), render('r2')] }), over);
    ended.note(over, over);
    ended.note(over, state());                       // the server has forgotten them
    assert.deepEqual(ended.shown().map((l) => l.id), ['r1', 'r2']);
    ended.dismiss('r1');
    assert.deepEqual(ended.shown().map((l) => l.id), ['r2']);
    ended.clear();
    assert.deepEqual(ended.shown(), []);
});
