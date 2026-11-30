/**
 * H1: every method any menu can offer has a definition (aggregation-hover-082.md 3.1, 4). A method added to
 * STATISTIC_INFO, METHOD_INFO, the Count Plot's entries, SCALINGS, ROW_RULE or BINNING_METHODS without one fails here.
 *
 * Run:  node --test annzarro/tests/js/definitions-registry.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const defs = await import('../../../static/js/utils/definitions.js');
const { FAMILIES, definitionOf, methodList, CELLS } = defs;
globalThis.__defs = defs;
const { VOCABULARY } = await import('../../../static/js/utils/vocabulary.js');
const { MEASURE_STATS, SHARE_BASES } = await import('../../../static/js/utils/count-plot-model.js');

test('every id of every family has a short line, a formula and notes', () => {
    for (const [family, ids] of Object.entries(FAMILIES)) {
        for (const id of ids()) {
            const d = definitionOf(family, id);
            assert.ok(d.short.length > 0 && d.short.length <= 160, `${family}.${id} short: ${d.short.length} characters`);
            assert.match(d.short, /\.$/, `${family}.${id}: the short line ends with a period`);
            assert.ok(d.formula.length > 0, `${family}.${id} formula`);
            assert.ok(d.notes.length > 0, `${family}.${id} notes`);
            assert.doesNotMatch(d.text, /log2/, `${family}.${id} assumes a log base`);
        }
    }
});

test('no definition without an id', () => {
    for (const [family, table] of Object.entries(VOCABULARY.definitions)) {
        if (typeof table !== 'object') continue;
        const ids = new Set(FAMILIES[family]());
        for (const id of Object.keys(table)) assert.ok(ids.has(id), `definitions.${family}.${id} belongs to no menu`);
    }
});

test('the Count Plot offers only ids it defines: its measure statistics and its share bases', () => {
    for (const stat of MEASURE_STATS) assert.doesNotThrow(() => definitionOf('count', stat), `measure ${stat}`);
    for (const base of SHARE_BASES) assert.doesNotThrow(() => definitionOf('count', `share:${base}`), `share ${base}`);
});

test('an unknown id throws', () => {
    assert.throws(() => definitionOf('group', 'nope'), /No definition for group\.nope/);
    assert.throws(() => definitionOf('nope', 'mean'), /No definition/);
    assert.throws(() => methodList('nope'), /Unknown family/);
});

test('the same id means what its family says: mean of a group, of a score and of a bar', () => {
    assert.match(definitionOf('group', 'mean').short, /over the group's cells/);
    assert.match(definitionOf('group', 'mean', { cells: CELLS.table }).short, /over the table's cells/);
    assert.match(definitionOf('count', 'mean').short, /over the bar's cells/, 'a measure of a bar reads as the bar');
    assert.match(definitionOf('score', 'mean').short, /genes' values in the cell/);
});

test('the words that must stay exact (aggregation-hover-082.md 4, "pins")', () => {
    assert.match(definitionOf('group', 'zscore_mean').notes, /all cells of the dataset/);
    assert.match(definitionOf('score', 'zscore_mean').short, /all cells of the dataset/);
    assert.match(definitionOf('group', 'fraction_of_cells').notes, /Strictly above/);
    assert.match(definitionOf('group', 'sd').notes, /^Population SD/);
    assert.match(definitionOf('group', 'mean_expressing').notes, /^Drawn as 0/);
    assert.match(definitionOf('count', 'zscore').notes, /cells this plot counts/);
    assert.match(definitionOf('count', 'zscore').short, /all cells this plot counts/);
});

test('a family lists its ids in menu order with names, and symbols where it has them', () => {
    const stats = methodList('group');
    assert.deepEqual(stats.map((m) => m.value), FAMILIES.group());
    assert.equal(stats.find((m) => m.value === 'mean').name, 'Mean');
    assert.deepEqual(stats.find((m) => m.value === 'mean').symbol, { text: 'x', over: true });
    assert.ok(methodList('score').every((m) => m.symbol));
    assert.ok(methodList('scale').every((m) => !m.symbol && m.name));
});

test('a Cell Table\'s definitions never say group: the formula and the notes speak of the table\'s cells too', () => {
    const { FAMILIES, definitionOf, CELLS } = globalThis.__defs;
    for (const id of FAMILIES.group()) {
        const d = definitionOf('group', id, { cells: CELLS.table });
        assert.doesNotMatch(`${d.short} ${d.formula} ${d.notes}`.toLowerCase(), /group/, `group.${id}: ${d.text}`);
    }
    const z = definitionOf('group', 'zscore_mean', { cells: CELLS.table });
    assert.match(z.formula, /mean over the table's cells of clip/);
    const r = definitionOf('group', 'mean_vs_rest', { cells: CELLS.table });
    assert.match(r.formula, /sum_T\(x\) \/ n_T - sum_R\(x\) \/ n_R/);
    assert.match(r.notes, /^R: every other cell shown\./);
    assert.match(definitionOf('group', 'mean_vs_rest').notes, /every other cell that is shown and in a group/, 'a group keeps its words');
});
