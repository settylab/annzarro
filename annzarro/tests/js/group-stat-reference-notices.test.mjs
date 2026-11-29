/**
 * What a z-score mean of a group says of the reference it is taken against (G1d): the question before the one pass over a
 * layer, the same question when a changed layer is to be summed again, the progress of that pass (and of waiting for another
 * request's), the line when the store is being written, and the line after a partial write. The words are
 * `VOCABULARY.reference`; the notices are the group-stat provider's, through the table's `describe` (the plot's, minus the
 * button that only a plot has).
 *
 * Run:  node --test annzarro/tests/js/group-stat-reference-notices.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

await import('../../../static/js/utils/group-stat-source.js');
const R = await import('../../../static/js/utils/source-registry.js');
const HB = await import('../../../static/js/utils/host-binding.js');
const { createGenesApi } = await import('../../../static/js/utils/cell-groups-client.js');
const { VOCABULARY } = await import('../../../static/js/utils/vocabulary.js');

const describe = (snap, ctx = { sharers: 1 }) => R.getSource('group-stat').table.describe({ title: 'Cell types', layer: 'X', ...snap }, ctx);
const labels = (n) => n.actions.map(([, label]) => label);

test('the first use asks first, in words: one pass over the layer, kept afterwards', () => {
    const n = describe({ state: 'awaiting', estimate: { seconds: 360, reference: { state: 'build', blocks: 5008, stale: 5008, entries: 10_500_473_009, seconds: 350 } } });
    assert.equal(n.state, 'awaiting');
    assert.equal(n.headline, "Z-score mean needs each gene's mean and SD over all cells: one pass over 'X' (about 6 minutes), kept afterwards.");
    assert.deepEqual(labels(n), ['Compute'], 'a table has no other grouping to choose');
    assert.equal(n.tick, undefined, 'the ask-first tick is the host binding\'s (withTry), not the wording\'s');
});

test('a layer changed on disk asks first too, and says how much of it', () => {
    const n = describe({ state: 'awaiting', layer: 'logged', estimate: { seconds: 8, reference: { state: 'update', blocks: 44, stale: 1, entries: 114 * 2_097_152, seconds: 8 } } });
    assert.equal(n.headline, "'logged' changed on disk (1 of 44 parts). The reference is updated first (about 8 seconds).");
});

test('a request with no reference to make is asked in the plain words', () => {
    const plain = describe({ state: 'awaiting', estimate: { seconds: 120 } });
    assert.match(plain.headline, /^'Cell types' will take about 2 minutes\./);
    const current = describe({ state: 'awaiting', estimate: { seconds: 120, reference: { state: 'valid', blocks: 9, stale: 0, entries: 0, seconds: 0 } } });
    assert.match(current.headline, /^'Cell types' will take about 2 minutes\./, 'a current file is no reference pass');
});

test('while this request sums the layer: where it is; while another request does: that this one is drawn when it ends', () => {
    const running = describe({ state: 'computing', progress: { stage: 'reference', done: 370, total: 1000, entries_done: 370, entries_total: 1000, running_s: 2, queue: { ahead: 0, sharing: 0 } } });
    assert.equal(running.state, 'computing');
    assert.equal(running.headline, "Reading each gene's mean and SD over all cells of 'X': 37%.");
    const waiting = describe({ state: 'computing', progress: { stage: 'reference', waiting: true, done: 500, total: 1000, queue: { ahead: 0, sharing: 0 } } });
    assert.equal(waiting.headline, "Another request is reading each gene's mean and SD over all cells of 'X' (50%). This one is drawn when it ends.");
    const genes = describe({ state: 'computing', progress: { stage: 'genes', done: 5, total: 12, queue: { ahead: 0, sharing: 0 } } });
    assert.match(genes.headline, /^Computing 'Cell types'/, 'after the reference, the group\'s own read says what it always says');
    const queued = describe({ state: 'computing', progress: { stage: 'reference', done: 0, total: 1000, queue: { ahead: 2, sharing: 0 } } });
    assert.equal(queued.state, 'queued', 'waiting for the server\'s lane comes first');
});

test('a store being written is said once, with a Retry, and is no failure', () => {
    const n = describe({ state: 'failed', reason: 'store_changing', message: 'm' });
    assert.equal(n.state, 'changing');
    assert.equal(n.severity, 'notice');
    assert.equal(n.headline, 'The store is being written. Z-score mean is drawn when it settles.');
    assert.deepEqual(labels(n), ['Retry']);
    assert.equal(n.blocksAxis, true, 'the z-score is not drawn; the other statistics still are');
    const other = describe({ state: 'failed', reason: 'read_busy', message: 'm' });
    assert.equal(other.state, 'failed', 'any other reason keeps its own sentence');
});

test('after a partial write: the strip says the reference was updated, and the plot is not covered', () => {
    const n = describe({ state: 'ready', header: { reference: { state: 'updated', changed: 1, blocks: 5008, signature: 's' } } });
    assert.equal(n.state, 'refreshed');
    assert.equal(n.headline, "'X' changed on disk (1 of 5,008 parts). Reference updated.");
    assert.equal(n.blocksAxis, false);
    assert.equal(n.tagOnly, true);
    for (const state of ['kept', 'built']) {
        assert.equal(describe({ state: 'ready', header: { reference: { state, changed: 0, blocks: 9 } } }), null, `a reply that ${state} the reference has nothing to say`);
    }
    assert.equal(describe({ state: 'ready', header: { n_var: 3 } }), null);
});

test('the painter shows a tag-only notice in the strip without an overlay over the plot', () => {
    const painted = [];
    const p = HB.createPainter({ paint: (host, notice, opts) => painted.push({ notice, overlay: opts.overlay }), strip: () => {} });
    const host = { isConnected: true, id: 'plot-container-a' };
    const notice = describe({ state: 'ready', header: { reference: { state: 'updated', changed: 2, blocks: 9 } } });
    p.register({ id: 'x', entries: () => [{ role: 'color', snap: { key: 'k' }, notice }] });
    p.paint(host);
    assert.equal(painted.at(-1).notice.state, 'refreshed');
    assert.equal(painted.at(-1).overlay, false);
});

test('the genes api turns a reply that made no z-score into an error the store states as a failure with its reason', async () => {
    const groupsApi = {
        estimate: async () => ({ estimate: {} }),
        compute: async () => ({ header: { n_var: 4, reference: { status: 'store_changing', retry_after_s: 5, message: 'm' } }, values: { moments: new Float64Array(4) } })
    };
    await assert.rejects(createGenesApi(groupsApi).compute({}), (e) => e.status === 503 && e.reason === 'store_changing' && e.retry_after_s === 5);
    const ok = await createGenesApi({ ...groupsApi, compute: async () => ({ header: { n_var: 4, reference: { state: 'kept', signature: 's' } }, values: { moments: new Float64Array(4) } }) }).compute({});
    assert.equal(ok.header.reference.state, 'kept', 'a reply with its reference keeps it with its moments');
});

test('the words say the same as the store reports', () => {
    assert.equal(VOCABULARY.reasons.store_changing.retry, true);
    assert.equal(VOCABULARY.reasons.store_changing.text, VOCABULARY.reference.changing);
});
