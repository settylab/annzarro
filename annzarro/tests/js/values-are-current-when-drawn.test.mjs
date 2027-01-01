/**
 * What a plot draws in place it draws from `data`: so `data` counts as current from the moment its picture is made, not from the
 * moment its series are read. Between the two a load still waits (a hover column, a column's own colors), and it can be canceled
 * there: another color map or a filter chosen then would paint the new values under the names of the old ones.
 *
 * Run:  node --test annzarro/tests/js/values-are-current-when-drawn.test.mjs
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
const { updateByUser, updatePlotElements, isPlotDataCurrent } = await import('../../../static/js/panels/plot-utilities/plot-update.js');
const { beginLoad, endLoad } = await import('../../../static/js/utils/load-scope.js');
const { registerPlot, requestUpdate, takeLanded } = await import('../../../static/js/panels/plot-utilities/request-update.js');

const GENES = Array.from({ length: 20 }, (_, i) => `g${i}`);
let generation = 7, onHover = null;
Object.assign(DataManager, {
    getCells: () => ['c0', 'c1'], getGenes: () => [...GENES], getCurrentDataset: () => '/a.zarr',
    getDatasetGeneration: () => generation, getDatasetOpening: () => 3,
    getCellIndex: () => -1, resolveCellIndex: async () => -1, getGeneIndex: () => -1,
    getFocusedCell: () => null, getFocusedGene: () => null, getSubsetParam: () => null,
    getDatasetStructure: async () => ({ var: { columns: ['mean', 'sd', 'late'] } }),
    loadVar: async ({ columns }) => {
        if (columns[0] === 'late' && onHover) await onHover();
        return { data: { [columns[0]]: GENES.map((_, i) => i) } };
    }
});
const settings = { x: { type: 'var', key: 'mean' }, y: { type: 'var', key: 'sd' }, z: null, color: { type: 'none' },
    hoverInfo: [{ type: 'var', key: 'late' }], highlightFocusedGene: false, tableFilter: 'none', pointSize: 3, pointOpacity: 0.8 };
const host = () => ({ ...mkEl(), id: 'plot-container-p', isConnected: true, layout: {}, data: [{ type: 'scattergl', name: 'A', x: [], y: [] }], on() {},
    removeAllListeners() {}, parentNode: { querySelector: () => null, insertBefore() {}, appendChild() {}, children: [] } });

/** A whole load whose series are in and whose hover column is still read; `letGo` answers it, `done` is its end. */
async function reading(data, plot = host(), signal = null) {
    let letGo;
    const held = new Promise((r) => { letGo = r; });
    const done = new Promise((reached) => { onHover = () => { reached(); return held; }; }).then(() => ({ plot, letGo, ended }));
    const ended = loadDataAndCreatePlot(mkEl(), plot, { ...settings }, data, 'p', signal);
    return done;
}

test('values that are read and not drawn yet are left alone by a draw in place; drawn, they are current', async () => {
    const data = { entities: 'genes' };
    const { plot, letGo, ended } = await reading(data);
    assert.equal(data.x.values.length, GENES.length, 'the case: the series are in');
    assert.equal(isPlotDataCurrent(data), false);
    const drawn = [];
    globalThis.Plotly = new Proxy({}, { get: (t, name) => () => { drawn.push(name); return Promise.resolve(); } });
    await updatePlotElements(plot, data, settings, () => drawn.push('loaded anew'), { colors: true, colorScale: true, filter: true });
    assert.deepEqual(drawn, []);
    letGo();
    await ended;
    assert.equal(isPlotDataCurrent(data), true);
});

test('a load canceled between its values and its picture leaves nothing current', async () => {
    const data = { entities: 'genes' };
    const load = new AbortController();
    const { letGo, ended } = await reading(data, host(), load.signal);
    load.abort();
    letGo();
    await ended;
    assert.equal(isPlotDataCurrent(data), false);
});

test('of two loads of one dataset the older one, let go first, does not make the newer one\'s values count', async () => {
    const data = { entities: 'genes' };
    const first = await reading(data), second = await reading(data, first.plot);
    first.letGo();
    await first.ended;
    assert.equal(isPlotDataCurrent(data), false, 'the newer one has not drawn yet');
    second.letGo();
    await second.ended;
    assert.equal(isPlotDataCurrent(data), true);
});

test('another dataset opened after the values were read: they are not drawn', async () => {
    const data = { entities: 'genes' };
    const opening = DataManager.getDatasetOpening;
    const { letGo, ended } = await reading(data);
    generation += 1; DataManager.getDatasetOpening = () => 4;
    letGo();
    await ended;
    DataManager.getDatasetOpening = opening;
    assert.equal(isPlotDataCurrent(data), false);
});

/** A plot whose color has landed in `data` while its x is still read; what a draw in place owes for it is asked with `takeLanded`. */
async function colorLanded() {
    const plot = host();
    registerPlot(plot, { needsFull: () => false, fullLoad() {}, load: (role) => (role === 'color' ? Promise.resolve('values') : new Promise(() => {})),
        write: () => ({ colors: true, layout: true }), draw: async () => {} });
    requestUpdate(plot, ['x', 'color']);
    await new Promise((r) => { setTimeout(r, 5); });
    return plot;
}
const flags = { colors: true, layout: true };
const drawnData = () => ({ entities: 'genes', generation, genes: ['g0'], x: { values: [1] }, y: { values: [2] }, colorType: 'none', color: null });

test('a draw that comes over a refusal leaves what has landed to the load it begins', async () => {
    const plot = await colorLanded();
    let loads = 0;
    plot.__azRefused = true;
    await updatePlotElements(plot, drawnData(), settings, () => { loads++; }, { styling: true });
    assert.deepEqual([loads, takeLanded(plot)], [1, flags]);
});

test('a draw that finds nothing current leaves what has landed owed', async () => {
    const plot = await colorLanded();
    let loads = 0;
    await updatePlotElements(plot, { ...drawnData(), generation: null }, settings, () => { loads++; }, { styling: true });
    assert.deepEqual([loads, takeLanded(plot)], [0, flags]);
});

test('a draw that fails: the names of before stand, and the whole plot is loaded, with what had landed', async () => {
    const plot = await colorLanded(), before = { x: settings.x };
    let loads = 0;
    plot.__azDrawnSources = before;
    const data = { ...drawnData(), sources: { x: { type: 'var', key: 'late' } } };
    globalThis.Plotly = new Proxy({}, { get: () => () => { throw new Error('no drawing'); } });
    await updatePlotElements(plot, data, settings, () => { loads++; }, { styling: true });
    globalThis.Plotly = new Proxy({}, { get: () => () => Promise.resolve() });
    assert.deepEqual([loads > 0, plot.__azDrawnSources === before, takeLanded(plot)], [true, true, {}]);
});

test("a change the user makes loads a plot whose values were never drawn; not while a load of it, or an opening, is under way", async () => {
    const change = (plot, data) => { let loads = 0; return updateByUser(plot, data, settings, () => { loads++; }, { styling: true }).then(() => loads); };
    const canceled = { entities: 'genes', generation: null, x: { values: [1] }, y: { values: [1] } }, plot = host();
    assert.equal(await change(plot, canceled), 1, 'canceled');
    assert.equal(await change(plot, { ...canceled, generation: generation - 1 }), 1, 'an opening that did not come has moved the number');
    const drawn = { ...host(), data: [{ type: 'scattergl', name: 'A', x: [1], y: [2], text: ['g0'], customdata: ['g0'], marker: {} }] };
    assert.equal(await change(drawn, drawnData()), 0, 'drawn: in place, and nothing is asked for');
    const signal = beginLoad(plot, 'plot');
    assert.equal(await change(plot, canceled), 0, 'its own load draws the change');
    endLoad(plot, signal);
    DataManager.isOpening = () => true;
    assert.equal(await change(plot, canceled), 0, 'an opening that was ended alone: the dataset named is not open');
    const pending = DataManager.namesPending;
    DataManager.namesPending = () => true;
    assert.equal(await change(plot, canceled), 1, 'a dataset is being opened: the load waits for its end');
    DataManager.namesPending = pending;
    DataManager.isOpening = () => false;
    let loads = 0;
    await updatePlotElements(plot, canceled, settings, () => { loads++; }, { styling: true });
    assert.equal(loads, 0, 'what the page does by itself begins no load');
});

test('a load begun while a dataset opens, and another is chosen before that one is in, reads when the last has ended', async () => {
    const { namesPending, whenNamesLoaded, getGenes } = DataManager, let_go = [];
    let open = 2;
    Object.assign(DataManager, { namesPending: () => open > 0, whenNamesLoaded: () => new Promise((r) => { let_go.push(() => { open--; r(); }); }), getGenes: () => (open ? [] : [...GENES]) });
    const data = { entities: 'genes' }, turn = () => new Promise((r) => { setTimeout(r, 5); });
    onHover = null;
    const ended = loadDataAndCreatePlot(mkEl(), host(), { ...settings }, data, 'p', null);
    await turn();
    let_go[0]();
    await turn();
    assert.deepEqual([let_go.length, data.x], [2, undefined], 'the second opening is waited for, and nothing is read');
    let_go[1]();
    await ended;
    assert.equal(data.x.values.length, GENES.length);
    Object.assign(DataManager, { namesPending, whenNamesLoaded, getGenes });
});
