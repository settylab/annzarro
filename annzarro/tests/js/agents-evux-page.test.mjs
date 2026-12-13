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
const { datasetWords, datasetElement, middleCut } = await import('../../../static/js/agents/dataset-name.js');
const { activityParts } = await import('../../../static/js/agents/panel-activity.js');
const { howWords } = await import('../../../static/js/agents/allow-facts.js');

const PATH = '/fh/fast/lab/user/somebody/projects/aging/data/bm_aging_annzarro.zarr';
const words = (nodes) => nodes.map((n) => (typeof n === 'string' ? n : n.textContent)).join('');

test('a dataset is its file name, and the whole path is its tooltip', () => {
    assert.equal(datasetWords(PATH), 'bm_aging_annzarro.zarr');
    assert.equal(datasetElement(PATH).getAttribute('title'), PATH);
});

test('an open dataset is called what the dataset button calls it', () => {
    assert.equal(datasetWords(PATH, { open: [{ path: PATH, label: 'aging/bm.zarr' }] }), 'bm.zarr');
});

test('two datasets with one file name are told apart by their folder', () => {
    const other = '/data/young/bm_aging_annzarro.zarr';
    assert.equal(datasetWords(PATH, { known: [PATH, other] }), 'data/bm_aging_annzarro.zarr');
    assert.equal(datasetWords(other, { known: [PATH, other] }), 'young/bm_aging_annzarro.zarr');
});

test('a long name is cut in the middle: its end stays', () => {
    const cut = middleCut(`${'a'.repeat(60)}_final.zarr`, 30);
    assert.equal([...cut].length, 30);
    assert.ok(cut.startsWith('aaa') && cut.endsWith('_final.zarr') && cut.includes('…'), cut);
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
    assert.equal(howWords({ via: 'local' }), 'without a pairing code');
});
