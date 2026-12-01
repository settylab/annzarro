/**
 * The clip of the z-score mean is a method of the source of the cells (a Cell Grouping's recipe, a Cell Table's `methods`),
 * edited in its Methods ▾ as a Gene Signature's is, and every z-score of a group is asked at it.
 *
 * - `clip` is a number above 0, or null for no clipping; the default (10, on) is not stored, so links stay short and an old
 *   link without it reads as 10. A bad one is dropped with a problem. It is outside the grouping's hash.
 * - The group statistic's requests (a grouping's group, a table's cells) carry the grouping's clip, and a different clip is
 *   a different request (the moments' hash); the default leaves the hash as it was.
 * - The Cell-Gene Plot's z-score features carry it.
 * - The summary on the Methods button says what is not at its default.
 *
 * Run:  node --test annzarro/tests/js/grouping-clip.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const G = await import('../../../static/js/utils/group-statistics.js');
const M = await import('../../../static/js/utils/group-stat-model.js');
const { normalizeGrouping, groupingHasher } = await import('../../../static/js/utils/cell-grouping.js');
const S = await import('../../../static/js/panels/cell-gene/sections.js');

const OBS = { type: 'obs', key: 'cell_type' };
const recipeWith = (extra) => normalizeGrouping({ version: 1, partitionings: [{ source: OBS }], ...extra });

test('the clip in force: 10 unless the source says a number, or null for none', () => {
    assert.equal(G.clipOf({}), 10);
    assert.equal(G.clipOf(null), 10);
    assert.equal(G.clipOf({ clip: 5 }), 5);
    assert.equal(G.clipOf({ clip: null }), null);
    for (const bad of [0, -3, NaN, Infinity, '5', true]) assert.equal(G.clipOf({ clip: bad }), 10, String(bad));
});

test('a recipe stores the clip off its default only; a bad one is dropped with its problem', () => {
    assert.equal('clip' in recipeWith({ clip: 10 }).recipe, false, 'the default is not stored');
    assert.equal('clip' in recipeWith({}).recipe, false);
    assert.equal(recipeWith({ clip: 5 }).recipe.clip, 5);
    assert.equal(recipeWith({ clip: 0.5 }).recipe.clip, 0.5);
    assert.equal(recipeWith({ clip: null }).recipe.clip, null, 'off is stored as null');
    for (const bad of [0, -1, 'x', NaN]) {
        const { recipe, problems } = recipeWith({ clip: bad });
        assert.equal('clip' in recipe, false, String(bad));
        assert.ok(problems.some((p) => p.field === 'clip' && p.reason === 'bad_clip'), String(bad));
    }
    const kept = JSON.parse(JSON.stringify(recipeWith({ clip: null }).recipe));
    assert.equal(normalizeGrouping(kept).recipe.clip, null, 'it survives a link');
});

test('the clip is outside the grouping\'s hash: the groups do not move with it', () => {
    const plain = recipeWith({}).recipe;
    const hash = (r) => groupingHasher(r)(r);
    assert.equal(hash(recipeWith({ clip: 5 }).recipe), hash(plain));
    assert.equal(hash(recipeWith({ clip: null }).recipe), hash(plain));
});

test('a Cell Table keeps its clip in `methods` the same way', () => {
    assert.deepEqual(G.cleanMethods({}), {});
    assert.deepEqual(G.cleanMethods({ clip: 10 }), {});
    assert.deepEqual(G.cleanMethods({ clip: 5 }), { clip: 5 });
    assert.deepEqual(G.cleanMethods({ clip: null }), { clip: null });
    assert.deepEqual(G.cleanMethods({ clip: -1, detect_above: 2 }), { detect_above: 2 });
    assert.deepEqual(G.cleanMethods(JSON.parse(JSON.stringify({ detect_above: 1, clip: null }))), { detect_above: 1, clip: null });
});

test('the Methods button says a clip that is not the default', () => {
    assert.equal(G.methodsSummary({}), '');
    assert.equal(G.methodsSummary({ clip: 10 }), '');
    assert.equal(G.methodsSummary({ clip: null }), 'not clipped');
    assert.equal(G.methodsSummary({ clip: 5 }), 'clipped at ±5');
    assert.equal(G.methodsSummary({ detect_above: 2, clip: 5 }), 'expressed above 2; clipped at ±5');
});

test('the clip row says which statistic uses it, with the signature\'s sentence', () => {
    assert.equal(G.CLIP_PARAM.after, 'zscore_mean');
    assert.match(G.CLIP_PARAM.line({}), /^Z-scores are cut at ±10\. .*Used by z-score mean\.$/);
    assert.match(G.CLIP_PARAM.line({ clip: null }), /^Not clipped: .*Used by z-score mean\.$/);
    assert.match(G.CLIP_PARAM.line({ clip: 5 }), /cut at ±5\./);
});

test('a group\'s z-score request carries the grouping\'s clip; the default is 10, null is none', () => {
    const grouping = { partitionings: [{ source: OBS }], small: { mode: 'keep' } };
    assert.equal(M.genesRequest(grouping, ['c:B'], 'logged', 0, 'zscore').clip, 10);
    assert.equal(M.genesRequest(grouping, ['c:B'], 'logged', 0, 'zscore', 5).clip, 5);
    assert.equal(M.genesRequest(grouping, ['c:B'], 'logged', 0, 'zscore', null).clip, null);
    assert.equal('clip' in M.genesRequest(grouping, ['c:B'], 'logged', 0, null, 5), false, 'a clip belongs to a transform');
});

test('a table\'s cells are asked at the table\'s clip', () => {
    const sets = { s0: 'bits' };
    assert.equal(M.memberRequest({ sets }, 'logged', 0, 'zscore').clip, 10);
    assert.equal(M.memberRequest({ sets }, 'logged', 0, 'zscore', 3).clip, 3);
    assert.equal(M.memberRequest({ sets }, 'logged', 0, 'zscore', null).clip, null);
    assert.equal('clip' in M.memberRequest({ sets }, 'logged', 0, null, 3), false);
});

test('another clip is another request; the default leaves the key as it was', () => {
    const key = (...a) => M.momentsHash('g', ['c:B'], 'logged', 0, ...a);
    assert.equal(key('zscore'), key('zscore', 10));
    assert.notEqual(key('zscore', 5), key('zscore', 10));
    assert.notEqual(key('zscore', null), key('zscore', 10));
    assert.notEqual(key('zscore', null), key('zscore', 5));
    assert.equal(key(null, 5), key(null), 'with no transform the clip is not part of the request');
});

test('the Cell-Gene Plot\'s z-score features carry the grouping\'s clip', () => {
    const scoreRecipe = (column, layer) => ({ genes: ['A'], method: column, input: layer });
    const plan = (clip) => S.planFeatures({ sections: [{ section: { source: 'sig', rows: 'genes' }, genes: ['G1'], down: 0, title: 'S', scoreRecipe }],
        color: { stat: 'zscore_mean', layer: 'logged' }, size: null, threshold: 0, ...(clip === undefined ? {} : { clip }) });
    const wire = (p) => p.features[0].wire;
    assert.equal(wire(plan()).clip, 10, 'no grouping clip: the signature\'s default');
    assert.equal(wire(plan(5)).clip, 5);
    assert.equal(wire(plan(null)).clip, null);
    assert.notEqual(plan(5).features[0].key, plan().features[0].key, 'another clip is another feature');
});
