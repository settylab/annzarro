/**
 * WebGL contexts in the memory guard's ledger. A redraw releases the old plot's context before it makes the new one,
 * so a panel that is committed and also redrawing holds max(old, new) contexts, never both (a dataset switch redraws
 * every panel at once). Memory fields still sum old + peak.
 *
 * Run:  node --test annzarro/tests/js/memory-guard-contexts.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { Ledger, CONTEXTS_PER_PLOT } = await import('../../../static/js/utils/memory-guard.js');

test('a panel redrawing in place counts its contexts once, its memory twice', () => {
    const L = new Ledger();
    const p = { kind: 'cell-plot', n: 50000, colour: 'none' };
    for (let i = 0; i < 6; i++) L.commit(`cell-plot-${i}`, p);
    const base = L.totals();
    assert.equal(base.contexts, 6 * CONTEXTS_PER_PLOT);
    for (let i = 0; i < 4; i++) L.reserve(`cell-plot-${i}`, p);   // a dataset switch: four are mid-redraw
    const t = L.totals();
    assert.equal(t.contexts, 6 * CONTEXTS_PER_PLOT, 'old and new contexts are never held together');
    assert.ok(t.heap + t.off + t.gpu > base.heap + base.off + base.gpu, 'memory still counts the old plot beside the new peak');
    // a seventh plot needing 2 contexts fits under 16
    assert.ok(t.contexts + CONTEXTS_PER_PLOT <= 16);
    // a first draw (nothing committed) counts its contexts
    L.reserve('cell-plot-9', p);
    assert.equal(L.totals().contexts, 7 * CONTEXTS_PER_PLOT);
});
