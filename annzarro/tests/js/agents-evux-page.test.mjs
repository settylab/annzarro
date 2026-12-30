/**
 * The Agents panel as a person reads it (lane ev-ux): a dataset is called by its name, never a cut-off path; which page unlocked is not
 * said unless asked; an agent's quoted name stays framed.
 *
 * Run:  node --test annzarro/tests/js/agents-evux-page.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { install } from './agents-minidom.mjs';

install();
const { datasetWords, datasetElement } = await import('../../../static/js/agents/dataset-name.js');
const { activityParts } = await import('../../../static/js/agents/panel-activity.js');
const { cameWords, howWords } = await import('../../../static/js/agents/allow-facts.js');

const PATH = '/fh/fast/lab/user/somebody/projects/aging/data/bm_aging_annzarro.zarr';
const words = (nodes) => nodes.map((n) => (typeof n === 'string' ? n : n.textContent)).join('');

test('a dataset is called what the server says the dataset button calls it, the whole path its tooltip', () => {
    assert.equal(datasetWords(PATH, { [PATH]: 'aging/data/bm_aging_annzarro.zarr' }), 'aging/data/bm_aging_annzarro.zarr');
    assert.equal(datasetElement(PATH, {}).getAttribute('title'), PATH);
    assert.equal(datasetWords(PATH), 'bm_aging_annzarro.zarr', 'a path the answer does not name reads as its file name, never as a path');
});

test('a long name is cut in the middle: its end stays', () => {
    const cut = datasetWords('x', { x: `${'a'.repeat(60)}_final.zarr` });
    assert.equal([...cut].length, 48);
    assert.ok(cut.startsWith('aaa') && cut.endsWith('_final.zarr') && cut.includes('\u2026'), cut);
});

test('an activity sentence names the dataset, also where the server cut a long path', () => {
    const long = `/data/${'deep/'.repeat(30)}pbmc.zarr`;
    const written = `${long.slice(0, 99)}…`;
    const record = { agent: 'Claude Code', dataset: long, dataset_text: written, text: `"Claude Code" asked to draw 2 plots of ${written}.` };
    const said = words(activityParts(record));
    assert.ok(said.includes(' asked to draw 2 plots of pbmc.zarr.') && !said.includes('/data/'), said);
});

test('which page unlocked is left out of the sentence, and said under Show all', () => {
    const record = { agent: null, text: 'You (page 1a2b) unlocked a page.' };
    assert.equal(words(activityParts(record)), 'You unlocked a page.');
    assert.equal(words(activityParts(record, { full: true })), 'You (page 1a2b) unlocked a page.');
});

test("a local connection is described without repeating where it came from", () => {
    assert.equal(howWords({ via: 'local' }), 'under your account, without a code');
});

test('a card says nothing of an address nobody knows, the question does', () => {
    const now = new Date('2026-12-30T10:00:00Z'), asks = { created: '2026-12-30T09:00:00Z', last_address: null };
    const time = cameWords(asks, now), unknown = 'From an address that was not recorded';
    assert.ok(time && !time.includes('From') && !time.includes('\u00b7'), time);
    assert.equal(cameWords({ ...asks, last_address: '10.0.0.1' }, now), `From 10.0.0.1 \u00b7 ${time}`);
    assert.equal(cameWords(asks, now, unknown), `${unknown} \u00b7 ${time}`);
});
