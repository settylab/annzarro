/**
 * The ring list (utils/ring-list.js): tick, move and reset the factors that are rings; what is stored is the sources in ring order, and
 * the default (every factor, the grouping's order) stores nothing.
 *
 * Run:  node --test annzarro/tests/js/ring-list.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });
const L = await import('../../../static/js/utils/ring-list.js');

const src = (key) => ({ type: 'obs', key });
const views = ['a', 'b', 'c'].map((key, index) => ({ index, title: key.toUpperCase(), source: src(key) }));
const base = (extra = {}) => ({ version: 1, mode: 'pie', rings: { by: 'factors', ...extra } });
const stored = (config) => (config.rings && config.rings.factors ? config.rings.factors.map((s) => s.key) : null);
const rows = (config) => L.ringRows(config, views).map((r) => `${r.ring || '-'}${r.title}${r.ticked ? '' : '?'}`);

test('the rows are the rings in order, numbered from the core, then the factors that are not rings', () => {
    assert.deepEqual(rows(base()), ['1A', '2B', '3C']);
    assert.deepEqual(rows(base({ factors: [src('c'), src('a')] })), ['1C', '2A', '-B?']);
    assert.deepEqual(rows(base({ factors: [src('gone')] })), ['1A', '2B', '3C'], 'with none matched every factor is a ring');
});

test('unticking a factor stores the ones left, in their order; the default stores nothing', () => {
    const none = L.tickFactor(base(), views, 1, false);
    assert.deepEqual(stored(none), ['a', 'c']);
    assert.deepEqual(rows(none), ['1A', '2C', '-B?']);
    // ticked again it is the outermost ring
    const back = L.tickFactor(none, views, 1, true);
    assert.deepEqual(stored(back), ['a', 'c', 'b']);
    // every factor in the grouping's order again: nothing stored
    const sorted = L.tickFactor(L.tickFactor(L.tickFactor(base(), views, 0, false), views, 1, false), views, 0, true);
    assert.deepEqual(stored(sorted), ['c', 'a']);
    const all = L.tickFactor(L.tickFactor(none, views, 1, true), views, 2, false);
    assert.deepEqual(stored(all), ['a', 'b']);
    const same = L.tickFactor(all, views, 2, true);
    assert.equal(stored(same), null, 'every factor in the grouping\'s order: nothing stored');
    assert.equal(stored(L.moveFactor(same, views, 2, -1)).join(''), 'acb');
    assert.equal('factors' in L.moveFactor(L.moveFactor(same, views, 2, -1), views, 2, 1).rings, false, 'back to the default: nothing stored');
    const config = base();
    assert.equal(L.tickFactor(config, views, 0, true), config, 'a ticked factor ticked again is no change');
});

test('the last ring cannot be unticked', () => {
    const one = L.tickFactor(L.tickFactor(base(), views, 0, false), views, 1, false);
    assert.deepEqual(rows(one), ['1C', '-A?', '-B?']);
    assert.equal(L.tickFactor(one, views, 2, false), null);
});

test('a ring moves inward or outward among the rings, and refuses at the ends', () => {
    const up = L.moveFactor(base(), views, 1, -1);
    assert.deepEqual(rows(up), ['1B', '2A', '3C']);
    assert.deepEqual(stored(up), ['b', 'a', 'c']);
    assert.equal(L.moveFactor(base(), views, 0, -1), null, 'the core cannot move inward');
    assert.equal(L.moveFactor(base(), views, 2, 1), null, 'the outermost cannot move outward');
    const part = L.tickFactor(base(), views, 0, false);
    assert.equal(L.moveFactor(part, views, 0, 1), null, 'an unticked factor does not move');
    assert.deepEqual(stored(L.moveFactor(part, views, 2, -1)), ['c', 'b']);
});

test('what the ring list stores draws: the hierarchy follows the stored factors', async () => {
    const H = await import('../../../static/js/utils/factor-hierarchy.js');
    const config = L.moveFactor(base(), views, 1, -1);
    assert.deepEqual(H.pathOf(H.ringsOf(config).factors, views).path, [1, 0, 2]);
});

// --- the presets and the Groups row (the select is gone) --------------------------------------------------------------------------

const pie = (rings) => ({ version: 1, mode: 'pie', ...(rings ? { rings } : {}) });

test('each preset writes exactly what the select\'s entry wrote, and keeps the ratio, the gap and the legend', () => {
    const look = { ratio: 2, gap: 5, legend: false };
    assert.equal('rings' in L.applyPreset(pie(), 'groups'), false);
    assert.deepEqual(L.applyPreset(pie({ by: 'factors', groups: true, factors: [src('c')], ...look }), 'groups').rings, look);
    assert.deepEqual(L.applyPreset(pie(), 'factors').rings, { by: 'factors' });
    assert.deepEqual(L.applyPreset(pie({ by: 'factors', groups: true, factors: [src('c')], ...look }), 'factors').rings, { by: 'factors', ...look });
    assert.deepEqual(L.applyPreset(pie(), 'factors-groups').rings, { by: 'factors', groups: true });
    assert.deepEqual(L.applyPreset(pie({ by: 'factors', factors: [src('b')], ratio: 2 }), 'factors-groups').rings, { by: 'factors', groups: true, ratio: 2 });
    const config = pie();
    L.applyPreset(config, 'factors');
    assert.equal(config.rings, undefined, 'the config is not changed');
});

test('presetOf names the list the three presets make, and none for an edited list', () => {
    assert.equal(L.presetOf(pie(), views), 'groups');
    assert.equal(L.presetOf(pie({ by: 'factors' }), views), 'factors');
    assert.equal(L.presetOf(pie({ by: 'factors', groups: true }), views), 'factors-groups');
    assert.equal(L.presetOf(pie({ by: 'factors', groups: true, ratio: 3 }), views), 'factors-groups', 'a look is no edit of the list');
    assert.equal(L.presetOf(pie({ by: 'factors', factors: [src('b'), src('a'), src('c')] }), views), null);
    assert.equal(L.presetOf(pie({ by: 'factors', factors: [src('a'), src('b')] }), views), null);
    assert.equal(L.presetOf(pie({ by: 'factors', factors: [src('a'), src('b'), src('c')] }), views), 'factors', 'every factor in the grouping\'s order');
    assert.equal(L.presetOf(pie({ groups: true }), views), 'groups', 'a groups ring needs rings');
});

test('the rows of Groups only: no factor is a ring and Groups is ticked', () => {
    assert.deepEqual(rows(pie()), ['-A?', '-B?', '-C?']);
    assert.equal(L.groupsTicked(pie()), true);
    assert.equal(L.groupsTicked(pie({ by: 'factors' })), false);
    assert.equal(L.groupsTicked(pie({ by: 'factors', groups: true })), true);
});

test('from Groups only, ticking a factor gives that ring and keeps Groups ticked', () => {
    const next = L.tickFactor(pie(), views, 1, true);
    assert.deepEqual(next.rings, { by: 'factors', groups: true, factors: [src('b')] });
    assert.deepEqual(rows(next), ['1B', '-A?', '-C?']);
    assert.equal(L.groupsTicked(next), true);
});

test('unticking the last factor gives Groups only when Groups is ticked, and is refused when it is not', () => {
    const one = L.tickFactor(pie(), views, 1, true);
    const back = L.tickFactor(one, views, 1, false);
    assert.equal('rings' in back, false, 'Groups only: today\'s pie');
    const alone = L.tickGroups(one, views, false);
    assert.deepEqual(alone.rings, { by: 'factors', factors: [src('b')] }, 'one factor alone');
    assert.equal(L.tickFactor(alone, views, 1, false), null, 'the last ticked row of all');
});

test('the Groups row: ticking it adds the groups ring, unticking it takes it off, and Groups only cannot untick it', () => {
    assert.deepEqual(L.tickGroups(base(), views, true).rings, { by: 'factors', groups: true });
    assert.deepEqual(L.tickGroups(base({ groups: true }), views, false).rings, { by: 'factors' });
    assert.equal(L.tickGroups(pie(), views, false), null, 'Groups with no factor is the last row');
    const same = pie();
    assert.equal(L.tickGroups(same, views, true), same);
    assert.equal(L.moveFactor(pie(), views, 0, 1), null, 'no ring to move in Groups only');
});
