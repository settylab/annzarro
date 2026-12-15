/**
 * The zero bin of log-spaced bins holds everything at or below 0 (design "one binning editor" C2.3): when it is offered, its
 * words and label, the compact line, and what choosing or leaving log-spaced bins does with it.
 *
 * Run:  node --test annzarro/tests/js/binning-log-zero.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });
const MD = await import('../../../static/js/panels/partition-options/binning-model.js');
const B = await import('../../../static/js/utils/binning.js');
const P = await import('../../../static/js/utils/binning-profile.js');
const { EDITOR_WORDS: W } = await import('../../../static/js/utils/vocabulary-binning.js');

const signed = { has_negative: true, n_zero: 3 };
const positive = { has_negative: false, n_zero: 3 };
const none = { has_negative: false, n_zero: 0 };
const count = P.countProfile('histogram', 'x');

test('the zero bin is offered under log-spaced bins whatever the source, and elsewhere unless it has a negative value', () => {
    assert.equal(MD.zeroBinOffered(signed, 'log'), true);
    assert.equal(MD.zeroBinOffered(signed, 'equal_width'), false);
    assert.equal(MD.zeroBinOffered(positive, 'equal_width'), true);
    assert.equal(MD.zeroBinOffered(null, 'equal_count'), true);
});

test('its words and label say at or below 0 for log-spaced bins of a signed source, else zero', () => {
    assert.equal(MD.zeroBelow('log', signed), true);
    assert.equal(MD.zeroBelow('log', positive), false);
    assert.equal(MD.zeroBelow('equal_width', signed), false);
    assert.equal(W.fields.zeroLog, 'At or below 0 as its own bin');
    const label = (binning, info) => B.levelLabels(binning, { edges: [1, 10, 100], bins_made: 2, ...info }, 'Cd3e')[0].label;
    assert.equal(label({ method: 'log', zero_bin: true }, signed), 'Cd3e ≤ 0');
    assert.equal(label({ method: 'log', zero_bin: true }, positive), 'Cd3e = 0');
    assert.equal(label({ method: 'equal_width', zero_bin: true }, { edges: [0.5, 1, 2], bins_made: 2, has_negative: false }), 'Cd3e = 0');
});

test('the compact line says "≤ 0 bin" in that case, else "zero bin"', () => {
    const b = { method: 'log', zero_bin: true };
    assert.equal(P.binningSummary(b, count, signed), 'Bins: log-spaced · 50 · ≤ 0 bin · auto range');
    assert.equal(P.binningSummary(b, count, positive), 'Bins: log-spaced · 50 · zero bin · auto range');
    assert.equal(P.binningSummary(b, count), 'Bins: log-spaced · 50 · zero bin · auto range');
});

test('choosing log-spaced bins turns the bin on when the source has cells at or below 0, leaving takes it off on a signed source', () => {
    const wide = { method: 'equal_width' };
    assert.deepEqual(MD.setMethod(wide, 'log', signed, count), { method: 'log', zero_bin: true });
    assert.deepEqual(MD.setMethod(wide, 'log', positive, count), { method: 'log', zero_bin: true }, 'a source with zeros');
    assert.deepEqual(MD.setMethod(wide, 'log', none, count), { method: 'log' });
    assert.deepEqual(MD.setMethod(wide, 'log', null, count), { method: 'log' }, 'no reply yet: nothing known');
    assert.deepEqual(MD.setMethod({ method: 'log', zero_bin: true }, 'equal_width', signed, count), { method: 'equal_width' }, 'the server refuses it there');
    assert.deepEqual(MD.setMethod({ method: 'log', zero_bin: true }, 'equal_width', positive, count), { method: 'equal_width', zero_bin: true });
    assert.deepEqual(MD.setMethod({ method: 'equal_count' }, 'log', { histogram: { n_zero: 2 } }, undefined), { method: 'log', zero_bin: true }, 'an older reply: the preview\'s count');
});

test('the note under log-spaced bins follows the check\'s words', () => {
    const info = { n_no_value: 88, n_not_positive: 88, has_negative: true, bins_asked: 10, bins_made: 10 };
    assert.equal(MD.binningNotes({ method: 'log' }, info, count, 'x')[0].text, '88 cells at or below 0 have no bin. Turn on At or below 0 as its own bin to keep them.');
    assert.equal(MD.binningNotes({ method: 'log' }, { ...info, has_negative: false }, count, 'x')[0].text, '88 cells at or below 0 have no bin. Turn on Zero as its own bin to keep them.');
});
