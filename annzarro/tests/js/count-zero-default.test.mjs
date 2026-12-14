/**
 * The zero bin of a new numeric input in a Cell Count Plot (design "one binning editor" A1, panels/cell-count/zero-default.js):
 * decided once, on the first reply that carries the input's scan, for an input the user chose in this session.
 *
 * Run:  node --test annzarro/tests/js/count-zero-default.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });
const Z = await import('../../../static/js/panels/cell-count/zero-default.js');
const M = await import('../../../static/js/panels/cell-count/controls-model.js');
const B = await import('../../../static/js/panels/partition-options/binning-control.js');
const { countProfile } = await import('../../../static/js/utils/binning-profile.js');

const obs = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });
const { stableStringify } = await import('../../../static/js/utils/url-history.js');
const key = (field, source) => `${field}\u0001${stableStringify(source)}`;
const scan = (field, source, zero) => ({ [field]: { levels: ['bin:0'], zero_bin_default: zero, has_negative: false, n_zero: 3, drawnSource: source } });

test('a marked input with a zero-heavy scan gets the zero bin, and the mark goes', () => {
    const config = { mode: 'histogram', x: obs('depth') };
    const marks = new Set([key('x', config.x.source)]);
    assert.deepEqual(Z.zeroBinFields(marks, config, config, scan('x', config.x.source, true)), ['x']);
    assert.equal(marks.size, 0);
    assert.deepEqual(Z.zeroBinFields(marks, config, config, scan('x', config.x.source, true)), [], 'once');
});

test('the mark goes whatever the answer, and an input that was not marked is never decided', () => {
    const config = { mode: 'histogram', x: obs('depth') };
    const marks = new Set([key('x', config.x.source)]);
    assert.deepEqual(Z.zeroBinFields(marks, config, config, scan('x', config.x.source, false)), []);
    assert.equal(marks.size, 0);
    assert.deepEqual(Z.zeroBinFields(new Set(), config, config, scan('x', config.x.source, true)), [], 'a link, a reload, an undo: no mark');
});

test('a reply that carries no scan (not binned, manual, a reply for another source) decides nothing and keeps the mark', () => {
    const config = { mode: 'bar', x: obs('depth'), split: obs('cell_type') };
    const marks = new Set([key('x', config.x.source), key('split', config.split.source)]);
    const infos = { x: { levels: ['bin:0'], drawnSource: config.x.source }, split: { levels: ['c:a'], drawnSource: config.split.source } };
    assert.deepEqual(Z.zeroBinFields(marks, config, config, infos), []);
    assert.equal(marks.size, 2);
    assert.deepEqual(Z.zeroBinFields(marks, config, config, scan('x', { type: 'obs', key: 'other' }, true)), [], 'the reply of the source before');
    assert.equal(marks.size, 2);
});

test('only an input at the factory binning, binned by its mode, is switched on', () => {
    const marks = (config, f) => new Set([key(f, config[f].source)]);
    const stored = { mode: 'histogram', x: obs('depth', { binning: { method: 'equal_width', bins: 20 } }) };
    assert.deepEqual(Z.zeroBinFields(marks(stored, 'x'), stored, stored, scan('x', stored.x.source, true)), [], 'a stored binning is the user\'s');
    const density = { mode: 'density', x: obs('depth') };
    const m = marks(density, 'x');
    assert.deepEqual(Z.zeroBinFields(m, density, density, scan('x', density.x.source, true)), [], 'a density\'s own X is on a fixed grid');
    assert.equal(m.size, 0, 'and its mark goes');
    const colour = { mode: 'density', x: obs('score'), split: obs('depth') };
    assert.deepEqual(Z.zeroBinFields(marks(colour, 'split'), colour, colour, scan('split', colour.split.source, true)), ['split'], 'a density\'s Color by is binned');
    const moved = { mode: 'histogram', x: obs('other') };
    const config = { mode: 'histogram', x: obs('depth') };
    assert.deepEqual(Z.zeroBinFields(marks(config, 'x'), config, moved, scan('x', config.x.source, true)), [], 'the input changed since the grid was asked');
});

test('only choosing a source marks: the panel sets the mark through inputFromSource\'s new input', () => {
    const was = obs('depth');
    assert.equal(M.inputFromSource(was, was.source), was, 'the same source is the same input');
    assert.notEqual(M.inputFromSource(was, { type: 'obs', key: 'score' }), was);
    assert.equal(M.inputFromSource(was, null), null);
});

test('the control reads the scan of the partitioning in both hosts, the preview\'s only as a fallback', () => {
    const grouping = { method: 'equal_count' };
    assert.equal(B.zeroBinDefault(grouping, { zero_bin_default: true }), true);
    assert.equal(B.zeroBinDefault(grouping, { zero_bin_default: false, histogram: { zero_bin_default: true } }), false, 'the partitioning\'s own scan wins');
    assert.equal(B.zeroBinDefault(grouping, { histogram: { zero_bin_default: true } }), true, 'an older reply');
    assert.equal(B.zeroBinDefault({ method: 'equal_width' }, { zero_bin_default: true }), false, 'the grouping starts at equal count');
    const count = countProfile('histogram', 'x');
    assert.equal(B.zeroBinDefault({ method: 'equal_width' }, { zero_bin_default: true }, count), true);
    assert.equal(B.zeroBinOffered({ has_negative: true }), false);
    assert.equal(B.zeroBinOffered({ has_negative: false, histogram: { has_negative: true } }), true);
    assert.equal(B.zeroBinOffered({ histogram: { has_negative: true } }), false);
    assert.equal(B.zeroBinOffered(null), true);
});
