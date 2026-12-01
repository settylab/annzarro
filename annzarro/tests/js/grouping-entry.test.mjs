/**
 * The `grouping` entry at the top level of a Cell Plot's source menu (grouping-top-level-082 T1): the pure rules of
 * static/js/utils/grouping-entry.js, the type menus that list the entry, and the rule that `grouping` is a menu word and is
 * never a stored type.
 *
 * Run:  node --test annzarro/tests/js/grouping-entry.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const panels = [];
globalThis.PanelManager = {
    getPanel: (id) => panels.find((p) => p.getId() === id) || null,
    getAllPanels: () => panels,
    getActivePanels: () => panels.filter((p) => p.open !== false)
};
const panel = (id, type, title, open = true) => ({ getId: () => id, getType: () => type, getTitle: () => title, open });

await import('../../../static/js/utils/cell-group-source.js');
await import('../../../static/js/utils/group-stat-source.js');
const E = await import('../../../static/js/utils/grouping-entry.js');
const A = await import('../../../static/js/utils/axis-aggregate.js');
const { typeChoices } = await import('../../../static/js/panels/plot-utilities/panel-ui-update.js');

const G = (id, title, open = true) => ({ id, title, open });
const lists = { groupings: [G('g1', 'Cell types'), G('g2', 'Cell types by age'), G('g3', 'Coarse', false)], tables: [G('t1', 'Table 1')] };

test('1. a Cell Plot row lists the grouping entry last; a Gene Plot row lists none', () => {
    assert.deepEqual(typeChoices('cells', ['color'], true).map((c) => c.value), ['none', 'obs', 'obsm', 'obsp', 'layer', 'grouping']);
    for (const axis of ['x', 'y', 'z']) assert.deepEqual(typeChoices('cells', [axis], true).map((c) => c.value), ['obs', 'obsm', 'obsp', 'layer', 'grouping']);
    assert.deepEqual(typeChoices('genes', ['x'], false).map((c) => c.value), ['var', 'varm', 'varp', 'layer']);
});

test('2. a grouping or table setting shows as `grouping`; the entry never yields a stored type `grouping`', () => {
    const use = { grouping: true };
    assert.equal(A.displayTypeIn({ type: 'cell-group', key: 'g1' }, use), 'grouping');
    assert.equal(A.displayTypeIn({ type: 'table', key: 't1' }, use), 'grouping');
    assert.equal(A.displayTypeIn({ type: 'obs', key: 'x' }, use), 'obs');
    for (const value of ['cell-group:g1', 'table:t1', E.NEW_GROUPING, 'grouping', '', null, undefined]) {
        const picked = E.parseEntry(value);
        if (picked && !picked.make) assert.notEqual(E.settingFromEntry(picked).type, 'grouping');
    }
    assert.deepEqual(E.settingFromEntry({ type: 'cell-group', key: 'g1' }), { type: 'cell-group', key: 'g1', column: '' });
    // entering the entry writes the provider's type
    const s = { type: 'obs', key: 'cell_type', column: '', history: {} };
    assert.equal(E.enter(s, lists).type, 'cell-group');
    assert.equal(s.type, 'cell-group');
    assert.equal(s.key, 'g1');
});

test('3. the list: the order made, closed marked, a held missing id once as deleted, New grouping last, tables only where taken', () => {
    const make = (setting, tablesOn) => E.groupingContent(setting, { ...lists, tablesOn });
    const plain = make({ type: 'cell-group', key: 'g2' }, false);
    assert.deepEqual(plain.sections.map((s) => s.heading), ['Cell groupings']);
    assert.deepEqual(plain.sections[0].entries.map((e) => e.text), ['Cell types', 'Cell types by age', 'Coarse (closed)']);
    assert.equal(plain.chosen, 'cell-group:g2');
    assert.deepEqual(plain.loose, []);
    assert.equal(plain.tail.length, 1);
    assert.equal(plain.tail[0].value, E.NEW_GROUPING);
    assert.equal(plain.tail[0].text, 'New grouping…');
    const withTables = make({ type: 'cell-group', key: 'g1' }, true);
    assert.deepEqual(withTables.sections.map((s) => s.heading), ['Cell groupings', 'Cell tables']);
    // a grouping gone but still held: once, loose, marked
    const gone = make({ type: 'cell-group', key: 'gx', label: 'Old one' }, false);
    assert.deepEqual(gone.loose, [{ value: 'cell-group:gx', text: 'Old one (deleted)' }]);
    // none chosen yet: "Choose a grouping", not selectable
    const none = make({ type: 'cell-group', key: '' }, false);
    assert.deepEqual(none.loose, [{ value: '', text: 'Choose a grouping', disabled: true }]);
    // a table setting on a row that takes no tables is held as deleted rather than listed
    assert.equal(make({ type: 'table', key: 't1', label: 'Table 1' }, false).loose[0].text, 'Table 1 (deleted)');
});

test('4. firstFor takes the last grouping, else the first; with none, an empty grouping', () => {
    assert.deepEqual(E.firstFor({ 'cell-group': { key: 'g2' } }, lists), { type: 'cell-group', key: 'g2' });
    assert.deepEqual(E.firstFor({ 'cell-group': { key: 'gone' } }, lists), { type: 'cell-group', key: 'g1' });
    assert.deepEqual(E.firstFor({}, { groupings: [], tables: [G('t1', 'T')], tablesOn: true }), { type: 'table', key: 't1' });
    assert.deepEqual(E.firstFor({}, { groupings: [], tables: [G('t1', 'T')], tablesOn: false }), { type: 'cell-group', key: '' });
    assert.deepEqual(E.firstFor(undefined, { groupings: [] }), { type: 'cell-group', key: '' });
});

test('5. pick remembers what the row held, takes the choice, and refuses a table where the row takes none', () => {
    const s = { type: 'cell-group', key: 'g1', column: '', label: 'x', history: {} };
    assert.deepEqual(E.pick(s, 'cell-group:g2'), { type: 'cell-group', key: 'g2' });
    assert.deepEqual({ type: s.type, key: s.key, column: s.column }, { type: 'cell-group', key: 'g2', column: '' });
    assert.equal(s.label, undefined, 'nothing of the old source outlives it');
    assert.equal(s.history['cell-group'].key, 'g1');
    assert.equal(E.pick(s, 'table:t1', { tablesOn: false }), null);
    assert.equal(s.key, 'g2', 'a refused pick changes nothing');
    assert.deepEqual(E.pick(s, 'table:t1', { tablesOn: true }), { type: 'table', key: 't1' });
    assert.equal(E.pick(s, 'garbage'), null);
    // New grouping…
    const made = E.pick(s, E.NEW_GROUPING, { make: () => ({ type: 'cell-group', key: 'gNew' }) });
    assert.equal(made.key, 'gNew');
    assert.equal(made.made, true);
    assert.equal(s.key, 'gNew');
    assert.equal(E.pick(s, E.NEW_GROUPING, { make: () => null }), null);
});

test('6. the provider hands the entry the page\'s panels; a row with no tables lists none', () => {
    panels.push(panel('cell-grouping-A', 'cell-grouping', 'Cell types'), panel('cell-grouping-B', 'cell-grouping', 'Age', false), panel('cell-table-T', 'cell-table', 'Table 1'));
    const entry = A.groupingEntry();
    const cellPlot = entry.content(null, { tables: false });
    assert.deepEqual(cellPlot.sections.map((s) => s.heading), ['Cell groupings']);
    assert.deepEqual(cellPlot.sections[0].entries.map((e) => e.text), ['Cell types', 'Age (closed)']);
    const count = entry.content(null, { tables: true });
    assert.deepEqual(count.sections.map((s) => s.heading), ['Cell groupings', 'Cell tables']);
    assert.deepEqual(entry.first({}, { tables: false }), { type: 'cell-group', key: 'cell-grouping-A' });
});

test('7. a Cell Plot lists no grouping under layer; a Gene Plot still does', () => {
    panels.length = 0;
    const headings = (consumer, skip) => A.setSections(consumer, ['x'], false, skip).map((s) => s.heading);
    assert.ok(!headings('cell-plot', true).includes('Cell groupings'));
    assert.ok(headings('gene-plot', false).includes('Cell groupings'));
});
