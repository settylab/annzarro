/**
 * A grouping's factors as a consumer draws them (utils/grouping-factors.js): the views, a group's key, the levels a drawing has,
 * and the Cell-Gene Plot's strips made of them.
 *
 * Run:  node --test annzarro/tests/js/grouping-factors.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });
const F = await import('../../../static/js/utils/grouping-factors.js');
const { normalizeGrouping } = await import('../../../static/js/utils/cell-grouping.js');
const { groupLevelId } = await import('../../../static/js/utils/level-id.js');

const part = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });
const recipeOf = (...parts) => normalizeGrouping({ partitionings: parts }).recipe;
const READING = {
    partitionings: [
        { levels: ['c:B', 'c:T'], colors: { 'c:B': '#e41a1c', 'c:T': '#377eb8' } },
        { levels: ['c:Old', 'c:Young'] }
    ],
    groups: [{ key: ['c:B', 'c:Old'] }, { key: ['c:B', 'c:Young'] }, { key: ['c:T', 'c:Old'] }, { key: ['@small'] }]
};
const GREY = '#999999';

test('factorViews: one view per factor with its title, levels, a rename, and the colour of its levels', () => {
    const recipe = recipeOf(part('cell_type', { labels: { 'c:B': 'B lymphocyte' } }), part('age'));
    const views = F.factorViews(recipe, READING, { titleOf: () => undefined });
    assert.deepEqual(views.map((v) => v.title), ['cell_type', 'age']);
    assert.deepEqual(views.map((v) => v.index), [0, 1]);
    assert.deepEqual(views[0].levels, ['c:B', 'c:T']);
    assert.equal(views[0].labelOf('c:B'), 'B lymphocyte', 'a rename');
    assert.equal(views[0].labelOf('c:T'), 'T');
    assert.equal(views[1].labelOf('c:Old'), 'Old');
    assert.equal(views[0].colourOf('c:B'), '#e41a1c', "a column's own colour");
    assert.ok(views[1].colourOf('c:Old'), 'a palette step for a factor with no colours of its own');
    assert.notEqual(views[1].colourOf('c:Old'), views[1].colourOf('c:Young'));
    assert.equal(views[0].colourOf('@na'), null, 'a reserved level has none');
    assert.equal(F.factorViews(recipe, null).length, 0);
    assert.equal(F.factorViews(recipe, { groups: [] }).length, 0, 'a reply with no partitionings');
});

test('factorViews: `ordered` is the factor\'s own order, the engine\'s without one; colours and title come from the caller', () => {
    const recipe = recipeOf(part('cell_type'), part('age'));
    const order = { levels: [['c:T', 'c:B'], ['c:Young', 'c:Old']] };
    const colours = [new Map([['c:B', '#111111']]), new Map()];
    const views = F.factorViews(recipe, READING, { order, colours, titleOf: (s) => (s.key === 'age' ? 'Age group' : undefined) });
    assert.deepEqual(views[0].ordered, ['c:T', 'c:B']);
    assert.deepEqual(views[0].levels, ['c:B', 'c:T'], 'the engine order stays');
    assert.equal(views[1].title, 'Age group');
    assert.equal(views[0].colourOf('c:B'), '#111111');
    assert.equal(views[0].colourOf('c:T'), null, 'a level the given colours lack');
    assert.deepEqual(F.factorViews(recipe, READING)[0].ordered, ['c:B', 'c:T']);
});

test('keyOf reads a key from a group\'s id or a key, and nothing from a reserved id', () => {
    assert.deepEqual(F.keyOf(groupLevelId(['c:B', 'c:Old'])), ['c:B', 'c:Old']);
    assert.deepEqual(F.keyOf(['c:B']), ['c:B']);
    assert.equal(F.keyOf('@other'), null);
    assert.equal(F.keyOf('c:B'), null);
    assert.deepEqual(F.keyOf('g:["@small"]'), ['@small']);
});

test('isPath: a full key is a path; the small group, other and no value are not; a factor\'s own @na inside a key is', () => {
    const views = F.factorViews(recipeOf(part('cell_type'), part('age')), READING);
    assert.equal(F.isPath(['c:B', 'c:Old'], views), true);
    assert.equal(F.isPath(['c:B', '@na'], views), true, 'a group whose factor value is missing');
    assert.equal(F.isPath(['@small'], views), false);
    assert.equal(F.isPath(['@other'], views), false);
    assert.equal(F.isPath(['@na'], views), false);
    assert.equal(F.isPath(['c:B'], views), false, 'too short');
    assert.equal(F.isPath(null, views), false);
    const one = F.factorViews(recipeOf(part('cell_type')), READING);
    assert.equal(F.isPath(['c:B'], one), true);
    assert.equal(F.isPath(['@small'], one), false);
});

test('levelsPresent and legendOf list only the levels some key has, in the engine or the factor\'s order', () => {
    const views = F.factorViews(recipeOf(part('cell_type'), part('age')), READING, { order: { levels: [['c:T', 'c:B'], ['c:Young', 'c:Old']] } });
    const keys = [['c:B', 'c:Young'], ['@small'], null];
    assert.deepEqual(F.levelsPresent(views[0], keys), ['c:B']);
    assert.deepEqual(F.levelsPresent(views[1], keys), ['c:Young']);
    const all = [['c:B', 'c:Old'], ['c:T', 'c:Young']];
    assert.deepEqual(F.levelsPresent(views[0], all), ['c:B', 'c:T']);
    assert.deepEqual(F.levelsPresent(views[0], all, { ordered: true }), ['c:T', 'c:B']);
    assert.deepEqual(F.legendOf(views[0], all, GREY, { ordered: true }).map((e) => [e.id, e.label, e.colour]),
        [['c:T', 'T', '#377eb8'], ['c:B', 'B', '#e41a1c']]);
    assert.deepEqual(F.legendOf(views[0], [], GREY), []);
});

test('stripsOf: a strip per factor; the small group and a group with no key take the grey and no name', () => {
    const views = F.factorViews(recipeOf(part('cell_type'), part('age')), READING);
    const keys = READING.groups.map((g) => g.key);
    const strips = F.stripsOf(views, [keys[2], keys[0], keys[3], null], GREY);
    assert.deepEqual(strips.map((s) => s.title), ['cell_type', 'age']);
    assert.deepEqual(strips[0].colours, ['#377eb8', '#e41a1c', GREY, GREY]);
    assert.deepEqual(strips[0].levels, ['T', 'B', '', '']);
    assert.deepEqual(strips[1].levels, ['Old', 'Old', '', '']);
    assert.deepEqual(strips[0].legend, [{ label: 'B', colour: '#e41a1c' }, { label: 'T', colour: '#377eb8' }], 'the engine order, the levels drawn');
    assert.deepEqual(strips[1].legend.map((e) => e.label), ['Old']);
});

test('groupsAsLevels is made once per order', () => {
    const ord = { all: [{ key: ['c:B'], name: 'B', generated: 'B', colour: '#111111' }, { key: ['c:T'], name: 'T', generated: 'T', colour: null, off: true }] };
    const out = F.groupsAsLevels(ord);
    assert.equal(F.groupsAsLevels(ord), out);
    assert.deepEqual(out.order, [groupLevelId(['c:B']), groupLevelId(['c:T'])]);
    assert.deepEqual(out.off, [groupLevelId(['c:T'])]);
    assert.equal(out.names[groupLevelId(['c:B'])], 'B');
});
