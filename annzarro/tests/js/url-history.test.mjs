// Back and Forward as an undo of the view: when a settled change starts a
// history entry, and what a step changes on screen (utils/url-history.js).
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHistoryPolicy, diffViews, layoutStep, viewOf, viewDiffers, viewsMatch, unrecordedChange, openingEntry, holdsView, stableStringify, comparable, MERGE_MS } from '../../../static/js/utils/url-history.js';

const run = (policy, steps) => steps.map(([now, path, capped]) => {
    const how = policy.decide({ now, path });
    policy.written({ now, path, capped });
    return how;
});

test('the first view of a tab replaces: Back from it leaves the app', () => {
    assert.deepEqual(run(createHistoryPolicy(), [[0, 'a.zarr']]), ['replace']);
});

test('an address that already holds the first view is the entry to start from', () => {
    const p = createHistoryPolicy();
    p.baseline({ path: 'a' });
    assert.equal(p.decide({ now: 50000, path: 'a' }), 'push');
    const welcome = createHistoryPolicy();
    welcome.baseline({ path: '' });
    assert.equal(welcome.decide({ now: 50000, path: 'a' }), 'replace');
});

test('the first dataset opened from the welcome screen replaces', () => {
    assert.deepEqual(run(createHistoryPolicy(), [[0, ''], [5000, 'a.zarr'], [10000, 'a.zarr']]),
        ['replace', 'replace', 'push']);
});

test('the first write, which only puts the opening view in the address, merges with nothing', () => {
    assert.deepEqual(run(createHistoryPolicy(), [[0, 'a'], [100, 'a']]), ['replace', 'push']);
});

test('changes of one action (closer than the merge window) share an entry', () => {
    assert.deepEqual(run(createHistoryPolicy(), [[0, 'a'], [10000, 'a'], [10000 + MERGE_MS - 1, 'a']]),
        ['replace', 'push', 'replace']);
});

test('settled changes further apart than the window are separate entries', () => {
    assert.deepEqual(run(createHistoryPolicy(), [[0, 'a'], [5000, 'a'], [10000, 'a']]),
        ['replace', 'push', 'push']);
});

test('a sync forced by the maximum wait continues the gesture: the next replaces', () => {
    // a 10 s drag: pushed once at its first write, then written at the 3 s cap twice, then quiet
    const p = createHistoryPolicy();
    assert.deepEqual(run(p, [[0, 'a'], [10000, 'a', true], [13000, 'a', true], [16000, 'a', false], [30000, 'a']]),
        ['replace', 'push', 'replace', 'replace', 'push']);
});

test('another dataset pushes at once, even right after a change', () => {
    assert.deepEqual(run(createHistoryPolicy(), [[0, 'a'], [5000, 'a'], [5100, 'b']]),
        ['replace', 'push', 'push']);
});

test('a view with no dataset replaces', () => {
    assert.deepEqual(run(createHistoryPolicy(), [[0, 'a'], [5000, '']]), ['replace', 'replace']);
});

test('after Back or Forward the next change is a new action', () => {
    const p = createHistoryPolicy();
    run(p, [[0, 'a'], [5000, 'a']]);
    p.landed({ now: 6000, path: 'a' });
    assert.equal(p.decide({ now: 6100, path: 'a' }), 'replace');     // panels still settling: not an action
    assert.equal(p.decide({ now: 9100, path: 'a' }), 'push');
});

test('stableStringify ignores key order', () => {
    assert.equal(stableStringify({ a: 1, b: { d: [1, { y: 2, x: 1 }], c: 3 } }),
        stableStringify({ b: { c: 3, d: [1, { x: 1, y: 2 }] }, a: 1 }));
    assert.notEqual(stableStringify([1, 2]), stableStringify([2, 1]));
});

const tile = (id) => ({ type: 'tile', id });
const view = (configs, controls = {}, hierarchy = [tile('cell-plot-1'), tile('cell-plot-2')]) =>
    ({ layout: { hierarchy, panelConfigs: configs, controlState: controls } });
const ctx = { samePath: true, sameSubset: true };

test('another dataset or other cells reload the view', () => {
    const v = view({});
    assert.equal(diffViews(v, v, { samePath: false, sameSubset: true }).kind, 'reload');
    assert.equal(diffViews(v, v, { samePath: true, sameSubset: false }).kind, 'reload');
    assert.equal(diffViews(v, null, ctx).kind, 'reload');
});

test('a different arrangement rebuilds the layout around the unchanged panels', () => {
    const c1 = { id: 'cell-plot-1', size: 4 };
    const a = view({ 'cell-plot-1': c1 }, {}, [tile('cell-plot-1')]);
    const b = view({ 'cell-plot-1': c1, 'cell-plot-2': { id: 'cell-plot-2' } }, {}, [tile('cell-plot-1'), tile('cell-plot-2')]);
    assert.deepEqual(diffViews(a, b, ctx), { kind: 'layout', keep: ['cell-plot-1'] });
    assert.deepEqual(diffViews(b, a, ctx), { kind: 'layout', keep: ['cell-plot-1'] });
    // a panel whose settings changed as well is not kept
    const c = view({ 'cell-plot-1': { id: 'cell-plot-1', size: 9 }, 'cell-plot-2': { id: 'cell-plot-2' } }, {},
        [tile('cell-plot-1'), tile('cell-plot-2')]);
    assert.deepEqual(diffViews(a, c, ctx), { kind: 'layout', keep: [] });
});

test('the same arrangement rebuilds only the panels whose settings differ', () => {
    const a = view({ 'cell-plot-1': { id: 'cell-plot-1', size: 4, x: 1 }, 'cell-plot-2': { id: 'cell-plot-2', size: 4 } });
    // key order differs, values equal for plot 2
    const b = view({ 'cell-plot-1': { id: 'cell-plot-1', size: 9, x: 1 }, 'cell-plot-2': { size: 4, id: 'cell-plot-2' } });
    assert.deepEqual(diffViews(a, b, ctx), { kind: 'panels', views: [], panels: ['cell-plot-1'], controls: [] });
    assert.deepEqual(diffViews(a, a, ctx), { kind: 'panels', views: [], panels: [], controls: [] });
});

test('a control bar shown or hidden is toggled, not rebuilt', () => {
    const configs = { 'cell-plot-1': { id: 'cell-plot-1' }, 'cell-plot-2': { id: 'cell-plot-2' } };
    const a = view(configs, { 'cell-plot-1': true, 'cell-plot-2': true });
    const b = view(configs, { 'cell-plot-1': true, 'cell-plot-2': false });
    assert.deepEqual(diffViews(a, b, ctx), { kind: 'panels', views: [], panels: [], controls: ['cell-plot-2'] });
});

test('a point size that follows the plot area is not a difference', () => {
    const a = view({ 'cell-plot-1': { id: 'cell-plot-1', autoPointSize: true, pointSize: 4.7 } }, {}, [tile('cell-plot-1')]);
    const b = view({ 'cell-plot-1': { id: 'cell-plot-1', autoPointSize: true, pointSize: 5.1 } }, {}, [tile('cell-plot-1')]);
    assert.deepEqual(diffViews(a, b, ctx), { kind: 'panels', views: [], panels: [], controls: [] });
    const c = view({ 'cell-plot-1': { id: 'cell-plot-1', autoPointSize: false, pointSize: 4.7 } }, {}, [tile('cell-plot-1')]);
    const d = view({ 'cell-plot-1': { id: 'cell-plot-1', autoPointSize: false, pointSize: 5.1 } }, {}, [tile('cell-plot-1')]);
    assert.deepEqual(diffViews(c, d, ctx).panels, ['cell-plot-1']);
});

const split = (a, b, pcts = [50, 50]) => ({
    type: 'split', direction: 'horizontal', panes: pcts.map(percentage => ({ percentage })), children: [tile(a), tile(b)]
});
const at = (hierarchy) => ({ layout: { hierarchy } });

test('a layout step that is one close, one open or a moved split is named', () => {
    const one = at([tile('cell-plot-1'), { type: 'selector' }]);
    const two = at([tile('cell-plot-1'), tile('cell-plot-2'), { type: 'selector' }]);
    assert.deepEqual(layoutStep(two, one), { op: 'close', id: 'cell-plot-2' });
    assert.deepEqual(layoutStep(one, two), { op: 'open', id: 'cell-plot-2', where: 'row' });
    const pair = at([split('cell-plot-1', 'cell-plot-2')]);
    const solo = at([tile('cell-plot-1')]);
    assert.deepEqual(layoutStep(pair, solo), { op: 'close', id: 'cell-plot-2' });
    assert.deepEqual(layoutStep(solo, pair),
        { op: 'open', id: 'cell-plot-2', where: 'pane', sibling: 'cell-plot-1', direction: 'horizontal' });
    assert.deepEqual(layoutStep(pair, at([split('cell-plot-1', 'cell-plot-2', [30, 70])])), { op: 'resize' });
    assert.deepEqual(layoutStep(pair, at([{ ...split('cell-plot-1', 'cell-plot-2'), height: 500 }])), { op: 'resize' });
});

test('a layout step of several changes is not a single move', () => {
    const pair = at([split('cell-plot-1', 'cell-plot-2')]);
    assert.equal(layoutStep(at([tile('cell-plot-1')]), pair.layout.hierarchy.length && at([split('cell-plot-2', 'cell-plot-1')])), null);
    // a panel opened first in its split cannot be made by hand: rebuilt
    assert.equal(layoutStep(at([tile('cell-plot-1')]), at([split('cell-plot-2', 'cell-plot-1')])), null);
    // the same panels, arranged differently
    assert.equal(layoutStep(pair, at([tile('cell-plot-1'), tile('cell-plot-2')])), null);
});

test('several opens and closes in one step are not animated', () => {
    const solo = at([tile('cell-plot-1')]);
    const three = at([tile('cell-plot-1'), tile('cell-plot-2'), tile('cell-plot-3')]);
    assert.equal(layoutStep(solo, three), null);
    assert.equal(layoutStep(three, solo), null);
    // one panel replaced by another
    assert.equal(layoutStep(at([split('cell-plot-1', 'cell-plot-2')]), at([split('cell-plot-1', 'cell-plot-3')])), null);
});

const keyed = (p, steps) => steps.map(([now, key, extra = {}]) => {
    const how = p.decide({ now, path: 'a', key, ...extra });
    p.written({ now, path: 'a', key, capped: extra.capped });
    return how;
});

test('discrete actions are separate entries however soon they follow', () => {
    // close a panel, open another 200 ms later
    assert.deepEqual(keyed(createHistoryPolicy(), [[0, 'x'], [10000, 'close'], [10200, 'open']]),
        ['replace', 'push', 'push']);
});

test('repeated input of one control is one entry; another control is another', () => {
    // five clicks on one spinner, then a slider drag
    assert.deepEqual(keyed(createHistoryPolicy(), [[0, 'x'], [10000, 'spin'], [10300, 'spin'], [10600, 'spin'],
        [10900, 'spin'], [11200, 'spin']]), ['replace', 'push', 'replace', 'replace', 'replace', 'replace']);
    // control X, then control Y 300 ms later
    assert.deepEqual(keyed(createHistoryPolicy(), [[0, 'x'], [10000, 'X'], [10300, 'Y']]), ['replace', 'push', 'push']);
    // back to X after Y is a new action
    assert.deepEqual(keyed(createHistoryPolicy(), [[0, 'x'], [10000, 'X'], [10300, 'Y'], [10600, 'X']]),
        ['replace', 'push', 'push', 'push']);
});

test('the settling of one action, written in several goes, shares its entry; a long pause does not', () => {
    assert.deepEqual(keyed(createHistoryPolicy(), [[0, 'x'], [10000, 'open'], [10900, 'open'], [11800, 'open'], [20000, 'open']]),
        ['replace', 'push', 'replace', 'replace', 'push']);
});

test('a user action right after Back starts an entry; panels settling there do not', () => {
    const p = createHistoryPolicy();
    keyed(p, [[0, 'x'], [10000, 'a1']]);
    p.landed({ now: 12000, path: 'a' });
    assert.equal(p.decide({ now: 12500, path: 'a', key: 'a1', acted: false }), 'replace');
    assert.equal(p.decide({ now: 12500, path: 'a', key: 'a2', acted: true }), 'push');
});

test('the view on screen matches an entry only when panels, controls and shares do', () => {
    const live = { layout: { hierarchy: [split('cell-plot-1', 'cell-plot-2', [50, 50])], panelConfigs: {}, controlState: { 'cell-plot-1': true } } };
    const same = { layout: { hierarchy: [split('cell-plot-1', 'cell-plot-2', [51, 49])], panelConfigs: {}, controlState: { 'cell-plot-1': true } } };
    assert.equal(viewsMatch(live, same), true);
    assert.equal(viewsMatch(live, { layout: { ...same.layout, hierarchy: [split('cell-plot-1', 'cell-plot-2', [30, 70])] } }), false);
    assert.equal(viewsMatch(live, { layout: { ...same.layout, hierarchy: [tile('cell-plot-1')] } }), false);
    assert.equal(viewsMatch(live, { layout: { ...same.layout, controlState: { 'cell-plot-1': false } } }), false);
});

test('an unrecorded change is a setting, a panel, a share or a focus that differs', () => {
    const base = (cfg, constants = {}) => ({ constants, layout: { hierarchy: [tile('cell-plot-1')], panelConfigs: { 'cell-plot-1': cfg }, controlState: {} } });
    assert.equal(unrecordedChange(base({ id: 'cell-plot-1', size: 4 }), base({ id: 'cell-plot-1', size: 4 })), false);
    assert.equal(unrecordedChange(base({ id: 'cell-plot-1', size: 5 }), base({ id: 'cell-plot-1', size: 4 })), true);
    assert.equal(unrecordedChange(base({ id: 'cell-plot-1' }, { focusedGene: 'G' }), base({ id: 'cell-plot-1' })), true);
    // a size that follows the plot area is derived, not a change
    assert.equal(unrecordedChange(base({ id: 'cell-plot-1', autoPointSize: true, pointSize: 7 }), base({ id: 'cell-plot-1', autoPointSize: true, pointSize: 3 })), false);
});

test('a row height that was dragged is an unrecorded change', () => {
    const at = (...heights) => ({ constants: {}, layout: { panelConfigs: {}, controlState: {},
        hierarchy: heights.map((height, i) => ({ ...tile(`cell-plot-${i}`), ...(height === null ? {} : { height }) })) } });
    assert.equal(unrecordedChange(at(890, 400), at(890, 400)), false);
    assert.equal(unrecordedChange(at(740, 400), at(890, 400)), true);
    assert.equal(unrecordedChange(at(890, 300), at(890, 400)), true);
    assert.equal(unrecordedChange(at(890, 402), at(890, 400)), false);      // rounding
    // a view kept without heights (an older link) says nothing about them; the row beside it still counts
    assert.equal(unrecordedChange(at(890, 400), at(null, null)), false);
    assert.equal(unrecordedChange(at(890, 300), at(null, 400)), true);
});

test('what an axis remembers of its earlier picks is not a change of the view', () => {
    const base = (x) => ({ constants: {}, layout: { hierarchy: [tile('cell-plot-1')], panelConfigs: { 'cell-plot-1': { id: 'cell-plot-1', x } }, controlState: {} } });
    const pick = { type: 'obs', key: 'total_counts', column: '' };
    // the memory is filled in as the control is used, after the address was written: Back must not be taken for a revert
    assert.equal(unrecordedChange(base({ ...pick, history: { obs: { key: null, columns: { total_counts: '' } } } }),
        base({ ...pick, history: { obs: { key: null, columns: {} } } })), false);
    assert.equal(unrecordedChange(base({ ...pick, column: '' }), base({ type: 'obs', key: 'leiden', column: '' })), true);
});

test('a zoom or a camera is a view change of its own, not a settings change', () => {
    const cfg = (extra) => ({ id: 'cell-plot-1', size: 4, ...extra });
    const zoom = { axes: 'a', xrange: [0, 1], yrange: [0, 2] };
    const a = view({ 'cell-plot-1': cfg() }, {}, [tile('cell-plot-1')]);
    const b = view({ 'cell-plot-1': cfg({ viewport2D: zoom }) }, {}, [tile('cell-plot-1')]);
    assert.deepEqual(diffViews(a, b, ctx), { kind: 'panels', panels: [], views: ['cell-plot-1'], controls: [] });
    assert.deepEqual(diffViews(b, a, ctx).views, ['cell-plot-1']);
    // the same zoom is no change, and a setting changed with it is a rebuild
    assert.deepEqual(diffViews(b, b, ctx).views, []);
    const c = view({ 'cell-plot-1': cfg({ viewport2D: zoom, size: 9 }) }, {}, [tile('cell-plot-1')]);
    assert.deepEqual(diffViews(b, c, ctx).panels, ['cell-plot-1']);
    // 3D: the camera
    const eye = { x: 1, y: 1, z: 1 };
    assert.deepEqual(viewOf({ z: {}, viewport3D: { eye, up: eye, center: eye } }), { camera: { eye, up: eye, center: eye } });
    assert.equal(viewOf({ viewport2D: null }), null);
    assert.equal(viewDiffers({ viewport2D: null }, {}), false);
    assert.equal(viewDiffers({ viewport2D: { xrange: [0, 1] } }, { viewport2D: { xrange: [0, 2] } }), true);
});

test('a view moved and not yet recorded is an unrecorded change', () => {
    const a = view({ 'cell-plot-1': { id: 'cell-plot-1' } }, {}, [tile('cell-plot-1')]);
    const b = view({ 'cell-plot-1': { id: 'cell-plot-1', viewport2D: { xrange: [0, 1], yrange: [0, 1] } } }, {}, [tile('cell-plot-1')]);
    assert.equal(unrecordedChange(b, a), true);
    assert.equal(unrecordedChange(a, a), false);
});

test('the view the page opened with is the first entry when something was changed before the first write', () => {
    const view = (x, history) => ({ constants: {}, layout: { hierarchy: [tile('cell-plot-1')], controlState: {},
        panelConfigs: { 'cell-plot-1': { id: 'cell-plot-1', x: history ? { ...x, history } : x } } } });
    const umap = { type: 'obsm', key: 'X_umap', column: '0' };
    const pca = { type: 'obsm', key: 'X_pca', column: '0' };
    const snap = { path: 'a.zarr', json: JSON.stringify(view(umap)) };
    // already written: the address followed the view, nothing is owed
    assert.equal(openingEntry({ written: true, snap, path: 'a.zarr', view: view(pca) }), null);
    // no snapshot (the user did nothing before the write, or no opening view can be named): a plain replace
    assert.equal(openingEntry({ written: false, snap: null, path: 'a.zarr', view: view(pca) }), null);
    assert.equal(openingEntry({ written: false, snap: { path: 'a.zarr', json: '' }, path: 'a.zarr', view: view(pca) }), null);
    // the same view
    assert.equal(openingEntry({ written: false, snap, path: 'a.zarr', view: view(umap) }), null);
    // the panel remembering its earlier picks is not a change
    assert.equal(openingEntry({ written: false, snap, path: 'a.zarr', view: view(umap, { obsm: { key: null, columns: { X_umap: '0' } } }) }), null);
    // a changed axis, and another dataset: the opening view is owed an entry
    assert.equal(openingEntry({ written: false, snap, path: 'a.zarr', view: view(pca) }), snap);
    assert.equal(openingEntry({ written: false, snap, path: 'b.zarr', view: view(umap) }), snap);
    // the link as asked for (raw) lacks what the panels fill in: it names the dataset to go back to, nothing else
    const link = { ...snap, raw: true };
    assert.equal(openingEntry({ written: false, snap: link, path: 'a.zarr', view: view(pca) }), null);
    assert.equal(openingEntry({ written: false, snap: link, path: 'b.zarr', view: view(umap) }), link);
});

test('with the opening entry written first, the changed view pushes: Back shows the opening view', () => {
    const p = createHistoryPolicy();
    // the opening view is written (by replace), then the view on screen
    p.written({ now: 1000, path: 'a', key: null });
    assert.equal(p.decide({ now: 1001, path: 'a', key: 'action-1' }), 'push');
    assert.equal(p.decide({ now: 1001, path: 'a', key: null }), 'push');
    assert.equal(p.seen(), true);
    assert.equal(createHistoryPolicy().seen(), false);
});

test('viewJson: an empty zoom or camera is no key, so the draw that sets it by itself changes no view', async () => {
    const { viewJson } = await import('../../../static/js/utils/url-history.js');
    const bare = { layout: { panelConfigs: { a: { x: 1, z: null } } } };
    const settled = { layout: { panelConfigs: { a: { x: 1, z: null, viewport2D: null, viewport3D: null } } } };
    assert.equal(viewJson(settled), viewJson(bare));
    const zoomed = { layout: { panelConfigs: { a: { x: 1, z: null, viewport2D: { xrange: [0, 1] } } } } };
    assert.notEqual(viewJson(zoomed), viewJson(bare), 'a real zoom is still a difference');
    assert.deepEqual(JSON.parse(viewJson(zoomed)).layout.panelConfigs.a.viewport2D, { xrange: [0, 1] });
});

test('a size without a switch is the user\'s: Cell Count keeps its points\' size and opacity so', () => {
    for (const [was, now] of [[{}, { pointSize: 6 }], [{ pointSize: 6 }, { pointSize: 9 }], [{ pointOpacity: 1 }, { pointOpacity: 0.4 }]]) {
        assert.notDeepEqual(comparable(was), comparable(now), 'a step back redraws the plot');
    }
    assert.equal(comparable({ pointSize: 9, autoPointSize: true }).pointSize, undefined, "the switch is on: the size is the page's own");
    assert.equal(comparable({ pointSize: 9, autoPointSize: false }).pointSize, 9);
});

test('a kept view holds a link only with all that the link names: cells, panels, settings, zoom and focus', () => {
    const of = (config, more = {}) => ({ layout: { hierarchy: [{ type: 'tile', id: 'p' }], controlState: { p: true }, panelConfigs: { p: config } }, ...more });
    const x = { type: 'obsm', key: 'X_umap', column: '0' }, link = of({ x, pointSize: 9, autoPointSize: false });
    const drawn = (more, rest) => of({ x: { ...x, history: { obsm: { key: null } } }, pointSize: 9, autoPointSize: false, showGrid: true, viewport2D: null, ...more }, { constants: { focusedCell: 'c0' }, ...rest });
    assert.equal(holdsView(drawn(), link), true, 'the page filled in the rest');
    assert.equal(holdsView(drawn({}, { subset: null }), link), true, 'no cells named is every cell');
    assert.equal(holdsView(drawn({ pointSize: 3 }), link), false, 'another size');
    assert.equal(holdsView(drawn({}, { subset: { max_cells: 5 } }), link), false, 'other cells');
    assert.equal(holdsView(drawn(), { ...link, constants: { focusedCell: 'c7' } }), false, 'another focus');
    assert.equal(holdsView(drawn(), of({ x, viewport2D: { xrange: [0, 1], yrange: [0, 1] } })), false, 'a zoom');
    assert.equal(holdsView(drawn(), { ...link, layout: { ...link.layout, hierarchy: [{ type: 'tile', id: 'q' }] } }), false, 'another panel');
    assert.equal(holdsView(null, link), false, 'a session without a view');
});

test('a view that was not opened: opened after all it is no step, whatever the page filled in; another one is', () => {
    const of = (config, rest = {}) => ({ layout: { hierarchy: [{ type: 'tile', id: 'p' }], panelConfigs: { p: config } }, ...rest });
    const snap = { path: 'a.zarr', json: JSON.stringify(of({ fontSize: 14 })), held: true }, asked = (view, path = 'a.zarr') => openingEntry({ written: false, snap, path, view });
    assert.equal(asked(of({ fontSize: 14, showLegend: true })), null);
    assert.equal(asked(of({ fontSize: 18, showLegend: true })), snap);
    assert.equal(asked(of({ fontSize: 14 }), 'b.zarr'), snap);
});
