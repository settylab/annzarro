/**
 * The Cell-Gene Plot's legend titles (panels/cell-gene/legend-title.js): what is cut, and where the column's spare room goes.
 * Run:  node --test annzarro/tests/js/cell-gene-legend-title.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { fitTitle, growForTitles } = await import('../../../static/js/panels/cell-gene/legend-title.js');

test('a cut title never ends on the dot that joins a statistic to its layer', () => {
    assert.equal(fitTitle(['Mean · logged_counts'], 8, 1).text, 'Mean…');
    assert.equal(fitTitle(['Fraction of cells (> 0) · raw_counts'], 17, 2).text, 'Fraction of cells<br>(> 0)…');
    assert.equal(fitTitle(['Mean · logged_counts'], 14, 2).text, 'Mean ·<br>logged_counts');
});

test('a slot short of title lines gets them from the room no legend took, a whole line at a time', () => {
    const slots = [0.3, 0.3];
    growForTitles(slots, 0.81, 0.08, [1, 2]);
    assert.deepEqual(slots.map((s) => Math.round(s * 100) / 100), [0.38, 0.38]);
    const full = [0.4, 0.4];
    growForTitles(full, 0.81, 0.08, [1, 1]);
    assert.deepEqual(full, [0.4, 0.4]);
});
