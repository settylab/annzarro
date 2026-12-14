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

test('withSlices writes rings.by and rings.groups only where they differ from the default, and keeps the rest of the rings', () => {
    assert.deepEqual(R.withSlices(pie(), 'factors').rings, { by: 'factors' });
    assert.deepEqual(R.withSlices(pie(), 'factors-groups').rings, { by: 'factors', groups: true });
    assert.deepEqual(R.withSlices(pie({ rings: { by: 'factors', groups: true, ratio: 2 } }), 'factors').rings, { by: 'factors', ratio: 2 });
    assert.deepEqual(R.withSlices(pie({ rings: { by: 'factors', ratio: 2 } }), 'groups').rings, { ratio: 2 }, 'a look stays');
    assert.equal('rings' in R.withSlices(pie({ rings: { by: 'factors' } }), 'groups'), false, 'nothing stored for the pie it always was');
    const config = pie();
    R.withSlices(config, 'factors');
    assert.equal(config.rings, undefined, 'the config is not changed');
});

test('slicesChoice reads the select\'s value from the config', () => {
    assert.equal(R.slicesChoice(pie()), 'groups');
    assert.equal(R.slicesChoice(pie({ rings: { by: 'factors' } })), 'factors');
    assert.equal(R.slicesChoice(pie({ rings: { by: 'factors', groups: true } })), 'factors-groups');
    assert.equal(R.slicesChoice(pie({ rings: { groups: true } })), 'groups', 'a groups ring needs rings');
});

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
