/**
 * The strip picker's pure parts (static/js/ui/strip-picker.js): the sections of the list (loose items first, then the
 * groups), the value kept or fallen back to when the items change, and type-ahead over mixed loose and grouped items.
 * The listbox itself is checked in the browser (test_map_picker.py for the maps, test_palette_picker.py for palettes).
 *
 * Run:  node --test annzarro/tests/js/strip-picker.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { sectionItems, settleValue, typeAheadIndex, footerShown } = await import('../../../static/js/ui/strip-picker.js');

const item = (value, group) => ({ value, name: value, ...(group ? { group } : {}) });
const MIXED = [item('Default'), item('Tol muted', 'Safe'), item('Classic', 'More'), item('Dataset'), item('Tol bright', 'Safe')];

test('loose items come first, then one section per group in order of first appearance', () => {
    const sections = sectionItems(MIXED);
    assert.deepEqual(sections.map((s) => s.label), ['', 'Safe', 'More']);
    assert.deepEqual(sections.map((s) => s.items.map((i) => i.value)), [['Default', 'Dataset'], ['Tol muted', 'Tol bright'], ['Classic']]);
});

test('no loose items: no empty section; no items: no sections', () => {
    assert.deepEqual(sectionItems([item('a', 'G')]).map((s) => s.label), ['G']);
    assert.deepEqual(sectionItems([]), []);
});

test('a group order lists the groups as given, whatever the item order', () => {
    const items = [item('x', 'Other'), item('y', 'Sequential'), item('z', 'Diverging')];
    assert.deepEqual(sectionItems(items, ['Sequential', 'Diverging', 'Other']).map((s) => s.label), ['Sequential', 'Diverging', 'Other']);
    assert.deepEqual(sectionItems([item('x', 'Other'), item('l')], ['Sequential']).map((s) => s.label), ['', 'Other']);
});

test('settleValue keeps the choice while an item has it, else falls to the first item shown', () => {
    assert.equal(settleValue(MIXED, 'Classic'), 'Classic');
    assert.equal(settleValue(MIXED, 'gone'), 'Default');
    assert.equal(settleValue([item('b', 'G'), item('a', 'G')], 'gone'), 'b');
    assert.equal(settleValue([item('b', 'G'), item('a')], 'gone'), 'a');       // the loose item is shown first
    assert.equal(settleValue([], 'x'), '');
});

test('type-ahead walks the display order across loose and grouped items', () => {
    const names = sectionItems(MIXED).flatMap((s) => s.items.map((i) => i.name));      // Default, Dataset, Tol muted, Tol bright, Classic
    assert.deepEqual(names, ['Default', 'Dataset', 'Tol muted', 'Tol bright', 'Classic']);
    assert.equal(typeAheadIndex(names, -1, 'c'), 4);
    assert.equal(typeAheadIndex(names, 4, 'c'), 4);            // only one C: stays
    assert.equal(typeAheadIndex(names, 0, 'd'), 1);            // the next D after Default
    assert.equal(typeAheadIndex(names, 1, 'd'), 0);            // wraps
    assert.equal(typeAheadIndex(names, 0, 'tol b'), 3);
    assert.equal(typeAheadIndex(names, 0, 'zz'), -1);
});

test('a folded group is a section that says so; its heading is one row however many entries it holds', () => {
    const items = [item('a'), { ...item('m1', 'Maps'), collapsed: true }, { ...item('m2', 'Maps'), collapsed: true }, item('b', 'Other')];
    const sections = sectionItems(items);
    assert.deepEqual(sections.map((s) => [s.label, !!s.collapsed, s.items.length]), [['', false, 1], ['Maps', true, 2], ['Other', false, 1]]);
});

test('the footer is shown only while a row carries the mark it explains', () => {
    assert.equal(footerShown([item('a'), item('b', 'G')]), false, 'the map picker has none: no row is marked');
    assert.equal(footerShown([item('a'), { ...item('b', 'G'), marked: true }]), true);
    assert.equal(footerShown([]), false);
});

test('a footer with a link is shown always, with or without a marked row or a legend', () => {
    assert.equal(footerShown([item('a')], true), true, 'the link to the guide is at the foot of every menu');
    assert.equal(footerShown([], true, false), true);
    assert.equal(footerShown([{ ...item('a'), marked: true }], false, false), false, 'a mark with no legend to explain it shows no footer');
});
