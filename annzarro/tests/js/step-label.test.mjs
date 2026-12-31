// The name of the step between two views (utils/step-label.js): one case per rule, in the order the rules are tried.
import "../../../static/js/panels/registrations.js";
import test from 'node:test';
import assert from 'node:assert/strict';
import { describeStep } from '../../../static/js/utils/step-label.js';

const tile = (id) => ({ type: 'tile', id });
const split = (a, b, direction = 'horizontal') => ({ type: 'split', direction, panes: [{ percentage: 50 }, { percentage: 50 }], children: [a, b] });
/** A view with `tiles` (id or [id, title]) in `hierarchy` (default: one row each), as captureView returns it. */
function view(tiles, { hierarchy, configs = {}, controlState = {}, ...rest } = {}) {
    const list = tiles.map(t => (Array.isArray(t) ? t : [t, t]));
    const panelConfigs = {};
    for (const [id, title] of list) panelConfigs[id] = { id, title, ...configs[id] };
    return { v: 1, constants: {}, layout: { hierarchy: hierarchy || list.map(([id]) => tile(id)), controlState, panelConfigs }, ...rest };
}
const same = { pathBefore: 'a.zarr', pathAfter: 'a.zarr' };

test('no view before: a plain change', () => {
    assert.equal(describeStep(null, view(['p']), same), 'change the view');
});

test('another dataset wins over everything else', () => {
    const closed = view([]);
    assert.equal(describeStep(view([['p', 'P']]), closed, { pathBefore: 'a.zarr', pathAfter: 'b.zarr' }), 'open b.zarr');
});

test('other cells', () => {
    assert.equal(describeStep(view(['p'], { subset: { n: 100 } }), view(['p'], { subset: { n: 50 } }), same), 'change the cells shown');
    assert.equal(describeStep(view(['p']), view(['p'], { subset: null }), same), 'change the cells shown');
});

test('panels closed and opened', () => {
    const two = view([['a', 'Cell Plot 1'], ['b', 'Cell Plot 2']]);
    assert.equal(describeStep(two, view([['a', 'Cell Plot 1']]), same), 'close Cell Plot 2');
    assert.equal(describeStep(two, view([]), same), 'close all panels');
    assert.equal(describeStep(view([['a', 'A'], ['b', 'B'], ['c', 'C']]), view([['a', 'A']]), same), 'close 2 panels');
    assert.equal(describeStep(view([['a', 'A']]), two, same), 'open Cell Plot 2');
    assert.equal(describeStep(view([['a', 'A']]), view([['a', 'A'], ['b', 'B'], ['c', 'C']]), same), 'open 2 panels');
});

test('a dataset change with a closed panel is the dataset', () => {
    assert.equal(describeStep(view(['a', 'b']), view(['a']), { pathBefore: 'a.zarr', pathAfter: 'b.zarr' }), 'open b.zarr');
});

test('a panel moved, and an arrangement changed otherwise', () => {
    const rows = view([['a', 'A'], ['b', 'B'], ['c', 'C']]);
    const moved = view([['a', 'A'], ['b', 'B'], ['c', 'C']], { hierarchy: [tile('a'), split(tile('b'), tile('c'))] });
    assert.equal(describeStep(rows, view([['b', 'B'], ['c', 'C'], ['a', 'A']], { hierarchy: [tile('b'), tile('c'), tile('a')] }), same), 'move A');
    assert.equal(describeStep(rows, view([['a', 'A'], ['c', 'C'], ['b', 'B']], { hierarchy: [tile('a'), tile('c'), tile('b')] }), same), 'rearrange panels',
        'a swap of two neighbours moves either: no one panel is named');
    assert.equal(describeStep(rows, moved, same), 'rearrange panels');
});

test('only sizes differ', () => {
    const a = view([['a', 'A'], ['b', 'B']], { hierarchy: [split(tile('a'), tile('b'))] });
    const b = view([['a', 'A'], ['b', 'B']], { hierarchy: [{ ...split(tile('a'), tile('b')), panes: [{ percentage: 30 }, { percentage: 70 }] }] });
    assert.equal(describeStep(a, b, same), 'resize panels');
});

test('one panel setting, named when exactly one noun differs', () => {
    const before = view([['p', 'Cell Plot 1']], { configs: { p: { pointSize: 3, autoPointSize: false } } });
    const size = view([['p', 'Cell Plot 1']], { configs: { p: { pointSize: 5, autoPointSize: false } } });
    assert.equal(describeStep(before, size, same), 'change Cell Plot 1: point size');
    const both = view([['p', 'Cell Plot 1']], { configs: { p: { pointSize: 5, autoPointSize: true } } });
    assert.equal(describeStep(before, both, same), 'change Cell Plot 1: point size', 'two keys of one noun are one change');
    const several = view([['p', 'Cell Plot 1']], { configs: { p: { pointSize: 5, autoPointSize: false, x: { type: 'obs', key: 'n' } } } });
    assert.equal(describeStep(before, several, same), 'change Cell Plot 1');
    const unknown = view([['p', 'Cell Plot 1']], { configs: { p: { pointSize: 3, autoPointSize: false, mystery: 1 } } });
    assert.equal(describeStep(before, unknown, same), 'change Cell Plot 1');
});

test('an axis memory and a zoom are no setting', () => {
    const before = view([['p', 'P']], { configs: { p: { x: { key: 'a', history: [] } } } });
    const memory = view([['p', 'P']], { configs: { p: { x: { key: 'a', history: ['b'] } } } });
    assert.equal(describeStep(before, memory, same), 'change the view');
});

test('several panels changed', () => {
    const before = view([['a', 'A'], ['b', 'B']], { configs: { a: { title: 'A', hideNan: false }, b: { title: 'B', hideNan: false } } });
    const after = view([['a', 'A'], ['b', 'B']], { configs: { a: { title: 'A', hideNan: true }, b: { title: 'B', hideNan: true } } });
    assert.equal(describeStep(before, after, same), 'change 2 panels');
});

test('only a zoom', () => {
    const before = view([['p', 'Cell Plot 1']], { configs: { p: {} } });
    const after = view([['p', 'Cell Plot 1']], { configs: { p: { viewport2D: { xrange: [0, 1], yrange: [0, 1] } } } });
    assert.equal(describeStep(before, after, same), 'zoom Cell Plot 1');
});

test('only a control bar', () => {
    const before = view([['p', 'Cell Plot 1']], { controlState: { p: true } });
    assert.equal(describeStep(before, view([['p', 'Cell Plot 1']], { controlState: { p: false } }), same), 'hide controls of Cell Plot 1');
    assert.equal(describeStep(view([['p', 'Cell Plot 1']], { controlState: { p: false } }), before, same), 'show controls of Cell Plot 1');
});

test('the focus, the species, the plot style', () => {
    const base = view(['p']);
    const withConstants = (constants, extra = {}) => ({ ...view(['p']), constants, ...extra });
    assert.equal(describeStep(base, withConstants({ focusedGene: 'Cd4' }), same), 'focus gene Cd4');
    assert.equal(describeStep(withConstants({ focusedGene: 'Cd4' }), base, same), 'clear the focused gene');
    assert.equal(describeStep(base, withConstants({ focusedCell: 'c7' }), same), 'focus cell c7');
    assert.equal(describeStep(withConstants({ focusedCell: 'c7' }), base, same), 'clear the focused cell');
    assert.equal(describeStep(base, withConstants({ taxonomyId: 10090 }), same), 'change the species');
    assert.equal(describeStep(base, withConstants({}, { sessionStyles: { pointSize: 4 } }), same), 'change the plot style');
});

test('nothing recognised', () => {
    assert.equal(describeStep(view(['p']), view(['p']), same), 'change the view');
});

test('a long title is cut with an ellipsis, and markup stays text', () => {
    const title = '<img src=x onerror=alert(1)> and then some very long words';
    const label = describeStep(view([['a', title], ['b', 'B']]), view([['b', 'B']]), same);
    assert.ok(label.startsWith('close <img src=x'), label);
    assert.ok(label.endsWith('…'), label);
    assert.ok(label.length <= 60, label);
});

test('a long dataset name keeps the label within 60 characters', () => {
    const label = describeStep(view(['p']), view(['p']), { pathBefore: 'a.zarr', pathAfter: 'x'.repeat(100) + '.zarr' });
    assert.ok(label.startsWith('open xxx') && label.length <= 60, label);
});
