/**
 * A Gene Plot that is still loading as other cells of the open dataset are
 * chosen: it reads nothing along the cells, so no load is started for them
 * (utils/notify-panels.js), and the one under way goes on. A dataset that was
 * opened meanwhile, again or another one, and a plot that does read the cells
 * drop it as before.
 *
 * Run:  node --test annzarro/tests/js/gene-plot-other-cells.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

// callable and chainable: stands in for jQuery and for every element the page makes
const chain = new Proxy(function () {}, {
    get: (t, k) => (k === 'length' ? 0 : k === Symbol.toPrimitive ? () => '' : chain),
    apply: () => chain
});
globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {}, getComputedStyle: () => ({ position: 'relative' }) };
globalThis.document = { createElement: () => mkEl(), createTextNode: () => mkEl(), createDocumentFragment: () => mkEl(), addEventListener() {},
    dispatchEvent() {}, getElementById: () => null, querySelector: () => null, querySelectorAll: () => [], body: chain };
/** An element that keeps its children and its attributes; nothing else of the page is asked. */
function mkEl() {
    const own = new Map(), el = { style: {}, dataset: {}, children: [], innerHTML: '', textContent: '', ownerDocument: globalThis.document,
        classList: { add() {}, remove() {}, toggle() {}, contains: (name) => (own.get('class') || '').split(' ').includes(name) },
        setAttribute: (name, value) => { own.set(name, String(value)); }, getAttribute: (name) => own.get(name) ?? null, removeAttribute: (name) => { own.delete(name); },
        appendChild: (child) => { el.children.push(child); return child; }, insertBefore: (child) => { el.children.push(child); return child; },
        removeChild: (child) => { el.children = el.children.filter((one) => one !== child); }, remove() {}, contains: () => false, closest: () => null,
        querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, removeEventListener() {} };
    return el;
}
globalThis.requestAnimationFrame = (fn) => setTimeout(fn, 0);
globalThis.jQuery = chain;
globalThis.$ = chain;
globalThis.Plotly = new Proxy({}, { get: () => () => Promise.resolve() });

const { DataManager } = await import('../../../static/js/data-manager.js');
const { loadDataAndCreatePlot } = await import('../../../static/js/panels/plot-utilities/plot-make.js');
const { isPlotDataCurrent } = await import('../../../static/js/panels/plot-utilities/plot-update.js');

const GENES = Array.from({ length: 20 }, (_, i) => `g${i}`);
let generation, opening, meanwhile;
const own = { generation: DataManager.getDatasetGeneration, opening: DataManager.getDatasetOpening, path: DataManager.getCurrentDataset };
Object.assign(DataManager, {
    getCells: () => ['c0', 'c1'], getGenes: () => [...GENES], getCurrentDataset: () => '/a.zarr',
    getDatasetGeneration: () => generation, getDatasetOpening: () => opening,
    getCellIndex: () => -1, resolveCellIndex: async () => -1, getGeneIndex: () => -1,
    getFocusedCell: () => null, getFocusedGene: () => null, getSubsetParam: () => null,
    getDatasetStructure: async () => ({ var: { columns: ['mean', 'sd'] } }),
    loadVar: async ({ columns }) => {
        if (meanwhile) { const now = meanwhile; meanwhile = null; now(); }
        await new Promise(r => setTimeout(r, 5));
        return { data: { [columns[0]]: GENES.map((_, i) => i) } };
    }
});
const otherCells = () => { generation += 1; };
const openedAgain = () => { generation += 1; opening += 1; };

/** A Gene Plot's whole load, with `event` while its values are read: whether its data is the page's own at the end. */
async function loaded(event, more = {}, signal = null) {
    generation = 7; opening = 3; meanwhile = event;
    const data = { entities: 'genes' };
    const plot = { ...mkEl(), id: 'plot-container-p', isConnected: true, layout: {}, data: [], on() {}, removeAllListeners() {},
        parentNode: { querySelector: () => null, insertBefore() {}, appendChild() {}, children: [] } };
    await loadDataAndCreatePlot(mkEl(), plot, { x: { type: 'var', key: 'mean' }, y: { type: 'var', key: 'sd' }, z: null, color: { type: 'none' },
        highlightFocusedGene: false, tableFilter: 'none', pointSize: 3, pointOpacity: 0.8, ...more }, data, 'p', signal);
    assert.equal(meanwhile, null, 'the case: it came while the values were read');
    return isPlotDataCurrent(data);
}

test('a load with nothing beside it is current: the measure', async () => {
    assert.equal(await loaded(() => {}), true);
});

test('other cells leave the load of a gene plot that does not read them, once or five times', async () => {
    assert.equal(await loaded(otherCells), true);
    assert.equal(await loaded(() => { for (let i = 0; i < 5; i += 1) otherCells(); }), true);
});

test('a dataset opened meanwhile drops it, with other cells beside it or not', async () => {
    assert.equal(await loaded(openedAgain), false);
    assert.equal(await loaded(() => { otherCells(); openedAgain(); otherCells(); }), false);
});

test('a gene plot that reads the cells, by a hover column or a table filter, is dropped: the page loads it anew', async () => {
    assert.equal(await loaded(otherCells, { hoverInfo: [{ type: 'obs', key: 'n' }] }), false);
    assert.equal(await loaded(otherCells, { tableFilter: 'cell-table-T' }), false);
});

test('a load that was ended stays ended', async () => {
    const ended = new AbortController();
    assert.equal(await loaded(() => { otherCells(); ended.abort(); }, {}, ended.signal), false);
});

test('every opening is counted beside the number, one that fails and is taken back too; other cells move the number alone', async () => {
    let refuse = '';
    globalThis.fetch = async (url) => {
        const at = String(url);
        if (refuse && at.includes(refuse)) return new Response(JSON.stringify({ detail: 'made to fail' }), { status: 500, headers: { 'content-type': 'application/json' } });
        const body = at.includes('dataset_structure') ? { status: 'success', n_obs: 2, n_vars: 20, obs: {}, var: {}, obsm: {}, varm: {}, layers: [] }
            : at.includes('/genes') ? { genes: GENES } : at.includes('/cells') ? { cells: ['c0', 'c1'] } : {};
        return new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } });
    };
    const moved = async (act) => {
        const before = [own.generation(), own.opening()];
        await act();
        return [own.generation() - before[0], own.opening() - before[1]];
    };
    assert.deepEqual(await moved(() => DataManager.setCurrentDataset('/a.zarr')), [1, 1]);
    assert.deepEqual(await moved(() => DataManager.setCurrentDataset('/a.zarr')), [1, 1], 'the same one again');
    refuse = '/genes'; DataManager.clearCache();
    assert.deepEqual(await moved(() => assert.rejects(DataManager.setCurrentDataset('/b.zarr'))), [2, 2], 'failed after it took over');
    refuse = 'dataset_structure'; DataManager.clearCache();
    assert.deepEqual(await moved(() => assert.rejects(DataManager.setCurrentDataset('/b.zarr'))), [1, 1], 'failed before it took over: reads that named no dataset were of the other one');
    assert.equal(own.path(), '/a.zarr', 'taken back');
    refuse = '';
    assert.deepEqual(await moved(() => DataManager.reloadSubset()), [1, 0], 'other cells');
});
