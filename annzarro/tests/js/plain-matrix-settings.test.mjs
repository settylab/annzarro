/**
 * The short matplotlib file of a Cell-Gene Plot (utils/plain-matrix-facts.js): every setting the plot can hold is drawn, refused, a matter of
 * looks or of no effect on a figure the file draws. A new setting fails here until somebody has said which.
 *
 * Run:  node --test annzarro/tests/js/plain-matrix-settings.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { quiet, descriptors } from './panel-schema-lib.mjs';

const { MATRIX_SETTINGS, matrixFacts } = await quiet('utils/plain-matrix-facts.js');
const { fieldsOf } = await quiet('panels/plot-utilities/options-schema.js');
const listed = Object.values(MATRIX_SETTINGS).flat();
const held = new Set([...Object.keys((await descriptors())['cell-gene'].keys), ...fieldsOf('cell-gene').map((f) => f.id)]);

test('every setting of a Cell-Gene Plot is in exactly one of the four lists', () => {
    assert.deepEqual([...held].filter((key) => !listed.includes(key)), [], 'say in utils/plain-matrix-facts.js MATRIX_SETTINGS what the file does with these');
    assert.equal(listed.length, new Set(listed).size, 'a setting stands in two lists');
    assert.deepEqual(listed.filter((key) => !held.has(key)), [], 'the lists name a setting that is none');
});

const groups = [{ label: 'a', key: ['c:a'], n: 3, small: true }, { label: 'b', key: ['c:b'], n: 30 }, { label: 'c', key: ['c:c'], n: 30 }];
const strips = [{ title: 'g', levels: ['a', 'b', 'c'], colours: ['#111111', '#222222', '#333333'],
    legend: [{ label: 'b', colour: '#222222' }, { label: 'a', colour: '#111111' }, { label: 'c', colour: '#333333' }] }];
const model = { mode: 'heatmap', groups, smallUnder: 10, rows: [{ kind: 'gene', label: 'g1' }], color: { stat: 'mean' }, annotations: { strips }, legend: {} };
const gd = (more = {}) => ({ data: [], _fullData: [{ type: 'heatmap', colorscale: [[0, '#000000'], [1, '#ffffff']] }], _fullLayout: { xaxis: {} }, ...more });
const size = { width: 700, height: 500, scale: 1 };
const facts = (drawn = {}, plot = gd()) => matrixFacts(plot, { model, ...drawn }, size);

test('a small group is written, with the number under which a group is small', () => {
    assert.equal(facts().smallUnder, 10);
    assert.deepEqual(facts().legendOrder, [1, 0, 2]);
});

test('tick labels switched off are off in the file too', () => {
    assert.deepEqual([facts().geneLabels, facts().groupLabels], [true, true]);
    const bare = facts({}, gd({ _fullLayout: { xaxis: { showticklabels: false } } }));
    assert.deepEqual([bare.geneLabels, bare.groupLabels], [false, false]);
});

test('a shortened legend is refused', () => {
    assert.throws(() => facts({ legendMax: 2 }), /legend is shortened/);
    assert.equal(facts({ legendMax: 3 }).strip, true);
    assert.equal(facts({ legendMax: Infinity }).strip, true);
    const off = matrixFacts(gd(), { model: { ...model, legend: { strips: false } }, legendMax: 2 }, size);       // no legend, so none is shortened
    assert.equal(off.stripLegend, false);
});
