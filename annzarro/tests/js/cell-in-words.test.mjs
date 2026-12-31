/**
 * A drawing for an agent that may not read the values of single cells prints no cell's name (static/js/utils/cell-in-words.js).
 *
 * Run:  node --test annzarro/tests/js/cell-in-words.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const from = (path) => import(`../../../static/js/${path}`);
const { leaveOutCellNames } = await from('utils/cell-in-words.js');
const { axisName, colourTitle, colourTitleText } = await from('utils/plot-titles.js');
const { sourceName } = await from('utils/cell-grouping.js');
const { neighborsSet, setText } = await from('utils/set-plot-model.js');
const { missingEntity, unreadableCell } = await from('utils/coverage.js');

const CELL = 'cell_0042';
const ROW = { type: 'obsp', key: 'near', column: CELL };
const LAYER = { type: 'layer', key: 'X', column: CELL };
const GENE = { type: 'layer', key: 'X', column: 'CD8A' };
const said = () => [axisName({ x: ROW }, 'x'), axisName({ x: LAYER }, 'x'), colourTitle(ROW), colourTitleText(LAYER), sourceName(ROW),
    missingEntity('cell', CELL).gaps[0].detail, unreadableCell({ name: CELL, unreadable: true }).gaps[0].detail, setText(neighborsSet('near', CELL), {})];

test('the page itself names the cell', () => {
    for (const text of said()) assert.ok(text.includes(CELL), text);
    assert.equal(axisName({ x: LAYER }, 'x'), `layer.X.${CELL}`);
});

test('where names are left out each text says it in words, and a gene keeps its name', () => {
    leaveOutCellNames((name) => name === 'CD8A');
    try {
        for (const text of said()) assert.ok(!text.includes(CELL) && text.includes('the cell in focus'), text);
        assert.equal(axisName({ x: LAYER }, 'x'), 'layer.X · the cell in focus');
        assert.equal(colourTitle({ ...ROW, locked: true }), 'near · row one cell');
        assert.equal(axisName({ x: GENE }, 'x'), 'layer.X.CD8A');
        assert.equal(sourceName(GENE), 'CD8A');
        assert.equal(missingEntity('gene', 'CD8A').gaps[0].detail, 'the gene "CD8A" is not in this dataset');
        assert.equal(axisName({ x: { type: 'obs', key: 'batch', column: '' } }, 'x'), 'obs.batch');
        assert.equal(axisName({ x: ROW, xaxisTitle: 'My axis' }, 'x'), 'My axis');
    } finally { leaveOutCellNames(null); }
    assert.equal(axisName({ x: LAYER }, 'x'), `layer.X.${CELL}`);
});
