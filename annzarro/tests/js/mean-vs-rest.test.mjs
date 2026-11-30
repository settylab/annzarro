/**
 * "Mean difference vs. rest" of the Cell-Gene Plot (A5 P1): the numbers against NumPy (tests/data/golden/mean_vs_rest.json, written by
 * tests/data/make_mean_vs_rest_golden.py from the cells, never from the moments), the groups it is given (the Cell-Gene Plot gives it the groups that are on), the counts of each side and the few-cells rule.
 *
 * Run:  node --test annzarro/tests/js/mean-vs-rest.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const golden = JSON.parse(fs.readFileSync(path.join(here, '..', 'data', 'golden', 'mean_vs_rest.json'), 'utf8'));
const M = await import('../../../static/js/utils/cell-gene-model.js');
const EPS = 2.220446049250313e-16;

const flat = (rows) => Float64Array.from(rows.flat());
const byName = (name) => golden.cases.find((c) => c.name === name);

/** The bound of design 1.1: 1e-9 of the value, and what subtracting a group from the universe costs. */
function bound(moments, G, g, value) {
    let n = 0;
    let s = 0;
    for (let k = 0; k < G; k++) { n += moments[k * 5]; s += moments[k * 5 + 1]; }
    const mu = n ? s / n : 0;
    const nG = moments[g * 5];
    const mG = nG ? moments[g * 5 + 1] / nG : 0;
    const rest = n - nG;
    return 1e-9 * Math.abs(value) + (rest > 0 ? 8 * EPS * (Math.abs(mu) + Math.abs(mG)) * n / rest : 0) + 1e-12;
}

test('the golden file has every case the design names', () => {
    const names = golden.cases.map((c) => c.name);
    for (const need of ['plain', 'nan_and_all_zero_rest', 'gene_zero_in_the_rest', 'group_of_one_cell', 'rest_of_one_cell',
        'one_group_holds_every_grouped_cell', 'group_with_no_cells_in_the_reply', 'many_cells_in_no_group', 'shifted_mean_1e6']) {
        assert.ok(names.includes(need), need);
    }
    assert.equal(golden.cells, 2000);
});

test('mean_vs_rest equals NumPy for every gene and group of every case, NaN exactly where NumPy has no value', () => {
    let checked = 0;
    // the cases with groups off are drawn through narrowMoments, below
    for (const c of golden.cases.filter((k) => !k.off)) {
        c.moments.forEach((gene, j) => {
            const moments = flat(gene);
            const got = M.statisticColumn('mean_vs_rest', moments, c.groups);
            assert.equal(got.length, c.groups);
            for (let g = 0; g < c.groups; g++) {
                const want = c.expected[j][g];
                if (want === null) { assert.ok(Number.isNaN(got[g]), `${c.name} gene ${j} group ${g}: NaN, got ${got[g]}`); continue; }
                assert.ok(Math.abs(got[g] - want) <= bound(moments, c.groups, g, want), `${c.name} gene ${j} group ${g}: ${got[g]} vs ${want}`);
                checked++;
            }
        });
    }
    assert.ok(checked > 200, `${checked} values compared`);
});

test('cells in no group are not in the rest: the universe is the groups of the reply', () => {
    const c = byName('many_cells_in_no_group');
    assert.ok(c.ungrouped > 800);
    const moments = flat(c.moments[0]);
    let n = 0;
    for (let g = 0; g < c.groups; g++) n += moments[g * 5];
    assert.equal(n, c.sizes.reduce((a, b) => a + b, 0), 'the moments hold the grouped cells only');
    const got = M.statisticColumn('mean_vs_rest', moments, c.groups);
    assert.ok(Math.abs(got[0] - c.expected[0][0]) < 1e-9);
});

test('a group holding every grouped cell has no rest: every value is NaN', () => {
    const c = byName('one_group_holds_every_grouped_cell');
    for (const gene of c.moments) assert.ok(Number.isNaN(M.statisticColumn('mean_vs_rest', flat(gene), 1)[0]));
});

test('the rest is the other groups of the moments given: leaving a group out changes the value', () => {
    const c = byName('plain');
    const j = 0;
    const all = flat(c.moments[j]);
    const full = M.statisticColumn('mean_vs_rest', all, c.groups);
    for (let g = 0; g < c.groups; g++) assert.ok(Math.abs(full[g] - c.expected[j][g]) <= bound(all, c.groups, g, c.expected[j][g]), `group ${g}`);
    // the same moments with one other group left out (what summing over the drawn groups only would do) gives another number
    const drop = 3;
    const kept = [];
    for (let g = 0; g < c.groups; g++) if (g !== drop) kept.push(...c.moments[j][g]);
    const narrowed = M.statisticColumn('mean_vs_rest', Float64Array.from(kept), c.groups - 1);
    assert.notEqual(narrowed[0], full[0], 'dropping a group from the rest changes the value of another group');
    assert.ok(Math.abs(narrowed[0] - full[0]) > 1e-6);
    assert.ok(Math.abs(narrowed[0] - c.expected[j][0]) > 1e-6, 'and no longer equals NumPy over the whole universe');
});

test('restCounts: the cells of each group and of its rest', () => {
    const c = byName('plain');
    const moments = flat(c.moments[0]);
    const { n, rest } = M.restCounts(moments, c.groups);
    const total = c.sizes.reduce((a, b) => a + b, 0);
    assert.deepEqual(Array.from(n), c.sizes);
    assert.deepEqual(Array.from(rest), c.sizes.map((s) => total - s));
});

test('fewCells: groups where the group or its rest has fewer than the threshold cells, 0 cells excepted', () => {
    const moments = Float64Array.from([5, 0, 0, 0, 0, 40, 0, 0, 0, 0, 0, 0, 0, 0, 0, 3, 0, 0, 0, 0, 100, 0, 0, 0, 0]);
    // groups of 5, 40, 0, 3 and 100 cells
    assert.deepEqual(M.fewCells(moments, 5, 10), [0, 3]);
    // over the moments given: a group that is off is not among them
    const small = Float64Array.from([50, 0, 0, 0, 0, 5, 0, 0, 0, 0]);
    assert.deepEqual(M.fewCells(small, 2, 10), [0, 1], 'the rest of the big group is 5 cells');
    assert.deepEqual(M.fewCells(small.slice(0, 5), 1, 10), [], 'group 1 off: the big group has no rest, so no few-cells note');
    assert.deepEqual(M.fewCells(small, 2, 4), []);
});

test('statisticColumn takes mean_vs_rest as a known statistic and a group of the reply alone has no value', () => {
    const one = Float64Array.from([10, 20, 0, 0, 0]);
    assert.ok(Number.isNaN(M.statisticColumn('mean_vs_rest', one, 1)[0]));
    assert.throws(() => M.statisticColumn('nope', one, 1), /unknown statistic/);
});

// --- where the statistic is listed, how it is drawn and named ---------------------------------------------------------

const GS = await import('../../../static/js/utils/group-statistics.js');
const { VOCABULARY } = await import('../../../static/js/utils/vocabulary.js');
const SYM = await import('../../../static/js/utils/aggregation-symbols.js');
const GM = await import('../../../static/js/utils/group-stat-model.js');
const { definitionOf, CELLS } = await import('../../../static/js/utils/definitions.js');
const CP = await import('../../../static/js/utils/count-plot-model.js');
const { normalizeCellGene } = await import('../../../static/js/panels/cell-gene/sections.js');

test('the menus list it after Mean, graded as Mean is, with its definition and unit', () => {
    const ids = GS.STATISTIC_INFO.map((m) => m.value);
    assert.deepEqual(ids.slice(0, 3), ['zscore_mean', 'mean', 'mean_vs_rest']);
    const info = GS.STATISTIC_INFO[2];
    assert.deepEqual([info.label, info.menu, info.unit, info.needs], ['Mean difference vs. rest', 'mean difference vs. rest', 'layer units', []]);
    const said = definitionOf('group', 'mean_vs_rest');
    assert.match(said.short, /mean over the group's cells minus the mean over all other grouped cells \(the rest\)/);
    assert.match(said.notes, /log fold change in that layer's own log base/);
    assert.equal(GS.statisticGrade('mean_vs_rest', 'counts', 'counts').grade, 'warn');
    assert.equal(GS.statisticGrade('mean_vs_rest', 'counts', 'counts').code, 'depth');
    assert.equal(GS.statisticGrade('mean_vs_rest', 'logged', 'log').grade, 'ok');
    assert.equal(GS.statisticGrade('mean_vs_rest', 'X', 'signed').grade, 'ok', 'a signed layer is no obstacle');
    assert.match(definitionOf('group', 'mean_vs_rest', { cells: CELLS.table }).short, /mean over the table's cells minus the mean over all other cells shown \(the rest\)/);
});

test('Color and Height list it enabled; Size, the Count Plot, the Gene Plot and a table\'s cells list it disabled with their sentences', () => {
    const W = VOCABULARY.cellGene.vsRestCannot;
    const kinds = { logged: 'log' };
    const entry = (consumer) => GS.statisticChoices({ layer: 'logged', kinds, consumer }).find((e) => e.value === 'mean_vs_rest');
    for (const consumer of ['color', 'height', undefined]) assert.equal(entry(consumer).disabled, false, String(consumer));
    assert.deepEqual([entry('size').disabled, entry('size').title], [true, W.size]);
    assert.deepEqual([entry('count-plot').disabled, entry('count-plot').title], [true, W.countPlot]);
    assert.deepEqual([entry('genes').disabled, entry('genes').title], [true, W.genes]);
    // z-score mean keeps its own reason where both apply (the Gene Plot on a layout it cannot read)
    const genes = GS.statisticChoices({ layer: 'logged', kinds, consumer: 'genes', layout: 'coo' });
    assert.notEqual(genes.find((e) => e.value === 'zscore_mean').title, W.genes);
    assert.equal(genes.find((e) => e.value === 'mean_vs_rest').title, W.genes);
    // a Gene Plot setting that holds it is marked, as an unavailable statistic is
    const menu = GM.statMenu({ stat: 'mean_vs_rest', layer: 'logged' }, kinds, { logged: 'csc' });
    assert.ok(menu.options.find((o) => o.value === 'mean_vs_rest').text.includes('not available'));
    assert.throws(() => GM.statValues('mean_vs_rest', new Float64Array(10), 2), /rest of the group/);
    assert.ok(!CP.MEASURE_STATS.includes('mean_vs_rest'), 'the Count Plot\'s own measure list leaves it out');
});

test('the symbol is Δ with the bar over the x only, and every other symbol is as it was', () => {
    assert.deepEqual(SYM.STAT_SYMBOLS.mean_vs_rest, { text: 'Δx', over: true, lead: 1 });
    assert.deepEqual(SYM.STAT_SYMBOLS.mean, { text: 'x', over: true });
    assert.deepEqual(Object.keys(SYM.STAT_SYMBOLS), GS.STATISTIC_INFO.map((m) => m.value));
    assert.equal(SYM.MEASURE_SYMBOLS.mean_vs_rest, SYM.STAT_SYMBOLS.mean_vs_rest);
});

test('its name and the sentences of the strip are the vocabulary\'s', () => {
    const W = VOCABULARY.cellGene;
    assert.equal(W.statistic.mean_vs_rest, 'Mean difference vs. rest');
    assert.equal(W.vsRest.fewTag, 'Few cells');
    assert.equal(W.vsRest.few('HSC', 3), "'HSC' has 3 cells. A difference against so few cells mostly shows those cells.");
    assert.equal(W.vsRest.fewRest('HSC', 4), "The rest of 'HSC' has 4 cells. A difference against so few cells mostly shows those cells.");
    assert.equal(W.vsRest.fewMany(3, 10), '3 groups have fewer than 10 cells, in the group or in its rest. Their differences mostly show those cells.');
    assert.equal(W.vsRest.noRestTag, 'No rest');
    assert.equal(W.vsRest.noRest('All'), "'All' holds every grouped cell, so there is nothing to compare it with.");
    assert.equal(W.vsRest.whatRest(61, 'Grouping 1'), "The rest is all 61 other groups of 'Grouping 1', not only the other levels of one factor.");
    assert.equal(W.vsRestCannot.size, 'Mean difference vs. rest is signed; dot size cannot show a sign. Use it for Color.');
});

test('a one-row section: the rule is the mean of the genes\' differences, and with down genes the difference of the score\'s group means', () => {
    assert.deepEqual(M.rowRule('mean_vs_rest'), { plan: 'rows', how: 'rows_mean', downScore: 'mean', ownScale: false });
    assert.deepEqual(M.rowRule('mean_vs_rest', { down: 2 }), { plan: 'score', method: 'mean', ownScale: false, downMean: true });
    const a = byName('plain');
    const two = M.combineRows('rows_mean', 'mean_vs_rest', [flat(a.moments[0]), flat(a.moments[1])], a.groups);
    for (let g = 0; g < a.groups; g++) {
        const want = (a.expected[0][g] + a.expected[1][g]) / 2;
        assert.ok(Math.abs(two[g] - want) <= 1e-9 * Math.abs(want) + 1e-9, `group ${g}`);
    }
    assert.equal(M.scalingGrade('z_pooled', 'mean_vs_rest').ok, true, 'every Scale stays offered');
    assert.equal(M.scalingGrade('var', 'mean_vs_rest').ok, true);
});

test('a plot may hold it for Color and Height and keeps it through normalising', () => {
    const cfg = normalizeCellGene({ color: { stat: 'mean_vs_rest', layer: 'X' }, height: { stat: 'mean_vs_rest', layer: 'X' } });
    const config = cfg.config || cfg;
    assert.equal(config.color.stat, 'mean_vs_rest');
    assert.equal(config.height.stat, 'mean_vs_rest');
});

// --- the strip's words -----------------------------------------------------------------------------------------------

const ST = await import('../../../static/js/panels/cell-gene/states.js');
const reply = (counts) => counts.map((n, i) => ({ key: [`c:g${i}`], n }));
const notes = (counts, over = {}) => ST.vsRestNotes({ stats: ['mean_vs_rest'], groups: reply(counts), names: counts.map((_, i) => `G${i}`), threshold: 10, factors: 1, title: 'Grouping 1', ...over });

test('Few cells: one group, the rest of one group, several; and nothing when both sides are large', () => {
    assert.equal(notes([500, 300, 40]).few, null);
    const one = notes([500, 300, 3]).few;
    assert.deepEqual([one.text, one.severity], ['Few cells', 'warning']);
    assert.equal(one.title, "'G2' has 3 cells. A difference against so few cells mostly shows those cells.");
    const rest = notes([4, 5]).few;
    assert.equal(rest.title, '2 groups have fewer than 10 cells, in the group or in its rest. Their differences mostly show those cells.');
    const hidden = notes([6000, 4]).few;
    assert.equal(hidden.title, "2 groups have fewer than 10 cells, in the group or in its rest. Their differences mostly show those cells.");
    const several = notes([500, 3, 4]).few;
    assert.equal(several.title, '3 groups have fewer than 10 cells, in the group or in its rest. Their differences mostly show those cells.');
});

test('Few cells names the rest when only the rest is small', () => {
    const only = ST.vsRestNotes({ stats: ['mean_vs_rest'], groups: reply([6, 100, 0]), names: ['A', 'B', 'C'], threshold: 5, factors: 1, title: 'G' });
    assert.equal(only.few, null, 'group of 6 and a rest of 100 are both over 5');
    const rest = ST.vsRestNotes({ stats: ['mean_vs_rest'], groups: reply([100, 4]), names: ['A', 'B'], threshold: 5, factors: 1, title: 'G' });
    assert.equal(rest.few.title.includes('2 groups'), true, 'both groups: A has a rest of 4, B has 4 cells');
    const lone = ST.vsRestNotes({ stats: ['mean_vs_rest'], groups: reply([100, 4, 100]), names: ['A', 'B', 'C'], threshold: 5, factors: 1, title: 'G' });
    assert.equal(lone.few.title, "'B' has 4 cells. A difference against so few cells mostly shows those cells.");
});

test('No rest: exactly one group has cells', () => {
    const n = notes([120, 0, 0]);
    assert.deepEqual([n.noRest.text, n.noRest.title], ['No rest', "'G0' holds every grouped cell, so there is nothing to compare it with."]);
    assert.equal(notes([120, 5]).noRest, null);
    assert.equal(notes([0, 0]).noRest, null, 'no cell at all is another state');
});

test('the rest is named when the grouping has two or more factors', () => {
    assert.equal(notes([50, 60, 70]).rest, null);
    assert.equal(notes([50, 60, 70], { factors: 2 }).rest, "The rest is all 2 other groups of 'Grouping 1', not only the other levels of one factor.");
    assert.equal(notes([50, 60, 0, 70], { factors: 2 }).rest, "The rest is all 2 other groups of 'Grouping 1', not only the other levels of one factor.", 'a group with no cell is not a group of the rest');
});

test('nothing is said when neither Color nor Height is the statistic', () => {
    const n = ST.vsRestNotes({ stats: ['mean', undefined], groups: reply([3, 5]), names: ['A', 'B'], threshold: 10, factors: 2, title: 'G' });
    assert.deepEqual(n, { few: null, noRest: null, rest: null });
    assert.notEqual(ST.vsRestNotes({ stats: ['mean', 'mean_vs_rest'], groups: reply([3, 5]), names: ['A', 'B'], threshold: 10, factors: 1, title: 'G' }).few, null);
});

// --- groups turned off (group-off-rev3-082.md S2c-v) ----------------------------------------------------------------

const { drawnGroups, narrowMoments } = await import('../../../static/js/utils/drawn-groups.js');
const ordOf = (groups, off) => ({ all: Array.from({ length: groups }, (_, i) => ({ index: i, off: off.includes(i), small: false })), groups: Int32Array.from({ length: groups }, (_, i) => i) });

for (const c of golden.cases.filter((k) => k.off)) {
    test(`vs rest with groups off, through narrowMoments: ${c.name}`, () => {
        const map = drawnGroups(ordOf(c.groups, c.off), Array.from({ length: c.groups }, () => ({})));
        assert.equal(map.count, c.groups - c.off.length);
        for (let j = 0; j < c.moments.length; j++) {
            const narrowed = narrowMoments(flat(c.moments[j]), map);
            const col = M.statisticColumn('mean_vs_rest', narrowed, map.count);
            for (let d = 0; d < map.count; d++) {
                const g = map.index[d];
                const want = c.expected[j][g];
                if (want === null) { assert.ok(Number.isNaN(col[d]), `gene ${j} group ${g} has no value`); continue; }
                assert.ok(Math.abs(col[d] - want) <= bound(narrowed, map.count, d, want), `gene ${j} group ${g}: ${col[d]} vs ${want}`);
            }
            // the full-width moments would give the old value: the off group's cells are in the universe
            if (c.off.length) {
                const wide = M.statisticColumn('mean_vs_rest', flat(c.moments[j]), c.groups);
                const g = map.index[0];
                if (c.expected[j][g] !== null && c.sizes[c.off[0]] > 0) assert.ok(Math.abs(wide[g] - c.expected[j][g]) > 1e-9 || c.moments[j][c.off[0]][1] === 0, 'wide moments are not the answer');
            }
        }
    });
}

test('the rest sentences with groups off: one factor names what it leaves out, two or more factors say the rest is of the groups that are on', () => {
    const off = { groups: 2, cells: 212 };
    assert.equal(notes([500, 300], { off }).rest, 'The rest leaves out the 2 groups that are turned off (212 cells).');
    assert.equal(notes([500, 300], { off: { groups: 1, cells: 1200 } }).rest, 'The rest leaves out the group that is turned off (1,200 cells).');
    assert.equal(notes([500, 300, 40], { off, factors: 2 }).rest, "The rest is all 2 other groups of 'Grouping 1' that are on, not only the other levels of one factor.");
    assert.equal(notes([500, 300, 40], { factors: 2 }).rest, "The rest is all 2 other groups of 'Grouping 1', not only the other levels of one factor.");
    assert.equal(notes([500, 300]).rest, null);
});

test('with one group left on there is no rest', () => {
    const one = notes([500], { off: { groups: 3, cells: 100 } });
    assert.equal(one.noRest.text, 'No rest');
});
