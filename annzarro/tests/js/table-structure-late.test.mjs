/**
 * With a part of the cells shown and a condition saved, a table waits a moment for the dataset's structure (table-data.js tellKnown).
 * What happens to the table in that moment: values that arrive are in its definitions, and a load that was given up ends as one given up.
 *
 * Run:  node --test annzarro/tests/js/table-structure-late.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const doc = new EventTarget();
Object.assign(doc, { getElementById: () => null, createElement: () => ({}), querySelector: () => null, querySelectorAll: () => [] });
globalThis.document = doc;
globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.CustomEvent = class extends Event { constructor(type, init = {}) { super(type); this.detail = init.detail; } };
globalThis.fetch = async () => ({ ok: false, status: 404, headers: new Map(), json: async () => ({}) });

const { DataManager } = await import('../../../static/js/data-manager.js');
const { loadTableData } = await import('../../../static/js/panels/table-utilities/table-data.js');
const { TableColumns } = await import('../../../static/js/panels/table-utilities/table-columns.js');
const CELLS = ['c0', 'c1', 'c2'];
const KIND = { type: 'obs', key: 'kind', column: '' }, DEPTH = { type: 'obs', key: 'depth', column: '' };
const FILTER = { logic: 'AND', criteria: [{ condition: '=', data: 'kind', origData: 'obs_kind_main', type: 'string', value: ['T '] }] };
let structure = null;         // answers the structure that is waited for
Object.assign(DataManager, {
    getCurrentDataset: () => '/fixture.zarr', isDatasetLoaded: () => true, getSubset: () => ({ n: 3, seed: 0, part: 0 }),
    getCells: () => CELLS, getCellsForPanel: () => CELLS, getGenes: () => ['g0'],
    getDatasetStructure: () => new Promise((done) => { structure = () => done({}); }),
    loadObs: async ({ columns }) => ({ data: { [columns[0]]: columns[0] === 'kind' ? ['T <a>', 'B', 'T <a>'] : [1, 2, 3] } })
});
const turns = () => new Promise((done) => setTimeout(done, 20));

test('values that arrive while the structure is waited for are in the table\'s definitions', async () => {
    const load = loadTableData({ id: 't1', columns: [KIND], searchBuilderConfig: FILTER }, 'cells');
    await turns();
    structure();
    const made = (await load).columns[1];
    assert.deepEqual([...made.names()].sort(), ['B', 'T <a>']);
    TableColumns.release('t1');
});

test('a table closed while the structure is waited for ends as a load given up, not as an error', async () => {
    const load = new AbortController();
    const made = loadTableData({ id: 't2', columns: [KIND], searchBuilderConfig: FILTER }, 'cells', load.signal);
    await turns();
    load.abort();
    TableColumns.release('t2');
    structure();
    await assert.rejects(made, { name: 'AbortError' });
});

test('a column added while the structure is waited for: the older load is given up, the newer one has both columns', async () => {
    const settings = { id: 't3', columns: [KIND], searchBuilderConfig: FILTER }, older = new AbortController();
    const first = loadTableData(settings, 'cells', older.signal), givenUp = assert.rejects(first, { name: 'AbortError' });
    await turns();
    const answerFirst = structure;
    settings.columns.push(DEPTH);
    older.abort();
    const second = loadTableData(settings, 'cells');
    await turns();
    structure();
    assert.equal((await second).columns.length, 3);
    answerFirst();
    await givenUp;
    assert.deepEqual(TableColumns.entries('t3').map((e) => e.key), ['obs_kind_main', 'obs_depth_main']);
    TableColumns.release('t3');
});

test('a column added before the older load is given up does not make it an error', async () => {
    const settings = { id: 't4', columns: [KIND], searchBuilderConfig: FILTER };
    const load = loadTableData(settings, 'cells');
    await turns();
    settings.columns.push(DEPTH);
    structure();
    assert.equal((await load).columns.length, 2);
    TableColumns.release('t4');
});

test('a column taken away while the structure is waited for: the older load is given up, the newer one has the column that stays', async () => {
    const settings = { id: 't5', columns: [KIND, DEPTH], searchBuilderConfig: FILTER }, older = new AbortController();
    const first = loadTableData(settings, 'cells', older.signal), givenUp = assert.rejects(first, { name: 'AbortError' });
    await turns();
    const answerFirst = structure;
    settings.columns.pop();
    older.abort();
    const second = loadTableData(settings, 'cells');
    await turns();
    structure();
    assert.equal((await second).columns.length, 2);
    TableColumns.prune('t5', settings.columns);          // as the panel does once the newer table's data is there
    assert.deepEqual(TableColumns.entries('t5').map((e) => e.key), ['obs_kind_main']);
    answerFirst();
    await givenUp;
    TableColumns.release('t5');
});
