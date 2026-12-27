/**
 * The short matplotlib file of a Cell Count Plot (utils/plain-count-facts.js): every setting the plot can hold is drawn, refused, a matter of
 * looks or of no effect on a figure the file draws. A new setting fails here until somebody has said which.
 *
 * Run:  node --test annzarro/tests/js/plain-count-settings.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { quiet, descriptors } from './panel-schema-lib.mjs';

const { COUNT_SETTINGS, countFacts } = await quiet('utils/plain-count-facts.js');
const { fieldsOf } = await quiet('panels/plot-utilities/options-schema.js');
const listed = Object.values(COUNT_SETTINGS).flat();
const held = new Set([...Object.keys((await descriptors())['cell-count'].keys), ...fieldsOf('cell-count').map((f) => f.id)]);

test('every setting of a Cell Count Plot is in exactly one of the four lists', () => {
    assert.deepEqual([...held].filter((key) => !listed.includes(key)), [], 'say in utils/plain-count-facts.js COUNT_SETTINGS what the file does with these');
    assert.equal(listed.length, new Set(listed).size, 'a setting stands in two lists');
    assert.deepEqual(listed.filter((key) => !held.has(key)), [], 'the lists name a setting that is none');
});

const table = { axes: [{ input: 'x', levels: ['c:a', 'c:b'] }, { input: 'split', levels: ['c:u', 'c:v', 'c:w'] }], dims: [2, 3], shape: [2, 3],
    counts: [1, 2, 3, 4, 5, 6] };
const bar = (color, more = {}) => ({ type: 'bar', marker: { color }, visible: true, ...more });
const gd = (traces = [bar('#111111'), bar('#222222'), bar('#333333')], layout = {}) => ({ data: traces, _fullData: traces,
    layout, _fullLayout: { xaxis: {}, yaxis: {}, showlegend: true, legend: {} } });
const size = { width: 700, height: 500, scale: 1 };
const facts = (plot = gd(), config = {}) => countFacts(plot, { config: { mode: 'bar', ...config }, table, labels: [new Map(), new Map()], options: {} }, size);

test('the plot title is carried, and tick labels switched off are off', () => {
    assert.equal(facts().title, '');
    assert.equal(facts(gd(undefined, { title: { text: 'Cells &amp; donors' } })).title, 'Cells & donors');
    assert.equal(facts().bare, false);
    const off = gd();
    off._fullLayout.xaxis.showticklabels = false;
    assert.equal(facts(off).bare, true);
});

test('a group switched off in the legend is refused', () => {
    assert.throws(() => facts(gd([bar('#111111'), bar('#222222', { visible: 'legendonly' }), bar('#333333')])), /switched off in its legend/);
});

test('a shortened legend is refused', () => {
    assert.throws(() => facts(gd(), { look: { legendMax: 2 } }), /legend is shortened/);
    assert.equal(facts(gd(), { look: { legendMax: 3 } }).split.length, 3);
    assert.equal(facts(gd(), { look: { legendMax: 'all' } }).split.length, 3);
});
