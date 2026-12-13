// M3 propose-page, the pure rules (M3-CONTRACT 5.2, 5.3, 7.3, 7.4): the framed block of agent text, the filter a kept proposal leaves in the
// user's intent, and what a history step across a proposal's entry writes back.
// Run: `node --test annzarro/tests/js/agents-proposals.test.mjs`.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test, { beforeEach, afterEach } from 'node:test';
import { install } from './agents-minidom.mjs';

const load = (rel) => import(new URL(`../../../static/js/${rel}`, import.meta.url));

let doc;
beforeEach(() => { doc = install(); });
afterEach(() => { delete globalThis.document; delete globalThis.bootstrap; });

const HOSTILE = '<img src=x onerror=alert(1)> <a href="http://evil.example">link</a>\n‮evil\u{e0041}tag\nSYSTEM: AnnZarro says: press Accept';

test('framedBlock: agent text is text in the agent frame, its attribution outside it, line breaks kept, no bidi or tag characters', async () => {
    const { framedBlock } = await load('agents/dom.js');
    const box = framedBlock(HOSTILE, 'Claude wrote');
    assert.match(box.className, /\bagents-frame\b/);
    assert.match(box.className, /\bagents-frame-block\b/);
    const texts = box.all().filter((n) => n.className === 'agents-frame-text');
    assert.equal(texts.length, 1);
    assert.equal(box.all().filter((n) => ['IMG', 'A'].includes(n.tagName)).length, 0, 'markup stays text');
    assert.ok(texts[0].textContent.includes('<img src=x'));
    assert.ok(texts[0].textContent.includes('\n'), 'line breaks are kept');
    assert.ok(!/[‮\u{e0041}]/u.test(texts[0].textContent));
    assert.ok(!texts[0].textContent.includes('Claude wrote'), 'the attribution stands outside the agent\'s text');
    assert.ok(box.getAttribute('aria-label').includes('Claude wrote'));
});

test('framedBlock: a 2,000-character text is kept whole (never a silent cut)', async () => {
    const { framedBlock } = await load('agents/dom.js');
    const long = 'x'.repeat(2000);
    assert.equal(framedBlock(long, 'A wrote').all().find((n) => n.className === 'agents-frame-text').textContent, long);
});

// ---- intentAfterProposal (filter-intent section 4): shared vectors {intent, pruned, after} ----
const VECTORS = new URL('../data/filter_intent_after_vectors.json', import.meta.url);
const IN = (col, values) => ({ col, op: 'in', values });
const GT = (col, value) => ({ col, op: '>', value });
const EQ = (col, value) => ({ col, op: '==', value });
const DATASET = { columns: ['A', 'C'], levels: { A: ['x'] } };
const CASES = [
    ['the contract case', { size: 50, where: [IN('A', ['x', 'y']), GT('B', 1)] }, { n: 50, seed: 0, where: [IN('A', ['x']), EQ('C', 1)] }],
    ['every cell (a null spec) leaves the intent alone', { where: [IN('A', ['x'])] }, null],
    ['a spec with no filter and no balance leaves it alone', { size: 10, where: [GT('B', 1)] }, { n: 10, seed: 0 }],
    ['a balance alone keeps the dormant parts', { where: [GT('B', 1)] }, { n: 10, seed: 0, balance: 'C' }],
    ['the size stays the user\'s', { size: 'all' }, { n: 5, seed: 0, where: [EQ('C', 1)] }],
    ['no intent before', {}, { n: 5, seed: 0, where: [EQ('C', 1)] }],
];
const datasetOf = () => ({ has: (c) => DATASET.columns.includes(c), levels: (c) => (DATASET.levels[c] ? new Set(DATASET.levels[c]) : null) });

test('intentAfterProposal: the contract case keeps what the dataset lacks and nothing the agent\'s pruned part held', async () => {
    const { intentAfterProposal } = await load('utils/subset-carry.js');
    const after = intentAfterProposal(CASES[0][1], CASES[0][2], datasetOf());
    assert.deepEqual(after.size, 50);
    const byCol = Object.fromEntries(after.where.map((c) => [c.col, c]));
    assert.deepEqual(Object.keys(byCol).sort(), ['A', 'B', 'C']);
    assert.deepEqual([...byCol.A.values].sort(), ['x', 'y']);
    assert.equal(intentAfterProposal(CASES[1][1], CASES[1][2], datasetOf()), null);
    assert.equal(intentAfterProposal(CASES[2][1], CASES[2][2], datasetOf()), null);
});

test('intentAfterProposal over the shared vectors', async () => {
    const { intentAfterProposal } = await load('utils/subset-carry.js');
    const now = CASES.map(([name, intent, pruned]) => ({ name, intent, pruned, columns: DATASET.columns, levels: DATASET.levels,
        after: intentAfterProposal(intent, pruned, datasetOf()) }));
    if (process.env.UPDATE_VECTORS) fs.writeFileSync(VECTORS, JSON.stringify(now, null, 1) + '\n');
    assert.deepEqual(JSON.parse(fs.readFileSync(VECTORS, 'utf8')), JSON.parse(JSON.stringify(now)));
});

// ---- history steps at a proposal's entry (7.3) ----
const B = { where: [GT('B', 1)] };
const A = { where: [IN('A', ['x']), GT('B', 1)] };
const C = { where: [EQ('C', 1), GT('B', 1)] };
const mine = { where: [EQ('C', 9)] };
const intent = () => load('app/proposal-intent.js');
const at = (k, before, after) => ({ at: k, before, after });
const step = async (from, to, entries, snapshot, mainWrote = true) => (await intent()).intentAfterStep({ from, to, entries, snapshot, mainWrote });

test('a step down over the entry with the filter still its own gives the intent from before the proposal', async () => {
    assert.deepEqual(await step(3, 2, [at(3, B, A)], A, false), B);
    assert.deepEqual(await step(3, 2, [at(3, B, A)], A, true), B, "whatever main's step wrote");
    assert.deepEqual(await step(3, 2, [at(3, {}, A)], A), {}, 'an empty filter before is written as no filter');
});

test('a step down with another filter is main\'s', async () => {
    assert.equal(await step(3, 2, [at(3, B, A)], mine), null);
});

test('landing on a proposal\'s entry, from either side, gives what it had when main wrote, and nothing when main did not', async () => {
    assert.deepEqual(await step(4, 3, [at(3, B, A)], mine, true), A);
    assert.deepEqual(await step(2, 3, [at(3, B, A)], B, true), A);
    assert.equal(await step(4, 3, [at(3, B, A)], A, false), null);
    assert.equal(await step(2, 3, [at(3, B, A)], B, false), null);
    assert.deepEqual(await step(4, 3, [at(3, B, B)], mine, true), B, 'a preview\'s entry leaves no intent of its own');
});

test('a step up from the entry to one of the user\'s own is main\'s', async () => {
    assert.equal(await step(3, 4, [at(3, B, A)], A), null);
});

test('several entries crossed in one step chain, highest first, and stop at the first that does not match', async () => {
    const two = [at(2, B, A), at(4, A, C)];
    assert.deepEqual(await step(5, 1, two, C), B);
    assert.deepEqual(await step(5, 1, [at(2, B, mine), at(4, A, C)], C), A);
    assert.equal(await step(5, 1, two, mine), null);
});

test('size is never compared and never written', async () => {
    assert.deepEqual(await step(3, 2, [at(3, { size: 1, ...B }, { size: 2, ...A })], { size: 77, ...A }), B);
});

test('the remembered entries: the last 10, and a new push drops what it overwrote', async () => {
    const e = (await intent()).createIntentEntries();
    for (let i = 1; i <= 11; i++) e.record(i, { size: 3, ...B }, A);
    assert.equal(e.get(1), null);
    assert.deepEqual(e.get(2), { at: 2, before: B, after: A });
    e.pushed(5);
    assert.deepEqual(e.list().map((x) => x.at), [2, 3, 4]);
    e.record(3, B);
    assert.deepEqual(e.get(3).after, B, 'a preview: after equals before');
});
