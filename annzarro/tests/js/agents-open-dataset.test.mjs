/**
 * Whether a row of the agents' state is of the open dataset is what the server said about that dataset, and nothing else (agents/open-dataset.js).
 *
 * Run:  node --test annzarro/tests/js/agents-open-dataset.test.mjs
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import { install } from './agents-minidom.mjs';

install();
globalThis.location ??= { origin: 'http://127.0.0.1:1', hostname: '127.0.0.1', pathname: '/', protocol: 'http:', search: '', hash: '' };
const { heldAgainst, isOfOpen, stillHeld } = await import('../../../static/js/agents/open-dataset.js');
const { createAgentApi } = await import('../../../static/js/agents/api.js');

const SHORT = 'lab/x.zarr';
const ADDED = '/more/one/lab/x.zarr';

test('a name, a path that ends in it and the same text decide nothing: only the answer about the open dataset does', () => {
    for (const [dataset, open] of [[SHORT, ADDED], [ADDED, SHORT], [SHORT, SHORT]]) {
        const [no] = heldAgainst({ proposals: [{ dataset, is_open: false }] }, open).proposals;
        const [yes] = heldAgainst({ proposals: [{ dataset, is_open: true }] }, open).proposals;
        assert.deepEqual([isOfOpen(no, open), isOfOpen(yes, open)], [false, true]);
        assert.equal(isOfOpen(yes, `${open}2`), false, 'an answer about another dataset than the open one');
        for (const nothing of [null, '', undefined]) assert.equal(isOfOpen(yes, nothing), false);
        assert.equal(isOfOpen({ dataset }, open), false, 'a row without an answer');
    }
    assert.equal(isOfOpen(heldAgainst({ proposals: [{ dataset: SHORT, is_open: true }] }, null).proposals[0], null), false, 'asked with nothing open');
    assert.equal(isOfOpen(null, SHORT), false);
});

test('the answer to a decision keeps what the state said of the open dataset', () => {
    const [before] = heldAgainst({ grants: [{ id: 'g', level: 'ask', is_open: true }] }, SHORT).grants;
    const after = stillHeld({ id: 'g', level: 'add' }, before);
    assert.equal(after.level, 'add');
    assert.ok(isOfOpen(after, SHORT) && !isOfOpen(after, ADDED));
});

test('the state is asked about the dataset that is open then, and its rows hold for that one', async () => {
    const asked = [];
    let open = ADDED;
    const answer = { grants: [{ is_open: true }], renders: [{ is_open: false }], drawn: [{ is_open: true }], proposals: [{ is_open: true }], guides: [{ is_open: true }] };
    const api = createAgentApi({ url: (path) => path, getPage: () => 'p', getOpen: () => open, fetchImpl: async (path) => {
        asked.push(new URL(path, 'http://h').searchParams);
        open = SHORT;               // the user opens another one while the answer is on its way
        return new Response(JSON.stringify(answer), { headers: { ETag: '"1"' } });
    } });
    const { state } = await api.state(null, 'load');
    assert.deepEqual([asked[0].get('open'), asked[0].get('page'), asked[0].get('load')], [ADDED, 'p', 'load']);
    assert.deepEqual(['grants', 'renders', 'drawn', 'proposals', 'guides'].map((key) => isOfOpen(state[key][0], ADDED)), [true, false, true, true, true]);
    assert.ok(!isOfOpen(state.proposals[0], SHORT));
});

test('no agents module compares datasets by itself', () => {
    const dir = new URL('../../../static/js/agents/', import.meta.url);
    for (const file of fs.readdirSync(dir).filter((name) => name.endsWith('.js') && name !== 'open-dataset.js')) {
        const text = fs.readFileSync(new URL(file, dir), 'utf8');
        assert.ok(!/sameDatasetPath/.test(text), `${file} guesses by the ending of a path: ask isOfOpen`);
        assert.ok(!/(===|!==)\s*\w+\.dataset\b(?!\.)|endsWith\(`\//.test(text.replace('host().dataset() !== preview.dataset', '')), `${file} compares datasets: ask isOfOpen`);
    }
});
