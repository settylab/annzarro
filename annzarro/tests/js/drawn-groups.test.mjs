import test from 'node:test';
import assert from 'node:assert/strict';
import { drawnGroups, narrowMoments, narrowGroups, replyIndexOf } from '../../../static/js/utils/drawn-groups.js';
import * as S from '../../../static/js/panels/cell-gene/sections.js';

const group = (index, off, n = 10, small = false) => ({ index, off, n, small, key: [`c:${index}`] });
const ordOf = (offs, display) => ({ all: display.map((i) => group(i, offs.includes(i))), groups: Int32Array.from(display) });
const groups5 = [0, 1, 2, 3, 4].map((i) => ({ key: [`c:${i}`], n: 10 + i }));

test('null with no order and with no group off', () => {
    assert.equal(drawnGroups(null, groups5), null);
    assert.equal(drawnGroups(ordOf([], [0, 1, 2, 3, 4]), groups5), null);
});

test('index ascending, at its inverse with -1 for off, base is the display order without the off groups, mapped', () => {
    const map = drawnGroups(ordOf([2], [4, 2, 0, 1, 3]), groups5);
    assert.equal(map.count, 4);
    assert.deepEqual(Array.from(map.index), [0, 1, 3, 4]);
    assert.deepEqual(Array.from(map.at), [0, 1, -1, 2, 3]);
    assert.deepEqual(Array.from(map.base), [3, 0, 1, 2]);
    assert.equal(replyIndexOf(map, 2), 3);
    assert.equal(replyIndexOf(null, 2), 2);
});

test('an off group with no cells changes nothing; every group off gives count 0', () => {
    const none = { all: [{ ...group(-1, true, 0) }, group(0, false)], groups: Int32Array.of(0) };
    assert.equal(drawnGroups(none, [{ key: ['c:0'] }]), null);
    const all = drawnGroups(ordOf([0, 1, 2, 3, 4], [0, 1, 2, 3, 4]), groups5);
    assert.equal(all.count, 0);
});

test('narrowMoments picks the five numbers of each on group and is cached', () => {
    const m = Float64Array.from({ length: 25 }, (_, i) => i);
    const map = drawnGroups(ordOf([2], [0, 1, 2, 3, 4]), groups5);
    const out = narrowMoments(m, map);
    assert.deepEqual(Array.from(out.slice(10, 15)), [15, 16, 17, 18, 19]);
    assert.equal(out.length, 20);
    assert.equal(narrowMoments(m, map), out);
    assert.equal(narrowMoments(m, null), m);
    assert.deepEqual(narrowGroups(['a', 'b', 'c', 'd', 'e'], map), ['a', 'b', 'd', 'e']);
});

const sections = (genes) => [{ section: { source: 's', rows: 'genes' }, genes, title: 's', scoreRecipe: () => null }];
const GENES = ['A', 'B', 'C', 'D'];
// per gene, per group (5 groups): [n, sum, sumsq, nAbove, sumAbove], distinct numbers so a wrong column shows
const momentsOfGene = (k) => Float64Array.from({ length: 25 }, (_, i) => {
    const g = Math.floor(i / 5);
    const f = i % 5;
    const n = 20 + 7 * g;
    return [n, n * (1 + ((k + g) % 4)), n * (3 + 2 * ((k * g) % 5)), n - 3, (n - 3) * (2 + ((k + 2 * g) % 3))][f];
});
const WITH = [0, 1, 2, 3, 4].map((i) => ({ n: 20 + 7 * i }));
const OFF_AT = 2;

function matrixOf(scale, narrow) {
    const config = S.normalizeCellGene({ mode: 'heatmap', scale, sections: [{ source: 's' }], color: { stat: 'mean', layer: 'X' } }).config;
    const plan = S.planFeatures({ sections: sections(GENES), color: config.color, size: null });
    const by = new Map(plan.features.map((f, k) => [f.key, momentsOfGene(GENES.indexOf(f.wire.name))]));
    const map = narrow ? drawnGroups(ordOf([OFF_AT], [0, 1, 2, 3, 4]), WITH) : null;
    const groups = narrow ? narrowGroups(WITH, map) : WITH;
    return S.buildMatrix(plan, (key) => narrowMoments(by.get(key), map), groups, config);
}

function neverHad(scale) {
    const config = S.normalizeCellGene({ mode: 'heatmap', scale, sections: [{ source: 's' }], color: { stat: 'mean', layer: 'X' } }).config;
    const plan = S.planFeatures({ sections: sections(GENES), color: config.color, size: null });
    const keep = [0, 1, 3, 4];
    const by = new Map(plan.features.map((f) => {
        const full = momentsOfGene(GENES.indexOf(f.wire.name));
        const cut = new Float64Array(20);
        keep.forEach((g, d) => { for (let k = 0; k < 5; k++) cut[d * 5 + k] = full[g * 5 + k]; });
        return [f.key, cut];
    }));
    return S.buildMatrix(plan, (key) => by.get(key), keep.map((g) => WITH[g]), config);
}

for (const scale of ['none', 'var', 'group', 'z_groups', 'z_pooled']) {
    test(`the matrix over the narrowed inputs is deep-equal to that of a reply that never had the group, Scale ${scale}`, () => {
        const narrowed = matrixOf(scale, true);
        const never = neverHad(scale);
        assert.deepEqual(Array.from(narrowed.color.values), Array.from(never.color.values));
        assert.deepEqual(Array.from(narrowed.color.raw), Array.from(never.color.raw));
    });
}

test('computing wide and then cutting the column out is not the same for the scales across groups', () => {
    const cutOut = (m) => Array.from({ length: 4 }, (_, r) => [0, 1, 3, 4].map((g) => m.color.values[r * 5 + g])).flat();
    const wide = cutOut(matrixOf('z_groups', false));
    const narrowed = Array.from(matrixOf('z_groups', true).color.values);
    assert.notDeepEqual(wide, narrowed, 'z-score across groups depends on the group that is left out');
    const pooledWide = cutOut(matrixOf('z_pooled', false));
    assert.notDeepEqual(pooledWide, Array.from(matrixOf('z_pooled', true).color.values));
});
