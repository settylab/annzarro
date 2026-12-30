/** A stop is told of from its press to its answer (static/js/agents/api.js, `watchStops`), and is sent whatever becomes of that. */
import assert from 'node:assert/strict';
import test from 'node:test';

import { createAgentApi, INSTANCE_HEADER } from '../../../static/js/agents/api.js';
import { whatStops, WORDS } from '../../../static/js/agents/stop-line.js';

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
/** Two clients of one browser, each a tab: what one says the other hears. `cut` ends that, as a tab that is closed. */
function twoTabs(instance = ['i1', 'i1'], proofs = [{ getOwner: () => 't' }, { getOwner: () => 't' }], login = null) {
    const ports = [];
    const [a, b] = [0, 1].map((i) => {
        const port = { onmessage: null, postMessage: (data) => { if (!port.cut) ports[1 - i].onmessage?.({ data: structuredClone(data) }); } }, waiting = [];
        ports.push(port);
        const api = createAgentApi({ url: (path) => path, tabs: port, ...proofs[i], fetchImpl: (target, init) => new Promise((done, fail) => {
            if (init.method === 'GET') { done(new Response(JSON.stringify(target.endsWith('/auth/me') ? { username: login && login[i] } : { login: !!login }), { status: 200, headers: { 'Content-Type': 'application/json', [INSTANCE_HEADER]: instance[i] } })); return; }
            waiting.push((status) => (status ? done(answers(status)) : fail(new TypeError('Failed to fetch'))));
        }) });
        return { api, port, end: async (status) => { waiting.shift()(status); await turn(); } };
    });
    return { a, b, both: async () => { await a.api.state(null); await b.api.state(null); await turn(); } };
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

const READS = 'still read and draw what you allowed.';
const OWN = ` If AnnZarro does not answer: end the agent where it runs, and quit AnnZarro. After a new start, revoke it: until then it can ${READS}`;
const OWN_ALL = ` If AnnZarro does not answer: end the agents where they run, and quit AnnZarro. After a new start, revoke them: until then they can ${READS}`;

test('a stop without an answer names a way that is open to who reads it, by the kind of the stop', () => {
    const one = ` Press Revoke.${OWN}`, all = ` Press Revoke all.${OWN_ALL}`;
    const ways = { pause: one, pauseAll: all, revoke: ` Press Revoke again.${OWN}`, revokeAll: ` Press Revoke all again.${OWN_ALL}`,
        revokeVisitors: ' To stop them, quit AnnZarro, and look here again after you start it.', lock: '', deny: ' Press the same button again.', cancelPairing: ' Press the same button again.',
        decline: one, cancel: ` Press Cancel again, or Revoke.${OWN}`, newKey: ` Press the same button again.${OWN_ALL}`, take: one, alter: one };
    assert.deepEqual(Object.keys(ways).sort(), Object.keys(WORDS).sort(), 'a new kind says here what its way is');
    for (const [kind, way] of Object.entries(ways)) assert.equal(whatStops([kind], true), way, kind);
    for (const kind of ['newKey', 'revoke', 'pause']) assert.equal(whatStops([kind, 'lock'], true), ways[kind], `${kind} beside a Lock is one stop still`);
    for (const kinds of [['pause', 'pause'], ['cancel', 'cancel'], ['cancel', 'pause'], ['revoke', 'pauseAll'], ['pauseAll', 'lock'], ['deny', 'pause'], ['newKey', 'pause']]) assert.equal(whatStops(kinds, true), all);
    for (const kind of ['pause', 'pauseAll', 'revoke', 'revokeAll', 'take']) {
        assert.match(whatStops([kind], false), /, or ask whoever runs this AnnZarro\. Until you revoke (it, it|them, they) can still do what you allowed\.$/, 'whoever has not started it cannot quit it');
        assert.ok(!whatStops([kind], false).includes('quit'));
    }
});

test('a Cancel pressed again is one stop with the first: an answer to either leaves nothing unknown', async () => {
    for (const [status, body] of [[200, {}], [404, { error: 'not_found' }]]) {
        const { api, answer } = waiting(), heard = [];
        api.watchStops((kind, own, about) => { heard.push(about); return () => heard.push('over'); });
        const first = quiet(api.cancelRender('r1')), other = quiet(api.cancelRender('r2')), second = quiet(api.cancelRender('r1'));
        assert.deepEqual(heard, ['drawing r1', 'drawing r2', 'drawing r1']);
        await answer(2, status, body);
        await (status === 200 ? second : assert.rejects(second));
        assert.equal(heard.filter((word) => word === 'over').length, 2, 'both are over at once, the other drawing is not');
        await answer(0, 0);
        assert.equal(await first, null, 'the lost one is no failure any more');
        assert.equal(heard.filter((word) => word === 'over').length, 2, 'and once');
        await answer(1, 0);
        await assert.rejects(other, (error) => error.stop.kind === 'cancel', 'what is not known of another drawing is told');
    }
});

test('a Cancel that was only slow ends what is said of the one pressed after it', async () => {
    const { api, answer } = waiting(), heard = [];
    api.watchStops(() => () => heard.push('over'));
    const first = quiet(api.cancelRender('r1')), second = quiet(api.cancelRender('r1'));
    await answer(0, 200, {});
    await first;
    assert.equal(heard.length, 2);
    await answer(1, 0);
    assert.equal(await second, null);
});

for (const status of [401, 403, 404, 409, 429]) {
    test(`a Cancel refused with ${status} and no word of the drawing leaves the lost one before it unknown`, async () => {
        const { api, answer } = waiting(), heard = [];
        api.watchStops(() => () => heard.push('over'));
        const first = quiet(api.cancelRender('r1')), second = quiet(api.cancelRender('r1'));
        await answer(1, status);
        await assert.rejects(second);
        assert.equal(heard.length, 1, 'the first is still out');
        await answer(0, 0);
        await assert.rejects(first, (error) => error.stop.kind === 'cancel');
    });
}

test('where nothing was allowed yet nobody is told to revoke it: the same button again is the way', async () => {
    for (const own of [true, false]) {
        assert.equal(whatStops(['deny'], own), ' Press the same button again.');
        assert.equal(whatStops(['cancelPairing', 'lock'], own), ' Press the same button again.');
        assert.equal(whatStops(['deny', 'cancelPairing'], own), ' Press them again.');
    }
    const api = createAgentApi({ url: (path) => path, fetchImpl: async () => { throw new TypeError('Failed to fetch'); } });
    await assert.rejects(api.voidPairing(), (error) => error.stop.kind === 'cancelPairing');
    await assert.rejects(api.deny('g1'), (error) => error.stop.kind === 'deny');
});

test('where the agents of visitors may not be stopped the owner is not told to end them', () => {
    for (const kinds of [['revokeVisitors'], ['pause', 'revokeVisitors'], ['revokeVisitors', 'lock']]) {
        assert.equal(whatStops(kinds, true), ' To stop them, quit AnnZarro, and look here again after you start it.');
    }
});

test('a stop whose connection breaks says of what kind it was, and to whom; what gives something says nothing of the kind', async () => {
    for (const [state, own] of [[{ login: false }, true], [{ login: false, visitor: true }, false], [{ login: true }, false]]) {
        const api = createAgentApi({ url: (path) => path, fetchImpl: async (target, init) => {
            if (init.method === 'GET') return new Response(JSON.stringify(state), { status: 200, headers: { 'Content-Type': 'application/json' } });
            throw new TypeError('Failed to fetch');
        } });
        await api.state(null);
        const stop = async (press) => press.then(() => assert.fail('no answer came'), (error) => error.stop);
        assert.deepEqual(await stop(api.level('g1', 'ask', 'p', { version: 1 })), { kind: 'alter', own });
        assert.equal(await stop(api.level('g1', 'change', 'p', { version: 1 })), undefined);
        assert.equal(await stop(api.resume('g1', 1)), undefined);
    }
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

for (const [name, press] of [['Pause', (api) => api.pause('g1')], ['Pause all', (api) => api.pauseAll()], ['Revoke', (api) => api.revoke('g1')]]) {
    test(`${name} holds in the other tab from the press on, until a state after its answer`, async () => {
        const { a, b, both } = twoTabs();
        await both();
        const asked = press(a.api);
        assert.ok(b.api.stopping('g1'), 'at the press, not at the answer');
        assert.equal(b.api.stopping('g2'), name === 'Pause all');
        await b.api.state(null);
        assert.ok(b.api.stopping('g1'), 'no state ends it while it is out');
        await a.end(200);
        await asked;
        assert.ok(b.api.stopping('g1'), 'the state is still to come');
        await b.api.state(null);
        assert.equal(b.api.stopping('g1'), false);
    });
}

test('a stop the server refuses is over in the other tab too, and no other stop with it', async () => {
    const { a, b, both } = twoTabs();
    await both();
    const refused = a.api.pause('g1').catch(() => {}), kept = a.api.revoke('g1').catch(() => {});
    await turn();
    await a.end(409);
    await refused;
    assert.ok(b.api.stopping('g1'), 'the other one is still out');
    await a.end(409);
    await kept;
    assert.equal(b.api.stopping('g1'), false);
});

for (const [again, press] of [['a', 'pause'], ['b', 'pause'], ['a', 'resume'], ['b', 'resume']]) {
    test(`a stop with no answer holds in both tabs, and both say so, until the server answers a ${press} in ${again === 'a' ? 'that' : 'the other'} tab`, async () => {
        const two = twoTabs();
        await two.both();
        const asked = two.a.api.pause('g1').catch(() => {});
        await turn();
        await two.a.end(0);
        await asked;
        await two.both();
        for (const { api } of [two.a, two.b]) assert.deepEqual([api.stopping('g1'), api.unanswered('g1')], [true, true]);
        const next = two[again].api[press]('g1');
        await turn();
        await two[again].end(200);
        await next;
        await two.both();
        for (const { api } of [two.a, two.b]) assert.equal(api.stopping('g1'), false);
    });
}

test('where the tab of the press is closed the other holds on, and its own next press about the agent ends it', async (t) => {
    t.mock.timers.enable({ apis: ['Date'], now: 1000 });
    const { a, b, both } = twoTabs();
    await both();
    a.api.pause('g1').catch(() => {});
    a.port.cut = true;
    t.mock.timers.tick(3600000);
    await b.api.state(null);
    assert.ok(b.api.stopping('g1') && b.api.unanswered('g1'), 'no time that runs out gives anything back');
    const resumed = b.api.resume('g1');
    await turn();
    await b.end(200);
    await resumed;
    await b.api.state(null);
    assert.equal(b.api.stopping('g1'), false);
});

test('the tabs of another AnnZarro hear nothing of it, and a channel that fails holds up no stop', async () => {
    const { a, b, both } = twoTabs(['i1', 'i2']);
    await both();
    a.api.pause('g1').catch(() => {});
    assert.deepEqual([a.api.stopping('g1'), b.api.stopping('g1')], [true, false]);
    const { a: broken } = twoTabs();
    broken.port.postMessage = () => { throw new Error('closed'); };
    const asked = broken.api.pause('g1');
    await turn();
    await broken.end(200);
    assert.deepEqual(await asked, {});
});

const visitor = (secret) => ({ getVisitor: () => secret }), unlocked = (token) => ({ getOwner: () => token });
for (const [who, proofs] of [['two visitors', [visitor('secret-1'), visitor('secret-2')]], ['the owner and a visitor', [unlocked('t1'), visitor('secret-1')]]]) {
    test(`a stop for all agents of ${who} in two tabs is each one's own`, async () => {
        const { a, b, both } = twoTabs(['i1', 'i1'], proofs);
        await both();
        const lost = a.api.pauseAll().catch(() => {});
        assert.equal(b.api.stopping('g2'), false, 'the agents of the other are not stopped');
        await turn();
        await a.end(0);
        await lost;
        for (const paused of [true, false]) {
            const other = b.api.pauseAll(paused);
            await turn();
            await b.end(200);
            await other;
            await both();
            assert.ok(a.api.stopping('g1') && a.api.unanswered('g1'), 'the answer to the other lets nothing go here');
        }
    });
}

test('one owner in two tabs is one, whatever key each was unlocked with, and an unlock or a Lock in one ends no older stop of the other', async () => {
    const { a, b, both } = twoTabs(['i1', 'i1'], [unlocked('t1'), unlocked('t2')]);
    await both();
    const lost = a.api.pauseAll().catch(() => {});
    assert.ok(b.api.stopping('g1'));
    await turn();
    await a.end(0);
    await lost;
    for (const press of [() => b.api.exchangeKey('k'), () => b.api.lockOwner()]) {
        const done = press();
        await turn();
        await b.end(200);
        await done;
        await both();
        assert.ok(a.api.stopping('g1'));
    }
    const again = b.api.pauseAll();
    await turn();
    await b.end(200);
    await again;
    await both();
    assert.deepEqual([a.api.stopping('g1'), b.api.stopping('g1')], [false, false]);
});

test('with sign-in the tabs of one account hear each other, those of two do not, and one that names nobody is not heard', async () => {
    for (const [accounts, heard] of [[['ann', 'ann'], true], [['ann', 'ben'], false], [[null, 'ann'], false], [[null, null], false]]) {
        const { a, b, both } = twoTabs(['i1', 'i1'], [{}, {}], accounts);
        await both();
        a.api.pauseAll().catch(() => {});
        assert.deepEqual([a.api.stopping('g1'), b.api.stopping('g1')], [true, heard], accounts.join());
    }
});

test('what the tabs tell each other holds no secret', async () => {
    const { a, both } = twoTabs(['i1', 'i1'], [visitor('secret-1'), visitor('secret-1')]);
    await both();
    const told = [], post = a.port.postMessage;
    a.port.postMessage = (data) => { told.push(JSON.stringify(data)); post(data); };
    const asked = a.api.pauseAll();
    await turn();
    await a.end(200);
    await asked;
    assert.ok(told.length && !told.join().includes('secret'));
});

for (const [name, press] of [['a new key', (api) => api.newKey()], ['a Lock', (api) => api.lockOwner()]]) {
    test(`${name} that is answered holds nothing in the other tab afterwards`, async () => {
        const { a, b, both } = twoTabs();
        await both();
        const asked = press(a.api);
        assert.ok(b.api.stopping('g1'));
        await turn();
        await a.end(200);
        await asked;
        await both();
        assert.deepEqual([a.api.stopping('g1'), b.api.stopping('g1')], [false, false]);
    });
}

test('a Pause that is out for long in one tab is not over in the other by something given there, only by a press about stopping', async (t) => {
    t.mock.timers.enable({ apis: ['Date'], now: 1000 });
    const { a, b, both } = twoTabs();
    await both();
    a.api.pause('g1').catch(() => {});
    await turn();
    t.mock.timers.tick(2000);
    for (const [press, held] of [[() => b.api.level('g1', 'change', 'p', { version: 1 }), true], [() => b.api.resume('g1'), false]]) {
        const done = press();
        await turn();
        await b.end(200);
        await done;
        await both();
        assert.equal(b.api.stopping('g1'), held);
        assert.ok(a.api.stopping('g1'), 'its own tab waits for its own answer');
    }
});

test('a Lock lets go of the other tab also where that is a visitor by the time of the answer', async () => {
    let token = 't';
    const proof = { getOwner: () => token, getVisitor: () => 'secret-1' };
    const { a, b, both } = twoTabs(['i1', 'i1'], [proof, proof]);
    await both();
    const locked = a.api.lockOwner();
    assert.ok(b.api.stopping('g1'));
    token = null;
    await turn();
    await a.end(200);
    await locked;
    await both();
    assert.equal(b.api.stopping('g1'), false);
});
