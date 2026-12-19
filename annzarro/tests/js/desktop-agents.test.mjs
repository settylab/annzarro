/**
 * The desktop app's agent rules (M3-CONTRACT 10), as pure functions: the owner handshake held to the Python client by shared vectors,
 * the header rule, the hidden window's policy and the token's renewal.
 *
 * Run:  node --test annzarro/tests/js/desktop-agents.test.mjs
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { createHmac } from 'node:crypto';
import { readFileSync } from 'node:fs';
import http from 'node:http';

const require = createRequire(import.meta.url);
const agents = require('../../desktop/electron/agents-logic.js');
const VECTORS = JSON.parse(readFileSync(new URL('../agent/bridge/handshake_vectors.json', import.meta.url), 'utf8'));

const INSTANCE = '3f9c21ab6d0e4c57a1b2c3d4e5f60718';
const SECRET = VECTORS.secret;
const ORIGIN = 'http://127.0.0.1:39487';
const RUN = { instance: INSTANCE, url: ORIGIN, pid: 1234567, secret: SECRET, port: 39487 };

test('the handshake encodings are the Python client\'s (shared vectors)', () => {
    for (const v of VECTORS.vectors) assert.equal(agents.mac(SECRET, v.fields), v.mac, v.fields.join('|'));
});

test('only the run file of this server, at its own loopback address, is taken', () => {
    const ok = agents.parseRunFile(JSON.stringify(RUN), { instance: INSTANCE, origin: ORIGIN });
    assert.equal(ok.url, ORIGIN);
    const bad = [
        { ...RUN, url: 'http://127.0.0.1:1' }, { ...RUN, url: 'http://localhost:39487' }, { ...RUN, url: 'http://192.0.2.1:39487' },
        { ...RUN, url: `${ORIGIN}/x` }, { ...RUN, instance: 'f'.repeat(32) }, { ...RUN, secret: 'ab' }, null,
    ];
    for (const record of bad) assert.equal(agents.parseRunFile(JSON.stringify(record), { instance: INSTANCE, origin: ORIGIN }), null, JSON.stringify(record));
    assert.equal(agents.parseRunFile('not json', { instance: INSTANCE, origin: ORIGIN }), null);
});

test('a run file that names its machine (and the request token) is still taken', () => {
    const record = { ...RUN, machine: 'BOOT-ID-OF-NODE-A', host: 'node01', request_token: 'RUN-TOKEN' };
    assert.equal(agents.parseRunFile(JSON.stringify(record), { instance: INSTANCE, origin: ORIGIN }).url, ORIGIN);
});

const proofOf = (fields) => createHmac('sha256', Buffer.from(SECRET, 'hex')).update(fields.join('\0')).digest('hex');

/** A stand-in for the server's three routes; `wrong` makes its proof with another secret; records every request. */
async function fakeServer({ wrong = false, closeAfterHello = 0, expires = '2030-01-08T00:00:00+00:00' } = {}) {
    const seen = [];
    let hellos = 0;
    const server = http.createServer((req, res) => {
        let body = '';
        req.on('data', (d) => { body += d; });
        req.on('end', () => {
            const sent = body ? JSON.parse(body) : {};
            seen.push({ path: req.url, headers: req.headers, sent, port: req.socket.remotePort });
            const answer = (data, headers = {}) => { res.writeHead(200, { 'Content-Type': 'application/json', ...headers }); res.end(JSON.stringify(data)); };
            if (req.url === '/api/v1/agent/local/hello') {
                const proof = proofOf(['server', INSTANCE, sent.nonce]);
                const close = hellos++ < closeAfterHello;
                return answer({ instance: INSTANCE, nonce: 'a'.repeat(32), proof: wrong ? proof.replace(/./, (c) => (c === '0' ? '1' : '0')) : proof }, close ? { Connection: 'close' } : {});
            }
            if (req.url === '/api/v1/agent/local/unlock') return answer({ key: 'k'.repeat(32) });
            if (req.url === '/api/v1/agent/owner') return answer({ token: 'azown_' + 't'.repeat(43), instance: INSTANCE, ...(expires ? { expires, idle_s: 86400 } : {}) });
            res.writeHead(404); res.end();
        });
    });
    await new Promise((r) => server.listen(0, '127.0.0.1', r));
    const run = { ...RUN, url: `http://127.0.0.1:${server.address().port}` };
    return { run, seen, close: () => new Promise((r) => { server.closeAllConnections(); server.close(r); }) };
}

test('the handshake: the server proves itself first, on the connection the client proof then goes over', async () => {
    const s = await fakeServer();
    try {
        const got = await agents.ownerToken(s.run);
        assert.equal(got.token, 'azown_' + 't'.repeat(43));
        assert.equal(got.expires, '2030-01-08T00:00:00+00:00');
        assert.deepEqual(s.seen.map((r) => r.path), ['/api/v1/agent/local/hello', '/api/v1/agent/local/unlock', '/api/v1/agent/owner']);
        assert.equal(s.seen[1].sent.proof, proofOf(['client', INSTANCE, 'a'.repeat(32), 'unlock']));
        assert.equal(s.seen[0].port, s.seen[1].port, 'the same connection');
        for (const r of s.seen) assert.ok(!('origin' in r.headers) && !('sec-fetch-site' in r.headers), r.path);
    } finally { await s.close(); }
});

test('a server proof that does not verify sends nothing further', async () => {
    const s = await fakeServer({ wrong: true });
    try {
        await assert.rejects(agents.ownerToken(s.run), /not the AnnZarro/);
        assert.deepEqual(s.seen.map((r) => r.path), ['/api/v1/agent/local/hello']);
    } finally { await s.close(); }
});

test('a connection that ended is proved again before the client proof goes', async () => {
    const s = await fakeServer({ closeAfterHello: 1 });
    try {
        await agents.ownerToken(s.run);
        assert.deepEqual(s.seen.map((r) => r.path).slice(0, 3), ['/api/v1/agent/local/hello', '/api/v1/agent/local/hello', '/api/v1/agent/local/unlock']);
        assert.equal(s.seen[1].port, s.seen[2].port);
    } finally { await s.close(); }
    const always = await fakeServer({ closeAfterHello: 99 });
    try {
        await assert.rejects(agents.ownerToken(always.run));
        assert.ok(!always.seen.some((r) => r.path.endsWith('unlock')), 'no client proof on a connection that did not prove itself');
    } finally { await always.close(); }
});

const AGENT = `${ORIGIN}/api/v1/agent/state`;
const give = (d) => agents.wantsOwner(d, ORIGIN);

test('the header goes to agent paths of the server, from its own frames or the hidden window\'s own navigation', () => {
    for (const url of [AGENT, `${ORIGIN}/agent/stage?dataset_path=a.zarr`, `${ORIGIN}/agent/lane`]) assert.equal(give({ url, frameOrigin: ORIGIN }), true, url);
    assert.equal(give({ url: `${ORIGIN}/agent/lane`, frameOrigin: null, isAppNav: true }), true);
    assert.equal(give({ url: AGENT, frameOrigin: null }), false, 'no frame');
    assert.equal(give({ url: AGENT, frameOrigin: 'file://' }), false, 'a file: frame');
    assert.equal(give({ url: AGENT, frameOrigin: 'null' }), false);
    assert.equal(give({ url: AGENT, frameOrigin: 'http://192.0.2.1' }), false, 'another origin');
    assert.equal(give({ url: AGENT, frameOrigin: 'http://127.0.0.1:39488' }), false, 'another port\'s frame');
    assert.equal(give({ url: 'http://127.0.0.1:39488/api/v1/agent/state', frameOrigin: ORIGIN }), false, 'another port');
    assert.equal(give({ url: 'http://localhost:39487/api/v1/agent/state', frameOrigin: ORIGIN }), false);
    for (const path of ['/api/v1/datasets', '/', '/agent/stage/x', '/agent/lanes', '/mcp', '/api/v1/agent', '/api/v1/agent/../datasets', '/api/v1/agent/%2e%2e/datasets']) {
        assert.equal(give({ url: `${ORIGIN}${path}`, frameOrigin: ORIGIN }), false, path);
    }
    assert.equal(give({ url: AGENT, frameOrigin: ORIGIN }, null), true);
    assert.equal(agents.wantsOwner({ url: AGENT, frameOrigin: ORIGIN }, null), false, 'no server');
});

test('a header a page set is removed, whatever its spelling; the app\'s own is added only where wanted', () => {
    const headers = { Accept: '*/*', 'x-annzarro-owner': 'azown_page', 'X-ANNZARRO-OWNER': 'azown_page2' };
    assert.deepEqual(agents.withOwner(headers, false, 'azown_app'), { Accept: '*/*' });
    assert.deepEqual(agents.withOwner(headers, true, null), { Accept: '*/*' });
    assert.deepEqual(agents.withOwner(headers, true, 'azown_app'), { Accept: '*/*', 'X-AnnZarro-Owner': 'azown_app' });
    assert.equal(headers['x-annzarro-owner'], 'azown_page', 'the input is not changed');
});

test('who makes a request: the frame, a frame navigation\'s parent, never a main navigation', () => {
    const page = { origin: ORIGIN, parent: null };
    page.top = page;
    const child = { origin: 'null', parent: page, top: page };
    assert.equal(agents.requesterOrigin({ resourceType: 'xhr', frame: page }), ORIGIN);
    assert.equal(agents.requesterOrigin({ resourceType: 'subFrame', frame: child }), ORIGIN, 'the stage\'s navigation is its parent\'s');
    const foreign = { origin: 'file://', parent: null };
    foreign.top = foreign;
    assert.equal(agents.requesterOrigin({ resourceType: 'subFrame', frame: { origin: ORIGIN, parent: foreign, top: foreign } }), 'file://');
    assert.equal(agents.requesterOrigin({ resourceType: 'mainFrame', frame: page }), null);
    assert.equal(agents.requesterOrigin({ resourceType: 'xhr', frame: null }), null);
});

test('the hidden window exists while it is wanted, a main window is open and the server runs', () => {
    const on = { wanted: true, mainWindows: 1, serverUp: true, exists: false, crashed: false, madeAt: 0, now: 100000 };
    assert.deepEqual(agents.laneAction(on), { action: 'create' });
    assert.deepEqual(agents.laneAction({ ...on, exists: true }), { action: 'keep' });
    for (const off of [{ wanted: false }, { mainWindows: 0 }, { serverUp: false }]) {
        assert.deepEqual(agents.laneAction({ ...on, ...off, exists: true }), { action: 'destroy' }, JSON.stringify(off));
        assert.deepEqual(agents.laneAction({ ...on, ...off }), { action: 'keep' }, JSON.stringify(off));
    }
    assert.deepEqual(agents.laneAction({ ...on, crashed: true, madeAt: 95000 }), { action: 'wait', ms: 5000 });
    assert.deepEqual(agents.laneAction({ ...on, crashed: true, madeAt: 90000 }), { action: 'create' });
});

test('the token is renewed when a quarter of its time is left, and without an end only when refused', () => {
    const now = Date.parse('2030-01-01T00:00:00+00:00');
    assert.equal(agents.renewDelay('2030-01-05T00:00:00+00:00', now), 3 * 86400 * 1000);
    assert.equal(agents.renewDelay('2029-01-01T00:00:00+00:00', now), 0);
    assert.equal(agents.renewDelay(undefined, now), null);
    assert.equal(agents.renewDelay('soon', now), null);
});
