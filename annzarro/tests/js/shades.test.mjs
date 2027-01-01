/** "Shades of <first factor>" (static/js/utils/shades.js): the vectors, bit for bit, and the properties the design rests on. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const { FAMILY, family, shadePlan } = await import('../../../static/js/utils/shades.js');
const { DEFAULT_PALETTE, oklab } = await import('../../../static/js/utils/palettes.js');
const doc = JSON.parse(readFileSync(new URL('./fixtures/shades-vectors.json', import.meta.url), 'utf8'));
const children = (plan, counts) => counts.map((n, p) => Array.from({ length: n }, (_, j) => plan.families[p][j % FAMILY]));

test('every vector: 16 children of each parent, the 16th the 1st again, and whether it counts as gray', () => {
    assert.equal(doc.vectors.length, 35);
    for (const v of doc.vectors) {
        const f = family(v.parent);
        assert.equal(f.length, FAMILY, v.name);
        assert.deepEqual(Array.from({ length: 16 }, (_, j) => f[j % FAMILY]), v.children, v.name);
        assert.equal(shadePlan([v.parent], [1]).gray.length === 1, v.gray, v.name);
    }
});

test('every rule case: the table or the function, colors set by hand, and the three notes', () => {
    assert.equal(doc.rules.length, 9);
    for (const r of doc.rules) {
        const plan = shadePlan(r.colors, r.counts, { ours: r.ours, overrides: r.overrides });
        assert.deepEqual({ children: children(plan, r.counts), gray: plan.gray, repeat: plan.repeat, alike: plan.alike },
            { children: r.children, gray: r.gray, repeat: r.repeat, alike: r.alike }, r.name);
    }
});

test('the table: 8 families of 15 different colors, each beginning with its hue\'s shades of the default palette', () => {
    const { families } = shadePlan(DEFAULT_PALETTE.slice(0, 8), Array(8).fill(1), { ours: true });
    assert.deepEqual(families, doc.table);
    assert.equal(new Set(families.flat()).size, 8 * FAMILY);
    families.forEach((f, p) => assert.deepEqual(f.slice(0, 8), Array.from({ length: 8 }, (_, k) => DEFAULT_PALETTE[p + 8 * k])));
});

test('a color set by hand changes no other family, and a caller cannot change the table', () => {
    const colors = DEFAULT_PALETTE.slice(0, 8), counts = Array(8).fill(4);
    const before = shadePlan(colors, counts, { ours: true });
    const after = shadePlan(colors, counts, { ours: true, overrides: { 2: '#808080' } });
    before.families.forEach((f, p) => (p === 2 ? assert.deepEqual(after.families[p], family('#808080')) : assert.deepEqual(after.families[p], f)));
    before.families[0][0] = 'changed';
    assert.equal(shadePlan(colors, counts, { ours: true }).families[0][0], colors[0]);
});

test('how many groups a parent has moves the notes only, never a color', () => {
    const colors = ['#1f77b4', '#aec7e8', '#7f7f7f'];
    assert.deepEqual(shadePlan(colors, [1, 2, 3]).families, shadePlan(colors, [40, 0, 9]).families);
    assert.deepEqual(shadePlan(colors, [15, 16, 0]).repeat, [1]);
    assert.deepEqual(shadePlan(['#1f77b4', '#1f77b4'], [3, 0]).alike, [], 'a level without a group has no shade to confuse');
});

test('the function keeps the hue within 2 degrees and the lightness between 0.39 and 0.87', () => {
    for (const v of doc.vectors.filter((x) => !x.gray)) {
        const hue = (hex) => { const [, a, b] = oklab(hex); return Math.atan2(b, a) * 180 / Math.PI; };
        for (const c of family(v.parent).slice(1)) {
            const turn = Math.abs(((hue(c) - hue(v.parent) + 540) % 360) - 180), [L] = oklab(c);
            assert.ok(turn < 2 && L > 0.39 && L < 0.87, `${v.name} ${c}: hue ${turn.toFixed(2)}, lightness ${L.toFixed(3)}`);
        }
    }
});
