/** What the user changed while the view of an Undo or a Redo loaded, told from what its plots fill in (utils/url-history.js changedOver). */
import test from 'node:test';
import assert from 'node:assert/strict';
import { changedOver } from '../../../static/js/utils/url-history.js';

const X = { type: 'obsm', key: 'X_umap', column: '0' }, Y = { type: 'obsm', key: 'X_umap', column: '1' };
const view = (config, more = {}) => ({ v: 1, constants: {}, layout: { hierarchy: [{ type: 'tile', id: 'cell-plot-A' }], controlState: { 'cell-plot-A': true }, panelConfigs: { 'cell-plot-A': { id: 'cell-plot-A', ...config } } }, ...more });
const HELD = { x: X, y: Y, color: { type: 'obs', key: 'leiden', column: '' }, pointSize: 9, autoPointSize: false };
const MADE = { ...HELD, fontSize: 14, showGrid: true };      // what the panel had as it was made
const changed = (now, held, made = MADE) => changedOver(now, held, () => made);
const WHERE = (value) => ({ subset: { n: null, seed: 0, where: [{ col: 'cell_type', op: 'in', values: [value] }] } });

test('what the page fills in is no change of the user\'s', () => {
    assert.equal(changed(view(HELD), view(HELD)), false);
    assert.equal(changed(view(HELD, { store: { id: 's' }, constants: { focusedCell: 'c0' } }), view(HELD)), false, 'the store, and a cell the page focuses');
    assert.equal(changed(view({ ...HELD, equalAspect: true }), view({ pointSize: 9, autoPointSize: false })), false, 'axes, colour and aspect that the entry does not name');
    const short = view({ pointSize: 9, autoPointSize: false });
    assert.equal(changed(view({ ...HELD, z: null }), view({ x: X, y: Y, color: null, z: null })), false, 'a colour of null, as a link may write it');
    assert.equal(changed(view({ ...HELD, z: X }), view({ x: X, y: Y, z: null })), true, 'but a third axis on a flat plot is the user\'s');
    assert.equal(changed(view({ ...MADE, controlsVisible: true }), short), false, 'the defaults of a plot whose view names few settings');
    assert.equal(changed(view({ ...MADE, autoPointSize: true, pointSize: 4.71 }), view({}), { ...MADE, autoPointSize: true, pointSize: 5.1 }), false, 'a size that follows the plot');
    assert.equal(changed(view(HELD, { subset: null }), view(HELD)), false, 'every cell, where the entry does not say');
    assert.equal(changed(view({ ...MADE, autoPointOpacity: true, pointOpacity: 0.82, hideNaN: false, margins: { l: 80 } }), short, { ...MADE, autoPointOpacity: true, pointOpacity: 1 }), false,
        'an opacity that follows the plot, and what a panel had no value for as it was made');
});

const GENE = { type: 'layer', key: 'X', column: 'GENE001' }, FIXED = { ...GENE, locked: true };
const coloured = (color) => view({ ...HELD, color });
const FILLED_IN = {
    'the switch of a colour that follows the focus': [GENE, { ...GENE, locked: false }],
    'the gene in focus, where the entry names another': [GENE, { ...GENE, column: 'GENE002', locked: false }],
    'the title of a score, and the columns chosen before': [{ type: 'gene-score', key: 'a', column: '' }, { type: 'gene-score', key: 'a', column: '', label: 'A', labelFull: ['A', 'mean'], history: { a: '' } }],
    'a title that is read anew': [{ type: 'gene-score', key: 'a', label: 'A' }, { type: 'gene-score', key: 'a', label: 'B' }],
    'a column written as a number': [{ ...X, column: 0 }, X],
    'a first column, where the entry names none': [{ type: 'obsm', key: 'X_umap' }, X],
    'a first column, where the entry has an empty one': [{ ...X, column: '' }, X],
    'the layer of a score': [{ type: 'gene-score', key: 'a' }, { type: 'gene-score', key: 'a', layer: 'X' }],
    'a scale switched on and off again': [GENE, { ...GENE, log: false }],
};
for (const [name, [held, now]] of Object.entries(FILLED_IN)) test(`${name}: no change of the user's`, () => { assert.equal(changed(coloured(now), coloured(held)), false); });
test('the limits of the colours, where the entry names none: no change of the user\'s, for the page writes them only where they follow', () => {
    assert.equal(changed(view({ ...HELD, colorMin: 0, colorMax: 5 }), view(HELD)), false);
    assert.equal(changed(view({ ...HELD, colorMin: 1, colorMax: 5 }), view({ ...HELD, colorMin: 0, colorMax: 5 })), true, 'but limits it names count');
});
test('the cell that a Gene Plot follows: no change of the user\'s', () => {
    const plot = (column) => ({ v: 1, constants: {}, layout: { hierarchy: [{ type: 'tile', id: 'gene-plot-B' }], controlState: {}, panelConfigs: { 'gene-plot-B': { id: 'gene-plot-B', x: { type: 'layer', key: 'X', column } } } } });
    assert.equal(changed(plot('cell_1'), plot('cell_0'), {}), false);
});

const CHANGES = {
    'another column': [coloured(X), coloured(Y)],
    'a gene that is locked': [coloured(GENE), coloured(FIXED)],
    'another gene, locked': [coloured(GENE), coloured({ ...FIXED, column: 'GENE002' })],
    'another gene of a locked colour': [coloured(FIXED), coloured({ ...FIXED, column: 'GENE002' })],
    'a gene that follows the focus again': [coloured(FIXED), coloured({ ...FIXED, locked: false })],
    'another matrix of a gene that follows the focus': [coloured(GENE), coloured({ ...GENE, key: 'counts' })],
    'another kind than a gene that follows the focus': [coloured(GENE), coloured({ type: 'obs', key: 'leiden', column: '' })],
    'a log scale': [coloured(GENE), coloured({ ...GENE, log: true })],
    'the floor of a log scale': [coloured({ ...GENE, log: true }), coloured({ ...GENE, log: true, logFloor: 2 })],
    'a size': [view(HELD), view({ ...HELD, pointSize: 5.43 })],
    'a colour': [view(HELD), view({ ...HELD, color: { type: 'obs', key: 'cell_type', column: '' } })],
    'a setting the entry does not name': [view(HELD), view({ ...MADE, fontSize: 31 })],
    'the same where the entry names nothing': [view({}), view({ ...MADE, showGrid: false })],
    'a zoom': [view(HELD), view({ ...HELD, viewport2D: { xrange: [0, 1], yrange: [0, 1] } })],
    'a filter': [view(HELD, { subset: null }), view(HELD, WHERE('T'))],
    'another filter': [view(HELD, WHERE('B')), view(HELD, WHERE('T'))],
    'the default style': [view(HELD), view(HELD, { sessionStyles: { 'cell-plot': { fontSize: 20 } } })],
};
for (const [name, [held, now]] of Object.entries(CHANGES)) test(`${name} is a change of the user's`, () => { assert.equal(changed(now, held), true); });

test('a screen without the panels of the entry, and an entry without a view, are none', () => {
    const big = view({ ...HELD, pointSize: 5.43 });
    assert.equal(changed({ ...big, layout: { hierarchy: [], panelConfigs: {} } }, view(HELD)), false);
    assert.equal(changed(big, null), false);
    assert.equal(changed(big, { constants: {} }), false);
});
