/**
 * The agents' stage frame calls nobody (M2 contract 3h item 5): the integrations layer refuses there whatever consent says, and an
 * exported image is turned into a Blob without fetch(), which the stage's connect-src 'self' refuses for a data: URL.
 *
 * Run:  node --test annzarro/tests/js/stage-calls-nobody.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { inStage } = await import('../../../static/js/utils/subset-carry.js');
const { fetchWithPolicy, hostAnswers } = await import('../../../static/js/panels/gene-set-utilities/fetch-policy.js');
const { refusedInStage } = await import('../../../static/js/panels/gene-set-utilities/policy-gate.js');
const { toBlob } = await import('../../../static/js/utils/plot-export.js');

test('outside the stage a request goes out; in the stage it never reaches fetch', async () => {
    const asked = [];
    const fetchImpl = async (url) => { asked.push(url); return new Response('{}', { status: 200 }); };
    assert.equal(inStage(), false);
    await fetchWithPolicy('https://string-db.org/api', {}, { fetchImpl, timeoutMs: 1000, setTimeout, clearTimeout, now: Date.now });
    assert.equal(asked.length, 1);

    globalThis.document = { querySelector: (s) => (s === 'meta[name="annzarro-stage"]' ? {} : null) };
    try {
        assert.equal(inStage(), true);
        await assert.rejects(fetchWithPolicy('https://string-db.org/api', {}, { fetchImpl, timeoutMs: 1000, setTimeout, clearTimeout, now: Date.now }), (err) => err.kind === 'declined' && /agent/.test(err.message));
        assert.equal(await hostAnswers('https://string-db.org/api', { fetchImpl }), false);
        assert.equal(asked.length, 1, 'no second request');
    } finally {
        delete globalThis.document;
    }
});

test('a data: URL becomes a Blob without fetch', async () => {
    const real = globalThis.fetch;
    globalThis.fetch = () => { throw new Error('refused by connect-src'); };
    try {
        const png = await toBlob('data:image/png;base64,iVBORw0KGgo=', 'png');
        assert.equal(png.type, 'image/png');
        assert.deepEqual([...new Uint8Array(await png.arrayBuffer())], [137, 80, 78, 71, 13, 10, 26, 10]);
        const text = await toBlob('data:image/svg+xml,%3Csvg%2F%3E', 'jpeg');
        assert.equal(await text.text(), '<svg/>');
    } finally {
        globalThis.fetch = real;
    }
});

test('in the stage each section is told why instead of being sent', () => {
    const told = [];
    const toFetch = [{ adapter: 'a', key: 'k' }];
    assert.equal(refusedInStage(toFetch, (...args) => told.push(args), false), false);
    assert.equal(told.length, 0);
    assert.equal(refusedInStage(toFetch, (...args) => told.push(args), true), true);
    assert.match(told[0][2].message, /agent/);
});
