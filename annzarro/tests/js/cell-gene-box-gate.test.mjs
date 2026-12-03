/**
 * The matrix limit by mode (slice A7b, cellgene-box-legend-083.md A7b): Dots and Heatmap keep it; Box and Violin go to the server's
 * boxes above it (`tier: 'server'`), bounded by the groups, `genes_per_section` for a box per gene, and `box_values` for a box per group
 * or the 0 to 1 per group scale. A table of shapes: which tier, which refusal.
 *
 * Run:  node --test annzarro/tests/js/cell-gene-box-gate.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { gateMatrix } = await import('../../../static/js/panels/cell-gene/states.js');
const { boxLimits } = await import('../../../static/js/utils/cell-gene-model.js');

const sec = (rows, genes = rows) => ({ rows, genes });
const gene = { arrangement: 'gene_groups', scaling: 'none' };
const group = { arrangement: 'group_genes', scaling: 'none' };

const CASES = [
    // [name, input, ask, tier, tooLarge reason]
    ['box, a matrix within the limit stays in the browser', { sections: [sec(200)], groups: null, box: gene }, 'all', 'matrix', null],
    ['box over the limit with the groups not known asks for the groups first', { sections: [sec(1000)], groups: null, box: gene }, 'groups', undefined, null],
    ['box over the limit, few groups: the matrix is small, so the browser', { sections: [sec(1000)], groups: 28, box: gene }, 'all', 'matrix', null],
    ['box over the limit with many groups goes to the server', { sections: [sec(1000)], groups: 1500, box: gene }, 'all', 'server', null],
    ['a box per gene over genes_per_section is refused in both tiers', { sections: [sec(2500)], groups: 1500, box: gene }, 'none', undefined, 'matrix_too_large'],
    ['a box per group is not bounded by genes_per_section', { sections: [sec(30000)], groups: 100, box: group }, 'all', 'server', null],
    ['a box per group over box_values is refused with the count', { sections: [sec(30000)], groups: 1000, box: group }, 'none', undefined, 'box_values'],
    ['the 0 to 1 per group scale holds the matrix too: box_values bounds it', { sections: [sec(1800), sec(1800), sec(1800), sec(1800), sec(1800)], groups: 2000, box: { arrangement: 'gene_groups', scaling: 'group' } }, 'none', undefined, 'box_values'],
    ['Dots keeps its limit for the same shape', { sections: [sec(1000)], groups: 1500 }, 'none', undefined, 'matrix_too_large'],
    ['Dots keeps its matrix limit for a section of 30,000 genes', { sections: [sec(30000)], groups: 100 }, 'none', undefined, 'matrix_too_large']
];

for (const [name, input, ask, tier, reason] of CASES) {
    test(name, () => {
        const got = gateMatrix(input);
        assert.equal(got.ask, ask);
        assert.equal(got.tier, tier);
        assert.equal(got.tooLarge ? got.tooLarge.reason || 'matrix_too_large' : null, reason, JSON.stringify(got.tooLarge));
    });
}

test('a refusal over box_values says the groups, the rows, the count and the limit', () => {
    const got = gateMatrix({ sections: [sec(30000)], groups: 1000, box: group });
    assert.deepEqual([got.tooLarge.groups, got.tooLarge.rows, got.tooLarge.count, got.tooLarge.limit], [1000, 30000, 30000000, 16000000]);
});

test('boxLimits counts rows over every section, not genes', () => {
    assert.deepEqual(boxLimits({ groups: 10, sections: [sec(3, 3), sec(1, 5000)], arrangement: 'group_genes', scaling: 'none' }), { ok: true });
    assert.equal(boxLimits({ groups: 10, sections: [sec(1, 5000)], arrangement: 'gene_groups', scaling: 'none' }).reason, 'too_many_genes');
});

test('boxLimits refuses more groups than the limit, in either arrangement', () => {
    assert.equal(boxLimits({ groups: 2500, sections: [sec(3)], arrangement: 'gene_groups', scaling: 'none' }).reason, 'too_many_groups');
    assert.equal(boxLimits({ groups: 2500, sections: [sec(3)], arrangement: 'group_genes', scaling: 'none' }).reason, 'too_many_groups');
});

const { boxWaysOut } = await import('../../../static/js/utils/cell-gene-model.js');
const { describePlot } = await import('../../../static/js/panels/cell-gene/states.js');

test('over box_values the ways out are the one-row and remove edits after which it fits', () => {
    const shape = { groups: 1000, sections: [sec(12000, 12000), sec(5000, 5000)], arrangement: 'group_genes', scaling: 'none' };
    assert.deepEqual(boxWaysOut(shape), [{ kind: 'one_row', section: 0 }, { kind: 'remove', section: 1 }], 'the smallest section whose removal is enough');
    assert.deepEqual(boxWaysOut({ ...shape, groups: 10 }), [], 'within the limit nothing is offered');
});

test('the notice for a plot over box_values says the count and the limit, and offers the ways', () => {
    const tooLarge = { groups: 1000, rows: 30000, count: 30000000, limit: 16000000, reason: 'box_values' };
    const notice = describePlot({ state: 'idle' }, {}, { tooLarge, ways: [{ kind: 'remove', section: 0, title: 'Markers' }], genes: 3, cells: 10 }, {});
    assert.equal(notice.state, 'refused');
    assert.equal(notice.headline, "Each group's box would hold 30,000,000 values in all; the limit is 16,000,000.");
    assert.deepEqual(notice.actions.map((a) => a[0]), ['cgene-way-remove', 'score-open']);
});
