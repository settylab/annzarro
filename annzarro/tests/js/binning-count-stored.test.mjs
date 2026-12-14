/**
 * The Cell Count Plot's stored binning, byte for byte (design-shared-binning-editor.md section 7). The vectors in
 * tests/data/count_binning_stored_vectors.json were written from the code of f38b7b865 (forControl/fromControl, before
 * the shared binning editor's profile replaced them) and are never regenerated: for each mode, stored input and setter
 * they hold the stored form after the setter and the binning the grid request carries.
 *
 * Run:  node --test annzarro/tests/js/binning-count-stored.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });
const { countProfile } = await import('../../../static/js/utils/binning-profile.js');
const { storeInput } = await import('../../../static/js/panels/cell-count/binning-host.js');
const M = await import('../../../static/js/utils/count-plot-model.js');
const B = await import('../../../static/js/panels/partition-options/binning-control.js');

const VECTORS = JSON.parse(readFileSync(new URL('../data/count_binning_stored_vectors.json', import.meta.url), 'utf8'));
const INFO = { edges: [0, 1, 2, 3], bins_made: 3, degenerate: false };
const obs = (key) => ({ source: { type: 'obs', key } });
const norm = (config) => M.normalizeCountPlot({ version: 1, ...config }).config;

/** The stored input after a setter of the shared control, as the count plot stores it. */
function storedAfter(p, mode, [name, args]) {
    const profile = countProfile(mode, 'x');
    const binning = p.binning || { method: profile.method };    // as stored; the editor normalises on drawing
    const next = B[name](binning, ...(name === 'setMethod' ? [args[0], INFO, profile] : [...args, profile]));
    return storeInput({ ...p, binning: next }, countProfile(mode));
}

/** The binning the grid request carries for an input, or the refusal. */
function requestOf(p, mode) {
    try {
        const config = norm({ mode, x: p, y: obs('depth2') });
        const plan = M.planGrid(config, { isNumeric: (s) => s.key.startsWith('depth'), levelCount: () => null });
        return plan.request.partitionings[0].binning;
    } catch (e) { return `refused:${e.reason || e.message}`; }
}

/**
 * The one decided change since f38b7b865 (design A2.2): a range typed where there was none keeps the cells outside it
 * (`outside: 'clamp'`, stored with it), so such a row's stored form and request carry it. Every other row is as it was.
 */
function expected(v) {
    const typed = v.step && v.step[0] === 'setRange' && v.step[1][0] && typeof v.stored === 'object' && v.stored.binning && v.stored.binning.range
        && !(v.input.binning && v.input.binning.range) && !(v.input.binning && v.input.binning.outside);
    if (!typed) return v;
    return { ...v, stored: { ...v.stored, binning: { ...v.stored.binning, outside: 'clamp' } }, request: v.request && typeof v.request === 'object' ? { ...v.request, outside: 'clamp' } : v.request };
}

test('every stored count plot input and setter gives the stored form and the request of f38b7b865', () => {
    assert.ok(VECTORS.length >= 1000);
    let typed = 0;
    for (const raw of VECTORS) {
        const v = expected(raw);
        typed += v === raw ? 0 : 1;
        const where = `${v.mode} ${JSON.stringify(v.input)} ${JSON.stringify(v.step)}`;
        const stored = v.step ? storedAfter(v.input, v.mode, v.step) : v.input;
        assert.deepEqual(stored, v.stored, where);
        assert.deepEqual(typeof stored === 'string' ? null : requestOf(stored, v.mode), v.request, `request: ${where}`);
    }
    assert.ok(typed > 10, 'the vectors hold ranges typed where there was none');
});
