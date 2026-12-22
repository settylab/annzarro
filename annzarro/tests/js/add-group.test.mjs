/**
 * Add group and the bulk menu, without a page (panels/cell-grouping/add-group.js, bulk-actions.js; 0.8.2 UX 2.6, 2.7): what a
 * factor offers, how a typed value is read and warned about, the status box for every state, Freeze all within the room the
 * group limit leaves, and the counts the questions of All groups ▾ state.
 *
 * Run:  node --test annzarro/tests/js/add-group.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const AG = await import('../../../static/js/panels/cell-grouping/add-group.js');
const BA = await import('../../../static/js/panels/cell-grouping/bulk-actions.js');
const ORDER = await import('../../../static/js/utils/grouping-order.js');
const CG = await import('../../../static/js/utils/cell-grouping.js');
const GC = await import('../../../static/js/utils/grouping-colours.js');

const obs = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });

function world(raw, parts, groups) {
    const recipe = CG.normalizeGrouping({ version: 1, ...raw }).recipe;
    const reply = { n_shown: 100, partitionings: parts.map((p) => ({ counts: p.levels.map(() => null), ...p })), groups: groups.map(([key, n]) => ({ key, n })) };
    const generated = CG.generatedGroupNames(recipe, reply);
    const names = CG.groupNames(recipe, reply);
    const colours = GC.groupingColours(recipe, reply, generated);
    return { recipe, reply, ord: ORDER.groupingOrder(recipe, reply, names, { generated, colours }) };
}

test('a categorical column offers its levels and a typed value; with a kept list it offers none and says it has one', () => {
    const w = world({ partitionings: [obs('cell_type')] }, [{ levels: ['c:B cell', 'c:T cell', '@other'] }], [[['c:B cell'], 5]]);
    const c = AG.factorChoices(w.recipe, w.reply, 0);
    assert.deepEqual(c.options.map((o) => o.label), ['B cell', 'T cell', 'cell_type other']);
    assert.deepEqual([c.typed, c.numeric, c.kept], [true, false, false]);
    const k = world({ partitionings: [obs('cell_type', { levels: ['c:B cell'], rest: 'other' })] }, [{ levels: ['c:B cell', '@other'] }], [[['c:B cell'], 5]]);
    const kc = AG.factorChoices(k.recipe, k.reply, 0);
    assert.deepEqual([kc.typed, kc.kept], [false, true]);
});

test('a binned factor, a boolean and a table take no typed value; a renamed level shows its name', () => {
    const binned = world({ partitionings: [{ source: { type: 'obs', key: 'n' }, binning: { method: 'categories' } }] }, [{ levels: ['bin:0', 'bin:1'], edges: [1, 2] }], [[['bin:0'], 5]]);
    assert.equal(AG.factorChoices(binned.recipe, binned.reply, 0).typed, false);
    const bool = world({ partitionings: [obs('flag')] }, [{ levels: ['c:false', 'c:true'], boolean: true }], [[['c:true'], 5]]);
    assert.equal(AG.factorChoices(bool.recipe, bool.reply, 0).typed, false);
    const table = world({ partitionings: [{ source: { type: 'table', key: 't1' } }] }, [{ levels: ['@in', '@out'] }], [[['@in'], 5]]);
    assert.deepEqual(AG.factorChoices(table.recipe, table.reply, 0).options.map((o) => o.id), ['@in', '@out']);
    const named = world({ partitionings: [obs('x', { labels: { 'c:a': 'Alpha' } })] }, [{ levels: ['c:a'] }], [[['c:a'], 5]]);
    assert.equal(AG.factorChoices(named.recipe, named.reply, 0).options[0].label, 'Alpha');
});

test('a column whose categories are numbers is read as numbers', () => {
    const w = world({ partitionings: [obs('cluster')] }, [{ levels: ['c:1', 'c:2', 'c:10'] }], [[['c:1'], 5]]);
    assert.equal(AG.factorChoices(w.recipe, w.reply, 0).numeric, true);
    const text = world({ partitionings: [obs('x')] }, [{ levels: ['c:1', 'c:a'] }], [[['c:1'], 5]]);
    assert.equal(AG.factorChoices(text.recipe, text.reply, 0).numeric, false);
    const odd = world({ partitionings: [obs('x')] }, [{ levels: ['c:01', 'c:2'] }], [[['c:01'], 5]]);
    assert.equal(AG.factorChoices(odd.recipe, odd.reply, 0).numeric, false, 'c:01 is not the canonical text of a number');
});

test('the typed text: read as text, with a space at the start or end, as a number, refused, and nothing typed', () => {
    const t = (text, o = {}) => AG.typedReading(text, { numeric: false, factor: 'cluster', ...o });
    assert.deepEqual(t('Plasmablast'), { id: 'c:Plasmablast', line: 'Read as the text "Plasmablast".', warn: false, spaces: false, refused: false, empty: false });
    assert.equal(t('S7 ').line, 'Read as the text "S7 ", with a space at the end.');
    assert.equal(t(' S7').line, 'Read as the text " S7", with a space at the start.');
    assert.equal(t(' S7 ').line, 'Read as the text " S7 ", with a space at the start and at the end.');
    assert.deepEqual([t('S7 ').warn, t('S7 ').spaces, t('S7 ').id], [true, true, 'c:S7 ']);
    assert.equal(t('3.0', { numeric: true }).line, 'Read as the number 3.');
    assert.equal(t('3.0', { numeric: true }).id, 'c:3');
    assert.equal(t('1e3', { numeric: true }).id, 'c:1000');
    assert.equal(t('12345678901234567890', { numeric: true }).id, 'c:12345678901234567890');
    const bad = t('three', { numeric: true });
    assert.deepEqual([bad.id, bad.line, bad.refused, bad.warn], [null, 'cluster holds numbers. Enter a number.', true, true]);
    assert.equal(t('').empty, true);
});

test('the status box: no level yet, a refused value, new, existing with cells, existing empty, and the group limit', () => {
    const w = world({ partitionings: [obs('x')], order: { mode: 'manual', anchors: [{ key: ['c:Empty'], after: null }] } }, [{ levels: ['c:A', 'c:B'] }], [[['c:A'], 5], [['c:B'], 4]]);
    assert.deepEqual(AG.addStatus([null], false, w.ord), { text: 'Choose a level for each factor.', enabled: false, exists: null });
    assert.equal(AG.addStatus(['c:A'], true, w.ord).text, 'Choose a level for each factor.');
    const fresh = AG.addStatus(['c:New'], false, w.ord);
    assert.deepEqual([fresh.text, fresh.enabled], ['New group, 0 cells. It shows as a zero bar until cells have these levels.', true]);
    const have = AG.addStatus(['c:A'], false, w.ord);
    assert.deepEqual([have.text, have.enabled, have.exists.index], ['This group exists: A, 5 cells.', false, 0]);
    assert.equal(AG.addStatus(['c:Empty'], false, w.ord).text, 'This group exists: Empty, 0 cells.');
    const cap = CG.GROUPING_LIMITS.groups;
    const levels = Array.from({ length: cap }, (_, i) => `c:${i}`);
    const full = world({ partitionings: [obs('x')] }, [{ levels }], levels.map((id) => [[id], 1]));
    assert.equal(AG.addStatus(['c:new'], false, full.ord).text, `A grouping holds up to ${cap.toLocaleString('en-US')} groups. Drop one first.`);
});

test('freezeAll stops at the room it is given, and the room is what the group limit leaves', () => {
    const w = world({ partitionings: [obs('x')], groupOverrides: [{ name: 'K', key: ['c:K'], label: 'k' }] }, [{ levels: ['c:A', 'c:B', 'c:C'] }],
        [[['c:A'], 5], [['c:B'], 4], [['c:C'], 3]]);
    // 0.8.2: the entry K (a name only, 0 cells) is a record with a part still automatic: it is frozen whatever the room, and the room
    // is for the rows that have no record at all
    assert.equal(ORDER.freezeAll(w.recipe, w.ord).count, 4);
    const two = ORDER.freezeAll(w.recipe, w.ord, 2);
    assert.equal(two.count, 3);
    assert.deepEqual(two.patch.groupOverrides.filter((o) => o.name !== 'K').map((o) => o.name), ['A', 'B']);
    assert.equal(ORDER.freezeAll(w.recipe, w.ord, 0).count, 1, 'K alone');
    assert.equal(BA.freezeRoom(w.recipe), CG.GROUPING_LIMITS.groups - 1);
    assert.equal(BA.freezeRoom({}), CG.GROUPING_LIMITS.groups);
});

test('the counts the questions state: saved groups, empty ones among them, and the data levels that stay', () => {
    const w = world({ partitionings: [obs('x')], order: { mode: 'manual', anchors: [{ key: ['c:Gone'], after: null }] }, groupOverrides: [{ name: 'A', key: ['c:A'], label: 'a' }] },
        [{ levels: ['c:A', 'c:B', 'c:Unused'], categories: ['c:A', 'c:B', 'c:Unused'] }], [[['c:A'], 5], [['c:B'], 4]]);
    assert.deepEqual(BA.savedCounts(w.ord), { saved: 2, empty: 1 });
    assert.equal(BA.dataLevelsLeft(w.recipe, w.ord), 1, 'the data\'s unused category is derived and stays');
    const two = world({ partitionings: [obs('x'), obs('y')] }, [{ levels: ['c:A'] }, { levels: ['c:1'] }], [[['c:A', 'c:1'], 5]]);
    assert.equal(BA.dataLevelsLeft(two.recipe, two.ord), 0);
});

test('bulkItems: the menu as a list of descriptors with its counts, separators and the reasons it is off', () => {
    const w = world({ partitionings: [obs('x')] }, [{ levels: ['c:A', 'c:B'] }], [[['c:A'], 5], [['c:B'], 4]]);
    const items = BA.bulkItems(w.recipe, w.ord, { question() {}, run() {}, freezeNow() {} });
    assert.deepEqual(items.map((i) => i.id || 'sep'), ['freeze', 'turn-on', 'sep', 'names', 'colors', 'order', 'all', 'sep', 'empty']);
    const by = Object.fromEntries(items.filter((i) => i.id).map((i) => [i.id, i]));
    assert.deepEqual([by.freeze.label, by.freeze.enabled], ['Freeze all (2)', true]);
    assert.deepEqual([by.names.label, by.names.enabled, by.names.off], ['Reset group names (0)', false, 'No group has a saved name']);
    assert.equal(by.empty.off, 'No empty group has anything saved');
    assert.deepEqual([by['turn-on'].label, by['turn-on'].enabled, by['turn-on'].off], ['Turn all groups on (0)', false, 'No group is off']);
});
