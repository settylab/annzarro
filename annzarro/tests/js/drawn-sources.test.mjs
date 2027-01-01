/**
 * The names a plot shows are those of the values it draws, whatever the settings say by then.
 *
 * Run:  node --test annzarro/tests/js/drawn-sources.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { drawsSources, noteSources, settingsDrawn, sourcesAsked, sourcesRead } from '../../../static/js/utils/drawn-sources.js';

const settings = () => ({ x: { type: 'obs', key: 'n' }, y: { type: 'obs', key: 'm' }, z: null, color: { type: 'layer', key: 'X', column: 'A' }, xaxisTitle: '', pointSize: 3 });
const drawnFrom = (now) => { const gd = {}; noteSources(gd, { sources: sourcesRead(sourcesAsked(now, '/a.zarr'), now) }); return gd; };

test('a source changed in place and not drawn is not named; the rest of the settings is the user\'s', () => {
    const now = settings(), gd = drawnFrom(now);
    now.color.column = 'B'; now.x.key = 'depth'; now.pointSize = 9; now.xaxisTitle = 'mine';
    const named = settingsDrawn(gd, now);
    assert.deepEqual([named.color.column, named.x.key, named.y.key, named.z, named.pointSize, named.xaxisTitle], ['A', 'n', 'm', null, 9, 'mine']);
    assert.equal(now.color.column, 'B', 'the settings stay as they are');
});

test('3D turned on and not drawn: the plot is still named as the flat one', () => {
    const now = settings(), gd = drawnFrom(now);
    now.z = { type: 'obs', key: 'k' };
    assert.equal(settingsDrawn(gd, now).z, null);
});

test('a source edited under its key keeps the title it was drawn with, and its options are the user\'s; before a first picture the settings speak', () => {
    const now = settings();
    assert.equal(settingsDrawn({}, now), now);
    now.color = { type: 'group-stat', key: 'cell-grouping-A', column: '1', stat: 'mean', layer: 'X', labelFull: 'B cells\nMean' };
    const gd = drawnFrom(now);
    Object.assign(now.color, { labelFull: 'B cells, edited\nMean', log: true });
    assert.deepEqual([settingsDrawn(gd, now).color.labelFull, settingsDrawn(gd, now).color.log], ['B cells\nMean', true]);
});

test('a source that is renamed is still the one the plot shows: nothing is refused for it', () => {
    const gd = {}, settings = { x: { type: 'obs', key: 'a', column: '' }, color: { type: 'signature', key: 's1', column: 'mean', label: 'Before' } };
    noteSources(gd, { sources: sourcesAsked(settings, 'd') });
    settings.color = { ...settings.color, label: 'After' };
    assert.equal(drawsSources(gd, settings), true);
    settings.color = { ...settings.color, column: 'median' };
    assert.equal(drawsSources(gd, settings), false);
});

test('another statistic of the same group is another source', () => {
    const now = settings();
    now.color = { type: 'group-stat', key: 'cell-grouping-A', column: '1', stat: 'mean', layer: 'X', labelFull: 'Mean' };
    const gd = drawnFrom(now), asked = sourcesAsked(now, '/a.zarr');
    Object.assign(now.color, { stat: 'fraction_of_cells', labelFull: 'fraction' });
    assert.deepEqual([settingsDrawn(gd, now).color.stat, settingsDrawn(gd, now).color.labelFull, sourcesRead(asked, now).color.labelFull], ['mean', 'Mean', 'Mean']);
});

test('what the read fills in is kept, and what was chosen while it read is not', () => {
    const now = settings();
    now.x = { type: 'obsm', key: 'X_umap', column: '' };
    const asked = sourcesAsked(now, '/a.zarr');
    now.x.column = '0'; now.x.label = 'UMAP'; now.color.column = 'B'; now.y = { type: 'obs', key: 'other' };
    const read = sourcesRead(asked, now);
    assert.deepEqual([read.x.column, read.x.label, read.color.column, read.y.key, read.dataset], ['0', 'UMAP', 'A', 'm', '/a.zarr']);
});

test('what a read fills in belongs to the source that was asked for: a score of an old link gets its layer, and keeps its title', () => {
    const now = { ...settings(), color: { type: 'gene-score', key: 'gene-set-3', column: 'mean' } }, asked = sourcesAsked(now, '/a.zarr');
    Object.assign(now.color, { layer: 'X', label: 'My genes' });
    const read = sourcesRead(asked, now).color;
    assert.deepEqual([read.label, read.layer, read.column], ['My genes', 'X', 'mean']);
});

test('a source without a column takes none of the source that was chosen after it', () => {
    const now = settings(), asked = sourcesAsked(now, '/a.zarr');
    now.x = { type: 'layer', key: 'X', column: 'g5', label: 'g5' };
    assert.deepEqual(sourcesRead(asked, now).x, { type: 'obs', key: 'n' });
});

test('a drawing that did not come about: the names of before are put back', () => {
    const now = settings(), gd = drawnFrom(now), shown = gd.__azDrawnSources;
    now.color.column = 'B';
    const before = noteSources(gd, { sources: sourcesAsked(now, '/a.zarr') });
    assert.equal(before, shown);
    assert.equal(settingsDrawn(gd, now).color.column, 'B');
});
