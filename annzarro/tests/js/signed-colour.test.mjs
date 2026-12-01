/**
 * The colour of a signed statistic (utils/signed-colour.js): one rule for the Cell-Gene Plot and the Gene Plot. The Gene Plot applies it when
 * the colour's statistic changes, and never over a map the user picked.
 *
 * Run:  node --test annzarro/tests/js/signed-colour.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const S = await import('../../../static/js/utils/signed-colour.js');
const DEFAULT = 'Portland';
const plot = (over = {}) => ({ color: { stat: 'mean' }, colorScale: DEFAULT, centeringActive: false, lockColorRange: false, ...over });

test('the signed statistics are z-score mean and mean difference vs. rest, and nothing else', () => {
    for (const stat of ['zscore_mean', 'mean_vs_rest']) assert.equal(S.isSignedStatistic(stat), true, stat);
    for (const stat of ['mean', 'sum', 'sd', 'fraction_of_cells', 'mean_expressing', undefined]) assert.equal(S.isSignedStatistic(stat), false, String(stat));
    assert.equal(S.SIGNED_SCALE, 'RdBu');
});

test('a signed statistic on the default map takes RdBu centred on 0, and says it was the plot\'s doing', () => {
    for (const stat of ['zscore_mean', 'mean_vs_rest']) {
        assert.deepEqual(S.signedColourPatch(plot({ color: { stat } }), DEFAULT), { colorScale: 'RdBu', centeringActive: true, signedColourDefault: true }, stat);
    }
});

test('a map the user picked, a locked range or a centre already set is never touched', () => {
    const signed = { stat: 'mean_vs_rest' };
    assert.equal(S.signedColourPatch(plot({ color: signed, colorScale: 'Viridis' }), DEFAULT), null, 'a picked map wins');
    assert.equal(S.signedColourPatch(plot({ color: signed, lockColorRange: true }), DEFAULT), null, 'a locked range wins');
    assert.equal(S.signedColourPatch(plot({ color: signed, centeringActive: true }), DEFAULT), null, 'a centre the user set stays as it is');
    assert.equal(S.signedColourPatch(plot({ color: signed, colorScale: 'RdBu', centeringActive: true }), DEFAULT), null, 'an old link with its own RdBu is unchanged');
});

test('leaving the signed statistic gives the default back, only while the plot is as the default left it', () => {
    const adopted = { colorScale: 'RdBu', centeringActive: true, signedColourDefault: true };
    assert.deepEqual(S.signedColourPatch(plot({ ...adopted, color: { stat: 'mean' } }), DEFAULT), { colorScale: DEFAULT, centeringActive: false, signedColourDefault: undefined });
    // the user moved the map after: it stays, only the note goes
    assert.deepEqual(S.signedColourPatch(plot({ ...adopted, colorScale: 'Viridis', color: { stat: 'mean' } }), DEFAULT), { signedColourDefault: undefined });
    assert.deepEqual(S.signedColourPatch(plot({ ...adopted, centeringActive: false, color: { stat: 'mean' } }), DEFAULT), { signedColourDefault: undefined });
    // still signed, still as left: nothing; signed but changed by the user: the note goes
    assert.equal(S.signedColourPatch(plot({ ...adopted, color: { stat: 'zscore_mean' } }), DEFAULT), null);
    assert.deepEqual(S.signedColourPatch(plot({ ...adopted, colorScale: 'Viridis', color: { stat: 'zscore_mean' } }), DEFAULT), { signedColourDefault: undefined });
});

test('a plot with no colour statistic changes nothing', () => {
    assert.equal(S.signedColourPatch({ colorScale: DEFAULT }, DEFAULT), null);
    assert.equal(S.signedColourPatch(plot({ color: null }), DEFAULT), null);
});
