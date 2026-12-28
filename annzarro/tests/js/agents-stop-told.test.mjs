/** A stop is told of from its press to its answer (static/js/agents/api.js, `watchStops`), and is sent whatever becomes of that. */
import assert from 'node:assert/strict';
import test from 'node:test';

import { createAgentApi } from '../../../static/js/agents/api.js';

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
