/** A stop is told of from its press to its answer (static/js/agents/api.js, `watchStops`), and is sent whatever becomes of that. */
import assert from 'node:assert/strict';
import test from 'node:test';

import { createAgentApi } from '../../../static/js/agents/api.js';
import { forSure } from '../../../static/js/agents/stop-line.js';

const answers = (status = 200) => new Response('{}', { status, headers: { 'Content-Type': 'application/json' } });

/** The client, and in `heard` what happens, in its order; `end` answers the request that is out. */
function made() {
    const heard = [];
    let end = null;
    const api = createAgentApi({ url: (path) => path, fetchImpl: (target, init) => {
        heard.push(`${init.method} ${target.replace(/^.*\/agent\//, '').replace(/\?.*/, '')}`);
        return new Promise((done, fail) => { end = (status) => (status ? done(answers(status)) : fail(new TypeError('Failed to fetch'))); });
    } });
    return { api, heard, end: (status) => end(status) };
}
const turn = () => new Promise((done) => setTimeout(done, 0));

test('a stop whose line cannot be shown is sent all the same', async (t) => {
    t.mock.method(console, 'warn', () => {});
    const { api, heard, end } = made();
    api.watchStops(() => { throw new Error('no such words'); });
    const pause = api.pause('g1');
    await turn();
    assert.deepEqual(heard, ['POST grants/g1/pause']);
    end(200);
    await pause;
});

test('a stop has its answer though its line cannot be taken away again', async (t) => {
    t.mock.method(console, 'warn', () => {});
    const { api, end } = made();
    api.watchStops(() => () => { throw new Error('the panel is gone'); });
    const pause = api.pause('g1');
    await turn();
    end(200);
    assert.deepEqual(await pause, {});
});

for (const [how, status] of [['an answer', 200], ['a refusal', 409], ['no answer at all', 0]]) {
    test(`a stop is told of until it has ${how}`, async () => {
        const { api, heard, end } = made();
        api.watchStops((kind) => { heard.push(kind); return () => heard.push('over'); });
        const lock = api.lockOwner().catch(() => {});
        await turn();
        assert.deepEqual([...heard].sort(), ['DELETE owner', 'lock']);
        end(status);
        await lock;
        assert.equal(heard.at(-1), 'over');
    });
}

test('what gives something is not told of as a stop', async () => {
    const { api, heard, end } = made();
    api.watchStops((kind) => { heard.push(kind); return () => {}; });
    for (const give of [() => api.resume('g1', 1), () => api.pauseAll(false, 1), () => api.seeView('g1', true, 1), () => api.level('g1', 'change', 'p', { version: 1 }), () => api.everyDataset('g1', true, 1)]) {
        const asked = give();
        await turn();
        end(200);
        await asked;
    }
    assert.ok(heard.every((word) => word.startsWith('POST ')), heard.join());
});

/** The client over a server whose answers wait: `answer(n, status)` gives the n-th request its answer, 0 for a connection that breaks. */
function waiting() {
    const out = [];
    const api = createAgentApi({ url: (path) => path, fetchImpl: () => new Promise((done, fail) => {
        out.push((status = 200, body = undefined, broken = new TypeError('Failed to fetch')) => (status ? done(status === 304 ? new Response(null, { status }) : body ? new Response(JSON.stringify(body), { status }) : answers(status)) : fail(broken)));
    }) });
    return { api, answer: async (n, status, body, broken) => { out[n](status, body, broken); await turn(); await turn(); }, count: () => out.length };
}
const quiet = (asked) => { asked.catch(() => {}); return asked; };
const STOPS = {
    pause: (api) => api.pause('g1'), revoke: (api) => api.revoke('g1'), 'level Ask': (api) => api.level('g1', 'ask', 'p', { version: 1 }),
    'a lower level': (api) => api.level('g1', 'add', 'p', { version: 1, less: true }),
    'take away a dataset': (api) => api.takeAway('g1', 'm', 1), 'keep a dataset out': (api) => api.keepOut('g1', ['a'], 1), 'no longer every dataset': (api) => api.everyDataset('g1', false, 1),
    'pause all': (api) => api.pauseAll(true), 'revoke all': (api) => api.revokeAll(), lock: (api) => api.lockOwner(), 'a new key': (api) => api.newKey(),
};
const FOR_ALL = ['pause all', 'revoke all', 'lock', 'a new key'];

for (const [name, press] of Object.entries(STOPS)) {
    test(`${name}: the agent is being stopped from the press until a state asked for after the answer`, async () => {
        const { api, answer } = waiting();
        assert.equal(api.stopping('g1'), false);
        quiet(api.state(null));                    // 0: asked before the press
        quiet(press(api));                         // 1
        assert.ok(api.stopping('g1'));
        assert.equal(api.stopping('g2'), FOR_ALL.includes(name));
        await answer(0);
        assert.ok(api.stopping('g1'), 'a state from before the press');
        quiet(api.state(null));                    // 2: asked before the answer
        await answer(1);
        await answer(2);
        assert.ok(api.stopping('g1'), 'a state from before the answer');
        quiet(api.state('x'));                     // 3
        assert.ok(api.stopping('g1'));
        await answer(3, 304);
        assert.equal(api.stopping('g1'), false);
    });
}

test('a stop the server refuses is over at once', async () => {
    const { api, answer } = waiting();
    quiet(api.pause('g1'));
    await answer(0, 409);
    assert.equal(api.stopping('g1'), false);
});

for (const [status, whose, body] of [[500, 'nobody known'], [502, 'a proxy'], [524, 'a proxy'], [503, 'a proxy'], [504, 'a proxy'], [503, 'a busy AnnZarro', { error: 'AnnZarro is busy. Try again in a moment.', reason: 'busy' }]]) {
    test(`${status} of ${whose} lets go of nothing: no stop is known to be kept`, async () => {
        const { api, answer } = waiting();
        quiet(api.pause('g1'));
        await answer(0, status, body);
        quiet(api.state(null));
        await answer(1);
        assert.ok(api.stopping('g1'));
        assert.ok(api.unanswered('g1') && !api.unanswered('g2'), 'its cards say so');
        quiet(api.pause('g1'));
        await answer(2);
        assert.equal(api.unanswered('g1'), false, 'pressed again, and answered');
    });
}

test('a stop under way is no reason on a card until it takes long', async (t) => {
    t.mock.timers.enable({ apis: ['Date'] });
    const { api, answer } = waiting();
    quiet(api.pauseAll(true));
    assert.equal(api.unanswered('g1'), false);
    t.mock.timers.tick(3000);
    assert.ok(api.unanswered('g1'));
    await answer(0);
    assert.equal(api.unanswered('g1'), false);
    assert.ok(api.stopping('g1'), 'the state is still to come');
});

test('an error of AnnZarro itself is an answer: the next state shows what holds', async () => {
    const { api, answer } = waiting();
    quiet(api.pause('g1'));
    await answer(0, 500, { error: 'broken' });
    assert.ok(api.stopping('g1'));
    quiet(api.state(null));
    await answer(1);
    assert.equal(api.stopping('g1'), false);
});

test('a stop that never has an answer stays, until the server answers another decision about the same and a state follows', async () => {
    const { api, answer } = waiting();
    quiet(api.pause('g1'));
    await answer(0, 0);
    quiet(api.state(null));
    await answer(1);
    assert.ok(api.stopping('g1'), 'no state tells whether a request that broke may still arrive');
    quiet(api.resume('g2', 1));
    await answer(2);
    quiet(api.state(null));
    await answer(3);
    assert.ok(api.stopping('g1'), 'another agent');
    quiet(api.resume('g1', 1));
    await answer(4);
    assert.ok(api.stopping('g1'));
    quiet(api.state(null));
    await answer(5);
    assert.equal(api.stopping('g1'), false);
});

test('a stop that is still out is not over by the answer to another one', async () => {
    const { api, answer } = waiting();
    quiet(api.pause('g1'));
    quiet(api.revoke('g1'));
    await answer(1);
    quiet(api.state(null));
    await answer(2);
    assert.ok(api.stopping('g1'));
});

test('a level that is only kept, or chosen higher, stops nothing', () => {
    const { api } = waiting();
    quiet(api.level('g1', 'add', 'p', { version: 1 }));
    quiet(api.level('g1', 'ask', 'p', { version: 1, renew: true }));
    assert.equal(api.stopping('g1'), false);
});

test('where the agents of visitors may not be stopped the owner is not told to end them', () => {
    for (const kinds of [['revokeVisitors'], ['pause', 'revokeVisitors'], ['revokeVisitors', 'lock']]) {
        assert.equal(forSure(kinds), ' To stop them for sure, quit AnnZarro, and look here again after you start it.');
    }
    assert.match(forSure(['pause']), /^ To stop it for sure, .* end the agent before/);
    assert.match(forSure(['pauseAll', 'lock']), /^ To stop an agent for sure, .* end the agent before/);
    assert.equal(forSure(['lock']), '');
});

test('a stop that never left holds nothing; one the browser broke off may have left', async () => {
    const { api, answer, count } = waiting();
    await assert.rejects(api.pause('no id of an agent'), /unexpected form/);
    assert.deepEqual([count(), api.stopping('no id of an agent')], [0, false]);
    quiet(api.pause('g1'));
    await answer(0, 0, null, new DOMException('aborted', 'AbortError'));
    quiet(api.state(null));
    await answer(1);
    assert.deepEqual([api.stopping('g1'), api.unanswered('g1')], [true, true]);
});
