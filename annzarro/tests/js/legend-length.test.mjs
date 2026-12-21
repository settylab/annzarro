/**
 * Legend length, the one option for every plot (0.9.6; design-legend-length.md step 1): the pure core that shortens a list of
 * legend entries, reads the stored cap ("all" or a number) and words the hover of the "+ N more" line.
 *
 * Run:  node --test annzarro/tests/js/legend-length.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { readLegendMax, shorten, moreHover, moreLine, HOVER_NAMES } = await import('../../../static/js/utils/legend-length.js');
const { resolveStyle, readField, writeField, fieldOf } = await import('../../../static/js/panels/plot-utilities/options-schema.js');
await import('../../../static/js/panels/plot-utilities/aesthetics-kinds.js');

const names = (n) => Array.from({ length: n }, (_, i) => `L${i}`);

test('shorten: the first n in order, and what is left', () => {
    const list = names(10);
    assert.deepEqual(shorten(list, 4), { shown: ['L0', 'L1', 'L2', 'L3'], hidden: list.slice(4) });
    assert.deepEqual(shorten(list, 10), { shown: list, hidden: [] }, 'n = count: no "+ 0 more"');
    assert.deepEqual(shorten(list, 11), { shown: list, hidden: [] });
    assert.deepEqual(shorten(list, 1), { shown: ['L0'], hidden: list.slice(1) });
    assert.deepEqual(shorten(list, Infinity), { shown: list, hidden: [] }, 'all');
    assert.deepEqual(shorten(list, 0).shown, ['L0'], 'a cap under 1 is 1');
});

test('readLegendMax: a number, "all", or the default', () => {
    assert.equal(readLegendMax(7, 25), 7);
    assert.equal(readLegendMax('all', 25), Infinity);
    assert.equal(readLegendMax(undefined, 25), 25);
    assert.equal(readLegendMax(null, 20), 20);
    assert.equal(readLegendMax('lots', 20), 20, 'a bad string reads as the default');
    assert.equal(readLegendMax(undefined, 'all'), Infinity);
    assert.equal(readLegendMax(0, 25), 25, 'a number under 1 is not a cap');
    assert.equal(readLegendMax(3.6, 25), 4);
});

test('moreLine and moreHover: the hidden names, at most 30, then the rest and the way out', () => {
    assert.equal(moreLine(12), '+ 12 more');
    assert.equal(moreLine(1200), '+ 1,200 more');
    const few = moreHover(names(3));
    assert.deepEqual(few.split('\n'), ['L0', 'L1', 'L2', 'Plot options › Legend lists all.']);
    assert.equal(HOVER_NAMES, 30);
    const at30 = moreHover(names(30)).split('\n');
    assert.equal(at30.length, 31, '30 names and the way out, no "and more" line');
    assert.ok(!at30.some((l) => /^and \d+ more/.test(l)));
    const at31 = moreHover(names(31)).split('\n');
    assert.equal(at31.length, 32);
    assert.equal(at31[30], 'and 1 more');
    assert.equal(at31[31], 'Plot options › Legend lists all.');
    assert.equal(moreHover(names(44)).split('\n')[30], 'and 14 more');
    assert.ok(moreHover(names(2), { noRoom: true }).includes('No room for the rest: enlarge the plot, or give the legend more Space.'));
    assert.ok(moreHover(['a<b>'], { join: '<br>', escape: (s) => s.replace(/</g, '&lt;') }).startsWith('a&lt;b>' + '<br>'), 'the joiner and the escape are the caller\'s');
});

test('the schema: "all" is a value of Entries, at most; the defaults per kind', () => {
    const field = fieldOf('cell-count', 'legendMax');
    assert.equal(field.allTick, true);
    assert.equal(resolveStyle({ look: { legendMax: 'all' } }, 'cell-count').legendMax, 'all');
    assert.equal(resolveStyle({ look: { legendMax: 'all' } }, 'cell-gene').legendMax, 'all');
    assert.equal(resolveStyle({ look: { legendMax: 'lots' } }, 'cell-count').legendMax, 25, 'a bad string reads as the default');
    assert.equal(resolveStyle({}, 'cell-count').legendMax, 25);
    assert.equal(resolveStyle({}, 'cell-gene').legendMax, 20);
    assert.equal(resolveStyle({}, 'cell-plot').legendMax, 'all');
    assert.equal(resolveStyle({}, 'gene-plot').legendMax, 'all');
    assert.equal(resolveStyle({ legendMax: 10 }, 'cell-plot').legendMax, 10);
    assert.equal(resolveStyle({ legendMax: 9999 }, 'cell-plot').legendMax, 500);
});

test('the schema: a value at the default is stored as absent, "all" on a numbered default is stored', () => {
    const count = fieldOf('cell-count', 'legendMax');
    assert.deepEqual(writeField({}, count, 'all', 'cell-count'), { look: { legendMax: 'all' } });
    assert.deepEqual(writeField({ look: { legendMax: 'all' } }, count, 25, 'cell-count'), {});
    const cell = fieldOf('cell-plot', 'legendMax');
    assert.deepEqual(writeField({ legendMax: 10 }, cell, 'all', 'cell-plot'), {}, 'all is the Cell Plot default: absent');
    assert.deepEqual(writeField({}, cell, 10, 'cell-plot'), { legendMax: 10 });
    assert.equal(readField({ legendMax: 'x' }, cell, 'cell-plot'), 'all');
});
