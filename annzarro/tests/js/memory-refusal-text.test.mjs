/**
 * The sentence beside a refused control (static/js/utils/memory-guard-ui.js
 * refusalText): the guard's reason, then the ways out. A browser that cannot allocate
 * is not helped by closing other plots, so that advice goes.
 *
 * Run:  node --test annzarro/tests/js/memory-refusal-text.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.document = { addEventListener() {}, getElementById: () => null, createElement: () => ({}), querySelectorAll: () => [] };
globalThis.fetch = async () => ({ ok: false, statusText: 'test' });

const { refusalText, refusalPanel } = await import('../../../static/js/utils/memory-guard-ui.js');
const ADVICE = 'Close a plot, or show fewer cells (a smaller subset).';

test('memory: the reason and both ways out', () => {
    assert.equal(refusalText({ binding: 'total', why: 'needs ~16 GB of browser memory; 12 GB free (of 12 GB, estimated)' }, ADVICE),
        'Needs ~16 GB of browser memory; 12 GB free (of 12 GB, estimated). Close a plot, or show fewer cells (a smaller subset).');
});

test('the browser cannot allocate: only a smaller step helps', () => {
    assert.equal(refusalText({ binding: 'alloc', why: 'this browser cannot allocate the ~6.0 GB the export needs' }, ADVICE),
        'This browser cannot allocate the ~6.0 GB the export needs. Show fewer cells (a smaller subset).');
});

const near = { hopeless: false, doomed: false, why: 'needs ~7 MB; 4 MB free with 3 plots open (of 4.0 GB, estimated)' };
const hopeless = { hopeless: true, doomed: true, emptyName: 'heap', emptyNeedBytes: 34e9, emptyLimitBytes: 4.0e9 };
const actionNames = (panel) => panel.actions.map(([a]) => a);

test('a refusal closing panels can fix keeps the ways out it had', () => {
    const t = refusalPanel({ result: near, kind: 'cell-table', n: 1000, checkAt: m => ({ fits: m <= 500 }), anyway: 'Load anyway' });
    assert.equal(t.headline, 'Not loaded: not enough browser memory');
    assert.deepEqual(actionNames(t), ['subset-half', 'subset', 'close-others', 'draw-anyway']);
    const g = refusalPanel({ result: near, kind: 'gene-plot', n: 1000, checkAt: () => ({ fits: false }), anyway: 'Draw anyway' });
    assert.equal(g.headline, 'Not drawn: not enough browser memory');
    assert.deepEqual(actionNames(g), ['close-others', 'draw-anyway']);
});

test('half the cells are offered only where half of them fit; else the number that does, or neither', () => {
    const offered = (most, n = 1001) => refusalPanel({ result: near, kind: 'cell-plot', n, checkAt: m => ({ fits: m <= most }), anyway: 'Draw anyway' }).actions;
    assert.deepEqual(offered(501)[0], ['subset-half', 'Half the cells']);      // the half of 1,001 is 501, as the button asks for it
    assert.deepEqual(offered(500)[0], ['subset-n:500', 'Show 500 cells']);
    assert.deepEqual(offered(120)[0], ['subset-n:120', 'Show 120 cells']);
    assert.deepEqual(offered(0).map(([a]) => a), ['subset', 'close-others', 'draw-anyway']);
    // a table offers at most its cap, a 3D plot at most its ceiling, whatever the memory holds: the half too
    const table = (cap) => refusalPanel({ result: near, kind: 'cell-table', n: 1001, checkAt: () => ({ fits: true }), anyway: 'Load anyway', cap }).actions[0];
    assert.deepEqual(table(501), ['subset-half', 'Half the cells']);
    assert.deepEqual(table(300), ['subset-n:300', 'Show 300 cells']);
});

test('an empty page cannot hold a Cell Table: say so, offer the subset that fits, no close-others', () => {
    const fits = m => ({ fits: m <= 12_345_678 });
    const t = refusalPanel({ result: hopeless, kind: 'cell-table', n: 95_624_334, checkAt: fits, anyway: 'Load anyway' });
    assert.equal(t.headline, 'Too many rows for this browser');
    assert.equal(t.why, '95.6M rows need ~34 GB; this browser gives a page at most 4.0 GB of JS memory.');
    // half of 95.6M would not fit, and neither would the margin-free estimate: no "Half the cells", no "Load anyway"
    assert.deepEqual(actionNames(t), ['subset-n:12300000', 'subset']);
    assert.equal(t.actions[0][1], 'Show 12,300,000 cells');
    assert.ok(12_300_000 <= 12_345_678);
    assert.equal(t.risk, null);
    // an estimate that fits without the margin leaves "Load anyway", with its risk
    const edge = refusalPanel({ result: { ...hopeless, doomed: false }, kind: 'cell-table', n: 95_624_334, checkAt: fits, anyway: 'Load anyway' });
    assert.deepEqual(actionNames(edge), ['subset-n:12300000', 'subset', 'draw-anyway']);
    assert.match(edge.risk, /^Load anyway may run the tab out of memory/);
});

test('nothing fits at all: only Subset remains for cells; genes say there is no subset', () => {
    const none = () => ({ fits: false });
    const t = refusalPanel({ result: hopeless, kind: 'cell-plot', n: 95_624_334, checkAt: none, anyway: 'Draw anyway' });
    assert.equal(t.headline, 'Too many points for this browser');
    assert.deepEqual(actionNames(t), ['subset']);
    const g = refusalPanel({ result: hopeless, kind: 'gene-table', n: 60_000_000, checkAt: none, anyway: 'Load anyway' });
    assert.deepEqual(actionNames(g), []);
    assert.match(g.why, /^60M rows need ~34 GB;.* Genes cannot be subset/);
});

test('a table caps "Show N cells" below the memory fit; a plot keeps the memory fit', () => {
    const fits = m => ({ fits: m <= 9_080_000 });
    const t = refusalPanel({ result: hopeless, kind: 'cell-table', n: 95_624_334, checkAt: fits, anyway: 'Load anyway', cap: 1_000_000 });
    assert.equal(t.actions[0][1], 'Show 1,000,000 cells');
    assert.equal(t.actions[0][0], 'subset-n:1000000');
    // the cap above the fit changes nothing
    const above = refusalPanel({ result: hopeless, kind: 'cell-table', n: 95_624_334, checkAt: fits, anyway: 'Load anyway', cap: 50_000_000 });
    assert.equal(above.actions[0][1], 'Show 9,080,000 cells');
    const p = refusalPanel({ result: hopeless, kind: 'cell-plot', n: 95_624_334, checkAt: fits, anyway: 'Draw anyway' });
    assert.equal(p.actions[0][1], 'Show 9,080,000 cells');
});

test('tryAnyway: a doomed Cell Plot gets Try anyway last and no risk; tables, Gene Plots and a plot that is not doomed are unchanged', () => {
    const fits = m => ({ fits: m <= 12_345_678 });
    const withTry = refusalPanel({ result: hopeless, kind: 'cell-plot', n: 95_624_334, checkAt: fits, anyway: 'Draw anyway', tryAnyway: true });
    assert.deepEqual(actionNames(withTry), ['subset-n:12300000', 'subset', 'try-anyway']);
    assert.equal(withTry.actions.at(-1)[1], 'Try anyway');
    assert.equal(withTry.risk, null, 'the risk is in the question');
    // without the flag the function returns what it returned
    assert.deepEqual(actionNames(refusalPanel({ result: hopeless, kind: 'cell-plot', n: 95_624_334, checkAt: fits, anyway: 'Draw anyway' })), ['subset-n:12300000', 'subset']);
    // not doomed: Draw anyway is there, and no Try anyway (the estimate without margin fits)
    const edge = refusalPanel({ result: { ...hopeless, doomed: false }, kind: 'cell-plot', n: 95_624_334, checkAt: fits, anyway: 'Draw anyway', tryAnyway: true });
    assert.deepEqual(actionNames(edge), ['subset-n:12300000', 'subset', 'draw-anyway']);
    // a table, a Gene Plot: heap-bound, hard
    for (const kind of ['cell-table', 'gene-table', 'gene-plot']) {
        const p = refusalPanel({ result: hopeless, kind, n: 60_000_000, checkAt: fits, anyway: 'Load anyway', tryAnyway: true });
        assert.ok(!actionNames(p).includes('try-anyway'), kind);
    }
    // the allocation probe said no (of the modelled peak): a Cell Plot can be tried, and the draw then probes only the buffers it really fills
    const alloc = refusalPanel({ result: { ...hopeless, binding: 'alloc' }, kind: 'cell-plot', n: 95_624_334, checkAt: fits, anyway: 'Draw anyway', tryAnyway: true });
    assert.equal(actionNames(alloc).at(-1), 'try-anyway');
    // a table is heap-bound whatever the probe says
    const table = refusalPanel({ result: { ...hopeless, binding: 'alloc' }, kind: 'cell-table', n: 95_624_334, checkAt: fits, anyway: 'Load anyway', tryAnyway: true });
    assert.ok(!actionNames(table).includes('try-anyway'));
});
