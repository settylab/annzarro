/**
 * Group sources (static/js/utils/group-sources.js): a Cell Grouping panel as a derived source. Its consumers' handles,
 * the request each one makes, the gates upstream (a table, a score, another grouping, a cycle, a table above 1M cells
 * shown), and the names of a group of a grouping used as a factor, which come from the browser (PER-3). The page is a
 * fake host; the server is a fake api under the real group store.
 *
 * Run:  node --test annzarro/tests/js/group-sources.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const GS = await import('../../../static/js/utils/group-sources.js');
const { createGroupStore } = await import('../../../static/js/utils/group-store.js');
const { createLimiter, createDerivedStore } = await import('../../../static/js/utils/derived-store.js');
const { packBitset } = await import('../../../static/js/utils/cell-grouping.js');
const { resolveGroup } = await import('../../../static/js/utils/group-reference.js');
const { Ledger } = await import('../../../static/js/utils/memory-guard.js');
const CP = await import('../../../static/js/utils/count-plot-model.js');
const { groupLevelId } = await import('../../../static/js/utils/level-id.js');

const settle = () => new Promise((resolve) => setTimeout(resolve, 5));
const obs = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });

function world({ cells = 6, seconds = () => 1, ledger = undefined } = {}) {
    const calls = { estimate: [], compute: [] };
    const waiting = [];
    const api = {
        async estimate({ recipe }) {
            calls.estimate.push(recipe);
            const s = await seconds(recipe);          // a promise that does not end is an answer that does not come
            return { estimate: { seconds: s, tier: s < 5 ? 'live' : 'auto', live_max_s: 5, auto_max_s: 60, max_s: 600 } };
        },
        compute(req) {
            calls.compute.push(req);
            return new Promise((resolve, reject) => {
                waiting.push({ req, resolve, reject });
                req.signal.addEventListener('abort', () => reject(Object.assign(new Error('Aborted'), { name: 'AbortError' })));
            });
        }
    };
    const store = createGroupStore({ api, limiter: createLimiter(2), codes: ledger });
    const panels = new Map();           // id -> {title, kind, raw}
    const ports = new Map();            // a source's key -> (dependant) => what the host says of it
    const cycles = new Map();
    const upstreamListeners = [];
    let off = false;
    const host = {
        source: (id) => {
            const p = panels.get(id);
            if (p && p.shape) return { title: p.title, kind: p.kind, recipe: () => p.raw, shape: p.shape };
            return p && p.kind === 'grouping' ? { title: p.title, kind: 'grouping', recipe: () => p.raw, shape: GS.GROUPING } : null;
        },
        off: () => off,
        upstream: (source, dependant) => (ports.has(source.key) ? ports.get(source.key)(dependant) : null),
        cycleOf: (id) => cycles.get(id) || null,
        titleOf: (id) => (panels.get(id) || {}).title || id,
        kindOf: (id) => (panels.get(id) || {}).kind || 'panel',
        sourceTitle: (source) => (panels.has(source.key) ? panels.get(source.key).title : undefined),
        onUpstreamChange: (fn) => { upstreamListeners.push(fn); }
    };
    const ctx = { dataset: 'd.zarr', subset: null, cells };
    const timers = [];
    const sources = GS.createGroupSources({
        store, host, context: () => ({ ...ctx }), liveDelayMs: 10,
        setTimer: (fn) => { const t = { fn, off: false }; timers.push(t); return t; },
        clearTimer: (t) => { if (t) t.off = true; }
    });
    const fire = async () => {
        for (const t of timers.splice(0)) if (!t.off) await t.fn();
        await settle();
    };
    const grouping = (id, title, partitionings, extra = {}) => {
        panels.set(id, { title, kind: 'grouping', raw: { version: 1, partitionings, ...extra } });
        return panels.get(id);
    };
    /** The server's answer to computation i: these levels and groups, with codes when asked. */
    const finish = async (i, { levels = ['c:B cell', 'c:T cell'], groups = null, extra = {} } = {}) => {
        const body = waiting[i].req.recipe;
        const keys = groups || levels.map((id) => [id]);
        const header = { type: 'result', version: 1, shape: 'grouping', n_shown: ctx.cells, n_grouped: ctx.cells,
            partitionings: [{ kind: 'categorical', levels: levels.map((id) => ({ id, n: 1 })), ...extra }],
            groups: keys.map((key) => ({ key, n: 1 })), small: {} };
        const values = {};
        if (body.want.codes) values.codes = Uint8Array.from({ length: ctx.cells }, (_, c) => c % keys.length);
        if (body.features && body.features.length) {
            header.features = body.features.map((f) => ({ id: f.id, status: 'ok' }));
            values.feature_moments = new Float64Array(body.features.length * keys.length * 5).fill(1);
        }
        waiting[i].resolve({ header, values });
        await settle();
    };
    const watch = (id, option = {}, consumer = {}, visible = () => true) => {
        const states = [];
        const handle = sources.watch(id, { consumer: { kind: 'plot', panelId: 'p1', ...consumer }, option, visible,
            onChange: (snap) => states.push(snap.state) });
        handle.states = states;
        handle.read();              // a consumer reads its handle when it draws: that asks for the groups
        return handle;
    };
    return { sources, store, calls, waiting, panels, ports, cycles, ctx, fire, finish, grouping, watch,
        setOff: (v) => { off = v; },
        /** The page tells that a table or a score panel changed (a filter, a build, a score edit). */
        upstreamChanged: (panelId) => { for (const fn of upstreamListeners) fn(panelId); },
        /** Answer every computation still waiting, in order, until none is left. */
        async drain(opts) {
            for (let n = 0; n < 50; n++) {
                await settle();
                const i = waiting.findIndex((x) => !x.answered);
                if (i < 0) return;
                waiting[i].answered = true;
                await finish(i, opts);
            }
        } };
}

test('a plot colored by a grouping: one request, the codes, and the names of its groups', async () => {
    const w = world();
    w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    const h = w.watch('g1', { codes: true });
    assert.equal(h.read().state, 'estimating');
    await settle();
    assert.equal(w.calls.compute.length, 1);
    const body = w.calls.compute[0].recipe;
    assert.deepEqual(body.partitionings, [{ source: { type: 'obs', key: 'cell_type' } }]);
    assert.equal(body.want.codes, true);
    assert.equal(body.shape, 'grouping');
    await w.finish(0);
    const snap = h.read();
    assert.equal(snap.state, 'ready');
    assert.equal(snap.kind, 'grouping');
    assert.equal(snap.values.codes.length, 6);
    assert.deepEqual(w.sources.namesOf('g1', snap.values.reply), ['B cell', 'T cell']);
});

test('a rename recomputes nothing and the names follow at once', async () => {
    const w = world();
    const g = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    const h = w.watch('g1', { codes: true });
    await settle();
    await w.finish(0);
    const before = h.read();
    g.raw = { version: 1, partitionings: [obs('cell_type', { labels: { 'c:B cell': 'B' } })], separator: ' / ' };
    w.sources.sourceChanged('g1');
    await w.fire();
    assert.equal(w.calls.compute.length, 1);
    const after = h.read();
    assert.equal(after.key, before.key);
    assert.equal(after.values, before.values);
    assert.deepEqual(w.sources.namesOf('g1', after.values.reply), ['B', 'T cell']);
    // the names are made once per reply and recipe
    assert.equal(w.sources.namesOf('g1', after.values.reply), w.sources.namesOf('g1', after.values.reply));
});

test('an edit that changes the groups is a new key, and an edit back is the cached one', async () => {
    const w = world();
    const g = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    const h = w.watch('g1', { features: [{ kind: 'gene', name: 'Cd3e', layer: 'X', detect_above: 0 }] });
    await settle();
    await w.finish(0);
    const first = h.read().key;
    g.raw = { version: 1, partitionings: [obs('cell_type', { levels: ['c:B cell'] })] };
    w.sources.sourceChanged('g1');
    await w.fire();
    assert.equal(h.read().state, 'updating');
    assert.equal(w.calls.compute.length, 2);
    assert.deepEqual(w.calls.compute[1].recipe.partitionings[0].levels, ['c:B cell']);
    await w.finish(1, { levels: ['c:B cell', '@other'] });
    assert.notEqual(h.read().key, first);
    g.raw = { version: 1, partitionings: [obs('cell_type')] };
    w.sources.sourceChanged('g1');
    await w.fire();
    assert.equal(h.read().key, first);
    assert.equal(h.read().state, 'ready', 'the group table and the gene are cached');
    assert.equal(w.calls.compute.length, 2);
});

test('features: a Cell-Gene Plot asks for its genes, one entry each', async () => {
    const w = world();
    w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    const cd3e = { kind: 'gene', name: 'Cd3e', layer: 'X', detect_above: 0 };
    const h = w.watch('g1', { features: [cd3e] });
    await settle();
    assert.deepEqual(w.calls.compute[0].recipe.features, [{ id: 'f0', ...cd3e }]);
    assert.equal(w.calls.compute[0].recipe.want.codes, false);
    await w.finish(0);
    assert.equal(h.read().values.features.length, 1);
    const more = w.watch('g1', { features: [cd3e, { ...cd3e, name: 'Nkg7' }] });
    await settle();
    assert.deepEqual(w.calls.compute[1].recipe.features.map((f) => f.name), ['Nkg7']);
    await w.finish(1);
    assert.equal(more.read().values.features.length, 2);
});

test('histograms of the factors a panel shows are asked for, and are part of the key', async () => {
    const w = world();
    w.grouping('g1', 'Grouping 1', [obs('total_counts', { binning: { method: 'equal_width', bins: 4 } })]);
    const panel = w.watch('g1', { histograms: [0] }, { kind: 'grouping', panelId: 'g1' });
    const plot = w.watch('g1', { codes: true });
    await settle();
    assert.equal(w.calls.compute.length, 2);
    assert.deepEqual(w.calls.compute.map((c) => c.recipe.want.histograms), [[0], []]);
    assert.notEqual(panel.read().key, plot.read().key);
});

test('a histogram position past the recipe makes no separate key and no separate request', async () => {
    const w = world();
    w.grouping('g1', 'Grouping 1', [obs('total_counts', { binning: { method: 'equal_width', bins: 4 } })]);
    const plain = w.watch('g1', {}, { kind: 'grouping', panelId: 'g1' });
    const early = w.watch('g1', { histograms: [1] }, { kind: 'grouping', panelId: 'g1' });
    await settle();
    assert.equal(w.calls.compute.length, 1, 'the card of an edit not yet applied asks for nothing more');
    assert.deepEqual(w.calls.compute[0].recipe.want.histograms, []);
    assert.equal(plain.read().key, early.read().key);
    const both = w.watch('g1', { histograms: [0, 3] }, { kind: 'grouping', panelId: 'g1' });
    await settle();
    assert.deepEqual(w.calls.compute[1].recipe.want.histograms, [0], 'a position the recipe has is kept, the rest left out');
    assert.notEqual(both.read().key, plain.read().key);
});

test('a table gate upstream: its state, its buttons, then the cells it passes as a bitset', async () => {
    const w = world();
    w.panels.set('t1', { title: 'Table 1', kind: 'table' });
    w.grouping('g1', 'Grouping 1', [{ source: { type: 'table', key: 't1' } }]);
    const pressed = [];
    let rows = null;
    w.ports.set('t1', (dependant) => (rows ? { bitset: () => rows } : {
        gate: { state: 'building', dependant },
        actions: { accept: () => pressed.push('accept'), cancel: () => pressed.push('cancel'), retry: () => pressed.push('retry') }
    }));
    const h = w.watch('g1', { codes: true });
    await settle();
    const gated = h.read();
    assert.equal(gated.state, 'building');
    assert.equal(gated.dependant, 'p1', 'the gate is asked for the consumer');
    assert.equal(w.calls.estimate.length + w.calls.compute.length, 0);
    assert.equal(h.compute(), true);
    assert.equal(h.cancel(), true);
    assert.deepEqual(pressed, ['accept', 'cancel']);

    rows = { flags: [1, 0, 1, 1, 0, 0], hash: 'rows-A' };
    w.sources.sourceChanged('g1');
    await settle();
    const body = w.calls.compute[0].recipe;
    assert.deepEqual(body.partitionings, [{ source: { type: 'table', ref: 's0' } }]);
    assert.deepEqual(body.sets, { s0: packBitset(rows.flags) });
    await w.finish(0, { levels: ['@in', '@out'] });
    assert.equal(h.read().state, 'ready');
    assert.deepEqual(w.sources.namesOf('g1', h.read().values.reply), ['in Table 1', 'not in Table 1']);

    // the same rows again: nothing; other rows: an edit, computed after the pause
    const key = h.read().key;
    rows = { flags: [1, 0, 1, 1, 0, 0], hash: 'rows-A' };
    w.sources.sourceChanged('g1');
    await w.fire();
    assert.equal(w.calls.compute.length, 1);
    rows = { flags: [0, 0, 1, 1, 0, 0], hash: 'rows-B' };
    w.sources.sourceChanged('g1');
    await w.fire();
    assert.equal(w.calls.compute.length, 2);
    assert.notEqual(h.read().key, key);
});

test('a table above 1M cells shown cannot be a factor: refused with the way out, nothing asked', async () => {
    const w = world({ cells: 12000000 });
    w.panels.set('t1', { title: 'Table 1', kind: 'table' });
    w.grouping('g1', 'Grouping 1', [{ source: { type: 'table', key: 't1' } }]);
    w.ports.set('t1', () => ({ bitset: () => ({ flags: [], hash: 'x' }) }));
    const h = w.watch('g1', { codes: true });
    await settle();
    const snap = h.read();
    assert.equal(snap.state, 'refused');
    assert.equal(snap.reason, 'table_too_many_cells');
    assert.equal(snap.message, 'A cell table cannot list 12M cells. Use a subset of up to 1M cells, or divide by a column.');
    const note = (await import('../../../static/js/utils/source-notices.js')).describeSource(snap, { role: 'colour' },
        { thing: 'grouping', source: 'grouping', result: 'grouping', Computing: 'Computing' });
    assert.doesNotMatch(note.headline, /too large|would take|second/i, note.headline);
    assert.match(note.headline, /reads a cell table of 12,000,000 cells; a cell table lists up to 1,000,000, so it was not computed\.$/, note.headline);
    assert.equal(w.calls.estimate.length + w.calls.compute.length, 0);
});

test('a score gate upstream: the score source asks first; then its recipe goes inline', async () => {
    const w = world();
    w.panels.set('s1', { title: 'T cell score', kind: 'gene-table' });
    const score = { type: 'gene-score', key: 's1', column: 'mean', layer: 'X' };
    w.grouping('g1', 'Grouping 1', [{ source: score, binning: { method: 'equal_count', bins: 3 } }]);
    const pressed = [];
    let ready = false;
    w.ports.set('s1', () => (ready ? { recipe: () => ({ recipe: { genes: ['Cd3e'], method: 'mean', input: 'X' }, hash: 'score-1' }) }
        : { gate: { state: 'ask' }, actions: { accept: () => pressed.push('accept'), cancel() {}, retry() {} } }));
    const h = w.watch('g1', { codes: true });
    await settle();
    assert.equal(h.read().state, 'ask');
    h.compute();
    assert.deepEqual(pressed, ['accept']);
    ready = true;
    w.sources.sourceChanged('g1');
    await settle();
    const wire = w.calls.compute[0].recipe.partitionings[0];
    assert.deepEqual(wire.source, { ...score, recipe: { genes: ['Cd3e'], method: 'mean', input: 'X' } });
    assert.equal(wire.binning.method, 'equal_count');
});

test('a cycle computes nothing and names the panels on it', async () => {
    const w = world();
    w.panels.set('t1', { title: 'Table 1', kind: 'table' });
    w.grouping('g1', 'Grouping 1', [{ source: { type: 'table', key: 't1' } }]);
    w.ports.set('t1', () => ({ bitset: () => ({ flags: [1, 1, 1, 1, 1, 1], hash: 'all' }) }));
    w.cycles.set('g1', ['g1', 't1', 'g1']);
    const h = w.watch('g1', { codes: true });
    await settle();
    const snap = h.read();
    assert.equal(snap.state, 'cycle');
    assert.deepEqual(snap.cycle, ['Grouping 1', 'Table 1', 'Grouping 1']);
    assert.deepEqual(snap.cycleKinds, ['grouping', 'table', 'grouping']);
    assert.equal(w.calls.estimate.length + w.calls.compute.length, 0);
});

test('a grouping with no factor asks nothing: a gate of its own for every consumer, lifted by the first factor', async () => {
    const w = world();
    const g = w.grouping('g1', 'Grouping 3', []);
    const h = w.watch('g1', { codes: true });
    await settle();
    const snap = h.read();
    assert.equal(snap.state, 'nofactors');
    assert.equal(snap.reason, 'no_factors');
    assert.equal(w.calls.estimate.length + w.calls.compute.length, 0, 'nothing asked');
    // a grouping that uses it says so as the upstream's, not as its own
    w.grouping('g2', 'Grouping 4', [{ source: { type: 'cell-group', key: 'g1' } }]);
    w.ports.set('g1', () => ({ grouping: 'g1' }));
    const down = w.watch('g2', { codes: true });
    await settle();
    assert.equal(down.read().state, 'failed');
    assert.equal(down.read().message, 'the grouping it uses has no factors yet.');
    assert.equal(w.calls.estimate.length + w.calls.compute.length, 0);
    g.raw = { version: 1, partitionings: [obs('cell_type')] };
    w.sources.sourceChanged('g1');
    await settle();
    assert.notEqual(h.read().state, 'nofactors');
    assert.ok(w.calls.estimate.length + w.calls.compute.length > 0, 'the first factor asks for the groups');
});

test('a grouping of a grouping: the upstream first, its recipe inline, its names from the browser', async () => {
    const w = world();
    const g1 = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    w.grouping('g2', 'Grouping 2', [{ source: { type: 'cell-group', key: 'g1' } }, obs('condition')]);
    w.ports.set('g1', () => ({ grouping: 'g1' }));
    const h = w.watch('g2', { codes: true });
    await settle();
    // the upstream is computed first, for its group table only
    assert.equal(w.calls.compute.length, 1);
    assert.deepEqual(w.calls.compute[0].recipe.partitionings, [{ source: { type: 'obs', key: 'cell_type' } }]);
    assert.equal(w.calls.compute[0].recipe.want.codes, false);
    assert.equal(h.read().state, 'computing', "the upstream's state");
    assert.equal(w.sources.consumersOf('g1').length, 1);
    assert.equal(w.sources.consumersOf('g1')[0].kind, 'grouping');
    await w.finish(0);
    await settle();
    assert.equal(w.calls.compute.length, 2);
    const wire = w.calls.compute[1].recipe.partitionings[0];
    assert.deepEqual(wire.source, { type: 'cell-group', key: 'g1',
        recipe: { partitionings: [{ source: { type: 'obs', key: 'cell_type' } }], small: { threshold: 10, mode: 'keep' } } });
    const gB = 'g:["c:B cell"]';
    const gT = 'g:["c:T cell"]';
    await w.finish(1, { levels: [gB, gT], groups: [[gB], [gT]] });
    const reply = h.read().values.reply;
    assert.deepEqual(w.sources.namesOf('g2', reply), ['B cell', 'T cell']);
    // a rename upstream renames the downstream's groups, and asks for nothing
    g1.raw = { version: 1, partitionings: [obs('cell_type', { labels: { 'c:B cell': 'B' } })] };
    w.sources.sourceChanged('g1');
    await w.fire();
    assert.equal(w.calls.compute.length, 2);
    assert.deepEqual(w.sources.namesOf('g2', reply), ['B', 'T cell']);
    assert.deepEqual(w.sources.labelsOf('g2', reply).byKey.get(JSON.stringify([gB])), ['B']);
    // the downstream's last consumer releases the upstream it held
    h.release();
    assert.equal(w.sources.consumersOf('g1').length, 0);
});

test('an edit upstream that changes its groups is an edit of the downstream', async () => {
    const w = world();
    const g1 = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    w.grouping('g2', 'Grouping 2', [{ source: { type: 'cell-group', key: 'g1' } }]);
    w.ports.set('g1', () => ({ grouping: 'g1' }));
    const h = w.watch('g2', { codes: true });
    await settle();
    await w.finish(0);
    await settle();
    await w.finish(1, { levels: ['g:["c:B cell"]'] });
    const key = h.read().key;
    g1.raw = { version: 1, partitionings: [obs('cell_type', { rest: 'exclude', levels: ['c:B cell'] })] };
    w.sources.sourceChanged('g1');
    await w.fire();
    await w.finish(2, { levels: ['c:B cell'] });
    await w.fire();
    assert.equal(w.calls.compute.length, 4);
    assert.deepEqual(w.calls.compute[3].recipe.partitionings[0].source.recipe.partitionings[0].levels, ['c:B cell']);
    assert.notEqual(h.read().key, key);
});

test('the labelled groups serve a group reference', async () => {
    const w = world();
    w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    const h = w.watch('g1', { codes: true });
    await settle();
    await w.finish(0);
    const labelled = w.sources.labelsOf('g1', h.read().values.reply);
    assert.equal(resolveGroup({ group: ['c:T cell'], groupWas: ['T cell'] }, labelled, new Map()).state, 'ok');
    assert.equal(w.sources.labelsOf('g1', h.read().values.reply), labelled, 'made once per reply');
});

test('a grouping that is gone is deleted, and off when the panel type is switched off', async () => {
    const w = world();
    const h = w.watch('g9', { codes: true });
    assert.equal(h.read().state, 'deleted');
    w.setOff(true);
    assert.equal(h.read().state, 'off');
});

test('a consumer of an unknown kind throws', () => {
    const w = world();
    w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    assert.throws(() => w.sources.watch('g1', { consumer: { kind: 'nope' }, option: {}, onChange() {} }), /Unknown consumer kind/);
});

// --- the review's scenarios (G7b) -----------------------------------------------------------------------------------

const geneWire = (name) => ({ kind: 'gene', name, layer: 'X', detect_above: 0 });

test('H1: a factor added while the old groups are shown: they are named by the recipe that made them', async () => {
    const w = world();
    const g = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    const h = w.watch('g1', { codes: true });
    await settle();
    await w.finish(0);
    g.raw = { version: 1, partitionings: [obs('cell_type'), obs('n_genes', { binning: { method: 'equal_count' } })] };
    w.sources.sourceChanged('g1');
    // the plot repaints its legend at once, and again when the edit is applied
    const now = h.read();
    assert.deepEqual(w.sources.namesOf('g1', now.values.reply), ['B cell', 'T cell']);
    await w.fire();
    const updating = h.read();
    assert.equal(updating.state, 'updating');
    assert.deepEqual(w.sources.namesOf('g1', updating.values.reply), ['B cell', 'T cell']);
});

test('H1: a column swapped behind Update groups: the groups shown keep their names until the new ones come', async () => {
    const w = world({ seconds: (r) => (r.partitionings[0].source.key === 'is_doublet' ? 100 : 1) });
    const g = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    const h = w.watch('g1', { codes: true });
    await settle();
    await w.finish(0);
    g.raw = { version: 1, partitionings: [obs('is_doublet', { labels: { 'c:T cell': 'doublet' } })] };
    w.sources.sourceChanged('g1');
    await w.fire();
    const held = h.read();
    assert.equal(held.state, 'ready');
    assert.ok(held.held, 'the edit waits for Update groups');
    assert.deepEqual(w.sources.namesOf('g1', held.values.reply), ['B cell', 'T cell']);
    assert.deepEqual(w.sources.labelsOf('g1', held.values.reply).byKey.get(JSON.stringify(['c:T cell'])), ['T cell']);
});

test('H1: a rename made with a structural edit applies to the groups shown where the factor is the same', async () => {
    const w = world({ seconds: (r) => (r.partitionings.length > 1 ? 100 : 1) });
    const g = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    const h = w.watch('g1', { codes: true });
    await settle();
    await w.finish(0);
    g.raw = { version: 1, partitionings: [obs('condition'), obs('cell_type', { labels: { 'c:B cell': 'B' } })] };
    w.sources.sourceChanged('g1');
    await w.fire();
    assert.deepEqual(w.sources.namesOf('g1', h.read().values.reply), ['B', 'T cell']);
});

test('H2: codes the guard evicts leave the handle too: a hidden consumer no longer reads them', async () => {
    const ledger = new Ledger();
    const w = world({ ledger });
    w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    let shown = true;
    const h = w.watch('g1', { codes: true }, {}, () => shown);
    await settle();
    await w.finish(0);
    const codes = h.read().values.codes;
    assert.equal(ledger.heldBytes(), codes.byteLength);
    shown = false;
    w.sources.visibilityChanged();
    const freed = ledger.evict();
    assert.equal(freed, codes.byteLength);
    assert.equal(ledger.heldBytes(), 0);
    const snap = h.read();
    assert.notEqual(snap.state, 'updating', 'nothing still shown is uncounted');
    assert.notEqual(snap.state, 'ready');
    assert.equal(snap.values || null, null);
    await settle();
    assert.equal(w.calls.compute.length, 1, 'nothing is asked while hidden');
    shown = true;
    w.sources.visibilityChanged();
    await settle();
    assert.equal(w.calls.compute.length, 2);
    await w.finish(1);
    assert.equal(h.read().state, 'ready');
    assert.equal(ledger.heldBytes(), codes.byteLength);
});

test('H2: an edit keeps the codes shown on the ledger until the new codes replace them', async () => {
    const ledger = new Ledger();
    const w = world({ ledger });
    const g = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    const h = w.watch('g1', { codes: true });
    await settle();
    await w.finish(0);
    const before = h.read();
    const bytes = before.values.codes.byteLength;
    g.raw = { version: 1, partitionings: [obs('condition')] };
    w.sources.sourceChanged('g1');
    await w.fire();
    const updating = h.read();
    assert.equal(updating.state, 'updating');
    assert.equal(updating.values.codes, before.values.codes);
    assert.equal(ledger.heldBytes(), bytes, 'the codes still drawn are counted');
    await w.finish(1, { levels: ['c:ctrl', 'c:stim'] });
    assert.equal(h.read().state, 'ready');
    assert.equal(ledger.holdings.size, 1, 'the old codes went when the new ones came');
    assert.equal(ledger.heldBytes(), bytes);
    h.release();
    assert.equal(ledger.heldBytes(), 0);
});

test('H5: the progress frame reaches the handle: the place in the queue, the seconds running, the stage', async () => {
    const w = world();
    w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    const h = w.watch('g1', { codes: true });
    await settle();
    w.waiting[0].req.onProgress(10, 40, { type: 'progress', stage: 'groups', entries_done: 10, entries_total: 40,
        running_s: 1.5, queue: { ahead: 0, sharing: 1 } });
    assert.deepEqual(h.read().progress, { done: 10, total: 40, stage: 'groups', entries_done: 10, entries_total: 40,
        running_s: 1.5, queue: { ahead: 0, sharing: 1 } });
    w.waiting[0].req.onProgress(0, 40, { type: 'start', queue: { ahead: 2, sharing: 0 } });
    assert.deepEqual(h.read().progress, { done: 0, total: 40, queue: { ahead: 2, sharing: 0 } });
});

test('H5: the progress of an upstream grouping reaches the grouping that waits on it', async () => {
    const w = world();
    w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    w.grouping('g2', 'Grouping 2', [{ source: { type: 'cell-group', key: 'g1' } }]);
    w.ports.set('g1', () => ({ grouping: 'g1' }));
    const h = w.watch('g2', { codes: true });
    await settle();
    w.waiting[0].req.onProgress(3, 9, { type: 'progress', stage: 'groups', running_s: 4 });
    const snap = h.read();
    assert.equal(snap.state, 'computing');
    assert.deepEqual(snap.progress, { done: 3, total: 9, stage: 'groups', running_s: 4 });
});

test('M2: six nested groupings are refused with a reason, never an exception', async () => {
    const w = world();
    w.grouping('g6', 'G6', [obs('cell_type')]);
    for (let i = 5; i >= 1; i--) {
        w.grouping(`g${i}`, `G${i}`, [{ source: { type: 'cell-group', key: `g${i + 1}` } }]);
        w.ports.set(`g${i + 1}`, () => ({ grouping: `g${i + 1}` }));
    }
    const h2 = w.watch('g2', { codes: true });
    await w.drain();
    assert.equal(h2.read().state, 'ready', 'four nested below the top are allowed');
    const asked = w.calls.compute.length;
    const h1 = w.watch('g1', { codes: true });
    const snap = h1.read();
    assert.equal(snap.state, 'refused');
    assert.equal(snap.reason, 'nested_too_deep');
    assert.ok(snap.message);
    // its notice names the nesting and its limit, not "too large to compute here"
    const note = (await import('../../../static/js/utils/source-notices.js')).describeSource(snap, { role: 'colour' },
        { thing: 'grouping', source: 'grouping', result: 'grouping', Computing: 'Computing' });
    assert.doesNotMatch(note.headline, /too large|would take|second/i, note.headline);
    assert.match(note.headline, /nests groupings 5 deep; a grouping can use groupings at most 4 deep, so it was not computed\.$/, note.headline);
    assert.equal(note.text, 'Use a column of a deeper grouping instead.');
    await settle();
    assert.equal(w.calls.compute.length, asked);
});

test('M3: an edit of another factor packs no table bitset again', async () => {
    const w = world();
    w.panels.set('t1', { title: 'Table 1', kind: 'table' });
    const rows = { flags: [1, 0, 1, 1, 0, 0], hash: 'rows-A' };
    w.ports.set('t1', () => ({ bitset: () => rows }));
    const g = w.grouping('g1', 'Grouping 1', [{ source: { type: 'table', key: 't1' } }, obs('n_genes', { binning: { method: 'equal_width', bins: 4 } })]);
    const h = w.watch('g1', { codes: true });
    await settle();
    await w.finish(0, { levels: ['@in', '@out'] });
    const btoa = globalThis.btoa;
    let packed = 0;
    globalThis.btoa = (s) => { packed++; return btoa(s); };
    try {
        for (let bins = 5; bins <= 9; bins++) {
            g.raw = { version: 1, partitionings: [{ source: { type: 'table', key: 't1' } }, obs('n_genes', { binning: { method: 'equal_width', bins } })] };
            w.sources.sourceChanged('g1');
            h.read();
            w.sources.recheck();
        }
        await w.fire();
    } finally {
        globalThis.btoa = btoa;
    }
    assert.equal(packed, 0, 'the cells of the table are packed once, by their hash');
    assert.equal(w.calls.compute.length, 2);
});

test('M5: a grouping on a grouping waits for the upstream\'s new groups, keeping its own meanwhile', async () => {
    const w = world();
    const g1 = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    w.grouping('g2', 'Grouping 2', [{ source: { type: 'cell-group', key: 'g1' } }]);
    w.ports.set('g1', () => ({ grouping: 'g1' }));
    const h = w.watch('g2', { codes: true });
    await settle();
    await w.finish(0);
    await settle();
    const gB = 'g:["c:B cell"]';
    const gT = 'g:["c:T cell"]';
    await w.finish(1, { levels: [gB, gT] });
    const shown = h.read().values;
    g1.raw = { version: 1, partitionings: [obs('cell_type', { levels: ['c:B cell'] })] };
    w.sources.sourceChanged('g1');
    await w.fire();
    await w.fire();
    assert.equal(w.calls.compute.length, 3, 'the upstream first: the downstream is not asked with groups it cannot name');
    const waiting = h.read();
    assert.equal(waiting.state, 'updating');
    assert.equal(waiting.values, shown);
    assert.deepEqual(w.sources.namesOf('g2', waiting.values.reply), ['B cell', 'T cell']);
    await w.finish(2, { levels: ['c:B cell', '@other'] });
    await w.fire();
    assert.equal(w.calls.compute.length, 4);
    const gO = 'g:["@other"]';
    await w.finish(3, { levels: [gB, gO] });
    const snap = h.read();
    assert.equal(snap.state, 'ready');
    assert.deepEqual(w.sources.namesOf('g2', snap.values.reply), ['B cell', 'cell_type other']);
});

test('a grouping on a grouping hears that the upstream failed, says which one, and its Retry computes that one again', async () => {
    const w = world();
    const g1 = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    w.grouping('g2', 'Grouping 2', [{ source: { type: 'cell-group', key: 'g1' } }]);
    w.ports.set('g1', () => ({ grouping: 'g1' }));
    const h = w.watch('g2', { codes: true });
    await w.drain();
    assert.equal(h.read().state, 'ready');
    g1.raw = { version: 1, partitionings: [obs('cell_type', { levels: ['c:B cell'] })] };
    w.sources.sourceChanged('g1');
    await w.fire();
    assert.equal(h.read().state, 'updating');
    const asked = w.calls.compute.length;
    w.waiting[asked - 1].reject(Object.assign(new Error('broken'), { status: 500 }));
    await settle();
    assert.equal(h.states.at(-1), 'failed', 'told, without being asked');
    assert.equal(h.read().upstream, 'Grouping 1');
    h.retry();
    await settle();
    assert.equal(w.calls.compute.length, asked + 1);
    assert.equal(h.states.at(-1) === 'failed', false, 'and told that it is under way again');
});

test('M5: the upstream\'s new groups repaint the downstream that names them', async () => {
    const w = world();
    const g1 = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    w.grouping('g2', 'Grouping 2', [{ source: { type: 'cell-group', key: 'g1' } }]);
    w.ports.set('g1', () => ({ grouping: 'g1' }));
    const h = w.watch('g2', { codes: true });
    await w.drain();
    const told = h.states.length;
    g1.raw = { version: 1, partitionings: [obs('cell_type', { levels: ['c:B cell'] })] };
    w.sources.sourceChanged('g1');
    await w.fire();
    await w.finish(2);
    assert.ok(h.states.length > told + 1, 'the downstream hears the upstream\'s new reply');
});

test('M6: an edit made while a gate stood is applied when the gate lifts', async () => {
    const w = world();
    w.panels.set('t1', { title: 'Table 1', kind: 'table' });
    const rows = { flags: [1, 0, 1, 1, 0, 0], hash: 'rows-A' };
    w.ports.set('t1', () => ({ bitset: () => rows }));
    const factors = (bins) => [{ source: { type: 'table', key: 't1' } }, obs('n_genes', { binning: { method: 'equal_width', bins } })];
    const g = w.grouping('g1', 'Grouping 1', factors(4));
    const h = w.watch('g1', { codes: true });
    await settle();
    await w.finish(0, { levels: ['@in', '@out'] });
    const key = h.read().key;
    w.ctx.cells = 2000000;
    w.sources.contextChanged();
    assert.equal(h.read().state, 'refused');
    g.raw = { version: 1, partitionings: factors(5) };
    w.sources.sourceChanged('g1');
    await w.fire();
    w.ctx.cells = 6;
    w.sources.contextChanged();
    await w.fire();
    assert.notEqual(h.read().key, key, 'the bins asked for are the new ones');
    assert.equal(w.calls.compute.length, 2);
});

test('M8: a consumer changes its option and keeps what it shows, and the held edits stay held', async () => {
    const w = world({ seconds: (r) => (r.partitionings.length > 1 ? 100 : 1) });
    const g = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    const h = w.watch('g1', { features: [geneWire('Cd3e')] });
    await settle();
    await w.finish(0);
    const shown = h.read().values;
    g.raw = { version: 1, partitionings: [obs('cell_type'), obs('condition')] };
    w.sources.sourceChanged('g1');
    await w.fire();
    assert.ok(w.sources.heldOf('g1'));
    h.setOption({ features: [geneWire('Cd3e'), geneWire('Lyz')] });
    const snap = h.read();
    assert.equal(snap.state, 'updating', 'the previous matrix stays until the new one comes');
    assert.equal(snap.values, shown);
    assert.ok(w.sources.heldOf('g1'), 'the edits behind Update groups are still held');
    await settle();
    const last = w.calls.compute[w.calls.compute.length - 1].recipe;
    assert.deepEqual(last.features.map((f) => f.name), ['Lyz'], 'only the new gene, for the groups shown');
    assert.equal(last.partitionings.length, 1);
});

test('M10: a table panel that changes reaches the groupings that use it through the host', async () => {
    const w = world();
    w.panels.set('t1', { title: 'Table 1', kind: 'table' });
    let rows = { flags: [1, 0, 1, 1, 0, 0], hash: 'rows-A' };
    w.ports.set('t1', () => ({ bitset: () => rows }));
    w.grouping('g1', 'Grouping 1', [{ source: { type: 'table', key: 't1' } }]);
    w.grouping('g2', 'Grouping 2', [obs('cell_type')]);
    const h = w.watch('g1', { codes: true });
    w.watch('g2', { codes: true });
    await w.drain({ levels: ['@in', '@out'] });
    const key = h.read().key;
    const asked = w.calls.compute.length;
    rows = { flags: [0, 0, 1, 1, 0, 0], hash: 'rows-B' };
    w.upstreamChanged('t1');
    await w.fire();
    assert.notEqual(h.read().key, key);
    assert.equal(w.calls.compute.length, asked + 1, 'only the grouping that uses the table');
});

// --- what C2a and X3a build on (H4) ---------------------------------------------------------------------------------

test('H4: a count plot is a source of groups: its grid request, its key, gates upstream, and readGrid of its value', async () => {
    const w = world();
    w.panels.set('t1', { title: 'Table 1', kind: 'table' });
    let rows = { flags: [1, 0, 1, 1, 0, 0], hash: 'rows-A' };
    w.ports.set('t1', () => ({ bitset: () => rows }));
    const shape = CP.gridShape({ isNumeric: () => false, levelCount: () => 2 });
    const plot = w.panels.set('c1', { title: 'Count 1', kind: 'count', shape,
        raw: { version: 1, mode: 'bar', x: obs('cell_type'), split: { source: { type: 'table', key: 't1' } } } }).get('c1');
    const h = w.watch('c1', {}, { panelId: 'c1' });
    await settle();
    assert.equal(w.calls.compute.length, 1);
    const body = w.calls.compute[0].recipe;
    assert.equal(body.shape, 'grid');
    assert.equal(body.mode, 'categorical');
    assert.deepEqual(body.partitionings[1].source, { type: 'table', ref: 's0' });
    assert.ok(!('want' in body));
    const axes = [{ levels: [{ id: 'c:B cell', n: 3 }, { id: 'c:T cell', n: 3 }], n_outside: [0, 0] },
        { levels: [{ id: '@in', n: 3 }, { id: '@out', n: 3 }], n_outside: [0, 0] }];
    w.waiting[0].resolve({ header: { type: 'result', shape: 'grid', n_shown: 6, n_counted: 6, axes }, values: { counts: Uint32Array.from([2, 1, 1, 2]) } });
    await settle();
    const snap = h.read();
    assert.equal(snap.state, 'ready');
    const grid = CP.readGrid(snap.values);
    assert.equal(CP.readGrid(h.read().values), grid, 'one grid per value: a paint reuses its tables');
    assert.deepEqual(grid.dims, [2, 2]);
    assert.equal(grid.shown, 6);
    // the arrangement is the drawing's: nothing is asked
    plot.raw = { ...plot.raw, arrangement: 'fill' };
    w.sources.sourceChanged('c1');
    await w.fire();
    assert.equal(w.calls.compute.length, 1);
    // the table's other cells: a new key, asked after the pause
    const key = h.read().key;
    rows = { flags: [0, 0, 1, 1, 0, 0], hash: 'rows-B' };
    w.upstreamChanged('t1');
    await w.fire();
    assert.equal(w.calls.compute.length, 2);
    assert.notEqual(h.read().key, key);
    // a plan that is not ready asks nothing and is the handle's state
    plot.raw = { version: 1, mode: 'histogram' };
    w.sources.sourceChanged('c1');
    await w.fire();
    assert.equal(h.read().state, 'empty');
    assert.equal(h.read().reason, 'choose_x');
});

test('H4: a Cell-Gene Plot groups by its own obs axis, and adding a gene keeps the matrix while that gene comes', async () => {
    const w = world();
    w.panels.set('axis:x1', { title: '', kind: 'axis', shape: GS.GROUPING, raw: { version: 1, partitionings: [obs('cell_type')] } });
    const h = w.watch('axis:x1', { features: [geneWire('Cd3e')] }, { panelId: 'x1' });
    await settle();
    await w.finish(0);
    const shown = h.read().values;
    assert.deepEqual(w.sources.namesOf('axis:x1', shown.reply), ['B cell', 'T cell']);
    h.setOption({ features: [geneWire('Cd3e'), geneWire('Lyz')] });
    assert.equal(h.read().values, shown);
    await settle();
    assert.deepEqual(w.calls.compute[1].recipe.features.map((f) => f.name), ['Lyz']);
    await w.finish(1);
    assert.equal(h.read().state, 'ready');
    assert.equal(h.read().values.features.length, 2);
});

// --- the order of the groups (0.8.2, category-order-082.md 3.3, 8.1 B): a display field read through `orderOf` ---

const TYPE_LEVELS = ['c:B cell', 'c:T cell', 'c:NK cell'];

test('orderOf: the order edit is no request, the object is the same until the reply or the recipe changes, the names follow', async () => {
    const w = world();
    const g = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    const h = w.watch('g1', { codes: true });
    await settle();
    await w.finish(0, { levels: TYPE_LEVELS });
    const reply = h.read().values.reply;
    const base = w.sources.orderOf('g1', reply);
    assert.deepEqual([...base.groups], [0, 1, 2]);
    assert.equal(w.sources.orderOf('g1', reply), base, 'made once per reply and recipe');
    const key = h.read().key;
    g.raw = { version: 1, partitionings: [obs('cell_type')], order: { mode: 'manual', anchors: [{ key: ['c:NK cell'], after: null }, { key: ['c:B cell'], after: ['c:NK cell'] }] } };
    w.sources.sourceChanged('g1');
    await w.fire();
    assert.equal(w.calls.compute.length, 1, 'an order edit asks the server for nothing');
    assert.equal(w.calls.estimate.length, 1);
    assert.equal(h.read().key, key, 'and is no new key');
    assert.equal(h.read().values.reply, reply);
    const moved = w.sources.orderOf('g1', reply);
    assert.notEqual(moved, base);
    assert.deepEqual([...moved.groups], [2, 0, 1]);
    assert.deepEqual([...moved.rank], [1, 2, 0]);
    assert.deepEqual(moved.all.map((x) => x.name), ['NK cell', 'B cell', 'T cell']);
    assert.equal(w.sources.orderOf('g1', reply), moved);
    // names and colours stay indexed by the reply: a move reorders neither
    assert.deepEqual(w.sources.namesOf('g1', reply), ['B cell', 'T cell', 'NK cell']);
    assert.deepEqual(w.sources.coloursOf('g1', reply).groups, w.sources.coloursOf('g1', reply).groups);
    // a rule and a factor rule are display fields as well
    g.raw = { version: 1, partitionings: [obs('cell_type', { order: { by: 'name' } })] };
    w.sources.sourceChanged('g1');
    await w.fire();
    assert.equal(w.calls.compute.length, 1);
    assert.deepEqual(w.sources.orderOf('g1', reply).all.map((x) => x.name), ['B cell', 'NK cell', 'T cell']);
});

test('orderOf: the empty groups the grouping knows come with their names and colours', async () => {
    const w = world();
    w.grouping('g1', 'Grouping 1', [obs('cell_type')], {
        groupOverrides: [{ name: 'Plasma', key: ['c:Plasma'], label: 'Plasma cell', color: '#abcdef' }] });
    const h = w.watch('g1', { codes: true });
    await settle();
    await w.finish(0, { levels: TYPE_LEVELS });
    const ord = w.sources.orderOf('g1', h.read().values.reply);
    const plasma = ord.all.find((g) => g.index < 0);
    assert.deepEqual([plasma.name, plasma.colour, plasma.origin], ['Plasma cell', '#abcdef', 'custom']);
    assert.deepEqual([...ord.groups], [0, 1, 2], 'the groups of the reply only');
    assert.equal(w.calls.compute.length, 1);
});

test('orderOf: a source that is no grouping (a count plot\'s grid) has none', async () => {
    const w = world();
    w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    const h = w.watch('g1', {});
    await settle();
    await w.finish(0, { levels: TYPE_LEVELS });
    assert.equal(w.sources.orderOf('g1', { axes: [], counts: [] }), null);
    assert.ok(h);
});

test('a grouping used as a factor follows the inner grouping\'s order, and its parts carry the order, the names and the colours of the empty groups', async () => {
    const w = world();
    const g1 = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    w.grouping('g2', 'Grouping 2', [{ source: { type: 'cell-group', key: 'g1' } }]);
    w.ports.set('g1', () => ({ grouping: 'g1' }));
    const h = w.watch('g2', { codes: true });
    await settle();
    await w.finish(0, { levels: TYPE_LEVELS });
    await settle();
    // g2's own reply: the levels are the inner groups, as ids
    const levelIds = TYPE_LEVELS.map((id) => groupLevelId([id]));
    await w.finish(1, { levels: levelIds, groups: levelIds.map((id) => [id]) });
    const reply = h.read().values.reply;
    assert.equal(reply.partitionings[0].levels.length, 3);
    const part = w.sources.replyOf('g2', reply).partitionings[0];
    assert.deepEqual(part.order, levelIds, 'the inner order, as the part\'s default order');
    assert.deepEqual(Object.keys(part.names), levelIds);
    // the inner grouping is reordered and gains an empty group: nothing is asked
    const computes = w.calls.compute.length;
    g1.raw = { version: 1, partitionings: [obs('cell_type')], order: { mode: 'manual', anchors: [{ key: ['c:NK cell'], after: null }, { key: ['c:Plasma'], after: ['c:NK cell'] }] },
        groupOverrides: [{ name: 'Plasma', key: ['c:Plasma'], label: 'Plasma cell', color: '#abcdef' }] };
    w.sources.sourceChanged('g1');
    await w.fire();
    assert.equal(w.calls.compute.length, computes);
    const next = w.sources.replyOf('g2', reply).partitionings[0];
    const plasma = groupLevelId(['c:Plasma']);
    assert.deepEqual(next.order, [groupLevelId(['c:NK cell']), plasma, groupLevelId(['c:B cell']), groupLevelId(['c:T cell'])]);
    assert.equal(next.names[plasma], 'Plasma cell');
    assert.equal(next.colors[plasma], '#abcdef');
    assert.equal(next.generatedNames[plasma], 'Plasma');
    assert.equal(next.levels.includes(plasma), false, 'the levels are the groups the reply has: only a count plot pads the empty ones');
    // and the outer grouping's default order follows it, with a stored list of its own winning
    const outer = w.sources.orderOf('g2', reply);
    assert.deepEqual(outer.all.map((x) => x.key[0]), [groupLevelId(['c:NK cell']), groupLevelId(['c:B cell']), groupLevelId(['c:T cell'])]);
    assert.deepEqual(outer.levels[0].slice(0, 1), [groupLevelId(['c:NK cell'])]);
});

test('a level turned off in the inner grouping puts the outer groups that have it off, with the inner grouping\'s title, and is told as a change', async () => {
    const w = world();
    const g1 = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    w.grouping('g2', 'Grouping 2', [{ source: { type: 'cell-group', key: 'g1' } }]);
    w.ports.set('g1', () => ({ grouping: 'g1' }));
    const h = w.watch('g2', { codes: true });
    await settle();
    await w.finish(0, { levels: TYPE_LEVELS });
    await settle();
    const levelIds = TYPE_LEVELS.map((id) => groupLevelId([id]));
    await w.finish(1, { levels: levelIds, groups: levelIds.map((id) => [id]) });
    const reply = h.read().values.reply;
    assert.equal(w.sources.orderOf('g2', reply).off.size, 0);
    const told = h.states.length;
    const computes = w.calls.compute.length;
    g1.raw = { version: 1, partitionings: [obs('cell_type')], groupOverrides: [{ name: 'T cell', key: ['c:T cell'], off: true }] };
    w.sources.sourceChanged('g1');
    await w.fire();
    assert.equal(w.calls.compute.length, computes, 'off is a display fact: nothing is asked');
    assert.ok(h.states.length > told, 'the outer grouping is told');
    const part = w.sources.replyOf('g2', reply).partitionings[0];
    assert.deepEqual(part.off, [groupLevelId(['c:T cell'])]);
    assert.equal(part.offIn, 'Grouping 1');
    const outer = w.sources.orderOf('g2', reply);
    const t = outer.all.find((g) => g.key[0] === groupLevelId(['c:T cell']));
    assert.deepEqual([t.off, t.offBy, t.origin], [true, ['Grouping 1'], 'derived']);
    assert.equal(outer.drawn.length, outer.all.length - 1);
});

test('a consumer of a grouping is told when the grouping upstream is reordered', async () => {
    const w = world();
    const g1 = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    w.grouping('g2', 'Grouping 2', [{ source: { type: 'cell-group', key: 'g1' } }]);
    w.ports.set('g1', () => ({ grouping: 'g1' }));
    const h = w.watch('g2', { codes: true });
    await w.drain({ levels: TYPE_LEVELS });
    const told = h.states.length;
    g1.raw = { version: 1, partitionings: [obs('cell_type')], order: { reverse: true } };
    w.sources.sourceChanged('g1');
    await w.fire();
    assert.ok(h.states.length > told, 'the outer grouping redraws with the new order, as it does for a colour');
});

test('two groupings of the same column share one reply and each keeps its own names, the same array at every ask', async () => {
    const w = world();
    w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    w.grouping('g2', 'Grouping 2', [obs('cell_type', { labels: { 'c:B cell': 'B' } })]);
    const h1 = w.watch('g1', { codes: true });
    const h2 = w.watch('g2', { codes: true });
    await settle();
    await w.drain();
    const reply = h1.read().values.reply;
    assert.ok(reply && h2.read().values.reply === reply, 'one computation answers both: the reply is shared');
    // asking for one then the other then the first again: each answer is its own and the same object each time (it was made
    // again at every ask, the two taking the one cache entry from each other, so no answer was ever the one before)
    const first = w.sources.namesOf('g1', reply);
    const second = w.sources.namesOf('g2', reply);
    assert.deepEqual(first, ['B cell', 'T cell']);
    assert.deepEqual(second, ['B', 'T cell']);
    assert.equal(w.sources.namesOf('g1', reply), first);
    assert.equal(w.sources.namesOf('g2', reply), second);
    assert.equal(w.sources.orderOf('g1', reply), w.sources.orderOf('g1', reply));
    assert.equal(w.sources.coloursOf('g2', reply), w.sources.coloursOf('g2', reply));
});

// --- a count plot over a grouping with groups turned off: they do not count for the axis's limit ---------------------------

test('a count plot over a grouping with groups off asks nothing more when one is turned off below the limit', async () => {
    const w = world();
    const g1 = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    w.ports.set('g1', () => ({ grouping: 'g1' }));
    const shape = CP.gridShape({ isNumeric: () => false, levelCount: () => null });
    w.panels.set('c1', { title: 'Count 1', kind: 'count', shape, raw: { version: 1, mode: 'bar', x: { source: { type: 'cell-group', key: 'g1' } } } });
    const levels = ['c:B cell', 'c:T cell', 'c:NK cell'];
    /** Answer what waits: a grouping with its three groups, a grid with its three levels. */
    const answer = async () => {
        for (let n = 0; n < 20; n++) {
            await settle();
            const i = w.waiting.findIndex((x) => !x.answered);
            if (i < 0) return;
            w.waiting[i].answered = true;
            if (w.waiting[i].req.recipe.shape === 'grid') {
                const axes = [{ levels: levels.map((id) => ({ id, n: 2 })), n_outside: [0, 0] }];
                w.waiting[i].resolve({ header: { type: 'result', shape: 'grid', n_shown: 6, n_counted: 6, axes }, values: { counts: Uint32Array.from([2, 2, 2]) } });
            } else {
                await w.finish(i, { levels });
            }
        }
    };
    const h = w.watch('c1', {}, { panelId: 'c1' });
    await answer();
    const grids = () => w.calls.compute.filter((c) => c.recipe.shape === 'grid');
    assert.equal(grids().length, 1);
    assert.equal(grids()[0].recipe.groups_off, undefined, 'no group is off: the field is left out');
    assert.equal(h.read().state, 'ready');
    // the grouping turns the T cell off: three groups are far from the limit, so the off one changes no refusal and nothing is asked
    g1.raw = { ...g1.raw, visible: { mode: 'except', keys: [['c:T cell']] } };
    w.sources.sourceChanged('g1');
    await w.fire();
    await answer();
    assert.equal(grids().length, 1, 'a toggle is a display fact: the grid is not asked again');
});

// --- the factors of a grouping used as a factor (the pie's rings), read through `factorsOf` ---

test('a grouping used as a factor carries that grouping\'s factors on its part, the same object until its colours or order change', async () => {
    const w = world();
    const g1 = w.grouping('g1', 'Cell types by condition', [obs('cell_type'), obs('condition')]);
    w.grouping('g2', 'Grouping 2', [{ source: { type: 'cell-group', key: 'g1' } }]);
    w.ports.set('g1', () => ({ grouping: 'g1' }));
    const h = w.watch('g2', { codes: true });
    await settle();
    const keys = [['c:B cell', 'c:ctl'], ['c:B cell', 'c:trt'], ['c:T cell', 'c:ctl']];
    w.waiting[0].resolve({ header: { type: 'result', version: 1, shape: 'grouping', n_shown: 6, n_grouped: 6,
        partitionings: [{ kind: 'categorical', levels: [{ id: 'c:B cell', n: 2 }, { id: 'c:T cell', n: 1 }] },
            { kind: 'categorical', levels: [{ id: 'c:ctl', n: 2 }, { id: 'c:trt', n: 1 }] }],
        groups: keys.map((key) => ({ key, n: 1 })), small: {} }, values: { codes: Uint8Array.from([0, 1, 2, 0, 1, 2]) } });
    await settle();
    const levelIds = keys.map((k) => groupLevelId(k));
    await w.finish(1, { levels: levelIds, groups: levelIds.map((id) => [id]) });
    const reply = h.read().values.reply;
    const first = w.sources.replyOf('g2', reply).partitionings[0];
    assert.ok(Array.isArray(first.factors), 'the part carries the upstream\'s factors');
    assert.deepEqual(first.factors.map((f) => f.title), ['cell_type', 'condition']);
    assert.deepEqual(first.factors[0].levels, ['c:B cell', 'c:T cell']);
    assert.equal(first.factors[1].labelOf('c:trt'), 'trt');
    assert.equal(w.sources.replyOf('g2', reply).partitionings[0].factors, first.factors, 'the same object until something changes');
    // a colour of the upstream's factor is a display field: no request, new views
    const computes = w.calls.compute.length;
    g1.raw = { version: 1, partitionings: [obs('cell_type'), obs('condition', { order: { by: 'name' } })] };
    w.sources.sourceChanged('g1');
    await w.fire();
    assert.equal(w.calls.compute.length, computes, 'an order is no request');
    const next = w.sources.replyOf('g2', reply).partitionings[0];
    assert.notEqual(next.factors, first.factors);
    assert.equal(w.sources.replyOf('g2', reply).partitionings[0].factors, next.factors);
});

/** A world whose grouping is drawn by a Gene Plot: the moments of group B, with each estimate answered by the test. */
async function genesWorld() {
    const asked = { groups: [], genes: [] }, computed = { groups: [], genes: [] };
    const apiOf = (kind, values) => ({
        estimate: ({ recipe }) => new Promise((resolve) => asked[kind].push({ recipe, answer: (seconds = 1) => resolve({ estimate: { seconds, tier: 'live', live_max_s: 5, auto_max_s: 60, max_s: 600 } }) })),
        compute: async (req) => { computed[kind].push(req.recipe); return values(req.recipe); }
    });
    const levelsOf = (recipe) => recipe.partitionings[0].levels || ['c:B cell', 'c:T cell'];
    const groupsReply = (recipe) => ({ header: { type: 'result', version: 1, shape: 'grouping', n_shown: 6, n_grouped: 6, small: {},
        partitionings: [{ kind: 'categorical', levels: levelsOf(recipe).map((id) => ({ id, n: 3 })) }], groups: levelsOf(recipe).map((id) => ({ key: [id], n: 3 })) },
    values: { codes: Uint8Array.from({ length: 6 }, () => 0) } });
    const raw = { version: 1, partitionings: [obs('cell_type')] };
    const panels = { g1: { title: 'Grouping 1', raw } };
    const timers = [];
    const sources = GS.createGroupSources({
        store: createGroupStore({ api: apiOf('groups', groupsReply), limiter: createLimiter(2) }),
        genesStore: createDerivedStore({ api: apiOf('genes', () => ({ header: {}, values: { moments: new Float64Array(5), reply: { n_shown: 6 } } })), limiter: createLimiter(2) }),
        host: { source: (id) => (panels[id] ? { title: panels[id].title, kind: 'grouping', recipe: () => panels[id].raw, shape: GS.GROUPING } : null),
            off: () => false, upstream: () => null, cycleOf: () => null, titleOf: (id) => id, kindOf: () => 'grouping', sourceTitle: () => undefined },
        context: () => ({ dataset: 'd.zarr', subset: null, cells: 6 }), liveDelayMs: 10,
        setTimer: (fn) => { const t = { fn, off: false }; timers.push(t); return t; }, clearTimer: (t) => { if (t) t.off = true; }
    });
    const consumer = { kind: 'plot', panelId: 'p1' };
    let moments = null;
    /** As utils/group-stat-source.js: the moments are watched while the group is one of the grouping's. */
    const draw = () => {
        const g = groups.read();
        const reply = g.values && g.values.reply;
        if (!reply || !reply.groups.some((x) => x.key[0] === 'c:B cell')) { if (moments) moments.release(); moments = null; return null; }
        if (!moments) moments = sources.watchGenes('g1', { consumer, option: { group: ['c:B cell'], layer: 'X' }, onChange: () => draw() });
        return moments.read();
    };
    const groups = sources.watch('g1', { consumer, option: {}, onChange: () => draw() });
    const answer = async (kind, seconds) => { for (const e of asked[kind].splice(0)) e.answer(seconds); await settle(); };
    const fire = () => { for (const t of timers.splice(0)) if (!t.off) t.fn(); return settle(); };
    draw(); await settle(); await answer('groups'); await answer('genes'); draw();
    assert.equal(draw().state, 'ready');
    assert.equal(computed.genes.length, 1);
    return { sources, asked, computed, draw, fire, answer, edit: (partitioning) => { panels.g1 = { ...panels.g1, raw: { version: 1, partitionings: [partitioning] } }; sources.sourceChanged('g1'); } };
}

const LEFT = 'c:T cell';
/** Run the timers and answer estimates until nothing is asked any more. */
async function finishAll(w, seconds) {
    for (let i = 0; i < 6; i++) { await w.fire(); await w.answer('groups', seconds); await w.answer('genes', seconds); }
}

for (const first of ['genes', 'groups']) {
    test(`a group an edit takes away is asked nothing, also when the estimate of the ${first} answers first`, async () => {
        const w = await genesWorld();
        w.edit(obs('cell_type', { levels: [LEFT] }));
        await w.fire();
        await w.answer(first);
        await w.fire();
        await w.answer(first === 'genes' ? 'groups' : 'genes');
        await finishAll(w);
        assert.equal(w.computed.groups.length, 2, 'the groups of the edit');
        assert.equal(w.draw(), null, 'the group is gone');
        assert.equal(w.computed.genes.length, 1, 'no moments of a group that is gone');
    });
}

test('an edit that keeps the group asks for its moments once, after the groups', async () => {
    const w = await genesWorld();
    w.edit(obs('cell_type', { levels: ['c:B cell'] }));
    await finishAll(w);
    assert.equal(w.computed.groups.length, 2);
    assert.equal(w.computed.genes.length, 2);
    assert.equal(w.draw().state, 'ready');
});

test('while an edit waits for "Update groups" the moments stay those of the groups shown', async () => {
    const w = await genesWorld();
    w.edit(obs('cell_type', { levels: ['c:B cell'] }));
    await finishAll(w, 30);
    assert.ok(w.sources.heldOf('g1'), 'the edit is held');
    assert.equal(w.draw().state, 'ready');
    assert.equal(w.computed.genes.length, 1);
    w.sources.update('g1');
    await finishAll(w);
    assert.equal(w.computed.genes.length, 2);
    assert.equal(w.draw().state, 'ready');
});

test('an edit taken back while it waits leaves everything as it was', async () => {
    const w = await genesWorld();
    w.edit(obs('cell_type', { levels: [LEFT] }));
    w.edit(obs('cell_type'));
    await finishAll(w);
    assert.deepEqual([w.computed.groups.length, w.computed.genes.length, w.draw().state], [1, 1, 'ready']);
});

/** Three groupings in a chain, g3 of g2 of g1, each with a plot; every edit is over the limit and waits for Update. */
async function chainOfThree() {
    const w = world({ seconds: () => 100 });
    const g1 = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    w.grouping('g2', 'Grouping 2', [{ source: { type: 'cell-group', key: 'g1' } }]);
    w.grouping('g3', 'Grouping 3', [{ source: { type: 'cell-group', key: 'g2' } }]);
    w.ports.set('g1', () => ({ grouping: 'g1' }));
    w.ports.set('g2', () => ({ grouping: 'g2' }));
    const plots = ['g1', 'g2', 'g3'].map((id) => w.watch(id));
    for (let n = 0; n < 6; n++) { for (const h of plots) h.read(); await w.drain(); }
    assert.deepEqual(plots.map((h) => h.read().state), ['ready', 'ready', 'ready']);
    const before = w.calls.compute.length;
    g1.raw = { version: 1, partitionings: [obs('cell_type'), obs('condition')] };
    w.sources.sourceChanged('g1');
    await w.fire();
    assert.ok(w.sources.heldOf('g1'), 'the edit waits for Update');
    assert.equal(w.calls.compute.length, before, 'and nothing is computed');
    return { w, plots, before };
}

for (const pressed of ['g1', 'g2', 'g3']) {
    test(`one press of Update on ${pressed} brings the whole chain up to date`, async () => {
        const { w, plots, before } = await chainOfThree();
        w.sources.update(pressed);
        for (let n = 0; n < 6; n++) { await w.fire(); for (const h of plots) h.read(); await w.drain(); }
        assert.deepEqual(plots.map((h) => [h.read().state, h.read().held]), [['ready', null], ['ready', null], ['ready', null]]);
        const asked = w.calls.compute.slice(before).map((c) => JSON.stringify(c.recipe));
        assert.equal(asked.length, 3, 'each computed once');
        assert.ok(asked.every((r) => r.includes('condition')), 'each from the edited grouping');
        for (const id of ['g1', 'g2', 'g3']) assert.equal(w.sources.status(id).checking, false);
    });
}

test('an Update pressed for one edit does not apply the next one', async () => {
    const { w, plots } = await chainOfThree();
    w.sources.update('g3');
    for (let n = 0; n < 6; n++) { await w.fire(); for (const h of plots) h.read(); await w.drain(); }
    w.panels.get('g1').raw = { version: 1, partitionings: [obs('condition')] };
    w.sources.sourceChanged('g1');
    await w.fire();
    assert.ok(w.sources.heldOf('g1'), 'it waits for its own press');
});

test('an edit of a grouping whose cost nobody tells is held after a while, and one press applies it', async () => {
    let silent = false;
    const w = world({ seconds: () => (silent ? new Promise(() => {}) : 1) });
    const g = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    const h = w.watch('g1');
    await w.drain();
    silent = true;
    g.raw = { version: 1, partitionings: [obs('condition')] };
    w.sources.sourceChanged('g1');
    w.fire();                                        // the pause after an edit is over: the cost is asked for
    await settle();
    assert.equal(w.sources.status('g1').checking, true);
    w.fire();                                        // and so is the time the answer may take
    await settle();
    assert.equal(w.sources.status('g1').checking, false);
    assert.deepEqual(h.read().held, { edits: 1, seconds: null });
    silent = false;
    w.sources.update('g1');
    await w.drain();
    assert.deepEqual([h.read().state, h.read().held], ['ready', null]);
    assert.deepEqual(w.calls.compute.at(-1).recipe.partitionings, [{ source: { type: 'obs', key: 'condition' } }]);
});

test('a press while the cost is still asked for does not wait for that answer, which may never come', async () => {
    let silent = false;
    const w = world({ seconds: () => (silent ? new Promise(() => {}) : 1) });
    const g = w.grouping('g1', 'Grouping 1', [obs('cell_type')]);
    const h = w.watch('g1');
    await w.drain();
    silent = true;
    g.raw = { version: 1, partitionings: [obs('condition')] };
    w.sources.sourceChanged('g1');
    w.fire();
    await settle();
    assert.equal(w.sources.status('g1').checking, true);
    silent = false;
    w.sources.update('g1');
    await w.drain();
    assert.equal(h.read().state, 'ready');
    assert.deepEqual(w.calls.compute.at(-1).recipe.partitionings, [{ source: { type: 'obs', key: 'condition' } }]);
});

test('the moments of a group are asked for only after the groups of an edit are there, whichever cost is known first', async () => {
    const { createDerivedStore } = await import('../../../static/js/utils/derived-store.js');
    for (const order of [['genes', 'groups'], ['groups', 'genes']]) {
        const asked = { groups: [], genes: [] };            // the costs asked for and not yet told
        const sent = { groups: [], genes: [] };
        const apiOf = (what) => ({
            estimate: () => new Promise((resolve) => { asked[what].push(() => resolve({ estimate: { seconds: 1, tier: 'live', live_max_s: 5, auto_max_s: 60, max_s: 600 } })); }),
            compute: ({ recipe, signal }) => new Promise((resolve, reject) => {
                sent[what].push({ recipe, resolve });
                signal.addEventListener('abort', () => reject(Object.assign(new Error('Aborted'), { name: 'AbortError' })));
            })
        });
        const tell = async (what) => { for (const fn of asked[what].splice(0)) fn(); await settle(); };
        let raw = { version: 1, partitionings: [obs('cell_type')] };
        const timers = [];
        const sources = GS.createGroupSources({
            store: createGroupStore({ api: apiOf('groups'), limiter: createLimiter(4) }),
            genesStore: createDerivedStore({ api: apiOf('genes'), limiter: createLimiter(4) }),
            host: { source: () => ({ title: 'Grouping 1', kind: 'grouping', recipe: () => raw, shape: GS.GROUPING }), off: () => false, upstream: () => null,
                cycleOf: () => null, titleOf: (id) => id, kindOf: () => 'grouping', sourceTitle: () => undefined },
            context: () => ({ dataset: 'd.zarr', subset: null, cells: 6 }),
            setTimer: (fn) => { const t = { fn }; timers.push(t); return t; }, clearTimer: (t) => { t.fn = () => {}; }
        });
        const answer = async (n) => {
            sent.groups[n].resolve({ header: { type: 'result', version: 1, shape: 'grouping', n_shown: 6, n_grouped: 6, small: {},
                partitionings: [{ kind: 'categorical', levels: [{ id: 'c:T cell', n: 6 }] }], groups: [{ key: ['c:T cell'], n: 6 }] }, values: {} });
            await settle();
        };
        const consumer = { kind: 'plot', role: 'color', panelId: 'p1' };
        let moments = null;
        const groups = sources.watch('g1', { consumer, onChange: () => { if (moments) moments.read(); } });
        moments = sources.watchGenes('g1', { consumer, option: { group: ['c:T cell'], layer: 'logged' }, onChange: () => moments.read() });
        groups.read();
        moments.read();
        await settle();
        await tell('groups');
        await answer(0);
        await tell('genes');
        assert.equal(sent.genes.length, 1, 'the group as it was');
        sent.genes[0].resolve({ header: {}, values: { reply: { n_shown: 6 }, moments: new Float64Array(5) } });
        await settle();

        raw = { version: 1, partitionings: [obs('cell_type', { unticked: ['c:B cell'] })] };
        sources.sourceChanged('g1');
        for (const t of timers.splice(0)) t.fn();
        await settle();
        await tell(order[0]);
        assert.equal(sent.genes.length, 1, `${order[0]} known first: nothing is asked of the group before the groups are there`);
        await tell(order[1]);
        assert.equal(sent.groups.length, 2);
        assert.equal(sent.genes.length, 1, 'the groups are on their way: still nothing');
        await answer(1);
        for (const t of timers.splice(0)) t.fn();
        await tell('genes');
        assert.equal(sent.genes.length, 2, 'the group is there: its moments are asked for, once');
        assert.deepEqual(sent.genes[1].recipe.partitionings[0].unticked, ['c:B cell']);
    }
});
