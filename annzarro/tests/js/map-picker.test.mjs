/**
 * The color map menu's pure parts (static/js/ui/map-picker.js): the groups of the list, type-ahead, and the words of
 * the button. The listbox itself is checked in the browser (test_map_picker.py).
 *
 * Run:  node --test annzarro/tests/js/map-picker.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, statusText: 'offline in test' });   // config.js asks the server
const { Config } = await import('../../../static/js/config.js');
const { groupMaps, typeAheadIndex, mapTexts } = await import('../../../static/js/ui/map-picker.js');

test('every map is in exactly one group: Sequential, Diverging, Other', () => {
    const maps = Config.DEFAULTS.COLOR_SCALES;
    const groups = groupMaps(maps);
    assert.deepEqual(groups.map((g) => g.id), ['sequential', 'diverging', 'other']);
    assert.deepEqual(groups.map((g) => g.label), ['Sequential', 'Diverging', 'Other']);
    assert.deepEqual(groups.flatMap((g) => g.maps).sort(), [...maps].sort());
    const of = (id) => groups.find((g) => g.id === id).maps;
    assert.ok(of('sequential').includes('Blues') && of('sequential').includes('Viridis'));
    assert.deepEqual(of('diverging').sort(), ['Bluered', 'Picnic', 'RdBu']);
    assert.ok(of('other').includes('Portland') && of('other').includes('Jet') && of('other').includes('Rainbow'));
});

test('an empty group is left out, and the order inside a group is the given order', () => {
    assert.deepEqual(groupMaps(['Viridis', 'Greys']).map((g) => [g.id, g.maps]), [['sequential', ['Viridis', 'Greys']]]);
    assert.deepEqual(groupMaps([]), []);
});

test('type-ahead goes to the next name that starts with what was typed, wrapping', () => {
    const names = ['Greys', 'Greens', 'Blues', 'Bluered', 'Reds'];
    assert.equal(typeAheadIndex(names, -1, 'b'), 2);
    assert.equal(typeAheadIndex(names, 2, 'b'), 3);
    assert.equal(typeAheadIndex(names, 3, 'b'), 2);          // wraps past the end
    assert.equal(typeAheadIndex(names, 0, 'gree'), 1);
    assert.equal(typeAheadIndex(names, 1, 'gree'), 1);       // already on a match of a longer prefix: stay
    assert.equal(typeAheadIndex(names, 0, 'bluer'), 3);
    assert.equal(typeAheadIndex(names, 0, 'zz'), -1);
    assert.equal(typeAheadIndex(names, 0, ''), -1);
    assert.equal(typeAheadIndex(names, 2, 'bb'), 3);         // one letter repeated cycles
});

test('the button names the map and its direction of Reverse', () => {
    assert.deepEqual(mapTexts('RdBu', true), {
        name: 'Color map: RdBu, reversed', title: 'RdBu, reversed: low values left, high right.' });
    assert.deepEqual(mapTexts('Blues', false), {
        name: 'Color map: Blues', title: 'Blues: low values left, high right.' });
});
