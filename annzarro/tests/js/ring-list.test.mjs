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

test('reset puts every factor back in the grouping\'s order and keeps the rest of the rings', () => {
    const odd = base({ factors: [src('c'), src('a')], ratio: 2 });
    const reset = L.resetFactors(odd);
    assert.deepEqual(reset.rings, { by: 'factors', ratio: 2 });
    assert.equal('rings' in L.resetFactors({ version: 1, mode: 'pie', rings: { factors: [src('a')] } }), false);
    assert.deepEqual(odd.rings.factors.length, 2, 'the config is not changed');
});

test('what the ring list stores draws: the hierarchy follows the stored factors', async () => {
    const H = await import('../../../static/js/utils/factor-hierarchy.js');
    const config = L.moveFactor(base(), views, 1, -1);
    assert.deepEqual(H.pathOf(H.ringsOf(config).factors, views).path, [1, 0, 2]);
});
