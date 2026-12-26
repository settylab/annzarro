import test from 'node:test';
import assert from 'node:assert/strict';
import { namesFor, namesMoved, keptNames, useNames, withoutKeptNames, withKeptNamesOf, datasetMark, nameInMark, isStoreOf } from '../../../static/js/utils/names-of-dataset.js';
import { shownName } from '../../../static/js/utils/names-notice.js';
import { savedStoreOf } from '../../../static/js/utils/view-store.js';
import { portableLink } from '../../../static/js/utils/portable-link.js';
import { normalizeGrouping } from '../../../static/js/utils/cell-grouping.js';
import { labelledGroups } from '../../../static/js/utils/group-reference.js';

const A = '/data/a.zarr', B = '/data/b.zarr';
const leiden = { type: 'obs', key: 'leiden' };
const make = () => ({
    title: 'Types', version: 1,
    partitionings: [{ source: leiden, labels: { 'c:0': 'zero' }, colors: { palette: 'Dark', overrides: { 'c:0': '#00ff00' } }, unticked: ['c:9'] }],
    groupOverrides: [{ name: '1', label: 'B cells', color: '#ff0000', key: ['c:1'] }, { name: '7', key: ['c:7'] }],
    order: { by: 'size', mode: 'manual', anchors: [{ key: ['c:1'], after: null }] },
    visible: { mode: 'except', keys: [['c:2']] }
});

test('names, colours and places are kept aside on another dataset; choices and palettes stay', () => {
    const was = make();
    const b = namesFor(was, A, B);
    assert.deepEqual(b.groupOverrides, [{ name: '7', key: ['c:7'] }]);
    assert.deepEqual(b.partitionings, [{ source: leiden, colors: { palette: 'Dark' }, unticked: ['c:9'] }]);
    assert.deepEqual(b.order, { by: 'size' });
    assert.deepEqual(b.visible, was.visible);
    assert.deepEqual(was, make(), 'the settings given are not changed');
});

test('back on the first dataset they are in use again, however often', () => {
    let s = make();
    for (let i = 0; i < 3; i++) {
        s = namesFor(namesFor(s, A, B), B, A);
        assert.deepEqual(sorted(s), sorted(make()));
        assert.equal('namesOf' in s, false);
    }
});
const sorted = (s) => ({ ...s, groupOverrides: [...s.groupOverrides].sort((x, y) => x.name.localeCompare(y.name)) });

test('the same dataset, and settings with no names, are left alone', () => {
    const s = make();
    assert.equal(namesFor(s, A, A), s);
    const bare = { version: 1, partitionings: [{ source: leiden }] };
    assert.equal(namesFor(bare, A, B), bare);
    const plot = { title: 'Cell Plot 1', colorMin: 1 };
    assert.equal(namesFor(plot, A, B), plot);
});

test('names given here are this dataset\'s own, beside the ones kept', () => {
    const b = { ...namesFor(make(), A, B), groupOverrides: [{ name: '1', label: 'Monocytes', key: ['c:1'] }] };
    const a = namesFor(b, B, A);
    assert.equal(a.groupOverrides.find((o) => o.name === '1').label, 'B cells');
    const again = namesFor(a, A, B);
    assert.deepEqual(again.groupOverrides.map((o) => o.label), ['Monocytes']);
});

test('used here too: in use on both, and a name given here wins', () => {
    const b = namesFor(make(), A, B);
    const used = useNames(b, datasetMark(A));
    assert.equal(used.groupOverrides.find((o) => o.name === '1').label, 'B cells');
    assert.deepEqual(used.partitionings[0].labels, { 'c:0': 'zero' });
    assert.deepEqual(used.order.anchors, make().order.anchors);
    assert.deepEqual(sorted(namesFor(used, B, A)), sorted({ ...make(), namesOf: namesFor(used, B, A).namesOf }));
    const own = useNames({ ...b, groupOverrides: [{ name: '1', label: 'Monocytes', key: ['c:1'] }] }, datasetMark(A));
    assert.deepEqual(own.groupOverrides.filter((o) => o.label).map((o) => o.label), ['Monocytes']);
});

test('a set saved over the second dataset still holds the names of the first, through the stored form', () => {
    const { recipe, problems } = normalizeGrouping(namesFor(make(), A, B));
    assert.deepEqual(problems, []);
    assert.equal(keptNames(JSON.parse(JSON.stringify(recipe)))[0].from, datasetMark(A));
    // the mark wins over what the set says
    assert.equal(namesFor(recipe, '/elsewhere.zarr', A).groupOverrides.find((o) => o.name === '1').label, 'B cells');
});

test('a dataset that moved keeps its names', () => {
    const b = namesFor(make(), A, B);
    const moved = namesMoved(b, '/new/b.zarr');
    assert.equal(namesFor(moved, null, '/new/b.zarr'), moved);
    assert.equal(keptNames(moved)[0].from, datasetMark(A));
});

test('what leaves the page holds no name and no path of another dataset, and the names in use stay', () => {
    const grouping = { ...namesFor(make(), A, B), groupOverrides: [{ name: '1', label: 'Monocytes', key: ['c:1'] }] };
    const view = { store: { path: 'b.zarr' }, layout: { panelConfigs: { G: grouping, P: { title: 'Cells' } } } };
    for (const out of [withoutKeptNames(view), portableLink(view, B).view]) {
        const text = JSON.stringify(out);
        assert.ok(!text.includes('B cells') && !text.includes('/data/') && !text.includes('namesOf'), text);
        assert.ok(text.includes('Monocytes'));
    }
    assert.ok(view.layout.panelConfigs.G.namesOf, 'the view given is not changed');
});

test('the saved form names no folder, and two files of one name are told apart', () => {
    const text = JSON.stringify(namesFor(make(), '/secret-folder/x/a.zarr', B));
    assert.ok(!text.includes('secret-folder') && !text.includes('/data') && text.includes('a.zarr#'), text);
    assert.notEqual(datasetMark('/one/a.zarr'), datasetMark('/two/a.zarr'));
    for (const spelled of ['./sub/a.zarr', 'sub//a.zarr', 'sub\\a.zarr', 'sub/a.zarr/']) assert.equal(datasetMark(spelled), datasetMark('sub/a.zarr'));
    assert.equal(nameInMark(datasetMark('/one/a.zarr/')), 'a.zarr');
    assert.equal(nameInMark(datasetMark('C:\\data\\a.zarr')), 'a.zarr');
    assert.equal(nameInMark('one/two\\a.zarr#12ab'), 'a.zarr', 'a mark somebody wrote by hand says a file name too');
});

test('the dataset a view was saved on: by its path in any spelling, never by its file name alone', () => {
    const at = '/data/a.zarr';
    for (const path of ['a.zarr', './a.zarr', 'a.zarr/', '/data/a.zarr', '/data//a.zarr']) assert.ok(isStoreOf({ path }, at, 'a.zarr'), path);
    assert.ok(isStoreOf({ path: 'old/a.zarr', abs: at }, at, 'a.zarr'));
    assert.equal(isStoreOf({ path: 'a.zarr' }, '/data/sub/a.zarr', 'sub/a.zarr'), false);
    assert.equal(isStoreOf({ path: 'a.zarr', outside: true }, at, 'a.zarr'), false);
    assert.equal(isStoreOf({ path: 'a.zarr' }, '/elsewhere/a.zarr', null), false);
    assert.ok(isStoreOf({ path: 's3://bucket/a.zarr' }, 's3://bucket/a.zarr', null));
});

test('a plot that follows one group: laying the names aside does not make it "changed"', () => {
    const reply = { partitionings: [{ levels: ['c:0', 'c:1'] }], groups: [{ key: ['c:0'], n: 3 }, { key: ['c:1'], n: 4 }] };
    const labels = (s) => JSON.stringify(labelledGroups(normalizeGrouping(s).recipe, reply, () => undefined));
    assert.equal(labels(make()), labels(namesFor(make(), A, B)));
});

test('a set stored in a dataset names no path: it is the set of the dataset it opens on', () => {
    assert.equal(isStoreOf(savedStoreOf({ store: { fp: { n_obs: 3 } } }, '/data/a.zarr'), '/data/a.zarr'), true);
});

test('a view an agent sends back without the kept names does not lose them', () => {
    const id = 'cell-grouping-1';
    const here = namesFor(make(), A, B);
    const shown = { layout: { panelConfigs: { [id]: here } } };
    const sent = { ...here };
    delete sent.namesOf;
    const back = withKeptNamesOf({ layout: { panelConfigs: { [id]: sent, 'cell-grouping-2': sent } } }, shown).layout.panelConfigs;
    assert.deepEqual(back[id].namesOf, here.namesOf);
    assert.equal('namesOf' in back['cell-grouping-2'], false);
    const none = { layout: { panelConfigs: { [id]: sent } } };
    assert.equal(withKeptNamesOf(none, none), none);
});

test('a view an agent made for another dataset, without names, leaves the ones kept for that dataset', () => {
    const id = 'cell-grouping-1';
    const shown = { layout: { panelConfigs: { [id]: namesFor(make(), B, A) } } };       // A is open, the names of B are kept
    const sent = { ...shown.layout.panelConfigs[id] };
    delete sent.namesOf;
    const got = withKeptNamesOf({ layout: { panelConfigs: { [id]: sent } } }, shown).layout.panelConfigs[id];
    const opened = namesFor(namesMoved(got, B), B, A);
    assert.deepEqual(keptNames(opened), keptNames(shown.layout.panelConfigs[id]));
    assert.ok(!(opened.groupOverrides || []).some((o) => o.label));
});

test('the notice quotes each name in one line of at most 60 characters', () => {
    assert.equal(shownName('B cells'), '"B cells"');
    assert.equal(shownName(7), '"7"');
    assert.equal(shownName('one\n two\u2028three\u202e'), '"one two three"');
    assert.equal(shownName('x'.repeat(60)), `"${'x'.repeat(60)}"`);
    assert.equal(shownName('x'.repeat(61)), `"${'x'.repeat(60)}…"`);
    assert.equal(shownName('🧬'.repeat(61)), `"${'🧬'.repeat(60)}…"`, 'no character is cut in half');
});
