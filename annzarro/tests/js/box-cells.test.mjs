/**
 * The browser's side of "Gene, over cells" (slice A6, utils/box-cells.js): the features a plot asks the boxes shape for, the request,
 * the reply's three blocks read into the records of utils/box-summary.js, and Scale applied to a record.
 *
 * Run:  node --test annzarro/tests/js/box-cells.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const C = await import('../../../static/js/utils/box-cells.js');
const B = await import('../../../static/js/utils/box-summary.js');

const entry = (genes, rows, title = 'S', down = 0) => ({ section: { rows }, genes, down, title, scoreRecipe: (column, layer) => ({ genes, method: column, input: layer }) });

test('a gene row is one gene feature on the Value layer, with no threshold and no transform; a one-row section is its mean score', () => {
    const plan = C.planBoxFeatures({ sections: [entry(['CD3E', 'CD4'], 'genes'), entry(['A', 'B'], 'set', 'Sig')], layer: 'logged', method: 'mean' });
    assert.deepEqual(plan.features.map((f) => f.wire), [
        { kind: 'gene', name: 'CD3E', layer: 'logged' }, { kind: 'gene', name: 'CD4', layer: 'logged' },
        { kind: 'score', recipe: { genes: ['A', 'B'], method: 'mean', input: 'logged' }, column: 'mean', layer: 'logged' }]);
    assert.deepEqual(plan.rows.map((r) => [r.kind, r.section, r.label, r.key === plan.features[plan.rows.indexOf(r)].key]), [
        ['gene', 0, 'CD3E', true], ['gene', 0, 'CD4', true], ['set', 1, 'Sig', true]]);
});

test('a gene in two sections is one feature; a section with no gene is an empty row; the key does not change with Scale or the statistic', () => {
    const a = C.planBoxFeatures({ sections: [entry(['X'], 'genes'), entry(['X'], 'genes'), entry([], 'genes', 'None')], layer: 'X' });
    assert.equal(a.features.length, 1);
    assert.deepEqual(a.rows.map((r) => r.kind), ['gene', 'gene', 'empty']);
    assert.equal(a.key, C.planBoxFeatures({ sections: [entry(['X'], 'genes'), entry(['X'], 'genes'), entry([], 'genes', 'None')], layer: 'X' }).key);
    assert.notEqual(a.key, C.planBoxFeatures({ sections: [entry(['X'], 'genes')], layer: 'counts' }).key, 'another layer is another request');
});

test('the request is the boxes shape with the plot-wide defaults and ids f0, f1, ...', () => {
    const plan = C.planBoxFeatures({ sections: [entry(['A', 'B'], 'genes')], layer: 'X' });
    assert.deepEqual(C.boxesRequest(plan), { shape: 'boxes', over: 'cells', bins: 256, extremes: 20, whisker: 1.5,
        features: [{ id: 'f0', kind: 'gene', name: 'A', layer: 'X' }, { id: 'f1', kind: 'gene', name: 'B', layer: 'X' }],
        points: { max: 100000, budget: 100000, seed: 0 } });          // the cells beside the records, always asked (0.9.1 swarm 3.4)
});

function reply(records) {
    const F = records.length;
    const stats = new Float64Array(F * 14);
    const hist = new Float64Array(F * 256);
    const extremes = new Float64Array(F * 40).fill(NaN);
    records.forEach((r, f) => {
        ['n', 'nNoValue', 'nZero', 'min', 'lower', 'q1', 'median', 'q3', 'upper', 'max', 'mean', 'sd', 'nBelow', 'nAbove'].forEach((k, i) => { stats[f * 14 + i] = r[k]; });
        hist.set(r.hist, f * 256);
        extremes.set(r.low, f * 40);
        extremes.set(r.high, f * 40 + 20);
    });
    return { header: { type: 'result', version: 1, shape: 'boxes', n_shown: 7, bins: 256, extremes: 20,
        stats: ['n', 'n_no_value', 'n_zero', 'min', 'lower', 'q1', 'median', 'q3', 'upper', 'max', 'mean', 'sd', 'n_below', 'n_above'],
        features: records.map((_, f) => ({ id: `f${f}`, status: 'ok' })) }, values: { box_stats: stats, box_hist: hist, box_extremes: extremes } };
}

test('the reply is read into the records of box-summary, number for number', () => {
    const values = [[0, 0, 1, 2, 3, 40], [5, 5, 5, 5, 5, 5], [NaN, NaN, NaN, NaN, NaN, NaN]];
    const records = values.map((v) => B.summarize(v));
    const { header, values: blocks } = reply(records);
    header.features[1].status = 'constant';
    const out = C.readBoxes(header, blocks);
    assert.equal(out.length, 3);
    for (const k of ['n', 'nNoValue', 'nZero', 'min', 'lower', 'q1', 'median', 'q3', 'upper', 'max', 'mean', 'sd', 'nBelow', 'nAbove']) {
        assert.deepEqual([out[0][k]], [records[0][k]], k);
    }
    assert.deepEqual(Array.from(out[0].hist), Array.from(records[0].hist));
    assert.deepEqual(Array.from(out[0].low), Array.from(records[0].low));
    assert.deepEqual(Array.from(out[0].high), Array.from(records[0].high));
    assert.equal(out[0].bins, 256);
    assert.equal(out[0].extremes, 20);
    assert.equal(out[0].status, 'ok');
    assert.equal(out[1].status, 'constant');
    assert.equal(out[2].n, 0);
});

test('a feature the server could not give (missing, no_score) is an empty box that counts every cell shown', () => {
    const { header, values } = reply([B.summarize([1, 2, 3])]);
    header.features[0].status = 'missing';
    const out = C.readBoxes(header, values);
    assert.equal(out[0].status, 'missing');
    assert.equal(out[0].n, 0);
});

test('a reply whose blocks do not fit its features is a contract error, never a silent empty plot', () => {
    const { header, values } = reply([B.summarize([1, 2, 3])]);
    assert.throws(() => C.readBoxes(header, { ...values, box_hist: new Float64Array(10) }), /boxes reply/);
    assert.throws(() => C.readBoxes({ ...header, shape: 'genes' }, values), /boxes reply/);
    assert.throws(() => C.readBoxes(header, { box_stats: values.box_stats }), /boxes reply/);
});

const near = (a, b, what) => assert.ok(Math.abs(a - b) <= 1e-12 * Math.max(1, Math.abs(b)), `${what}: ${a} vs ${b}`);

test('Scale 0 to 1 and z-score are straight-line maps of the record: the numbers equal those of the scaled values', () => {
    const v = [0, 0, 1, 2, 3, 4, 40, 0, 7];
    const raw = B.summarize(v);
    const lo = v.reduce((a, b) => Math.min(a, b), Infinity);
    const hi = v.reduce((a, b) => Math.max(a, b), -Infinity);
    const zero1 = B.summarize(v.map((x) => (x - lo) / (hi - lo)));
    const mean = v.reduce((a, b) => a + b, 0) / v.length;
    const sd = Math.sqrt(v.reduce((a, b) => a + (b - mean) ** 2, 0) / v.length);
    const z = B.summarize(v.map((x) => (x - mean) / sd));
    for (const [scaling, want] of [['var', zero1], ['z_groups', z], ['z_pooled', z]]) {
        const got = C.scaleBox(raw, scaling);
        for (const k of ['min', 'lower', 'q1', 'median', 'q3', 'upper', 'max', 'mean', 'sd']) near(got[k], want[k], `${scaling} ${k}`);
        assert.equal(got.nZero, raw.nZero, 'the counts are the values\' own');
        assert.deepEqual(Array.from(got.hist), Array.from(raw.hist));
    }
    assert.equal(C.scaleBox(raw, 'none'), raw);
});

test('a constant box under a scaling is 0 (the matrix\'s rule), an empty box stays empty', () => {
    const flat = C.scaleBox(B.summarize([4, 4, 4]), 'var');
    assert.equal(flat.median, 0);
    assert.equal(C.scaleBox(B.summarize([4, 4, 4]), 'z_groups').q3, 0);
    assert.equal(C.scaleBox(B.summarize([NaN]), 'var').n, 0);
});

test('"0 to 1 per group" has no groups to scale across: the box is drawn as None', () => {
    const raw = B.summarize([1, 2, 3]);
    assert.equal(C.scaleBox(raw, 'group'), raw);
});

// --- through the group store and the group sources -------------------------------------------------------------------

const GS = await import('../../../static/js/utils/group-sources.js');
const { createGroupStore } = await import('../../../static/js/utils/group-store.js');
const { createLimiter } = await import('../../../static/js/utils/derived-store.js');
const settle = () => new Promise((resolve) => setTimeout(resolve, 5));

function harness() {
    const waiting = [];
    const estimates = [];
    const api = {
        async estimate(req) { estimates.push(req); return { estimate: { seconds: 0.1, tier: 'live', live_max_s: 5, auto_max_s: 60, max_s: 600 } }; },
        compute(req) { return new Promise((resolve) => waiting.push({ req, resolve })); }
    };
    const store = createGroupStore({ api, limiter: createLimiter(2) });
    const state = { plan: C.planBoxFeatures({ sections: [entry(['A', 'B'], 'genes')], layer: 'X' }) };
    const timers = [];
    const sources = GS.createGroupSources({
        store, context: () => ({ dataset: 'd', subset: null, cells: 7 }), liveDelayMs: 10,
        setTimer: (fn) => { timers.push(fn); return fn; }, clearTimer: () => {},
        host: { source: (id) => (id === 'p1' ? { title: 'Cell-Gene 1', kind: 'plot', recipe: () => state.recipe, shape: C.boxesShape() } : null),
            upstream: () => null, cycleOf: () => null, titleOf: (id) => id, kindOf: () => 'plot', sourceTitle: () => undefined }
    });
    state.recipe = C.boxesRecipe(state.plan);
    return { waiting, estimates, store, sources, state, timers };
}

test('a plot over cells asks the boxes shape through the group store and reads the reply as records', async () => {
    const h = harness();
    const handle = h.sources.watch('p1', { consumer: { kind: 'plot', panelId: 'p1' }, option: {}, visible: () => true, onChange: () => {} });
    handle.read();
    await settle();
    assert.equal(h.waiting.length, 1);
    const req = h.waiting[0].req.recipe;
    assert.equal(req.shape, 'boxes');
    assert.equal(req.over, 'cells');
    assert.deepEqual(req.features.map((f) => f.name), ['A', 'B']);
    assert.equal(req.want, undefined, 'a boxes request has no codes to want');
    h.waiting[0].resolve(reply([B.summarize([1, 2, 3, 4]), B.summarize([0, 0, 5])]));
    await settle();
    const snap = handle.read();
    assert.equal(snap.state, 'ready');
    const records = C.readBoxes(snap.values.reply, snap.values.boxes);
    assert.deepEqual(records.map((r) => r.median), [2.5, 0]);
    assert.equal(snap.values.reply.n_shown, 7);
});

test('the same genes on another layer are another request; the same request is not asked twice', async () => {
    const h = harness();
    const handle = h.sources.watch('p1', { consumer: { kind: 'plot', panelId: 'p1' }, option: {}, visible: () => true, onChange: () => {} });
    handle.read();
    await settle();
    h.waiting[0].resolve(reply([B.summarize([1]), B.summarize([2])]));
    await settle();
    const again = C.planBoxFeatures({ sections: [entry(['A', 'B'], 'genes')], layer: 'X' });
    h.state.recipe = C.boxesRecipe(again);
    h.sources.sourceChanged('p1');
    for (const fn of h.timers.splice(0)) await fn();
    await settle();
    assert.equal(h.waiting.length, 1, 'an equal plan is held');
    h.state.recipe = C.boxesRecipe(C.planBoxFeatures({ sections: [entry(['A', 'B'], 'genes')], layer: 'counts' }));
    h.sources.sourceChanged('p1');
    for (const fn of h.timers.splice(0)) await fn();
    await settle();
    assert.equal(h.waiting.length, 2);
    assert.equal(h.waiting[1].req.recipe.features[0].layer, 'counts');
});

test('over groups the records are the reply\'s boxes, one per box in block order, whatever the features', () => {
    const records = [B.summarize([1, 2, 3]), B.summarize([4, 5, 6, 7]), B.summarize([NaN])];
    const { header, values } = reply(records);
    const over = { ...header, over: 'groups', boxes: [{ section: 0, group: 0 }, { section: 0, group: 1 }, { section: 1, group: 0 }], features: [{ id: 'f0', status: 'ok' }] };
    const out = C.readBoxes(over, values);
    assert.deepEqual(out.map((r) => r.median), [2, 5.5, NaN].map((v, i) => (i === 2 ? out[2].median : v)));
    assert.equal(out.length, 3);
    assert.equal(out[2].n, 0);
    assert.throws(() => C.readBoxes({ ...over, boxes: [{ section: 0, row: 0 }] }, values), /boxes reply/);
});
