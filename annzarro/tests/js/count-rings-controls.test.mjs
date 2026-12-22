/**
 * The controls of the pie of rings (panels/cell-count/controls-rings.js, rings-tags.js): what the Slices select writes and shows, when
 * rings are drawn, and what the strip says. The DOM is covered by the browser test.
 *
 * Run:  node --test annzarro/tests/js/count-rings-controls.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });
const R = await import('../../../static/js/panels/cell-count/controls-rings.js');
const T = await import('../../../static/js/panels/cell-count/rings-tags.js');
const { VOCABULARY } = await import('../../../static/js/utils/vocabulary.js');
const { RING_WORDS } = await import('../../../static/js/utils/vocabulary-rings.js');

const views = [{ index: 0, source: { type: 'obs', key: 'a' } }, { index: 1, source: { type: 'obs', key: 'b' } }];
const pie = (extra = {}) => ({ version: 1, mode: 'pie', x: { source: { type: 'cell-group', key: 'g1' } }, ...extra });

test('rings are drawn for a pie whose grouping has two factors or more, and only then', () => {
    const m = (config, factors) => ({ config, infos: { x: { order: [], factors } } });
    assert.equal(R.ringsDrawn(m(pie({ rings: { by: 'factors' } }), views)), true);
    assert.equal(R.ringsDrawn(m(pie({ rings: { by: 'factors' } }), views.slice(0, 1))), false, 'one factor');
    assert.equal(R.ringsDrawn(m(pie(), views)), false, 'not asked for');
    assert.equal(R.ringsDrawn(m({ ...pie({ rings: { by: 'factors' } }), mode: 'bar' }, views)), false);
    assert.equal(R.ringsDrawn({ config: pie({ rings: { by: 'factors' } }), infos: {} }), false, 'no grouping on X yet');
});

test('the strip says each ring follows its factor\'s order, and when a stored ring\'s factor is gone', () => {
    const table = (factors) => ({ axes: [{ input: 'x', info: { order: [], factors } }] });
    const titleOf = () => 'Cell types by condition';
    const on = T.ringTags(pie({ rings: { by: 'factors' } }), table(views), titleOf);
    assert.deepEqual(on.order, { text: 'Order: by factor', title: "Each ring follows its factor's order in 'Cell types by condition'." });
    assert.equal(on.left, null);
    const left = T.ringTags(pie({ rings: { by: 'factors', factors: [views[0].source, { type: 'obs', key: 'gone' }] } }), table(views), titleOf);
    assert.deepEqual(left.left, { text: 'Ring left out', title: "1 ring's factor is no longer in 'Cell types by condition'." });
    assert.deepEqual(T.ringTags(pie(), table(views), titleOf), { order: null, left: null });
    assert.deepEqual(T.ringTags(pie({ rings: { by: 'factors' } }), table(views.slice(0, 1)), titleOf), { order: null, left: null });
    assert.equal(RING_WORDS.leftOutTitle(2, 'G'), "2 rings' factors are no longer in 'G'.");
});

test('the Ring check is called Hole, and the Names title no longer says 0.03', () => {
    assert.equal(VOCABULARY.countPlot.buttons.ring, 'Hole');
    assert.equal(VOCABULARY.countPlot.slices.namesTitle, "Print each slice's name on it (a slice too small for it shows it in its hover only)");
});

// --- Plot options: the Pie section and Ring legends ---------------------------------------------------------------------------

const S = await import('../../../static/js/panels/plot-utilities/options-schema.js');
await import('../../../static/js/panels/cell-count/options.js');
const field = (id) => S.fieldOf('cell-count', id);

test('the Pie section has Hole size, Ring widths and the gap before the groups ring, each at the key it is stored at, and Most slices; Ring legends is in Legend', () => {
    const pieSection = S.sectionsOf('cell-count').find((s) => s.id === 'panel:pie');
    assert.deepEqual(pieSection.fields.map((f) => [f.id, f.path, f.dflt, f.min, f.max, f.step]), [
        ['holeSize', 'hole', 50, 10, 90, 5], ['ringRatio', 'rings.ratio', 1, 0.25, 4, 0.05], ['ringGap', 'rings.gap', 3, 0, 10, 1], ['sliceMin', 'sliceMin', 0.5, 0, 5, 0.1], ['slicesMax', 'slicesMax', null, 2, 200, 1]]);
    assert.equal(field('ringLegend').section, 'legend');
    assert.equal(field('ringLegend').path, 'rings.legend');
    // each is stored only where it differs from the default
    assert.deepEqual(S.writeField(pie({ rings: { by: 'factors' } }), field('ringRatio'), 2, 'cell-count').rings, { by: 'factors', ratio: 2 });
    assert.deepEqual(S.writeField(pie({ rings: { by: 'factors', ratio: 2 } }), field('ringRatio'), 1, 'cell-count').rings, { by: 'factors' });
    assert.equal(S.writeField(pie(), field('holeSize'), 30, 'cell-count').hole, 30);
    assert.equal('hole' in S.writeField(pie({ hole: 30 }), field('holeSize'), 50, 'cell-count'), false);
    assert.equal(S.writeField(pie({ rings: { by: 'factors' } }), field('ringLegend'), false, 'cell-count').rings.legend, false);
});

test('the Pie fields are shown for a pie only', () => {
    for (const id of ['holeSize', 'ringRatio', 'ringGap', 'sliceMin', 'slicesMax', 'ringLegend']) {
        assert.equal(field(id).when(pie()), true, id);
        assert.equal(field(id).when({ ...pie(), mode: 'bar' }), false, id);
    }
});

test('each says why it is greyed: Hole size without Hole, the widths and legends outside rings, the gap without a groups ring', () => {
    const why = (id, config) => S.disabledOf(field(id), config, { kind: 'cell-count' }, 'cell-count');
    assert.equal(why('holeSize', pie()), 'Turn on Hole.');
    assert.equal(why('holeSize', pie({ ring: true })), '');
    assert.equal(why('ringRatio', pie()), 'This pie has one ring.');
    assert.equal(why('ringRatio', pie({ rings: { by: 'factors' } })), '');
    assert.equal(why('ringLegend', pie()), 'This pie has one ring.');
    assert.equal(why('ringLegend', pie({ rings: { by: 'factors' } })), '');
    assert.equal(why('ringGap', pie({ rings: { by: 'factors' } })), 'This pie has no groups ring.');
    assert.equal(why('ringGap', pie({ rings: { by: 'factors', groups: true } })), '');
});

test('Apply to other plots carries the look (hole, widths, gap, ring legends) and not the rings themselves', () => {
    for (const id of ['holeSize', 'ringRatio', 'ringGap', 'ringLegend']) assert.notEqual(field(id).copy, false, id);
    const copied = S.fieldsOf('cell-count').filter((f) => f.copy !== false).map((f) => f.path);
    for (const data of ['rings.by', 'rings.groups', 'rings.factors']) assert.equal(copied.includes(data), false, data);
});

test('a set on a category the data does not have is named in the strip, and only then', () => {
    const config = { sets: [{ source: { type: 'obs', key: 'Age' }, member: { levels: ['c:Ancient'] } }, { source: { type: 'obs', key: 'Age' }, member: { levels: ['c:Old'] } }] };
    const table = { axes: [{ input: 'set', set: 0, info: { absent: ['c:Ancient'] } }, { input: 'set', set: 1, info: {} }] };
    const tag = T.absentSetsTag(config, table);
    assert.equal(tag.pop.text, 'Not in this dataset: Age has no "Ancient".');
    assert.equal(T.absentSetsTag(config, { axes: [table.axes[1]] }), null);
});
