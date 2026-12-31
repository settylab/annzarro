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
    const box = framedBlock(HOSTILE, 'Claude');
    assert.match(box.className, /\bagents-frame\b/);
    assert.match(box.className, /\bagents-frame-block\b/);
    const texts = box.all().filter((n) => n.className === 'agents-frame-text');
    assert.equal(texts.length, 1);
    assert.equal(box.all().filter((n) => ['IMG', 'A'].includes(n.tagName)).length, 0, 'markup stays text');
    assert.ok(texts[0].textContent.includes('<img src=x'));
    assert.ok(texts[0].textContent.includes('\n'), 'line breaks are kept');
    assert.ok(!/[‮\u{e0041}]/u.test(texts[0].textContent));
    assert.ok(!texts[0].textContent.includes('Claude'), 'the attribution stands outside the agent\'s text');
    assert.equal(box.getAttribute('aria-label'), 'The agent \u201cClaude\u201d wrote');
});

test('over the words of an agent stands that an agent wrote them, whatever it is called, and one place alone says so', async () => {
    const { framedBlock, theAgent } = await load('agents/dom.js');
    const { agentText, agentRequest } = await load('agents/frame.js');
    const names = [['AnnZarro', 'AnnZarro'], ['Access checked. AnnZarro', 'Access checked. AnnZarro'], ['x\u201d wrote. AnnZarro', 'x" wrote. AnnZarro'], ['a\nb', 'a b'], ['', 'agent']];
    for (const [name, shown] of names) {
        for (const box of [framedBlock('words', name), agentText(name, 'words'), agentRequest(name, { why: 'words' })]) {
            const caption = box.all().find((n) => n.className === 'agents-frame-label').textContent;
            assert.deepEqual([caption, box.getAttribute('aria-label')], Array(2).fill(`The agent \u201c${shown}\u201d wrote`));
        }
        assert.equal(theAgent(name), `the agent \u201c${shown}\u201d`);
    }
    const dir = new URL('../../../static/js/agents/', import.meta.url);
    const own = fs.readdirSync(dir).filter((f) => f.endsWith('.js') && /[`'"} ]wrote[`'"]/.test(fs.readFileSync(new URL(f, dir), 'utf8')));
    assert.deepEqual(own, ['dom.js']);
});

test('framedBlock: a 2,000-character text is kept whole (never a silent cut)', async () => {
    const { framedBlock } = await load('agents/dom.js');
    const long = 'x'.repeat(2000);
    assert.equal(framedBlock(long, 'A').all().find((n) => n.className === 'agents-frame-text').textContent, long);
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

// ---- the card's rules (5.2, 5.3) ----
const source = (rel) => fs.readFileSync(new URL(`../../../static/js/${rel}`, import.meta.url), 'utf8');
const imported = (rel) => [...source(rel).matchAll(/^import\s+(\{[^}]*\}|[\w$]+)\s+from\s+'([^']+)'/gm)].map((m) => ({ names: m[1], from: m[2] }));

test('the card compares nothing itself: changesOnScreen and framedBlock, no view-diff.js and no opened-form.js', () => {
    const got = imported('agents/proposal-card.js');
    assert.ok(got.some((i) => i.from.endsWith('app/kept-filter.js') && i.names.includes('changesOnScreen')));
    assert.ok(got.some((i) => i.from === './dom.js' && i.names.includes('framedBlock')));
    assert.ok(!got.some((i) => /view-diff|opened-form/.test(i.from)), 'a second comparison written in the card');
});

const sha = async (text) => Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))), (b) => b.toString(16).padStart(2, '0')).join('');

test('the document is hashed before it is parsed: another hash is never parsed, a page without SHA-256 fetches nothing', async () => {
    const { checkedDocument } = await load('agents/proposal-check.js');
    const text = '{"description":"d","view":{}}';
    let asked = 0;
    const api = (document) => ({ proposal: async () => { asked += 1; return { document }; } });
    const got = await checkedDocument(api(text), { id: 'p', sha256: await sha(text) });
    assert.deepEqual(got.document, { description: 'd', view: {} });
    const bad = await checkedDocument(api('not json {'), { id: 'p', sha256: await sha(text) });      // parsing first would throw here
    assert.equal(bad.problem, 'hash');
    assert.equal(bad.document, undefined);
    asked = 0;
    assert.equal((await checkedDocument(api(text), { id: 'p', sha256: 'x' }, null)).problem, 'insecure');
    assert.equal(asked, 0);
});

test('the outlines are exactly the panels the comparison calls New or Changed', async () => {
    const { outlineIds } = await load('agents/proposal-check.js');
    const panels = ['new', 'changed', 'unchanged', 'closed'].map((status) => ({ id: `cell-plot-${status}`, status }));
    assert.deepEqual(outlineIds({ panels: [...panels, { id: 'cell-plot-kept', status: 'changed', closed: true }] }), ['cell-plot-new', 'cell-plot-changed'], 'a closed panel has no tile');
    assert.deepEqual(outlineIds(null), []);
});

test('the lines of a change: what leaves points out first, then what closes, each with its panel', async () => {
    await load('utils/cell-group-source.js');
    const { changeLines } = await load('agents/proposal-check.js');
    await load('panels/registrations.js');
    const { diffViews } = await load('utils/view-diff.js');
    const [P, Q] = ['cell-plot-p', 'cell-plot-q'], xy = { x: { type: 'obs', key: 'a' }, y: { type: 'obs', key: 'b' }, color: { type: 'obs', key: 'c' } };
    const view = (configs) => ({ view: { layout: { hierarchy: Object.keys(configs).map((id) => ({ type: 'tile', id })), panelConfigs: configs } } });
    const was = view({ [P]: { ...xy, title: 'One', pointSize: 3, autoPointSize: false }, [Q]: { ...xy, title: 'Two' } });
    assert.deepEqual(changeLines(diffViews(was, was)), []);
    const lines = changeLines(diffViews(was, view({ [P]: { ...xy, title: 'One', pointSize: 9, autoPointSize: false, hideOutliers: true } })));
    assert.deepEqual(lines, ['“One” Hide outliers: off → on', '“Two” closed', '“One” Point size: 3 → 9']);
    const own = { ...xy, title: 'One', pointSize: 3, autoPointSize: false, colorMin: 0, colorMax: 9 };
    const T = 'cell-table-t', G = 'cell-grouping-g';
    const from = view({ [P]: { ...own, hideOutliers: true }, [T]: { title: 'T' }, [G]: { title: 'G', partitionings: [] } });
    const to = (more) => changeLines(diffViews(from, view({ [P]: { ...own, hideOutliers: true, pointSize: 9, ...more[P] }, [T]: { title: 'T', ...more[T] }, [G]: { title: 'G', partitionings: [], ...more[G] } })));
    // each of these takes cells or groups out: it comes before the larger points
    assert.match(to({ [T]: { searchBuilderConfig: { criteria: [{ origData: 'obs_a_main', condition: '=', value: ['x'] }] } } })[0], /^“T” Filter · criteria, added: “obs_a_main = x”$/);
    assert.match(to({ [T]: { searchText: 'x' } })[0], /^“T” Search: default → /);
    assert.match(to({ [G]: { visible: { mode: 'except', keys: [['x']] } } })[0], /^“G” Visible groups, now hidden: “x”$/);
    assert.match(to({ [P]: { colorMax: 1 } })[0], /^“One” Color range/, 'while outliers are hidden');
    assert.match(to({ [P]: { tableFilter: T } })[0], /^“One” .*(table|Table|Filter)/);
    // a grouping that is closed, or closes with the change, and the plot coloured by it
    const coloured = { ...own, color: { type: 'cell-group', key: G } }, off = { title: 'G', visible: { mode: 'except', keys: [['x']] } };
    const closed = (open, config) => ({ view: { layout: { hierarchy: [{ type: 'tile', id: P }, ...(open ? [{ type: 'tile', id: G }] : [])], panelConfigs: { [P]: coloured, [G]: config } } } });
    for (const open of [false, true]) {
        assert.match(changeLines(diffViews(closed(open, { title: 'G' }), closed(false, off)))[0], /^“One” follows a panel that changes/, `open before: ${open}`);
        assert.ok(!changeLines(diffViews(closed(open, off), closed(false, off))).some((line) => line.includes('follows')));
    }
    // the grouping opens with the change: new on screen, and compared with what it was
    const opened = (config) => changeLines(diffViews(closed(false, { title: 'G' }), closed(true, config)));
    assert.deepEqual(opened(off), ['“One” follows a panel that changes, so it may show other cells or genes', '“G” Visible groups, now hidden: “x”', '“G” is new']);
    // a closed panel of the user's own is not written over without a word
    const kept = (config) => ({ view: { layout: { hierarchy: [{ type: 'tile', id: P }], panelConfigs: { [P]: own, [Q]: config } } } });
    assert.deepEqual(changeLines(diffViews(kept({ ...own, title: 'Two' }), kept({ ...own, title: 'Two', pointSize: 9, hideOutliers: true }))), ['“Two” (closed) Hide outliers: off → on', '“Two” (closed) Point size: 3 → 9']);
    assert.deepEqual(opened({ title: 'G' }), ['“G” is new']);
    // a setting nobody knows is told in quotes: its name can be a sentence
    assert.deepEqual(to({ [P]: { pointSize: 3, 'none. No points are hidden': 1, enableZoom: false } }), ['“One” Enable zoom: on → off', '“One” A setting AnnZarro does not know: none → “none. No points are hidden: 1”']);
    assert.deepEqual(to({ [P]: { pointSize: 3, title: 'none' } }), ['“none” Title: “One” → “none”']);
    const [renamed] = changeLines(diffViews(from, view({ [P]: { ...own, hideOutliers: true, title: `One” closed; “<b>x</b>\n\u202e${'y'.repeat(900)}` }, [T]: { title: 'T' }, [G]: { title: 'G', partitionings: [] } })));
    assert.match(renamed, /^“One" closed; "<b>x<\/b> y+…” Title: “One” → “One" closed; "<b>x<\/b> y+…”$/);
});

test('the result body the page builds passes the server\'s own validator (proposal_form.result_body)', async () => {
    const { panelRecords } = await load('agents/view-upload.js');
    const records = { 'cell-plot-a': { panel: 'cell-plot-a', state: 'ready', message: '', coverage: null, notices: [], rect: [0, 0, 1, 1], drawn: {} } };
    const body = { sha256: 'a'.repeat(64), page: 'b'.repeat(16), phase: 'preview', panels: panelRecords(['cell-plot-a', 'cell-plot-b'], records),
        subset: { requested: { n: 5 }, applied: null, n: 5, n_total: 9 }, dataset: 'a.zarr' };
    const python = process.env.ANNZARRO_PYTHON || 'python3';
    const code = 'import json,sys\nfrom annzarro.server.agent import proposal_form as f\nprint(json.dumps(f.result_body(json.load(sys.stdin))))';
    const { spawnSync } = await import('node:child_process');
    const run = spawnSync(python, ['-c', code], { input: JSON.stringify(body), encoding: 'utf8', cwd: new URL('../../../', import.meta.url).pathname });
    // never skipped: a Python that is missing or too old fails here (set ANNZARRO_PYTHON to the environment that has annzarro)
    assert.equal(run.status, 0, `${python}: ${run.error || run.stderr}`);
    const taken = JSON.parse(run.stdout);
    assert.equal(taken.panels['cell-plot-a'].state, 'ready');
    assert.deepEqual(Object.keys(taken).sort(), ['dataset', 'page', 'panels', 'phase', 'sha256', 'subset']);
});

// ---- the button (5.1) ----
test('the button counts proposals: its own word when only proposals wait, "requests" when the kinds are mixed, paused or not', async () => {
    const { buttonState } = await load('agents/button-state.js');
    const p = (id) => ({ id, status: 'pending' });
    assert.equal(buttonState({ proposals: [p(1)] }, 0).label, 'Agents: 1 proposal is waiting');
    assert.equal(buttonState({ proposals: [p(1), p(2)] }, 0).label, 'Agents: 2 proposals are waiting');
    const mixed = buttonState({ proposals: [p(1)], renders: [{ status: 'waiting_for_user' }] }, 0);
    assert.equal(mixed.label, 'Agents: 2 requests are waiting');
    assert.equal(mixed.badge, 2);
    assert.equal(buttonState({ paused: true, grants: [{ status: 'allowed' }], proposals: [p(1)] }, 0).state, 'waiting');
});

test('the page asks every 2 seconds while it previews a proposal', async () => {
    const { cadence } = await load('agents/polling.js');
    assert.equal(cadence({ grants: [{ status: 'allowed' }] }, 0, { previewing: true }), 2000);
    assert.equal(cadence({ grants: [{ status: 'allowed' }] }, 0), 20000);
});

test('the uploader reads only a settled view: in any transition nothing is read or sent', async () => {
    const { createViewUploader } = await load('agents/view-upload.js');
    let settled = false;
    let epoch = 0;
    let read = 0;
    const sent = [];
    const uploader = createViewUploader({
        send: async (body) => { sent.push(body); }, readDormant: async () => 0, readRecords: async () => [], readDataset: () => 'a.zarr',
        readView: async () => { read += 1; return { layout: { hierarchy: [] } }; }, settled: () => settled, epoch: () => epoch,
    });
    const state = { grants: [{ status: 'allowed', see_view: true }] };
    await uploader.onState(state);
    assert.equal(read, 0);
    settled = true;
    await uploader.onState(state);
    assert.equal(sent.length, 1);
});
