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

// ---- the {before, after} rule (7.3) ----
const B = { where: [GT('B', 1)] };
const A = { where: [IN('A', ['x']), GT('B', 1)] };
const log = async () => (await load('app/proposal-intent.js')).createIntentLog();

test('intent log: a step back across the proposal\'s entry restores, forward over it writes again', async () => {
    const l = await log();
    l.record(3, B, A);
    assert.deepEqual(l.after(3, 2, A), B);
    assert.deepEqual(l.after(2, 3, B), A);
});

test('intent log: an intent the user edited since is left to the page', async () => {
    const l = await log();
    l.record(3, B, A);
    const mine = { where: [EQ('C', 9)] };
    assert.equal(l.after(3, 2, mine), undefined);
    assert.equal(l.after(2, 3, mine), undefined);
    assert.equal(l.after(4, 3, mine), undefined);
});

test('intent log: a step that lands on the entry from above, or leaves it upwards, gives back the snapshot; other steps are not touched', async () => {
    const l = await log();
    l.record(3, B, A);
    assert.deepEqual(l.after(4, 3, A), A);
    assert.deepEqual(l.after(3, 4, A), A);
    assert.equal(l.after(5, 4, A), undefined);
    assert.equal(l.after(2, 1, B), undefined);
});

test('intent log: several entries are walked in order, a preview\'s {same, same} restores, and a new push drops what it overwrote', async () => {
    const l = await log();
    const C = { where: [EQ('C', 1), GT('B', 1)] };
    l.record(2, B, A);
    l.record(4, A, C);
    assert.deepEqual(l.after(5, 1, C), B);
    assert.deepEqual(l.after(1, 5, B), C);
    l.record(6, C, C);
    assert.deepEqual(l.after(6, 5, C), C);
    l.pushed(4);                       // the user went back and did something else: entries 4 and up are gone
    assert.equal(l.after(5, 3, C), undefined);
    assert.deepEqual(l.after(2, 1, A), B);
});

test('intent log: the last 10 entries are remembered', async () => {
    const l = await log();
    for (let i = 1; i <= 11; i++) l.record(i * 2, { size: i }, { size: i + 100 });
    assert.equal(l.after(2, 1, { size: 101 }), undefined);
    assert.deepEqual(l.after(4, 3, { size: 102 }), { size: 2 });
});
