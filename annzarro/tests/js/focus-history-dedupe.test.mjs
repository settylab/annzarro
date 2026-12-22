/**
 * The gene and cell histories (the arrows beside the focus fields) never take an entry equal to the one they stand on.
 * A focus cleared and set again to the same value (a dataset reopened, a view applied) used to push a duplicate, which
 * turned Back on and made it "go" to the very same gene or cell: no visible change.
 *
 * Run:  node --test annzarro/tests/js/focus-history-dedupe.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });
const events = [];
globalThis.document = { addEventListener() {}, dispatchEvent: (e) => { events.push(e); return true; } };
globalThis.CustomEvent = class { constructor(type, init) { this.type = type; this.detail = init.detail; } };
const { DataManager: D } = await import('../../../static/js/data-manager.js');
D.rememberCell = () => {};

const last = (type) => [...events].reverse().find((e) => e.type === type).detail;

for (const [kind, set, change, back] of [
    ['gene', (v, h) => D.setFocusedGene(v, h), 'focusedGeneChanged', () => D.navigateGeneHistoryBack()],
    ['cell', (v, h) => D.setFocusedCell(v, h), 'focusedCellChanged', () => D.navigateCellHistoryBack()],
]) {
    test(`${kind}: the first focus leaves Back off`, () => {
        set('A');
        assert.equal(last(change).canGoBack, false);
    });
    test(`${kind}: the same value again, even after the focus was cleared, adds no entry`, () => {
        set(null, true);
        set('A');
        assert.equal(last(change).canGoBack, false);
        set('A');
        assert.equal(last(change).canGoBack, false);
    });
    test(`${kind}: a different value turns Back on and Back returns to the earlier one`, () => {
        set('B');
        assert.equal(last(change).canGoBack, true);
        back();
        assert.equal(last(change)[kind], 'A');
        assert.equal(last(change).canGoBack, false);
    });
}
