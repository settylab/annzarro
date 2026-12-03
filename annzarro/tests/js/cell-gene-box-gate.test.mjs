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
    ['a box per gene over genes_per_section is refused in both tiers', { sections: [sec(2500)], groups: 1500, box: gene }, 'none', undefined, 'too_many_genes'],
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
