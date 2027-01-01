/**
 * Panel sets stored in a dataset, on the client (utils/dataset-sets.js): the calls, the plan of a set from a dataset, when
 * opening a dataset asks about its default, the per-dataset "do not offer" answers, and the cards.
 *
 * Run:  node --test annzarro/tests/js/dataset-sets.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const S = await import('../../../static/js/utils/dataset-sets.js');
const { loadChoices, modeOptions } = await import('../../../static/js/utils/panelset-load.js');
const { dropPersistentConvenience } = await import('../../../static/js/utils/convenience-storage.js');

class Store {
    constructor(items = {}) { this.items = new Map(Object.entries(items)); }
    get length() { return this.items.size; }
    key(i) { return [...this.items.keys()][i] ?? null; }
    getItem(k) { return this.items.has(k) ? this.items.get(k) : null; }
    setItem(k, v) { this.items.set(k, String(v)); }
    removeItem(k) { this.items.delete(k); }
}

const reply = (status, body) => ({ ok: status >= 200 && status < 300, status, json: async () => body });

function recorder(answers) {
    const calls = [];
    const fetchImpl = async (url, init = {}) => {
        calls.push({ url: String(url), init });
        const next = typeof answers === 'function' ? answers(String(url), init) : answers;
        if (next instanceof Error) throw next;
        return next;
    };
    return { calls, fetchImpl };
}

// ---- the calls ----------------------------------------------------------------------------------------------------

test('the reads put the dataset in the query, where the server\'s gate looks for it', async () => {
    const { calls, fetchImpl } = recorder(reply(200, { sets: [] }));
    const client = S.createDatasetSetsClient({ fetchImpl });
    await client.list('/data/pbmc.zarr', { withDefault: true });
    await client.load('/data/pbmc.zarr', 'My set');
    await client.writeCheck('/data/pbmc.zarr');
    assert.deepEqual(calls.map(c => new URL(c.url, 'http://x').pathname),
        ['/api/v1/dataset/panel-sets', '/api/v1/dataset/panel-sets/load', '/api/v1/dataset/panel-sets/write-check']);
    const q = (i) => new URL(calls[i].url, 'http://x').searchParams;
    assert.equal(q(0).get('dataset_path'), '/data/pbmc.zarr');
    assert.equal(q(0).get('with_default'), '1');
    assert.equal(q(1).get('key'), 'My set');
    assert.equal(q(2).get('with_default'), null);
});

test('a write is a POST with the dataset in the query and the rest in a JSON body, through the CSRF fetch', async () => {
    const seen = [];
    const writeFetch = async (url, init, env) => { seen.push({ url, init, env }); return reply(200, { status: 'saved', key: 'A' }); };
    const client = S.createDatasetSetsClient({ fetchImpl: () => {}, writeFetch });
    const saved = await client.save('/d/x.zarr', { name: 'A', set: { v: 1 }, overwrite: true, makeDefault: true });
    await client.save('/d/x.zarr', { name: 'B', set: {}, confirmUnlocked: true });
    await client.remove('/d/x.zarr', 'A');
    await client.setDefault('/d/x.zarr', null, { confirmUnlocked: true });
    assert.deepEqual(saved, { ok: true, status: 200, body: { status: 'saved', key: 'A' } });
    assert.ok(seen.every(c => c.init.method === 'POST' && new URL(c.url, 'http://x').searchParams.get('dataset_path') === '/d/x.zarr'));
    assert.deepEqual(JSON.parse(seen[0].init.body), { name: 'A', set: { v: 1 }, overwrite: true, default: true });
    assert.deepEqual(JSON.parse(seen[1].init.body), { name: 'B', set: {}, overwrite: false, default: null, confirm_unlocked: true });
    assert.deepEqual(JSON.parse(seen[2].init.body), { key: 'A' });
    assert.deepEqual(JSON.parse(seen[3].init.body), { key: null, confirm_unlocked: true });
});

test('a refusal comes back as data: reason, the sentence, the confirm the server asks for', async () => {
    const writeFetch = async () => reply(409, { error: 'On this storage ...', reason: 'confirm_needed',
        confirm: { reason: 'cannot_lock', message: 'On this storage ...' } });
    const client = S.createDatasetSetsClient({ fetchImpl: () => {}, writeFetch });
    const got = await client.save('/d/x.h5ad', { name: 'A', set: {} });
    assert.deepEqual([got.ok, got.status, got.reason, got.message], [false, 409, 'confirm_needed', 'On this storage ...']);
    assert.equal(got.confirm.reason, 'cannot_lock');
    const plain = await S.createDatasetSetsClient({ fetchImpl: async () => reply(500, null) }).list('/d/x');
    assert.deepEqual([plain.ok, plain.reason], [false, 'error']);
});

test('a network failure and an abort never throw', async () => {
    const down = S.createDatasetSetsClient({ fetchImpl: async () => { throw new TypeError('failed'); } });
    assert.equal((await down.list('/d/x')).reason, 'network');
    const abort = Object.assign(new Error('aborted'), { name: 'AbortError' });
    assert.equal((await S.createDatasetSetsClient({ fetchImpl: async () => { throw abort; } }).list('/d/x')).reason, 'aborted');
});

test('the listing for the offer gives up after its budget and the dataset opens as usual', async () => {
    const hang = async (url, { signal }) => new Promise((_, reject) => signal.addEventListener('abort',
        () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' }))));
    const client = S.createDatasetSetsClient({ fetchImpl: hang });
    assert.equal(await S.listWithBudget(client, '/d/x', 10), null);
    const ok = S.createDatasetSetsClient({ fetchImpl: async () => reply(200, { default: 'A', default_set: { key: 'A' } }) });
    assert.deepEqual(await S.listWithBudget(ok, '/d/x', 1000), { default: 'A', default_set: { key: 'A' } });
    const refused = S.createDatasetSetsClient({ fetchImpl: async () => reply(404, { reason: 'not_found' }) });
    assert.equal(await S.listWithBudget(refused, '/d/x', 1000), null);
    assert.equal(S.OFFER_BUDGET_MS, 2000);
});

test('nothing is held between calls: a listing asked twice goes to the server twice', async () => {
    const { calls, fetchImpl } = recorder(reply(200, { sets: [] }));
    const client = S.createDatasetSetsClient({ fetchImpl });
    await client.list('/d/x');
    await client.list('/d/x');
    await client.load('/d/x', 'A');
    await client.load('/d/x', 'A');
    assert.equal(calls.length, 4);
});

// ---- the plan ------------------------------------------------------------------------------------------------------

const stored = () => ({
    name: 'Overview', dataset: '/elsewhere/other.zarr', datasetAbs: '/elsewhere/other.zarr', datasetName: 'Other',
    constants: { focusedGene: 'G1' },
    view: {
        v: 2, store: { path: '/elsewhere/other.zarr', abs: '/elsewhere/other.zarr', name: 'other', fp: { v: 1, n_obs: 3, cells: 'c' } },
        layout: { v: 1, hierarchy: [{ type: 'tile', id: 'cell-plot-1' }], controlState: {},
                  panelConfigs: { 'cell-plot-1': { title: 'UMAP' }, 'gene-plot-2': { title: 'Gene' } } }
    }
});

test('a set from a dataset is applied to that dataset, whatever it names', () => {
    const plan = S.planOfDatasetSet(stored(), '/data/pbmc.zarr');
    assert.equal(plan.datasetPath, '/data/pbmc.zarr');
    assert.deepEqual(plan.view.store, { path: '/data/pbmc.zarr', name: 'pbmc.zarr', fp: { v: 1, n_obs: 3, cells: 'c' } });
    assert.ok(!JSON.stringify(plan).includes('elsewhere') && !JSON.stringify(plan).includes('other.zarr') && !JSON.stringify(plan).includes('Other'));
    assert.deepEqual(plan.closedPanels.map(p => p.id), ['gene-plot-2']);
    assert.equal(plan.view.constants.focusedGene, 'G1');
});

test('a set without a view, or that names no store, still plans; junk is null', () => {
    const legacy = { name: 'old', panelConfigs: { 'cell-plot-1': { id: 'cell-plot-1', type: 'cell-plot', config: {} } } };
    assert.equal(S.planOfDatasetSet(legacy, '/d/x.zarr').datasetPath, '/d/x.zarr');
    const noStore = { name: 'n', view: { v: 2, store: { path: 'p' } } };
    assert.equal(S.planOfDatasetSet(noStore, '/d/x.zarr').view.store, undefined);
    for (const junk of [null, undefined, 5, 'x']) assert.equal(S.planOfDatasetSet(junk, '/d/x.zarr'), null);
});

// ---- when to ask --------------------------------------------------------------------------------------------------

const base = { hasUsableDefault: true, offerEnabled: true, suppressed: false, navigationType: 'navigate', panelsOpen: 0 };
const decide = (more) => S.offerDecision({ ...base, ...more });

test('the table of design 4.4, row by row', () => {
    const rows = [
        [{ source: 'external', panelsOpen: 0 }, true], [{ source: 'external', panelsOpen: 3 }, true],
        [{ source: 'user', panelsOpen: 0 }, true], [{ source: 'user', panelsOpen: 1 }, false],
        [{ source: 'default', panelsOpen: 0 }, true], [{ source: 'default', panelsOpen: 2 }, false],
        [{ source: 'link', panelsOpen: 0, linkHasView: false }, true], [{ source: 'link', panelsOpen: 0, linkHasView: true }, false],
        [{ source: 'link', panelsOpen: 2, linkHasView: false }, false],
        [{ source: 'autosave' }, false], [{ source: 'view' }, false], [{ source: 'refresh' }, false], [{ source: 'something' }, false],
        [{ source: 'external', navigationType: 'reload' }, false], [{ source: 'user', navigationType: 'back_forward' }, false],
        [{ source: 'user', hasUsableDefault: false }, false], [{ source: 'external', offerEnabled: false }, false],
        [{ source: 'external', suppressed: true }, false]
    ];
    for (const [input, offer] of rows) assert.equal(decide(input).offer, offer, JSON.stringify(input));
    assert.equal(decide({ source: 'user', panelsOpen: 1 }).reason, 'panels_open');
    assert.equal(decide({ source: 'external', suppressed: true }).reason, 'suppressed');
    assert.equal(S.offerDecision(undefined).offer, false);
});

test('nothing the address or the set says can make the offer happen', () => {
    // no field of the input means "open without asking": the decision only ever says whether to ASK
    assert.deepEqual(Object.keys(decide({ source: 'external' })).sort(), ['offer', 'reason']);
    assert.equal(decide({ source: 'external', autoOpen: true, silent: true, hasUsableDefault: false }).offer, false);
});

// ---- the ticks ------------------------------------------------------------------------------------------------------

test('"do not offer" is kept per dataset path and undone by the checkbox', () => {
    const storage = new Store();
    const ticks = S.createOfferTicks(storage);
    assert.equal(ticks.suppressed('/d/a.zarr'), false);
    ticks.suppress('/d/a.zarr');
    assert.equal(ticks.suppressed('/d/a.zarr'), true);
    assert.equal(ticks.suppressed('/d/b.zarr'), false);
    assert.deepEqual(JSON.parse(storage.getItem(S.OFFER_TICK_KEY)), { '/d/a.zarr': 'off' });
    assert.equal(S.createOfferTicks(storage).suppressed('/d/a.zarr'), true, 'a new page reads it');
    ticks.clear('/d/a.zarr');
    assert.equal(ticks.suppressed('/d/a.zarr'), false);
    ticks.clear('/d/never');
    assert.deepEqual(ticks.all(), []);
});

test('at most 200 answers are kept, the oldest dropped', () => {
    const ticks = S.createOfferTicks(new Store());
    for (let i = 0; i < 205; i++) ticks.suppress(`/d/${i}.zarr`);
    assert.equal(ticks.all().length, S.OFFER_TICK_LIMIT);
    assert.equal(ticks.suppressed('/d/0.zarr'), false);
    assert.equal(ticks.suppressed('/d/4.zarr'), false);
    assert.equal(ticks.suppressed('/d/5.zarr'), true);
    assert.equal(ticks.suppressed('/d/204.zarr'), true);
    ticks.suppress('/d/5.zarr');                              // asked again: the newest
    ticks.suppress('/d/205.zarr');
    assert.equal(ticks.suppressed('/d/5.zarr'), true);
    assert.equal(ticks.suppressed('/d/6.zarr'), false);
});

test('blocked, broken or foreign storage never throws and never makes an offer a silent open', () => {
    const blocked = { getItem() { throw new Error('blocked'); }, setItem() { throw new Error('blocked'); } };
    const ticks = S.createOfferTicks(blocked);
    ticks.suppress('/d/a.zarr');
    assert.equal(ticks.suppressed('/d/a.zarr'), true, 'the tab remembers its own choice');
    assert.equal(S.createOfferTicks(null).suppressed('/d/a.zarr'), false);
    for (const raw of ['not json', '[1]', '"x"', '{"/d/a.zarr": "on", "/d/b.zarr": 1}']) {
        const t = S.createOfferTicks(new Store({ [S.OFFER_TICK_KEY]: raw }));
        assert.equal(t.suppressed('/d/a.zarr'), false);
        assert.equal(t.suppressed('/d/b.zarr'), false);
    }
});

test('a site that keeps convenience data for the tab only forgets an earlier visit\'s answers', () => {
    const local = new Store({ [S.OFFER_TICK_KEY]: '{"/d/a.zarr":"off"}', keep: 'x' });
    const removed = dropPersistentConvenience({ site: { storage: { persistent_convenience: false } } }, 'autosave', { localStorage: local });
    assert.deepEqual(removed, [S.OFFER_TICK_KEY]);
    assert.equal(local.getItem('keep'), 'x');
});

// ---- the cards ------------------------------------------------------------------------------------------------------

test('a set in the dataset: Load stays on this dataset, Add panels closed, Copy to this server, nothing to choose', () => {
    const c = loadChoices({ inDataset: true, hasCurrent: true, open: 2, total: 5 });
    assert.deepEqual([c.primary.mode, c.primary.label], ['current', 'Load']);
    assert.equal(c.primary.title, 'Load: open 2 panels in the saved layout on this dataset. Panels it replaces stay in the closed list.');
    const shown = c.actions.filter(a => a.visible);
    assert.deepEqual(shown.map(a => a.mode), ['add', 'copy']);
    assert.ok(shown.every(a => a.enabled));
    const copy = shown[1];
    assert.equal(copy.label, 'Copy to this server');
    assert.equal(copy.icon, 'fa-copy');
    assert.equal(copy.title, 'Copy to this server: save a copy here, where all users of this site can load it. The set in the dataset stays.');
    assert.equal(c.actions.find(a => a.mode === 'choose').visible, false);
    assert.equal(c.actions.find(a => a.mode === 'current').visible, false);
    assert.deepEqual(modeOptions('copy'), { add: false, keepDataset: true, choose: false, copy: true });
    assert.deepEqual(modeOptions('current'), { add: false, keepDataset: true, choose: false });
});

test('the cards of ordinary sets are as they were', () => {
    const c = loadChoices({ found: true, hasCurrent: true, currentName: 'x', open: 2, total: 5 });
    assert.equal(c.primary.mode, 'full');
    assert.equal(c.actions.find(a => a.mode === 'copy'), undefined);
});

test('the badge, the delete question, the copy notice and the problem lines', () => {
    assert.deepEqual(S.DEFAULT_BADGE, { text: 'Default', title: 'Offered when this dataset opens.' });
    assert.equal(S.deleteQuestion('Overview'), 'Delete "Overview" from the dataset? This changes the dataset file.');
    assert.equal(S.copiedNotice('Overview'), 'Copied "Overview" to your panel sets.');
    assert.equal(S.problemText({ problem: 'too_large', message: 'Too large to read (3.4 MB).' }), 'Too large to read (3.4 MB).');
    assert.equal(S.problemText({ key: 'A' }), '');
});

test('the lock line of the Save dialog', () => {
    const holders = [{ pid: 4211, name: 'python3.12' }, { pid: 5120, name: 'RStudio' }];
    const busy = S.lockLine({ lock: 'in_use', holders });
    assert.deepEqual([busy.kind, busy.canSave, busy.text, busy.holders],
        ['in_use', false, 'This file is open in another program or another AnnZarro; close it there to save here.', 'Open in: python3.12 (4211), RStudio (5120)']);
    assert.equal(S.lockLine({ lock: 'in_use', holders: null }).holders, '');
    const stale = S.lockLine({ lock: 'free', stale_write_flag: true });
    assert.deepEqual([stale.kind, stale.canSave, stale.text], ['stale', false, 'This file is marked as open for writing, but no program has it open.']);
    const confirm = S.lockLine({ lock: 'undetectable', confirm: { reason: 'cannot_lock', message: 'On this storage ...' } });
    assert.deepEqual([confirm.kind, confirm.canSave, confirm.confirm], ['undetectable', true, 'On this storage ...']);
    for (const check of [null, {}, { lock: 'free' }, { lock: 'not_applicable' }, { lock: 'unknown' }]) {
        assert.deepEqual([S.lockLine(check).kind, S.lockLine(check).canSave], ['ok', true]);
    }
    assert.equal(S.lockLine({ lock: 'undetectable', confirm: null }).kind, 'ok', 'where saving is off there is no confirm');
});

// ---- applying and copying a set of the open dataset -----------------------------------------------------------------------

test('Load applies the set to the open dataset, with the options of its mode, whatever the set names', async () => {
    const seen = [];
    const apply = async (plan, doc, options) => { seen.push({ plan, doc, options }); return { status: 'success' }; };
    const done = await S.loadDatasetSet(stored(), { mode: 'current', name: 'Overview', datasetPath: '/data/pbmc.zarr', apply });
    assert.deepEqual(done, { status: 'success', message: 'Loaded "Overview"' });
    assert.equal(seen[0].plan.datasetPath, '/data/pbmc.zarr');
    assert.equal(seen[0].doc.dataset, '/data/pbmc.zarr');
    assert.deepEqual(seen[0].options, { add: false, onDataset: '/data/pbmc.zarr', keepDataset: true });
    assert.ok(!JSON.stringify(seen[0].doc).includes('elsewhere'));
    await S.loadDatasetSet(stored(), { mode: 'add', datasetPath: '/data/pbmc.zarr', apply });
    assert.equal(seen[1].options.add, true);
});

test('Load says why when it cannot: no dataset, junk, a refusal of the applier, an error', async () => {
    const apply = async () => ({ status: 'error', message: 'refused' });
    assert.equal((await S.loadDatasetSet(stored(), { datasetPath: '', apply })).status, 'error');
    assert.equal((await S.loadDatasetSet(null, { datasetPath: '/d/x', apply })).message, 'This is not a panel set.');
    assert.deepEqual(await S.loadDatasetSet(stored(), { datasetPath: '/d/x', apply }), { status: 'error', message: 'refused' });
    const boom = async () => { throw new Error('boom'); };
    assert.deepEqual(await S.loadDatasetSet(stored(), { datasetPath: '/d/x', apply: boom }), { status: 'error', message: 'boom' });
});

test('Copy to this server posts the set recorded against the open dataset, under the name', async () => {
    const posted = [];
    const post = async (url, init) => { posted.push({ url, body: JSON.parse(init.body) }); return reply(200, { status: 'success' }); };
    let invalidated = 0, settled = 0;
    // the record is asked for the set's own dataset; storeOfView(), what is open now, is not
    const sessionManager = { settleStoreOfView: async (ms, of) => { settled++; asked.push(of); return { complete: true, store: { path: 'pbmc.zarr', abs: '/data/pbmc.zarr', name: 'pbmc.zarr', fp: { v: 1, cells: 'now' } } }; },
        invalidatePanelSets: () => { invalidated++; }, storeOfView: () => ({ path: 'other.zarr', name: 'other.zarr' }) };
    const asked = [];
    const result = await S.copyDatasetSet(stored(), 'Overview', { datasetPath: '/data/pbmc.zarr', sessionManager, post, url: '/api/v1/sessions/save' });
    assert.deepEqual(result, { status: 'success', message: 'Copied "Overview"' });
    const body = posted[0].body;
    assert.equal(posted[0].url, '/api/v1/sessions/save');
    assert.deepEqual([body.name, body.dataset, body.datasetAbs, body.datasetName], ['Overview', 'pbmc.zarr', '/data/pbmc.zarr', '']);
    assert.deepEqual(body.view.store, { path: 'pbmc.zarr', abs: '/data/pbmc.zarr', name: 'pbmc.zarr', fp: { v: 1, n_obs: 3, cells: 'c' } });
    assert.ok(!JSON.stringify(body).includes('elsewhere') && !JSON.stringify(body).includes('Other'));
    assert.deepEqual([settled, invalidated, asked], [1, 1, ['/data/pbmc.zarr']]);
    const refused = async () => reply(409, { error: 'That name belongs to an autosave.' });
    assert.deepEqual(await S.copyDatasetSet(stored(), 'X', { datasetPath: '/d/x', sessionManager, post: refused, url: 'u' }),
        { status: 'error', message: 'That name belongs to an autosave.' });
    assert.equal((await S.copyDatasetSet(stored(), '', { datasetPath: '/d/x', sessionManager, post, url: 'u' })).status, 'error');
    // a name that is taken: nothing is replaced until the version of that set is sent with it
    assert.ok(!('overwrite' in body));
    const taken = { name: 'X', owner: null, version: 'v1' };
    const there = async () => reply(409, { error: 'It exists.', reason: 'exists', taken });
    assert.deepEqual(await S.copyDatasetSet(stored(), 'X', { datasetPath: '/d/x', sessionManager, post: there, url: 'u' }), { status: 'error', message: 'It exists.', taken });
    await S.copyDatasetSet(stored(), 'X', { datasetPath: '/d/x', sessionManager, post, url: 'u', overwrite: 'v1' });
    assert.equal(posted[1].body.overwrite, 'v1');
});

// ---- the Save dialog ---------------------------------------------------------------------------------------------------

const sets = [{ key: 'Overview', name: 'Overview' }, { key: 'QC', name: 'QC set' }];

test('the key of a name is the server\'s: letters, digits, space, underscore and hyphen', () => {
    assert.equal(S.datasetKeyOf('My set - 1_a'), 'My set - 1_a');
    assert.equal(S.datasetKeyOf('a/b\\c'), 'a_b_c');
    assert.equal(S.datasetKeyOf('<b>x</b>'), 'bx_b');            // the slash first, then what is not allowed
    assert.equal(S.datasetKeyOf('x'.repeat(200)).length, 80);
    assert.equal(S.datasetKeyOf('Zellen über'), 'Zellen über');
    for (const bad of ['', '   ', '...', 'CON', 'nul', null, undefined, '---', '..']) assert.equal(S.datasetKeyOf(bad), '', JSON.stringify(bad));
});

test('a new name asks only the write question', () => {
    const d = S.describeSave({ name: 'Fresh', label: 'pbmc.zarr', sets, defaultKey: 'Overview' });
    assert.deepEqual(d.lines, ['Save "Fresh" in pbmc.zarr? This writes into the dataset (uns/annzarro).']);
    assert.deepEqual([d.exists, d.key, d.offerTicked, d.defaultFlag, d.replacedDefault, d.button], [false, 'Fresh', false, null, '', 'Save in dataset']);
});

test('an existing name is an overwrite, in any case, and starts ticked only for the default set', () => {
    const d = S.describeSave({ name: 'overview', label: 'pbmc.zarr', sets, defaultKey: 'Overview' });
    assert.deepEqual([d.exists, d.key, d.offerTicked, d.defaultFlag], [true, 'Overview', true, true]);
    assert.equal(d.lines[1], 'It replaces the panel set "Overview" stored there.');
    const qc = S.describeSave({ name: 'QC', label: 'pbmc.zarr', sets, defaultKey: 'Overview' });
    assert.deepEqual([qc.exists, qc.offerTicked, qc.defaultFlag], [true, false, null]);
    assert.equal(qc.lines[1], 'It replaces the panel set "QC set" stored there.');
});

test('a yes to replace or delete names the very set that was asked about', async () => {
    const versions = sets.map(s => ({ ...s, version: `v-${s.key}` }));
    const plan = (name, list) => S.describeSave({ name, label: 'x', sets: list, defaultKey: null }).replaces;
    assert.deepEqual([plan('qc', versions), plan('Fresh', versions), plan('QC', sets)], ['v-QC', false, true]);      // a server that tells no version is asked as before
    const sent = [];
    const client = S.createDatasetSetsClient({ fetchImpl: () => {}, writeFetch: async (_url, init) => { sent.push(JSON.parse(init.body)); return reply(200, {}); } });
    await client.save('/d/x', { name: 'QC', set: {}, overwrite: 'v-QC' });
    await client.remove('/d/x', 'QC', { version: 'v-QC', confirmUnlocked: true });
    assert.deepEqual([sent[0].overwrite, sent[1]], ['v-QC', { key: 'QC', version: 'v-QC', confirm_unlocked: true }]);
});

test('ticking another set as the default says what it replaces; unticking the default clears it', () => {
    const ticked = S.describeSave({ name: 'QC', label: 'pbmc.zarr', sets, defaultKey: 'Overview', offerTicked: true });
    assert.deepEqual([ticked.defaultFlag, ticked.replacedDefault], [true, 'Overview']);
    const mine = S.describeSave({ name: 'Overview', label: 'pbmc.zarr', sets, defaultKey: 'Overview', offerTicked: true });
    assert.deepEqual([mine.defaultFlag, mine.replacedDefault], [true, '']);
    const off = S.describeSave({ name: 'Overview', label: 'pbmc.zarr', sets, defaultKey: 'Overview', offerTicked: false });
    assert.deepEqual([off.defaultFlag, off.offerTicked], [false, false]);
    const fresh = S.describeSave({ name: 'Fresh', label: 'x', sets: [], defaultKey: null, offerTicked: true });
    assert.deepEqual([fresh.defaultFlag, fresh.replacedDefault], [true, '']);
});

test('where locking cannot be detected the step says so and the button is "Save anyway"', () => {
    const d = S.describeSave({ name: 'A', label: 'x.h5ad', sets: [], defaultKey: null, confirm: 'On this storage ...' });
    assert.deepEqual([d.confirm, d.button], ['On this storage ...', 'Save anyway']);
});

test('the notices after a save and the style-only line', () => {
    assert.equal(S.savedNotice('Overview', 'pbmc.zarr', false), 'Saved "Overview" in pbmc.zarr. Everyone who opens the dataset sees it.');
    assert.equal(S.savedNotice('Overview', 'pbmc.zarr', true), 'Saved "Overview" in pbmc.zarr. Everyone who opens the dataset sees it. It is offered when the dataset opens.');
});

test('a getter of the storage is asked at each use', () => {
    const first = new Store(), second = new Store();
    let area = first;
    const ticks = S.createOfferTicks(() => area);
    ticks.suppress('/d/a.zarr');
    assert.equal(ticks.suppressed('/d/a.zarr'), true);
    area = second;                                          // the site's setting became known: another storage
    assert.equal(ticks.suppressed('/d/a.zarr'), false);
    area = null;
    assert.equal(S.createOfferTicks(() => null).suppressed('/d/a.zarr'), false);
});

// ---- the offer -------------------------------------------------------------------------------------------------

const OFFER = await import('../../../static/js/dataset-offer.js');

test('an open the table does not allow is not even looked into', () => {
    const base = { source: 'external', panelsOpen: 0, navigation: 'navigate', offerEnabled: true, ticks: S.createOfferTicks(new Store()),
        datasetPath: '/d/x.zarr', current: null };
    assert.equal(OFFER.offerWanted(base), true);
    assert.equal(OFFER.offerWanted({ ...base, source: 'user', panelsOpen: 2 }), false);
    assert.equal(OFFER.offerWanted({ ...base, source: 'autosave' }), false);
    assert.equal(OFFER.offerWanted({ ...base, navigation: 'reload' }), false);
    assert.equal(OFFER.offerWanted({ ...base, offerEnabled: false }), false);
    assert.equal(OFFER.offerWanted({ ...base, current: '/d/x.zarr' }), false, 'the dataset that is open is not opened again');
    assert.equal(OFFER.offerWanted({ ...base, datasetPath: '' }), false);
    base.ticks.suppress('/d/x.zarr');
    assert.equal(OFFER.offerWanted(base), false);
});

test('the offer is the default set planned on this dataset; no default, an unusable one or a failure is nothing', async () => {
    const withDefault = { default: 'A', default_set: { key: 'A', name: 'Overview', set: stored() } };
    const client = { list: async () => ({ ok: true, body: withDefault }) };
    const got = await OFFER.prepareOffer({ client, datasetPath: '/data/pbmc.zarr' });
    assert.deepEqual([got.key, got.name, got.label, got.plan.datasetPath], ['A', 'Overview', 'pbmc.zarr', '/data/pbmc.zarr']);
    assert.ok(!JSON.stringify(got.plan).includes('elsewhere'));
    for (const body of [{ default: null }, { default: 'A', default_set: null }, { default: 'A', default_set: { set: 5 } }, null]) {
        const other = { list: async () => ({ ok: !!body, body }) };
        assert.equal(await OFFER.prepareOffer({ client: other, datasetPath: '/d/x.zarr' }), null);
    }
    assert.equal(await OFFER.prepareOffer({ client: { list: async () => ({ ok: false, body: null }) }, datasetPath: '/d/x.zarr' }), null);
});

test('the dialog says what the design says', () => {
    assert.deepEqual(OFFER.OFFER_DIALOG, { title: "Open this dataset's default panel set?", openLabel: 'Open', declineLabel: 'Not now',
        tickLabel: "Don't offer this again for this dataset", tickOnDecline: true });
    assert.deepEqual(OFFER.OFFER_OPENED, { label: 'open default panel set', title: 'Default panel set opened', message: 'Back returns to the view you had.' });
});
